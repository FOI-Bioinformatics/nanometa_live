"""
Shared caching and file-stability utilities for data loaders.

This module provides thread-safe caching infrastructure and file-stability
checks used by the category-specific loader modules (classification, QC,
validation).
"""

import fnmatch
import glob
import hashlib
import logging
import os
import sys
import threading
import time
import pandas as pd
from typing import Any, Dict, List, Optional, Set, Tuple

from nanometa_live.core.utils.sample_detector import (
    get_available_samples,
    resolve_analysis_directory
)


# Results subdirectories whose contents drive GUI refreshes. This is the
# single watch list shared by check_data_freshness (the results-fingerprint
# store) and first-batch detection (app/utils/first_batch.py); the two had
# drifted apart, and neither watched canonical/ although the loaders read it
# before any cache (2026-08-17 audit, finding C6).
RESULTS_WATCHED_SUBDIRS = (
    "kraken2",
    "fastp",
    "seqkit",
    "validation",
    "taxpasta",
    "canonical",
    "on_demand_validation",
)

# Cache configuration
CACHE_TTL_SECONDS = 30  # Time-to-live for cached data
# Floor for the cache caps; raised dynamically by set_cache_capacity() from
# the detected sample count. A fixed cap of 100 against ~300 live keys at 96
# barcodes (kraken/seqkit/fastp per sample plus aggregates) evicted two
# thirds of the cache on every cleanup pass, turning every cached per-tick
# path periodically cold (round-2 audit, 2026-08-22).
CACHE_MAX_ENTRIES = 100
CACHE_CLEANUP_INTERVAL_SECONDS = 60  # Run cleanup every 60 seconds


def set_cache_capacity(n_samples: int) -> None:
    """Size the loader caches to hold every live key for ``n_samples``.

    ~3 per-loader keys per sample (kraken/seqkit/fastp) plus aggregates and
    headroom; the per-file report-frame LRU is sized for ~20 batches per
    barcode. Monotonic within a process: a transient short detection (e.g.
    mid-rewrite) must not collapse the cap under a fuller population seen
    earlier. Idempotent and cheap; called from sample detection whenever
    the count changes.
    """
    global CACHE_MAX_ENTRIES
    CACHE_MAX_ENTRIES = max(CACHE_MAX_ENTRIES, 100, 4 * n_samples + 50)
    from nanometa_live.core.utils import classification_loaders
    classification_loaders._REPORT_FRAME_CACHE_MAX = max(
        classification_loaders._REPORT_FRAME_CACHE_MAX, 512, 24 * n_samples)

# File stability configuration (for real-time mode)
FILE_STABILITY_CHECK_INTERVAL_MS = 200  # Wait time between size checks
FILE_STABILITY_MIN_SIZE_BYTES = 10  # Minimum file size to consider valid

# Module-level cache storage -- protected by _cache_lock for thread safety.
# Dash/Flask runs callbacks concurrently in multiple threads, so all reads
# and writes to these shared dicts must be serialized.
_cache_lock = threading.Lock()
_kraken_cache: Dict[str, Tuple[float, pd.DataFrame]] = {}
_fastp_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_last_cache_cleanup: float = 0.0  # Track last cleanup time

# File mtime/size cache: maps cache_key -> (path_fingerprint, epoch, result).
# Used for O(stat) freshness checks instead of O(parse).
_file_mtimes: Dict[str, Tuple[Tuple[float, int, int], int, Any]] = {}
# Last freshness fingerprint for change detection
_last_freshness_fingerprint: str = ""

# Monotonic counter bumped by check_data_freshness whenever the results tree
# changes. It is the authority for "has anything at all changed since the
# last poll", and lets _check_mtime_cache answer a repeat lookup within the
# same poll without touching the filesystem.
#
# A single poll issues roughly 3N + 8 load_kraken_data calls (the dashboard
# per-sample loop, the pathogen attribution loop, and the QC summary loop
# each walk every sample). Before the epoch check, each of those calls paid
# its own directory fingerprint walk even on a cache hit, which is what made
# a quiet 24-sample poll cost ~74k stat() calls.
#
# Epoch 0 means check_data_freshness has never run in this process. Callers
# that never poll -- tests, the CLI, one-shot report generation -- stay on
# the unconditional path-fingerprint check, so the shortcut cannot serve
# them stale data.
_freshness_epoch: int = 0


class _WalkSnapshot:
    """What the freshness walk saw, for the fingerprints of the same epoch.

    ``check_data_freshness`` stats every file of the watched folders. On a
    tick after a change, the per-sample mtime-cache entries then fingerprint
    their own folders again (``_get_path_fingerprint``), which at 96 samples
    of 60 batches was about 17,000 more ``stat`` calls and about 170 ms of a
    384 ms hub tick, for a change in one sample. The walk therefore keeps,
    per folder, the newest mtime, the summed size and the file count of the
    files directly in it, and the stats of the files directly in each
    watched folder; a fingerprint of a path the snapshot covers is assembled
    from it, with the values a fresh walk would give at the moment of the
    snapshot. A file changed after the snapshot is seen by the next walk,
    which moves the epoch: the snapshot belongs to one epoch and is used only
    while that epoch holds, like the epoch's own shortcut.
    """

    __slots__ = ("epoch", "roots", "dirs", "files", "names", "children",
                 "_subtree")

    def __init__(self) -> None:
        self.epoch = -1
        self.roots: Set[str] = set()
        # folder -> [newest mtime, summed size, file count] of its own files
        self.dirs: Dict[str, List[float]] = {}
        # file directly in a watched folder -> (mtime, size)
        self.files: Dict[str, Tuple[float, int]] = {}
        # folder -> names of the entries in it that are not folders
        self.names: Dict[str, List[str]] = {}
        # folder -> (name, is a link) of each subfolder
        self.children: Dict[str, List[Tuple[str, bool]]] = {}
        self._subtree: Optional[Dict[str, Tuple[float, int, int]]] = None

    def covers(self, path: str) -> bool:
        return any(path == r or path.startswith(r + os.sep) for r in self.roots)

    def subtree(self, folder: str) -> Optional[Tuple[float, int, int]]:
        """(newest mtime, size, count) of every file under ``folder``."""
        if self._subtree is None:
            agg: Dict[str, List[float]] = {}
            for d, (mt, size, count) in self.dirs.items():
                cur = d
                while True:
                    a = agg.get(cur)
                    if a is None:
                        agg[cur] = [mt, size, count]
                    else:
                        if mt > a[0]:
                            a[0] = mt
                        a[1] += size
                        a[2] += count
                    if cur in self.roots:
                        break
                    parent = os.path.dirname(cur)
                    if parent == cur:
                        break
                    cur = parent
            self._subtree = {k: (v[0], int(v[1]), int(v[2])) for k, v in agg.items()}
        return self._subtree.get(folder)


_walk_snapshot: Optional[_WalkSnapshot] = None

# Per-key parse locks. Concurrent callbacks that all miss the mtime cache
# at the same instant (because kraken2/ mtime advanced since their last
# read) would otherwise each start a full re-parse, despite a shared
# in-process cache existing. The per-key lock makes the parse path
# single-writer for any given (main_dir, sample) so the second-through-
# Nth caller waits ~ms then takes the cached result rather than redoing
# the work in parallel. Closes the P0-G01 thundering-herd race flagged
# in audit-2026-04-28-throughput-gui.md.
_parse_locks: Dict[str, threading.Lock] = {}
_parse_locks_lock = threading.Lock()


def _get_parse_lock(cache_key: str) -> threading.Lock:
    """Return (creating if needed) a Lock dedicated to one cache key.

    Thread-safe: the registry is itself protected by a guard lock, but
    the returned per-key lock is the one held during the actual parse
    so concurrent keys do not serialize against each other.
    """
    with _parse_locks_lock:
        lock = _parse_locks.get(cache_key)
        if lock is None:
            lock = threading.Lock()
            _parse_locks[cache_key] = lock
        return lock


def _stability_window_seconds(wait_ms: int = FILE_STABILITY_CHECK_INTERVAL_MS) -> float:
    """Age below which a file counts as possibly mid-write (see below).

    Shared by ``_is_file_stable`` and ``check_data_freshness`` so the
    fingerprint's settling marker covers exactly the files the loaders skip.
    """
    return max(wait_ms / 1000.0, 1.0)


def _in_worker_process() -> bool:
    """Is this a background-callback worker and not the app process?

    Dash runs each background callback in a ``multiprocess`` child. A worker
    is short-lived and starts with empty module state, so anything throttled
    "once per file" in the loaders is repeated by every worker that meets
    the file. ``multiprocess`` is looked up, not imported: the command-line
    tools use the loaders without it, and there the answer is no.
    """
    multiprocess = sys.modules.get("multiprocess")
    if multiprocess is None:
        return False
    try:
        return multiprocess.parent_process() is not None
    except Exception:
        return False


def _is_file_settled(filepath: str, wait_ms: int = FILE_STABILITY_CHECK_INTERVAL_MS) -> bool:
    """Has the file been left alone for the stability window, whatever its size?

    ``_is_file_stable`` also demands ``FILE_STABILITY_MIN_SIZE_BYTES``, so a
    report cut off by a full disk read as "still being written" for ever. A
    loader that must tell "mid-write" from "finished and unusable" asks this:
    a writer creates a file before it fills it, and a file nobody has touched
    for the window is as complete as it is going to get.
    """
    return _was_settled_at(filepath, time.time(), wait_ms)


def _was_settled_at(filepath: str, when: float,
                    wait_ms: int = FILE_STABILITY_CHECK_INTERVAL_MS) -> bool:
    """``_is_file_settled`` as of the clock reading ``when``.

    For a caller that must judge a parser's "skipped, still being written"
    after the fact: it reads the clock BEFORE the parse and asks here
    afterwards. Asking the current time instead lets a report cross the
    window between the parser's read and the caller's, and the caller then
    takes a skipped report for a final miss and caches the result without
    it. A report settled before the parse is still settled during it.
    """
    try:
        age_seconds = when - os.stat(filepath).st_mtime
    except OSError:
        return False
    return age_seconds >= _stability_window_seconds(wait_ms)


def _is_file_stable(filepath: str, wait_ms: int = FILE_STABILITY_CHECK_INTERVAL_MS) -> bool:
    """
    Check if a file is stable (not currently being written to).

    In real-time mode, Nextflow may still be writing to files when the dashboard
    polls for updates. This function checks whether the file's modification time
    is older than a threshold, indicating the write operation has completed.
    This avoids blocking the callback thread with sleep calls.

    Args:
        filepath: Path to the file to check
        wait_ms: Age threshold in milliseconds. NOTE the floor below: the
            effective threshold is ``max(wait_ms/1000, 1.0)``, so the
            default 200 ms constant is dead and the REAL window is 1 second.
            Documented rather than changed (round-3 audit): shrinking the
            window loosens the mid-write guard, which is not a change to
            make quietly.

    Returns:
        True if file exists, has content, and mtime is sufficiently old; False otherwise
    """
    try:
        stat_result = os.stat(filepath)

        # File must have minimum content
        if stat_result.st_size < FILE_STABILITY_MIN_SIZE_BYTES:
            logging.debug(f"File too small ({stat_result.st_size} bytes), may be incomplete: {filepath}")
            return False

        # File is stable if its mtime is older than the threshold
        age_seconds = time.time() - stat_result.st_mtime
        threshold_seconds = _stability_window_seconds(wait_ms)

        if age_seconds < threshold_seconds:
            logging.debug(f"File modified {age_seconds:.2f}s ago, may still be written: {filepath}")
            return False

        return True

    except OSError as e:
        logging.warning(f"Error checking file stability for {filepath}: {e}")
        return False


def _get_cache_key(main_dir: str, sample: Optional[str]) -> str:
    """Generate a cache key from main_dir and sample."""
    sample_key = sample if sample else "All Samples"
    return f"{main_dir}:{sample_key}"


def _is_cache_valid(cache_time: float) -> bool:
    """Check if cached data is still valid based on TTL."""
    return (time.time() - cache_time) < CACHE_TTL_SECONDS


def _cleanup_stale_cache_entries():
    """
    Remove stale entries from caches to prevent memory leaks.

    This function is called periodically to remove expired entries.
    It also enforces a maximum cache size by removing oldest entries.

    Caller must hold _cache_lock.
    """
    global _last_cache_cleanup

    current_time = time.time()

    # Only run cleanup if enough time has passed
    if (current_time - _last_cache_cleanup) < CACHE_CLEANUP_INTERVAL_SECONDS:
        return

    _last_cache_cleanup = current_time

    # Clean Kraken cache
    stale_keys = [
        key for key, (cache_time, _) in _kraken_cache.items()
        if not _is_cache_valid(cache_time)
    ]
    for key in stale_keys:
        del _kraken_cache[key]

    # If still too many entries, remove oldest
    if len(_kraken_cache) > CACHE_MAX_ENTRIES:
        sorted_entries = sorted(_kraken_cache.items(), key=lambda x: x[1][0])
        entries_to_remove = len(_kraken_cache) - CACHE_MAX_ENTRIES
        for key, _ in sorted_entries[:entries_to_remove]:
            del _kraken_cache[key]

    # Clean FASTP cache
    stale_keys = [
        key for key, (cache_time, _) in _fastp_cache.items()
        if not _is_cache_valid(cache_time)
    ]
    for key in stale_keys:
        del _fastp_cache[key]

    # If still too many entries, remove oldest
    if len(_fastp_cache) > CACHE_MAX_ENTRIES:
        sorted_entries = sorted(_fastp_cache.items(), key=lambda x: x[1][0])
        entries_to_remove = len(_fastp_cache) - CACHE_MAX_ENTRIES
        for key, _ in sorted_entries[:entries_to_remove]:
            del _fastp_cache[key]

    # Clean mtime cache (enforce max size)
    if len(_file_mtimes) > CACHE_MAX_ENTRIES:
        # Remove entries with oldest cached results (no TTL, just cap size)
        sorted_entries = sorted(_file_mtimes.items(), key=lambda x: x[1][0])
        entries_to_remove = len(_file_mtimes) - CACHE_MAX_ENTRIES
        for key, _ in sorted_entries[:entries_to_remove]:
            del _file_mtimes[key]
        removed_mtime = entries_to_remove
    else:
        removed_mtime = 0

    total_removed = len(stale_keys) + removed_mtime
    if total_removed:
        logging.debug(f"Cache cleanup: removed {total_removed} stale entries")


def clear_data_cache():
    """Clear all cached data. Call when data is expected to have changed."""
    global _walk_snapshot
    with _cache_lock:
        _kraken_cache.clear()
        _fastp_cache.clear()
        _file_mtimes.clear()
        _walk_snapshot = None


def clear_all_loader_caches():
    """Reset every cache layer that could carry one run's data into the next.

    Called when the boundary between two runs is crossed: on Archive (the
    prior results just left the output directory) and on pipeline start.
    Without this, the TTL cache, the per-key mtime cache, the parsed-frame
    cache, the sample-detector cache and the alert history all survive into
    the next run inside the same process -- the loaders are module-global
    state, so "new run" is invisible to them unless someone says so.

    Imports are local to avoid cycles: classification_loaders and
    sample_detector both import from this module.
    """
    from nanometa_live.core.utils.alert_engine import get_alert_engine
    from nanometa_live.core.utils.classification_loaders import (
        clear_report_frame_cache,
    )
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from nanometa_live.core.utils import staleness

    from nanometa_live.core.utils.seqkit_batch_cache import (
        clear_seqkit_batch_cache,
    )

    clear_data_cache()
    clear_report_frame_cache()
    invalidate_sample_cache()
    get_alert_engine().clear_alerts()
    # Round 3: staleness is per-run bookkeeping -- a new run's samples must
    # not inherit the previous run's "serving stale data" flags -- and the
    # seqkit per-batch frames belong to the run that wrote them.
    from nanometa_live.core.parsers.blast_validation_parser import (
        reset_validation_parsers,
    )

    staleness.clear()
    clear_seqkit_batch_cache()
    # Chopper's per-batch counts belong to the run that wrote them.
    from nanometa_live.core.utils.chopper_counts import clear_chopper_counts_cache

    clear_chopper_counts_cache()
    _clear_run_memos()
    # Parser singletons carry per-run result caches; a run switch must not
    # let the previous run's validation answer the new one's first tick.
    reset_validation_parsers()
    with _parse_locks_lock:
        _parse_locks.clear()


def _clear_run_memos():
    """The memos of the pages and the loaders that read whole folders, each
    belonging to the run that wrote its files (``clear_all_loader_caches``).
    Imports are local: several live in app/ and viewmodels/, beside their
    consumers."""
    # The batch-progress memo is keyed on the chunk plan and the per-batch
    # report directories of the run that wrote them; a new run into the same
    # output directory replaces both. Imported here (app from core) because
    # the memo lives beside its only consumers, the three per-tick callbacks.
    from nanometa_live.app.utils.batch_progress import clear_batch_progress_memo
    from nanometa_live.core.watchlist.broad_taxa import clear_norm_cache

    clear_norm_cache()
    clear_batch_progress_memo()
    # Same reason: the freshness map is keyed on the results fingerprint,
    # which a new run into the same directory can repeat while empty.
    from nanometa_live.app.utils.freshness import clear_freshness_memo
    clear_freshness_memo()
    # Per-sample organism rows are keyed on frame identity and would not be
    # served for a new run's frames, but they belong to the run that wrote
    # them and are dropped here with the frames themselves.
    from nanometa_live.app.utils.organisms_memo import clear_sample_organisms
    clear_sample_organisms()
    # The general alerts are computed once per (results folder, epoch); the
    # list belongs to the run whose tree it was computed from, and the alert
    # history it advanced is cleared by clear_all_loader_caches before this.
    from nanometa_live.viewmodels.notices import clear_notices_memo
    clear_notices_memo()
    # So does the sample table, built once per (results folder, epoch).
    from nanometa_live.viewmodels.dashboard import clear_sample_table_memo
    clear_sample_table_memo()
    # And the QC tab's Sample Breakdown table, built once per (folder, epoch).
    from nanometa_live.viewmodels.qc_table import clear_qc_table_memo
    clear_qc_table_memo()
    # And the QC tab's processing charts, built once per (folder, epoch).
    from nanometa_live.viewmodels.qc_charts import clear_qc_charts_memo
    clear_qc_charts_memo()
    # And the Taxonomy views, built once per (folder, epoch, sample, settings, ...).
    from nanometa_live.viewmodels.taxonomy import clear_taxonomy_memo
    clear_taxonomy_memo()
    # And the counts of the real-time batch snapshots the QC view reads.
    from nanometa_live.viewmodels.qc_inputs import clear_processed_files_memo
    clear_processed_files_memo()
    # And the Validation views and the batch-id lists of the batch folders.
    from nanometa_live.viewmodels.validation import clear_validation_memo
    clear_validation_memo()
    # And the parsed per-read BLAST files of the Validation detail.
    from nanometa_live.viewmodels.validation_reads import clear_reads_memo
    clear_reads_memo()
    # And the numbers derived from the PAFs of the coverage detail.
    from nanometa_live.viewmodels.validation_coverage_detail import (
        clear_coverage_detail_memo,
    )
    clear_coverage_detail_memo()
    # And the Consensus views.
    from nanometa_live.viewmodels.validation_consensus import clear_consensus_memo
    clear_consensus_memo()
    # And the Configuration view's scan of the input folder.
    from nanometa_live.viewmodels.configuration import clear_configuration_memo
    clear_configuration_memo()
    # And the Deployment page's bundle size estimates.
    from nanometa_live.viewmodels.deployment import clear_estimate_memo
    clear_estimate_memo()
    # And the parsed acknowledgement log of the run's logs/ folder.
    from nanometa_live.core.workflow.acknowledgements import clear_ack_log_memo
    clear_ack_log_memo()
    # And the parsed record of the checks made on demand, beside its run.
    from nanometa_live.core.workflow.on_demand_helpers import clear_checks_memo
    clear_checks_memo()
    # The taxpasta profiles' rows belong to the run that wrote them.
    from nanometa_live.core.utils.taxpasta_loader import clear_taxpasta_cache
    clear_taxpasta_cache()


_saturation_warned: set = set()


def _saturated_mtime(observed_mtime: float, label: str) -> float:
    """Fold the TTL time-bucket into a SATURATED fingerprint component.

    Past ``_MAX_FINGERPRINT_FILES`` the walk stops stat'ing, so an in-place
    rewrite of a late file changes nothing the fingerprint can see -- the
    old behaviour froze it INDEFINITELY. Returning the current TTL bucket
    (wall time rounded down to ``CACHE_TTL_SECONDS``) instead makes every
    saturated fingerprint roll over once per TTL, degrading both cache
    layers to periodic re-validation: honest, bounded staleness. Warned
    once per path so a permanently oversized tree is visible in the log.
    """
    if label not in _saturation_warned:
        _saturation_warned.add(label)
        logging.warning(
            "Fingerprint saturated at %d files for %s -- freshness "
            "detection degrades to a %ss refresh interval for this path. "
            "Raise NANOMETA_MAX_FINGERPRINT_FILES to restore exact "
            "detection.", _MAX_FINGERPRINT_FILES, label, CACHE_TTL_SECONDS,
        )
    bucket = float(int(time.time() / CACHE_TTL_SECONDS) * CACHE_TTL_SECONDS)
    return max(observed_mtime, bucket)


def _get_dir_latest_mtime(directory: str,
                          record: Optional[_WalkSnapshot] = None
                          ) -> Tuple[float, int]:
    """Return (latest mtime, file count) among files in a directory (recursive).

    Walks the entire tree, stat'ing the first ``_MAX_FINGERPRINT_FILES`` files
    for their mtime. The recursive walk is required so the freshness
    fingerprint advances when files land in nested subdirectories such as the
    real-time Kraken2 layout (``kraken2/<sample>/batch_reports/*``); a
    non-recursive scandir of ``kraken2/`` finds no direct files there and the
    fingerprint would otherwise lock in a constant value, leaving fingerprint-
    gated callbacks permanently stale.

    Files past the stat cap are still COUNTED (no stat, so it stays cheap) --
    genuinely mirroring ``_get_path_fingerprint``. The earlier hard return at
    the cap abandoned the walk entirely, so on a tree exceeding the cap in one
    watched subdir a new file could fail to bump the freshness epoch, and
    every per-key mtime-cache entry then took the epoch fast-path forever:
    indefinite staleness, not a one-poll delay.
    """
    latest = 0.0
    files_seen = 0
    cap = _MAX_FINGERPRINT_FILES
    # os.scandir rather than os.walk: the entries carry their path and type,
    # so a file costs its one stat and no path join (the walk runs on every
    # hub tick; at 96 samples of 60 batches os.walk's own work was about
    # half of its 92 ms). Same visit as os.walk(directory) without
    # followlinks: a folder's files, then its subfolders in listing order,
    # a link to a folder not entered, an unreadable folder skipped.
    stack = [directory]
    try:
        while stack:
            root = stack.pop()
            try:
                with os.scandir(root) as it:
                    entries = list(it)
            except OSError:
                if root == directory:
                    raise
                continue
            own = [0.0, 0, 0] if record is not None else None
            names: List[str] = []
            children: List[Tuple[str, bool]] = []
            subdirs = []
            for entry in entries:
                try:
                    is_dir = entry.is_dir()
                except OSError:
                    is_dir = False
                if is_dir:
                    try:
                        link = entry.is_symlink()
                    except OSError:
                        continue
                    children.append((entry.name, link))
                    if not link:
                        subdirs.append(entry.path)
                    continue
                names.append(entry.name)
                files_seen += 1
                if files_seen > cap:
                    continue
                if own is not None:
                    own[2] += 1
                try:
                    st = entry.stat()
                except OSError:
                    continue
                mt = st.st_mtime
                if mt > latest:
                    latest = mt
                if own is not None:
                    if mt > own[0]:
                        own[0] = mt
                    own[1] += st.st_size
                    if root == directory:
                        record.files[entry.path] = (mt, st.st_size)
            if own is not None:
                record.dirs[root] = own
                record.names[root] = names
                record.children[root] = children
            stack.extend(reversed(subdirs))
    except FileNotFoundError:
        pass
    except OSError as e:
        # A walk failure here is how a vanished/unreadable results volume
        # first shows up. Warn once per directory (the verdict banner's
        # results_dir_lost state carries the operator-facing message).
        if directory not in _saturation_warned:
            _saturation_warned.add(directory)
            logging.warning("Cannot walk %s: %s", directory, e)
    if files_seen > _MAX_FINGERPRINT_FILES:
        latest = _saturated_mtime(latest, directory)
    return latest, files_seen


def _get_path_fingerprint(paths: List[str]) -> Tuple[float, int, int]:
    """
    Compute a (max_mtime, total_size, file_count) fingerprint for a list of paths.

    For directories, walks the entire tree and records the latest file mtime
    plus the running total size. ``stat`` is called on the first
    ``_MAX_FINGERPRINT_FILES`` files to bound I/O on large outdirs; files past
    that cap still increment ``file_count`` so newly-added files past the cap
    advance the fingerprint and invalidate the loader cache. Without the count
    component the fingerprint would silently plateau on million-file outdirs
    and the GUI would render stale data.

    The recursive walk is required so the fingerprint advances when files land
    in nested subdirectories such as the v1.5 incremental Kraken2 layout
    (``kraken2/<sample>/batch_reports/*``); a non-recursive scandir of
    ``kraken2/`` finds no direct files there and the cache would otherwise
    lock in an empty result.

    For regular files, uses their individual stat values.
    """
    snap = _walk_snapshot
    if snap is not None and _freshness_epoch and snap.epoch == _freshness_epoch:
        from_snapshot = _fingerprint_from_snapshot(snap, paths)
        if from_snapshot is not None:
            return from_snapshot
    combined_mtime = 0.0
    combined_size = 0
    file_count = 0
    files_stat = 0
    for fp in paths:
        try:
            st = os.stat(fp)
        except OSError:
            continue
        if os.path.isdir(fp):
            # Walk the tree so files in nested subdirectories advance the
            # fingerprint. stat() is bounded by _MAX_FINGERPRINT_FILES for
            # latency; the bare count walk continues past the cap so newly
            # added files still bump the fingerprint via file_count.
            try:
                for root, _dirs, files in os.walk(fp):
                    for name in files:
                        file_count += 1
                        if files_stat >= _MAX_FINGERPRINT_FILES:
                            continue
                        try:
                            est = os.stat(os.path.join(root, name))
                        except OSError:
                            continue
                        if est.st_mtime > combined_mtime:
                            combined_mtime = est.st_mtime
                        combined_size += est.st_size
                        files_stat += 1
            except OSError:
                pass
        else:
            file_count += 1
            if st.st_mtime > combined_mtime:
                combined_mtime = st.st_mtime
            combined_size += st.st_size
    if file_count > files_stat and files_stat >= _MAX_FINGERPRINT_FILES:
        combined_mtime = _saturated_mtime(
            combined_mtime, paths[0] if paths else "?")
    return (combined_mtime, combined_size, file_count)


def _current_snapshot() -> Optional[_WalkSnapshot]:
    snap = _walk_snapshot
    if snap is not None and _freshness_epoch and snap.epoch == _freshness_epoch:
        return snap
    return None


def glob_dir(folder: str, pattern: str) -> List[str]:
    """``glob.glob(os.path.join(folder, pattern))`` for a pattern without a
    folder part, answered from the freshness walk's listing of ``folder``
    when the current epoch's snapshot holds one (no system call), else by
    ``glob``. As ``glob``: names starting with a dot match only a pattern
    starting with one; the answer is in listing order. Unlike ``glob``, a
    folder matching the pattern is not returned (the callers ask for report
    files)."""
    snap = _current_snapshot()
    if snap is not None:
        listed = snap.names.get(os.path.normpath(folder))
        if listed is not None:
            hidden_ok = pattern.startswith(".")
            matched = fnmatch.filter(listed, pattern)
            return [os.path.join(folder, n) for n in matched
                    if hidden_ok or not n.startswith(".")]
    return glob.glob(os.path.join(folder, pattern))


def subfolders(folder: str) -> Optional[List[str]]:
    """The subfolders of ``folder`` (links to folders included, as
    ``os.path.isdir`` counts them) from the current epoch's snapshot, or
    None when the snapshot has no listing of it."""
    snap = _current_snapshot()
    if snap is None:
        return None
    listed = snap.children.get(os.path.normpath(folder))
    if listed is None:
        return None
    return [os.path.join(folder, n) for n, _link in listed]


def _fingerprint_from_snapshot(snap: _WalkSnapshot,
                               paths: List[str]) -> Optional[Tuple[float, int, int]]:
    """``_get_path_fingerprint`` of ``paths`` from the walk's snapshot, or
    None when a path is outside the snapshot (the caller then stats).

    A folder is in the snapshot when the walk listed it; a file when it sits
    directly in a watched folder. A path inside a watched folder that the
    walk did not list does not exist, as the walk saw it: it adds nothing,
    as a missing path adds nothing to a stat-based fingerprint.
    """
    mtime = 0.0
    size = 0
    count = 0
    for raw in paths:
        fp = os.path.normpath(raw)
        if not snap.covers(fp):
            return None
        agg = snap.subtree(fp) if fp in snap.dirs else None
        if agg is not None:
            if agg[2] > _MAX_FINGERPRINT_FILES:
                return None
            if agg[0] > mtime:
                mtime = agg[0]
            size += agg[1]
            count += agg[2]
            continue
        hit = snap.files.get(fp)
        if hit is not None:
            count += 1
            if hit[0] > mtime:
                mtime = hit[0]
            size += hit[1]
            continue
        if os.path.dirname(fp) not in snap.roots:
            # A file deeper down: the snapshot keeps folder sums only.
            return None
    return (mtime, size, count)


# Cap the number of files stat()-ed per fingerprint computation. The walk
# itself continues past the cap so newly-added files still advance the
# fingerprint via file_count, but the per-file stat() cost is bounded.
# Override at runtime by exporting NANOMETA_MAX_FINGERPRINT_FILES (integer).
# Default sized for a typical PromethION run (24 barcodes x ~100 batches x
# a handful of intermediate files each); raise for outdirs that warehouse
# multiple historical runs in the same tree.
_MAX_FINGERPRINT_FILES = int(
    os.environ.get("NANOMETA_MAX_FINGERPRINT_FILES", "50000")
)


def _check_mtime_cache(
    cache_key: str,
    paths: List[str],
) -> Optional[Any]:
    """
    Check if any of the given paths have changed since the last cached result.

    Compares current mtime and size against stored values. If unchanged,
    returns the cached result without reparsing. Returns None on cache miss
    or when data has changed.

    Two levels of validation, cheapest first:

    1. If the entry was stored during the current freshness epoch, nothing in
       the results tree has changed since, so the entry is still valid and no
       filesystem call is needed. This is the common case: the same cache key
       is looked up several times within one poll.
    2. Otherwise fall back to fingerprinting ``paths``. On a match the entry
       is re-stamped with the current epoch, so the remaining lookups in this
       poll take path 1.

    Thread-safe: acquires _cache_lock for the dict lookup.
    """
    state, result = _mtime_cache_state(cache_key, paths)
    return result if state == "hit" else None


def _mtime_cache_state(
    cache_key: str,
    paths: List[str],
) -> Tuple[str, Any]:
    """Classify an mtime-cache lookup as ``hit``, ``stale`` or ``absent``.

    ``_check_mtime_cache`` collapses "no entry yet" and "the files changed"
    into a single ``None``, which loses the distinction callers need. A caller
    that falls back to a time-to-live cache after a ``stale`` result would
    return data it has just proven to be out of date; after an ``absent``
    result the TTL cache is a legitimate fallback.

    Returns ``(state, result)`` where ``result`` is meaningful only for
    ``hit``.
    """
    with _cache_lock:
        if cache_key not in _file_mtimes:
            return ("absent", None)
        stored_fp, stored_epoch, cached_result = _file_mtimes[cache_key]
        epoch = _freshness_epoch

    if epoch and stored_epoch == epoch:
        return ("hit", cached_result)

    current_fp = _get_path_fingerprint(paths)
    if current_fp == stored_fp:
        with _cache_lock:
            _file_mtimes[cache_key] = (stored_fp, epoch, cached_result)
        return ("hit", cached_result)

    return ("stale", None)


def _mtime_cache_lookup(
    cache_key: str,
    paths: List[str],
) -> Tuple[str, Any, Optional[Tuple[float, int, int]]]:
    """``_mtime_cache_state`` plus the fingerprint that decided a miss.

    The third element is the fingerprint of ``paths`` taken at lookup time,
    or ``None`` on an epoch hit (no filesystem call was made). A caller that
    goes on to parse must store under THIS fingerprint, never one taken after
    the parse: ``_store_mtime_cache`` used to fingerprint at store time, so a
    report rewritten between parse and store was cached under the NEW
    fingerprint and served as ``hit`` until the file changed again --
    permanently when it was the run's final rewrite (audit 2026-11-06,
    finding 11). Taking the fingerprint here costs nothing extra: the store
    no longer walks the paths.
    """
    with _cache_lock:
        entry = _file_mtimes.get(cache_key)
        epoch = _freshness_epoch
    if entry is not None:
        stored_fp, stored_epoch, cached_result = entry
        if epoch and stored_epoch == epoch:
            return ("hit", cached_result, None)
    current_fp = _get_path_fingerprint(paths)
    if entry is not None and current_fp == stored_fp:
        with _cache_lock:
            _file_mtimes[cache_key] = (stored_fp, epoch, cached_result)
        return ("hit", cached_result, current_fp)
    return ("absent" if entry is None else "stale", None, current_fp)


def _store_mtime_cache(
    cache_key: str,
    paths: List[str],
    result: Any,
    fingerprint: Optional[Tuple[float, int, int]] = None,
) -> None:
    """Store a result keyed by the (mtime, size, count) fingerprint of paths.

    The current freshness epoch is recorded alongside so that repeat lookups
    within the same poll can skip the fingerprint walk entirely.

    ``fingerprint`` is the value ``_mtime_cache_lookup`` returned BEFORE the
    caller parsed; pass it whenever the lookup computed one. Fingerprinting
    here, after the parse, is the window finding 11 describes.
    """
    fp = fingerprint if fingerprint is not None else _get_path_fingerprint(paths)
    with _cache_lock:
        _file_mtimes[cache_key] = (fp, _freshness_epoch, result)


class StabilitySkips:
    """Records whether a loader skipped a file inside its stability window.

    A skip heals by time passing, which changes no mtime and therefore no
    fingerprint, so a result built with one is transient and must not enter
    the mtime cache -- the ``transient_skip`` rule the Kraken2 loaders follow
    (round-4 audit, H6). Shared here so the validation, fastp and seqkit
    loaders apply the same rule: each used to store the reduced result under
    a fingerprint that already included the skipped file, which then stayed
    out of the totals until something else changed under the directory
    (audit 2026-11-06, finding 10).
    """

    __slots__ = ("skipped",)

    def __init__(self) -> None:
        self.skipped = False

    def is_stable(self, filepath: str) -> bool:
        """``_is_file_stable``, remembering a False answer."""
        if _is_file_stable(filepath):
            return True
        self.skipped = True
        return False


def check_data_freshness(main_dir: str) -> str:
    """
    Return a fingerprint string representing the freshness of result data.

    Scans the subdirectories in ``RESULTS_WATCHED_SUBDIRS`` and hashes the
    latest file mtimes. A changed fingerprint means new data is available.

    seqkit/ is the QC output directory for the chopper and filtlong
    pipelines (fastp/ is the alternative when qc_tool=fastp). Including
    it here means the fingerprint advances on every QC update regardless
    of which tool the run used. canonical/ is included because the loaders
    consult it before their caches, so a rewritten manifest or
    classification JSON must advance the fingerprint; on_demand_validation/
    because the record of a validation made on demand is written there, after
    the results it speaks of.

    This function is intended to be called once per polling interval by a
    single centralized callback, rather than having each tab poll independently.

    When data has changed, stale cache entries are cleaned up as a side effect.
    """
    global _last_freshness_fingerprint, _freshness_epoch, _walk_snapshot

    main_dir = resolve_analysis_directory(main_dir)

    # The directory itself is part of the payload: the epoch bump below
    # compares against the LAST fingerprint regardless of which directory
    # produced it, so two directories that hash identically (two empty
    # outdirs, or one emptied by Archive) would otherwise fail to bump the
    # epoch on a switch -- and every mtime-cache entry stamped with the
    # current epoch keeps answering without a filesystem check.
    #
    # A subdirectory whose newest file is still inside the loaders' stability
    # window carries a ":settling" marker. The loaders skip such a file, so a
    # poll landing in the window renders without it; the file then settles by
    # time passing, which changes no mtime. Without the marker the
    # fingerprint stayed put and every rendered-fingerprint memo judged later
    # refreshes redundant, leaving panels on the previous batch until the next
    # file arrived (never, for the last file of a run). The marker's removal
    # is the change that re-renders them. Only the newest file needs checking:
    # every other file is older. A saturated walk reports a time bucket rather
    # than a file mtime, so it is never marked.
    now = time.time()
    window = _stability_window_seconds()
    parts = [main_dir]
    snap = _WalkSnapshot()
    for subdir in RESULTS_WATCHED_SUBDIRS:
        dirpath = os.path.normpath(os.path.join(main_dir, subdir))
        mt, n_files = _get_dir_latest_mtime(dirpath, record=snap)
        if n_files <= _MAX_FINGERPRINT_FILES:
            snap.roots.add(dirpath)
        else:
            # A saturated walk stopped stating: nothing under it is served
            # from the snapshot.
            snap.dirs = {d: v for d, v in snap.dirs.items()
                         if not (d == dirpath or d.startswith(dirpath + os.sep))}
            snap.files = {f: v for f, v in snap.files.items()
                          if os.path.dirname(f) != dirpath}
            snap.names = {d: v for d, v in snap.names.items() if d in snap.dirs}
            snap.children = {d: v for d, v in snap.children.items()
                             if d in snap.dirs}
        settling = (
            mt > 0
            and n_files <= _MAX_FINGERPRINT_FILES
            and now - mt < window
        )
        parts.append(f"{subdir}:{mt}:{n_files}{':settling' if settling else ''}")

    raw = "|".join(parts)
    fingerprint = hashlib.md5(raw.encode()).hexdigest()

    # Update fingerprint and run periodic cache cleanup (including mtime cache)
    with _cache_lock:
        if fingerprint != _last_freshness_fingerprint:
            _last_freshness_fingerprint = fingerprint
            # Something in the tree moved. Bump the epoch so every mtime-cache
            # entry re-validates against its own paths on next lookup.
            _freshness_epoch += 1
        elif _freshness_epoch == 0:
            # First call of the process on an unchanged tree: start the epoch
            # so downstream lookups can use the shortcut.
            _freshness_epoch = 1
        snap.epoch = _freshness_epoch
        _walk_snapshot = snap
        _cleanup_stale_cache_entries()

    return fingerprint


def get_last_freshness_fingerprint() -> str:
    """
    Return the last computed freshness fingerprint without triggering a rescan.

    Tabs can call this to check whether data has changed since they last
    rendered, and skip a full rescan when the fingerprint is unchanged.
    """
    with _cache_lock:
        return _last_freshness_fingerprint
