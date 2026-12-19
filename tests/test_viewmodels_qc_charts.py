"""The QC tab's four processing charts as a view (plan 3c, Task 5).

``viewmodels/qc_charts.py`` holds the series behind the charts:
cumulative sequences and cumulative base pairs against the samples' file
times, sequences and base pairs per sample. Dash (Task 10) builds its
figures from the view and ``GET /qc/charts`` (Task 6) sends it.

The oracle compares the x values, y values and titles of the four figures
that ``update_qc_plots`` (``app/tabs/qc_tab.py``) drew before Task 10 made
it draw the view with the view, over generated fastp, SeqKit and
Kraken2-only trees. The expected side is kept apart (``dash_figures``,
``dash_series``): the figures were produced by running the callback through
``get_callback_fn``, and Task 10 recorded them in
``tests/fixtures/qc_oracle/charts.json`` before it changed the callback
(ruling P2). The oracle excludes only the named corrections:
C1 on the Kraken2-only tree, where Dash draws reads times 1500 as base
pairs and the view draws none (checked to be exactly that before it is
left out).
"""
import dataclasses
import inspect
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils import qc_loaders
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.viewmodels import qc_charts as qc

pytestmark = pytest.mark.unit


# --------------------------------------------------------------------------- #
# generated trees
# --------------------------------------------------------------------------- #

def _write(path, text, age=30):
    """Write ``text`` and date the file ``age`` seconds back."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    _date(path, age)


def _date(path, age):
    when = time.time() - age
    os.utime(path, (when, when))


def _kreport_text(classified, unclassified):
    total = classified + unclassified
    pc, pu = classified * 100 / total, unclassified * 100 / total
    return (f"{pu:.2f}\t{unclassified}\t{unclassified}\tU\t0\tunclassified\n"
            f"{pc:.2f}\t{classified}\t0\tR\t1\troot\n"
            f"{pc:.2f}\t{classified}\t{classified}\tS\t562\t  Escherichia coli\n")


def write_kreport(root, rel, classified, unclassified, age=30):
    _write(os.path.join(root, "kraken2", rel),
           _kreport_text(classified, unclassified), age)


def write_fastp(root, sample, *, after, bases, age):
    _write(os.path.join(root, "fastp", f"{sample}.fastp.json"), json.dumps({
        "summary": {
            "before_filtering": {"total_reads": after + 50,
                                 "total_bases": bases + 50_000},
            "after_filtering": {"total_reads": after, "total_bases": bases,
                                "q20_bases": bases // 2,
                                "q30_bases": bases // 3,
                                "gc_content": 0.47}}}), age)


_SEQKIT_HEADER = ("file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\t"
                  "max_len\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\tN50\n")


def _seqkit_text(sample, reads, bases, header=_SEQKIT_HEADER):
    if "sum_len" not in header:
        return header + f"{sample}.fastq.gz\tFASTQ\tDNA\t{reads}\n"
    return header + (f"{sample}.chopped.fastq.gz\tFASTQ\tDNA\t{reads}\t"
                     f"{bases}\t200\t1000.0\t9000\t80.0\t60.0\t12.0\t49.0\t"
                     "1500\n")


def tree_fastp(root):
    # Time order (barcode02, barcode01, barcode03) is not name order.
    write_fastp(root, "barcode01", after=800, bases=1_040_000, age=300)
    write_fastp(root, "barcode02", after=1000, bases=1_300_000, age=600)
    write_fastp(root, "barcode03", after=400, bases=520_000, age=100)
    write_fastp(root, "barcode04", after=0, bases=0, age=200)   # no reads
    write_kreport(root, "barcode01.kraken2.report.txt", 600, 100)  # unused


def tree_seqkit(root):
    _write(os.path.join(root, "seqkit", "barcode01.tsv"),
           _seqkit_text("barcode01", 100, 100_000), 300)
    _write(os.path.join(root, "seqkit", "run.2.tsv"),
           _seqkit_text("run.2", 250, 240_000), 500)
    _write(os.path.join(root, "seqkit", "barcode03.tsv"),
           _seqkit_text("barcode03", 0, 0), 400)               # no reads
    write_kreport(root, "barcode01.kraken2.report.txt", 95, 5)   # unused


def tree_kraken2(root):
    write_kreport(root, "barcode01.kraken2.report.txt", 600, 200, age=300)
    write_kreport(root, "barcode02.kraken2.report.txt", 90, 10, age=500)
    write_kreport(root, "barcode03.kraken2.report.txt", 40, 360, age=100)


def tree_empty(root):
    os.makedirs(os.path.join(root, "kraken2"))


TREES = {"fastp": tree_fastp, "seqkit": tree_seqkit,
         "kraken2": tree_kraken2, "empty": tree_empty}


@pytest.fixture(autouse=True)
def _fresh_loaders():
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name, make in TREES.items():
        root = tmp_path_factory.mktemp(f"qcc_{name}")
        make(str(root))
        built[name] = {"results_output_directory": str(root)}
    return built


def _charts(config):
    return qc.gather_qc_charts(config=config, main_dir=None)


# --------------------------------------------------------------------------- #
# the expected side: the Dash charts as they were before Task 10
# --------------------------------------------------------------------------- #

#: What Dash's ``update_qc_plots`` drew over these trees, recorded before
#: Task 10 made it draw the view (ruling P2): each figure's title, the x and
#: y values of its trace and its annotations. A time on the two charts over
#: time is recorded as the file whose modification time Dash printed
#: (``mtime:<path under the results folder>``), or ``request-time`` for a
#: point Dash placed at the time of the request; ``dash_series`` prints the
#: file's time again, so the record does not depend on when a tree was built.
RECORDED = json.loads(
    (Path(__file__).parent / "fixtures" / "qc_oracle" / "charts.json")
    .read_text(encoding="utf-8"))


def dash_figures(key, selection=None):
    """The recorded summary of Dash's four figures for ``key``."""
    if selection is not None:
        return RECORDED["selection"][f"{key}|{selection}"]
    return RECORDED[key] if key in RECORDED else RECORDED["draw"][key]


#: How Dash printed a time on the x axis (``build_qc_figures``), written
#: out here so that the oracle does not read the view's own format.
DASH_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _time(token, root):
    if token.startswith("mtime:"):
        path = os.path.join(root, token[len("mtime:"):])
        return datetime.fromtimestamp(os.path.getmtime(path)).strftime(
            DASH_TIME_FORMAT)
    return token


def dash_series(figures, config):
    """What each of Dash's four figures drew: its title and its x and y
    values, in the order cumulative reads, cumulative bases, reads per
    sample, bases per sample; times printed from the files of ``config``'s
    results folder."""
    root = config["results_output_directory"]
    keys = ("cumul_reads", "cumul_bases", "reads", "bases")
    out = {"titles": tuple(figures["titles"])}
    for i, (key, xy) in enumerate(zip(keys, figures["xy"])):
        xs, ys = xy
        if i < 2:
            xs = [_time(x, root) for x in xs]
        out[key] = (list(xs), list(ys))
    return out


# --------------------------------------------------------------------------- #
# the view side
# --------------------------------------------------------------------------- #

def view_series(charts):
    pts, bars = charts.points, charts.bars
    return {
        "titles": qc.CHART_TITLES,
        "cumul_reads": ([p.at_text for p in pts], [p.cumul_reads for p in pts]),
        "cumul_bases": ([p.at_text for p in pts], [p.cumul_bases for p in pts]),
        "reads": ([b.sample for b in bars], [b.reads for b in bars]),
        "bases": ([b.sample for b in bars], [b.bases for b in bars]),
    }


def _c1_exclusions(dash, view, charts):
    """C1: on a Kraken2-only tree Dash draws reads times 1500 as base pairs;
    the view draws none. Checked to be exactly that before it is left
    out."""
    if charts.source != qc.SOURCE_KRAKEN2:
        return set()
    reads = dash["reads"][1]
    assert dash["bases"] == (dash["reads"][0], [r * 1500 for r in reads])
    assert dash["cumul_bases"][1] == [r * 1500 for r in dash["cumul_reads"][1]]
    assert dash["cumul_bases"][0] == dash["cumul_reads"][0]
    assert view["bases"][1] == [None] * len(reads)
    assert view["cumul_bases"][1] == [None] * len(reads)
    return {"cumul_bases", "bases"}


def compare(figures, charts, config):
    """Assert the view draws what Dash drew; return the fields left out."""
    assert charts.state == qc.STATE_OK
    dash, view = dash_series(figures, config), view_series(charts)
    skip = _c1_exclusions(dash, view, charts)
    for key in dash:
        if key not in skip:
            assert view[key] == dash[key], key
    return skip


EXPECTED = {
    "fastp": (qc.SOURCE_FASTP, set(),
              ["barcode02", "barcode01", "barcode03"]),
    "seqkit": (qc.SOURCE_SEQKIT, set(), ["run.2", "barcode01"]),
    "kraken2": (qc.SOURCE_KRAKEN2, {"cumul_bases", "bases"},
                ["barcode02", "barcode01", "barcode03"]),
}


@pytest.mark.parametrize("tree", sorted(EXPECTED))
def test_the_charts_draw_what_dash_draws(trees, tree):
    charts = _charts(trees[tree])
    source, excluded, order = EXPECTED[tree]
    assert charts.source == source
    assert compare(dash_figures(tree), charts, trees[tree]) == excluded
    assert [b.sample for b in charts.bars] == order


def test_an_empty_tree_states_dashs_message(trees):
    annotation = dash_figures("empty")["annotations"][0][0]
    charts = _charts(trees["empty"])
    assert (charts.state, charts.points, charts.bars) == ("empty", (), ())
    assert charts.message == annotation.replace("<br>", " ")
    assert (charts.source, charts.caption, charts.bases_note) == (
        "none", "", None)


# --------------------------------------------------------------------------- #
# the corrections
# --------------------------------------------------------------------------- #

def test_kraken_only_base_pairs_are_not_measured(trees):
    """C1: a Kraken2 report counts reads; with nothing else on disk the base
    pairs are not measured, never reads times 1500 and never 0."""
    charts = _charts(trees["kraken2"])
    assert charts.source == "kraken2"
    assert [b.reads for b in charts.bars] == [100, 800, 400]
    assert all(b.bases is None for b in charts.bars)
    assert all(p.cumul_bases is None for p in charts.points)
    assert [p.cumul_reads for p in charts.points] == [100, 900, 1300]
    assert charts.bases_note == qc.BASES_NOTE_KRAKEN2
    assert "not measured" in charts.bases_note
    # fastp and SeqKit measure bases: no note.
    assert _charts(trees["fastp"]).bases_note is None
    assert _charts(trees["seqkit"]).bases_note is None
    # Dash drew the estimate before Task 10.
    dash = dash_series(dash_figures("kraken_only"), trees["kraken2"])
    assert dash["bases"][1] == [150_000, 1_200_000, 600_000]


def test_seqkit_without_a_total_length_has_no_bases(tmp_path):
    """SeqKit statistics without ``sum_len`` measure no bases: None with a
    note, where Dash draws 0."""
    root = str(tmp_path)
    header = "file\tformat\ttype\tnum_seqs\n"
    _write(os.path.join(root, "seqkit", "barcode01.tsv"),
           _seqkit_text("barcode01", 120, None, header), 60)
    charts = _charts({"results_output_directory": root})
    assert charts.source == "seqkit"
    assert [(b.reads, b.bases) for b in charts.bars] == [(120, None)]
    assert charts.points[0].cumul_bases is None
    assert charts.bases_note == qc.BASES_NOTE_SEQKIT


def test_kraken_fallback_goes_through_the_loader(tmp_path, monkeypatch):
    """C5: the Kraken2 fallback loads each sample with ``load_kraken_data``.
    A report inside its stability window is not read (Dash's
    ``pd.read_csv`` read it), and the view itself never calls
    ``pd.read_csv``: with the loader caches warm it builds the same charts
    while ``pd.read_csv`` raises.

    The epoch is pinned to 0, the memo's bypass: an earlier test may have
    moved it, and ``clear_all_loader_caches`` does not reset it, so the
    warm call would otherwise be a memo hit that reaches no loader. The
    report inside its window is dated 30 s in the future, so it cannot
    settle while the test runs."""
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    root = str(tmp_path)
    write_kreport(root, "barcode01.kraken2.report.txt", 70, 30, age=120)
    write_kreport(root, "barcode02.kraken2.report.txt", 50, 50, age=-30)
    config = {"results_output_directory": root}
    dash = dash_series(dash_figures("unsettled"), config)
    assert sorted(dash["reads"][0]) == ["barcode01", "barcode02"]

    clear_all_loader_caches()
    callers, real = [], pd.read_csv

    def recording(*args, **kwargs):
        callers.append(sys._getframe(1).f_globals.get("__name__"))
        return real(*args, **kwargs)

    with patch.object(pd, "read_csv", recording):
        cold = _charts(config)
    assert [(b.sample, b.reads) for b in cold.bars] == [("barcode01", 100)]
    assert callers and set(callers) == {
        "nanometa_live.core.utils.classification_loaders"}

    def refuse(*args, **kwargs):
        raise AssertionError("pd.read_csv called")

    with patch.object(pd, "read_csv", refuse), \
            patch.object(qc, "load_kraken_data",
                         wraps=qc.load_kraken_data) as loads:
        warm = _charts(config)
    assert loads.call_count == 2   # the warm build reached the loader
    assert warm == cold


def test_kraken_fallback_counts_a_real_time_sample(tmp_path):
    """Through the loader the incremental layout's batch reports (deltas)
    count; Dash's glob of the top-level ``kraken2/`` folder found none and
    drew nothing."""
    root = str(tmp_path)
    for batch, (c, u) in enumerate(((80, 20), (30, 70)), start=1):
        write_kreport(root, f"barcode01/batch_reports/batch_{batch}"
                      ".kraken2.report.txt", c, u, age=100 - batch)
        _write(os.path.join(root, "kraken2", "barcode01", "stats",
                            f"batch_{batch}_report_stats.json"),
               json.dumps({"batch_id": batch}), 100)
    config = {"results_output_directory": root}
    annotation = dash_figures("real_time")["annotations"][2][0]
    assert annotation.startswith("No processed data available.")
    charts = _charts(config)
    assert [(b.sample, b.reads, b.bases) for b in charts.bars] == [
        ("barcode01", 200, None)]
    newest = os.path.getmtime(os.path.join(
        root, "kraken2", "barcode01", "batch_reports",
        "batch_2.kraken2.report.txt"))
    assert charts.points[0].at == pytest.approx(newest, abs=1e-3)


def test_kraken_fallback_resolves_each_samples_tier(tmp_path):
    """Each sample is read from its own best report (CLAUDE.md, finding
    L1). Dash chose one tier for the whole folder: once any sample had a
    cumulative report, a sample with only a standard report was dropped."""
    root = str(tmp_path)
    write_kreport(root, "barcode01.cumulative.kraken2.report.txt", 90, 10,
                  age=200)
    write_kreport(root, "barcode02.kraken2.report.txt", 30, 20, age=100)
    config = {"results_output_directory": root}
    assert dash_series(dash_figures("tiers"), config)["reads"] == (
        ["barcode01"], [100])
    charts = _charts(config)
    assert [(b.sample, b.reads) for b in charts.bars] == [
        ("barcode01", 100), ("barcode02", 50)]


@pytest.mark.xfail(strict=True, reason=(
    "QC-98, carried over: freshness_map matches top-level kraken2/ files by "
    "substring, so S1 also takes the time of S10's report"))
def test_a_per_file_sample_is_dated_by_its_own_files(tmp_path):
    """A Kraken2 point is dated by its own sample's output. In ``per_file``
    mode a sample named S1 is a substring of S10, and the freshness map
    gives S1 the newer time of S10's report (open, recorded in the plan 3c
    note; the sample selector's ages use the same map)."""
    root = str(tmp_path)
    write_kreport(root, "S1.kraken2.report.txt", 60, 40, age=300)
    write_kreport(root, "S10.kraken2.report.txt", 30, 20, age=100)
    charts = _charts({"results_output_directory": root,
                      "sample_handling": "per_file"})
    s1 = os.path.getmtime(os.path.join(root, "kraken2", "S1.kraken2.report.txt"))
    at = {p.sample: p.at for p in charts.points}
    assert sorted(at) == ["S1", "S10"]
    assert at["S1"] == pytest.approx(s1, abs=1e-3)


def test_a_sample_without_a_file_time_has_a_bar_and_no_point(tmp_path):
    """A sample whose newest Kraken2 output the freshness map cannot date
    (a cumulative report nested in the sample's folder, which the map does
    not scan) is drawn in the
    per-sample charts and not over time, and the caption says so."""
    root = str(tmp_path)
    write_kreport(root, "barcode01.kraken2.report.txt", 60, 40, age=200)
    write_kreport(root, "barcode02/barcode02.cumulative.kraken2.report.txt",
                  30, 20, age=100)
    # The folder the incremental classifier publishes first names the
    # sample (sample_detector._NESTED_SAMPLE_SUBDIRS).
    os.makedirs(os.path.join(root, "kraken2", "barcode02", "reports"))
    charts = _charts({"results_output_directory": root})
    assert [(b.sample, b.reads) for b in charts.bars] == [
        ("barcode01", 100), ("barcode02", 50)]
    assert [p.sample for p in charts.points] == ["barcode01"]
    assert charts.caption.endswith(
        "1 sample has no recorded file time and appears in the per-sample "
        "charts only.")


def test_a_sample_without_a_file_time_has_no_point(tmp_path, monkeypatch):
    """A SeqKit sample with neither ``seqkit/<sample>.tsv`` nor a
    ``batch_stats`` folder has no file time. ``seqkit_plot_rows`` (Dash's
    helper until Task 10) dates it with the current time, which
    the memo would keep for the whole epoch; the view gives it a bar and
    no point, and the caption says so. Reached here by a frame whose file
    is gone (the loader's frame is patched in both namespaces)."""
    root = str(tmp_path)
    _write(os.path.join(root, "seqkit", "barcode01.tsv"),
           _seqkit_text("barcode01", 100, 100_000), 300)
    frame = pd.DataFrame([
        {"file": "barcode01.fastq.gz", "sample": "barcode01",
         "num_seqs": 100, "sum_len": 100_000},
        {"file": "barcode02.fastq.gz", "sample": "barcode02",
         "num_seqs": 40, "sum_len": 30_000},   # no file on disk
    ])
    monkeypatch.setattr(qc, "load_seqkit_stats", lambda *a, **k: frame)
    config = {"results_output_directory": root}
    dash = dash_series(dash_figures("undated"), config)
    charts = _charts(config)
    assert [(b.sample, b.reads, b.bases) for b in charts.bars] == [
        ("barcode01", 100, 100_000), ("barcode02", 40, 30_000)]
    assert [(p.sample, p.cumul_reads, p.cumul_bases)
            for p in charts.points] == [("barcode01", 100, 100_000)]
    file_time = os.path.getmtime(os.path.join(root, "seqkit", "barcode01.tsv"))
    assert charts.points[0].at == pytest.approx(file_time, abs=1e-3)
    assert charts.caption.endswith(
        "1 sample has no recorded file time and appears in the per-sample "
        "charts only.")
    assert charts.bases_note is None
    # Oracle, with this case excluded: Dash's bars agree; its over-time
    # charts carried one more point, barcode02 placed at the request time,
    # which the view leaves out.
    assert dash["cumul_reads"][0][1] == "request-time"
    view = view_series(charts)
    assert dash["reads"] == view["reads"] and dash["bases"] == view["bases"]
    for key in ("cumul_reads", "cumul_bases"):
        assert (dash[key][0][:1], dash[key][1][:1]) == view[key]
        assert len(dash[key][0]) == 2
    assert dash["cumul_reads"][1] == [100, 140]


def test_a_seqkit_point_is_dated_by_its_files_own_time(tmp_path,
                                                       monkeypatch):
    """The point's time is the time read from the sample's file, one stat
    per sample, never the time ``seqkit_plot_rows`` attached to the row:
    when the file appears between the helper's stat and the view's, the
    helper's row carries the request time. Simulated by a helper whose
    rows carry another time."""
    root = str(tmp_path)
    _write(os.path.join(root, "seqkit", "barcode01.tsv"),
           _seqkit_text("barcode01", 100, 100_000), 300)
    real = qc.seqkit_plot_rows

    def request_time(frame, seqkit_dir):
        rows = real(frame, seqkit_dir)
        for row in rows:
            row["Time"] = datetime.now()
        return rows

    monkeypatch.setattr(qc, "seqkit_plot_rows", request_time)
    charts = _charts({"results_output_directory": root})
    file_time = os.path.getmtime(os.path.join(root, "seqkit", "barcode01.tsv"))
    assert charts.points[0].at == file_time


@pytest.mark.parametrize("tree,label,timed_by", [
    ("fastp", "fastp", "fastp report"),
    ("seqkit", "SeqKit", "SeqKit statistics"),
    ("kraken2", "Kraken2", "newest Kraken2 output"),
])
def test_caption_names_the_source_and_says_all_samples(trees, tree, label,
                                                       timed_by):
    """C6: the caption names the source, says the charts cover all samples
    whatever sample is selected, and that a point over time is one sample
    at its file's time."""
    caption = _charts(trees[tree]).caption
    assert caption.startswith(f"Source: {label}, ")
    assert ("The charts cover all samples, whatever sample is selected."
            in caption)
    assert ("In the two charts over time each point is one sample, placed "
            f"at the time of its {timed_by};") in caption
    assert "no recorded file time" not in caption
    assert qc.charts_caption("none") == ""


def test_the_selected_sample_does_not_change_the_charts(trees):
    """Dash took the selected sample and did not use it; the view takes
    none, so one build serves every selection."""
    for tree in ("fastp", "kraken2"):
        config = trees[tree]
        everyone = dash_series(dash_figures(tree, "All Samples"), config)
        one = dash_series(dash_figures(tree, "barcode01"), config)
        assert one == everyone
    assert list(inspect.signature(qc.gather_qc_charts).parameters) == [
        "config", "main_dir"]
    with_selection = dict(trees["fastp"], selected_sample="barcode01")
    assert _charts(with_selection) == _charts(trees["fastp"])


# --------------------------------------------------------------------------- #
# states and shape
# --------------------------------------------------------------------------- #

def test_states(trees, tmp_path, monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    missing = qc.gather_qc_charts(config={}, main_dir=str(tmp_path / "none"))
    assert (missing.state, missing.message, missing.source) == (
        "no_results", qc.NO_RESULTS_MESSAGE, "none")
    assert (missing.points, missing.bars) == ((), ())

    def fail(main_dir):
        raise OSError("disk unreadable")

    monkeypatch.setattr(qc_loaders, "load_fastp_per_sample", fail)
    monkeypatch.setattr(qc, "load_fastp_per_sample", fail)
    # Dash titled four figures with the error before Task 10.
    assert set(dash_figures("error")["titles"]) == {"Error: disk unreadable"}
    error = _charts(trees["fastp"])
    assert (error.state, error.points, error.bars) == ("error", (), ())
    assert error.message == qc.ERROR_PREFIX + "disk unreadable"


def test_the_view_is_plain_data(trees):
    charts = _charts(trees["fastp"])
    assert dataclasses.is_dataclass(charts)
    json.dumps(dataclasses.asdict(charts))
    assert all(isinstance(p.at, float) for p in charts.points)
    assert "pydantic" not in vars(qc) and "fastapi" not in vars(qc)
    assert "read_csv(" not in inspect.getsource(qc)


# --------------------------------------------------------------------------- #
# the memo
# --------------------------------------------------------------------------- #

@pytest.fixture
def charts_memo(monkeypatch):
    qc.clear_qc_charts_memo()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    yield loader_utils
    qc.clear_qc_charts_memo()


def _counted(config):
    with patch.object(qc, "build_qc_charts", wraps=qc.build_qc_charts) as b:
        charts = _charts(config)
    return charts, b.call_count


def test_one_build_per_epoch(trees, charts_memo, monkeypatch):
    config = trees["fastp"]
    first, built = _counted(config)
    assert built == 1
    again, built = _counted(config)
    assert (again is first, built) == (True, 0)
    # Another tab's configuration on the same folder reads the same build.
    other, built = _counted(dict(config, negative_control_samples=["x"]))
    assert (other is first, built) == (True, 0)
    monkeypatch.setattr(charts_memo, "_freshness_epoch", 6)
    assert _counted(config)[1] == 1
    # Epoch 0: the freshness check never ran here; the memo is bypassed.
    monkeypatch.setattr(charts_memo, "_freshness_epoch", 0)
    assert [_counted(config)[1] for _ in range(2)] == [1, 1]
    # At most four folders and epochs are kept.
    for epoch in range(10, 16):
        monkeypatch.setattr(charts_memo, "_freshness_epoch", epoch)
        _counted(config)
    assert len(qc._charts_memo) == 4


def test_a_chart_set_with_an_error_is_not_kept(trees, charts_memo,
                                               monkeypatch):
    def fail(main_dir):
        raise OSError("unreadable")

    monkeypatch.setattr(qc, "load_fastp_per_sample", fail)
    charts, built = _counted(trees["fastp"])
    assert (charts.state, built) == ("error", 1)
    assert _counted(trees["fastp"])[1] == 1
    assert not qc._charts_memo


def test_concurrent_first_readers_build_once(trees, charts_memo, monkeypatch):
    built, real = [], qc.build_qc_charts

    def build(main_dir):
        built.append(main_dir)
        time.sleep(0.2)   # the other readers arrive while this one builds
        return real(main_dir)

    monkeypatch.setattr(qc, "build_qc_charts", build)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(_charts(trees["fastp"]))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(c is out[0] for c in out)


def test_a_hit_does_not_wait_behind_another_keys_build(trees, charts_memo,
                                                       monkeypatch):
    """A hit on folder A returns while folder B's build is held."""
    config_a, config_b = trees["fastp"], trees["seqkit"]
    held = os.path.realpath(config_b["results_output_directory"])
    first = _charts(config_a)
    entered, release, real = threading.Event(), threading.Event(), \
        qc.build_qc_charts

    def build(main_dir):
        if os.path.realpath(main_dir) == held:
            entered.set()
            release.wait(10)
        return real(main_dir)

    monkeypatch.setattr(qc, "build_qc_charts", build)
    builder = threading.Thread(target=lambda: _charts(config_b))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(_charts(config_a)))
    try:
        assert entered.wait(5)
        reader.start()
        reader.join(2)
        assert not reader.is_alive(), "the hit waited behind B's build"
        assert out == [first] and out[0] is first
    finally:
        release.set()
        builder.join()
        if reader.ident is not None:
            reader.join()


def test_memo_is_reset_by_both_paths(trees, charts_memo):
    from scripts.perf import instrument
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _counted(trees["fastp"])
        assert qc._charts_memo
        reset()
        assert not qc._charts_memo, reset
