"""The watchlist read routes (plan 4d, Task 7; design decision 10).

``GET /api/v1/watchlist`` (the page: stats, lists, one page of entries,
notes), ``GET /api/v1/watchlist/lists/{list_id}/entries`` (one list) and
``GET /api/v1/watchlist/download.yaml`` (the active entries as a file).
Readable from another computer, as the data pages; each refreshes the
service from its state file first (D2b); never 422 or 500; nothing added
to a hub tick; every route within 200 ms at the Bioshield list's size.

The watchlist service is real and its project is the test's folder.
"""

from __future__ import annotations

import re
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from fastapi.testclient import TestClient

from nanometa_live.core.watchlist.service import (
    WatchlistService,
    get_watchlist_service,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    _get_watchlist_loader,
    reset_watchlist_manager,
)
from tests.test_watchlist_service import ALPHA, BETA, _write_list

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
API = "/api/v1"
ROUTES = ("/watchlist", "/watchlist/lists/alpha/entries",
          "/watchlist/download.yaml")
ANTHRACIS = stable_entry_id(1392, None, "Bacillus anthracis")


def bioshield_list(n: int = 129) -> dict:
    """A list shaped like the Bioshield agents list: 129 entries, each with
    alternative names, a common name, a long action text, an organism type
    and a category, a third with a database taxid and notes."""
    pathogens = []
    for i in range(n):
        entry = {
            "name": f"Fillerus organismus{i:03d} subsp. typicus",
            "names_alt": [f"Fillerus_A organismus{i:03d}",
                          f"F. organismus{i:03d}",
                          f"Fillerus_organismus{i:03d}_subsp._typicus"],
            "taxid_ncbi": 91000 + i,
            "common_name": f"Filler fever {i}",
            "threat_level": ("critical", "high", "moderate", "low")[i % 4],
            "organism_type": ("bacteria", "virus", "fungi")[i % 3],
            "category": "bioagent",
            "alert_threshold": 10,
            "bsl_level": 1 + i % 4,
            "action_required": (
                "STOP and notify the biosafety officer. A Kraken2 assignment "
                "is presumptive identification from sequence similarity, not "
                "a confirmed diagnosis: confirm on the Validation tab before "
                "reporting. " * 2),
        }
        if i % 3 == 0:
            entry["db_taxid"] = 4_000_000 + i
            entry["notes"] = (
                "LIMITED DATABASE COVERAGE: few distinguishing k-mers in this "
                "build, so reads from this organism may be assigned to the "
                "parent node instead and this entry may rarely fire. An ALL "
                "CLEAR for it means not resolvable here, not absent.")
            entry["annotation"] = "toxin producer"
        pathogens.append(entry)
    return {"version": "2.0", "taxonomy_support": ["gtdb", "ncbi"],
            "metadata": {"name": "Bioshield-shaped agents",
                         "description": "129 entries for the payload test"},
            "pathogens": pathogens}


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)

    def transition_in_progress(self):
        return False


class Rig:
    """The API over a real watchlist service, a configuration service and a
    hub; ``client`` is this machine, ``lan`` another computer."""

    def __init__(self, root: Path, project: Path, data: Path):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub
        from nanometa_live.core.config.config_loader import default_config

        self.project = project
        config = default_config()
        config.update({"project_dir": str(project), "data_dir": str(data)})
        self.backend = Backend()
        self.config_service = ConfigService(config, backend=self.backend)
        self.hub = StateHub(self.backend, self.config_service)
        self.app = create_api(self.backend, self.config_service, self.hub)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        self.lan = TestClient(self.app, base_url=LOCAL, client=LAN_PEER)

    @property
    def service(self) -> WatchlistService:
        return get_watchlist_service()

    def get(self, route, client=None, **params):
        return (client or self.client).get(API + route, params=params or None)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    _write_list(project / "watchlists", "alpha", ALPHA)
    _write_list(project / "watchlists", "beta", BETA)
    _write_list(project / "watchlists", "bioshield", bioshield_list())
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    install_watchlist_service({
        "project_dir": str(project), "data_dir": str(data),
        "watchlist": {"enabled": True, "builtin": ["alpha", "bioshield"]}})
    yield Rig(tmp_path, project, data)
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def test_the_page_states_the_watchlist(rig):
    response = rig.get("/watchlist")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "ok"
    assert body["version"] == rig.service.version
    assert body["total_matches"] == 133 and body["page_size"] == 25
    assert len(body["entries"]) == 25 and body["pages"] == 6
    assert body["stats"]["total"] == 133 and body["stats"]["active"] == 133
    lists = {wl["list_id"]: wl for wl in body["lists"]}
    assert lists["bioshield"]["enabled"] and lists["bioshield"]["entry_count"] == 129
    assert lists["beta"]["enabled"] is False
    assert body["validation_note"].endswith("from the next Start.")
    entry = body["entries"][0]
    assert {"entry_id", "custom", "removable", "editable_fields",
            "mapping_label", "has_genome"} <= set(entry)


def test_search_paging_and_filter_are_query_parameters(rig):
    body = rig.get("/watchlist", q="organismus007").json()
    assert [e["name"] for e in body["entries"]] == [
        "Fillerus organismus007 subsp. typicus"]
    assert rig.get("/watchlist", page="6").json()["entries"][-1]
    assert rig.get("/watchlist", show="off").json()["total_matches"] == 0


def test_a_malformed_query_is_never_an_error(rig):
    for params in ({"page": "abc"}, {"page": "-4"}, {"page": "1e999"},
                   {"page": "9" * 40}, {"show": "sideways"}, {"q": "x" * 5000},
                   {"q": "%00 "}, {"page": ""}):
        response = rig.get("/watchlist", **params)
        assert response.status_code == 200, params
        assert response.json()["state"] == "ok", params
    assert rig.get("/watchlist", page="9" * 40).json()["page"] == 6
    repeated = rig.client.get(API + "/watchlist?page=x&page=2&show=a&show=on")
    assert repeated.status_code == 200


def test_the_routes_are_readable_from_another_computer_and_name_no_path(rig):
    for route in ROUTES:
        response = rig.get(route, client=rig.lan)
        assert response.status_code == 200, route
        assert str(rig.project) not in response.text, route
        assert str(rig.project.parent) not in response.text, route


def test_no_service_is_the_error_state(rig):
    reset_watchlist_service()
    body = rig.get("/watchlist").json()
    assert body["state"] == "error"
    assert body["message"] == ("The watchlist service is not running in this "
                               "process; the watchlist cannot be shown.")
    listed = rig.get("/watchlist/lists/alpha/entries")
    assert listed.status_code == 200 and listed.json()["entries"] == []
    assert listed.json()["message"] == body["message"]
    download = rig.get("/watchlist/download.yaml")
    assert download.status_code == 409
    assert download.json()["detail"] == body["message"]


def test_a_failure_is_the_error_state_naming_its_type_logged_once(rig, caplog):
    from nanometa_live.viewmodels import watchlist as vw
    boom = RuntimeError(f"cannot read {rig.project}/secret")
    with patch.object(vw, "_gather", side_effect=boom), \
            caplog.at_level("ERROR"):
        first = rig.get("/watchlist").json()
        rig.get("/watchlist")
    assert first["state"] == "error"
    assert first["message"] == "The watchlist could not be read (RuntimeError)."
    assert sum("watchlist page could not be built" in r.getMessage()
               for r in caplog.records) == 1
    with patch.object(vw, "list_entries", side_effect=boom):
        listed = rig.get("/watchlist/lists/alpha/entries")
    assert listed.status_code == 200
    assert listed.json()["message"] == \
        "The watchlist could not be read (RuntimeError)."
    with patch.object(vw, "watchlist_yaml", side_effect=boom):
        download = rig.get("/watchlist/download.yaml")
    assert download.status_code == 409
    assert str(rig.project) not in download.text


# --------------------------------------------------------------------------- #
# One list
# --------------------------------------------------------------------------- #

def test_a_lists_entries(rig):
    body = rig.get("/watchlist/lists/beta/entries").json()
    assert body["list_id"] == "beta" and body["name"] == "Beta list"
    assert body["version"] == rig.service.version
    assert [e["name"] for e in body["entries"]] == [
        p["name"] for p in BETA["pathogens"]]
    anthracis = {e["entry_id"]: e for e in body["entries"]}[ANTHRACIS]
    assert anthracis["on_watchlist"] is False
    assert len(rig.get("/watchlist/lists/bioshield/entries").json()["entries"]) == 129


def test_unknown_list_is_404_with_a_sentence(rig):
    response = rig.get("/watchlist/lists/nope/entries")
    assert response.status_code == 404
    assert response.json() == {"detail": "No watchlist named nope was found."}
    for raw in ("/watchlist/lists/..%2F..%2Fetc/entries",
                "/watchlist/lists/%2e%2e/entries"):
        assert rig.client.get(API + raw).status_code == 404, raw


# --------------------------------------------------------------------------- #
# Download as YAML
# --------------------------------------------------------------------------- #

def test_the_download_is_an_attachment_of_the_active_entries(rig):
    from nanometa_live.core.watchlist.service import entry_values
    service = rig.service
    tularensis = stable_entry_id(263, None, "Francisella tularensis")
    entry = service.manager.get_all_entries()[service.key_of(tularensis)]
    assert service.update_entry(tularensis, {"alert_threshold": 77},
                                entry_values(entry)).ok
    response = rig.get("/watchlist/download.yaml")
    assert response.status_code == 200
    assert re.fullmatch(
        r'attachment; filename="watchlist-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.yaml"',
        response.headers["content-disposition"])
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("application/x-yaml")
    doc = yaml.safe_load(response.text)
    by_name = {p["name"]: p for p in doc["pathogens"]}
    assert len(by_name) == 133
    assert by_name["Francisella tularensis"]["alert_threshold"] == 77


# --------------------------------------------------------------------------- #
# Another instance, refresh, the tick, timing and size
# --------------------------------------------------------------------------- #

def test_a_change_by_another_instance_is_shown_on_the_next_read(rig):
    body = rig.get("/watchlist").json()
    assert {wl["list_id"]: wl for wl in body["lists"]}["beta"]["enabled"] is False
    assert body["shared_note"] is None
    other = WatchlistService(manager=WatchlistManager())
    other.boot({"project_dir": str(rig.project),
                "data_dir": str(rig.project.parent / "data")})
    assert other.set_list_enabled("beta", True).ok
    time.sleep(0.01)
    body = rig.get("/watchlist", q="anthracis").json()
    assert {wl["list_id"]: wl for wl in body["lists"]}["beta"]["enabled"] is True
    assert [e["entry_id"] for e in body["entries"]] == [ANTHRACIS]
    assert body["shared_note"] and "Another Nanometa Live instance" in body["shared_note"]
    assert body["version"] == rig.service.version


def test_each_route_refreshes_from_the_state_file_first(rig):
    service = rig.service
    for route in ROUTES:
        with patch.object(service, "refresh_if_changed",
                          wraps=service.refresh_if_changed) as refresh:
            assert rig.get(route).status_code == 200, route
        assert refresh.call_count == 1, route


def test_the_payload_at_129_entries_is_within_64_kb(rig, capsys):
    """One page of the Bioshield-sized list, with every list of the
    project and the shipped ones."""
    sizes = {name: len(rig.get("/watchlist", **params).content)
             for name, params in (("page 1", {}), ("page 3", {"page": "3"}),
                                  ("last page", {"page": "6"}))}
    sizes["one list (129)"] = len(rig.get(
        "/watchlist/lists/bioshield/entries").content)
    with capsys.disabled():
        print(f"\nwatchlist payload bytes: {sizes}")
    assert max(sizes[k] for k in ("page 1", "page 3", "last page")) <= 64 * 1024


def test_routes_add_nothing_to_the_tick(rig):
    """A real tick calls none of the routes' builders (recording mocks: the
    hub catches Exception, so a patch that raised could not fail this)."""
    names = ["nanometa_live.viewmodels.watchlist.gather_watchlist",
             "nanometa_live.viewmodels.watchlist.list_entries",
             "nanometa_live.viewmodels.watchlist.watchlist_yaml",
             "nanometa_live.viewmodels.watchlist._gather"]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        with patch.object(type(rig.service), "refresh_if_changed") as refresh:
            rig.hub.tick()
            assert rig.service.set_list_enabled("beta", True).ok
            rig.hub.tick()
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)
    assert refresh.call_count == 0


def test_routes_answer_within_200_ms(rig, capsys):
    """Medians of five at 133 entries (the Bioshield-sized list and
    alpha), with a page of entries, a search and the 129-entry list."""
    import os
    timings = {
        "GET /watchlist": lambda: rig.get("/watchlist"),
        "GET /watchlist?q=organismus&page=3": lambda: rig.get(
            "/watchlist", q="organismus", page="3"),
        "GET /watchlist/lists/bioshield/entries": lambda: rig.get(
            "/watchlist/lists/bioshield/entries"),
        "GET /watchlist/download.yaml": lambda: rig.get("/watchlist/download.yaml"),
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
        print(f"\nwatchlist route medians (ms) at load "
              f"{os.getloadavg()[0]:.1f}: {medians}")
    assert max(medians.values()) < 200, medians


def test_a_watchlist_files_problem_names_the_file_never_its_path(rig):
    """A YAML syntax error (PyYAML's mark names the stream by its path) and
    an unreadable file (str(OSError) names the path) in the operator's
    folder: the page, read from another computer, names each file and the
    problem without any path (fix round 1)."""
    import os
    user = rig.project / ".nanometa" / "watchlists"
    user.mkdir(parents=True, exist_ok=True)
    (user / "bad.yaml").write_text("pathogens:\n  - name: [unclosed\n")
    locked = user / "locked.yaml"
    locked.write_text(yaml.safe_dump(BETA))
    locked.chmod(0)
    _get_watchlist_loader().invalidate_cache()
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("this user can read a file with mode 000")
        response = rig.get("/watchlist", client=rig.lan)
    finally:
        locked.chmod(0o644)
    assert response.status_code == 200
    text = response.text
    for path in (rig.project, rig.project.parent, Path.home(), user):
        assert str(path) not in text, path
    problems = {f["file_name"]: f["problem"]
                for f in response.json()["invalid_files"]}
    assert problems["locked.yaml"] == "The file could not be read (PermissionError)."
    assert problems["bad.yaml"].startswith("Invalid YAML syntax: ")
    assert re.search(r"line \d+, column \d+", problems["bad.yaml"])
    assert "/" not in problems["bad.yaml"]
