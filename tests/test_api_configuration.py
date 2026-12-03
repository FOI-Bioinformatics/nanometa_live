"""The configuration routes (plan 4b, Task 5).

Reads, from this machine only: ``GET /config``, ``/config/presets``,
``/config/path-check`` and ``/config/folders``. Writes, behind 4a's write
guard and versioned: ``PUT /config``, ``POST /config/reset``,
``POST /config/presets``, ``POST /config/presets/{name}/load``,
``DELETE /config/presets/{name}`` and ``PUT /config/offline``. Every answer
is 200 ``{view, notice}``, 409 ``{refusal}`` or ``{stale: {view, message}}``,
404 with a sentence for an unknown preset, or 403 from a guard; never 422
or 500. ``GET /run/status`` carries ``offline`` and ``config.changed``
carries the version.

The configuration service is real (``api/config_service.py``) and keeps its
files under the test's folder; the backend is a stand-in whose status the
test sets. Nothing runs Nextflow.
"""

import json
import os
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'
API = "/api/v1"
READ_SENTENCE = ("The configuration can be read only on the machine running "
                 "Nanometa Live.")
READ_ROUTES = ("/config", "/config/presets", "/config/path-check",
               "/config/folders")
#: (method, path) of each write route.
WRITE_ROUTES = (("PUT", "/config"), ("POST", "/config/reset"),
                ("POST", "/config/presets"),
                ("POST", "/config/presets/{name}/load"),
                ("DELETE", "/config/presets/{name}"),
                ("PUT", "/config/offline"))


class Backend:
    """The backend's status and launched configuration, set by the test."""

    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)

    def transition_in_progress(self):
        return False


def _inputs(root: Path):
    reads = root / "reads"
    reads.mkdir(parents=True, exist_ok=True)
    (reads / "a.fastq").write_text("@r\nACGT\n+\nIIII\n")
    db = root / "db"
    db.mkdir(exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"x")
    return str(reads), str(db)


def _config(root: Path, **extra):
    from nanometa_live.core.config.config_loader import default_config
    reads, db = _inputs(root)
    config = default_config()
    config.update({
        "nanopore_output_directory": reads, "kraken_db": db,
        "sample_handling": "single_sample", "processing_mode": "batch",
        "data_dir": str(root / "data"), "project_dir": "",
        "genome_cache_dir": str(root / "data"), "analysis_name": "Run A",
    })
    config.update(extra)
    return config


class Rig:
    """A real configuration service and hub behind the API, with a client
    on this machine that holds the page's write cookie."""

    def __init__(self, root: Path, **extra):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub

        self.root = root
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text(INDEX)
        self.backend = Backend()
        self.service = ConfigService(_config(root, **extra),
                                     backend=self.backend)
        self.hub = StateHub(self.backend, self.service)
        self.app = create_api(self.backend, self.service, self.hub,
                              frontend_dist=dist)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        assert self.client.get("/v2/").status_code == 200   # the cookie

    def configs_dir(self) -> str:
        from nanometa_live.core.utils.paths import NanometaPaths
        return str(NanometaPaths.from_config(self.service.config()).configs)

    def get(self, route, client=None, **params):
        return (client or self.client).get(API + route, params=params or None)

    def write(self, method, path, body=None, *, raw=None, client=None):
        client = client or self.client
        headers = {"Origin": LOCAL}
        kwargs = {"headers": headers}
        if raw is not None:
            kwargs["content"] = raw
        elif body is not None:
            kwargs["json"] = body
        return client.request(method, API + path, **kwargs)

    def running(self, launched=None):
        self.backend.config = launched or self.service.config()
        self.backend.status = {"running": True}
        self.hub.tick()


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("nanometa_live.app.app._init_offline_mode",
                        lambda *a, **k: None)
    return Rig(tmp_path)


def _fields(view):
    return {f["key"]: f for _title, fields in
            ((g["title"], g["fields"]) for g in view["groups"])
            for f in fields}


def _ok(r):
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["view"] and body["refusal"] is None and body["stale"] is None
    return body


def _refused(r):
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["refusal"] and body["view"] is None and body["stale"] is None
    return body["refusal"]


# --------------------------------------------------------------------------- #
# GET /config
# --------------------------------------------------------------------------- #

def test_get_config_answers_the_view_of_the_current_version(rig):
    body = _ok(rig.get("/config"))
    view = body["view"]
    assert body["notice"] is None
    assert view["version"] == rig.service.version
    assert isinstance(body["epoch"], int)
    fields = _fields(view)
    from nanometa_live.viewmodels.configuration_fields import FIELDS
    assert set(fields) == {spec.key for spec in FIELDS}
    evalue = fields["e_val_cutoff"]
    assert evalue["minimum_exclusive"] is True and evalue["refusal"]
    assert fields["nanopore_output_directory"]["browse"] is True
    assert fields["update_interval_seconds"]["value_text"] == str(
        rig.service.config()["update_interval_seconds"])
    assert fields["sample_name"]["shown_when"] == {
        "key": "sample_handling", "values": ["single_sample"]}
    by_mode = fields["kraken2_enable_incremental"]["by_mode"]
    assert [m["mode"] for m in by_mode] == ["batch", "realtime"]
    assert view["offline"] is False and view["run_pinned"] is False
    assert view["derived_results_folder"]


def test_groups_say_which_are_advanced_and_carry_dashs_notes(rig):
    """Which groups the page draws collapsed, and the sentence and tooltip
    Dash draws with a group, are the registry's: the page decides none of
    them (plan 4b Task 7)."""
    from nanometa_live.viewmodels import configuration_fields as cf
    from nanometa_live.viewmodels import configuration_groups as cg
    groups = _ok(rig.get("/config"))["view"]["groups"]
    assert [g["title"] for g in groups] == list(cf.GROUPS)
    advanced = [g["title"] for g in groups if g["advanced"]]
    assert advanced == list(cg.ADVANCED_GROUPS)
    assert cf.ESSENTIAL not in advanced and cf.CONFIRMATION not in advanced
    by_title = {g["title"]: g for g in groups}
    assert by_title[cf.CONFIRMATION]["note"] == cg.CONFIRMATION_NOTE
    assert by_title[cf.CONFIRMATION]["tooltip"] == cg.CONFIRMATION_TOOLTIP
    assert by_title[cf.PIPELINE_SOURCE]["note"] == cg.PIPELINE_SOURCE_NOTE
    assert by_title[cf.READ_FILTERING]["note"] == (
        cg.READ_FILTERING_LEAD + cg.READ_FILTERING_NOTE)
    assert by_title[cf.ESSENTIAL]["note"] is None
    assert by_title[cf.ESSENTIAL]["tooltip"] is None


def test_the_view_shows_values_applied_during_a_run(rig):
    """The view is the service's configuration, not the launched one: a
    value applied during a run shows, with the pinned note."""
    rig.running()
    applied = _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"min_reads_for_validation": "17"}}))
    assert applied["notice"]["title"] == "Changes Applied (run in progress)"
    view = _ok(rig.get("/config"))["view"]
    assert _fields(view)["min_reads_for_validation"]["value_text"] == "17"
    assert view["run_pinned"] is True and view["pinned_note"]


# --------------------------------------------------------------------------- #
# PUT /config
# --------------------------------------------------------------------------- #

def test_put_config_applies_and_answers_the_view_and_notice(rig):
    before = rig.service.version
    body = _ok(rig.write("PUT", "/config", {
        "version": before, "values": {"update_interval_seconds": " 45 "}}))
    assert body["notice"] == {
        "title": "Changes Applied",
        "message": "Configuration changes have been applied. Analysis name: "
                   "Run A", "level": "success"}
    assert body["view"]["version"] == rig.service.version != before
    assert rig.service.config()["update_interval_seconds"] == 45
    assert _fields(body["view"])["update_interval_seconds"]["value_text"] == "45"


def test_a_refused_apply_is_409_naming_each_field_and_changes_nothing(rig):
    before, version = rig.service.config(), rig.service.version
    refusal = _refused(rig.write("PUT", "/config", {
        "version": version,
        "values": {"update_interval_seconds": "abc", "gui_port": "1"}}))
    assert refusal["title"] == "Validation Error"
    assert refusal["level"] == "danger"
    assert set(refusal["fields"]) == {"update_interval_seconds", "gui_port"}
    assert refusal["fields"]["gui_port"].startswith("Dashboard Port")
    assert rig.service.config() == before and rig.service.version == version


def test_a_stale_version_is_409_with_the_current_view(rig):
    old = rig.service.version
    _ok(rig.write("PUT", "/config", {
        "version": old, "values": {"update_interval_seconds": "45"}}))
    held = rig.service.config()
    r = rig.write("PUT", "/config", {
        "version": old, "values": {"update_interval_seconds": "60"}})
    assert r.status_code == 409
    body = r.json()
    assert body["refusal"] is None and body["view"] is None
    from nanometa_live.api.config_service import STALE_MESSAGE
    assert body["stale"]["message"] == STALE_MESSAGE
    assert body["stale"]["view"]["version"] == rig.service.version
    assert _fields(body["stale"]["view"])["update_interval_seconds"][
        "value_text"] == "45"
    assert rig.service.config() == held


# --------------------------------------------------------------------------- #
# POST /config/reset
# --------------------------------------------------------------------------- #

def test_reset_answers_the_defaults_and_a_stale_reset_is_409(rig):
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"update_interval_seconds": "45"}}))
    stale = rig.write("POST", "/config/reset", {"version": "old-0"})
    assert stale.status_code == 409 and stale.json()["stale"]
    body = _ok(rig.write("POST", "/config/reset",
                         {"version": rig.service.version}))
    assert body["notice"]["title"] == "Configuration Reset"
    from nanometa_live.core.config.config_loader import default_config
    assert rig.service.config()["update_interval_seconds"] == \
        default_config()["update_interval_seconds"]


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #

def test_presets_are_saved_listed_loaded_and_deleted_by_name(rig):
    assert rig.get("/config/presets").json() == {"presets": [], "error": None}
    saved = _ok(rig.write("POST", "/config/presets", {"name": "My run"}))
    assert saved["notice"]["title"] == "Configuration Saved"
    assert saved["view"]["version"] == rig.service.version
    listed = rig.get("/config/presets").json()["presets"]
    assert [(p["name"], p["label"], p["deletable"]) for p in listed] == [
        ("My run", "My run", True)]
    assert len(listed[0]["saved_at"]) == 19
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"update_interval_seconds": "45"}}))
    names = [p["name"] for p in rig.get("/config/presets").json()["presets"]]
    assert set(names) == {"My run", "last-session"}
    auto = next(p for p in rig.get("/config/presets").json()["presets"]
                if p["name"] == "last-session")
    assert (auto["label"], auto["deletable"]) == (
        "Last Session (auto-saved)", False)
    loaded = _ok(rig.write("POST", "/config/presets/My%20run/load",
                           {"version": rig.service.version}))
    assert loaded["notice"]["title"] == "Configuration Loaded"
    assert rig.service.config()["update_interval_seconds"] != 45
    stale = rig.write("POST", "/config/presets/My%20run/load",
                      {"version": "old-0"})
    assert stale.status_code == 409 and stale.json()["stale"]
    deleted = _ok(rig.write("DELETE", "/config/presets/My%20run"))
    assert deleted["notice"]["title"] == "Configuration Deleted"
    refused = _refused(rig.write("DELETE", "/config/presets/last-session"))
    assert refused["title"] == "Cannot Delete"
    assert _refused(rig.write("POST", "/config/presets",
                              {"name": "last-session"}))["message"]
    assert [p["name"] for p in rig.get("/config/presets").json()[
        "presets"]] == ["last-session"]


def test_an_unknown_preset_is_404_and_reads_no_file(rig):
    _ok(rig.write("POST", "/config/presets", {"name": "kept"}))
    from nanometa_live.core.config.config_loader import ConfigLoader
    real_open = open
    opened = []

    def recording_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    with patch.object(ConfigLoader, "load_config") as load, \
         patch.object(ConfigLoader, "delete_config") as delete, \
         patch("builtins.open", recording_open):
        for name in ("nope", "kept.yaml", "..%2Fkept", "%2E%2E", "Kept",
                     ".kept", "kept%00"):
            for method, path, body in (
                    ("POST", f"/config/presets/{name}/load",
                     {"version": rig.service.version}),
                    ("DELETE", f"/config/presets/{name}", None)):
                r = rig.write(method, path, body)
                assert r.status_code == 404, (method, name, r.text)
                if "%2F" not in name:
                    # An encoded slash matches no route; the router's 404.
                    assert r.json()["detail"].startswith(
                        "No saved configuration is named"), r.text
        # An unknown name is 404 whatever version the body carries.
        assert rig.write("POST", "/config/presets/nope/load",
                         {"version": "old-0"}).status_code == 404
    assert load.call_count == 0 and delete.call_count == 0
    assert not [p for p in opened if p.endswith(".yaml")], opened
    assert os.path.exists(os.path.join(rig.configs_dir(), "kept.yaml"))


# --------------------------------------------------------------------------- #
# PUT /config/offline and GET /run/status
# --------------------------------------------------------------------------- #

def test_the_offline_switch_and_run_status_carries_the_offline_mode(rig):
    assert rig.get("/run/status").json()["offline"] is False
    body = _ok(rig.write("PUT", "/config/offline", {"offline": True}))
    assert body["notice"]["title"] == "Offline mode enabled"
    assert body["view"]["offline"] is True
    assert rig.get("/run/status").json()["offline"] is True
    same = _ok(rig.write("PUT", "/config/offline", {"offline": True}))
    assert same["notice"] is None
    refused = _refused(rig.write("PUT", "/config/offline", {"offline": "yes"}))
    assert refused["message"]
    assert rig.service.config()["offline_mode"] is True


def test_run_status_carries_the_offline_mode(rig):
    assert rig.get("/run/status").json()["offline"] is False
    rig.service.set_offline(True)
    assert rig.get("/run/status").json()["offline"] is True
    from nanometa_live.api.models import RunStatusResponse
    assert "offline" in RunStatusResponse.model_fields


# --------------------------------------------------------------------------- #
# GET /config/path-check
# --------------------------------------------------------------------------- #

def test_path_check_answers_the_fields_sentence(rig, tmp_path):
    reads = rig.service.config()["nanopore_output_directory"]
    r = rig.get("/config/path-check", field="nanopore_output_directory",
                text=reads)
    assert r.status_code == 200
    assert r.json() == {"field": "nanopore_output_directory",
                        "feedback": {"level": "ok",
                                     "sentence": "Directory found."}}
    missing = rig.get("/config/path-check", field="kraken_db",
                      text=str(tmp_path / "nowhere")).json()
    assert missing["feedback"]["sentence"] == "Directory does not exist."
    empty_db = tmp_path / "empty_db"
    empty_db.mkdir()
    partial = rig.get("/config/path-check", field="kraken_db",
                      text=str(empty_db)).json()["feedback"]
    assert partial["sentence"].startswith("Missing database files: ")
    for params in ({}, {"field": "nope", "text": "/x"},
                   {"field": "kraken_db"}, {"text": "/x"}):
        r = rig.get("/config/path-check", **params)
        assert r.status_code == 200, params
        assert r.json()["feedback"] is None


# --------------------------------------------------------------------------- #
# GET /config/folders
# --------------------------------------------------------------------------- #

def test_the_folder_listing_is_bounded_and_lists_directories_only(rig, tmp_path):
    from nanometa_live.viewmodels.configuration_folders import FOLDER_LIMIT
    top = tmp_path / "browse"
    top.mkdir()
    names = [f"d{i:04d}" for i in range(FOLDER_LIMIT + 20)]
    for name in names:
        (top / name).mkdir()
    (top / ".hidden").mkdir()
    (top / "file.txt").write_text("x")
    target = tmp_path / "elsewhere"
    target.mkdir()
    (top / "d_link").symlink_to(target)
    (top / "dangling").symlink_to(tmp_path / "gone")
    body = rig.get("/config/folders", path=str(top)).json()
    assert body["path"] == str(top) and body["error"] is None
    assert body["parent"] == str(tmp_path)
    listed = [f["name"] for f in body["folders"]]
    assert len(listed) == FOLDER_LIMIT
    assert listed == sorted(listed, key=lambda n: (n.casefold(), n))
    assert ".hidden" not in listed and "file.txt" not in listed
    assert "dangling" not in listed
    assert all(f["path"] == os.path.join(str(top), f["name"])
               for f in body["folders"])
    total = len(names) + 1                                   # with d_link
    assert body["more"] == (f"{total - FOLDER_LIMIT} more folders are not "
                            "listed; type a path to open one.")
    small = tmp_path / "small"
    small.mkdir()
    (small / "b").mkdir()
    (small / "a_link").symlink_to(target)
    listed = rig.get("/config/folders", path=str(small)).json()
    assert [(f["name"], f["link"]) for f in listed["folders"]] == [
        ("a_link", True), ("b", False)]
    assert listed["more"] is None
    # A file, a missing path and an unreadable folder are sentences.
    for path, sentence in (
            (top / "file.txt", "Path is not a directory."),
            (tmp_path / "nowhere", "Directory does not exist.")):
        r = rig.get("/config/folders", path=str(path))
        assert r.status_code == 200
        assert (r.json()["error"], r.json()["folders"]) == (sentence, [])
    locked = tmp_path / "locked"
    locked.mkdir()
    os.chmod(locked, 0)
    try:
        if not os.access(locked, os.R_OK):
            body = rig.get("/config/folders", path=str(locked)).json()
            assert body["error"] == ("Permission denied. Cannot access this "
                                     "directory.")
    finally:
        os.chmod(locked, 0o755)


def test_the_folder_listing_starts_at_the_fields_value_or_home(rig, monkeypatch,
                                                               tmp_path):
    reads = rig.service.config()["nanopore_output_directory"]
    body = rig.get("/config/folders", field="nanopore_output_directory").json()
    assert body["path"] == reads
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for params in ({}, {"field": "nope"}, {"field": "results_dir_override"}):
        assert rig.get("/config/folders", **params).json()["path"] == str(home)


# --------------------------------------------------------------------------- #
# Open Results (C13)
# --------------------------------------------------------------------------- #

def test_open_results_is_refused_during_a_run(rig, tmp_path):
    """Open Results (``view_folder``) is refused while a run is active, and
    the configuration route keeps showing the run's folder; once the run
    has ended it moves every reader of the configuration, the route and
    ``config.changed`` included."""
    from nanometa_live.api.config_service import RUN_ACTIVE_MESSAGE
    other = tmp_path / "other_results"
    other.mkdir()
    rig.running()
    run_folder = rig.hub.snapshot().results_dir
    before = _ok(rig.get("/config"))["view"]
    result = rig.service.view_folder(str(other))
    assert not result.ok and result.refusal.message == RUN_ACTIVE_MESSAGE
    assert [e for e in rig.hub.tick() if e.type == "config.changed"] == []
    assert _ok(rig.get("/config"))["view"] == before
    assert rig.hub.snapshot().results_dir == run_folder != str(other)
    rig.backend.status = {"running": False}
    rig.hub.tick()
    assert rig.service.view_folder(str(other)).ok
    events = [e for e in rig.hub.tick() if e.type == "config.changed"]
    assert events and events[0].data["version"] == rig.service.version
    assert rig.hub.snapshot().results_dir == str(other)
    assert _ok(rig.get("/config"))["view"]["version"] == rig.service.version


# --------------------------------------------------------------------------- #
# Guards
# --------------------------------------------------------------------------- #

def test_the_configuration_is_not_readable_from_another_machine(rig):
    """Review Focus 5: a page from another machine gets 403 for every
    loopback-only read, and no path leaves the machine."""
    lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
    reads = rig.service.config()["nanopore_output_directory"]
    for route in READ_ROUTES:
        r = lan.get(API + route, params={"field": "nanopore_output_directory",
                                         "text": reads, "path": reads})
        assert r.status_code == 403, route
        assert r.json() == {"detail": READ_SENTENCE, "code": "loopback",
                            "reload": False}, route
        assert str(rig.root) not in r.text
    # A loopback peer that names another host (DNS rebinding) is refused too.
    rebound = TestClient(rig.app, base_url="http://evil.example:8050",
                         client=PEER)
    for route in READ_ROUTES:
        r = rebound.get(API + route)
        assert r.status_code == 403 and r.json()["detail"] == READ_SENTENCE
    # Other reads still answer anyone.
    assert lan.get(API + "/health").status_code == 200


def _guarded_by(route, dependency):
    return any(d.call is dependency for d in route.dependant.dependencies)


def test_every_write_route_takes_the_guard(rig):
    """4a's fence, extended: each configuration write takes require_write
    and each configuration read the loopback check; a write without the
    page's cookie or from another machine is 403 and changes nothing."""
    from fastapi.routing import APIRoute

    from nanometa_live.api.write_guard import require_local_read, require_write

    routes = {}
    for r in rig.app.routes:
        inner = getattr(r, "original_router", None)
        for route in (inner.routes if inner is not None else [r]):
            if isinstance(route, APIRoute) and route.path.startswith(
                    API + "/config"):
                for method in route.methods:
                    routes[(method, route.path[len(API):])] = route
    assert set(routes) == set(WRITE_ROUTES) | {("GET", p) for p in READ_ROUTES}
    for key in WRITE_ROUTES:
        assert _guarded_by(routes[key], require_write), key
    for path in READ_ROUTES:
        route = routes[("GET", path)]
        assert _guarded_by(route, require_local_read), path
        assert not _guarded_by(route, require_write), path
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)
    lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
    before, version = rig.service.config(), rig.service.version
    bodies = {"/config": {"version": version,
                          "values": {"update_interval_seconds": "45"}},
              "/config/reset": {"version": version},
              "/config/presets": {"name": "x"},
              "/config/offline": {"offline": True}}
    for method, path in WRITE_ROUTES:
        concrete = path.replace("{name}", "last-session")
        body = bodies.get(path, {"version": version})
        for client in (bare, lan):
            r = rig.write(method, concrete, body, client=client)
            assert r.status_code == 403, (method, path)
            assert set(r.json()) == {"detail", "code", "reload"}
    assert rig.service.config() == before and rig.service.version == version
    assert not os.path.exists(os.path.join(rig.configs_dir(), "x.yaml"))


def test_a_malformed_body_is_a_refusal_never_422(rig):
    # An Apply writes last-session.yaml, so its Load and Delete reach the
    # body rather than the 404 of a name that is not listed.
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"update_interval_seconds": "45"}}))
    version = rig.service.version
    raws = (b"not json", b"[1, 2]", b'"text"', b"", b"null", b"{",
            "\xff".encode("latin-1"))
    for method, path in WRITE_ROUTES:
        concrete = path.replace("{name}", "last-session")
        for raw in raws:
            r = rig.write(method, concrete, raw=raw)
            assert r.status_code not in (422, 500), (method, path, raw)
            if path == "/config/presets/{name}" and method == "DELETE":
                continue          # Delete reads no body
            assert r.status_code == 409, (method, path, raw, r.text)
    odd = [
        ("PUT", "/config", {"version": version, "values": [1]}),
        ("PUT", "/config", {"version": version, "values": "x"}),
        ("PUT", "/config", {"version": 3, "values": {}}),
        ("PUT", "/config", {"values": {"update_interval_seconds": "45"}}),
        ("PUT", "/config", {"version": version,
                            "values": {"update_interval_seconds": {"a": 1},
                                       "gui_port": 10 ** 400}}),
        ("POST", "/config/reset", {"version": None}),
        ("POST", "/config/presets", {"name": 5}),
        ("POST", "/config/presets", {"name": "..."}),
        ("POST", "/config/presets", {}),
        ("PUT", "/config/offline", {"offline": None}),
        ("PUT", "/config/offline", {}),
        ("POST", "/config/presets/last-session/load", {"version": [version]}),
    ]
    for method, path, body in odd:
        r = rig.write(method, path, body)
        assert r.status_code == 409, (method, path, body, r.text)
        answer = r.json()
        assert answer["refusal"] or answer["stale"], (path, body)
    assert rig.service.version == version
    # The reads never answer 422 either.
    for params in ({"field": ["a", "b"]}, {"path": "\x00"},
                   {"text": "x" * 5000, "field": "kraken_db"}):
        for route in ("/config/path-check", "/config/folders"):
            r = rig.client.get(API + route, params=params)
            assert r.status_code == 200, (route, params, r.text)


def test_an_unexpected_failure_is_a_refusal_naming_its_type(rig, caplog):
    with patch("nanometa_live.api.configuration.gather_configuration",
               side_effect=RuntimeError("secret /path/inside")):
        for _ in range(2):
            r = rig.get("/config")
            refusal = _refused(r)
            assert "RuntimeError" in refusal["message"]
            assert "/path/inside" not in r.text
        r = rig.write("PUT", "/config", {"version": rig.service.version,
                                         "values": {}})
        assert r.status_code == 409 and "RuntimeError" in r.text
    logged = [r for r in caplog.records if "secret /path/inside" in r.getMessage()]
    assert len(logged) == 1


# --------------------------------------------------------------------------- #
# Cost
# --------------------------------------------------------------------------- #

def _median_ms(call, n=5):
    call()
    times = []
    for _ in range(n):
        t = time.perf_counter()
        r = call()
        times.append((time.perf_counter() - t) * 1000)
        assert r.status_code in (200, 409), r.text
    return statistics.median(times)


def test_the_routes_answer_within_200_ms(rig, tmp_path, capsys):
    """Every route within 200 ms with 100 presets saved and an input folder
    of 96 barcode folders, and GET /config on a flat folder of 3,000 files.
    Medians of five; the load average is printed beside them."""
    barcodes = tmp_path / "barcoded"
    for i in range(1, 97):
        folder = barcodes / f"barcode{i:02d}"
        folder.mkdir(parents=True)
        for j in range(20):
            (folder / f"chunk{j}.fastq.gz").write_bytes(b"x")
    flat = tmp_path / "flat"
    flat.mkdir()
    for j in range(3000):
        (flat / f"read{j:04d}.fastq").write_bytes(b"x")
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"nanopore_output_directory": str(barcodes),
                   "sample_handling": "by_barcode"}}))
    for i in range(100):
        assert rig.service.save_preset(f"preset {i:03d}").ok
    timings = {
        "GET /config (96 barcodes)": lambda: rig.get("/config"),
        "PUT /config": lambda: rig.write("PUT", "/config", {
            "version": rig.service.version,
            "values": {"update_interval_seconds": "40"}}),
        "POST /config/reset (stale)": lambda: rig.write(
            "POST", "/config/reset", {"version": "old-0"}),
        "GET /config/presets (100)": lambda: rig.get("/config/presets"),
        "POST /config/presets": lambda: rig.write(
            "POST", "/config/presets", {"name": "timed"}),
        "POST load": lambda: rig.write(
            "POST", "/config/presets/preset%20050/load",
            {"version": rig.service.version}),
        "PUT /config/offline": lambda: rig.write(
            "PUT", "/config/offline", {"offline": False}),
        "GET path-check": lambda: rig.get(
            "/config/path-check", field="nanopore_output_directory",
            text=str(barcodes)),
        "GET folders (96)": lambda: rig.get("/config/folders",
                                            path=str(barcodes)),
    }
    measured = {name: _median_ms(call) for name, call in timings.items()}
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"nanopore_output_directory": str(flat),
                   "sample_handling": "per_file"}}))
    measured["GET /config (3,000 files)"] = _median_ms(
        lambda: rig.get("/config"))
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: " + ", ".join(
            f"{k} {v:.1f} ms" for k, v in measured.items()))
    assert all(v < 200 for v in measured.values()), measured


def test_routes_add_nothing_to_the_tick(rig):
    """A real tick calls none of the routes' builders (recording mocks: the
    hub catches Exception, so a patch that raised could not fail this)."""
    names = ["nanometa_live.api.configuration.gather_configuration",
             "nanometa_live.api.configuration.path_check",
             "nanometa_live.api.configuration.list_folders",
             "nanometa_live.viewmodels.configuration.gather_configuration",
             "nanometa_live.viewmodels.configuration.form_values",
             "nanometa_live.viewmodels.configuration.sample_handling_autodetect",
             "nanometa_live.viewmodels.configuration.negative_control_options"]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    try:
        with patch.object(type(rig.service), "presets") as presets:
            rig.hub.tick()
            rig.service.apply({"update_interval_seconds": "40"},
                              rig.service.version)
            rig.hub.tick()
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)
    assert presets.call_count == 0


# --------------------------------------------------------------------------- #
# config.changed
# --------------------------------------------------------------------------- #

def test_config_changed_carries_the_version(rig):
    first = [e for e in rig.hub.tick() if e.type == "config.changed"]
    assert first[0].data == {"epoch": rig.hub.snapshot().epoch,
                             "version": rig.service.version,
                             "watchlist_version": ""}
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"update_interval_seconds": "45"}}))
    events = [e for e in rig.hub.tick() if e.type == "config.changed"]
    assert len(events) == 1
    assert events[0].data == {"epoch": rig.hub.snapshot().epoch,
                              "version": rig.service.version,
                              "watchlist_version": ""}
    assert json.loads(json.dumps(events[0].data)) == events[0].data


# --------------------------------------------------------------------------- #
# Fix round 1
# --------------------------------------------------------------------------- #

BAD = "bad\udcff"          # a name that is not valid UTF-8, as os gives it


def test_odd_file_names_never_break_an_answer(rig, tmp_path, monkeypatch):
    """I1. On a Linux field machine a folder name that is not valid UTF-8
    reaches Python with a lone surrogate. It is left out of the folder
    listing (and counted), the saved configurations and the negative-control
    options; a path text the answer echoes is escaped, never a 500."""
    from nanometa_live.core.utils import auto_detect
    real_scandir = os.scandir
    real_subdirs = auto_detect.find_sample_subdirs

    class Renamed:
        def __init__(self, entry):
            self._entry = entry
            self.name = BAD if entry.name == "bad" else (
                BAD + ".yaml" if entry.name == "bad.yaml" else entry.name)
            self.path = entry.path

        def __getattr__(self, attr):
            return getattr(self._entry, attr)

    class Scan:
        def __init__(self, path):
            self._it = real_scandir(path)

        def __enter__(self):
            return (Renamed(e) for e in self._it)

        def __exit__(self, *exc):
            self._it.close()

        def __iter__(self):
            return (Renamed(e) for e in self._it)

    def subdirs(folder):
        return [d.with_name(BAD) if d.name == "bad" else d
                for d in real_subdirs(folder)]

    browse = tmp_path / "browse"
    (browse / "good").mkdir(parents=True)
    (browse / "bad").mkdir()
    barcodes = tmp_path / "barcoded"
    for name in ("barcode01", "bad"):
        (barcodes / name).mkdir(parents=True)
        (barcodes / name / "r.fastq").write_text("@r\nA\n+\nI\n")
    _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"nanopore_output_directory": str(barcodes),
                   "sample_handling": "by_barcode"}}))
    rig.service.save_preset("bad")
    monkeypatch.setattr(os, "scandir", Scan)
    monkeypatch.setattr(auto_detect, "find_sample_subdirs", subdirs)
    from nanometa_live.viewmodels.configuration import clear_configuration_memo
    clear_configuration_memo()

    listing = rig.get("/config/folders", path=str(browse))
    assert listing.status_code == 200, listing.text
    assert [f["name"] for f in listing.json()["folders"]] == ["good"]
    assert listing.json()["more"] == ("1 folder whose name is not valid text "
                                      "is not listed.")
    presets = rig.get("/config/presets")
    assert presets.status_code == 200, presets.text
    assert "bad" not in json.dumps(presets.json())
    view = rig.get("/config")
    assert view.status_code == 200, view.text
    options = _fields(view.json()["view"])["negative_control_samples"]["options"]
    assert [o["value"] for o in options] == ["barcode01"]
    monkeypatch.undo()

    # A configured path that holds a surrogate is escaped in the answer.
    held = dict(rig.service.config(), results_dir_override="/odd/" + BAD)
    rig.service.adopt_launch(held)
    r = rig.get("/config")
    assert r.status_code == 200, r.text
    assert _fields(r.json()["view"])["results_dir_override"]["value_text"] == \
        "/odd/" + BAD
    raw = ('{"version": "%s", "values": {"kraken_db": "/odd/\\udcff"}}'
           % rig.service.version).encode()
    r = rig.write("PUT", "/config", raw=raw)
    assert r.status_code == 409, r.text
    assert r.json()["refusal"]["fields"]["kraken_db"]


def test_the_source_is_named(rig):
    """I2. The service names where its configuration came from: the boot
    file, a loaded preset, the defaults after a Reset; Apply keeps it."""
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.viewmodels.configuration import DEFAULT_SOURCE_NAME
    assert _ok(rig.get("/config"))["view"]["source_name"] == DEFAULT_SOURCE_NAME
    named = ConfigService({"analysis_name": "x"}, source_name="site.yaml")
    assert named.held()[2] == "site.yaml"
    rig.service._source = "site.yaml"
    assert _ok(rig.get("/config"))["view"]["source_name"] == "site.yaml"
    applied = _ok(rig.write("PUT", "/config", {
        "version": rig.service.version,
        "values": {"update_interval_seconds": "45"}}))
    assert applied["view"]["source_name"] == "site.yaml"
    _ok(rig.write("POST", "/config/presets", {"name": "Field A"}))
    loaded = _ok(rig.write("POST", "/config/presets/Field%20A/load",
                           {"version": rig.service.version}))
    assert loaded["view"]["source_name"] == "Field A"
    assert _ok(rig.get("/config"))["view"]["source_name"] == "Field A"
    reset = _ok(rig.write("POST", "/config/reset",
                          {"version": rig.service.version}))
    assert reset["view"]["source_name"] == DEFAULT_SOURCE_NAME


def test_the_boot_file_name_reaches_the_service(tmp_path, sample_config):
    """I2. ``--config`` names the boot source: the entry point passes the
    file's name through ``serve`` to the service."""
    from unittest.mock import MagicMock

    from nanometa_live.api.config_service import (
        get_config_service, set_config_service)
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.app import __main__ as entry
    with patch("nanometa_live.api.server.serve") as serve, \
            patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(MagicMock(), host="127.0.0.1", port=8050,
                          debug=False, backend_manager=MagicMock(), config={},
                          source_name="site.yaml")
    assert serve.call_args.kwargs["source_name"] == "site.yaml"
    import dash
    try:
        build_asgi_app(dash.Dash(__name__), MagicMock(), sample_config,
                       source_name="site.yaml")
        assert get_config_service().held()[2] == "site.yaml"
    finally:
        set_config_service(None)
    from nanometa_live.app.__main__ import boot_source_name
    assert boot_source_name("/etc/nanometa/site.yaml") == "site.yaml"
    assert boot_source_name(None) is None


def test_a_change_made_but_not_shown_is_a_warning(rig):
    """M1: an Apply that was made but whose view could not be built is not
    titled as an error."""
    with patch("nanometa_live.api.configuration.gather_configuration",
               side_effect=RuntimeError("boom")):
        r = rig.write("PUT", "/config", {"version": rig.service.version,
                                         "values": {"update_interval_seconds": "45"}})
    refusal = _refused(r)
    assert (refusal["title"], refusal["level"]) == ("Applied, not shown", "warning")
    assert rig.service.config()["update_interval_seconds"] == 45


def test_a_nul_in_a_path_is_refused_up_front(rig):
    """M3: a NUL in a typed path is not a path."""
    from nanometa_live.viewmodels.configuration import PATH_NOT_VALID, path_check
    for key in ("nanopore_output_directory", "kraken_db", "results_dir_override",
                "pipeline_local_path"):
        check = path_check(key, "/data/x\x00y")
        assert (check.level, check.sentence) == ("danger", PATH_NOT_VALID), key
        r = rig.get("/config/path-check", field=key, text="/data/x\x00y")
        assert r.json()["feedback"]["sentence"] == PATH_NOT_VALID, key


def test_a_presets_failure_is_a_sentence_never_a_500(rig):
    """M4: a failure outside the listing's own OSError handling (a malformed
    data_dir in NanometaPaths) is the listing's error sentence."""
    with patch.object(type(rig.service), "_configs_dir",
                      side_effect=ValueError("bad data_dir")):
        r = rig.get("/config/presets")
    assert r.status_code == 200, r.text
    assert r.json() == {"presets": [], "error": (
        "The saved configurations could not be listed: ValueError.")}
    assert rig.get("/config/presets").json()["error"] is None
