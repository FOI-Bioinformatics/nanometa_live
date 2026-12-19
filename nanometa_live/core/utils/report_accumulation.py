"""Per-sample accumulation cache for the "All Samples" aggregate (round 3).

The incremental-layout aggregate rebuild used to parse and accumulate ALL
batch files of ALL samples every time any one sample gained a batch --
O(total files) work per rebuild, ~14 minutes at the 96x300 envelope. Per-
taxid sums are associative, so each sample's accumulation can be cached
against that sample's exact file set and the rebuild becomes: recompute
the changed sample, merge per-sample sums.

Byte-identical output is the contract (the aggregate's row order is
first-occurrence over the globally sorted file list, pinned by
tests/test_report_accumulation.py and the round-1 ordering test):

- Samples are merged as CONTIGUOUS SEGMENTS of the sorted list, in list
  order, so the global first-occurrence order is unchanged.
- If any sample's files interleave with another's in sort order (possible
  with prefix names such as barcode01 / barcode010 across layouts), the
  caller is told to fall back to the plain loop. Correctness beats the
  cache.
- A changed sample is recomputed whole, from its own files, in its own
  sorted order -- never appended to, because a new file can sort into the
  middle and change first-occurrence order within the sample.

The cache is registered with ``clear_all_loader_caches`` via
``classification_loaders.clear_report_frame_cache`` (run boundaries) and
with the perf harness reset.
"""

import logging
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from nanometa_live.core.utils.loader_utils import _was_settled_at

_lock = threading.Lock()
# (kraken_dir, sample_key) -> (files_state, agg fragment, ordered taxids,
# [(path, reason)] of the sample's reports that would not open or parse).
# The last element travels with the sums it explains: a segment built
# without a report must be able to say so every time it is reused.
_sample_accum: Dict[Tuple[str, str], tuple] = {}

# The accumulate function is injected by the caller (classification_loaders)
# on every call, to avoid an import cycle. A test that wants to count
# accumulations wraps ``classification_loaders._accumulate_kraken_df``;
# patching this name is overwritten by the next call.
_accumulate: Optional[Callable] = None


def _segments(files: List[str], sample_key_fn: Callable[[str], str]):
    """Split the sorted file list into runs of consecutive same-sample files.

    Returns None when a sample owns more than one run -- the interleaved
    case where segment merging would reorder first occurrences.
    """
    segments: List[Tuple[str, List[str]]] = []
    seen: set = set()
    for fp in files:
        key = sample_key_fn(fp)
        if segments and segments[-1][0] == key:
            segments[-1][1].append(fp)
            continue
        if key in seen:
            return None
        seen.add(key)
        segments.append((key, [fp]))
    return segments


def _files_state(files: List[str]) -> Optional[tuple]:
    state = []
    for fp in files:
        try:
            st = os.stat(fp)
        except OSError:
            return None
        # ctime as well as mtime: a report made readable again by a change
        # of permissions keeps its mtime and size, and the segment that
        # skipped it must be rebuilt then.
        state.append((fp, st.st_mtime_ns, st.st_size, st.st_ctime_ns))
    return tuple(state)


def _build_segment(
    sample_files: List[str],
    parse_fn: Callable,
    is_transient: Optional[Callable[[str], bool]],
    is_unreadable: Optional[Callable[[str], object]] = None,
) -> Tuple[Dict[int, list], List[int], List[Tuple[str, str]], bool]:
    """Accumulate one sample's reports: (sums, order, unreadable, transient).

    ``unreadable`` lists the reports that were settled and still would not
    open or parse, with the reason ``is_unreadable`` gave. ``transient`` is
    True when the segment holds for this tick only and must not be cached:
    a report was skipped inside its stability window, or a last-good
    stand-in was used for one. Either heals by time passing alone, which
    changes no mtime and so none of this cache's keys.
    """
    s_agg: Dict[int, list] = {}
    s_ordered: List[int] = []
    s_seen: set = set()
    s_unreadable: List[Tuple[str, str]] = []
    transient = False
    for fp in sample_files:
        asked_at = time.time()
        df = parse_fn(fp)
        if df is None or df.empty:
            if df is None and not _was_settled_at(fp, asked_at):
                # Skipped by the file-stability gate. Caching the reduced
                # accumulation would freeze the sample out until an
                # unrelated write -- on a completed run, forever.
                logging.debug(
                    "Report %s inside the stability window; its segment "
                    "is not cacheable this tick.", fp)
                transient = True
                continue
            reason = (is_unreadable(fp)
                      if df is None and is_unreadable is not None else None)
            if reason:
                # A settled report that would not open or parse. The segment
                # is cached without it, and the fact is cached with the
                # segment, so every reuse can still say which report is
                # missing from the sums. (Sending the whole aggregate to the
                # plain loop instead re-read every file of every sample on
                # each change: 9.3 s per load at 96 samples, 2026-11-27.)
                s_unreadable.append((fp, str(reason)))
            continue
        if is_transient is not None and is_transient(fp):
            # parse_fn served a last-good stand-in for a file that is
            # inside the window: caching this segment under the file's
            # current state would pin the aggregate to the stand-in until
            # the file changes again (round-4 audit, H26). Use it now.
            logging.debug(
                "Report %s served from last-good; its segment is not "
                "cacheable this tick.", fp)
            transient = True
        _accumulate(df, s_agg, s_ordered, s_seen)
    return s_agg, s_ordered, s_unreadable, transient


def _merge_segment(g_agg: Dict[int, list], g_ordered: List[int],
                   s_agg: Dict[int, list], s_ordered: List[int]) -> None:
    """Add one sample's sums to the global ones, keeping first-seen order."""
    for taxid in s_ordered:
        fragment = s_agg[taxid]
        slot = g_agg.get(taxid)
        if slot is None:
            # Copy: the global sums mutate, the cached fragment must not.
            g_agg[taxid] = list(fragment)
            g_ordered.append(taxid)
        else:
            slot[0] += fragment[0]
            slot[1] += fragment[1]


def _forget_other_samples(kraken_dir: str, live_keys: set) -> None:
    """Drop cache entries for samples that no longer exist under this dir,
    so a deleted barcode does not pin its sums in memory forever."""
    with _lock:
        for key in [k for k in _sample_accum if k[0] == kraken_dir
                    and k not in live_keys]:
            del _sample_accum[key]


def aggregate_with_sample_cache(
    kraken_dir: str,
    files: List[str],
    sample_key_fn: Callable[[str], str],
    parse_fn: Callable,
    accumulate_fn: Callable,
    is_transient: Optional[Callable[[str], bool]] = None,
    is_unreadable: Optional[Callable[[str], object]] = None,
    unreadable: Optional[List[Tuple[str, str]]] = None,
) -> Optional[Tuple[Dict[int, list], List[int], bool]]:
    """Aggregate ``files`` into (agg, ordered_taxids, transient), sample-cached.

    ``transient`` is True when a segment was built for this tick only (see
    ``_build_segment``); the caller must not cache the result then. Such a
    segment is used and not stored, and every other sample still comes from
    its cached segment. Until 2026-11-27 one transient segment returned None
    for the whole aggregate, and the caller's plain loop then re-read every
    file of every sample: 1.4 s per load at 24 samples of 30 batches and
    4.5 s at 24 of 100, on the first tick after most changes of a real-time
    run.

    ``is_unreadable(path)`` returns why the latest parse of a stable report
    failed, or a false value. ``unreadable``, if given, receives a
    ``(path, reason)`` pair for every such report in the segments used,
    rebuilt or reused; it is meaningful only when the result is not None.

    Returns None when the segment precondition fails or a file vanished
    mid-scan; the caller then runs its plain loop, which is always
    correct. The returned structures are fresh copies -- cached fragments
    are never exposed to mutation.
    """
    global _accumulate
    _accumulate = accumulate_fn

    segments = _segments(files, sample_key_fn)
    if segments is None:
        logging.debug(
            "Sample groups interleave in sort order under %s; using the "
            "uncached aggregate loop.", kraken_dir)
        return None

    g_agg: Dict[int, list] = {}
    g_ordered: List[int] = []
    g_unreadable: List[Tuple[str, str]] = []
    g_transient = False
    live_keys = set()
    for sample_key, sample_files in segments:
        cache_key = (kraken_dir, sample_key)
        live_keys.add(cache_key)
        state = _files_state(sample_files)
        if state is None:
            return None
        with _lock:
            hit = _sample_accum.get(cache_key)
        if hit is None or hit[0] != state:
            s_agg, s_ordered, s_unreadable, transient = _build_segment(
                sample_files, parse_fn, is_transient, is_unreadable)
            if transient:
                g_transient = True
            else:
                with _lock:
                    _sample_accum[cache_key] = (state, s_agg, s_ordered,
                                                s_unreadable)
        else:
            s_agg, s_ordered, s_unreadable = hit[1], hit[2], hit[3]
        g_unreadable.extend(s_unreadable)
        _merge_segment(g_agg, g_ordered, s_agg, s_ordered)

    _forget_other_samples(kraken_dir, live_keys)
    if unreadable is not None:
        unreadable.extend(g_unreadable)
    return g_agg, g_ordered, g_transient


def cache_len() -> int:
    with _lock:
        return len(_sample_accum)


def clear_sample_accum_cache() -> None:
    with _lock:
        _sample_accum.clear()
