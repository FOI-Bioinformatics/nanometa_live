"""``GET /api/v1/preparation`` (plan 4e, Task 7; design decision 6).

The Preparation page: each stage's last record and what is on disk, the
database by its folder name, the genome counts and one page of a genome
list, the tools, offline mode, what runs, Delete All's sentence and the
delete refusal. Readable from another computer and naming no server path;
one hub snapshot per response; never 422 or 500; nothing added to a hub
tick; within 200 ms and 64 kB at the Bioshield list's size (129 entries).
"""

from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.utils import genome_manager as gm
from nanometa_live.core.watchlist.service import (
    get_watchlist_service, install_watchlist_service, reset_watchlist_service)
from nanometa_live.core.watchlist.watchlist_manager import (
    _get_watchlist_loader, reset_watchlist_manager)
from nanometa_live.viewmodels import preparation_texts as texts
from tests.test_watchlist_service import _write_list
from tests.watchlist_lists import bioshield_list

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
API = "/api/v1"


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)

    def transition_in_progress(self):
        return False


def _genome_cache(data: Path, taxids) -> None:
    """Genomes on disk with their metadata, every third with a BLAST
    database, so the manager discovers nothing and fetches nothing."""
    genomes, blast = data / "genomes", data / "blast"
    genomes.mkdir(parents=True, exist_ok=True)
    blast.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for i, taxid in enumerate(taxids):
        fasta = genomes / f"{taxid}.fasta"
        fasta.write_text(f">NZ_{taxid} organism\nACGT\n")
        blast_path = None
        if i % 3 == 0:
            for ext in (".nhr", ".nin", ".nsq"):
                (blast / f"{taxid}.fasta{ext}").write_bytes(b"x")
            blast_path = str(blast / f"{taxid}.fasta")
        metadata[str(taxid)] = gm.GenomeMetadata(
            taxid=taxid, species_name=f"Organism {taxid}",
            accession=f"GCF_{taxid}.1", source="gtdb", kingdom="Bacteria",
            fasta_path=str(fasta), blast_db_path=blast_path,
            file_size=2 * 1024 * 1024).to_dict()
    (data / "genome_metadata.json").write_text(json.dumps(metadata))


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

    def get(self, client=None, **params):
        return (client or self.client).get(API + "/preparation",
                                           params=params or None)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    project, data = tmp_path / "project", tmp_path / "data"
    db = tmp_path / "databases" / "bioshield_db"
    for path in (project, data, db):
        path.mkdir(parents=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"k" * 128)
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    monkeypatch.setattr(gm, "_genome_manager", None)
    # Genomes of every second Bioshield organism (by its genome taxid: the
    # database taxid where the entry carries one), plus two on no watchlist.
    taxids = [(4_000_000 + i) if i % 3 == 0 else 91000 + i
              for i in range(0, 129, 2)] + [562, 1280]
    _genome_cache(data, taxids)
    _write_list(project / "watchlists", "bioshield", bioshield_list())
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    install_watchlist_service({
        "project_dir": str(project), "data_dir": str(data),
        "watchlist": {"enabled": True, "builtin": ["bioshield"]}})
    yield Rig(tmp_path, project, data, db)
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


def test_the_page_states_the_preparation(rig):
    response = rig.get()
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok", body["message"]
    assert [s["stage"] for s in body["stages"]] == [
        "verify_db", "build_index", "generate_mappings", "download_genomes",
        "build_blast_dbs", "cache_taxonomy", "check_tools", "readiness_check"]
    counts = body["genomes"]["counts"]
    assert (counts["present"], counts["missing"]) == (65, 64)
    assert body["genomes"]["page_size"] == 25
    assert len(body["genomes"]["rows"]) == 25 and body["genomes"]["pages"] == 3
    assert body["delete_all"]["count"] == 67
    assert body["delete_all"]["outside_watchlist"] == 2
    assert body["database"]["name"] == "bioshield_db"
    assert body["delete_refused"] is None and body["running"] is None


def test_the_view_names_no_path(rig):
    for params in ({}, {"show": "present"}, {"show": "present", "page": "2"}):
        for client in (rig.client, rig.lan):
            response = rig.get(client, **params)
            assert response.status_code == 200, params
            assert str(rig.root) not in response.text, params
            assert "/genomes/" not in response.text, params


def test_a_malformed_query_is_never_an_error(rig):
    for params in ({"page": "abc"}, {"page": "-4"}, {"page": "1e999"},
                   {"page": "9" * 40}, {"page": "9" * 5000},
                   {"show": "sideways"}, {"page": ""}, {"show": "%00"}):
        response = rig.get(**params)
        assert response.status_code == 200, params
        assert response.json()["state"] == "ok", params
    assert rig.get(page="9" * 40).json()["genomes"]["page"] == 3
    assert rig.get(page="9" * 5000).json()["genomes"]["page"] == 3
    repeated = rig.client.get(API + "/preparation?page=x&page=2&show=a&show=present")
    assert repeated.status_code == 200


def test_a_failure_is_the_error_state_naming_its_type(rig):
    from nanometa_live.viewmodels import preparation as vp
    boom = OSError(f"cannot read {rig.data}/genomes")
    with patch.object(vp, "_genomes_section", side_effect=boom):
        body = rig.get().json()
    assert body["state"] == "error"
    assert body["message"] == "The preparation state could not be read (OSError)."
    assert str(rig.data) not in json.dumps(body)
    with patch.object(vp, "gather_preparation", side_effect=boom):
        response = rig.get()
    assert response.status_code == 200
    assert response.json()["state"] == "error"


def test_delete_is_refused_during_a_run(rig):
    """The refusal follows the hub's held status (one snapshot)."""
    rig.backend.status = {"running": True}
    rig.hub.tick()
    assert rig.get().json()["delete_refused"] == texts.DELETE_DURING_RUN
    rig.backend.status = {}
    rig.hub.tick()
    assert rig.get().json()["delete_refused"] is None


def test_one_snapshot_per_response(rig):
    """One ``hub.snapshot()`` per response, and the refusal is that
    snapshot's: a status the hub has not taken in yet refuses nothing."""
    rig.hub.tick()
    rig.backend.status = {"running": True}   # not ticked in
    with patch.object(rig.hub, "snapshot", wraps=rig.hub.snapshot) as snap:
        body = rig.get().json()
    assert snap.call_count == 1
    assert body["delete_refused"] is None


def test_the_route_refreshes_the_watchlist_from_its_state_file_first(rig):
    service = get_watchlist_service()
    with patch.object(service, "refresh_if_changed",
                      wraps=service.refresh_if_changed) as refresh:
        assert rig.get().status_code == 200
    assert refresh.call_count == 1


def test_the_route_adds_nothing_to_the_tick(rig):
    """A real tick calls none of the view's builders (recording mocks: the
    hub catches Exception, so a patch that raised could not fail this)."""
    names = ["nanometa_live.viewmodels.preparation.gather_preparation",
             "nanometa_live.viewmodels.preparation._genomes_section",
             "nanometa_live.viewmodels.preparation._database_section",
             "nanometa_live.core.workflow.preparation_state.read_records",
             "nanometa_live.core.workflow.preparation_state.current_holder"]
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


def test_the_route_answers_within_200_ms_at_129_entries(rig, capsys):
    """Medians of five, at the Bioshield list's size with 67 genomes in
    the cache."""
    timings = {
        "missing": lambda: rig.get(),
        "present page 2": lambda: rig.get(show="present", page="2"),
    }
    medians = {}
    for name, call in timings.items():
        call()  # warm
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            assert call().status_code == 200, name
            samples.append((time.perf_counter() - start) * 1000)
        medians[name] = round(statistics.median(samples), 1)
    with capsys.disabled():
        print(f"\npreparation route medians (ms) at load "
              f"{os.getloadavg()[0]:.1f}: {medians}")
    assert max(medians.values()) < 200, medians


def test_the_payload_at_129_entries_is_within_64_kb(rig, capsys):
    sizes = {name: len(rig.get(**params).content)
             for name, params in (("missing", {}),
                                  ("present", {"show": "present"}),
                                  ("present last", {"show": "present",
                                                    "page": "3"}))}
    with capsys.disabled():
        print(f"\npreparation payload bytes: {sizes}")
    assert max(sizes.values()) <= 64 * 1024



def test_a_read_changes_nothing_in_the_genome_cache(rig):
    """The route reads the cache without the manager's scan: it builds no
    BLAST database (the manager's constructor runs makeblastdb for every
    genome without one), looks no name up and leaves the process's genome
    manager as it was."""
    blast = rig.data / "blast"
    before = sorted(p.name for p in blast.iterdir())
    body = rig.get(show="present").json()
    assert sorted(p.name for p in blast.iterdir()) == before
    assert gm._genome_manager is None
    on_disk = {int(n.split(".")[0]) for n in before if n.endswith(".nhr")}
    present = body["genomes"]["counts"]["present"]
    assert body["genomes"]["counts"]["with_blast"] == len(
        on_disk - {562, 1280}) < present
