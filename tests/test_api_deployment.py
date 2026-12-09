"""The Deployment page's read routes (plan 4f, Task 6; design decisions 7,
8, 11, 14, 15).

- ``GET /deployment``: the engines, the image platforms, the export or
  import that runs, an interrupted import, the import refusal, the note for
  an export during an analysis and offline mode. Readable from another
  computer and naming no server path; one hub snapshot per response; never
  422 or 500; nothing added to a hub tick.
- ``GET /deployment/defaults`` and ``GET /deployment/estimate``: paths and
  a size of this machine, so this machine only.
- ``GET /config/folders?mode=bundle``: folders and ``.tar.gz``/``.tgz``
  files.
"""

from __future__ import annotations

import os
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT, write_marker)
from nanometa_live.api.write_guard import DEPLOYMENT_READ_LOOPBACK_SENTENCE
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.viewmodels import deployment as vd
from nanometa_live.viewmodels import deployment_texts as texts

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
API = "/api/v1"
#: The Bioshield list's size, and so the genome cache a prepared field
#: installation holds.
GENOMES = 129


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)

    def transition_in_progress(self):
        return False


class Rig:
    def __init__(self, root: Path, project: Path, data: Path, db: Path):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub
        from nanometa_live.core.config.config_loader import default_config

        self.root, self.data = root, data
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text("<!doctype html><div id=root></div>")
        config = default_config()
        config.update({"project_dir": str(project), "data_dir": str(data),
                       "kraken_db": str(db), "genome_cache_dir": str(data)})
        self.backend = Backend()
        self.config_service = ConfigService(config, backend=self.backend)
        self.hub = StateHub(self.backend, self.config_service)
        self.app = create_api(self.backend, self.config_service, self.hub,
                              frontend_dist=dist)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        self.lan = TestClient(self.app, base_url=LOCAL, client=LAN_PEER)

    def get(self, route="/deployment", client=None, **params):
        return (client or self.client).get(API + route, params=params or None)


def _genome_cache(data: Path, count: int) -> None:
    """``count`` genomes of 2 MB with a BLAST database each, as a prepared
    installation holds them."""
    genomes, blast = data / "genomes", data / "blast"
    genomes.mkdir(parents=True, exist_ok=True)
    blast.mkdir(parents=True, exist_ok=True)
    body = b"ACGT" * (512 * 1024)
    for taxid in range(4_000_000, 4_000_000 + count):
        (genomes / f"{taxid}.fasta").write_bytes(body)
        for ext in (".nhr", ".nin", ".nsq"):
            (blast / f"{taxid}.fasta{ext}").write_bytes(b"x" * 4096)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    project, data = tmp_path / "project", tmp_path / "data"
    db = tmp_path / "databases" / "bioshield_db"
    for path in (project, data, db):
        path.mkdir(parents=True)
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    monkeypatch.setenv("NXF_PLUGINS_DIR", str(tmp_path / "plugins"))
    vd.clear_estimate_memo()
    yield Rig(tmp_path, project, data, db)
    vd.clear_estimate_memo()


def test_the_page_states_the_deployment(rig):
    response = rig.get()
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok", body["message"]
    assert [e["engine"] for e in body["engines"]] == [
        "conda", "docker", "singularity"]
    assert [p["value"] for p in body["target_platforms"]] == [
        "linux/amd64", "linux/arm64"]
    assert body["running"] is None and body["interrupted"] is None
    assert body["import_refused"] is None
    assert body["export_during_run"] is None


def test_the_view_names_no_path(rig):
    write_marker(rig.data, "field.tar.gz", "dash")
    with preparation_lock(rig.data, "v2", EXPORT_WHAT):
        for client in (rig.client, rig.lan):
            response = rig.get(client=client)
            assert response.status_code == 200
            assert str(rig.root) not in response.text
            body = response.json()
            assert body["interrupted"]["bundle"] == "field.tar.gz"
            assert body["running"]["what"] == EXPORT_WHAT


def test_a_malformed_query_is_never_an_error(rig):
    for params in ({"engine": "sideways"}, {"engine": ""},
                   {"engine": "%00"}, {"pre_warm": "perhaps"},
                   {"pre_warm": "9" * 5000}, {}):
        response = rig.get("/deployment/estimate", **params)
        assert response.status_code == 200, params
        assert response.json()["bytes"] is not None, params
    repeated = rig.client.get(
        API + "/deployment/estimate?engine=x&engine=docker&pre_warm=a&pre_warm=1")
    assert repeated.status_code == 200
    assert rig.get(junk="1").status_code == 200
    assert rig.get(junk="1").json()["state"] == "ok"


def test_a_failure_is_the_error_state_naming_its_type(rig):
    boom = OSError(f"cannot read {rig.data}")
    with patch.object(vd, "gather_deployment", side_effect=boom):
        response = rig.get()
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "error"
    assert body["message"] == "The deployment state could not be read (OSError)."
    assert str(rig.data) not in response.text


def test_the_import_refusal_follows_the_hubs_status(rig):
    rig.backend.status = {"running": True}
    rig.hub.tick()
    body = rig.get().json()
    assert body["import_refused"] == texts.IMPORT_DURING_RUN
    assert body["export_during_run"] == texts.EXPORT_DURING_RUN
    rig.backend.status = {}
    rig.hub.tick()
    assert rig.get().json()["import_refused"] is None


def test_one_snapshot_per_response(rig):
    """One ``hub.snapshot()`` per response, and the refusal is that
    snapshot's: a status the hub has not taken in yet refuses nothing."""
    rig.hub.tick()
    rig.backend.status = {"running": True}   # not ticked in
    with patch.object(rig.hub, "snapshot", wraps=rig.hub.snapshot) as snap:
        body = rig.get().json()
    assert snap.call_count == 1
    assert body["import_refused"] is None


def test_defaults_and_estimate_are_loopback_only(rig, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    for route in ("/deployment/defaults", "/deployment/estimate"):
        refused = rig.get(route, client=rig.lan)
        assert refused.status_code == 403, route
        assert str(rig.root) not in refused.text
        # A sentence of its own: these reads name bundle folders and sizes,
        # not the configuration.
        assert refused.json() == {"detail": DEPLOYMENT_READ_LOOPBACK_SENTENCE,
                                  "code": "loopback", "reload": False}
    assert "configuration" not in DEPLOYMENT_READ_LOOPBACK_SENTENCE
    defaults = rig.get("/deployment/defaults").json()
    assert defaults == {"folder": str(home / "Downloads"),
                        "filename": "mobile_lab_bundle.tar.gz",
                        "kraken_db": str(rig.root / "databases" / "bioshield_db")}
    estimate = rig.get("/deployment/estimate", engine="docker").json()
    assert estimate["bytes"] > 0 and estimate["text"].startswith(
        "Estimated size before compression: about ")
    # A remote page reads the view itself.
    assert rig.get(client=rig.lan).status_code == 200


def test_bundle_mode_lists_only_tar_gz_and_tgz(rig, tmp_path):
    top = tmp_path / "bundles"
    (top / "inner").mkdir(parents=True)
    for name in ("a.tar.gz", "b.tgz", "c.tar", "d.zip", "e.txt"):
        (top / name).write_bytes(b"x")
    body = rig.get("/config/folders", path=str(top), mode="bundle").json()
    assert [f["name"] for f in body["files"]] == ["a.tar.gz", "b.tgz"]
    assert [f["name"] for f in body["folders"]] == ["inner"]
    archive = rig.get("/config/folders", path=str(top), mode="archive").json()
    assert [f["name"] for f in archive["files"]] == [
        "a.tar.gz", "b.tgz", "c.tar", "d.zip"]
    plain = rig.get("/config/folders", path=str(top)).json()
    assert plain["files"] == []
    assert rig.get("/config/folders", client=rig.lan, path=str(top),
                   mode="bundle").status_code == 403


def test_the_route_adds_nothing_to_the_tick(rig):
    """A real tick calls none of the view's builders (recording mocks: the
    hub catches Exception, so a patch that raised could not fail this)."""
    names = ["nanometa_live.viewmodels.deployment.gather_deployment",
             "nanometa_live.viewmodels.deployment.estimate",
             "nanometa_live.viewmodels.deployment.deployment_defaults",
             "nanometa_live.core.workflow.bundle_manager.estimate_bundle_size",
             "nanometa_live.core.workflow.bundle_import_marker.interrupted_import"]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        rig.hub.tick()
        rig.backend.status = {"running": True}
        rig.hub.tick()
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


def _median_ms(call, runs: int = 5) -> float:
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        assert call().status_code == 200
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 1)


def test_the_routes_answer_within_200_ms(rig, capsys):
    """Medians of five with 129 genomes and their BLAST databases in the
    installation, the estimate warm (memoised). The cold estimate (a walk of
    every folder a bundle copies) is measured and printed, not budgeted
    here."""
    _genome_cache(rig.data, GENOMES)
    vd.clear_estimate_memo()
    start = time.perf_counter()
    assert rig.get("/deployment/estimate", engine="conda").status_code == 200
    cold = round((time.perf_counter() - start) * 1000, 1)
    medians = {
        "view": _median_ms(lambda: rig.get()),
        "defaults": _median_ms(lambda: rig.get("/deployment/defaults")),
        "estimate warm": _median_ms(
            lambda: rig.get("/deployment/estimate", engine="conda")),
    }
    with capsys.disabled():
        print(f"\ndeployment route medians (ms) at load "
              f"{os.getloadavg()[0]:.1f}: {medians}; cold estimate at "
              f"{GENOMES} genomes: {cold} ms")
    assert max(medians.values()) < 200, medians
