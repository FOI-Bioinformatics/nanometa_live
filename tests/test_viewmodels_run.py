import pytest
from types import SimpleNamespace

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("status,expected", [
    ({"running": True, "pipeline_status": "error"}, "ACTIVE"),
    ({"pipeline_status": "error"}, "ERROR"),
    ({"completed": True}, "COMPLETE"),
    ({"stopped_run": True}, "STOPPED"),
    ({}, "STANDBY"),
    (None, "STANDBY"),
])
def test_live_run_state(status, expected):
    from nanometa_live.viewmodels.run import live_run_state
    assert live_run_state(status) == expected


@pytest.mark.parametrize("state,color", [
    ("ACTIVE", "success"), ("ERROR", "danger"), ("COMPLETE", "info"),
    ("STOPPED", "warning"), ("STANDBY", "secondary"),
])
def test_colors(state, color, monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(run, "live_run_state", lambda s: state)
    monkeypatch.setattr(run, "previous_run_status", lambda d: None)
    assert run.resolve_run_state({}, {}).color == color


def test_standby_adopts_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(
        run, "previous_run_status",
        lambda d: SimpleNamespace(run_state="stopped", duration_s=91.0))
    view = run.resolve_run_state({"main_dir": "/x"}, {})
    assert (view.run_state, view.color) == ("STOPPED", "warning")
    assert view.from_previous_run is True
    assert view.previous_duration_s == 91.0


def test_a_live_run_never_reads_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    def boom(_):
        raise AssertionError("previous_run_status read during a live run")
    monkeypatch.setattr(run, "previous_run_status", boom)
    assert run.resolve_run_state({"main_dir": "/x"}, {"running": True}).run_state == "ACTIVE"


def test_signature_ignores_last_update():
    from nanometa_live.viewmodels.run import status_signature
    assert status_signature({"running": True, "last_update": 1}) == \
        status_signature({"running": True, "last_update": 2})


_PREV = SimpleNamespace(
    run_state="completed", started_at="2026-09-01T23:00:00",
    ended_at="2026-09-01T23:01:31", duration_s=91, stop_reason=None)

HEADER_CASES = [
    pytest.param({"running": True, "files_processed": 3, "files_waiting": 5},
                 {"processing_mode": "batch"}, id="running-batch"),
    pytest.param({"running": True, "files_processed": 7, "files_waiting": 5},
                 {"processing_mode": "realtime"}, id="running-realtime"),
    pytest.param({"running": False, "pipeline_status": "error",
                  "errors": ["boom"]}, {}, id="error"),
    pytest.param({"pipeline_status": "completed", "processes_failed": 2,
                  "failed_tasks": ["A (x)"]}, {}, id="completed-skipped"),
    pytest.param({"stopped_run": True, "stop_reason": "operator",
                  "ended_at": "2026-09-01T23:23:45", "files_processed": 58},
                 {"processing_mode": "realtime"}, id="stopped"),
    pytest.param({"running": False}, {"visualization_only": True},
                 id="visualization"),
    pytest.param({"running": False}, {}, id="idle"),
    pytest.param(None, {}, id="none"),
]


class TestHeaderStatus:
    @pytest.mark.parametrize("status,config", HEADER_CASES)
    @pytest.mark.parametrize("previous", [None, _PREV], ids=["no-prev", "prev"])
    def test_dash_header_equals_the_view_model(self, status, config, previous,
                                               monkeypatch):
        from dataclasses import astuple
        from unittest.mock import MagicMock
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from nanometa_live.viewmodels import run
        from tests.dash_test_utils import get_callback_fn

        monkeypatch.setattr(run, "previous_run_status", lambda d: previous)
        app = Dash(__name__)
        register_status(app, MagicMock())
        fn = get_callback_fn(app, "status-indicator",
                             input_contains="backend-status")
        assert tuple(fn(status, config)) == astuple(
            run.header_status(status, config))

    def test_standby_text_when_idle_without_a_previous_run(self, monkeypatch):
        from nanometa_live.viewmodels import run
        monkeypatch.setattr(run, "previous_run_status", lambda d: None)
        assert run.header_status({"running": False}, {}).text == "STANDBY"

    def test_api_form_omits_the_clock_reading(self):
        from nanometa_live.viewmodels.run import header_status
        with_clock = header_status({"running": True, "last_update": 1.0}, {})
        without = header_status({"running": True, "last_update": 1.0}, {},
                                include_last_update=False)
        assert "Last update" in with_clock.details
        assert "Last update" not in without.details
