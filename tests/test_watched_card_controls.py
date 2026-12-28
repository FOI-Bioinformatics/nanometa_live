"""The Dash controls of a watched card act on its watchlist entry.

Since a watched card carries the taxid of the row it counts, on a
database without a taxid mapping the "Watching" star of the grafted
B. anthracis card carried 4005020, which is no watchlist entry: clicking
it added a "moderate" entry "Bacillus_A anthracis" that took the row, and
the verdict went from ACTION REQUIRED (high) to MONITORING at 600 reads.
The star of a watched card now carries the entry's key and toggles that
entry; it never adds one. On an unwatched row the star adds an entry.

Cards without a taxid all carried the pattern ids ``taxid: 0``, the
duplicate-id class that broke the renderer in the 2026-08-19 bug report;
they are keyed by their entry's key.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    TREES, _config, _verdict_found, world,
)
from tests.test_reports_helpers import _walk

pytestmark = pytest.mark.unit


@pytest.fixture
def unwatched_tree(monkeypatch):
    import tests.test_organisms_watched_matches_verdict as W
    monkeypatch.setitem(W.__dict__, "TREES", {
        **W.TREES, "unwatched": [(1234567, "Testus commensalis", 300)]})


def _view(results):
    from nanometa_live.viewmodels.organisms import gather_organisms
    return gather_organisms(config=_config(results), sample="barcode01",
                            main_dir=str(results))


def _watched_cards(view):
    from nanometa_live.app.tabs.organisms_render import (
        _watched_card_data, card_cols, not_detected_card_cols)
    detected = [_watched_card_data(w) for w in view.watched if w.detected]
    undetected = [_watched_card_data(w) for w in view.watched
                  if not w.detected]
    return card_cols(detected) + not_detected_card_cols(undetected)


def _dict_ids(components):
    out = []
    for component in components:
        for node in _walk(component):
            ident = getattr(node, "id", None)
            if isinstance(ident, dict):
                out.append(ident)
    return out


def _star_of(col):
    """The star button of a card (its id and the state it asks for)."""
    [star] = [node for node in _walk(col)
              if isinstance(getattr(node, "id", None), dict)
              and str(node.id.get("type", "")).startswith("toggle-watch")]
    return star


def _click(button, config):
    """Call the main tab's callback whose pattern Input is the star's type,
    with the click as Dash delivers it (the star's id and its value)."""
    star = button.id
    from nanometa_live.app.tabs import main_tab
    from nanometa_live.core.watchlist import service as service_module
    from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
    from tests.dash_test_utils import make_callback_app
    from tests.organism_trees import service_for
    app = make_callback_app(main_tab.register_main_callbacks)
    # The star goes through the process's watchlist service (plan 4d); this
    # one changes the test's manager in memory.
    service_module._service = service_for(get_watchlist_manager())
    wanted = f'"type":"{star["type"]}"'
    fns = [spec["callback"].__wrapped__ for spec in app.callback_map.values()
           if any(wanted in str(i.get("id", "")).replace(" ", "")
                  for i in spec.get("inputs", []))]
    assert len(fns) == 1, (star, len(fns))
    click = MagicMock(triggered_id=star, triggered=[{"value": 1}])
    with patch.object(main_tab, "ctx", click):
        return fns[0]([1], [star], [button.value], [], config, "barcode01")


def _switch_off(question, config):
    """Answer the star's question (the organism has a present alert)."""
    from nanometa_live.app.tabs import main_tab, watch_confirm
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    fn = get_callback_fn(make_callback_app(main_tab.register_main_callbacks),
                         "main-watchlist-store.data",
                         input_contains="watch-confirm-off")
    with patch.object(watch_confirm, "ctx",
                      MagicMock(triggered_id="watch-confirm-off")):
        return fn(1, None, question, config)


def _mapping_collection(profile_name):
    from tests.test_organisms_watched_matches_verdict import PROFILES
    return SimpleNamespace(
        mappings={1392: SimpleNamespace(db_taxid=4005020, match_score=1.0)},
        profile=PROFILES[profile_name])


@pytest.mark.parametrize("mapping", [False, True])
@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_the_star_of_a_watched_card_toggles_its_entry(world, monkeypatch,
                                                      profile, mapping):
    from nanometa_live.core.watchlist import watchlist_manager as wm
    results = world("grafted", profile)
    if mapping:
        collection = _mapping_collection(profile if profile != "none"
                                         else "gtdb")
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.taxid_mapping."
            "get_mapping_collection", lambda: collection)
    manager = wm.get_watchlist_manager()
    assert _verdict_found(results) == {"Bacillus anthracis": 600}
    view = _view(results)
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    [col] = [c for c, w in zip(_watched_cards(view),
                               [w for w in view.watched if w.detected]
                               + [w for w in view.watched if not w.detected])
             if w is card]
    keys_before = set(manager._entries)
    question = _click(_star_of(col), _config(results))[3]
    assert manager._entries[1392].enabled is True
    assert "600 reads" in question["question"]
    _switch_off(question, _config(results))
    assert set(manager._entries) == keys_before, "an entry was added"
    assert manager._entries[1392].enabled is False
    from nanometa_live.app.tabs import dashboard_helpers
    dashboard_helpers._pathogen_check_memo.clear()
    assert _verdict_found(results) == {}


@pytest.mark.parametrize("profile", ["gtdb", "ncbi"])
def test_the_star_of_an_unwatched_row_adds_an_entry(world, unwatched_tree,
                                                    monkeypatch, profile):
    """The added entry names the row by its database taxid, on every
    database (owner question 4 of plan 4g, answered 2026-12-19: the number
    is a node of the loaded database, and a hybrid build's grafted nodes
    carry numbers that are not NCBI's although its taxids are NCBI's as a
    whole)."""
    from nanometa_live.app.tabs.organisms_render import (
        _organism_card_data, card_cols)
    from nanometa_live.core.watchlist import watchlist_manager as wm
    results = world("unwatched", profile)
    manager = wm.get_watchlist_manager()
    [row] = [r for r in _view(results).rows if r.taxid == 1234567]
    [col] = card_cols([_organism_card_data(row)])
    _click(_star_of(col), _config(results))
    [added] = [e for e in manager._entries.values()
               if e.name == "Testus commensalis"]
    from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
    # No NCBI taxid is recorded: the manager keys it in the pseudo band.
    assert added.db_taxid == 1234567
    assert not is_real_ncbi_taxid(added.taxid)


@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_no_two_watched_cards_share_an_id(world, profile):
    """On the collision tree nothing watched is detected; the cards of
    entries without a taxid, and the two entries on one database node,
    carried the same pattern ids."""
    results = world("collision", profile)
    ids = [json.dumps(i, sort_keys=True)
           for i in _dict_ids(_watched_cards(_view(results)))]
    assert ids and len(ids) == len(set(ids)), sorted(
        i for i in ids if ids.count(i) > 1)


# --------------------------------------------------------------------------- #
# A row's star toggles an entry only when the row is that entry
# --------------------------------------------------------------------------- #

@pytest.fixture
def graft_coll_tree(monkeypatch):
    import tests.test_organisms_watched_matches_verdict as W
    monkeypatch.setitem(W.__dict__, "TREES", {
        **W.TREES, "graft_coll": [(4005020, "Bacillus_A anthracis", 600),
                                  (1392, "Gtdbus otherus", 40)]})


def _row_star(results, taxid):
    from nanometa_live.app.tabs.organisms_render import (
        _organism_card_data, card_cols)
    [row] = [r for r in _view(results).rows if r.taxid == taxid]
    [col] = card_cols([_organism_card_data(row)])
    return _star_of(col)


@pytest.mark.parametrize("mapping", [False, True])
def test_on_gtdb_a_rows_star_adds_the_row_not_a_colliding_entry(
        world, graft_coll_tree, monkeypatch, mapping):
    """The star of "Gtdbus otherus" (row 1392) on a GTDB database looked
    1392 up among the manager's keys and toggled B. anthracis (NCBI 1392)
    instead of adding the row; the select agent's alarm went with it."""
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.core.watchlist import watchlist_manager as wm
    results = world("graft_coll", "gtdb")
    if mapping:
        collection = _mapping_collection("gtdb")
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.taxid_mapping."
            "get_mapping_collection", lambda: collection)
    manager = wm.get_watchlist_manager()
    assert _verdict_found(results)["Bacillus anthracis"] == 600
    _click(_row_star(results, 1392), _config(results))
    assert manager._entries[1392].enabled is True
    [added] = [e for e in manager._entries.values()
               if e.name == "Gtdbus otherus"]
    assert (added.db_taxid, added.enabled) == (1392, True)
    dashboard_helpers._pathogen_check_memo.clear()
    found = _verdict_found(results)
    assert found["Bacillus anthracis"] == 600
    assert found["Gtdbus otherus"] == 40


def test_on_ncbi_a_rows_star_re_enables_the_entry_it_is(world, monkeypatch):
    """On an NCBI database row 1392 is B. anthracis: with the entry
    disabled its row is unwatched, and the row's star enables the entry
    again, adding none."""
    from nanometa_live.core.watchlist import watchlist_manager as wm
    results = world("collision", "ncbi")
    manager = wm.get_watchlist_manager()
    manager.toggle_entry(1392, False)
    keys = set(manager._entries)
    _click(_row_star(results, 1392), _config(results))
    assert set(manager._entries) == keys
    assert manager._entries[1392].enabled is True
