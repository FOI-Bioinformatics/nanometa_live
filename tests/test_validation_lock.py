"""One on-demand validation at a time, and who is told about it (plan 4g,
Task 6).

The lock is ``<data_dir>/validation.lock``, taken by the ``/v2`` job and by
Dash's worker. Its record also names the validation's Nextflow once it runs:
while that process lives, a validation counts as running even when the
application that started it is gone. Start, the genome deletes and the bundle
import read it; a Start reads it again when the launch begins.
"""
from __future__ import annotations

import fcntl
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
from nanometa_live.core.workflow.on_demand_validator import ValidationFailed
from nanometa_live.core.workflow.run_lock import analysis_lock_held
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


def test_a_kept_record_names_no_holder(tmp_path):
    """The record kept for a Nextflow that outlives the validation stays in
    the file after that process has ended. It must not name the holder, who
    may live on (the /v2 server): a take that meets a reader's probe was
    then refused at once, with a validation that had long ended."""
    child = subprocess.Popen(SLEEP, start_new_session=True)
    with vl.validation_lock(tmp_path, holder="v2", organism="A") as held:
        held.started_child(child.pid)
    child.kill()
    child.wait()
    path = tmp_path / vl.LOCK_NAME
    record = json.loads(path.read_text())
    assert (record["pid"], record["pid_created"]) == (None, None)
    assert record["child_pid"] == child.pid
    probe = os.open(path, os.O_RDONLY)           # a reader's momentary probe
    fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
    timer = threading.Timer(0.02, lambda: fcntl.flock(probe, fcntl.LOCK_UN))
    timer.start()
    try:
        with vl.validation_lock(tmp_path, holder="dash", organism="B"):
            pass
    finally:
        timer.join()
        os.close(probe)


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


def test_a_cancel_with_a_token_reaches_that_validation_only(tmp_path):
    with vl.validation_lock(tmp_path, holder="dash", organism="A",
                            token="a") as held:
        assert vl.running_validation(tmp_path).token == "a"
        assert vl.ask_cancel(tmp_path, "b") is False
        assert held.cancel_asked() is False
        assert vl.ask_cancel(tmp_path, "a") is True
        assert held.cancel_asked() is True


def test_a_cancel_asked_before_the_lock_is_held_is_kept_for_it(tmp_path):
    assert vl.ask_cancel(tmp_path, "b") is True
    with vl.validation_lock(tmp_path, holder="dash", organism="B",
                            token="b") as held:
        assert held.cancel_asked() is True
    # Another validation that takes the lock first is not asked, and removes
    # the request.
    assert vl.ask_cancel(tmp_path, "b") is True
    with vl.validation_lock(tmp_path, holder="dash", organism="A") as held:
        assert held.cancel_asked() is False
        assert not (tmp_path / vl.CANCEL_NAME).exists()


def test_a_cancel_reaches_a_validation_of_another_process(tmp_path, holder):
    holder()
    assert vl.ask_cancel(tmp_path) is True
    record = json.loads((tmp_path / vl.LOCK_NAME).read_text())
    assert (tmp_path / vl.CANCEL_NAME).read_text() == record["token"]


def test_a_cancel_that_cannot_be_written_is_not_asked(tmp_path, caplog):
    with vl.validation_lock(tmp_path, holder="dash", organism="A") as held:
        with patch.object(vl, "atomic_write_text", side_effect=OSError(28, "full")):
            assert vl.ask_cancel(tmp_path) is False
        assert held.cancel_asked() is False
    assert "cancel" in caplog.text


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
                                 "reason": sentence, "recheck": True}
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


# -- a launch on each side: each takes its own lock, then reads the other's ----

def _launching_backend(data, config, launched):
    """A real backend whose preflight and Nextflow are replaced, with the
    configuration ``plan_start`` launches (the folder is resolved)."""
    backend = BackendManager(str(data))
    backend.config = dict(
        config, results_output_directory=config["results_dir_override"])
    backend.setup_project = lambda config: (True, "ok")

    def launch(**_kwargs):
        # The run lock a validation reads is held before Nextflow starts.
        assert analysis_lock_held(config["results_dir_override"])
        launched.append("start")
        return False, "stopped here"

    backend.workflow_manager = SimpleNamespace(start=launch)
    return backend


def test_a_validation_taken_during_the_preflight_stops_the_launch(
        tmp_path, installation):
    """``_start_transition`` read the lock before a preflight of tens of
    seconds; the launch reads it again once it holds the run lock."""
    data, config = installation
    outdir = tmp_path / "out"
    launched, taken = [], []
    backend = _launching_backend(data, config, launched)

    def preflight(_config):
        lock = vl.validation_lock(data, holder="dash", organism=ORGANISM)
        lock.__enter__()
        taken.append(lock)
        # The validation's own check, after its take: no analysis holds the
        # folder yet, so it goes on.
        assert analysis_lock_held(str(outdir)) is False
        return True, "ok"

    backend.setup_project = preflight
    _ok, _message, tid = backend.start_async()
    deadline = time.monotonic() + 10
    while backend.transition_in_progress() and time.monotonic() < deadline:
        time.sleep(0.01)
    outcome = backend.transition_outcome(tid)
    try:
        assert len(taken) == 1
        assert (outcome["success"], outcome["message"]) == (False, RUNNING)
        assert launched == []
        # The run lock is released: the folder is not in use.
        assert analysis_lock_held(str(outdir)) is False
        assert not (outdir / ".nanometa.lock").exists()
    finally:
        taken[0].__exit__(None, None, None)
    backend.setup_project = lambda config: (True, "ok")
    assert backend.start() == (False, "stopped here")
    assert launched == ["start"]


def test_dashs_worker_validates_nothing_while_an_analysis_holds_the_folder(
        tmp_path, installation):
    """The worker is a process of its own and cannot ask the backend: it
    reads the run lock once it holds the validation lock."""
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    from nanometa_live.viewmodels.on_demand import SENTENCES
    app = make_callback_app(register_main_callbacks)
    data, _config = installation
    results = tmp_path / "results"
    results.mkdir()
    validator = MagicMock()
    validator.validate.side_effect = ValidationFailed("stopped here")
    backend = BackendManager(str(data))
    assert backend._acquire_lock(str(results))[0]
    try:
        out = _dash_worker(app, data, results, validator)
    finally:
        backend._release_lock()
    validator.validate.assert_not_called()
    assert out[3]["sentence"] == SENTENCES["running"]
    assert vl.running_validation(data) is None
    _dash_worker(app, data, results, validator)
    validator.validate.assert_called_once()


def test_a_start_and_a_validation_at_once_never_both_launch(
        tmp_path, installation):
    data, config = installation
    outdir = str(tmp_path / "out")
    for n in range(60):
        launched = []
        backend = _launching_backend(data, config, launched)
        gate, done = threading.Barrier(2), threading.Barrier(2)

        def start():
            # The launch keeps the run lock until the validation has decided.
            backend.workflow_manager = SimpleNamespace(
                start=lambda **kw: (launched.append("start"),
                                    (done.wait(10), (False, "x"))[1])[1])
            gate.wait(10)
            time.sleep((n % 6) * 0.0002)
            if backend.start()[1] == RUNNING:
                done.wait(10)

        def validate():
            gate.wait(10)
            time.sleep((n // 6 % 6) * 0.0002)
            with vl.validation_lock(data, holder="dash", organism=ORGANISM):
                if not analysis_lock_held(outdir):
                    launched.append("validation")
                done.wait(10)

        threads = [threading.Thread(target=f) for f in (start, validate)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        assert len(launched) < 2, launched


def test_the_run_locks_probe(tmp_path):
    results = tmp_path / "results"
    assert analysis_lock_held("") is False
    assert analysis_lock_held(str(results)) is False
    assert not results.exists()
    results.mkdir()
    lock = results / ".nanometa.lock"
    # An application that died, with its pipeline still running or gone.
    child = subprocess.Popen(SLEEP, start_new_session=True)
    try:
        left = json.dumps({"pid": _dead_pid(), "nextflow_pid": child.pid})
        lock.write_text(left)
        assert analysis_lock_held(str(results)) is True
    finally:
        child.kill()
        child.wait()
    assert analysis_lock_held(str(results)) is False
    assert lock.read_text() == left
    # A lock that cannot be read may be held; the caller says which it is.
    lock.chmod(0)
    try:
        with pytest.raises(PermissionError):
            analysis_lock_held(str(results))
    finally:
        lock.chmod(0o644)


def test_a_probe_of_the_run_lock_never_makes_a_start_fail(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    backend = BackendManager(str(tmp_path / "data"))
    stop = threading.Event()

    def read():
        while not stop.is_set():
            analysis_lock_held(str(results))

    # The file of an application that died: a probe opens it, and a start
    # takes it unless it can read it as stale.
    lock = results / ".nanometa.lock"
    readers = [threading.Thread(target=read) for _ in range(2)]
    for reader in readers:
        reader.start()
    try:
        for _ in range(300):
            lock.write_text("{}")
            ok, message = backend._acquire_lock(str(results))
            assert ok, message
            backend._release_lock()
    finally:
        stop.set()
        for reader in readers:
            reader.join()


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
    assert gate(1, None)[1]["clicks"] == 1


# -- Dash's worker (R2) --------------------------------------------------------

def _dash_worker(app, data, results, validator):
    worker = get_callback_fn(app, "validation-results-section.children",
                             input_contains="on-demand-validation-request")
    with patch("nanometa_live.core.workflow.on_demand_validator."
               "OnDemandValidator", return_value=validator):
        return worker(MagicMock(), {
            "id": "a request", "taxids_are_ncbi": True,
            "target": {"taxid": 263, "name": ORGANISM, "method": "blast",
                       "sample": "barcode01", "entry": None},
            "config": {"data_dir": str(data),
                       "results_output_directory": str(results)}})


def test_dashs_worker_takes_the_lock_around_the_validation(tmp_path):
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    app = make_callback_app(register_main_callbacks)
    data, results = tmp_path / "data", tmp_path / "results"
    results.mkdir()
    seen = []
    validator = MagicMock()

    def validate(*_args, **_kwargs):
        seen.append(vl.running_validation(data))
        raise ValidationFailed("stopped here")

    validator.validate.side_effect = validate
    _dash_worker(app, data, results, validator)
    assert seen == [vl.RunningValidation(ORGANISM, "dash", None, False)]
    assert vl.running_validation(data) is None

    validator.reset_mock()
    with vl.validation_lock(data, holder="v2", organism="Brucella melitensis"):
        out = _dash_worker(app, data, results, validator)
    validator.validate.assert_not_called()
    # The refusal is the sentence itself.
    assert out[3]["sentence"] == vl.VALIDATION_RUNNING.format(
        organism="Brucella melitensis")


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
