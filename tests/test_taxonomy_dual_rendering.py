"""The Dash Taxonomy tab is rendered from the Taxonomy view.

``update_classification_plot`` normalises its control values with
``normalise_taxonomy_settings``, gathers one view (``gather_taxonomy``) and
renders it (``app/tabs/taxonomy_render.py``); the HTTP API serialises the
same view. Dash's figure is therefore the API's figure with the title, the
legend annotation and the Sankey's label colour put back, and every empty,
partial or failed state Dash shows states what the view states (C1 to C5,
plan 3d).
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import plotly.io as pio
import pytest
from dash.exceptions import PreventUpdate
from fastapi.testclient import TestClient

from nanometa_live.app.tabs import classification_tab
from nanometa_live.app.tabs.taxonomy_render import SANKEY_LABEL_COLOR, legend_html
from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause
from nanometa_live.viewmodels import taxonomy as tx
from tests import taxonomy_trees
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.organism_trees import build_watchlist_manager
from tests.test_reports_helpers import _all_text
from tests.test_viewmodels_taxonomy_view import ORACLE, _oracle_cases, rounded

pytestmark = pytest.mark.unit

ALL_DOMAINS = ["Bacteria", "Archaea", "Eukaryota", "Viruses"]
VISIBLE = {"width": "100%"}
HIDDEN = {"width": "100%", "display": "none"}
#: Dash's one message for every empty chart before C1.
OLD_EMPTY = "Check that a sample is selected and the pipeline is running."
COMPLETED = {"running": False, "completed": True, "pipeline_status": "completed"}


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

def _clear():
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    clear_all_loader_caches()
    invalidate_sample_cache()
    tx.clear_taxonomy_memo()


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.watchlist import watchlist_manager as wm
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
    _clear()
    yield wm
    _clear()


def _install(monkeypatch, wm, entries):
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager(entries))


@pytest.fixture(scope="module")
def app():
    return make_callback_app(classification_tab.register_classification_callbacks)


_calls = iter(range(10 ** 9))


def _fired_by(*ids):
    props = {f"{i}.{'n_intervals' if i == 'update-interval' else 'data'}": i
             for i in ids}
    return MagicMock(triggered_id=ids[0], triggered_prop_ids=props,
                     triggered=[{"prop_id": p} for p in props])


def dash(app, config, *, sample="barcode01", view="sankey", preset="standard",
         levels=None, cap="10", colour="lineage", height="auto",
         domains=None, min_reads=10, available=None, mapping=None,
         fp=None, ctx=None, shown=None):
    """Dash's (figure, info message, graph style) for these control values;
    ``shown`` is the fingerprint the tab's classification-rendered-fp Store
    holds."""
    fn = get_callback_fn(app, "classification-plot.figure")
    if levels is None:
        levels = list(tx.TAXONOMY_PRESETS.get(preset, ()))
    if available is None:
        available = ["All Samples", "barcode01", "barcode02"]
    if mapping is None:
        mapping = {s: ["report"] for s in available if s != "All Samples"}
    fp = fp if fp is not None else {"fp": f"fp-{next(_calls)}"}
    with patch.object(classification_tab, "ctx",
                      ctx or _fired_by("results-fingerprint")):
        return fn(fp, None, view, sample, levels, preset, colour, cap, height,
                  list(domains or ALL_DOMAINS), None, None, "classification-tab",
                  min_reads, config, COMPLETED, available, mapping, shown)[:3]


def _json(fig):
    return json.loads(pio.to_json(fig, engine="json"))


def _undecorated(fig):
    """Dash's figure without what Dash adds to the view's: the title, the
    legend annotation and the Sankey's label colour."""
    out = _json(fig)
    layout = out["layout"]
    title = layout.pop("title")
    annotations = layout.pop("annotations")
    for trace in out["data"]:
        if trace.get("type") == "sankey":
            assert trace["textfont"].pop("color") == SANKEY_LABEL_COLOR
            if not trace["textfont"]:
                del trace["textfont"]
    return out, title, annotations


class Api:
    """The API over one results folder, as React reads it."""

    def __init__(self, results, config):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService

        class Backend:
            config = None

            def get_status(self):
                return dict(COMPLETED)

        backend = Backend()
        session = ConfigService(dict(config), backend=backend)
        self.hub = StateHub(backend, session)
        self.client = TestClient(create_api(backend, session, self.hub))

    def view(self, sample, **query):
        path = "/taxonomy" if sample == "All Samples" else f"/samples/{sample}/taxonomy"
        r = self.client.get(f"/api/v1{path}", params=query)
        assert r.status_code == 200, r.text
        return r.json()["view"]


def _cases(tree):
    for case in json.loads((ORACLE / f"{tree}.json").read_text()):
        view, preset, cap, colour = case.split("|")
        yield case, dict(view=view, preset=preset, cap=cap, colour=colour)


# --------------------------------------------------------------------------- #
# The figure
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("tree", list(taxonomy_trees.TREES))
def test_dash_draws_the_views_figure(isolated, monkeypatch, tmp_path, app, tree):
    writer, sample = taxonomy_trees.TREES[tree]
    results = tmp_path / tree / "results"
    _install(monkeypatch, isolated, writer(str(results)))
    config = taxonomy_trees.config_for(results)
    api = Api(results, config)
    for case, c in _cases(tree):
        figure, info, style = dash(app, config, sample=sample, **c)
        view = api.view(sample, view=c["view"], preset=c["preset"],
                        max_taxa=c["cap"], color=c["colour"], min_reads="10")
        assert view["state"] == "ok" and view["figure"], case
        drawn, title, annotations = _undecorated(figure)
        assert drawn == view["figure"], case
        assert style == VISIBLE, case
        # The title carries the view's caption, the annotation its legend.
        assert view["caption"] in title["text"], case
        legend = [SimpleNamespace(**item) for item in view["legend"]]
        assert [a["text"] for a in annotations] == [
            legend_html(c["view"], view["legend_title"], legend)], case
        # The notes the view carries, and nothing else, are beside it.
        notes = view["notes"]
        if notes:
            assert all(n in _all_text(info) for n in notes), case
        else:
            assert info is None, case


@pytest.mark.parametrize("tree,case", list(_oracle_cases()))
def test_dash_draws_the_oracle(isolated, monkeypatch, tmp_path, app, tree, case):
    """The figure Dash drew before the view existed, for the oracle's
    settings over its trees (``tests/fixtures/taxonomy_oracle``)."""
    writer, sample = taxonomy_trees.TREES[tree]
    results = tmp_path / "results"
    _install(monkeypatch, isolated, writer(str(results)))
    view, preset, cap, colour = case.split("|")
    figure, _info, _style = dash(app, taxonomy_trees.config_for(results),
                                 sample=sample, view=view, preset=preset,
                                 cap=cap, colour=colour)
    expected = json.loads((ORACLE / f"{tree}.json").read_text())[case]
    assert rounded(_json(figure)) == rounded(expected)


def test_dash_draws_the_levels_its_box_shows(isolated, monkeypatch, tmp_path, app):
    """A level removed from the Individual Levels box under a preset is
    removed from the chart, as before: Dash draws what its levels box shows,
    and reads the preset's levels only when the box holds exactly them."""
    results = tmp_path / "results"
    _install(monkeypatch, isolated, taxonomy_trees.small_tree(str(results)))
    config = taxonomy_trees.config_for(results)
    api = Api(results, config)
    figure, _info, _style = dash(app, config, preset="standard",
                                 levels=["S", "G", "F", "P"])
    view = api.view("barcode01", preset="custom", levels="P,F,G,S", min_reads="10")
    assert _undecorated(figure)[0] == view["figure"]
    standard = api.view("barcode01", preset="standard", min_reads="10")
    assert view["figure"] != standard["figure"]
    # An empty box draws the configured default hierarchy, as before.
    figure, _info, _style = dash(app, dict(config, default_hierarchy_letters=["F", "S"]),
                                 preset="standard", levels=[])
    view = api.view("barcode01", preset="custom", levels="F,S", min_reads="10")
    assert _undecorated(figure)[0] == view["figure"]


# --------------------------------------------------------------------------- #
# The view model, and no loader
# --------------------------------------------------------------------------- #

#: The names the callback used to load and build with itself.
_LOADERS = ("load_kraken_data", "load_kraken2_taxonomy",
            "apply_authoritative_taxonomy", "create_sankey_data",
            "create_sunburst_data", "build_sankey", "build_sunburst",
            "watched_taxa")


def test_the_callback_calls_the_view_model_and_no_loader(isolated, monkeypatch,
                                                         tmp_path, app):
    results = tmp_path / "results"
    _install(monkeypatch, isolated, taxonomy_trees.small_tree(str(results)))
    config = taxonomy_trees.config_for(results)
    called, gathered = [], []

    def refuse(name):
        def loader(*_a, **_k):
            called.append(name)
            raise AssertionError(f"classification_tab called {name}")
        return loader

    for name in _LOADERS:
        monkeypatch.setattr(classification_tab, name, refuse(name), raising=False)
    real = classification_tab.gather_taxonomy

    def counting(**kwargs):
        gathered.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(classification_tab, "gather_taxonomy", counting)
    for view in ("sankey", "sunburst"):
        figure, _info, style = dash(app, config, view=view)
        assert style == VISIBLE and _json(figure)["data"]
    assert called == []
    assert len(gathered) == 2
    first = gathered[0]
    assert first["sample"] == "barcode01" and first["main_dir"] == str(results)
    assert first["has_output"] is True
    assert first["settings"] == tx.normalise_taxonomy_settings(
        {"view": "sankey", "preset": "standard", "max_taxa": "10",
         "color": "lineage", "height": "auto", "min_reads": "10",
         "domains": ALL_DOMAINS}, config=config, n_samples=2, aggregate=False)


def test_has_output_is_the_selectors(isolated, monkeypatch, tmp_path, app):
    """``has_output`` comes from available-samples against
    sample-file-mapping, as the Organisms tab passes it; a list or None is
    read as All Samples."""
    results = tmp_path / "results"
    _install(monkeypatch, isolated, taxonomy_trees.small_tree(str(results)))
    config = taxonomy_trees.config_for(results)
    seen = []
    real = classification_tab.gather_taxonomy
    monkeypatch.setattr(classification_tab, "gather_taxonomy",
                        lambda **kw: (seen.append(kw), real(**kw))[1])
    available = ["All Samples", "barcode01", "barcode02"]
    mapping = {"barcode01": ["report"], "barcode02": []}
    dash(app, config, sample="barcode02", available=available, mapping=mapping)
    dash(app, config, sample="barcode01", available=available, mapping=mapping)
    dash(app, config, sample=None, available=available, mapping=mapping)
    dash(app, config, sample=["barcode01"], available=available, mapping=mapping)
    assert [(kw["sample"], kw["has_output"]) for kw in seen] == [
        ("barcode02", False), ("barcode01", True),
        ("All Samples", True), ("All Samples", True)]


# --------------------------------------------------------------------------- #
# C1 to C5 in Dash's output
# --------------------------------------------------------------------------- #

def _state_text(info):
    text = _all_text(info)
    assert OLD_EMPTY not in text
    return text


def test_the_corrections_reach_dash(isolated, monkeypatch, tmp_path, app):
    # C1: each cause of an empty chart in its own words, the graph hidden.
    absent = taxonomy_trees.config_for(tmp_path / "nowhere")
    figure, info, style = dash(app, absent)
    assert tx.NO_RESULTS_MESSAGE in _state_text(info) and style == HIDDEN

    results = tmp_path / "small" / "results"
    _install(monkeypatch, isolated, taxonomy_trees.small_tree(str(results)))
    config = taxonomy_trees.config_for(results)
    figure, info, style = dash(app, config, sample="barcode02",
                               mapping={"barcode01": ["report"]})
    assert tx.NO_OUTPUT_MESSAGE in _state_text(info) and style == HIDDEN

    with patch.object(tx, "load_kraken_data", return_value=pd.DataFrame()):
        figure, info, style = dash(app, config)
    assert tx.NOT_MEASURED_MESSAGE in _state_text(info) and style == HIDDEN

    uncl = tmp_path / "uncl" / "results"
    taxonomy_trees.unclassified_tree(str(uncl))
    figure, info, style = dash(app, taxonomy_trees.config_for(uncl))
    assert tx.all_unclassified_text(500) in json.dumps(_json(figure))
    assert style == VISIBLE and info is None

    # C2: a report that could not be read is stated beside the chart.
    unread = tmp_path / "unread" / "results"
    taxonomy_trees.unreadable_tree(str(unread))
    figure, info, style = dash(app, taxonomy_trees.config_for(unread),
                               sample="All Samples")
    assert style == VISIBLE and _json(figure)["data"]
    assert unreadable_reports_clause(1) in _all_text(info)

    # C3: a failure is the error state, never a label on the chart.
    def broken(*_a, **_k):
        raise RuntimeError("the builder broke")

    with patch.object(tx, "build_sankey", broken):
        figure, info, style = dash(app, config)
    assert tx.ERROR_PREFIX + "the builder broke" in _all_text(info)
    assert style == HIDDEN
    assert "the builder broke" not in json.dumps(_json(figure))
    assert "Error:" not in json.dumps(_json(figure))

    # C4: a failed watched lookup is stated beside the chart.
    def lookup_fails(frame, *, profile=None):
        raise KeyError("db_taxid")

    with patch.object(tx, "watched_taxa", lookup_fails):
        figure, info, style = dash(app, config)
    assert style == VISIBLE and _json(figure)["data"]
    assert tx.WATCHED_UNAVAILABLE.format(reason="'db_taxid'") in _all_text(info)


def test_c5_a_raw_taxid_labels_no_row_on_a_non_ncbi_database(
        isolated, monkeypatch, tmp_path, app):
    """Report node 263 of a database whose taxids are not NCBI's is a
    Bacillus subtilis node; Dash labels it as Bacillus subtilis, not as the
    watched F. tularensis whose NCBI taxid is 263."""
    from tests.taxonomy_trees import Node, report_text, write_report, backdate
    results = tmp_path / "results"
    write_report(str(results), "barcode01", report_text(10, [Node("D", 2, "Bacteria", 0, [
        Node("G", 1386, "Bacillus", 0, [Node("S", 263, "Bacillus subtilis", 40)])])]))
    backdate(results)
    _install(monkeypatch, isolated, [
        {"name": "Francisella tularensis", "taxid": 263, "threat_level": "critical",
         "enabled": True},
        {"name": "Bacillus subtilis", "taxid": 1423, "threat_level": "low",
         "enabled": True}])
    monkeypatch.setattr(tx, "loaded_database_flags", lambda: {
        "taxids_are_ncbi": False, "generates_gtdb_variants": True})
    config = taxonomy_trees.config_for(results)
    for view in ("sankey", "sunburst"):
        figure, _info, _style = dash(app, config, view=view, preset="custom",
                                     levels=["G", "S"])
        text = json.dumps(_json(figure))
        assert "Bacillus subtilis (low)" in text, view
        assert "Francisella tularensis (critical)" not in text, view


# --------------------------------------------------------------------------- #
# The gates stay as they were
# --------------------------------------------------------------------------- #

def test_the_tab_skips_a_redundant_interval_tick(isolated, monkeypatch, tmp_path, app):
    """An interval tick that finds the fingerprint already rendered gathers
    no view; the fingerprint, a setting or the tab switch does."""
    results = tmp_path / "results"
    _install(monkeypatch, isolated, taxonomy_trees.small_tree(str(results)))
    config = taxonomy_trees.config_for(results)
    fp = {"fp": "same"}
    dash(app, config, fp=fp)
    gather = MagicMock(side_effect=AssertionError("gathered on an idle tick"))
    with patch.object(classification_tab, "gather_taxonomy", gather), \
            pytest.raises(PreventUpdate):
        dash(app, config, fp=fp, ctx=_fired_by("update-interval"),
             shown="same")
    gather.assert_not_called()
    figure, _info, style = dash(app, config, fp=fp,
                                ctx=_fired_by("update-interval",
                                              "classification-view-type"),
                                shown="same")
    assert style == VISIBLE


def test_the_tab_draws_nothing_while_hidden(isolated, app, tmp_path):
    fn = get_callback_fn(app, "classification-plot.figure")
    gather = MagicMock(side_effect=AssertionError("gathered while hidden"))
    with patch.object(classification_tab, "gather_taxonomy", gather), \
            patch.object(classification_tab, "ctx", _fired_by("results-fingerprint")), \
            pytest.raises(PreventUpdate):
        fn({"fp": "x"}, None, "sankey", "All Samples", ["S"], "standard",
           "lineage", "10", "auto", ALL_DOMAINS, None, None, "qc-tab", 10,
           taxonomy_trees.config_for(tmp_path), COMPLETED, [], {})
    gather.assert_not_called()


def test_dash_states_a_watched_subspecies_the_levels_do_not_draw(
        isolated, monkeypatch, tmp_path, app):
    """Ruling T8-a: Dash shows the view's note beside the chart, as it shows
    C4's; the API sends the same note; neither figure carries it."""
    results = tmp_path / "small" / "results"
    taxonomy_trees.small_tree(str(results))
    _install(monkeypatch, isolated, [{
        "name": "Francisella tularensis subsp. holarctica", "taxid": 119857,
        "threat_level": "high", "enabled": True}])
    config = taxonomy_trees.config_for(results)
    note = tx.watched_subspecies_note(1)
    figure, info, style = dash(app, config)
    assert style == VISIBLE and note in _all_text(info)
    assert note not in json.dumps(_json(figure))
    assert note in Api(results, config).view("barcode01")["notes"]
    figure, info, style = dash(app, config, preset="subspecies_focus")
    assert info is None or note not in _all_text(info)


def test_dash_states_a_watched_serovar_no_level_draws(isolated, monkeypatch, tmp_path, app):
    """A watched S2 (S. Typhi) is drawn under no choice of levels: Dash and
    the API state the rank-neutral note under Subspecies Focus as under the
    default levels; neither figure carries it."""
    results = tmp_path / "serovar" / "results"
    entries = taxonomy_trees.serovar_tree(str(results))
    _install(monkeypatch, isolated, entries)
    config = taxonomy_trees.config_for(results)
    note = tx.watched_undrawn_note(1)
    for preset in ("standard", "subspecies_focus"):
        figure, info, style = dash(app, config, preset=preset)
        assert style == VISIBLE and note in _all_text(info), preset
        assert "Subspecies Focus" not in _all_text(info), preset
        assert note not in json.dumps(_json(figure))
    assert note in Api(results, config).view("barcode01")["notes"]
