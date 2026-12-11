"""Watchlist import, Verify Taxonomy IDs and the species lookup as jobs
(plan 4d, Task 9; design decisions 2b, 3 and 10).

- ``POST /api/v1/watchlist/imports?name=&replace=``: the YAML is the
  request body (at most 5,242,880 bytes); the name is sanitised as Dash
  sanitises it, a built-in name is refused, an existing file of the
  operator's is offered for replacement; the job stages the file under
  ``.pending/``, validates it, copies it and switches it on through the
  watchlist service. The staged file is removed on every end.
- ``POST /api/v1/watchlist/verify``: a cancellable job that checks a copy
  of the entries against the patched NCBI/GTDB clients and applies the
  results in one ``apply_verification`` at the end; one at a time.
- ``POST /api/v1/watchlist/lookup`` and ``GET /watchlist/lookups/{job_id}``:
  the lookup's candidates are read from this machine only.

The watchlist service is real and its project is the test's folder; the
taxonomy clients are patched, so no test reaches the network.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from nanometa_live.core.taxonomy.taxonomy_api import GTDBResult, NCBIResult
from nanometa_live.core.watchlist.service import (
    get_watchlist_service,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.watchlist_manager import reset_watchlist_manager
from nanometa_live.viewmodels import watchlist as vw
from tests.test_api_watchlist import (  # noqa: F401 -- the fixture
    API, LAN_PEER, LOCAL, PEER, PORT, TULARENSIS, rig)

pytestmark = pytest.mark.unit

GAMMA = {
    "version": "2.0",
    "metadata": {"name": "Gamma list"},
    "pathogens": [
        {"name": "Yersinia pestis", "taxid_ncbi": 632,
         "threat_level": "critical", "alert_threshold": 5},
        {"name": "Nameless organism", "threat_level": "low"},
    ],
}
GAMMA_2 = {
    "version": "2.0",
    "metadata": {"name": "Gamma list, second edition"},
    "pathogens": [
        {"name": "Brucella melitensis", "taxid_ncbi": 29459,
         "threat_level": "high", "alert_threshold": 5},
    ],
}
TOO_LARGE = 5_242_880


def _yaml(doc) -> bytes:
    return yaml.safe_dump(doc).encode("utf-8")


def _import(rig, name, body, *, replace=None, client=None):
    params = {"name": name}
    if replace is not None:
        params["replace"] = replace
    return (client or rig.client).post(
        API + "/watchlist/imports", params=params, content=body,
        headers={"Origin": LOCAL, "Content-Type": "application/x-yaml"})


def _wait(rig, job_id, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = rig.client.get(f"{API}/jobs/{job_id}").json()
        if view["state"] not in ("queued", "running"):
            return view
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not end")


def _started(response, kind):
    assert response.status_code == 202, response.text
    body = response.json()
    assert set(body) == {"job"}
    job = body["job"]
    assert job["kind"] == kind
    return job


def _refused(response, code):
    assert response.status_code == 409, response.text
    body = response.json()
    assert set(body) == {"code", "title", "detail"}
    assert body["code"] == code, body
    assert body["detail"].endswith((".", "?")), body
    return body


def _user_dir(rig) -> Path:
    from nanometa_live.core.watchlist.watchlist_loader import get_watchlist_loader
    return Path(get_watchlist_loader().user_watchlist_dir)


def _pending(rig):
    folder = _user_dir(rig) / ".pending"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def _list(rig, list_id):
    lists = rig.get("/watchlist").json()["lists"]
    return next((item for item in lists if item["list_id"] == list_id), None)


def _no_path(text: str, rig) -> None:
    assert str(rig.project) not in text
    assert str(rig.project.parent) not in text


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #

def test_an_import_is_adopted_and_listed(rig):
    before = rig.service.version
    job = _started(_import(rig, "gamma.yaml", _yaml(GAMMA)), "watchlist_import")
    assert job["cancellable"] is False
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    outcome = done["outcome_text"]
    assert outcome.startswith("Imported: gamma.yaml. 2 pathogens added.")
    assert ("1 entry has no taxonomy ID: Nameless organism. These are shown "
            "and counted but cannot match a Kraken2 report.") in outcome
    _no_path(outcome, rig)
    assert (_user_dir(rig) / "gamma.yaml").is_file()
    listed = _list(rig, "gamma")
    assert listed is not None and listed["enabled"] and listed["kind"] == "custom"
    assert rig.service.version != before
    assert "gamma" in yaml.safe_load(rig.state_text())["enabled_lists"]
    assert _pending(rig) == []


def test_a_replace_is_offered_and_taken(rig):
    assert _wait(rig, _started(_import(rig, "gamma.yaml", _yaml(GAMMA)),
                               "watchlist_import")["id"])["state"] == "done"
    target = _user_dir(rig) / "gamma.yaml"
    first, version = target.read_bytes(), rig.service.version
    body = _refused(_import(rig, "gamma.yaml", _yaml(GAMMA_2)), "exists")
    # Ruling L of Task 11: a sentence decided in Python, naming the file as
    # the server will write it, with no folder.
    assert body["detail"] == vw.IMPORT_EXISTS.format(name="gamma.yaml")
    assert "Replace" in body["detail"]
    _no_path(body["detail"], rig)
    assert body["title"] == "File already exists"
    # The name compared is the reduced one, and the sentence names it.
    body = _refused(_import(rig, "sub/dir/gamma.yaml", _yaml(GAMMA_2)), "exists")
    assert body["detail"] == vw.IMPORT_EXISTS.format(name="gamma.yaml")
    # The same watchlist under the other extension is the same offer.
    body = _refused(_import(rig, "gamma.yml", _yaml(GAMMA_2)), "exists")
    assert body["detail"] == vw.IMPORT_EXISTS_OTHER.format(
        name="gamma.yml", watchlist="gamma")
    _no_path(body["detail"], rig)
    assert target.read_bytes() == first and rig.service.version == version
    assert _pending(rig) == []
    job = _started(_import(rig, "gamma.yaml", _yaml(GAMMA_2), replace="true"),
                   "watchlist_import")
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"].startswith("Replaced: gamma.yaml. 1 pathogens added.")
    assert yaml.safe_load(target.read_text()) == GAMMA_2
    names = {e["name"] for e in rig.get("/watchlist/lists/gamma/entries")
             .json()["entries"]}
    assert names == {"Brucella melitensis"}
    assert _pending(rig) == []


def test_a_builtin_name_is_refused(rig):
    version = rig.service.version
    body = _refused(_import(rig, "clinical_pathogens.yaml", _yaml(GAMMA)),
                    "builtin_collision")
    assert "'clinical_pathogens' is the name of a built-in watchlist" in body["detail"]
    assert not (_user_dir(rig) / "clinical_pathogens.yaml").exists()
    assert _pending(rig) == []
    assert rig.service.version == version
    assert rig.client.get(API + "/jobs").json()["jobs"] == []


def test_a_too_large_body_is_refused(rig):
    body = _refused(_import(rig, "big.yaml", b"#" * (TOO_LARGE + 1)), "too_large")
    assert "5 MB" in body["detail"]
    assert rig.client.get(API + "/jobs").json()["jobs"] == []
    assert not (_user_dir(rig) / "big.yaml").exists() and _pending(rig) == []
    # A body of exactly the cap is read (and fails as a watchlist file).
    job = _started(_import(rig, "big.yaml", b"#" * TOO_LARGE), "watchlist_import")
    assert _wait(rig, job["id"])["state"] == "failed"


def test_an_invalid_yaml_states_why_and_leaves_nothing(rig):
    version, state = rig.service.version, rig.state_text()
    job = _started(_import(rig, "bad.yaml", b"pathogens: [unclosed\n  - x: {"),
                   "watchlist_import")
    done = _wait(rig, job["id"])
    assert done["state"] == "failed", done
    outcome = done["outcome_text"]
    assert outcome.startswith("Invalid watchlist file: Invalid YAML syntax: ")
    assert "line " in outcome and "column " in outcome
    _no_path(outcome, rig)
    assert ".pending" not in outcome
    assert not (_user_dir(rig) / "bad.yaml").exists()
    assert _pending(rig) == []
    assert rig.service.version == version and rig.state_text() == state
    # A file that parses but is not a watchlist names its problems.
    job = _started(_import(rig, "bad.yaml", _yaml({"version": "2.0"})),
                   "watchlist_import")
    done = _wait(rig, job["id"])
    assert done["outcome_text"] == ("Invalid watchlist file: Missing "
                                    "'pathogens' section; No pathogens defined.")
    assert _pending(rig) == []


def test_a_name_with_dots_or_slashes_is_sanitised(rig):
    job = _started(_import(rig, "../../evil.yaml", _yaml(GAMMA)),
                   "watchlist_import")
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"].startswith("Imported: evil.yaml.")
    assert (_user_dir(rig) / "evil.yaml").is_file()
    assert not (_user_dir(rig).parent / "evil.yaml").exists()
    assert not (rig.project / "evil.yaml").exists()
    assert _list(rig, "evil")["enabled"]
    # A replace of a file that is not there is an import.
    done = _wait(rig, _started(_import(rig, "delta.yaml", _yaml(GAMMA_2),
                                       replace="true"), "watchlist_import")["id"])
    assert done["outcome_text"].startswith("Imported: delta.yaml.")
    _refused(_import(rig, "delta2.yaml", _yaml(GAMMA_2), replace="perhaps"),
             "invalid")
    for name in ("..", "", "/", "notes.txt"):
        body = _refused(_import(rig, name, _yaml(GAMMA)), "invalid_name")
        assert body["title"] == "Import refused"
    r = rig.client.post(API + "/watchlist/imports", content=_yaml(GAMMA),
                        headers={"Origin": LOCAL})
    _refused(r, "invalid_name")


def test_a_failed_import_still_removes_the_staged_file(rig, monkeypatch):
    from nanometa_live.core.watchlist.watchlist_loader import WatchlistLoader

    def broken(*_a, **_k):
        raise OSError(28, "No space left on device", str(rig.project / "x"))

    monkeypatch.setattr(WatchlistLoader, "import_watchlist", broken)
    done = _wait(rig, _started(_import(rig, "gamma.yaml", _yaml(GAMMA)),
                               "watchlist_import")["id"])
    assert done["state"] == "failed"
    assert done["outcome_text"] == ("Import failed: the file could not be "
                                    "saved (OSError).")
    assert _pending(rig) == []


# --------------------------------------------------------------------------- #
# Verify Taxonomy IDs
# --------------------------------------------------------------------------- #

class Clients:
    """Patched NCBI and GTDB clients: every taxid and name is found, unless
    ``gate`` is set, in which case the first NCBI call waits for it."""

    def __init__(self):
        self.calls = []
        self.offline = []
        self.gate = None
        self.entered = threading.Event()

    def _wait(self):
        self.entered.set()
        if self.gate is not None:
            assert self.gate.wait(20)

    def ncbi(self, offline_mode=False):
        self.offline.append(("ncbi", offline_mode))
        outer = self

        class Ncbi:
            def get_by_taxid(self, taxid):
                outer.calls.append(("taxid", taxid))
                outer._wait()
                return NCBIResult(taxid=taxid, sciname=f"Taxon {taxid}",
                                  rank="species", lineage=["Bacteria"])

            def search_by_name(self, name):
                outer.calls.append(("name", name))
                outer._wait()
                if name == "Nothing known":
                    return None
                return NCBIResult(taxid=263, sciname=name, rank="species",
                                  commonname="tularemia",
                                  lineage=["Bacteria", "Francisellaceae"])
        return Ncbi()

    def gtdb(self, offline_mode=False):
        self.offline.append(("gtdb", offline_mode))
        outer = self

        class Gtdb:
            def search_by_name(self, name):
                outer.calls.append(("gtdb", name))
                if name == "Nothing known":
                    return None
                return GTDBResult(
                    gtdb_taxonomy=("d__Bacteria;p__Proteobacteria;"
                                   "s__Francisella tularensis"),
                    species="s__Francisella tularensis",
                    gtdb_link="https://gtdb.ecogenomic.org/searches?s=x")
        return Gtdb()


@pytest.fixture
def clients():
    fake = Clients()
    with patch("nanometa_live.core.taxonomy.taxonomy_api.get_ncbi_client",
               side_effect=fake.ncbi), \
         patch("nanometa_live.core.taxonomy.taxonomy_api.get_gtdb_client",
               side_effect=fake.gtdb):
        yield fake
        if fake.gate is not None:
            fake.gate.set()


def _verify(rig, body, client=None):
    return (client or rig.client).post(API + "/watchlist/verify", json=body,
                                       headers={"Origin": LOCAL})


def _lookup(rig, body, client=None):
    return (client or rig.client).post(API + "/watchlist/lookup", json=body,
                                       headers={"Origin": LOCAL})


def _entry(rig, entry_id):
    service = get_watchlist_service()
    return service.manager.get_all_entries()[service.key_of(entry_id)]


def test_verify_applies_results_and_they_survive_a_restart(rig, clients):
    # An entry that is switched off is checked too, as Dash checks it.
    assert rig.write("PUT", "/watchlist/entries/enabled",
                     {"entry_ids": [TULARENSIS], "enabled": False}).status_code == 200
    total = len(rig.service.manager.get_all_entries())
    job = _started(_verify(rig, {"scope": "all", "databases": ["ncbi"]}),
                   "watchlist_verify")
    assert job["cancellable"] is True
    done = _wait(rig, job["id"])
    assert done["state"] == "done", done
    assert done["outcome_text"] == (
        f"Validated {total} of {total} entries. {total} verification results "
        "saved. APIs: NCBI")
    assert ("taxid", 263) in clients.calls
    assert not [c for c in clients.calls if c[0] == "gtdb"]
    entry = _entry(rig, TULARENSIS)
    assert entry.validated and entry.api_sciname == "Taxon 263"
    assert entry.enabled is False
    # A restart reads the results back from the state file.
    config = {"project_dir": str(rig.project),
              "data_dir": str(rig.project.parent / "data"),
              "watchlist": {"enabled": True, "builtin": ["alpha"]}}
    reset_watchlist_service()
    reset_watchlist_manager()
    install_watchlist_service(config)
    entry = _entry(rig, TULARENSIS)
    assert entry.validated and entry.api_sciname == "Taxon 263"
    assert entry.ncbi_link.endswith("id=263")


def test_verify_of_named_entries(rig, clients):
    job = _started(_verify(rig, {"scope": "entries", "entry_ids": [TULARENSIS],
                                 "databases": ["ncbi", "gtdb"]}),
                   "watchlist_verify")
    done = _wait(rig, job["id"])
    assert done["outcome_text"] == ("Validated 1 of 1 entries. 1 verification "
                                    "result saved. APIs: NCBI, GTDB")
    assert clients.calls[0] == ("taxid", 263)
    assert _entry(rig, TULARENSIS).gtdb_link
    body = _refused(_verify(rig, {"scope": "entries", "entry_ids": ["0" * 20],
                                  "databases": ["ncbi"]}), "unknown_entry")
    assert body["detail"] == ("No watchlist entry has this id; the watchlist "
                              "may have changed.")


def test_verify_does_not_change_the_live_entries_until_it_applies(rig, clients):
    clients.gate = threading.Event()
    job = _started(_verify(rig, {"scope": "entries", "entry_ids": [TULARENSIS],
                                 "databases": ["ncbi"]}), "watchlist_verify")
    assert clients.entered.wait(10)
    time.sleep(0.05)
    assert not _entry(rig, TULARENSIS).validated   # the copy was checked
    clients.gate.set()
    assert _wait(rig, job["id"])["state"] == "done"
    assert _entry(rig, TULARENSIS).validated


def test_cancel_during_verify_applies_nothing(rig, clients):
    clients.gate = threading.Event()
    version, state = rig.service.version, rig.state_text()
    job = _started(_verify(rig, {"scope": "all", "databases": ["ncbi"]}),
                   "watchlist_verify")
    assert clients.entered.wait(10)
    r = rig.client.post(f"{API}/jobs/{job['id']}/cancel",
                        headers={"Origin": LOCAL})
    assert r.status_code == 202, r.text
    clients.gate.set()
    done = _wait(rig, job["id"])
    assert done["state"] == "cancelled"
    assert done["outcome_text"] == "Cancelled; nothing was kept."
    assert rig.service.version == version and rig.state_text() == state
    assert not any(e.validated for e in
                   rig.service.manager.get_all_entries().values())


def test_a_cancel_during_the_last_entry_applies_nothing(rig, clients):
    clients.gate = threading.Event()
    version = rig.service.version
    job = _started(_verify(rig, {"scope": "entries", "entry_ids": [TULARENSIS],
                                 "databases": ["ncbi"]}), "watchlist_verify")
    assert clients.entered.wait(10)
    assert rig.client.post(f"{API}/jobs/{job['id']}/cancel",
                           headers={"Origin": LOCAL}).status_code == 202
    clients.gate.set()
    assert _wait(rig, job["id"])["state"] == "cancelled"
    assert rig.service.version == version
    assert not _entry(rig, TULARENSIS).validated


def test_a_second_verify_is_refused_busy(rig, clients):
    clients.gate = threading.Event()
    first = _started(_verify(rig, {"scope": "all", "databases": ["ncbi"]}),
                     "watchlist_verify")
    body = _refused(_verify(rig, {"scope": "all", "databases": ["gtdb"]}), "busy")
    assert body["title"] == "Verification already running"
    clients.gate.set()
    assert _wait(rig, first["id"])["state"] == "done"
    again = _started(_verify(rig, {"scope": "all", "databases": ["gtdb"]}),
                     "watchlist_verify")
    assert _wait(rig, again["id"])["state"] == "done"


def test_no_database_chosen_is_refused(rig, clients):
    for body in ({"scope": "all", "databases": []},
                 {"scope": "all", "databases": ["other"]}):
        refused = _refused(_verify(rig, body), "no_databases")
        assert refused["title"] == "No databases selected"
        assert refused["detail"] == ("Tick NCBI and/or GTDB in the Databases "
                                     "section before verifying.")
    refused = _refused(_lookup(rig, {"name": "Francisella tularensis",
                                     "databases": []}), "no_databases")
    assert refused["detail"] == "Select at least one database (NCBI or GTDB)."
    assert rig.client.get(API + "/jobs").json()["jobs"] == []
    assert clients.calls == []


def test_a_malformed_job_request_is_a_refusal_never_422(rig, clients):
    raws = (b"not json", b"[1, 2]", b'"text"', b"", b"null", b"{",
            "\xff".encode("latin-1"))
    for route in ("/watchlist/verify", "/watchlist/lookup"):
        for raw in raws:
            r = rig.write("POST", route, raw=raw)
            _refused(r, "invalid")
    odd = [
        ("/watchlist/verify", {"scope": "some", "databases": ["ncbi"]}),
        ("/watchlist/verify", {"databases": ["ncbi"]}),
        ("/watchlist/verify", {"scope": "all", "databases": "ncbi"}),
        ("/watchlist/verify", {"scope": "entries", "databases": ["ncbi"]}),
        ("/watchlist/verify", {"scope": "entries", "entry_ids": [],
                               "databases": ["ncbi"]}),
        ("/watchlist/verify", {"scope": "entries", "entry_ids": [5],
                               "databases": ["ncbi"]}),
        ("/watchlist/lookup", {"databases": ["ncbi"]}),
        ("/watchlist/lookup", {"name": "  ", "databases": ["ncbi"]}),
        ("/watchlist/lookup", {"name": 5, "databases": ["ncbi"]}),
        ("/watchlist/lookup", {"name": "X y", "databases": [1]}),
    ]
    for route, body in odd:
        _refused(rig.write("POST", route, body), "invalid")
    assert rig.client.get(API + "/jobs").json()["jobs"] == []


# --------------------------------------------------------------------------- #
# Offline mode
# --------------------------------------------------------------------------- #

def test_offline_verify_and_lookup_say_cached_data_only(rig, clients,
                                                         monkeypatch):
    held = rig.config_service.config
    monkeypatch.setattr(rig.config_service, "config",
                        lambda: {**held(), "offline_mode": True})
    done = _wait(rig, _started(_verify(rig, {
        "scope": "entries", "entry_ids": [TULARENSIS], "databases": ["ncbi"]}),
        "watchlist_verify")["id"])
    assert done["outcome_text"] == (
        "Validated 1 of 1 entries. 1 verification result saved. APIs: NCBI | "
        "offline mode: cached data only")
    done = _wait(rig, _started(_lookup(rig, {
        "name": "Francisella tularensis", "databases": ["ncbi", "gtdb"]}),
        "watchlist_lookup")["id"])
    assert done["outcome_text"].endswith("| offline mode: cached data only")
    assert clients.offline and all(flag is True for _api, flag in clients.offline)
    view = rig.get(f"/watchlist/lookups/{done['id']}").json()
    assert view["offline"] is True


# --------------------------------------------------------------------------- #
# Lookup
# --------------------------------------------------------------------------- #

def test_a_lookup_result_is_read_from_this_machine_only(rig, clients):
    job = _started(_lookup(rig, {"name": "Francisella tularensis",
                                 "databases": ["ncbi", "gtdb"]}),
                   "watchlist_lookup")
    done = _wait(rig, job["id"])
    assert done["state"] == "done"
    assert done["outcome_text"] == ("Found in NCBI and GTDB. APIs: NCBI, GTDB")
    assert "263" not in done["outcome_text"]
    assert "tularensis" not in done["outcome_text"]
    # Another computer reads the job, not the candidates.
    lan = rig.lan.get(f"{API}/watchlist/lookups/{job['id']}")
    assert lan.status_code == 403
    assert lan.json() == {
        "detail": "Lookups can be read only on the machine running Nanometa Live.",
        "code": "loopback", "reload": False}
    view = rig.get(f"/watchlist/lookups/{job['id']}").json()
    assert view["job_id"] == job["id"]
    assert view["name"] == "Francisella tularensis"
    assert view["state"] == "done" and view["offline"] is False
    assert view["sentence"] == done["outcome_text"]
    assert view["candidates"] == [
        {"source": "ncbi", "taxid": 263, "name": "Francisella tularensis",
         "rank": "species", "lineage": ["Bacteria", "Francisellaceae"],
         "link": "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=263"},
        {"source": "gtdb", "taxid": None, "name": "s__Francisella tularensis",
         "rank": None, "lineage": ["d__Bacteria", "p__Proteobacteria",
                                   "s__Francisella tularensis"],
         "link": "https://gtdb.ecogenomic.org/searches?s=x"}]
    assert view["lookup"]["ncbi"]["taxid"] == 263
    assert view["lookup"]["gtdb"]["species"] == "s__Francisella tularensis"
    # The lookup is what Add custom species takes.
    r = rig.write("POST", "/watchlist/custom", {
        "name": "Examplea lookupia", "taxid": 999992, "threat_level": "high",
        "alert_threshold": 5, "lookup": view["lookup"]})
    assert r.status_code == 200, r.text
    # An id the server does not hold is 404 with a sentence.
    r = rig.get("/watchlist/lookups/nope")
    assert r.status_code == 404
    assert r.json()["detail"].startswith("This lookup is not known to the server")


def test_a_lookup_that_finds_nothing_says_so(rig, clients):
    done = _wait(rig, _started(_lookup(rig, {"name": "Nothing known",
                                             "databases": ["ncbi", "gtdb"]}),
                               "watchlist_lookup")["id"])
    assert done["outcome_text"] == ("No results found in NCBI or GTDB. APIs: "
                                    "NCBI, GTDB")
    view = rig.get(f"/watchlist/lookups/{done['id']}").json()
    assert view["candidates"] == []
    assert view["lookup"] == {"ncbi": None, "gtdb": None}


def test_a_failed_lookup_names_the_type_only(rig, clients):
    def broken(offline_mode=False):
        raise RuntimeError(f"cannot reach {rig.project}")

    with patch("nanometa_live.core.taxonomy.taxonomy_api.get_ncbi_client",
               side_effect=broken):
        done = _wait(rig, _started(_lookup(rig, {"name": "X y",
                                                 "databases": ["ncbi"]}),
                                   "watchlist_lookup")["id"])
    assert done["state"] == "failed"
    assert done["outcome_text"] == "The lookup could not be completed (RuntimeError)."
    view = rig.get(f"/watchlist/lookups/{done['id']}").json()
    assert view["state"] == "failed" and view["candidates"] == []
    assert view["sentence"] == done["outcome_text"]


# --------------------------------------------------------------------------- #
# Locks, guard and timing
# --------------------------------------------------------------------------- #

def test_the_job_holds_no_lock_during_network_work(rig, clients):
    clients.gate = threading.Event()
    job = _started(_verify(rig, {"scope": "all", "databases": ["ncbi"]}),
                   "watchlist_verify")
    assert clients.entered.wait(10)
    answer = {}

    def change():
        answer["r"] = rig.write("PUT", "/watchlist/lists/beta", {"enabled": True})

    worker = threading.Thread(target=change, daemon=True)
    worker.start()
    worker.join(5)
    assert not worker.is_alive(), "a change waited for the verification"
    assert answer["r"].status_code == 200, answer["r"].text
    assert "beta" in yaml.safe_load(rig.state_text())["enabled_lists"]
    clients.gate.set()
    assert _wait(rig, job["id"])["state"] == "done"
    # The results were applied to the state as the other change left it.
    held = yaml.safe_load(rig.state_text())
    assert "beta" in held["enabled_lists"] and held["verification"]


def test_the_job_routes_take_the_guard(rig, clients):
    from nanometa_live.api.write_guard import cookie_name
    from fastapi.testclient import TestClient
    rig.lan.cookies.set(cookie_name(PORT), rig.client.cookies[cookie_name(PORT)])
    bare = TestClient(rig.app, base_url=LOCAL, client=PEER)
    for client in (bare, rig.lan):
        assert _import(rig, "gamma.yaml", _yaml(GAMMA), client=client
                       ).status_code == 403
        assert _verify(rig, {"scope": "all", "databases": ["ncbi"]},
                       client=client).status_code == 403
        assert _lookup(rig, {"name": "X y", "databases": ["ncbi"]},
                       client=client).status_code == 403
    assert rig.client.get(API + "/jobs").json()["jobs"] == []
    assert not (_user_dir(rig) / "gamma.yaml").exists()
    assert clients.calls == []


def test_no_service_is_a_refusal(rig, clients):
    reset_watchlist_service()
    for r in (_import(rig, "gamma.yaml", _yaml(GAMMA)),
              _verify(rig, {"scope": "all", "databases": ["ncbi"]})):
        body = _refused(r, "no_service")
        assert body["detail"] == ("The watchlist service is not running in "
                                  "this process; nothing was changed.")


def test_the_job_routes_answer_within_200_ms(rig, clients):
    """Each route answers while its own job still runs (the gate holds the
    ones that ask a client). The job before it has ended by then: an import
    reads every watchlist file in another thread of this process, which made
    the route timed after it wait for the interpreter, not for its own
    work. The best of three calls counts: on a loaded machine one call times
    the machine, and a route that waits for its job is slow each time."""
    timings = {}
    for route, call in (
            ("import", lambda n: _import(rig, f"gamma{n}.yaml", _yaml(GAMMA))),
            ("verify", lambda _n: _verify(
                rig, {"scope": "all", "databases": ["ncbi"]})),
            ("lookup", lambda _n: _lookup(
                rig, {"name": "X y", "databases": ["gtdb"]}))):
        for n in range(3):
            clients.gate = threading.Event()
            started = time.perf_counter()
            r = call(n)
            timings.setdefault(route, []).append(time.perf_counter() - started)
            assert r.status_code == 202, r.text
            clients.gate.set()
            _wait(rig, r.json()["job"]["id"])
    assert max(map(min, timings.values())) < 0.2, timings

