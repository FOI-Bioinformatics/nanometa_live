"""The pathogen report view model.

``gather_pathogen_report`` states what the Pathogen Report dialog states:
the oracle is Dash's ``handle_view_report``, registered on a throwaway app
and called with the click it receives, whose 17 outputs are compared text
for text with the view's fields. Two differences are intended and pinned
separately: the time is the moment the report was generated (Dash labels
it "Reported"), and a dialog opened from the Organisms page by a watched
entry's database taxid is the report of that entry, as from its alert card
(on a node two entries share, the entry the card names).

The tree: four barcodes, barcode04 a declared negative control.
F. tularensis (263) on an NCBI node, with a subspecies in barcode01;
B. anthracis (NCBI 1392) on the grafted node 4005020; B. mallei and
B. pseudomallei on one database node; Y. pestis in one barcode only; two
watched entries below their thresholds, one on a grafted node; an organism
on no watchlist.
"""

import json
import os
import time
from dataclasses import asdict, fields
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.app.tabs import dashboard_helpers
from tests.test_reports_helpers import _all_text, _walk

pytestmark = pytest.mark.unit

FIXED_NOW = 1_795_000_000.0     # 2026-11-17 (local time), a fixed clock

ENTRIES = [
    {"taxid": 263, "name": "Francisella tularensis",
     "threat_level": "critical", "alert_threshold": 10,
     "validated": True, "validation_date": "2026-08-19T10:00:00",
     "lineage": ["Bacteria", "Pseudomonadota", "Francisella"],
     "annotation": "Type B"},
    {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
     "alert_threshold": 10, "db_taxid": 4005020,
     "gtdb_link": "https://gtdb.ecogenomic.org/tree?r=s__Bacillus_A%20anthracis"},
    {"taxid": 13373, "name": "Burkholderia mallei", "threat_level": "critical",
     "alert_threshold": 5, "db_taxid": 4006000},
    {"taxid": 28450, "name": "Burkholderia pseudomallei",
     "threat_level": "critical", "alert_threshold": 5, "db_taxid": 4006000},
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "critical",
     "alert_threshold": 10},
    {"taxid": 900001, "name": "Testus rarus", "threat_level": "moderate",
     "alert_threshold": 1000},
    {"taxid": 900002, "name": "Testus graftus", "threat_level": "moderate",
     "alert_threshold": 1000, "db_taxid": 4007000},
    # Entries whose shipped watchlist tier differs from the built-in record
    # of their NCBI taxid; the second states its own BSL, category, notes
    # and action.
    {"taxid": 29459, "name": "Brucella melitensis", "threat_level": "critical",
     "alert_threshold": 10},
    {"taxid": 83334, "name": "Escherichia coli O157:H7",
     "threat_level": "critical", "alert_threshold": 5, "bsl_level": 3,
     "category": "Foodborne", "notes": "The entry's own note.",
     "action_required": "The entry's own action."},
    {"taxid": 28901, "name": "Salmonella enterica", "threat_level": "high",
     "alert_threshold": 10},
]

NAMES = {263: "Francisella tularensis", 4005020: "Bacillus_A anthracis",
         4006000: "Burkholderia pseudomallei", 632: "Yersinia pestis",
         1280: "Testus collisus", 29459: "Brucella melitensis",
         83334: "Escherichia coli O157:H7", 28901: "Salmonella enterica",
         900001: "Testus rarus", 4007000: "Testus_B graftus",
         1234567: "Testus commensalis"}

READS = {
    "barcode01": {263: 900, 4005020: 40, 4006000: 30, 900001: 20,
                  4007000: 30, 1234567: 300, 29459: 25},
    "barcode02": {263: 60, 4005020: 600, 1234567: 20, 1280: 15, 83334: 30},
    "barcode03": {4006000: 25, 632: 50, 28901: 60},
    "barcode04": {263: 6},
}

#: In barcode01, 100 of F. tularensis's 900 reads sit on a subspecies, so
#: the species row's direct reads (800) differ from its cumulative reads.
SUBSPECIES = {"barcode01": (263, 119857,
                            "Francisella tularensis subsp. holarctica", 100)}

CONFIG_EXTRA = {"visualization_only": True,
                "negative_control_samples": ["barcode04"],
                "min_reads_for_validation": 10}


def _blast(taxid, species, reads, hits, identity, status):
    return {"taxid": taxid, "species": species, "validation_method": "blast",
            "kraken_reads": reads, "extracted_reads": reads,
            "blast_hits": hits, "hit_rate": round(hits / reads, 2),
            "avg_identity": identity, "avg_coverage": 50.0,
            "validation_status": status}


def _write_tree(root):
    kraken = root / "kraken2"
    kraken.mkdir(parents=True)
    settled = time.time() - 300
    for sample, counts in READS.items():
        total = sum(counts.values()) + 1000
        lines = [f"{100 * 1000 / total:6.2f}\t1000\t1000\tU\t0\tunclassified",
                 f"{100 * (total - 1000) / total:6.2f}\t{total - 1000}\t0\t"
                 f"R\t1\troot"]
        sub = SUBSPECIES.get(sample)
        for t, n in counts.items():
            direct = n - sub[3] if sub and sub[0] == t else n
            lines.append(f"{100 * n / total:6.2f}\t{n}\t{direct}\tS\t{t}\t"
                         f"    {NAMES[t]}")
            if sub and sub[0] == t:
                lines.append(f"{100 * sub[3] / total:6.2f}\t{sub[3]}\t"
                             f"{sub[3]}\tS1\t{sub[1]}\t      {sub[2]}")
        report = kraken / f"{sample}.kraken2.report.txt"
        report.write_text("\n".join(lines) + "\n")
        os.utime(report, (settled, settled))
    validation = root / "validation"
    validation.mkdir()
    results = {
        "barcode01": {"263": _blast(263, "Francisella tularensis", 900, 850,
                                    97.5, "confirmed")},
        "barcode02": {"1392": _blast(1392, "Bacillus anthracis", 600, 580,
                                     98.0, "confirmed")},
    }
    aggregate = validation / "validation_results.json"
    aggregate.write_text(json.dumps({
        "pipeline_version": "1.1.0", "validation_method": "blast",
        "timestamp": "2026-11-27T12:00:00+00:00",
        "thresholds": {"hit_rate": 0.5, "identity": 90.0},
        "results": results}))
    os.utime(aggregate, (settled, settled))
    for directory in (kraken, validation, root):
        os.utime(directory, (settled, settled))


def _clear():
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager)
    clear_all_loader_caches()
    invalidate_sample_cache()
    organisms_memo._memo.clear()
    dashboard_helpers._pathogen_check_memo.clear()
    reset_watchlist_manager()


@pytest.fixture
def tree(monkeypatch, tmp_path):
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.watchlist.watchlist_manager import (
        WatchlistManager, get_watchlist_manager)

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    monkeypatch.setattr(WatchlistManager, "_save_toggle_state",
                        lambda self: None)
    # The loaded database's profile as the alert path reads it: an NCBI
    # database (the GTDB tests below set it to False).
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile.loaded_database_taxids_are_ncbi",
        lambda: True)
    _clear()
    manager = get_watchlist_manager()
    manager._entries.clear()
    manager._name_index.clear()
    for entry in ENTRIES:
        manager.add_custom_entry(dict(entry, enabled=True))
    manager._loaded = True
    results = tmp_path / "results"
    _write_tree(results)
    yield results
    _clear()


def _config(tree):
    return {"results_output_directory": str(tree), **CONFIG_EXTRA}


def _panel(tree):
    """The alert panel as the hub computes it: the verdict, then the panel
    from the verdict's own hits."""
    from nanometa_live.core.utils.sample_detector import get_available_samples
    from nanometa_live.viewmodels.alerts import gather_alert_panel
    from nanometa_live.viewmodels.verdict import gather_verdict
    config = _config(tree)
    samples = get_available_samples(str(tree))
    result = gather_verdict(config=config,
                            status={"running": False, "completed": True},
                            dir_seen=True, validation_has_results=True,
                            available_samples=samples)
    assert result.descriptor.state == "ACTION_REQUIRED"
    return gather_alert_panel(result, config, samples)


def _report(tree, taxid, sample=None, panel=None, opened_from="alert"):
    """The report as an alert card opens it (by default)."""
    from nanometa_live.viewmodels import pathogen_report
    if panel is None:
        panel = _panel(tree)
    with patch.object(pathogen_report.time, "time", lambda: FIXED_NOW):
        return pathogen_report.gather_pathogen_report(
            config=_config(tree), main_dir=str(tree), taxid=taxid,
            sample=sample, snapshot_alerts=panel, opened_from=opened_from)


def _row_report(tree, taxid, sample=None, panel=None):
    """The report as a card of the Organisms page opens it."""
    return _report(tree, taxid, sample, panel, opened_from="organism")


# --------------------------------------------------------------------------- #
# The oracle: Dash's handle_view_report
# --------------------------------------------------------------------------- #

class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.fromtimestamp(FIXED_NOW)


def _dash_outputs(tree, taxid, sample, source="pathogen-view-report"):
    from nanometa_live.app.tabs import dashboard_tab
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    app = make_callback_app(dashboard_tab.register_dashboard_callbacks)
    fn = get_callback_fn(app, "pathogen-report-modal",
                         input_contains="pathogen-view-report")
    from nanometa_live.viewmodels import pathogen_report
    click = MagicMock(triggered_id={"type": source, "taxid": taxid},
                      triggered=[{"value": 1}])
    # The dialog renders the report view, built on the view's clock.
    clock = MagicMock(time=lambda: FIXED_NOW)
    with patch.object(dashboard_tab, "ctx", click), \
            patch.object(pathogen_report, "time", clock):
        out = fn([1], [], None, None, False, {}, _config(tree), sample)
    assert len(out) == 17 and out[0] is True
    return out


def _links(components):
    """(label, href) of every link; the references output is a list."""
    if not isinstance(components, (list, tuple)):
        components = [components] if components else []
    return [(_all_text(a).strip(), a.href) for c in components
            for a in _walk(c) if getattr(a, "href", None)]


def _meta_rows(component):
    """{label: value} of the detection-details block."""
    if not component:
        return {}
    rows = {}
    for row in component.children:
        label, value = row.children
        rows[label.children.rstrip(": ")] = _all_text(value)
    return rows


def _dash_texts(out):
    """What the Dash dialog shows, field by field."""
    banner = out[14]
    return {
        "name": out[1], "common_name": out[2], "annotation": out[3],
        "category": out[4], "bsl": out[5], "reads": out[6],
        "abundance": out[7], "read_support": out[8], "taxid": out[9],
        "action": out[10], "action_level": out[11], "notes": out[12],
        "references": _links(out[13]),
        "banner": _all_text(banner).strip(),
        "banner_class": banner.className,
        "meta": _meta_rows(out[15]),
    }


#: The dialog's colour of each tone (parity row DASH-68: Dash coloured the
#: dialog by the threat level until it rendered the view).
_TONE_COLOUR = {"alarm": "danger", "warning": "warning",
                "neutral": "secondary"}


def _view_texts(report):
    """The same fields, from the view, as a Dash renderer would state them
    (the time labelled "Report generated", parity row DASH-28)."""
    meta = {"Report generated": report.generated_at_text}
    if report.taxid_validation_label is not None:
        meta["Name check"] = report.taxid_validation_label
    if report.detected_in_text is not None:
        meta["Detected in"] = report.detected_in_text
        meta["Across samples"] = report.across_samples_text
    if report.lineage_text is not None:
        meta["Lineage"] = report.lineage_text
    elif report.gtdb_lineage_text is not None:
        meta["GTDB lineage"] = report.gtdb_lineage_text
    if report.state == "error":
        meta = {}
    banner = (f"{report.threat_label} {report.threat_meaning}"
              if report.threat_meaning else report.threat_label)
    colour = _TONE_COLOUR[report.tone]
    banner_class = f"alert alert-{colour} text-center py-2" + (
        " mb-0" if report.state == "pathogen" else "")
    return {
        "name": report.name, "common_name": report.common_name,
        "annotation": report.annotation, "category": report.category,
        "bsl": report.bsl,
        "reads": "N/A" if report.reads is None else f"{report.reads:,}",
        "abundance": report.abundance_text,
        "read_support": report.read_support_label,
        "taxid": str(report.shown_taxid), "action": report.action,
        "action_level": colour, "notes": " ".join(report.notes),
        "references": [(r.label, r.url) for r in report.references],
        "banner": banner, "banner_class": banner_class, "meta": meta,
    }


#: case -> (taxid, sample, the Dash control that opens it, watched). Dash's
#: two controls are the alert card's View Report ("pathogen-view-report",
#: opened_from "alert") and the Organisms card's Details
#: ("organism-view-report", opened_from "organism").
ORACLE_CASES = {
    # A watched detection on an NCBI node, aggregate and one barcode.
    "watched_aggregate": (263, None, "pathogen-view-report", True),
    "watched_all_samples": (263, "All Samples", "pathogen-view-report", True),
    "watched_one_barcode": (263, "barcode02", "pathogen-view-report", True),
    "watched_with_subspecies": (263, "barcode01", "pathogen-view-report",
                                True),
    # The subspecies itself, a row of the Organisms page (rank S1).
    "subspecies_row": (119857, "barcode01", "organism-view-report", False),
    # A grafted organism opened from its alert card (NCBI taxid).
    "grafted_from_card": (1392, None, "pathogen-view-report", True),
    # Two entries on one database node: the card's entry (B. pseudomallei,
    # ambiguous with B. mallei) and the other entry, which has no card.
    "shared_node_card": (28450, None, "pathogen-view-report", True),
    "shared_node_other_entry": (13373, None, "pathogen-view-report", True),
    # A watched entry below its threshold (no card).
    "below_threshold": (900001, "barcode01", "organism-view-report", True),
    # An organism on no watchlist, from the Organisms page.
    "unwatched": (1234567, "barcode01", "organism-view-report", False),
    "unwatched_aggregate": (1234567, None, "organism-view-report", False),
    # An organism on no watchlist at a taxid the built-in list carries
    # (1280, Staphylococcus aureus) on an NCBI database: the built-in record.
    "unwatched_on_a_builtin_taxid": (1280, "barcode02",
                                     "organism-view-report", False),
}

_OPENED_FROM = {"pathogen-view-report": "alert",
                "organism-view-report": "organism"}

#: The fields a watched entry decides (``test_the_watched_entry_decides_its_
#: record``); Dash took them from the built-in record, a recorded difference.
RECORD_FIELDS = ("category", "bsl", "action", "action_level", "notes",
                 "banner", "banner_class")


def _without(texts, keys):
    return {k: v for k, v in texts.items() if k not in keys}


@pytest.mark.parametrize("case", sorted(ORACLE_CASES))
def test_the_report_states_what_the_dash_dialog_states(tree, case):
    taxid, sample, source, watched = ORACLE_CASES[case]
    dash = _dash_texts(_dash_outputs(tree, taxid, sample, source))
    report = _report(tree, taxid, sample, opened_from=_OPENED_FROM[source])
    assert report is not None
    view = _view_texts(report)
    if watched:
        view, dash = _without(view, RECORD_FIELDS), _without(dash,
                                                             RECORD_FIELDS)
    assert view == dash


def test_the_negative_control_is_in_the_breakdown_and_marked(tree):
    report = _report(tree, 263)
    assert [(s.name, s.reads, s.negative_control) for s in report.samples] \
        == [("barcode01", 900, False), ("barcode02", 60, False),
            ("barcode04", 6, True)]
    assert report.samples_total_reads == 966
    assert report.across_samples_text == "966 reads in 3 samples"
    dash = _dash_texts(_dash_outputs(tree, 263, None))
    assert "barcode04 (6 reads)" in dash["meta"]["Detected in"]


def test_a_failed_build_is_the_dash_error_report(tree):
    from nanometa_live.viewmodels import pathogen_report
    with patch.object(pathogen_report, "_build_report",
                      side_effect=RuntimeError("boom")):
        dash = _dash_texts(_dash_outputs(tree, 263, None))
    with patch.object(pathogen_report, "_build_report",
                      side_effect=RuntimeError("boom")):
        report = _report(tree, 263)
    assert report.state == "error"
    assert _view_texts(report) == dash
    assert report.notes == (
        "The full pathogen report could not be built: boom",)


def test_more_than_five_samples_are_summarised_as_dash_does(tree):
    from nanometa_live.viewmodels.pathogen_report import _sample_texts
    from nanometa_live.viewmodels.pathogen_report import ReportSample
    samples = tuple(ReportSample(name=f"barcode{i:02d}",
                                 display_name=f"barcode{i:02d}",
                                 reads=100 - i, negative_control=False)
                    for i in range(1, 8))
    detected, across, total = _sample_texts(samples)
    # The words of Dash's earlier builder (build_detection_meta, removed).
    assert detected == ("barcode01 (99 reads), barcode02 (98 reads), "
                        "barcode03 (97 reads), barcode04 (96 reads), "
                        "barcode05 (95 reads), +2 more")
    assert across == "672 reads in 7 samples"
    assert total == sum(s.reads for s in samples)
    assert _sample_texts(()) == (None, None, 0)


# --------------------------------------------------------------------------- #
# Review Focus 1: the dialog and the alert card agree
# --------------------------------------------------------------------------- #

def _watched_row_taxids(tree, sample=None):
    """The taxids the Organisms page's watched cards open the dialog with."""
    from nanometa_live.viewmodels.organisms import gather_organisms
    view = gather_organisms(config=_config(tree), sample=sample,
                            main_dir=str(tree))
    return {row.ncbi_taxid: row.taxid for row in view.watched}


def _tier(detection):
    from nanometa_live.viewmodels.alerts import _tier as card_tier
    return card_tier(detection)


def _card_facts(card):
    from nanometa_live.viewmodels.alerts import validation_badge_text
    badge = validation_badge_text(card.validation)
    return {
        "reads": card.reads,
        "samples": [(s.sample, s.reads, s.is_negative_control)
                    for s in card.samples],
        "read_support": card.confidence,
        "validation": (badge,) if badge else (),
        "tier": card.tier,
    }


def _report_facts(report, tier):
    return {
        "reads": report.reads,
        "samples": [(s.name, s.reads, s.negative_control)
                    for s in report.samples],
        "read_support": (report.read_support_label.upper()
                         if tier in ("critical", "high") else None),
        "validation": report.validation,
        "tier": _tier({"threat_level": report.threat_level}),
    }


def test_report_and_alert_card_agree(tree):
    panel = _panel(tree)
    by_name = {c.name: c for c in panel.cards}
    assert {"Francisella tularensis", "Bacillus anthracis",
            "Yersinia pestis"} <= set(by_name)
    # What the tree was built to exercise is there: a validated card, a
    # grafted card, a negative control and a detection in one barcode.
    assert by_name["Francisella tularensis"].validation["status"] == \
        "confirmed"
    assert by_name["Bacillus anthracis"].attribution_taxid == 4005020
    assert [s.sample for s in by_name["Yersinia pestis"].samples] == [
        "barcode03"]
    organisms_taxids = _watched_row_taxids(tree)
    from nanometa_live.viewmodels.alerts import card_by_report_key
    for card in panel.cards:
        expected = _card_facts(card)
        # Opened from the alert card, by the number its control sends (its
        # report_key, which differs from card.taxid for the grafted and the
        # shared-node cards); the click is matched to this card.
        assert card.report_key is not None, card.name
        assert card_by_report_key(panel, card.report_key) is card, card.name
        from_card = _report(tree, card.report_key, None, panel)
        assert _report_facts(from_card, card.tier) == expected, card.name
        # Opened from the Organisms page's watched card, which carries the
        # database taxid.
        from_organisms = _row_report(tree, organisms_taxids[card.taxid],
                                     None, panel)
        assert _report_facts(from_organisms, card.tier) == expected, \
            card.name
        assert from_organisms.name == from_card.name
        assert from_organisms.references == from_card.references
    # A detection in one barcode, opened with that barcode selected.
    card = by_name["Yersinia pestis"]
    one = _report(tree, card.report_key, "barcode03", panel)
    assert _report_facts(one, card.tier) == _card_facts(card)


@pytest.mark.parametrize("node,ncbi", [(4005020, 1392), (4007000, 900002)])
def test_the_organisms_opening_of_a_grafted_organism_is_the_entrys_report(
        tree, node, ncbi):
    """Dash's dialog opened by a grafted node without a taxid mapping kept
    the node as the NCBI taxid: it stated "Taxonomy ID 4005020" and linked
    NCBI Taxonomy to record 4005020, which is not B. anthracis. The view
    reports the node's entry, with a card (B. anthracis) and without one
    (Testus graftus, below its threshold), and Dash's dialog renders it."""
    dash = _dash_texts(_dash_outputs(tree, node, None,
                                     "organism-view-report"))
    report = _row_report(tree, node)
    assert dash == _view_texts(report)
    assert (report.taxid, report.ncbi_taxid, report.shown_taxid) == (
        node, ncbi, ncbi)
    assert _view_texts(report) == _view_texts(_report(tree, ncbi))


def test_the_organisms_opening_of_a_shared_node_is_the_cards_entry(tree):
    """B. mallei and B. pseudomallei share database node 4006000, and the
    matcher's card is B. pseudomallei's (ambiguous with B. mallei). Both
    watched cards on the Organisms page carry 4006000; Dash's dialog opened
    the first entry with that database taxid (B. mallei, NCBI 13373); the
    view, which Dash's dialog renders, the card's entry."""
    dash = _dash_texts(_dash_outputs(tree, 4006000, None,
                                     "organism-view-report"))
    report = _row_report(tree, 4006000)
    assert dash == _view_texts(report)
    assert (report.ncbi_taxid, report.shown_taxid) == (28450, 28450)
    assert _view_texts(report) == _view_texts(_report(tree, 28450))


# --------------------------------------------------------------------------- #
# References, time, the name check, the gate
# --------------------------------------------------------------------------- #

def test_references_never_link_a_wrong_record(tree):
    from nanometa_live.core.taxonomy.pseudo_taxid import PSEUDO_TAXID_BASE
    from nanometa_live.viewmodels.pathogen_report import (
        SELECT_AGENTS_URL, reference_links)

    def urls(links):
        return {link.label: link.url for link in links}

    ncbi = "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={}"
    assert urls(reference_links(1392)) == {
        "NCBI Taxonomy": ncbi.format(1392),
        "Select Agents (FSAP)": SELECT_AGENTS_URL}
    # A pseudo-taxid names no NCBI record; nothing at all names none.
    assert urls(reference_links(PSEUDO_TAXID_BASE + 7)) == {
        "Select Agents (FSAP)": SELECT_AGENTS_URL}
    assert urls(reference_links(None)) == {
        "Select Agents (FSAP)": SELECT_AGENTS_URL}
    # A resolved link is used verbatim; GTDB only when resolved.
    assert urls(reference_links(PSEUDO_TAXID_BASE + 7,
                                ncbi_link="https://example.org/n/1",
                                gtdb_link="https://example.org/g/1")) == {
        "NCBI Taxonomy": "https://example.org/n/1",
        "GTDB": "https://example.org/g/1",
        "Select Agents (FSAP)": SELECT_AGENTS_URL}
    assert SELECT_AGENTS_URL == "https://www.selectagents.gov/sat/list.htm"
    # On the tree: the grafted organism links its entry's NCBI record and the
    # GTDB link the entry resolved, from either opening; an unwatched GTDB
    # name is never turned into a GTDB link.
    for report in (_report(tree, 1392), _row_report(tree, 4005020)):
        assert urls(report.references) == {
            "NCBI Taxonomy": ncbi.format(1392),
            "GTDB": ENTRIES[1]["gtdb_link"],
            "Select Agents (FSAP)": SELECT_AGENTS_URL}
    unwatched = urls(_row_report(tree, 1234567, "barcode01").references)
    assert "GTDB" not in unwatched
    for taxid, sample, opened in ((263, None, "alert"), (1392, None, "alert"),
                                  (1234567, "barcode01", "organism"),
                                  (900001, "barcode01", "alert")):
        for link in _report(tree, taxid, sample,
                            opened_from=opened).references:
            assert "cdc.gov" not in link.url and "niosh" not in link.url


def test_generated_at_is_labelled_as_such(tree):
    """The time is the moment the report was generated, not a detection
    time: two reports of unchanged data carry the two clock times."""
    from nanometa_live.viewmodels import pathogen_report
    first = _report(tree, 263)
    assert first.generated_at == FIXED_NOW
    assert first.generated_at_text == datetime.fromtimestamp(
        FIXED_NOW).strftime("%Y-%m-%d %H:%M")
    with patch.object(pathogen_report.time, "time",
                      lambda: FIXED_NOW + 3600):
        later = pathogen_report.gather_pathogen_report(
            config=_config(tree), main_dir=str(tree), taxid=263,
            sample=None, snapshot_alerts=_panel(tree), opened_from="alert")
    assert later.generated_at == FIXED_NOW + 3600
    names = {f.name for f in fields(first)}
    assert not names & {"detected_at", "reported_at", "reported"}


def test_taxid_validation_is_labelled_taxonomy_id(tree):
    """The watchlist's ``validated`` flag records a name lookup in NCBI or
    GTDB; its words never claim a confirmation of the detection, and the
    BLAST/minimap2 result is a field of its own."""
    validated = _report(tree, 263)
    assert validated.taxid_validation_label == \
        "Name found in NCBI/GTDB (2026-08-19)"
    assert _report(tree, 632).taxid_validation_label == "Not looked up"
    assert _row_report(tree, 1234567,
                       "barcode01").taxid_validation_label is None
    for report in (validated, _report(tree, 632)):
        label = report.taxid_validation_label.lower()
        for word in ("validated", "confirmed", "blast", "minimap2"):
            assert word not in label
    assert validated.validation[0].label.startswith("Validated")


def test_unknown_taxid_is_none(tree):
    panel = _panel(tree)
    for opened in ("alert", "organism"):
        for taxid in (999999, 0, 1, -5):
            assert _report(tree, taxid, None, panel, opened) is None, taxid
    # An organism on no watchlist is opened only from a sample's Organisms
    # page that shows it, never from an alert card.
    assert _row_report(tree, 1234567, "barcode01", panel) is not None
    assert _row_report(tree, 1234567, "barcode03", panel) is None
    assert _report(tree, 1234567, "barcode01", panel) is None
    # A watched entry: from an alert card whatever the sample shows; from
    # the Organisms page through its watched card, shown in every sample.
    assert _report(tree, 900001, "barcode03", panel) is not None
    assert _row_report(tree, 900001, "barcode03", panel) is not None


def test_the_report_is_json_safe(tree):
    for taxid, sample, opened in ((263, None, "alert"),
                                  (1234567, "barcode01", "organism")):
        data = asdict(_report(tree, taxid, sample, opened_from=opened))
        json.dumps(data, allow_nan=False)   # raises on anything not JSON


# --------------------------------------------------------------------------- #
# An NCBI link only where the taxid is an NCBI taxid
# --------------------------------------------------------------------------- #

NCBI_URL = "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={}"


def _gtdb_database(monkeypatch):
    """The loaded database's profile says its taxids are not NCBI's."""
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile.loaded_database_taxids_are_ncbi",
        lambda: False)


def _labels(report):
    return {link.label: link.url for link in report.references}


def test_an_unwatched_organism_on_a_gtdb_database_has_no_ncbi_link(
        tree, monkeypatch):
    """On a database whose taxids are not NCBI's, a report taxid names no
    NCBI record (on the GTDB test database 1234567 is whatever GTDB was
    numbered there); the button would open an unrelated organism."""
    _gtdb_database(monkeypatch)
    for sample in ("barcode01", None):
        links = _labels(_row_report(tree, 1234567, sample))
        assert "NCBI Taxonomy" not in links, sample
        assert links["Select Agents (FSAP)"]


def test_an_unwatched_organism_on_an_ncbi_database_keeps_its_ncbi_link(tree):
    links = _labels(_row_report(tree, 1234567, "barcode01"))
    assert links["NCBI Taxonomy"] == NCBI_URL.format(1234567)


def test_a_watched_entry_keeps_its_resolved_links_on_a_gtdb_database(
        tree, monkeypatch):
    """A watched entry's NCBI taxid is the entry's own, not a report
    taxid, so its links stand whatever the database's numbering."""
    _gtdb_database(monkeypatch)
    # The alert card carries its report key, the grafted node (on this
    # database 1392 from an alert names no card and opens nothing).
    for report in (_report(tree, 4005020), _row_report(tree, 4005020)):
        assert _labels(report) == {
            "NCBI Taxonomy": NCBI_URL.format(1392),
            "GTDB": ENTRIES[1]["gtdb_link"],
            "Select Agents (FSAP)": "https://www.selectagents.gov/sat/list.htm"}
    assert _labels(_report(tree, 263))["NCBI Taxonomy"] == NCBI_URL.format(263)


@pytest.mark.parametrize("profile,expected", [
    ({"taxids_are_ncbi": True}, True),
    ({"taxids_are_ncbi": False}, False),
    (None, False),
])
def test_the_profile_is_read_from_the_loaded_database(monkeypatch, profile,
                                                      expected):
    """``taxids_are_ncbi`` reads ``DatabaseProfile.taxids_are_ncbi`` of the
    loaded mapping collection; with no collection loaded it cannot be
    established, which reads as not NCBI."""
    from types import SimpleNamespace
    from nanometa_live.core.taxonomy.database_profile import DatabaseProfile
    from nanometa_live.viewmodels import pathogen_report_opening
    collection = (None if profile is None else
                  SimpleNamespace(mappings={},
                                  profile=DatabaseProfile(**profile)))
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)
    assert pathogen_report_opening.taxids_are_ncbi() is expected


# --------------------------------------------------------------------------- #
# The built-in record only for an NCBI taxid
# --------------------------------------------------------------------------- #

def test_on_a_gtdb_database_a_report_taxid_opens_no_builtin_record(
        tree, monkeypatch):
    """Report row 1280 on a GTDB database is whatever GTDB numbered 1280
    (here "Testus collisus"), not Staphylococcus aureus; the dialog said
    "Staphylococcus aureus", HIGH THREAT LEVEL, with its action."""
    _gtdb_database(monkeypatch)
    for sample in ("barcode02", None):
        report = _row_report(tree, 1280, sample)
        assert report.state == "not_watched", sample
        assert report.name == "Testus collisus"
        assert report.threat_level is None
        dash = _dash_texts(_dash_outputs(tree, 1280, sample,
                                         "organism-view-report"))
        # Dash's dialog takes the same record now; its NCBI link to 1280 is
        # the one the view no longer shows on this database (see above).
        assert dash["name"] == "Testus collisus"
        assert "NCBI Taxonomy" not in _labels(report)
        view = _view_texts(report)
        assert {k: v for k, v in view.items() if k != "references"} == {
            k: v for k, v in dash.items() if k != "references"}


def test_on_an_ncbi_database_a_report_taxid_opens_its_builtin_record(tree):
    report = _row_report(tree, 1280, "barcode02")
    assert (report.state, report.name, report.threat_level) == (
        "pathogen", "Staphylococcus aureus", "high")


@pytest.mark.parametrize("ncbi", [True, False])
def test_a_watched_entry_keeps_its_builtin_record_on_any_database(
        tree, monkeypatch, ncbi):
    """A watched entry's taxid is the entry's own NCBI taxid, whatever the
    database's numbering: 263 and 1392 take the built-in record's name and
    biosafety level from their cards and from the Organisms page (the
    entry, which states neither, decides the rest)."""
    if not ncbi:
        _gtdb_database(monkeypatch)
    # B. anthracis's alert card carries its report key, the grafted node.
    for report, name in ((_report(tree, 263), "Francisella tularensis"),
                         (_report(tree, 4005020), "Bacillus anthracis"),
                         (_row_report(tree, 4005020), "Bacillus anthracis")):
        assert (report.state, report.name, report.bsl) == (
            "pathogen", name, "BSL-3"), (ncbi, report.taxid)


# --------------------------------------------------------------------------- #
# Fix round 1: where the report was opened from; the entry decides its tier
# --------------------------------------------------------------------------- #

@pytest.fixture
def collision_tree(monkeypatch, request):
    """The tree on a GTDB database whose row 1392 is an unrelated organism
    ("Gtdbus otherus", 40 reads in barcode03): GTDB numbers its taxa from
    1, so small NCBI taxids collide with its own."""
    reads = {sample: dict(counts) for sample, counts in READS.items()}
    reads["barcode03"][1392] = 40
    monkeypatch.setitem(globals(), "READS", reads)
    monkeypatch.setitem(globals(), "NAMES", {**NAMES, 1392: "Gtdbus otherus"})
    tree = request.getfixturevalue("tree")
    _gtdb_database(monkeypatch)     # after the tree, which sets NCBI
    return tree


def test_on_a_gtdb_database_a_row_at_a_watched_ncbi_taxid_is_its_own(
        collision_tree):
    """Dash's dialog and the first view opened row 1392 as Bacillus
    anthracis (CRITICAL, B. anthracis's samples, NCBI record 1392) with the
    row's 40 reads. A row's taxid is a database taxid; Dash's dialog
    renders the view."""
    dash = _dash_texts(_dash_outputs(collision_tree, 1392, "barcode03",
                                     "organism-view-report"))
    report = _row_report(collision_tree, 1392, "barcode03")
    assert dash["name"] == "Gtdbus otherus"
    assert (report.state, report.name, report.reads, report.threat_level) \
        == ("not_watched", "Gtdbus otherus", 40, None)
    assert [(s.name, s.reads) for s in report.samples] == [("barcode03", 40)]
    assert "NCBI Taxonomy" not in _labels(report)


def test_on_an_ncbi_database_a_row_at_a_watched_ncbi_taxid_is_the_entry(
        collision_tree, monkeypatch):
    """Where the profile says taxids are NCBI's, row 1392 is B. anthracis:
    the entry's record with the row's own reads."""
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile.loaded_database_taxids_are_ncbi",
        lambda: True)
    report = _row_report(collision_tree, 1392, "barcode03")
    assert (report.state, report.name, report.reads) == (
        "pathogen", "Bacillus anthracis", 40)


def test_the_card_and_its_dialog_agree_beside_a_colliding_row(collision_tree):
    """The first view read the reads by the NCBI taxid before the database
    taxid: the card said 640 reads and its dialog 40, the colliding row's,
    beside the card's samples."""
    panel = _panel(collision_tree)
    card = next(c for c in panel.cards if c.taxid == 1392)
    assert (card.reads, card.attribution_taxid) == (640, 4005020)
    for report in (_report(collision_tree, card.report_key, None, panel),
                   _row_report(collision_tree, 4005020, None, panel)):
        assert _report_facts(report, card.tier) == _card_facts(card)
        assert report.abundance_text != "0.7%"


#: NCBI taxid -> the shipped watchlist's tier and the built-in record's
#: (before this round the dialog showed the built-in one).
TIER_CASES = {
    28450: ("critical", "high"),     # Burkholderia pseudomallei
    83334: ("critical", "high"),     # Escherichia coli O157:H7
    29459: ("critical", "high"),     # Brucella melitensis
    28901: ("high", "moderate"),     # Salmonella enterica
    13373: ("critical", "high"),     # Burkholderia mallei (no card)
    1392: ("high", "critical"),      # Bacillus anthracis
}


@pytest.mark.parametrize("ncbi", sorted(TIER_CASES))
def test_the_watched_entry_decides_its_record(tree, ncbi):
    from nanometa_live.core.config.threat_levels import threat_level_info
    from nanometa_live.core.utils.pathogen_database import (
        get_pathogen_by_taxid)
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager)
    entry_level, builtin_level = TIER_CASES[ncbi]
    builtin = get_pathogen_by_taxid(ncbi)
    assert builtin.threat_level.value == builtin_level
    entry = next(e for e in get_watchlist_manager().get_active_entries()
                 .values() if e.taxid == ncbi)
    report = _report(tree, ncbi)
    info = threat_level_info(entry_level)
    assert (report.threat_level, report.threat_label, report.action_level) \
        == (entry_level, f"{info['alias']} THREAT LEVEL", info["bootstrap"])
    assert report.action == entry.action_required
    stated_bsl = entry.bsl_level.value if entry.bsl_level else None
    assert report.bsl == f"BSL-{stated_bsl or builtin.bsl.value}"
    assert report.category == (entry.category or builtin.category)
    assert report.notes == ((entry.notes or builtin.notes),)
    card = next((c for c in _panel(tree).cards if c.taxid == ncbi), None)
    if card is not None:
        assert card.tier == _tier({"threat_level": entry_level})


def test_an_entry_that_states_its_record_overrides_the_builtin(tree):
    report = _report(tree, 83334)
    assert (report.bsl, report.category, report.notes, report.action) == (
        "BSL-3", "Foodborne", ("The entry's own note.",),
        "The entry's own action.")
    assert report.name == "Escherichia coli O157:H7"


def test_the_alert_gate_reads_no_loader(tree):
    from unittest.mock import Mock
    from nanometa_live.viewmodels import pathogen_report
    panel = _panel(tree)
    refuse = Mock(side_effect=AssertionError("a loader was called"))
    with patch.object(pathogen_report, "gather_organisms", refuse), \
            patch.object(pathogen_report, "load_kraken_data", refuse):
        assert _report(tree, 999999, None, panel) is None
        assert _report(tree, 1234567, "barcode01", panel) is None
    refuse.assert_not_called()


def test_a_gate_that_raises_is_the_error_state(tree):
    from nanometa_live.viewmodels import pathogen_report
    with patch.object(pathogen_report, "gather_organisms",
                      side_effect=RuntimeError("boom")):
        report = _row_report(tree, 1234567, "barcode01")
    assert report.state == "error"
    assert report.notes == (
        "The full pathogen report could not be built: boom",)


def test_a_percentage_that_is_not_a_number_is_not_stated(tree):
    import pandas as pd
    from nanometa_live.viewmodels import pathogen_report
    frame = pd.DataFrame({"taxid": [263], "cumul_reads": [966],
                          "reads": [866], "%": [float("nan")],
                          "name": ["Francisella tularensis"], "rank": ["S"]})
    with patch.object(pathogen_report, "load_kraken_data",
                      return_value=frame):
        report = _report(tree, 263)
    assert (report.reads, report.abundance, report.abundance_text) == (
        966, None, "N/A")
    json.dumps(asdict(report), allow_nan=False)


def test_opened_from_is_required_and_checked(tree):
    from nanometa_live.viewmodels import pathogen_report
    common = dict(config=_config(tree), main_dir=str(tree), taxid=263,
                  sample=None, snapshot_alerts=_panel(tree))
    with pytest.raises(TypeError):
        pathogen_report.gather_pathogen_report(**common)
    with pytest.raises(ValueError):
        pathogen_report.gather_pathogen_report(**common, opened_from="card")


def test_the_dialogs_action_is_the_alert_cards(tree):
    """The alert card states the entry's action (its default when the entry
    states none), as Dash's card does; the dialog states the same text
    rather than the built-in record's."""
    panel = _panel(tree)
    cards = [c for c in panel.cards if c.recommendation is not None]
    assert any(c.taxid == 263 for c in cards)   # F. tularensis: no action
    for card in cards:
        assert _report(tree, card.taxid, None, panel).action == \
            card.recommendation, card.name


# --------------------------------------------------------------------------- #
# Before review (Task 10): the dialog's tone is decided here
# --------------------------------------------------------------------------- #

def _watched_key(tree, name):
    """The entry key a watched card of the all-samples Organisms view carries."""
    from nanometa_live.viewmodels.organisms import gather_organisms
    view = gather_organisms(config=_config(tree), sample=None,
                            main_dir=str(tree))
    return next(w.entry_key for w in view.watched if w.name == name)


@pytest.fixture
def tone_tree(monkeypatch, request):
    """The tree with a critical watched entry that has no reads anywhere
    (Orthoebolavirus zairense) and an unwatched organism whose NCBI taxid is
    a critical built-in pathogen record (Clostridium botulinum, 1491)."""
    reads = {sample: dict(counts) for sample, counts in READS.items()}
    reads["barcode02"][1491] = 30
    monkeypatch.setitem(globals(), "READS", reads)
    monkeypatch.setitem(globals(), "NAMES",
                        {**NAMES, 1491: "Clostridium botulinum"})
    monkeypatch.setitem(globals(), "ENTRIES", ENTRIES + [
        {"taxid": 3052462, "name": "Orthoebolavirus zairense",
         "threat_level": "critical", "alert_threshold": 10}])
    return request.getfixturevalue("tree")


def test_the_tone_is_alarm_only_for_a_watched_entry_at_its_threshold(tone_tree):
    """An entry with a card in the alert panel (detected at or above its
    alert threshold) is "alarm", from its card and from its watched card,
    in every sample (the detection is decided over all samples)."""
    tree = tone_tree
    for report in (_report(tree, 263), _report(tree, 263, "barcode03"),
                   _report(tree, _watched_key(tree, "Francisella tularensis"),
                           opened_from="watched"),
                   _row_report(tree, 4005020)):
        assert (report.state, report.tone) == ("pathogen", "alarm"), \
            report.name


def test_the_tone_is_warning_for_a_watched_entry_below_its_threshold(tone_tree):
    """Testus rarus: 20 reads, threshold 1000, no card."""
    tree = tone_tree
    for report in (_row_report(tree, 900001),
                   _report(tree, _watched_key(tree, "Testus rarus"),
                           opened_from="watched")):
        assert (report.state, report.reads, report.tone) == (
            "pathogen", 20, "warning")


def test_the_tone_is_neutral_where_nothing_watched_was_detected(tone_tree):
    """A critical entry with no reads, an unwatched organism with a critical
    built-in record, an unwatched organism and an error report: neutral,
    whatever the threat level."""
    tree = tone_tree
    absent = _report(tree, _watched_key(tree, "Orthoebolavirus zairense"),
                     opened_from="watched")
    assert (absent.state, absent.threat_level, absent.reads, absent.tone) \
        == ("pathogen", "critical", None, "neutral")
    builtin = _row_report(tree, 1491)
    assert (builtin.state, builtin.threat_level, builtin.tone) == (
        "pathogen", "critical", "neutral")
    plain = _row_report(tree, 1234567)
    assert (plain.state, plain.tone) == ("not_watched", "neutral")
    from nanometa_live.viewmodels.pathogen_report import error_report
    assert error_report(263, "boom").tone == "neutral"


def test_the_api_names_the_tones_the_view_decides():
    from typing import get_args

    from nanometa_live.api.models.dashboard import ReportTone
    from nanometa_live.viewmodels.pathogen_report import REPORT_TONES
    assert get_args(ReportTone) == REPORT_TONES


# --------------------------------------------------------------------------- #
# Fix round 1 (Task 10): alarm is a hit that puts the verdict in ACTION
# REQUIRED, read from the verdict's hits, not from the capped card list
# --------------------------------------------------------------------------- #

def test_an_entry_past_the_card_cap_reads_alarm_from_the_organisms_page(
        tree, monkeypatch):
    """With the panel capped at one card, B. anthracis (high, 640 reads,
    threshold 10) has no card but is one of the hits that put the verdict
    in ACTION REQUIRED."""
    monkeypatch.setattr(dashboard_helpers, "ALERT_PANEL_CARD_CAP", 1)
    panel = _panel(tree)
    assert len(panel.cards) == 1 and panel.overflow_count > 0
    assert all(c.taxid != 1392 for c in panel.cards)
    report = _row_report(tree, 4005020, panel=panel)
    assert (report.state, report.name, report.tone) == (
        "pathogen", "Bacillus anthracis", "alarm")


def test_a_card_without_an_attribution_key_opens_alarm_from_itself(tree):
    """A card whose attribution_taxid is None (a key an earlier card used,
    or no sample resolved) keeps its card: alarm, and the card's own
    validation."""
    from dataclasses import replace

    from nanometa_live.viewmodels.alerts import validation_badge_text
    panel = _panel(tree)
    card = next(c for c in panel.cards if c.taxid == 1392)
    keyless = replace(card, attribution_taxid=None)
    panel = replace(panel, cards=tuple(keyless if c is card else c
                                       for c in panel.cards))
    report = _report(tree, 1392, panel=panel)
    assert (report.state, report.tone) == ("pathogen", "alarm")
    assert report.validation == (validation_badge_text(card.validation),)


def test_a_card_with_no_watchlist_entry_reads_alarm(tree):
    """The manager no longer holds the entry the card was built for (it was
    disabled after the tick): the card still names a hit that put the
    verdict in ACTION REQUIRED."""
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager)
    panel = _panel(tree)
    assert any(c.taxid == 263 for c in panel.cards)
    manager = get_watchlist_manager()
    for key in [k for k, e in manager._entries.items() if e.taxid == 263]:
        del manager._entries[key]
    report = _report(tree, 263, panel=panel)
    assert report.tone == "alarm"


@pytest.fixture
def monitoring_tree(monkeypatch, request):
    """Testus graftus (moderate, 30 reads) with its threshold at 10: a hit
    above threshold at a tier that gives MONITORING, not ACTION REQUIRED."""
    entries = [dict(e, alert_threshold=10) if e["taxid"] == 900002 else e
               for e in ENTRIES]
    monkeypatch.setitem(globals(), "ENTRIES", entries)
    return request.getfixturevalue("tree")


def test_a_monitoring_tier_hit_above_its_threshold_reads_warning(
        monitoring_tree):
    tree = monitoring_tree
    panel = _panel(tree)
    card = next(c for c in panel.cards if c.taxid == 900002)
    assert card.tier == "watched"
    for report in (_report(tree, 900002, panel=panel),
                   _row_report(tree, 4007000, panel=panel)):
        assert (report.state, report.tone) == ("pathogen", "warning")


# --------------------------------------------------------------------------- #
# Moved from tests/test_report_modal_taxid_resolution.py when Dash's earlier
# dialog builder (build_report_payload) was removed: the view owns these.
# --------------------------------------------------------------------------- #

def test_reads_held_by_subspecies_are_counted(tree):
    """A species whose reads partly sit on a subspecies states its
    cumulative reads (900), never the direct ones (800); the earlier dialog
    said "0 sequences detected" for a species whose reads all sat below it
    (live test 2026-11-24)."""
    report = _report(tree, 263, "barcode01")
    assert report.reads == READS["barcode01"][263] == 900


@pytest.fixture
def pseudo_tree(monkeypatch, request):
    """A name-only entry: a pseudo NCBI taxid and its database node."""
    from nanometa_live.core.taxonomy.pseudo_taxid import PSEUDO_TAXID_BASE
    pseudo = PSEUDO_TAXID_BASE + 42
    monkeypatch.setitem(globals(), "ENTRIES", ENTRIES + [
        {"taxid": pseudo, "name": "Testus nominatus",
         "threat_level": "critical", "alert_threshold": 10,
         "db_taxid": 4007187}])
    monkeypatch.setitem(globals(), "NAMES",
                        {**NAMES, 4007187: "Testus nominatus"})
    reads = {s: dict(c) for s, c in READS.items()}
    reads["barcode01"][4007187] = 100
    monkeypatch.setitem(globals(), "READS", reads)
    return request.getfixturevalue("tree"), pseudo


def test_a_name_only_entry_reads_through_its_database_taxid(pseudo_tree):
    """The field failure of 2026-08-19 (Bioshield on GTDB): the entry's
    taxid is not the report's, so the reads are those of its database
    node, opened by the card's report taxid or by the entry's own key."""
    tree, pseudo = pseudo_tree
    panel = _panel(tree)
    (card,) = [c for c in panel.cards if c.name == "Testus nominatus"]
    assert card.attribution_taxid == 4007187
    for number in (4007187, pseudo):
        report = _report(tree, number, panel=panel)
        assert (report.name, report.reads) == ("Testus nominatus", 100)
        assert [(s.name, s.reads) for s in report.samples] == [
            ("barcode01", 100)]


@pytest.fixture
def gtdb_lineage_tree(monkeypatch, request):
    """B. anthracis's entry states a GTDB taxonomy and no lineage."""
    entries = [dict(e, gtdb_taxonomy="d__Bacteria;p__Bacillota")
               if e["taxid"] == 1392 else e for e in ENTRIES]
    monkeypatch.setitem(globals(), "ENTRIES", entries)
    return request.getfixturevalue("tree")


def test_a_gtdb_taxonomy_is_the_lineage_without_one(gtdb_lineage_tree):
    """Moved from the earlier builder's tests: an entry without a lineage
    states its GTDB taxonomy, and one with a lineage states that."""
    tree = gtdb_lineage_tree
    report = _report(tree, 1392)
    assert (report.lineage_text, report.gtdb_lineage_text) == (
        None, "d__Bacteria;p__Bacillota")
    assert _report(tree, 263).gtdb_lineage_text is None
