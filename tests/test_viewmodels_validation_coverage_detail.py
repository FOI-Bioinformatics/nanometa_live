"""The coverage detail view (plan 3f Task 3): one result's plots, statistics,
interpretation and caveat from its PAF, with the derived numbers memoised per
PAF version.

The oracle (``tests/fixtures/validation_coverage_oracle/detail_oracle.json``)
was recorded from Dash's ``update_coverage_plots`` before any Dash coverage
helper changed (``record_detail_oracle.py``).
"""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import pickle
import random
import time
from dataclasses import fields
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from nanometa_live.core.parsers import paf_coverage_parser as pcp
from nanometa_live.core.parsers.paf_coverage_parser import CoverageData
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.viewmodels import validation_coverage_detail as vcd
from nanometa_live.viewmodels.validation import ValidationRow
from tests.validation_trees import write_coverage_pafs

pytestmark = pytest.mark.unit

ORACLE_PATH = (Path(__file__).parent / "fixtures" / "validation_coverage_oracle"
               / "detail_oracle.json")
PARSER_LOGGER = "nanometa_live.core.parsers.paf_coverage_parser"
LEVELS = {"success": "good", "warning": "partial", "danger": "low", "secondary": "none"}


def _row(sample="barcode01", taxid=1773, **over) -> ValidationRow:
    """A coverage-class row as the Validation view builds it."""
    values = {f.name: None for f in fields(ValidationRow)}
    values.update(
        key=f"{sample}|{taxid}|minimap2", sample_id=sample, taxid=taxid,
        species="Mycobacterium tuberculosis", method="minimap2", method_class="minimap2",
        status="confirmed", status_rank=0, badge="Confirmed", explanation="",
        total_reads=300, validated_reads=200, reads_text="200 of 300",
        percent_validated=66.7, percent_validated_text="66.7%", identity_text="--",
        identity_range_text="--", read_alignment_text="--", reference_accession="NC_1",
        coverage_concentrated=False, detail_text="", errors=(), store={})
    values.update(over)
    return ValidationRow(**values)


@pytest.fixture(autouse=True)
def _fresh():
    vcd.clear_coverage_detail_memo()
    yield
    vcd.clear_coverage_detail_memo()


@pytest.fixture(scope="module")
def tree(tmp_path_factory):
    results = tmp_path_factory.mktemp("cov") / "results"
    write_coverage_pafs(results)
    return results


def _paf(path: Path, lines, backdate=True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    if backdate:
        t = time.time() - 120
        os.utime(path, (t, t))
    return path


def _line(i, ref, ref_len, start, end, mapq=60):
    q = end - start
    return "\t".join([f"r{i}", str(q), "0", str(q), "+", ref, str(ref_len), str(start),
                      str(end), str(q), str(q), str(mapq)])


def _mm2(results: Path) -> Path:
    return results / "validation" / "minimap2"


def _count_parses():
    return patch.object(vcd, "parse_paf_coverage", wraps=pcp.parse_paf_coverage)


def _detail(results, sample="barcode01", taxid=1773, min_mapq=0, depth=10, batch=None):
    return vcd.gather_coverage_detail(row=_row(sample, taxid), main_dir=str(results),
                                      min_mapq=min_mapq, depth=depth, batch=batch)


# --------------------------------------------------------------------------- #
# The oracle
# --------------------------------------------------------------------------- #

def _expand(xs):
    if isinstance(xs, dict):
        return [xs["start"] + i * xs["step"] for i in range(xs["count"])]
    return xs


def _shown_runs(runs, xs, x_range):
    """``runs`` (Dash's, over every point) restricted to the points of
    ``x_range``; all of them without one."""
    if x_range is None:
        return runs
    lo, hi = x_range
    out = []
    for a, b in runs:
        inside = [x for x in xs if max(a, lo) <= x <= min(b, hi)]
        if inside:
            out.append([float(inside[0]), float(inside[-1])])
    return out


def _check_series(series, recorded, depth_series=True):
    assert series.title == recorded["title"]
    assert series.x_label == recorded["x_title"]
    assert series.y_label == recorded["y_title"]
    if "x" in recorded:
        assert list(series.x) == pytest.approx(_expand(recorded["x"]), abs=1e-6)
        assert list(series.y) == pytest.approx(recorded["y"], abs=1e-3)
    if depth_series:
        assert series.x_range == (tuple(recorded["x_range"]) if recorded["x_range"] else None)
        assert [series.threshold_label] == recorded["annotations"]
        # C8: with the amplicon zoom only the region shown is marked: Dash's
        # runs clipped to the points of the x-range.
        assert [list(r) for r in series.below] == _shown_runs(
            recorded["below"], series.x, series.x_range)
    else:
        assert ([series.note] if series.note else []) == recorded["annotations"]


def _key(case):
    return {
        "wgs": ("barcode01", 1773), "amplicon": ("barcode05", 263),
        "multicontig": ("barcode03", 1280), "small": ("barcode04", 562),
        "multicopy": ("barcode02", 1639), "on_demand": ("barcode04", 1280),
        "filtered": ("barcode05", 562), "no_paf": ("barcode09", 562),
        "no_batch_paf": ("barcode05", 263),
    }[case.split("|")[0]]


def _args(case):
    mapq, depth, batch = 0, 10, None
    for part in case.split("|")[1:]:
        if part.startswith("mapq"):
            mapq = int(part[4:])
        elif part.startswith("depth"):
            depth = int(part[5:])
        elif part.startswith("batch"):
            batch = part[5:]
    if case.startswith("filtered"):
        mapq = 10
    if case.startswith("no_batch_paf"):
        batch = "1"
    return mapq, depth, batch


#: S-M4 of the final review, a named exception to the oracle: the depth
#: series' step is ceil(n / 5000), where Dash's n // 5000 sent more than
#: 5,000 points for a reference whose length is not a multiple of 5,000
#: (5,002 points at "wgs", 5,008 at "amplicon"). Every other case's length
#: is such a multiple, and its points are Dash's.
RESAMPLED_CASES = {"wgs", "amplicon"}


def _check_resampled_depth(series, recorded):
    """The depth series of a ``RESAMPLED_CASES`` case: Dash's words, zoom
    and threshold, Dash's step plus one, at most 5,000 points over Dash's
    span, the same smoothed depth at every position both drew, and Dash's
    stretches below the threshold to within one step."""
    assert series.title == recorded["title"]
    assert (series.x_label, series.y_label) == (recorded["x_title"], recorded["y_title"])
    assert series.x_range == (tuple(recorded["x_range"]) if recorded["x_range"] else None)
    assert [series.threshold_label] == recorded["annotations"]
    step = series.x[1] - series.x[0]
    assert len(series.x) <= 5_000
    assert list(series.x) == list(range(0, len(series.x) * step, step))
    if "x" in recorded:  # the oracle keeps the points of one case per PAF
        dash_x = _expand(recorded["x"])
        assert step == int(recorded["x"]["step"]) + 1 and len(dash_x) > 5_000
        assert dash_x[-1] - step < series.x[-1] <= dash_x[-1] + step
        dash_y = dict(zip(dash_x, recorded["y"]))
        shared = [(x, y) for x, y in zip(series.x, series.y) if x in dash_y]
        assert len(shared) >= 2
        for x, y in shared:
            assert y == pytest.approx(dash_y[x], abs=1e-3), x
    dash_runs = _shown_runs(recorded["below"], series.x, series.x_range)
    assert len(series.below) == len(dash_runs)
    for (a, b), (c, e) in zip(series.below, dash_runs):
        assert abs(a - c) <= step and abs(b - e) <= step


def test_the_detail_states_what_dash_draws(tree):
    oracle = json.loads(ORACLE_PATH.read_text())
    for case, recorded in oracle.items():
        sample, taxid = _key(case)
        mapq, depth, batch = _args(case)
        d = _detail(tree, sample, taxid, mapq, depth, batch)
        stats = recorded["stats"]
        if "alert" in stats:
            assert d.state in ("filtered", "no_paf"), case
            assert d.message == stats["alert"], case
            assert d.depth is None and d.cumulative is None and d.stats == (), case
            continue
        assert d.state == "ok", case
        if case.split("|")[0] in RESAMPLED_CASES:
            _check_resampled_depth(d.depth, recorded["depth"])
        else:
            _check_series(d.depth, recorded["depth"])
        _check_series(d.cumulative, recorded["cumulative"], depth_series=False)
        hist = recorded["histogram"]
        centers = [(a + b) / 2 for a, b in zip(d.histogram_edges, d.histogram_edges[1:])]
        assert centers == pytest.approx(_expand(hist["x"]), abs=1e-6), case
        assert list(d.histogram_counts) == hist["y"], case
        assert d.histogram_mean == pytest.approx(hist["shapes"][0]["x0"], abs=1e-6)
        assert [d.histogram_mean_label] == hist["annotations"], case
        assert [[s.label, s.value_text, s.tooltip] for s in d.stats] == stats["items"]
        assert d.interpretation_level == LEVELS[stats["interpretation_color"]], case
        assert d.interpretation_text == stats["interpretation_text"], case
        assert d.caveat == stats["caveat"], case
        assert d.applied_min_mapq == mapq and d.applied_depth == depth


# --------------------------------------------------------------------------- #
# Review Focus 1: a large or multi-contig reference
# --------------------------------------------------------------------------- #

def _no_array(value, seen=None):
    """Raise if ``value`` holds a numpy object or a CoverageData."""
    assert not isinstance(value, (np.ndarray, np.generic, CoverageData)), type(value)
    if dataclasses.is_dataclass(value):
        for f in fields(value):
            _no_array(getattr(value, f.name))
    elif isinstance(value, (tuple, list)):
        for v in value:
            _no_array(v)


def test_the_memo_keeps_no_depth_array(tmp_path):
    rng = random.Random(5)
    big = [_line(i, "chr", 5_000_000, s, s + 3000, rng.choice([0, 30, 60]))
           for i, s in enumerate(rng.randint(0, 4_996_000) for _ in range(3000))]
    contigs = [_line(i, f"ctg{c:03d}", 20_000, s, s + 1500)
               for c in range(200) for i, s in enumerate(rng.randint(0, 18_000)
                                                         for _ in range(5))]
    results = tmp_path / "results"
    _paf(_mm2(results) / "barcode01_taxid1773.paf", big)
    _paf(_mm2(results) / "barcode02_taxid1773.paf", contigs)
    for sample in ("barcode01", "barcode02"):
        d = _detail(results, sample)
        assert d.state == "ok"
        assert len(d.depth.x) <= 5_010 and len(d.depth.y) == len(d.depth.x)
    assert len(vcd._detail_memo) == 2
    for entry in vcd._detail_memo.values():
        _no_array(entry)
        print(f"memo entry: {len(pickle.dumps(entry)):,} bytes pickled")
        assert len(pickle.dumps(entry)) < 400_000


def test_a_malformed_line_is_logged_once_per_file_version(tmp_path, caplog):
    results = tmp_path / "results"
    good = [_line(i, "ref", 20_000, i * 100, i * 100 + 1500) for i in range(50)]
    bad = ["too\tfew\tcolumns", "\t".join(["r", "1", "0", "1", "+", "ref", "x"] + ["1"] * 5),
           _line(99, "ref", 20_000, 5000, 4000)]
    path = _paf(_mm2(results) / "barcode01_taxid1773.paf", good + bad)
    caplog.set_level(logging.DEBUG, logger=PARSER_LOGGER)
    for mapq, depth in ((0, 10), (0, 5), (30, 10), (30, 20)):
        assert _detail(results, min_mapq=mapq, depth=depth).state == "ok"
    pcp.parse_paf_coverage(path)  # a direct parse of the same version
    warnings = [r for r in caplog.records
                if r.name == PARSER_LOGGER and r.levelno == logging.WARNING]
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    assert "3 malformed" in warnings[0].getMessage()
    # A new version of the file is warned about once more.
    with open(path, "a") as fh:
        fh.write("short\tline\n")
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    _detail(results)
    _detail(results, min_mapq=30)
    warnings = [r for r in caplog.records
                if r.name == PARSER_LOGGER and r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert "4 malformed" in warnings[1].getMessage()


# --------------------------------------------------------------------------- #
# Review Focus 2, 3 and 5
# --------------------------------------------------------------------------- #

FILTERED = ("Alignments exist, but none has MAPQ >= {mapq}. Lower the confidence "
            "filter above (0 shows all alignments).")


def test_all_alignments_below_the_filter_is_the_filtered_state(tree, tmp_path):
    d = _detail(tree, "barcode05", 562, min_mapq=10)
    assert (d.state, d.message) == ("filtered", FILTERED.format(mapq=10))
    assert d.depth is None and d.cumulative is None and d.stats == ()
    assert d.histogram_counts == () and d.interpretation_text == ""
    assert d.applied_min_mapq == 10
    # Every line malformed: the same state, never an empty plot, with a
    # sentence of its own (S-M1 of the final review).
    results = tmp_path / "results"
    _paf(_mm2(results) / "barcode01_taxid1773.paf", ["a\tb\tc"] * 5)
    d = _detail(results)
    assert (d.state, d.message) == ("filtered", vcd.NO_USABLE_ALIGNMENT_MESSAGE)
    assert d.depth is None


def test_a_paf_with_no_usable_alignment_says_so_at_every_filter(tmp_path):
    """S-M1 of the final review: a PAF that is empty, holds only malformed
    lines or aligns only to references above the parser's size limit is not
    "alignments exist, but none has MAPQ >= N" (false at MAPQ 0, and at any
    MAPQ when no alignment exists); it states that nothing could be drawn.
    Dash's sentence stays for alignments the filter removed, also beside
    malformed lines."""
    big = pcp.MAX_GENOME_SIZE + 1
    cases = {
        "empty": [], "malformed": ["a\tb\tc"] * 5,
        "oversized": [_line(1, "huge", big, 0, 500, mapq=60)],
    }
    for label, lines in cases.items():
        for mapq in (0, 10):
            vcd.clear_coverage_detail_memo()
            results = tmp_path / f"{label}{mapq}" / "results"
            path = _mm2(results) / "barcode01_taxid1773.paf"
            _paf(path, lines)
            if not lines:
                path.write_text("")
                t = time.time() - 120
                os.utime(path, (t, t))
            d = _detail(results, min_mapq=mapq)
            assert (d.state, d.message) == ("filtered", vcd.NO_USABLE_ALIGNMENT_MESSAGE), (
                label, mapq)
            assert "MAPQ" not in d.message
            assert d.depth is None and d.stats == ()
    results = tmp_path / "mixed" / "results"
    _paf(_mm2(results) / "barcode01_taxid1773.paf",
         ["a\tb\tc", _line(1, "chr", 5000, 0, 500, mapq=3)])
    d = _detail(results, min_mapq=10)
    assert (d.state, d.message) == ("filtered", FILTERED.format(mapq=10))


@pytest.mark.parametrize("n", [5_000, 5_001, 7_500, 9_999, 10_000, 10_001, 5_000_000])
def test_the_depth_series_holds_at_most_5000_points(n):
    """S-M4 of the final review: the step is ceil(n / 5000), so no reference
    sends more than 5,000 depth points (Dash's n // 5000 sent 9,999 at
    9,999 positions), and every point is a position of the reference."""
    x, y = vcd._depth_points(np.ones(n, dtype=np.uint32), n)
    assert len(x) == len(y) <= 5_000
    assert x[0] == 0 and x[-1] < n
    assert len(x) >= min(n, 5_000) // 2


def test_amplicon_coverage_is_zoomed_and_caveated(tree):
    d = _detail(tree, "barcode05", 263)
    assert d.state == "ok"
    assert d.depth.x_range == (221, 1076)
    assert d.depth.x_label == "Position along genome (zoomed to covered region)"
    assert [s.label for s in d.stats][:2] == ["Covered Region", "Depth in Region"]
    assert d.interpretation_level == "good"
    assert d.interpretation_text.startswith("Focused coverage")
    assert d.caveat.startswith("Confirmation rests on a short conserved region (~428 bp")
    assert d.cumulative.title == "How much of the covered region (428 bp) is at each depth"
    assert d.cumulative.note == "Whole genome: 0.02% covered"
    # Two loci far apart: concentrated, caveated, not zoomed.
    multi = _detail(tree, "barcode02", 1639)
    assert multi.depth.x_range is None and multi.caveat is not None
    # A whole-genome result is neither.
    wgs = _detail(tree)
    assert wgs.depth.x_range is None and wgs.caveat is None and wgs.cumulative.note is None


def test_the_threshold_changes_only_the_below_ranges(tree):
    with _count_parses() as spy:
        views = {t: _detail(tree, "barcode04", 562, depth=t) for t in (3, 10, 50)}
    assert spy.call_count == 1
    assert len(vcd._detail_memo) == 1
    a, b = views[3], views[10]
    assert a.depth.below != b.depth.below
    assert a.depth.threshold_label == "3x threshold"
    assert views[50].depth.below == ((a.depth.x[0], a.depth.x[-1]),)
    for name in ("x", "y", "x_range", "title", "x_label", "y_label"):
        assert getattr(a.depth, name) == getattr(b.depth, name)
    assert dataclasses.replace(a, depth=None, applied_depth=0) == \
        dataclasses.replace(b, depth=None, applied_depth=0)


def test_a_grown_paf_is_parsed_again(tmp_path):
    results = tmp_path / "results"
    lines = [_line(i, "ref", 40_000, i * 200, i * 200 + 2000) for i in range(100)]
    path = _paf(_mm2(results) / "barcode01_taxid1773.paf", lines)
    with _count_parses() as spy:
        first = _detail(results)
        assert _detail(results).stats == first.stats
        assert spy.call_count == 1
        with open(path, "a") as fh:  # grown in place, a real-time update
            fh.write("\n".join(_line(200 + i, "ref", 40_000, 0, 30_000)
                               for i in range(20)) + "\n")
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        second = _detail(results)
        assert spy.call_count == 2
    assert second.stats != first.stats
    assert len(vcd._detail_memo) == 1  # the older version dropped


# --------------------------------------------------------------------------- #
# V16, the file rule, failures, resets
# --------------------------------------------------------------------------- #

def test_the_histogram_states_what_it_leaves_out(tmp_path):
    results = tmp_path / "results"
    # 20 kbp at depth 1, and 100 bp (0.5% of covered positions) at depth 41.
    lines = [_line(i, "ref", 30_000, i * 1000, (i + 1) * 1000) for i in range(20)]
    lines += [_line(100 + i, "ref", 30_000, 5000, 5100) for i in range(40)]
    _paf(_mm2(results) / "barcode01_taxid1773.paf", lines)
    d = _detail(results)
    assert d.histogram_edges[-1] == 1.0
    assert d.histogram_note == ("Positions deeper than 1x (the 99th percentile of covered "
                                "depth) are not shown: 100 of 20,000 covered positions.")
    assert sum(d.histogram_counts) == 20_000 - 100
    assert len(d.histogram_labels) == len(d.histogram_counts) == 50
    # Nothing above the 99th percentile: nothing to state.
    _paf(_mm2(results) / "barcode02_taxid1773.paf",
         [_line(i, "ref", 30_000, i * 1000, (i + 1) * 1000) for i in range(20)])
    assert _detail(results, "barcode02").histogram_note is None


def test_the_on_demand_paf_is_read_when_no_pipeline_paf_exists(tree, tmp_path):
    on_demand = tree / "on_demand_validation" / "barcode04_1280_ondemand.paf"
    assert vcd.paf_path_for(str(tree), "barcode04", 1280, None) == str(on_demand)
    d = _detail(tree, "barcode04", 1280)
    assert d.state == "ok" and d.depth.title.endswith("contig_000 (+2 contigs)")
    # With both, the pipeline's PAF is read.
    results = tmp_path / "results"
    pipeline = _paf(_mm2(results) / "barcode01_taxid1773.paf",
                    [_line(0, "pipe_ref", 10_000, 0, 5000)])
    _paf(results / "on_demand_validation" / "barcode01_1773_ondemand.paf",
         [_line(0, "od_ref", 10_000, 0, 5000)])
    assert vcd.paf_path_for(str(results), "barcode01", 1773, None) == str(pipeline)
    assert _detail(results).depth.title.endswith("pipe_ref")
    assert vcd.paf_path_for(str(results), "barcode07", 1773, None) is None
    assert vcd.paf_path_for("", "barcode01", 1773, None) is None


def test_the_batch_view_reads_the_batch_paf(tree, tmp_path):
    batch_paf = _mm2(tree) / "batch" / "barcode01_taxid1773_1.paf"
    assert vcd.paf_path_for(str(tree), "barcode01", 1773, "1") == str(batch_paf)
    cumulative, batch = _detail(tree), _detail(tree, batch="1")
    assert batch.state == "ok" and batch.stats != cumulative.stats
    assert batch.horizon_note == "Coverage of batch 1 only, not the run so far."
    assert cumulative.horizon_note is None
    assert _detail(tree, batch="9").state == "no_paf"
    # A batch-only result opens from the batch view's PAF.
    results = tmp_path / "results"
    _paf(_mm2(results) / "batch" / "barcode01_taxid1773_3.paf",
         [_line(0, "ref", 10_000, 0, 5000)])
    assert _detail(results).state == "no_paf"
    assert _detail(results, batch="3").state == "ok"


def test_a_failed_parse_is_remembered_per_file_version(tmp_path, caplog):
    results = tmp_path / "results"
    path = _mm2(results) / "barcode01_taxid1773.paf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff\xfe\x00 not text\n" * 10)
    caplog.set_level(logging.DEBUG)
    with _count_parses() as spy:
        views = [_detail(results, min_mapq=m, depth=t) for m in (0, 30) for t in (5, 10)]
    assert {(v.state, v.message) for v in views} == {
        ("error", "The coverage file could not be read: UnicodeDecodeError.")}
    assert spy.call_count == 1
    logged = [r for r in caplog.records if r.name == vcd.logger.name
              and r.levelno == logging.WARNING]
    assert len(logged) == 1
    # A changed file is parsed again.
    _paf(path, [_line(0, "ref", 10_000, 0, 5000)], backdate=False)
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    with _count_parses() as spy:
        assert _detail(results).state == "ok"
    assert spy.call_count == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_file_is_not_kept(tmp_path):
    results = tmp_path / "results"
    path = _paf(_mm2(results) / "barcode01_taxid1773.paf", [_line(0, "ref", 10_000, 0, 5000)])
    path.chmod(0)
    try:
        d = _detail(results)
        assert (d.state, d.message) == (
            "error", "The coverage file could not be read: PermissionError.")
        assert not vcd._detail_memo
    finally:
        path.chmod(0o644)
    assert _detail(results).state == "ok"


def test_memo_is_reset_by_both_paths(tree):
    from scripts.perf import instrument
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _detail(tree)
        assert vcd._detail_memo
        reset()
        assert not vcd._detail_memo, reset


def test_the_query_is_normalised_never_refused():
    norm = vcd.normalise_coverage_query
    assert norm({}) == (0, 10)
    assert norm(None) == (0, 10)
    assert norm({"min_mapq": "30", "depth": "20"}) == (30, 20)
    assert norm({"min_mapq": " 7 ", "depth": "0"}) == (7, 1)
    assert norm({"min_mapq": "-3", "depth": "-5"}) == (0, 1)
    assert norm({"min_mapq": "99", "depth": "5000"}) == (60, 1000)
    assert norm({"min_mapq": "x", "depth": "10.5"}) == (0, 10)
    assert norm({"min_mapq": ["1", "2"], "depth": ["5", "6"]}) == (0, 10)
    assert norm({"min_mapq": "9" * 30, "depth": "1e3"}) == (0, 10)
    assert norm({"min_mapq": 12, "depth": 25}) == (12, 25)
    assert norm({"min_mapq": True, "depth": None}) == (0, 10)


def test_an_integral_float_is_its_integer(tree):
    """Dash's number inputs can send 30.0: a Python caller's integral float
    is that integer; any other float takes the default. The URL grammar is
    unchanged: a text "30.0" is not an integer (rules.coverage_numbers.json)."""
    norm = vcd.normalise_coverage_query
    assert norm({"min_mapq": 30.0, "depth": 5.0}) == (30, 5)
    assert norm({"min_mapq": 99.0, "depth": 0.0}) == (60, 1)
    assert norm({"min_mapq": 30.5, "depth": float("nan")}) == (0, 10)
    assert norm({"min_mapq": float("inf"), "depth": 1e30}) == (0, 1000)
    assert norm({"min_mapq": "30.0", "depth": "5.0"}) == (0, 10)
    assert not vcd.coverage_number_accepted("depth", "30.0")
    assert not vcd.coverage_number_accepted("depth", 30.0)
    d = vcd.gather_coverage_detail(row=_row(), main_dir=str(tree), min_mapq=30.0,
                                   depth=5.0)
    assert (d.state, d.applied_min_mapq, d.applied_depth) == ("ok", 30, 5)


def test_a_label_is_the_rows_species(tree):
    d = vcd.gather_coverage_detail(row=_row("barcode05", 263, species="taxid 263"),
                                   main_dir=str(tree), min_mapq=0, depth=10)
    assert (d.species, d.sample_id, d.key) == ("taxid 263", "barcode05", "barcode05|263|minimap2")
    assert d.reference_text == "Francisella_tularensis_chr, 1,892,775 bp"


def test_the_view_module_imports_no_web_framework():
    src = Path(vcd.__file__).read_text()
    assert "pydantic" not in src and "fastapi" not in src


# --------------------------------------------------------------------------- #
# Carried from the review of Task 3 (fixed in Task 4)
# --------------------------------------------------------------------------- #

def _many_pafs(results: Path, n: int):
    for i in range(n):
        _paf(_mm2(results) / f"barcode{i:02d}_taxid1773.paf",
             [_line(j, "ref", 20_000, j * 100, j * 100 + 1500) for j in range(20)])


def test_at_most_16_entries(tmp_path):
    results = tmp_path / "results"
    _many_pafs(results, 17)
    first = _detail(results, "barcode00")
    for i in range(1, 16):
        _detail(results, f"barcode{i:02d}")
    assert len(vcd._detail_memo) == 16
    _detail(results, "barcode00")          # a hit: now the most recently used
    _detail(results, "barcode16")          # the 17th evicts barcode01's entry
    assert len(vcd._detail_memo) == 16
    with _count_parses() as spy:
        assert _detail(results, "barcode00").stats == first.stats
        assert spy.call_count == 0
        _detail(results, "barcode01")
        assert spy.call_count == 1


def test_concurrent_first_readers_build_once(tmp_path, monkeypatch):
    import threading
    results = tmp_path / "results"
    _many_pafs(results, 1)
    built, real = [], vcd._derive

    def derive(*args, **kwargs):
        built.append(1)
        time.sleep(0.2)
        return real(*args, **kwargs)

    monkeypatch.setattr(vcd, "_derive", derive)
    barrier, out = threading.Barrier(4), []

    def read():
        barrier.wait()
        out.append(_detail(results, "barcode00"))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(d == out[0] and d.state == "ok" for d in out)


def test_a_hit_does_not_wait_behind_another_keys_build(tmp_path, monkeypatch):
    import threading
    results = tmp_path / "results"
    _many_pafs(results, 2)
    first = _detail(results, "barcode00")
    entered, release = threading.Event(), threading.Event()
    real = vcd._derive

    def derive(*args, **kwargs):
        entered.set()
        release.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(vcd, "_derive", derive)
    builder = threading.Thread(target=lambda: _detail(results, "barcode01"))
    builder.start()
    out = []
    reader = threading.Thread(target=lambda: out.append(_detail(results, "barcode00")))
    try:
        assert entered.wait(5)
        reader.start()
        reader.join(2)
        assert not reader.is_alive(), "the hit waited behind another key's build"
        assert out[0] == first
    finally:
        release.set()
        builder.join()
        if reader.ident is not None:
            reader.join()


def test_a_sample_or_batch_that_leaves_the_folder_names_no_paf(tmp_path):
    """A sample or batch holding a path separator, or "." or "..", names no
    PAF, even where the path it would build exists."""
    results = tmp_path / "results"
    _paf(_mm2(results) / "sub" / "x_taxid1773.paf", [_line(0, "ref", 10_000, 0, 5000)])
    _paf(_mm2(results) / "barcode01_taxid1773.paf", [_line(0, "ref", 10_000, 0, 5000)])
    assert vcd.paf_path_for(str(results), "barcode01", 1773, None)
    for sample, batch in (("sub/x", None), ("..", None), (".", None),
                          ("barcode01", "../../x"), ("barcode01", ".."),
                          ("barcode01", "."), ("barcode01", "a/b")):
        assert vcd.paf_path_for(str(results), sample, 1773, batch) is None, (sample, batch)
    if os.altsep:
        assert vcd.paf_path_for(str(results), f"sub{os.altsep}x", 1773, None) is None


def test_a_malformed_filter_or_threshold_never_raises(tree):
    """The detail never raises: a value that is not an integer takes its
    default, as the query does."""
    for mapq, depth in (("abc", None), (None, "x"), ([1, 2], {}), (1.5, "7")):
        d = vcd.gather_coverage_detail(row=_row(), main_dir=str(tree), min_mapq=mapq,
                                       depth=depth)
        assert d.state == "ok", (mapq, depth)
        assert (d.applied_min_mapq, d.applied_depth) == vcd.normalise_coverage_query(
            {"min_mapq": mapq, "depth": depth})


@pytest.mark.parametrize("name,text,accepted", [
    ("min_mapq", "0", True), ("min_mapq", "60", True), ("min_mapq", " +7\t", True),
    ("min_mapq", "61", False), ("min_mapq", "-1", False), ("min_mapq", "2.5", False),
    ("min_mapq", "", False), ("min_mapq", None, False), ("min_mapq", "0000000005", False),
    ("depth", "1", True), ("depth", "1000", True), ("depth", "000000005", True),
    ("depth", "0", False), ("depth", "1001", False), ("depth", "1_0", False),
    ("depth", " 5", False), ("depth", "１２", False),
])
def test_a_number_is_accepted_before_apply_only_within_its_range(name, text, accepted):
    """The rule the browser applies before Apply (Task 6 review, I2): one
    integer by the query grammar (optional sign, at most 9 ASCII digits, the
    six ASCII whitespace characters around it) within the parameter's range;
    whatever it refuses, the server would clamp or default instead."""
    assert vcd.coverage_number_accepted(name, text) is accepted


def test_the_below_stretches_carry_their_label(tree):
    """The meaning of the marked stretches is Dash's legend name of them,
    "Below {N}x" (dash: app/components/coverage_plots.py, the below-threshold
    trace), decided in Python with the threshold applied, so the browser
    composes no words about the data (plan 3f Task 7)."""
    for depth in (3, 10, 50):
        view = _detail(tree, "barcode04", 562, depth=depth)
        assert view.depth.below_label == f"Below {depth}x"
        assert view.cumulative.below_label == ""


# --------------------------------------------------------------------------- #
# Task 7 fix round 1: the marked stretches are bounded and stated
# --------------------------------------------------------------------------- #

def _profile(n=5000, step=1000, below_every=None):
    """A depth profile of ``n`` points ``step`` apart at 20x, below 10x at
    every point (``below_every`` None: alternately) or at every
    ``below_every``-th point."""
    x = tuple(i * step for i in range(n))
    every = 2 if below_every is None else below_every
    y = tuple(0.0 if i % every == 0 else 20.0 for i in range(n))
    return x, y


def test_few_stretches_are_marked_as_they_are():
    x, y = _profile(below_every=200)
    ranges, note = vcd.marked_stretches(x, y, 10, None)
    assert len(ranges) == 25 and note is None
    assert ranges == vcd._below(x, y, 10)


def test_an_alternating_series_is_merged_and_stated():
    """2,500 single-point stretches 2 kb apart on a 5 Mbp plot: closer than
    one 600th of the drawn span (8,332 bp), so they are marked as one, and
    the sentence states the count and the rule."""
    x, y = _profile()
    ranges, note = vcd.marked_stretches(x, y, 10, None)
    assert ranges == ((0, 4_998_000),)
    assert note == ("The depth is below 10x in 2,500 stretches; stretches less than "
                    "8,332 bp apart are marked as one (1 marked), so a marked stretch "
                    "may include positions at or above 10x.")


def test_many_separate_stretches_are_capped_and_stated():
    """250 stretches 20 kb apart cannot be joined at 8,332 bp: the 50 longest
    are marked, in order along the genome, and the sentence says so."""
    x, y = _profile(below_every=20)
    ranges, note = vcd.marked_stretches(x, y, 10, None)
    assert len(ranges) == vcd.MARKED_STRETCHES_MAX == 50
    assert list(ranges) == sorted(ranges)
    assert note == ("The depth is below 10x in 250 stretches, none less than 8,332 bp "
                    "apart; the 50 longest are marked.")
    # The longest are kept: one stretch made longer is among them.
    y2 = list(y)
    y2[4501] = y2[4502] = 0.0
    longer, _ = vcd.marked_stretches(x, tuple(y2), 10, None)
    assert (4_500_000, 4_502_000) in longer


def test_the_gap_follows_the_drawn_range():
    """With the amplicon zoom the drawn span is the x-range, so the gap is a
    600th of it."""
    x, y = _profile(n=1000, step=1)
    _ranges, note = vcd.marked_stretches(x, y, 10, (0, 600))
    assert "less than 1 bp apart" in note


def test_an_in_window_dip_is_marked_within_the_zoom():
    """C8: with the amplicon zoom the runs are clipped to the x-range before
    they are counted, joined and capped, so a dip inside the region shown is
    not lost to the many stretches of the flanks outside it (5 Mbp at 1x
    with a 30 kb locus at 50x)."""
    x = tuple(range(0, 5_000_000, 1000))
    y = [0.5 if i % 2 else 1.5 for i in range(len(x))]
    for i, xv in enumerate(x):
        if 1_995_000 <= xv <= 2_025_000:
            y[i] = 50.0
    y[x.index(2_010_000)] = 0.5
    window = (1_990_000, 2_030_000)
    ranges, note = vcd.marked_stretches(x, tuple(y), 1, window)
    assert ranges == ((1_991_000, 1_991_000), (1_993_000, 1_993_000),
                      (2_010_000, 2_010_000), (2_027_000, 2_027_000),
                      (2_029_000, 2_029_000)), ranges
    assert note is None
    assert all(window[0] <= a <= b <= window[1] for a, b in ranges)


def test_a_joined_stretch_says_it_may_hold_deeper_positions():
    """C8: the sentence of joined stretches says a marked stretch may include
    positions at or above the threshold; a capped set that joined nothing
    does not speak of joined stretches; the zoom names the region shown."""
    x, y = _profile()
    _ranges, note = vcd.marked_stretches(x, y, 10, None)
    assert "may include positions at or above 10x" in note
    x, y = _profile(below_every=20)
    _ranges, note = vcd.marked_stretches(x, y, 10, None)
    assert note == ("The depth is below 10x in 250 stretches, none less than 8,332 bp "
                    "apart; the 50 longest are marked.")
    assert "that result" not in note and "at or above" not in note
    x, y = _profile(n=1000, step=1)
    _ranges, note = vcd.marked_stretches(x, y, 10, (0, 600))
    assert note.startswith("The depth is below 10x in 301 stretches in the region shown")
    some = [20.0] * 5000
    for i in range(0, 5000, 40):
        some[i] = 0.0
    for i in range(0, 1000, 6):
        some[i] = 0.0
    _ranges, note = vcd.marked_stretches(_profile()[0], tuple(some), 10, None)
    assert "may include positions at or above 10x" in note
    assert "of the" in note and "the 50 longest" in note


def test_the_detail_carries_the_bounded_stretches(tree):
    """The detail's depth series holds at most 50 marked stretches whatever
    the threshold, with the sentence when they were joined or capped; a
    threshold change remains a memo hit."""
    with _count_parses() as spy:
        views = [_detail(tree, "barcode04", 562, depth=d) for d in (1, 10, 50, 200, 1000)]
    assert spy.call_count == 1
    for view in views:
        assert len(view.depth.below) <= vcd.MARKED_STRETCHES_MAX
        runs = vcd._below(view.depth.x, view.depth.y, view.applied_depth)
        assert (view.depth.below_note is None) == (len(runs) <= vcd.MARKED_STRETCHES_MAX)


def test_a_long_series_is_not_listed_and_says_why(tree):
    """The depth plot's points are never table rows, and a cumulative curve
    of more than 100 points is not either; each says so in Python's words.
    A short cumulative curve is listed."""
    amplicon = _detail(tree, "barcode05", 263)
    whole = _detail(tree, "barcode01", 1773)
    for view in (amplicon, whole):
        assert view.depth.listed is False
        assert view.depth.table_note == (
            f"The {len(view.depth.x):,} values drawn are not listed; the statistics "
            "above summarise the coverage.")
    assert len(amplicon.cumulative.x) > vcd.TABLE_ROWS_MAX
    assert amplicon.cumulative.listed is False
    assert amplicon.cumulative.table_note.startswith(f"The {len(amplicon.cumulative.x):,} values")
    assert len(whole.cumulative.x) <= vcd.TABLE_ROWS_MAX
    assert (whole.cumulative.listed, whole.cumulative.table_note) == (True, None)
