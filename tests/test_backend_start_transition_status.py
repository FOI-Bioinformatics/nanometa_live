"""A start in flight is reported as starting, not as an idle backend.

The Start click launches ``start()`` in a daemon thread that needs several
seconds (parameter files, ``nextflow -version``, lock, subprocess). Until it
finished, ``get_status()`` answered ``running: False``, so the first poll
replaced the optimistic ``starting`` write in the browser (observed
2026-11-26: RUNNING at 0.76 s, STANDBY at 4.47 s, RUNNING at 13.94 s).
"""
import threading
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.viewmodels.run import status_signature
from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit


def _wait_done(backend):
    for _ in range(200):
        if not backend.transition_in_progress():
            return
        threading.Event().wait(0.01)
    raise AssertionError("transition did not finish")


@pytest.fixture
def blocked(tmp_path):
    """A manager whose start() blocks until released; yields (bm, release)."""
    bm = BackendManager(str(tmp_path / "data"))
    gate = threading.Event()
    outcome = {"result": (False, "refused"), "effect": None}

    def fake_start(profile=None, resume=False):
        gate.wait(5)
        if outcome["effect"]:
            outcome["effect"](bm)
        return outcome["result"]

    bm.start = fake_start
    yield bm, gate, outcome
    gate.set()
    _wait_done(bm)


def test_status_reports_a_start_in_flight(blocked):
    bm, gate, _ = blocked
    assert bm.start_async()[0]
    st = bm.get_status()
    assert st["running"] is True
    assert st["starting"] is True
    assert st["pipeline_status"] == "starting"
    datetime.fromisoformat(st["start_time"])


def test_start_time_is_stable_during_the_launch(blocked):
    bm, _, _ = blocked
    bm.start_async()
    first = bm.get_status()
    threading.Event().wait(0.05)
    second = bm.get_status()
    assert first["start_time"] == second["start_time"]
    assert status_signature(first) == status_signature(second)


def test_internal_status_is_not_marked_running(blocked):
    bm, _, _ = blocked
    bm.start_async()
    bm.get_status()
    assert not bm.status.get("running")
    assert not bm.status.get("starting")


def test_failed_launch_returns_to_not_running(blocked):
    bm, gate, _ = blocked
    bm.start_async()
    gate.set()
    _wait_done(bm)
    st = bm.get_status()
    assert not st.get("running")
    assert not st.get("starting")


def test_successful_launch_hands_over_to_the_real_status(blocked):
    bm, gate, outcome = blocked
    outcome["result"] = (True, "ok")
    outcome["effect"] = lambda b: b.status.__setitem__("running", True)
    bm.start_async()
    gate.set()
    _wait_done(bm)
    st = bm.get_status()
    assert st["running"] is True
    assert not st.get("starting")


def test_stop_transition_gets_no_overlay(tmp_path):
    bm = BackendManager(str(tmp_path / "data"))
    gate = threading.Event()
    bm.stop = lambda: (gate.wait(5), (True, "stopped"))[1]
    try:
        bm.stop_async()
        st = bm.get_status()
        assert not st.get("running")
        assert not st.get("starting")
    finally:
        gate.set()
        _wait_done(bm)


def test_update_backend_status_keeps_the_starting_state(blocked):
    from nanometa_live.app.callbacks.status import register_status
    bm, _, _ = blocked
    app = make_callback_app(lambda a: register_status(a, bm))
    fn = get_callback_fn(app, "backend-status.data")
    bm.start_async()
    previous = {"running": True, "starting": True,
                "pipeline_status": "starting",
                "start_time": datetime.now().isoformat()}
    try:
        result = fn(1, None, previous)
    except PreventUpdate:
        return
    assert result["running"] is True


def test_hub_reports_an_active_run_during_a_launch(blocked, tmp_path):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    bm, _, _ = blocked
    never_created = tmp_path / "results" / "never"
    bm.config = {"results_dir_override": str(never_created),
                 "nanopore_output_directory": str(tmp_path / "in")}
    session = ActiveSession(bm, None)
    hub = StateHub(bm, session)
    bm.start_async()
    hub.tick()
    snap = hub.snapshot()
    assert snap.run.run_state == "ACTIVE"
    state = getattr(snap.verdict, "state", None)
    assert state in ("SCREENING", "STANDBY"), snap.verdict


def _stopped_previous(bm):
    bm.status.update({
        "running": False, "pipeline_status": "stopped",
        "stop_reason": "operator", "ended_at": "2026-11-26T10:00:00",
        "errors": ["boom"],
    })
    # get_status() mirrors the launcher's counts into bm.status.
    bm.workflow_manager.status["processes_failed"] = 2
    bm.workflow_manager.status["failed_tasks"] = ["CHOPPER (barcode06)"]


def test_launch_does_not_carry_the_previous_runs_end_state(blocked):
    bm, _, _ = blocked
    _stopped_previous(bm)
    real = bm.get_status()
    assert real["stopped_run"] is True and real["processes_failed"] == 2
    bm.start_async()
    st = bm.get_status()
    assert not st["stopped_run"]
    assert not st["completed"]
    assert st["stop_reason"] is None
    assert st["ended_at"] is None
    assert st["errors"] == []
    assert st["processes_failed"] == 0
    assert st["failed_tasks"] == []
    # The internal record is untouched.
    assert bm.status["stop_reason"] == "operator"
    assert bm.status["errors"] == ["boom"]
    assert bm.status["processes_failed"] == 2
    assert bm.status["failed_tasks"] == ["CHOPPER (barcode06)"]


def test_failed_launch_reports_the_previous_stop_again(blocked):
    bm, gate, _ = blocked
    _stopped_previous(bm)
    bm.start_async()
    gate.set()
    _wait_done(bm)
    st = bm.get_status()
    assert not st.get("running")
    assert st["stopped_run"] is True
    assert st["stop_reason"] == "operator"


def test_start_while_really_running_gets_no_starting_key(blocked):
    bm, _, _ = blocked
    bm.status["running"] = True
    bm.start_async()
    st = bm.get_status()
    assert st["running"] is True
    assert not st.get("starting")


def test_a_start_transition_calls_the_hook_at_begin_and_end(blocked):
    bm, gate, _ = blocked
    calls = []
    bm.on_transition = lambda: calls.append(bm.transition_in_progress())
    assert bm.start_async()[0]
    assert calls == [True]
    gate.set()
    _wait_done(bm)
    for _ in range(200):
        if len(calls) == 2:
            break
        threading.Event().wait(0.01)
    assert calls == [True, False]


def test_a_failing_hook_does_not_break_the_transition(blocked):
    bm, gate, _ = blocked

    def boom():
        raise RuntimeError("hub gone")

    bm.on_transition = boom
    assert bm.start_async()[0]
    gate.set()
    _wait_done(bm)
    assert bm.consume_transition_result() is not None
