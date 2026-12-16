"""Batch-mode progress from the chunk plan and the per-batch reports.

nanometanf's chunked batch mode writes ``pipeline_info/batch_chunk_plan.json``
({sample: {files, chunks}}) before any task runs, and one per-batch report per
finished chunk under ``kraken2/<sample>/batch_reports/`` (two byte-identical
copies per batch: ``batch_N`` and ``<sample>_batchN``). Comparing the two says
which barcodes are preliminary (some chunks done), complete (all done) or
pending (none yet). A real-time run, or an older pipeline, writes no plan and
gets no progress line.

A chunk whose reads QC removes entirely never reaches the classifier:
nanometanf routes the sample through ``EMIT_EMPTY_KRAKEN2_REPORT`` and writes
no per-batch report for it, so the plan is never matched by the reports on
disk. Mid-run that chunk is indistinguishable from one still classifying;
once ``.nanometa.run.json`` records a completed run, it is not. The helper
reads the run's terminal state so a finished run is never described as
still classifying (observed 2026-09-16: a completed five-barcode run carried
"preliminary: 1 of 5 barcodes still classifying" under a COMPLETE badge).
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from nanometa_live.core.utils.racy_stamps import read_started_ns, stored_too_close

_BATCH_ID_RE = re.compile(r"(?:^|_)batch_?(\d+)\.kraken2\.report\.txt$")

_RUN_METADATA_FILENAME = ".nanometa.run.json"
_TERMINAL_RUN_STATES = ("completed", "stopped", "error")


def _run_state(results_dir: str) -> Optional[str]:
    """The run's terminal state from its metadata, or None while it is not over."""
    path = os.path.join(results_dir or "", _RUN_METADATA_FILENAME)
    try:
        with open(path) as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        return None
    final = meta.get("final_status") if isinstance(meta, dict) else None
    return final if final in _TERMINAL_RUN_STATES else None


def read_chunk_plan(results_dir: str) -> Dict[str, int]:
    """Planned chunk count per sample, or {} when there is no readable plan."""
    path = os.path.join(results_dir or "", "pipeline_info", "batch_chunk_plan.json")
    try:
        with open(path) as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    plan: Dict[str, int] = {}
    for sample, entry in (raw or {}).items():
        try:
            plan[str(sample)] = int(entry["chunks"])
        except (KeyError, TypeError, ValueError):
            continue
    return plan


def read_chunk_files(results_dir: str) -> Dict[str, int]:
    """Planned input file count per sample, or {} without a readable plan."""
    path = os.path.join(results_dir or "", "pipeline_info", "batch_chunk_plan.json")
    try:
        with open(path) as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    files: Dict[str, int] = {}
    for sample, entry in (raw or {}).items():
        try:
            files[str(sample)] = int(entry["files"])
        except (KeyError, TypeError, ValueError):
            continue
    return files


def chunk_sizes(n_files: int, first_files: int = 1, growth: float = 2.0) -> List[int]:
    """The file count of each chunk nanometanf's ``BatchChunkPlanner.chunk``
    makes of ``n_files`` files: sizes ``first_files * growth**k`` rounded
    half up (Java's ``Math.round``), the last one cut to what is left."""
    sizes: List[int] = []
    left = max(0, int(n_files))
    size = float(max(1, int(first_files)))
    while left > 0:
        n = min(left, max(1, int(math.floor(size + 0.5))))
        sizes.append(n)
        left -= n
        if growth > 1.0:
            size *= growth
    return sizes


def _done_ids(results_dir: str, sample: str) -> frozenset:
    directory = os.path.join(results_dir, "kraken2", sample, "batch_reports")
    try:
        names = os.listdir(directory)
    except OSError:
        return frozenset()
    ids = set()
    for name in names:
        m = _BATCH_ID_RE.search(name)
        if m:
            ids.add(int(m.group(1)))
    return frozenset(ids)


@dataclass
class BatchProgress:
    planned: Dict[str, int] = field(default_factory=dict)
    done: Dict[str, int] = field(default_factory=dict)
    #: ``completed`` / ``stopped`` / ``error`` once the run is over, else None.
    run_state: Optional[str] = None
    #: Planned input files per sample, and the chunk ids (= batch ids) of
    #: each sample whose per-batch report is on disk.
    files: Dict[str, int] = field(default_factory=dict)
    done_ids: Dict[str, frozenset] = field(default_factory=dict)

    def files_processed(self, first_files: int = 1,
                        growth: float = 2.0) -> Optional[int]:
        """Input files in the chunks classified so far, or None without a
        plan. A batch-mode run writes no real-time snapshot, so this is the
        only measure of its progress in files; ``first_files`` and
        ``growth`` must be the values the run was launched with. A finished
        run counts every planned file (a chunk QC emptied writes no
        report, see the module note)."""
        if not self.planned or not self.files:
            return None
        total = 0
        for sample, n_files in self.files.items():
            if self.finished:
                total += n_files
                continue
            sizes = chunk_sizes(n_files, first_files, growth)
            total += sum(sizes[k] for k in self.done_ids.get(sample, ())
                         if 0 <= k < len(sizes))
        return total

    @property
    def finished(self) -> bool:
        """The pipeline consumed every input and exited cleanly.

        A planned chunk with no report on such a run yielded nothing to
        classify (its reads were removed by QC); it is not still coming.
        """
        return self.run_state == "completed"

    @property
    def ended_early(self) -> bool:
        """The run is over but did not finish: a stop or an error."""
        return self.run_state in ("stopped", "error")

    @property
    def preliminary(self) -> List[str]:
        if self.finished:
            return []
        return sorted(s for s, n in self.planned.items() if 0 < self.done.get(s, 0) < n)

    @property
    def complete(self) -> List[str]:
        if self.finished:
            return sorted(self.planned)
        return sorted(s for s, n in self.planned.items() if self.done.get(s, 0) >= n)

    @property
    def pending(self) -> List[str]:
        if self.finished:
            return []
        return sorted(s for s in self.planned if self.done.get(s, 0) == 0)

    def summary_line(self) -> Optional[str]:
        """One line naming how many barcodes are complete, running and waiting.

        The word "preliminary" is deliberately absent here. It used to open
        this line, counting barcodes that HAVE a preliminary result, while the
        verdict subtitle used the same word for barcodes that are NOT yet
        complete -- so one frame could read "Preliminary: 11 of 12" above
        "preliminary: 12 of 12 barcodes still classifying" and invite the
        operator to read 11 and 12 as one quantity. The three counts here are
        disjoint and sum to the total, so no reading of them collides with the
        clause. The per-barcode selector badge keeps the word, where it is
        literally a preliminary result for that one barcode.
        """
        if not self.planned:
            return None
        total = len(self.planned)
        complete = len(self.complete)
        if complete == total:
            return f"Barcodes: {total} of {total} complete"
        parts = [f"{complete} complete"]
        in_progress = len(self.preliminary)
        if in_progress:
            parts.append(f"{in_progress} in progress")
        pending = len(self.pending)
        if pending:
            parts.append(f"{pending} pending")
        return f"Barcodes: {', '.join(parts)} of {total}"


#: ``results_dir -> (plan mtime_ns, plan, (per-sample dir mtimes, run
#: metadata mtime), result, read start in ns)``. An entry whose read started
#: within the racy window of one of its stamps is read again
#: (``core/utils/racy_stamps``): on Linux a report added in the same clock
#: tick as the read leaves the folder's mtime unchanged.
#: Three callbacks (header, sample selector, verdict subtitle) ask for the
#: same progress on every poll, and each ask cost one ``open`` plus one
#: ``listdir`` per planned sample -- about 291 syscalls per tick at 96
#: barcodes, against the ~2,119 the scaling invariant budgets. The memo
#: re-checks with one ``stat`` per planned sample instead, which is both
#: cheaper than a ``listdir`` and sufficient: adding a per-batch report
#: bumps the containing directory's mtime. Cleared at run boundaries via
#: ``clear_all_loader_caches``.
_progress_memo: dict = {}

#: Distinct results directories worth remembering. One run writes one, so
#: the cap only bounds a long-lived process that has followed several.
_PROGRESS_MEMO_MAX = 8


def clear_batch_progress_memo() -> None:
    """Drop the per-directory progress memo (run boundary, or a cold cell)."""
    _progress_memo.clear()


def _mtime_ns(path: str) -> Optional[int]:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def _batch_dir_key(results_dir: str, plan: Dict[str, int]) -> tuple:
    """One stat per planned sample's ``batch_reports/`` directory, plus one
    for the run metadata (rewritten when the run reaches a terminal state)."""
    dirs = tuple(
        (sample, _mtime_ns(os.path.join(results_dir, "kraken2", sample, "batch_reports")))
        for sample in sorted(plan)
    )
    return (dirs, _mtime_ns(os.path.join(results_dir, _RUN_METADATA_FILENAME)))


def _key_stamps(dir_key: tuple) -> list:
    """Every stamp of a ``_batch_dir_key`` value."""
    dirs, metadata = dir_key
    return [m for _s, m in dirs] + [metadata]


def batch_progress(results_dir: str) -> BatchProgress:
    """Planned versus finished chunks per sample, memoised on directory mtimes.

    The returned object is shared between callers within a poll; every
    consumer only reads it.
    """
    root = results_dir or ""
    plan_path = os.path.join(root, "pipeline_info", "batch_chunk_plan.json")
    started = read_started_ns()
    plan_mtime = _mtime_ns(plan_path)

    cached = _progress_memo.get(root)
    if (cached is not None and cached[0] == plan_mtime
            and not stored_too_close([plan_mtime], cached[4])):
        plan = cached[1]
        dir_key = _batch_dir_key(root, plan)
        if dir_key == cached[2] and not stored_too_close(
                _key_stamps(dir_key), cached[4]):
            return cached[3]
    else:
        plan = read_chunk_plan(root)
        dir_key = _batch_dir_key(root, plan)

    done_ids = {s: _done_ids(root, s) for s in plan}
    done = {s: len(ids) for s, ids in done_ids.items()}
    progress = BatchProgress(planned=plan, done=done,
                             run_state=_run_state(root) if plan else None,
                             files=read_chunk_files(root) if plan else {},
                             done_ids=done_ids)
    if root not in _progress_memo and len(_progress_memo) >= _PROGRESS_MEMO_MAX:
        _progress_memo.clear()
    _progress_memo[root] = (plan_mtime, plan, dir_key, progress, started)
    return progress
