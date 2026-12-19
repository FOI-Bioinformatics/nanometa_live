"""The Validation view (plan 3e Task 2).

``gather_validation`` states what Dash's sequence-matching sub-tab shows,
from the shared parser, with the corrections V1, V2, V5, V6, V7 and V9 of
the plan. The oracle is what Dash showed before the view existed
(``tests/fixtures/validation_oracle``, recorded by its ``record_oracle.py``
over ``tests/validation_trees.TREES``).
"""
import io
import json
import logging
import os
import threading
import time
from dataclasses import asdict, fields
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from nanometa_live.app.tabs.validation_tab_helpers import (
    _format_criteria_text,
    _format_scope_text,
)
from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationParser,
    ValidationResult,
    get_validation_parser,
)
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import validation as vv
from nanometa_live.viewmodels import validation_texts
from tests.organism_trees import build_watchlist_manager
from tests.validation_trees import (
    GTDB_ANTHRACIS,
    GTDB_ENTRIES,
    NCBI_ANTHRACIS,
    TREES,
    config_for,
    write_gtdb,
)

pytestmark = pytest.mark.unit

ORACLE = json.loads((Path(__file__).parent / "fixtures" / "validation_oracle"
                     / "oracle.json").read_text())
ALL = "All Samples"
NOT_NCBI = {"taxids_are_ncbi": False, "generates_gtdb_variants": True}
MISSING = "/no/such/nanometa/results"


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
        results = tmp_path_factory.mktemp(f"val_{name}") / "results"
        writer(results)
        built[name] = results
    return built


@pytest.fixture
def epoch(monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    return loader_utils


def _view(results, sample=ALL, *, config=None, view_mode="cumulative", batch=None,
          running=False, profile=None, method="both"):
    return vv.gather_validation(
        config=config if config is not None else config_for(results, method),
        backend_status={"running": running}, sample=sample,
        main_dir=str(results), view_mode=view_mode, batch=batch, profile=profile)


def _blast_rows(view):
    return [r for r in view.rows if r.method_class == "blast"]


# --------------------------------------------------------------------------- #
# The oracle: what Dash showed, recorded before any Dash helper changed
# --------------------------------------------------------------------------- #

def _case_args(case, trees):
    """(results folder, sample, batch, config) of an oracle case."""
    from tests.fixtures.validation_oracle.record_oracle import cases
    for name, tree, sample, batch, overrides in cases():
        if name == case:
            results = trees[tree] if tree else MISSING
            return results, sample, batch, config_for(results, **overrides)
    raise KeyError(case)


def _restore(value, results):
    return json.loads(json.dumps(value).replace("<RESULTS>", str(results)))


def _not_measured(view_value, dash_value):
    """A value the view leaves unmeasured (None, "--") where Dash showed a
    zero or a blank: the Numbers rule of plan 3e ("None means not measured
    and is never shown as 0")."""
    return view_value in (None, "--") and dash_value in (0, 0.0, "", "0.0%", "Unknown")


def _same_or_not_measured(view_value, dash_value, where):
    assert view_value == dash_value or _not_measured(view_value, dash_value), (
        where, view_value, dash_value)


def _summary_expectation(rec, summary):
    texts = rec["summary"]
    assert texts[0] == "Validation Summary"
    counts = dict(zip(texts[2:9:2], texts[1:9:2]))
    assert counts == {"Confirmed": str(summary.confirmed), "Partial": str(summary.partial),
                      "Low Confidence": str(summary.low), "No Data": str(summary.no_data)}
    rest = texts[9:]
    if summary.failed:
        assert rest.pop(0) == summary.failed_text
    else:
        assert summary.failed_text is None
    # V1: "Species checked: N" counted results; the view states checks
    # (here equal to Dash's N: one BLAST-class result per pair) and species.
    assert rest[0] == "Species checked: " and int(rest[1]) == summary.checks
    assert summary.checks_text == (
        f"Checks: {summary.checks} (sample and organism pairs); species: {summary.species}")
    if summary.checks_without_total:
        # V10: Dash summed the unrecorded totals as 0 ("Reads validated: --
        # (no validation data)" beside validated reads); the view states them.
        assert "no validation data" not in summary.reads_text
        assert "the total examined was not recorded" in summary.reads_text \
            or "whose total examined was not recorded" in summary.reads_text
        return
    assert " ".join(rest[2:]) == summary.reads_text


def _card_texts(row):
    out = [row.species, row.badge, row.explanation, "Reads validated",
           row.reads_text,
           f"({row.percent_validated_text})", "Mean identity", row.identity_text,
           "95%+ is a strong match", "Read Alignment %", row.read_alignment_text,
           "Higher = stronger"]
    if row.detail_text:
        out.append(row.detail_text)
    if row.sample_id:
        out.append(f"Sample: {row.sample_id}")
    return out


def _check_cards(rec, view):
    expected = rec["cards"]
    got = [_card_texts(r) for r in vv.sort_rows(_blast_rows(view), "percent_validated")]
    assert len(got) == len(expected)
    for g, e in zip(got, expected):
        assert len(g) == len(e), (g, e)
        for gv, ev in zip(g, e):
            if gv != ev and gv.startswith("taxid "):
                assert ev == "Unknown"  # a nameless result is named by its taxid
                continue
            if gv != ev and _v10_card(gv, ev):
                continue
            _same_or_not_measured(gv, ev, "card")


def _v10_card(view_text, dash_text):
    """V10: a total that was not recorded is "N of --", its share "(--)" and
    the low-confidence explanation says why, where Dash showed "N of 0",
    "(0.0%)" and "Weak match - treat with caution"."""
    return ((view_text.endswith(" of --") and dash_text == view_text[:-2] + "0")
            or (view_text, dash_text) == ("(--)", "(0.0%)")
            or (view_text, dash_text) == (vv.UNRECORDED_TOTAL_EXPLANATION,
                                          "Weak match - treat with caution"))


def _check_chart(rec, view):
    chart = rec["chart"]
    bars = [r for r in _blast_rows(view) if r.identity_mean is not None]
    assert view.reference_identity == 90.0
    if chart.get("x"):
        assert chart["shapes_y"] == [90]
    if not bars:
        assert chart.get("x") is None
        assert chart["annotations"] == [view.identity_chart_empty_text]
        return
    assert view.identity_chart_empty_text is None
    labels = [("Unknown" if r.species.startswith("taxid ") else r.species)[:30]
              for r in bars]
    assert labels == chart["x"]
    assert [r.identity_mean for r in bars] == pytest.approx(chart["y"])
    for row, (lo, hi) in zip(bars, chart["customdata"]):
        if row.identity_max is None:
            # Dash drew a bar without a range from 0 to its mean (a minimum of
            # 0 is "not measured"); the view sends no range for it.
            assert (lo, hi) == (0.0, 0.0)
            continue
        assert (row.identity_min, row.identity_max) == pytest.approx((lo, hi))


def _check_table(rec, view):
    rows = vv.sort_rows(_blast_rows(view), "percent_validated")
    assert len(rows) == len(rec["table"])
    for row, dash in zip(rows, rec["table"]):
        mine = {
            "species": row.species, "sample_id": row.sample_id,
            "total_reads": row.total_reads, "validated_reads": row.validated_reads,
            "percent_validated": (None if row.percent_validated is None
                                  else round(row.percent_validated, 1)),
            "percent_identity_mean": (None if row.identity_mean is None
                                      else round(row.identity_mean, 1)),
            "identity_range": row.identity_range_text,
            "alignment_length_mean": (None if row.alignment_length_mean is None
                                      else round(row.alignment_length_mean, 0)),
            "coverage_breadth": (None if row.read_alignment is None
                                 else round(row.read_alignment * 100, 1)),
            "reference_accession": row.reference_accession,
            "reference_length": row.reference_length,
            "status": row.status,
        }
        for key, dash_value in dash.items():
            if key == "species" and mine[key].startswith("taxid "):
                assert dash_value == "Unknown"
                continue
            _same_or_not_measured(mine[key], dash_value, key)


@pytest.mark.parametrize("case", sorted(set(ORACLE) - {"on_demand|All Samples"}))
def test_the_view_states_what_dash_shows(trees, case):
    """Against the oracle, except the rows marked as corrections: V1 (the
    check and species counts), V5 (barcode04, a sample without results),
    V10 (a total that was not recorded: "N of --", "(--)", its explanation
    and the summary's reads line), a value not measured (None and "--"
    where Dash showed 0 or "0.0%"), and a result without a name (its taxid
    where Dash showed "Unknown"). The tree with an old on-demand record is
    the correction of ``test_an_old_on_demand_record_replaces_nothing``."""
    results, sample, batch, config = _case_args(case, trees)
    rec = _restore(ORACLE[case], results)
    view = vv.gather_validation(config=config, backend_status={"running": False},
                                sample=sample, main_dir=str(results),
                                view_mode="batch" if batch else "cumulative", batch=batch)
    assert view.state in ("ok", "diagnostic"), view.message
    assert [dict(r.store) for r in view.rows] == rec["store"]["results"]
    empty = rec["empty"]
    if view.state == "diagnostic":
        assert empty["visible"] and not empty["results_visible"]
        d = view.diagnosis
        assert empty["texts"] == [d.title, f"{d.headline} {d.detail}".strip()]
        assert rec["summary"] == [d.headline] + ([d.detail] if d.detail else [])
        return
    if case == "synthetic|barcode04":
        # V5: Dash read the run-level diagnosis; the view states the sample.
        assert empty["texts"][0] == "Nothing To Validate"
        assert view.blast_state == "sample_without_results"
        return
    _summary_expectation(rec, view.blast)
    if view.blast_state != "results":
        assert empty["visible"] and not empty["results_visible"]
        assert empty["texts"] == [view.blast_title, view.blast_message]
        return
    assert not empty["visible"] and empty["results_visible"]
    _check_cards(rec, view)
    _check_chart(rec, view)
    _check_table(rec, view)


#: Columns the CSV writes from the view's row, not from the Store: a value
#: that was not measured is an empty cell, never 0 (V10), and the species is
#: the name the screen shows.
CSV_FROM_ROW = ("species", "total_reads", "percent_validated", "percent_identity_mean",
                "percent_identity_min", "percent_identity_max", "coverage_breadth",
                "alignment_length_mean", "reference_length", "coverage_depth_mean",
                "coverage_concentrated", "avg_mapq")


def _row_cell(row, column):
    value = {
        "species": row.species, "total_reads": row.total_reads,
        "percent_validated": row.percent_validated,
        "percent_identity_mean": row.identity_mean,
        "percent_identity_min": row.identity_min,
        "percent_identity_max": row.identity_max,
        "coverage_breadth": (None if row.read_alignment is None
                             else round(row.read_alignment * 100, 1)),
        "alignment_length_mean": row.alignment_length_mean,
        "reference_length": row.reference_length,
        "coverage_depth_mean": (None if not row.store.get("coverage_depth_mean")
                                else float(row.store["coverage_depth_mean"])),
        "coverage_concentrated": (None if row.genome_breadth is None
                                  else row.coverage_concentrated),
        "avg_mapq": row.avg_mapq,
    }[column]
    return "" if value is None else str(value)


def _csv(text):
    import csv
    return list(csv.reader(io.StringIO(text)))


def test_the_csv_is_dashs_export(trees):
    """``validation_csv`` is the file Dash's Export Report wrote (the
    BLAST-class store rows, Read Alignment as a percentage), with Dash's
    columns in Dash's order, except that the columns of ``CSV_FROM_ROW``
    come from the view's row (correction V10 carried to the export; a
    species column is added where the Store had none)."""
    for case in ("synthetic|All Samples", "failed_tsv|All Samples",
                 "minimap2_aggregate_beside_blast|All Samples"):
        results, sample, batch, config = _case_args(case, trees)
        rec = _restore(ORACLE[case], results)
        view = _view(results, sample, config=config)
        rows = _blast_rows(view)
        blast = [r for r in rec["store"]["results"]
                 if r.get("validation_method", "blast") != "minimap2"]
        # Dash's columns are the Store's fields in first-appearance order
        # (ValidationResult's order; the oracle was written with sorted keys).
        order = [f.name for f in fields(ValidationResult)]
        columns = []
        for row in blast:
            columns += [k for k in sorted(row, key=order.index) if k not in columns]
        df = pd.DataFrame(blast, columns=columns)
        df["coverage_breadth"] = (df["coverage_breadth"] * 100).round(1)
        dash = _csv(df.to_csv(index=False))
        header = list(dash[0])
        if "species" not in header:
            header.insert(header.index("taxid") + 1, "species")
        got = _csv(vv.validation_csv(view))
        assert got[0] == header
        assert len(got) == len(dash) == len(rows) + 1
        for cells, dash_cells, row in zip(got[1:], dash[1:], rows):
            for column, cell in zip(header, cells):
                if column in CSV_FROM_ROW:
                    assert cell == _row_cell(row, column), (case, column)
                else:
                    assert cell == dash_cells[dash[0].index(column)], (case, column)


def test_the_csv_writes_no_zero_for_a_value_not_measured(trees):
    """V10 in the export: a total that was not recorded, and the identity,
    share and read alignment of a failed check, are empty cells (Dash wrote
    0 and 0.0); the species is the name the screen shows."""
    view = _view(trees["minimap2_aggregate_beside_blast"])
    [row] = _blast_rows(view)
    [header, cells] = _csv(vv.validation_csv(view))
    got = dict(zip(header, cells))
    assert (got["validated_reads"], got["total_reads"], got["percent_validated"]) == (
        "40", "", "")
    assert got["species"] == row.species != ""

    view = _view(trees["failed_tsv"])
    header, *lines = _csv(vv.validation_csv(view))
    failed = next(dict(zip(header, c)) for c in lines if c[header.index("taxid")] == "562")
    assert failed["status"] == "failed"
    assert (failed["percent_identity_mean"], failed["coverage_breadth"],
            failed["percent_validated"], failed["total_reads"]) == ("", "", "", "")
    assert failed["species"] != ""


def test_the_blast_csv_writes_no_mapq_for_a_method_that_does_not_measure_it(trees):
    """Sequence matching measures no mapping quality: a BLAST result's
    avg_mapq cell is empty, where the Store holds the parser's 0.0 (the
    residual of the final review of plan 3f)."""
    view = _view(trees["synthetic"])
    header, *lines = _csv(vv.validation_csv(view))
    assert "avg_mapq" in header
    blast = [dict(zip(header, c)) for c in lines
             if c[header.index("validation_method")] == "blast"]
    assert blast
    assert {r["avg_mapq"] for r in blast} == {""}


def test_a_csv_of_a_view_that_is_not_ok_states_its_state(trees):
    view = _view(MISSING)
    text = vv.validation_csv(view)
    assert text.splitlines()[0] == "state,message"
    assert "diagnostic" in text and "Results directory not found." in text


# --------------------------------------------------------------------------- #
# Where the rows come from
# --------------------------------------------------------------------------- #

def test_rows_come_from_the_shared_parser(trees, monkeypatch):
    """Every result comes through ``get_validation_parser(main_dir)
    .get_validation_results(...)``; the view opens no file of the results
    folder itself."""
    results = trees["synthetic"]
    real = get_validation_parser(str(results)).get_validation_results()
    calls = []

    class Recording:
        def get_validation_results(self, **kwargs):
            calls.append(kwargs)
            return list(real)

        def __getattr__(self, name):
            raise AssertionError(f"the view used parser.{name}")

    monkeypatch.setattr(vv, "get_validation_parser",
                        lambda main_dir: calls.append(main_dir) or Recording())
    opened = []
    real_open = open

    def watching_open(file, *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and str(results) in str(file):
            opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", watching_open)
    monkeypatch.setattr(io, "open", watching_open)
    view = _view(results)
    assert view.state == "ok"
    assert calls == [str(results), {"batch_id": None}]
    assert len(view.rows) == len(real)
    assert opened == []


def test_a_minimap2_only_aggregate_does_not_hide_blast(trees):
    """Review Focus 1: the on-disk BLAST TSV beside a minimap2-only aggregate
    is shown, under either configured method, never as "BLAST Not Run"."""
    results = trees["minimap2_aggregate_beside_blast"]
    for method in ("both", "minimap2"):
        view = _view(results, method=method)
        assert view.blast_state == "results", method
        assert [(r.sample_id, r.taxid) for r in _blast_rows(view)] == [("barcode01", 562)]
        assert view.blast_title is None


def test_blast_not_run_and_no_blast_results_are_stated(trees):
    view = _view(trees["minimap2_only"], method="minimap2")
    assert (view.blast_state, view.blast_title) == ("not_run", "BLAST Not Run")
    assert "the validation method is set to 'minimap2'" in view.blast_message
    view = _view(trees["synthetic"], "barcode02")
    assert (view.blast_state, view.blast_title, view.blast_message) == (
        "none", "No BLAST Results",
        "No BLAST read validation results found for the current sample.")


def test_a_sample_without_results_is_stated_as_such(trees, tmp_path):
    """Review Focus 2, V5: a selected barcode with no results while others
    have them is stated as such, never as the run-level diagnosis."""
    view = _view(trees["synthetic"], "barcode04")
    assert view.state == "ok" and view.diagnosis is None
    assert view.blast_state == "sample_without_results"
    assert view.blast_message == (
        "No validation results for barcode04. 7 results exist for other samples.")
    assert "Waiting" not in view.blast_message and view.rows == ()
    assert view.blast.checks == 0
    # One result elsewhere: the singular.
    results = tmp_path / "results"
    vdir = results / "validation"
    vdir.mkdir(parents=True)
    (vdir / "validation_results.json").write_text(json.dumps({
        "validation_method": "blast", "results": {"barcode01": {"562": {
            "species": "Escherichia coli", "kraken_reads": 20, "blast_hits": 18,
            "hit_rate": 0.9, "avg_identity": 99.0}}}}))
    view = _view(results, "barcode02")
    assert view.blast_message == (
        "No validation results for barcode02. 1 result exists for other samples.")


def test_failed_and_examined_but_unvalidated_are_not_no_data(trees):
    """Review Focus 4: a check that raised reads Failed, one that examined
    reads and validated none Low Confidence; Failed can be filtered and is
    in the summary's failure line."""
    examined = [r for r in _view(trees["synthetic"], "barcode03").rows if r.taxid == 562]
    assert [(r.status, r.badge) for r in examined] == [("low", "Low Confidence")]
    assert examined[0].validated_reads == 0 and examined[0].total_reads == 150
    view = _view(trees["failed_tsv"])
    failed = [r for r in _blast_rows(view) if r.taxid == 562]
    assert [(r.status, r.badge, r.explanation) for r in failed] == [
        ("failed", "Failed", "Check did not complete")]
    assert failed[0].errors and failed[0].status_rank == 5
    assert view.blast.failed == 1 and view.blast.no_data == 0
    assert view.blast.failed_text == (
        "1 validation failed (the check itself did not complete); see the run log.")
    assert ("Failed", "failed") in view.status_filters


def test_the_summary_counts_checks_and_species(tmp_path):
    """V1: one organism in two samples is two checks and one species."""
    results = tmp_path / "results"
    vdir = results / "validation"
    vdir.mkdir(parents=True)
    entry = {"species": "Escherichia coli", "kraken_reads": 20, "blast_hits": 18,
             "hit_rate": 0.9, "avg_identity": 99.0}
    (vdir / "validation_results.json").write_text(json.dumps({
        "validation_method": "blast",
        "results": {"barcode01": {"562": entry}, "barcode02": {"562": entry},
                    "barcode03": {"1280": dict(entry, species="Staphylococcus aureus")}}}))
    view = _view(results)
    assert (view.blast.checks, view.blast.species) == (3, 2)
    assert view.blast.checks_text == "Checks: 3 (sample and organism pairs); species: 2"
    assert view.blast.reads_text == "54 of 60 reads validated (90.0%)"
    assert (view.minimap2.checks, view.minimap2.reads_text) == (
        0, "Reads validated: -- (no validation data)")


def test_the_status_filters_are_words_and_offer_failed(trees):
    view = _view(trees["synthetic"])
    assert view.status_filters == (
        ("All", "all"), ("Confirmed", "confirmed"), ("Partial", "partial"),
        ("Low Confidence", "low"), ("No Data", "no_data"), ("Failed", "failed"))
    assert view.sort_options == (
        ("Validation %", "percent_validated"), ("Read Count", "validated_reads"),
        ("Identity %", "percent_identity_mean"), ("Species Name", "species"))


def test_the_run_wide_summary_is_not_sent(trees, monkeypatch):
    """V6: the store's run-wide summary is dropped; nothing computes it."""
    monkeypatch.setattr(ValidationParser, "get_validation_summary",
                        lambda self: (_ for _ in ()).throw(AssertionError("called")))
    view = _view(trees["synthetic"], "barcode01")
    assert view.state == "ok"
    assert "summary" not in {f.name for f in fields(view)}
    assert view.blast.checks == 2  # barcode01's own rows, not the run's


def test_a_result_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database(
        tmp_path, monkeypatch):
    """Review Focus 3, V7: on a database whose taxids are not NCBI's, a
    result keyed by the database taxid 4005020 takes its own entry's name,
    and a result at 1392 (another organism's node there, B. anthracis's
    NCBI taxid) is not given that entry's name."""
    results = tmp_path / "results"
    write_gtdb(results)
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    names = {r.taxid: r.species for r in _view(results, profile=NOT_NCBI).rows}
    assert names[GTDB_ANTHRACIS] == "Bacillus anthracis"
    assert names[NCBI_ANTHRACIS] == f"taxid {NCBI_ANTHRACIS}"
    # On a database whose taxids are NCBI's the NCBI taxid names it.
    vv.clear_validation_memo()
    names = {r.taxid: r.species for r in _view(
        results, profile={"taxids_are_ncbi": True, "generates_gtdb_variants": False}).rows}
    assert names[NCBI_ANTHRACIS] == "Bacillus anthracis"


def test_an_old_on_demand_record_replaces_nothing(trees):
    """Dash showed the record's figures in place of the pipeline's, whatever
    was checked after it (V11 of plan 4g)."""
    recorded = {(r["sample_id"], r["taxid"]): r["validated_reads"] for r in
                ORACLE["on_demand|All Samples"]["store"]["results"]}
    assert recorded[("barcode01", 1280)] == 90
    rows = [r for r in _view(trees["on_demand"]).rows
            if (r.sample_id, r.taxid) == ("barcode01", 1280)]
    assert [(r.method_class, r.status, r.validated_reads) for r in rows] == [
        ("blast", "low", 10)]


def test_scope_and_criteria_texts_are_dashs(trees):
    results = trees["synthetic"]
    config = config_for(results, minimap2_min_mapq=17)
    for sample in (ALL, "barcode02", None):
        view = _view(results, sample, config=config)
        assert view.scope_text == _format_scope_text(sample)
        assert view.criteria_text == _format_criteria_text(config)
    assert "MAPQ >= 17" in view.criteria_text
    assert view.reference_identity == ValidationParser.MIN_IDENTITY_THRESHOLD == 90.0


def test_rows_carry_what_the_per_read_view_needs(trees):
    """Task 3 builds on a row: key, sample, taxid, mean identity, genome
    breadth and concentration; the key is unique in the view."""
    view = _view(trees["synthetic"])
    keys = [r.key for r in view.rows]
    assert len(keys) == len(set(keys))
    tul4 = [r for r in view.rows if r.key == "barcode05|263|minimap2"][0]
    assert tul4.genome_breadth is not None and tul4.coverage_concentrated is True
    blast = [r for r in view.rows if r.key == "barcode01|1280|blast"][0]
    assert blast.identity_mean == pytest.approx(blast.store["percent_identity_mean"])
    assert blast.genome_breadth is None


# --------------------------------------------------------------------------- #
# Batches
# --------------------------------------------------------------------------- #

def _batch_tree(root: Path, batches: int) -> Path:
    bdir = root / "results" / "validation" / "blast" / "batch"
    bdir.mkdir(parents=True)
    t = time.time() - 120
    for b in range(1, batches + 1):
        f = bdir / f"barcode01_taxid562_{b}.blast.tsv"
        f.write_text("read_1\tref\t99.0\t500\t1\t0\t1\t500\t1\t500\t1e-50\t900\n")
        os.utime(f, (t, t))
    os.utime(bdir, (t, t))
    return root / "results"


def test_the_batch_view_lists_at_most_100_newest_first_and_states_the_rest(tmp_path):
    results = _batch_tree(tmp_path, 120)
    view = _view(results, view_mode="batch", batch="50")
    b = view.batch
    assert b.available and b.mode == "batch" and b.batch == "50"
    assert len(b.options) == 100
    assert b.options[0] == ("Batch 120", "120") and b.options[-1] == ("Batch 21", "21")
    assert b.overflow_text == "...showing latest 100 of 120 batches"
    # An id that is not listed is the newest; cumulative ignores the batch.
    assert _view(results, view_mode="batch", batch="9999").batch.batch == "120"
    cumulative = _view(results, batch="50").batch
    assert (cumulative.mode, cumulative.batch) == ("cumulative", None)
    small = _view(_batch_tree(tmp_path / "small", 3), view_mode="batch").batch
    assert small.overflow_text is None and small.batch == "3"
    none = tmp_path / "none"
    none.mkdir()
    assert _view(none, view_mode="batch").batch == vv.BatchState(
        available=False, mode="cumulative", batch=None, options=(), overflow_text=None)


def test_the_batch_view_reads_the_batch(trees):
    view = _view(trees["synthetic"], view_mode="batch", batch="1")
    assert view.batch.mode == "batch" and view.batch.batch == "1"
    assert {r.taxid for r in view.rows} == {1773}


def test_query_text_is_normalised_never_refused():
    n = vv.normalise_validation_query
    assert n({}) == ("cumulative", None)
    assert n({"view": "batch", "batch": "12"}) == ("batch", "12")
    assert n({"view": "sideways", "batch": ["1", "2"]}) == ("cumulative", None)
    assert n({"view": ["batch", "batch"]}) == ("cumulative", None)
    assert n(None) == ("cumulative", None)
    assert n({"view": 3, "batch": 4}) == ("cumulative", None)


def test_the_batch_memo_is_reset_by_both_paths(tmp_path):
    """V9: the batch-id memo is cleared at a run boundary and in a cold cell."""
    from scripts.perf import instrument
    results = _batch_tree(tmp_path, 3)
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        assert vv.enumerate_batch_ids(str(results)) == ("3", "2", "1")
        assert vv._batch_ids_memo
        reset()
        assert not vv._batch_ids_memo, reset


# --------------------------------------------------------------------------- #
# States
# --------------------------------------------------------------------------- #

def test_diagnoses_are_dashs(trees):
    view = _view(trees["synthetic"], config=config_for(trees["synthetic"],
                                                       blast_validation=False))
    assert view.state == "diagnostic" and view.rows == ()
    assert (view.diagnosis.code, view.diagnosis.title) == ("disabled", "Validation Disabled")
    view = _view(trees["synthetic"], running=True,
                 config=config_for(trees["synthetic"], processing_mode="realtime"))
    assert view.state == "ok"  # results exist: the run state is not a diagnosis


def test_a_parser_failure_is_the_error_state_logged_once(trees, monkeypatch, caplog):
    class Broken:
        def get_validation_results(self, **kwargs):
            raise RuntimeError("disk on fire")

    monkeypatch.setattr(vv, "get_validation_parser", lambda main_dir: Broken())
    with caplog.at_level(logging.WARNING, logger=vv.__name__):
        first = _view(trees["synthetic"])
        second = _view(trees["synthetic"])
    assert first.state == second.state == "error"
    # The exception's type only (its text may carry a server path); the
    # text goes to the log.
    assert first.message == "The validation results could not be read: RuntimeError."
    assert first.rows == () and first.diagnosis is None
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "disk on fire" in warnings[0].getMessage()


# --------------------------------------------------------------------------- #
# The memo
# --------------------------------------------------------------------------- #

def _counted(results, sample=ALL, **kwargs):
    with patch.object(vv, "_build_view", wraps=vv._build_view) as build:
        view = _view(results, sample, **kwargs)
    return view, build.call_count


def test_one_build_per_key(trees, monkeypatch, epoch):
    results = trees["synthetic"]
    first, built = _counted(results)
    assert built == 1
    again, built = _counted(results)
    assert (again is first, built) == (True, 0)
    assert _counted(results, "barcode01")[1] == 1
    assert _counted(results, view_mode="batch", batch="1")[1] == 1
    assert _counted(results, method="blast")[1] == 1
    assert _counted(results, running=True)[1] == 1  # the backend's running
    assert _counted(results, profile={  # the database flags
        "taxids_are_ncbi": True, "generates_gtdb_variants": False})[1] == 1
    monkeypatch.setattr(vv, "mapping_collection_signature", lambda c: "moved")
    assert _counted(results)[1] == 1  # the taxid mappings' signature
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    assert _counted(results)[1] == 1  # a watchlist change rebuilds
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    assert _counted(results)[1] == 1
    monkeypatch.setattr(epoch, "_freshness_epoch", 0)
    assert [_counted(results)[1] for _ in range(2)] == [1, 1]


def test_a_view_is_memoised_only_when_ok(trees, monkeypatch, epoch):
    results = trees["synthetic"]
    disabled = config_for(results, blast_validation=False)
    first, second = (_view(results, config=disabled) for _ in range(2))
    assert first.state == "diagnostic" and first is not second
    assert not vv._view_memo

    class Broken:
        def get_validation_results(self, **kwargs):
            raise RuntimeError("no")

    with patch.object(vv, "get_validation_parser", lambda main_dir: Broken()):
        assert [_counted(results)[1] for _ in range(2)] == [1, 1]
    assert not vv._view_memo
    _view(results)
    assert len(vv._view_memo) == 1


def test_at_most_16_entries(trees, epoch):
    results = trees["synthetic"]
    first = _view(results, config=config_for(results, minimap2_min_mapq=0))
    for n in range(1, 16):
        _view(results, config=config_for(results, minimap2_min_mapq=n))
    assert _view(results, config=config_for(results, minimap2_min_mapq=0)) is first
    for n in range(16, 20):
        _view(results, config=config_for(results, minimap2_min_mapq=n))
    assert len(vv._view_memo) == 16
    assert _counted(results, config=config_for(results, minimap2_min_mapq=0))[1] == 0
    assert _counted(results, config=config_for(results, minimap2_min_mapq=1))[1] == 1


def test_concurrent_first_readers_build_once(trees, monkeypatch, epoch):
    results = trees["synthetic"]
    built, real = [], vv._build_view

    def build(*args, **kwargs):
        built.append(1)
        time.sleep(0.2)
        return real(*args, **kwargs)

    monkeypatch.setattr(vv, "_build_view", build)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(_view(results))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(v is out[0] for v in out)


def test_a_hit_does_not_wait_behind_another_keys_build(trees, monkeypatch, epoch):
    results = trees["synthetic"]
    first = _view(results)
    entered, release = threading.Event(), threading.Event()
    real = vv._build_view

    def build(*args, **kwargs):
        entered.set()
        release.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(vv, "_build_view", build)
    builder = threading.Thread(target=lambda: _view(results, "barcode01"))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(_view(results)))
    try:
        assert entered.wait(5)
        reader.start()
        reader.join(2)
        assert not reader.is_alive(), "the hit waited behind another key's build"
        assert out[0] is first
    finally:
        release.set()
        builder.join()
        if reader.ident is not None:
            reader.join()


def test_older_epochs_are_dropped(trees, monkeypatch, epoch):
    synthetic, on_demand = trees["synthetic"], trees["on_demand"]
    _view(synthetic)
    _view(synthetic, "barcode01")
    _view(on_demand)
    assert [(k[0], k[1]) for k in vv._view_memo] == (
        [(os.path.realpath(synthetic), 5)] * 2 + [(os.path.realpath(on_demand), 5)])
    monkeypatch.setattr(epoch, "_freshness_epoch", 6)
    _view(synthetic)
    assert [(k[0], k[1]) for k in vv._view_memo] == [
        (os.path.realpath(on_demand), 5), (os.path.realpath(synthetic), 6)]


def test_memo_is_reset_by_both_paths(trees, epoch):
    from scripts.perf import instrument
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _view(trees["synthetic"])
        assert vv._view_memo
        reset()
        assert not vv._view_memo, reset


def test_the_view_module_imports_no_web_framework():
    src = Path(vv.__file__).read_text()
    assert "pydantic" not in src and "fastapi" not in src


def test_a_view_is_plain_data(trees):
    view = _view(trees["synthetic"])
    json.dumps(asdict(view), default=dict)


# --------------------------------------------------------------------------- #
# Fix round 1: V10, V11, V5 in a batch, the chart over failed checks
# --------------------------------------------------------------------------- #

def test_an_unrecorded_total_is_not_measured(trees, tmp_path):
    """V10: validated reads against a total of 0 mean the total was not
    recorded (a TSV without its statistics file): None and "--", never
    "of 0" or 0.0%, and the summary states the validated reads."""
    view = _view(trees["minimap2_aggregate_beside_blast"])
    [row] = _blast_rows(view)
    assert (row.validated_reads, row.total_reads, row.reads_text) == (40, None, "40 of --")
    assert (row.percent_validated, row.percent_validated_text) == (None, "--")
    assert (row.status, row.badge) == ("low", "Low Confidence")
    assert row.explanation == (
        "The number of reads examined was not recorded, so the share validated is unknown.")
    assert row.store["total_reads"] == 0  # the Store row stays as the parser made it
    assert view.blast.checks_without_total == 1
    assert view.blast.reads_text == (
        "40 reads validated; the total examined was not recorded for 1 check.")

    view = _view(trees["failed_tsv"])
    rows = {r.taxid: r for r in _blast_rows(view)}
    assert (rows[1280].reads_text, rows[1280].explanation) == (
        "25 of --", vv.UNRECORDED_TOTAL_EXPLANATION)
    assert (rows[562].reads_text, rows[562].status, rows[562].explanation) == (
        "5 of --", "failed", "Check did not complete")
    assert view.blast.reads_text == (
        "30 reads validated; the total examined was not recorded for 2 checks.")
    # The minimap2 rows of that tree carry their totals.
    assert view.minimap2.checks_without_total == 0

    # Recorded and unrecorded totals in one summary.
    results = tmp_path / "results"
    vdir = results / "validation"
    (vdir / "blast").mkdir(parents=True)
    (vdir / "validation_results.json").write_text(json.dumps({
        "validation_method": "blast", "results": {"barcode01": {"562": {
            "species": "Escherichia coli", "kraken_reads": 20, "blast_hits": 18,
            "hit_rate": 0.9, "avg_identity": 99.0}}}}))
    tsv = vdir / "blast" / "barcode02_taxid1280.blast.tsv"
    tsv.write_text("".join(
        f"read_{i}\tref\t98.0\t500\t1\t0\t1\t500\t1\t500\t1e-50\t900\n"
        for i in range(40)))
    t = time.time() - 120
    os.utime(tsv, (t, t))
    assert _view(results).blast.reads_text == (
        "18 of 20 reads validated (90.0%); 40 more reads validated in 1 check "
        "whose total examined was not recorded.")


def test_one_more_read_is_singular():
    """The summary counts one unrecorded-total read as "1 more read"."""
    rows = vv.build_rows([
        {"sample_id": "b1", "taxid": 562, "validation_method": "blast",
         "status": "confirmed", "total_reads": 20, "validated_reads": 18,
         "percent_validated": 90.0},
        {"sample_id": "b2", "taxid": 1280, "validation_method": "blast",
         "status": "low", "total_reads": 0, "validated_reads": 1},
    ], {})
    assert vv.method_summary(rows).reads_text == (
        "18 of 20 reads validated (90.0%); 1 more read validated in 1 check "
        "whose total examined was not recorded.")
    assert vv.method_summary(rows[1:]).reads_text == (
        "1 read validated; the total examined was not recorded for 1 check.")


def test_a_total_of_zero_has_no_share_validated():
    """Nothing examined and nothing validated: the counts read "0 of 0" and
    the share is not measured ("--"), never "0.0%"."""
    [row] = vv.build_rows([
        {"sample_id": "b1", "taxid": 562, "validation_method": "blast",
         "status": "no_data", "total_reads": 0, "validated_reads": 0,
         "percent_validated": 0.0}], {})
    assert (row.status, row.badge) == ("no_data", "No Data")
    assert (row.reads_text, row.total_reads) == ("0 of 0", 0)
    assert (row.percent_validated, row.percent_validated_text) == (None, "--")
    [header, cells] = _csv(vv.validation_csv(_ok_view((row,))))
    got = dict(zip(header, cells))
    assert (got["total_reads"], got["validated_reads"], got["percent_validated"]) == (
        "0", "0", "")


def _ok_view(rows):
    """What ``validation_csv`` reads of an ok view holding ``rows``."""
    from types import SimpleNamespace
    return SimpleNamespace(state=vv.STATE_OK, rows=tuple(rows), message="",
                           blast_message="", blast_state="results", diagnosis=None)


def test_visualization_only_reads_the_folder(trees, tmp_path):
    """V11: a folder opened without a run is read whatever blast_validation
    says (the setting describes the next run)."""
    results = trees["synthetic"]
    config = config_for(results, blast_validation=False, visualization_only=True)
    view = _view(results, config=config)
    assert view.state == "ok" and view.blast_state == "results" and len(view.rows) == 7
    empty = tmp_path / "results"
    empty.mkdir()
    view = _view(empty, config=config_for(empty, blast_validation=False,
                                          visualization_only=True))
    assert view.state == "diagnostic" and view.diagnosis.code == "no_results_viz"
    assert view.message.startswith("No validation results in this results folder.")


def test_a_sample_without_results_in_a_batch_counts_that_batch(trees, tmp_path):
    view = _view(trees["synthetic"], "barcode02", view_mode="batch", batch="1")
    assert view.blast_message == (
        "No validation results for barcode02. "
        "2 results exist for other samples in this batch.")
    results = _batch_tree(tmp_path, 3)
    view = _view(results, "barcode02", view_mode="batch", batch="2")
    assert view.blast_message == (
        "No validation results for barcode02. "
        "1 result exists for other samples in this batch.")


def test_the_chart_does_not_say_failed_checks_were_examined(tmp_path):
    from tests.validation_trees import FAILED_TSV
    results = tmp_path / "results"
    (results / "validation" / "blast").mkdir(parents=True)
    tsv = results / "validation" / "blast" / "barcode01_taxid562.blast.tsv"
    tsv.write_text(FAILED_TSV)
    t = time.time() - 120
    os.utime(tsv, (t, t))
    view = _view(results)
    assert [r.status for r in _blast_rows(view)] == ["failed"]
    assert view.identity_chart_empty_text == (
        "Every BLAST check failed; see the result cards below.")


# --------------------------------------------------------------------------- #
# The match-quality chart and the per-read selector (plan 3e Task 7)
# --------------------------------------------------------------------------- #

def _a_row(**fields):
    base = {"sample_id": "barcode01", "taxid": 562, "species": "Escherichia coli",
            "validation_method": "blast", "status": "partial", "validated_reads": 10,
            "total_reads": 20, "percent_validated": 50.0}
    base.update(fields)
    return vv._row(base, {}, f"{base['sample_id']}|{base['taxid']}|blast")


def test_whether_a_result_is_below_the_identity_line_is_decided_in_python():
    """Ruling T7-a: the chart's caution bars follow a field Python sets, so
    the browser compares no numbers. Not measured is None, never False."""
    assert vv.REFERENCE_IDENTITY == 90.0
    assert _a_row(percent_identity_mean=89.9).identity_below_reference is True
    assert _a_row(percent_identity_mean=90.0).identity_below_reference is False
    assert _a_row(percent_identity_mean=97.5).identity_below_reference is False
    assert _a_row(percent_identity_mean=0.0).identity_below_reference is None
    assert _a_row().identity_below_reference is None


def test_the_results_below_the_line_are_stated_in_words():
    """Colour is never the only signal: the chart states how many results
    have a mean identity below the line, with singular and plural forms,
    and nothing when none is below it."""
    low, high = _a_row(percent_identity_mean=85.0), _a_row(percent_identity_mean=95.0)
    unmeasured = _a_row()
    assert vv.identity_below_reference_text([high, unmeasured]) is None
    assert vv.identity_below_reference_text([low, high]) == (
        "1 result has a mean identity below the 90% minimum for confidence.")
    assert vv.identity_below_reference_text([low, low, high]) == (
        "2 results have a mean identity below the 90% minimum for confidence.")
    assert vv.REFERENCE_LABEL == "90% minimum for confidence"


def test_the_view_carries_the_line_its_label_and_the_below_text(trees):
    view = _view(trees["synthetic"])
    blast = _blast_rows(view)
    assert view.reference_label == "90% minimum for confidence"
    for r in blast:
        assert r.identity_below_reference == (
            None if r.identity_mean is None else r.identity_mean < 90.0)
    assert view.identity_below_reference_text == vv.identity_below_reference_text(blast)


# --------------------------------------------------------------------------- #
# Rulings T9-a and T9-b (plan 3e Task 9): the per-read sample label, the
# chart's selection
# --------------------------------------------------------------------------- #

def _numbered(n: int, **fields):
    """``n`` BLAST rows of barcode01, taxids 1..n, mean identity 80 + i/10."""
    return [_a_row(taxid=i, percent_identity_mean=80.0 + i / 10, **fields)
            for i in range(1, n + 1)]


def test_a_read_group_carries_its_plain_label():
    """T9-a: the per-read sample select names each sample in words, beside
    Dash's section header, which keeps its dashes."""
    from nanometa_live.viewmodels.validation_texts import read_groups
    rows = [_a_row(taxid=562), _a_row(taxid=1280), _a_row(sample_id="barcode02")]
    assert [(g.sample, g.count, g.label, g.header) for g in read_groups(rows)] == [
        ("barcode01", 2, "barcode01 (2 species)", "-- barcode01 (2 species) --"),
        ("barcode02", 1, "barcode02 (1 species)", "-- barcode02 (1 species) --")]


def test_the_chart_shows_every_measured_result_up_to_100():
    """T9-b: up to 100 measured results, the chart draws each, in the
    results' order, and states no remainder; a result not measured has no
    bar."""
    rows = _numbered(100) + [_a_row(taxid=999)]
    keys, text = vv.chart_selection(rows)
    assert keys == tuple(r.key for r in rows[:100])
    assert text is None
    assert vv.chart_selection([]) == ((), None)


def test_the_chart_shows_the_100_lowest_identities_and_says_so():
    """T9-b: past 100 measured results the chart draws the 100 with the
    lowest mean identity, ties by status rank and then key, in the results'
    order, and says how many it leaves to the table. Three results share
    the identity at the boundary (slots 99 to 101): the Confirmed one is
    kept by its rank, then the lower key; the third is left out. They come
    in the order an identity-only or an identity-and-rank sort would get
    wrong."""
    below = [_a_row(taxid=i, percent_identity_mean=80.0 + i / 10) for i in range(1, 99)]
    above = [_a_row(taxid=i, percent_identity_mean=80.0 + i / 10) for i in range(101, 151)]
    left_out = _a_row(taxid=3000, percent_identity_mean=90.0)
    by_key = _a_row(taxid=2999, percent_identity_mean=90.0)
    by_rank = _a_row(taxid=3001, percent_identity_mean=90.0, status="confirmed")
    assert by_rank.status_rank < by_key.status_rank == left_out.status_rank
    rows = [left_out, by_key, by_rank] + below + above + [_a_row(taxid=4000)]
    keys, text = vv.chart_selection(rows)
    assert len(keys) == validation_texts.CHART_CAP == 100
    assert set(keys) == {r.key for r in below} | {by_rank.key, by_key.key}
    assert left_out.key not in keys
    # The highest mean identity is left to the table.
    assert "barcode01|150|blast" not in keys
    assert keys == tuple(r.key for r in rows if r.key in set(keys))
    assert text == ("Showing the 100 results with the lowest mean identity of 151; "
                    "the table lists all.")
    many = _numbered(3096 // 3)
    assert vv.chart_selection(many)[1] == (
        "Showing the 100 results with the lowest mean identity of 1,032; the table lists all.")


def test_the_view_carries_the_chart_selection(trees):
    view = _view(trees["synthetic"])
    assert (view.chart_keys, view.chart_remainder_text) == vv.chart_selection(_blast_rows(view))
    assert view.chart_keys and view.chart_remainder_text is None


# --------------------------------------------------------------------------- #
# The parser's rules, as the view states them (plan 3e Task 10: VAL-09, VAL-13,
# VAL-27 to VAL-32). The rules are the parser's and this plan does not change
# them; these tests pin that the view carries them through unchanged.
# --------------------------------------------------------------------------- #

def _blast_row(i: int) -> str:
    return f"read{i}\tref1\t98.5\t1500\t2\t0\t1\t1500\t1\t1500\t1e-80\t2700\n"


def test_a_batch_result_reads_its_batch_denominator_and_name(tmp_path):
    """VAL-09, VAL-13: in the single-batch view a BLAST result takes its
    read total from the batch's statistics file (40 of 42, never "40 of --"
    or "40 of 0") and its name from the run-so-far result of the same
    organism, with no watchlist to name it."""
    results = tmp_path / "results"
    blast = results / "validation" / "blast"
    batch = blast / "batch"
    batch.mkdir(parents=True)
    (blast / "barcode01_taxid263.blast.tsv").write_text(
        "".join(_blast_row(i) for i in range(90)))
    (blast / "barcode01_taxid263.blast_stats.json").write_text(json.dumps({
        "sample_id": "barcode01", "taxid": 263, "species": "Francisella tularensis",
        "total_reads": 100, "avg_identity": 98.5}))
    (batch / "barcode01_taxid263_3.blast.tsv").write_text(
        "".join(_blast_row(i) for i in range(40)))
    (batch / "barcode01_taxid263_3.blast_stats.json").write_text(json.dumps({
        "sample_id": "barcode01", "taxid": 263, "total_reads": 42, "avg_identity": 98.5}))
    from tests.validation_trees import _backdate
    _backdate(results)
    view = _view(results, view_mode="batch", batch="3")
    assert view.batch.batch == "3"
    [row] = _blast_rows(view)
    assert (row.species, row.validated_reads, row.total_reads, row.reads_text) == (
        "Francisella tularensis", 40, 42, "40 of 42")
    assert (row.status, row.badge) == ("confirmed", "Confirmed")
    assert row.percent_validated == pytest.approx(40 / 42 * 100)


def _status_rule_tree(results: Path) -> None:
    """One BLAST aggregate entry per rule, and three coverage results: one
    without a PAF (breadth not measured), one whose PAF covers 0.1% of the
    reference at depth 2, one whose PAF covers 1,500 bp at depth 50."""
    vdir = results / "validation"
    mm2 = vdir / "minimap2"
    mm2.mkdir(parents=True)

    def entry(total, hits, identity):
        return {"species": f"Organism {total}-{hits}-{identity}", "validation_method": "blast",
                "kraken_reads": total, "blast_hits": hits,
                "hit_rate": hits / total if total else 0.0, "avg_identity": identity}

    (vdir / "validation_results.json").write_text(json.dumps({
        "validation_method": "blast", "results": {"barcode01": {
            "101": entry(100, 90, 99.0),   # Confirmed
            "102": entry(9, 9, 99.0),      # every read, but fewer than 10: Partial
            "103": entry(100, 85, 89.0),   # 85% below 90% identity: Partial
            "104": entry(100, 60, 99.0),   # 60%: Partial
            "105": entry(100, 30, 99.0),   # 30%: Low Confidence
            "106": entry(120, 0, 0.0),     # examined, none validated: Low Confidence
            "107": entry(0, 0, 0.0),       # nothing examined: No Data
        }}}))
    from tests.validation.generate_synthetic_data import _minimap2_stats_dict
    for taxid in (201, 202, 203):
        (mm2 / f"barcode02_taxid{taxid}.minimap2_stats.json").write_text(json.dumps(
            _minimap2_stats_dict("barcode02", taxid, f"Organism {taxid}", 50, 50,
                                 99.0, 0.9, 60.0, ref_name="ref")))

    def paf(start, end, ref_len, depth):
        return "".join(
            f"r{i}\t1500\t0\t{end - start}\t+\tref\t{ref_len}\t{start}\t{end}\t"
            f"{end - start}\t{end - start}\t60\n" for i in range(depth))

    (mm2 / "barcode02_taxid202.paf").write_text(paf(500_000, 501_000, 1_000_000, 2))
    (mm2 / "barcode02_taxid203.paf").write_text(paf(943_350, 944_850, 1_870_206, 50))
    from tests.validation_trees import _backdate
    _backdate(results)


def test_the_view_states_the_parsers_status_rule(tmp_path):
    """VAL-27, VAL-28, VAL-29, VAL-31, VAL-32: each status is the parser's
    (``ValidationResult.determine_status``), carried by the view with its
    words. Confirmed needs a hit rate of 80%, a mean identity of 90% and 10
    validated reads, and a coverage result whose breadth was measured must
    cover 5% of the reference unless its coverage is focused; a coverage
    result whose breadth was not measured is not held to that rule; reads
    examined and none validated are Low Confidence; nothing examined is No
    Data, never Failed."""
    results = tmp_path / "results"
    _status_rule_tree(results)
    rows = {(r.taxid, r.method_class): r for r in _view(results).rows}
    statuses = {key[0]: (r.status, r.badge) for key, r in rows.items()}
    assert statuses == {
        101: ("confirmed", "Confirmed"),
        102: ("partial", "Partial"),
        103: ("partial", "Partial"),
        104: ("partial", "Partial"),
        105: ("low", "Low Confidence"),
        106: ("low", "Low Confidence"),
        107: ("no_data", "No Data"),
        201: ("confirmed", "Confirmed"),
        202: ("partial", "Partial"),
        203: ("confirmed", "Confirmed"),
    }
    assert rows[(201, "minimap2")].genome_breadth is None
    assert rows[(202, "minimap2")].genome_breadth == pytest.approx(0.001)
    assert rows[(202, "minimap2")].coverage_concentrated is False
    assert rows[(203, "minimap2")].coverage_concentrated is True
    assert rows[(106, "blast")].total_reads == 120
    assert not any(r.errors for r in rows.values())
