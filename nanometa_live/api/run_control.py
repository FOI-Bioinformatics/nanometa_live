"""Run control through the API (plan 4a): ``POST /run/start``,
``POST /run/stop`` and the ``controls`` of ``GET /run/status``.

Both write routes take the write guard and answer within the request:

- 202 with a job when a start or stop began. The start or stop itself runs
  in the backend's transition thread (``start_async``/``stop_async``); the
  job only follows its outcome (``transition_outcome``), so the route
  returns as soon as the backend has accepted the transition.
- 409 with a collision (``POST /run/start`` only) or a refusal, whose words
  come from ``viewmodels/run_control.py``.
- 409 with the refusal ``unexpected`` for an exception while deciding,
  named by its type only and logged once per message. Never 500.

Every answer re-decides from the server's state (ruling 3 of plan 4a): one
hub snapshot (the run status and the epoch), the configuration service's effective
configuration (ruling 2; the request carries no configuration), the
readiness service's latest result and the enabled watchlist. The body of
``POST /run/start`` carries only the collision decision, the folder and the
key the dialog showed; one that cannot be read is the refusal
``not_understood``, never 422.

A launch hands the configuration to ``start_async``, which takes it only
when the transition is accepted, and then writes it into the configuration service
(Correction R8), so the pages follow the run's folder after it ends.

Nothing here runs in the hub's tick.
"""

import json
import logging
import time
from typing import Any, Callable, Mapping, Optional, Tuple

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from nanometa_live.api.jobs import JobFailed, JobManager, type_failure_text
from nanometa_live.api.models.run_control import (
    UNEXPECTED_CODE, CollisionView, RefusalView, RunControlsView,
    RunStartRequest, RunStartResponse, RunStopResponse, WriteRefusalView)
from nanometa_live.api.write_guard import require_write
from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot
from nanometa_live.viewmodels import run_control as rc

logger = logging.getLogger(__name__)

START_PROGRESS = "Starting the pipeline..."
STOP_PROGRESS = "Stopping the pipeline; this can take up to 30 seconds."
UNEXPECTED_TITLE = "Not completed"
CONTROLS_FAILED = "The controls could not be determined: {}."
#: Seconds between two reads of a transition's outcome by its job.
OUTCOME_POLL_S = 0.1

_LOGGED_MAX = 256
_logged: set = set()


#: Backend sentences that end with an exception's text (which can name a
#: path): ``BackendManager._acquire_lock`` and
#: ``BackendTransitions._folder_in_use`` ("Error acquiring lock"),
#: ``NextflowManager.setup`` ("Invalid JSON configuration", "Setup error",
#: "Invalid YAML configuration"), ``NextflowManager.start`` / ``.stop``
#: ("Start error", "Stop error") and its engine checks ("Docker error",
#: "Error checking Docker", "Error checking Conda"). A job's outcome keeps
#: the prefix and says where the text went; Dash shows the full text.
EXCEPTION_TEXT_PREFIXES = (
    "Error acquiring lock", "Invalid JSON configuration", "Setup error",
    "Invalid YAML configuration", "Start error", "Stop error", "Docker error",
    "Error checking Docker", "Error checking Conda")
SEE_THE_LOG = "see the log."


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """Log ``message`` (with ``exc``'s traceback), once per distinct text."""
    if message in _logged:
        return
    if len(_logged) >= _LOGGED_MAX:
        _logged.clear()
    _logged.add(message)
    logger.error("%s", message, exc_info=exc)


#: Where ``BackendManager._held_lock_message`` appends the lock's record
#: (user, host name, PIDs): a job's outcome stops there, because
#: ``GET /jobs/{id}`` can be read from a network page; Dash's toast and the
#: log keep the record (final fix wave of plan 4a, S-M5).
LOCK_RECORD = "\nLock info:"

#: The note a start that failed after its archive appends (Task 3,
#: ``BackendTransitions._start_transition``); the only text kept after a
#: sentence whose exception text is removed.
ARCHIVE_NOTE = "\nPrevious results archived to "


def outcome_sentence(kind: str, message: str) -> str:
    """The backend's outcome ``message`` without exception text.

    A message in one of ``EXCEPTION_TEXT_PREFIXES`` keeps its prefix and
    reads "<prefix>: see the log."; everything after the prefix is dropped
    (an exception's text can span lines, as a YAML parse error does, and
    carry a path and a file's contents) except a trailing archive note. A
    held-lock refusal ends before the lock's record (``LOCK_RECORD``). The
    full message is logged once. Every other sentence passes unchanged.
    """
    body, note, archive_path = message.rpartition(ARCHIVE_NOTE)
    if not note:                     # no archive note: all of it is the body
        body, archive_path = message, ""
    for prefix in EXCEPTION_TEXT_PREFIXES:
        if body.startswith(prefix + ":"):
            _log_once(f"The {kind} did not complete: {message}")
            return f"{prefix}: {SEE_THE_LOG}{note}{archive_path}"
    if LOCK_RECORD in body:
        _log_once(f"The {kind} did not complete: {message}")
        return f"{body.partition(LOCK_RECORD)[0]}{note}{archive_path}"
    return message


def _entries(config: Optional[Mapping[str, Any]]):
    """The enabled watchlist as the readiness service reads it, or None
    (then read again by whoever needs it) when it cannot be read. A failure
    is logged once per message: ``GET /run/status`` reads it per request."""
    try:
        return watchlist_entries_snapshot(dict(config) if config else None)
    except Exception as exc:
        _log_once(f"Run control: reading the watchlist failed: "
                  f"{type(exc).__name__}: {exc}", exc)
        return None


def _transition_in_progress(backend) -> bool:
    try:
        return backend.transition_in_progress() is True
    except Exception:
        return False


def unexpected_refusal(kind: str, exc: BaseException) -> RefusalView:
    """The refusal of a start or stop whose decision raised: the type only."""
    return RefusalView(title=UNEXPECTED_TITLE,
                       message=type_failure_text(kind, type(exc).__name__),
                       code=UNEXPECTED_CODE, level="danger")


def read_start_body(raw: bytes) -> Optional[Tuple[Any, Any, Any]]:
    """``(decision, outdir, key)`` of a start request, or None when the body
    is not a JSON object. A missing or empty body, or ``null``, is a first
    press. The values are not checked here: ``plan_start`` refuses an
    unknown decision and a folder or key that is not text."""
    if not raw or not raw.strip():
        return None, None, None
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    if body is None:
        return None, None, None
    if not isinstance(body, dict):
        return None
    return body.get("decision"), body.get("outdir"), body.get("key")


# --------------------------------------------------------------------------- #
# Following a transition
# --------------------------------------------------------------------------- #

def follow_transition(backend, transition_id: int, kind: str,
                      progress: str) -> Callable[[Callable[[str], None]], str]:
    """A job function: report ``progress``, wait for the transition to end,
    and return its outcome sentence.

    A transition that failed ends the job as failed with the backend's
    sentence, without exception text (``outcome_sentence``); one that
    raised, with the exception's type only. Progress is
    reported before the wait and no lock is held then (the job manager's
    lock rule).
    """
    def run(report: Callable[[str], None]) -> str:
        report(progress)
        while True:
            outcome = backend.transition_outcome(transition_id)
            if outcome is None:
                raise JobFailed(f"The outcome of the {kind} is no longer "
                                f"held by the server.")
            if outcome.get("done"):
                break
            time.sleep(OUTCOME_POLL_S)
        if outcome.get("exception"):
            raise JobFailed(type_failure_text(kind, outcome["exception"]))
        message = outcome_sentence(kind, outcome.get("message") or "")
        if not outcome.get("success"):
            raise JobFailed(message or f"The {kind} could not be completed.")
        return message
    return run


# --------------------------------------------------------------------------- #
# The decisions
# --------------------------------------------------------------------------- #

class RunControl:
    """The objects the run-control routes read and act on."""

    def __init__(self, hub, config_service, backend, readiness, jobs: JobManager):
        self.hub = hub
        self.config_service = config_service
        self.backend = backend
        self.readiness = readiness
        self.jobs = jobs

    def start(self, parsed: Optional[Tuple[Any, Any, Any]]
              ) -> Tuple[int, RunStartResponse]:
        epoch = 0
        try:
            snap = self.hub.snapshot()
            epoch = snap.epoch
            if parsed is None:
                return 409, _start_refusal(epoch, rc.not_understood_refusal())
            return self._start(snap, *parsed)
        except Exception as exc:
            _log_once(f"POST /run/start failed: {type(exc).__name__}: {exc}", exc)
            return 409, RunStartResponse(
                epoch=epoch, outdir=None, job=None, collision=None,
                refusal=unexpected_refusal("start", exc))

    def _start(self, snap, decision, outdir, key
               ) -> Tuple[int, RunStartResponse]:
        config = self.config_service.effective_config(snap.status)
        entries = _entries(config)
        plan = rc.plan_start(
            config=config, status=snap.status,
            readiness=self.readiness.latest(), entries=entries,
            decision=decision, decided_outdir=outdir, decided_key=key,
            backend=self.backend)
        if plan.kind == "refuse":
            if plan.refusal.code in rc.READINESS_REFUSAL_CODES:
                # The plan is pure; the caller asks for the check of the
                # configuration it planned for (ruling 4).
                self.readiness.submit(dict(config), entries)
            return 409, _start_refusal(snap.epoch, plan.refusal)
        if plan.kind == "collision":
            return 409, RunStartResponse(
                epoch=snap.epoch, outdir=plan.outdir, job=None,
                collision=CollisionView.from_view(plan.collision), refusal=None)
        ok, _message, tid = self.backend.start_async(
            resume=plan.resume,
            archive_outdir=plan.outdir if plan.archive else None,
            config=dict(plan.config))
        if not ok:
            # Another start began between the plan and the launch.
            return 409, _start_refusal(
                snap.epoch, rc.in_progress_refusal(decision is not None))
        # The start is accepted and runs: nothing below may turn the answer
        # into a refusal.
        self._adopt_if_taken(tid, plan.config)
        job = self._submit("start", tid, START_PROGRESS)
        return 202, RunStartResponse(epoch=snap.epoch, outdir=plan.outdir,
                                     job=job, collision=None, refusal=None)

    def _adopt_if_taken(self, tid: int, config) -> None:
        """Correction R8: the configuration service holds what was launched, with its
        folder, when the backend took that configuration. It declines it
        when a run became active after the hub's last tick; the configuration service
        then keeps its own."""
        try:
            outcome = self.backend.transition_outcome(tid) or {}
            if outcome.get("config_taken"):
                self.config_service.adopt_launch(config)
        except Exception as exc:
            _log_once(f"Adopting the launched configuration failed: "
                      f"{type(exc).__name__}: {exc}", exc)

    def _submit(self, kind: str, tid: int, progress: str):
        """The job following transition ``tid``, or None when it could not
        be made: the transition runs regardless, so the answer stays 202
        and the run status reports it."""
        try:
            return self.jobs.submit(kind, follow_transition(
                self.backend, tid, kind, progress))
        except Exception as exc:
            _log_once(f"Submitting the {kind} job failed: "
                      f"{type(exc).__name__}: {exc}", exc)
            return None

    def stop(self) -> Tuple[int, RunStopResponse]:
        epoch = 0
        try:
            snap = self.hub.snapshot()
            epoch = snap.epoch
            refusal = rc.plan_stop(status=snap.status, backend=self.backend)
            if refusal is None:
                ok, _message, tid = self.backend.stop_async()
                if ok:
                    job = self._submit("stop", tid, STOP_PROGRESS)
                    return 202, RunStopResponse(epoch=epoch, job=job,
                                                refusal=None)
                refusal = rc.in_progress_refusal(False)
            return 409, RunStopResponse(
                epoch=epoch, job=None, refusal=RefusalView.from_view(refusal))
        except Exception as exc:
            _log_once(f"POST /run/stop failed: {type(exc).__name__}: {exc}", exc)
            return 409, RunStopResponse(epoch=epoch, job=None,
                                        refusal=unexpected_refusal("stop", exc))

    def controls(self, snap) -> RunControlsView:
        """The controls of ``GET /run/status``, from the same snapshot.

        A start or stop in progress makes both unavailable, whatever the
        held status says: the status reports a start in flight but not a
        stop (``plan_stop`` would refuse the second Stop).
        """
        try:
            status = dict(snap.status or {})
            if _transition_in_progress(self.backend):
                status["starting"] = True
            config = self.config_service.effective_config(snap.status)
            return RunControlsView.from_controls(rc.run_controls(
                config=config, status=status, readiness=snap.readiness,
                entries=_entries(config)))
        except Exception as exc:
            _log_once(f"Run controls failed: {type(exc).__name__}: {exc}", exc)
            return RunControlsView.unavailable(
                CONTROLS_FAILED.format(type(exc).__name__))


def _start_refusal(epoch: int, refusal) -> RunStartResponse:
    return RunStartResponse(epoch=epoch, outdir=None, job=None, collision=None,
                            refusal=RefusalView.from_view(refusal))


def _json(code: int, model) -> JSONResponse:
    return JSONResponse(model.model_dump(mode="json"), status_code=code)


_START_BODY = {
    "required": False,
    "content": {"application/json": {
        "schema": RunStartRequest.model_json_schema()}},
}


def add_run_control_routes(router: APIRouter, control: RunControl) -> None:
    """POST /run/start and POST /run/stop, each behind the write guard."""

    @router.post(
        "/run/start", status_code=202, response_model=RunStartResponse,
        dependencies=[Depends(require_write)],
        openapi_extra={"requestBody": _START_BODY},
        responses={
            409: {"model": RunStartResponse,
                  "description": "A collision to decide, or a refusal"},
            403: {"model": WriteRefusalView,
                  "description": "Refused by the write guard"}})
    async def run_start(request: Request) -> JSONResponse:
        """Start the process's configuration, or answer why not.

        The body is optional: ``{"decision": "archive" | "continue",
        "outdir": <the folder the dialog showed>, "key": <the key it
        showed>}`` after a collision; missing for a first press.
        """
        parsed = read_start_body(await request.body())
        code, answer = await run_in_threadpool(control.start, parsed)
        return _json(code, answer)

    @router.post(
        "/run/stop", status_code=202, response_model=RunStopResponse,
        dependencies=[Depends(require_write)],
        responses={409: {"model": RunStopResponse,
                         "description": "A refusal"},
                   403: {"model": WriteRefusalView,
                  "description": "Refused by the write guard"}})
    def run_stop() -> JSONResponse:
        """Stop the active run, or answer why not. The body is ignored."""
        code, answer = control.stop()
        return _json(code, answer)
