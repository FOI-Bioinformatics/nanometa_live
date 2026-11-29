"""The measurements the Quality Control page is built from.

``QcInputs`` holds what the loaders returned for one selection (one sample,
or all samples together), gathered once per request by ``load_qc_inputs``.
The two quality cards (``viewmodels/qc_cards.py``) and the rest of the
per-sample view (``viewmodels/qc.py``) are built from it, so the Dash tab
and the HTTP API read the same measurements.
"""
import glob
import json
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.app.utils.callback_helpers import get_classification_stats
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.utils.chopper_counts import load_chopper_counts
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.qc_loaders import (
    load_fastp_card_payloads,
    load_fastp_data,
    load_seqkit_stats,
    summarize_seqkit_rows,
)

#: The default of ``chopper``: load chopper's counts. A caller that already
#: holds them (Dash's main-process gate) passes the pair, or None.
_UNSET = object()


@dataclass(frozen=True, kw_only=True)
class QcInputs:
    """The QC measurements of one selection, as the loaders returned them.

    ``fastp_stats`` is ``load_fastp_data``'s flat dict (empty without fastp
    output). ``fastp_payloads`` are the reduced fastp payloads of the
    selection (``load_fastp_card_payloads``), empty without fastp output.
    ``seqkit`` is the pooled SeqKit summary (``summarize_seqkit_rows``),
    None when no SeqKit row was read; its ``total_reads`` is None when the
    rows carry no ``num_seqs`` column. ``chopper`` is chopper's own
    ``(reads_in, reads_kept)`` pair, None when no counts file was complete.
    ``classified`` and ``unclassified`` are the Kraken2 counts
    (``get_classification_stats``), None when no Kraken2 report was read.
    ``processed_files`` is the file count of the ``realtime_batch_stats``
    snapshots, None without one. ``inbox_files`` is the inbox count of the
    backend status (``inbox_files_from_status``), None without a run in
    this process. None means not measured, never zero.
    """
    fastp_stats: Mapping[str, Any] = field(default_factory=dict)
    fastp_payloads: Tuple[Mapping[str, Any], ...]
    seqkit: Optional[Mapping[str, Any]]
    chopper: Optional[Tuple[int, int]] = None
    classified: Optional[int]
    unclassified: Optional[int]
    processed_files: Optional[int] = None
    inbox_files: Optional[int] = None


def inbox_files_from_status(status: Optional[Mapping[str, Any]]) -> Optional[int]:
    """The inbox's read-file count, when the status records a run (C4).

    ``files_waiting`` counts every read file of the watched folder,
    sample folders included (``BackendManager._update_file_counts``). It is
    kept up to date only while this process runs, or ran, a pipeline:
    ``running``, ``completed`` or ``stopped_run``. Otherwise it is the
    initial 0, which is not a measurement, and the answer is None.
    """
    if not status:
        return None
    if not (status.get("running") or status.get("completed")
            or status.get("stopped_run")):
        return None
    value = status.get("files_waiting")
    if isinstance(value, bool):
        return None
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return count if count >= 0 else None


#: Each snapshot's file count, by realpath of its folder and then by file
#: name: ``(st_mtime_ns, st_size, st_ino)`` of the version read, and its
#: count. A folder's entries are replaced by those listed on each call, so
#: a removed snapshot is forgotten; at most ``_SNAPSHOT_FOLDERS_MAX``
#: folders are kept. Cleared by both reset paths
#: (``clear_processed_files_memo``).
_snapshot_counts: "OrderedDict[str, Dict[str, tuple]]" = OrderedDict()
_SNAPSHOT_FOLDERS_MAX = 4
_snapshot_lock = threading.Lock()


def _snapshot_count(path: str) -> Optional[int]:
    """The file count one snapshot names, None when it cannot be read."""
    try:
        with open(path, "r") as fh:
            batch = json.load(fh)
        if "batch_info" in batch:
            count = (batch.get("file_statistics") or {}).get("file_count", 0)
        else:
            count = batch.get("files_in_batch", 0)
        return int(count or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _processed_files(main_dir: str) -> Optional[int]:
    """Files the real-time batch snapshots count, None without a snapshot.

    The rule of ``update_qc_stats``: ``batch_*_snapshot.json`` (else
    ``batch_*.json``) under ``realtime_batch_stats/``, the nested
    ``file_statistics.file_count`` or the flat ``files_in_batch``. Their
    ``estimated_total_reads`` is not read: it is an estimate, never the
    count of reads before filtering (C2).

    A real-time run writes one snapshot per batch, and each is parsed once
    per version (``_snapshot_counts``): a call lists and stats the folder
    and reads only a snapshot whose mtime, size or inode moved. A snapshot
    that cannot be read is not kept and is read again on the next call.
    """
    stats_dir = os.path.join(main_dir, "realtime_batch_stats")
    if not os.path.isdir(stats_dir):
        return None
    pattern = os.path.join(glob.escape(stats_dir), "batch_*_snapshot.json")
    paths = glob.glob(pattern) or glob.glob(
        os.path.join(glob.escape(stats_dir), "batch_*.json"))
    folder = os.path.realpath(stats_dir)
    with _snapshot_lock:
        held = dict(_snapshot_counts.get(folder) or {})
    seen: Dict[str, Tuple[Tuple[int, int, int], int]] = {}
    total = read = 0
    for path in sorted(paths):
        name = os.path.basename(path)
        try:
            st = os.stat(path)
        except OSError:
            continue
        key = (st.st_mtime_ns, st.st_size, st.st_ino)
        entry = held.get(name)
        count = entry[1] if entry is not None and entry[0] == key else (
            _snapshot_count(path))
        if count is None:
            continue
        seen[name] = (key, count)
        total += count
        read += 1
    with _snapshot_lock:
        _snapshot_counts[folder] = seen
        _snapshot_counts.move_to_end(folder)
        while len(_snapshot_counts) > _SNAPSHOT_FOLDERS_MAX:
            _snapshot_counts.popitem(last=False)
    return total if read else None


def clear_processed_files_memo() -> None:
    """Forget every snapshot count (run boundaries, perf cold cells)."""
    with _snapshot_lock:
        _snapshot_counts.clear()


def _seqkit_summary(main_dir: str, sample: str) -> Optional[Mapping[str, Any]]:
    """The pooled SeqKit summary, None without a SeqKit row.

    ``total_reads`` is None when the rows carry no ``num_seqs`` column,
    where the Dash callbacks do not take SeqKit's read count.
    """
    frame = load_seqkit_stats(main_dir, sample)
    if frame is None or frame.empty:
        return None
    summary = dict(summarize_seqkit_rows(frame))
    if "num_seqs" not in frame.columns:
        summary["total_reads"] = None
    return summary


def _chopper_pair(main_dir: str, sample: str, chopper: Any
                  ) -> Optional[Tuple[int, int]]:
    if chopper is _UNSET:
        loaded = load_chopper_counts(main_dir, sample)
        return (loaded.reads_in, loaded.reads_kept) if loaded else None
    if not chopper:
        return None
    reads_in, reads_kept = chopper
    return int(reads_in), int(reads_kept)


def load_qc_inputs(*, config: Optional[Mapping[str, Any]],
                   main_dir: Optional[str], sample: Optional[str],
                   chopper: Any = _UNSET,
                   inbox_files: Optional[int] = None) -> QcInputs:
    """Load the measurements of ``sample`` (None or "All Samples": all).

    ``main_dir`` None resolves the results folder from ``config``.
    ``chopper`` left at its default loads chopper's counts; a passed value
    (the gate's ``(reads_in, reads_kept)`` pair, or None) is used as given.
    ``inbox_files`` is the caller's ``inbox_files_from_status``. Loader
    exceptions propagate; ``gather_qc`` turns them into the error state.
    """
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config)
    frame = load_kraken_data(main_dir, sample)
    classified = unclassified = None
    if frame is not None and not frame.empty:
        classified, unclassified, _ = get_classification_stats(frame)
    return QcInputs(
        fastp_stats=dict(load_fastp_data(main_dir, sample) or {}),
        fastp_payloads=tuple(load_fastp_card_payloads(main_dir, sample)),
        seqkit=_seqkit_summary(main_dir, sample),
        chopper=_chopper_pair(main_dir, sample, chopper),
        classified=None if classified is None else int(classified),
        unclassified=None if unclassified is None else int(unclassified),
        processed_files=_processed_files(main_dir),
        inbox_files=inbox_files,
    )
