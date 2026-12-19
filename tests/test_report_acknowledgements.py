"""The exported report lists the run's alert acknowledgements (plan 4g,
decisions 8 and 9).

The section reads ``<results>/logs/alert_acknowledgements.tsv``, the record
the cards and the line beside the verdict read. Every test writes a real
results tree and a real log and reads the report the generator wrote.
"""

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from nanometa_live.core.export.acknowledgement_section import (
    acknowledgement_section,
)
from nanometa_live.core.export.report_generator import (
    ReportGenerator, WatchlistInput,
)
from nanometa_live.core.workflow.acknowledgements import (
    ACK_FILE, Acknowledgement, append, clear_ack_log_memo,
)
from nanometa_live.core.watchlist.watchlist_manager import (
    ThreatLevel, WatchlistEntry,
)

pytestmark = pytest.mark.unit

#: An earlier day, in the machine's zone, as the report states times.
THEN = datetime(2026, 1, 15, 14, 32, 5).astimezone()
NOW = datetime(2026, 1, 17, 16, 5, 0).astimezone()
HEADING = "Alert acknowledgements"
#: A row of a report that screened an organism and did not find it.
_SCREENED = {"name": "Brucella melitensis", "taxid": 29459, "detected": False}

_KRAKEN = (
    " 10.00\t1000\t1000\tU\t0\tunclassified\n"
    " 90.00\t9000\t0\tR\t1\troot\n"
    " 39.10\t3910\t3910\tS\t263\t  Francisella tularensis\n"
    "  5.00\t500\t500\tS\t632\t  Yersinia pestis\n"
    "  0.20\t20\t20\tS\t1392\t  Bacillus anthracis\n"
    "  1.00\t100\t100\tS\t562\t  Escherichia coli\n"
)


@pytest.fixture(autouse=True)
def _fresh_memo():
    clear_ack_log_memo()
    yield
    clear_ack_log_memo()


@pytest.fixture()
def ncbi_taxids():
    """The loaded database's taxids are NCBI's, as on a flextaxd build."""
    from nanometa_live.core.taxonomy.database_profile import DatabaseProfile
    from nanometa_live.core.taxonomy.taxid_mapping import (
        TaxidMappingCollection, set_mapping_collection)
    set_mapping_collection(TaxidMappingCollection(
        database_path="/db", database_hash="h",
        profile=DatabaseProfile(taxids_are_ncbi=True)))
    yield
    set_mapping_collection(None)


@pytest.fixture()
def results(tmp_path):
    """A results tree past the loaders' stability window."""
    base = tmp_path / "results"
    (base / "kraken2").mkdir(parents=True)
    report = base / "kraken2" / "barcode06.kraken2.report.txt"
    report.write_text(_KRAKEN)
    back = time.time() - 60
    os.utime(report, (back, back))
    return base


def _entry(name, taxid, level=ThreatLevel.CRITICAL, threshold=100,
           db_taxid=None):
    return WatchlistEntry(taxid=taxid, name=name, threat_level=level,
                          enabled=True, alert_threshold=threshold,
                          db_taxid=db_taxid)


def _watchlist():
    """Two high-priority hits, one below its threshold, one moderate hit and
    one organism that is not in the results."""
    entries = (
        _entry("Francisella tularensis", 263),
        _entry("Yersinia pestis", 632, ThreatLevel.HIGH),
        _entry("Bacillus anthracis", 1392),
        _entry("Escherichia coli", 562, ThreatLevel.MODERATE),
        _entry("Brucella melitensis", 29459),
    )
    return WatchlistInput({e.taxid: e for e in entries}, None)


def _input(*entries):
    return WatchlistInput({e.taxid: e for e in entries}, None)


def _ack(name="Francisella tularensis", taxid=263, db_taxid=None, reads=1240,
         when=THEN, made_in="v2"):
    return Acknowledgement(time=when, name=name, taxid=taxid,
                           db_taxid=db_taxid, threat_level="critical",
                           reads=reads, made_in=made_in)


def _export(results, out, watchlist=None):
    """(html, summary) of one report over ``results``."""
    report = ReportGenerator(str(results), {"analysis_name": "t"}).generate(
        str(out), include_raw=False, watchlist=watchlist or _watchlist())
    return (report.read_text(encoding="utf-8"),
            json.loads((report.parent / "summary.json").read_text()))


def _section(html):
    """The section's text, one cell or line per item, or None."""
    match = re.search(r"<!-- ALERT ACKNOWLEDGEMENTS -->(.*?)"
                      r"<!-- QC METRICS -->", html, re.S)
    if HEADING not in match.group(1):
        return None
    text = re.sub(r"<[^>]+>", "\n", match.group(1))
    return [line.strip() for line in text.split("\n") if line.strip()]


def _cells(section, name):
    """The three cells after the organism's name."""
    at = section.index(name)
    return section[at + 1:at + 4]


def _banner(html):
    start = html.index("<!-- DECISION BANNER -->")
    return html[start:html.index("<!-- SUMMARY METRICS -->")]


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #

def test_the_report_lists_every_acknowledgement_with_both_read_counts(
        results, tmp_path):
    append(str(results), _ack(reads=1240))
    append(str(results), _ack(reads=2600, when=THEN + timedelta(hours=1),
                              made_in="dash"))
    html, _ = _export(results, tmp_path / "out")
    section = _section(html)
    assert re.fullmatch(HEADING + r" \(read \d{4}-\d\d-\d\d \d\d:\d\d\)",
                        section[0])
    assert section.count("Francisella tularensis") == 2
    assert _cells(section, "Francisella tularensis") == [
        "2026-01-15 14:32", "1,240", "3,910"]
    later = section[section.index("3,910") + 1:]  # in the order made
    assert _cells(later, "Francisella tularensis") == [
        "2026-01-15 15:32", "2,600", "3,910"]
    # After the screening, before the quality control.
    assert (html.index("<h2>Pathogen Screening</h2>") < html.index(HEADING)
            < html.index("<h2>Quality Control Metrics</h2>"))


def test_times_are_local_and_always_dated(results):
    """An archived report is read on another day: the date is stated also for
    an acknowledgement of the same day, and the section says when it was
    read."""
    made = NOW - timedelta(hours=2)
    append(str(results), _ack(when=made.astimezone(
        timezone(timedelta(hours=-7)))))
    section = acknowledgement_section(str(results), [], alerts=(), now=NOW)
    assert section.rows[0].time == made
    assert section.rows[0].time.utcoffset() == made.utcoffset()
    assert section.read_at == "2026-01-17 16:05"


def test_unacknowledged_high_priority_organisms_are_named(results, tmp_path):
    """The set the decision banner counts: critical and high, above the
    entry's own threshold."""
    html, summary = _export(results, tmp_path / "none")
    assert "ACTION REQUIRED - 2 high-priority organisms" in _banner(html)
    assert ("Not acknowledged: Francisella tularensis, Yersinia pestis"
            in _section(html))
    assert summary["alert_acknowledgements"]["missing"] == [
        "Francisella tularensis", "Yersinia pestis"]

    append(str(results), _ack())
    html, _ = _export(results, tmp_path / "one")
    assert "Not acknowledged: Yersinia pestis" in _section(html)

    append(str(results), _ack("Yersinia pestis", 632, reads=500))
    html, summary = _export(results, tmp_path / "both")
    assert "Not acknowledged" not in html
    assert summary["alert_acknowledgements"]["missing"] == []


def test_the_report_rows_carry_the_database_taxid(results, tmp_path):
    """``belongs`` needs both taxids of the watched result."""
    entries = {4005020: _entry("Francisella tularensis", 99999,
                               db_taxid=263)}
    append(str(results), _ack("An earlier name", 99999, 263))
    html, summary = _export(results, tmp_path / "out",
                            WatchlistInput(entries, None))
    assert summary["watched_species_detected"][0]["db_taxid"] == 263
    assert _cells(_section(html), "An earlier name")[2] == "3,910"
    assert "Not acknowledged" not in html


# --------------------------------------------------------------------------- #
# When there is little to say
# --------------------------------------------------------------------------- #

def test_the_section_is_absent_without_a_detection_or_a_record(
        results, tmp_path):
    entry = _entry("Escherichia coli", 562, ThreatLevel.MODERATE)
    html, summary = _export(results, tmp_path / "out",
                            WatchlistInput({562: entry}, None))
    assert _section(html) is None
    assert summary["alert_acknowledgements"] == {
        "rows": [], "missing": [], "note": None}


def test_a_record_of_an_organism_no_longer_detected_is_still_listed(
        results, tmp_path):
    """0 reads when this report looked for it, "--" when it did not."""
    append(str(results), _ack("Brucella melitensis", 29459, reads=150))
    append(str(results), _ack("Vibrio cholerae", 666, reads=70))
    html, summary = _export(results, tmp_path / "out")
    section = _section(html)
    assert _cells(section, "Brucella melitensis")[1:] == ["150", "0"]
    assert _cells(section, "Vibrio cholerae")[1:] == ["70", "--"]
    assert [r["reads_now"] for r in summary["alert_acknowledgements"]["rows"]
            ] == [0, None]


def test_an_organism_taken_off_the_watchlist_is_said_to_be(results, tmp_path):
    """Its reads are not in the report; the row says "--", the note why."""
    for name, taxid in (("Bacillus anthracis", 1392), ("Yersinia pestis", 632)):
        append(results, _ack(name=name, taxid=taxid))
    append(results, _ack(name="Yersinia pestis", taxid=632, reads=2000))
    append(results, _ack())
    html, summary = _export(results, tmp_path / "out", _input(
        _entry("Francisella tularensis", 263)))
    note = ("No longer on the watchlist when this report was made: Bacillus "
            "anthracis, Yersinia pestis.")
    assert note in _section(html)
    assert note in summary["alert_acknowledgements"]["note"]


@pytest.mark.parametrize("watchlist", [
    WatchlistInput(None, "OSError: no such file"), WatchlistInput({}, None)])
def test_an_unscreened_report_lists_the_records_and_names_nobody(
        results, tmp_path, watchlist):
    append(str(results), _ack())
    html, summary = _export(results, tmp_path / "out", watchlist)
    assert "NOT SCREENED" in _banner(html)
    assert _cells(_section(html), "Francisella tularensis")[1:] == [
        "1,240", "--"]
    assert "Not acknowledged" not in html
    assert summary["alert_acknowledgements"]["missing"] == []
    assert summary["alert_acknowledgements"]["note"] == (
        "This report screened no organisms, so it cannot say which alerts "
        "were not acknowledged.")


# --------------------------------------------------------------------------- #
# A log that cannot be read
# --------------------------------------------------------------------------- #

def test_an_unreadable_log_is_stated(results, tmp_path):
    """Never shown as "not acknowledged" (decision 9)."""
    (results / ACK_FILE).mkdir(parents=True)  # opens, and cannot be read
    html, summary = _export(results, tmp_path / "out")
    assert "The acknowledgements could not be read" in _section(html)
    assert "Not acknowledged" not in html
    assert summary["alert_acknowledgements"] == {
        "rows": [], "missing": [],
        "note": "The acknowledgements could not be read"}


@pytest.mark.parametrize("damaged, note", [
    (1, "1 line of the acknowledgement log could not be read."),
    (2, "2 lines of the acknowledgement log could not be read.")])
def test_a_damaged_line_is_counted_in_the_note(results, damaged, note):
    append(str(results), _ack())
    with open(results / ACK_FILE, "a", encoding="utf-8") as handle:
        handle.write("2026-01-15T14:32\tcut off\n" * damaged)
    section = acknowledgement_section(str(results), [_SCREENED], alerts=(), now=NOW)
    assert section.note.startswith(note)
    assert len(section.rows) == 1


def test_a_log_with_only_damaged_lines_is_stated(results):
    (results / "logs").mkdir()
    (results / ACK_FILE).write_text("2026-01-15T14:32\tcut off\n")
    section = acknowledgement_section(str(results), [], alerts=(), now=NOW)
    assert section.rows == ()
    assert section.note.startswith("1 line of the acknowledgement log")


# --------------------------------------------------------------------------- #
# The rest of the report
# --------------------------------------------------------------------------- #

def test_the_decision_banner_is_unchanged(results, tmp_path):
    before, before_summary = _export(results, tmp_path / "before")
    append(str(results), _ack())
    append(str(results), _ack("Yersinia pestis", 632, reads=500))
    after, after_summary = _export(results, tmp_path / "after")
    assert "ACTION REQUIRED" in _banner(before)
    assert _banner(after) == _banner(before)
    for summary in (before_summary, after_summary):
        summary.pop("generated_at")
        summary.pop("alert_acknowledgements")
    assert after_summary == before_summary


def test_summary_json_carries_the_list(results, tmp_path):
    append(str(results), _ack())
    _, summary = _export(results, tmp_path / "out")
    assert summary["alert_acknowledgements"] == {
        "rows": [{"name": "Francisella tularensis",
                  "time": THEN.isoformat(),  # with the zone, as the log
                  "reads_then": 1240, "reads_now": 3910, "made_in": "v2"}],
        "missing": ["Yersinia pestis"],
        "note": None,
    }


def test_names_are_escaped(results, tmp_path):
    """A name comes from an imported watchlist."""
    name = "<script>alert(1)</script>"
    append(str(results), _ack(name, 77))
    entries = {263: _entry("<b>tularensis</b>", 263, db_taxid=263)}
    html, _ = _export(results, tmp_path / "out", WatchlistInput(entries, None))
    part = html[html.index("<!-- ALERT ACKNOWLEDGEMENTS -->"):
                html.index("<!-- QC METRICS -->")]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in part
    assert "Not acknowledged: &lt;b&gt;tularensis&lt;/b&gt;" in part
    assert name not in part and "<b>" not in part


def test_the_log_is_read_where_the_session_writes_it(tmp_path, results):
    """A session on a folder that holds analysis_* folders shows the newest
    one's reports and writes its log in the folder itself."""
    base = tmp_path / "base"
    base.mkdir()
    os.rename(results, base / "analysis_20260115_143000")
    append(str(base), _ack())
    _, summary = _export(base, tmp_path / "out")
    assert [r["reads_now"] for r in summary["alert_acknowledgements"]["rows"]
            ] == [3910]
    assert summary["alert_acknowledgements"]["missing"] == ["Yersinia pestis"]


def test_the_cli_and_run_end_report_carry_the_section(results, tmp_path):
    """Both write in place from the process's watchlist."""
    from unittest.mock import MagicMock

    from nanometa_live.cli import report as report_cli
    from nanometa_live.core.workflow.backend_manager import BackendManager

    append(str(results), _ack())
    manager = MagicMock(_loaded=True)
    manager.get_active_entries.return_value = dict(_watchlist().entries)
    with patch("nanometa_live.core.watchlist.watchlist_manager"
               ".get_watchlist_manager", return_value=manager):
        backend = BackendManager(data_dir=str(tmp_path / "data"))
        backend.config = {"results_output_directory": str(results)}
        run_end = backend._auto_generate_report()
        with patch("sys.argv", [
                "nanometa-report", "--results", str(results), "--output",
                str(tmp_path / "cli"), "--no-raw", "--watchlist", "none"]):
            report_cli.main()
    for path in (run_end, tmp_path / "cli" / "report.html"):
        with open(path, encoding="utf-8") as handle:
            section = _section(handle.read())
        assert _cells(section, "Francisella tularensis") == [
            "2026-01-15 14:32", "1,240", "3,910"]
        assert "Not acknowledged: Yersinia pestis" in section


# --------------------------------------------------------------------------- #
# Only what could have been acknowledged on the Dashboard is named
# --------------------------------------------------------------------------- #

def _rewrite(results, rows):
    """A report of the given (rank, taxid, name, reads) rows."""
    total = sum(reads for *_, reads in rows)
    lines = [f" 0.00\t0\t0\tU\t0\tunclassified\n"
             f"100.00\t{total}\t0\tR\t1\troot\n"]
    lines += [f" 1.00\t{reads}\t{reads}\t{rank}\t{taxid}\t  {name}\n"
              for rank, taxid, name, reads in rows]
    report = results / "kraken2" / "barcode06.kraken2.report.txt"
    report.write_text("".join(lines))
    back = time.time() - 60
    os.utime(report, (back, back))


def _shared_node(results):
    """GTDB holds *B. mallei* within *pseudomallei*: one node, two entries."""
    _rewrite(results, [("S", 28450, "Burkholderia pseudomallei", 400)])
    entries = (_entry("Burkholderia mallei", 13373, db_taxid=28450),
               _entry("Burkholderia pseudomallei", 28450, db_taxid=28450))
    return WatchlistInput({e.taxid: e for e in entries}, None)


def test_organisms_on_one_database_node_are_named_once(results, tmp_path):
    html, summary = _export(results, tmp_path / "out", _shared_node(results))
    # One database row, one detection, as on the Dashboard (rig, 2026-12-18).
    assert "ACTION REQUIRED - 1 high-priority organism detected" in _banner(html)
    assert ("Burkholderia mallei and Burkholderia pseudomallei are counted "
            "from one database row" in _banner(html))
    assert ("Not acknowledged: Burkholderia pseudomallei or Burkholderia "
            "mallei" in _section(html))
    assert summary["alert_acknowledgements"]["missing"] == [
        "Burkholderia pseudomallei or Burkholderia mallei"]


@pytest.mark.parametrize("name, taxid, missing", [
    ("Burkholderia pseudomallei", 28450, []),
    ("Burkholderia mallei", 13373,
     ["Burkholderia pseudomallei or Burkholderia mallei"])])
def test_a_nodes_alert_is_acknowledged_under_the_name_it_has(
        results, tmp_path, name, taxid, missing):
    """The Dashboard has one alert for the node, of its leading entry, and
    shows a record of the other entry on no card."""
    watchlist = _shared_node(results)
    append(str(results), _ack(name, taxid, 28450, reads=400))
    _, summary = _export(results, tmp_path / "out", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == missing
    assert summary["alert_acknowledgements"]["note"] is None
    assert [r["name"] for r in summary["alert_acknowledgements"]["rows"]] == [
        name]


def test_an_organism_below_the_dashboards_read_floor_is_not_missing(
        results, tmp_path):
    """The Dashboard drops it before matching, whatever its threshold."""
    from nanometa_live.core.utils.attribution import PER_SAMPLE_DISCOVERY_FLOOR
    _rewrite(results, [("S", 1392, "Bacillus anthracis", 3),
                       ("S", 632, "Yersinia pestis", 4),
                       ("S", 263, "Francisella tularensis", 5)])
    entries = [_entry(name, taxid, threshold=1) for name, taxid in (
        ("Bacillus anthracis", 1392), ("Yersinia pestis", 632),
        ("Francisella tularensis", 263))]
    html, summary = _export(
        results, tmp_path / "out",
        WatchlistInput({e.taxid: e for e in entries}, None))
    assert "ACTION REQUIRED - 3 high-priority organisms" in _banner(html)
    note = ("The Dashboard showed no alert for Bacillus anthracis, Yersinia "
            f"pestis (fewer than {PER_SAMPLE_DISCOVERY_FLOOR} reads), so they "
            "could not be acknowledged there.")
    assert note in _section(html)
    assert "Not acknowledged: Francisella tularensis" in _section(html)
    assert summary["alert_acknowledgements"]["missing"] == [
        "Francisella tularensis"]
    assert summary["alert_acknowledgements"]["note"] == note


def test_the_floor_note_stands_beside_the_note_of_damaged_lines(
        results, tmp_path):
    _rewrite(results, [("S", 1392, "Bacillus anthracis", 3)])
    (results / "logs").mkdir()
    (results / ACK_FILE).write_text("2026-01-15T14:32\tcut off\n")
    entry = _entry("Bacillus anthracis", 1392, threshold=1)
    _, summary = _export(results, tmp_path / "out",
                         WatchlistInput({1392: entry}, None))
    assert summary["alert_acknowledgements"]["note"] == (
        "1 line of the acknowledgement log could not be read. The Dashboard "
        "showed no alert for Bacillus anthracis (fewer than 5 reads), so it "
        "could not be acknowledged there.")


def test_an_organism_acknowledged_earlier_is_not_in_the_floor_note(
        results, tmp_path):
    _rewrite(results, [("S", 1392, "Bacillus anthracis", 3)])
    append(str(results), _ack("Bacillus anthracis", 1392, reads=9))
    entry = _entry("Bacillus anthracis", 1392, threshold=1)
    _, summary = _export(results, tmp_path / "out",
                         WatchlistInput({1392: entry}, None))
    assert summary["alert_acknowledgements"]["note"] is None


def test_a_watched_family_has_an_alert_on_the_dashboard(results, tmp_path):
    """The Dashboard counts a watched family's own row (design of
    2026-12-11), so the report names it until it is acknowledged."""
    _rewrite(results, [("F", 11266, "Filoviridae", 800)])
    watchlist = _input(_entry("Filoviridae", 11266))
    html, summary = _export(results, tmp_path / "out", watchlist)
    assert "ACTION REQUIRED" in _banner(html)
    assert summary["alert_acknowledgements"]["missing"] == ["Filoviridae"]
    assert summary["alert_acknowledgements"]["note"] is None

    append(str(results), _ack("Filoviridae", 11266, reads=800))
    _, summary = _export(results, tmp_path / "acknowledged", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == []


def test_a_genus_alerted_through_its_species_is_named(results, tmp_path):
    """The Dashboard matches the species row by the genus name in it."""
    _rewrite(results, [("G", 142786, "Norovirus", 800),
                       ("S", 262897, "Norovirus GII.4", 300)])
    watchlist = _input(_entry("Norovirus", 142786, ThreatLevel.HIGH, 10))
    _, summary = _export(results, tmp_path / "out", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == ["Norovirus"]
    assert summary["alert_acknowledgements"]["note"] is None

    append(str(results), _ack("Norovirus", 142786, reads=300))
    _, summary = _export(results, tmp_path / "acknowledged", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == []


def test_two_forks_are_two_alerts(results, tmp_path, ncbi_taxids):
    """The entries share NCBI taxid 562, which is a database node as well;
    both own that row in the report, and each has its own alert."""
    _rewrite(results, [("S", 562, "Escherichia coli", 3000),
                       ("S", 4000553, "Escherichia coli_F", 200)])
    watchlist = WatchlistInput({
        562: _entry("Escherichia coli", 562, ThreatLevel.HIGH),
        4000553: _entry("Escherichia coli_F", 562, ThreatLevel.HIGH,
                        db_taxid=4000553)}, None)
    _, summary = _export(results, tmp_path / "none", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == [
        "Escherichia coli", "Escherichia coli_F"]

    append(str(results), _ack("Escherichia coli", 562, reads=3000))
    _, summary = _export(results, tmp_path / "one", watchlist)
    assert summary["alert_acknowledgements"]["missing"] == [
        "Escherichia coli_F"]
    assert summary["alert_acknowledgements"]["note"] is None


def test_a_node_led_by_a_moderate_organism_is_not_asked_for(
        results, tmp_path):
    """The node's one alert is moderate, and the Dashboard takes
    acknowledgements of critical and high alerts only."""
    _rewrite(results, [("S", 28450, "Burkholderia pseudomallei", 400)])
    html, summary = _export(results, tmp_path / "out", _input(
        _entry("High one", 501, ThreatLevel.HIGH, db_taxid=28450),
        _entry("Moderate one", 500, ThreatLevel.MODERATE, db_taxid=28450)))
    assert "ACTION REQUIRED" in _banner(html)
    assert summary["alert_acknowledgements"]["missing"] == []
    assert summary["alert_acknowledgements"]["note"] == (
        "The Dashboard showed High one under Moderate one (moderate), which "
        "cannot be acknowledged there.")


def test_the_resolved_mappings_decide_the_alerts(results, tmp_path):
    """A grafted node reached only through the taxid mappings of the
    database, as a background worker reads them from the file."""
    from nanometa_live.core.taxonomy.taxid_mapping import (
        MappingConfidence, TaxidMapping, TaxidMappingCollection)
    collection = TaxidMappingCollection(database_path="/db", database_hash="h")
    collection.mappings[1392] = TaxidMapping(
        ncbi_taxid=1392, canonical_name="Bacillus anthracis",
        db_taxid=4005020, db_name="Grafted node",
        confidence=MappingConfidence.EXACT, match_score=1.0)
    _rewrite(results, [("S", 4005020, "Grafted node", 500)])
    with patch("nanometa_live.core.export.report_generator"
               ".resolve_mapping_collection", return_value=collection):
        _, summary = _export(results, tmp_path / "out", _input(
            _entry("Bacillus anthracis", 1392)))
    assert summary["alert_acknowledgements"]["missing"] == [
        "Bacillus anthracis"]
    assert summary["alert_acknowledgements"]["note"] is None


def test_the_process_watchlist_is_not_read(results, tmp_path):
    """The alerts are of the entries the report screens."""
    with patch("nanometa_live.core.watchlist.watchlist_manager"
               ".get_watchlist_manager", side_effect=AssertionError("read")):
        _, summary = _export(results, tmp_path / "out")
    assert summary["alert_acknowledgements"]["missing"] == [
        "Francisella tularensis", "Yersinia pestis"]


def test_a_failed_matching_names_nobody_and_says_so(results, tmp_path):
    """Neither the report nor a detection is lost by it."""
    append(str(results), _ack())
    with patch("nanometa_live.app.tabs.dashboard_helpers"
               "._species_discovery_df", side_effect=KeyError("rank")):
        html, summary = _export(results, tmp_path / "out")
    assert "ACTION REQUIRED - 2 high-priority organisms" in _banner(html)
    assert "Not acknowledged" not in html
    listed = summary["alert_acknowledgements"]
    assert listed["missing"] == [] and len(listed["rows"]) == 1
    assert listed["note"] == (
        "Which alerts the Dashboard showed could not be determined, so no "
        "organism is named as not acknowledged.")


@pytest.mark.parametrize("mapped", [False, True])
def test_the_reports_alerts_are_the_dashboards(results, request, mapped):
    """The detached matching against the one the verdict calls, with the same
    entries in the process's manager."""
    from nanometa_live.app.tabs import dashboard_helpers as dh
    from nanometa_live.core.export.dashboard_alerts import dashboard_alerts
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_collection)
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager

    if mapped:
        request.getfixturevalue("ncbi_taxids")
    entries = dict(_shared_node(results).entries)
    entries.update({key: entry for key, entry in (
        (562, _entry("Escherichia coli", 562)),
        (4000553, _entry("Escherichia coli_F", 562, db_taxid=4000553)),
        (142786, _entry("Norovirus", 142786, ThreatLevel.HIGH)),
        (2697049, _entry("SARS-CoV-2", 2697049)),
        (1392, _entry("Bacillus anthracis", 1392, threshold=1000)))})
    _rewrite(results, [
        ("S", 28450, "Burkholderia pseudomallei", 400),
        ("S", 562, "Escherichia coli", 3000),
        ("S", 4000553, "Escherichia coli_F", 200),
        ("S", 262897, "Norovirus GII.4", 300),
        ("S", 2697049, "Betacoronavirus pandemicum", 150),
        ("S", 4005020, "Bacillus_A anthracis", 500)])
    frame = load_kraken_data(str(results), "All Samples")
    live = WatchlistManager()
    live._entries, live._loaded = dict(entries), True
    with patch.object(dh, "get_watchlist_manager", return_value=live), \
            patch.object(dh, "ensure_manager_loaded"):
        expected, _ = dh._check_pathogens_both(
            dh._species_df_to_organisms(dh._species_discovery_df(frame)), {})
    alerts = dashboard_alerts(entries, frame, get_mapping_collection())
    assert list(alerts) == expected
    assert len(alerts) == (5 if mapped else 4)  # 2697049 needs its taxid
