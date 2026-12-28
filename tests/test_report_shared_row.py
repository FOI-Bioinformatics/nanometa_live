"""Watched organisms counted from one Kraken2 row are one detection.

On the air-gapped rig (2026-12-18) a database without Shigella nodes mapped
Shigella dysenteriae, S. flexneri, S. sonnei and E. coli O157:H7 to its one
Escherichia coli row. The Dashboard showed one alert, "Shigella dysenteriae
or ... or Escherichia coli O157:H7"; the exported report counted four
high-priority organisms from the same 28 reads ("6 high-priority organisms"
beside the Dashboard's "3 of 21 ... plus 1 moderate-risk").
"""

import json
import os
import re
import time

import pytest

from nanometa_live.core.export.report_generator import ReportGenerator
from nanometa_live.core.export.report_inputs import WatchlistInput
from nanometa_live.core.export.watchlist_screen import detection_counts
from nanometa_live.core.watchlist.watchlist_manager import (
    ThreatLevel, WatchlistEntry,
)

_KRAKEN = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t0\tR\t1\troot\n"
    " 18.00\t180\t180\tS\t1639\t  Listeria monocytogenes\n"
    "  2.80\t28\t28\tS\t562\t  Escherichia coli\n"
    " 19.10\t191\t191\tS\t1280\t  Staphylococcus aureus\n"
)


@pytest.fixture()
def results(tmp_path):
    base = tmp_path / "results"
    (base / "kraken2").mkdir(parents=True)
    report = base / "kraken2" / "barcode01.kraken2.report.txt"
    report.write_text(_KRAKEN)
    back = time.time() - 60
    os.utime(report, (back, back))
    return base


def _entry(name, taxid, level, db_taxid=None, threshold=5):
    return WatchlistEntry(taxid=taxid, name=name, threat_level=level,
                          enabled=True, alert_threshold=threshold,
                          db_taxid=db_taxid)


def _watchlist():
    entries = (
        _entry("Listeria monocytogenes", 1639, ThreatLevel.CRITICAL),
        _entry("Escherichia coli O157:H7", 83334, ThreatLevel.CRITICAL, 562),
        _entry("Shigella dysenteriae", 622, ThreatLevel.HIGH, 562),
        _entry("Shigella flexneri", 623, ThreatLevel.HIGH, 562),
        _entry("Staphylococcus aureus", 1280, ThreatLevel.MODERATE),
        _entry("Brucella melitensis", 29459, ThreatLevel.CRITICAL),
    )
    return WatchlistInput({e.taxid: e for e in entries}, None)


def _export(results, out):
    report = ReportGenerator(str(results), {"analysis_name": "t"}).generate(
        str(out), include_raw=False, watchlist=_watchlist())
    return (report.read_text(encoding="utf-8"),
            json.loads((report.parent / "summary.json").read_text()))


def _text(fragment):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))


def _banner(html):
    start = html.index("<!-- DECISION BANNER -->")
    return _text(html[start:html.index("<!-- SUMMARY METRICS -->")])


def _metric(html, label):
    at = html.index(f'<span class="metric-label">{label}</span>')
    values = re.findall(r'<span class="metric-value">([^<]*)</span>',
                        html[:at])
    return values[-1].strip()


def test_organisms_on_one_row_are_one_high_priority_detection(
        results, tmp_path):
    html, _ = _export(results, tmp_path / "out")
    banner = _banner(html)
    assert "ACTION REQUIRED - 2 high-priority organisms detected" in banner
    assert ("Escherichia coli O157:H7, Shigella dysenteriae and Shigella "
            "flexneri are counted from one database row (Escherichia coli, "
            "28 reads), which does not tell them apart; they are counted "
            "as one detection." in banner)


def test_the_detected_metric_counts_rows_not_entries(results, tmp_path):
    html, _ = _export(results, tmp_path / "out")
    assert _metric(html, "Watched Organisms Detected") == "3"


def test_each_row_of_a_shared_detection_names_the_others(results, tmp_path):
    html, summary = _export(results, tmp_path / "out")
    rows = {r["name"]: r for r in summary["watched_species_detected"]}
    assert rows["Shigella flexneri"]["shares_row_with"] == [
        "Escherichia coli O157:H7", "Shigella dysenteriae"]
    assert "shares_row_with" not in rows["Listeria monocytogenes"]
    assert ("Counted from the same database row as Escherichia coli "
            "O157:H7, Shigella dysenteriae" in _text(html))


def test_the_counts_without_rows_fall_back_to_one_per_entry():
    """A row the resolver did not tag (an older caller) is its own
    detection."""
    rows = [{"name": n, "detected": True, "above_threshold": True,
             "threat_level": "high"} for n in ("A", "B")]
    assert detection_counts(rows)["high_priority"] == 2
    assert detection_counts(rows)["detected"] == 2
    assert detection_counts(rows)["shared_notes"] == []
