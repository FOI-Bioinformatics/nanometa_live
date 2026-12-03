"""Export Results through the API (plan 4c): ``POST /exports``,
``GET /exports/defaults`` and ``GET /exports/{export_id}/report.html``.

``POST /exports`` takes the write guard and answers within the request, as
the run-control routes do:

- 202 with the export's id and a cancellable job. The job writes the report
  into a new subfolder ``nanometa_report_<stamp>`` of the chosen folder
  (decision 1); its progress text is the generator's stage with its percent.
  Its outcome, which ``GET /jobs/{id}`` serves to any page, names no folder
  and only the type of an exception (ruling 7, as S-M5 of plan 4a); the
  full sentence, with the subfolder and the reason a report is not screened
  or could not be written, is ``GET /exports/{export_id}``.
- 409 with a refusal decided before any job starts: no results folder or no
  Kraken2 report in it (``no_results``), the destination refusals of
  ``core/export/destination.check_destination`` (no folder named, a relative
  path, a file where a folder is needed, a folder that is not writable, a
  folder inside a result folder the export copies; Dash's export asks the
  same function), an export already running (one at a time, decision 3), a
  body that cannot be used (``not_understood``) and an exception while
  deciding (``unexpected``, named by its type only and logged once). Never
  422 or 500.

The report screens the live watchlist manager's active entries, read inside
the job (``WatchlistInput.from_manager``): the API and Dash share one
process, and the hub's verdict screens the same manager (decision 8).

The three reads take ``require_local_export_read``: the folder is the
operator's, so its report is served to this machine only (decision 4), under
the report files' sandbox and as an attachment. Exports are remembered for
the process's life (``export_registry``, decision 10). ``GET
/exports/defaults`` names the running export (``running``), so a page that
lost the export it started (a reload, another tab) can follow it and cancel
it (final review, F-I2).

Nothing here runs in the hub's tick.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from nanometa_live.api.configuration import AsciiJSONResponse
from nanometa_live.api.export_registry import (  # noqa: F401 -- re-exported
    EXPORTS_MAX, ExportRegistry, get_export_registry, reset_export_registry)
from nanometa_live.api.jobs import (
    CANCELLED_TEXT, JobCancelled, JobFailed, JobManager, type_failure_text)
from nanometa_live.api.models.exports import (
    ExportDefaults, ExportRefusal, ExportRequest, ExportRunning, ExportStarted,
    ExportStatus)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.reports import report_file_response
from nanometa_live.api.write_guard import (
    require_local_export_read, require_write)
from nanometa_live.core.export.destination import (  # noqa: F401 -- re-exported
    FOLDER_ABOVE_NOT_WRITABLE, FOLDER_CANNOT_BE_MADE, FOLDER_IN_COPIED,
    FOLDER_MISSING, FOLDER_NOT_FOLDER, FOLDER_NOT_WRITABLE, FOLDER_RELATIVE,
    check_destination)
from nanometa_live.core.export.raw_copy import ExportDestinationError
from nanometa_live.core.export.report_generator import ReportGenerator
from nanometa_live.core.export.report_inputs import (
    NO_REPORT_READ, ExportCancelled, WatchlistInput, not_screened_sentence,
    screen_failed_sentence)
from nanometa_live.core.utils import reports_loader
from nanometa_live.core.utils.sample_detector import resolve_analysis_directory

logger = logging.getLogger(__name__)

KIND = "export"

TITLES = {
    "no_results": "Nothing to export",
    "folder_missing": "Folder not usable",
    "folder_in_copied": "Folder not usable",
    "folder_relative": "Folder not usable",
    "folder_not_folder": "Folder not usable",
    "folder_not_writable": "Folder not usable",
    "busy": "Export already running",
    "not_understood": "Request not understood",
    "unexpected": "Not completed",
}

NOT_UNDERSTOOD = ("The request was not understood: it must name a folder as "
                  "text, and may set include_raw to true or false.")
NO_RESULTS_FOLDER = "No results folder is open, so there is nothing to export."
RESULTS_MISSING = ("The results folder {path} does not exist, so there is "
                   "nothing to export.")
NO_KRAKEN_REPORT = ("The results folder {path} holds no Kraken2 report yet, so "
                    "there is nothing to export.")
#: The running export's progress and Cancel are in the Dashboard's Export
#: Results dialog, which finds it through ``GET /exports/defaults``.
BUSY = ("An export to {folder} is already running. Its progress and Cancel "
        "are in the Export Results dialog of the Dashboard.")

WRITTEN = "The report was written to {folder}."
#: The job's outcomes (any page reads them): no folder, the type only.
WRITTEN_SHORT = "The report was written."
NOT_SCREENED_SHORT = ("It is not screened: the watchlist could not be loaded "
                      "({type}).")
SCREEN_FAILED_SHORT = "It is not screened: the watchlist screen failed ({type})."
NO_REPORT_SHORT = "It is not screened: no Kraken2 report could be read."
FAILED_SHORT = "The report could not be written ({type}). Nothing was kept."
#: ``GET /exports/{id}`` while the job has not ended.
EXPORT_QUEUED = "The export is waiting to start."
EXPORT_RUNNING = "The report is being written."
OUTCOME_LOST = "The outcome of this export is no longer held by the server."
#: Decision 11: the downloaded copy's relative links do not work.
LINKS_NOTE = ("Links to the pipeline reports and raw files work from the "
              "report in {folder}.")
DESTINATION_FAILED = ("The report could not be written to {folder}: {reason}. "
                      "Nothing was kept.")
_DESTINATION_REASONS = {
    errno.ENOSPC: "the disk is full",
    errno.EROFS: "the volume is read-only",
    errno.EDQUOT: "the disk quota is exceeded",
    errno.EACCES: "permission was denied",
    errno.EPERM: "permission was denied",
}

#: Also what the dialog states when the export it followed disappears with
#: a restart (F-M3): nothing about a folder the server cannot know.
UNKNOWN_EXPORT = ("This export is not known to the server, so its outcome is "
                  "unknown: a restart of the server forgets every export, and "
                  "at most 20 are kept. An export that was running at a "
                  "restart may have left a partial nanometa_report_ subfolder "
                  "in the folder it was writing to.")
REPORT_NOT_WRITTEN = "The report of this export has not been written."
REPORT_GONE = ("The report of this export could not be opened; it may have "
               "been moved or deleted.")

#: The longest a job waits for its route to record its export id.
REGISTER_WAIT_S = 5.0

_LOGGED_MAX = 256
_logged: set = set()
_NOSNIFF = {"X-Content-Type-Options": "nosniff"}


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    if message in _logged:
        return
    if len(_logged) >= _LOGGED_MAX:
        _logged.clear()
    _logged.add(message)
    logger.error("%s", message, exc_info=exc)


def _refusal(code: str, detail: str) -> ExportRefusal:
    return ExportRefusal(code=code, title=TITLES[code], detail=detail)


# --------------------------------------------------------------------------- #
# The checks made before a job starts
# --------------------------------------------------------------------------- #

def read_export_body(raw: bytes) -> Tuple[Optional[Tuple[str, bool]], str]:
    """``((folder text, include_raw), "")``, or ``(None, sentence)`` for a
    body that cannot be used."""
    try:
        body = json.loads(raw) if raw and raw.strip() else None
    except (ValueError, UnicodeDecodeError):
        return None, NOT_UNDERSTOOD
    if not isinstance(body, dict) or not isinstance(body.get("folder"), str):
        return None, NOT_UNDERSTOOD
    include_raw = body.get("include_raw", True)
    if not isinstance(include_raw, bool):
        return None, NOT_UNDERSTOOD
    text = body["folder"].strip()
    if "\x00" in text:
        return None, NOT_UNDERSTOOD
    return (text, include_raw), ""


def results_problem(results_dir: Optional[str]) -> Optional[str]:
    """Why ``results_dir`` has nothing to export, or None: no folder, a
    folder that does not exist, or no Kraken2 report under ``kraken2/``
    (review focus 4). The walk stops at the first report found."""
    if not results_dir:
        return NO_RESULTS_FOLDER
    if not os.path.isdir(results_dir):
        return RESULTS_MISSING.format(path=results_dir)
    kraken = os.path.join(resolve_analysis_directory(results_dir), "kraken2")
    for _root, _dirs, files in os.walk(kraken):
        if any(name.endswith(".kraken2.report.txt") for name in files):
            return None
    return NO_KRAKEN_REPORT.format(path=results_dir)


# --------------------------------------------------------------------------- #
# The job
# --------------------------------------------------------------------------- #

def destination_failure(folder: str, error: OSError) -> str:
    """The outcome of an export whose destination failed (review focus 1)."""
    reason = (_DESTINATION_REASONS.get(error.errno)
              or error.strerror or type(error).__name__)
    return DESTINATION_FAILED.format(folder=folder, reason=reason)


def error_type(text: str) -> str:
    """The exception type of a ``"<Type>: <message>"`` text, else a word
    that names no message."""
    head = text.split(":", 1)[0].strip()
    return head if head.isidentifier() else "unknown cause"


def written_outcome_short(watchlist: WatchlistInput,
                          screen_error: Optional[str], *,
                          no_report: bool = False) -> str:
    """The job's outcome of a written report: no folder, the type only.
    ``no_report``: watched entries were active and no Kraken2 report was
    read (S-I1)."""
    if watchlist.load_error:
        return " ".join((WRITTEN_SHORT, NOT_SCREENED_SHORT.format(
            type=error_type(watchlist.load_error))))
    if screen_error:
        return " ".join((WRITTEN_SHORT, SCREEN_FAILED_SHORT.format(
            type=error_type(screen_error))))
    if no_report:
        return " ".join((WRITTEN_SHORT, NO_REPORT_SHORT))
    return WRITTEN_SHORT


def written_outcome(report_folder: Path, watchlist: WatchlistInput,
                    screen_error: Optional[str], *,
                    no_report: bool = False) -> str:
    """Where the report was written, and why it is not screened, if so
    (``GET /exports/{id}``, this machine only)."""
    parts = [WRITTEN.format(folder=report_folder),
             LINKS_NOTE.format(folder=report_folder)]
    if watchlist.load_error:
        parts.append(not_screened_sentence(watchlist.load_error))
    elif screen_error:
        parts.append(screen_failed_sentence(screen_error))
    elif no_report:
        parts.append(NO_REPORT_READ)
    return " ".join(parts)


def export_job(results_dir: str, config: Dict[str, Any], folder: str,
               include_raw: bool, registry: ExportRegistry,
               holder: Dict[str, str], registered: threading.Event
               ) -> Callable[[Callable[[str], None]], str]:
    """The job function of one export.

    The watchlist is read in the job, from the live manager. A cancel
    reaches the generator as ``ExportCancelled`` at its next progress step;
    it removes its subfolder and the job ends cancelled. A destination that
    fails ends the job failed, with nothing kept.
    """
    def end(state: str, sentence: str) -> None:
        export_id = holder.get("export_id")
        if export_id:
            registry.end(export_id, state, sentence)

    def fail(error: OSError) -> JobFailed:
        logger.warning("Export to %s failed: %s", folder, error)
        end("failed", destination_failure(folder, error))
        return JobFailed(FAILED_SHORT.format(type=type(error).__name__))

    def run(report: Callable[[str], None]) -> str:
        registered.wait(REGISTER_WAIT_S)

        def progress(percent: int, label: str) -> None:
            try:
                report(f"{label} ({percent}%)")
            except JobCancelled:
                raise ExportCancelled() from None

        from nanometa_live.core.watchlist.watchlist_manager import (
            get_watchlist_manager)
        watchlist = WatchlistInput.from_manager(get_watchlist_manager(), config)
        generator = ReportGenerator(results_dir, config)
        try:
            written = generator.generate(
                folder, watchlist=watchlist, include_raw=include_raw,
                progress_cb=progress)
        except ExportCancelled:
            end("cancelled", CANCELLED_TEXT)
            raise JobCancelled() from None
        except ExportDestinationError as exc:
            raise fail(exc.error) from None
        except OSError as exc:
            raise fail(exc) from None
        export_id = holder.get("export_id")
        if export_id:
            registry.attach(export_id, written.parent)
        screen_error = generator.watchlist_screen_error
        no_report = generator.unscreened[0] == "no_report"
        end("done", written_outcome(written.parent, watchlist, screen_error,
                                    no_report=no_report))
        return written_outcome_short(watchlist, screen_error,
                                     no_report=no_report)
    return run


# --------------------------------------------------------------------------- #
# The routes' decisions
# --------------------------------------------------------------------------- #

class ExportJobs:
    """The objects the export routes read and act on; one export at a time."""

    def __init__(self, hub, config_service, jobs: JobManager,
                 registry: Optional[ExportRegistry] = None) -> None:
        self.hub = hub
        self.config_service = config_service
        self.jobs = jobs
        self.registry = registry or get_export_registry()
        self._lock = threading.Lock()
        #: The last export started, as ``GET /exports/defaults`` names it.
        self._current: Optional[ExportRunning] = None

    def running(self) -> Optional[ExportRunning]:
        """The export whose job has not ended, or None."""
        current = self._current
        if current is None:
            return None
        view = self.jobs.get(current.job_id)
        if view is not None and view.state in ("queued", "running"):
            return current
        return None

    def start(self, raw: bytes) -> Tuple[int, Any]:
        try:
            parsed, sentence = read_export_body(raw)
            if parsed is None:
                return 409, _refusal("not_understood", sentence)
            return self._start(*parsed)
        except Exception as exc:
            _log_once(f"POST /exports failed: {type(exc).__name__}: {exc}", exc)
            return 409, _refusal("unexpected",
                                 type_failure_text(KIND, type(exc).__name__))

    def _start(self, text: str, include_raw: bool) -> Tuple[int, Any]:
        snap = self.hub.snapshot()
        problem = results_problem(snap.results_dir)
        if problem:
            return 409, _refusal("no_results", problem)
        folder, refused = check_destination(text, snap.results_dir)
        if refused:
            return 409, _refusal(*refused)
        config = dict(self.config_service.effective_config(snap.status) or {})
        with self._lock:
            running = self.running()
            if running is not None:
                return 409, _refusal("busy", BUSY.format(folder=running.folder))
            holder: Dict[str, str] = {}
            registered = threading.Event()
            try:
                job = self.jobs.submit(KIND, export_job(
                    snap.results_dir, config, folder, include_raw,
                    self.registry, holder, registered), cancellable=True)
                holder["export_id"] = self.registry.add(Path(folder), job.id)
            finally:
                registered.set()
            self._current = ExportRunning(export_id=holder["export_id"],
                                          job_id=job.id, folder=folder)
        return 202, ExportStarted(export_id=holder["export_id"], job=job,
                                  folder=folder)

    def defaults(self) -> ExportDefaults:
        results = self.hub.snapshot().results_dir or ""
        return ExportDefaults(
            folder=os.path.join(results, "reports") if results else "",
            results_dir=results, running=self.running())

    def status(self, export_id: str) -> ExportStatus:
        """The export as this machine reads it; 404 for an id not held."""
        record = self.registry.record(export_id)
        if record is None:
            raise _not_found(UNKNOWN_EXPORT)
        view = self.jobs.get(record.job_id)
        if record.state is not None:
            state, sentence = record.state, record.sentence or ""
        elif view is not None and view.state in ("queued", "running"):
            state = view.state
            sentence = EXPORT_QUEUED if state == "queued" else EXPORT_RUNNING
        elif view is not None:
            # Ended without a sentence of its own (a cancel while queued, an
            # unexpected exception): the job's outcome.
            state, sentence = view.state, view.outcome_text or OUTCOME_LOST
        else:
            state, sentence = "failed", OUTCOME_LOST
        folder = record.report_folder
        available = False
        if folder is not None:
            try:
                available = (folder / "report.html").is_file()
            except OSError:
                available = False
        return ExportStatus(
            export_id=export_id, state=state,
            folder=None if folder is None else str(folder),
            report_available=available, sentence=sentence)

    def report_file(self, export_id: str) -> StreamingResponse:
        if not self.registry.known(export_id):
            raise _not_found(UNKNOWN_EXPORT)
        folder = self.registry.folder(export_id)
        if folder is None:
            raise _not_found(REPORT_NOT_WRITTEN)
        base = reports_loader.real_folder(str(folder))
        opened = None if base is None else reports_loader.open_file_beneath(
            base, ("report.html",), key="export_report", media_type="text/html")
        if opened is None:
            raise _not_found(REPORT_GONE)
        return report_file_response(opened, {
            "Content-Disposition": 'attachment; filename="report.html"'})


def _not_found(sentence: str) -> HTTPException:
    return HTTPException(status_code=404, detail=sentence, headers=_NOSNIFF)


def _json(code: int, model) -> AsciiJSONResponse:
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


_EXPORT_BODY = {
    "required": True,
    "content": {"application/json": {
        "schema": ExportRequest.model_json_schema()}},
}
_GUARD_403 = {403: {"model": WriteRefusalView,
                    "description": "Refused by the guard"}}


def add_export_job_routes(router: APIRouter, hub, config_service,
                          jobs: JobManager) -> None:
    """POST /exports (write guard), GET /exports/defaults and
    GET /exports/{export_id}/report.html (this machine only)."""
    exports = ExportJobs(hub, config_service, jobs)
    local = [Depends(require_local_export_read)]

    @router.post(
        "/exports", status_code=202, response_model=ExportStarted,
        dependencies=[Depends(require_write)],
        openapi_extra={"requestBody": _EXPORT_BODY},
        responses={409: {"model": ExportRefusal,
                         "description": "No export was started"},
                   **_GUARD_403})
    async def export_start(request: Request) -> AsciiJSONResponse:
        """Start an export of the current results folder into a new
        subfolder of ``folder``; follow its job for progress and outcome."""
        raw = await request.body()
        code, answer = await run_in_threadpool(exports.start, raw)
        return _json(code, answer)

    @router.get("/exports/defaults", response_model=ExportDefaults,
                dependencies=local, responses=_GUARD_403)
    def export_defaults() -> AsciiJSONResponse:
        """The export dialog's default folder (``<results>/reports``) and
        the export that is running, if any, for a page to follow."""
        return _json(200, exports.defaults())

    @router.get("/exports/{export_id}", response_model=ExportStatus,
                dependencies=local,
                responses={404: {"description": "No export with this id is held"},
                           **_GUARD_403})
    def export_status(export_id: str) -> AsciiJSONResponse:
        """The export's state, the subfolder it wrote and its full sentence
        (the folder, and the reason a report is not screened or could not be
        written), for this machine only."""
        return _json(200, exports.status(export_id))

    @router.get(
        "/exports/{export_id}/report.html", response_class=StreamingResponse,
        dependencies=local,
        responses={200: {"content": {"text/html": {}},
                         "description": "The report, as an attachment"},
                   404: {"description": "No report for this export id"},
                   **_GUARD_403})
    def export_report(export_id: str) -> StreamingResponse:
        """The ``report.html`` an export wrote, unchanged. Its links to the
        pipeline reports and raw files are relative to its folder."""
        return exports.report_file(export_id)
