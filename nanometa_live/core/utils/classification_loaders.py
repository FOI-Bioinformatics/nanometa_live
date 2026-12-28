"""
Classification data loaders for Nanometa Live.

Functions for loading and parsing Kraken2 taxonomic classification reports,
with support for batch aggregation, cumulative reports, and caching.
"""

import functools
import glob
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
import pandas as pd
from typing import Dict, List, Optional, Sequence, Set, Tuple

from nanometa_live.core.utils.canonical_loaders import load_canonical_classification
from nanometa_live.core.utils.sample_detector import (
    get_available_samples,
    resolve_analysis_directory
)
from nanometa_live.core.utils.loader_utils import (
    FILE_STABILITY_MIN_SIZE_BYTES,
    _cache_lock,
    _file_mtimes,
    _kraken_cache,
    _in_worker_process,
    _is_file_settled,
    _is_file_stable,
    _was_settled_at,
    _get_cache_key,
    _is_cache_valid,
    _check_mtime_cache,
    _mtime_cache_lookup,
    _mtime_cache_state,
    _store_mtime_cache,
    _get_parse_lock,
)
from nanometa_live.core.utils.walk_snapshot import glob_dir, subfolders


# Expected columns for Kraken2 report format
KRAKEN2_EXPECTED_COLUMNS = ["%", "cumul_reads", "reads", "rank", "taxid", "name"]
KRAKEN2_EXPECTED_COLUMN_COUNT = 6


# Per-file parsed-frame cache, keyed on (realpath, mtime_ns, size).
#
# A single poll funnels every consumer through _parse_kraken2_report: the
# aggregated "All Samples" load parses each sample's report, the per-sample
# load re-parses the selected sample's report, and get_sample_statistics_summary
# re-parses the cumulative reports again -- the same physical files parsed
# 2-3x under different higher-level cache keys (cProfile, 6 samples x ~3100
# taxa: 12 parses for 6 files in one fresh-data poll). Memoising the parse on
# (path, mtime_ns, size) collapses that to one parse per changed file and, in
# realtime mode, makes an incremental poll re-parse only the sample whose
# report actually advanced instead of all of them.
#
# Safe because parsed frames are treated as read-only by every consumer:
# apply_authoritative_taxonomy / recalculate_cumulative_reads copy before
# mutating, _accumulate_kraken_df only reads, and the existing _kraken_cache
# already shares result frames under the same contract. Only successful
# (non-None) parses are cached; an unstable/missing file returns None and is
# retried on the next poll (its mtime is unchanged once it stabilises, so the
# key alone could not distinguish "unstable then" from "stable now").
_REPORT_FRAME_CACHE_MAX = 512
_report_frame_cache: "OrderedDict[Tuple[str, int, int], pd.DataFrame]" = OrderedDict()
_report_frame_cache_lock = threading.Lock()
# Realpath -> the one key that path has in _report_frame_cache (a rewritten
# report's older parse is dropped when the new one lands), so replacing it
# does not scan the whole cache.
_frame_key_by_path: Dict[str, Tuple[str, int, int]] = {}

# Byte budget over BOTH frame caches (round 3). The count cap alone is
# size-blind: at the 96-barcode envelope with 5,000-row reports the
# harness measured 3.8 GB of frames resident behind an in-cap entry count.
#
# A parsed report is normally held twice, by the per-file cache and as the
# last-good stand-in, and it is ONE object, so it is counted once: each
# frame's size is tracked by identity with the number of caches holding it.
# The budget used to count it in both (default 2048 MB of tracked bytes,
# about 1 GB resident) and evicted per-file entries first although that
# freed nothing; past half the budget every new report emptied the per-file
# cache (review of 2026-11-27). The default is that same gigabyte.
_FRAME_CACHE_BUDGET_BYTES = int(
    os.environ.get("NANOMETA_FRAME_CACHE_MB", "1024")) * 1024 * 1024
# id(frame) -> [size in bytes, caches holding it]; entries exist only while
# a cache holds the frame, so an id cannot be reused under an entry.
_frame_refs: Dict[int, List[int]] = {}
_frame_bytes = 0


def report_frame_cache_bytes() -> int:
    """Bytes of the distinct frames both caches hold. Lock-free int read."""
    return _frame_bytes


def _hold_frame_locked(df: pd.DataFrame, size: int) -> None:
    """One more cache holds ``df``."""
    global _frame_bytes
    entry = _frame_refs.get(id(df))
    if entry is None:
        _frame_refs[id(df)] = [size, 1]
        _frame_bytes += size
    else:
        entry[1] += 1


def _release_frame_locked(df: Optional[pd.DataFrame]) -> None:
    """One cache let go of ``df``; its bytes go when the last one does."""
    global _frame_bytes
    entry = _frame_refs.get(id(df)) if df is not None else None
    if entry is None:
        return
    entry[1] -= 1
    if entry[1] <= 0:
        del _frame_refs[id(df)]
        _frame_bytes -= entry[0]


def _drop_oldest_frame_locked(with_last_good: bool = False) -> None:
    """Pop the least recently used parsed frame.

    ``with_last_good`` also drops that report's last-good entry when it is
    the same frame, which is what frees the memory. The least recently used
    reports are old batch reports, which are never rewritten and so never
    need a stand-in; a cumulative report is read on every poll and is the
    last to go.
    """
    old_key, old_df = _report_frame_cache.popitem(last=False)
    if _frame_key_by_path.get(old_key[0]) == old_key:
        del _frame_key_by_path[old_key[0]]
    _release_frame_locked(old_df)
    if with_last_good and _last_good_frame.get(old_key[0]) is old_df:
        del _last_good_frame[old_key[0]]
        _release_frame_locked(old_df)


def _ensure_frame_cache_capacity(n_reports: int) -> None:
    """Let the frame caches hold every report of the load that asks.

    The entry cap used to follow the sample count alone (24 per sample).
    Batch reports are write-once and a barcode gains one per batch, so past
    about 24 batches a barcode's reports no longer fitted and every rebuild
    of a changed barcode parsed its whole history again (100 parses and
    293 ms for one new batch at 24 samples of 100 batches, 2026-11-27). The
    cap only grows; memory is bounded by the byte budget above, which is
    what evicts on a long run.
    """
    global _REPORT_FRAME_CACHE_MAX
    wanted = n_reports + n_reports // 4 + 64
    if wanted > _REPORT_FRAME_CACHE_MAX:
        _REPORT_FRAME_CACHE_MAX = wanted


def _evict_to_budget_locked() -> None:
    """Pop LRU frames until the byte budget holds. Caller holds the lock."""
    while _frame_bytes > _FRAME_CACHE_BUDGET_BYTES and _report_frame_cache:
        _drop_oldest_frame_locked(with_last_good=True)
    while _frame_bytes > _FRAME_CACHE_BUDGET_BYTES and len(_last_good_frame) > 1:
        _old_path, old_df = _last_good_frame.popitem(last=False)
        _release_frame_locked(old_df)

# Last successful parse per physical report, keyed on realpath alone. Served
# when the CURRENT file state is transiently unparseable -- nanometanf
# rewrites each sample's cumulative report per batch, and a poll landing
# inside the write window used to get None for that sample, dropping the
# whole barcode from the "All Samples" union: the dashboard's cumulative
# tiles ran BACKWARDS (Sequences Analyzed 3,943 -> 1,393 -> 9,394) and the
# verdict banner's above-threshold count flickered (2026-08-19 realtime
# banner audit). For a cumulative report the previous snapshot is strictly
# better than a missing sample. A stable re-parse replaces the entry, and a
# report the finder no longer lists is never resurrected -- the fallback
# only answers for paths a caller still asks about.
_last_good_frame: "OrderedDict[str, pd.DataFrame]" = OrderedDict()
# Realpaths whose most recent parse returned the last-good stand-in rather
# than the file's current content. Not a cache: a transience marker read by
# the loaders so a stand-in is never stored under the file's new fingerprint.
_fallback_served_paths: Set[str] = set()
# Realpaths of cumulative reports report discovery skipped because they had
# just appeared (inside the stability window, no last-good parse). The tier
# returned in their place is a stand-in for that poll and must not be cached
# under a fingerprint that already includes the new file.
_tier_fallback_paths: Set[str] = set()


@dataclass(frozen=True)
class UnreadableReport:
    """A report a load wanted to use and could not open or parse."""
    path: str
    sample: str
    reason: str


# Realpath -> why the most recent parse attempt of that file failed, for a
# file that existed, had been left alone for the stability window, was
# unchanged across the attempt, and had no last-good frame to stand in. One
# entry per FILE and removed by the next attempt on that same file that does
# not fail this way, so a sibling report of the same sample can neither set
# nor clear it (a per-sample record did both, review of 2026-11-27).
_unreadable_paths: Dict[str, str] = {}
# The reports a load wanted to use and could not read ride on the frame it
# answers with, under this key of ``DataFrame.attrs`` (see
# ``unreadable_reports_of``). Only ``load_kraken_data`` writes it, and never
# on a per-file parse, which every load of that file shares.
_ISSUES_ATTR = "nanometa_unreadable_reports"


class _IssueList(tuple):
    """The list a frame carries; copying it gives the list itself.

    pandas deep-copies ``attrs`` into every frame derived from one (a slice,
    a ``copy()``), entry by entry. The entries are immutable, and with many
    unreadable reports the copies cost more than the work they accompany
    (96 reports: 45 ms against 10 ms for the dashboard's computations,
    review of 2026-11-27).
    """
    __slots__ = ()

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self
# Realpath -> time of the last WARNING about it (one per file per interval).
_unreadable_warned: Dict[str, float] = {}
_UNREADABLE_WARN_INTERVAL_S = 300.0


# Latest-batch path memo (round 3): (main_dir, sample) -> (dir-mtime state,
# winning path or None). The globs it replaces enumerated every batch file
# per sample per poll; the winner only changes when a directory does.
_latest_batch_memo_lock = threading.Lock()
_latest_batch_memo: Dict[Tuple[str, str], Tuple[tuple, Optional[str]]] = {}


def _safe_mtime_ns(path: str) -> int:
    """Directory mtime for memo keys; -1 for a missing/unreadable path."""
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return -1


def clear_report_frame_cache() -> None:
    """Drop the per-file parsed-frame cache (test/teardown helper)."""
    global _frame_bytes
    with _report_frame_cache_lock:
        _frame_bytes = 0
        _report_frame_cache.clear()
        _frame_key_by_path.clear()
        _last_good_frame.clear()
        _fallback_served_paths.clear()
        _tier_fallback_paths.clear()
        _frame_refs.clear()
        _unreadable_paths.clear()
        _unreadable_warned.clear()
    with _latest_batch_memo_lock:
        _latest_batch_memo.clear()
    from nanometa_live.core.utils.report_accumulation import (
        clear_sample_accum_cache,
    )
    clear_sample_accum_cache()


def _diagnose_empty_kraken_dir(kraken_dir: str, sample: Optional[str] = None) -> str:
    """
    Build a single-line diagnostic for the case where the loader returns no
    Kraken2 reports. Lists the directory's actual contents (capped) and the
    glob patterns the loader tried, so an operator can triage from the log
    without re-running the pipeline.
    """
    try:
        entries = sorted(os.listdir(kraken_dir))
    except OSError as exc:
        return f"kraken_dir={kraken_dir!r} unreadable: {exc}"
    files = [e for e in entries if os.path.isfile(os.path.join(kraken_dir, e))]
    subdirs = [e for e in entries if os.path.isdir(os.path.join(kraken_dir, e))]
    sample_hint = f" for sample={sample!r}" if sample else ""
    patterns = [
        "*.cumulative.kraken2.report.txt",
        "*.kraken2.report.txt",
        "*_batch*.kraken2.report.txt",
    ]
    return (
        f"No Kraken2 reports{sample_hint} in {kraken_dir}. "
        f"Patterns tried: {patterns}. "
        f"Filename filters dropped any name containing '_batch', '.batch_', "
        f"'.cumulative.' (when looking for non-cumulative reports). "
        f"Files present ({len(files)}): {files[:10]}{'...' if len(files) > 10 else ''}. "
        f"Subdirs ({len(subdirs)}): {subdirs[:10]}{'...' if len(subdirs) > 10 else ''}."
    )


def _is_standard_report(basename: str) -> bool:
    """True for a plain (non-cumulative, non-batch) Kraken2 report filename.

    Standard reports are the per-sample end-of-run reports; cumulative
    snapshots and per-batch deltas are selected by dedicated code paths and
    must be excluded here. Centralised so the four-clause exclusion rule
    cannot drift between the call sites that filter glob results.
    """
    return (
        '.cumulative.' not in basename
        and '_batch' not in basename
        and '.batch_' not in basename
        and not basename.startswith('batch_')
    )


def _scan_subdirs_for_pattern(
    parent_dir: str,
    file_pattern: str,
    subdir: Optional[str] = None,
) -> List[str]:
    """
    Non-recursive scan of immediate subdirectories for a file glob pattern.

    This replaces ``glob.glob(parent/**/<pattern>, recursive=True)`` with a
    targeted two-level scan, avoiding the full recursive directory walk.

    Args:
        parent_dir: Top-level directory whose children are sample directories
        file_pattern: Glob pattern for filenames (e.g. ``*.kraken2.report.txt``)
        subdir: Optional subdirectory name within each sample dir (e.g. ``batch_reports``)

    Returns:
        List of matching file paths
    """
    results: List[str] = []
    # The freshness walk listed these folders in this epoch: matching against
    # its listing costs no system call (loader_utils.glob_dir).
    listed = subfolders(parent_dir)
    if listed is not None:
        for entry_path in listed:
            if subdir:
                inner = subfolders(entry_path)
                if inner is None:
                    scan_path = os.path.join(entry_path, subdir)
                    if not os.path.isdir(scan_path):
                        continue
                elif os.path.join(entry_path, subdir) in inner:
                    scan_path = os.path.join(entry_path, subdir)
                else:
                    continue
            else:
                scan_path = entry_path
            results.extend(glob_dir(scan_path, file_pattern))
        return results
    try:
        entries = os.listdir(parent_dir)
    except OSError:
        return results
    for entry in entries:
        entry_path = os.path.join(parent_dir, entry)
        if not os.path.isdir(entry_path):
            continue
        scan_path = os.path.join(entry_path, subdir) if subdir else entry_path
        if not os.path.isdir(scan_path):
            continue
        results.extend(glob.glob(os.path.join(scan_path, file_pattern)))
    return results


def _parse_kraken2_report(filepath: str, check_stability: bool = True) -> Optional[pd.DataFrame]:
    """
    Parse a Kraken2 report file, memoised on (path, mtime, size).

    Thin caching wrapper over ``_parse_kraken2_report_uncached``. A successful
    parse for a given (realpath, mtime_ns, size) is deterministic, so repeated
    parses of the same unchanged file within (or across) polls return the
    cached frame. See the ``_report_frame_cache`` note for why this is the
    dominant per-poll win and why it is safe.

    Args:
        filepath: Path to Kraken2 report file
        check_stability: If True, verify file is not being written to (default: True)

    Returns:
        DataFrame with validated columns, or None if parsing fails or file unstable
    """
    # The cache is keyed only on (path, mtime, size), not check_stability. All
    # four production callers use the default check_stability=True; the False
    # mode is test-only and bypasses the cache so the two modes never share an
    # entry (a cached stable parse must never be returned for a stability-
    # skipping caller and vice versa).
    if not check_stability:
        return _parse_kraken2_report_uncached(filepath, check_stability=False)

    # Cheap stat for the cache key; a vanished file falls straight through to
    # the uncached parser's own missing-file handling (returns None).
    try:
        st = os.stat(filepath)
        key = (os.path.realpath(filepath), st.st_mtime_ns, st.st_size)
    except OSError:
        return _parse_kraken2_report_uncached(filepath, check_stability)

    with _report_frame_cache_lock:
        cached = _report_frame_cache.get(key)
        if cached is not None:
            _report_frame_cache.move_to_end(key)  # LRU bump
            _fallback_served_paths.discard(key[0])
            _unreadable_paths.pop(key[0], None)
    if cached is not None:
        # A hit proves the CURRENT file state parses, so any stale flag
        # from a transient failure at another mtime clears here. Without
        # this, flags set on a run's final ticks froze forever once the
        # tree went quiet (round-3 soak observation: three honest reports
        # flagged stale after completion).
        _record_staleness(filepath, served_fallback=False)
        return cached

    failure: List[str] = []
    df = _parse_kraken2_report_uncached(filepath, check_stability, failure)
    if df is None:
        return _stand_in_for_failed_parse(filepath, key, failure)

    _store_parsed_frame(key, df)
    with _report_frame_cache_lock:
        _fallback_served_paths.discard(key[0])
        _unreadable_paths.pop(key[0], None)
        _unreadable_warned.pop(key[0], None)
    _record_staleness(filepath, served_fallback=False)
    return df


def _stand_in_for_failed_parse(filepath: str, key: Tuple[str, int, int],
                               failure: List[str]) -> Optional[pd.DataFrame]:
    """What ``_parse_kraken2_report`` returns when the parse gave nothing.

    The miss is not cached. The last successful parse of this physical
    report is served if there is one, so the sample does not vanish from
    the aggregate for the poll that landed inside nanometanf's per-batch
    rewrite window (see ``_last_good_frame``). ``key`` is the (realpath,
    mtime_ns, size) taken before the parse; ``failure`` holds the parser's
    reason when a stable file would not open or parse.
    """
    realpath = key[0]
    with _report_frame_cache_lock:
        fallback = _last_good_frame.get(realpath)
        if fallback is not None:
            # Mark the path so callers know this frame is a stand-in.
            # A caller that cached it under the file's new fingerprint
            # served it until the NEXT rewrite and never reached this
            # function again to clear the staleness flag (round-4
            # audit, H26/H28, reproduced by snapshot replay).
            _fallback_served_paths.add(realpath)
            _unreadable_paths.pop(realpath, None)
    if fallback is not None:
        logging.debug(
            "Report transiently unparseable; serving last good parse: %s",
            filepath,
        )
        # Honesty hook (round 3): a fallback that persists is frozen
        # data. The registry tracks it per sample so the verdict banner
        # can say "N samples serving stale data" instead of presenting
        # last-good numbers as live; it also owns the throttled warning
        # for the permanently-corrupt case (the disk-full signature).
        _record_staleness(filepath, served_fallback=True)
        return fallback
    _note_unreadable(filepath, key, failure[0] if failure else None)
    return None


def _note_unreadable(filepath: str, key: Tuple[str, int, int],
                     reason: Optional[str]) -> None:
    """Record, or forget, that ``filepath`` could not be read just now.

    Recorded only when the parser gave a reason AND the file is the one the
    parse started on: a writer that replaces a report in place can be caught
    between the stability check and the read, and a file whose mtime or size
    moved during the attempt is mid-write, not unreadable. Returning None
    alone reads downstream as "this sample has produced nothing"; the entry
    lets a load say which report it could not use (review of 2026-11-27).
    """
    realpath = key[0]
    unchanged = False
    if reason:
        try:
            st = os.stat(filepath)
            unchanged = ((st.st_mtime_ns, st.st_size) == key[1:]
                         and _is_file_settled(filepath))
        except OSError:
            unchanged = False
    warn = False
    with _report_frame_cache_lock:
        if not (reason and unchanged):
            _unreadable_paths.pop(realpath, None)
            return
        _unreadable_paths[realpath] = reason
        now = time.time()
        if now - _unreadable_warned.get(realpath, 0.0) >= _UNREADABLE_WARN_INTERVAL_S:
            _unreadable_warned[realpath] = now
            warn = True
    if warn:
        # The app process owns the warning: it loads every report the
        # verdict counts. A background worker is a fresh process with an
        # empty throttle, and each one repeated the line.
        logging.log(
            logging.DEBUG if _in_worker_process() else logging.WARNING,
            "Kraken2 report %s %s; its reads are in no count. If this "
            "persists, check the file, disk space and the pipeline log.",
            filepath, reason)


def _unreadable_reason(filepath: str) -> Optional[str]:
    """Why the latest parse attempt of ``filepath`` failed, if it did."""
    with _report_frame_cache_lock:
        return _unreadable_paths.get(os.path.realpath(filepath))


def _collect_issue(filepath: str,
                   issues: Optional[List[UnreadableReport]]) -> None:
    """Append ``filepath`` to a load's issues if it could not be read."""
    if issues is None:
        return
    reason = _unreadable_reason(filepath)
    if reason:
        issues.append(UnreadableReport(
            path=filepath, sample=_report_sample_key(filepath), reason=reason))


def unreadable_reports_of(
        frame: Optional[pd.DataFrame]) -> Tuple[UnreadableReport, ...]:
    """Reports the load that answered with ``frame`` could not read.

    The list belongs to that load's own files: for "All Samples" each
    sample's chosen tier, for one sample that sample's. An empty tuple means
    every report the load used was read. It is carried by the frame, so a
    caller reads the frame and its list in one step; a lookup by cache key
    after the load could return the list of a later parse (2026-11-27).
    """
    if frame is None:
        return ()
    return tuple(frame.attrs.get(_ISSUES_ATTR, ()))


def _with_issues(frame: pd.DataFrame,
                 issues: Sequence[UnreadableReport]) -> pd.DataFrame:
    """``frame`` carrying ``issues``; ``frame`` itself when there are none.

    A new frame object over the same data, never ``frame`` annotated in
    place: a load that used one file answers with that file's parse, which
    other loads share.
    """
    if not issues:
        return frame
    annotated = frame.copy(deep=False)
    annotated.attrs[_ISSUES_ATTR] = _IssueList(issues)
    return annotated


def _cumulative_readable_now(filepath: str) -> bool:
    """Can this cumulative report yield a frame on the current poll?

    True when it is past the stability window, or when a last-good parse of
    it exists to stand in. False for a report that has just appeared for the
    first time, which report discovery answers by keeping the previous tier
    for one poll and which is recorded as pending, so that poll's result is
    not cached. False as well for a report that has been left alone for the
    window and is too short to hold a row (cut off by a full disk): the
    previous tier is used in its place, but that is the answer and not a
    stand-in, so it is not recorded as pending. Recorded as pending it kept
    the sample's loads and the aggregate uncached for as long as the file
    stayed that way.
    """
    real = os.path.realpath(filepath)
    if _is_file_stable(filepath):
        with _report_frame_cache_lock:
            _tier_fallback_paths.discard(real)
        return True
    settled = _is_file_settled(filepath)
    with _report_frame_cache_lock:
        if real in _last_good_frame:
            _tier_fallback_paths.discard(real)
            return True
        if settled:
            _tier_fallback_paths.discard(real)
        else:
            _tier_fallback_paths.add(real)
        return False


def _has_pending_cumulative(kraken_dir: str, sample: Optional[str] = None) -> bool:
    """Is a just-appeared cumulative report standing behind a tier fallback?

    Scoped to one sample when given, else to the whole ``kraken_dir``. A
    load that used the older tier while this is True is transient: the new
    report only has to age past the window, which changes no mtime and so no
    cache key (round-4 audit, H6).
    """
    prefix = os.path.realpath(kraken_dir) + os.sep
    with _report_frame_cache_lock:
        pending = [p for p in _tier_fallback_paths if p.startswith(prefix)]
    if sample is None:
        return bool(pending)
    return any(_report_sample_key(p) == sample for p in pending)


def _served_from_fallback(filepath: str) -> bool:
    """Did the most recent parse of ``filepath`` return a last-good stand-in?

    Callers that build cached results from parsed frames must treat such a
    result as transient: the file only has to age past the stability window,
    which changes no mtime and therefore no cache key.
    """
    with _report_frame_cache_lock:
        return os.path.realpath(filepath) in _fallback_served_paths


def _store_parsed_frame(key: Tuple[str, int, int], df: pd.DataFrame) -> None:
    """Insert a parsed frame into both frame caches, size-tracked.

    Eager supersession first: a rewritten report's older versions are dead
    weight the moment the new parse lands -- under count pressure alone
    they lingered for the whole run (the mtime-keyed entries are distinct
    keys, one per rewrite). Then the count caps, then the byte budget.
    """
    size = int(df.memory_usage(deep=True).sum())
    with _report_frame_cache_lock:
        stale_key = _frame_key_by_path.get(key[0])
        if stale_key is not None and stale_key != key:
            _release_frame_locked(_report_frame_cache.pop(stale_key, None))
        _release_frame_locked(_report_frame_cache.get(key))
        _frame_key_by_path[key[0]] = key
        _report_frame_cache[key] = df
        _hold_frame_locked(df, size)
        _report_frame_cache.move_to_end(key)
        while len(_report_frame_cache) > _REPORT_FRAME_CACHE_MAX:
            _drop_oldest_frame_locked()
        _release_frame_locked(_last_good_frame.get(key[0]))
        _last_good_frame[key[0]] = df
        _hold_frame_locked(df, size)
        _last_good_frame.move_to_end(key[0])
        while len(_last_good_frame) > _REPORT_FRAME_CACHE_MAX:
            _old_path, old_df = _last_good_frame.popitem(last=False)
            _release_frame_locked(old_df)
        _evict_to_budget_locked()


def _record_staleness(filepath: str, *, served_fallback: bool) -> None:
    """Report a parse outcome to the staleness registry.

    Scope is the results dir (the parent of the ``kraken2`` path component);
    the sample is derived the same way report discovery derives it. Never
    raises -- honesty bookkeeping must not break a load.
    """
    try:
        from nanometa_live.core.utils import staleness

        parts = os.path.abspath(filepath).replace("\\", "/").split("/")
        if "kraken2" not in parts:
            return
        # The LAST ``kraken2`` component is the results tree's; an earlier
        # one belongs to the path above it (``/data/kraken2/run/kraken2/..``)
        # and keyed the scope on the wrong directory, so the banner's query
        # for the real results dir never saw the flag (audit 2026-11-06, 37).
        idx = len(parts) - 1 - parts[::-1].index("kraken2")
        scope = "/".join(parts[:idx]) or "/"
        sample = _report_sample_key(filepath)
        if served_fallback:
            staleness.record_last_good_served(scope, sample)
        else:
            staleness.record_parse_ok(scope, sample)
    except Exception:  # pragma: no cover - defensive
        logging.debug("staleness bookkeeping failed for %s", filepath,
                      exc_info=True)


def _parse_kraken2_report_uncached(filepath: str, check_stability: bool = True,
                                   failure: Optional[List[str]] = None,
                                   ) -> Optional[pd.DataFrame]:
    """
    Parse and validate a Kraken2 report file.

    Args:
        filepath: Path to Kraken2 report file
        check_stability: If True, verify file is not being written to (default: True)
        failure: If given, a one-line reason is appended when a file that
            exists and has been left alone for the stability window could not
            be opened or parsed, or is too short to hold a report row.
            Nothing is appended for a missing or still-changing file: those
            are expected in real-time mode and are not failures. The
            caller that passes it owns the (throttled) warning, so the
            per-attempt messages below are logged at DEBUG for it.

    Returns:
        DataFrame with validated columns, or None if parsing fails or file unstable
    """
    def _failed(reason: str):
        level = logging.WARNING
        if failure is not None:
            failure.append(reason)
            level = logging.DEBUG
        logging.log(level, "Kraken2 report %s: %s", filepath, reason)
        return None

    # Guard against files that vanish (expected in real-time mode)
    try:
        if not os.path.exists(filepath):
            logging.debug("Kreport file no longer exists (may have been rotated): %s", filepath)
            return None
        size = os.path.getsize(filepath)
    except OSError:
        logging.debug("Cannot stat kreport file (may have been removed): %s", filepath)
        return None

    # A file touched within the stability window may still be written to
    # (a writer creates it before it fills it): not read, not a failure.
    if check_stability and not _is_file_settled(filepath):
        logging.debug(f"Skipping unstable file (may still be writing): {filepath}")
        return None
    if size == 0 and not check_stability:
        logging.debug("Skipping empty kreport file: %s", filepath)
        return None
    # Left alone for the window and still too short to hold one report row:
    # cut off (a full disk), not mid-write. A real run does not write an
    # empty report: nanometanf sends a sample without reads to a one-row
    # placeholder before the classifier. (A stub run does, by ``touch``.)
    if check_stability and size < FILE_STABILITY_MIN_SIZE_BYTES:
        return _failed("is empty" if size == 0 else
                       f"holds only {size} byte{'s' if size != 1 else ''}")

    try:
        # Read file without header - Kraken2 reports don't have headers
        df = pd.read_csv(
            filepath,
            sep="\t",
            header=None,
        )

        # Validate column count
        if len(df.columns) != KRAKEN2_EXPECTED_COLUMN_COUNT:
            return _failed(
                f"has {len(df.columns)} columns, expected "
                f"{KRAKEN2_EXPECTED_COLUMN_COUNT}")

        # Assign column names
        df.columns = KRAKEN2_EXPECTED_COLUMNS

        # Validate numeric columns can be converted
        numeric_cols = ["%", "cumul_reads", "reads", "taxid"]
        for col in numeric_cols:
            try:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            except (ValueError, TypeError) as e:
                logging.warning(
                    f"Column '{col}' in {filepath} contains non-numeric values: {e}"
                )

        # Drop rows where essential columns are NaN (from coercion errors)
        initial_len = len(df)
        df = df.dropna(subset=["reads", "taxid"])
        if len(df) < initial_len:
            dropped = initial_len - len(df)
            logging.debug(f"Dropped {dropped} rows with invalid data from {filepath}")

        # A row whose cumul_reads alone failed coercion survives the drop
        # above with NaN -- which is always False in comparisons, so the row
        # silently vanished from every cumul_reads-gated consumer (per-sample
        # attribution, the discovery floor) and poisoned multi-batch sums.
        # Fall back to the per-rank count: an undercount that keeps the row
        # visible beats a row that exists in the frame but matches nothing.
        if "cumul_reads" in df.columns and df["cumul_reads"].isna().any():
            df["cumul_reads"] = df["cumul_reads"].fillna(df["reads"])

        # Ensure taxid is integer
        df["taxid"] = df["taxid"].astype(int)

        # Strip whitespace from name column (Kraken2 uses indentation for hierarchy)
        # but preserve leading spaces for hierarchy visualization
        df["name"] = df["name"].fillna("unknown")

        # Build parent_taxid from indentation-based hierarchy.
        # Uses a stack to track the parent at each indentation depth.
        #
        # The two columns are extracted to plain Python lists ONCE before the
        # loop. The previous per-row ``df.iloc[idx][col]`` access dominated the
        # entire loader: each call materialises a cross-section Series (pandas
        # fast_xs), so a 3000-row report cost ~110 ms and an all-samples load
        # ~660 ms, essentially all of it here (cProfile, 2026-06-05). Iterating
        # over pre-extracted lists leaves the indent-stack algorithm identical
        # while removing the cross-section overhead.
        names = df["name"].tolist()
        taxid_values = df["taxid"].tolist()
        parent_taxids = []
        indent_stack = []  # list of (indent_level, taxid) tuples
        for name_val, taxid_val in zip(names, taxid_values):
            name_str = str(name_val)
            indent = len(name_str) - len(name_str.lstrip())
            taxid = int(taxid_val)

            # Pop stack entries with indent >= current (siblings or deeper)
            while indent_stack and indent_stack[-1][0] >= indent:
                indent_stack.pop()

            if indent_stack:
                parent_taxids.append(indent_stack[-1][1])
            else:
                parent_taxids.append(0)  # root has no parent

            indent_stack.append((indent, taxid))

        df["parent_taxid"] = parent_taxids

        return df

    except FileNotFoundError:
        logging.debug("Kreport file disappeared during parsing (expected in real-time mode): %s", filepath)
        return None
    except OSError as e:
        return _failed(f"cannot be opened ({e.strerror or e})")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as e:
        return _failed(f"is malformed ({e})")
    except Exception as e:
        # Unexpected failure in the parsing logic above. Keep a single
        # catch-all so a single corrupt file cannot bring the whole
        # dashboard down, and always log the stack trace at ERROR: this
        # is a defect in the parser or the machine, not a property of the
        # file that a throttled warning would describe.
        logging.exception("Unexpected error parsing Kraken2 report %s", filepath)
        if failure is not None:
            failure.append(f"could not be parsed ({type(e).__name__})")
        return None


def _is_incremental_layout(kraken_dir: str, sample: Optional[str] = None) -> bool:
    """
    Detect whether the kraken2 output uses the v1.5 incremental streaming layout.

    In incremental mode (``kraken2_enable_incremental: true``) each batch
    report under ``<sample>/batch_reports/`` contains only that batch's
    reads (a delta), not a running cumulative snapshot. Two signals identify
    the layout, and either suffices:

    * A report under ``<sample>/batch_reports/``. nanometanf publishes that
      directory only from the incremental flow (``KRAKEN2_OUTPUT_MERGER``
      and ``KRAKEN2_REPORT_GENERATOR`` in ``conf/modules.config``); the
      legacy snapshot layout wrote flat ``kraken2/<sample>_batchN`` files.
    * ``<sample>/stats/batch_N_report_stats.json``, written by
      ``KRAKEN2_REPORT_GENERATOR``.

    The stats marker alone was the original test, and it lands one process
    later than the merger's batch report. On run R1 of the round-4 audit
    every batch-tier poll fell into that window, so the loader took the
    legacy branch and served the highest-numbered batch alone: 324 reads
    for a sample whose three batches totalled 938, and a count that moved
    326 -> 324 as batches arrived (finding H27).

    Args:
        kraken_dir: Path to the ``kraken2/`` output directory
        sample: Optional sample name. When provided, only that sample's
            subdirectory is inspected; otherwise any sample's evidence
            is sufficient.

    Returns:
        True if either signal is found for a sample under inspection.
    """
    if not os.path.isdir(kraken_dir):
        return False

    samples_to_check: List[str]
    if sample is not None:
        samples_to_check = [sample]
    else:
        try:
            samples_to_check = [
                entry for entry in os.listdir(kraken_dir)
                if os.path.isdir(os.path.join(kraken_dir, entry))
            ]
        except OSError:
            return False

    for sample_name in samples_to_check:
        sample_dir = os.path.join(kraken_dir, sample_name)
        if _dir_has_entry(os.path.join(sample_dir, "batch_reports"),
                          lambda e: e.endswith(".kraken2.report.txt")):
            return True
        if _dir_has_entry(os.path.join(sample_dir, "stats"),
                          lambda e: e.startswith("batch_")
                          and e.endswith("_report_stats.json")):
            return True
    return False


def _dir_has_entry(path: str, predicate) -> bool:
    """True when ``path`` is a directory holding an entry that satisfies ``predicate``."""
    try:
        return any(predicate(entry) for entry in os.listdir(path))
    except OSError:
        return False


_BATCH_ID_PATTERN = re.compile(r'(?:(.+?)_batch|batch_)(\d+)\.')


@functools.lru_cache(maxsize=1 << 18)
def _batch_identity(fp: str) -> Optional[Tuple[str, str, bool]]:
    """(sample, batch number, whether the name carries the sample) of a batch
    report path, or None for a name that is not a batch report's.

    Patterns: ``{sample}_batch{N}.kraken2.report.txt`` or
    ``batch_{N}.kraken2.report.txt``; for the second the sample is the folder
    above ``batch_reports/``, ``reports/`` or ``batches/``. Memoised like
    ``_report_sample_key``: a pure function of the path text.
    """
    match = _BATCH_ID_PATTERN.search(os.path.basename(fp))
    if not match:
        return None
    sample_from_name = match.group(1) or ''
    if not sample_from_name:
        parts = fp.replace('\\', '/').split('/')
        for i, part in enumerate(parts):
            if part in ('batch_reports', 'reports', 'batches'):
                if i > 0:
                    sample_from_name = parts[i - 1]
                break
    return sample_from_name, match.group(2), bool(match.group(1))


def _deduplicate_batch_files(filepaths: List[str]) -> List[str]:
    """
    Deduplicate batch report files that exist in multiple directories.

    The nanometanf pipeline may publish the same batch report to both
    ``reports/`` and ``batch_reports/`` directories, and ``batch_reports/``
    may contain two naming conventions (e.g. ``barcode01_batch0`` and
    ``batch_0``). This function keeps one file per (sample, batch_number)
    combination, preferring ``batch_reports/`` over ``reports/``.

    Args:
        filepaths: List of batch report file paths

    Returns:
        Deduplicated list of file paths
    """
    if not filepaths:
        return filepaths

    seen_batches: Dict[Tuple[str, str], str] = {}  # (sample, batch) -> filepath

    for fp in filepaths:
        parsed = _batch_identity(fp)
        if parsed is None:
            # Not a batch file pattern - keep it
            seen_batches[('_nonbatch_', fp)] = fp
            continue
        sample_from_name, batch_num, prefixed = parsed
        batch_key = (sample_from_name, batch_num)

        if batch_key not in seen_batches:
            seen_batches[batch_key] = fp
        else:
            # Prefer batch_reports/ over reports/
            existing = seen_batches[batch_key]
            chosen = existing
            if 'batch_reports' in fp and 'batch_reports' not in existing:
                chosen = fp
            # Prefer sample-prefixed naming over generic batch_ naming.
            # Parenthesised equality on purpose: the bare form chained as
            # `(... in fp) and (fp == 'batch_reports') and ...`, whose middle
            # clause is never true for a real path, so this branch was dead.
            elif (sample_from_name and prefixed
                  and (('batch_reports' in fp) == ('batch_reports' in existing))):
                existing_id = _batch_identity(existing)
                if existing_id is not None and not existing_id[2]:
                    chosen = fp
            seen_batches[batch_key] = _readable_duplicate(
                chosen, fp if chosen is existing else existing)

    result = list(seen_batches.values())
    if len(result) < len(filepaths):
        logging.debug(
            f"Deduplicated batch files: {len(filepaths)} -> {len(result)}"
        )
    return result


def _report_readable_now(filepath: str) -> bool:
    """Can this report yield a frame on the current poll?

    Past its stability window, or with a last-good parse standing behind it.
    Unlike ``_cumulative_readable_now`` this records nothing.
    """
    if _is_file_stable(filepath):
        return True
    with _report_frame_cache_lock:
        return os.path.realpath(filepath) in _last_good_frame


def _readable_duplicate(winner: str, loser: str) -> str:
    """Between two copies of one batch report, keep the one readable this poll.

    nanometanf publishes each batch report twice and byte-identical: the
    merger's ``batch_N`` first, the report generator's ``<sample>_batchN``
    later, and the later copy tends to land together with the sample's
    first cumulative report. Chosen by name alone, that fresh copy left the
    tier fallback with nothing it could parse: replaying run R1 of the
    round-4 audit at 22:54:35, all five samples read as unmeasured for one
    poll and the aggregate was None. The name preference still decides
    whenever both copies (or neither) can be read.
    """
    if _report_readable_now(winner) or not _report_readable_now(loser):
        return winner
    return loser


def _canonical_is_current(main_dir: str, sample: str) -> bool:
    """True when the sample's canonical JSON is no older than its reports.

    A missing JSON is "not current" (the caller falls through to the
    reports); a JSON with no report beside it is current by definition.
    """
    path = os.path.join(main_dir, "canonical", "classification",
                        f"{sample}.classification.json")
    try:
        canonical_mtime = os.stat(path).st_mtime
    except OSError:
        return False
    kraken_dir = os.path.join(main_dir, "kraken2")
    newest = 0.0
    for report in _discover_sample_reports(kraken_dir, sample):
        try:
            newest = max(newest, os.stat(report).st_mtime)
        except OSError:
            continue
    return canonical_mtime >= newest


def load_kraken_data(main_dir: str, sample: Optional[str] = None) -> pd.DataFrame:
    """
    Load Kraken2 classification data for a specific sample or all samples.

    The loader resolves the cumulative read counts using a layered fallback:

    1. Flat ``*.cumulative.kraken2.report.txt`` (preferred, already aggregated).
    2. Standard non-batch report (``{sample}.kraken2.report.txt``).
    3. Batch reports. Their semantics depend on the upstream layout:
       legacy ``{sample}_batch{N}`` files are cumulative snapshots, so only
       the highest-numbered batch is read; v1.5 incremental
       ``<sample>/batch_reports/batch_N`` files are deltas, so all batches
       are summed per taxid. The two cases are distinguished by
       ``_is_incremental_layout``.

    Uses time-based caching to reduce file system operations and
    auto-resolves the base directory to the most recent analysis run when
    the supplied path points to a parent directory.

    Args:
        main_dir: Main nanometanf output directory (or base directory)
        sample: Sample name, or None/"All Samples" for combined data

    Returns:
        DataFrame with columns: %, cumul_reads, reads, rank, taxid, name

    Examples:
        >>> # Load combined data from all samples
        >>> df = load_kraken_data("/path/to/results")
        >>>
        >>> # Load specific sample
        >>> df = load_kraken_data("/path/to/results", "barcode01")
    """
    # Auto-resolve to analysis directory if main_dir is base directory
    main_dir = resolve_analysis_directory(main_dir)

    # Try canonical format first (waterfall pattern) -- but only when it is
    # at least as new as the sample's own Kraken2 report. The canonical JSON
    # is written once, at session end; on a Continue into a populated outdir
    # the previous run's JSON outranked a cumulative report the new run had
    # just rewritten (barcode05: 2,627 per sample against 69 in the file,
    # round-4 audit, H6b, observed live).
    if sample is not None and sample != "All Samples":
        if _canonical_is_current(main_dir, sample):
            canonical_df = load_canonical_classification(main_dir, sample)
            if canonical_df is not None:
                logging.debug("Using canonical classification for %s", sample)
                return canonical_df

    # Check cache first
    cache_key = _get_cache_key(main_dir, sample)

    kraken_dir = os.path.join(main_dir, "kraken2")

    # Fast mtime-based check: if the kraken2 directory has not changed,
    # return the previously cached result without any parsing or TTL lookup.
    # NOTE: .copy() on cache returns has been removed. All callback callers
    # that mutate the DataFrame already copy() before modification (verified
    # in main_tab.py, classification_tab.py). The cache stores its own copy
    # at write time, so the cached object is safe.
    mtime_key = f"kraken:{cache_key}"
    # Scope the invalidation fingerprint to this sample's own files. See
    # _sample_fingerprint_paths for why the whole directory is the wrong
    # scope for a per-sample cache entry.
    #
    # The mtime state is consulted even when kraken2/ does not exist: a
    # directory that vanished after an entry was cached (archive between
    # two polls) fingerprints differently and classifies as "stale", which
    # must skip the TTL fallback below. Guarding this call on isdir() left
    # the state at "absent" in exactly that window, and the TTL cache then
    # served the just-archived run's frame (2026-08-17 audit, finding C3).
    fingerprint_paths = _sample_fingerprint_paths(kraken_dir, sample)
    mtime_state, mtime_cached = _mtime_cache_state(mtime_key, fingerprint_paths)
    if mtime_state == "hit":
        logging.debug(f"Mtime cache hit for Kraken data: {cache_key}")
        return mtime_cached

    # Fall back to TTL-based cache -- but only when the mtime check could not
    # answer. A "stale" verdict means the files have demonstrably changed, and
    # the TTL entry is by definition older than that change; returning it
    # would pin the dashboard to data up to CACHE_TTL_SECONDS out of date even
    # though the loader had already detected the update.
    if mtime_state != "stale":
        with _cache_lock:
            if cache_key in _kraken_cache:
                cache_time, cached_df = _kraken_cache[cache_key]
                if _is_cache_valid(cache_time):
                    logging.debug(f"Using cached Kraken data for {cache_key}")
                    return cached_df

    # Serialize the parse path: concurrent callbacks that all miss above
    # would otherwise each start their own full re-parse. Holding a
    # per-key lock makes second-through-Nth callers wait ~ms then take
    # the cached result the first caller just stored.
    parse_lock = _get_parse_lock(cache_key)
    with parse_lock:
        # Re-check mtime and TTL cache after acquiring the lock. The first
        # waiter to win the lock parses; subsequent waiters find the
        # result already cached and return without re-parsing. Same
        # no-isdir-guard rule as above (finding C3). This lookup's
        # fingerprint is taken BEFORE the parse and is what the result is
        # stored under (finding 11); the store itself walks nothing.
        recheck_state, mtime_cached, fingerprint = _mtime_cache_lookup(
            mtime_key, fingerprint_paths
        )
        if recheck_state == "hit":
            return mtime_cached
        if recheck_state != "stale":
            with _cache_lock:
                if cache_key in _kraken_cache:
                    cache_time, cached_df = _kraken_cache[cache_key]
                    if _is_cache_valid(cache_time):
                        return cached_df

        # What this parse could not read goes onto the frame it answers
        # with, cached or not (the caches store their copy with it too).
        issues: List[UnreadableReport] = []
        return _with_issues(
            _parse_kraken_data_uncached(
                main_dir, sample, cache_key, kraken_dir, mtime_key,
                fingerprint_paths, fingerprint, issues),
            issues)


def cached_kraken_frame(main_dir: str,
                        sample: Optional[str] = None) -> Optional[pd.DataFrame]:
    """The frame ``load_kraken_data``'s mtime cache holds for this key, or None.

    Read only and not validated: it names the object the loader stored, not
    a statement that it is current. For callers that cache data derived from
    a loader frame against the frame's identity
    (``organisms_memo.sample_organism_rows``): an answer that is neither this
    object nor equal to it was not stored (a transient result) and must not
    be cached. The key is built as ``load_kraken_data`` builds it; if the two
    ever differ this returns None and such callers only lose their cache
    (``tests/test_sample_organisms_cache.py`` counts the derivations).
    """
    main_dir = resolve_analysis_directory(main_dir)
    with _cache_lock:
        entry = _file_mtimes.get(f"kraken:{_get_cache_key(main_dir, sample)}")
    return entry[2] if entry is not None else None


def _accumulate_kraken_df(
    df: pd.DataFrame,
    agg: Dict[int, List],
    ordered_taxids: List[int],
    seen_taxids: set,
) -> None:
    """Accumulate one parsed kraken report into the aggregation state.

    Reads and cumulative reads are summed per taxid; the remaining
    columns (rank, name, parent_taxid) are taken from the first
    occurrence. New taxids are appended to ``ordered_taxids`` in
    first-seen order.

    Columns are extracted to plain Python lists via ``.tolist()`` rather
    than ``.values``: under pandas 3.0 ``.values`` on the arrow-backed
    string columns (``rank``, ``name``) returns an ExtensionArray whose
    per-element ``[i]`` access goes through arrow ``__getitem__`` and
    dominated this loop (cProfile, 2026-06-05). ``.tolist()`` materialises
    native Python scalars once so the loop body is plain list indexing.
    """
    n = len(df)
    taxids = df['taxid'].astype(int).tolist()
    reads_arr = df['reads'].tolist()
    cumul_arr = df['cumul_reads'].tolist()
    ranks = df['rank'].tolist()
    names = df['name'].tolist()
    parent_taxids_arr = (
        df['parent_taxid'].tolist() if 'parent_taxid' in df.columns else [0] * n
    )
    for i in range(n):
        taxid = taxids[i]
        if taxid in agg:
            agg[taxid][0] += reads_arr[i]
            agg[taxid][1] += cumul_arr[i]
        else:
            agg[taxid] = [reads_arr[i], cumul_arr[i], ranks[i], names[i], parent_taxids_arr[i]]
            if taxid not in seen_taxids:
                ordered_taxids.append(taxid)
                seen_taxids.add(taxid)


_BATCH_NUM_RE = re.compile(r'batch[_\-]?(\d+)', re.IGNORECASE)
_BATCH_SUFFIX_RE = re.compile(r'[._]batch[_\-]?\d+$', re.IGNORECASE)


@functools.lru_cache(maxsize=1 << 18)
def _report_sample_key(fp: str) -> str:
    """Derive the sample name a Kraken2 report file belongs to.

    Memoised: a pure function of the path text, asked for every report of
    the tree on each aggregate discovery (about 6,000 a hub tick at 96
    samples of 60 batches). It reads nothing from disk, so an entry cannot
    go stale.

    Strips the report suffixes and any embedded ``_batchN`` marker; for the
    v1.5 nested layout (``<sample>/batch_reports/batch_N...``) the containing
    per-sample directory names the sample.
    """
    basename = os.path.basename(fp)
    stem = re.sub(
        r'\.(cumulative\.kraken2\.report|kraken2\.report)\.txt$', '', basename,
    )
    stripped = _BATCH_SUFFIX_RE.sub('', stem)
    if stripped and stripped != stem:
        return stripped
    parts = fp.replace('\\', '/').split('/')
    for i, part in enumerate(parts):
        if part in ('batch_reports', 'reports', 'batches') and i > 0:
            return parts[i - 1]
    return stem


def _select_legacy_batch_per_sample(candidate_batches: List[str]) -> List[str]:
    """Keep the highest-numbered batch per sample for legacy snapshot layouts.

    Legacy ``{sample}_batch{N}`` reports are cumulative snapshots, so only the
    latest matters. (Incremental deltas are handled by the caller, which keeps
    every batch for per-taxid summing.)
    """
    def _batch_num(fp: str) -> int:
        m = _BATCH_NUM_RE.search(os.path.basename(fp))
        return int(m.group(1)) if m else -1

    by_sample: Dict[str, str] = {}
    for fp in candidate_batches:
        sample_key = _report_sample_key(fp)
        current = by_sample.get(sample_key)
        if current is None or _batch_num(fp) > _batch_num(current):
            by_sample[sample_key] = fp
    return list(by_sample.values())


def _discover_all_sample_reports(kraken_dir: str) -> List[str]:
    """Find Kraken2 reports to aggregate across all samples.

    The report tier (cumulative, then standard, then batch files) is resolved
    PER SAMPLE and the per-sample selections are unioned. In a realtime
    multi-barcode run the barcodes reach the cumulative report at staggered
    times, so a directory-wide tier choice would silently drop every sample
    still on a lower tier from the aggregate the verdict banner reads
    (audit 2026-08-16, finding L1). Within one sample the priority matches
    ``_discover_sample_reports``: cumulative wins, then standard, then batch
    files (incremental deltas kept whole; legacy snapshots reduced to the
    latest). Returns a sorted, realpath-deduplicated list (possibly empty).
    """
    # Gather candidates at every tier: top-level globs plus the v1.5 nested
    # per-sample subdirectories.
    cumulative = glob_dir(kraken_dir, "*.cumulative.kraken2.report.txt")
    cumulative.extend(
        _scan_subdirs_for_pattern(kraken_dir, "*.cumulative.kraken2.report.txt")
    )

    standard: List[str] = []
    for f in glob_dir(kraken_dir, "*.kraken2.report.txt"):
        if _is_standard_report(os.path.basename(f)):
            standard.append(f)
    for f in _scan_subdirs_for_pattern(kraken_dir, "*.kraken2.report.txt"):
        if _is_standard_report(os.path.basename(f)):
            standard.append(f)

    candidate_batches = glob_dir(kraken_dir, "*_batch*.kraken2.report.txt")
    candidate_batches.extend(
        _scan_subdirs_for_pattern(kraken_dir, "*.kraken2.report.txt", subdir="batch_reports")
    )
    candidate_batches = _deduplicate_batch_files(candidate_batches)

    cumulative_by_sample: Dict[str, List[str]] = {}
    for f in cumulative:
        cumulative_by_sample.setdefault(_report_sample_key(f), []).append(f)
    standard_by_sample: Dict[str, List[str]] = {}
    for f in standard:
        standard_by_sample.setdefault(_report_sample_key(f), []).append(f)
    batches_by_sample: Dict[str, List[str]] = {}
    for f in candidate_batches:
        batches_by_sample.setdefault(_report_sample_key(f), []).append(f)

    selected: List[str] = []
    all_samples = (
        set(cumulative_by_sample) | set(standard_by_sample) | set(batches_by_sample)
    )
    for sample_key in all_samples:
        readable_cumulative = [
            f for f in cumulative_by_sample.get(sample_key, [])
            if _cumulative_readable_now(f)
        ]
        has_older_tier = (sample_key in standard_by_sample
                          or sample_key in batches_by_sample)
        if readable_cumulative or (
                sample_key in cumulative_by_sample and not has_older_tier):
            # Same rule as _discover_sample_reports: a cumulative report
            # inside its first stability window yields to the tier it
            # replaces, so the sample stays in the union this poll.
            selected.extend(readable_cumulative or cumulative_by_sample[sample_key])
        elif sample_key in standard_by_sample:
            selected.extend(standard_by_sample[sample_key])
        else:
            batch_files = batches_by_sample[sample_key]
            if _is_incremental_layout(kraken_dir, sample_key):
                logging.debug(
                    "Incremental Kraken2 layout for %s: summing %d batch reports",
                    sample_key, len(batch_files),
                )
                selected.extend(batch_files)
            else:
                selected.extend(_select_legacy_batch_per_sample(batch_files))

    # Sorted, not merely deduplicated: glob returns filesystem enumeration
    # order, so without this the order in which reports are accumulated --
    # and therefore the row order of the aggregated frame an operator sees --
    # depended on the filesystem. It happened to be stable on APFS and was
    # not on an ext4/overlay CI runner.
    return sorted(dict.fromkeys(os.path.realpath(f) for f in selected))


def _dedup_reports_by_sample_batch(kreport_files: List[str]) -> List[str]:
    """Drop reports naming the same (sample, batch) under different directories.

    Copies in e.g. top-level + subdir or ``reports/`` + ``batch_reports/`` would
    otherwise multi-count reads. Files from per-sample subdirectories carry
    their containing folder in the key so identical basenames across samples
    stay distinct.
    """
    seen_keys: set = set()
    deduplicated_files = []
    for kreport_file in kreport_files:
        basename = os.path.basename(kreport_file)
        stem = re.sub(
            r'\.(cumulative\.kraken2\.report|kraken2\.report)\.txt$', '', basename
        )
        parent_dir = os.path.basename(os.path.dirname(kreport_file))
        grandparent = os.path.basename(os.path.dirname(os.path.dirname(kreport_file)))
        if parent_dir in ("batch_reports", "reports", "batches"):
            dedup_key = (grandparent, stem)
        else:
            dedup_key = (parent_dir, stem)
        if dedup_key in seen_keys:
            logging.debug(f"Skipping duplicate report for {dedup_key}: {kreport_file}")
            continue
        seen_keys.add(dedup_key)
        deduplicated_files.append(kreport_file)
    return deduplicated_files


def _standard_report_paths(kraken_dir: str, sample: str) -> List[str]:
    """The sample's whole-sample (non-batch) report: direct path, then the
    v1.5 nested subdir, then a flat re-check. Realpath-deduplicated."""
    found: List[str] = []
    for candidate in (
        os.path.join(kraken_dir, f"{sample}.kraken2.report.txt"),
        os.path.join(kraken_dir, sample, f"{sample}.kraken2.report.txt"),
        os.path.join(kraken_dir, f"{sample}.kraken2.report.txt"),
    ):
        if found:
            break
        if os.path.exists(candidate):
            found.append(candidate)
    return list(dict.fromkeys(os.path.realpath(f) for f in found))


def _report_has_no_reads(filepath: str) -> bool:
    """True when *filepath* parses to a report carrying no reads at all.

    Used only on the rare poll where a higher tier exists but is unreadable,
    so the parse cost is paid at a tier transition rather than every poll --
    and the file in question is the few-byte empty-sample placeholder, whose
    parse is memoised on (realpath, mtime, size) like any other.

    An unreadable file returns False: we cannot claim a report is empty when
    we could not read it, and the caller's existing behaviour is then right.
    """
    df = _parse_kraken2_report(filepath)
    if df is None or df.empty:
        return False
    for column in ("cumul_reads", "reads"):
        if column in df.columns and int(df[column].fillna(0).sum()) > 0:
            return False
    return True


def _discover_sample_reports(kraken_dir: str, sample: str) -> List[str]:
    """Find Kraken2 report files for a single sample.

    Priority: cumulative, standard, then batch files (incremental deltas kept
    whole; legacy snapshots reduced to the highest-numbered batch). Direct-path
    stat first, v1.5 nested subdir as a fallback. Returns a list (possibly
    empty).
    """
    # 1. Cumulative report (preferred - already aggregated). A cumulative
    # report that has JUST appeared -- inside the stability window with no
    # last-good parse behind it -- cannot be read this poll; falling
    # through to the tier it replaces keeps the sample measured (round-4
    # audit, H6: three of five samples vanished from the aggregate at their
    # tier switch, 1,614 -> 619 reads).
    cumul_path = os.path.join(kraken_dir, f"{sample}.cumulative.kraken2.report.txt")
    nested_cumul = os.path.join(kraken_dir, sample, f"{sample}.cumulative.kraken2.report.txt")
    fresh_unreadable: List[str] = []
    for candidate in (cumul_path, nested_cumul):
        if not os.path.exists(candidate):
            continue
        if _cumulative_readable_now(candidate):
            logging.debug(f"Found cumulative Kraken2 report for {sample}")
            return [candidate]
        fresh_unreadable.append(candidate)

    # 2. Standard (non-batch) reports.
    sample_files = _standard_report_paths(kraken_dir, sample)
    if sample_files:
        # A cumulative report that exists but cannot be read this poll must
        # not be displaced by an EMPTY standard report. nanometanf publishes
        # ``<sample>.kraken2.report.txt`` holding one zero-read unclassified
        # row for a sample that produced no output in this batch
        # (EMIT_EMPTY_KRAKEN2_REPORT), so the sample is shown rather than
        # omitted -- and the cumulative is rewritten every batch, so its
        # mtime is perpetually fresh and it sits inside the stability
        # window. Falling through then reports a measured ZERO for a sample
        # that has reads, which is the one thing the tier fallback exists to
        # prevent: the H6 fallback keeps a sample MEASURED across a tier
        # switch, and a zero-read stand-in is not a measurement. Returning
        # the pending cumulative instead serves its last-good frame, or
        # nothing at all -- both honest. Measured live on a Stop and a
        # Continue: 85 s and 88 s at 0 reads against 77 on disk (round-5
        # drills, RT4).
        if fresh_unreadable and _report_has_no_reads(sample_files[0]):
            return fresh_unreadable[:1]
        return sample_files

    # 3. Batch files, dispatching on the upstream layout.
    candidate_batches = glob.glob(os.path.join(kraken_dir, f"{sample}_batch*.kraken2.report.txt"))
    batch_dir = os.path.join(kraken_dir, sample, "batch_reports")
    if os.path.isdir(batch_dir):
        candidate_batches.extend(glob.glob(os.path.join(batch_dir, "*.kraken2.report.txt")))
    candidate_batches = _deduplicate_batch_files(candidate_batches)
    if not candidate_batches:
        # Nothing older to fall back on: the fresh cumulative is all there is.
        return fresh_unreadable[:1]
    if _is_incremental_layout(kraken_dir, sample):
        logging.debug(
            "Incremental Kraken2 layout detected for %s: summing %d batch reports",
            sample, len(candidate_batches),
        )
        return candidate_batches
    batch_num_re = re.compile(r'batch[_\-]?(\d+)', re.IGNORECASE)

    def _extract_batch_num(fp: str) -> int:
        m = batch_num_re.search(os.path.basename(fp))
        return int(m.group(1)) if m else -1

    return [max(candidate_batches, key=_extract_batch_num)]


def _sample_fingerprint_paths(kraken_dir: str, sample: Optional[str]) -> List[str]:
    """Return the paths whose state determines one cached Kraken2 result.

    The mtime cache is keyed per sample, so its invalidation fingerprint must
    also be scoped per sample. Fingerprinting the whole ``kraken2/`` tree for
    a per-sample entry has two costs that both scale with the sample count:

    * Every per-sample lookup walks the entire tree, so N lookups over a tree
      of O(N x batches) files is quadratic work per poll.
    * One sample's new batch changes the shared fingerprint, so every other
      sample's entry is invalidated too and re-parses needlessly.

    For an aggregate load the whole directory genuinely is the input, so it
    is returned unchanged.

    Missing paths are harmless: ``_get_path_fingerprint`` skips them, and a
    file appearing later advances the fingerprint through its file count.
    """
    if sample is None or sample == "All Samples":
        return [kraken_dir]

    paths = [
        # Nested per-sample directory: cumulative report, batch_reports/ and
        # the stats/ markers of the incremental layout all live here.
        os.path.join(kraken_dir, sample),
        os.path.join(kraken_dir, f"{sample}.cumulative.kraken2.report.txt"),
        os.path.join(kraken_dir, f"{sample}.kraken2.report.txt"),
    ]
    # Legacy flat batch snapshots sit directly in kraken2/.
    paths.extend(glob_dir(kraken_dir, f"{glob.escape(sample)}_batch*.kraken2.report.txt"))
    return paths


def sample_has_report_file(main_dir: str, sample: str) -> bool:
    """Whether a Kraken2 report of ``sample`` exists on disk, read or not.

    Looks at the paths ``_sample_fingerprint_paths`` names: the flat
    reports, the legacy batch snapshots and any ``*.kraken2.report.txt``
    under ``kraken2/<sample>/``. No file is opened. A caller asks this only
    after a load answered no rows, to tell a report the load left unread (one
    inside its stability window) from no report at all.
    """
    kraken_dir = os.path.join(main_dir, "kraken2")
    for path in _sample_fingerprint_paths(kraken_dir, sample):
        if os.path.isfile(path):
            return True
        if os.path.isdir(path) and glob.glob(
                os.path.join(path, "**", "*.kraken2.report.txt"),
                recursive=True):
            return True
    return False


def _aggregate_to_result_df(agg: Dict[int, List], ordered_taxids: List[int]) -> pd.DataFrame:
    """Build the result DataFrame from the per-taxid accumulation dict.

    The ``%`` column keeps Kraken2's definition, the clade share: reads at the
    node and below (``cumul_reads``) over all reads. The denominator is the
    sum of DIRECT reads over every row, unclassified included, which is the
    total read count because each read is assigned directly to exactly one
    node. Using direct reads in the numerator as well understated every
    internal node (a genus showed only its unresolved reads, root 0.0%), so
    the aggregate disagreed with a single-sample load of the same data.
    """
    total_reads = sum(v[0] for v in agg.values())
    result_rows = []
    for taxid in ordered_taxids:
        reads, cumul, rank, name, parent_taxid = agg[taxid]
        pct = round((cumul / total_reads) * 100, 2) if total_reads > 0 else 0.0
        result_rows.append({
            '%': pct,
            'cumul_reads': cumul,
            'reads': reads,
            'rank': rank,
            'taxid': taxid,
            'name': name,
            'parent_taxid': parent_taxid,
        })
    return pd.DataFrame(result_rows)


def _cache_and_return(result_df: pd.DataFrame, cache_key: str, mtime_key: str,
                      kraken_dir: str,
                      fingerprint_paths: Optional[List[str]] = None,
                      fingerprint: Optional[Tuple[float, int, int]] = None,
                      issues: Sequence[UnreadableReport] = (),
                      ) -> pd.DataFrame:
    """Store result_df in the TTL and mtime caches under the lock, then return it.

    ``issues`` are the reports this parse could not read; the stored copy
    carries them (``unreadable_reports_of``), so a cache hit answers with
    the list of the parse that built the frame.

    ``fingerprint_paths`` must be the same sample-scoped path list used for the
    matching ``_check_mtime_cache`` lookup, or the entry can never be hit.
    ``fingerprint`` is that lookup's pre-parse fingerprint; without it the
    store fingerprints now, after the parse, and a report rewritten in between
    is cached under its new fingerprint with the old frame (finding 11).
    """
    # ONE shared defensive copy for BOTH caches (round 3): the old code
    # stored two independent copies, tripling the resident bytes of every
    # load. A single copy keeps the tested guarantee that a caller
    # mutating the RETURNED frame in place cannot corrupt the caches,
    # while the TTL and mtime layers share one object (frames served from
    # cache are read-only by loader contract; mutating consumers copy).
    shared = result_df.copy()
    if issues:
        shared.attrs[_ISSUES_ATTR] = _IssueList(issues)
    with _cache_lock:
        _kraken_cache[cache_key] = (time.time(), shared)
    _store_mtime_cache(
        mtime_key,
        fingerprint_paths if fingerprint_paths is not None else [kraken_dir],
        shared,
        fingerprint=fingerprint,
    )
    return result_df


def _parse_kraken_data_uncached(
    main_dir: str,
    sample: Optional[str],
    cache_key: str,
    kraken_dir: str,
    mtime_key: str,
    fingerprint_paths: Optional[List[str]] = None,
    fingerprint: Optional[Tuple[float, int, int]] = None,
    issues: Optional[List[UnreadableReport]] = None,
) -> pd.DataFrame:
    """Parse Kraken2 reports without consulting any cache.

    ``issues``, if given, receives the reports this parse wanted to use and
    could not open or parse.

    Caller must hold the parse lock for ``cache_key`` and have already
    re-checked the mtime and TTL caches. ``fingerprint_paths`` must match the
    scope the caller used for its own cache lookup, and ``fingerprint`` is
    the value that lookup computed before any file was read. The function is
    internal; outside callers should use ``load_kraken_data``.
    """
    if fingerprint_paths is None:
        fingerprint_paths = _sample_fingerprint_paths(kraken_dir, sample)
    if not os.path.exists(kraken_dir):
        # DEBUG, not WARNING: a missing kraken2/ subdir is the normal state for
        # a freshly-configured results folder before the pipeline has run.
        # WARNING here produced terminal noise on every Configuration-tab
        # callback that touched the loader on a fresh outdir.
        logging.debug(f"Kraken2 directory not found: {kraken_dir}")
        return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)

    if sample is None or sample == "All Samples":
        kreport_files = _discover_all_sample_reports(kraken_dir)
        if not kreport_files:
            logging.warning(_diagnose_empty_kraken_dir(kraken_dir))
            return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)
        kreport_files = _dedup_reports_by_sample_batch(kreport_files)
        _ensure_frame_cache_capacity(len(kreport_files))

        # Accumulate reads/cumul_reads per taxid in a running dict, avoiding
        # pd.concat of all raw reports (O(unique_taxa) memory instead of
        # O(all_rows_across_files)). Round 3: the per-sample accumulation
        # cache makes the rebuild O(changed sample), not O(total files) --
        # a new batch used to re-accumulate every batch of every sample.
        # None means the segment precondition failed (interleaved sample
        # names in sort order) and the plain loop below is the answer.
        from nanometa_live.core.utils.report_accumulation import (
            aggregate_with_sample_cache,
        )
        seg_unreadable: List[Tuple[str, str]] = []
        cached = aggregate_with_sample_cache(
            kraken_dir, kreport_files, _report_sample_key,
            _parse_kraken2_report, _accumulate_kraken_df,
            is_transient=_served_from_fallback,
            is_unreadable=_unreadable_reason,
            unreadable=seg_unreadable,
        )
        # A sample held on its older tier because its cumulative report has
        # just appeared makes this union a stand-in for the poll (H6).
        transient_skip = _has_pending_cumulative(kraken_dir)
        if cached is not None:
            agg, ordered_taxids, segment_transient = cached
            transient_skip = transient_skip or segment_transient
            if issues is not None:
                issues.extend(
                    UnreadableReport(path=path, reason=reason,
                                     sample=_report_sample_key(path))
                    for path, reason in seg_unreadable)
        else:
            agg = {}
            ordered_taxids = []
            seen_taxids: set = set()
            for kreport_file in kreport_files:
                asked_at = time.time()
                df = _parse_kraken2_report(kreport_file)
                if df is None or df.empty:
                    if df is None and not _was_settled_at(kreport_file, asked_at):
                        # Inside the file-stability window: transient by
                        # definition (the file only has to age past it,
                        # which changes no mtime and thus no cache key).
                        # The reduced union must not be cached, or a
                        # completed run's last-written report stays
                        # missing from the aggregate forever (live find,
                        # 2026-08-26: barcode04 absent from the verdict).
                        transient_skip = True
                    elif df is None:
                        _collect_issue(kreport_file, issues)
                    continue
                if _served_from_fallback(kreport_file):
                    # Stand-in frame (see the per-sample branch): use it for
                    # this tick, never cache the union built from it.
                    transient_skip = True
                _accumulate_kraken_df(df, agg, ordered_taxids, seen_taxids)

        if not agg:
            return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)
        result_df = _aggregate_to_result_df(agg, ordered_taxids)
        if transient_skip:
            return result_df
        return _cache_and_return(result_df, cache_key, mtime_key, kraken_dir,
                                 fingerprint_paths, fingerprint, issues or ())

    # Specific sample - may have multiple batch files to combine.
    sample_files = _discover_sample_reports(kraken_dir, sample)
    if not sample_files:
        # Per-sample miss is DEBUG when the directory already holds reports for
        # *other* samples (the requested one simply has not landed yet during a
        # live run); WARNING when the directory is genuinely empty/unreadable.
        try:
            has_any_kreports = any(
                f.endswith(".kraken2.report.txt") for f in os.listdir(kraken_dir)
            )
        except OSError:
            has_any_kreports = False
        level = logging.DEBUG if has_any_kreports else logging.WARNING
        logging.log(level, _diagnose_empty_kraken_dir(kraken_dir, sample=sample))
        return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)

    # Parse files first; defer the per-taxid accumulation until we know more
    # than one report actually contributed. The single-report case -- the
    # common one for a per-sample cumulative report -- returns the parsed
    # frame directly and skips the accumulation pass entirely. The previous
    # code accumulated the first frame unconditionally and then discarded the
    # result when file_count == 1, an O(rows) pass wasted on every single-file
    # load (cProfile, 2026-06-05).
    parsed_frames: List[pd.DataFrame] = []
    _ensure_frame_cache_capacity(len(sample_files))
    # A tier fallback for a just-appeared cumulative report is a stand-in for
    # this poll only (round-4 audit, H6).
    transient_skip = _has_pending_cumulative(kraken_dir, sample)
    for sample_file in sample_files:
        asked_at = time.time()
        df = _parse_kraken2_report(sample_file)
        if df is None or df.empty:
            if df is None and not _was_settled_at(sample_file, asked_at):
                # Same rule as the aggregate branch above: a stability-gate
                # skip changes no mtime when it heals, so the reduced
                # result must not enter the mtime-keyed caches.
                transient_skip = True
            elif df is None:
                _collect_issue(sample_file, issues)
            continue
        if _served_from_fallback(sample_file):
            # A last-good stand-in is as transient as a skip: cached under
            # the new fingerprint it would be served until the next rewrite
            # (round-4 audit, H26/H28).
            transient_skip = True
        parsed_frames.append(df)

    if not parsed_frames:
        return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)
    if len(parsed_frames) == 1 and not transient_skip:
        # Single file: return its DataFrame directly (no aggregation needed).
        return _cache_and_return(parsed_frames[0], cache_key, mtime_key,
                                 kraken_dir, fingerprint_paths, fingerprint,
                                 issues or ())
    if len(parsed_frames) == 1:
        return parsed_frames[0]

    agg: Dict[int, List] = {}
    ordered_taxids: List[int] = []
    seen_taxids: set = set()
    for df in parsed_frames:
        _accumulate_kraken_df(df, agg, ordered_taxids, seen_taxids)
    result_df = _aggregate_to_result_df(agg, ordered_taxids)
    if transient_skip:
        return result_df
    return _cache_and_return(result_df, cache_key, mtime_key, kraken_dir,
                             fingerprint_paths, fingerprint, issues or ())


def load_kraken_latest_batch(main_dir: str, sample_name: str) -> pd.DataFrame:
    """Return the latest batch report for a single sample.

    Returns the highest-numbered batch file found under
    ``<sample>/batch_reports/`` or the top-level kraken2 directory, falling
    back to a standard per-sample report when no batch files exist.

    The same selection (highest-numbered batch) yields the intended
    "latest batch" semantics in both upstream layouts:

    * Legacy non-incremental: each batch is a cumulative snapshot, so the
      highest batch is the most recent total — equivalent to SeqKit's
      latest-batch view.
    * v1.5 incremental: each batch is a delta covering only that batch, so
      the highest batch is exactly the reads added since the previous batch.

    Cumulative reports are deliberately not consulted because they span
    all batches and would inflate counts relative to the latest-batch
    horizon used by SeqKit.

    Args:
        main_dir: Main nanometanf output directory
        sample_name: Sample barcode/name (not "All Samples")

    Returns:
        DataFrame with columns: %, cumul_reads, reads, rank, taxid, name.
        Empty DataFrame if no suitable file is found.
    """
    main_dir = resolve_analysis_directory(main_dir)
    kraken_dir = os.path.join(main_dir, "kraken2")
    batch_dir = os.path.join(kraken_dir, sample_name, "batch_reports")

    # Round 3: the winning path is memoized on the two candidate dirs'
    # mtimes (a new file bumps its directory's mtime on POSIX). Called per
    # sample per poll, the globs below enumerated every batch file with
    # two regex passes each -- 28,800 paths per poll at 96x300 -- for a
    # selection that only changes when a directory does.
    memo_key = (main_dir, sample_name)
    dir_state = tuple(
        _safe_mtime_ns(p) for p in (kraken_dir, batch_dir)
    )
    with _latest_batch_memo_lock:
        hit = _latest_batch_memo.get(memo_key)
    if hit is not None and hit[0] == dir_state:
        latest_path = hit[1]
        if latest_path is not None:
            df = _parse_kraken2_report(latest_path)
            # An unreadable winner is unmeasured this poll (see below); a
            # vanished one changes its directory's mtime and misses the memo.
            return df if df is not None else pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)
        # Memoized "no batch files": the standard-report fallback below is
        # reached via an empty candidate set.
        candidate_batches = []
    else:
        # 1. Collect candidate batch files and pick the highest-numbered one.
        candidate_batches = []
        for ext_pattern in (
            f"{sample_name}_batch*.kraken2.report.txt",
        ):
            candidate_batches.extend(
                glob.glob(os.path.join(kraken_dir, ext_pattern)))

        # v1.5 layout: batch_reports/ inside per-sample subdirectory
        if os.path.isdir(batch_dir):
            candidate_batches.extend(
                glob.glob(os.path.join(batch_dir, "*.kraken2.report.txt"))
            )

    if candidate_batches:
        candidate_batches = _deduplicate_batch_files(candidate_batches)
        _batch_num_re = re.compile(r"batch[_\-]?(\d+)", re.IGNORECASE)

        def _extract_num(fp: str) -> int:
            m = _batch_num_re.search(os.path.basename(fp))
            return int(m.group(1)) if m else -1

        latest = max(candidate_batches, key=_extract_num)
        logging.debug("Latest batch file for %s: %s", sample_name, latest)
        with _latest_batch_memo_lock:
            _latest_batch_memo[memo_key] = (dir_state, latest)
        df = _parse_kraken2_report(latest)
        if df is None:
            # The winner exists but cannot be read this poll (inside its
            # stability window, or corrupt). Falling through to the
            # standard report served a different horizon as "latest batch"
            # -- in the incremental layout that file is the per-sample
            # placeholder or the whole-sample total (audit 2026-11-06, 37).
            # Unmeasured is the honest answer; the next poll retries.
            logging.debug("Latest batch file for %s unreadable this poll: %s",
                          sample_name, latest)
            return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)
        return df
    elif hit is None or hit[0] != dir_state:
        # Remember that this dir state has no batch files, so the fallback
        # path below is also glob-free on the next poll.
        with _latest_batch_memo_lock:
            _latest_batch_memo[memo_key] = (dir_state, None)

    # 2. Fall back to standard (non-cumulative) report when no batch files exist.
    for ext in (
        f"{sample_name}.kraken2.report.txt",
    ):
        for candidate in (
            os.path.join(kraken_dir, ext),
            os.path.join(kraken_dir, sample_name, ext),
        ):
            if os.path.exists(candidate):
                df = _parse_kraken2_report(candidate)
                if df is not None:
                    logging.debug(
                        "Using standard report as latest-batch for %s: %s",
                        sample_name,
                        candidate,
                    )
                    return df

    logging.debug(
        "No latest-batch report found for sample %s in %s", sample_name, kraken_dir
    )
    return pd.DataFrame(columns=KRAKEN2_EXPECTED_COLUMNS)


def latest_batch_equals_cumulative(main_dir: str, sample_name: str) -> bool:
    """True when a sample's latest-batch horizon is identical to its cumulative.

    This holds only when the sample has **neither** per-batch reports **nor** a
    cumulative report: in that case both ``load_kraken_data`` (step 2 of
    ``_discover_sample_reports``) and ``load_kraken_latest_batch`` (its standard
    fallback) resolve to the very same ``<sample>.kraken2.report.txt``, so they
    return identical data. A caller that needs both horizons can then reuse the
    cumulative frame instead of parsing the same file twice -- the common
    batch-mode case in ``get_sample_statistics_summary``.

    Returns ``False`` whenever a cumulative report or any batch report exists,
    because then the two horizons can legitimately differ and must be loaded
    independently. The check is glob/stat-only (no parsing), so it is far
    cheaper than the redundant parse it guards.
    """
    main_dir = resolve_analysis_directory(main_dir)
    kraken_dir = os.path.join(main_dir, "kraken2")

    # A cumulative report means load_kraken_data used it (not the standard
    # report), so the latest-batch fallback is not guaranteed to match.
    for cumul in (
        os.path.join(kraken_dir, f"{sample_name}.cumulative.kraken2.report.txt"),
        os.path.join(kraken_dir, sample_name, f"{sample_name}.cumulative.kraken2.report.txt"),
    ):
        if os.path.exists(cumul):
            return False

    # Any per-batch report means a distinct latest-batch horizon exists.
    return not _has_batch_report_in(kraken_dir, sample_name)


def has_batch_report(main_dir: str, sample_name: str) -> bool:
    """True when a per-batch report of the sample is on disk.

    A flat ``kraken2/<sample>_batchN`` snapshot or a file under
    ``kraken2/<sample>/batch_reports/``: the candidates
    ``load_kraken_latest_batch`` chooses from. Glob and stat only; no file
    is opened, so an unreadable report counts as present.
    """
    return _has_batch_report_in(
        os.path.join(resolve_analysis_directory(main_dir), "kraken2"),
        sample_name)


def _has_batch_report_in(kraken_dir: str, sample_name: str) -> bool:
    if glob.glob(os.path.join(kraken_dir, f"{sample_name}_batch*.kraken2.report.txt")):
        return True
    batch_dir = os.path.join(kraken_dir, sample_name, "batch_reports")
    return os.path.isdir(batch_dir) and bool(glob.glob(
        os.path.join(batch_dir, "*.kraken2.report.txt")))


def describe_kraken_scan_locations(main_dir: str) -> Dict[str, object]:
    """Return a structured description of where the Kraken2 loader looks.

    Used by the Analyze-error toast to tell the operator the absolute
    path the loader scanned and the glob patterns it tried, so a
    'Kraken2 reports not found' message can be diagnosed without
    reading the source. The patterns mirror the priority order in
    ``_parse_kraken_data_uncached``.

    Returns a dict with keys:
      - ``kraken_dir``: absolute path scanned (or expected, if absent).
      - ``exists``: True iff ``kraken_dir`` is a directory on disk.
      - ``patterns``: ordered list of glob patterns the loader tries.
    """
    resolved = resolve_analysis_directory(main_dir) if main_dir else ""
    kraken_dir = (
        os.path.abspath(os.path.join(resolved, "kraken2")) if resolved else ""
    )
    return {
        "kraken_dir": kraken_dir,
        "exists": bool(kraken_dir) and os.path.isdir(kraken_dir),
        "patterns": [
            "*.cumulative.kraken2.report.txt",
            "*.kraken2.report.txt",
        ],
    }
