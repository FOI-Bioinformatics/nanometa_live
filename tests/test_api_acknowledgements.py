"""Acknowledging an alert over the HTTP API (plan 4g, Task 3).

The fields ``entry`` and ``acknowledgement`` of an alert card and of the
Pathogen Report, the line beside the verdict, ``POST /alerts/acknowledge``
and the event ``alerts.acknowledged``. The reports, the watchlist, the hub
and the run's log are real.
"""

import asyncio
import os
import statistics
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.workflow import acknowledgements as store
from nanometa_live.core.workflow.acknowledgements import ACK_FILE, read_log
from nanometa_live.viewmodels import acknowledgements as va
from tests.test_api_alerts import _isolated  # noqa: F401

pytestmark = pytest.mark.unit

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
API = "/api/v1"
ROUTE = "/alerts/acknowledge"
INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'
EVENT = "alerts.acknowledged"

TULARENSIS = {"taxid": 263, "name": "Francisella tularensis",
              "threat_level": "critical", "alert_threshold": 10}
MALLEI = {"taxid": 13373, "name": "Burkholderia mallei",
          "threat_level": "high", "alert_threshold": 10}
COLI = {"taxid": 562, "name": "Escherichia coli",
        "threat_level": "moderate", "alert_threshold": 10}
#: taxid, name, reads in each of the two barcodes
ROWS = [(263, "Francisella tularensis", 500), (13373, "Burkholderia mallei", 60),
        (562, "Escherichia coli", 300)]


class Backend:
    def __init__(self):
        self.status, self.config = {}, None
        self.on_transition = None
        self.transition = None      # the kind of the one in flight
        self.status_reads = 0

    def get_status(self):
        self.status_reads += 1
        return dict(self.status)

    def transition_kind_in_flight(self):
        if isinstance(self.transition, Exception):
            raise self.transition
        return self.transition

    def transition_in_progress(self):
        return False


def _write_reports(results: Path, rows, samples=("barcode01", "barcode02"),
                   age=120) -> None:
    kraken = results / "kraken2"
    kraken.mkdir(parents=True, exist_ok=True)
    total = sum(reads for _, _, reads in rows)
    text = (f" 5.00\t100\t100\tU\t0\tunclassified\n"
            f"95.00\t{total}\t0\tR\t1\troot\n")
    text += "".join(f" 1.00\t{reads}\t{reads}\tS\t{taxid}\t    {name}\n"
                    for taxid, name, reads in rows)
    back = time.time() - age
    for sample in samples:
        path = kraken / f"{sample}.kraken2.report.txt"
        path.write_text(text)
        os.utime(path, (back, back))
    os.utime(kraken, (back, back))


def _watch(*entries) -> None:
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager)
    manager = get_watchlist_manager()
    manager._entries.clear()
    manager._name_index.clear()
    for entry in entries:
        manager.add_custom_entry({"enabled": True, **entry})
    manager._loaded = True


class Rig:
    """The API over a results folder; ``client`` is this machine, ``lan``
    another computer."""

    def __init__(self, root: Path, results: Path):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub

        self.results = results
        dist = root / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text(INDEX)
        self.backend = Backend()
        service = ConfigService({"main_dir": str(results)},
                                backend=self.backend)
        self.hub = StateHub(self.backend, service)
        app = create_api(self.backend, service, self.hub, frontend_dist=dist)
        self.client = TestClient(app, base_url=LOCAL, client=PEER,
                                 raise_server_exceptions=False)
        self.lan = TestClient(app, base_url=LOCAL, client=LAN_PEER)
        self.bare = TestClient(app, base_url=LOCAL, client=PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie

    def get(self, route, client=None, **params) -> dict:
        response = (client or self.client).get(API + route,
                                               params=params or None)
        assert response.status_code == 200, response.text
        return response.json()

    def cards(self) -> list:
        return self.get("/alerts")["panel"]["cards"]

    def card(self, name) -> dict:
        return next(c for c in self.cards() if c["name"] == name)

    def line(self):
        return self.get("/verdict")["acknowledgements"]

    def post(self, body=None, *, raw=None, client=None):
        kwargs = {"content": raw} if raw is not None else {"json": body}
        return (client or self.client).post(
            API + ROUTE, headers={"Origin": LOCAL}, **kwargs)

    def acknowledge(self, card, *, reads=None, **kwargs):
        return self.post({
            "results_dir": self.get("/alerts")["results_dir"],
            "entry": card["entry"],
            "reads": card["reads"] if reads is None else reads}, **kwargs)

    def log(self):
        store.clear_ack_log_memo()
        return read_log(str(self.results)).records


@pytest.fixture
def rig(_isolated, tmp_path):  # noqa: F811
    results = tmp_path / "results"
    _write_reports(results, ROWS)
    _watch(TULARENSIS, MALLEI, COLI)
    return Rig(tmp_path, results)


def _without_ack(card):
    return {k: v for k, v in card.items() if k != "acknowledgement"}


# --------------------------------------------------------------------------- #
# The card
# --------------------------------------------------------------------------- #

def test_an_action_required_card_offers_the_button(rig):
    card = rig.card("Francisella tularensis")
    assert card["entry"] == {"taxid": 263, "db_taxid": None}
    assert card["acknowledgement"] == {
        "can": True, "text": None, "button": "Acknowledge"}


def test_a_card_below_action_required_has_no_acknowledgement(rig):
    card = rig.card("Escherichia coli")
    assert card["tier"] not in ("critical", "high")
    assert card["entry"] == {"taxid": 562, "db_taxid": None}
    assert card["acknowledgement"] is None


def test_an_acknowledged_card_states_it_and_keeps_its_tone(rig):
    before = rig.get("/alerts")["panel"]
    verdict = rig.get("/verdict")["verdict"]
    card = rig.card("Francisella tularensis")
    response = rig.acknowledge(card)
    assert response.status_code == 200
    assert response.json() == {
        "sentence": "Acknowledged Francisella tularensis at 1,000 reads."}

    after = rig.get("/alerts")["panel"]
    state = next(c for c in after["cards"]
                 if c["name"] == card["name"])["acknowledgement"]
    assert state["can"] is False and state["button"] is None
    assert state["text"].startswith("Acknowledged ")
    assert state["text"].endswith(" at 1,000 reads")
    # Tier, reads, order, report_key and every count are what they were.
    assert [_without_ack(c) for c in after["cards"]] == [
        _without_ack(c) for c in before["cards"]]
    assert {k: v for k, v in after.items() if k != "cards"} == {
        k: v for k, v in before.items() if k != "cards"}
    assert rig.get("/verdict")["verdict"] == verdict
    # The other alert still asks for one.
    assert rig.card("Burkholderia mallei")["acknowledgement"]["can"] is True


def test_more_reads_since_offer_it_again(rig):
    assert rig.acknowledge(rig.card("Francisella tularensis"),
                           reads=400).status_code == 200
    state = rig.card("Francisella tularensis")["acknowledgement"]
    assert state["can"] is True and state["button"] == "Acknowledge again"
    assert state["text"].endswith(" at 400 reads; now 1,000")


def test_a_second_acknowledge_says_already_and_writes_no_line(rig):
    card = rig.card("Francisella tularensis")
    assert rig.acknowledge(card).status_code == 200
    again = rig.acknowledge(card)
    assert again.status_code == 200
    assert again.json()["sentence"] == ("Francisella tularensis was already "
                                        "acknowledged at 1,000 reads.")
    assert len(rig.log()) == 1


def test_an_unreadable_log_is_stated_not_hidden(rig):
    (rig.results / ACK_FILE).mkdir(parents=True)  # a folder cannot be read
    card = rig.card("Francisella tularensis")
    assert card["acknowledgement"] == {
        "can": False, "text": va.LOG_UNREADABLE, "button": None}
    assert rig.line() == va.LOG_UNREADABLE


def test_a_synthetic_taxid_travels_as_the_hit_holds_it(_isolated, tmp_path):  # noqa: F811
    """An entry without an NCBI taxid is keyed by a synthetic number: the
    card names it, the request returns it, the log does not hold it."""
    results = tmp_path / "results"
    _write_reports(results, [(4005020, "Bacillus_A anthracis", 500)])
    _watch({"db_taxid": 4005020, "name": "Bacillus_A anthracis",
            "threat_level": "critical", "alert_threshold": 10})
    rig = Rig(tmp_path, results)
    (card,) = rig.cards()
    assert card["entry"]["db_taxid"] == 4005020
    assert card["entry"]["taxid"] == rig.hub.snapshot(
        ).alerts.action_hits[0].identity[0]
    assert rig.acknowledge(card).status_code == 200
    (record,) = rig.log()
    assert (record.taxid, record.db_taxid) == (None, 4005020)
    assert rig.card(card["name"])["acknowledgement"]["can"] is False


# --------------------------------------------------------------------------- #
# The verdict's line
# --------------------------------------------------------------------------- #

def test_the_verdict_response_carries_the_line_only_under_action_required(
        rig, _isolated):  # noqa: F811
    assert rig.get("/verdict")["verdict"]["state"] == "ACTION_REQUIRED"
    assert rig.line() == "No alerts acknowledged yet"
    rig.acknowledge(rig.card("Francisella tularensis"), reads=400)
    assert rig.line() == ("1 of 2 alerts acknowledged; "
                          "1 has more reads since")
    assert "acknowledgements" not in rig.get("/verdict")["verdict"]

    _watch(COLI)                      # only a moderate entry is left
    rig.hub.tick()
    assert rig.get("/verdict")["verdict"]["state"] != "ACTION_REQUIRED"
    assert rig.line() is None


def test_no_other_verdict_carries_the_line_even_beside_a_hit(rig):
    import dataclasses
    from nanometa_live.api.acknowledgements import verdict_line
    snap = rig.hub.snapshot()
    assert snap.alerts.action_hits and verdict_line(snap)
    other = snap.verdict.model_copy(update={"state": "MONITORING"})
    assert verdict_line(dataclasses.replace(snap, verdict=other)) is None


# --------------------------------------------------------------------------- #
# The Pathogen Report
# --------------------------------------------------------------------------- #

def test_the_report_states_the_same_as_its_card(rig):
    card = rig.card("Francisella tularensis")
    route = f"/alerts/{card['report_key']}/report"
    body = rig.get(route)
    assert body["entry"] == card["entry"]
    assert body["acknowledgement"] == card["acknowledgement"]
    assert body["alert_reads"] == card["reads"] == 1000
    # Opened for one sample the report states that sample's reads; the alert
    # counts all samples, and that is what an acknowledgement names.
    one = rig.get(route, sample="barcode01")
    assert one["report"]["reads"] == 500 and one["alert_reads"] == 1000
    # The sentence that says so is Dash's dialog's.
    for shown in (body, one):
        assert shown["alert_reads_text"] == (
            "The alert counts 1,000 reads in all samples.")

    rig.acknowledge(card)
    assert rig.get(route)["acknowledgement"] == rig.card(
        card["name"])["acknowledgement"]


def test_a_report_below_action_required_offers_nothing(rig):
    card = rig.card("Escherichia coli")
    body = rig.get(f"/alerts/{card['report_key']}/report")
    assert body["entry"] == {"taxid": 562, "db_taxid": None}
    assert body["acknowledgement"] is None and body["alert_reads"] is None
    assert body["alert_reads_text"] is None


def test_a_report_of_an_unwatched_organism_names_no_entry(_isolated, tmp_path):  # noqa: F811
    results = tmp_path / "results"
    _write_reports(results, [*ROWS, (1280, "Staphylococcus aureus", 90)])
    _watch(TULARENSIS)
    body = Rig(tmp_path, results).get("/organisms/1280/report")
    assert body["report"]["state"] == "not_watched"
    assert (body["entry"], body["acknowledgement"], body["alert_reads"],
            body["alert_reads_text"]) == (None, None, None, None)


def test_a_capped_hit_can_be_acknowledged_from_its_report(_isolated, tmp_path):  # noqa: F811
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    n = ALERT_PANEL_CARD_CAP + 4
    results = tmp_path / "results"
    rows = [(700_000 + i, f"Organismus capitatus{i:02d}", 500 - i)
            for i in range(n)]
    _write_reports(results, rows)
    _watch(*({"taxid": t, "name": name, "threat_level": "critical",
              "alert_threshold": 10} for t, name, _ in rows))
    rig = Rig(tmp_path, results)
    shown = {c["name"] for c in rig.cards()}
    assert len(shown) == ALERT_PANEL_CARD_CAP
    watched = rig.get("/organisms")["view"]["watched"]
    hidden = next(w for w in watched if w["name"] not in shown)

    route = f"/watched/{hidden['entry_key']}/report"
    body = rig.get(route)
    assert body["acknowledgement"]["button"] == "Acknowledge"
    response = rig.post({"results_dir": body["results_dir"],
                         "entry": body["entry"],
                         "reads": body["alert_reads"]})
    assert response.status_code == 200
    assert hidden["name"] in response.json()["sentence"]
    assert rig.get(route)["acknowledgement"]["can"] is False
    assert rig.line() == f"1 of {n} alerts acknowledged"


# --------------------------------------------------------------------------- #
# The route: the guard and the refusals
# --------------------------------------------------------------------------- #

def test_the_route_takes_the_guard_and_a_lan_peer_changes_nothing(rig):
    card = rig.card("Francisella tularensis")
    for client in (rig.lan, rig.bare):
        refused = rig.acknowledge(card, client=client)
        assert refused.status_code == 403 and refused.json()["code"]
    no_origin = rig.client.post(API + ROUTE, json={})
    assert no_origin.status_code == 403
    assert not (rig.results / ACK_FILE).exists()
    assert rig.card(card["name"])["acknowledgement"]["can"] is True


def test_a_lan_peer_reads_the_acknowledgement(rig):
    rig.acknowledge(rig.card("Francisella tularensis"))
    card = next(c for c in rig.get("/alerts", rig.lan)["panel"]["cards"]
                if c["name"] == "Francisella tularensis")
    assert card["acknowledgement"]["text"].startswith("Acknowledged ")
    assert rig.get("/verdict", rig.lan)["acknowledgements"] == (
        "1 of 2 alerts acknowledged")


def test_a_malformed_body_is_a_refusal_never_422(rig):
    good = {"results_dir": str(rig.results),
            "entry": {"taxid": 263, "db_taxid": None}, "reads": 1000}
    bad = [None, [], "x", 3, {}, {**good, "entry": None},
           {**good, "entry": [263, None]}, {**good, "entry": {}},
           {**good, "entry": {"taxid": 263}},
           {**good, "entry": {"taxid": "263", "db_taxid": None}},
           {**good, "entry": {"taxid": None, "db_taxid": None}},
           {**good, "entry": {"taxid": True, "db_taxid": None}},
           {**good, "reads": None}, {**good, "reads": "1000"},
           {**good, "reads": -1}, {**good, "reads": 10 ** 30},
           {**good, "reads": 1.5}, {**good, "results_dir": None},
           {**good, "results_dir": 7}, {**good, "results_dir": "a\0b"}]
    responses = [rig.post(body) for body in bad]
    responses += [rig.post(raw=raw) for raw in (
        b"", b"{", b"\xff\xfe", b"[" * 200_000, b'{"reads": NaN}')]
    for i, response in enumerate(responses):
        assert response.status_code == 409, (i, response.text)
        assert response.json() == {
            "code": "invalid", "title": "Not recorded",
            "detail": va.NOT_UNDERSTOOD}, i
    assert not (rig.results / ACK_FILE).exists()


def test_refusals_state_their_cause_and_name_no_path(rig, tmp_path):
    card = rig.card("Francisella tularensis")
    other = rig.post({"results_dir": str(tmp_path / "another"),
                      "entry": card["entry"], "reads": 1000})
    below = rig.acknowledge(rig.card("Escherichia coli"))
    earlier_run = rig.acknowledge(card, reads=card["reads"] + 1)
    (rig.results / "logs").write_text("a file where the folder belongs")
    unwritten = rig.acknowledge(card)
    answers = (other, below, earlier_run, unwritten)
    assert [r.json()["code"] for r in answers] == [
        "folder_changed", "not_an_alert", "alert_changed", "not_recorded"]
    for response in answers:
        assert response.status_code == 409
        assert str(tmp_path) not in response.text


def _lose(rig, monkeypatch):
    rig.results.rename(rig.results.with_name("detached"))


def _unreadable(rig, monkeypatch):
    monkeypatch.setattr("nanometa_live.api.hub.server_verdict", _raise)
    _write_reports(rig.results, ROWS, age=60)     # the tick computes again


def _crashed_and_unreadable(rig, monkeypatch):
    rig.backend.status = {"running": False, "pipeline_status": "error",
                          "errors": ["KRAKEN2 failed"]}
    for report in rig.results.glob("kraken2/*.txt"):
        report.write_text("cut off\n")
        os.utime(report, (time.time() - 60,) * 2)
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()      # no earlier parse stands in


def _raise(*args, **kwargs):
    raise OSError("the results cannot be read")


@pytest.mark.parametrize("state, happen", [
    ("RESULTS_UNAVAILABLE", _lose), ("RESULTS_UNREADABLE", _unreadable),
    ("PIPELINE_ERROR", _crashed_and_unreadable)])
def test_results_not_read_are_never_worded_as_an_alert_that_is_over(
        rig, monkeypatch, state, happen):
    card = rig.card("Francisella tularensis")
    folder = rig.get("/alerts")["results_dir"]
    happen(rig, monkeypatch)
    rig.hub.tick()
    assert rig.get("/verdict")["verdict"]["state"] == state
    refused = rig.post({"results_dir": folder, "entry": card["entry"],
                        "reads": 1000})
    assert refused.status_code == 409
    assert refused.json() == {
        "code": "results_unread", "title": "Not recorded",
        "detail": "Not recorded: the results could not be read. Look at the "
                  "alert again when they can be."}


def test_a_starting_analysis_refuses_an_acknowledgement(rig):
    """An archive of the folder can be running: the line would go with the
    earlier run's log, or make a log in the new one."""
    card = rig.card("Francisella tularensis")
    folder = rig.get("/alerts")["results_dir"]
    rig.backend.transition = "start"
    refused = rig.post({"results_dir": folder, "entry": card["entry"],
                        "reads": 1000})
    assert refused.status_code == 409
    assert refused.json() == {
        "code": "starting", "title": "Not recorded",
        "detail": "Not recorded: an analysis is starting. Look at the alert "
                  "again when it runs."}
    assert not (rig.results / ACK_FILE).exists()


def test_a_start_that_ended_after_the_last_tick_still_refuses(rig):
    """The panel held is of the results before the start."""
    card = rig.card("Francisella tularensis")
    rig.backend.status = {"starting": True}
    rig.hub.tick()
    rig.backend.status = {"running": True}
    assert rig.acknowledge(card).json()["code"] == "starting"
    rig.hub.tick()
    assert rig.acknowledge(card).status_code == 200


def test_a_running_or_stopping_analysis_takes_an_acknowledgement(rig):
    card = rig.card("Francisella tularensis")
    rig.backend.status = {"running": True, "pipeline_status": "running"}
    rig.backend.transition = "stop"
    assert rig.acknowledge(card).status_code == 200


def test_a_transition_that_cannot_be_read_is_not_an_error(rig):
    card = rig.card("Francisella tularensis")
    rig.backend.transition = RuntimeError("no record")
    assert rig.acknowledge(card).status_code == 200


def test_the_request_reads_no_backend_status(rig):
    """``get_status`` can list the input folder, on a drive of any speed."""
    card = rig.card("Francisella tularensis")
    before = rig.backend.status_reads
    assert rig.acknowledge(card).status_code == 200
    assert rig.backend.status_reads == before


def test_the_route_answers_within_200_ms(rig, capsys):
    card = rig.card("Francisella tularensis")
    times = []
    for reads in range(1, 6):
        start = time.perf_counter()
        response = rig.acknowledge(card, reads=reads)
        times.append(time.perf_counter() - start)
        assert response.status_code == 200
    with capsys.disabled():
        print(f"\nPOST {ROUTE}: {statistics.median(times) * 1000:.1f} ms "
              f"(median of 5, load {os.getloadavg()[0]:.1f})")
    assert len(rig.log()) == 5        # each one was a write
    assert statistics.median(times) <= 0.2


# --------------------------------------------------------------------------- #
# The event
# --------------------------------------------------------------------------- #

@pytest.fixture
def composed(rig, tmp_path, monkeypatch):
    """The composed server over the rig's results: (app, backend)."""
    import dash
    from dash import html

    import nanometa_live.web as web
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.core.watchlist.service import reset_watchlist_service
    from nanometa_live.viewmodels.readiness import get_readiness_service

    monkeypatch.setattr(web, "dist_dir", lambda: tmp_path / "dist")
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    readiness = get_readiness_service()
    monkeypatch.setattr(readiness, "on_change", readiness.on_change)
    monkeypatch.setattr(readiness, "ensure_started", lambda: None)
    monkeypatch.setattr(readiness, "submit", lambda *a, **k: None)
    dash_app = dash.Dash("composed")
    dash_app.layout = html.Div()
    backend = Backend()
    app = build_asgi_app(dash_app, backend, {
        "main_dir": str(rig.results), "data_dir": str(tmp_path / "data"),
        "project_dir": str(tmp_path / "project")}, port=PORT)
    _watch(TULARENSIS, MALLEI, COLI)
    yield app
    set_config_service(None)
    reset_watchlist_service()


def _events_during(hub, action, settle=0.5):
    """What a subscriber receives while ``action`` runs in a thread."""
    async def scenario():
        sub = hub.subscribe(asyncio.get_running_loop())
        try:
            result = await asyncio.to_thread(action)
            received = []
            while (event := await sub.get(timeout=settle)) is not None:
                received.append(event)
            return result, received
        finally:
            hub.unsubscribe(sub)
    result, received = asyncio.run(scenario())
    return result, [e for e in received if e.type == EVENT]


def _client(app):
    return TestClient(app, base_url=LOCAL, client=PEER)


def test_an_acknowledgement_is_announced_once(composed):
    body = {"entry": {"taxid": 263, "db_taxid": None}, "reads": 1000}
    with _client(composed) as client:
        assert client.get("/v2/").status_code == 200
        folder = client.get(API + "/alerts").json()["results_dir"]

        def post():
            return client.post(API + ROUTE, headers={"Origin": LOCAL},
                               json={**body, "results_dir": folder})

        response, events = _events_during(composed.state.hub, post)
        assert response.status_code == 200, response.text
        assert [e.data for e in events] == [{}]
        # Already acknowledged: nothing changed, nothing is announced.
        response, events = _events_during(composed.state.hub, post)
        assert response.status_code == 200 and events == []


def _dash_acknowledge(hub):
    snap = hub.snapshot()
    hit = snap.alerts.action_hits[0]
    return va.acknowledge(results_dir=snap.results_dir,
                          shown_dir=snap.results_dir, identity=hit.identity,
                          reads=hit.reads, panel=snap.alerts, made_in="dash",
                          verdict_state=snap.verdict.state,
                          total_reads=snap.verdict_total_reads)


def test_dash_and_the_api_announce_the_same_way(composed, rig):
    hub = composed.state.hub
    with _client(composed):
        outcome, events = _events_during(hub, lambda: _dash_acknowledge(hub))
        assert outcome.code == "recorded"
        assert [e.data for e in events] == [{}]
    # The lifespan removed its listener with the server.
    (rig.results / ACK_FILE).unlink()
    outcome, events = _events_during(hub, lambda: _dash_acknowledge(hub))
    assert outcome.code == "recorded" and events == []


def test_the_answer_does_not_wait_for_a_tick(composed):
    """The hub's events are ordered under the tick's lock; a tick at 96
    samples holds it for some 400 ms, longer than a write may take."""
    hub = composed.state.hub
    with _client(composed):
        hub.snapshot()
        with hub._tick_lock:
            done = threading.Thread(target=lambda: _dash_acknowledge(hub))
            done.start()
            done.join(5)
            assert not done.is_alive()


# --------------------------------------------------------------------------- #
# The tick and the payload
# --------------------------------------------------------------------------- #

def test_the_route_adds_nothing_to_the_tick(rig):
    """A real tick reads no acknowledgement, quiet or after a change of the
    results (recording mocks: the hub catches Exception, so a patch that
    raised could not fail this)."""
    from nanometa_live.api import acknowledgements as api_ack
    with patch.object(api_ack, "read_log", wraps=read_log) as reads, \
            patch.object(va, "summary_line", wraps=va.summary_line) as lines, \
            patch.object(va, "ack_state", wraps=va.ack_state) as states:
        rig.hub.tick()
        rig.hub.tick()
        _write_reports(rig.results, [(263, "Francisella tularensis", 700)],
                       age=60)
        rig.hub.tick()
        assert [m.call_count for m in (reads, lines, states)] == [0, 0, 0]
        rig.get("/alerts")            # the recorder sees the request's read
        assert reads.call_count == 1


def test_the_alerts_payload_at_30_cards(_isolated, tmp_path, capsys):  # noqa: F811
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    results = tmp_path / "results"
    rows = [(700_000 + i, f"Organismus capitatus{i:02d}", 5000 - i)
            for i in range(ALERT_PANEL_CARD_CAP)]
    samples = [f"barcode{n:02d}" for n in range(1, 9)]
    _write_reports(results, rows, samples)
    _watch(*({"taxid": t, "name": name, "threat_level": "critical",
              "alert_threshold": 10} for t, name, _ in rows))
    rig = Rig(tmp_path, results)
    before = len(rig.client.get(API + "/alerts").content)
    for card in rig.cards():
        assert rig.acknowledge(card, reads=1).status_code == 200
    response = rig.client.get(API + "/alerts")
    cards = response.json()["panel"]["cards"]
    assert len(cards) == ALERT_PANEL_CARD_CAP
    assert all(len(c["samples"]) == 5 for c in cards)
    assert all("; now " in c["acknowledgement"]["text"] for c in cards)
    with capsys.disabled():
        print(f"\nGET /alerts at 30 cards: {before:,} bytes, "
              f"{len(response.content):,} with each acknowledged")
    assert len(response.content) <= 40_000
