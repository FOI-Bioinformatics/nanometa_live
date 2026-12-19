"""The Watch star of an organism row (plan 4g, Task 13; design decision 21).

``set_row_watched`` (``viewmodels/organism_watch.py``) puts a report row on
the watchlist or switches the entry it is on or off, for Dash's star and for
``PUT /organisms/{taxid}/watched`` ``{sample, watched}``. It asks for a
state, never a flip; it never switches off an entry that is not certainly
the row. A watched card names its own entry
(``PUT /watchlist/entries/enabled``).
"""

from __future__ import annotations

import os
import statistics
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.api.config_service import set_config_service
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.viewmodels import on_demand as words
from tests.test_api_on_demand import (  # noqa: F401 -- rig and its factory
    MALLEI, NODE, PSEUDOMALLEI, rig, rig_factory)
from tests.test_organisms_watched_matches_verdict import PROFILES

pytestmark = [pytest.mark.unit,
              pytest.mark.skipif(os.name == "nt", reason="POSIX only")]

COLI = "Escherichia coli"
VIEW = "nanometa_live.api.organisms.gather_organisms"


@pytest.fixture
def profile(monkeypatch):
    """Load a database profile ("ncbi" or "gtdb") without any mapping, or
    with ``{ncbi taxid: node}``."""
    def load(name, mappings=None):
        held = {ncbi: SimpleNamespace(db_taxid=node, match_score=1.0)
                for ncbi, node in (mappings or {}).items()}
        collection = SimpleNamespace(mappings=held, profile=PROFILES[name])
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
            lambda: collection)
    return load


def _star(rig, taxid, watched, sample=None, confirmed=None, **kwargs):
    said = {} if confirmed is None else {"confirmed": confirmed}
    return rig.write("PUT", f"/organisms/{taxid}/watched",
                     {"sample": sample, "watched": watched, **said}, **kwargs)


def _changed(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"version", "sentence", "changed"} and body["sentence"]
    return body


def _refused(response, code="invalid"):
    assert response.status_code == 409, response.text
    body = response.json()
    assert (body["code"], body["title"]) == (code, "Watchlist not changed")
    assert body["detail"]
    return body["detail"]


def _entries():
    """{name: entry} of everything the watchlist holds."""
    held = get_watchlist_service().manager.entries_by_id().values()
    return {entry.name: entry for _key, entry in held}


def _add(**entry):
    outcome = get_watchlist_service().add_custom(entry)
    assert outcome.ok, outcome


def _switch(name, on):
    held = get_watchlist_service().manager.entries_by_id()
    [entry_id] = [i for i, (_k, e) in held.items() if e.name == name]
    outcome = get_watchlist_service().set_entries_enabled([entry_id], on)
    assert outcome.ok, outcome


# -- a row no entry is ---------------------------------------------------------

@pytest.mark.parametrize("name", ["ncbi", "gtdb"])
def test_the_star_adds_a_custom_species_once(rig, profile, name):
    profile(name)
    first = _changed(_star(rig, 562, True))
    assert first["sentence"] == f"Added: {COLI}" and first["changed"] is True
    again = _changed(_star(rig, 562, True))
    assert again["version"] == first["version"]
    [record] = get_watchlist_service().state().custom
    assert (record["name"], record["threat_level"], record["alert_threshold"]
            ) == (COLI, "moderate", 10)
    entry = _entries()[COLI]
    assert entry.db_taxid == 562
    [card] = rig.cards(562)
    assert card["name"] == COLI and card["entry_id"]


def test_a_starred_row_is_recorded_by_its_database_number(rig, profile):
    """Owner question 4 of plan 4g, answered 2026-12-19. A row's number is a
    node of the loaded database. On a hybrid (flextaxd) build the taxids are
    NCBI's as a whole while the grafted nodes' are not, and nothing marks
    them, so recording such a number as an NCBI taxid made the preparation
    ask NCBI about it: today those numbers are mostly unassigned, and once
    one is assigned it is another organism's. The row is now recorded by its
    database number on every database, and its genome is looked up by name."""
    profile("ncbi")
    _changed(_star(rig, 562, True))
    entry = _entries()[COLI]
    assert entry.db_taxid == 562
    [record] = get_watchlist_service().state().custom
    assert record.get("db_taxid") == 562
    assert not record.get("taxid") and not record.get("taxid_ncbi")


def test_the_name_is_the_one_of_the_samples_report(rig, profile):
    profile("ncbi")
    _changed(_star(rig, 1423, True, sample="barcode02"))
    assert "Bacillus subtilis" in _entries()


# -- the state asked for -------------------------------------------------------

def test_asking_for_the_held_state_changes_nothing(rig, profile):
    profile("ncbi")
    service = get_watchlist_service()
    before, state = service.version, service.state()
    on = _changed(_star(rig, 263, True))
    off = _changed(_star(rig, 562, False))
    assert on["version"] == off["version"] == service.version == before
    assert service.state() == state
    assert on["changed"] is off["changed"] is False
    assert "already" in on["sentence"] and "not on" in off["sentence"]


def test_a_switched_off_entry_is_switched_on_not_added(rig, profile):
    profile("ncbi")
    _switch("Francisella tularensis", False)
    _changed(_star(rig, 263, True))
    assert _entries()["Francisella tularensis"].enabled
    assert get_watchlist_service().state().custom == []


def test_a_switched_off_entry_of_the_rows_name_is_switched_on(rig, profile):
    """Without a mapping the GTDB row's number says nothing of the entry,
    and adding the species was refused as "already on the watchlist"."""
    profile("gtdb")
    _switch("Francisella tularensis", False)
    _changed(_star(rig, 263, True))
    assert _entries()["Francisella tularensis"].enabled
    assert get_watchlist_service().state().custom == []


def test_a_rows_own_entry_is_switched_off(rig, profile):
    profile("ncbi")
    body = _changed(_star(rig, 263, False, confirmed=True))
    assert body["sentence"].startswith("Francisella tularensis is off.")
    assert not _entries()["Francisella tularensis"].enabled


# -- an entry behind a present alert (rulings R30 and R32) ---------------------

TULARENSIS = "Francisella tularensis"
GONE = "Francisella tularensis is off. Its alert is no longer raised."
ASK_TITLE = "Switch off an organism with a present alert?"
#: The four stars: of a report row and of a watched card, in /v2 and in Dash.
WAYS = ["row", "card", "dash row", "dash card"]


def _asked_with(reads):
    return (f"{TULARENSIS} has a present alert with {reads:,} reads. If it is "
            "switched off, its alert is no longer raised and the verdict no "
            "longer counts it. The other organisms on the watchlist are still "
            "watched.")


def _in_dash(rig, kind, ident, wanted, dir_seen=True):
    """A star pressed in Dash, in a tab that has seen the results folder or
    not: (toast or no_update, the question's Store value or no_update)."""
    from nanometa_live.app.tabs import main_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    set_config_service(rig.config_service)
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "main-watchlist-store.data", input_contains=kind)
    star = {"type": kind, **ident}
    with patch.object(main_tab, "ctx", MagicMock(
            triggered_id=star, triggered=[{"value": 1}])):
        return tuple(fn([1], [star], [wanted], {
            "dir": str(rig.results), "dir_seen": dir_seen}, {
            "results_output_directory": str(rig.results)}, None)[i]
            for i in (1, 3))


def _answer_in_dash(rig, question, button):
    """The question's button pressed in Dash: (toast, what the Store of the
    question then holds)."""
    from nanometa_live.app.tabs import main_tab, watch_confirm
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "main-watchlist-store.data", input_contains=button)
    with patch.object(watch_confirm, "ctx", MagicMock(
            triggered_id=button, triggered=[{"value": 1}])):
        answer = fn(1, 1, question, {
            "results_output_directory": str(rig.results)})
    return answer[1], answer[3]


def _press_off(rig, way, card, confirmed=False):
    """The star of *F. tularensis* pressed: the answer as (code, title,
    sentence), code "ok" when it was done; a Dash press also confirms."""
    if way.startswith("dash"):
        kind, ident = (("toggle-watch", {"taxid": 263}) if way == "dash row"
                       else ("toggle-watch-entry", {"key": card["entry_key"]}))
        toast, question = _in_dash(rig, kind, ident, "off")
        if confirmed:
            toast, after = _answer_in_dash(rig, question, "watch-confirm-off")
            assert after is None and toast["type"] == "info"
            return "ok", toast["title"], toast["message"]
        return "confirm_alert", question["title"], question["question"]
    said = {"confirmed": True} if confirmed else {}
    if way == "row":
        response = rig.write("PUT", "/organisms/263/watched",
                             {"sample": None, "watched": False, **said})
    else:
        response = rig.write("PUT", "/watchlist/entries/enabled", {
            "entry_ids": [card["entry_id"]], "enabled": False,
            "confirmed": confirmed})
    body = response.json()
    if response.status_code == 200:
        return "ok", "Watchlist changed", body["sentence"]
    assert response.status_code == 409, response.text
    return body["code"], body["title"], body["detail"]


def _state_of(rig):
    rig.hub.tick()
    verdict = rig.get("/verdict").json()["verdict"]["state"]
    return verdict, get_watchlist_service().version, _entries()[TULARENSIS].enabled


@pytest.mark.parametrize("way", WAYS)
def test_the_star_asks_before_it_ends_a_present_alert(rig, profile, way):
    """A present alarm must not end by one press, nor without a word. Until
    it is confirmed the verdict and the watchlist stay as they are."""
    profile("ncbi")
    before = _state_of(rig)
    assert before[0] == "ACTION_REQUIRED" and before[2]
    [hit] = [h for h in rig.hub.snapshot().alerts.action_hits
             if h.name == TULARENSIS]
    [card] = rig.cards(263)
    assert _press_off(rig, way, card) == (
        "confirm_alert", ASK_TITLE, _asked_with(hit.reads))
    assert _state_of(rig) == before

    assert _press_off(rig, way, card, confirmed=True) == (
        "ok", "Watchlist changed", GONE)
    after = _state_of(rig)
    assert after[0] != "ACTION_REQUIRED" and not after[2]


def test_keep_watching_in_dash_changes_nothing(rig, profile):
    from dash import no_update
    profile("ncbi")
    before = _state_of(rig)
    _toast, question = _in_dash(rig, "toggle-watch", {"taxid": 263}, "off")
    assert _answer_in_dash(rig, question, "watch-confirm-keep") == (
        no_update, None)
    assert _state_of(rig) == before


def test_the_question_of_dash_is_drawn_and_closed():
    from nanometa_live.app.tabs import main_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "watch-confirm-modal.is_open")
    assert fn({"title": "T?", "question": "Q.", "entry_id": "x", "id": "1"}
              ) == (True, "T?", "Q.")
    assert fn(None)[0] is False


@pytest.mark.parametrize("button", ["watch-confirm-off", "watch-confirm-keep"])
def test_dash_takes_no_confirmation_from_another_computer(rig, profile, button):
    from nanometa_live.app.tabs import watch_confirm
    profile("ncbi")
    before = _state_of(rig)
    _toast, question = _in_dash(rig, "toggle-watch", {"taxid": 263}, "off")
    with patch.object(watch_confirm, "remote_refusal",
                      return_value=("Change refused", "SENTINEL", "warning")):
        toast, after = _answer_in_dash(rig, question, button)
    assert after is None and (button.endswith("keep")
                              or toast["message"] == "SENTINEL")
    assert _state_of(rig) == before


def test_the_watchlist_pages_own_switches_do_not_ask(rig, profile):
    """The page names the entry it switches off, and Disable All asks by
    itself; only a star sends ``confirmed``."""
    profile("ncbi")
    rig.hub.tick()
    [card] = rig.cards(263)
    body = _changed(rig.write("PUT", "/watchlist/entries/enabled", {
        "entry_ids": [card["entry_id"]], "enabled": False}))
    assert body["sentence"] == GONE
    _switch(TULARENSIS, True)
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"all": True, "enabled": False}))


def test_a_moderate_alert_ends_with_a_word_and_no_question(rig, profile):
    """It does not put the verdict in ACTION REQUIRED."""
    profile("ncbi")
    _add(name=COLI, taxid=562, threat_level="moderate", alert_threshold=1)
    rig.hub.tick()
    assert (562, None) in rig.hub.snapshot().alerts.above_threshold
    assert _changed(_star(rig, 562, False))["sentence"] == (
        f"{COLI} is off. Its alert is no longer raised.")


def test_an_entry_that_is_off_already_is_not_asked_about(rig, profile):
    """The alerts held can be one tick older than the watchlist."""
    profile("ncbi")
    rig.hub.tick()
    [card] = rig.cards(263)
    _switch(TULARENSIS, False)
    body = _changed(rig.write("PUT", "/watchlist/entries/enabled", {
        "entry_ids": [card["entry_id"]], "enabled": False,
        "confirmed": False}))
    assert body["changed"] is False


@pytest.mark.parametrize("extra", [
    {"confirmed": "yes"}, {"confirmed": None}])
def test_a_confirmation_that_is_no_boolean_is_refused(rig, extra):
    [card] = rig.cards(263)
    _refused(rig.write("PUT", "/organisms/263/watched",
                       {"sample": None, "watched": False, **extra}))
    _refused(rig.write("PUT", "/watchlist/entries/enabled", {
        "entry_ids": [card["entry_id"]], "enabled": False, **extra}))
    assert _entries()[TULARENSIS].enabled


def test_a_question_is_of_one_entry(rig):
    [card] = rig.cards(263)
    _refused(rig.write("PUT", "/watchlist/entries/enabled", {
        "entry_ids": [card["entry_id"], "x" * 20], "enabled": False,
        "confirmed": False}))
    _refused(rig.write("PUT", "/watchlist/entries/enabled", {
        "all": True, "enabled": False, "confirmed": False}))
    assert _entries()[TULARENSIS].enabled


def test_switching_off_an_organism_without_an_alert_says_only_that(rig, profile):
    from dash import no_update
    profile("ncbi")
    _add(name=COLI, taxid=562, threat_level="high", alert_threshold=10 ** 6)
    rig.hub.tick()
    assert _changed(_star(rig, 562, False))["sentence"] == f"{COLI} is off."
    _switch(COLI, True)
    [card] = rig.cards(562)
    assert _in_dash(rig, "toggle-watch-entry", {"key": card["entry_key"]},
                    "off") == (no_update, no_update)
    assert not _entries()[COLI].enabled


# -- an alert that cannot be ruled out (re-review of plan 4g) -------------------

UNCHECKED_TITLE = "Switch off a watched organism?"
UNCHECKED = (f"It could not be checked whether {TULARENSIS} is behind a "
             "present alert. If it is switched off, no alert is raised for it "
             "and the verdict does not count it.")


def _unread(rig, monkeypatch, case):
    """The results can no longer be read, after they raised an alarm."""
    from nanometa_live.viewmodels import organism_watch, verdict
    if case == "folder gone":
        rig.results.rename(rig.results.with_name("moved"))
    else:
        module, name = {"unreadable": (verdict, "load_kraken_data"),
                        "no verdict": (organism_watch, "gather_verdict")}[case]
        monkeypatch.setattr(module, name, MagicMock(
            side_effect=OSError("/secret/place")))


@pytest.mark.parametrize("case", ["folder gone", "unreadable", "no verdict"])
@pytest.mark.parametrize("way", WAYS)
def test_the_star_asks_when_no_alert_can_be_ruled_out(
        rig, profile, monkeypatch, way, case):
    """The organism's alarm is not seen, and would not be back with the
    results."""
    profile("ncbi")
    assert _state_of(rig)[0] == "ACTION_REQUIRED"
    [card] = rig.cards(263)
    _unread(rig, monkeypatch, case)
    if (way, case) == ("row", "folder gone"):
        # There is no row to press: the route refuses, nothing is changed.
        _refused(_star(rig, 263, False, confirmed=True))
        assert _entries()[TULARENSIS].enabled
        return
    assert _press_off(rig, way, card) == (
        "confirm_alert", UNCHECKED_TITLE, UNCHECKED)
    assert _entries()[TULARENSIS].enabled
    assert _press_off(rig, way, card, confirmed=True) == (
        "ok", "Watchlist changed", f"{TULARENSIS} is off.")
    assert not _entries()[TULARENSIS].enabled


def _card_star(rig, way, card, dir_seen=True):
    """The star of a watched card pressed, without a confirmation: the
    question, or None."""
    if way == "dash":
        question = _in_dash(rig, "toggle-watch-entry",
                            {"key": card["entry_key"]}, "off", dir_seen)[1]
        return question["question"] if isinstance(question, dict) else None
    response = rig.write("PUT", "/watchlist/entries/enabled", {
        "entry_ids": [card["entry_id"]], "enabled": False, "confirmed": False})
    assert response.status_code in (200, 409), response.text
    return response.json().get("detail")


@pytest.mark.parametrize("way", ["v2", "dash"])
def test_a_report_that_cannot_be_read_rules_no_alert_out(rig, profile, way):
    """The others can, and raise none for the organism."""
    profile("ncbi")
    _add(name=COLI, taxid=562, threat_level="high", alert_threshold=10 ** 6)
    path = rig.results / "kraken2" / "barcode03.kraken2.report.txt"
    path.write_text("not a report at all, and no table either\n")
    then = time.time() - 30
    os.utime(path, (then, then))
    rig.hub.tick()
    [card] = rig.cards(562)
    assert _card_star(rig, way, card).startswith(
        f"It could not be checked whether {COLI} is behind a present alert.")
    assert _entries()[COLI].enabled


@pytest.mark.parametrize("way", ["v2", "dash"])
def test_an_organism_that_raises_no_action_required_is_not_asked_about(
        rig, profile, monkeypatch, way):
    """Whatever its results hold, the verdict does not rest on it."""
    profile("ncbi")
    _add(name=COLI, taxid=562, threat_level="moderate", alert_threshold=1)
    rig.hub.tick()
    [card] = rig.cards(562)
    _unread(rig, monkeypatch, "folder gone")
    assert _card_star(rig, way, card) is None
    assert not _entries()[COLI].enabled


@pytest.mark.parametrize("way", ["v2", "dash"])
def test_a_project_without_a_run_is_not_asked_about(
        rig, profile, monkeypatch, way):
    """Its results folder was never there, and nothing is running."""
    from dataclasses import replace
    profile("ncbi")
    [card] = rig.cards(263)
    _unread(rig, monkeypatch, "folder gone")
    held = replace(rig.hub.snapshot(), dir_seen=False)
    monkeypatch.setattr(rig.hub, "snapshot", lambda: held)
    assert _card_star(rig, way, card, dir_seen=False) is None
    assert not _entries()[TULARENSIS].enabled


@pytest.mark.parametrize("way", ["v2", "dash"])
def test_the_second_organism_of_a_node_is_asked_about_at_once(rig, profile, way):
    """The alert of a node that two organisms share carries one of them; once
    that one is off it carries the other, before the next hub tick too."""
    profile("ncbi")
    for name, taxid in ((MALLEI, 13373), (PSEUDOMALLEI, 28450)):
        _add(name=name, taxid=taxid, db_taxid=NODE, threat_level="critical",
             alert_threshold=1)
    rig.hub.tick()
    cards = {card["name"]: card for card in rig.cards(NODE)}
    [first] = [hit.name for hit in rig.hub.snapshot().alerts.action_hits
               if hit.name in cards]
    second = PSEUDOMALLEI if first == MALLEI else MALLEI
    assert _card_star(rig, way, cards[first]).startswith(
        f"{first} has a present alert with ")
    _switch(first, False)
    assert _card_star(rig, way, cards[second]).startswith(
        f"{second} has a present alert with ")
    assert _entries()[second].enabled


# -- an entry that is not certainly the row ------------------------------------

def test_a_colliding_number_does_not_switch_another_organism_off(rig, profile):
    """A GTDB node 562 that is another species than the watched organism
    with NCBI taxid 562."""
    profile("gtdb")
    _add(name="Shigella ficta", taxid=562)
    before = get_watchlist_service().version
    off = _changed(_star(rig, 562, False))
    assert COLI in off["sentence"] and off["version"] == before
    assert _entries()["Shigella ficta"].enabled
    _changed(_star(rig, 562, True))
    assert _entries()["Shigella ficta"].enabled
    assert _entries()[COLI].db_taxid == 562


def test_an_entry_with_a_node_of_its_own_is_not_the_row_of_its_ncbi_taxid(
        rig, profile):
    """E. coli_E (562, node 4000001) is not the row 562."""
    profile("ncbi")
    _add(name="Escherichia coli_E", taxid=562, db_taxid=4000001)
    _switch("Escherichia coli_E", False)
    _changed(_star(rig, 562, True))
    assert not _entries()["Escherichia coli_E"].enabled
    added = _entries()[COLI]
    assert (added.db_taxid, added.enabled) == (562, True)
    assert not is_real_ncbi_taxid(added.taxid)   # the row's node, not NCBI's
    _changed(_star(rig, 562, False))
    assert not _entries()[COLI].enabled


def test_a_row_counted_by_name_is_not_switched_off(rig, profile):
    """The watched card counts the row by its name; its own star names the
    entry, the row's number does not."""
    profile("gtdb")
    assert rig.cards(263)
    detail = _refused(_star(rig, 263, False))
    assert "Francisella tularensis" in detail and "card" in detail
    assert _entries()["Francisella tularensis"].enabled
    _changed(_star(rig, 263, True))                  # watched already
    assert get_watchlist_service().state().custom == []


def test_a_number_two_watched_organisms_share_is_not_switched_off(rig):
    ids = rig.watch_a_shared_node()
    detail = _refused(_star(rig, NODE, False))
    assert MALLEI in detail and PSEUDOMALLEI in detail
    assert _entries()[MALLEI].enabled and _entries()[PSEUDOMALLEI].enabled
    # The watched card names its own entry.
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"entry_ids": [ids[MALLEI]], "enabled": False}))
    assert not _entries()[MALLEI].enabled and _entries()[PSEUDOMALLEI].enabled
    # One is left: the row is that one.
    _changed(_star(rig, NODE, False))
    assert not _entries()[PSEUDOMALLEI].enabled
    # Both off: the one the row is named for comes back.
    _changed(_star(rig, NODE, True))
    assert not _entries()[MALLEI].enabled and _entries()[PSEUDOMALLEI].enabled


# -- the entry that counts the row when it is on (review of Task 13) ------------

def _report(rig, *rows):
    """barcode01 holds these ``(rank, taxid, name, reads)`` and nothing else;
    barcode02's report is removed."""
    total = sum(r[3] for r in rows)
    lines = [f"100.00\t{total}\t0\tR\t1\troot"]
    lines += [f"{100 * reads / total:6.2f}\t{reads}\t{reads}\t{rank}\t{taxid}\t  {name}"
              for rank, taxid, name, reads in rows]
    kraken = rig.results / "kraken2"
    (kraken / "barcode02.kraken2.report.txt").unlink(missing_ok=True)
    path = kraken / "barcode01.kraken2.report.txt"
    path.write_text("\n".join(lines) + "\n")
    then = time.time() - 30
    os.utime(path, (then, then))
    rig.hub.tick()


def _verdict(rig):
    rig.hub.tick()
    return rig.get("/verdict").json()["verdict"]["state"]


AURIS = {"name": "Candida auris", "taxid": 498019,
         "names_alt": ["Candidozyma auris"]}
CASES = {
    "suffix": ((4005020, "Bacillus_A anthracis"),
               {"name": "Bacillus anthracis", "taxid": 1392}, "gtdb", {}),
    "no_profile": ((4005020, "Bacillus_A anthracis"),
                   {"name": "Bacillus anthracis", "taxid": 1392}, None, {}),
    "alternative_name": ((4007000, "Candidozyma auris"), AURIS, "gtdb", {}),
    "mapped": ((4005020, "Bacillus_A anthracis"),
               {"name": "Anthrax bacillus", "taxid": 1392}, "gtdb",
               {1392: 4005020}),
    # A node that another database gave it says nothing of this one.
    "another_databases_node": (
        (4005020, "Bacillus_A anthracis"),
        {"name": "Bacillus anthracis", "taxid": 1392, "db_taxid": 77},
        "gtdb", {}),
}


@pytest.mark.parametrize("case", CASES)
def test_off_then_on_brings_the_same_entry_back(rig, profile, case):
    """Switched off by its card's star and on again by the row's: a moderate
    species added in its place took the verdict from ACTION REQUIRED to
    MONITORING."""
    (node, row), entry, name, mappings = CASES[case]
    if name is not None:
        profile(name, mappings)
    _report(rig, ("S", node, row, 1200))
    _add(threat_level="critical", alert_threshold=10, **entry)
    before = get_watchlist_service().state().custom
    assert _verdict(rig) == "ACTION_REQUIRED"
    [card] = rig.cards(node)
    _changed(rig.write("PUT", "/watchlist/entries/enabled",
                       {"entry_ids": [card["entry_id"]], "enabled": False}))
    assert _verdict(rig) == "ALL_CLEAR"

    assert _changed(_star(rig, node, True))["sentence"] == f"{entry['name']} is on."
    assert get_watchlist_service().state().custom == before
    assert rig.cards(node)[0]["entry_id"] == card["entry_id"]
    assert _verdict(rig) == "ACTION_REQUIRED"


def test_a_row_that_an_entry_counts_by_a_looser_form_is_not_added(rig, profile):
    """The verdict counts Escherichia coli_D for a watched E. coli, the page
    does not: a species of the row's exact name would take the row from it."""
    profile("gtdb")
    _report(rig, ("S", 4000010, "Escherichia coli_D", 1200))
    _add(name=COLI, taxid=562, threat_level="critical")
    assert _verdict(rig) == "ACTION_REQUIRED"
    body = _changed(_star(rig, 4000010, True))
    assert COLI in body["sentence"] and body["changed"] is False
    assert _verdict(rig) == "ACTION_REQUIRED"


# kind: (the report's rows, the critical entry, its node in the mapping and,
# for some, a genus entry that is on and counts the row by a part of its name)
NEVER_LOWER = {
    "suffix": ([("S", 4005020, "Bacillus_A anthracis", 8)],
               {"name": "Bacillus anthracis", "taxid": 1392}, 4005020),
    "alternative_name": ([("S", 4007000, "Candidozyma auris", 8)], AURIS,
                         4007000),
    "mapped": ([("S", 4005020, "Bacillus_A anthracis", 8)],
               {"name": "Anthrax bacillus", "taxid": 1392}, 4005020),
    "mapped_to_another_node": (
        [("S", 4001001, "Clostridium botulinum_B", 8)],
        {"name": "Clostridium botulinum", "taxid": 1491}, 4001000),
    "subspecies": ([("S1", 4002001, "Examplea fictiva subsp. minor", 8)],
                   {"name": "Examplea fictiva", "taxid": 999001}, 4002000),
    "subspecies_and_species": (
        [("S1", 4002001, "Examplea fictiva subsp. minor", 8),
         ("S", 4002000, "Examplea fictiva", 9)],
        {"name": "Examplea fictiva", "taxid": 999001}, 4002000),
    # The row's number is the entry's only by a mapping (its other node
    # stands for an entry written for another database).
    "genus_on": ([("S", 782, "Rickettsia prowazekii", 8)],
                 {"name": "Rickettsia prowazekii", "taxid": 782}, 782,
                 {"name": "Rickettsia", "taxid": 780}),
    "genus_on_another_databases_node": (
        [("S", 3052480, "Orthohantavirus hantanense", 8)],
        {"name": "Orthohantavirus hantanense", "taxid": 3052480,
         "db_taxid": 77}, 3052480,
        {"name": "Orthohantavirus", "taxid": 1980442}),
}


def _load(monkeypatch, profile, mapping, entry, node):
    if mapping == "none":
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
            lambda: None)
    else:
        profile("gtdb", {entry["taxid"]: node} if mapping == "loaded" else {})


@pytest.mark.parametrize("mapping", ["loaded", "empty", "none"])
@pytest.mark.parametrize("kind", NEVER_LOWER)
def test_a_press_never_lowers_an_alarm(rig, profile, monkeypatch, kind, mapping):
    """Ruling R26: pressed on the row while the entry is on, and after the
    entry was switched off, twice each. The entry alarms from 3 reads and the
    row holds 8, so the default threshold of 10 would lower it as well."""
    rows, entry, node, *genus = NEVER_LOWER[kind]
    _load(monkeypatch, profile, mapping, entry, node)
    _report(rig, *rows, ("S", 4009000, "Ficta communis", 1000))
    _add(threat_level="critical", alert_threshold=3, action_required="Call",
         **entry)
    for other in genus:
        _add(threat_level="moderate", alert_threshold=3, **other)
    alarmed = not (kind == "mapped" and mapping != "loaded")
    assert (_verdict(rig) == "ACTION_REQUIRED") is alarmed
    row = rows[0][1]
    said = []

    def press():
        said.append(_changed(_star(rig, row, True))["sentence"])
        if alarmed:
            assert _verdict(rig) == "ACTION_REQUIRED", said

    press()
    press()
    for held in list(_entries().values()):
        # The rest stay on, so that the results are still screened.
        if held.enabled and held.name not in (
                "Francisella tularensis", *(g["name"] for g in genus)):
            _switch(held.name, False)
    assert _verdict(rig) == ("MONITORING" if genus else "ALL_CLEAR")
    press()
    press()


@pytest.mark.parametrize("mapping", ["loaded", "none"])
def test_a_species_of_another_node_that_an_entry_counts_is_not_added(
        rig, profile, monkeypatch, mapping):
    """The verdict counts by the name whatever node the entry is mapped to."""
    rows, entry, node = NEVER_LOWER["mapped_to_another_node"]
    _load(monkeypatch, profile, mapping, entry, node)
    _report(rig, *rows)
    _add(threat_level="critical", **entry)
    custom = get_watchlist_service().state().custom
    body = _changed(_star(rig, 4001001, True))
    assert body["changed"] is False and entry["name"] in body["sentence"]
    assert get_watchlist_service().state().custom == custom


@pytest.mark.parametrize("mapped", [True, False])
@pytest.mark.parametrize("on", [True, False])
def test_an_added_species_takes_the_level_of_the_related_entry(
        rig, profile, on, mapped):
    """A subspecies is an organism of its own beside its species, whether
    that is on or off and whatever node it is mapped to."""
    rows, entry, node = NEVER_LOWER["subspecies"]
    profile("gtdb", {entry["taxid"]: node} if mapped else {})
    _report(rig, *rows)
    _add(threat_level="critical", alert_threshold=3, action_required="Call",
         **entry)
    _switch(entry["name"], on)
    name = rows[0][2]
    body = _changed(_star(rig, rows[0][1], True))
    assert body["sentence"] == (
        f"Added: {name}, with the threat level of Examplea fictiva.")
    added = _entries()[name]
    assert (added.threat_level.value, added.alert_threshold,
            added.action_required) == ("critical", 3, "Call")
    assert _entries()["Examplea fictiva"].enabled is on


@pytest.mark.parametrize("mapped", [True, False])
def test_an_entry_switched_on_for_another_row_says_where_the_reads_go(
        rig, profile, mapped):
    """The verdict counts Escherichia coli_D for E. coli and its card does
    not, so the row's star stays as it is."""
    profile("gtdb", {562: 4000001} if mapped else {})
    _report(rig, ("S", 4000010, "Escherichia coli_D", 1200))
    _add(name=COLI, taxid=562, threat_level="critical")
    _switch(COLI, False)
    body = _changed(_star(rig, 4000010, True))
    assert body["sentence"] == (
        f"{COLI} is on; the reads of this row are counted there.")


def test_an_entry_below_the_one_that_counts_the_row_is_not_switched_on(
        rig, profile):
    """Switched on, the moderate entry of the row's own taxid would take it
    from the critical one."""
    profile("gtdb")
    _report(rig, ("S", 4000010, "Escherichia coli_D", 1200))
    _add(name=COLI, taxid=562, threat_level="critical")
    _add(name="Escherichia coli_D", taxid=999010, db_taxid=4000010)
    _switch("Escherichia coli_D", False)
    assert _verdict(rig) == "ACTION_REQUIRED"
    detail = _refused(_star(rig, 4000010, True))
    assert COLI in detail and "Escherichia coli_D" in detail
    assert _verdict(rig) == "ACTION_REQUIRED"


def test_several_switched_off_entries_are_named_not_guessed(rig, profile):
    """Neither has the row's name: switching one on would be a guess."""
    profile("gtdb")
    for n, name in enumerate(("Alpha one", "Beta two")):
        _add(name=name, taxid=990001 + n, db_taxid=562)
        _switch(name, False)
    before = get_watchlist_service().version
    detail = _refused(_star(rig, 562, True))
    assert "Alpha one" in detail and "Beta two" in detail
    assert get_watchlist_service().version == before


# -- ranks the verdict does not read (ruling R25) --------------------------------

@pytest.mark.parametrize("rank, word", [("G", "a genus"), ("F", "a family")])
def test_a_row_above_species_is_not_watched(rig, profile, rank, word):
    profile("ncbi")
    _report(rig, (rank, 1386, "Bacillus", 1200), ("S", 1423, "Bacillus subtilis", 900))
    before = get_watchlist_service().version
    detail = _refused(_star(rig, 1386, True))
    assert detail == (f"Bacillus is {word}; the star watches species. To "
                      "watch it, use Add Custom Species on the Watchlist "
                      "page.")
    view = rig.get("/organisms").json()["view"]
    assert view["watch_ranks"] == ["S", "S1", "S2", "S3"]
    assert {r["rank"] for r in view["rows"]} == {rank, "S"}
    assert get_watchlist_service().version == before


def test_a_genus_that_a_watched_entry_counts_can_be_switched_off(rig, profile):
    profile("ncbi")
    _report(rig, ("G", 1386, "Bacillus", 1200), ("S", 1423, "Bacillus subtilis", 900))
    _add(name="Bacillus", taxid=1386)
    assert "already" in _changed(_star(rig, 1386, True))["sentence"]
    _changed(_star(rig, 1386, False))
    assert not _entries()["Bacillus"].enabled


def test_dash_offers_the_star_where_the_route_takes_it():
    from nanometa_live.app.tabs.organisms_render import (
        _organism_card_data, card_cols)
    from nanometa_live.viewmodels.organisms import OrganismRow
    for rank, watched, offered in (("G", False, False), ("F", False, False),
                                   ("S", False, True), ("S1", False, True),
                                   ("G", True, True)):
        row = OrganismRow(taxid=1386, name="Bacillus", rank=rank, reads=9,
                          abundance=1.0, abundance_text="1.0%",
                          read_support="low", watched=watched)
        [col] = card_cols([_organism_card_data(row)])
        assert ("toggle-watch" in str(col)) is offered, rank


# -- Dash and the route --------------------------------------------------------

@pytest.mark.parametrize("taxid, wanted, said", [
    (263, "on", "already"), (562, "off", "not on the watchlist")])
def test_a_press_that_changes_nothing_says_so_in_dash(rig, profile, taxid,
                                                      wanted, said):
    from nanometa_live.app.tabs import main_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    profile("ncbi")
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "main-watchlist-store.data",
                         input_contains="toggle-watch")
    star = {"type": "toggle-watch", "taxid": taxid}
    with patch.object(main_tab, "ctx", MagicMock(
            triggered_id=star, triggered=[{"value": 1}])):
        _store, toast, _state, _question = fn([1], [star], [wanted], [],
                                   {"results_output_directory": str(rig.results)}, None)
    assert said in toast["message"] and toast["type"] == "info"
    assert toast["title"] == "Watchlist not changed"


@pytest.mark.parametrize("name", ["ncbi", "gtdb"])
def test_dash_and_the_route_add_the_same_entry(rig, profile, name):
    from nanometa_live.app.tabs import main_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    profile(name)
    _changed(_star(rig, 562, True))
    [of_the_route] = get_watchlist_service().state().custom
    [card] = rig.cards(562)
    assert get_watchlist_service().remove_custom(card["entry_id"]).ok

    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "main-watchlist-store.data",
                         input_contains="toggle-watch")
    star = {"type": "toggle-watch", "taxid": 562}
    config = {"results_output_directory": str(rig.results)}
    with patch.object(main_tab, "ctx", MagicMock(
            triggered_id=star, triggered=[{"value": 1}])):
        _store, toast, _state, _question = fn([1], [star], ["on"], [], config, None)
    assert (toast["title"], toast["message"], toast["type"]) == (
        "Watchlist changed", f"Added: {COLI}", "info")
    [of_dash] = get_watchlist_service().state().custom
    assert of_dash == of_the_route


# -- the route -----------------------------------------------------------------

def test_the_watch_route_takes_the_guard(rig):
    before = get_watchlist_service().version
    response = rig.client.put("/api/v1/organisms/562/watched",
                              json={"sample": None, "watched": True},
                              headers={"Origin": "http://evil.example"})
    assert response.status_code == 403
    assert get_watchlist_service().version == before


def test_a_lan_peer_changes_nothing(rig):
    rig.lan.cookies = rig.client.cookies
    before = get_watchlist_service().version
    response = _star(rig, 562, True, client=rig.lan)
    assert response.status_code == 403 and response.json()["detail"]
    assert get_watchlist_service().version == before


@pytest.mark.parametrize("raw", [
    b"", b"{", b"[]", b"null", b"\xff", b'{"sample": null}',
    b'{"sample": null, "watched": "true"}', b'{"sample": null, "watched": 1}',
    b'{"sample": 3, "watched": true}', b'{"sample": ["a"], "watched": true}'])
def test_a_malformed_body_is_a_refusal_never_422(rig, raw):
    before = get_watchlist_service().version
    _refused(rig.write("PUT", "/organisms/562/watched", raw=raw))
    assert get_watchlist_service().version == before


def test_an_unknown_sample_or_taxid_is_refused_and_changes_nothing(rig):
    before = get_watchlist_service().version
    with patch(VIEW) as gather:
        for sample in ("barcode99", "../barcode01", "all"):
            assert _refused(_star(rig, 562, True, sample=sample)
                            ) == words.UNKNOWN_SAMPLE
        for taxid in ("abc", "-1", "0", "9" * 40):
            _refused(_star(rig, taxid, True))
    gather.assert_not_called()
    _refused(_star(rig, 99999, True))
    assert get_watchlist_service().version == before


def test_a_failure_names_its_type_and_no_path(rig):
    with patch(VIEW, side_effect=OSError("/secret/place")):
        detail = _refused(_star(rig, 562, True), "not_saved")
    assert "OSError" in detail and "/secret" not in detail


def test_the_watch_route_answers_within_200_ms(rig, profile, capsys):
    profile("ncbi")
    samples = []
    for attempt in range(7):                # the first is a warm-up
        start = time.perf_counter()
        _changed(_star(rig, 263, bool(attempt % 2), confirmed=True))
        samples.append((time.perf_counter() - start) * 1000)
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: PUT watched "
              f"{statistics.median(samples[1:]):.1f} ms")
    assert statistics.median(samples[1:]) < 200, samples


def test_the_star_switches_on_a_family_entry_that_is_off(rig, profile):
    """Adding is rank-bound, the switch is not (probe of 2026-12-11)."""
    profile("ncbi")
    _report(rig, ("G", 1386, "Bacillus", 1200), ("S", 1423, "Bacillus subtilis", 900))
    _add(name="Bacillus", taxid=1386)
    _switch("Bacillus", False)
    before = get_watchlist_service().version
    _changed(_star(rig, 1386, True))
    assert _entries()["Bacillus"].enabled
    assert get_watchlist_service().version != before
    assert sum(1 for e in _entries().values() if e.name == "Bacillus") == 1


def test_of_two_off_entries_of_one_name_the_rows_own_taxid_is_switched_on(
        rig, profile):
    profile("ncbi")
    _report(rig, ("G", 1386, "Bacillus", 1200))
    _add(name="Bacillus", taxid=1386)
    _add(name="Bacillus", taxid=999777)
    service = get_watchlist_service()
    service.set_entries_enabled(
        [i for i, (_k, x) in service.manager.entries_by_id().items()
         if x.name == "Bacillus"], False)
    _changed(_star(rig, 1386, True))
    on = {x.taxid for _i, (_k, x) in service.manager.entries_by_id().items()
          if x.name == "Bacillus" and x.enabled}
    assert on == {1386}
