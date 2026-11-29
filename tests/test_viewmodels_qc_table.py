"""The QC tab's Sample Breakdown table as a view (plan 3c, Task 4).

``viewmodels/qc_table.py`` decides what each row of the per-sample table
states: the filtered reads and classification rate on both horizons
(cumulative and latest batch), the mean read quality, the status and the
bands of each cell. Dash (Task 10) and ``GET /qc/samples`` (Task 6) render
the one table, built once per (results folder, loader freshness epoch).

The oracle compares the view with what today's ``update_per_sample_table``
(``app/tabs/qc_tab.py``) returns over the same generated trees, field by
visible field: the text of each cell as AG Grid shows it (its
``valueFormatter``) and the colour band of its ``cellStyle``. The expected
side is kept apart (``dash_table``, ``dash_visible``): when Task 10 makes
the callback render the view, these helpers are replaced by the values
they record here.

The oracle excludes only C3 and C15, where they apply
(``_c3_exclusions``, ``_c15_exclusions``). C3: a
count or rate that was not measured is None in the view, where Dash shows
0, "0%", and the "Issue" status of a 0% rate. Two consequences of C3 are
compared in their mapped form rather than excluded: Dash's "N/A" for a
latest-batch rate without reads reads ``NO_VALUE_TEXT`` (Task 2's rule of
one not-measured mark), and a latest batch measured at 0% classified is
poor in the view, where Dash's cell style leaves 0 uncoloured because 0
stood for "not measured" there. C15: a sample with per-batch reports whose
newest one cannot be read or counts no reads has no latest figures in the
view, where Dash shows the cumulative ones.
"""
import dataclasses
import itertools
import json
import os
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.app.tabs import qc_tab as qc_mod
from nanometa_live.app.tabs.qc_tab import register_qc_callbacks
from nanometa_live.core.utils import classification_loaders as cl
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.viewmodels import qc_table as qt
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
)
from dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit


# --------------------------------------------------------------------------- #
# generated trees
# --------------------------------------------------------------------------- #

def _backdate(root, seconds=30):
    old = time.time() - seconds
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (old, old))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def _kreport_text(classified, unclassified):
    total = classified + unclassified
    if total == 0:
        # nanometanf's placeholder for a sample without reads.
        return "100.00\t0\t0\tU\t0\tunclassified\n"
    pc, pu = classified * 100 / total, unclassified * 100 / total
    return (f"{pu:.2f}\t{unclassified}\t{unclassified}\tU\t0\tunclassified\n"
            f"{pc:.2f}\t{classified}\t0\tR\t1\troot\n"
            f"{pc:.2f}\t{classified}\t{classified}\tS\t562\t  Escherichia coli\n")


def write_kreport(root, sample, classified, unclassified, name=None):
    """A standard report, or the file ``name`` under ``kraken2/``."""
    rel = name or f"{sample}.kraken2.report.txt"
    _write(os.path.join(root, "kraken2", rel),
           _kreport_text(classified, unclassified))


def write_increment(root, sample, batch, classified, unclassified):
    """One real-time incremental batch report (a delta) and its marker."""
    write_kreport(root, sample, classified, unclassified,
                  name=f"{sample}/batch_reports/batch_{batch}.kraken2.report.txt")
    _write(os.path.join(root, "kraken2", sample, "stats",
                        f"batch_{batch}_report_stats.json"),
           json.dumps({"batch_id": batch}))


def write_fastp(root, sample, *, before, after):
    bases = after * 1300
    _write(os.path.join(root, "fastp", f"{sample}.fastp.json"), json.dumps({
        "summary": {
            "before_filtering": {"total_reads": before,
                                 "total_bases": before * 1400},
            "after_filtering": {"total_reads": after, "total_bases": bases,
                                "q20_bases": int(bases * 0.85),
                                "q30_bases": int(bases * 0.65),
                                "gc_content": 0.47}},
        "filtering_result": {"passed_filter_reads": after,
                             "low_quality_reads": before - after,
                             "too_short_reads": 0, "too_many_N_reads": 0}}))


def write_nanostats(root, sample, *, reads, quality):
    _write(os.path.join(root, "nanoplot", sample, "NanoStats.txt"),
           f"Mean read length: 1,000.0\nMean read quality: {quality}\n"
           f"Number of reads: {reads:,}\nRead length N50: 1,200\n"
           f"Total bases: {reads * 1000:,}\n")


_SEQKIT_HEADER = ("file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\t"
                  "max_len\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\tN50\n")


def write_seqkit(root, sample, *, reads, avg_qual):
    _write(os.path.join(root, "seqkit", f"{sample}.tsv"),
           _SEQKIT_HEADER
           + f"{sample}.chopped.fastq.gz\tFASTQ\tDNA\t{reads}\t"
             f"{reads * 1000}\t200\t1000.0\t9000\t80.0\t60.0\t"
             f"{avg_qual}\t49.0\t1500\n")


def tree_fastp(root):
    write_fastp(root, "barcode01", before=1000, after=800)
    write_kreport(root, "barcode01", 600, 100)         # 85.7%: good
    write_fastp(root, "barcode02", before=2000, after=1000)
    write_kreport(root, "barcode02", 300, 600)         # 33.3%: poor
    write_fastp(root, "barcode03", before=500, after=400)  # no report: C3
    write_kreport(root, "barcode04", 55, 45)           # no QC output


def tree_nanoplot(root):
    write_nanostats(root, "barcode01", reads=100, quality=16.25)
    write_kreport(root, "barcode01", 75, 25)           # 75%: complete, fair
    write_nanostats(root, "barcode02", reads=100, quality=12.0)
    write_kreport(root, "barcode02", 65, 35)           # review
    write_nanostats(root, "barcode03", reads=100, quality=8.5)
    write_kreport(root, "barcode03", 10, 90)           # issue
    write_nanostats(root, "barcode04", reads=300, quality=11.0)  # C3
    write_kreport(root, "barcode05", 0, 0)             # placeholder: 0 reads


def tree_seqkit(root):
    write_seqkit(root, "barcode01", reads=100, avg_qual=15.0)
    write_kreport(root, "barcode01", 95, 5)
    write_seqkit(root, "barcode02", reads=250, avg_qual=9.0)  # no report


def tree_batch(root):
    # Flat batch snapshots beside a cumulative report, and a sample with
    # batch snapshots only (the highest is both horizons).
    write_kreport(root, "barcode01", 600, 200,
                  name="barcode01.cumulative.kraken2.report.txt")
    write_kreport(root, "barcode01", 90, 20, name="barcode01_batch1.kraken2.report.txt")
    write_kreport(root, "barcode01", 170, 46, name="barcode01_batch3.kraken2.report.txt")
    write_kreport(root, "barcode02", 150, 50, name="barcode02_batch0.kraken2.report.txt")
    write_kreport(root, "barcode03", 400, 100,
                  name="barcode03.cumulative.kraken2.report.txt")


def tree_realtime_incremental(root):
    write_increment(root, "barcode01", 1, 80, 20)
    write_increment(root, "barcode01", 2, 30, 70)      # latest 30%: poor
    write_increment(root, "barcode02", 1, 50, 10)
    write_increment(root, "barcode02", 2, 0, 40)       # latest measured 0%
    write_increment(root, "barcode03", 1, 70, 30)
    write_increment(root, "barcode03", 2, 0, 0)        # latest without reads
    write_seqkit(root, "barcode01", reads=200, avg_qual=13.5)


TREES = {"fastp": tree_fastp, "nanoplot": tree_nanoplot,
         "seqkit": tree_seqkit, "batch": tree_batch,
         "realtime_incremental": tree_realtime_incremental}


def build_tree(root, name):
    TREES[name](str(root))
    _backdate(str(root))
    return {"results_output_directory": str(root)}


def build_96(base):
    """96 samples in the scaling harness's batch layout (fastp, SeqKit and
    Kraken2 reports for each)."""
    from scripts.perf.fixtures import FixtureSpec, backdate, build_fixture
    root = build_fixture(FixtureSpec(n_samples=96, layout="batch",
                                     taxa_per_report=60), base)
    backdate(root, 30.0)
    return {"results_output_directory": str(root)}


@pytest.fixture(autouse=True)
def _fresh_loaders():
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def qc_app():
    return make_callback_app(register_qc_callbacks)


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {name: build_tree(tmp_path_factory.mktemp(f"qct_{name}"), name)
             for name in TREES}
    built["96"] = build_96(tmp_path_factory.mktemp("qct_96"))
    return built


# --------------------------------------------------------------------------- #
# the expected side: today's update_per_sample_table
# --------------------------------------------------------------------------- #

_calls = itertools.count()


def dash_table(qc_app, config):
    """The row dicts today's callback hands AG Grid."""
    fake_ctx = MagicMock(triggered_id="results-fingerprint",
                         triggered=[{"prop_id": "results-fingerprint.data"}])
    fn = get_callback_fn(qc_app, "per-sample-table")
    with patch.object(qc_mod, "ctx", fake_ctx):
        return fn(f"fp-{next(_calls)}", "All Samples", 0, "qc-tab", config,
                  {"running": False})


def _js_number(value):
    """A number as AG Grid prints it (JavaScript's ``String(n)``)."""
    value = float(value)
    return str(int(value)) if value.is_integer() else repr(value)


def _band(value, good, fair, *, poor_above=None):
    """The level of Dash's three-colour cell style."""
    if value is None:
        return LEVEL_NOT_MEASURED
    if value >= good:
        return LEVEL_GOOD
    if value >= fair:
        return LEVEL_FAIR
    if poor_above is not None and not value > poor_above:
        return LEVEL_NOT_MEASURED
    return LEVEL_POOR


_STATUS_LEVELS = {"Complete": LEVEL_GOOD, "Review": LEVEL_FAIR,
                  "Issue": LEVEL_POOR}


def dash_visible(row):
    """What a row shows: each cell's text and the band of its colour,
    per ``_qc_per_sample_table``'s column definitions."""
    q = row["mean_quality"]
    if q != q:   # NaN from the frame: AG Grid receives null
        q = None
    rate_latest = row["classified_rate_latest"]
    return {
        "sample": row["sample"],
        "reads_cumul": row["reads_cumul"],
        "rate_cumul": (row["classified_rate_cumul"],
                       _band(row["classified_rate_cumul_num"], 80, 50)),
        "reads_latest": row["reads_latest"],
        "rate_latest": (NO_VALUE_TEXT if rate_latest == "N/A" else rate_latest,
                        _band(row["classified_rate_latest_num"], 80, 50,
                              poor_above=0)),
        "mean_q": ("--" if q is None else _js_number(q),
                   _band(q, 15, 10)),
        "status": (row["status"],
                   next((lvl for word, lvl in _STATUS_LEVELS.items()
                         if word in row["status"]), LEVEL_NOT_MEASURED)),
    }


# --------------------------------------------------------------------------- #
# the view side
# --------------------------------------------------------------------------- #

def view_visible(row):
    status_level = {"complete": LEVEL_GOOD, "review": LEVEL_FAIR,
                    "issue": LEVEL_POOR, "no_data": LEVEL_NOT_MEASURED}
    return {
        "sample": row.sample,
        "reads_cumul": row.reads_cumul,
        "rate_cumul": (row.rate_cumul.text, row.rate_cumul.level),
        "reads_latest": row.reads_latest,
        "rate_latest": (row.rate_latest.text, row.rate_latest.level),
        "mean_q": (row.mean_q.text, row.mean_q.level),
        "status": (f"{qt.STATUS_GLYPHS[row.status]} {row.status_label}",
                   status_level[row.status]),
    }


def _c3_exclusions(dash, view, row):
    """The fields where the two differ by C3 alone; each is checked to be
    Dash's zero form before it is left out."""
    out = set()
    if row.reads_cumul is None:
        assert dash["reads_cumul"] == 0
        out.add("reads_cumul")
    if row.rate_cumul.value is None:
        assert dash["rate_cumul"] == ("0%", LEVEL_POOR)
        out.add("rate_cumul")
        if row.reads_cumul:
            # Status follows a rate Dash read as 0%.
            assert dash["status"] == ("✗ Issue", LEVEL_POOR)
            out.add("status")
    if row.reads_latest is None and dash["reads_latest"] == 0:
        out.add("reads_latest")
    if row.rate_latest.value == 0.0:
        # Measured 0%: Dash leaves 0 uncoloured (its "not measured").
        assert dash["rate_latest"] == ("0.0%", LEVEL_NOT_MEASURED)
        assert view["rate_latest"] == ("0.0%", LEVEL_POOR)
        out.add("rate_latest")
    return out


def _c15_exclusions(dash, row):
    """C15: a sample with per-batch reports whose newest one gives no reads
    has no latest figures in the view; Dash shows its cumulative ones as
    the latest batch's. Checked to be exactly that before it is left out."""
    if row.reads_latest is not None or dash["reads_latest"] == 0:
        return set()
    assert dash["reads_latest"] == dash["reads_cumul"]
    assert dash["rate_latest"][0] == dash["rate_cumul"][0]
    assert view_visible(row)["rate_latest"] == (NO_VALUE_TEXT,
                                                 LEVEL_NOT_MEASURED)
    return {"reads_latest", "rate_latest"}


def compare(dash_rows, table):
    """Assert the view states what Dash shows; return the C3 and C15
    fields left out, as (sample, field)."""
    assert table.state == "ok"
    assert [r.sample for r in table.rows] == [d["sample"] for d in dash_rows]
    assert [r.position for r in table.rows] == list(range(len(dash_rows)))
    excluded = set()
    for d_row, row in zip(dash_rows, table.rows):
        dash, view = dash_visible(d_row), view_visible(row)
        skip = _c3_exclusions(dash, view, row) | _c15_exclusions(dash, row)
        excluded |= {(row.sample, key) for key in skip}
        for key in dash:
            if key not in skip:
                assert view[key] == dash[key], (row.sample, key)
    return excluded


ORACLE = ["fastp", "nanoplot", "seqkit", "batch", "realtime_incremental", "96"]

#: The C3 and C15 fields each tree leaves out, so a wider exclusion fails.
EXPECTED_C3 = {
    "fastp": {("barcode03", "rate_cumul"), ("barcode03", "status"),
              ("barcode03", "reads_latest")},
    "nanoplot": {("barcode04", "rate_cumul"), ("barcode04", "status"),
                 ("barcode04", "reads_latest"), ("barcode05", "rate_cumul")},
    "seqkit": {("barcode02", "rate_cumul"), ("barcode02", "status"),
               ("barcode02", "reads_latest")},
    "batch": set(),
    "realtime_incremental": {("barcode02", "rate_latest"),
                             # C15: barcode03's newest batch counts no reads.
                             ("barcode03", "reads_latest"),
                             ("barcode03", "rate_latest")},
    "96": set(),
}


@pytest.mark.parametrize("tree", ORACLE)
def test_the_table_states_what_dash_shows(qc_app, trees, tree):
    config = trees[tree]
    dash_rows = dash_table(qc_app, config)
    clear_all_loader_caches()
    table = qt.gather_qc_table(config=config, main_dir=None)
    assert compare(dash_rows, table) == EXPECTED_C3[tree]


def test_the_oracle_covers_every_status_and_band(trees):
    statuses, levels = set(), set()
    for tree in ORACLE:
        for row in qt.gather_qc_table(config=trees[tree], main_dir=None).rows:
            statuses.add(row.status)
            levels |= {row.rate_cumul.level, row.rate_latest.level,
                       row.mean_q.level}
    assert statuses == {"complete", "review", "issue", "no_data"}
    assert levels == {LEVEL_GOOD, LEVEL_FAIR, LEVEL_POOR, LEVEL_NOT_MEASURED}


# --------------------------------------------------------------------------- #
# the rules
# --------------------------------------------------------------------------- #

def _rows(config):
    return {r.sample: r for r in
            qt.gather_qc_table(config=config, main_dir=None).rows}


def test_status_and_cells_keep_their_own_thresholds(tmp_path):
    """The status reads Complete from 70% and Review from 50%; the rate
    cells are good from 80% and fair from 50%. A rate of 75% is therefore
    a Complete status beside a fair cell. Both rules are Dash's, kept for
    the project owner (Open questions of plan 3c)."""
    root = str(tmp_path)
    for sample, classified in (("barcode01", 80), ("barcode02", 75),
                               ("barcode03", 70), ("barcode04", 69),
                               ("barcode05", 50), ("barcode06", 49)):
        write_kreport(root, sample, classified, 100 - classified)
    _backdate(root)
    rows = _rows({"results_output_directory": root})
    got = {s: (r.rate_cumul.value, r.rate_cumul.level, r.status)
           for s, r in rows.items()}
    assert got == {
        "barcode01": (80.0, LEVEL_GOOD, "complete"),
        "barcode02": (75.0, LEVEL_FAIR, "complete"),
        "barcode03": (70.0, LEVEL_FAIR, "complete"),
        "barcode04": (69.0, LEVEL_FAIR, "review"),
        "barcode05": (50.0, LEVEL_FAIR, "review"),
        "barcode06": (49.0, LEVEL_POOR, "issue"),
    }
    assert (qt.CELL_RATE_BANDS, qt.STATUS_BANDS, qt.MEAN_Q_BANDS) == (
        (50.0, 80.0), (50.0, 70.0), (10.0, 15.0))
    assert rows["barcode02"].rate_cumul.text == "75.0%"
    assert rows["barcode02"].status_label == "Complete"


def test_status_rank_orders_issue_first(trees):
    # No Data has no classification rate to rank: its rank is None, which a
    # sort places last in either direction, as any value not measured.
    assert qt.STATUS_RANKS == {"issue": 0, "review": 1, "complete": 2}
    assert qt.STATUS_LABELS == {"complete": "Complete", "review": "Review",
                                "issue": "Issue", "no_data": "No Data"}
    rows = qt.gather_qc_table(config=trees["nanoplot"], main_dir=None).rows
    ordered = sorted(rows, key=lambda r: (r.status_rank is None,
                                          r.status_rank or 0, r.position))
    assert [(r.sample, r.status) for r in ordered] == [
        ("barcode03", "issue"), ("barcode02", "review"),
        ("barcode01", "complete"), ("barcode04", "no_data"),
        ("barcode05", "no_data")]
    assert all(r.status_rank == qt.STATUS_RANKS.get(r.status) for r in rows)
    assert [r.status_rank for r in rows if r.status == "no_data"] == [None, None]


def test_a_rate_without_kraken2_reads_is_not_measured(trees):
    """C3: a sample whose reads were counted by its QC tool but that has no
    Kraken2 report has filtered reads and no rate; its status is No Data,
    not the Issue of a 0% rate. A report that counts no reads is a measured
    count of 0 and still no rate."""
    fastp = _rows(trees["fastp"])["barcode03"]
    assert (fastp.reads_cumul, fastp.reads_latest) == (400, None)
    assert fastp.rate_cumul == qt.Banded(None, NO_VALUE_TEXT,
                                         LEVEL_NOT_MEASURED, "Not measured")
    assert fastp.rate_latest.value is None
    assert (fastp.status, fastp.status_label) == ("no_data", "No Data")
    empty = _rows(trees["nanoplot"])["barcode05"]
    assert (empty.reads_cumul, empty.reads_latest) == (0, 0)
    assert empty.rate_cumul.text == NO_VALUE_TEXT
    assert empty.rate_latest.text == NO_VALUE_TEXT
    assert empty.status == "no_data"


def test_fastp_mean_quality_is_not_measured(trees):
    """Ruling P3: fastp reports no mean read quality; the cell is not
    measured, with the text Dash's cell shows for a null value."""
    for row in _rows(trees["fastp"]).values():
        assert row.mean_q == qt.Banded(None, "--", LEVEL_NOT_MEASURED,
                                       "Not measured")
    nano = _rows(trees["nanoplot"])
    assert [nano[s].mean_q.text for s in ("barcode01", "barcode02",
                                          "barcode03")] == ["16.2", "12", "8.5"]
    assert nano["barcode01"].mean_q.value == pytest.approx(16.2)


def test_rows_follow_the_sample_list_and_name_the_controls(tmp_path):
    root = str(tmp_path)
    for sample in ("barcode02", "unclassified", "barcode10", "NTC"):
        write_kreport(root, sample, 9, 1)
    _backdate(root)
    from nanometa_live.core.utils.sample_detector import get_available_samples
    order = [s for s in get_available_samples(root) if s != "All Samples"]
    config = {"results_output_directory": root,
              "negative_control_samples": ["barcode10"]}
    rows = qt.gather_qc_table(config=config, main_dir=None).rows
    assert [r.sample for r in rows] == order
    by = {r.sample: r for r in rows}
    assert by["unclassified"].display_name == "unclassified (no barcode)"
    assert {s for s, r in by.items() if r.negative_control} == {
        "barcode10", "NTC"}


def test_states(tmp_path, monkeypatch):
    # Epoch 0: each call reads the folder (the memo has its own tests).
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    missing =qt.gather_qc_table(config={}, main_dir=str(tmp_path / "none"))
    assert (missing.state, missing.rows) == ("no_results", ())
    assert missing.message == qt.NO_RESULTS_MESSAGE
    empty = qt.gather_qc_table(config={}, main_dir=str(tmp_path))
    assert (empty.state, empty.rows, empty.message) == (
        "empty", (), qt.EMPTY_MESSAGE)

    write_kreport(str(tmp_path), "barcode01", 9, 1)
    _backdate(str(tmp_path))

    def fail(main_dir):
        raise OSError("disk unreadable")

    monkeypatch.setattr(qt, "sample_statistics_records", fail)
    error = qt.gather_qc_table(config={}, main_dir=str(tmp_path))
    assert (error.state, error.rows) == ("error", ())
    assert "disk unreadable" in error.message


def test_the_view_is_plain_data(trees):
    table = qt.gather_qc_table(config=trees["fastp"], main_dir=None)
    assert dataclasses.is_dataclass(table)
    json.dumps(dataclasses.asdict(table))
    import sys
    assert "pydantic" not in vars(qt) and "fastapi" not in vars(qt)
    assert sys.modules["nanometa_live.viewmodels.qc_table"] is qt


def test_latest_batch_builds_no_unreadable_list(tmp_path, monkeypatch):
    """The latest-batch horizon is read with ``load_kraken_latest_batch``,
    which builds no unreadable-reports list: a malformed newest batch
    report leaves the verdict's list alone and is named by no load the
    table makes. (Its latest cells are not measured: C15.)"""
    root = str(tmp_path)
    write_kreport(root, "barcode01", 80, 20,
                  name="barcode01.cumulative.kraken2.report.txt")
    _write(os.path.join(root, "kraken2", "barcode01_batch3.kraken2.report.txt"),
           "this is not a kraken2 report at all\n")
    _backdate(root)
    bad = os.path.join(root, "kraken2", "barcode01_batch3.kraken2.report.txt")

    seen, collected = [], []
    real_latest, real_collect = cl.load_kraken_latest_batch, cl._collect_issue

    def latest(main_dir, sample):
        frame = real_latest(main_dir, sample)
        seen.append(cl.unreadable_reports_of(frame))
        return frame

    def collect(filepath, issues):
        if issues is not None:
            collected.append(os.path.realpath(filepath))
        return real_collect(filepath, issues)

    monkeypatch.setattr(cl, "load_kraken_latest_batch", latest)
    monkeypatch.setattr(cl, "_collect_issue", collect)
    row = qt.gather_qc_table(config={}, main_dir=root).rows[0]
    assert seen == [()]
    assert os.path.realpath(bad) not in collected
    assert cl.unreadable_reports_of(cl.load_kraken_data(root)) == ()
    assert (row.reads_cumul, row.rate_cumul.text) == (100, "80.0%")
    assert (row.reads_latest, row.rate_latest.text) == (None, NO_VALUE_TEXT)


def _latest(root):
    clear_all_loader_caches()
    _backdate(root)
    return {r.sample: r for r in
            qt.gather_qc_table(config={}, main_dir=root).rows}


@pytest.mark.parametrize("layout", ["flat", "incremental"])
def test_a_present_but_unreadable_latest_batch_is_not_measured(tmp_path,
                                                               layout):
    """C15: the latest-batch horizon is the cumulative only for a sample
    without per-batch reports. A newest batch report that cannot be read
    leaves the latest cells not measured; Dash showed the cumulative
    figures there as the latest batch's."""
    root = str(tmp_path)
    if layout == "flat":
        write_kreport(root, "barcode01", 80, 20,
                      name="barcode01.cumulative.kraken2.report.txt")
        write_kreport(root, "barcode01", 30, 10,
                      name="barcode01_batch1.kraken2.report.txt")
        bad = "barcode01_batch2.kraken2.report.txt"
    else:
        write_increment(root, "barcode01", 1, 80, 20)
        bad = "barcode01/batch_reports/batch_2.kraken2.report.txt"
    _write(os.path.join(root, "kraken2", bad),
           "this is not a kraken2 report at all\n")
    # A sample with only a cumulative report keeps latest = cumulative.
    write_kreport(root, "barcode02", 60, 40,
                  name="barcode02.cumulative.kraken2.report.txt")
    rows = _latest(root)
    row = rows["barcode01"]
    assert row.reads_cumul == 100
    assert (row.reads_latest, row.rate_latest) == (None, qt.Banded(
        None, NO_VALUE_TEXT, LEVEL_NOT_MEASURED, "Not measured"))
    assert (rows["barcode02"].reads_latest,
            rows["barcode02"].rate_latest.text) == (100, "60.0%")


@pytest.mark.parametrize("layout", ["flat", "incremental"])
def test_a_zero_read_latest_batch_is_not_measured(tmp_path, layout):
    """C15: a newest batch report that counts no reads gives no latest
    figures; it is not replaced by the cumulative ones."""
    root = str(tmp_path)
    if layout == "flat":
        write_kreport(root, "barcode01", 70, 30,
                      name="barcode01.cumulative.kraken2.report.txt")
        write_kreport(root, "barcode01", 0, 0,
                      name="barcode01_batch2.kraken2.report.txt")
    else:
        write_increment(root, "barcode01", 1, 70, 30)
        write_increment(root, "barcode01", 2, 0, 0)
    row = _latest(root)["barcode01"]
    assert (row.reads_cumul, row.rate_cumul.text) == (100, "70.0%")
    assert (row.reads_latest, row.rate_latest.text) == (None, NO_VALUE_TEXT)
    assert row.status == "complete"


# --------------------------------------------------------------------------- #
# the memo
# --------------------------------------------------------------------------- #

@pytest.fixture
def table_memo(monkeypatch):
    qt.clear_qc_table_memo()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    yield loader_utils
    qt.clear_qc_table_memo()


def _counted(config, main_dir=None):
    with patch.object(qt, "build_qc_table", wraps=qt.build_qc_table) as build:
        table = qt.gather_qc_table(config=config, main_dir=main_dir)
    return table, build.call_count


def test_one_build_per_epoch(trees, table_memo, monkeypatch):
    config = trees["nanoplot"]
    first, built = _counted(config)
    assert built == 1
    again, built = _counted(config)
    assert (again is first, built) == (True, 0)
    # Dash and the API share the key: another tab's configuration, with a
    # declared negative control, reads the same build.
    marked, built = _counted(dict(config, negative_control_samples=["barcode02"]))
    assert built == 0
    assert [r.sample for r in marked.rows if r.negative_control] == ["barcode02"]
    assert not any(r.negative_control for r in first.rows)
    monkeypatch.setattr(table_memo, "_freshness_epoch", 6)
    assert _counted(config)[1] == 1
    # Epoch 0: the freshness check never ran here; the memo is bypassed.
    monkeypatch.setattr(table_memo, "_freshness_epoch", 0)
    assert [_counted(config)[1] for _ in range(2)] == [1, 1]
    # At most four folders and epochs are kept.
    for epoch in range(10, 16):
        monkeypatch.setattr(table_memo, "_freshness_epoch", epoch)
        _counted(config)
    assert len(qt._table_memo) == 4


def test_a_table_with_an_error_is_not_kept(trees, table_memo, monkeypatch):
    def fail(main_dir):
        raise OSError("unreadable")

    monkeypatch.setattr(qt, "sample_statistics_records", fail)
    table, built = _counted(trees["nanoplot"])
    assert (table.state, built) == ("error", 1)
    assert _counted(trees["nanoplot"])[1] == 1
    assert not qt._table_memo


def test_concurrent_first_readers_build_once(trees, table_memo, monkeypatch):
    built, entered = [], threading.Event()
    real = qt.build_qc_table

    def build(main_dir):
        built.append(main_dir)
        entered.set()
        time.sleep(0.2)   # the other readers arrive while this one builds
        return real(main_dir)

    monkeypatch.setattr(qt, "build_qc_table", build)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(qt.gather_qc_table(config=trees["nanoplot"], main_dir=None))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(t is out[0] for t in out)


def test_a_hit_does_not_wait_behind_another_keys_build(trees, table_memo,
                                                       monkeypatch):
    """A hit on folder A returns while folder B's build is held (review of
    Task 4: the per-key lock was not pinned)."""
    config_a, config_b = trees["nanoplot"], trees["seqkit"]
    held = os.path.realpath(config_b["results_output_directory"])
    first = qt.gather_qc_table(config=config_a, main_dir=None)
    entered, release = threading.Event(), threading.Event()
    real = qt.build_qc_table

    def build(main_dir):
        if os.path.realpath(main_dir) == held:
            entered.set()
            release.wait(10)
        return real(main_dir)

    monkeypatch.setattr(qt, "build_qc_table", build)
    builder = threading.Thread(
        target=lambda: qt.gather_qc_table(config=config_b, main_dir=None))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(
        qt.gather_qc_table(config=config_a, main_dir=None)))
    try:
        assert entered.wait(5)
        reader.start()
        reader.join(2)
        assert not reader.is_alive(), "the hit waited behind B's build"
        assert out[0] is first
    finally:
        release.set()
        builder.join()
        if reader.ident is not None:
            reader.join()


def test_memo_is_reset_by_both_paths(trees, table_memo):
    from scripts.perf import instrument
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _counted(trees["nanoplot"])
        assert qt._table_memo
        reset()
        assert not qt._table_memo, reset
