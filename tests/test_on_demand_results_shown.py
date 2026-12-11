"""What a validation made on demand shows, and where (plan 4g, Task 8).

The pipeline's files are the results. The organism's card, its alert and its
Pathogen Report read them, in Dash and over the HTTP API alike, so the newest
check is the one shown; a record in ``on_demand_validation/`` only says that
a check was made and when. Python decides on which organisms Validate is
offered.
"""

import dataclasses
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import dash_bootstrap_components as dbc
import pytest

from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationParser, get_validation_parser)
from nanometa_live.core.workflow import on_demand_helpers as odh
from nanometa_live.core.workflow.on_demand_validator import ValidationTarget
from nanometa_live.viewmodels import organisms as om
from nanometa_live.core.taxonomy.validation_taxids import validation_taxids
from nanometa_live.viewmodels.alerts import (
    build_alert_panel, validation_badge_text)
from nanometa_live.viewmodels.validation import gather_validation
from nanometa_live.viewmodels.validation_coverage_detail import (
    gather_coverage_detail)
from nanometa_live.viewmodels.validation_texts import coverage_rows
from tests.on_demand_rig import Rig
from tests.organism_trees import (
    WatchedTaxon, backdate, build_watchlist_manager, watchlist_entries)
from tests.test_organisms_dual_rendering import (  # noqa: F401
    _api, _dash, _dash_cards, _store, _strings, app, wm)
from tests.test_reports_helpers import _walk

pytestmark = pytest.mark.unit

NAME = "Francisella tularensis"
#: Reads of the organism per sample, as the reports below count them.
READS = {"barcode01": 200, "barcode02": 40}
CHECKED = re.compile(r"\. Checked on demand \d{4}-\d{2}-\d{2} \d{2}:\d{2}\.$")


def _report(results: Path, sample: str, rows) -> None:
    """``rows``: (reads of the clade, rank, taxid, name) below the root."""
    total = sum(r[0] for r in rows if r[1] != "S1") or 1
    text = f"100.00\t{total}\t0\tR\t1\troot\n" + "".join(
        f"{100 * reads / total:.2f}\t{reads}\t{reads}\t{rank}\t{taxid}\t{name}\n"
        for reads, rank, taxid, name in rows)
    folder = results / "kraken2"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sample}.kraken2.report.txt").write_text(text)


def _aggregate(results: Path, entries) -> None:
    """``entries``: {sample: {taxid: (reads, hits)}}, BLAST."""
    folder = results / "validation"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "validation_results.json").write_text(json.dumps({"results": {
        sample: {str(taxid): {
            "taxid": taxid, "validation_method": "blast", "kraken_reads": reads,
            "blast_hits": hits, "hit_rate": hits / reads, "avg_identity": 97.0,
            "validation_status": "confirmed"}
            for taxid, (reads, hits) in by_taxid.items()}
        for sample, by_taxid in entries.items()}}))


def _ncbi(monkeypatch, value: bool) -> None:
    monkeypatch.setattr("nanometa_live.core.taxonomy.database_profile."
                        "loaded_database_taxids_are_ncbi", lambda: value)


def _watch(monkeypatch, wm, *watched):
    manager = build_watchlist_manager(watchlist_entries(watched))
    monkeypatch.setattr(wm, "_watchlist_manager", manager)
    return manager


def _config(results, **over):
    return {"main_dir": str(results), "blast_validation": True,
            "min_reads_for_validation": 10, **over}


def _hit(reads=240, taxid=263, detected=263, **over):
    return {"name": NAME, "taxid": taxid, "detected_taxid": detected,
            "reads": reads, "abundance": 1.0, "threat_level": "critical",
            **over}


def _rows(**reads):
    return [{"sample": s, "reads": n} for s, n in reads.items()]


@pytest.fixture
def rig(wm, tmp_path, monkeypatch) -> Rig:
    """A finished run of two samples whose organism is not watched."""
    rig = Rig(tmp_path / "rig", monkeypatch)
    for sample, reads in READS.items():
        _report(rig.results, sample, [(reads, "S", 263, NAME)])
        rig.classified(sample)
    backdate(rig.results)
    rig.genome(263)
    _ncbi(monkeypatch, True)
    _watch(monkeypatch, wm)
    return rig


def _card_badges(rig, sample):
    view = om.gather_organisms(config=_config(rig.results), sample=sample)
    (row,) = [r for r in view.rows if r.taxid == 263]
    return row.validation


def _alert_badge(rig):
    panel = build_alert_panel([_hit()], {263: _rows(**READS)}, str(rig.results))
    return panel.cards[0].validation


# --------------------------------------------------------------------------- #
# The newest result
# --------------------------------------------------------------------------- #

def test_a_second_check_shows_its_own_figures(rig):
    """The first record used to replace the pipeline's result of the pair for
    good, so a second check showed the first one's figures (V11)."""
    for hits, share in ((60, "30%"), (180, "90%")):
        rig.publishes(barcode01=(200, hits), barcode02=(40, 10))
        outcome = rig.validate()
        assert outcome.results[0].validated == hits
        (badge,) = _card_badges(rig, "barcode01")
        assert badge.detail.startswith(
            f"{share} verified ({hits} of 200 reads)"), badge
        assert CHECKED.search(badge.detail)
        # The Validation page's parser, which is kept between the checks.
        (one,) = get_validation_parser(str(rig.results)).get_validation_results(
            sample="barcode01")
        assert (one.validated_reads, one.total_reads) == (hits, 200)
    assert _alert_badge(rig)["status"] == "confirmed"


def test_a_check_after_a_continue_is_the_newest_result(rig):
    """A run ended, was continued and stopped: its batches are newer than its
    aggregate. The check writes a new one, which is newer than both."""
    _aggregate(rig.results, {"barcode01": {263: (100, 10)}})
    rig.blast_result("barcode01", 263)
    backdate(rig.results, age_s=7200)
    rig.blast_result("barcode01", 263, age_s=3600)
    (one,) = ValidationParser(str(rig.results)).get_validation_results()
    assert one.validated_reads == 1
    rig.publishes(barcode01=(200, 180))
    rig.validate()
    (one,) = ValidationParser(str(rig.results)).get_validation_results()
    assert (one.validated_reads, one.total_reads) == (180, 200)
    (badge,) = _card_badges(rig, "barcode01")
    assert badge.detail.startswith("90% verified (180 of 200 reads)")


def test_the_note_is_for_the_checks_own_figures(rig):
    """A Continue rewrites the pair's result after the check; "Checked on
    demand" would date the run's figures as the check's."""
    rig.publishes(barcode01=(200, 180))
    rig.validate()
    rig.minimap2_result("barcode01", 263)
    path = rig.results / "on_demand_validation" / "checks.tsv"
    lines = path.read_text().splitlines()
    then = (datetime.now().astimezone() - timedelta(hours=1)).isoformat()
    path.write_text(f"{lines[0]}\n{then}\t{NAME}\t263\tboth\n")
    os.utime(rig.results / "validation" / "validation_results.json",
             (time.time() - 3700,) * 2)
    blast, minimap2 = _card_badges(rig, "barcode01")
    # BLAST's figures are the check's, minimap2's were written an hour later.
    assert CHECKED.search(blast.detail)
    assert minimap2.level == "validated" and not CHECKED.search(minimap2.detail)
    rig.blast_result("barcode01", 263)
    blast, _ = _card_badges(rig, "barcode01")
    assert blast.level != "no_data" and not CHECKED.search(blast.detail)


def test_an_old_record_replaces_nothing_and_adds_no_sample_all(rig):
    """A record of an earlier version, saved with All Samples selected, as
    its ``_save_results`` wrote it (V4, V11)."""
    rig.publishes(barcode01=(200, 180), barcode02=(40, 30))
    rig.validate()
    for sample in ("all", "barcode01"):
        (rig.results / "on_demand_validation"
         / f"{sample}_263_validation.json").write_text(json.dumps({
             "sample_id": sample, "taxid": 263, "species": NAME,
             "total_reads": 999, "validated_reads": 1,
             "percent_validated": 0.1, "percent_identity_mean": 50.0,
             "coverage_breadth": 0.1, "validation_status": "failed",
             "validation_method": "both",
             "timestamp": "2027-01-01T00:00:00"}))
    found = ValidationParser(str(rig.results)).get_validation_results()
    assert [(r.sample_id, r.validated_reads, r.total_reads)
            for r in found] == [("barcode01", 180, 200), ("barcode02", 30, 40)]
    assert _alert_badge(rig)["status"] == "confirmed"


def test_a_record_alone_is_no_validation_data(tmp_path):
    folder = tmp_path / "on_demand_validation"
    folder.mkdir()
    (folder / "all_263_validation.json").write_text("{}")
    assert ValidationParser(str(tmp_path)).has_validation_data() is False


def test_a_both_check_keeps_two_results_with_depth_and_breadth(rig):
    """It saved the BLAST figures under the method "both" and the pipeline's
    minimap2 result was dropped for them (V10)."""
    rig.publishes(barcode01=(200, 180))
    outcome = rig.validate(ValidationTarget(263, NAME, "both"))
    assert [(r.method, r.validated) for r in outcome.results] == [
        ("blast", 180), ("minimap2", 180)]
    blast, minimap2 = sorted(
        ValidationParser(str(rig.results)).get_validation_results(
            sample="barcode01"), key=lambda r: r.validation_method)
    assert (blast.validation_method, minimap2.validation_method) == (
        "blast", "minimap2")
    # 180 reads of 500 bases, one after the other, on 100 kb.
    assert minimap2.genome_breadth == pytest.approx(0.9)
    (row,) = coverage_rows(gather_validation(
        config=_config(rig.results), backend_status={}, sample="barcode01",
        main_dir=str(rig.results)).rows)
    assert (row.method, row.genome_breadth) == ("minimap2", pytest.approx(0.9))
    detail = gather_coverage_detail(
        row=row, main_dir=str(rig.results), min_mapq=0, depth=10)
    assert detail.state == "ok"
    shown = _card_badges(rig, "barcode01")
    assert [(b.method, b.level, b.label) for b in shown] == [
        ("BLAST", "validated", "90%"), ("minimap2", "validated", "90%")]
    assert all(CHECKED.search(b.detail) for b in shown)


def test_a_minimap2_check_is_shown_under_its_method(rig):
    """The aggregate's entry of a minimap2 check carries its share under the
    names the BLAST entry uses; the card gave it as BLAST's."""
    rig.publishes(barcode01=(200, 180))
    rig.validate(ValidationTarget(263, NAME, "minimap2"))
    blast, minimap2 = _card_badges(rig, "barcode01")
    assert (blast.method, blast.level, blast.label) == ("BLAST", "no_data", "N/A")
    assert not CHECKED.search(blast.detail)
    assert (minimap2.method, minimap2.level) == ("minimap2", "validated")
    assert minimap2.detail.startswith("90% (180/200) MapQ:60. Checked on demand ")


def test_a_blast_check_leaves_the_runs_minimap2_result_on_the_card(rig):
    """A check rebuilds the aggregate by its own method; the run's minimap2
    result is then in its own file only, where the Validation page reads it."""
    rig.minimap2_result("barcode01", 263)
    rig.publishes(barcode01=(200, 180))
    rig.validate()
    blast, minimap2 = _card_badges(rig, "barcode01")
    assert (blast.label, minimap2.label) == ("90%", "90%")
    assert minimap2.detail == "90% (45/50) MapQ:60"


# --------------------------------------------------------------------------- #
# The record of a check
# --------------------------------------------------------------------------- #

def test_a_check_is_recorded_once_it_succeeded(rig):
    assert odh.on_demand_checks(rig.results) == {}
    rig.mode("fail")
    with pytest.raises(Exception):
        rig.validate()
    assert odh.on_demand_checks(rig.results) == {}
    rig.mode("ok")
    rig.validate()
    rig.validate(ValidationTarget(263, "Francisella\ttularensis\n", "both"))
    path = rig.results / "on_demand_validation" / "checks.tsv"
    lines = path.read_text().splitlines()
    assert lines[0] == "time\torganism\ttaxid\tmethod"
    assert [line.split("\t")[1:] for line in lines[1:]] == [
        [NAME, "263", "blast"], [NAME, "263", "both"]]
    checks = odh.on_demand_checks(rig.results)
    assert list(checks) == [263]
    assert checks[263].method == "both"
    assert checks[263].time.tzinfo is not None


def test_a_check_that_failed_for_a_sample_is_not_recorded(rig):
    """That sample keeps an earlier check's figures, which the note would
    date as this one's. The method that did run everywhere is recorded."""
    rig.publishes(barcode01=(200, 180))
    rig.ignores(("BLASTN_VALIDATION", "barcode02", 263))
    rig.validate()
    assert odh.on_demand_checks(rig.results) == {}
    rig.validate(ValidationTarget(263, NAME, "both"))
    assert odh.on_demand_checks(rig.results)[263].method == "minimap2"


def test_a_record_that_cannot_be_written_does_not_fail_the_validation(rig, caplog):
    (rig.results / "on_demand_validation" / "checks.tsv").mkdir(parents=True)
    assert rig.validate().results
    assert "could not be recorded" in caplog.text
    (badge,) = _card_badges(rig, "barcode01")
    assert badge.detail == "90% verified (180 of 200 reads)"


def test_a_name_that_is_no_valid_text_does_not_fail_the_validation(rig):
    """A lone surrogate raised after the pipeline had succeeded."""
    (rig.results / "on_demand_validation").mkdir()
    odh.record_check(rig.results, ValidationTarget(263, "F. \ud800x", "blast"))
    assert odh.on_demand_checks(rig.results)[263].organism == "F. ?x"


def test_the_records_are_parsed_once_per_version(rig):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf.instrument import reset_caches
    rig.validate()
    first = odh.on_demand_checks(rig.results)
    with patch.object(odh, "_parse_checks", side_effect=AssertionError):
        assert odh.on_demand_checks(rig.results) is first
    path = rig.results / "on_demand_validation" / "checks.tsv"
    with open(path, "a") as fh:
        fh.write("not a record\n2026-12-10T10:00:00+00:00\tE. coli\t562\tblast\n")
    assert set(odh.on_demand_checks(rig.results)) == {263, 562}
    for reset in (clear_all_loader_caches, reset_caches):
        odh.on_demand_checks(rig.results)
        assert odh._checks_memo
        reset()
        assert not odh._checks_memo, reset.__name__


# --------------------------------------------------------------------------- #
# The alert and the report of a grafted organism
# --------------------------------------------------------------------------- #

GRAFTED = WatchedTaxon(4005020, "Bacillus anthracis", 0, ncbi_taxid=1392,
                       threat_level="critical")


@pytest.fixture
def grafted(wm, tmp_path, monkeypatch):
    """*B. anthracis* at its own node, 4005020, and another organism at node
    1392, its NCBI taxid, on a database with numbers of its own."""
    results = tmp_path / "results"
    _report(results, "barcode01", [(100, "S", 4005020, "Bacillus_A anthracis"),
                                   (50, "S", 1392, "Bacillus_B alius")])
    _watch(monkeypatch, wm, GRAFTED)
    _ncbi(monkeypatch, False)
    return results


def _grafted_badges(results):
    """What the watched card, the alert and the report opened from either
    say of the agent: (card, alert, report of the card, report of the alert)."""
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    config = _config(results)
    panel = build_alert_panel(
        [_hit(100, 1392, 4005020, name="Bacillus anthracis", db_taxid=4005020)],
        {4005020: _rows(barcode01=100)}, str(results))
    (card,) = om.gather_organisms(config=config, sample="barcode01").watched
    reports = [gather_pathogen_report(
        config=config, main_dir=str(results), taxid=key, sample="barcode01",
        snapshot_alerts=panel, opened_from=opened) for key, opened in (
            (card.entry_key, "watched"), (panel.cards[0].report_key, "alert"))]
    return (card.validation, panel.cards[0].validation,
            *(r.validation for r in reports))


def test_a_grafted_agents_alert_shows_its_validation(grafted):
    """The alert and the report looked a result up by the NCBI taxid only
    and said "Pending" of every validated grafted agent (V12)."""
    _aggregate(grafted, {"barcode01": {4005020: (100, 96)}})
    backdate(grafted)
    card, alert, *reports = _grafted_badges(grafted)
    assert card[0].level == "validated"
    assert alert["status"] == "confirmed"
    assert [r[0].label for r in reports] == [validation_badge_text(alert).label] * 2


def test_a_result_at_a_colliding_number_is_not_shown(grafted):
    """Node 1392 of this database is another organism's. Its result is no
    result of the agent's, and the agent's is not that organism's."""
    _aggregate(grafted, {"barcode01": {1392: (50, 49)}})
    backdate(grafted)
    card, alert, *reports = _grafted_badges(grafted)
    assert card == ()
    assert alert["status"] == "pending"
    assert [r[0].label for r in reports] == ["Pending", "Pending"]

    _aggregate(grafted, {"barcode01": {4005020: (100, 96)}})
    backdate(grafted)
    view = om.gather_organisms(config=_config(grafted), sample="barcode01")
    (other,) = [r for r in view.rows if r.taxid == 1392]
    assert not other.watched and other.validation == ()


@pytest.mark.parametrize("ncbi", [True, False])
def test_the_taxids_a_result_is_looked_up_by(ncbi):
    """The node of the organism, and its NCBI taxid only where that number
    can be no other organism's (ruling R17)."""
    def taxids(counted, number, node=None, **known):
        return validation_taxids(counted=counted, db_taxid=node, ncbi=number,
                                 taxids_are_ncbi=ncbi, **known)
    # An entry with a node of its own is never looked up by another number.
    assert taxids(4005020, 1392, 4005020) == (4005020,)
    assert taxids(None, 1392, 4005020) == (4005020,)
    assert taxids(1392, 1392, 1392) == (1392,)
    assert taxids(1392, 1392) == (1392,)
    # Without one its NCBI taxid is tried on an NCBI database,
    assert taxids(None, 1392) == ((1392,) if ncbi else ())
    assert taxids(4005020, 1392) == ((4005020, 1392) if ncbi else (4005020,))
    # unless the report or the watchlist gives that number to another.
    assert taxids(4005020, 1392, others={1392}) == (4005020,)
    assert taxids(None, 1392, others={1392}) == ()
    # A number made for an entry without one is no taxid of any report.
    assert taxids(4005020, 2_000_000_123) == (4005020,)


@pytest.mark.parametrize("ncbi", [True, False])
def test_a_mapped_node_is_not_tried_beside_the_row_the_reads_are_of(
        monkeypatch, ncbi):
    """An entry that names no node has the one the taxid mapping gives. A
    fork found by name at 4001001 read the result of row 562 by it (re-review
    of Task 8, residual)."""
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: SimpleNamespace(mappings={562: SimpleNamespace(db_taxid=562),
                                          1392: SimpleNamespace(db_taxid=4005020)}))

    def taxids(counted, number, node=None):
        return validation_taxids(
            counted=counted, db_taxid=node, ncbi=number, taxids_are_ncbi=ncbi,
            others={562, 4005020, 4001001})
    assert taxids(4001001, 562) == (4001001,)
    # Where its reads are counted under that node, or under none, it is the
    # entry's; a node the entry names is in any case.
    assert taxids(562, 562) == (562,)
    assert taxids(None, 1392) == (4005020,)
    assert taxids(4005020, 1392) == (4005020,)
    assert taxids(4001001, 562, 4001009) == (4001001, 4001009)


#: *E. coli* and its two GTDB parts, three nodes with one NCBI taxid, as the
#: Bioshield databases hold them.
FORKS = [WatchedTaxon(562, "Escherichia coli", 0, use_db_taxid=True),
         WatchedTaxon(4001001, "Escherichia coli_E", 0, ncbi_taxid=562),
         WatchedTaxon(4001002, "Escherichia coli_F", 0, ncbi_taxid=562)]


def _said_of(results, entries, config=None):
    """{name: (levels on the watched card, alert, report of the card, report
    of the alert)} of watched ``entries`` with 100 reads each in barcode01;
    no report of the alert where its card offers none."""
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    config = config or _config(results)
    panel = build_alert_panel(
        [_hit(100, w.entry_taxid, w.taxid, name=w.name,
              db_taxid=w.taxid if w.use_db_taxid or w.ncbi_taxid else None)
         for w in entries],
        {w.taxid: _rows(barcode01=100) for w in entries}, str(results), config)
    cards = {c.name: c for c in om.gather_organisms(
        config=config, sample="barcode01").watched}
    said = {}
    for w, alert in zip(entries, panel.cards):
        reports = [gather_pathogen_report(
            config=config, main_dir=str(results), taxid=key,
            sample="barcode01", snapshot_alerts=shown, opened_from=opened)
            if key is not None else None for key, shown, opened in (
                (cards[w.name].entry_key, None, "watched"),
                (alert.report_key, panel, "alert"))]
        said[w.name] = (
            [b.level for b in cards[w.name].validation],
            validation_badge_text(alert.validation).label,
            *([b.label for b in r.validation] if r else None for r in reports))
    return said


def test_a_fork_never_shows_its_siblings_result(wm, tmp_path, monkeypatch):
    """Only node 562 was checked. The cards, alerts and reports of _E and _F
    read "96% verified" by it (review of Task 8, Important 1)."""
    results = tmp_path / "results"
    _report(results, "barcode01", [(100, "S", w.taxid, w.name) for w in FORKS])
    _aggregate(results, {"barcode01": {562: (100, 96)}})
    (results / "validation" / "blast").mkdir()
    backdate(results)
    _watch(monkeypatch, wm, *FORKS)
    _ncbi(monkeypatch, True)
    said = _said_of(results, FORKS)
    done = "Validated \u00b7 97% identity"
    assert said["Escherichia coli"] == (["validated"], done, [done], None)
    for fork in ("Escherichia coli_E", "Escherichia coli_F"):
        assert said[fork] == (["no_data"], "Pending", ["Pending"], ["Pending"])


def test_a_number_of_another_row_or_entry_is_not_borrowed(
        wm, tmp_path, monkeypatch):
    """Two entries without a node of their own, whose reads are counted
    elsewhere: 1392 is another row of the report, 263 the node of another
    watched entry."""
    results = tmp_path / "results"
    _report(results, "barcode01", [
        (100, "S", 4005020, "Bacillus anthracis"), (50, "S", 1392, "Bacillus alius"),
        (100, "S", 4005030, NAME)])
    _aggregate(results, {"barcode01": {1392: (50, 49), 263: (50, 49)}})
    backdate(results)
    monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([
        {"taxid": 263, "name": NAME, "enabled": True},
        *watchlist_entries([WatchedTaxon(
            263, "Francisella alia", 0, ncbi_taxid=9999)])]))
    _ncbi(monkeypatch, True)
    (card,) = [c for c in om.gather_organisms(
        config=_config(results), sample="barcode01").watched if c.name == NAME]
    assert (card.counted_taxid, card.validation) == (4005030, ())
    panel = build_alert_panel(
        [_hit(100, 1392, 4005020, name="Bacillus anthracis", db_taxid=None),
         _hit(100, 263, 4005030, db_taxid=None)],
        {4005020: _rows(barcode01=100), 1392: _rows(barcode01=50),
         4005030: _rows(barcode01=100)}, str(results))
    assert [c.validation["status"] for c in panel.cards] == ["pending"] * 2


# --------------------------------------------------------------------------- #
# The unwatched organism's card, and where Validate is offered
# --------------------------------------------------------------------------- #

def _validate_button(card):
    return next((n for n in _walk(card) if isinstance(n, dbc.Button)
                 and isinstance(getattr(n, "id", None), dict)
                 and n.id.get("type") == "on-demand-validate"), None)


@pytest.mark.parametrize("sample, label, figures", [
    ("barcode01", "BLAST Verified", "90% verified (180 of 200 reads)"),
    ("barcode02", "Low Match", "25% verified (10 of 40 reads)"),
    # The sample with the most reads checked stands for all of them.
    (None, "BLAST Verified", "90% verified (180 of 200 reads)")])
def test_an_unwatched_row_shows_its_result_in_both_interfaces(
        app, rig, wm, sample, label, figures):  # noqa: F811
    """The button was written to show the result and was never handed it (V5)."""
    rig.validate()
    view = _api(_config(rig.results), sample)
    (row,) = view["rows"]
    (badge,) = row["validation"]
    assert not row["watched"]
    assert badge["method"] == "BLAST"
    assert badge["label"] == label
    assert badge["detail"].startswith(figures + ". Checked on demand ")
    out = _dash(app, _config(rig.results), sample, None, 0, 10)
    (card,) = _dash_cards(app, out)
    texts = _strings(card)
    assert badge["label"] in texts and badge["detail"] in texts
    assert "Validate" in texts


@pytest.mark.parametrize("sample", ["barcode01", None])
def test_where_validate_is_offered(app, wm, tmp_path, monkeypatch, sample):  # noqa: F811
    results = tmp_path / "results"
    _report(results, "barcode01", [
        (90, "G", 100, "Genus"), (80, "S", 101, "Genus one"),
        (9, "S", 102, "Genus two"), (70, "S", 103, "Genus three"),
        (60, "S1", 104, "Genus three subsp. a"), (12, "S1", 105, "Genus three subsp. b")])
    backdate(results)
    manager = _watch(
        monkeypatch, wm,
        WatchedTaxon(104, "Genus three subsp. a", 0, use_db_taxid=True),
        WatchedTaxon(102, "Genus two", 0, use_db_taxid=True),
        WatchedTaxon(999, "Absent organism", 0, use_db_taxid=True))

    def offered(**over):
        view = _api(_config(results, **over), sample)
        out = _dash(app, _config(results, **over), sample,
                    ["S", "S1", "G"], 0, 50, store=_store(manager))
        buttons = {b.id["taxid"] for b in map(
            _validate_button, _dash_cards(app, out)) if b is not None}
        rows = {r["name"]: r["can_validate"] for r in view["rows"] if not r["watched"]}
        cards = {w["name"]: w["can_validate"] for w in view["watched"]}
        named = {r["name"]: r["taxid"] for r in view["rows"]}
        assert buttons == {named[n] for n, yes in {**rows, **cards}.items() if yes}
        return rows, cards

    rows, cards = offered()
    assert rows == {"Genus": False, "Genus one": True, "Genus three": True,
                    "Genus three subsp. b": False}
    # A watched organism at any rank the watchlist matches, once it is
    # detected with enough reads.
    assert cards == {"Genus three subsp. a": True, "Genus two": False,
                     "Absent organism": False}
    rows, cards = offered(min_reads_for_validation=75)
    assert [n for n, yes in {**rows, **cards}.items() if yes] == ["Genus one"]
    rows, cards = offered(blast_validation=False)
    assert not any({**rows, **cards}.values())


def test_the_pending_advice_names_a_control_that_exists(grafted):
    """The card said "Click Validate on the Organisms tab", and no watched
    organism had the button there (V9). The alert, and the report of a
    watched and of an unwatched organism without a card."""
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    _aggregate(grafted, {"barcode01": {77: (50, 49)}})
    backdate(grafted)
    hit = _hit(100, 1392, 4005020, name="Bacillus anthracis")

    def advised(badge):
        assert badge.label == "Pending"
        return "Click Validate on the Organisms tab" in badge.detail

    def advice(**over):
        config = _config(grafted, **over)
        (card,) = build_alert_panel(
            [hit], {4005020: _rows(barcode01=100)}, str(grafted), config).cards
        view = om.gather_organisms(config=config, sample="barcode01")
        (watched,) = view.watched
        (other,) = [r for r in view.rows if r.taxid == 1392]
        reports = [gather_pathogen_report(
            config=config, main_dir=str(grafted), taxid=key,
            sample="barcode01", snapshot_alerts=None, opened_from=opened)
            for key, opened in ((watched.entry_key, "watched"),
                                (1392, "organism"))]
        said = [advised(validation_badge_text(card.validation)),
                *(advised(r.validation[0]) for r in reports)]
        assert said == [watched.can_validate, watched.can_validate,
                        other.can_validate]
        return said

    assert advice() == [True, True, True]
    # Where the control is not offered, nobody is sent to it: 100 reads of
    # the watched organism, 50 of the other.
    assert advice(min_reads_for_validation=60) == [True, True, False]
    assert advice(min_reads_for_validation=101) == [False] * 3
    assert advice(blast_validation=False) == [False] * 3
    # Nor where nobody knows whether it is offered.
    (card,) = build_alert_panel(
        [hit], {4005020: _rows(barcode01=100)}, str(grafted)).cards
    assert not advised(validation_badge_text(card.validation))


def test_the_view_holds_badges_only_for_rows_with_a_result(grafted):
    _aggregate(grafted, {"barcode01": {4005020: (100, 96)}})
    backdate(grafted)
    with patch.object(om, "load_blast_validation_data",
                      wraps=om.load_blast_validation_data) as load:
        view = om.gather_organisms(config=_config(grafted), sample="barcode01")
    assert load.call_count == 1
    # The watched row's result is on its own card.
    assert all(r.validation == () for r in view.rows)
    assert view.watched[0].validation
    assert {f.name for f in dataclasses.fields(om.WatchedRow)} >= {"can_validate"}


# --------------------------------------------------------------------------- #
# The result the report's way to the Validation page leads to (Task 13)
# --------------------------------------------------------------------------- #

def _report_result(results, sample, *, panel=None, opened="organism",
                   taxid=263):
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    return gather_pathogen_report(
        config=_config(results), main_dir=str(results), taxid=taxid,
        sample=sample, snapshot_alerts=panel, opened_from=opened).result


def test_a_report_names_its_result_on_the_validation_page(rig):
    """The result of the sample in view, or for all samples the one its
    validation badge states; a sample without one names none, although
    another has."""
    _aggregate(rig.results, {"barcode02": {263: (40, 39)},
                             "barcode01": {562: (50, 49)}})
    backdate(rig.results)
    assert _report_result(rig.results, "barcode01") is None
    found = _report_result(rig.results, "barcode02")
    assert dataclasses.asdict(found) == {
        "sample": "barcode02", "method": "blast",
        "result_key": "barcode02|263|blast"}
    assert _report_result(rig.results, None) == found
    for sample in ("barcode02", None):
        view = gather_validation(
            config=_config(rig.results), backend_status={}, sample=sample,
            main_dir=str(rig.results))
        assert found.result_key in {row.key for row in view.rows}


def test_a_report_of_an_unchecked_organism_names_no_result(rig):
    assert _report_result(rig.results, "barcode01") is None
    assert _report_result(rig.results, None) is None


def test_an_alerts_report_names_the_result_of_its_node(grafted):
    """A grafted agent's result stands under its node, not the row 1392."""
    _aggregate(grafted, {"barcode01": {4005020: (100, 96), 1392: (50, 49)}})
    backdate(grafted)
    panel = build_alert_panel(
        [_hit(100, 1392, 4005020, name="Bacillus anthracis", db_taxid=4005020)],
        {4005020: _rows(barcode01=100)}, str(grafted))
    for sample in ("barcode01", None):
        assert _report_result(
            grafted, sample, panel=panel, opened="alert",
            taxid=panel.cards[0].report_key,
        ).result_key == "barcode01|4005020|blast"
