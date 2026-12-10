"""One on-demand validation at a time, and who is told about it (plan 4g,
Task 6).

The lock is ``<data_dir>/validation.lock``, taken by the ``/v2`` job and by
Dash's worker. Its record also names the validation's Nextflow once it runs:
while that process lives, a validation counts as running even when the
application that started it is gone. Start, the genome deletes and the bundle
import read it; a Start reads it again when the launch begins.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest

from nanometa_live.core.workflow import process_lock as pl
from nanometa_live.core.workflow import validation_lock as vl
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.viewmodels import run_control as rc
from nanometa_live.viewmodels.deployment_texts import (
    IMPORT_DURING_ON_DEMAND, IMPORT_DURING_RUN, import_refusal)
from nanometa_live.viewmodels.preparation_texts import (
    DELETE_DURING_ON_DEMAND, DELETE_DURING_RUN, delete_refusal)
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.run_control_scenarios import (
    READY, FakeBackend, config_for, process_readiness)

ORGANISM = "Francisella tularensis"
RUNNING = (
    "An on-demand validation of Francisella tularensis is running; wait for "
    "it to end, or cancel it on the Organisms page it was started from.")
SLEEP = [sys.executable, "-c", "import time; time.sleep(120)"]


def _orphaned(pid, organism=ORGANISM):
    return (f"An on-demand validation of {organism} from an earlier session "
            f"is still running (Nextflow PID {pid}). Wait for it to finish, "
            f"or stop it with: kill {pid}")


def _hold(data_dir, ready, release, pids=None):
    """Hold the lock in a process of its own; with ``pids``, start a child
    in a session of its own (as Nextflow is) and record it."""
    with vl.validation_lock(data_dir, holder="dash", organism=ORGANISM) as held:
        if pids is not None:
            child = subprocess.Popen(SLEEP, start_new_session=True)
            held.started_child(child.pid)
            pids.put(child.pid)
        ready.set()
        release.wait(60)


@pytest.fixture
def holder(tmp_path):
    """Start a holder in another process; ends it and its child."""
    ctx = multiprocessing.get_context("spawn")
    started, children = [], []

    def start(*, child=False):
        ready, release = ctx.Event(), ctx.Event()
        pids = ctx.Queue() if child else None
        process = ctx.Process(target=_hold,
                              args=(tmp_path, ready, release, pids))
        process.start()
        started.append((process, release))
        assert ready.wait(60)
        pid = pids.get(timeout=10) if child else None
        if pid:
            children.append(pid)
        return SimpleNamespace(process=process, release=release, child=pid)

    yield start
    for process, release in started:
        if process.is_alive():  # an event a killed waiter held blocks set()
            release.set()
        process.join(20)
    for pid in children:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _kill(running):
    running.process.kill()
    running.process.join(20)


def _wait_gone(pid):
    deadline = time.monotonic() + 20
    while psutil.pid_exists(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not psutil.pid_exists(pid)


def _leave_record(tmp_path, child_pid, created, holder_pid=None):
    """The lock file a killed holder leaves behind."""
    (tmp_path / vl.LOCK_NAME).write_text(json.dumps({
        "holder": "dash", "what": ORGANISM, "token": "t",
        "pid": holder_pid or _dead_pid(),
        "child_pid": child_pid, "child_created": created}))


def _dead_pid():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


# -- the lock ------------------------------------------------------------------

def test_a_second_validation_is_refused_naming_the_first(tmp_path, holder):
    assert vl.running_validation(tmp_path) is None
    running = holder()
    assert vl.running_validation(tmp_path) == vl.RunningValidation(
        organism=ORGANISM, holder="dash", pid=None, orphaned=False)
    began = time.monotonic()
    with pytest.raises(vl.ValidationBusy) as e:
        with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
            pass
    assert time.monotonic() - began < 0.5
    assert e.value.sentence == RUNNING == str(e.value)
    running.release.set()
    running.process.join(20)
    assert vl.running_validation(tmp_path) is None
    with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
        assert vl.running_validation(tmp_path).organism == "Other"


def test_the_lock_is_released_when_the_block_raises(tmp_path):
    with pytest.raises(RuntimeError):
        with vl.validation_lock(tmp_path, holder="v2", organism="A"):
            raise RuntimeError
    assert vl.running_validation(tmp_path) is None
    with vl.validation_lock(tmp_path, holder="dash", organism="B"):
        pass


def test_a_killed_holder_does_not_block(tmp_path, holder):
    _kill(holder())
    assert (tmp_path / vl.LOCK_NAME).read_text()      # its record is left
    assert vl.running_validation(tmp_path) is None
    with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
        assert vl.running_validation(tmp_path).holder == "v2"


def test_a_live_child_of_a_killed_holder_still_counts(tmp_path, holder):
    running = holder(child=True)
    assert vl.running_validation(tmp_path) == vl.RunningValidation(
        ORGANISM, "dash", running.child, False)
    _kill(running)
    orphan = vl.RunningValidation(ORGANISM, "dash", running.child, True)
    assert vl.running_validation(tmp_path) == orphan
    # A take is refused and leaves the record, however often it is tried.
    for _ in range(2):
        with pytest.raises(vl.ValidationBusy) as e:
            with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
                pass
        assert e.value.sentence == _orphaned(running.child)
        assert vl.running_validation(tmp_path) == orphan
    os.kill(running.child, signal.SIGKILL)
    _wait_gone(running.child)
    assert vl.running_validation(tmp_path) is None
    with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
        pass


def test_a_reused_process_id_does_not_block(tmp_path):
    """Review Focus 3: the machine restarted and the recorded process id is
    another program's now, with another creation time."""
    created = psutil.Process().create_time()
    _leave_record(tmp_path, os.getpid(), created - 3600)
    assert vl.running_validation(tmp_path) is None
    with vl.validation_lock(tmp_path, holder="v2", organism="Other"):
        pass
    # The same id and creation time is the recorded process.
    _leave_record(tmp_path, os.getpid(), created)
    assert vl.running_validation(tmp_path).orphaned is True


def test_a_creation_time_that_cannot_be_read_counts_as_running(tmp_path):
    """The safe direction: a live process that cannot be told apart from the
    recorded one is taken for it."""
    _leave_record(tmp_path, os.getpid(), None)
    assert vl.running_validation(tmp_path).pid == os.getpid()
    _leave_record(tmp_path, os.getpid(), 1.0)
    with patch.object(pl.psutil, "Process",
                      side_effect=psutil.AccessDenied(os.getpid())):
        assert vl.running_validation(tmp_path).orphaned is True


def test_a_child_that_outlives_the_release_keeps_its_record(tmp_path):
    """A validation that gives up while its Nextflow still runs leaves the
    record, so nothing starts beside that process."""
    child = subprocess.Popen(SLEEP, start_new_session=True)
    try:
        with pytest.raises(RuntimeError):
            with vl.validation_lock(tmp_path, holder="dash",
                                    organism=ORGANISM) as held:
                held.started_child(child.pid)
                raise RuntimeError
        assert vl.running_validation(tmp_path) == vl.RunningValidation(
            ORGANISM, "dash", child.pid, True)
    finally:
        child.kill()
        child.wait()
    assert vl.running_validation(tmp_path) is None


def test_an_ended_child_not_yet_collected_is_not_running(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        deadline = time.monotonic() + 20
        while (psutil.Process(child.pid).status() != psutil.STATUS_ZOMBIE
               and time.monotonic() < deadline):
            time.sleep(0.02)
        with vl.validation_lock(tmp_path, holder="v2", organism="A") as held:
            held.started_child(child.pid)
        assert vl.running_validation(tmp_path) is None
    finally:
        child.wait()


def test_a_reader_never_makes_a_take_fail(tmp_path):
    """Also with the record of a killed holder in the file, which a reader
    probes with a shared flock."""
    dead = json.dumps({"holder": "dash", "what": ORGANISM, "token": "t",
                       "pid": _dead_pid()})
    path = tmp_path / vl.LOCK_NAME
    stop = threading.Event()

    def read():
        while not stop.is_set():
            vl.running_validation(tmp_path)

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for _ in range(500):
            path.write_text(dead)
            with vl.validation_lock(tmp_path, holder="v2", organism="A"):
                pass
    finally:
        stop.set()
        reader.join()


def test_a_held_lock_never_reads_as_free_while_its_record_is_rewritten(tmp_path):
    """Nextflow's process id is written into the record of a held lock: a
    Start that reads at that moment must still see the validation."""
    missed, stop = [], threading.Event()

    def read():
        while not stop.is_set():
            if vl.running_validation(tmp_path) is None:
                missed.append(1)

    with vl.validation_lock(tmp_path, holder="v2", organism=ORGANISM) as held:
        reader = threading.Thread(target=read)
        reader.start()
        for n in range(1000):
            held.started_child(os.getpid() if n % 2 else 1)
        stop.set()
        reader.join()
        held.started_child(_dead_pid())
    assert missed == []


FORKING_HOLDER = """
import os, sys, time
from nanometa_live.core.workflow.validation_lock import validation_lock
with validation_lock(sys.argv[1], holder="v2", organism="A"):
    if os.fork() == 0:
        print(os.getpid(), flush=True)
    time.sleep(60)
"""


def test_a_forked_child_does_not_keep_the_lock(tmp_path):
    """A process forked while the lock is held (Dash's workers on Linux)
    shares the open file, which would keep the flock after the holder's
    process has died."""
    parent = subprocess.Popen([sys.executable, "-c", FORKING_HOLDER,
                               str(tmp_path)], stdout=subprocess.PIPE,
                              text=True)
    forked = int(parent.stdout.readline())
    try:
        assert vl.running_validation(tmp_path).organism == "A"
        parent.kill()
        parent.wait()
        assert pl.process_alive(forked)
        assert vl.running_validation(tmp_path) is None
        with vl.validation_lock(tmp_path, holder="dash", organism="B"):
            pass
    finally:
        parent.kill()
        os.kill(forked, signal.SIGKILL)
        parent.stdout.close()


# -- the cancel request --------------------------------------------------------

def test_a_cancel_request_reaches_only_the_held_validation(tmp_path, holder):
    request = tmp_path / vl.CANCEL_NAME
    assert vl.ask_cancel(tmp_path) is False
    assert not request.exists()
    # A request left by an earlier validation is removed at the take, and
    # one that arrives late for it names another token.
    request.write_text("an earlier token")
    with vl.validation_lock(tmp_path, holder="dash", organism="A") as held:
        assert not request.exists()
        assert held.cancel_asked() is False
        request.write_text("an earlier token")
        assert held.cancel_asked() is False
        assert vl.ask_cancel(tmp_path) is True
        assert held.cancel_asked() is True
        asked = request.read_text()
    assert not request.exists()
    with vl.validation_lock(tmp_path, holder="dash", organism="B") as held:
        request.write_text(asked)
        assert held.cancel_asked() is False


def test_a_cancel_reaches_a_validation_of_another_process(tmp_path, holder):
    holder()
    assert vl.ask_cancel(tmp_path) is True
    record = json.loads((tmp_path / vl.LOCK_NAME).read_text())
    assert (tmp_path / vl.CANCEL_NAME).read_text() == record["token"]


# -- Start ---------------------------------------------------------------------

@pytest.fixture
def installation(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return data, config_for(str(tmp_path / "out"), data_dir=str(data))


def _dash_start(config):
    from nanometa_live.app.callbacks.start_stop import register_start_stop
    from tests.dash_test_utils import holding
    backend = FakeBackend()
    app = make_callback_app(lambda a: register_start_stop(a, backend))
    press = holding(get_callback_fn(app, "collision-modal",
                                    input_contains="start-stop-button"), 1)
    return press(1, config, {"running": False})[0], backend.start_calls


def _api_start(config, held):
    from nanometa_live.api.run_control import RunControl
    hub = SimpleNamespace(snapshot=lambda: SimpleNamespace(
        epoch=1, status={"running": False}))
    backend = FakeBackend()
    run = RunControl(hub, SimpleNamespace(
        effective_config=lambda status: config), backend, held,
        SimpleNamespace(submit=lambda kind, fn: None))
    code, body = run.start((None, None, None))
    return code, body.refusal, backend.start_calls


def _check_start_refused(config, sentence):
    with patch("nanometa_live.api.run_control.watchlist_entries_snapshot",
               return_value=[]), process_readiness(READY, config) as held:
        plan = rc.plan_start(config=config, status={"running": False},
                             readiness=held.latest(), entries=[],
                             backend=FakeBackend())
        # Decided before readiness, as a bundle import is.
        unchecked = rc.plan_start(config=config, status={"running": False},
                                  readiness=None, entries=[],
                                  backend=FakeBackend())
        controls = rc.run_controls(config=config, status={"running": False},
                                   readiness=held.latest(), entries=[])
        toast, dash_calls = _dash_start(config)
        code, api, api_calls = _api_start(config, held)
    assert plan.kind == "refuse"
    assert plan.refusal == unchecked.refusal == rc.RefusalView(
        rc.VALIDATION_RUNNING_TITLE, sentence, "validation_running", "warning")
    assert controls["start"] == {"available": False, "label": rc.START_LABEL,
                                 "reason": sentence}
    assert toast == {"title": rc.VALIDATION_RUNNING_TITLE, "message": sentence,
                     "color": "warning"}
    assert code == 409 and api.code == "validation_running"
    assert (api.title, api.message, api.level) == (
        rc.VALIDATION_RUNNING_TITLE, sentence, "warning")
    assert dash_calls == api_calls == []


def test_start_is_refused_while_a_validation_runs(installation):
    data, config = installation
    with vl.validation_lock(data, holder="v2", organism=ORGANISM):
        _check_start_refused(config, RUNNING)
    child = subprocess.Popen(SLEEP, start_new_session=True)
    try:
        _leave_record(data, child.pid, psutil.Process(child.pid).create_time())
        _check_start_refused(config, _orphaned(child.pid))
    finally:
        child.kill()
        child.wait()
    with process_readiness(READY, config) as held:
        assert rc.plan_start(
            config=config, status={"running": False}, readiness=held.latest(),
            entries=[], backend=FakeBackend()).kind == "launch"


def test_a_validation_that_began_after_the_plan_stops_the_launch(
        tmp_path, installation):
    data, config = installation
    outdir = tmp_path / "out"
    (outdir / "kraken2").mkdir(parents=True)
    (outdir / "kraken2" / "a.kraken2.report.txt").write_text("x")
    backend = BackendManager(str(data))
    launched = []
    backend.start = lambda **kwargs: launched.append(kwargs) or (True, "ok")

    def run(**kwargs):
        _ok, _message, tid = backend.start_async(config=config, **kwargs)
        deadline = time.monotonic() + 10
        while backend.transition_in_progress() and time.monotonic() < deadline:
            time.sleep(0.01)
        return backend.transition_outcome(tid)

    with vl.validation_lock(data, holder="dash", organism=ORGANISM):
        for kwargs in ({"archive_outdir": str(outdir)}, {"resume": True}, {}):
            outcome = run(**kwargs)
            assert (outcome["done"], outcome["success"]) == (True, False)
            assert outcome["message"] == RUNNING
    assert launched == []
    assert sorted(p.name for p in outdir.iterdir()) == ["kraken2"]
    assert run()["success"] is True
    assert len(launched) == 1


# -- deletes and imports -------------------------------------------------------

@pytest.mark.parametrize("interface", ["v2", "dash"])
def test_deletes_and_imports_are_refused_for_either_interfaces_validation(
        tmp_path, interface):
    assert delete_refusal({}, tmp_path) is None
    assert import_refusal({}, tmp_path) is None
    with vl.validation_lock(tmp_path, holder=interface, organism=ORGANISM):
        assert delete_refusal({}, tmp_path) == DELETE_DURING_ON_DEMAND
        assert import_refusal(None, tmp_path) == IMPORT_DURING_ON_DEMAND
        # An analysis is named first.
        assert delete_refusal({"running": True}, tmp_path) == DELETE_DURING_RUN
        assert import_refusal({"running": True}, tmp_path) == IMPORT_DURING_RUN
    assert delete_refusal({}, tmp_path) is None


def test_dashs_import_gate_reads_the_lock_of_the_sessions_installation(tmp_path):
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)
    from tests.dash_test_utils import hold_config
    hold_config({"data_dir": str(tmp_path)})
    app = make_callback_app(register_preparation_callbacks)
    gate = get_callback_fn(app, "import-bundle-request.data",
                           input_contains="import-bundle-btn")
    with vl.validation_lock(tmp_path, holder="v2", organism=ORGANISM):
        assert IMPORT_DURING_ON_DEMAND in str(gate(1, None)[0])
    assert gate(1, None)[1] == 1


# -- Dash's worker (R2) --------------------------------------------------------

def _dash_worker(app, data, results, validator):
    worker = get_callback_fn(app, "on-demand-validation-results.data",
                             input_contains="on-demand-validation-request")
    with patch("nanometa_live.core.workflow.on_demand_validator."
               "OnDemandValidator", return_value=validator):
        return worker(MagicMock(), 1,
                      {"taxid": 263, "name": ORGANISM, "sample": "barcode01"},
                      {"data_dir": str(data),
                       "results_output_directory": str(results)}, {}, "blast")


def test_dashs_worker_takes_the_lock_around_the_validation(tmp_path):
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    app = make_callback_app(register_main_callbacks)
    data, results = tmp_path / "data", tmp_path / "results"
    (results / "kraken2").mkdir(parents=True)
    (results / "kraken2" / "barcode01.output").write_text("C\tr\t263\n")
    seen = []
    validator = MagicMock()

    def validate(**kwargs):
        seen.append(vl.running_validation(data))
        return MagicMock(success=False, error_message="stopped here")

    validator.validate_organism.side_effect = validate
    _dash_worker(app, data, results, validator)
    assert seen == [vl.RunningValidation(ORGANISM, "dash", None, False)]
    assert vl.running_validation(data) is None

    validator.reset_mock()
    with vl.validation_lock(data, holder="v2", organism="Brucella melitensis"):
        out = _dash_worker(app, data, results, validator)
    validator.validate_organism.assert_not_called()
    # The refusal is the sentence itself, and Start stays offered.
    assert out[1] == vl.VALIDATION_RUNNING.format(
        organism="Brucella melitensis")
    assert out[5] == {"display": "inline-block"}
    assert out[8] == {}


def test_the_preparation_lock_behaves_as_before(tmp_path):
    """The preparation lock is the same mechanism with its own words; its
    own tests (``tests/test_preparation_state.py``) are unedited. The two
    locks do not exclude each other."""
    from nanometa_live.core.workflow import preparation_state as ps
    with vl.validation_lock(tmp_path, holder="v2", organism="A"):
        with ps.preparation_lock(tmp_path, "dash", "Verify"):
            assert ps.current_holder(tmp_path) == ("dash", "Verify")
            with pytest.raises(ps.PreparationBusy) as e:
                with ps.preparation_lock(tmp_path, "v2", "x"):
                    pass
            assert e.value.sentence == ps.busy_sentence("dash", "Verify")
        assert ps.current_holder(tmp_path) is None
        assert vl.running_validation(tmp_path).organism == "A"
