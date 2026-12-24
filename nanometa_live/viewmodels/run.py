"""Run-state view model.

Decides which of five run states the dashboard shows, from the backend
status and, when the backend is idle, the outcome of the previous run
recorded in the results folder.
"""
import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Literal, Mapping, Optional

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.batch_progress import batch_progress
from nanometa_live.app.utils.previous_run import previous_run_header, previous_run_status

#: Fields that change on every poll without the run changing state.
VOLATILE_STATUS_KEYS = ("last_update",)

RunState = Literal["ACTIVE", "ERROR", "COMPLETE", "STOPPED", "STANDBY"]

_COLORS = {
    "ACTIVE": "success",
    "ERROR": "danger",
    "COMPLETE": "info",
    "STOPPED": "warning",
    "STANDBY": "secondary",
}

_PREVIOUS_STATES = {
    "completed": "COMPLETE",
    "stopped": "STOPPED",
    "error": "ERROR",
}


def status_signature(status: Optional[Mapping[str, Any]]) -> str:
    """Comparable form of a backend status, without the volatile fields.

    JSON with sorted keys, because the previous value arrives from the
    browser (lists for tuples, string keys) and the new one from Python.
    """
    trimmed = {k: v for k, v in (status or {}).items()
               if k not in VOLATILE_STATUS_KEYS}
    return json.dumps(trimmed, sort_keys=True, default=str)


def live_run_state(status: Optional[Mapping[str, Any]]) -> RunState:
    """Run state from the live backend status alone."""
    st = status or {}
    if st.get("running"):
        return "ACTIVE"
    if st.get("pipeline_status") == "error":
        return "ERROR"
    if st.get("completed"):
        return "COMPLETE"
    if st.get("stopped_run"):
        return "STOPPED"
    return "STANDBY"


@dataclass(frozen=True)
class RunStateView:
    run_state: RunState
    color: Literal["success", "danger", "info", "warning", "secondary"]
    from_previous_run: bool = False
    #: The previous run's duration, which the Run Time figure shows when
    #: the view adopted that run (``from_previous_run``).
    previous_duration_s: Optional[float] = None
    #: The live run's start and, once it no longer runs, its end (epoch
    #: seconds on the server's clock, from the status's ``start_time`` and
    #: ``ended_at``): Dash's Run Time runs from the start and stops at the
    #: end. None when the status has no such time, and for a previous run.
    started_at: Optional[float] = None
    ended_at: Optional[float] = None


def status_time_seconds(value: Any) -> Optional[float]:
    """A backend status time (a local ISO-8601 text, as the backend writes
    it) as epoch seconds; None when it is absent or not a time."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def resolve_run_state(config: Optional[Mapping[str, Any]],
                      status: Optional[Mapping[str, Any]]) -> RunStateView:
    """Run state, adopting the previous run's outcome when idle.

    Results reopened after their run ended show that run's outcome and
    duration instead of STANDBY. The results folder is read only in the
    STANDBY case.
    """
    state = live_run_state(status)
    if state == "STANDBY":
        prev = previous_run_status(resolve_outdir_for_fingerprint(config))
        if prev is not None:
            adopted = _PREVIOUS_STATES[prev.run_state]
            return RunStateView(
                run_state=adopted, color=_COLORS[adopted],
                from_previous_run=True,
                previous_duration_s=prev.duration_s)
    status = status or {}
    running = bool(status.get("running"))
    return RunStateView(
        run_state=state, color=_COLORS[state],
        started_at=status_time_seconds(status.get("start_time")),
        ended_at=None if running else status_time_seconds(status.get("ended_at")))


def _unprocessed_input_note(status: Mapping[str, Any], config: Optional[Mapping[str, Any]]) -> str:
    """" -- N input files were not processed" for a finished real-time run.

    In real-time mode the pipeline's timer (or a Stop) ends the run while
    files may still be landing; those files are never classified and the
    run is reported complete (round-4 audit, H5: 14 of 47 input files
    unprocessed, nothing on any surface). files_waiting is the inbox as of
    the last poll, files_processed what the pipeline reported.
    """
    if (config or {}).get("processing_mode") != "realtime":
        return ""
    # Exact when the backend recorded it from the pipeline's processed-inputs
    # ledger at the end of the run.
    recorded = status.get("unprocessed_input_files")
    if isinstance(recorded, (int, float)):
        n = int(recorded)
        if n <= 0:
            return ""
        return (f" -- {n} input file{'s' if n != 1 else ''} in the watched "
                f"folder {'were' if n != 1 else 'was'} not classified by this run")
    # Fallback (no ledger): the inbox minus files_processed. It also counts
    # files the age filter skipped or an earlier run classified, so it states
    # the difference and claims no cause -- "arrived after the run ended"
    # was false for exactly those files.
    try:
        waiting = int(status.get("files_waiting") or 0)
        processed = int(status.get("files_processed") or 0)
    except (TypeError, ValueError):
        return ""
    gap = waiting - processed
    if gap <= 0:
        return ""
    return (f" -- the watched folder holds {gap} more input "
            f"file{'s' if gap != 1 else ''} than this run processed")


def _disk_note(status: Dict[str, Any]) -> str:
    """" -- <disk clause>" while the results volume is below the floor
    (field audit 2026-10-28, M3). Set per poll by the backend."""
    text = status.get("disk_low")
    return f" -- {text}" if text else ""


def _completion_note(status: Dict[str, Any]) -> str:
    """" -- <note>" when a run completed without running a task."""
    text = status.get("completion_note")
    return f" -- {text}" if text else ""


def _input_layout_note(status: Dict[str, Any]) -> str:
    """" -- <mismatch>" when the inbox layout contradicts the declared
    sample handling (round-5 drills, C13). Set per poll by the backend."""
    text = status.get("input_layout_mismatch")
    return f" -- {text}" if text else ""


def _running_progress_notes(status: Mapping[str, Any], config: Optional[Mapping[str, Any]]) -> list:
    """Header notes for an active run beyond the file count.

    A failed-and-ignored task is otherwise invisible while the run is active
    (round-4 H20), so its count is named. Chunked batch mode classifies a
    sample's chunks incrementally (Task 4), so the barcodes complete, in
    progress and pending are counted, in words that avoid "preliminary",
    which the verdict clause uses for a different count.
    """
    notes = []
    try:
        n_failed = int(status.get("processes_failed") or 0)
    except (TypeError, ValueError):
        n_failed = 0
    if n_failed:
        notes.append(f"{n_failed} task{'s' if n_failed != 1 else ''} failed (skipped)")
    try:
        results_dir = resolve_outdir_for_fingerprint(config)
        summary = batch_progress(results_dir).summary_line() if results_dir else None
        if summary:
            notes.append(summary)
    except Exception:
        pass
    return notes


def _skipped_tasks_note(status: Dict[str, Any]) -> str:
    """" -- N tasks failed (skipped): labels" for a finished run.

    While running, the header already names the count (round-4 H20); after
    the run the isolated failures were absent from every surface although
    the reads they carried are missing from every count. Up to three task
    labels are named; the rest are counted.
    """
    try:
        n_failed = int(status.get("processes_failed") or 0)
    except (TypeError, ValueError):
        return ""
    if n_failed <= 0:
        return ""
    labels = [str(t) for t in (status.get("failed_tasks") or [])]
    note = f" -- {n_failed} task{'s' if n_failed != 1 else ''} failed (skipped)"
    if labels:
        shown = ", ".join(labels[:3])
        more = len(labels) - 3
        note += f": {shown}" + (f" +{more} more" if more > 0 else "")
    return note


HeaderColor = Literal["green", "red", "blue", "orange", "gray"]


@dataclass(frozen=True)
class HeaderStatus:
    """The header's status line: indicator colour, short text, detail line."""
    color: HeaderColor
    text: str
    details: str


def _running_header(status: Mapping[str, Any],
                    config: Optional[Mapping[str, Any]],
                    include_last_update: bool) -> HeaderStatus:
    # Cap files_processed against the inbox size only in batch mode. In
    # realtime mode the inbox grows during the run via watchPath, so
    # files_waiting is a moving snapshot rather than a fixed total --
    # clamping there undercounts processed files while streaming.
    total_files = status.get("files_waiting", 0)
    raw_processed = status.get("files_processed", 0)
    processing_mode = (config or {}).get("processing_mode", "batch")
    details = []
    # None: not measured (a batch run without a chunk plan). No count is
    # stated then; "0 / N" read as nothing processed.
    if raw_processed is not None:
        if processing_mode == "realtime":
            files_processed = raw_processed
        else:
            files_processed = (min(raw_processed, total_files)
                               if total_files > 0 else raw_processed)
        details.append(f"Files processed: {files_processed} / {total_files}")
    details.extend(_running_progress_notes(status, config))
    if status.get("input_layout_mismatch"):
        details.append(str(status["input_layout_mismatch"]))
    if status.get("disk_low"):
        details.append(str(status["disk_low"]))
    if include_last_update and status.get("last_update"):
        timestamp = time.strftime(
            "%H:%M:%S", time.localtime(status.get("last_update")))
        details.append(f"Last update: {timestamp}")
    return HeaderStatus("green", "RUNNING", ", ".join(details))


def header_status(status: Optional[Mapping[str, Any]],
                  config: Optional[Mapping[str, Any]],
                  *, include_last_update: bool = True) -> HeaderStatus:
    """Header status line from the backend status and the configuration.

    ``include_last_update=False`` leaves the clock reading out of a running
    run's details. The state hub publishes ``run.status`` on a signature
    that excludes ``last_update``, so a reading inside ``details`` would be
    stale between events.
    """
    if not status:
        return HeaderStatus("gray", "STANDBY",
                            "Unable to determine backend status")

    # Visualization-only mode.
    if config and config.get("visualization_only", False):
        prev = previous_run_status(resolve_outdir_for_fingerprint(config))
        if prev is not None:
            return HeaderStatus(
                "blue", "VIEWING",
                "Visualization mode - " + previous_run_header(prev)[2])
        return HeaderStatus("blue", "VIEWING",
                            "Visualization mode - displaying existing results")

    if status.get("running", False):
        return _running_header(status, config, include_last_update)

    if status.get("pipeline_status") == "error":
        return HeaderStatus(
            "red", "ERROR", ", ".join(status.get("errors", ["Unknown error"])))

    unprocessed_note = _unprocessed_input_note(status, config)

    if status.get("pipeline_status") == "completed":
        return HeaderStatus(
            "blue", "Complete",
            "Pipeline finished successfully" + _completion_note(status)
            + unprocessed_note
            + _skipped_tasks_note(status) + _input_layout_note(status)
            + _disk_note(status))

    # A stopped run is neither idle nor complete (round-4 audit, H2): say
    # why it ended, when, and how far it got, instead of inviting a Start.
    if status.get("stopped_run") or status.get("stop_reason"):
        reason = status.get("stop_reason") or "stopped"
        details = [f"Run stopped ({reason})"]
        ended_at = status.get("ended_at")
        if ended_at:
            # With its date: the header of an application left open keeps
            # stating a run that ended days ago.
            day, clock = str(ended_at)[:10], str(ended_at)[11:19]
            details.append(f"on {day} at {clock}" if clock
                           else f"at {ended_at}")
        processed = status.get("files_processed")
        if processed is not None:
            details.append(f"{processed} files processed")
        return HeaderStatus("orange", "Stopped",
                            ", ".join(details) + unprocessed_note)

    # A restarted app opened on a finished run's results: name that run
    # instead of inviting a Start (Barcelona exercise feedback).
    prev = previous_run_status(resolve_outdir_for_fingerprint(config))
    if prev is not None:
        return HeaderStatus(*previous_run_header(prev))
    return HeaderStatus("gray", "STANDBY",
                        "Click 'Start Analysis' to begin processing")
