"""On-demand validation as a job of the server (plan 4g, Task 9; design
decisions 10, 12, 13, 14, 17 and 20).

- ``GET /validation/on-demand``: whether a validation is possible now and
  why not, the methods, and the one that runs.
- ``POST /organisms/{taxid}/validate`` ``{sample, method, entry_id}`` starts
  a cancellable job of kind ``on_demand_validation`` for an organism the
  Organisms page of that sample offers it for.
- ``GET /validation/on-demand/jobs/{id}``: the outcome a finished job stated.

The engine is the real one; its ``nextflow`` is a child process that runs
nothing (``tests/on_demand_rig.py``), and no test reaches the network.
"""

from __future__ import annotations

import os
import statistics
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.workflow import on_demand_validator as engine
from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.run_lock import open_locked
from nanometa_live.core.workflow.validation_lock import (
    ask_cancel, running_validation, validation_lock)
from nanometa_live.viewmodels import on_demand as words
from tests.on_demand_rig import Rig as EngineRig
from tests.test_api_preparation_writes import (
    LAN_PEER, LOCAL, PEER, Backend, Readiness, Rig,
    rig_factory)  # noqa: F401 -- the fixture sets up the installation

pytestmark = [pytest.mark.unit,
              pytest.mark.skipif(os.name == "nt", reason="POSIX only")]

KIND = "on_demand_validation"
NAME = "Francisella tularensis"
CANCELLED = "The validation of Francisella tularensis was cancelled."
OFFER = "/validation/on-demand"
AFTER = "nanometa_live.core.taxonomy.live_mappings.after_preparation"

#: Two samples' reports: a watched organism, a species that is not watched,
#: one below the minimum of reads, a genus, and a database node that a test
#: lets two watched organisms count.
REPORT = """\
 10.00\t{un}\t{un}\tU\t0\tunclassified
 90.00\t{all}\t10\tR\t1\troot
 80.00\t{all}\t0\tD\t2\t  Bacteria
 50.00\t{ft}\t0\tG\t262\t    Francisella
 50.00\t{ft}\t{ft}\tS\t263\t      Francisella tularensis
 20.00\t60\t60\tS\t562\t      Escherichia coli
  1.00\t4\t4\tS\t1423\t      Bacillus subtilis
 10.00\t50\t50\tS\t4005050\t      Burkholderia pseudomallei
"""
NODE = 4005050
MALLEI, PSEUDOMALLEI = "Burkholderia mallei", "Burkholderia pseudomallei"


class OnDemandRig(Rig):
    """The API over an installation with one finished run in ``results``."""

    def __init__(self, tmp_path, monkeypatch):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub
        from nanometa_live.core.config.config_loader import default_config

        self.data, self.project = tmp_path / "data", tmp_path / "project"
        self.engine = EngineRig(tmp_path / "run", monkeypatch)
        self.engine.data = self.data
        self.results = self.engine.results
        for sample, reads in (("barcode01", 200), ("barcode02", 40)):
            report = self.results / "kraken2" / f"{sample}.kraken2.report.txt"
            report.write_text(REPORT.format(un=30, all=reads + 124, ft=reads))
            then = time.time() - 60
            os.utime(report, (then, then))
            self.engine.classified(sample)
        config = default_config()
        config.update(self.engine.config)
        config.update({
            "project_dir": str(self.project), "data_dir": str(self.data),
            "genome_cache_dir": str(self.data), "blast_validation": True,
            "min_reads_for_validation": 10, "offline_mode": False})
        self.backend = Backend()
        self.readiness = Readiness()
        self.config_service = ConfigService(config, backend=self.backend)
        self.hub = StateHub(self.backend, self.config_service)
        dist = tmp_path / "dist"
        dist.mkdir()
        (dist / "index.html").write_text("<!doctype html><div id=root></div>")
        self.app = create_api(self.backend, self.config_service, self.hub,
                              frontend_dist=dist, readiness=self.readiness)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie
        self.lan = TestClient(self.app, base_url=LOCAL, client=LAN_PEER)
        self.hub.tick()
        self.woken = []
        monkeypatch.setattr(self.hub, "wake", lambda: self.woken.append(1))

    def configure(self, **changes):
        """The configuration service holds these settings as well."""
        self.config_service._config.update(changes)

    def validate(self, taxid=263, sample=None, method="blast", entry_id=None,
                 **kwargs):
        body = {"sample": sample, "method": method}
        if entry_id is not None:
            body["entry_id"] = entry_id
        return self.write("POST", f"/organisms/{taxid}/validate", body,
                          **kwargs)

    def watch_a_shared_node(self):
        """Two watched organisms that count one database node; the entry id
        of each card by its name."""
        from nanometa_live.core.watchlist.service import get_watchlist_service
        for name, taxid in ((MALLEI, 13373), (PSEUDOMALLEI, 28450)):
            added = get_watchlist_service().add_custom(
                {"name": name, "taxid": taxid, "db_taxid": NODE})
            assert added.ok, added
        return {card["name"]: card["entry_id"] for card in self.cards(NODE)}

    def cards(self, taxid):
        """The watched cards that count ``taxid``, all samples together."""
        return [card for card in self.get("/organisms").json()["view"]["watched"]
                if card["counted_taxid"] == taxid]


@pytest.fixture
def rig(rig_factory, tmp_path, monkeypatch):  # noqa: F811
    made = OnDemandRig(tmp_path, monkeypatch)
    with patch(AFTER) as after:
        made.after = after
        yield made
        made.app.state.jobs.shutdown()


def _until(check, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.02)
    return False


def _started(response):
    assert response.status_code == 202, response.text
    body = response.json()
    assert set(body) == {"job"}
    assert body["job"]["kind"] == KIND and body["job"]["cancellable"] is True
    return body["job"]


def _refused(response, code):
    assert response.status_code == 409, response.text
    body = response.json()
    assert set(body) == {"code", "title", "detail"}
    assert body["code"] == code, body
    assert body["title"] and body["detail"], body
    return body


def _ended(rig, job_id):
    assert _until(lambda: rig.get(f"/jobs/{job_id}").json()["state"]
                  not in ("queued", "running")), rig.get(f"/jobs/{job_id}").text
    return rig.get(f"/jobs/{job_id}").json()


def _result(rig, job_id):
    response = rig.get(f"{OFFER}/jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _captured(rig, **request):
    """The target, configuration and keywords one request hands the engine."""
    seen = {}
    real = engine.OnDemandValidator

    class Spy(real):
        def __init__(self, *args, **kwargs):
            seen["kwargs"] = kwargs
            super().__init__(*args, **kwargs)

        def validate(self, target, config, **kwargs):
            seen.update(target=target, config=config, **kwargs)
            return super().validate(target, config, **kwargs)
    with patch.object(engine, "OnDemandValidator", Spy):
        _ended(rig, _started(rig.validate(**request))["id"])
    return SimpleNamespace(**seen)


# -- the route -----------------------------------------------------------------

def test_the_write_route_takes_the_guard(rig):
    """That every route registered takes it is ``tests/test_write_guard.py``'s."""
    without_cookie = TestClient(rig.app, base_url=LOCAL, client=PEER)
    assert rig.validate(client=without_cookie).status_code == 403
    other = rig.client.post("/api/v1/organisms/263/validate", json={},
                            headers={"Origin": "http://evil.example"})
    assert other.status_code == 403
    assert rig.jobs() == []


def test_a_lan_peer_changes_nothing_and_may_read(rig):
    rig.lan.cookies = rig.client.cookies
    assert rig.validate(client=rig.lan).status_code == 403
    assert rig.jobs() == [] and rig.engine.launch() is None
    offer = rig.get(OFFER, client=rig.lan)
    assert offer.status_code == 200 and offer.json()["available"] is True


@pytest.mark.parametrize("raw", [
    b"", b"{", b"[]", b"null", b"\xff", b'{"sample": null}',
    b'{"sample": 3, "method": "blast"}', b'{"method": ["blast"]}',
    b'{"sample": null, "method": "bowtie"}',
    b'{"method": "blast", "entry_id": 263}',
    b'{"method": "blast", "entry_id": ["a"]}'])
def test_a_malformed_body_is_a_refusal_never_422(rig, raw):
    _refused(rig.write("POST", "/organisms/263/validate", raw=raw), "invalid")
    assert rig.jobs() == []


def test_write_routes_answer_within_200_ms(rig, capsys):
    rig.engine.genome(263)
    samples = []
    for attempt in range(6):                # the first is a warm-up
        start = time.perf_counter()
        response = rig.validate()
        elapsed = (time.perf_counter() - start) * 1000
        _ended(rig, _started(response)["id"])
        if attempt:
            samples.append(elapsed)
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: POST validate "
              f"{statistics.median(samples):.1f} ms")
    assert statistics.median(samples) < 200, samples


def test_an_unknown_sample_or_taxid_is_refused_before_any_file(rig):
    """No report is read for a sample the hub does not list, and no genome
    looked for an organism that is not in the sample's view."""
    view = "nanometa_live.api.organisms.gather_organisms"
    with patch(view) as gather:
        for sample in ("barcode99", "../barcode01", "all"):
            _refused(rig.validate(sample=sample), "invalid")
        for taxid in ("abc", "-1", "0", "9" * 40):
            _refused(rig.validate(taxid), "invalid")
    gather.assert_not_called()
    with patch.object(words, "genome_of") as genome:
        _refused(rig.validate(99999), "invalid")
    genome.assert_not_called()
    assert rig.jobs() == []


def test_an_organism_that_is_not_offered_is_refused(rig):
    """Below the minimum of reads, not a species, and in a sample whose
    count is too low although the run's is not."""
    for taxid in (1423, 262):
        _refused(rig.validate(taxid), "invalid")
    rig.configure(min_reads_for_validation=100)
    detail = _refused(rig.validate(263, "barcode02"), "invalid")["detail"]
    assert "barcode02" in detail and "100" in detail
    rig.engine.genome(263)
    _ended(rig, _started(rig.validate(263, "barcode01"))["id"])
    rig.configure(blast_validation=False)
    _refused(rig.validate(263, "barcode01"), "invalid")


def test_each_card_of_a_shared_node_validates_its_own_organism(rig):
    """Two watched organisms can count one database node (B. mallei within
    B. pseudomallei). The card pressed names the entry, and with it the
    genome and every word."""
    ids = rig.watch_a_shared_node()
    assert set(ids) == {MALLEI, PSEUDOMALLEI} and len(set(ids.values())) == 2
    rig.engine.genome(NODE, PSEUDOMALLEI)
    for name, entry_id in ids.items():
        with patch("nanometa_live.api.on_demand_jobs."
                   "loaded_database_taxids_are_ncbi", return_value=True):
            seen = _captured(rig, taxid=NODE, entry_id=entry_id)
        assert (seen.target.taxid, seen.target.name) == (NODE, name)
        assert seen.target.entry["name"] == name
    job = _started(rig.validate(NODE, entry_id=ids[PSEUDOMALLEI]))
    assert _ended(rig, job["id"])["outcome_text"].startswith(
        f"{PSEUDOMALLEI} in barcode01: ")
    # The stored genome is the other organism's: that entry says so.
    ended = _ended(rig, _started(
        rig.validate(NODE, entry_id=ids[MALLEI]))["id"])
    assert ended["state"] == "failed" and MALLEI in ended["outcome_text"]


def test_a_shared_node_without_the_card_is_refused(rig):
    """A number alone does not say which of the two was meant."""
    rig.watch_a_shared_node()
    detail = _refused(rig.validate(NODE), "invalid")["detail"]
    assert MALLEI in detail and PSEUDOMALLEI in detail
    assert "press Validate" in detail
    assert rig.jobs() == []


def test_a_card_is_validated_only_under_the_number_it_counts(rig):
    ids = rig.watch_a_shared_node()
    (card,) = rig.cards(263)
    for taxid, entry_id in ((263, ids[MALLEI]), (NODE, card["entry_id"]),
                            (263, "0" * 20), (562, card["entry_id"])):
        detail = _refused(rig.validate(taxid, entry_id=entry_id),
                          "invalid")["detail"]
        assert detail == words.ENTRY_NOT_COUNTED.format(
            sample=words.ALL_SAMPLES_WORDS)
    rig.engine.genome(263)
    _ended(rig, _started(
        rig.validate(263, entry_id=card["entry_id"]))["id"])


def test_a_sample_whose_report_cannot_be_read_says_so(rig):
    """Not that the organism has too few reads there."""
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.viewmodels.organisms import NOT_MEASURED_MESSAGE
    report = rig.results / "kraken2" / "barcode02.kraken2.report.txt"
    report.write_text("not a report")
    then = time.time() - 60
    os.utime(report, (then, then))
    clear_all_loader_caches()
    assert _refused(rig.validate(sample="barcode02"), "invalid")[
        "detail"] == NOT_MEASURED_MESSAGE


@pytest.mark.parametrize("changes, status, code", [
    ({"visualization_only": True}, {}, "visualization_only"),
    ({"pipeline_source": ""}, {}, "no_pipeline"),
    ({"offline_mode": True}, {}, "offline_genome"),
    ({}, {"running": True, "starting": True}, "starting"),
    ({}, {"running": True}, "running"),
])
def test_a_refused_validation_starts_nothing(rig, changes, status, code):
    for left in (rig.data / "genomes").glob("*"):
        left.unlink()
    rig.configure(**changes)
    rig.backend.status = status
    rig.hub.tick()
    detail = _refused(rig.validate(), code)["detail"]
    assert rig.jobs() == [] and rig.engine.launch() is None
    offer = rig.get(OFFER).json()
    if code == "offline_genome":            # about one organism only
        assert offer["available"] is True and offer["reason"] is None
    else:
        assert offer["available"] is False and offer["reason"] == detail


def test_the_offer_names_no_path_and_who_runs(rig, tmp_path):
    offer = rig.get(OFFER)
    assert str(tmp_path) not in offer.text
    assert offer.json()["running"] is None
    assert [m["value"] for m in offer.json()["methods"]] == [
        "blast", "minimap2", "both"]
    with validation_lock(rig.data, holder="dash", organism="Yersinia pestis"):
        body = rig.get(OFFER).json()
    assert body["running"] == {"organism": "Yersinia pestis"}
    assert body["available"] is False and "Yersinia pestis" in body["reason"]


def test_the_offer_knows_this_servers_queued_validation(rig):
    """It has not taken the lock yet, and the next request is refused."""
    rig.engine.genome(263)
    asked = []
    _held_at_the_lock(rig, lambda: asked.extend(
        (rig.get(OFFER).json(), rig.validate(562).json())))
    offer, refused = asked
    assert offer["running"] == {"organism": NAME}
    assert (offer["available"], offer["reason"]) == (False, refused["detail"])
    assert rig.get(OFFER).json()["running"] is None


def test_a_failure_to_read_the_offer_is_stated(rig):
    with patch("nanometa_live.api.on_demand.gather_on_demand",
               side_effect=OSError("/secret/path")):
        response = rig.get(OFFER)
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False and "OSError" in body["reason"]
    assert "/secret" not in response.text


def test_a_failed_decision_is_a_refusal_naming_the_type(rig):
    with patch("nanometa_live.api.organisms.gather_organisms",
               side_effect=OSError("/secret/path")):
        body = _refused(rig.validate(), "unexpected")
    assert "OSError" in body["detail"] and "/secret" not in str(body)


def test_routes_add_nothing_to_the_tick(rig):
    names = ["nanometa_live.viewmodels.on_demand.gather_on_demand",
             "nanometa_live.viewmodels.on_demand.refusal",
             "nanometa_live.viewmodels.on_demand.running_validation",
             "nanometa_live.viewmodels.on_demand.analysis_lock_held",
             "nanometa_live.api.organisms.gather_organisms"]
    patches = [patch(name) for name in names]
    mocks = [p.start() for p in patches]
    try:
        rig.hub.tick()
        rig.backend.status = {"running": True}
        rig.hub.tick()
    finally:
        for p in patches:
            p.stop()
    assert [m.call_count for m in mocks] == [0] * len(names)


# -- the job -------------------------------------------------------------------

def test_the_job_validates_and_states_its_outcome(rig, tmp_path):
    rig.engine.genome(263)
    job = _started(rig.validate(sample="barcode02", method="both"))
    ended = _ended(rig, job["id"])
    assert ended["state"] == "done", ended
    result = _result(rig, job["id"])
    assert set(result) == {"sentence", "level", "taxid", "sample", "method",
                           "result_key"}
    assert result["sentence"] == ended["outcome_text"]
    assert (result["taxid"], result["sample"], result["method"]) == (
        263, "barcode02", "both")
    assert "barcode02, BLAST: 10 of 40 reads confirmed" in result["sentence"]
    assert str(tmp_path) not in str(ended) + str(result)
    assert rig.engine.flag("--validation_method") == "both"
    # The installation is free again, and the screens read the new results.
    assert running_validation(rig.data) is None
    assert rig.woken
    # Nothing of the reference data changed.
    rig.after.assert_not_called()
    assert rig.readiness.rechecks == []


@pytest.mark.parametrize("method, route, rows", [
    ("blast", "validation", lambda body: body["view"]["rows"]),
    ("both", "validation", lambda body: body["view"]["rows"]),
    ("minimap2", "validation/coverage",
     lambda body: body["section"]["cards"])])
def test_the_result_names_its_row_on_the_validation_page(rig, method, route,
                                                         rows):
    """``result_key`` is the ``key`` of the row that states the result, so a
    link can select it."""
    rig.engine.genome(263)
    result = _result(rig, _ended(rig, _started(
        rig.validate(sample="barcode02", method=method))["id"])["id"])
    rig.hub.tick()
    shown = rows(rig.get(f"/samples/barcode02/{route}").json())
    assert result["result_key"] in [row["key"] for row in shown]
    (row,) = [r for r in shown if r["key"] == result["result_key"]]
    assert (row["sample_id"], row["taxid"]) == ("barcode02", 263)


def test_the_organisms_page_holds_the_result_after_the_next_tick(rig):
    rig.engine.genome(263)
    (before,) = rig.cards(263)
    assert before["validation"] == []
    _ended(rig, _started(rig.validate(sample="barcode01"))["id"])
    assert rig.woken
    rig.hub.tick()
    (card,) = rig.cards(263)
    assert [badge["method"] for badge in card["validation"]] == ["BLAST"]


def test_the_watched_organism_carries_its_entry(rig):
    """The live manager's entry decides the genome; the request names only
    the row. The loaded database's profile is the main process's."""
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager)
    rig.engine.genome(263)
    rig.engine.genome(562, "Escherichia coli")
    with patch("nanometa_live.api.on_demand_jobs."
               "loaded_database_taxids_are_ncbi", return_value=True):
        seen = _captured(rig, taxid=263, sample="barcode01")
    held = {e["manager_key"]: e for e in
            get_watchlist_manager().get_entries_with_toggle_state()}[263]
    assert dict(seen.target.entry) == held
    assert (seen.target.taxid, seen.target.name, seen.target.sample) == (
        263, NAME, "barcode01")
    assert seen.kwargs["taxids_are_ncbi"] is True
    assert seen.kwargs["cache_dir"] == str(rig.data)
    assert seen.held.holder == "v2"
    # An organism that is not watched has none.
    seen = _captured(rig, taxid=562, sample="All Samples")
    assert seen.target.entry is None and seen.target.sample is None
    assert seen.target.name == "Escherichia coli"


def test_the_job_reports_cancels_and_ends_cancelled(rig):
    rig.engine.genome(263)
    rig.engine.mode("hang")
    job = _started(rig.validate())
    assert _until(lambda: rig.engine.launch() is not None)
    assert rig.get(f"/jobs/{job['id']}").json()["progress_text"] == \
        engine.RUNNING
    launch = rig.engine.launch()
    # No result is held for a job that has not ended.
    assert rig.get(f"{OFFER}/jobs/{job['id']}").status_code == 404
    assert rig.write("POST", f"/jobs/{job['id']}/cancel").status_code == 202
    ended = _ended(rig, job["id"])
    assert (ended["state"], ended["outcome_text"]) == (
        "cancelled", CANCELLED)
    assert _gone(launch["pid"]) and _gone(launch["child"])
    assert running_validation(rig.data) is None
    assert rig.engine.cumulative() in (None, {})
    assert rig.engine.failure_logs() == []
    missing = rig.get(f"{OFFER}/jobs/{job['id']}")
    assert missing.status_code == 404
    assert missing.json()["detail"] == words.NO_RESULT_HELD


def _gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_cancel_during_the_genome_fetch_starts_no_pipeline(rig):
    """The fetch in progress ends and its genome is kept and followed."""
    (rig.data / "genomes" / "263.fasta").unlink()
    fetching, go = threading.Event(), threading.Event()

    def fetch(target, manager, **_kwargs):
        fetching.set()
        assert go.wait(15)
        return rig.engine.genome(263)
    with patch.object(engine, "fetch_genome", fetch):
        job = _started(rig.validate())
        assert fetching.wait(15)
        asked = rig.write("POST", f"/jobs/{job['id']}/cancel")
        go.set()
        ended = _ended(rig, job["id"])
    assert asked.status_code == 202
    assert (ended["state"], ended["outcome_text"]) == (
        "cancelled", CANCELLED)
    assert rig.engine.launch() is None and rig.engine.cumulative() in (None, {})
    assert running_validation(rig.data) is None
    rig.after.assert_called_once()


def test_a_cancel_written_for_the_held_lock_reaches_the_job(rig):
    """A Cancel of Dash is a request beside the lock, whoever holds it."""
    rig.engine.genome(263)
    rig.engine.mode("hang")
    job = _started(rig.validate())
    assert _until(lambda: rig.engine.launch() is not None)
    assert ask_cancel(rig.data)
    assert _ended(rig, job["id"])["state"] == "cancelled"


def test_a_server_shutdown_cancels_it(rig):
    rig.engine.genome(263)
    rig.engine.mode("hang")
    job = _started(rig.validate())
    assert _until(lambda: rig.engine.launch() is not None)
    launch = rig.engine.launch()
    start = time.monotonic()
    rig.app.state.jobs.shutdown()
    assert time.monotonic() - start < 8.0
    # The group is killed before the call returns; the system reaps the
    # grandchild a few milliseconds later.
    assert _until(lambda: _gone(launch["pid"]) and _gone(launch["child"]))
    view = rig.app.state.jobs.get(job["id"])
    assert (view.state, view.outcome_text) == ("cancelled", CANCELLED)
    assert running_validation(rig.data) is None


def test_a_cancel_after_the_pipeline_ended_keeps_the_result(rig):
    """The results are published by then: the job ends with them, though it
    still reports a step after the cancel."""
    rig.engine.genome(263)
    asked, real = [], engine.OnDemandValidator._run

    def late(self, *args):
        real(self, *args)
        asked.append(rig.write("POST", f"/jobs/{job['id']}/cancel"))

    with patch.object(engine.OnDemandValidator, "_run", late):
        job = _started(rig.validate())
        ended = _ended(rig, job["id"])
    assert asked[0].status_code == 202
    assert ended["state"] == "done" and "reads confirmed" in \
        ended["outcome_text"]
    assert _result(rig, job["id"])["sample"] == "barcode01"


def _held_at_the_lock(rig, then):
    """Start a validation and do ``then`` after the route's check and before
    the job takes the validation lock."""
    import nanometa_live.api.on_demand_jobs as jobs_module
    reached, go = threading.Event(), threading.Event()
    real = jobs_module.validation_lock

    def waiting(*args, **kwargs):
        reached.set()
        assert go.wait(15)
        return real(*args, **kwargs)
    with patch.object(jobs_module, "validation_lock", waiting):
        job = _started(rig.validate())
        assert reached.wait(15)
        then()
        go.set()
        return _ended(rig, job["id"])


def test_a_run_started_after_the_route_check_stops_the_validation(rig):
    """The live backend is asked, not the hub's status of the last tick."""
    rig.engine.genome(263)
    ended = _held_at_the_lock(
        rig, lambda: rig.backend.status.update({"running": True}))
    assert not rig.hub.snapshot().status.get("running")
    assert (ended["state"], ended["outcome_text"]) == (
        "failed", words.SENTENCES["running"])
    assert rig.engine.launch() is None
    assert running_validation(rig.data) is None


def test_another_applications_run_stops_the_validation(rig):
    rig.engine.genome(263)
    held = []
    ended = _held_at_the_lock(
        rig, lambda: held.append(open_locked(str(rig.results))))
    held[0].close()
    assert (ended["state"], ended["outcome_text"]) == (
        "failed", words.SENTENCES["running"])
    assert rig.engine.launch() is None


def test_an_import_started_after_the_route_check_stops_the_validation(rig):
    rig.engine.genome(263)
    lock = preparation_lock(rig.data, "dash", IMPORT_WHAT)
    ended = _held_at_the_lock(rig, lock.__enter__)
    lock.__exit__(None, None, None)
    assert (ended["state"], ended["outcome_text"]) == (
        "failed", words.SENTENCES["import_running"])


def test_a_second_request_is_refused_busy_for_dashs_validation_too(rig):
    rig.engine.genome(263)
    with validation_lock(rig.data, holder="dash", organism="Yersinia pestis"):
        assert "Yersinia pestis" in _refused(rig.validate(), "busy")["detail"]
    # From the first moment, before the job has taken the lock.
    asked = []
    assert _held_at_the_lock(
        rig, lambda: asked.append(rig.validate(562)))["state"] == "done"
    assert NAME in _refused(asked[0], "busy")["detail"]
    rig.engine.fake.joinpath("launch.json").unlink()
    rig.engine.mode("hang")
    job = _started(rig.validate())
    assert _until(lambda: rig.engine.launch() is not None)
    assert NAME in _refused(rig.validate(562), "busy")["detail"]
    rig.write("POST", f"/jobs/{job['id']}/cancel")
    _ended(rig, job["id"])
    # One taken by Dash between the route's check and the job's take.
    rig.engine.mode("ok")
    lock = validation_lock(rig.data, holder="dash", organism="Yersinia pestis")
    ended = _held_at_the_lock(rig, lock.__enter__)
    lock.__exit__(None, None, None)
    assert ended["state"] == "failed"
    assert "Yersinia pestis" in ended["outcome_text"]


def test_a_validation_without_a_result_is_a_caution(rig):
    rig.engine.genome(263)
    rig.engine.mode("empty")
    job = _started(rig.validate())
    ended = _ended(rig, job["id"])
    assert ended["state"] == "done"
    result = _result(rig, job["id"])
    assert (result["level"], result["sample"], result["result_key"]) == (
        "warning", None, None)
    assert result["sentence"] == ended["outcome_text"] == \
        words.NO_RESULT.format(name=NAME)


def test_a_failed_validation_ends_failed_with_the_engines_sentence(rig, tmp_path):
    rig.engine.genome(263)
    rig.engine.mode("fail")
    ended = _ended(rig, _started(rig.validate())["id"])
    assert ended["state"] == "failed"
    assert ended["outcome_text"].startswith(
        engine.PIPELINE_FAILED.format(name=NAME))
    assert str(tmp_path) not in ended["outcome_text"]
    assert not rig.woken


def test_an_unexpected_failure_names_the_validation_and_the_type(rig):
    with patch.object(engine.OnDemandValidator, "validate",
                      side_effect=RuntimeError("/secret/path")):
        ended = _ended(rig, _started(rig.validate())["id"])
    assert ended["outcome_text"] == (
        "The on-demand validation could not be completed: RuntimeError.")
    again = rig.write("POST", f"/jobs/{ended['id']}/cancel").json()
    assert again["detail"] == ("The on-demand validation has already ended; "
                               "there is nothing to cancel.")
    assert running_validation(rig.data) is None


def test_a_fetched_genome_is_followed(rig):
    """A watched organism's genome is fetched into the installation's cache:
    the application reads the cache again and readiness is asked again, also
    when the validation then fails."""
    (rig.data / "genomes" / "263.fasta").unlink()

    def fetch(target, manager, **_kwargs):
        return rig.engine.genome(263)
    rig.engine.mode("fail")
    with patch.object(engine, "fetch_genome", fetch):
        assert _ended(rig, _started(rig.validate())["id"])["state"] == "failed"
    rig.after.assert_called_once()
    assert len(rig.readiness.rechecks) == 1


def test_a_fetch_that_stored_nothing_is_not_followed(rig):
    """Refused because a preparation runs: the cache did not change."""
    (rig.data / "genomes" / "263.fasta").unlink()
    with preparation_lock(rig.data, "dash", "Run Preparation"):
        ended = _ended(rig, _started(rig.validate())["id"])
    assert ended["state"] == "failed"
    rig.after.assert_not_called()
    assert rig.readiness.rechecks == []


def test_an_unwatched_organisms_genome_changes_no_page(rig):
    """It is kept apart from the cache the pages count."""
    for left in (rig.data / "genomes").glob("562*"):
        left.unlink()

    def fetch(target, manager, **_kwargs):
        path = rig.data / "genomes" / "on_demand" / "562.fasta"
        path.parent.mkdir()
        path.write_text(">g\nACGT\n")
        return path
    with patch.object(engine, "fetch_genome", fetch):
        assert _ended(rig, _started(rig.validate(562))["id"])["state"] == "done"
    rig.after.assert_not_called()
    assert rig.readiness.rechecks == []


def test_an_unknown_job_is_404_with_a_sentence(rig):
    response = rig.get(f"{OFFER}/jobs/nothing")
    assert response.status_code == 404
    assert response.json()["detail"] == words.NO_RESULT_HELD


def test_at_most_50_results_are_kept(rig):
    from nanometa_live.api import on_demand_jobs
    writes = on_demand_jobs.OnDemandWrites(
        rig.hub, rig.config_service, rig.app.state.jobs, rig.readiness)
    result = words.OutcomeWords("s", "info", None, "blast")
    for i in range(60):
        writes._keep(str(i), 263, result)
    assert writes.result("9") is None and writes.result("10") is not None
