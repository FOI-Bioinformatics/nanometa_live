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
    report_text,
    watchlist_entries,
    write_blast_result,
    write_results_tree,
)

pytestmark = pytest.mark.unit

# What OrganismsView.watched_banner's footnote says, as the Dash banner does.
FOOTNOTE = ("Lists every watchlist hit: species rows, and the own row of a "
            "watched family or genus. The Dashboard banner counts only "
            "pathogens above their alert threshold.")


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


# The filter values today's controls can send: the rank checklist (any
# subset of its four codes, cleared included), the Show Top box (5 to 100;
# the browser sends None for an empty or refused value) and the Minimum
# Abundance box (0 to 100, step "any"; None when empty or refused).
RAW_TOPS = (None, "", 5, 10, 100)
RAW_MINS = (None, "", 0, 0.01, 0.1, 1, 5)


def _todays_inputs(tax_ranks, min_abundance, top_count):
    """``main_tab.py:368-370`` as of 74f8c9f: today's fallbacks."""
    from nanometa_live.app.tabs.main_tab_helpers import resolve_min_abundance
    top_count = top_count or 10
    min_abundance = resolve_min_abundance(min_abundance)
    tax_ranks = tax_ranks or ["S", "G"]
    return tax_ranks, min_abundance, top_count


def _check_oracle(frames):
    ranks_offered = om.ORGANISM_RANKS_OFFERED
    subsets = [list(c) for n in range(len(ranks_offered) + 1)
               for c in itertools.combinations(ranks_offered, n)]
    checked = 0
    for label, frame in frames:
        assert not frame.empty, label
        rows = _view(frame, sample="All Samples").rows
        reads_of = dict(zip(frame['taxid'].astype(int),
                            frame['cumul_reads'].astype(int)))
        for raw in itertools.product(subsets, RAW_MINS, RAW_TOPS):
            ranks, min_ab, top = om.normalise_organism_filters(*raw)
            mine = [r.taxid for r in
                    om.select_organism_rows(rows, ranks, min_ab, top)]
            today = _todays_inputs(*raw)
            case = (label, raw)
            assert mine == _todays_chain(frame, *today, kind="stable"), case
            _assert_equal_up_to_ties(_todays_chain(frame, *today), mine,
                                     reads_of)
            checked += 1
    return checked


def test_select_rows_equals_the_frame_chain(tmp_path):
    checked = _check_oracle(_oracle_frames(tmp_path))
    assert checked == 8 * 16 * len(RAW_MINS) * len(RAW_TOPS)


def test_select_rows_equals_the_chain_when_percent_is_not_monotone(tmp_path):
    """No loader path gives such a frame (Kraken2, the aggregate and the
    canonical JSON all derive ``%`` from the clade count), but the rows the
    view keeps must not depend on it: a row with few reads and a high ``%``
    can be the first row past a minimum abundance."""
    from tests.organism_trees import write_results_tree as tree
    from nanometa_live.core.utils.classification_loaders import load_kraken_data

    frames = []
    for noise, (n_s, n_g, n_f) in itertools.product(
            (0.3, 0.9), ((500, 80, 30), (3100, 400, 150))):
        results = tree(tmp_path / f"noisy{noise}_{n_s}", ["barcode01"],
                       n_s, n_g, n_f, seed=3, subspecies=n_s // 10,
                       percent_noise=noise)
        frame = load_kraken_data(str(results), "barcode01")
        pct = frame.sort_values("cumul_reads", kind="stable")["%"]
        assert not pct.is_monotonic_increasing    # the frame is as intended
        frames.append((f"noise {noise} {n_s}", frame))
    assert _check_oracle(frames) == 4 * 16 * len(RAW_MINS) * len(RAW_TOPS)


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
    # A watched genus with reads: a row of the cards and of the banner (its
    # own row, design of 2026-12-11).
    genus = frame[frame["rank"] == "G"].iloc[0]
    manager = wm_module._watchlist_manager
    manager.add_custom_entry({"taxid": int(genus["taxid"]),
                              "name": genus["name"].strip(),
                              "threat_level": "low", "enabled": True})
    view = _view(frame)
    assert view.watched_detected == sum(w.detected for w in view.watched) == 2
    assert view.watched_total == len(view.watched) == 3
    assert view.watched_banner.headline == "2 watched organisms with reads: "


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
    head = "1 watched organism with reads" if n == 1 else \
        f"{n} watched organisms with reads"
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
    write_blast_result(tmp_path / "results", "barcode01", 4005020, 100,
                       n_validated)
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


@pytest.mark.parametrize("status,rate,label,detail", [
    ("validated", 92.4, "BLAST Verified", "92% verified (1,234 of 2,000 reads)"),
    ("partial", 61.0, "Partial Match", "61% verified (1,234 of 2,000 reads)"),
    ("failed", 12.0, "Low Match", "12% verified (1,234 of 2,000 reads)"),
    ("no_data", 0, "Not Verified", "BLAST validation not available")])
def test_blast_badge_texts(monkeypatch, status, rate, label, detail):
    data = {"status": status, "validation_rate": rate,
            "validated_reads": 1234, "total_reads": 2000}
    assert _validation_badges(data, monkeypatch) == (
        om.ValidationBadge("BLAST", status, label, detail),)


@pytest.mark.parametrize("level,label,detail", [
    ("validated", "88%", "88% (88/90) MapQ:42"),
    ("partial", "88%", "88% (88/90) MapQ:42"),
    ("failed", "88%", "88% (88/90) MapQ:42"),
    ("no_data", "N/A", "minimap2 validation not available")])
def test_dual_badge_texts(monkeypatch, level, label, detail):
    data = {"status": "partial", "validation_rate": 64.0,
            "validated_reads": 64, "total_reads": 100,
            "minimap2_validated_reads": 88, "minimap2_validation_rate": 88.0,
            "minimap2_total_reads": 90, "minimap2_avg_mapq": 42.4,
            "minimap2_status": level}
    assert _validation_badges(data, monkeypatch) == (
        om.ValidationBadge("BLAST", "partial", "64%", "64% (64/100)"),
        om.ValidationBadge("minimap2", level, label, detail))


def test_a_total_that_was_not_recorded_is_not_zero(monkeypatch):
    """"0% verified (90 of 0 reads)"; the Validation page says "of --"."""
    (badge,) = _validation_badges(
        {"status": "failed", "validation_rate": 0.0, "validated_reads": 90,
         "total_reads": 0}, monkeypatch)
    assert badge.detail == "-- verified (90 of -- reads)"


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
    assert not hasattr(main_tab, "MAX_VISIBLE_CARDS")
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


def test_a_watched_card_carries_the_stable_id_of_its_entry(monkeypatch):
    """The id of plan 4d, the same from the manager and from the snapshot a
    Dash background worker reads; None for an entry the manager does not
    hold."""
    from nanometa_live.core.watchlist.snapshot import (
        watchlist_entries_snapshot)
    manager = _install(monkeypatch, (
        WatchedTaxon(4000549, "Escherichia coli", 0, ncbi_taxid=562,
                     use_db_taxid=True),
        WatchedTaxon(4000558, "Escherichia coli_E", 0, ncbi_taxid=562,
                     use_db_taxid=True),
        WatchedTaxon(263, "Francisella tularensis", 0)))
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 40, 0, "R", 1, "root"),
                    (100.0, 40, 40, "S", 4000558, "  Escherichia coli_E")])
    held = {key: entry_id for entry_id, key in manager.entry_ids().items()}
    cards = _view(frame).watched
    assert len(cards) == 3
    assert {c.entry_id for c in cards} == set(held.values())
    assert all(held[c.entry_key] == c.entry_id for c in cards)
    snapshot = watchlist_entries_snapshot({})
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager([]))
    in_worker = _view(frame, entries_snapshot=snapshot).watched
    assert {c.name: c.entry_id for c in in_worker} == {
        c.name: c.entry_id for c in cards}
    (legacy,) = _view(frame, watchlist=[
        {"name": "Yersinia pestis", "taxid": 632}]).watched
    assert legacy.entry_key is None and legacy.entry_id is None


# --------------------------------------------------------------------------- #
# One normalisation rule for the filter inputs
# --------------------------------------------------------------------------- #

NAN, INF = float("nan"), float("inf")
ALL_RANKS = ("S", "S1", "G", "F")

# (field, raw value, normalised value). A string is one code, never a list:
# "S,G" is not split. Codes are stripped and matched case-sensitively, as
# Kraken2 writes them, so " S1 " is S1 and "s1" is no code.
NORMALISATION_CASES = [
    ("ranks", None, ("S", "G")),
    ("ranks", [], ("S", "G")),
    ("ranks", (), ("S", "G")),
    ("ranks", "", ("S", "G")),
    ("ranks", "S", ("S",)),
    ("ranks", "S1", ("S1",)),
    ("ranks", "S,G", ("S", "G")),
    ("ranks", "S,F", ("S", "G")),
    ("ranks", ["G", "S"], ("S", "G")),
    ("ranks", ["S", "S", "G"], ("S", "G")),
    ("ranks", [" S1 ", "F"], ("S1", "F")),
    ("ranks", [" s1 "], ("S", "G")),
    ("ranks", ["s", "G"], ("G",)),
    ("ranks", ["X", "Q"], ("S", "G")),
    ("ranks", ["F", "X"], ("F",)),
    ("ranks", [None, 5, "G"], ("G",)),
    ("ranks", ("S2", "S3"), ("S", "G")),
    ("ranks", ["F", "G", "S1", "S"], ALL_RANKS),
    ("min", None, 0.1),
    ("min", "", 0.1),
    ("min", "  ", 0.1),
    ("min", 0, 0.0),
    ("min", "0", 0.0),
    ("min", 0.05, 0.05),
    ("min", "0.05", 0.05),
    ("min", " 2.5 ", 2.5),
    ("min", -1, 0.0),
    ("min", "-3", 0.0),
    ("min", "abc", 0.1),
    ("min", NAN, 0.1),
    ("min", "nan", 0.1),
    ("min", INF, 0.1),
    ("min", "-inf", 0.1),
    ("min", 100, 100.0),
    ("min", 150, 100.0),
    ("min", "1e3", 100.0),
    ("min", True, 0.1),
    ("top", None, 10),
    ("top", "", 10),
    ("top", 0, 10),
    ("top", "0", 10),
    ("top", 4, 5),
    ("top", 5, 5),
    ("top", "25", 25),
    ("top", " 25 ", 25),
    ("top", 100, 100),
    ("top", 100000, 100),
    ("top", -3, 5),
    ("top", 10.0, 10),
    ("top", "10.0", 10),
    ("top", "1e3", 100),
    ("top", 10.5, 10),
    ("top", "10.5", 10),
    ("top", True, 10),
    ("top", False, 10),
    ("top", "abc", 10),
    ("top", NAN, 10),
    ("top", INF, 10),
]


@pytest.mark.parametrize("field,raw,expected", NORMALISATION_CASES)
def test_filter_inputs_have_one_normalisation_rule(field, raw, expected):
    args = {"ranks": ["S"], "min": 1, "top": 20}
    args[field] = raw
    ranks, min_ab, top = om.normalise_organism_filters(
        args["ranks"], args["min"], args["top"])
    got = {"ranks": ranks, "min": min_ab, "top": top}[field]
    assert got == expected and type(got) is type(expected)
    assert isinstance(ranks, tuple) and type(min_ab) is float \
        and type(top) is int
    # Every normalised value is one the strict selection accepts.
    rows = _view(report_frame(report_rows(50, 8, 4))).rows
    om.select_organism_rows(rows, ranks, min_ab, top)


# The grammar's edge inputs (Task 7 review, I1): texts on which Python's
# float() and str.strip() read more than the stated grammar. (raw text,
# normalised min, normalised top). Written with escapes so the source shows
# each character.
GRAMMAR_NUMBER_CASES = [
    # Underscores between digits: float() reads them, the grammar does not.
    ("2_0", 0.1, 10), ("1_00", 0.1, 10), ("2_5", 0.1, 10),
    ("1_0", 0.1, 10), ("1_0.5", 0.1, 10), ("1e1_0", 0.1, 10),
    # Digits of other scripts.
    ("５", 0.1, 10), ("２０", 0.1, 10), ("９", 0.1, 10),
    ("١٠", 0.1, 10), ("٢٠", 0.1, 10),
    ("५", 0.1, 10), ("༠", 0.1, 10), ("\U0001d7d3", 0.1, 10),
    # Characters str.strip() removes and the six-character set does not.
    ("﻿10", 0.1, 10), ("10﻿", 0.1, 10), ("\x1c10", 0.1, 10),
    ("10\x1c", 0.1, 10), ("10\x1f", 0.1, 10), (" 10", 0.1, 10),
    ("\u008510", 0.1, 10), ("　10", 0.1, 10), ("​10", 0.1, 10),
    # The six stripped characters.
    ("  10\n", 10.0, 10), ("\t10\t", 10.0, 10), ("\v25\f", 25.0, 25),
    ("\r30\r", 30.0, 30), (" 20 ", 20.0, 20),
    # Overflow and underflow.
    ("1e400", 0.1, 10), ("-1e400", 0.1, 10), ("1e-400", 0.0, 10),
    # Other notations.
    ("0x10", 0.1, 10), ("0b11", 0.1, 10), ("1,5", 0.1, 10),
    ("10 0", 0.1, 10), ("Infinity", 0.1, 10), ("inf", 0.1, 10),
    ("nan", 0.1, 10), ("1e", 0.1, 10), ("e1", 0.1, 10), (".", 0.1, 10),
    ("+", 0.1, 10), ("--1", 0.1, 10), ("+-1", 0.1, 10), ("1d", 0.1, 10),
    # Forms the grammar reads.
    ("1.", 1.0, 5), (".5", 0.5, 10), ("+.5", 0.5, 10), ("-.5", 0.0, 10),
    ("5.", 5.0, 5), ("+7", 7.0, 7), ("-0", 0.0, 10), ("1E1", 10.0, 10),
    ("1e2", 100.0, 100), ("1e+1", 10.0, 10), ("2.5e1", 25.0, 25),
    ("00020", 20.0, 20), ("20", 20.0, 20),
]


@pytest.mark.parametrize("raw,minimum,top", GRAMMAR_NUMBER_CASES)
def test_numbers_are_read_by_the_stated_grammar(raw, minimum, top):
    _, got_min, _ = om.normalise_organism_filters(["S"], raw, 20)
    _, _, got_top = om.normalise_organism_filters(["S"], 1, raw)
    assert (got_min, got_top) == (minimum, top)
    assert type(got_min) is float and type(got_top) is int
    # "-0" and "-.5" give 0, not -0.0: the case file tells them apart.
    assert str(got_min) != "-0.0"


def test_numbers_that_are_already_numbers():
    import numpy as np
    cases = [(np.int64(20), 20.0, 20), (np.float64(2.5), 2.5, 10),
             (np.float64(30.0), 30.0, 30), (np.bool_(True), 0.1, 10),
             (-0.0, 0.0, 10), ([], 0.1, 10), (["10"], 0.1, 10),
             ({}, 0.1, 10), (10 ** 30, 100.0, 100)]
    for raw, minimum, top in cases:
        _, got_min, _ = om.normalise_organism_filters(["S"], raw, 20)
        _, _, got_top = om.normalise_organism_filters(["S"], 1, raw)
        assert (got_min, got_top) == (minimum, top), raw
        assert type(got_min) is float and type(got_top) is int
        assert str(got_min) != "-0.0"


@pytest.mark.parametrize("raw,expected", [
    ("S﻿", ("S", "G")), ("﻿S", ("S", "G")),
    ("\x1cS", ("S", "G")), ("S\x1f", ("S", "G")),
    (" S", ("S", "G")), ("S\x85", ("S", "G")),
    (" G", ("G",)), (" S1 ", ("S1",)), ("\tF\n", ("F",)),
    ("\vS1\f", ("S1",)), (["S", 1, None, "G"], ("S", "G")),
])
def test_rank_codes_are_stripped_of_the_six_characters_only(raw, expected):
    ranks, _, _ = om.normalise_organism_filters(raw, 1, 20)
    assert ranks == expected


def test_inputs_today_never_sent_follow_the_new_rule():
    """Where the rule and today's chain differ on purpose. Today's controls
    cannot send these values: Show Top has min=5 and max=100 and Minimum
    Abundance max=100, and the browser sends None for a value outside them
    (then 10 and 0.1); the API takes them from a URL."""
    frame = _frame([
        (0.0, 0, 0, "U", 0, "unclassified"),
        (100.0, 300, 0, "R", 1, "root"),
        (100.0, 300, 0, "F", 10, "  Family"),
        (100.0, 300, 0, "G", 11, "    Genus"),
        (100.0, 300, 300, "S", 12, "      Genus species"),
    ])
    big = report_frame(report_rows(3100, 400, 150, seed=2))
    rows, big_rows = _view(frame).rows, _view(big).rows

    def mine(rows, *raw):
        return om.select_organism_rows(rows, *om.normalise_organism_filters(*raw))

    # top 4: five rows, where today's chain would give four.
    assert len(mine(big_rows, ["S"], 0, 4)) == 5
    assert len(_todays_chain(big, ["S"], 0, 4)) == 4
    # top 1000: the 100 kept per rank, where the chain would give 1000.
    assert len(mine(big_rows, ["S"], 0, 1000)) == 100
    assert len(_todays_chain(big, ["S"], 0, 1000)) == 1000
    # A minimum above 100 reads as 100: rows at 100% are shown, none today.
    assert [r.taxid for r in mine(rows, ["S", "G"], 150, 10)] == [11, 12]
    assert _todays_chain(frame, ["S", "G"], 150, 10) == []


def test_a_worker_without_a_snapshot_does_not_load_the_watchlist(
        monkeypatch, tmp_path):
    """In a background worker the snapshot Store can still be None (it is
    None until the app process hydrates it); today's callback then used
    Dash's legacy list and never loaded the manager there. In the app
    process the manager is loaded from the watchlist state (plan 4d:
    ``apply_state``, never ``load_config``)."""
    results = write_results_tree(tmp_path, ["barcode01"], 20, 4, 2)
    calls = []
    manager = wm_module._watchlist_manager
    manager._loaded = False
    monkeypatch.setattr(manager, "load_config",
                        lambda c: pytest.fail("loaded from the configuration"))
    monkeypatch.setattr(manager, "apply_state",
                        lambda state, **k: calls.append(state) or [])
    config = {"main_dir": str(results)}
    monkeypatch.setattr(om, "_in_worker_process", lambda: True)
    om.gather_organisms(config=config, sample="barcode01")
    assert calls == []
    monkeypatch.setattr(om, "_in_worker_process", lambda: False)
    om.gather_organisms(config=config, sample="barcode01")
    assert len(calls) == 1


def test_a_watchlist_that_fails_to_load_is_stated_not_shown_as_empty(monkeypatch, tmp_path):
    results = write_results_tree(tmp_path, ["barcode01"], 30, 5, 2)
    backdate(results)
    manager = build_watchlist_manager([])
    manager._loaded = False

    def boom(state, **_k):
        raise OSError("watchlists/bioshield.yaml is unreadable")
    monkeypatch.setattr(manager, "apply_state", boom)
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)

    view = om.gather_organisms(config={"main_dir": str(results)}, sample="barcode01")
    assert view.state == "ok"
    assert view.watched == ()
    assert view.watchlist_failed is True
    assert f"{om.WATCHLIST_LOAD_FAILED}: watchlists/bioshield.yaml is unreadable" in view.notes
    assert om.WATCHLIST_LOAD_FAILED == "The watchlist could not be loaded"

    # An exception without text is named by its type.
    monkeypatch.setattr(manager, "apply_state",
                        lambda state, **k: (_ for _ in ()).throw(ValueError()))
    view = om.gather_organisms(config={"main_dir": str(results)}, sample="barcode01")
    assert f"{om.WATCHLIST_LOAD_FAILED}: ValueError" in view.notes


def test_a_watchlist_that_loaded_is_not_a_failure(tmp_path):
    results = write_results_tree(tmp_path, ["barcode01"], 30, 5, 2)
    backdate(results)
    view = om.gather_organisms(config={"main_dir": str(results)}, sample="barcode01")
    assert view.watchlist_failed is False
    assert view.notes == ()


# --------------------------------------------------------------------------- #
# Rules the view keeps by calling existing helpers (parity checklist rows)
# --------------------------------------------------------------------------- #

def test_a_watched_subspecies_is_matched_as_a_species(monkeypatch):
    """ORG-42: a watched S1, S2 or S3 node counts as a species hit (on its
    card and in the banner), and the subspecies rank is not among the
    default ranks of the organism list."""
    watched = (
        WatchedTaxon(119856, "Francisella tularensis holarctica", 0),
        WatchedTaxon(119857, "Francisella tularensis tularensis", 0),
        WatchedTaxon(119858, "Francisella tularensis novicida", 0),
    )
    _install(monkeypatch, watched)
    frame = _frame([
        (0.0, 0, 0, "U", 0, "unclassified"),
        (100.0, 90, 0, "R", 1, "root"),
        (100.0, 90, 0, "S", 263, "  Francisella tularensis"),
        (50.0, 45, 45, "S1", 119856, "    Francisella tularensis holarctica"),
        (30.0, 27, 27, "S2", 119857, "    Francisella tularensis tularensis"),
        (20.0, 18, 18, "S3", 119858, "    Francisella tularensis novicida"),
    ])
    view = _view(frame)
    assert {(w.taxid, w.detected, w.reads) for w in view.watched} == {
        (119856, True, 45), (119857, True, 27), (119858, True, 18)}
    assert view.watched_detected == 3
    assert view.watched_banner.headline == "3 watched organisms with reads: "
    assert set(view.watched_banner.names) == {w.name for w in watched}
    assert "S1" not in om.DEFAULT_RANKS
    shown = om.select_organism_rows(
        view.rows, *om.normalise_organism_filters(None, None, None))
    assert shown and {r.rank for r in shown} == {"S"}


def test_a_renamed_or_reclassified_organism_is_found_as_its_entry(monkeypatch):
    """ORG-49: an entry whose organism the database names differently (same
    taxid) or files under another taxid (same name) is detected, and is not
    listed as not detected. The same taxid counts only on a database whose
    profile says its taxids are NCBI's (flextaxd's NCBI backbone, where ICTV
    renamed SARS-CoV-2): the test states that precondition."""
    from types import SimpleNamespace
    from nanometa_live.core.taxonomy.database_profile import DatabaseProfile
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: SimpleNamespace(
            mappings={}, profile=DatabaseProfile(taxids_are_ncbi=True)))
    watched = (
        WatchedTaxon(2697049, "Severe acute respiratory syndrome coronavirus 2",
                     0),
        WatchedTaxon(1392, "Bacillus anthracis", 0),
    )
    _install(monkeypatch, watched)
    frame = _frame([
        (0.0, 0, 0, "U", 0, "unclassified"),
        (100.0, 100, 0, "R", 1, "root"),
        (60.0, 60, 60, "S", 2697049, "  Betacoronavirus pandemicum"),
        (40.0, 40, 40, "S", 9999, "  Bacillus anthracis"),
    ])
    view = _view(frame)
    assert {(w.name, w.detected, w.reads) for w in view.watched} == {
        ("Severe acute respiratory syndrome coronavirus 2", True, 60),
        ("Bacillus anthracis", True, 40)}
    assert (view.watched_detected, view.watched_total) == (2, 2)
    assert len(view.watched_banner.names) == 2


def test_watched_reads_are_cumulative_reads(monkeypatch):
    """ORG-44: a watched card's reads are the taxon's cumulative reads (the
    taxon and its descendants), not the reads assigned to the node alone."""
    _install(monkeypatch, (WatchedTaxon(263, "Francisella tularensis", 0),))
    frame = _frame([
        (0.0, 0, 0, "U", 0, "unclassified"),
        (100.0, 100, 0, "R", 1, "root"),
        (100.0, 100, 0, "S", 263, "  Francisella tularensis"),
        (100.0, 100, 100, "S1", 119856, "    Francisella tularensis holarctica"),
    ])
    view = _view(frame)
    (row,) = view.watched
    assert (row.detected, row.reads) == (True, 100)
    assert {r.taxid: r.reads for r in view.rows}[263] == 100


def test_read_support_follows_the_one_rule_at_its_boundaries(monkeypatch):
    """ORG-52: 100 reads or more is high, 20 to 99 moderate, fewer low, on
    organism rows and watched rows alike; an undetected watched row has
    none."""
    from nanometa_live.core.utils.read_support import (
        READ_SUPPORT_HIGH, READ_SUPPORT_MODERATE)
    assert (READ_SUPPORT_HIGH, READ_SUPPORT_MODERATE) == (100, 20)
    counts = {101: 1, 102: 19, 103: 20, 104: 99, 105: 100}
    _install(monkeypatch, (WatchedTaxon(103, "Species 103", 0),
                           WatchedTaxon(1392, "Bacillus anthracis", 0)))
    total = sum(counts.values())
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, total, 0, "R", 1, "root")] + [
        (100.0 * n / total, n, n, "S", t, f"  Species {t}")
        for t, n in counts.items()])
    view = _view(frame)
    expected = {101: "low", 102: "low", 103: "moderate", 104: "moderate",
                105: "high"}
    assert {r.taxid: r.read_support for r in view.rows} == expected
    # Keyed by the entry's own taxid: an undetected entry with no database
    # taxid carries no report taxid when no profile says taxids are NCBI's.
    assert {w.ncbi_taxid: w.read_support for w in view.watched} == {
        103: "moderate", 1392: "none"}


def test_no_validation_badge_when_blast_is_off(monkeypatch, tmp_path):
    """ORG-68: with BLAST validation off no row carries a badge (not a "Not
    Verified" one). With an empty watchlist the organism's own row does:
    its result is looked up whether it is watched or not (plan 4g, V5)."""
    results = _blast_tree(tmp_path)
    _install(monkeypatch, ANTHRACIS_GRAFTED)
    off = om.gather_organisms(
        config={"main_dir": str(results), "blast_validation": False},
        sample="barcode01")
    assert off.watched[0].detected and not off.validation_enabled
    assert all(w.validation == () for w in off.watched)

    _install(monkeypatch, ())
    for on in (False, True):
        empty = om.gather_organisms(
            config={"main_dir": str(results), "blast_validation": on},
            sample="barcode01")
        assert empty.state == "ok" and empty.watched == () and empty.rows
        assert [r.taxid for r in empty.rows if r.validation] == (
            [4005020] if on else [])


def test_a_disabled_entry_is_not_watched(monkeypatch):
    """ORG-77: a disabled watchlist entry has no watched card, is not counted,
    is not named in the banner and does not mark its organism row, with the
    loaded manager and with the snapshot a background worker reads."""
    from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot

    entries = watchlist_entries((WatchedTaxon(263, "Francisella tularensis", 0),
                                 WatchedTaxon(1392, "Bacillus anthracis", 0)))
    entries[1]["enabled"] = False
    manager = build_watchlist_manager(entries)
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)
    frame = _frame([(0.0, 0, 0, "U", 0, "unclassified"),
                    (100.0, 100, 0, "R", 1, "root"),
                    (50.0, 50, 50, "S", 263, "  Francisella tularensis"),
                    (50.0, 50, 50, "S", 1392, "  Bacillus anthracis")])

    def check(view):
        assert [w.name for w in view.watched] == ["Francisella tularensis"]
        assert (view.watched_detected, view.watched_total) == (1, 1)
        assert view.watched_banner.names == ("Francisella tularensis",)
        assert {r.taxid for r in view.rows if r.watched} == {263}

    check(_view(frame))
    snapshot = watchlist_entries_snapshot({})
    assert {e["name"]: e["enabled"] for e in snapshot} == {
        "Francisella tularensis": True, "Bacillus anthracis": False}
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager([]))
    check(_view(frame, entries_snapshot=snapshot))


def test_the_page_loads_the_watchlist_its_configuration_names(monkeypatch,
                                                              tmp_path):
    """ORG-60: when the watchlist was never loaded in this process, opening
    the page loads the live one (as the verdict does), so an organism
    detected there is a watched card here, not an unwatched row. On a
    project with no state file yet the configuration's block seeds it,
    including a ``custom_files`` list outside the watchlist folders (plan 4d
    Task 4, fix round 1)."""
    import yaml

    from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    watched = (WatchedTaxon(4005020, "Bacillus anthracis", 0, ncbi_taxid=1392,
                            threat_level="critical"),)
    results = _blast_tree(tmp_path)
    path = tmp_path / "watchlist.yaml"
    path.write_text(yaml.safe_dump({
        "version": "2.0", "metadata": {"name": "Organisms page test"},
        "pathogens": [{"name": "Bacillus anthracis", "taxid_ncbi": 1392,
                       "db_taxid": 4005020, "threat_level": "critical",
                       "alert_threshold": 10}]}, sort_keys=False))
    manager = WatchlistManager()
    assert not manager._loaded
    monkeypatch.setattr(wm_module, "_watchlist_manager", manager)
    config = {"main_dir": str(results), "data_dir": str(tmp_path / "data"),
              "project_dir": str(tmp_path / "project"),
              "watchlist": {"custom_files": [str(path)]}}

    view = om.gather_organisms(config=config, sample="barcode01")
    assert manager._loaded
    assert [(w.name, w.detected, w.reads) for w in view.watched] == [
        (watched[0].name, True, 100)]
    assert {r.taxid: r.watched for r in view.rows}[4005020] is True
    assert not view.watchlist_failed


# --------------------------------------------------------------------------- #
# Final fix wave: the frame decides, not has_output
# --------------------------------------------------------------------------- #

def test_a_sample_with_rows_is_ok_whatever_has_output_says(monkeypatch,
                                                            tmp_path):
    """``has_output`` comes from ``_dataless_samples``, which trusts the
    manifest's ``failed_samples``; the manifest predicts output and survives
    a Continue. A sample whose report loads is shown: ``no_output`` only
    when the load answered no rows AND ``has_output`` is false."""
    watched = (WatchedTaxon(4000101, "Watched alpha", 40),
               WatchedTaxon(4000102, "Watched beta", 25),
               WatchedTaxon(4000103, "Watched gamma", 12))
    _install(monkeypatch, watched)
    frame = report_frame(report_rows(40, 6, 3, seed=3, watched=watched))
    view = _view(frame, has_output=False)
    assert view.state == "ok"
    assert (view.watched_detected, view.watched_total) == (3, 3)
    assert view.rows

    results = write_results_tree(tmp_path, ["barcode02"], 40, 6, 3,
                                 watched=watched)
    config = {"main_dir": str(results)}
    view = om.gather_organisms(config=config, sample="barcode02",
                               has_output=False)
    assert view.state == "ok" and view.rows
    assert (view.watched_detected, view.watched_total) == (3, 3)
    assert view.message == "" and om.NO_OUTPUT_MESSAGE not in view.notes

    # The converse: no report, and no output by the caller's lists.
    view = om.gather_organisms(config=config, sample="barcode03",
                               has_output=False)
    assert (view.state, view.message) == ("no_output", om.NO_OUTPUT_MESSAGE)
    assert view.watched_total == 3
    # No report, but output by the caller's lists: not yet measured.
    view = om.gather_organisms(config=config, sample="barcode03",
                               has_output=True)
    assert view.state == "not_measured"
    # A report on disk that the load left unread (as one inside its
    # stability window is; the load is replaced so the test does not depend
    # on the clock) is not yet measured, whatever the caller's lists say:
    # they may predate the file.
    batch = results / "kraken2" / "barcode04" / "batch_reports"
    batch.mkdir(parents=True)
    (batch / "batch_0.kraken2.report.txt").write_text(
        report_text(report_rows(40, 6, 3, seed=4)))
    monkeypatch.setattr(om, "load_kraken_data",
                        lambda main_dir, sample: pd.DataFrame())
    view = om.gather_organisms(config=config, sample="barcode04",
                               has_output=False)
    assert view.state == "not_measured"



def test_a_failed_load_without_a_message_is_named_by_its_type(monkeypatch,
                                                                tmp_path):
    results = write_results_tree(tmp_path, ["barcode01"], 20, 4, 2)

    def boom(main_dir, sample):
        raise KeyError()
    monkeypatch.setattr(om, "load_kraken_data", boom)
    view = om.gather_organisms(config={"main_dir": str(results)},
                               sample="barcode01")
    assert (view.state, view.message) == ("error", "KeyError")
