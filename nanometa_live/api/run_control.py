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
hub snapshot (the run status and the epoch), the session's effective
configuration (ruling 2; the request carries no configuration), the
readiness service's latest result and the enabled watchlist. The body of
``POST /run/start`` carries only the collision decision, the folder and the
key the dialog showed; one that cannot be read is the refusal
``not_understood``, never 422.

A launch hands the configuration to ``start_async``, which takes it only
when the transition is accepted, and then writes it into the session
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
    RunStartRequest, RunStartResponse, RunStopResponse)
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


def _log_once(message: str, exc: BaseException) -> None:
    """Log ``message`` with its traceback, once per distinct text."""
    if message in _logged:
        return
    if len(_logged) >= _LOGGED_MAX:
        _logged.clear()
    _logged.add(message)
    logger.error("%s", message, exc_info=exc)


def _entries(config: Optional[Mapping[str, Any]]):
    """The enabled watchlist as the readiness service reads it, or None
    (then read again by whoever needs it) when it cannot be read."""
    try:
        return watchlist_entries_snapshot(dict(config) if config else None)
    except Exception:
        logger.exception("Run control: reading the watchlist failed")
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
    sentence; one that raised, with the exception's type only. Progress is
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
        message = outcome.get("message") or ""
        if not outcome.get("success"):
            raise JobFailed(message or f"The {kind} could not be completed.")
        return message
    return run


# --------------------------------------------------------------------------- #
# The decisions
# --------------------------------------------------------------------------- #

class RunControl:
    """The objects the run-control routes read and act on."""

    def __init__(self, hub, session, backend, readiness, jobs: JobManager):
        self.hub = hub
        self.session = session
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
        config = self.session.effective_config(snap.status)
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
        # Correction R8: the session holds what was launched, with its folder.
        self.session.adopt_launch(plan.config)
        job = self.jobs.submit("start", follow_transition(
            self.backend, tid, "start", START_PROGRESS))
        return 202, RunStartResponse(epoch=snap.epoch, outdir=plan.outdir,
                                     job=job, collision=None, refusal=None)

    def stop(self) -> Tuple[int, RunStopResponse]:
        epoch = 0
        try:
            snap = self.hub.snapshot()
            epoch = snap.epoch
            refusal = rc.plan_stop(status=snap.status, backend=self.backend)
            if refusal is None:
                ok, _message, tid = self.backend.stop_async()
                if ok:
                    job = self.jobs.submit("stop", follow_transition(
                        self.backend, tid, "stop", STOP_PROGRESS))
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
            config = self.session.effective_config(snap.status)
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
            403: {"description": "Refused by the write guard"}})
    async def run_start(request: Request) -> JSONResponse:
        """Start the session's configuration, or answer why not.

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
                   403: {"description": "Refused by the write guard"}})
    def run_stop() -> JSONResponse:
        """Stop the active run, or answer why not. The body is ignored."""
        code, answer = control.stop()
        return _json(code, answer)
