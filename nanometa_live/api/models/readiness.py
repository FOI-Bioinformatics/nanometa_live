"""The readiness checklist response."""

from dataclasses import asdict
from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.readiness import (
    ReadinessLevel, ReadinessSnapshot, readiness_badge)


#: The values of ``readiness_checker.Severity`` (pinned by a test).
SeverityName = Literal["critical", "warning", "info"]


class ReadinessCheckView(BaseModel):
    name: str
    passed: bool
    severity: SeverityName
    message: str


class ReadinessSummary(BaseModel):
    total: int
    passed: int
    failed: int
    critical_failures: int
    warnings: int


class ReadinessBadgeView(BaseModel):
    """What the readiness badge says: ``readiness_badge`` decides it.

    ``label`` is shown verbatim ("Ready", "2 blocking", "1 warning",
    "Unknown", "Not configured", "Checking..."); ``level`` is what a client
    colours and picks an icon for; ``note`` explains a badge with no checks.
    """
    label: str
    level: ReadinessLevel
    note: Optional[str] = None


class ReadinessResponse(BaseModel):
    """The readiness checklist as the readiness service last computed it.

    ``checked`` is False until a check has run; ``computed_at`` (seconds
    since the epoch) is then null. ``blocks_start`` is what the Start gate
    (``readiness_blocks_start``) would answer for the state the readiness
    service holds and the active configuration: the refusal reasons, or an
    empty list when a start would proceed. The dashboard's Start reads its
    tab's copy of the checklist, which follows the service on that tab's
    polling interval (10 s during a run, 60 s otherwise, paused while the
    tab is hidden), so the two answers can differ for up to that interval.
    ``badge`` is the label the Dash header shows for
    the same state; a state never computed has no checks and no error, so
    its badge is "Checking...".
    """
    epoch: int
    checked: bool
    ready: bool
    summary: ReadinessSummary
    checks: List[ReadinessCheckView]
    computed_at: Optional[float]
    error: Optional[str]
    blocks_start: List[str]
    badge: ReadinessBadgeView

    @classmethod
    def from_snapshot(cls, epoch: int, snapshot: ReadinessSnapshot,
                      blocks_start: List[str]) -> "ReadinessResponse":
        state = snapshot.state
        summary = state.get("summary") or {}
        return cls(
            epoch=epoch,
            checked=snapshot.checked,
            ready=bool(state.get("ready", False)),
            summary=ReadinessSummary(**{
                k: int(summary.get(k) or 0)
                for k in ReadinessSummary.model_fields}),
            checks=[ReadinessCheckView(
                name=c.get("name", ""), passed=bool(c.get("passed")),
                severity=c.get("severity"), message=c.get("message", ""))
                for c in state.get("checks") or []],
            computed_at=(state.get("computed_at") if snapshot.checked
                         else None),
            error=state.get("error"),
            blocks_start=list(blocks_start),
            badge=ReadinessBadgeView(**asdict(readiness_badge(state))),
        )
