"""The Organisms view model (``nanometa_live/viewmodels/organisms.py``).

The view decides every state, count and word of the Organisms page once, so
the Dash tab and the HTTP API cannot state different things about one
sample. These tests hold it to what ``update_main_results``
(``app/tabs/main_tab.py``) decides today, with the corrections the plan
names (one rank wording, a badge count that equals the detected rows).
"""

import dataclasses
import itertools
import json
import pickle
import random
from pathlib import Path

import pandas as pd
import pytest

from nanometa_live.core.watchlist import watchlist_manager as wm_module
from nanometa_live.viewmodels import organisms as om
from tests.organism_trees import (
    WatchedTaxon,
    backdate,
    build_watchlist_manager,
    report_frame,
    report_rows,
    watchlist_entries,
    write_results_tree,
)

pytestmark = pytest.mark.unit

# What OrganismsView.watched_banner's footnote says, as the Dash banner does.
FOOTNOTE = ("Lists every watchlist hit at species rank. The Dashboard banner "
            "counts only pathogens above their alert threshold.")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """No loader cache, mapping collection or loaded watchlist leaks in or out."""
    from nanometa_live.core.utils import loader_utils
    loader_utils.clear_all_loader_caches()
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager([]))
    yield
    loader_utils.clear_all_loader_caches()


def _install(monkeypatch, watched):
    manager = build_watchlist_manager(watchlist_entries(watched))
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)
    return manager


def _frame(rows):
    """A hand-written report frame: (%, cumul, direct, rank, taxid, name)."""
    return pd.DataFrame(rows, columns=["%", "cumul_reads", "reads", "rank",
                                       "taxid", "name"])


def _view(frame, **kwargs):
    kwargs.setdefault("sample", "barcode01")
    kwargs.setdefault("config", {})
    kwargs.setdefault("watchlist", ())
    return om.build_organisms_view(frame, **kwargs)


# --------------------------------------------------------------------------- #
# The ranking: today's chain is the oracle
# --------------------------------------------------------------------------- #

def _todays_chain(kraken_df, tax_ranks, min_abundance, top_count,
                  kind="quicksort"):
    """``main_tab.py:425-436`` as of 74f8c9f, kept here as the reference.

    Only ``kind`` is added: the default is what the callback runs
    (``sort_values``' default, not stable); ``kind="stable"`` is the same
    chain with report order deciding ties, which is the view's rule.
    """
    filtered_df = kraken_df[kraken_df['rank'].isin(tax_ranks)]
    filtered_df = filtered_df[filtered_df['%'] >= min_abundance]
    filtered_df = filtered_df[filtered_df['taxid'] > 1]
    filtered_df = filtered_df.sort_values(
        'cumul_reads', ascending=False, kind=kind).head(top_count)
    return [int(t) for t in filtered_df['taxid']]


def _assert_equal_up_to_ties(today, mine, reads_of):
    """Equal lists, except the order of rows with equal reads.

    The callback's sort is not stable, so the order of tied rows, and which
    of the rows tied at the cut are shown, is not defined today. Every tie
    group but the last must hold the same taxa; the last only as many.
    """
    assert [reads_of[t] for t in today] == [reads_of[t] for t in mine]
    groups_today = itertools.groupby(today, key=reads_of.get)
    groups_mine = itertools.groupby(mine, key=reads_of.get)
    pairs = [(set(a), set(b)) for (_, a), (_, b)
             in zip(groups_today, groups_mine)]
    for a, b in pairs[:-1]:
        assert a == b


def _oracle_frames(tmp_path):
    from nanometa_live.core.testing.mock_data_generator import (
        MockDataScenario, generate_test_dataset,
    )
    from nanometa_live.core.utils.classification_loaders import load_kraken_data

    frames = []
    for n_s, n_g, n_f in ((50, 8, 4), (500, 80, 30), (3100, 400, 150)):
        results = write_results_tree(
            tmp_path / f"tree{n_s}", ["barcode01", "barcode02", "barcode03"],
            n_s, n_g, n_f, seed=n_s, subspecies=n_s // 10)
        frames.append((f"{n_s} barcode01",
                       load_kraken_data(str(results), "barcode01")))
        frames.append((f"{n_s} All Samples",
                       load_kraken_data(str(results), "All Samples")))
    state = random.getstate()
    random.seed(20261128)
    try:
        for scenario in (MockDataScenario.NORMAL_RUN,
                         MockDataScenario.HIGH_DIVERSITY):
            out = tmp_path / f"mock_{scenario}"
            generate_test_dataset(str(out), scenario=scenario, num_samples=3)
            backdate(out)
            frames.append((f"mock {scenario} All Samples",
                           load_kraken_data(str(out), "All Samples")))
    finally:
        random.setstate(state)
    return frames


def test_select_rows_equals_the_frame_chain(tmp_path):
    ranks_offered = om.ORGANISM_RANKS_OFFERED
    subsets = [list(c) for n in range(len(ranks_offered) + 1)
               for c in itertools.combinations(ranks_offered, n)]
    checked = 0
    for label, frame in _oracle_frames(tmp_path):
        assert not frame.empty, label
        rows = _view(frame, sample="All Samples").rows
        reads_of = dict(zip(frame['taxid'].astype(int),
                            frame['cumul_reads'].astype(int)))
        for ranks, min_ab, top in itertools.product(
                subsets, (0, 0.01, 0.1, 1, 5), (5, 10, 100)):
            mine = [r.taxid for r in
                    om.select_organism_rows(rows, ranks, min_ab, top)]
            case = (label, ranks, min_ab, top)
            assert mine == _todays_chain(frame, ranks, min_ab, top,
                                         kind="stable"), case
            _assert_equal_up_to_ties(
                _todays_chain(frame, ranks, min_ab, top), mine, reads_of)
            checked += 1
    assert checked == 8 * 16 * 5 * 3


def test_rows_are_capped_per_rank():
    frame = report_frame(report_rows(3100, 400, 150, seed=7))
    view = _view(frame)
    counts = pd.Series([r.rank for r in view.rows]).value_counts().to_dict()
    assert counts == {"S": 100, "G": 100, "F": 100}
    reads = [r.reads for r in view.rows]
    assert reads == sorted(reads, reverse=True)
    # Each rank's 100 are that rank's 100 with the most reads.
    species = frame[frame["rank"] == "S"]["cumul_reads"]
    assert min(r.reads for r in view.rows if r.rank == "S") == \
        species.sort_values(ascending=False).iloc[99]


def test_select_rows_breaks_ties_by_report_order():
    frame = _frame([
        (10.0, 100, 0, "U", 0, "unclassified"),
        (90.0, 900, 0, "R", 1, "root"),
        (5.0, 50, 50, "S", 30, "  third"),
        (5.0, 50, 50, "S", 10, "  first"),
        (5.0, 50, 50, "S", 20, "  second"),
        (8.0, 80, 80, "G", 40, " genus"),
    ])
    rows = _view(frame).rows
    assert [r.taxid for r in om.select_organism_rows(rows, ["S", "G"], 0, 3)] \
        == [40, 30, 10]
    assert [r.name for r in rows] == ["genus", "third", "first", "second"]


# --------------------------------------------------------------------------- #
# Counts
# --------------------------------------------------------------------------- #

def test_reads_are_cumulative_and_total_is_root_plus_unclassified():
    frame = _frame([
        (20.0, 25, 25, "U", 0, "unclassified"),
        (80.0, 100, 0, "R", 1, "root"),
        (80.0, 100, 0, "G", 263, "  Francisella"),
        (80.0, 100, 0, "S", 264, "    Francisella tularensis"),
        # The direct column does not add up: as in a report whose reads all
        # sit at one level, summing it is not the sequences analysed.
        (60.0, 75, 70, "S1", 119856, "      Francisella tularensis holarctica"),
        (20.0, 25, 20, "S1", 119857, "      Francisella tularensis tularensis"),
    ])
    view = _view(frame)
    by_taxid = {r.taxid: r for r in view.rows}
    assert by_taxid[264].reads == 100           # cumul_reads; direct is 0
    assert by_taxid[264].name == "Francisella tularensis"
    assert by_taxid[264].abundance == 80.0
    assert by_taxid[264].abundance_text == "80.0%"
    assert by_taxid[264].read_support == "high"
    assert view.total_reads == 125              # root + unclassified
    assert frame["reads"].sum() != view.total_reads
    assert view.classification_rate == pytest.approx(80.0)
    assert view.classification_rate_text == "80.0%"
    for row in view.rows:
        assert type(row.reads) is int and type(row.taxid) is int
        assert type(row.abundance) is float


def test_aggregate_total_comes_from_the_caller():
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 500, 500, "R", 1, "root")])
    assert _view(frame, sample="All Samples",
                 aggregate_total_reads=640).total_reads == 640
    assert _view(frame, sample="All Samples").total_reads == 500
    # A named sample keeps its own figure.
    assert _view(frame, sample="barcode01",
                 aggregate_total_reads=640).total_reads == 500


def test_organisms_found_uses_the_one_rule():
    from nanometa_live.core.taxonomy.ranks import count_organisms_found

    frame = report_frame(report_rows(500, 80, 30, seed=3))
    assert _view(frame).organisms_found == count_organisms_found(frame)
    # A genus with a species under it is one organism; a genus without one
    # is an identification at genus.
    hand = _frame([
        (0.0, 0, 0, "U", 0, "unclassified"),
        (100.0, 30, 0, "R", 1, "root"),
        (60.0, 20, 2, "G", 10, "  Genus a"),
        (55.0, 18, 18, "S", 11, "    Genus a species"),
        (40.0, 10, 10, "G", 20, "  Genus b"),
    ]).assign(parent_taxid=[0, 0, 1, 10, 1])
    assert _view(hand).organisms_found == 2


# --------------------------------------------------------------------------- #
# States
# --------------------------------------------------------------------------- #

WATCHED_ABSENT = (
    WatchedTaxon(1392, "Bacillus anthracis", 0, threat_level="critical"),
    WatchedTaxon(263, "Francisella tularensis", 0, threat_level="critical"),
    WatchedTaxon(632, "Yersinia pestis", 0, threat_level="critical"),
)


def test_unmeasured_sample_is_a_state_not_an_empty_result(monkeypatch, tmp_path):
    _install(monkeypatch, WATCHED_ABSENT)

    view = _view(pd.DataFrame(), has_output=True)
    assert view.state == "not_measured"
    assert view.title == "No Organism Data"
    assert view.message == "No report could be read for this sample yet."
    assert view.rows == () and view.watched == ()
    assert view.watched_total == 3 and view.watched_detected == 0
    assert view.total_reads is None and view.not_detected_caveat is None

    view = _view(pd.DataFrame(), has_output=False)
    assert (view.state, view.message) == (
        "no_output", "This sample has produced no output.")
    assert view.watched_total == 3

    missing = {"main_dir": str(tmp_path / "missing")}
    for config in (missing, {}, None):
        view = om.gather_organisms(config=config, sample="barcode01")
        assert view.state == "no_results"
        assert view.title == "No Organism Data"
        assert view.message == ("Select a sample or start an analysis to "
                                "view organism results")
        assert view.watched_total == 3

    results = write_results_tree(tmp_path, ["barcode01"], 20, 4, 2)

    def boom(main_dir, sample):
        raise RuntimeError("the report folder went away")
    monkeypatch.setattr(om, "load_kraken_data", boom)
    view = om.gather_organisms(config={"main_dir": str(results)},
                               sample="barcode01")
    assert view.state == "error"
    assert view.title == "Organism data could not be read"
    assert view.message == "the report folder went away"
    assert view.rows == () and view.watched == ()
    assert view.watched_total == 3


def test_gather_reads_the_sample_and_the_aggregate(tmp_path):
    results = write_results_tree(tmp_path, ["barcode01", "barcode02"], 40, 6, 3)
    config = {"main_dir": str(results)}
    one = om.gather_organisms(config=config, sample="barcode01")
    agg = om.gather_organisms(config=config, sample=None)
    assert (one.state, one.sample) == ("ok", "barcode01")
    assert (agg.state, agg.sample) == ("ok", "All Samples")
    assert agg.total_reads > one.total_reads > 0
    assert om.gather_organisms(config=config, sample="All Samples") == agg


def test_caveat_below_the_floor(monkeypatch):
    _install(monkeypatch, WATCHED_ABSENT)
    config = {"min_reads_for_validation": 10}

    def shallow(total):
        return _frame([(0.0, 1, 1, "U", 0, "unclassified"),
                       (100.0, total - 1, total - 1, "R", 1, "root")])

    view = _view(shallow(6), config=config)
    assert view.not_detected_caveat == (
        "Only 6 reads analysed - too few to rule these organisms out. "
        "Screening is inconclusive at this depth, not negative.")
    assert _view(shallow(10), config=config).not_detected_caveat is None
    # Unknown depth is not zero depth.
    assert _view(pd.DataFrame(), config=config).not_detected_caveat is None
    # The aggregate takes its depth from the caller (the Dashboard's figure).
    assert _view(shallow(1000), config=config, sample="All Samples",
                 aggregate_total_reads=6).not_detected_caveat is not None
    # The floor is the configured one, with the verdict's default.
    assert _view(shallow(12), config={"min_reads_for_validation": 50}) \
        .not_detected_caveat is not None
    assert _view(shallow(9), config={}).not_detected_caveat is not None


# --------------------------------------------------------------------------- #
# Watched organisms
# --------------------------------------------------------------------------- #

def _watched_tree_frame(watched):
    return report_frame(report_rows(40, 6, 3, seed=11, watched=watched))


def test_watched_rows_one_per_entry_detected_first(monkeypatch):
    variants = (
        WatchedTaxon(4000549, "Escherichia coli", 22, ncbi_taxid=562),
        WatchedTaxon(4000558, "Escherichia coli_E", 0, ncbi_taxid=562),
        WatchedTaxon(4000553, "Escherichia coli_F", 11, ncbi_taxid=562),
        WatchedTaxon(1392, "Bacillus anthracis", 0, threat_level="critical"),
    )
    _install(monkeypatch, variants)
    view = _view(_watched_tree_frame(variants))
    assert [(w.name, w.detected, w.reads) for w in view.watched] == [
        ("Escherichia coli", True, 22),
        ("Escherichia coli_F", True, 11),
        ("Bacillus anthracis", False, 0),
        ("Escherichia coli_E", False, 0),
    ]
    first, _, anthracis, _ = view.watched
    assert (first.taxid, first.ncbi_taxid) == (4000549, 562)
    assert first.status_label == "DETECTED"
    assert anthracis.status_label == "NOT DETECTED"
    assert first.read_support == "moderate" and anthracis.read_support == "none"
    assert first.rank_label == "Species"
    assert anthracis.threat_level == "critical"
    assert anthracis.threat_label == "Critical"
    assert anthracis.threat_meaning.startswith("Highest-risk organisms")
    assert first.abundance_text == f"{first.abundance:.1f}%"
    assert view.watched_total == 4
    # A watched taxon is marked on its organism row.
    marked = {r.taxid for r in view.rows if r.watched}
    assert {4000549, 4000553} <= marked


def test_badge_count_equals_detected_rows(monkeypatch):
    watched = (
        WatchedTaxon(4000549, "Escherichia coli", 30, ncbi_taxid=562),
        WatchedTaxon(1392, "Bacillus anthracis", 0),
    )
    _install(monkeypatch, watched)
    frame = _watched_tree_frame(watched)
    # A watched genus with reads: a row of the cards, not of the species-rank
    # banner.
    genus = frame[frame["rank"] == "G"].iloc[0]
    manager = wm_module._watchlist_manager
    manager.add_custom_entry({"taxid": int(genus["taxid"]),
                              "name": genus["name"].strip(),
                              "threat_level": "low", "enabled": True})
    view = _view(frame)
    assert view.watched_detected == sum(w.detected for w in view.watched) == 2
    assert view.watched_total == len(view.watched) == 3
    assert view.watched_banner.headline == "1 watched species with reads: "


def _banner_texts(component):
    """(headline, body, footnote) as create_species_alert_banner renders them."""
    children = component.children
    return children[1].children, children[2], children[4].children


@pytest.mark.parametrize("n", [1, 5, 7])
def test_watched_banner_wording(monkeypatch, n):
    from nanometa_live.app.tabs.main_tab_helpers import (
        create_species_alert_banner, filter_detected_species,
    )
    watched = tuple(WatchedTaxon(4100000 + i, f"Watched species {i}", 50 + i)
                    for i in range(n))
    _install(monkeypatch, watched)
    frame = _watched_tree_frame(watched)
    banner = _view(frame).watched_banner
    head = "1 watched species with reads" if n == 1 else \
        f"{n} watched species with reads"
    assert banner.headline == f"{head}: "
    assert len(banner.names) == min(n, 5)
    assert banner.more == ("(+2 more)" if n == 7 else None)
    assert banner.footnote == FOOTNOTE

    dash_head, dash_body, dash_foot = _banner_texts(
        create_species_alert_banner(filter_detected_species(frame, [])))
    assert banner.headline == dash_head
    # Dash joins the report's indented names; the page shows them with the
    # whitespace collapsed, which is what the view sends.
    body = ", ".join(banner.names) + (f" {banner.more}" if banner.more else "")
    assert body == " ".join(dash_body.split())
    assert all(name == name.strip() for name in banner.names)
    assert banner.footnote == dash_foot


def test_no_banner_without_a_detection(monkeypatch):
    _install(monkeypatch, WATCHED_ABSENT)
    assert _view(_watched_tree_frame(())).watched_banner is None


def _blast_tree(tmp_path, n_validated=90):
    kraken = tmp_path / "results" / "kraken2"
    kraken.mkdir(parents=True)
    (kraken / "barcode01.kraken2.report.txt").write_text(
        "  0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t100\t0\tR\t1\troot\n"
        "100.00\t100\t100\tS\t4005020\t  Bacillus_A anthracis\n")
    blast = tmp_path / "results" / "validation" / "blast"
    blast.mkdir(parents=True)
    (blast / "barcode01_taxid4005020.blast.tsv").write_text(
        "".join(f"read{i}\tref\t98.0\n" for i in range(n_validated)))
    backdate(tmp_path / "results")
    return tmp_path / "results"


ANTHRACIS_GRAFTED = (WatchedTaxon(4005020, "Bacillus anthracis", 0,
                                  ncbi_taxid=1392, threat_level="critical"),)


def test_watched_row_and_badge_resolve_by_db_taxid(monkeypatch, tmp_path):
    _install(monkeypatch, ANTHRACIS_GRAFTED)
    results = _blast_tree(tmp_path)
    config = {"main_dir": str(results), "blast_validation": True}
    view = om.gather_organisms(config=config, sample="barcode01")
    assert view.validation_enabled
    (row,) = view.watched
    assert row.detected and (row.taxid, row.ncbi_taxid) == (4005020, 1392)
    assert row.reads == 100
    assert row.validation == (om.ValidationBadge(
        method="BLAST", level="validated", label="BLAST Verified",
        detail="90% verified (90 of 100 reads)"),)
    # Validation off: no badge, not a "Not Verified" one.
    view = om.gather_organisms(config={**config, "blast_validation": False},
                               sample="barcode01")
    assert not view.validation_enabled and view.watched[0].validation == ()


def test_snapshot_and_singleton_give_the_same_view(monkeypatch, tmp_path):
    from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot

    watched = ANTHRACIS_GRAFTED + (
        WatchedTaxon(263, "Francisella tularensis", 0),
        WatchedTaxon(632, "Yersinia pestis", 0, threat_level="moderate"),
    )
    _install(monkeypatch, watched)
    results = _blast_tree(tmp_path)
    config = {"main_dir": str(results), "blast_validation": True,
              "min_reads_for_validation": 500}
    from_singleton = om.gather_organisms(config=config, sample="barcode01")
    snapshot = watchlist_entries_snapshot(config)

    # A background worker: the singleton is empty, the snapshot is not.
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager([]))
    from nanometa_live.core.utils import loader_utils
    loader_utils.clear_all_loader_caches()
    from_snapshot = om.gather_organisms(config=config, sample="barcode01",
                                        entries_snapshot=snapshot)
    assert from_snapshot == from_singleton
    assert from_snapshot.watched[0].validation[0].level == "validated"
    assert from_snapshot.not_detected_caveat is not None
    assert from_snapshot.watched_total == 3


def _validation_badges(data, monkeypatch):
    _install(monkeypatch, ANTHRACIS_GRAFTED)
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 100, 0, "R", 1, "root"),
                    (100.0, 100, 100, "S", 4005020, "  Bacillus_A anthracis")])
    view = _view(frame, config={"blast_validation": True},
                 validation={4005020: data})
    return view.watched[0].validation


def _component_texts(component):
    """Every string inside a Dash component, depth first."""
    out = []

    def walk(node):
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
        elif node is not None and hasattr(node, "children"):
            walk(node.children)
    walk(component)
    return out


@pytest.mark.parametrize("status,rate", [
    ("validated", 92.4), ("partial", 61.0), ("failed", 12.0), ("no_data", 0)])
def test_blast_badge_texts_are_todays(monkeypatch, status, rate):
    from nanometa_live.app.components.organism_components import (
        BlastValidationBadge,
    )
    data = {"status": status, "validation_rate": rate,
            "validated_reads": 1234, "total_reads": 2000}
    (badge,) = _validation_badges(data, monkeypatch)
    assert (badge.method, badge.level) == ("BLAST", status)
    assert [badge.label, badge.detail] == _component_texts(
        BlastValidationBadge(data))


@pytest.mark.parametrize("mm2_status,level", [
    ("confirmed", "validated"), ("uncertain", "partial"),
    ("rejected", "failed"), ("no_data", "no_data")])
def test_dual_badge_texts_are_todays(monkeypatch, mm2_status, level):
    from nanometa_live.app.components.organism_components import (
        _render_validation_badges,
    )
    data = {"status": "partial", "validation_rate": 64.0,
            "validated_reads": 64, "total_reads": 100,
            "minimap2_validated_reads": 88, "minimap2_validation_rate": 88.0,
            "minimap2_avg_mapq": 42.4, "minimap2_status": mm2_status}
    blast, mm2 = _validation_badges(data, monkeypatch)
    assert (blast.method, blast.level, mm2.method, mm2.level) == (
        "BLAST", "partial", "minimap2", level)
    texts = _component_texts(_render_validation_badges(data))
    assert texts == ["BLAST", blast.label, blast.detail,
                     "minimap2", mm2.label, mm2.detail]


def test_no_badge_without_validation_data(monkeypatch):
    assert _validation_badges(None, monkeypatch) == ()


# --------------------------------------------------------------------------- #
# Notes, words, serialisation
# --------------------------------------------------------------------------- #

def test_notes_carry_unreadable_reports_and_negative_control(tmp_path):
    from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause

    results = write_results_tree(tmp_path, ["barcode01", "barcode02"], 30, 5, 2)
    broken = results / "kraken2" / "barcode03.kraken2.report.txt"
    broken.write_text("this is not a kraken report\n" * 3)
    backdate(results)
    config = {"main_dir": str(results),
              "negative_control_samples": ["barcode02"]}

    agg = om.gather_organisms(config=config, sample=None)
    assert agg.state == "ok"
    assert agg.notes == (unreadable_reports_clause(1),)

    control = om.gather_organisms(config=config, sample="barcode02")
    assert control.notes == ("This sample is declared a negative control.",)

    unread = om.gather_organisms(config=config, sample="barcode03")
    assert unread.state == "not_measured"
    assert unread.notes == (unreadable_reports_clause(1),)

    assert om.gather_organisms(config=config, sample="barcode01").notes == ()


def test_words_are_decided_here():
    view = _view(_frame([(0.0, 0, 0, "U", 0, "unclassified"),
                         (100.0, 5, 5, "R", 1, "root")]))
    assert view.rank_labels == {"S": "Species", "S1": "Subspecies",
                                "G": "Genus", "F": "Family",
                                "S2": "Subspecies", "S3": "Subspecies"}
    assert view.read_support_labels == {
        "high": "High read support", "moderate": "Moderate read support",
        "low": "Low read support", "none": "Not Detected"}
    from nanometa_live.core.utils.read_support import READ_SUPPORT_TOOLTIP
    assert view.read_support_tooltip == READ_SUPPORT_TOOLTIP


def test_view_is_json_safe_and_picklable(monkeypatch, tmp_path):
    watched = (WatchedTaxon(4005020, "Bacillus anthracis", 0, ncbi_taxid=1392),
               WatchedTaxon(263, "Francisella tularensis", 0))
    _install(monkeypatch, watched)
    results = _blast_tree(tmp_path)
    config = {"main_dir": str(results), "blast_validation": True}
    for sample in ("barcode01", None):
        view = om.gather_organisms(config=config, sample=sample)
        assert view.state == "ok"
        data = dataclasses.asdict(view)
        assert json.loads(json.dumps(data, allow_nan=False)) == \
            json.loads(json.dumps(data))
        assert pickle.loads(pickle.dumps(view)) == view
    empty = _view(pd.DataFrame())
    json.dumps(dataclasses.asdict(empty), allow_nan=False)


def test_card_cap_has_one_definition():
    from nanometa_live.app.tabs import main_tab
    assert om.MAX_VISIBLE_CARDS == 20
    assert main_tab.MAX_VISIBLE_CARDS is om.MAX_VISIBLE_CARDS
    source = Path(main_tab.__file__).read_text()
    assert "MAX_VISIBLE_CARDS = " not in source


def test_view_model_imports_no_server_or_layout_module():
    source = Path(om.__file__).read_text()
    for name in ("pydantic", "fastapi", "app.tabs.main_tab import",
                 "app.layouts", "from dash", "import dash"):
        assert name not in source, name


def test_species_hits_find_a_grafted_entry_through_the_snapshot():
    """``filter_detected_species`` in a background worker (empty singleton,
    snapshot keyed by (taxid, db_taxid)) finds a grafted entry by its
    database node, as it does with the loaded manager. It compared the
    snapshot key with NCBI taxids, so the banner over the watched cards
    missed B. anthracis at db 4005020 in the worker."""
    from nanometa_live.app.tabs.main_tab_helpers import filter_detected_species

    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 100, 0, "R", 1, "root"),
                    (100.0, 100, 100, "S", 4005020, "  Bacillus_A anthracis")])
    snapshot = [{"name": "Bacillus anthracis", "taxid": 1392,
                 "db_taxid": 4005020, "enabled": True,
                 "threat_level": "critical"}]
    (hit,) = filter_detected_species(frame, [], entries_snapshot=snapshot)
    assert (hit["taxid"], hit["ncbi_taxid"], hit["reads"]) == (4005020, 1392, 100)


def test_a_forked_entry_under_another_report_name_reaches_the_banner(
        monkeypatch):
    """A correction (Task 3): with the loaded manager, a forked entry (one of
    several sharing NCBI taxid 562, keyed by its database node) whose report
    row carries a different name was absent from the banner, because the
    node was mapped to the identity key 4000558 and compared with NCBI
    taxids. It is now mapped to the entry's taxid 562."""
    _install(monkeypatch, (
        WatchedTaxon(4000549, "Escherichia coli", 0, ncbi_taxid=562),
        WatchedTaxon(4000558, "Escherichia coli_E", 0, ncbi_taxid=562),
    ))
    assert 4000558 in wm_module._watchlist_manager.get_active_entries()
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 40, 0, "R", 1, "root"),
                    (100.0, 40, 40, "S", 4000558, "  Escherichia coli_E sp1")])
    view = _view(frame)
    assert view.watched_banner.names == ("Escherichia coli_E sp1",)
    from nanometa_live.app.tabs.main_tab_helpers import filter_detected_species
    (hit,) = filter_detected_species(frame, [])
    assert (hit["taxid"], hit["ncbi_taxid"]) == (4000558, 562)
