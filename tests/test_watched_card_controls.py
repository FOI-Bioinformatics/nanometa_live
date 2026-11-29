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
    [star] = [i for i in _dict_ids([col])
              if str(i.get("type", "")).startswith("toggle-watch")]
    return star


def _click(star, config):
    """Call the main tab's callback whose pattern Input is the star's type,
    with the click as Dash delivers it."""
    from nanometa_live.app.tabs import main_tab
    from tests.dash_test_utils import make_callback_app
    app = make_callback_app(main_tab.register_main_callbacks)
    wanted = f'"type":"{star["type"]}"'
    fns = [spec["callback"].__wrapped__ for spec in app.callback_map.values()
           if any(wanted in str(i.get("id", "")).replace(" ", "")
                  for i in spec.get("inputs", []))]
    assert len(fns) == 1, (star, len(fns))
    click = MagicMock(triggered_id=star, triggered=[{"value": 1}])
    with patch.object(main_tab, "ctx", click):
        return fns[0]([1], [star], [], config, "barcode01")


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
    monkeypatch.setattr(wm.WatchlistManager, "_save_toggle_state",
                        lambda self: None)
    assert _verdict_found(results) == {"Bacillus anthracis": 600}
    view = _view(results)
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    [col] = [c for c, w in zip(_watched_cards(view),
                               [w for w in view.watched if w.detected]
                               + [w for w in view.watched if not w.detected])
             if w is card]
    keys_before = set(manager._entries)
    _click(_star_of(col), _config(results))
    assert set(manager._entries) == keys_before, "an entry was added"
    assert manager._entries[1392].enabled is False
    from nanometa_live.app.tabs import dashboard_helpers
    dashboard_helpers._pathogen_check_memo.clear()
    assert _verdict_found(results) == {}


def test_the_star_of_an_unwatched_row_adds_an_entry(world, unwatched_tree,
                                                    monkeypatch):
    from nanometa_live.app.tabs.organisms_render import (
        _organism_card_data, card_cols)
    from nanometa_live.core.watchlist import watchlist_manager as wm
    results = world("unwatched", "gtdb")
    monkeypatch.setattr(wm.WatchlistManager, "_save_toggle_state",
                        lambda self: None)
    manager = wm.get_watchlist_manager()
    [row] = [r for r in _view(results).rows if r.taxid == 1234567]
    [col] = card_cols([_organism_card_data(row, False)])
    _click(_star_of(col), _config(results))
    assert manager._entries[1234567].name == "Testus commensalis"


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
