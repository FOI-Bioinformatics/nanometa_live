"""Run-state view model.

Decides which of five run states the dashboard shows, from the backend
status and, when the backend is idle, the outcome of the previous run
recorded in the results folder.
"""
import json
from typing import Any, Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.previous_run import previous_run_status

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


class RunStateView(BaseModel):
    run_state: RunState
    color: Literal["success", "danger", "info", "warning", "secondary"]
    from_previous_run: bool = False
    previous_duration_s: Optional[float] = None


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
    return RunStateView(run_state=state, color=_COLORS[state])


class RunStatus(BaseModel):
    """Backend status: the fields this API's consumers read are typed.

    Other backend keys pass through as extras and are typed when a
    consumer needs them.
    """
    model_config = ConfigDict(extra="allow")

    running: bool = False
    pipeline_status: str = "stopped"
    completed: bool = False
    stopped_run: bool = False
    stop_reason: Optional[str] = None
    errors: list[str] = []
