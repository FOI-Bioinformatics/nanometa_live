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
