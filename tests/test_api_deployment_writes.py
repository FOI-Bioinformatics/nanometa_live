"""The Deployment page's write routes and jobs (plan 4f, Task 7; design
decisions 1 to 10 and 14; planning ruling P1).

- ``POST /deployment/export`` checks the body, the folder, the file name and
  an existing file, then starts a cancellable job of kind
  ``bundle_export``. Its first phase, without the lock, checks the free
  space and the container prerequisites, then runs the readiness check for
  the selected engine: a shortfall, critical problems, or warnings the
  request did not confirm by name, end it with nothing written; otherwise
  it exports under the installation's preparation lock as ``v2``. A server
  that stops cancels it.
- ``POST /deployment/verify`` starts a cancellable ``bundle_verify`` job
  (no lock).
- ``POST /deployment/import`` checks the bundle, the database folder, the
  free space and the activity, then starts a ``bundle_import`` job,
  cancellable until its first write; under the lock it checks the activity
  again, imports and adopts the bundle in this process.
- ``GET /deployment/jobs/{id}`` (this machine only) holds a job's details:
  the paths, warnings, blockers, items to act on, the warnings to confirm,
  the adoption's notes.

Every write route takes the write guard, answers within 200 ms and never
422 or 500; no job outcome names a path. The bundle engine is replaced by a
stand-in, except where a real child process is ended.
"""

from __future__ import annotations

import os
import statistics
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml
from fastapi.testclient import TestClient

from nanometa_live.core.workflow import bundle_manager as bm
from nanometa_live.core.workflow.bundle_children import run_child
from nanometa_live.core.workflow.bundle_manager import (
    COPY_NOT_CANCELLABLE, IMPORT_CHECKING, IMPORT_EXTRACTING, BundleCancelled,
    BundleExists, ExportResult)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, current_holder, preparation_lock)
from nanometa_live.viewmodels import deployment_texts as texts
from nanometa_live.api.write_guard import DEPLOYMENT_READ_LOOPBACK_SENTENCE
from tests.test_api_preparation_writes import (
    API, LOCAL, PEER, PORT, _write_routes as _prep_write_routes,
    rig_factory)  # noqa: F401 -- the fixture is used through ``rig``

pytestmark = pytest.mark.unit

WRITE_ROUTES = {
    ("POST", "/deployment/export"),
    ("POST", "/deployment/verify"),
    ("POST", "/deployment/import"),
}
READINESS = "nanometa_live.api.deployment_jobs.readiness_rows"
ADOPT_OFFLINE = "nanometa_live.app.app._init_offline_mode"
AFTER = "nanometa_live.core.taxonomy.live_mappings.after_preparation"


def _row(name, message):
    return SimpleNamespace(name=name, message=message)


class FakeBundles:
    """Stands in for BundleManager. ``export_blocks`` makes an export run a
    real child process until it is cancelled; ``import_blocks`` holds an
    import at its checks until released or cancelled."""

    calls = []
    export_warnings = []
    export_blocks = False
    export_appears = False
    pid_file = None
    verify_result = None
    import_result = None
    import_gate = None
    import_entered = None
    holders = []

    @classmethod
    def reset(cls):
        cls.calls, cls.export_warnings, cls.export_blocks = [], [], False
        cls.export_appears, cls.pid_file = False, None
        cls.verify_result = {"success": True, "warnings": [], "blockers": [],
                             "manifest": {}}
        cls.import_result = None
        cls.import_gate = None
        cls.import_entered = threading.Event()
        cls.holders = []

    def export_bundle(self, output_path, config, nanometa_home=None,
                      pre_warm_conda_envs=False, pipeline_path=None,
                      containerization=None, target_platform=None,
                      progress_cb=None, cancelled=lambda: False,
                      replace=False):
        out = Path(output_path)
        FakeBundles.calls.append(("export", out.name, containerization,
                                  pre_warm_conda_envs, target_platform))
        FakeBundles.holders.append(current_holder(
            Path(config["data_dir"])))
        if out.exists() and not replace:
            raise BundleExists(out)
        progress_cb("Staging data directories...")
        # As the engine does: a partial archive beside the destination,
        # removed on any failure or cancel.
        partial = out.parent / f".{out.name}.0000.partial"
        partial.write_bytes(b"P")
        try:
            if FakeBundles.export_blocks:
                pid_file = FakeBundles.pid_file or out.parent.parent / "child.pid"
                run_child(["sh", "-c", f'echo $$ > "{pid_file}"; exec sleep 60'],
                          timeout=120, capture_output=True,
                          cancelled=cancelled)
            if cancelled():
                raise BundleCancelled()
            if FakeBundles.export_appears:
                raise BundleExists(out)        # at the rename
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        partial.unlink()
        out.write_bytes(b"B" * (3 * 1024 * 1024))
        return ExportResult(path=out, warnings=list(FakeBundles.export_warnings),
                            manifest={})

    @staticmethod
    def _resolve_pipeline_checkout(config, override=None):
        """A local checkout is found: the real ``container_prerequisite``
        then goes on to the Docker probe."""
        return Path("/checkout/nanometanf")

    def verify_bundle(self, bundle_path, kraken_db_path=None,
                      cancelled=lambda: False):
        FakeBundles.calls.append(("verify", Path(bundle_path).name,
                                  kraken_db_path))
        if cancelled():
            raise BundleCancelled()
        return dict(FakeBundles.verify_result)

    def import_bundle(self, bundle_path, kraken_db_path, nanometa_home=None,
                      force=False, progress_cb=None, cancelled=lambda: False,
                      holder="cli"):
        FakeBundles.calls.append(("import", Path(bundle_path).name,
                                  kraken_db_path, force, holder))
        FakeBundles.holders.append(current_holder(Path(nanometa_home)))
        progress_cb(IMPORT_EXTRACTING)
        progress_cb(IMPORT_CHECKING)
        FakeBundles.import_entered.set()
        if FakeBundles.import_gate is not None:
            deadline = time.monotonic() + 15
            while not FakeBundles.import_gate.is_set() \
                    and time.monotonic() < deadline:
                if cancelled():
                    raise BundleCancelled()
                time.sleep(0.01)
        if cancelled():
            raise BundleCancelled()
        progress_cb(COPY_NOT_CANCELLABLE)
        return dict(FakeBundles.import_result or {
            "success": True, "warnings": [], "manifest": {}})


@pytest.fixture
def rig(rig_factory):  # noqa: F811
    return rig_factory()


@pytest.fixture
def fake():
    FakeBundles.reset()
    with patch.object(bm, "BundleManager", FakeBundles), \
            patch(READINESS, return_value=([], [])) as readiness, \
            patch.object(texts, "container_prerequisite", return_value=None), \
            patch(ADOPT_OFFLINE) as offline, patch(AFTER) as after:
        FakeBundles.readiness = readiness
        FakeBundles.offline = offline
        FakeBundles.after = after
        yield FakeBundles


def _folder(rig, name="exports") -> Path:
    folder = rig.root / name
    folder.mkdir(exist_ok=True)
    return folder


def _export_body(rig, **extra):
    body = {"folder": str(_folder(rig)), "filename": "field.tar.gz",
            "engine": "conda", "pre_warm": False,
            "target_platform": None, "replace": False,
            "accept_warnings": None}
    body.update(extra)
    return body


def _bundle(rig, name="field.tar.gz") -> Path:
    path = rig.root / "incoming" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"\x1f\x8b" + b"x" * 1000)
    return path


def _import_body(rig, **extra):
    body = {"bundle": str(_bundle(rig)), "kraken_db": str(rig.db),
            "force": False}
    body.update(extra)
    return body


def _wait(rig, job_id, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = rig.get(f"/jobs/{job_id}").json()
        if view["state"] not in ("queued", "running"):
            return view
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not end")


def _until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _started(response, kind):
    assert response.status_code == 202, response.text
    body = response.json()
    assert set(body) == {"job"}
    job = body["job"]
    assert job["kind"] == kind and job["cancellable"] is True
    return job


def _refused(response, code):
    assert response.status_code == 409, response.text
    body = response.json()
    assert set(body) == {"code", "title", "detail"}
    assert body["code"] == code, body
    assert body["title"] and body["detail"].endswith("."), body
    return body


def _detail(rig, job_id, client=None):
    response = rig.get(f"/deployment/jobs/{job_id}", client=client)
    assert response.status_code == 200, response.text
    return response.json()


def _routes(app):
    from fastapi.routing import APIRoute
    found = {}
    for route in app.routes:
        inner = getattr(route, "original_router", None)
        for r in (inner.routes if inner is not None else [route]):
            if isinstance(r, APIRoute) and r.path.startswith(
                    API + "/deployment"):
                for method in r.methods - {"GET", "HEAD"}:
                    found[(method, r.path[len(API):])] = r
    return found


def _bodies(rig):
    return {("POST", "/deployment/export"): _export_body(rig),
            ("POST", "/deployment/verify"): {"bundle": str(_bundle(rig)),
                                             "kraken_db": None},
            ("POST", "/deployment/import"): _import_body(rig)}


# --------------------------------------------------------------------------- #
# The guard
# --------------------------------------------------------------------------- #

def test_every_write_route_takes_the_guard(rig, fake):
    from nanometa_live.api.write_guard import require_write
    routes = _routes(rig.app)
    assert set(routes) == WRITE_ROUTES
    for key, route in routes.items():
        assert any(d.call is require_write
                   for d in route.dependant.dependencies), key
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)   # no cookie
    bodies = _bodies(rig)
    for method, route in WRITE_ROUTES:
        r = rig.write(method, route, bodies[(method, route)], client=bare)
        assert r.status_code == 403, (method, route, r.text)
        assert set(r.json()) == {"detail", "code", "reload"}
    assert rig.jobs() == [] and fake.calls == []
    assert list(_folder(rig).iterdir()) == []


def test_a_lan_peer_changes_nothing(rig, fake):
    """Another computer, even holding this page's cookie, starts nothing and
    reads no detail."""
    from nanometa_live.api.write_guard import cookie_name
    rig.lan.cookies.set(cookie_name(PORT), rig.client.cookies[cookie_name(PORT)])
    bodies = _bodies(rig)
    for method, route in WRITE_ROUTES:
        r = rig.write(method, route, bodies[(method, route)], client=rig.lan)
        assert r.status_code == 403, (method, route, r.text)
    assert rig.jobs() == [] and fake.calls == []
    job = _started(rig.write("POST", "/deployment/verify",
                             {"bundle": str(_bundle(rig))}), "bundle_verify")
    _wait(rig, job["id"])
    r = rig.lan.post(f"{API}/jobs/{job['id']}/cancel",
                     headers={"Origin": LOCAL})
    assert r.status_code == 403
    assert rig.get(f"/deployment/jobs/{job['id']}",
                   client=rig.lan).status_code == 403


def test_a_malformed_body_is_a_refusal_never_422(rig, fake):
    raws = (b"not json", b"[1, 2]", b'"text"', b"", b"null", b"{",
            "\xff".encode("latin-1"))
    for method, route in WRITE_ROUTES:
        for raw in raws:
            r = rig.write(method, route, raw=raw)
            assert r.status_code == 409, (method, route, raw, r.text)
            assert r.json()["code"] == "invalid"
    folder = str(_folder(rig))
    odd = [
        ("/deployment/export", {}),
        ("/deployment/export", _export_body(rig, folder=5)),
        ("/deployment/export", _export_body(rig, filename=None)),
        ("/deployment/export", _export_body(rig, engine="podman")),
        ("/deployment/export", _export_body(rig, pre_warm="yes")),
        ("/deployment/export", _export_body(rig, replace=1)),
        ("/deployment/export", _export_body(rig, target_platform="linux/s390x")),
        ("/deployment/export", _export_body(rig, accept_warnings="Disk")),
        ("/deployment/export", _export_body(rig, accept_warnings=[3])),
        ("/deployment/export", _export_body(rig, folder="relative/x")),
        ("/deployment/export", _export_body(rig, folder=folder + "/absent")),
        ("/deployment/export", _export_body(rig, filename="b.zip")),
        ("/deployment/export", _export_body(rig, filename="a/b.tar.gz")),
        ("/deployment/export", _export_body(rig, filename=".b.tar.gz")),
        ("/deployment/export", _export_body(rig, filename=".tar.gz")),
        ("/deployment/verify", {}),
        ("/deployment/verify", {"bundle": 5}),
        ("/deployment/verify", {"bundle": "relative.tar.gz"}),
        ("/deployment/verify", {"bundle": str(rig.root / "absent.tar.gz")}),
        ("/deployment/verify", {"bundle": str(_bundle(rig)), "kraken_db": 5}),
        ("/deployment/import", {}),
        ("/deployment/import", _import_body(rig, force="no")),
        ("/deployment/import", _import_body(rig, bundle=str(rig.root))),
        ("/deployment/import", _import_body(rig, bundle=str(_bundle(rig, "b.zip")))),
        ("/deployment/import", _import_body(rig, kraken_db=None)),
        ("/deployment/import", _import_body(rig, kraken_db="relative/db")),
        ("/deployment/import", _import_body(rig, kraken_db=str(_bundle(rig)))),
    ]
    for route, body in odd:
        r = rig.write("POST", route, body)
        assert r.status_code == 409, (route, body, r.text)
        assert r.json()["code"] == "invalid", (body, r.json())
    assert rig.jobs() == [] and fake.calls == []


def test_write_routes_answer_within_200_ms(rig, fake, capsys):
    """Medians of five; each job is waited for after its answer is timed."""
    calls = {
        "POST /deployment/export": lambda: rig.write(
            "POST", "/deployment/export", _export_body(rig, replace=True)),
        "POST /deployment/verify": lambda: rig.write(
            "POST", "/deployment/verify", {"bundle": str(_bundle(rig))}),
        "POST /deployment/import": lambda: rig.write(
            "POST", "/deployment/import", _import_body(rig)),
    }
    medians = {}
    for name, call in calls.items():
        samples = []
        for attempt in range(6):            # the first is a warm-up
            start = time.perf_counter()
            response = call()
            elapsed = (time.perf_counter() - start) * 1000
            assert response.status_code == 202, (name, response.text)
            _wait(rig, response.json()["job"]["id"])
            if attempt:
                samples.append(elapsed)
        medians[name] = statistics.median(samples)
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: " + ", ".join(
            f"{k} {v:.1f} ms" for k, v in medians.items()))
    assert all(v < 200 for v in medians.values()), medians


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #

def test_an_export_with_warnings_waits_for_confirmation_and_writes_nothing(
        rig, fake):
    fake.readiness.return_value = ([], [
        _row("Conda Cache", "No pre-warmed environments."),
        _row("Disk Space", "Less than 20 GB free.")])
    job = _started(rig.write("POST", "/deployment/export",
                             _export_body(rig, engine="docker")), "bundle_export")
    ended = _wait(rig, job["id"])
    assert ended["state"] == "done"
    assert ended["outcome_text"] == \
        "Export not started: 2 readiness warnings to confirm."
    assert list(_folder(rig).iterdir()) == []
    assert [c for c in fake.calls if c[0] == "export"] == []
    # The check ran for the selected engine, without the lock.
    config = fake.readiness.call_args.args[0]
    assert config["pipeline_profile"] == "docker"
    detail = _detail(rig, job["id"])
    assert detail["kind"] == "bundle_export" and detail["state"] == "done"
    assert detail["needs_confirmation"] == [
        {"name": "Conda Cache", "message": "No pre-warmed environments."},
        {"name": "Disk Space", "message": "Less than 20 GB free."}]
    assert detail["path"] is None and detail["blockers"] == []
    # A critical problem stops it whatever was confirmed.
    fake.readiness.return_value = ([_row("Kraken2 Database", "Not found.")],
                                   [_row("Disk Space", "Less than 20 GB free.")])
    job = _started(rig.write("POST", "/deployment/export", _export_body(
        rig, accept_warnings=["Disk Space"])), "bundle_export")
    ended = _wait(rig, job["id"])
    assert ended["outcome_text"] == "Export not started: 1 critical problem."
    assert _detail(rig, job["id"])["blockers"] == ["Kraken2 Database: Not found."]
    assert list(_folder(rig).iterdir()) == []


def test_a_confirmed_export_writes_the_bundle_and_states_its_warnings(rig, fake):
    fake.readiness.return_value = ([], [_row("Disk Space", "Low.")])
    fake.export_warnings = ["[conda pre-warm] Pre-warm did not run."]
    job = _started(rig.write("POST", "/deployment/export", _export_body(
        rig, accept_warnings=["Disk Space"])), "bundle_export")
    ended = _wait(rig, job["id"])
    assert ended["state"] == "done", ended
    assert ended["outcome_text"] == \
        "Bundle written with 1 warning; it may be incomplete."
    out = _folder(rig) / "field.tar.gz"
    assert out.is_file()
    assert fake.holders == [("v2", "Export bundle")]
    detail = _detail(rig, job["id"])
    assert detail["path"] == str(out)
    assert detail["size_text"] and detail["warnings"] == fake.export_warnings
    assert detail["needs_confirmation"] == []
    # Without warnings the outcome names the size and the engine.
    fake.readiness.return_value = ([], [])
    fake.export_warnings = []
    job = _started(rig.write("POST", "/deployment/export", _export_body(
        rig, filename="clean.tar.gz")), "bundle_export")
    assert _wait(rig, job["id"])["outcome_text"] == \
        "Bundle written (3.0 MB, engine conda)."
    assert current_holder(rig.data) is None


def test_a_new_warning_after_the_confirmation_exports_nothing(rig, fake):
    fake.readiness.return_value = ([], [_row("Disk Space", "Low."),
                                        _row("Pipeline Version", "Old.")])
    job = _started(rig.write("POST", "/deployment/export", _export_body(
        rig, accept_warnings=["Disk Space"])), "bundle_export")
    ended = _wait(rig, job["id"])
    assert ended["outcome_text"] == \
        "Export not started: 2 readiness warnings to confirm."
    assert [n["name"] for n in _detail(rig, job["id"])["needs_confirmation"]] \
        == ["Disk Space", "Pipeline Version"]
    assert list(_folder(rig).iterdir()) == []


def test_an_existing_file_is_refused_and_replace_is_taken(rig, fake):
    out = _folder(rig) / "field.tar.gz"
    out.write_bytes(b"an older bundle")
    body = _refused(rig.write("POST", "/deployment/export", _export_body(rig)),
                    "exists")
    assert body["detail"] == texts.FILE_EXISTS.format(name="field.tar.gz")
    assert str(_folder(rig)) not in body["detail"]
    assert rig.jobs() == [] and out.read_bytes() == b"an older bundle"
    job = _started(rig.write("POST", "/deployment/export",
                             _export_body(rig, replace=True)), "bundle_export")
    assert _wait(rig, job["id"])["state"] == "done"
    assert out.stat().st_size == 3 * 1024 * 1024


REAL_PREREQUISITE = texts.container_prerequisite


def test_free_space_and_prerequisites_end_the_job_before_its_readiness_check(
        rig, fake):
    """The export's free space and the engine's prerequisites are checked in
    the job's first phase, not in the request (plan 4f final review, I2): a
    shortfall ends the job ``done`` with a path-free outcome, its sentence in
    the details, before the readiness check and with nothing written. The
    import's space check stays in its route."""
    big = SimpleNamespace(bytes=50 * 1024 ** 3, text="")
    with patch("nanometa_live.api.deployment_jobs._free_bytes",
               return_value=10), \
            patch("nanometa_live.viewmodels.deployment.estimate",
                  return_value=big):
        job = _started(rig.write("POST", "/deployment/export",
                                 _export_body(rig)), "bundle_export")
        ended = _wait(rig, job["id"])
        _refused(rig.write("POST", "/deployment/import", _import_body(rig)),
                 "space")
    assert ended["state"] == "done"
    assert ended["outcome_text"] == texts.EXPORT_NO_SPACE
    detail = _detail(rig, job["id"])
    assert detail["refusal"] == texts.NO_SPACE_IN_FOLDER.format(
        need="50.0 GB", free="10 B")
    assert detail["path"] is None and detail["blockers"] == []
    with patch.object(texts, "container_prerequisite",
                      return_value=texts.DOCKER_DAEMON_DOWN):
        job = _started(rig.write("POST", "/deployment/export",
                                 _export_body(rig, engine="docker")),
                       "bundle_export")
        ended = _wait(rig, job["id"])
    assert ended["state"] == "done"
    assert ended["outcome_text"] == texts.EXPORT_PREREQUISITE_MISSING
    assert _detail(rig, job["id"])["refusal"] == texts.DOCKER_DAEMON_DOWN
    assert not fake.readiness.called
    assert [c for c in fake.calls if c[0] == "export"] == []
    assert list(_folder(rig).iterdir()) == []
    assert current_holder(rig.data) is None


def test_the_export_route_answers_at_once_while_docker_is_slow(rig, fake):
    """A Docker daemon that takes seconds to answer ``docker info`` delays
    the job, never the request: the route answers within 200 ms and the
    job states the daemon (plan 4f final review, I2)."""
    probes = []

    def slow_probe():
        probes.append(time.monotonic())
        time.sleep(1.5)
        return False

    with patch.object(texts, "container_prerequisite", REAL_PREREQUISITE), \
            patch.object(bm, "_docker_daemon_ok", slow_probe):
        start = time.perf_counter()
        response = rig.write("POST", "/deployment/export",
                             _export_body(rig, engine="docker"))
        elapsed = time.perf_counter() - start
        job = _started(response, "bundle_export")
        assert elapsed < 0.2, elapsed
        ended = _wait(rig, job["id"])
    assert probes, "the docker probe ran in the job"
    assert ended["state"] == "done"
    assert ended["outcome_text"] == texts.EXPORT_PREREQUISITE_MISSING
    assert _detail(rig, job["id"])["refusal"] == texts.DOCKER_DAEMON_DOWN
    assert not fake.readiness.called
    assert list(_folder(rig).iterdir()) == []


def test_the_readiness_check_runs_without_the_lock(rig, fake):
    """The readiness check of the job's first phase holds no lock (a check
    can take tens of seconds); the export holds it (plan 4f final review,
    M5)."""
    seen = []

    def rows(config, engine):
        seen.append(current_holder(rig.data))
        return [], []

    fake.readiness.side_effect = rows
    job = _started(rig.write("POST", "/deployment/export", _export_body(rig)),
                   "bundle_export")
    assert _wait(rig, job["id"])["state"] == "done"
    assert seen == [None]
    assert fake.holders == [("v2", "Export bundle")]


def test_a_file_that_appears_at_the_rename_replaces_nothing(rig, fake):
    """A file of the bundle's name made by another writer while the export
    ran: the archive is not renamed over it and the outcome says so (plan
    4f final review, M1)."""
    fake.export_appears = True
    job = _started(rig.write("POST", "/deployment/export", _export_body(rig)),
                   "bundle_export")
    ended = _wait(rig, job["id"])
    assert ended["state"] == "failed"
    assert ended["outcome_text"] == texts.EXPORT_FILE_APPEARED
    assert ended["outcome_text"].startswith("Export not written:")
    assert list(_folder(rig).iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="process groups are POSIX")
def test_a_server_shutdown_ends_a_running_export_and_leaves_nothing(rig, fake):
    """The server stops while an export waits on a child process: the
    shutdown cancels the job, the child is ended, the partial archive is
    removed and the lock is free (plan 4f final review, I1)."""
    fake.export_blocks = True
    fake.pid_file = rig.root / "child.pid"
    job = _started(rig.write("POST", "/deployment/export", _export_body(rig)),
                   "bundle_export")
    assert _until(lambda: fake.pid_file.is_file()
                  and fake.pid_file.read_text().strip() != "")
    pid = int(fake.pid_file.read_text())
    assert [p.name for p in _folder(rig).iterdir()] == [
        ".field.tar.gz.0000.partial"]
    start = time.monotonic()
    rig.app.state.jobs.shutdown()
    assert time.monotonic() - start < 5.0
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    view = rig.app.state.jobs.get(job["id"])
    assert view.state == "cancelled"
    assert view.outcome_text == texts.EXPORT_CANCELLED
    assert list(_folder(rig).iterdir()) == []
    assert current_holder(rig.data) is None


@pytest.mark.skipif(os.name == "nt", reason="process groups are POSIX")
def test_cancel_ends_the_export_cancelled_and_leaves_nothing(rig, fake):
    fake.export_blocks = True
    job = _started(rig.write("POST", "/deployment/export", _export_body(rig)),
                   "bundle_export")
    assert _until(lambda: rig.get(f"/jobs/{job['id']}").json()["progress_text"]
                  == "Staging data directories...")
    time.sleep(0.3)
    start = time.monotonic()
    r = rig.write("POST", f"/jobs/{job['id']}/cancel")
    assert r.status_code == 202, r.text
    ended = _wait(rig, job["id"])
    assert time.monotonic() - start < 3.0
    assert ended["state"] == "cancelled"
    assert ended["outcome_text"] == "Export cancelled; no bundle was written."
    assert list(_folder(rig).iterdir()) == []
    assert current_holder(rig.data) is None


# --------------------------------------------------------------------------- #
# Verify
# --------------------------------------------------------------------------- #

def test_verify_states_safe_importable_or_not(rig, fake):
    bundle = _bundle(rig)

    def verify(result):
        fake.verify_result = result
        job = _started(rig.write("POST", "/deployment/verify",
                                 {"bundle": str(bundle),
                                  "kraken_db": str(rig.db)}), "bundle_verify")
        return _wait(rig, job["id"]), _detail(rig, job["id"])

    ended, detail = verify({"success": True, "warnings": [], "blockers": []})
    assert ended["outcome_text"] == "Safe to import."
    assert detail["path"] == str(bundle) and detail["warnings"] == []
    ended, detail = verify({"success": True, "blockers": [],
                            "warnings": ["Nextflow is older on this machine."]})
    assert ended["outcome_text"] == "Importable, with 1 warning."
    assert detail["warnings"] == ["Nextflow is older on this machine."]
    ended, detail = verify({
        "success": False, "blockers": ["Checksum mismatch.", "Wrong platform."],
        "warnings": ["A warning.", "Checksum mismatch.", "Wrong platform."]})
    assert ended["outcome_text"] == "Would not import: 2 problems."
    assert detail["blockers"] == ["Checksum mismatch.", "Wrong platform."]
    assert detail["warnings"] == ["A warning."]
    assert fake.calls[-1] == ("verify", "field.tar.gz", str(rig.db))
    assert current_holder(rig.data) is None


def test_a_verify_runs_while_a_preparation_holds_the_lock(rig, fake):
    with preparation_lock(rig.data, "dash", "Run All"):
        job = _started(rig.write("POST", "/deployment/verify",
                                 {"bundle": str(_bundle(rig))}), "bundle_verify")
        assert _wait(rig, job["id"])["outcome_text"] == "Safe to import."


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #

def test_import_is_refused_during_a_run(rig, fake):
    rig.backend.status = {"running": True, "pipeline_status": "running"}
    rig.hub.tick()
    body = _refused(rig.write("POST", "/deployment/import", _import_body(rig)),
                    "running")
    assert body["detail"] == texts.IMPORT_DURING_RUN
    assert body["title"] == texts.IMPORT_REFUSED_TITLE
    rig.backend.status = {"starting": True, "pipeline_status": "starting"}
    rig.hub.tick()
    assert _refused(rig.write("POST", "/deployment/import", _import_body(rig)),
                    "running")["detail"] == texts.IMPORT_DURING_START
    assert rig.jobs() == [] and fake.calls == []


def test_an_analysis_started_after_the_route_check_stops_the_import(rig, fake):
    """The route's check passed; a run starts before the job takes the lock:
    the job reads the backend's status again under the lock and imports
    nothing."""
    gate = threading.Event()
    real_lock = preparation_lock

    def lock_after_a_start(data_dir, holder, what):
        gate.wait(5)
        rig.backend.status = {"running": True, "pipeline_status": "running"}
        return real_lock(data_dir, holder, what)

    with patch("nanometa_live.core.workflow.preparation_runs.preparation_lock",
               lock_after_a_start):
        job = _started(rig.write("POST", "/deployment/import",
                                 _import_body(rig)), "bundle_import")
        gate.set()
        ended = _wait(rig, job["id"])
    assert ended["state"] == "failed"
    assert ended["outcome_text"] == texts.IMPORT_DURING_RUN
    assert [c for c in fake.calls if c[0] == "import"] == []
    assert not fake.offline.called
    assert current_holder(rig.data) is None


def test_an_import_adopts_the_bundle_in_this_process(rig, fake, tmp_path):
    """After the job: the configuration service holds the imported
    configuration, offline mode is switched on, the watchlist service
    adopted the bundle's state file, the process followed the mappings and
    readiness was asked again."""
    from nanometa_live.core.watchlist.service import get_watchlist_service

    field_db = tmp_path / "field_db"
    field_db.mkdir()
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (field_db / name).write_bytes(b"f" * 64)
    home = rig.data
    session_state = rig.project / ".nanometa" / "watchlist_state.yaml"
    state = yaml.safe_load(session_state.read_text())
    assert state["enabled_lists"] == ["small"]
    state["enabled_lists"] = []
    bundled_state = home / ".nanometa" / "watchlist_state.yaml"
    bundled_state.parent.mkdir(parents=True, exist_ok=True)
    bundled_state.write_text(yaml.safe_dump(state))
    imported = dict(rig.config_service.effective_config({}),
                    kraken_db=str(field_db), offline_mode=True,
                    project_dir=str(home))
    fake.import_result = {
        "success": True, "warnings": ["A tool is older here."],
        "manifest": {"creation_date": "2026-12-01 10:15"},
        "imported_config": imported,
        "config_path": str(home / "config.yaml"),
        "watchlist_state_path": str(bundled_state),
        "plugins_empty": True}
    job = _started(rig.write("POST", "/deployment/import", _import_body(
        rig, kraken_db=str(field_db), force=True)), "bundle_import")
    ended = _wait(rig, job["id"])
    assert ended["state"] == "done", ended
    assert ended["outcome_text"] == "Imported with 1 item to act on."
    assert ended["cancellable"] is False
    assert fake.calls[-1] == ("import", "field.tar.gz", str(field_db), True, "v2")
    assert fake.holders == [("v2", "Import bundle")]
    assert current_holder(rig.data) is None
    held = rig.config_service.effective_config({})
    assert held["kraken_db"] == str(field_db)
    assert held["project_dir"] == str(rig.project)      # the session's project
    fake.offline.assert_called_with(True)
    assert yaml.safe_load(session_state.read_text())["enabled_lists"] == []
    assert get_watchlist_service().state().enabled_lists == []
    assert fake.after.call_args.args[0]["kraken_db"] == str(field_db)
    assert rig.readiness.rechecks
    detail = _detail(rig, job["id"])
    assert detail["action_items"] == [texts.import_action_items(
        {"plugins_empty": True}, texts.REGENERATE_IN_V2)[0]]
    assert detail["warnings"] == ["A tool is older here.", texts.IMPORT_FORCED]
    assert detail["restart_note"] == bm.IMPORT_RESTART_NOTE.format(
        path=str(home / "config.yaml"))
    assert detail["path"] == str(_bundle(rig))
    assert detail["notes"][0]["level"] == "info"
    assert detail["notes"][0]["sentence"].startswith(
        "The watchlist of the bundle is used.")


def test_a_database_mismatch_links_the_index_and_mapping_stages(rig, fake):
    """Decision 9: a database-hash mismatch is an action item whose link
    opens the Preparation page's index and mapping stages; the detail
    names the stages and their labels, decided here."""
    from nanometa_live.core.workflow.preparation_records import (
        STAGE_LABELS, PrepStage)
    fake.import_result = {"success": True, "warnings": [], "manifest": {},
                          "db_hash_mismatch": True}
    job = _started(rig.write("POST", "/deployment/import", _import_body(rig)),
                   "bundle_import")
    assert _wait(rig, job["id"])["state"] == "done"
    detail = _detail(rig, job["id"])
    assert detail["action_items"] == texts.import_action_items(
        {"db_hash_mismatch": True}, texts.REGENERATE_IN_V2)
    assert detail["stage_links"] == [
        {"stage": "build_index",
         "label": STAGE_LABELS[PrepStage.BUILD_INDEX]},
        {"stage": "generate_mappings",
         "label": STAGE_LABELS[PrepStage.GENERATE_MAPPINGS]}]
    # Without a mismatch, no stage is linked.
    fake.import_result = {"success": True, "warnings": [], "manifest": {}}
    job = _started(rig.write("POST", "/deployment/import", _import_body(rig)),
                   "bundle_import")
    _wait(rig, job["id"])
    assert _detail(rig, job["id"])["stage_links"] == []


def test_a_failed_import_adopts_nothing(rig, fake):
    fake.import_result = {"success": False, "warnings": ["Checksum mismatch."],
                          "manifest": {}}
    job = _started(rig.write("POST", "/deployment/import", _import_body(rig)),
                   "bundle_import")
    ended = _wait(rig, job["id"])
    # An import that did not happen is a failed job, so a notice coloured
    # by the job's state does not read it as completed.
    assert ended["state"] == "failed"
    assert ended["outcome_text"] == texts.import_outcome(False, 0)
    assert ended["outcome_text"] == "Not imported."
    assert not fake.offline.called and not fake.after.called
    assert _detail(rig, job["id"])["warnings"] == ["Checksum mismatch."]


def test_an_import_is_cancellable_until_its_first_write(rig, fake):
    fake.import_gate = threading.Event()
    job = _started(rig.write("POST", "/deployment/import", _import_body(rig)),
                   "bundle_import")
    assert fake.import_entered.wait(5)
    assert rig.write("POST", f"/jobs/{job['id']}/cancel").status_code == 202
    ended = _wait(rig, job["id"])
    assert ended["state"] == "cancelled"
    assert ended["outcome_text"] == texts.IMPORT_CANCELLED
    assert not fake.offline.called
    # From the copy on a cancel is refused with the step's sentence.
    fake.reset()
    fake.import_gate = threading.Event()
    hold = threading.Event()
    real = FakeBundles.import_bundle

    def slow_copy(self, *args, **kwargs):
        progress = kwargs["progress_cb"]

        def held(text):
            progress(text)
            if text == COPY_NOT_CANCELLABLE:
                hold.wait(10)
        kwargs["progress_cb"] = held
        fake.import_gate.set()
        return real(self, *args, **kwargs)

    with patch.object(FakeBundles, "import_bundle", slow_copy):
        job = _started(rig.write("POST", "/deployment/import",
                                 _import_body(rig)), "bundle_import")
        assert _until(lambda: rig.get(f"/jobs/{job['id']}").json()[
            "progress_text"] == COPY_NOT_CANCELLABLE)
        r = rig.write("POST", f"/jobs/{job['id']}/cancel")
        assert r.status_code == 409, r.text
        assert r.json() == {"code": "not_cancellable",
                            "detail": COPY_NOT_CANCELLABLE}
        hold.set()
        ended = _wait(rig, job["id"])
    assert ended["state"] == "done" and ended["outcome_text"] == "Imported."


# --------------------------------------------------------------------------- #
# Outcomes, details, one job at a time
# --------------------------------------------------------------------------- #

def test_a_job_outcome_names_no_path(rig, fake):
    fake.readiness.return_value = ([], [_row("Disk Space", f"Low at {rig.root}.")])
    fake.export_warnings = [f"No mappings in {rig.root}."]
    fake.verify_result = {"success": False, "blockers": [f"Bad {rig.root}."],
                          "warnings": [f"Bad {rig.root}."]}
    fake.import_result = {"success": True, "warnings": [f"At {rig.root}."],
                          "manifest": {}, "kraken_db_unset": True}
    jobs = []
    for route, body in (
            ("/deployment/export", _export_body(rig)),
            ("/deployment/export", _export_body(rig,
                                                accept_warnings=["Disk Space"])),
            ("/deployment/verify", {"bundle": str(_bundle(rig))}),
            ("/deployment/import", _import_body(rig))):
        job = rig.write("POST", route, body).json()["job"]
        jobs.append(_wait(rig, job["id"]))
    for view in jobs:
        for text in (view["outcome_text"], view["progress_text"]):
            assert text is None or "/" not in text, view
    assert [v["outcome_text"] for v in jobs] == [
        "Export not started: 1 readiness warning to confirm.",
        "Bundle written with 1 warning; it may be incomplete.",
        "Would not import: 1 problem.",
        "Imported with 1 item to act on."]


def test_the_detail_is_loopback_only(rig, fake):
    job = _started(rig.write("POST", "/deployment/verify",
                             {"bundle": str(_bundle(rig))}), "bundle_verify")
    _wait(rig, job["id"])
    assert rig.get(f"/deployment/jobs/{job['id']}").status_code == 200
    r = rig.get(f"/deployment/jobs/{job['id']}", client=rig.lan)
    assert r.status_code == 403 and str(rig.root) not in r.text
    # The refusal names bundles, not the configuration.
    assert r.json()["detail"] == DEPLOYMENT_READ_LOOPBACK_SENTENCE
    r = rig.get("/deployment/jobs/not-a-job")
    assert r.status_code == 404
    assert r.json()["detail"] == texts.UNKNOWN_DEPLOYMENT_JOB
    # A job of another kind is not a deployment task.
    other = rig.app.state.jobs.submit("export", lambda report: "done")
    assert rig.get(f"/deployment/jobs/{other.id}").status_code == 404


def test_a_second_deployment_job_is_refused_busy(rig, fake):
    fake.import_gate = threading.Event()
    job = _started(rig.write("POST", "/deployment/import", _import_body(rig)),
                   "bundle_import")
    assert fake.import_entered.wait(5)
    for route, body in (("/deployment/export", _export_body(rig)),
                        ("/deployment/verify", {"bundle": str(_bundle(rig))}),
                        ("/deployment/import", _import_body(rig))):
        body = _refused(rig.write("POST", route, body), "busy")
        assert body["detail"] == busy_sentence("v2", "Import bundle")
    fake.import_gate.set()
    _wait(rig, job["id"])
    _started(rig.write("POST", "/deployment/verify",
                       {"bundle": str(_bundle(rig))}), "bundle_verify")


def test_a_preparation_holding_the_lock_refuses_an_export(rig, fake):
    with preparation_lock(rig.data, "dash", "Run All"):
        for route, body in (("/deployment/export", _export_body(rig)),
                            ("/deployment/import", _import_body(rig))):
            detail = _refused(rig.write("POST", route, body), "busy")["detail"]
            assert detail == busy_sentence("dash", "Run All")
    assert rig.jobs() == [] and fake.calls == []
    # A holder that takes the lock after the route's check: the job ends
    # failed with the busy sentence, and nothing is exported.
    gate = threading.Event()

    def checked(config, engine):
        gate.wait(5)
        return [], []

    fake.readiness.side_effect = checked
    job = _started(rig.write("POST", "/deployment/export", _export_body(rig)),
                   "bundle_export")
    with preparation_lock(rig.data, "cli", "Run All"):
        gate.set()
        ended = _wait(rig, job["id"])
    assert ended["state"] == "failed"
    assert ended["outcome_text"] == busy_sentence("cli", "Run All")
    assert list(_folder(rig).iterdir()) == []


def test_the_prepare_routes_are_not_changed(rig):
    """The Deployment routes are their own; the Preparation route set is
    the one plan 4e registered."""
    from tests.test_api_preparation_writes import WRITE_ROUTES as PREP
    assert set(_prep_write_routes(rig.app)) == PREP
