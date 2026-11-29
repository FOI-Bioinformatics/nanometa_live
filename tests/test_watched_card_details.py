"""A watched card's Details opens its own entry's report in the Dash dialog.

A watched card's Details id carries ``"entry:<manager key>"``. Until this
change ``handle_view_report`` turned that key into the entry's NCBI taxid
and ``build_report_payload`` resolved the number again: the first entry
on that NCBI taxid, and the report row numbered with it. On a GTDB
database the grafted *B. anthracis* card (600 reads on 4005020) opened
"Bacillus anthracis, 40", the reads of the unrelated row 1392; the
*E. coli_F* card (11 reads) and the undetected *E. coli_E* card both
opened "Escherichia coli, 100". The click is now answered by
``gather_pathogen_report(opened_from="watched")`` with the entry key, the
row the card counts, and the dialog is rendered from that view.

Every case goes through the registered callback with the id the card
renders, as Dash delivers the click.
"""

from unittest.mock import MagicMock, patch

import pytest

from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    _config, more_trees, world,
)
from tests.test_reports_helpers import _all_text
from tests.test_watched_card_controls import (
    _dict_ids, _mapping_collection, _view, _watched_cards,
)

pytestmark = pytest.mark.unit


def _details_ids(view):
    """{entry name: the Details id its card renders}."""
    order = ([w for w in view.watched if w.detected]
             + [w for w in view.watched if not w.detected])
    ids = {}
    for row, col in zip(order, _watched_cards(view)):
        [details] = [i for i in _dict_ids([col])
                     if i["type"] == "organism-view-report"]
        ids[row.name] = details
    return ids


def _click_details(results, details):
    """The 17 outputs of ``handle_view_report`` for a click on ``details``."""
    from nanometa_live.app.tabs import dashboard_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    app = make_callback_app(dashboard_tab.register_dashboard_callbacks)
    fn = get_callback_fn(app, "pathogen-report-modal",
                         input_contains="pathogen-view-report")
    click = MagicMock(triggered_id=details, triggered=[{"value": 1}])
    with patch.object(dashboard_tab, "ctx", click):
        out = fn([], [1], None, None, False, {}, _config(results),
                 "barcode01")
    assert len(out) == 17
    return out


def _detected_in(out):
    """The "Detected in" value of the detection-details block, or None."""
    meta = out[15]
    if not meta:
        return None
    for row in meta.children:
        label, value = row.children
        if label.children.startswith("Detected in"):
            return _all_text(value)
    return None


def _facts(out):
    """(open, name, reads, Taxonomy ID, "Detected in")."""
    return (out[0], out[1], out[6], out[9], _detected_in(out))


ANTHRACIS_600 = (True, "Bacillus anthracis", "600", "1392",
                 "barcode01 (600 reads)")


def _with_mapping(monkeypatch, profile):
    collection = _mapping_collection(profile if profile != "none"
                                     else "gtdb")
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)


@pytest.mark.parametrize("mapping", [False, True])
@pytest.mark.parametrize("profile", ["gtdb", "none"])
@pytest.mark.parametrize("tree", ["graft_coll", "grafted"])
def test_the_grafted_watched_card_opens_its_own_reads(
        world, more_trees, monkeypatch, tree, profile, mapping):
    """The card counts the grafted row (600 reads); its Details states
    those reads, never the 40 of the row numbered 1392."""
    results = world(tree, profile)
    if mapping:
        _with_mapping(monkeypatch, profile)
    view = _view(results)
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    assert (card.detected, card.reads) == (True, 600)
    details = _details_ids(view)["Bacillus anthracis"]
    assert _facts(_click_details(results, details)) == ANTHRACIS_600


FORKS = [(4000549, "Escherichia coli", 100),
         (4000553, "Escherichia coli_F", 11)]
FORK_ENTRIES = [
    {"taxid": 562, "db_taxid": db, "name": name, "threat_level": "high",
     "alert_threshold": 10, "enabled": True}
    for name, db in (("Escherichia coli", 4000549),
                     ("Escherichia coli_E", 4000558),
                     ("Escherichia coli_F", 4000553))]


@pytest.mark.parametrize("profile", ["gtdb", "ncbi"])
def test_each_fork_card_opens_its_own_entry(world, monkeypatch, profile):
    """E. coli, E. coli_E and E. coli_F share NCBI 562; each card's Details
    is its own entry's report, and the undetected E. coli_E states no
    reads and no samples."""
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES, "forks": FORKS})
    results = world("forks", profile)
    monkeypatch.setattr(wm, "_watchlist_manager",
                        build_watchlist_manager(FORK_ENTRIES))
    ids = _details_ids(_view(results))
    seen = {name: _facts(_click_details(results, details))
            for name, details in ids.items()}
    assert seen == {
        "Escherichia coli": (True, "Escherichia coli", "100", "562",
                             "barcode01 (100 reads)"),
        "Escherichia coli_E": (True, "Escherichia coli_E", "N/A", "562",
                               None),
        "Escherichia coli_F": (True, "Escherichia coli_F", "11", "562",
                               "barcode01 (11 reads)"),
    }


def test_on_an_ncbi_database_the_card_opens_the_row_it_counts(
        world, more_trees):
    """On an NCBI database 1392 is B. anthracis: the card counts that row
    (40 reads), and the dialog states it as before."""
    results = world("collision", "ncbi")
    view = _view(results)
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    assert (card.detected, card.reads, card.counted_taxid) == (True, 40, 1392)
    out = _click_details(results, _details_ids(view)["Bacillus anthracis"])
    assert _facts(out) == (True, "Bacillus anthracis", "40", "1392",
                           "barcode01 (40 reads)")
    links = [a.href for a in _all_links(out[13])]
    assert any("wwwtax.cgi?id=1392" in href for href in links)


def _all_links(components):
    from tests.test_reports_helpers import _walk
    if not isinstance(components, (list, tuple)):
        components = [components] if components else []
    return [node for c in components for node in _walk(c)
            if getattr(node, "href", None)]


def test_a_key_the_page_does_not_show_opens_nothing(world, more_trees):
    """A key that is no watched card of the sample's page opens no report:
    the dialog states the sentence the API answers with (parity row
    DASH-67); an unreadable id opens nothing."""
    from dash import no_update
    results = world("graft_coll", "gtdb")
    out = _click_details(results, {"type": "organism-view-report",
                                   "taxid": "entry:999999"})
    assert (out[0], out[1], out[9]) == (True, "Watched entry 999999", "N/A")
    assert "No watched entry with key 999999 is shown." in out[12]
    out = _click_details(results, {"type": "organism-view-report",
                                   "taxid": "entry:x"})
    assert out == [no_update] * 17


@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_the_dialog_states_the_view_field_for_field(world, more_trees,
                                                    profile):
    """The 17 outputs are the watched view's fields, as the view model's
    oracle reads a Dash dialog (``_dash_texts`` / ``_view_texts``), with
    the alert panel the hub holds."""
    from nanometa_live.viewmodels import pathogen_report
    from tests.test_pathogen_report_counted_row import _panel
    from tests.test_viewmodels_pathogen_report import (
        FIXED_NOW, _dash_texts, _view_texts)
    results = world("graft_coll", profile)
    view = _view(results)
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    with patch.object(pathogen_report.time, "time", lambda: FIXED_NOW):
        report = pathogen_report.gather_pathogen_report(
            config=_config(results), main_dir=str(results),
            taxid=card.entry_key, sample="barcode01",
            snapshot_alerts=_panel(results), opened_from="watched")
        out = _click_details(results,
                             _details_ids(view)["Bacillus anthracis"])
    assert _dash_texts(out) == _view_texts(report)
