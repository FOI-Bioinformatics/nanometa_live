"""The readiness badge label: decided once in Python, shown by Dash and sent by the API.

``readiness_badge`` (viewmodels/readiness.py) names what is wrong ("2
blocking", "1 warning") rather than a passed/total count, which operators read
as a count of failures. The Dash header pill and ``GET /api/v1/run/readiness``
both take their label from it. The golden table holds the literal strings, so
the test cannot pass by comparing the function with itself.
"""

from unittest.mock import MagicMock

import dash_bootstrap_components as dbc
import pytest
from dash import Dash

from dash_test_utils import get_callback_fn
from nanometa_live.app.callbacks.readiness import register_readiness
from nanometa_live.viewmodels.readiness import (
    empty_readiness_state,
    not_checked_snapshot,
)

pytestmark = pytest.mark.unit


def _check(name, passed, severity):
    return {"name": name, "passed": passed, "severity": severity, "message": f"{name} message"}


def _state(checks, ready):
    failed = [c for c in checks if not c["passed"]]
    critical = [c for c in failed if c["severity"] == "critical"]
    return {
        "ready": ready,
        "summary": {"total": len(checks), "passed": len(checks) - len(failed),
                    "failed": len(failed), "critical_failures": len(critical),
                    "warnings": len(failed) - len(critical)},
        "checks": checks,
        "computed_at": 1.0,
        "error": None,
    }


DB_OK = _check("Kraken2 Database", True, "critical")
DB_MISSING = _check("Kraken2 Database", False, "critical")
MEMORY_SHORT = _check("Database Memory", False, "critical")
DOCKER = _check("Docker", False, "warning")
GTDB = _check("GTDB API", False, "warning")

# state -> (label, level, note, Bootstrap colour, icon class), as the Dash pill
# rendered them before the label moved into the view model.
GOLDEN = {
    "unknown": (empty_readiness_state("docker info hung"),
                "Unknown", "unknown", "Error: docker info hung", "secondary", "bi bi-dash-circle me-1"),
    "unconfigured": (empty_readiness_state("No configuration loaded"),
                     "Not configured", "unconfigured", "Load a configuration to see readiness checks.",
                     "secondary", "bi bi-dash-circle me-1"),
    "checking_empty": ({}, "Checking...", "checking", "Running readiness checks...",
                       "secondary", "bi bi-hourglass-split me-1"),
    "checking_never_computed": (not_checked_snapshot().state, "Checking...", "checking",
                                "Running readiness checks...", "secondary", "bi bi-hourglass-split me-1"),
    "ready": (_state([DB_OK, DOCKER], ready=True), "Ready", "ready", None,
              "success", "bi bi-check-circle-fill me-1"),
    "blocking": (_state([DB_MISSING, MEMORY_SHORT, DOCKER], ready=False), "2 blocking", "blocking", None,
                 "danger", "bi bi-exclamation-triangle-fill me-1"),
    "one_warning": (_state([DB_OK, DOCKER], ready=False), "1 warning", "warning", None,
                    "warning", "bi bi-exclamation-triangle-fill me-1"),
    "two_warnings": (_state([DB_OK, DOCKER, GTDB], ready=False), "2 warnings", "warning", None,
                     "warning", "bi bi-exclamation-triangle-fill me-1"),
}


@pytest.mark.parametrize("case", sorted(GOLDEN))
def test_readiness_badge_gives_the_golden_label(case):
    from nanometa_live.viewmodels.readiness import ReadinessBadge, readiness_badge
    state, label, level, note, _, _ = GOLDEN[case]
    assert readiness_badge(state) == ReadinessBadge(label=label, level=level, note=note)


def test_none_is_checking():
    from nanometa_live.viewmodels.readiness import readiness_badge
    assert readiness_badge(None).label == "Checking..."


def test_the_six_levels_are_the_literal():
    from typing import get_args

    from nanometa_live.viewmodels.readiness import ReadinessLevel
    assert set(get_args(ReadinessLevel)) == {
        "ready", "blocking", "warning", "unknown", "unconfigured", "checking"}
    assert {GOLDEN[c][2] for c in GOLDEN} == set(get_args(ReadinessLevel))


@pytest.fixture(scope="module")
def render():
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
               suppress_callback_exceptions=True)
    register_readiness(app, MagicMock())
    return get_callback_fn(app, "readiness-badge")


@pytest.mark.parametrize("case", sorted(GOLDEN))
def test_the_dash_pill_shows_the_function_label_unchanged(case, render):
    from nanometa_live.viewmodels.readiness import readiness_badge
    state, label, _, note, colour, icon = GOLDEN[case]
    children, color, popover = render(state)
    assert children[0].className == icon
    assert children[1] == label == readiness_badge(state).label
    assert color == colour
    if note is not None:
        assert popover.children == note == readiness_badge(state).note
        assert popover.className == ("text-danger small" if case == "unknown" else "text-muted small")


@pytest.mark.parametrize("case", ["checking_never_computed", "unknown", "blocking", "ready"])
def test_the_api_sends_the_badge(case):
    from nanometa_live.api.models import ReadinessResponse
    from nanometa_live.viewmodels.readiness import ReadinessSnapshot
    state, label, level, note, _, _ = GOLDEN[case]
    if case == "checking_never_computed":
        snapshot = not_checked_snapshot()
    else:
        snapshot = ReadinessSnapshot(state=state, ts=1.0, fingerprint="fp", checked=True)
    body = ReadinessResponse.from_snapshot(1, snapshot, []).model_dump(mode="json")
    assert body["badge"] == {"label": label, "level": level, "note": note}


def test_the_route_sends_checking_before_any_check():
    from fastapi.testclient import TestClient

    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.viewmodels.readiness import ReadinessService

    class Backend:
        status, config = {}, None

        def get_status(self):
            return {}

    def client(service):
        backend = Backend()
        session = ConfigService(None, backend=backend)
        return TestClient(create_api(backend, session, StateHub(backend, session, readiness=service)))

    body = client(ReadinessService()).get("/api/v1/run/readiness").json()
    assert body["checked"] is False
    assert body["badge"] == {"label": "Checking...", "level": "checking",
                             "note": "Running readiness checks..."}
    service = ReadinessService()
    state, *_ = GOLDEN["blocking"]
    assert service.adopt({**state, "computed_at": 5000.0}, "fp")
    assert client(service).get("/api/v1/run/readiness").json()["badge"] == {
        "label": "2 blocking", "level": "blocking", "note": None}


def test_the_page_claims_nothing_before_the_first_answer(render):
    """The layout said "Ready" beside an enabled Start until the first
    callbacks had answered, 1 to 5 s after a page was opened, whatever the
    checks found (Task 14 review of plan 4g, R31)."""
    from nanometa_live.app.components.header import create_header
    header = create_header()
    badge, start = header["readiness-badge"], header["start-stop-button"]
    children, color, _popover = render(None)
    assert [str(c) for c in badge.children] == [str(c) for c in children]
    assert badge.color == color
    assert start.disabled is True
