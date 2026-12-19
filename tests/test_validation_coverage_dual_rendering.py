"""The Dash Genome Coverage and Consensus sub-tabs are rendered from the views
(plan 3f Task 8).

The Genome Coverage callbacks draw the coverage section of the stored
Validation view (``viewmodels/validation_coverage.coverage_section``): the
summary, the empty state, the cards, the selector and the export. The plots
and the statistics draw one result's coverage detail
(``viewmodels/validation_coverage_detail.gather_coverage_detail``), with the
stretches below the threshold the detail marks (C2). The Consensus callbacks
draw the consensus view (``viewmodels/validation_consensus.gather_consensus``),
which ``load_consensus_data`` stores with each row once. The API serialises
the same views, so what Dash shows is what the API states, over the oracle
trees recorded from Dash before this task
(``tests/fixtures/validation_coverage_oracle``,
``tests/fixtures/validation_consensus_oracle``), with the corrections V13 to
V19 and V21 (``test_the_corrections_reach_dash``).

Dash keeps its own colours (ruling 3 is React only) and its range slider.
"""
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.app.tabs import validation_tab
from nanometa_live.app.utils.debounce import fp_to_store
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import validation as vv
from nanometa_live.viewmodels import validation_consensus as vcons
from nanometa_live.viewmodels import validation_coverage as vc
from nanometa_live.viewmodels import validation_coverage_detail as vcd
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.fixtures.validation_coverage_oracle import record_detail_oracle as detail_rec
from tests.organism_trees import build_watchlist_manager
from tests.validation_trees import (
    CONSENSUS_TREES,
    COVERAGE_TREES,
    config_for,
    write_coverage_pafs,
    write_consensus_cases,
)

pytestmark = pytest.mark.unit

ORACLES = Path(__file__).parent / "fixtures"
SECTION_ORACLE = json.loads((ORACLES / "validation_coverage_oracle" / "oracle.json").read_text())
CONSENSUS_ORACLE = json.loads(
    (ORACLES / "validation_consensus_oracle" / "oracle.json").read_text())
ALL = "All Samples"
MISSING = "/no/such/nanometa/results"
NCBI = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}
#: Dash's colour of each interpretation level.
COLOURS = {"good": "success", "partial": "warning", "low": "danger", "none": "secondary"}


# --------------------------------------------------------------------------- #
# Fixtures and helpers
# --------------------------------------------------------------------------- #

@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager([]))
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name, (writer, _samples, _method) in COVERAGE_TREES.items():
        built[name] = tmp_path_factory.mktemp(f"covdual_{name}") / "results"
        writer(built[name])
    for name, (writer, _samples) in CONSENSUS_TREES.items():
        built[f"consensus:{name}"] = tmp_path_factory.mktemp(f"consdual_{name}") / "results"
        writer(built[f"consensus:{name}"])
    built["pafs"] = tmp_path_factory.mktemp("covdual_pafs") / "results"
    write_coverage_pafs(built["pafs"])
    return built


@pytest.fixture(scope="module")
def app():
    return make_callback_app(validation_tab.register_validation_callbacks)


@contextmanager
def _ctx(triggered_id):
    with patch.object(validation_tab, "ctx",
                      MagicMock(triggered_id=triggered_id,
                                triggered=[{"prop_id": f"{triggered_id}.data"}])):
        yield


def _fn(app, output, **kw):
    return get_callback_fn(app, output, **kw)


def texts(node):
    """The texts of a component tree in document order."""
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in texts(child)]
    return texts(getattr(node, "children", None))


def _store(app, config, sample=ALL, batch=None):
    """The Validation store as the browser holds it."""
    load = _fn(app, "validation-data-store", input_contains="results-fingerprint")
    with _ctx("results-fingerprint"):
        store, _stamp = load({"fp": "x"}, sample, 0, "batch" if batch else "cumulative",
                             batch, None, config, {"running": False})
    return json.loads(json.dumps(store))


def _consensus_store(app, config, sample=ALL):
    load = _fn(app, "consensus-data-store.data")
    with _ctx("results-fingerprint"):
        store, stamp = load({"fp": "x"}, sample, 0, None, config, {"running": False})
    assert stamp == fp_to_store({"fp": "x"})
    return json.loads(json.dumps(store))


def _view(config, sample=ALL, batch=None):
    return vv.gather_validation(
        config=config, backend_status={"running": False}, sample=sample, main_dir=None,
        view_mode="batch" if batch else "cumulative", batch=batch)


def _section_case(case, trees):
    from tests.fixtures.validation_coverage_oracle.record_oracle import cases
    for name, tree, sample, batch, overrides in cases():
        if name == case:
            return config_for(trees[tree] if tree else MISSING, **overrides), sample, batch
    raise KeyError(case)


def _consensus_case(case, trees):
    from tests.fixtures.validation_consensus_oracle.record_oracle import cases
    for name, tree, sample, entries, flags, overrides in cases():
        if name == case:
            results = trees[f"consensus:{tree}"] if tree else MISSING
            return config_for(results, **overrides), sample, entries, flags
    raise KeyError(case)


# --------------------------------------------------------------------------- #
# What the views state, as Dash's texts
# --------------------------------------------------------------------------- #

def _summary_texts(section):
    if section.message:
        return [section.message]
    if not section.cards:
        return []
    s = section.summary
    out = ["Validation Summary", str(s.confirmed), "Confirmed", str(s.partial), "Partial",
           str(s.low), "Low Confidence", str(s.no_data), "No Data"]
    if s.failed_text:
        out.append(s.failed_text)
    return out + [s.checks_text, s.reads_text]


def _empty_texts(section):
    if section.coverage_state == "results":
        return False, [], True
    return True, [section.coverage_title, section.coverage_message], False


def _card_texts(card):
    out = [card.species, card.badge, card.explanation, "Reads validated", card.reads_text,
           f"({card.percent_validated_text})", "Mean identity", card.identity_text,
           "95%+ is a strong match", card.metric_label, card.metric_text, card.metric_hint,
           "Genome Covered", card.genome_breadth_text]
    if card.detail_text:
        out.append(card.detail_text)
    return out + [f"Sample: {card.sample_id}", "View Coverage"]


def _selector(section):
    out = []
    for group in section.selector:
        out.append({"label": group.header, "value": f"__header__:{group.sample}",
                    "disabled": True})
        out += [{"label": label, "value": f"{sample}_{key.split('|')[1]}"}
                for key, sample, label in section.entries if sample == group.sample]
    return out


def _check_section(app, config, sample, batch):
    store = _store(app, config, sample, batch)
    view = _view(config, sample, batch)
    section = vc.coverage_section(view, config)
    assert texts(_fn(app, "coverage-summary-container")(store)) == _summary_texts(section)
    style, children, controls = _fn(app, "coverage-empty-message")(store, config)
    assert (style["display"] != "none", texts(children),
            controls["display"] != "none") == _empty_texts(section)
    cards = _fn(app, "coverage-results-container")(store, True)
    if section.cards:
        assert [texts(c) for c in cards.children] == [_card_texts(c) for c in section.cards]
    else:
        assert cards == ""
    options, value = _fn(app, "coverage-species-selector.options")(store, None)
    assert options == _selector(section)
    entries = [o["value"] for o in options if not o.get("disabled")]
    assert value == (entries[0] if entries else None)
    download, toast = _fn(app, "download-coverage-report")(1, store, config)
    if section.cards:
        assert toast is validation_tab.no_update
        assert download["content"] == vc.coverage_csv(section, view)
    else:
        assert download is validation_tab.no_update and toast["color"] == "warning"


def _runs(fig):
    """The x-ranges of the depth plot's below-threshold trace."""
    trace = fig.data[1]
    return [tuple(r) for r in detail_rec._runs(trace.x, list(trace.y))]


def _check_detail(app, config, key, mapq, depth, batch):
    sample, taxid = key.rsplit("_", 1)
    plots = _fn(app, "coverage-depth-plot")
    depth_fig, cum, hist, stats, style = plots(
        key, mapq, depth, "batch" if batch else "cumulative", batch, config)
    detail = vcd.gather_coverage_detail(
        row=vcd.CoverageTarget(sample, int(taxid)),
        main_dir=config["results_output_directory"], min_mapq=mapq, depth=depth,
        batch=batch)
    assert style == {"display": "block"}
    if detail.state != "ok":
        assert texts(stats) == [detail.message] + (
            [detail.horizon_note] if detail.horizon_note else [])
        return
    d = detail.depth
    assert list(depth_fig.data[0].x) == list(d.x)
    assert list(depth_fig.data[0].y) == list(d.y)
    assert depth_fig.data[1].name == d.below_label
    assert _runs(depth_fig) == [(float(a), float(b)) for a, b in d.below]  # C2
    assert depth_fig.layout.title.text == d.title
    assert depth_fig.layout.xaxis.title.text == d.x_label
    assert depth_fig.layout.yaxis.title.text == d.y_label
    assert (tuple(depth_fig.layout.xaxis.range) if depth_fig.layout.xaxis.range
            else None) == d.x_range
    assert depth_fig.layout.xaxis.rangeslider.visible is True
    assert [a.text for a in depth_fig.layout.annotations] == [d.threshold_label]
    assert [s.y0 for s in depth_fig.layout.shapes] == [detail.applied_depth]
    c = detail.cumulative
    assert (list(cum.data[0].x), list(cum.data[0].y)) == (list(c.x), list(c.y))
    assert (cum.layout.title.text, cum.layout.xaxis.title.text,
            cum.layout.yaxis.title.text) == (c.title, c.x_label, c.y_label)
    assert [a.text for a in cum.layout.annotations] == ([c.note] if c.note else [])
    edges = detail.histogram_edges
    assert list(hist.data[0].x) == [(a + b) / 2 for a, b in zip(edges, edges[1:])]
    assert list(hist.data[0].y) == list(detail.histogram_counts)
    assert list(hist.data[0].customdata) == list(detail.histogram_labels)
    assert [s.x0 for s in hist.layout.shapes] == [detail.histogram_mean]
    assert [a.text for a in hist.layout.annotations] == [detail.histogram_mean_label]
    shown = detail_rec._stats(_stats_core(stats))
    assert shown["items"] == [[s.label, s.value_text, s.tooltip] for s in detail.stats]
    assert shown["interpretation_color"] == COLOURS[detail.interpretation_level]
    assert shown["interpretation_text"] == detail.interpretation_text
    assert shown["caveat"] == detail.caveat
    notes = [n for n in (detail.horizon_note, d.below_note, detail.histogram_note) if n]
    assert _notes(stats) == notes


def _stats_core(stats):
    """The statistics Div without its notes, as the recorder reads Dash's."""
    from dash import html
    children = list(stats.children)
    if children and getattr(children[-1], "className", None) == "mt-2":
        children = children[:-1]
    return html.Div(children)


def _notes(stats):
    last = stats.children[-1]
    return texts(last) if getattr(last, "className", None) == "mt-2" else []


def _consensus_check(app, config, sample):
    store = _consensus_store(app, config, sample)
    view = vcons.gather_consensus(config=config, backend_status={"running": False},
                                  sample=sample, main_dir=None)
    empty_style, controls, children = _fn(app, "consensus-empty-message")(store)
    if view.rows:
        assert (empty_style["display"], controls["display"]) == ("none", "block")
    else:
        assert (empty_style["display"], controls["display"]) == ("block", "none")
        assert texts(children) == [view.consensus_title, view.consensus_message]
    options, value = _fn(app, "consensus-species-selector")(store, None)
    expected = []
    for group in view.groups:
        expected.append({"label": group.header, "value": f"__header__:{group.sample}",
                         "disabled": True})
        expected += [{"label": r.label, "value": r.key} for r in view.rows
                     if r.sample_id == group.sample]
    assert options == expected
    assert value == view.default_key
    stats_fn = _fn(app, "consensus-stats-container")
    download_fn = _fn(app, "download-consensus-fasta")
    for row in view.rows:
        shown = texts(stats_fn(row.key, store))
        if row.warning is not None:
            assert shown == [row.warning]
        else:
            badges = [t for b in row.badges for t in (b[1], b[0])]
            assert shown == badges + ([row.caution_text] if row.caution_text else []) + (
                [row.caption]) + ([row.fasta_note] if row.fasta_note else [])
        data, toast = download_fn(1, row.key, store)
        if row.fasta_available:
            assert toast is validation_tab.no_update
            assert data["filename"] == f"{row.sample_id}_taxid{row.taxid}_consensus.fasta"
            assert data["content"].startswith(">")
        else:
            assert data is validation_tab.no_update
            assert toast["message"] == (row.fasta_note or vcons.NO_FASTA_NOTE)
    return store, view


def _cases():
    out = [pytest.param("section", case, id=f"section:{case}") for case in sorted(SECTION_ORACLE)]
    out += [pytest.param("detail", case[0], id=f"detail:{case[0]}") for case in detail_rec.CASES]
    out += [pytest.param("consensus", case, id=f"consensus:{case}")
            for case in sorted(CONSENSUS_ORACLE) if case != "layout_empty_texts"]
    return out


# --------------------------------------------------------------------------- #
# Dash states what the API states
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("kind, case", _cases())
def test_dash_states_what_the_api_states(app, trees, monkeypatch, kind, case):
    """Over every oracle tree and selection: the coverage section (summary,
    empty state, cards, selector, export), the detail (the three figures,
    the marked stretches, the statistics, interpretation, caveat and
    notes) and the consensus view (empty state, selector, statistics and
    download) Dash draws are the views the API serialises."""
    if kind == "section":
        config, sample, batch = _section_case(case, trees)
        _check_section(app, config, sample, batch)
    elif kind == "detail":
        _name, key, mapq, depth, batch = next(c for c in detail_rec.CASES if c[0] == case)
        _check_detail(app, config_for(trees["pafs"]), key, mapq, depth, batch)
    else:
        config, sample, entries, flags = _consensus_case(case, trees)
        monkeypatch.setattr(wm_module, "_watchlist_manager",
                            build_watchlist_manager(list(entries)))
        monkeypatch.setattr("nanometa_live.core.taxonomy.database_profile."
                            "loaded_database_flags", lambda: dict(flags))
        _consensus_check(app, config, sample)


# --------------------------------------------------------------------------- #
# The corrections
# --------------------------------------------------------------------------- #

def test_the_corrections_reach_dash(app, trees, tmp_path, monkeypatch):
    """V13 to V19 and V21 in the Dash sub-tabs."""
    both = config_for(trees["both_aggregate"], "both")
    store = _store(app, both)
    section = vc.coverage_section(_view(both), both)

    # V13: the summary counts each check once.
    shown = texts(_fn(app, "coverage-summary-container")(store))
    s = section.summary
    assert s.confirmed + s.partial + s.low + s.no_data + s.failed == s.checks
    assert s.checks_text in shown and not any(t.startswith("Species checked") for t in shown)
    cards = _fn(app, "coverage-results-container")(store, True).children
    assert len(cards) == len({(c.sample_id, c.taxid) for c in section.cards})

    # V14: a "both" card shows Mapping Confidence and the genome breadth,
    # never "Read Alignment %".
    both_card = next(c for c in section.cards if c.method == "both")
    drawn = texts(cards[list(section.cards).index(both_card)])
    assert "Mapping Confidence" in drawn and "Genome Covered" in drawn
    assert "Read Alignment %" not in drawn and both_card.genome_breadth_text in drawn

    # V15: the cards are in the section's order (status, then the measured
    # genome breadth, then the query value).
    assert [t[0] for t in map(texts, cards)] == [c.species for c in section.cards]
    ranks = [(c.status_rank, c.genome_breadth is None, -(c.genome_breadth or 0.0))
             for c in section.cards]
    assert ranks == sorted(ranks)

    # V16: the histogram's note is stated beside the plots.
    pafs = config_for(trees["pafs"])
    detail = vcd.gather_coverage_detail(row=vcd.CoverageTarget("barcode01", 1773),
                                        main_dir=str(trees["pafs"]), min_mapq=0, depth=10)
    assert detail.histogram_note
    _d, _c, _h, stats, _s = _fn(app, "coverage-depth-plot")(
        "barcode01_1773", 0, 10, "cumulative", None, pafs)
    assert detail.histogram_note in texts(stats)

    # V17: the consensus empty state names the diagnosis.
    cases = trees["consensus:consensus_cases"]
    disabled = _consensus_store(app, config_for(cases, blast_validation=False))
    _st, _ct, children = _fn(app, "consensus-empty-message")(disabled)
    assert "Validation Disabled" in texts(children)

    # V18: the CSV writes an empty cell for a value not measured.
    beside = config_for(trees["minimap2_aggregate_beside_blast"], "both")
    download, _toast = _fn(app, "download-coverage-report")(
        1, _store(app, beside), beside)
    header, *lines = [line.split(",") for line in download["content"].splitlines()]
    assert lines[0][header.index("percent_identity_min")] == ""

    # V19: a masked share above 10% is a caution, in Dash's warning colour
    # and in words.
    cstore = _consensus_store(app, config_for(cases))
    shown = _fn(app, "consensus-stats-container")("barcode02|1639", cstore)
    assert any("Caution: 20.0% of the consensus is masked N" in t for t in texts(shown))
    assert "border-warning" in str(shown) and "text-warning" in str(shown)

    # V21: a FASTA that is a link to a file outside is not served.
    linked = tmp_path / "linked" / "results"
    write_consensus_cases(linked)
    secret = tmp_path / "secret.fasta"
    secret.write_text(">secret\nACGT\n")
    fasta = linked / "validation" / "consensus" / "barcode05_taxid263.consensus.fasta"
    fasta.unlink()
    fasta.symlink_to(secret)
    lstore = _consensus_store(app, config_for(linked))
    data, toast = _fn(app, "download-consensus-fasta")(1, "barcode05|263", lstore)
    assert data is validation_tab.no_update and "secret" not in json.dumps(toast)


# --------------------------------------------------------------------------- #
# The callbacks call the views
# --------------------------------------------------------------------------- #

def test_the_callbacks_call_the_views_and_no_parser(app, trees, monkeypatch):
    """Once the stores hold the views, the coverage section's callbacks and
    the consensus callbacks read no file: the PAF parser and the consensus
    collector raise if called. The plots go through the detail view; a
    control change is a memo hit and parses nothing."""
    for name in ("parse_paf_coverage", "collect_consensus_results",
                 "read_consensus_fasta", "_load_real_coverage",
                 "create_validation_status_card", "_result_card"):
        assert not hasattr(validation_tab, name), name
    config = config_for(trees["pafs"])
    store = _store(app, config)
    cstore = _consensus_store(app, config_for(trees["consensus:consensus_cases"]))
    plots = _fn(app, "coverage-depth-plot")
    plots("barcode01_1773", 0, 10, "cumulative", None, config)  # parses once

    def boom(*_a, **_k):
        raise AssertionError("a callback read a result file")

    from nanometa_live.core.parsers import consensus_parser, paf_coverage_parser
    for module in (paf_coverage_parser, vcd):
        monkeypatch.setattr(module, "parse_paf_coverage", boom)
    for module in (consensus_parser, vcons):
        monkeypatch.setattr(module, "collect_consensus_results", boom)
    calls = []
    real = vcd.gather_coverage_detail
    monkeypatch.setattr(vcd, "gather_coverage_detail",
                        lambda **kw: calls.append(kw) or real(**kw))
    _fn(app, "coverage-summary-container")(store)
    _fn(app, "coverage-empty-message")(store, config)
    _fn(app, "coverage-results-container")(store, True)
    _fn(app, "coverage-species-selector.options")(store, None)
    download, _t = _fn(app, "download-coverage-report")(1, store, config)
    assert download["content"]
    depth_fig, _c, _h, _s, _st = plots("barcode01_1773", 0, 25, "cumulative", None, config)
    assert depth_fig.data and len(calls) == 1
    _fn(app, "consensus-empty-message")(cstore)
    options, value = _fn(app, "consensus-species-selector")(cstore, None)
    _fn(app, "consensus-stats-container")(value, cstore)
    data, _t = _fn(app, "download-consensus-fasta")(1, value, cstore)
    assert data["content"].startswith(">")


# --------------------------------------------------------------------------- #
# The consensus Store
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", sorted(k for k in CONSENSUS_ORACLE if k != "layout_empty_texts"))
def test_the_consensus_store_holds_one_copy_of_each_row(app, trees, monkeypatch, case):
    """The consensus Store holds the view's rows once, under ``results``;
    the view's other fields hold no row, and the view rebuilt from the Store
    is the view."""
    from nanometa_live.app.tabs.consensus_helpers import consensus_from_store
    config, sample, entries, flags = _consensus_case(case, trees)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager(list(entries)))
    monkeypatch.setattr("nanometa_live.core.taxonomy.database_profile.loaded_database_flags",
                        lambda: dict(flags))
    store = _consensus_store(app, config, sample)
    view = vcons.gather_consensus(config=config, backend_status={"running": False},
                                  sample=sample, main_dir=None)
    assert "rows" not in store["view"]
    assert len(store["results"]) == len(view.rows)
    assert "sample_id" not in json.dumps(store["view"])
    assert consensus_from_store(store) == view


def test_the_store_gate_still_skips_a_redundant_tick(app, trees):
    """``load_consensus_data`` keeps its Store-backed fingerprint gate: an
    interval tick with the fingerprint the browser holds is skipped; any
    other trigger stores the consensus view."""
    load = _fn(app, "consensus-data-store.data")
    config = config_for(trees["consensus:consensus_cases"])
    fp = {"fp": "same"}
    with patch.object(validation_tab, "ctx",
                      MagicMock(triggered_id="update-interval",
                                triggered=[{"prop_id": "update-interval.n_intervals"}])):
        with pytest.raises(PreventUpdate):
            load(fp, None, 3, fp_to_store(fp), config, None)
    with _ctx("results-fingerprint"):
        store, stamp = load(fp, None, 3, fp_to_store(fp), config, None)
    assert stamp == fp_to_store(fp)
    assert store["view"]["state"] == "ok" and store["results"]


def test_only_the_shown_cards_are_built(app, trees, monkeypatch):
    """The coverage cards are built for the 30 shown until Show all (3,096
    cards took about 5 s per store change at 129 x 24); the footer counts
    every card."""
    import dataclasses
    from nanometa_live.app.tabs import validation_coverage_render as cov
    config = config_for(trees["both_aggregate"], "both")
    section = vc.coverage_section(_view(config), config)
    many = dataclasses.replace(section, cards=section.cards * 40)
    built = []
    real = cov.coverage_card
    monkeypatch.setattr(cov, "coverage_card", lambda c: built.append(c) or real(c))
    out = cov.cards(many, False)
    assert len(built) == 30
    assert f"Showing 30 of {len(many.cards)} results." in texts(out)
    built.clear()
    cov.cards(many, True)
    assert len(built) == len(many.cards)


def test_the_dash_selectors_name_results_as_the_views(app, tmp_path, monkeypatch):
    """V7 in what Dash renders: on a database whose taxids are not NCBI's, a
    nameless coverage result or consensus at the database node 4005020
    takes its entry's name, and one at 1392 (another organism's node there)
    is "taxid 1392" in the coverage selector, on the cards and in the
    consensus selector."""
    from tests.validation_trees import (
        GTDB_ANTHRACIS, GTDB_ENTRIES, NCBI_ANTHRACIS, write_gtdb_coverage)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager(GTDB_ENTRIES))
    monkeypatch.setattr("nanometa_live.core.taxonomy.database_profile.loaded_database_flags",
                        lambda: {"taxids_are_ncbi": False, "generates_gtdb_variants": True})
    monkeypatch.setattr("nanometa_live.viewmodels.validation.loaded_database_flags",
                        lambda: {"taxids_are_ncbi": False, "generates_gtdb_variants": True})
    results = tmp_path / "gtdb" / "results"
    write_gtdb_coverage(results)
    config = config_for(results, "minimap2")
    store = _store(app, config)
    options, _value = _fn(app, "coverage-species-selector.options")(store, None)
    labels = [o["label"] for o in options if not o.get("disabled")]
    assert sorted(labels) == sorted([f"Bacillus anthracis (taxid {GTDB_ANTHRACIS})",
                                     f"taxid {NCBI_ANTHRACIS}"])
    cards = _fn(app, "coverage-results-container")(store, True).children
    assert sorted(texts(c)[0] for c in cards) == sorted(
        ["Bacillus anthracis", f"taxid {NCBI_ANTHRACIS}"])

    cases = tmp_path / "cons" / "results"
    write_consensus_cases(cases)
    cstore = _consensus_store(app, config_for(cases), "barcode04")
    options, _value = _fn(app, "consensus-species-selector")(cstore, None)
    assert [o["label"] for o in options if not o.get("disabled")] == [
        f"taxid {NCBI_ANTHRACIS}", f"Bacillus anthracis (taxid {GTDB_ANTHRACIS})"]


def test_dash_names_the_genome_breadth_with_the_cards_label(trees):
    """F-6 of the final review: Dash's coverage card names the measured
    genome breadth with the label the card carries, as React does."""
    import dataclasses
    from nanometa_live.app.tabs.validation_coverage_render import coverage_card
    results = trees["synthetic"]
    view = vv.gather_validation(config=config_for(results), backend_status={"running": False},
                                sample=ALL, main_dir=str(results))
    card = vc.coverage_section(view, config_for(results)).cards[0]
    shown = dataclasses.replace(card, genome_breadth_label="SENTINEL breadth label")
    assert "SENTINEL breadth label" in str(coverage_card(shown))
