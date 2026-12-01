"""The Genome Coverage section of the Validation page (plan 3f Task 2).

``gather_coverage_section`` states what Dash's Genome Coverage sub-tab shows
(the summary, the empty state, the cards and the selector), built over the
Validation view of plan 3e, with the corrections V13 (a "both" check counted
once), V14 (coverage metrics on a coverage card), V15 (cards ordered by the
measured genome breadth) and V18 (the CSV from the rows). The oracle is what
Dash showed before the section existed
(``tests/fixtures/validation_coverage_oracle``, recorded by its
``record_oracle.py`` over ``tests/validation_trees.COVERAGE_TREES``).
"""
import csv
import io
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import pytest

from nanometa_live.core.parsers.blast_validation_parser import ValidationParser
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import validation as vv
from nanometa_live.viewmodels import validation_coverage as vc
from nanometa_live.viewmodels.validation_texts import row_key_parts
from tests.organism_trees import build_watchlist_manager
from tests.validation_trees import (
    COVERAGE_TREES,
    GTDB_ANTHRACIS,
    GTDB_ENTRIES,
    NCBI_ANTHRACIS,
    config_for,
    write_gtdb_coverage,
)

pytestmark = pytest.mark.unit

ORACLE = json.loads((Path(__file__).parent / "fixtures" / "validation_coverage_oracle"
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
    for name, (writer, _samples, _method) in COVERAGE_TREES.items():
        results = tmp_path_factory.mktemp(f"cov_{name}") / "results"
        writer(results)
        built[name] = results
    return built


def _section(results, sample=ALL, *, config=None, method="both", view_mode="cumulative",
             batch=None, profile=None):
    return vc.gather_coverage_section(
        config=config if config is not None else config_for(results, method),
        backend_status={"running": False}, sample=sample, main_dir=str(results),
        view_mode=view_mode, batch=batch, profile=profile)


def _view(results, sample=ALL, *, config=None, method="both", profile=None):
    return vv.gather_validation(
        config=config if config is not None else config_for(results, method),
        backend_status={"running": False}, sample=sample, main_dir=str(results),
        profile=profile)


def _case_args(case, trees):
    """(results folder, sample, batch, config) of an oracle case."""
    from tests.fixtures.validation_coverage_oracle.record_oracle import cases
    for name, tree, sample, batch, overrides in cases():
        if name == case:
            results = trees[tree] if tree else MISSING
            return results, sample, batch, config_for(results, **overrides)
    raise KeyError(case)


def _restore(value, results):
    return json.loads(json.dumps(value).replace("<RESULTS>", str(results)))


def _csv(text):
    return list(csv.reader(io.StringIO(text)))


def _dash_pairs(results):
    """The coverage-class store rows Dash drew, as (sample, taxid) per row."""
    return [(r["sample_id"], r["taxid"]) for r in results or ()
            if r.get("validation_method") in ("minimap2", "both")]


# --------------------------------------------------------------------------- #
# The oracle: what Dash showed, recorded before any Dash helper changed
# --------------------------------------------------------------------------- #

def _check_summary(rec, section, duplicated):
    texts = rec["summary"]
    s = section.summary
    assert texts[0] == "Validation Summary"
    dash = {k: int(v) for k, v in zip(texts[2:9:2], texts[1:9:2])}
    ours = {"Confirmed": s.confirmed, "Partial": s.partial, "Low Confidence": s.low,
            "No Data": s.no_data}
    rest = texts[9:]
    if s.failed:
        assert rest.pop(0) == s.failed_text
    assert rest[0] == "Species checked: "
    if duplicated:
        # V13: Dash counted a "both" check as its own row and again as its
        # minimap2 record; its counts exceed its checks.
        assert sum(dash.values()) > s.checks == sum(ours.values()) + s.failed
        assert int(rest[1]) == len(_dash_pairs(rec["results"]))
        return
    assert ours == dash
    # V1 as in plan 3e: Dash's "Species checked" counted results, here one
    # per check; the section states checks and species.
    assert int(rest[1]) == s.checks
    assert s.checks_text == f"Checks: {s.checks} (sample and organism pairs); species: {s.species}"
    assert " ".join(rest[2:]) == s.reads_text


def _dash_card(card, dash_cards):
    """The texts Dash drew for ``card``'s (sample, species), the one with the
    same reads when Dash drew the pair twice (V13)."""
    mine = [d for d in dash_cards if d[0] == card.species and d[-2] == f"Sample: {card.sample_id}"]
    assert mine, (card.species, card.sample_id)
    return next((d for d in mine if d[4] == card.reads_text), mine[0])


def _same_or_not_measured(mine, dash):
    """Equal, or not measured ("--") where Dash showed a zero: the Numbers
    rule of plan 3e and V10 ("N of --" where Dash wrote "N of 0")."""
    return mine == dash or (mine.replace("--", "0.0%") == dash) or (
        mine.endswith(" of --") and dash == mine[:-2] + "0")


def _check_card(card, dash):
    assert dash[:4] == [card.species, card.badge, card.explanation, "Reads validated"]
    assert _same_or_not_measured(card.reads_text, dash[4])
    assert _same_or_not_measured(f"({card.percent_validated_text})", dash[5])
    assert dash[6] == "Mean identity" and dash[8] == "95%+ is a strong match"
    assert _same_or_not_measured(card.identity_text, dash[7])
    if dash[9] == "Read Alignment %":
        # V14: Dash drew BLAST's metric on a "both" result in the coverage tab.
        assert card.method == "both"
    else:
        assert dash[9:12] == [card.metric_label, card.metric_text, card.metric_hint]
    assert (card.metric_label, card.metric_hint) == ("Mapping Confidence", "30+ reliable")
    tail = dash[12:]
    assert tail[-2:] == [f"Sample: {card.sample_id}", "View Coverage"]
    assert tail[:-2] == ([card.detail_text] if card.detail_text else [])


def _check_selector(rec, section, duplicated):
    options = rec["selector"]["options"]
    headers = [o["label"] for o in options if o.get("disabled")]
    assert headers == [g.header for g in section.selector]
    dash_entries = [(o["value"], o["label"]) for o in options if not o.get("disabled")]
    ours = [(f"{s}_{row_key_parts(k)[1]}", label) for k, s, label in section.entries]
    if duplicated:
        # V13: the pair's status is its coverage record's, which can move it
        # within its sample's section.
        assert sorted(ours) == sorted(dash_entries)
    else:
        assert ours == dash_entries
    value = rec["selector"]["value"]
    first = section.entries[0] if section.entries else None
    if not duplicated:
        assert value == (None if first is None
                         else f"{first[1]}_{row_key_parts(first[0])[1]}")


@pytest.mark.parametrize("case", sorted(ORACLE))
def test_the_section_states_what_dash_shows(trees, case):
    """Against the oracle, except the corrections: V1 (checks and species, as
    plan 3e), V13 (a "both" check counted once), V14 (Mapping Confidence on a
    "both" card) and V15 (card order, checked as a set here)."""
    results, sample, batch, config = _case_args(case, trees)
    rec = _restore(ORACLE[case], results)
    section = vc.gather_coverage_section(
        config=config, backend_status={"running": False}, sample=sample,
        main_dir=str(results), view_mode="batch" if batch else "cumulative", batch=batch)
    assert section.state in ("ok", "diagnostic"), section.message
    pairs = _dash_pairs(rec["results"])
    duplicated = len(pairs) != len(set(pairs))
    empty = rec["empty"]
    if section.coverage_state != "results":
        assert empty["visible"] and not empty["controls_visible"]
        assert empty["texts"] == [section.coverage_title, section.coverage_message]
        assert section.cards == () and section.entries == () and section.selector == ()
        # Dash's summary states the sentence of a selection without any
        # result (the diagnosis, the error, V5) and nothing otherwise.
        assert rec["summary"] == ([section.message] if section.message else [])
        return
    assert not empty["visible"] and empty["controls_visible"]
    assert section.coverage_title is None and section.coverage_message is None
    _check_summary(rec, section, duplicated)
    assert len(section.cards) == len(set(pairs))
    for card in section.cards:
        _check_card(card, _dash_card(card, rec["cards"]))
    _check_selector(rec, section, duplicated)


# --------------------------------------------------------------------------- #
# The corrections
# --------------------------------------------------------------------------- #

def test_a_both_check_is_counted_once(trees):
    """V13: barcode01/1773 is one check, read by the parser as a "both"
    result (Confirmed) and its minimap2 record (Low Confidence); the section
    and the view's coverage summary count it once, by its coverage record."""
    results = trees["both_aggregate"]
    section = _section(results, "barcode01")
    s = section.summary
    assert (s.checks, s.species) == (2, 2)
    assert (s.confirmed, s.partial, s.low, s.no_data, s.failed) == (1, 0, 1, 0, 0)
    assert s.reads_text == "980 of 3,800 reads validated (25.8%)"
    [m_tb] = [c for c in section.cards if c.taxid == 1773]
    assert (m_tb.method, m_tb.status, m_tb.reads_text) == ("minimap2", "low", "700 of 3,500")
    assert vv.gather_validation(
        config=config_for(results), backend_status={}, sample="barcode01",
        main_dir=str(results)).minimap2 == s
    # Dash counted three results for the two checks.
    dash = ORACLE["both_aggregate|barcode01"]["summary"]
    assert dash[1:9:2] == ["2", "0", "1", "0"] and dash[10] == "3"


def test_a_coverage_card_shows_coverage_metrics(trees):
    """V14: a "both" result in the coverage tab shows Mapping Confidence and
    the measured genome breadth, not BLAST's Read Alignment %."""
    section = _section(trees["both_aggregate"])
    cards = {(c.sample_id, c.taxid): c for c in section.cards}
    both = cards[("barcode01", 1280)]
    assert both.method == "both"
    assert (both.metric_label, both.metric_text, both.metric_hint) == (
        "Mapping Confidence", "50 / 60", "30+ reliable")
    assert (both.genome_breadth, both.genome_breadth_text) == (None, "--")
    # A "both" entry that carried no MAPQ: its mapping quality was not
    # measured, never "0 / 60".
    unmeasured = cards[("barcode03", 1280)]
    assert unmeasured.method == "both"
    assert (unmeasured.metric_label, unmeasured.metric_text) == ("Mapping Confidence", "--")
    amplicon = cards[("barcode02", 263)]
    assert amplicon.genome_breadth is not None and 0 < amplicon.genome_breadth < 0.01
    assert amplicon.genome_breadth_text == f"{amplicon.genome_breadth * 100:.2f}%"
    dash = [c for c in ORACLE["both_aggregate|All Samples"]["cards"]
            if c[0] == "Staphylococcus aureus"]
    assert dash[0][9:12] == ["Read Alignment %", "70.0%", "Higher = stronger"]


def test_cards_sort_by_measured_genome_breadth(trees):
    """V15: status first, then the measured genome breadth (not measured
    last), then the per-read query coverage. Dash sorted by the query value
    alone, so barcode02/1639 (query 0.95, breadth not measured) came before
    barcode02/263 (query 0.5, breadth measured)."""
    section = _section(trees["both_aggregate"], "barcode02")
    assert [c.taxid for c in section.cards] == [263, 1639]
    dash = ORACLE["both_aggregate|barcode02"]["cards"]
    assert [c[0] for c in dash] == ["Listeria monocytogenes", "Francisella tularensis"]

    def row(taxid, status, breadth, query):
        d = {"sample_id": "s1", "taxid": taxid, "species": f"Org {taxid}",
             "validation_method": "minimap2", "status": status, "total_reads": 100,
             "validated_reads": 90, "coverage_breadth": query, "avg_mapq": 50.0}
        if breadth is not None:
            d["genome_breadth"] = breadth
        return d

    rows = vv.build_rows([
        row(1, "partial", 0.9, 0.9), row(2, "confirmed", None, 0.99),
        row(3, "confirmed", 0.2, 0.1), row(4, "confirmed", 0.6, 0.2),
        row(5, "confirmed", 0.6, 0.7), row(6, "confirmed", None, 0.5),
        row(7, "confirmed", 0.0, 0.8)], {})
    assert [c.taxid for c in vc.coverage_cards(rows)] == [5, 4, 3, 7, 2, 6, 1]


def test_coverage_not_run_and_none_confirmed_are_pythons(trees):
    """The method-specific sentences of the coverage sub-tab come from
    Python, in Dash's words: with the method blast "Coverage Not Run" (the
    short form beside other results, the long one without any), with the
    method minimap2 and only BLAST results "No Coverage Confirmed"."""
    gtdb = trees["gtdb"]
    section = _section(gtdb, method="blast")
    assert (section.state, section.coverage_state) == ("ok", "not_run")
    assert (section.coverage_title, section.coverage_message) == (
        vc.COVERAGE_NOT_RUN_TITLE, vc.COVERAGE_NOT_RUN_BESIDE_RESULTS)
    assert ORACLE["gtdb|blast"]["empty"]["texts"] == [
        "Coverage Not Run",
        "minimap2 coverage validation was not run — the validation method is set to "
        "'blast'. Set it to 'both' (or 'minimap2') to add genome coverage."]
    section = _section(gtdb, method="minimap2")
    assert (section.state, section.coverage_state) == ("ok", "none_confirmed")
    assert [section.coverage_title, section.coverage_message] == [
        "No Coverage Confirmed",
        "minimap2 ran but confirmed no coverage for the detected organisms. Other "
        "validation results are shown on the BLAST tab."]
    section = _section(MISSING, method="blast")
    assert (section.state, section.coverage_state) == ("diagnostic", "not_run")
    assert section.diagnosis is not None and section.diagnosis.code
    assert section.coverage_message == vc.COVERAGE_NOT_RUN_MESSAGE
    assert section.coverage_message.startswith(
        "minimap2 coverage validation was not run for this analysis")
    section = _section(MISSING, method="minimap2")
    assert (section.state, section.coverage_state) == ("diagnostic", "none")
    assert section.coverage_title == section.diagnosis.title == "Results Directory Missing"


def test_a_sample_without_results_is_stated_as_such(trees):
    """V5 carried to the coverage tab: a sample without any result is stated
    by name (not "No Coverage Confirmed"); a sample with BLAST results only
    is a coverage check that confirmed nothing."""
    section = _section(trees["synthetic"], "barcode99")
    assert (section.state, section.coverage_state) == ("ok", "sample_without_results")
    assert section.coverage_title == "No Coverage Data"
    assert section.coverage_message == (
        "No validation results for barcode99. 7 results exist for other samples.")
    section = _section(trees["synthetic"], "barcode03")
    assert section.coverage_state == "none_confirmed"


def test_the_selector_names_are_gated(tmp_path, monkeypatch):
    """V7 in the coverage selector: on a database whose taxids are not NCBI's,
    a nameless result at the database node 4005020 takes its entry's name,
    and one at 1392 (another organism's node there) is not given it."""
    results = tmp_path / "results"
    write_gtdb_coverage(results)
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    section = _section(results, profile=NOT_NCBI)
    labels = {row_key_parts(k)[1]: label for k, _s, label in section.entries}
    assert labels == {GTDB_ANTHRACIS: f"Bacillus anthracis (taxid {GTDB_ANTHRACIS})",
                      NCBI_ANTHRACIS: f"taxid {NCBI_ANTHRACIS}"}
    names = {c.taxid: c.species for c in section.cards}
    assert names == {GTDB_ANTHRACIS: "Bacillus anthracis",
                     NCBI_ANTHRACIS: f"taxid {NCBI_ANTHRACIS}"}
    assert [(g.header, g.label) for g in section.selector] == [
        ("-- barcode01 (2 species) --", "barcode01 (2 species)")]


def test_the_csv_keeps_dashs_column_order(trees):
    """C9: a column the rows' Store does not hold (a MAPQ no result carried)
    takes its place in Dash's order, after coverage_depth_mean, not the
    end."""
    results = trees["both_aggregate"]
    view = _view(results, "barcode03")
    header, _cells = _csv(vc.coverage_csv(vc.coverage_section(view, config_for(results)), view))
    dash_header, _dash = _csv(ORACLE["both_aggregate|barcode03"]["csv"])
    assert "avg_mapq" not in view.rows[0].store
    assert header == dash_header
    assert header.index("avg_mapq") == header.index("coverage_depth_mean") + 1


def test_a_coverage_card_names_its_genome_breadth(trees):
    """F-6 of the final review: the label of the measured genome breadth is
    sent with the card, as the metric's is, in the coverage statistics'
    words."""
    from nanometa_live.viewmodels.validation_coverage_statements import GENOME_COVERED
    results = trees["synthetic"]
    section = vc.coverage_section(_view(results), config_for(results))
    assert section.cards
    assert {c.genome_breadth_label for c in section.cards} == {GENOME_COVERED}


def test_no_column_of_the_coverage_csv_writes_a_value_not_measured(trees):
    """S-I1 of the final review: the depth, the alignment length and the
    reference length a result did not carry are empty cells (Dash wrote 0.0
    and 0), and "concentrated" is empty when the genome breadth it is
    judged from was not measured (Dash wrote False)."""
    for case, sample in (("minimap2_aggregate_beside_blast", ALL),
                         ("both_aggregate", "barcode03"), ("synthetic", "barcode02")):
        results = trees[case]
        view = _view(results, sample)
        header, *lines = _csv(vc.coverage_csv(vc.coverage_section(view, config_for(results)),
                                              view))
        dash_header, *dash_lines = _csv(ORACLE[f"{case}|{sample}"]["csv"])
        assert lines and len(lines) <= len(dash_lines)
        for cells in lines:
            got = dict(zip(header, cells))
            assert "genome_breadth" not in got
            for column in ("coverage_depth_mean", "alignment_length_mean",
                           "coverage_concentrated"):
                assert got[column] == "", (case, column)
            assert got["reference_length"] in ("", "2821361"), case
        for cells in dash_lines:
            dash = dict(zip(dash_header, cells))
            assert dash["coverage_depth_mean"] == dash["alignment_length_mean"] == "0.0"
            assert dash["coverage_concentrated"] == "False"
    view = _view(trees["both_aggregate"], "barcode03")
    header, cells = _csv(vc.coverage_csv(vc.coverage_section(
        view, config_for(trees["both_aggregate"])), view))
    assert dict(zip(header, cells))["reference_length"] == ""


def test_the_csv_writes_no_zero_for_a_value_not_measured(trees, tmp_path, monkeypatch):
    """V18: the coverage CSV is written from the rows shown as cards: a value
    not measured is an empty cell where Dash wrote 0.0, coverage_breadth is a
    percentage as in the BLAST CSV, the species is the screen's name, and
    every other column is Dash's."""
    results = trees["minimap2_aggregate_beside_blast"]
    view = _view(results)
    section = vc.coverage_section(view, config_for(results))
    header, cells = _csv(vc.coverage_csv(section, view))
    got = dict(zip(header, cells))
    dash_header, dash_cells = _csv(ORACLE["minimap2_aggregate_beside_blast|All Samples"]["csv"])
    dash = dict(zip(dash_header, dash_cells))
    unmeasured = ("percent_identity_mean", "percent_identity_min", "percent_identity_max",
                  "coverage_breadth", "coverage_depth_mean", "alignment_length_mean")
    assert [dash[c] for c in unmeasured] == ["0.0"] * 6
    assert [got[c] for c in unmeasured] == [""] * 6
    unmeasured += ("coverage_concentrated",)
    for column, value in dash.items():
        if column not in unmeasured:
            assert got[column] == value, column

    results = trees["synthetic"]
    view = _view(results, "barcode02")
    header, cells = _csv(vc.coverage_csv(vc.coverage_section(view, config_for(results)), view))
    assert dict(zip(header, cells))["coverage_breadth"] == "88.0"

    # V13 in the export: one line per check.
    results = trees["both_aggregate"]
    view = _view(results)
    section = vc.coverage_section(view, config_for(results))
    header, *lines = _csv(vc.coverage_csv(section, view))
    taxid = header.index("taxid")
    assert Counter((line[header.index("sample_id")], line[taxid]) for line in lines) == Counter(
        {(c.sample_id, str(c.taxid)): 1 for c in section.cards})
    assert len(_csv(ORACLE["both_aggregate|All Samples"]["csv"])) - 1 == len(lines) + 1

    # A MAPQ the result did not carry is an empty cell (Dash wrote 0.0).
    view = _view(results, "barcode03")
    header, cells = _csv(vc.coverage_csv(vc.coverage_section(view, config_for(results)), view))
    dash_header, dash_cells = _csv(ORACLE["both_aggregate|barcode03"]["csv"])
    assert dict(zip(dash_header, dash_cells))["avg_mapq"] == "0.0"
    assert dict(zip(header, cells))["avg_mapq"] == ""

    # The screen's name for a nameless result.
    gtdb = tmp_path / "results"
    write_gtdb_coverage(gtdb)
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(GTDB_ENTRIES))
    view = _view(gtdb, profile=NOT_NCBI)
    header, *lines = _csv(vc.coverage_csv(vc.coverage_section(view, config_for(gtdb)), view))
    names = {line[header.index("taxid")]: line[header.index("species")] for line in lines}
    assert names == {str(GTDB_ANTHRACIS): "Bacillus anthracis",
                     str(NCBI_ANTHRACIS): f"taxid {NCBI_ANTHRACIS}"}


def test_a_csv_of_a_section_without_cards_states_its_state(trees):
    view = _view(MISSING)
    text = vc.coverage_csv(vc.coverage_section(view, config_for(MISSING)), view)
    assert text.splitlines()[0] == "state,message"
    assert "diagnostic" in text and "Results directory not found." in text
    results = trees["gtdb"]
    view = _view(results)
    text = vc.coverage_csv(vc.coverage_section(view, config_for(results)), view)
    assert "none_confirmed,No Coverage Confirmed: minimap2 ran" in text


# --------------------------------------------------------------------------- #
# Where the section comes from
# --------------------------------------------------------------------------- #

def test_the_section_reads_through_the_validation_view(trees, monkeypatch):
    """No second parser read: one parse per section without the memo, and
    none for a second section of the same selection in one epoch."""
    calls = []
    original = ValidationParser.get_validation_results

    def counted(self, *args, **kwargs):
        calls.append(1)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(ValidationParser, "get_validation_results", counted)
    _section(trees["synthetic"])
    assert len(calls) == 1
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 7)
    _view(trees["synthetic"])
    calls.clear()
    _section(trees["synthetic"])
    assert calls == []


def test_a_failure_is_the_error_state(trees, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret text")

    monkeypatch.setattr(vc, "coverage_cards", boom)
    section = _section(trees["synthetic"])
    assert section.state == "error"
    assert section.message == vv.ERROR_PREFIX + "RuntimeError."
    assert "secret" not in section.message
    assert section.cards == () and section.coverage_state == "none"


def test_the_batch_view_is_applied(trees):
    section = _section(trees["synthetic"], view_mode="batch", batch="1")
    assert section.state == "ok"
    assert [(c.sample_id, c.taxid) for c in section.cards] == [("barcode01", 1773)]


def test_the_section_module_imports_no_web_framework():
    src = Path(vc.__file__).read_text()
    assert "pydantic" not in src and "fastapi" not in src


def test_a_section_is_plain_data(trees):
    json.dumps(asdict(_section(trees["both_aggregate"])), default=dict)


def test_a_coverage_result_added_with_an_older_mtime_is_shown(tmp_path, monkeypatch):
    """Task 9b: a minimap2 statistics file added with an mtime older than
    every file of the tree (a copy that keeps its mtime, or a task that
    finished out of order and was published by symlink) is a card on the
    next build. The shared parser's fingerprint was the newest mtime, which
    such a file does not move, so its cache kept the previous list."""
    import os
    import time
    from tests.validation_trees import _stats, write_minimap2_only
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    results = tmp_path / "results"
    write_minimap2_only(results)
    before = _section(results, method="minimap2")
    assert [(c.sample_id, c.taxid) for c in before.cards if c.sample_id == "barcode03"] == []
    added = results / "validation" / "minimap2" / "barcode03_taxid562.minimap2_stats.json"
    _stats(added, "barcode03", 562, "Escherichia coli", 900, 850, 97.0, 0.80, 50.0)
    then = time.time() - 600
    os.utime(added, (then, then))
    after = _section(results, method="minimap2")
    assert ("barcode03", 562) in [(c.sample_id, c.taxid) for c in after.cards]
    assert after.summary.checks == before.summary.checks + 1
