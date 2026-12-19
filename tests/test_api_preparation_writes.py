"""The Preparation page's write routes and jobs (plan 4e, Task 8; design
decisions 3 to 7 and 13).

- ``POST /preparation/run`` runs one stage or all as a job of kind
  ``preparation``; ``POST /preparation/genomes/download`` fetches one genome
  (``genome_download``); ``POST /preparation/genomes/import`` and
  ``/genomes/import-mapped`` import genomes (``genome_import``). Each job
  takes the installation's preparation lock as ``v2``, is cancellable, ends
  by making the process follow what it wrote (``after_preparation``) and
  states an outcome naming no path.
- ``DELETE /preparation/genomes/{taxid}`` and ``DELETE /preparation/genomes
  ?count=N`` delete from the genome folder the view counts, under the lock,
  refused during an analysis and, for Delete all, when the count differs
  from the one the confirmation showed.
- ``PUT``/``DELETE /preparation/profile-override`` save and clear the
  operator's database profile and reach the live profile.
- ``POST /preparation/readiness-check`` submits the readiness service.
- ``GET /config/folders?mode=archive`` lists the archives an import takes.

Every write route takes the write guard, answers within 200 ms and never
422 or 500. The engine is replaced by a stand-in; nothing reaches the
network.
"""

from __future__ import annotations

import json
import os
import statistics
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.utils import genome_manager as gm
from nanometa_live.core.watchlist.service import (
    install_watchlist_service, reset_watchlist_service)
from nanometa_live.core.watchlist.watchlist_manager import (
    _get_watchlist_loader, reset_watchlist_manager)
from nanometa_live.core.workflow import preparation_records as records
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, make_record)
from nanometa_live.core.workflow.preparation_state import (
    PreparationBusy, busy_sentence, current_holder, preparation_lock,
    read_records)
from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.viewmodels import preparation_texts as texts
from tests.test_watchlist_service import _write_list

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
API = "/api/v1"
PREPARER = "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer"
AFTER = "nanometa_live.core.taxonomy.live_mappings.after_preparation"

SMALL = {
    "version": "2.0",
    "metadata": {"name": "Small list"},
    "pathogens": [
        {"name": "Francisella tularensis", "taxid_ncbi": 263,
         "threat_level": "critical", "alert_threshold": 5},
        {"name": "Yersinia pestis", "taxid_ncbi": 632,
         "threat_level": "critical", "alert_threshold": 5},
        {"name": "Brucella melitensis", "taxid_ncbi": 29459,
         "threat_level": "high", "alert_threshold": 5},
    ],
}

WRITE_ROUTES = {
    ("POST", "/preparation/run"),
    ("POST", "/preparation/genomes/download"),
    ("DELETE", "/preparation/genomes/{genome_taxid}"),
    ("DELETE", "/preparation/genomes"),
    ("POST", "/preparation/genomes/import"),
    ("POST", "/preparation/genomes/import-mapped"),
    ("PUT", "/preparation/profile-override"),
    ("DELETE", "/preparation/profile-override"),
    ("POST", "/preparation/readiness-check"),
}


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)

    def transition_in_progress(self):
        return False


class Readiness:
    """Stands in for the readiness service: records each submit."""

    def __init__(self):
        self.submits = []
        # Submits that say the genome set changed (a job's end, a delete).
        self.rechecks = []

    def submit(self, config, watchlist_entries=None, *, genome_changed=False,
               force=False):
        if genome_changed:
            self.rechecks.append(dict(config))
            return
        self.submits.append((dict(config), watchlist_entries, force))

    def latest(self):
        from nanometa_live.viewmodels.readiness import not_checked_snapshot
        return not_checked_snapshot()

    def submitted_age(self, fingerprint):
        return None


def _genome(data: Path, taxid: int, name: str, *, blast: bool = True) -> None:
    """One genome in the cache with its metadata (and a BLAST database set
    as makeblastdb writes it)."""
    genomes, blast_dir = data / "genomes", data / "blast"
    genomes.mkdir(parents=True, exist_ok=True)
    blast_dir.mkdir(parents=True, exist_ok=True)
    fasta = genomes / f"{taxid}.fasta"
    fasta.write_text(f">NZ_{taxid} {name}\nACGT\n")
    if blast:
        for ext in (".nhr", ".nin", ".nsq", ".ndb", ".njs", ".not", ".ntf",
                    ".nto"):
            (blast_dir / f"{taxid}.fasta{ext}").write_bytes(b"x")
    meta_file = data / "genome_metadata.json"
    metadata = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    metadata[str(taxid)] = gm.GenomeMetadata(
        taxid=taxid, species_name=name, accession=f"GCF_{taxid}.1",
        source="gtdb", kingdom="Bacteria", fasta_path=str(fasta),
        blast_db_path=str(blast_dir / f"{taxid}.fasta") if blast else None,
        file_size=fasta.stat().st_size).to_dict()
    meta_file.write_text(json.dumps(metadata))


class Rig:
    def __init__(self, root: Path, project: Path, data: Path, db: Path,
                 offline: bool = False):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub
        from nanometa_live.core.config.config_loader import default_config

        self.root, self.project, self.data, self.db = root, project, data, db
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text("<!doctype html><div id=root></div>")
        config = default_config()
        config.update({"project_dir": str(project), "data_dir": str(data),
                       "kraken_db": str(db), "genome_cache_dir": str(data),
                       "offline_mode": offline})
        self.backend = Backend()
        self.readiness = Readiness()
        self.config_service = ConfigService(config, backend=self.backend)
        self.hub = StateHub(self.backend, self.config_service)
        self.app = create_api(self.backend, self.config_service, self.hub,
                              frontend_dist=dist, readiness=self.readiness)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        self.lan = TestClient(self.app, base_url=LOCAL, client=LAN_PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie

    def get(self, route, client=None, **params):
        return (client or self.client).get(API + route, params=params or None)

    def write(self, method, route, body=None, *, raw=None, client=None,
              params=None):
        kwargs = {"headers": {"Origin": LOCAL}, "params": params}
        if raw is not None:
            kwargs["content"] = raw
        elif body is not None:
            kwargs["json"] = body
        return (client or self.client).request(method, API + route, **kwargs)

    @property
    def project_state(self) -> Path:
        return self.project / ".nanometa"

    def records(self):
        return read_records(self.project_state)

    def jobs(self):
        return self.get("/jobs").json()["jobs"]


@pytest.fixture
def rig_factory(tmp_path, monkeypatch):
    project, data = tmp_path / "project", tmp_path / "data"
    db = tmp_path / "databases" / "small_db"
    for path in (project, data, db):
        path.mkdir(parents=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"k" * 128)
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    monkeypatch.setattr(gm, "_genome_manager", None)
    # No makeblastdb: a manager constructed for the cache builds nothing.
    real_which = gm.shutil.which
    monkeypatch.setattr(gm.shutil, "which", lambda name, *a, **k: (
        None if name in ("makeblastdb", "datasets") else real_which(name)))
    # No NCBI lookup for an imported genome's name.
    monkeypatch.setattr(gm.GenomeDownloadManager, "_resolve_species_name",
                        lambda self, taxid: (f"Organism {taxid}", "Bacteria"))
    _genome(data, 263, "Francisella tularensis")
    _genome(data, 562, "Escherichia coli")          # on no watchlist
    _write_list(project / "watchlists", "small", SMALL)
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    install_watchlist_service({
        "project_dir": str(project), "data_dir": str(data),
        "watchlist": {"enabled": True, "builtin": ["small"]}})
    made = []

    def make(offline: bool = False) -> Rig:
        made.append(Rig(tmp_path, project, data, db, offline=offline))
        return made[-1]
    yield make
    for rig in made:
        rig.app.state.jobs.shutdown()
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


@pytest.fixture
def rig(rig_factory):
    return rig_factory()


class FakePreparer:
    """Stands in for MobileLabPreparer: notes who holds the lock while each
    stage runs; ``blocking`` waits there until it is cancelled."""

    calls, holders = [], []
    blocking = None
    entered = threading.Event()

    def __init__(self, config, nanometa_home=None, progress_callback=None,
                 watchlist_entries=None):
        self.config = config
        self.progress = progress_callback or (lambda p: None)

    @classmethod
    def reset(cls):
        cls.calls, cls.holders, cls.blocking = [], [], None
        cls.entered = threading.Event()

    def run_stage(self, stage, *, skip_existing=False, cancelled=lambda: False):
        stage = PrepStage(stage)
        data = Path(self.config["data_dir"])
        FakePreparer.calls.append((stage.value, skip_existing))
        FakePreparer.holders.append(current_holder(data))
        if stage == FakePreparer.blocking:
            FakePreparer.entered.set()
            deadline = time.monotonic() + 15
            while not cancelled() and time.monotonic() < deadline:
                time.sleep(0.01)
            return records.genomes_cancelled(2, 1, [], 3)
        return make_record(stage, "done", f"{STAGE_LABELS[stage]}: done.")

    def run_all(self, *, skip_existing=True, cancelled=lambda: False,
                on_record=lambda r: None):
        done = []
        for stage in PrepStage:
            if cancelled():
                break
            record = self.run_stage(stage, skip_existing=skip_existing,
                                    cancelled=cancelled)
            on_record(record)
            done.append(record)
            if record.level == "cancelled":
                break
        return done


@pytest.fixture
def fake():
    FakePreparer.reset()
    with patch(PREPARER, FakePreparer), patch(AFTER) as after:
        FakePreparer.after = after
        yield FakePreparer


def _wait(rig, job_id, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = rig.get(f"/jobs/{job_id}").json()
        if view["state"] not in ("queued", "running"):
            return view
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not end")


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


def _concrete(route):
    return route.replace("{genome_taxid}", "263")


def _write_routes(app):
    from fastapi.routing import APIRoute
    found = {}
    for route in app.routes:
        inner = getattr(route, "original_router", None)
        for r in (inner.routes if inner is not None else [route]):
            if isinstance(r, APIRoute) and r.path.startswith(
                    API + "/preparation"):
                for method in r.methods - {"GET", "HEAD"}:
                    found[(method, r.path[len(API):])] = r
    return found


def _bodies(rig, folder):
    return {
        ("POST", "/preparation/run"): {"stage": "all", "skip_existing": True},
        ("POST", "/preparation/genomes/download"): {"genome_taxid": 632},
        ("POST", "/preparation/genomes/import"): {"kind": "folder",
                                                  "path": str(folder)},
        ("POST", "/preparation/genomes/import-mapped"): {
            "files": [{"name": "x.fasta", "taxid": 5}]},
        ("PUT", "/preparation/profile-override"): {
            "taxids_are_ncbi": False, "nomenclature": "gtdb"},
    }


def _cache_state(rig):
    return sorted(p.name for p in (rig.data / "genomes").iterdir()), \
        (rig.data / "genome_metadata.json").read_text()


# --------------------------------------------------------------------------- #
# The guard
# --------------------------------------------------------------------------- #

def test_every_write_route_takes_the_guard(rig, tmp_path, fake):
    from nanometa_live.api.write_guard import require_write
    routes = _write_routes(rig.app)
    assert set(routes) == WRITE_ROUTES
    for key, route in routes.items():
        assert any(d.call is require_write
                   for d in route.dependant.dependencies), key
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)   # no cookie
    folder = tmp_path / "import"
    folder.mkdir()
    bodies = _bodies(rig, folder)
    before = _cache_state(rig)
    for method, route in WRITE_ROUTES:
        r = rig.write(method, _concrete(route), bodies.get((method, route)),
                      client=bare, params={"count": "2"})
        assert r.status_code == 403, (method, route, r.text)
        assert set(r.json()) == {"detail", "code", "reload"}
    assert _cache_state(rig) == before
    assert rig.records() == {} and rig.jobs() == []
    assert rig.readiness.submits == [] and fake.calls == []


def test_a_lan_peer_changes_nothing(rig, tmp_path, fake):
    """Another computer, even holding this page's cookie, changes nothing
    (C14; Review Focus 5)."""
    from nanometa_live.api.write_guard import cookie_name
    rig.lan.cookies.set(cookie_name(PORT), rig.client.cookies[cookie_name(PORT)])
    folder = tmp_path / "import"
    folder.mkdir()
    bodies = _bodies(rig, folder)
    before = _cache_state(rig)
    for method, route in WRITE_ROUTES:
        r = rig.write(method, _concrete(route), bodies.get((method, route)),
                      client=rig.lan, params={"count": "2"})
        assert r.status_code == 403, (method, route, r.text)
    job = _started(rig.write("POST", "/preparation/run", {
        "stage": "check_tools", "skip_existing": False}), "preparation")
    r = rig.lan.post(f"{API}/jobs/{job['id']}/cancel",
                     headers={"Origin": LOCAL})
    assert r.status_code == 403
    _wait(rig, job["id"])
    assert _cache_state(rig) == before
    assert rig.readiness.submits == []
    assert set(rig.records()) == {"check_tools"}
    assert rig.get("/config/folders", client=rig.lan,
                   mode="archive").status_code == 403


def test_a_malformed_body_is_a_refusal_never_422(rig, fake):
    before = _cache_state(rig)
    raws = (b"not json", b"[1, 2]", b'"text"', b"", b"null", b"{",
            "\xff".encode("latin-1"))
    reading = {r for r in WRITE_ROUTES if r[0] in ("POST", "PUT")
               and r[1] != "/preparation/readiness-check"}
    for method, route in reading:
        for raw in raws:
            r = rig.write(method, route, raw=raw)
            assert r.status_code == 409, (method, route, raw, r.text)
            assert r.json()["code"] == "invalid"
    odd = [
        ("POST", "/preparation/run", {"stage": "nope"}),
        ("POST", "/preparation/run", {"stage": 5}),
        ("POST", "/preparation/run", {"stage": "all", "skip_existing": "yes"}),
        ("POST", "/preparation/genomes/download", {"genome_taxid": "x"}),
        ("POST", "/preparation/genomes/download", {"genome_taxid": True}),
        ("POST", "/preparation/genomes/download", {"genome_taxid": -3}),
        ("POST", "/preparation/genomes/download", {}),
        ("POST", "/preparation/genomes/import", {"kind": "zip", "path": "/x"}),
        ("POST", "/preparation/genomes/import", {"kind": "folder", "path": 5}),
        ("POST", "/preparation/genomes/import", {"kind": "folder"}),
        ("POST", "/preparation/genomes/import-mapped", {"files": []}),
        ("POST", "/preparation/genomes/import-mapped", {"files": "a"}),
        ("POST", "/preparation/genomes/import-mapped",
         {"files": [{"name": "a.fa"}]}),
        ("POST", "/preparation/genomes/import-mapped",
         {"files": [{"name": "a.fa", "taxid": "abc"}]}),
        ("PUT", "/preparation/profile-override", {"taxids_are_ncbi": "x",
                                                  "nomenclature": "ncbi"}),
        ("PUT", "/preparation/profile-override", {"taxids_are_ncbi": True,
                                                  "nomenclature": "other"}),
    ]
    for method, route, body in odd:
        r = rig.write(method, route, body)
        assert r.status_code == 409, (method, route, body, r.text)
        assert r.json()["code"] == "invalid", (body, r.json())
    for text in ("abc", "", "-1", "9" * 5000, "1e3"):
        r = rig.write("DELETE", "/preparation/genomes", params={"count": text})
        _refused(r, "invalid")
    _refused(rig.write("DELETE", "/preparation/genomes"), "invalid")
    for taxid in ("abc", "-5", "9" * 5000, "0"):
        r = rig.write("DELETE", f"/preparation/genomes/{taxid}")
        assert r.status_code == 409, (taxid, r.text)
        assert r.json()["code"] in ("invalid", "unknown_genome")
    assert _cache_state(rig) == before
    assert rig.jobs() == [] and fake.calls == []


def test_write_routes_answer_within_200_ms(rig, fake, capsys):
    """Medians of five; a job is waited for after its answer is timed."""
    def run():
        return rig.write("POST", "/preparation/run",
                         {"stage": "check_tools", "skip_existing": False})

    def after_run(response):
        _wait(rig, response.json()["job"]["id"])

    def delete_one():
        return rig.write("DELETE", "/preparation/genomes/777")

    def before_delete():
        _genome(rig.data, 777, "Examplea fictiva")

    def override():
        return rig.write("PUT", "/preparation/profile-override",
                         {"taxids_are_ncbi": True, "nomenclature": "ncbi"})

    def clear():
        return rig.write("DELETE", "/preparation/profile-override")

    def check():
        return rig.write("POST", "/preparation/readiness-check")

    held = {}

    def before_delete_all():
        """The Bioshield list's size of genomes, each with its BLAST set."""
        for i in range(129):
            _genome(rig.data, 300000 + i, f"Organismus {i}")
        held["count"] = rig.get("/preparation").json()["delete_all"]["count"]
        assert held["count"] >= 129

    def delete_all():
        return rig.write("DELETE", "/preparation/genomes",
                         params={"count": str(held["count"])})

    nothing = lambda *a: None  # noqa: E731
    timings = {
        "POST /preparation/run": (nothing, run, after_run, 202),
        "DELETE /preparation/genomes/{taxid}": (before_delete, delete_one,
                                                nothing, 200),
        "PUT /preparation/profile-override": (nothing, override, nothing, 200),
        "DELETE /preparation/profile-override": (nothing, clear, nothing, 200),
        "POST /preparation/readiness-check": (nothing, check, nothing, 202),
        "DELETE /preparation/genomes (129)": (before_delete_all, delete_all,
                                              nothing, 200)}
    medians = {}
    for name, (before, call, after, code) in timings.items():
        samples = []
        for attempt in range(6):            # the first is a warm-up
            before()
            start = time.perf_counter()
            response = call()
            elapsed = (time.perf_counter() - start) * 1000
            assert response.status_code == code, (name, response.text)
            after(response)
            if attempt:
                samples.append(elapsed)
        medians[name] = statistics.median(samples)
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: " + ", ".join(
            f"{k} {v:.1f} ms" for k, v in medians.items()))
    assert all(v < 200 for v in medians.values()), medians


# --------------------------------------------------------------------------- #
# The lock (Review Focus 2)
# --------------------------------------------------------------------------- #

def test_a_run_while_dash_holds_the_lock_is_refused_naming_dash(rig, fake,
                                                               tmp_path):
    folder = tmp_path / "import"
    folder.mkdir()
    sentence = busy_sentence("dash", "Scan Database")
    before = _cache_state(rig)
    with preparation_lock(rig.data, "dash", "Scan Database"):
        started = time.perf_counter()
        for method, route, body in (
                ("POST", "/preparation/run", {"stage": "build_index"}),
                ("POST", "/preparation/run", {"stage": "all"}),
                ("POST", "/preparation/genomes/download", {"genome_taxid": 632}),
                ("POST", "/preparation/genomes/import",
                 {"kind": "folder", "path": str(folder)}),
                ("DELETE", "/preparation/genomes/263", None)):
            body = _refused(rig.write(method, route, body), "busy")
            assert body["detail"] == sentence
        assert _refused(rig.write("DELETE", "/preparation/genomes",
                                  params={"count": "2"}), "busy")
        assert time.perf_counter() - started < 2.0   # at once, not queued
    assert rig.jobs() == [] and fake.calls == []
    assert _cache_state(rig) == before


def test_a_v2_job_refuses_dash_and_a_second_v2_start(rig, fake):
    """The reverse: while a /v2 job runs, Dash's start (and the command
    line's) is refused naming the new interface, and so is a second /v2
    start; nothing waits."""
    fake.blocking = PrepStage.DOWNLOAD_GENOMES
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "download_genomes"}), "preparation")
    assert fake.entered.wait(10)
    with pytest.raises(PreparationBusy) as busy:
        with preparation_lock(rig.data, "dash", "Scan Database"):
            pass
    assert busy.value.sentence == busy_sentence(
        "v2", STAGE_LABELS[PrepStage.DOWNLOAD_GENOMES])
    body = _refused(rig.write("POST", "/preparation/run", {"stage": "all"}),
                    "busy")
    assert "the new interface (/v2)" in body["detail"]
    view = rig.get("/preparation").json()
    assert view["running"]["holder"] == "v2"
    rig.write("POST", f"/jobs/{job['id']}/cancel")
    assert _wait(rig, job["id"])["state"] == "cancelled"


def test_a_job_takes_the_lock_and_writes_records(rig, fake):
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "all", "skip_existing": True}),
                   "preparation")
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"] == "Preparation complete: 8 stages ran."
    assert [c[0] for c in fake.calls] == [s.value for s in PrepStage]
    assert all(skip for _stage, skip in fake.calls)
    assert set(fake.holders) == {("v2", "Run All")}
    assert set(rig.records()) == {s.value for s in PrepStage}
    assert current_holder(rig.data) is None        # released
    fake.calls.clear()
    fake.holders.clear()
    one = _started(rig.write("POST", "/preparation/run",
                             {"stage": "build_index"}), "preparation")
    done = _wait(rig, one["id"])
    assert done["outcome_text"] == "Building taxonomy index: done."
    assert fake.calls == [("build_index", False)]
    assert fake.holders == [("v2", STAGE_LABELS[PrepStage.BUILD_INDEX])]


def test_a_failed_stage_ends_the_job_failed_with_its_sentence(rig, fake):
    failure = records.failed(PrepStage.VERIFY_DB, "the database is incomplete.")
    with patch.object(FakePreparer, "run_stage", return_value=failure):
        job = _started(rig.write("POST", "/preparation/run",
                                 {"stage": "verify_db"}), "preparation")
        done = _wait(rig, job["id"])
    assert done["state"] == "failed"
    assert done["outcome_text"] == failure.sentence
    assert failure.sentence.startswith(STAGE_LABELS[PrepStage.VERIFY_DB])
    assert rig.records()["verify_db"].level == "failed"


def test_the_job_calls_after_preparation(rig, fake, tmp_path):
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "generate_mappings"}), "preparation")
    _wait(rig, job["id"])
    assert fake.after.call_count == 1
    assert fake.after.call_args.args[0]["kraken_db"] == str(rig.db)
    folder = tmp_path / "import"
    folder.mkdir()
    (folder / "1280.fasta").write_text(">NZ_1 Staphylococcus\nACGT\n")
    job = _started(rig.write("POST", "/preparation/genomes/import",
                             {"kind": "folder", "path": str(folder)}),
                   "genome_import")
    assert _wait(rig, job["id"])["state"] == "done"
    assert fake.after.call_count == 2


def test_readiness_is_rechecked_after_a_job_and_a_delete(rig, fake):
    """A job's end and a delete resubmit the readiness service with the
    genome set changed, after the process followed the job, so the
    checklist's genome rows follow within a check rather than the 60 s
    window (final review of plan 4e, B-M3)."""
    order = []
    fake.after.side_effect = lambda config: order.append("follow")
    real = rig.readiness.submit

    def submit(config, watchlist_entries=None, *, genome_changed=False,
               force=False):
        if genome_changed:
            order.append("recheck")
        real(config, watchlist_entries, genome_changed=genome_changed,
             force=force)

    rig.readiness.submit = submit
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "generate_mappings"}), "preparation")
    _wait(rig, job["id"])
    assert order == ["follow", "recheck"]
    assert rig.readiness.rechecks[0]["kraken_db"] == str(rig.db)
    r = rig.write("DELETE", "/preparation/genomes/263")
    assert r.status_code == 200, r.text
    assert len(rig.readiness.rechecks) == 2
    _refused(rig.write("DELETE", "/preparation/genomes/263"), "unknown_genome")
    assert len(rig.readiness.rechecks) == 2


def test_cancel_ends_the_job_cancelled_and_releases_the_lock(rig, fake):
    fake.blocking = PrepStage.DOWNLOAD_GENOMES
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "all", "skip_existing": True}),
                   "preparation")
    assert fake.entered.wait(10)
    assert current_holder(rig.data) == ("v2", "Run All")
    started = time.perf_counter()
    r = rig.write("POST", f"/jobs/{job['id']}/cancel")
    assert r.status_code == 202, r.text
    done = _wait(rig, job["id"])
    assert time.perf_counter() - started < 5.0
    assert done["state"] == "cancelled"
    assert done["outcome_text"].startswith(
        "Preparation cancelled: 4 of 8 stages ran.")
    assert "2 reference genomes were fetched before the cancel" in \
        done["outcome_text"]
    assert current_holder(rig.data) is None
    # R3: the stage that was cancelled keeps its record; the stages that
    # never started have none.
    assert set(rig.records()) == {"verify_db", "build_index",
                                  "generate_mappings", "download_genomes"}
    assert rig.records()["download_genomes"].level == "cancelled"
    assert fake.after.call_count == 1


# --------------------------------------------------------------------------- #
# One genome
# --------------------------------------------------------------------------- #

def test_download_is_refused_offline_before_a_job(rig_factory, fake):
    rig = rig_factory(offline=True)
    body = _refused(rig.write("POST", "/preparation/genomes/download",
                              {"genome_taxid": 632}), "offline")
    assert "Offline mode" in body["detail"]
    assert rig.jobs() == []


def test_a_genome_download_fetches_one_genome_under_the_lock(rig, fake):
    seen = {}

    def batch(self, entries, max_workers=None, progress_callback=None,
              kingdom_hint=None, cancelled=lambda: False):
        seen["entries"] = entries
        seen["holder"] = current_holder(rig.data)
        path = self.genomes_dir / "632.fasta"
        path.write_text(">NZ_632 Yersinia pestis\nACGT\n")
        return {632: path}

    with patch.object(gm.GenomeDownloadManager, "download_genomes_batch", batch), \
            patch.object(gm.GenomeDownloadManager, "build_blast_db",
                         return_value=True):
        job = _started(rig.write("POST", "/preparation/genomes/download",
                                 {"genome_taxid": 632}), "genome_download")
        done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"] == (
        "The genome of Yersinia pestis was fetched and its BLAST database "
        "built.")
    assert [e["name"] for e in seen["entries"]] == ["Yersinia pestis"]
    assert seen["holder"] == ("v2", "Download one genome")
    assert rig.records() == {}               # not a stage: no record
    assert fake.after.call_count == 1
    # A present genome is not fetched again; an unknown one is refused.
    _refused(rig.write("POST", "/preparation/genomes/download",
                       {"genome_taxid": 263}), "invalid")
    _refused(rig.write("POST", "/preparation/genomes/download",
                       {"genome_taxid": 999}), "unknown_genome")


# --------------------------------------------------------------------------- #
# Deletes
# --------------------------------------------------------------------------- #

def test_delete_one_removes_the_genome_and_every_blast_file(rig, fake):
    r = rig.write("DELETE", "/preparation/genomes/263")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"sentence"}
    assert "Francisella tularensis" in r.json()["sentence"]
    assert not (rig.data / "genomes" / "263.fasta").exists()
    assert list((rig.data / "blast").glob("263.fasta*")) == []
    assert (rig.data / "genomes" / "562.fasta").exists()
    assert rig.get("/preparation").json()["delete_all"]["count"] == 1
    _refused(rig.write("DELETE", "/preparation/genomes/263"), "unknown_genome")
    assert current_holder(rig.data) is None


def test_deletes_are_refused_during_an_analysis(rig, fake):
    before = _cache_state(rig)
    for status, sentence in (({"running": True}, texts.DELETE_DURING_RUN),
                             ({"starting": True}, texts.DELETE_DURING_START)):
        rig.backend.status = status
        rig.hub.tick()
        body = _refused(rig.write("DELETE", "/preparation/genomes/263"),
                        "running")
        assert body["detail"] == sentence
        body = _refused(rig.write("DELETE", "/preparation/genomes",
                                  params={"count": "2"}), "running")
        assert body["detail"] == sentence
    with validation_lock(rig.data, holder="dash", organism="X"):
        rig.backend.status = {}
        rig.hub.tick()
        body = _refused(rig.write("DELETE", "/preparation/genomes/263"),
                        "running")
        assert body["detail"] == texts.DELETE_DURING_ON_DEMAND
    assert _cache_state(rig) == before


def test_delete_all_with_a_stale_count_is_refused_with_the_new_count(rig, fake):
    """Review Focus 4: the cache changed between the confirmation and the
    request (another process fetched a genome): refused with the new count,
    nothing deleted."""
    shown = rig.get("/preparation").json()["delete_all"]
    assert shown["count"] == 2
    gm.get_genome_manager(str(rig.data))       # this process's manager
    _genome(rig.data, 632, "Yersinia pestis")  # written by another process
    before = _cache_state(rig)
    body = _refused(rig.write("DELETE", "/preparation/genomes",
                              params={"count": str(shown["count"])}),
                    "count_changed")
    assert texts.delete_all_sentence(3, 1) in body["detail"]
    assert _cache_state(rig) == before
    assert rig.get("/preparation").json()["delete_all"]["count"] == 3
    r = rig.write("DELETE", "/preparation/genomes", params={"count": "3"})
    assert r.status_code == 200, r.text
    assert r.json()["sentence"] == "3 genomes were deleted."
    assert list((rig.data / "genomes").glob("*.fasta")) == []
    assert list((rig.data / "blast").iterdir()) == []
    assert rig.get("/preparation").json()["delete_all"]["count"] == 0
    assert current_holder(rig.data) is None


def test_deletes_act_on_the_folder_the_view_counts(rig_factory, fake, tmp_path):
    """R9: the singleton serves another folder; the delete acts on the
    configured genome folder, which the view counts."""
    other = tmp_path / "other_cache"
    other.mkdir()
    _genome(other, 263, "Francisella tularensis")
    rig = rig_factory()
    gm.get_genome_manager(str(other))
    count = rig.get("/preparation").json()["delete_all"]["count"]
    r = rig.write("DELETE", "/preparation/genomes", params={"count": str(count)})
    assert r.status_code == 200, r.text
    assert (other / "genomes" / "263.fasta").exists()
    assert list((rig.data / "genomes").glob("*.fasta")) == []


def test_a_delete_builds_no_manager_and_runs_no_makeblastdb(rig, fake,
                                                             monkeypatch,
                                                             tmp_path):
    """A delete on a folder the shared genome manager does not serve (or
    with no shared manager at all) reads that folder's metadata only: no
    scan, no BLAST build, no leftover sweep, and the shared manager is not
    replaced."""
    built = []
    monkeypatch.setattr(gm.shutil, "which", lambda name, *a, **k: (
        f"/usr/bin/{name}"))
    monkeypatch.setattr(gm.GenomeDownloadManager, "_run_makeblastdb",
                        lambda self, taxid, genome, out: (
                            built.append(taxid) or (True, None)))
    for taxid in (901, 902):                 # genomes without a database
        _genome(rig.data, taxid, f"Organismus {taxid}", blast=False)
    leftover = rig.data / "genomes" / ".263.fasta.x.partial"
    leftover.write_text("partial")
    old = time.time() - 7 * 24 * 3600
    os.utime(leftover, (old, old))
    assert gm._genome_manager is None
    r = rig.write("DELETE", "/preparation/genomes/263")
    assert r.status_code == 200, r.text
    assert gm._genome_manager is None and built == []
    assert leftover.exists()
    other = tmp_path / "other_cache"
    other.mkdir()
    shared = gm.GenomeDownloadManager(str(other))
    monkeypatch.setattr(gm, "_genome_manager", shared)
    count = rig.get("/preparation").json()["delete_all"]["count"]
    r = rig.write("DELETE", "/preparation/genomes", params={"count": str(count)})
    assert r.status_code == 200, r.text
    assert gm._genome_manager is shared and built == []
    assert list((rig.data / "genomes").glob("*.fasta")) == []
    assert json.loads((rig.data / "genome_metadata.json").read_text()) == {}


# --------------------------------------------------------------------------- #
# Imports
# --------------------------------------------------------------------------- #

def test_an_import_path_outside_the_folders_listed_is_refused(rig, fake,
                                                             tmp_path):
    folder = tmp_path / "genomes_in"
    folder.mkdir()
    a_file = folder / "notes.txt"
    a_file.write_text("x")
    archive = tmp_path / "genomes.tar.gz"
    archive.write_bytes(b"\x1f\x8b")
    for kind, path in (("folder", str(a_file)),
                       ("folder", str(tmp_path / "missing")),
                       ("folder", "relative/folder"),
                       ("folder", "/tmp/x\x00y"),
                       ("archive", str(folder)),
                       ("archive", str(a_file)),
                       ("archive", str(tmp_path / "missing.zip"))):
        body = _refused(rig.write("POST", "/preparation/genomes/import",
                                  {"kind": kind, "path": path}), "invalid")
        assert str(tmp_path) not in body["detail"], body
    assert rig.jobs() == []
    for kind, path in (("folder", str(folder)), ("archive", str(archive))):
        r = rig.write("POST", "/preparation/genomes/import",
                      {"kind": kind, "path": path})
        _wait(rig, _started(r, "genome_import")["id"])


def _tar(path: Path, files) -> None:
    import io
    import tarfile
    with tarfile.open(path, "w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_an_archive_import_and_its_mapped_files(rig, fake, tmp_path):
    archive = tmp_path / "bundle.tar.gz"
    _tar(archive, {"set/1280.fasta": ">NZ_1 Staphylococcus\nACGT\n",
                   "set/mystery.fna": ">NZ_2 Mystery\nACGT\n",
                   "set/readme.txt": "x"})
    job = _started(rig.write("POST", "/preparation/genomes/import",
                             {"kind": "archive", "path": str(archive)}),
                   "genome_import")
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"] == (
        "1 genome was imported. 1 file was not recognised: mystery.fna; give "
        "it a taxid and import it.")
    assert str(tmp_path) not in done["outcome_text"]
    assert (rig.data / "genomes" / "1280.fasta").exists()
    pending = rig.get("/preparation/genomes/unrecognised")
    assert pending.status_code == 200
    assert pending.json() == {"source": "archive",
                              "files": [{"name": "mystery.fna"}]}
    assert rig.get("/preparation/genomes/unrecognised",
                   client=rig.lan).status_code == 403
    _refused(rig.write("POST", "/preparation/genomes/import-mapped",
                       {"files": [{"name": "other.fa", "taxid": 7}]}),
             "invalid")
    job = _started(rig.write("POST", "/preparation/genomes/import-mapped",
                             {"files": [{"name": "mystery.fna",
                                         "taxid": 4242}]}), "genome_import")
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"] == "1 genome was imported."
    assert (rig.data / "genomes" / "4242.fasta").exists()
    assert rig.get("/preparation/genomes/unrecognised").json() == {
        "source": None, "files": []}
    assert fake.after.call_count == 2


def test_an_import_is_cancelled_between_files(rig, fake, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for taxid in range(5001, 5011):
        (folder / f"{taxid}.fasta").write_text(f">NZ_{taxid} x\nACGT\n")
    gate = threading.Event()
    real = gm.place_copy

    def slow_copy(src, dst):
        gate.wait(10)
        time.sleep(0.05)
        return real(src, dst)

    with patch.object(gm, "place_copy", slow_copy):
        job = _started(rig.write("POST", "/preparation/genomes/import",
                                 {"kind": "folder", "path": str(folder)}),
                       "genome_import")
        while rig.get(f"/jobs/{job['id']}").json()["state"] != "running":
            time.sleep(0.01)
        rig.write("POST", f"/jobs/{job['id']}/cancel")
        gate.set()
        done = _wait(rig, job["id"])
    assert done["state"] == "cancelled"
    imported = len(list((rig.data / "genomes").glob("50*.fasta")))
    assert imported < 10
    assert done["outcome_text"] == (
        f"Cancelled: {imported} genome{'s were' if imported != 1 else ' was'} "
        "imported before the cancel.")
    assert current_holder(rig.data) is None


def test_a_job_outcome_names_no_path(rig, fake, tmp_path):
    folder = tmp_path / "genomes_in"
    folder.mkdir()
    (folder / "1280.fasta").write_text(">NZ_1 Staphylococcus\nACGT\n")
    (folder / "unknown_one.fa").write_text(">NZ_2 x\nACGT\n")
    ended = [_wait(rig, _started(rig.write(
        "POST", "/preparation/genomes/import",
        {"kind": "folder", "path": str(folder)}), "genome_import")["id"])]
    ended.append(_wait(rig, _started(rig.write(
        "POST", "/preparation/run", {"stage": "all"}), "preparation")["id"]))
    with patch.object(gm.GenomeDownloadManager, "download_genomes_batch",
                      return_value={632: None}):
        ended.append(_wait(rig, _started(rig.write(
            "POST", "/preparation/genomes/download", {"genome_taxid": 632}),
            "genome_download")["id"]))
    assert ended[2]["state"] == "failed"
    assert ended[2]["outcome_text"] == (
        "The genome of Yersinia pestis could not be fetched (see the log).")
    text = json.dumps(rig.get("/jobs").json())
    for path in (str(tmp_path), str(rig.data), str(folder)):
        assert path not in text


# --------------------------------------------------------------------------- #
# The profile override and Check Everything
# --------------------------------------------------------------------------- #

def test_the_override_saves_and_clears_and_reaches_the_live_profile(rig, fake):
    from nanometa_live.core.taxonomy import taxid_mapping as tm
    from nanometa_live.core.taxonomy.database_profile import (
        DatabaseProfile, Nomenclature, override_path)
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env

    db_hash = tm.get_database_hash(str(rig.db))
    detected = DatabaseProfile(taxids_are_ncbi=True,
                               nomenclature=Nomenclature.NCBI,
                               detected_by="19 of 19 probes")
    mappings = Path(get_mappings_dir_from_env())
    mappings.mkdir(parents=True, exist_ok=True)
    (mappings / f"{db_hash}_index.json").write_text(
        json.dumps({"profile": detected.to_dict()}))
    held = tm.get_mapping_collection()
    tm.set_mapping_collection(tm.TaxidMappingCollection(
        database_path=str(rig.db), database_hash=db_hash, profile=detected))
    try:
        r = rig.write("PUT", "/preparation/profile-override",
                      {"taxids_are_ncbi": False, "nomenclature": "gtdb"})
        assert r.status_code == 200, r.text
        assert r.json() == {"sentence": "Override applied: GTDB."}
        live = tm.get_mapping_collection().profile
        assert (live.overridden, live.nomenclature, live.taxids_are_ncbi) == (
            True, Nomenclature.GTDB, False)
        assert override_path(db_hash, mappings).exists()
        database = rig.get("/preparation").json()["database"]
        assert database["overridden"] is True
        assert database["nomenclature"] == "gtdb"
        r = rig.write("DELETE", "/preparation/profile-override")
        assert r.status_code == 200, r.text
        assert r.json() == {"sentence": "Override cleared -- detection says: "
                                        "NCBI."}
        live = tm.get_mapping_collection().profile
        assert (live.overridden, live.nomenclature) == (False, Nomenclature.NCBI)
        assert not override_path(db_hash, mappings).exists()
    finally:
        tm.set_mapping_collection(held)


def test_the_override_without_a_database_is_refused(rig_factory, fake):
    rig = rig_factory()
    rig.config_service._config["kraken_db"] = ""
    body = _refused(rig.write("PUT", "/preparation/profile-override",
                              {"taxids_are_ncbi": True, "nomenclature": "ncbi"}),
                    "invalid")
    assert body["detail"] == ("Set a Kraken2 database path in Configuration "
                              "first.")


def test_check_everything_submits_the_service_configuration(rig, fake):
    r = rig.write("POST", "/preparation/readiness-check")
    assert r.status_code == 202, r.text
    assert set(r.json()) == {"sentence"}
    [(config, entries, force)] = rig.readiness.submits
    assert config["kraken_db"] == str(rig.db) and force is True
    assert entries is None          # the live watchlist, read by the service


# --------------------------------------------------------------------------- #
# The folder browser's archive mode
# --------------------------------------------------------------------------- #

def test_the_folder_browser_lists_archives_in_archive_mode(rig, tmp_path):
    top = tmp_path / "browse"
    top.mkdir()
    (top / "sub").mkdir()
    for name in ("a.tar.gz", "b.tgz", "c.tar", "d.zip", "e.txt", ".h.zip",
                 "f.gz"):
        (top / name).write_bytes(b"x")
    (top / "link.zip").symlink_to(top / "d.zip")
    (top / "dir.zip").mkdir()
    folders = rig.get("/config/folders", path=str(top)).json()
    assert folders["files"] == []
    assert [f["name"] for f in folders["folders"]] == ["dir.zip", "sub"]
    body = rig.get("/config/folders", path=str(top), mode="archive").json()
    assert [f["name"] for f in body["folders"]] == ["dir.zip", "sub"]
    assert [(f["name"], f["link"]) for f in body["files"]] == [
        ("a.tar.gz", False), ("b.tgz", False), ("c.tar", False),
        ("d.zip", False), ("link.zip", True)]
    assert all(f["path"] == str(top / f["name"]) for f in body["files"])
    assert rig.get("/config/folders", path=str(top),
                   mode="other").json()["files"] == []


def test_the_recheck_after_a_job_uses_the_current_configuration(rig, fake):
    """A configuration applied while a job runs is the one the readiness
    service is resubmitted with at the job's end, not the one the job
    started with (re-review of plan 4e)."""
    real = rig.config_service.effective_config

    def changed(status=None):
        return {**real(status), "min_reads_for_validation": 4242}

    def apply_meanwhile(config):
        rig.config_service.effective_config = changed

    fake.after.side_effect = apply_meanwhile
    job = _started(rig.write("POST", "/preparation/run",
                             {"stage": "generate_mappings"}), "preparation")
    _wait(rig, job["id"])
    assert rig.readiness.rechecks[0]["min_reads_for_validation"] == 4242
    rig.write("DELETE", "/preparation/genomes/263")
    assert rig.readiness.rechecks[1]["min_reads_for_validation"] == 4242
