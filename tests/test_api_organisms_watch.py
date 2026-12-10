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


def _star(rig, taxid, watched, sample=None, **kwargs):
    return rig.write("PUT", f"/organisms/{taxid}/watched",
                     {"sample": sample, "watched": watched}, **kwargs)


def _changed(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"version", "sentence"} and body["sentence"]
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
    assert first["sentence"] == f"Added: {COLI}"
    again = _changed(_star(rig, 562, True))
    assert again["version"] == first["version"]
    [record] = get_watchlist_service().state().custom
    assert (record["name"], record["threat_level"], record["alert_threshold"]
            ) == (COLI, "moderate", 10)
    entry = _entries()[COLI]
    if name == "ncbi":
        assert (entry.taxid, entry.db_taxid) == (562, None)
    else:
        assert entry.db_taxid == 562
    [card] = rig.cards(562)
    assert card["name"] == COLI and card["entry_id"]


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
    body = _changed(_star(rig, 263, False))
    assert body["sentence"] == "Francisella tularensis is off."
    assert not _entries()["Francisella tularensis"].enabled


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
    assert (added.taxid, added.db_taxid, added.enabled) == (562, 562, True)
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


# -- Dash and the route --------------------------------------------------------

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
        fn([1], [star], ["on"], [], config, None)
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
        _changed(_star(rig, 263, bool(attempt % 2)))
        samples.append((time.perf_counter() - start) * 1000)
    with capsys.disabled():
        print(f"\nload average {os.getloadavg()[0]:.1f}: PUT watched "
              f"{statistics.median(samples[1:]):.1f} ms")
    assert statistics.median(samples[1:]) < 200, samples
