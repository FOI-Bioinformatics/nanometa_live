"""Run control through the API: POST /run/start, POST /run/stop, and the
``controls`` field of GET /run/status (plan 4a, Task 6).

Every route decides through ``viewmodels/run_control.py`` (``plan_start``,
``plan_stop``, ``run_controls``) and answers within the request: 202 with a
job when a start or stop began, 409 with a collision or a refusal, 403 from
the write guard. The launch itself runs in the backend's transition thread,
and the job follows its outcome.

The backend is a real ``BackendManager`` whose ``start`` and ``stop`` are
replaced by functions that record their calls and can be held; nothing runs
Nextflow.
"""

import json
import logging
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.viewmodels import run_control as rc
from tests.run_control_scenarios import (
    FAILING,
    ORPHAN,
    READY,
    config_for,
    write_folder,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "api"
PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'
START = "/api/v1/run/start"
STOP = "/api/v1/run/stop"


class Checker:
    """A readiness checker whose report is fixed per instance class."""
    state = READY

    def check_readiness(self, config, watchlist_entries=None,
                        reload_genomes=False):
        from nanometa_live.core.workflow.readiness_checker import (
            CheckResult, ReadinessReport, Severity)
        return ReadinessReport(checks=[
            CheckResult(c["name"], c["passed"], Severity(c["severity"]),
                        c["message"])
            for c in self.state["checks"]])


class FailingChecker(Checker):
    state = FAILING


class Rig:
    """A real BackendManager, session, hub, readiness service and job
    manager behind the API, with a client holding the page's write cookie.
    """

    def __init__(self, tmp_path, config, *, checker=Checker):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.jobs import JobManager
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.viewmodels.readiness import ReadinessService

        dist = tmp_path / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text(INDEX)
        self.data = tmp_path / "data"
        self.backend = BackendManager(str(self.data))
        self.backend.watchlist_matches = lambda outdir: None
        self.start_gate = threading.Event()
        self.start_gate.set()
        self.stop_gate = threading.Event()
        self.stop_gate.set()
        self.starts = []
        self.stops = []
        self.start_result = (True, "Backend started successfully with profile: conda")
        self.backend.start = self._fake_start
        self.backend.stop = self._fake_stop
        self.session = ConfigService(config, backend=self.backend)
        self.readiness = ReadinessService(checker_factory=checker)
        self.hub = StateHub(self.backend, self.session, readiness=self.readiness)
        self.jobs = JobManager(self.hub)
        self.app = create_api(self.backend, self.session, self.hub,
                              frontend_dist=dist, jobs=self.jobs,
                              readiness=self.readiness)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie

    def _fake_start(self, profile=None, resume=False):
        self.starts.append({"resume": resume,
                            "config": dict(self.backend.config or {})})
        self.start_gate.wait(10)
        return self.start_result

    def _fake_stop(self):
        self.stops.append(1)
        self.stop_gate.wait(10)
        with self.backend._status_lock:
            self.backend.status["running"] = False
        return True, "Backend stopped successfully"

    def ready(self, config=None):
        """The readiness service holds a result for ``config`` (the
        session's by default), checked synchronously."""
        self.readiness.submit(config if config is not None
                              else self.session.effective_config(), [])
        self.readiness._probe_once()

    def running(self, value=True):
        with self.backend._status_lock:
            self.backend.status["running"] = value
        self.hub.tick()

    def post(self, path, body=None, *, raw=None, client=None):
        client = client or self.client
        headers = {"Origin": LOCAL}
        if raw is not None:
            return client.post(path, content=raw, headers=headers)
        if body is None:
            return client.post(path, headers=headers)
        return client.post(path, json=body, headers=headers)

    def job(self, job_id, timeout=10.0):
        """The job once it has ended."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            view = self.client.get(f"/api/v1/jobs/{job_id}").json()
            if view["state"] in ("done", "failed"):
                return view
            time.sleep(0.02)
        raise AssertionError(f"job {job_id} did not end")

    def close(self):
        self.start_gate.set()
        self.stop_gate.set()
        for _ in range(500):
            if not self.backend.transition_in_progress():
                break
            time.sleep(0.01)
        self.jobs.shutdown()


@pytest.fixture
def make_rig(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "nmdata"))
    # The enabled watchlist is empty: the route and the readiness service
    # then compute the same fingerprint without the live singleton.
    monkeypatch.setattr(
        "nanometa_live.api.run_control.watchlist_entries_snapshot",
        lambda config: [])
    # Dash's Start reads it through the plan and the service (plan 4a Task 7).
    monkeypatch.setattr(
        "nanometa_live.viewmodels.run_control.watchlist_entries_snapshot",
        lambda config: [])
    monkeypatch.setattr(
        "nanometa_live.viewmodels.readiness.watchlist_entries_snapshot",
        lambda config: [])
    rigs = []

    def make(config=None, **kwargs):
        if config is None:
            config = config_for(str(tmp_path / "run"))
        rig = Rig(tmp_path, config, **kwargs)
        rigs.append(rig)
        return rig

    yield make
    for rig in rigs:
        rig.close()


def _refusal(r, code):
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["job"] is None and body.get("collision") is None
    refusal = body["refusal"]
    assert refusal["code"] == code, refusal
    assert refusal["title"] and refusal["message"]
    return refusal


def _collision(r):
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["job"] is None and body["refusal"] is None
    return body["collision"]


def _archives(outdir):
    return sorted(n for n in os.listdir(outdir) if n.startswith("_archive_"))


# --------------------------------------------------------------------------- #
# Status codes
# --------------------------------------------------------------------------- #

def test_a_start_answers_202_with_a_job_and_names_its_folder(make_rig, tmp_path):
    rig = make_rig()
    rig.ready()
    r = rig.post(START)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["refusal"] is None and body["collision"] is None
    assert body["outdir"] == str(tmp_path / "run")
    assert body["epoch"] == rig.hub.snapshot().epoch
    job = rig.job(body["job"]["id"])
    assert job["kind"] == "start" and job["state"] == "done"
    assert job["outcome_text"] == "Backend started successfully with profile: conda"
    assert len(rig.starts) == 1
    assert rig.starts[0]["config"]["results_output_directory"] == str(tmp_path / "run")


def test_a_stop_answers_202_with_a_job(make_rig):
    rig = make_rig()
    rig.running()
    r = rig.post(STOP)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["refusal"] is None
    job = rig.job(body["job"]["id"])
    assert job["kind"] == "stop" and job["state"] == "done"
    assert job["outcome_text"] == "Backend stopped successfully"
    assert len(rig.stops) == 1


def test_a_populated_folder_answers_409_with_the_collision(make_rig, tmp_path):
    outdir = write_folder(str(tmp_path), "run", record_config=config_for("x"))
    rig = make_rig(config_for(outdir))
    rig.ready()
    collision = _collision(rig.post(START))
    assert collision["outdir"] == outdir
    assert collision["found"] == ["kraken2", "fastp"]
    assert collision["can_continue"] is True and collision["key"]
    assert {s["level"] for s in collision["sections"]} <= {"danger", "warning"}
    assert collision["archive_text"] == rc.ARCHIVE_TEXT
    assert rig.starts == [] and _archives(outdir) == []


@pytest.mark.parametrize("path", [START, STOP])
def test_a_write_without_the_page_cookie_is_403(make_rig, path):
    rig = make_rig()
    rig.ready()
    rig.running(path == STOP)
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)
    r = rig.post(path, client=bare)
    assert r.status_code == 403
    assert isinstance(r.json()["detail"], str)
    assert rig.starts == [] and rig.stops == []
    assert rig.jobs.list() == ()


def test_each_start_refusal_is_its_own_code(make_rig, tmp_path):
    """One answer per refusal code POST /run/start can give."""
    clean = str(tmp_path / "clean")
    foreign = write_folder(str(tmp_path), "foreign")
    other = write_folder(str(tmp_path), "other", record_config=config_for(
        "x", nanopore_output_directory="/data/other"))
    seen = {}

    rig = make_rig({})
    seen["no_config"] = _refusal(rig.post(START), "no_config")

    rig = make_rig(config_for(clean), checker=FailingChecker)
    rig.ready()
    seen["not_ready"] = _refusal(rig.post(START), "not_ready")

    rig = make_rig(config_for(clean))
    rig.ready(config_for(clean, kraken_db="/db/other"))
    seen["readiness_other_config"] = _refusal(rig.post(START),
                                              "readiness_other_config")

    rig = make_rig(config_for(clean, visualization_only=True))
    rig.ready()
    seen["visualization_only"] = _refusal(rig.post(START), "visualization_only")

    rig = make_rig(config_for(clean))
    rig.ready()
    rig.running()
    seen["in_progress"] = _refusal(rig.post(START), "in_progress")
    assert seen["in_progress"]["message"] == rc.RUNNING

    rig = make_rig(config_for(clean))
    rig.ready()
    rig.backend.read_orphan_run = lambda outdir: dict(
        ORPHAN, results_dir=outdir, lock_file=os.path.join(outdir, ".nanometa.lock"))
    seen["orphan"] = _refusal(rig.post(START), "orphan")

    rig = make_rig(dict(config_for(""), results_dir_override=""))
    rig.ready()
    with patch("nanometa_live.app.utils.outdir_resolution.resolve_run_outdir",
               return_value=""):
        seen["no_folder"] = _refusal(rig.post(START), "no_folder")

    for name, outdir in (("resume_without_record", foreign),
                         ("input_differs", other)):
        rig = make_rig(config_for(outdir))
        rig.ready()
        key = _collision(rig.post(START))["key"]
        seen[name] = _refusal(rig.post(START, {
            "decision": "continue", "outdir": outdir, "key": key}), name)

    rig = make_rig(config_for(clean))
    rig.ready()
    seen["not_understood"] = _refusal(rig.post(START, {"decision": "maybe"}),
                                      "not_understood")

    data_dir = tmp_path / "data"
    rig = make_rig(config_for(clean, data_dir=str(data_dir)))
    rig.ready()
    with preparation_lock(data_dir, "v2", IMPORT_WHAT):
        seen["import_running"] = _refusal(rig.post(START), "import_running")
    assert seen["import_running"]["level"] == "warning"
    assert seen["import_running"]["message"] == rc.IMPORT_RUNNING
    with validation_lock(data_dir, holder="dash", organism="X"):
        seen["validation_running"] = _refusal(
            rig.post(START), "validation_running")
    assert rig.starts == []
    assert set(seen) | {"not_running"} == set(rc.REFUSAL_CODES)
    for code, refusal in seen.items():
        assert refusal["level"] in ("danger", "warning", "info"), code
    assert seen["not_understood"]["message"] == rc.NOT_UNDERSTOOD


def test_a_start_during_a_transition_is_refused_with_pythons_sentence(make_rig):
    rig = make_rig()
    rig.ready()
    rig.start_gate.clear()
    assert rig.post(START).status_code == 202
    refusal = _refusal(rig.post(START), "in_progress")
    assert refusal["message"] == "A start or stop is already in progress."
    assert len(rig.starts) <= 1


def test_each_stop_refusal_is_its_own_code(make_rig):
    rig = make_rig()
    refusal = _refusal(rig.post(STOP), "not_running")
    assert refusal["message"] == rc.NOT_RUNNING
    rig.running()
    rig.stop_gate.clear()
    assert rig.post(STOP).status_code == 202
    refusal = _refusal(rig.post(STOP), "in_progress")
    assert refusal["message"] == rc.IN_PROGRESS
    assert len(rig.stops) == 1


def test_a_readiness_refusal_submits_the_configuration(make_rig, tmp_path):
    from nanometa_live.viewmodels.readiness import readiness_fingerprint
    config = config_for(str(tmp_path / "clean"))
    rig = make_rig(config)
    rig.ready(config_for(str(tmp_path / "clean"), kraken_db="/db/other"))
    _refusal(rig.post(START), "readiness_other_config")
    assert rig.readiness._input["fingerprint"] == readiness_fingerprint(config, [])
    # The check for this configuration opens the gate.
    rig.readiness._probe_once()
    assert rig.post(START).status_code == 202


# --------------------------------------------------------------------------- #
# Review Focus 2 and 3; archive, continue
# --------------------------------------------------------------------------- #

def _with_rig_readiness(rig, fn):
    """``fn`` run with the rig's readiness service and configuration service
    as the process's: Dash's Start reads the process's readiness service
    (Correction R6) and plans from its configuration service (plan 4b,
    C10), as the server composition registers them."""
    from nanometa_live.api import config_service as config_module
    from nanometa_live.viewmodels import readiness as readiness_module

    def run(*args):
        with patch.object(readiness_module, "_service", rig.readiness), \
                patch.object(config_module, "_config_service", rig.session):
            return fn(*args)
    return run


def _dash_start(rig, config=None):
    """Dash's Start callback over the same backend (the Dash path), pressed
    with ``config`` (the session's by default)."""
    from nanometa_live.app.callbacks.start_stop import register_start_stop
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    app = make_callback_app(lambda a: register_start_stop(a, rig.backend))
    fn = _with_rig_readiness(rig, get_callback_fn(
        app, "collision-modal", input_contains="start-stop-button"))
    return lambda: fn(1, config if config is not None
                      else rig.session.effective_config(), {"running": False})


def _dash_archive(rig):
    from nanometa_live.app.callbacks.start_stop import register_start_stop
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    app = make_callback_app(lambda a: register_start_stop(a, rig.backend))
    return _with_rig_readiness(rig, get_callback_fn(
        app, "collision-modal", input_contains="collision-archive-btn"))


def _together(*fns):
    """Run the functions on threads released at once; their results."""
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def run(i, fn):
        barrier.wait()
        try:
            results[i] = fn()
        except Exception as exc:     # surfaced by the assertions
            results[i] = exc

    threads = [threading.Thread(target=run, args=(i, fn))
               for i, fn in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return results


def test_two_starts_at_once_launch_one_run(make_rig, tmp_path):
    """Review Focus 2: a Start from /v2 and a Start from a Dash tab in the
    same second. One launches, the other is refused, nothing is archived
    twice, and both interfaces describe the one run."""
    outdir = str(tmp_path / "run")
    for order in ("api_first", "dash_first", "together"):
        rig = make_rig(config_for(outdir))
        rig.ready()
        rig.start_gate.clear()
        dash_start = _dash_start(rig)
        api_start = lambda: rig.post(START)   # noqa: E731
        if order == "api_first":
            api, dash = api_start(), dash_start()
        elif order == "dash_first":
            dash = dash_start()
            api = api_start()
        else:
            api, dash = _together(api_start, dash_start)
        toast = dash[0]
        launched = [api.status_code == 202, toast["title"] == "Starting Analysis"]
        assert sorted(launched) == [False, True], (order, api.text, toast)
        if api.status_code != 202:
            assert _refusal(api, "in_progress")["message"] == (
                "A start or stop is already in progress.")
        else:
            assert "in progress" in toast["message"].lower(), toast
        rig.start_gate.set()
        rig.close()
        assert len(rig.starts) == 1, order
        assert rig.backend.config["results_output_directory"] == outdir
        assert rig.session.results_dir(rig.backend.get_status()) == outdir

    # Two Archive decisions in flight, one from each interface, archive once.
    populated = write_folder(str(tmp_path), "populated",
                             record_config=config_for("x"))
    rig = make_rig(config_for(populated))
    rig.ready()
    rig.start_gate.clear()
    key = _collision(rig.post(START))["key"]
    archive = _dash_archive(rig)
    import dash as dash_module
    # The dialog Dash showed: the folder and the collision's key.
    pending = {"outdir": populated, "found": ["fastp", "kraken2"],
               "has_metadata": True, "key": key}

    def dash_decision():
        with patch.object(dash_module, "ctx",
                          MagicMock(triggered_id="collision-archive-btn")):
            return archive(1, None, None, pending,
                           rig.session.effective_config(), {"running": False})

    api, dash = _together(
        lambda: rig.post(START, {"decision": "archive", "outdir": populated,
                                 "key": key}),
        dash_decision)
    rig.start_gate.set()
    rig.close()
    assert len(rig.starts) == 1
    assert len(_archives(populated)) == 1
    assert sorted([api.status_code == 202,
                   dash[1]["title"] == "Starting Analysis"]) == [False, True]


def test_a_dash_start_refused_after_its_plan_replaces_no_configuration(make_rig, tmp_path):
    """The window between Dash's plan and the backend's guard: the plan
    passed (no transition seen), then start_async refused because the API's
    start had begun. The API's run keeps its configuration, and Dash shows
    the in-progress refusal."""
    api_dir, dash_dir = str(tmp_path / "api_run"), str(tmp_path / "dash_run")
    rig = make_rig(config_for(api_dir))
    rig.ready()
    rig.start_gate.clear()
    assert rig.post(START).status_code == 202
    # Dash plans from the configuration service, which now holds the
    # launched configuration (plan 4b, C10); its readiness is checked.
    rig.ready()
    with patch.object(rig.backend, "transition_in_progress", return_value=False):
        toast = _dash_start(rig, config_for(dash_dir))()[0]
    assert toast == {"title": "Please wait",
                     "message": "A start or stop is already in progress.",
                     "color": "info"}
    assert rig.backend.config["results_output_directory"] == api_dir
    rig.start_gate.set()
    rig.close()
    assert [s["config"]["results_output_directory"] for s in rig.starts] == [api_dir]
    assert rig.backend.config["results_output_directory"] == api_dir


def test_a_decision_for_a_folder_that_changed_is_described_again(make_rig, tmp_path):
    """Review Focus 3: between the dialog and the decision another tab
    applied a new name, or files arrived. The decision is answered with the
    new description and nothing is archived or started."""
    first = write_folder(str(tmp_path), "first", record_config=config_for("x"))
    second = write_folder(str(tmp_path), "second", record_config=config_for("x"))
    rig = make_rig(config_for(first))
    rig.ready()
    shown = _collision(rig.post(START))
    # Another tab applies a new results folder.
    rig.session.adopt_launch(config_for(second))
    rig.ready()
    again = _collision(rig.post(START, {"decision": "archive", "outdir": first,
                                        "key": shown["key"]}))
    assert again["outdir"] == second and again["key"] != shown["key"]
    assert rig.starts == [] and _archives(first) == [] and _archives(second) == []
    # Files arrive in the folder shown (a new result subfolder).
    os.makedirs(os.path.join(second, "seqkit"))
    with open(os.path.join(second, "seqkit", "s1.tsv"), "w") as fh:
        fh.write("x\n")
    renewed = _collision(rig.post(START, {"decision": "archive",
                                          "outdir": second,
                                          "key": again["key"]}))
    assert "seqkit" in renewed["found"] and renewed["key"] != again["key"]
    assert rig.starts == [] and _archives(second) == []
    # The decision on the description now shown is acted on.
    r = rig.post(START, {"decision": "archive", "outdir": second,
                         "key": renewed["key"]})
    assert r.status_code == 202, r.text
    rig.job(r.json()["job"]["id"])
    assert len(_archives(second)) == 1


def test_archive_then_start_is_one_job(make_rig, tmp_path):
    outdir = write_folder(str(tmp_path), "run", record_config=config_for("x"))
    rig = make_rig(config_for(outdir))
    rig.ready()
    key = _collision(rig.post(START))["key"]
    r = rig.post(START, {"decision": "archive", "outdir": outdir, "key": key})
    assert r.status_code == 202, r.text
    job = rig.job(r.json()["job"]["id"])
    assert job["state"] == "done"
    assert "Previous results archived to" in job["outcome_text"]
    assert len(rig.jobs.list()) == 1
    assert len(rig.starts) == 1 and rig.starts[0]["resume"] is False
    archives = _archives(outdir)
    assert len(archives) == 1
    assert sorted(os.listdir(os.path.join(outdir, archives[0]))) == ["fastp", "kraken2"]


def test_continue_launches_with_resume(make_rig, tmp_path):
    outdir = write_folder(str(tmp_path), "run", record_config=config_for("x"))
    rig = make_rig(config_for(outdir))
    rig.ready()
    for sub in ("work", ".nextflow"):
        os.makedirs(rig.data / sub, exist_ok=True)
    (rig.data / "work" / "ab").mkdir(exist_ok=True)
    key = _collision(rig.post(START))["key"]
    r = rig.post(START, {"decision": "continue", "outdir": outdir, "key": key})
    assert r.status_code == 202, r.text
    job = rig.job(r.json()["job"]["id"])
    assert job["state"] == "done"
    assert len(rig.starts) == 1 and rig.starts[0]["resume"] is True
    assert _archives(outdir) == []


def test_without_an_override_the_folder_is_named_after_the_analysis(
        make_rig, tmp_path):
    """RUN-16: with no results_dir_override the run's folder is the
    project's results folder named after the analysis; a folder written
    back by an earlier Start (results_output_directory) is not reused, and
    the derived folder is the one the launch writes back."""
    project = tmp_path / "proj"
    config = dict(config_for(""), project_dir=str(project),
                  analysis_name="Patient 0042 blood",
                  results_output_directory=str(tmp_path / "earlier"))
    rig = make_rig(config)
    rig.ready()
    r = rig.post(START)
    assert r.status_code == 202, r.text
    derived = str(project / "results" / "Patient_0042_blood")
    assert r.json()["outdir"] == derived
    assert rig.job(r.json()["job"]["id"])["state"] == "done"
    assert rig.starts[0]["config"]["results_output_directory"] == derived


def test_a_folder_another_instance_holds_is_a_failed_job_with_the_lock_sentence(
        make_rig, tmp_path):
    """RUN-47: a start into a folder whose lock another live instance holds
    is refused by the backend's lock; the test drives the real
    ``BackendManager._acquire_lock`` in place of ``BackendManager.start``
    (which returns that function's answer unchanged). The job states the
    lock's sentence with the lock file. The lock's record (user, host name,
    PIDs) stays in Dash's toast and the log: ``GET /jobs/{id}`` can be read
    from a network page (final fix wave, S-M5).
    """
    outdir = tmp_path / "run"
    outdir.mkdir()
    holder = BackendManager(str(tmp_path / "holder"))
    assert holder._acquire_lock(str(outdir))[0]
    try:
        rig = make_rig()
        rig.backend.start = (lambda profile=None, resume=False:
                             rig.backend._acquire_lock(str(outdir)))
        rig.ready()
        r = rig.post(START)
        assert r.status_code == 202, r.text
        job = rig.job(r.json()["job"]["id"])
        assert job["state"] == "failed"
        lock_file = str(outdir / ".nanometa.lock")
        assert job["outcome_text"] == (
            "Another pipeline is already running in this directory. "
            f"Lock file: {lock_file}")
        assert f'"pid": {os.getpid()}' not in job["outcome_text"]
        # Dash's toast reads the backend's outcome, which keeps the record.
        outcome = rig.backend.consume_transition_result()
        assert "\nLock info: " in outcome["message"]
        assert f'"pid": {os.getpid()}' in outcome["message"]
    finally:
        holder._release_lock()


# --------------------------------------------------------------------------- #
# Malformed input, timing, failures
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("raw", [
    b"not json", b"{", b"[]", b'"archive"', b"7",
    pytest.param(b"[" * 200_000, id="nested too deeply"),
    json.dumps({"decision": "maybe"}).encode(),
    json.dumps({"decision": ["archive"]}).encode(),
    json.dumps({"decision": "archive", "outdir": 5}).encode(),
    json.dumps({"decision": "archive", "outdir": "/x", "key": 7}).encode(),
    json.dumps({"decision": "cancel", "outdir": "/x"}).encode(),
])
def test_a_malformed_body_is_a_refusal_never_422(make_rig, raw):
    rig = make_rig()
    rig.ready()
    refusal = _refusal(rig.post(START, raw=raw), "not_understood")
    assert refusal["message"] == "The decision was not understood; open the dialog again."
    assert rig.starts == []


@pytest.mark.parametrize("raw", [None, b"", b"null", b"{}"])
def test_a_missing_body_is_a_first_press(make_rig, raw):
    rig = make_rig()
    rig.ready()
    r = rig.post(START) if raw is None else rig.post(START, raw=raw)
    assert r.status_code == 202, r.text


def test_the_write_routes_answer_within_200_ms(make_rig):
    rig = make_rig()
    rig.ready()
    rig.hub.tick()
    rig.start_gate.clear()
    t0 = time.perf_counter()
    r = rig.post(START)
    start_s = time.perf_counter() - t0
    assert r.status_code == 202
    assert rig.backend.transition_in_progress()
    rig.start_gate.set()
    rig.job(r.json()["job"]["id"])
    rig.running()
    rig.stop_gate.clear()
    t0 = time.perf_counter()
    r = rig.post(STOP)
    stop_s = time.perf_counter() - t0
    assert r.status_code == 202
    assert rig.backend.transition_in_progress()
    assert start_s < 0.2 and stop_s < 0.2, (start_s, stop_s)


def test_a_launch_moves_the_session_to_the_run(make_rig, tmp_path):
    """R8: after an API launch the session holds the launched configuration,
    so the pages follow the run's folder after the run ends."""
    old = str(tmp_path / "old")
    new = str(tmp_path / "new")
    rig = make_rig(dict(config_for(new), results_output_directory=old))
    submitted = []
    rig.session.on_change = lambda: submitted.append(
        rig.session.effective_config())
    rig.ready()
    assert rig.session.results_dir() == old
    r = rig.post(START)
    assert r.status_code == 202 and r.json()["outdir"] == new
    rig.job(r.json()["job"]["id"])
    assert rig.session.effective_config()["results_output_directory"] == new
    assert [c["results_output_directory"] for c in submitted] == [new]
    rig.running()
    assert rig.session.results_dir() == new
    rig.running(False)
    assert rig.session.results_dir() == new
    assert rig.hub.snapshot().results_dir == new


def test_after_a_launch_the_next_start_needs_one_readiness_check(make_rig, tmp_path):
    """The launched configuration carries its folder, which the readiness
    fingerprint reads. With the server's wiring (a session change submits
    the configuration), the next Start passes the gate once the service has
    checked it, and is told readiness is being checked until then."""
    rig = make_rig()
    rig.session.on_change = lambda: rig.readiness.submit(
        rig.session.effective_config(), [])
    rig.ready()
    r = rig.post(START)
    rig.job(r.json()["job"]["id"])
    _refusal(rig.post(START), "readiness_other_config")
    rig.readiness._probe_once()
    r = rig.post(START)
    assert r.status_code == 202, r.text


def test_an_unexpected_failure_is_a_refusal_naming_the_type(make_rig, caplog):
    rig = make_rig()
    rig.ready()
    secret = "secret /private/path"
    with patch("nanometa_live.api.run_control.rc.plan_start",
               side_effect=RuntimeError(secret)), \
            caplog.at_level(logging.ERROR, logger="nanometa_live.api.run_control"):
        first = _refusal(rig.post(START), "unexpected")
        second = _refusal(rig.post(START), "unexpected")
    assert first == second
    assert first["message"] == "The start could not be completed: RuntimeError."
    assert secret not in json.dumps(first)
    assert sum(secret in rec.getMessage() for rec in caplog.records) == 1
    with patch("nanometa_live.api.run_control.rc.plan_stop",
               side_effect=KeyError(secret)):
        refusal = _refusal(rig.post(STOP), "unexpected")
    assert refusal["message"] == "The stop could not be completed: KeyError."
    # An exception inside the start transition: the job names the type.
    rig.backend.start = MagicMock(side_effect=RuntimeError(secret))
    r = rig.post(START)
    assert r.status_code == 202
    job = rig.job(r.json()["job"]["id"])
    assert job["state"] == "failed"
    assert job["outcome_text"] == "The start could not be completed: RuntimeError."
    assert secret not in json.dumps(job)


def test_a_refused_start_is_a_failed_job_with_the_backends_sentence(make_rig):
    rig = make_rig()
    rig.ready()
    rig.start_result = (False, "Kraken database is required")
    r = rig.post(START)
    job = rig.job(r.json()["job"]["id"])
    assert job["state"] == "failed"
    assert job["outcome_text"] == "Kraken database is required"


def test_a_start_the_guard_refuses_leaves_the_running_config(tmp_path):
    """The configuration is taken only by the transition that is accepted,
    and never over a run that is active."""
    bm = BackendManager(str(tmp_path / "data"))
    gate = threading.Event()
    bm.start = lambda profile=None, resume=False: (gate.wait(5), (True, "ok"))[1]
    first, second = {"name": "first"}, {"name": "second"}
    assert bm.start_async(config=first)[0] is True
    assert bm.config == first
    ok, _msg, tid = bm.start_async(config=second)
    assert ok is False and tid is None
    assert bm.config == first
    gate.set()
    for _ in range(500):
        if not bm.transition_in_progress():
            break
        time.sleep(0.01)
    bm.status["running"] = True
    assert bm.start_async(config=second)[0] is True
    assert bm.config == first
    for _ in range(500):
        if not bm.transition_in_progress():
            break
        time.sleep(0.01)


# --------------------------------------------------------------------------- #
# The controls on /run/status
# --------------------------------------------------------------------------- #

def _controls(rig):
    r = rig.client.get("/api/v1/run/status")
    assert r.status_code == 200, r.text
    return r.json()["controls"]


def test_status_controls_follow_the_state(make_rig, tmp_path):
    clean = str(tmp_path / "clean")
    # Idle and ready.
    rig = make_rig(config_for(clean))
    rig.ready()
    rig.hub.tick()
    assert _controls(rig) == {
        "start": {"available": True, "label": "Start Analysis", "reason": None,
                  "recheck": False},
        "stop": {"available": False, "label": "Stop Analysis"}}
    # Not ready.
    rig = make_rig(config_for(clean), checker=FailingChecker)
    rig.ready()
    rig.hub.tick()
    start = _controls(rig)["start"]
    assert start["available"] is False
    assert start["reason"].startswith("The readiness checklist has failures")
    # Running.
    rig = make_rig(config_for(clean))
    rig.ready()
    rig.running()
    controls = _controls(rig)
    assert controls["start"] == {"available": False, "label": "Start Analysis",
                                 "reason": rc.RUNNING, "recheck": False}
    assert controls["stop"]["available"] is True
    # A stop in progress: neither, whatever the held status says.
    rig.stop_gate.clear()
    assert rig.post(STOP).status_code == 202
    controls = _controls(rig)
    assert controls["start"]["reason"] == rc.IN_PROGRESS
    assert controls["stop"]["available"] is False
    # A start in progress.
    rig = make_rig(config_for(clean))
    rig.ready()
    rig.start_gate.clear()
    assert rig.post(START).status_code == 202
    controls = _controls(rig)
    assert controls["start"] == {"available": False, "label": "Start Analysis",
                                 "reason": rc.IN_PROGRESS, "recheck": False}
    assert controls["stop"]["available"] is False
    # Visualization only.
    rig = make_rig(config_for(clean, visualization_only=True))
    rig.ready()
    rig.hub.tick()
    assert _controls(rig)["start"] == {
        "available": False, "label": "Start Analysis",
        "reason": rc.VISUALIZATION_ONLY, "recheck": False}


def test_a_failure_to_decide_the_controls_is_never_a_500(make_rig):
    rig = make_rig()
    with patch("nanometa_live.api.run_control.rc.run_controls",
               side_effect=ValueError("secret")):
        controls = _controls(rig)
    assert controls["start"]["available"] is False
    assert controls["start"]["reason"] == (
        "The controls could not be determined: ValueError.")
    assert controls["start"]["recheck"] is False
    assert controls["stop"]["available"] is False


def test_status_says_to_ask_again_while_a_validation_blocks_start(
        make_rig, tmp_path):
    """No event tells a page that a validation of Dash's worker has ended."""
    from nanometa_live.core.workflow.validation_lock import validation_lock
    data = tmp_path / "installation"
    rig = make_rig(config_for(str(tmp_path / "clean"), data_dir=str(data)))
    rig.ready()
    rig.hub.tick()
    with validation_lock(data, holder="dash", organism="Brucella"):
        start = _controls(rig)["start"]
        assert (start["available"], start["recheck"]) == (False, True)
        assert "Brucella" in start["reason"]
    start = _controls(rig)["start"]
    assert (start["available"], start["recheck"]) == (True, False)


# --------------------------------------------------------------------------- #
# The tick, the guard, the fixtures
# --------------------------------------------------------------------------- #

def test_routes_add_nothing_to_the_tick(make_rig):
    """A real tick calls none of the routes' decisions and submits no job.
    Recording mocks: the hub catches Exception, so a patch that raises
    could not fail this test."""
    rig = make_rig()
    rig.ready()
    names = [
        "nanometa_live.viewmodels.run_control.plan_start",
        "nanometa_live.viewmodels.run_control.plan_stop",
        "nanometa_live.viewmodels.run_control.run_controls",
        "nanometa_live.api.run_control.rc.plan_start",
        "nanometa_live.api.run_control.rc.plan_stop",
        "nanometa_live.api.run_control.rc.run_controls",
    ]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    submit = patch.object(rig.jobs, "submit").start()
    start_async = patch.object(rig.backend, "start_async").start()
    stop_async = patch.object(rig.backend, "stop_async").start()
    try:
        rig.hub.tick()
        rig.running()
        rig.hub.tick()
    finally:
        patch.stopall()
    assert [m.call_count for m in mocks] == [0] * len(names)
    assert submit.call_count == start_async.call_count == stop_async.call_count == 0


def test_every_write_route_takes_the_guard(tmp_path):
    from fastapi.routing import APIRoute
    from nanometa_live.api.app import create_api
    from nanometa_live.api.write_guard import require_write

    app = create_api(MagicMock(), MagicMock(), MagicMock(),
                     frontend_dist=tmp_path, readiness=MagicMock())

    def walk(routes):
        for r in routes:
            inner = getattr(r, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes)
            elif isinstance(r, APIRoute) and r.path.startswith("/api/v1"):
                yield r

    writes = {r.path: any(d.call is require_write
                          for d in r.dependant.dependencies)
              for r in walk(app.routes) if r.methods - {"GET", "HEAD"}}
    assert {"/api/v1/run/start", "/api/v1/run/stop"} <= set(writes)
    assert all(writes.values()), writes


def test_the_run_control_routes_are_in_the_committed_schema():
    schema = json.loads((ROOT / "docs" / "api" / "openapi-v1.json").read_text())
    for path in ("/api/v1/run/start", "/api/v1/run/stop"):
        op = schema["paths"][path]["post"]
        assert {"202", "409"} <= set(op["responses"]), path
        assert "422" not in op["responses"], path
    status = schema["components"]["schemas"]["RunStatusResponse"]
    assert "controls" in status["required"]


def test_run_control_and_job_fixtures_cover_each_answer():
    from nanometa_live.api.models import (
        JobsResponse, RunStartResponse, RunStopResponse)
    from pydantic import TypeAdapter
    from nanometa_live.api.jobs import JobView

    bodies = {p.stem.split(".", 1)[1]: json.loads(p.read_text())
              for p in FIXTURES.glob("run_control.*.json")}
    codes = set()
    for name, body in bodies.items():
        model = RunStopResponse if name.startswith("stop_") else RunStartResponse
        assert model.model_validate(body).model_dump(mode="json") == body, name
        if body.get("refusal"):
            codes.add((name.split("_")[0], body["refusal"]["code"]))
    assert {"start_job", "start_collision", "start_collision_no_record",
            "start_collision_input_differs", "stop_job"} <= set(bodies)
    start_codes = {c for kind, c in codes if kind == "start"}
    assert start_codes == set(rc.REFUSAL_CODES) - {"not_running"} | {"unexpected"}
    assert {c for kind, c in codes if kind == "stop"} == {
        "not_running", "in_progress", "unexpected"}

    jobs = {p.stem.split(".", 1)[1]: json.loads(p.read_text())
            for p in FIXTURES.glob("jobs.*.json")}
    adapter = TypeAdapter(JobView)
    states = set()
    from typing import get_args
    from nanometa_live.api.jobs import JobState
    from nanometa_live.api.models import JobCancelRefusal
    refusals = set()
    for name, body in jobs.items():
        if name == "list":
            assert JobsResponse.model_validate(body).model_dump(mode="json") == body
        elif name.startswith("cancel_refused_"):
            # The 409 answers of POST /jobs/{id}/cancel (plan 4c).
            assert JobCancelRefusal.model_validate(body).model_dump(
                mode="json") == body
            refusals.add(body["code"])
        else:
            assert adapter.dump_python(adapter.validate_python(body),
                                       mode="json") == body
            states.add(body["state"])
    assert states == set(get_args(JobState))
    assert refusals == {"not_cancellable", "ended"}
    assert "list" in jobs


def test_the_refusal_codes_of_the_api_are_the_plans_and_unexpected():
    from typing import get_args
    from nanometa_live.api.models.run_control import RefusalCode, UNEXPECTED_CODE
    assert set(get_args(RefusalCode)) == set(rc.REFUSAL_CODES) | {UNEXPECTED_CODE}


def test_a_start_the_backend_refuses_after_the_plan_is_a_refusal(make_rig, tmp_path):
    """The race of Review Focus 2 inside one request: another start begins
    between the plan and the launch. The backend's guard refuses; the answer
    is Python's sentence, no job is made and the session is unchanged."""
    rig = make_rig()
    rig.ready()
    rig.hub.tick()                  # the hub's status is from before the start
    rig.start_gate.clear()
    other = dict(rig.session.effective_config(), analysis_name="other")
    assert rig.backend.start_async(config=other)[0] is True
    rig.backend.transition_in_progress = lambda: False     # the plan's view
    version = rig.session.version
    refusal = _refusal(rig.post(START), "in_progress")
    assert refusal["message"] == "A start or stop is already in progress."
    assert refusal["title"] == rc.IN_PROGRESS_AT_START_TITLE
    assert rig.jobs.list() == ()
    assert rig.session.version == version
    assert rig.backend.config["analysis_name"] == "other"
    del rig.backend.transition_in_progress


# --------------------------------------------------------------------------- #
# Fix round 1 (review of Task 6)
# --------------------------------------------------------------------------- #

SENTINEL = "/sentinel-9f3/secret path"


@pytest.mark.parametrize("message, shown", [
    (f"Start error: [Errno 13] Permission denied: '{SENTINEL}'",
     "Start error: see the log."),
    (f"Setup error: [Errno 2] No such file: '{SENTINEL}'",
     "Setup error: see the log."),
    (f"Invalid JSON configuration: Expecting value in {SENTINEL}",
     "Invalid JSON configuration: see the log."),
    (f"Error acquiring lock: [Errno 13] '{SENTINEL}'\nPrevious results "
     "archived to /results/_archive_x",
     "Error acquiring lock: see the log.\nPrevious results archived to "
     "/results/_archive_x"),
    (f"Invalid YAML configuration: while parsing a flow sequence\n  in "
     f"\"{SENTINEL}/config.yaml\", line 1, column 4:\n    a: [1 {SENTINEL}\n"
     "        ^",
     "Invalid YAML configuration: see the log."),
    (f"Start error: first\n  {SENTINEL}\nPrevious results archived to "
     "/results/_archive_y",
     "Start error: see the log.\nPrevious results archived to "
     "/results/_archive_y"),
    ("Backend is already running", "Backend is already running"),
    ("Archive failed: PermissionError", "Archive failed: PermissionError"),
])
def test_a_job_outcome_never_shows_exception_text(make_rig, caplog, message, shown):
    rig = make_rig()
    rig.ready()
    rig.start_result = (False, message)
    with caplog.at_level(logging.ERROR, logger="nanometa_live.api.run_control"):
        job = rig.job(rig.post(START).json()["job"]["id"])
    assert job["state"] == "failed"
    assert job["outcome_text"] == shown
    assert SENTINEL not in json.dumps(rig.client.get(
        f"/api/v1/jobs/{job['id']}").json())
    if SENTINEL in message:
        assert sum(SENTINEL in r.getMessage() for r in caplog.records) == 1


def test_a_stop_outcome_never_shows_exception_text(make_rig):
    rig = make_rig()
    rig.running()
    rig.backend.stop = lambda: (False, f"Stop error: [Errno 3] '{SENTINEL}'")
    job = rig.job(rig.post(STOP).json()["job"]["id"])
    assert job["outcome_text"] == "Stop error: see the log."


def test_the_session_adopts_only_a_configuration_the_backend_took(make_rig, tmp_path):
    """A run became active after the hub's last tick: the plan launches,
    the backend accepts the transition but keeps the active run's
    configuration, and the session keeps its own."""
    rig = make_rig()
    rig.ready()
    rig.hub.tick()
    active = {"analysis_name": "active", "results_output_directory": "/elsewhere"}
    rig.backend.config = dict(active)
    with rig.backend._status_lock:
        rig.backend.status["running"] = True      # not yet seen by the hub
    version = rig.session.version
    r = rig.post(START)
    assert r.status_code == 202, r.text
    rig.job(r.json()["job"]["id"])
    assert rig.backend.config == active
    assert rig.session.version == version


def test_a_failure_after_the_start_was_accepted_still_answers_202(make_rig, caplog):
    rig = make_rig()
    rig.ready()
    rig.start_gate.clear()
    with patch.object(rig.jobs, "submit", side_effect=RuntimeError("secret")):
        r = rig.post(START)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["job"] is None and body["refusal"] is None
    assert body["outdir"] and rig.backend.transition_in_progress()
    rig.start_gate.set()
    rig.close()
    rig = make_rig()
    rig.ready()
    with patch.object(rig.session, "adopt_launch",
                      side_effect=RuntimeError("secret")):
        r = rig.post(START)
    assert r.status_code == 202, r.text
    assert rig.job(r.json()["job"]["id"])["state"] == "done"
    rig.running()
    with patch.object(rig.jobs, "submit", side_effect=RuntimeError("secret")):
        r = rig.post(STOP)
    assert r.status_code == 202 and r.json()["job"] is None


def test_an_unreadable_watchlist_is_logged_once(make_rig, monkeypatch, caplog):
    rig = make_rig()

    def broken(config):
        raise RuntimeError("watchlist unreadable sentinel")

    monkeypatch.setattr(
        "nanometa_live.api.run_control.watchlist_entries_snapshot", broken)
    with caplog.at_level(logging.ERROR, logger="nanometa_live.api.run_control"):
        for _ in range(3):
            assert rig.client.get("/api/v1/run/status").status_code == 200
    assert sum("sentinel" in r.getMessage() or (
        r.exc_info and "sentinel" in str(r.exc_info[1]))
        for r in caplog.records) == 1


def test_a_changed_description_carries_the_notice(make_rig, tmp_path):
    outdir = write_folder(str(tmp_path), "run", record_config=config_for("x"))
    rig = make_rig(config_for(outdir))
    rig.ready()
    shown = _collision(rig.post(START))
    assert shown["notice"] is None
    again = _collision(rig.post(START, {"decision": "archive", "outdir": outdir,
                                        "key": "0" * 16}))
    assert again["notice"] == rc.COLLISION_CHANGED
    assert rig.starts == []


def test_a_held_lock_outcome_ends_before_the_lock_record(make_rig):
    """S-M5: the lock's record (user, host name, PIDs) is cut from a job's
    outcome, and an archive note after it is kept."""
    rig = make_rig()
    rig.ready()
    rig.start_result = (False, (
        "Another pipeline is already running in this directory. Lock file: "
        f"/r/.nanometa.lock\nLock info: {{\"user\": \"{SENTINEL}\"}}"
        "\nPrevious results archived to /r/_archive_z"))
    job = rig.job(rig.post(START).json()["job"]["id"])
    assert job["outcome_text"] == (
        "Another pipeline is already running in this directory. Lock file: "
        "/r/.nanometa.lock\nPrevious results archived to /r/_archive_z")
    assert SENTINEL not in json.dumps(rig.client.get(
        f"/api/v1/jobs/{job['id']}").json())
