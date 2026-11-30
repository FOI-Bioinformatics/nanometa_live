"""The Dash sequence-matching (BLAST) sub-tab is rendered from the
Validation view (plan 3e Task 8).

``load_validation_data`` stores the view of ``gather_validation`` as JSON
(``validation_render.view_store``): each row's slim result dict under
``results``, which the Genome Coverage and Consensus callbacks read as
before, and the view's own fields under ``view``. The BLAST callbacks render
that stored view: the summary, the empty state, the cards, the match-quality
chart, the table, the per-read selector and detail (``gather_reads``) and
both exports. The API serialises the same views, so what Dash shows must be
what the API states for the same results folder and selection.

Dash keeps its own colours (ruling 4 of plan 3e is React only): a bar of
the chart is compared by the colour Dash gives its identity.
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
from nanometa_live.viewmodels import validation_reads as vr
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.organism_trees import build_watchlist_manager
from tests.validation.generate_synthetic_data import _blast_tsv_lines
from tests.validation_trees import (
    GTDB_ANTHRACIS,
    GTDB_ENTRIES,
    NCBI_ANTHRACIS,
    TREES,
    _backdate,
    config_for,
    write_gtdb,
)

pytestmark = pytest.mark.unit

ORACLE = json.loads((Path(__file__).parent / "fixtures" / "validation_oracle"
                     / "oracle.json").read_text())
ALL = "All Samples"
MISSING = "/no/such/nanometa/results"
NOT_NCBI = {"taxids_are_ncbi": False, "generates_gtdb_variants": True}
#: The colour Dash gives a bar of the match-quality chart, by identity.
_GREEN, _AMBER, _RED = "#28a745", "#fd7e14", "#dc3545"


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
    vv.clear_validation_memo()
    yield
    vv.clear_validation_memo()
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name, (writer, _samples, _method) in TREES.items():
        results = tmp_path_factory.mktemp(f"dual_{name}") / "results"
        writer(results)
        built[name] = results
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


def _store(app, config, sample=ALL, batch=None):
    """The store as the browser holds it: built by ``load_validation_data``
    and sent through JSON."""
    load = _fn(app, "validation-data-store", input_contains="results-fingerprint")
    with _ctx("results-fingerprint"):
        store, stamp = load({"fp": "x"}, sample, 0, "batch" if batch else "cumulative",
                            batch, None, config, {"running": False})
    assert stamp == fp_to_store({"fp": "x"})
    return json.loads(json.dumps(store))


def _view(config, sample=ALL, batch=None, results=None):
    return vv.gather_validation(
        config=config, backend_status={"running": False}, sample=sample,
        main_dir=None if results is None else str(results),
        view_mode="batch" if batch else "cumulative", batch=batch)


def texts(node):
    """The texts of a component tree in document order."""
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in texts(child)]
    return texts(getattr(node, "children", None))


def _cases():
    from tests.fixtures.validation_oracle.record_oracle import cases
    return cases()


def _case(name, trees):
    for case, tree, sample, batch, overrides in _cases():
        if case == name:
            results = trees[tree] if tree else MISSING
            return config_for(results, **overrides), sample, batch
    raise KeyError(name)


def _blast(view):
    return [r for r in view.rows if r.method_class == "blast"]


def _card_texts(row):
    out = [row.species, row.badge, row.explanation, "Reads validated", row.reads_text,
           f"({row.percent_validated_text})", "Mean identity", row.identity_text,
           "95%+ is a strong match", "Read Alignment %", row.read_alignment_text,
           "Higher = stronger"]
    if row.detail_text:
        out.append(row.detail_text)
    if row.sample_id:
        out.append(f"Sample: {row.sample_id}")
    return out


def _summary_texts(view):
    if view.state == vv.STATE_DIAGNOSTIC:
        d = view.diagnosis
        return [d.headline] + ([d.detail] if d.detail else [])
    if view.state == vv.STATE_ERROR:
        return [view.message]
    if view.blast_state == "sample_without_results":
        return [view.blast_message]
    s = view.blast
    out = ["Validation Summary", str(s.confirmed), "Confirmed", str(s.partial), "Partial",
           str(s.low), "Low Confidence", str(s.no_data), "No Data"]
    if s.failed_text:
        out.append(s.failed_text)
    return out + [s.checks_text, s.reads_text]


def _empty_texts(view):
    """(empty state visible, its texts, results visible)."""
    if view.state == vv.STATE_DIAGNOSTIC:
        return True, [view.diagnosis.title, view.message], False
    if view.blast_state == "results":
        return False, [], True
    return True, [view.blast_title, view.blast_message], False


def _colour(mean):
    return _GREEN if mean >= 95 else _AMBER if mean >= 90 else _RED


def _table_row(row):
    def rounded(value, digits):
        return None if value is None else round(value, digits)
    return {
        "species": row.species, "sample_id": row.sample_id,
        "total_reads": row.total_reads, "validated_reads": row.validated_reads,
        "percent_validated": rounded(row.percent_validated, 1),
        "percent_identity_mean": rounded(row.identity_mean, 1),
        "identity_range": row.identity_range_text,
        "alignment_length_mean": rounded(row.alignment_length_mean, 0),
        "coverage_breadth": (None if row.read_alignment is None
                             else round(row.read_alignment * 100, 1)),
        "reference_accession": row.reference_accession,
        "reference_length": row.reference_length,
        "status": row.status,
    }


def _check_chart(fig, view):
    fig = fig.to_plotly_json()
    layout = fig["layout"]
    bars = [r for r in _blast(view) if r.identity_mean is not None]
    notes = [a.get("text") for a in layout.get("annotations") or []]
    if not bars:
        assert not fig["data"]
        assert notes == [view.identity_chart_empty_text or vv.NO_IDENTITY_TEXT]
        return
    bar = fig["data"][0]
    assert list(bar["x"]) == [f"{r.species} ({r.sample_id})" for r in bars]
    assert list(bar["y"]) == pytest.approx([r.identity_mean for r in bars])
    assert list(bar["text"]) == [r.identity_text for r in bars]
    assert list(bar["marker"]["color"]) == [_colour(r.identity_mean) for r in bars]
    err = bar["error_y"]
    assert list(err["array"]) == pytest.approx(
        [0.0 if r.identity_max is None else r.identity_max - r.identity_mean for r in bars])
    assert list(err["arrayminus"]) == pytest.approx(
        [0.0 if r.identity_max is None else r.identity_mean - r.identity_min for r in bars])
    assert err["visible"] == any(r.identity_max is not None for r in bars)
    assert [s["y0"] for s in layout["shapes"]] == [view.reference_identity]
    assert view.reference_label in notes


def _detail_options(view):
    out = []
    for group in view.read_groups:
        out.append({"label": group.header, "value": f"__header__:{group.sample}",
                    "disabled": True})
        seen, entries = set(), []
        for r in _blast(view):
            if r.sample_id == group.sample and r.taxid not in seen:
                seen.add(r.taxid)
                entries.append(r)
        for r in sorted(entries, key=lambda r: r.status_rank):
            label = (f"taxid {r.taxid}" if r.species == f"taxid {r.taxid}"
                     else f"{r.species} (taxid {r.taxid})")
            out.append({"label": label, "value": r.key})
    return out


# --------------------------------------------------------------------------- #
# Dash states what the API states
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", sorted(ORACLE))
def test_dash_states_what_the_api_states(app, trees, case):
    """For each oracle tree and selection, the summary, the empty state, the
    cards, the chart, the table and the per-read selector Dash draws equal
    the view the API serialises."""
    config, sample, batch = _case(case, trees)
    store = _store(app, config, sample, batch)
    view = _view(config, sample, batch)
    assert view.state in (vv.STATE_OK, vv.STATE_DIAGNOSTIC), view.message
    assert store["results"] == [dict(r.store) for r in view.rows]

    assert texts(_fn(app, "blast-summary-container")(store)) == _summary_texts(view)

    style, children, section = _fn(app, "blast-empty-message")(store, config)
    visible, words, results_visible = _empty_texts(view)
    assert (style.get("display") != "none", texts(children),
            section.get("display") != "none") == (visible, words, results_visible)

    cards = _fn(app, "blast-results-container")(store, "all", "percent_validated", True)
    rows = vv.sort_rows(_blast(view), "percent_validated")
    if rows:
        assert [texts(c) for c in cards.children] == [_card_texts(r) for r in rows]
    else:
        assert cards == ""

    _check_chart(_fn(app, "blast-identity-plot")(store), view)
    assert _fn(app, "blast-stats-table")(store) == [_table_row(r) for r in rows]

    options, value = _fn(app, "blast-detail-selector.options")(store, None)
    assert options == _detail_options(view)
    entries = [o["value"] for o in options if not o.get("disabled")]
    assert value == (entries[0] if entries else None)


def test_dash_and_the_api_agree_through_http(app, trees, monkeypatch):
    """The synthetic tree through the API: the summary's lines, each card's
    texts and the per-read detail of a result are the response's words."""
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)

    class Backend:
        config = None

        def get_status(self):
            return {"running": False, "completed": True, "pipeline_status": "completed"}

    results = trees["synthetic"]
    config = config_for(results, "both")
    backend = Backend()
    session = ActiveSession(backend, dict(config))
    client = TestClient(create_api(backend, session, StateHub(backend, session)))
    body = client.get("/api/v1/validation").json()["view"]
    store = _store(app, config)
    summary = texts(_fn(app, "blast-summary-container")(store))
    assert body["blast"]["checks_text"] in summary
    assert body["blast"]["reads_text"] in summary
    cards = _fn(app, "blast-results-container")(store, "all", "percent_validated", True)
    shown = [texts(c) for c in cards.children]
    by_key = {r["key"]: r for r in body["rows"]}
    for row, card in zip(vv.sort_rows(_blast(_view(config)), "percent_validated"), shown):
        api_row = by_key[row.key]
        for field in ("species", "badge", "explanation", "reads_text", "identity_text",
                      "read_alignment_text"):
            assert api_row[field] in card, (field, card)
    key = next(r.key for r in _blast(_view(config)) if r.method == "both")
    sample, taxid = key.split("|")[:2]
    reads = client.get(f"/api/v1/samples/{sample}/validation/{taxid}/reads").json()["reads"]
    detail = _fn(app, "blast-confidence-container", input_contains="blast-detail-selector")(
        key, store, config, None)
    confidence = texts(detail[0])
    assert reads["confidence_level_text"] in confidence
    for reason in reads["confidence_reasons"]:
        assert reason in confidence
    assert reads["confidence_help"] in confidence


# --------------------------------------------------------------------------- #
# The corrections
# --------------------------------------------------------------------------- #

def _detail(app, store, key, config):
    return _fn(app, "blast-confidence-container", input_contains="blast-detail-selector")(
        key, store, config, None)


def test_the_corrections_reach_dash(app, trees, tmp_path, monkeypatch):
    """V1 to V7, V9 and V10 in the Dash sub-tab."""
    from nanometa_live.app.layouts.validation_layout import create_validation_layout
    synthetic = config_for(trees["synthetic"], "both")
    store = _store(app, synthetic)
    view = _view(synthetic)

    # V1: the summary states its checks and its species.
    summary = texts(_fn(app, "blast-summary-container")(store))
    assert view.blast.checks_text in summary
    assert not any(t.startswith("Species checked") for t in summary)

    # V2: the status filter is the status words and offers Failed; the
    # sort choices are the view's.
    layout = create_validation_layout()
    status = _find(layout, "blast-status-filter")
    assert [(o["label"], o["value"]) for o in status.options] == list(view.status_filters)
    assert ("Failed", "failed") in view.status_filters
    sort = _find(layout, "blast-sort-select")
    assert [(o["label"], o["value"]) for o in sort.options] == list(view.sort_options)
    failed_config = config_for(trees["failed_tsv"], "both")
    failed_store = _store(app, failed_config)
    failed_cards = _fn(app, "blast-results-container")(failed_store, "failed",
                                                       "percent_validated", True)
    assert failed_cards.children and all(
        "Failed" in texts(c) for c in failed_cards.children)

    # V3: the confidence call weighs the measured reference coverage, the
    # coverage row's when the BLAST row has none, never query coverage.
    main_dir = str(trees["synthetic"])
    for row in _blast(view):
        reads = vr.gather_reads(row=row, main_dir=main_dir,
                                breadth_from=vr.coverage_row_for(view.rows, row))
        if reads.state != vr.STATE_OK:
            continue
        confidence = texts(_detail(app, store, row.key, synthetic)[0])
        assert list(reads.confidence_reasons) == [
            t for t in confidence if t in reads.confidence_reasons]
        assert all(reason in confidence for reason in reads.confidence_reasons)
        assert reads.confidence_help in confidence

    # V4: the per-read export holds every read, the grid the top 5,000.
    big = tmp_path / "big" / "results"
    blast = big / "validation" / "blast"
    blast.mkdir(parents=True)
    (blast / "barcode01_taxid562.blast.tsv").write_text(
        "\n".join(_blast_tsv_lines(6000, 98.0, seed=3)) + "\n")
    _backdate(big)
    big_config = config_for(big, "blast")
    big_store = _store(app, big_config)
    [row] = _blast(_view(big_config))
    out = _detail(app, big_store, row.key, big_config)
    assert len(out[7]) == vr.TABLE_MAX_ROWS
    assert vr.sampled_note(vr.TABLE_MAX_ROWS, 6000) in texts(out[8])
    export = _fn(app, "download-perread-tsv")
    download, toast = export(1, row.key, big_config, None)
    assert toast is validation_tab.no_update
    assert download["content"].count("\n") == 6001
    assert download["content"] == vr.reads_tsv(row=row, main_dir=str(big))

    # V5: a selected sample without results is stated as such.
    b04 = _store(app, synthetic, "barcode04")
    _s, children, _sec = _fn(app, "blast-empty-message")(b04, synthetic)
    b04_view = _view(synthetic, "barcode04")
    assert texts(children) == [b04_view.blast_title, b04_view.blast_message]
    assert b04_view.blast_message.startswith("No validation results for barcode04.")

    # V6: the store holds no run-wide summary.
    assert "summary" not in store

    # V7: on a database whose taxids are not NCBI's, a result at an NCBI
    # taxid is not named after the watchlist entry of that number.
    gtdb = tmp_path / "gtdb" / "results"
    write_gtdb(gtdb)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager(GTDB_ENTRIES))
    monkeypatch.setattr("nanometa_live.viewmodels.validation.loaded_database_flags",
                        lambda: dict(NOT_NCBI))
    vv.clear_validation_memo()
    gtdb_store = _store(app, config_for(gtdb, "blast"))
    options, _value = _fn(app, "blast-detail-selector.options")(gtdb_store, None)
    labels = [o["label"] for o in options if not o.get("disabled")]
    assert f"Bacillus anthracis (taxid {GTDB_ANTHRACIS})" in labels
    assert f"taxid {NCBI_ANTHRACIS}" in labels
    assert f"Bacillus anthracis (taxid {NCBI_ANTHRACIS})" not in labels

    # V9: the batch choice is the view's, and its memo is cleared with the
    # loader caches.
    controls, column, batch_options, value = _fn(app, "validation-batch-selector.options")(
        {"fp": "x"}, "batch", synthetic, None)
    batches = vv.batch_state(vv.enumerate_batch_ids(main_dir), "batch", None)
    assert [(o["label"], o["value"]) for o in batch_options] == list(batches.options)
    assert value == batches.batch and controls == {} and column == {}
    assert vv._batch_ids_memo
    clear_all_loader_caches()
    assert not vv._batch_ids_memo


def test_an_unrecorded_total_is_not_measured_in_dash(app, trees):
    """V10: a check whose read total was not recorded reads "N of --" in
    Dash, never "N of 0", and a low-confidence one says why."""
    found = 0
    for name in TREES:
        config = config_for(trees[name], TREES[name][2])
        store = _store(app, config)
        view = _view(config)
        cards = _fn(app, "blast-results-container")(store, "all", "percent_validated", True)
        for row, card in zip(vv.sort_rows(_blast(view), "percent_validated"),
                             getattr(cards, "children", []) or []):
            if row.total_reads is None:
                found += 1
                shown = texts(card)
                assert f"{row.validated_reads:,} of --" in shown
                assert not any(t.endswith(" of 0") for t in shown)
                if row.status == "low":
                    assert vv.UNRECORDED_TOTAL_EXPLANATION in shown
        vv.clear_validation_memo()
    assert found, "no tree holds a check whose total was not recorded"


def test_the_confidence_help_is_in_the_help_card_and_the_detail(app, trees):
    """VAL-90: one sentence from Python states what the confidence call
    weighs, in Dash's help card and beside each per-read confidence call."""
    from nanometa_live.app.layouts.validation_layout import create_validation_layout
    assert vr.CONFIDENCE_HELP in texts(create_validation_layout())
    config = config_for(trees["synthetic"], "both")
    store = _store(app, config)
    row = _blast(_view(config))[0]
    assert vr.CONFIDENCE_HELP in texts(_detail(app, store, row.key, config)[0])


# --------------------------------------------------------------------------- #
# Coverage and Consensus are not changed
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", sorted(ORACLE))
def test_the_coverage_and_consensus_callbacks_are_unchanged(app, trees, case):
    """The Genome Coverage callbacks read the store's rows as before: the
    summary, the empty state, the cards and the selector options built from
    the stored view equal those built from the store Dash held before the
    view (the oracle's), for every oracle case but the one corrected by V5
    (a sample without results now states so in the coverage empty state
    too)."""
    config, sample, batch = _case(case, trees)
    old = json.loads(json.dumps(ORACLE[case]["store"]).replace(
        "<RESULTS>", str(trees.get(case.split("|")[0], MISSING))))
    new = _store(app, config, sample, batch)
    assert new["results"] == old["results"]
    for output in ("coverage-results-container", "coverage-species-selector.options"):
        fn = _fn(app, output)
        args = (True,) if output == "coverage-results-container" else (None,)
        assert str(fn(new, *args)) == str(fn(old, *args)), output
    if case == "synthetic|barcode04":
        return
    for output in ("coverage-summary-container",):
        assert str(_fn(app, output)(new)) == str(_fn(app, output)(old))
    assert str(_fn(app, "coverage-empty-message")(new, config)) == str(
        _fn(app, "coverage-empty-message")(old, config))
    consensus = _fn(app, "consensus-species-selector.options")
    payload = {"results": [{"sample_id": "barcode01", "taxid": 562, "has_sequence": True}]}
    assert consensus(payload, None)[0]


# --------------------------------------------------------------------------- #
# The BLAST callbacks render the stored view
# --------------------------------------------------------------------------- #

def test_the_blast_callbacks_call_the_view_and_no_parser(app, trees, monkeypatch):
    """Once the store holds the view, the summary, the empty state, the cards,
    the chart, the table, the selector and the report export read no result
    file: the parser and the TSV reader raise if called. The per-read detail
    and its export go through ``gather_reads`` and ``reads_tsv``."""
    config = config_for(trees["synthetic"], "both")
    store = _store(app, config)
    for name in ("parse_blast_per_read", "classification_confidence",
                 "BlastValidationParser", "_blast_tsv_path"):
        assert not hasattr(validation_tab, name), name

    def boom(*_a, **_k):
        raise AssertionError("a BLAST callback read a result file")

    from nanometa_live.core.parsers import blast_validation_parser as bvp
    real_parse, real_factory = bvp.parse_blast_per_read, vv.get_validation_parser
    real_results = bvp.ValidationParser.get_validation_results
    monkeypatch.setattr(bvp.ValidationParser, "get_validation_results", boom)
    monkeypatch.setattr(vv, "get_validation_parser", boom)
    monkeypatch.setattr(bvp, "parse_blast_per_read", boom)
    monkeypatch.setattr(vr, "parse_blast_per_read", boom)
    _fn(app, "blast-summary-container")(store)
    _fn(app, "blast-empty-message")(store, config)
    _fn(app, "blast-results-container")(store, "all", "species", False)
    _fn(app, "blast-identity-plot")(store)
    _fn(app, "blast-stats-table")(store)
    options, value = _fn(app, "blast-detail-selector.options")(store, None)
    download, toast = _fn(app, "download-blast-report")(1, store, config)
    assert toast is validation_tab.no_update
    assert download["content"] == vv.validation_csv(_view_from(store))

    calls = []
    real_gather, real_tsv = vr.gather_reads, vr.reads_tsv
    monkeypatch.setattr(vr, "parse_blast_per_read", real_parse)
    monkeypatch.setattr(vr, "gather_reads",
                        lambda **kw: calls.append("gather_reads") or real_gather(**kw))
    monkeypatch.setattr(vr, "reads_tsv",
                        lambda **kw: calls.append("reads_tsv") or real_tsv(**kw))
    monkeypatch.setattr(vv, "get_validation_parser", real_factory)
    monkeypatch.setattr(bvp.ValidationParser, "get_validation_results", real_results)
    _detail(app, store, value, config)
    download, toast = _fn(app, "download-perread-tsv")(1, value, config, None)
    assert toast is validation_tab.no_update, toast
    assert "gather_reads" in calls and "reads_tsv" in calls


def _view_from(store):
    from nanometa_live.app.tabs.validation_render import view_from_store
    return view_from_store(store)


def _find(component, component_id):
    if getattr(component, "id", None) == component_id:
        return component
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            found = _find(child, component_id)
            if found is not None:
                return found
    elif children is not None and not isinstance(children, (str, int, float)):
        return _find(children, component_id)
    return None


def test_the_store_gate_still_skips_a_redundant_tick(app, trees):
    """The Store-backed fingerprint gate is kept: an interval tick with the
    fingerprint the browser holds is skipped; any other trigger builds the
    view's store (tests/test_validation_store_selfheal.py, unedited, pins
    the rest)."""
    load = _fn(app, "validation-data-store", input_contains="results-fingerprint")
    config = config_for(trees["synthetic"], "both")
    fp = {"fp": "same"}
    with patch.object(validation_tab, "ctx",
                      MagicMock(triggered_id="update-interval",
                                triggered=[{"prop_id": "update-interval.n_intervals"}])):
        with pytest.raises(PreventUpdate):
            load(fp, None, 3, "cumulative", None, fp_to_store(fp), config, None)
    with _ctx("results-fingerprint"):
        store, stamp = load(fp, None, 3, "cumulative", None, fp_to_store(fp), config, None)
    assert stamp == fp_to_store(fp)
    assert store["view"]["state"] == "ok" and store["results"]


def test_an_absent_blast_validation_key_reads_as_the_view_reads_it(app, trees):
    """VAL-110: a configuration without ``blast_validation`` is read with the
    default of ``default_config`` (enabled) by the view, and Dash's store is
    the view, so Dash no longer reads it as disabled."""
    config = config_for(trees["synthetic"], "both")
    del config["blast_validation"]
    store = _store(app, config)
    assert store["view"]["state"] == _view(config).state == "ok"
    assert "status" not in store and store["results"]


# --------------------------------------------------------------------------- #
# Fix round 1: one copy of each row; a load failure; the run-so-far memo
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("case", sorted(ORACLE))
def test_the_store_holds_one_copy_of_each_row(app, trees, case):
    """The Store holds each row once, as its slim dict under ``results``;
    the view's rows are rebuilt from them, equal to the view's own."""
    from nanometa_live.app.tabs.validation_render import view_from_store
    config, sample, batch = _case(case, trees)
    store = _store(app, config, sample, batch)
    assert "rows" not in store["view"]
    view = _view(config, sample, batch)
    rebuilt = view_from_store(store)
    assert rebuilt.rows == view.rows
    assert [dict(r.store) for r in rebuilt.rows] == store["results"]
    assert rebuilt == view


def test_a_rebuilt_row_keeps_its_name_on_a_non_ncbi_database(app, tmp_path, monkeypatch):
    """V7 survives the round trip: a nameless result is named as the view
    named it (its database taxid's entry), and one at an NCBI taxid of
    another organism stays "taxid N"."""
    from nanometa_live.app.tabs.validation_render import view_from_store
    gtdb = tmp_path / "gtdb" / "results"
    write_gtdb(gtdb)
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager(GTDB_ENTRIES))
    monkeypatch.setattr("nanometa_live.viewmodels.validation.loaded_database_flags",
                        lambda: dict(NOT_NCBI))
    vv.clear_validation_memo()
    config = config_for(gtdb, "blast")
    store = _store(app, config)
    # The rebuild reads no watchlist: the names travel with the Store.
    monkeypatch.setattr(wm_module, "_watchlist_manager", build_watchlist_manager([]))
    rows = {r.taxid: r.species for r in view_from_store(store).rows}
    assert rows == {GTDB_ANTHRACIS: "Bacillus anthracis",
                    NCBI_ANTHRACIS: f"taxid {NCBI_ANTHRACIS}"}


def test_a_load_failure_says_so(app, trees):
    """A Store written by the failure branch of ``load_validation_data``
    (no view, a message) shows the message in the summary and the empty
    state, never "Waiting for validation data..."."""
    load = _fn(app, "validation-data-store", input_contains="results-fingerprint")
    config = config_for(trees["synthetic"], "both")
    with patch.object(validation_tab, "build_validation_store",
                      side_effect=RuntimeError("disk gone")), _ctx("results-fingerprint"):
        store, stamp = load({"fp": "x"}, None, 0, "cumulative", None, None, config, None)
    assert stamp is validation_tab.no_update
    store = json.loads(json.dumps(store))
    message = "Error loading data: disk gone"
    assert message in texts(_fn(app, "blast-summary-container")(store))
    style, children, section = _fn(app, "blast-empty-message")(store, config)
    shown = texts(children)
    assert message in shown and "Waiting for validation data..." not in shown
    assert style["display"] == "block" and section["display"] == "none"


def test_the_run_so_far_view_is_the_memo_load_filled(app, trees, monkeypatch):
    """The per-read detail and its export ask for the run-so-far view with
    the backend status the page holds, so they reuse the view
    ``load_validation_data`` built (the memo key holds the running flag)."""
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    builds = []
    real = vv._build_view
    monkeypatch.setattr(vv, "_build_view",
                        lambda *a: builds.append(a[1]) or real(*a))
    config = config_for(trees["synthetic"], "both")
    running = {"running": True}
    load = _fn(app, "validation-data-store", input_contains="results-fingerprint")
    with _ctx("results-fingerprint"):
        cumulative, _s = load({"fp": "x"}, "barcode01", 0, "cumulative", None, None,
                              config, running)
        batch, _s = load({"fp": "x"}, "barcode01", 0, "batch", "1", None, config, running)
    batch = json.loads(json.dumps(batch))
    assert len(builds) == 2
    key = next(r["key"] for r in _blast_rows_of(batch))
    detail = _fn(app, "blast-confidence-container", input_contains="blast-detail-selector")
    out = detail(key, batch, config, running)
    assert vr.RUN_SO_FAR_NOTE in texts(out[8])
    download, toast = _fn(app, "download-perread-tsv")(1, key, config, running)
    assert toast is validation_tab.no_update
    assert len(builds) == 2, builds


def _blast_rows_of(store):
    from nanometa_live.app.tabs.validation_render import view_from_store
    return [{"key": r.key} for r in view_from_store(store).rows if r.method_class == "blast"]


def test_visualization_only_reads_the_folder_in_dash(app, trees):
    """V11 in Dash: a results folder opened without a run shows the results
    on disk whatever ``blast_validation`` says (the setting describes the
    next run); before plan 3e Dash read "No validation results in this
    results folder." over a folder that held them."""
    config = config_for(trees["synthetic"], "both", blast_validation=False,
                        visualization_only=True)
    store = _store(app, config)
    assert store["view"]["state"] == _view(config).state == "ok"
    assert store["results"]
    summary = texts(_fn(app, "blast-summary-container")(store))
    assert _view(config).blast.checks_text in summary
    assert not any("No validation results in this results folder" in t for t in summary)
