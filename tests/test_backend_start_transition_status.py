"""A start in flight is reported as starting, not as an idle backend.

The Start click launches ``start()`` in a daemon thread that needs several
seconds (parameter files, ``nextflow -version``, lock, subprocess). Until it
finished, ``get_status()`` answered ``running: False``, so the first poll
replaced the optimistic ``starting`` write in the browser (observed
2026-11-26: RUNNING at 0.76 s, STANDBY at 4.47 s, RUNNING at 13.94 s).
"""
import os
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
    from nanometa_live.api.config_service import ConfigService
    bm, _, _ = blocked
    never_created = tmp_path / "results" / "never"
    bm.config = {"results_dir_override": str(never_created),
                 "nanopore_output_directory": str(tmp_path / "in")}
    session = ConfigService(None, backend=bm)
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


def test_the_kind_of_the_transition_in_flight(blocked):
    bm, gate, _ = blocked
    assert bm.transition_kind_in_flight() is None
    assert bm.start_async()[0]
    assert bm.transition_kind_in_flight() == "start"
    gate.set()
    _wait_done(bm)
    assert bm.transition_kind_in_flight() is None     # ended, not announced

    stopping = threading.Event()
    bm.stop = lambda: (stopping.wait(5), (True, "stopped"))[1]
    assert bm.stop_async()[0]
    assert bm.transition_kind_in_flight() == "stop"
    stopping.set()
    _wait_done(bm)


def test_a_failing_hook_does_not_break_the_transition(blocked):
    bm, gate, _ = blocked

    def boom():
        raise RuntimeError("hub gone")

    bm.on_transition = boom
    assert bm.start_async()[0]
    gate.set()
    _wait_done(bm)
    assert bm.consume_transition_result() is not None


class TestTransitionOutcomesById:
    """Each start or stop keeps its outcome under an id (plan 4a, Task 3).

    ``consume_transition_result`` hands the outcome to Dash's toast once per
    process, so an API that launched a run could not read how it ended. The
    outcome is now also kept under the transition's id, readable by anyone
    any number of times, for the last 50 transitions.
    """

    @staticmethod
    def _instant(tmp_path, result=(True, "ok")):
        bm = BackendManager(str(tmp_path / "data"))
        calls = []

        def fake_start(profile=None, resume=False):
            calls.append(("start", resume))
            return result

        bm.start = fake_start
        bm.stop = lambda: (True, "stopped")
        bm.config = {"results_output_directory": str(tmp_path / "out")}
        return bm, calls

    def test_each_transition_has_an_id_and_its_outcome(self, blocked):
        bm, gate, outcome = blocked
        outcome["result"] = (True, "started here")
        ok, message, tid = bm.start_async()
        assert ok and isinstance(tid, int)
        assert message == "Start running in the background..."
        assert bm.transition_outcome(tid) == {
            "kind": "start", "done": False, "success": None, "message": None}
        refused = bm.start_async()
        assert refused == (False, "A start is already in progress.", None)
        gate.set()
        _wait_done(bm)
        assert bm.transition_outcome(tid) == {
            "kind": "start", "done": True, "success": True,
            "message": "started here"}
        bm.stop = lambda: (False, "Backend is not running")
        ok, _, stop_id = bm.stop_async()
        assert ok and stop_id != tid
        _wait_done(bm)
        assert bm.transition_outcome(stop_id) == {
            "kind": "stop", "done": True, "success": False,
            "message": "Backend is not running"}
        assert bm.transition_outcome(stop_id + 1000) is None

    def test_the_api_reads_its_outcome_after_dash_consumed_it(self, tmp_path):
        bm, _ = self._instant(tmp_path)
        _, _, tid = bm.start_async()
        _wait_done(bm)
        consumed = bm.consume_transition_result()
        assert consumed == {"kind": "start", "success": True, "message": "ok"}
        assert bm.consume_transition_result() is None
        for _ in range(2):
            assert bm.transition_outcome(tid) == {
                "kind": "start", "done": True, "success": True,
                "message": "ok"}

    def test_archive_runs_inside_the_start_transition(self, tmp_path):
        bm, calls = self._instant(tmp_path)
        outdir = tmp_path / "out"
        (outdir / "kraken2").mkdir(parents=True)
        (outdir / "kraken2" / "a.kraken2.report.txt").write_text("x")
        gate = threading.Event()
        real_archive = BackendManager.archive_existing_results

        def gated_archive(path):
            calls.append(("archive", path))
            gate.wait(5)
            return real_archive(path)

        bm.archive_existing_results = gated_archive
        ok, _, tid = bm.start_async(archive_outdir=str(outdir))
        assert ok
        for _ in range(200):
            if calls:
                break
            threading.Event().wait(0.01)
        second = bm.start_async(archive_outdir=str(outdir))
        assert second == (False, "A start is already in progress.", None)
        gate.set()
        _wait_done(bm)
        archives = sorted(p.name for p in outdir.iterdir()
                          if p.name.startswith("_archive_"))
        assert len(archives) == 1
        assert calls == [("archive", str(outdir)), ("start", False)]
        result = bm.transition_outcome(tid)
        assert result["success"] is True
        assert result["message"] == (
            "ok\nPrevious results archived to "
            f"{os.path.join(str(outdir), archives[0])}")

    def test_a_failed_archive_is_a_failed_outcome_naming_the_type(self, tmp_path):
        bm, calls = self._instant(tmp_path)

        def failing_archive(path):
            raise PermissionError(13, "secret detail", path)

        bm.archive_existing_results = failing_archive
        _, _, tid = bm.start_async(archive_outdir=str(tmp_path / "out"))
        _wait_done(bm)
        assert bm.transition_outcome(tid) == {
            "kind": "start", "done": True, "success": False,
            "message": "Archive failed: PermissionError"}
        assert calls == []

    def test_a_resume_without_a_work_dir_says_it_started_fresh(self, tmp_path):
        sentence = "No earlier work directory was found, so the run started fresh."
        bm, calls = self._instant(
            tmp_path, (True, "Backend started successfully with profile: conda"))
        assert not bm.can_resume()
        _, _, tid = bm.start_async(resume=True)
        _wait_done(bm)
        message = bm.transition_outcome(tid)["message"]
        assert message.endswith(" " + sentence)
        assert message.startswith("Backend started successfully")
        # With an earlier work directory nothing is added.
        (tmp_path / "data" / "work" / "ab").mkdir(parents=True)
        assert bm.can_resume()
        _, _, tid = bm.start_async(resume=True)
        _wait_done(bm)
        assert sentence not in bm.transition_outcome(tid)["message"]
        # A start that did not happen did not start fresh either.
        bm2, _ = self._instant(tmp_path / "b", (False, "Kraken database is required"))
        _, _, tid = bm2.start_async(resume=True)
        _wait_done(bm2)
        assert bm2.transition_outcome(tid)["message"] == "Kraken database is required"

    def test_outcomes_are_kept_for_50_transitions(self, tmp_path):
        bm, _ = self._instant(tmp_path)
        ids = []
        for _ in range(51):
            ok, _, tid = bm.start_async()
            assert ok
            ids.append(tid)
            _wait_done(bm)
        assert len(set(ids)) == 51
        assert bm.transition_outcome(ids[0]) is None
        for tid in ids[1:]:
            assert bm.transition_outcome(tid)["done"] is True

    def test_dashs_terminal_toast_names_the_archive_path(self, tmp_path):
        from nanometa_live.app.callbacks.start_stop import register_start_stop
        bm, _ = self._instant(tmp_path)
        outdir = tmp_path / "out"
        (outdir / "kraken2").mkdir(parents=True)
        (outdir / "kraken2" / "a.kraken2.report.txt").write_text("x")
        bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        app = make_callback_app(lambda a: register_start_stop(a, bm))
        fn = get_callback_fn(app, "notification-trigger",
                             input_contains="backend-status")
        # The tab's copy comes from the configuration service (plan 4b).
        from tests.dash_test_utils import hold_config
        hold_config({"analysis_name": "run"}, bm)
        toast, _cfg, _held = fn({"running": True}, {"analysis_name": "run"})
        archive = next(p for p in outdir.iterdir()
                       if p.name.startswith("_archive_"))
        assert toast["title"] == "Analysis Started"
        assert toast["message"] == f"ok\nPrevious results archived to {archive}"

    def test_no_configuration_or_a_running_backend_archives_nothing(self, tmp_path):
        bm = BackendManager(str(tmp_path / "data"))
        outdir = tmp_path / "out"
        (outdir / "kraken2").mkdir(parents=True)
        (outdir / "kraken2" / "a.kraken2.report.txt").write_text("x")
        _, _, tid = bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        assert bm.transition_outcome(tid)["message"] == "No configuration loaded"
        bm.config = {"results_output_directory": str(outdir)}
        bm.status["running"] = True
        _, _, tid = bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        assert bm.transition_outcome(tid)["message"] == "Backend is already running"
        assert sorted(p.name for p in outdir.iterdir()) == ["kraken2"]

    @staticmethod
    def _results(tmp_path):
        outdir = tmp_path / "out"
        (outdir / "kraken2").mkdir(parents=True)
        (outdir / "kraken2" / "a.kraken2.report.txt").write_text("x")
        return outdir

    def test_an_archive_waits_while_another_instance_holds_the_lock(self, tmp_path):
        import fcntl
        import json
        bm, calls = self._instant(tmp_path)
        outdir = self._results(tmp_path)
        lock_file = outdir / ".nanometa.lock"
        holder = open(lock_file, "a+")
        try:
            fcntl.flock(holder.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            holder.write(json.dumps({"pid": os.getpid(), "user": "other"}))
            holder.flush()
            _, _, tid = bm.start_async(archive_outdir=str(outdir))
            _wait_done(bm)
            assert bm.transition_outcome(tid) == {
                "kind": "start", "done": True, "success": False,
                "message": BackendManager._held_lock_message(str(lock_file))}
        finally:
            holder.close()
        assert calls == []
        assert sorted(p.name for p in outdir.iterdir()) == [
            ".nanometa.lock", "kraken2"]

    def test_an_archive_waits_while_an_orphan_pipeline_writes_the_folder(
            self, tmp_path):
        import json
        import subprocess
        import sys
        bm, calls = self._instant(tmp_path)
        outdir = self._results(tmp_path)
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            (outdir / ".nanometa.lock").write_text(json.dumps({
                "pid": 2_147_483_646, "nextflow_pid": proc.pid,
                "nextflow_started_at": "2026-12-01T09:00:00"}))
            orphan = BackendManager.read_orphan_run(str(outdir))
            assert orphan is not None
            _, _, tid = bm.start_async(archive_outdir=str(outdir))
            _wait_done(bm)
            assert bm.transition_outcome(tid)["message"] == (
                BackendManager._orphan_message(orphan))
            assert bm.transition_outcome(tid)["success"] is False
        finally:
            proc.kill()
            proc.wait()
        assert calls == []
        assert sorted(p.name for p in outdir.iterdir()) == [
            ".nanometa.lock", "kraken2"]

    def test_the_lock_probe_leaves_the_folder_as_it_was(self, tmp_path):
        import fcntl
        bm, calls = self._instant(tmp_path)
        outdir = self._results(tmp_path)
        _, _, tid = bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        assert bm.transition_outcome(tid)["success"] is True
        assert not (outdir / ".nanometa.lock").exists()
        # A lock file nobody holds (a GUI that died) is no refusal, and the
        # probe neither rewrites it nor keeps it locked.
        self._results(tmp_path)
        lock_file = outdir / ".nanometa.lock"
        lock_file.write_text('{"pid": 2147483646}')
        _, _, tid = bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        assert bm.transition_outcome(tid)["success"] is True
        assert lock_file.read_text() == '{"pid": 2147483646}'
        with open(lock_file, "a+") as probe:
            fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert calls == [("start", False), ("start", False)]

    def test_a_failed_start_after_an_archive_names_the_archive(self, tmp_path):
        bm, _ = self._instant(tmp_path, (False, "Kraken database is required"))
        outdir = self._results(tmp_path)
        _, _, tid = bm.start_async(archive_outdir=str(outdir))
        _wait_done(bm)
        archive = next(p for p in outdir.iterdir()
                       if p.name.startswith("_archive_"))
        assert bm.transition_outcome(tid) == {
            "kind": "start", "done": True, "success": False,
            "message": ("Kraken database is required\n"
                        f"Previous results archived to {archive}")}

    def test_a_lock_that_cannot_be_checked_archives_nothing(self, tmp_path):
        bm, calls = self._instant(tmp_path)
        outdir = self._results(tmp_path)
        lock_file = outdir / ".nanometa.lock"
        lock_file.write_text("{}")
        lock_file.chmod(0)
        try:
            _, _, tid = bm.start_async(archive_outdir=str(outdir))
            _wait_done(bm)
        finally:
            lock_file.chmod(0o644)
        result = bm.transition_outcome(tid)
        assert result["success"] is False
        assert result["message"].startswith("Error acquiring lock: ")
        assert calls == []
        assert sorted(p.name for p in outdir.iterdir()) == [
            ".nanometa.lock", "kraken2"]


# --- final fix wave of plan 4a ------------------------------------------------

@pytest.mark.parametrize("raised", [SystemExit(3), KeyboardInterrupt()])
def test_a_transition_that_raises_a_base_exception_ends_and_frees_the_backend(
        tmp_path, raised):
    """S-M2: ``_run`` caught ``Exception`` only. A start that raised
    ``SystemExit`` (or another ``BaseException``) was never marked done, so
    ``transition_in_progress()`` stayed True and every later start and stop
    of the process was refused, and the job following it held a worker for
    good. It now ends as failed with the exception's type, and the next
    transition is accepted."""
    bm = BackendManager(str(tmp_path / "data"))

    def raising_start(profile=None, resume=False):
        raise raised

    bm.start = raising_start
    ok, _, tid = bm.start_async()
    assert ok
    _wait_done(bm)
    outcome = bm.transition_outcome(tid)
    assert outcome["done"] is True and outcome["success"] is False
    assert outcome["exception"] == type(raised).__name__
    bm.stop = lambda: (False, "Backend is not running")
    ok, _, stop_id = bm.stop_async()
    assert ok and stop_id != tid
    _wait_done(bm)
    assert bm.transition_outcome(stop_id)["done"] is True


def test_dashs_toast_announces_only_an_outcome_that_ended_recently(
        tmp_path, monkeypatch):
    """S-M3: a start made from /v2 with no Dash tab open left its outcome
    unconsumed, and a Dash tab opened hours later toasted "Analysis
    Started" (or "Start failed: <text>"), switched to the Dashboard and
    merged the backend's configuration into its own. Dash's once-per-process
    toast now takes only an outcome that ended within two idle poll
    intervals (120 s); the outcome stays readable by id."""
    import time as time_module
    clock = {"now": 5000.0}
    monkeypatch.setattr(time_module, "monotonic", lambda: clock["now"])
    bm = BackendManager(str(tmp_path / "data"))
    bm.start = lambda profile=None, resume=False: (True, "started")
    bm.stop = lambda: (True, "stopped")

    _, _, old = bm.start_async()
    _wait_done(bm)
    clock["now"] += 121.0
    assert bm.consume_transition_result() is None
    assert bm.transition_outcome(old)["message"] == "started"

    _, _, recent = bm.stop_async()
    _wait_done(bm)
    clock["now"] += 110.0
    assert bm.consume_transition_result() == {
        "kind": "stop", "success": True, "message": "stopped"}
    assert bm.consume_transition_result() is None
