"""The watchlist routes (plan 4d, Tasks 7 and 8; design decision 10).

``GET /api/v1/watchlist`` (the page: stats, lists, one page of entries,
notes), ``GET /api/v1/watchlist/lists/{list_id}/entries`` (one list) and
``GET /api/v1/watchlist/download.yaml`` (the active entries as a file).
Readable from another computer, as the data pages; each refreshes the
service from its state file first (D2b); never 422 or 500; nothing added
to a hub tick; every route within 200 ms at the Bioshield list's size.

The write routes (Task 8; design decisions 3 to 6): each is one operation
of the watchlist service behind the write guard, 200 ``{version,
sentence}`` or 409 ``{code, title, detail, current}``, never 422 or 500.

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
TULARENSIS = stable_entry_id(263, None, "Francisella tularensis")
INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'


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
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text(INDEX)
        config = default_config()
        config.update({"project_dir": str(project), "data_dir": str(data)})
        self.backend = Backend()
        self.config_service = ConfigService(config, backend=self.backend)
        self.hub = StateHub(self.backend, self.config_service)
        self.app = create_api(self.backend, self.config_service, self.hub,
                              frontend_dist=dist)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        self.lan = TestClient(self.app, base_url=LOCAL, client=LAN_PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie

    @property
    def service(self) -> WatchlistService:
        return get_watchlist_service()

    def get(self, route, client=None, **params):
        return (client or self.client).get(API + route, params=params or None)

    def write(self, method, route, body=None, *, raw=None, client=None):
        kwargs = {"headers": {"Origin": LOCAL}}
        if raw is not None:
            kwargs["content"] = raw
        elif body is not None:
            kwargs["json"] = body
        return (client or self.client).request(method, API + route, **kwargs)

    def state_text(self) -> str:
        return (self.project / ".nanometa" / "watchlist_state.yaml").read_text()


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


# --------------------------------------------------------------------------- #
# The write routes (Task 8)
# --------------------------------------------------------------------------- #

#: (method, route template) of every watchlist write route.
WRITE_ROUTES = {
    ("PUT", "/watchlist/lists/{list_id}"),
    ("DELETE", "/watchlist/lists/{list_id}"),
    ("PUT", "/watchlist/entries/enabled"),
    ("PUT", "/watchlist/entries/{entry_id}"),
    ("POST", "/watchlist/custom"),
    ("DELETE", "/watchlist/custom/{entry_id}"),
    ("POST", "/watchlist/startup-note/dismiss"),
}
#: The job routes (Task 9; ``tests/test_api_watchlist_jobs.py``).
JOB_WRITE_ROUTES = {
    ("POST", "/watchlist/imports"),
    ("POST", "/watchlist/verify"),
    ("POST", "/watchlist/lookup"),
}
FICTIVA = stable_entry_id(999991, None, "Examplea fictiva")
NOT_CHANGED = "Watchlist not changed"


def _concrete(route: str) -> str:
    return (route.replace("{list_id}", "beta")
            .replace("{entry_id}", TULARENSIS))


def _bodies(rig):
    """A body each write route would take."""
    from nanometa_live.core.watchlist.service import entry_values
    service = rig.service
    entry = service.manager.get_all_entries()[service.key_of(TULARENSIS)]
    return {
        ("PUT", "/watchlist/lists/{list_id}"): {"enabled": True},
        ("PUT", "/watchlist/entries/enabled"): {"entry_ids": [TULARENSIS],
                                                "enabled": False},
        ("PUT", "/watchlist/entries/{entry_id}"): {
            "fields": {"alert_threshold": 77}, "opened": entry_values(entry)},
        ("POST", "/watchlist/custom"): {
            "name": "Examplea fictiva", "taxid": 999991,
            "threat_level": "high", "alert_threshold": 5},
    }


def _changed(response, rig):
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"version", "sentence"}
    assert body["version"] == rig.service.version
    return body


def _refusal(response, code):
    assert response.status_code == 409, response.text
    body = response.json()
    assert set(body) == {"code", "title", "detail", "current"}
    assert body["code"] == code, body
    assert body["title"] == NOT_CHANGED
    assert body["detail"].endswith(".")
    return body


def _entry_of(rig, entry_id):
    service = rig.service
    key = service.key_of(entry_id)
    return None if key is None else service.manager.get_all_entries()[key]


def test_a_list_is_switched_on_and_off(rig):
    before = rig.service.version
    body = _changed(rig.write("PUT", "/watchlist/lists/beta", {"enabled": True}), rig)
    assert body["sentence"] == "beta is on."
    assert body["version"] != before
    assert _entry_of(rig, ANTHRACIS) is not None
    assert "beta" in yaml.safe_load(rig.state_text())["enabled_lists"]
    _changed(rig.write("PUT", "/watchlist/lists/beta", {"enabled": False}), rig)
    assert _entry_of(rig, ANTHRACIS) is None
    # Applying a state twice is that state, never a flip.
    _changed(rig.write("PUT", "/watchlist/lists/beta", {"enabled": False}), rig)
    assert _entry_of(rig, ANTHRACIS) is None


def test_a_list_no_folder_holds_is_refused(rig):
    version = rig.service.version
    for on in (True, False):
        body = _refusal(rig.write("PUT", "/watchlist/lists/nope", {"enabled": on}),
                        "unknown_list")
        assert body["detail"] == "No watchlist named nope was found."
    assert rig.service.version == version


def test_entries_are_switched_by_id_or_all_at_once(rig):
    body = _changed(rig.write("PUT", "/watchlist/entries/enabled",
                              {"entry_ids": [TULARENSIS], "enabled": False}), rig)
    assert body["sentence"] == "Francisella tularensis is off."
    assert _entry_of(rig, TULARENSIS).enabled is False
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"all": True, "enabled": False}), rig)
    assert not any(e.enabled for e in rig.service.manager.get_all_entries().values())
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"all": True, "enabled": True}), rig)
    assert all(e.enabled for e in rig.service.manager.get_all_entries().values())
    _refusal(rig.write("PUT", "/watchlist/entries/enabled",
                       {"entry_ids": ["0" * 20], "enabled": True}), "unknown_entry")


def test_an_edit_is_saved(rig):
    from nanometa_live.core.watchlist.service import entry_values
    opened = entry_values(_entry_of(rig, TULARENSIS))
    body = _changed(rig.write("PUT", f"/watchlist/entries/{TULARENSIS}", {
        "fields": {"alert_threshold": 77, "common_name": "tularaemia"},
        "opened": opened}), rig)
    assert body["sentence"] == "Francisella tularensis was saved."
    entry = _entry_of(rig, TULARENSIS)
    assert (entry.alert_threshold, entry.common_name) == (77, "tularaemia")
    assert "77" in rig.state_text()
    refused = _refusal(rig.write("PUT", f"/watchlist/entries/{TULARENSIS}", {
        "fields": {"threat_level": "severe"}, "opened": opened}), "invalid")
    assert "Threat level" in refused["detail"]
    _refusal(rig.write("PUT", f"/watchlist/entries/{'0' * 20}", {
        "fields": {"alert_threshold": 3}, "opened": {}}), "unknown_entry")


def test_an_edit_against_changed_values_is_refused_with_the_current_values(rig):
    """Review Focus 4: the dialog opened with the old values, another page
    saved new ones; the edit is refused, nothing changes, and the answer
    carries the entry as it is now."""
    from nanometa_live.core.watchlist.service import CHANGED_SENTENCE, entry_values
    opened = entry_values(_entry_of(rig, TULARENSIS))
    assert rig.service.update_entry(TULARENSIS, {"alert_threshold": 40}, opened).ok
    version, state = rig.service.version, rig.state_text()
    body = _refusal(rig.write("PUT", f"/watchlist/entries/{TULARENSIS}", {
        "fields": {"alert_threshold": 77}, "opened": opened}),
        "changed_since_opened")
    assert body["detail"] == CHANGED_SENTENCE
    current = body["current"]
    assert current["entry_id"] == TULARENSIS
    assert current["alert_threshold"] == 40
    assert current["name"] == "Francisella tularensis"
    assert rig.service.version == version and rig.state_text() == state
    assert _entry_of(rig, TULARENSIS).alert_threshold == 40
    # Only this refusal carries the entry.
    other = _refusal(rig.write("PUT", "/watchlist/lists/nope", {"enabled": True}),
                     "unknown_list")
    assert other["current"] is None


def test_a_custom_species_is_added_and_removed(rig):
    lookup = {"ncbi": {"taxid": 999991, "sciname": "Examplea fictiva",
                       "commonname": "fiction", "rank": "species",
                       "lineage": ["Bacteria", "Examplea"],
                       "ncbi_link": "https://www.ncbi.nlm.nih.gov/x"},
              "gtdb": None}
    body = _changed(rig.write("POST", "/watchlist/custom", {
        "name": " Examplea fictiva ", "taxid": 999991, "threat_level": "high",
        "alert_threshold": 5, "organism_type": "bacteria",
        "annotation": "zoonotic", "lookup": lookup}), rig)
    assert body["sentence"] == "Added: Examplea fictiva"
    entry = _entry_of(rig, FICTIVA)
    assert (entry.threat_level.value, entry.alert_threshold) == ("high", 5)
    assert entry.annotation == "zoonotic" and entry.validated
    assert entry.api_sciname == "Examplea fictiva"
    assert entry.lineage == ["Bacteria", "Examplea"]
    page = rig.get("/watchlist", q="fictiva").json()["entries"][0]
    assert page["custom"] and page["removable"]
    again = _refusal(rig.write("POST", "/watchlist/custom", {
        "name": "Examplea fictiva", "taxid": 999991, "threat_level": "high",
        "alert_threshold": 5}), "invalid")
    assert "already" in again["detail"]

    body = _changed(rig.write("DELETE", f"/watchlist/custom/{FICTIVA}"), rig)
    assert body["sentence"] == "Removed: Examplea fictiva"
    assert _entry_of(rig, FICTIVA) is None
    _refusal(rig.write("DELETE", f"/watchlist/custom/{FICTIVA}"), "unknown_entry")
    _refusal(rig.write("DELETE", f"/watchlist/custom/{TULARENSIS}"), "not_custom")


def test_dash_and_the_api_record_the_same_lookup_fields(rig):
    """Add custom species with a lookup's result: Dash's callback and
    ``POST /watchlist/custom`` send the service the same fields
    (``lookup_fields``), the taxid taken from the lookup when the form gave
    none."""
    from nanometa_live.app.tabs import watchlist_tab as wt
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    lookup = {"ncbi": {"taxid": 999991, "sciname": "Examplea fictiva",
                       "commonname": None, "rank": "species",
                       "lineage": ["Bacteria"], "ncbi_link": "https://x/1"},
              "gtdb": {"species": "s__Examplea fictiva",
                       "gtdb_taxonomy": "d__Bacteria;s__Examplea fictiva",
                       "gtdb_link": "https://gtdb/x"}}
    service = rig.service
    sent = []
    real = service.add_custom

    def recording(data):
        sent.append({k: v for k, v in data.items() if k != "validation_date"})
        return real(data)

    with patch.object(service, "add_custom", side_effect=recording):
        app = make_callback_app(wt.register_watchlist_callbacks)
        add = get_callback_fn(app, "watchlist-add-feedback.children",
                              input_contains="watchlist-add-btn")
        add(1, "Examplea fictiva", None, None, "high", 5, None, "", lookup)
        _changed(rig.write("DELETE", f"/watchlist/custom/{FICTIVA}"), rig)
        _changed(rig.write("POST", "/watchlist/custom", {
            "name": "Examplea fictiva", "taxid": None, "threat_level": "high",
            "alert_threshold": 5, "organism_type": None, "annotation": "",
            "lookup": lookup}), rig)
    assert len(sent) == 2 and sent[0] == sent[1]
    assert sent[0]["taxid"] == 999991 and sent[0]["validated"] is True
    assert sent[0]["gtdb_taxonomy"] == "d__Bacteria;s__Examplea fictiva"


def test_a_custom_list_is_deleted_and_a_shipped_one_is_not(rig):
    user = rig.project / ".nanometa" / "watchlists"
    path = _write_list(user, "mine", BETA)
    _get_watchlist_loader().invalidate_cache()
    _changed(rig.write("PUT", "/watchlist/lists/mine", {"enabled": True}), rig)
    body = _changed(rig.write("DELETE", "/watchlist/lists/mine"), rig)
    assert body["sentence"] == "Removed: Beta list"
    assert not path.exists()
    assert "mine" not in yaml.safe_load(rig.state_text())["enabled_lists"]
    _refusal(rig.write("DELETE", "/watchlist/lists/alpha"), "builtin_list")
    _refusal(rig.write("DELETE", "/watchlist/lists/mine"), "unknown_list")
    assert (rig.project / "watchlists" / "alpha.yaml").exists()


def test_the_startup_note_is_dismissed(rig):
    from nanometa_live.core.watchlist.service import StartupNote
    rig.service.startup_note = StartupNote(
        source="previous", recovered_from=None,
        sentence="The watchlist state file could not be read.")
    assert rig.get("/watchlist").json()["startup_note"]
    body = _changed(rig.write("POST", "/watchlist/startup-note/dismiss"), rig)
    assert body["sentence"] == "The note was dismissed."
    assert rig.get("/watchlist").json()["startup_note"] is None


def _write_routes(app):
    from fastapi.routing import APIRoute
    found = {}
    for route in app.routes:
        inner = getattr(route, "original_router", None)
        for r in (inner.routes if inner is not None else [route]):
            if isinstance(r, APIRoute) and r.path.startswith(API + "/watchlist"):
                for method in r.methods - {"GET", "HEAD"}:
                    found[(method, r.path[len(API):])] = r
    return found


def test_every_watchlist_write_route_takes_the_guard(rig):
    from nanometa_live.api.write_guard import require_write
    routes = _write_routes(rig.app)
    assert set(routes) == WRITE_ROUTES | JOB_WRITE_ROUTES
    for key, route in routes.items():
        assert any(d.call is require_write
                   for d in route.dependant.dependencies), key
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)   # no cookie
    version, state = rig.service.version, rig.state_text()
    bodies = _bodies(rig)
    for method, route in WRITE_ROUTES | JOB_WRITE_ROUTES:
        r = rig.write(method, _concrete(route), bodies.get((method, route)),
                      client=bare)
        assert r.status_code == 403, (method, route)
        assert set(r.json()) == {"detail", "code", "reload"}
    assert rig.service.version == version and rig.state_text() == state


def test_a_lan_peer_changes_nothing(rig):
    """Another computer, even holding this page's cookie, changes nothing
    (C14)."""
    from nanometa_live.api.write_guard import cookie_name
    rig.lan.cookies.set(cookie_name(PORT), rig.client.cookies[cookie_name(PORT)])
    version, state = rig.service.version, rig.state_text()
    bodies = _bodies(rig)
    for method, route in WRITE_ROUTES | JOB_WRITE_ROUTES:
        r = rig.write(method, _concrete(route), bodies.get((method, route)),
                      client=rig.lan)
        assert r.status_code == 403, (method, route, r.text)
    assert rig.service.version == version and rig.state_text() == state
    assert _entry_of(rig, FICTIVA) is None


def test_a_malformed_body_is_a_refusal_never_422(rig):
    version, state = rig.service.version, rig.state_text()
    raws = (b"not json", b"[1, 2]", b'"text"', b"", b"null", b"{",
            "\xff".encode("latin-1"))
    reading = {r for r in WRITE_ROUTES
               if r[0] != "DELETE" and r[1] != "/watchlist/startup-note/dismiss"}
    for method, route in reading:
        for raw in raws:
            r = rig.write(method, _concrete(route), raw=raw)
            assert r.status_code == 409, (method, route, raw, r.text)
            assert r.json()["code"] == "invalid"
    odd = [
        ("PUT", "/watchlist/lists/beta", {"enabled": "yes"}),
        ("PUT", "/watchlist/lists/beta", {}),
        ("PUT", "/watchlist/entries/enabled", {"entry_ids": TULARENSIS,
                                               "enabled": True}),
        ("PUT", "/watchlist/entries/enabled", {"entry_ids": [5], "enabled": True}),
        ("PUT", "/watchlist/entries/enabled", {"entry_ids": [], "enabled": True}),
        ("PUT", "/watchlist/entries/enabled", {"entry_ids": [TULARENSIS]}),
        ("PUT", "/watchlist/entries/enabled", {"enabled": True}),
        ("PUT", "/watchlist/entries/enabled", {"all": False, "enabled": True}),
        ("PUT", "/watchlist/entries/enabled", {"all": True, "enabled": 1}),
        ("PUT", "/watchlist/entries/enabled", {"all": True, "enabled": True,
                                               "entry_ids": [TULARENSIS]}),
        ("PUT", f"/watchlist/entries/{TULARENSIS}", {"fields": [1], "opened": {}}),
        ("PUT", f"/watchlist/entries/{TULARENSIS}", {"fields": {"x": 1}}),
        ("PUT", f"/watchlist/entries/{TULARENSIS}",
         {"fields": {"alert_threshold": 3}, "opened": "x"}),
        ("POST", "/watchlist/custom", {"taxid": 5, "threat_level": "high",
                                       "alert_threshold": 5}),
        ("POST", "/watchlist/custom", {"name": 5, "threat_level": "high",
                                       "alert_threshold": 5}),
        ("POST", "/watchlist/custom", {"name": "X y", "alert_threshold": 5}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high"}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high",
                                       "alert_threshold": True}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high",
                                       "alert_threshold": 5, "taxid": {"a": 1}}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high",
                                       "alert_threshold": 5, "lookup": "x"}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high",
                                       "alert_threshold": 5,
                                       "lookup": {"ncbi": {"lineage": "Bacteria"}}}),
        ("POST", "/watchlist/custom", {"name": "X y", "threat_level": "high",
                                       "alert_threshold": 5, "annotation": 3}),
    ]
    for method, route, body in odd:
        r = rig.write(method, route, body)
        assert r.status_code == 409, (method, route, body, r.text)
        assert r.json()["code"] == "invalid", (body, r.json())
    assert rig.service.version == version and rig.state_text() == state


def test_an_unsaved_change_answers_with_its_type_only(rig, monkeypatch):
    from nanometa_live.core.watchlist import service as svc
    from nanometa_live.core.watchlist.state_file import StateWriteError
    secret = str(rig.project / ".nanometa" / "watchlist_state.yaml")

    def refuse(*_args, **_kwargs):
        raise StateWriteError(OSError(28, "No space left on device", secret))

    monkeypatch.setattr(svc, "change_state", refuse)
    version = rig.service.version
    body = _refusal(rig.write("PUT", "/watchlist/lists/beta", {"enabled": True}),
                    "not_saved")
    assert re.fullmatch(r"The change was not saved \(\w+\); the watchlist is "
                        r"unchanged\.", body["detail"])
    assert str(rig.project) not in json_text(body)
    assert rig.service.version == version and _entry_of(rig, ANTHRACIS) is None
    # An exception the service did not turn into an outcome is one too.
    monkeypatch.setattr(type(rig.service), "set_list_enabled",
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            RuntimeError(f"cannot write {secret}")))
    body = _refusal(rig.write("PUT", "/watchlist/lists/beta", {"enabled": True}),
                    "not_saved")
    assert body["detail"] == ("The change was not saved (RuntimeError); the "
                              "watchlist is unchanged.")


def json_text(body) -> str:
    import json
    return json.dumps(body)


def test_no_service_is_a_refusal(rig):
    reset_watchlist_service()
    body = _refusal(rig.write("PUT", "/watchlist/lists/beta", {"enabled": True}),
                    "not_saved")
    assert body["detail"] == ("The watchlist service is not running in this "
                              "process; nothing was changed.")
    r = rig.write("POST", "/watchlist/startup-note/dismiss")
    assert r.status_code == 409


def _dash_table(rig, search=""):
    """Dash's Watchlist table and stats, rendered as on the next tab render."""
    from nanometa_live.app.tabs import watchlist_tab as wt
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from tests.test_watchlist_dash_service import _call, _component_text
    app = make_callback_app(wt.register_watchlist_callbacks)
    table = get_callback_fn(app, "watchlist-pathogens-table.children",
                            input_contains="watchlist-search-input")
    stats = get_callback_fn(app, "watchlist-stat-total.children")
    rows, count = _call(wt, table, "watchlist-tab-state",
                        {}, 0, search, None, {}, 1, {})[:2]
    total, active = _call(wt, stats, "watchlist-tab-state", {}, "watchlist", {})[:2]
    return " ".join(_component_text(r) for r in rows), count, (total, active)


def test_a_change_from_v2_is_seen_by_dash(rig):
    text, _count, stats = _dash_table(rig, "anthracis")
    assert "Bacillus anthracis" not in text and stats == ("133", "133")
    _changed(rig.write("PUT", "/watchlist/lists/beta", {"enabled": True}), rig)
    text, count, stats = _dash_table(rig, "anthracis")
    assert "Bacillus anthracis" in text and count == "1"
    assert stats == ("134", "134")
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"all": True, "enabled": False}), rig)
    assert _dash_table(rig)[2] == ("134", "0")


def test_dash_takes_on_a_change_by_another_instance(rig):
    """D2b: the Watchlist tab's renders read the state file's stamp, so a
    change another instance on the project wrote is shown."""
    other = WatchlistService(manager=WatchlistManager())
    other.boot({"project_dir": str(rig.project),
                "data_dir": str(rig.project.parent / "data")})
    assert other.set_list_enabled("beta", True).ok
    service = rig.service
    with patch.object(service, "refresh_if_changed",
                      wraps=service.refresh_if_changed) as refresh:
        text, count, stats = _dash_table(rig, "anthracis")
    assert "Bacillus anthracis" in text and count == "1"
    assert stats == ("134", "134")
    assert refresh.call_count == 2   # the table and the stats


def test_write_routes_answer_within_200_ms(rig, capsys):
    """Medians of five at 133 entries; each call is a real change written
    to the state file."""
    import os
    from nanometa_live.core.watchlist.service import entry_values
    flip = {"on": False}

    def toggle_list():
        flip["on"] = not flip["on"]
        return rig.write("PUT", "/watchlist/lists/beta", {"enabled": flip["on"]})

    def toggle_all():
        flip["on"] = not flip["on"]
        return rig.write("PUT", "/watchlist/entries/enabled",
                         {"all": True, "enabled": flip["on"]})

    threshold = {"n": 10}

    def edit():
        threshold["n"] += 1
        opened = entry_values(_entry_of(rig, TULARENSIS))
        return rig.write("PUT", f"/watchlist/entries/{TULARENSIS}", {
            "fields": {"alert_threshold": threshold["n"]}, "opened": opened})

    def add_and_remove():
        r = rig.write("POST", "/watchlist/custom", {
            "name": "Examplea fictiva", "taxid": 999991,
            "threat_level": "high", "alert_threshold": 5})
        assert r.status_code == 200, r.text
        return rig.write("DELETE", f"/watchlist/custom/{FICTIVA}")

    timings = {"PUT /watchlist/lists/{id}": toggle_list,
               "PUT /watchlist/entries/enabled (all)": toggle_all,
               "PUT /watchlist/entries/{id}": edit,
               "POST + DELETE /watchlist/custom": add_and_remove}
    medians = {}
    for name, call in timings.items():
        assert call().status_code == 200, name   # warm
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            assert call().status_code == 200, name
            samples.append((time.perf_counter() - start) * 1000)
        medians[name] = round(statistics.median(samples), 1)
    with capsys.disabled():
        print(f"\nwatchlist write medians (ms) at load "
              f"{os.getloadavg()[0]:.1f}: {medians}")
    # Two requests in the last one.
    assert max(v for k, v in medians.items() if not k.startswith("POST")) < 200
    assert medians["POST + DELETE /watchlist/custom"] < 400, medians
