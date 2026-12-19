"""The per-sample Quality Control view (plan 3c, Task 3).

``viewmodels/qc.py`` decides what the QC tab's stage strip, guidance
banner, two quality cards and ten technical lines state about one sample,
for the Dash tab and the API alike. The oracle below compares the view
with what the Dash callbacks (``update_stage_strip``,
``update_qc_action_guidance`` and the body of ``update_qc_stats``) rendered
over the same generated results trees before Task 10 made them render the
view.

The expected side of the oracle is kept apart (``dash_strip``,
``dash_guidance``, ``dash_lines``). It was produced by running each
callback over a tree and extracting its visible texts; Task 10 recorded
those texts in ``tests/fixtures/qc_oracle/qc.json`` before it changed the
callbacks (ruling P2), so the oracle still compares the view with Dash's
former output and not with itself. The trees hold no time and no path that
the recorded texts depend on.

The oracle excludes only the corrections, each where it applies:

- C2: the raw count is fastp's or chopper's, never the batch-stats estimate
  (``test_no_pre_filter_count_is_not_recorded_never_estimated``).
- C3: a count that was not measured shows the not-measured mark, where Dash
  shows 0 and 0%; the stage strip's quality-filtered slot follows the same
  rule (Global Constraints: None is never shown as 0).
- C4: files awaiting processing (``test_files_awaiting_counts_sample_folders``).
- C8: the strip carries the time its data changed, not the render time
  (``test_the_strip_dates_the_data_not_the_render``).
- C10: the CSV is built from the view (``test_csv_states_the_page_numbers``).
- C11: the "After filtering" heading names the cards' source
  (``test_the_after_filtering_heading_names_the_cards_source``).
- C12: the share removed is stated against the filter's own kept count
  (``test_the_share_removed_uses_the_filters_own_kept_count``).
- C14: the strip's first subtitle names the filter that counted, else the
  configured QC tool (``test_the_filter_subtitle_names_the_filter_that_counted``;
  the oracle's trees configure none, so the default, chopper, is Dash's).
- The N-base line (final review of plan 3c, item 3): Dash labelled fastp's
  ``too_many_N_reads`` "Too low complexity"; the view names it "Too many N
  bases". The recording keeps Dash's former label, and the oracle compares
  that line with the old label put in place of the new one
  (``_n_base_label``; ``test_the_n_base_line_names_what_it_counts``).

Dash's em dash for a value it did not measure reads ``NO_VALUE_TEXT`` in
the view (Task 2's rule: one not-measured mark).
"""
import csv
import dataclasses
import io
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.utils.loader_utils import (
    check_data_freshness,
    clear_all_loader_caches,
)
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.qc import (
    QcView,
    error_qc_view,
    gather_qc,
    qc_csv,
)
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
    base_quality_view,
    read_statistics_view,
)
from nanometa_live.viewmodels.qc_inputs import (
    inbox_files_from_status,
    load_qc_inputs,
)

pytestmark = pytest.mark.unit

AMPLICON = {"chopper_minlength": 200}
LONG_READ = {"chopper_minlength": 1000}
LINE_KEYS = (
    "qc-reads-pre-filtering", "qc-reads-passed", "qc-reads-removed",
    "qc-low-quality", "qc-too-short", "qc-low-complexity",
    "qc-classified-reads", "qc-unclassified-reads", "qc-processed-files",
    "qc-waiting-files")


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


def write_kreport(root, sample, classified, unclassified):
    total = classified + unclassified
    pc, pu = classified * 100 / total, unclassified * 100 / total
    _write(os.path.join(root, "kraken2", f"{sample}.kraken2.report.txt"),
           f"{pu:.2f}\t{unclassified}\t{unclassified}\tU\t0\tunclassified\n"
           f"{pc:.2f}\t{classified}\t0\tR\t1\troot\n"
           f"{pc:.2f}\t{classified}\t{classified}\tS\t562\t  Escherichia coli\n")


def write_fastp(root, sample, *, before, after, low_q, short, many_n,
                q20=0.85, q30=0.65, bases_per_read=1300):
    bases = after * bases_per_read
    payload = {
        "summary": {
            "before_filtering": {"total_reads": before,
                                 "total_bases": before * (bases_per_read + 100)},
            "after_filtering": {"total_reads": after, "total_bases": bases,
                                "q20_bases": int(bases * q20),
                                "q30_bases": int(bases * q30),
                                "gc_content": 0.47}},
        "filtering_result": {"passed_filter_reads": after,
                             "low_quality_reads": low_q,
                             "too_short_reads": short,
                             "too_many_N_reads": many_n},
        "read1_after_filtering": {"quality_curves": {
            "mean": [20.0 + (i % 7) for i in range(60)]}},
    }
    _write(os.path.join(root, "fastp", f"{sample}.fastp.json"),
           json.dumps(payload))


_SEQKIT_HEADER = ("file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\t"
                  "max_len\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\tN50\n")


def write_seqkit(root, sample, reads, mean_len=1000, q20=80.0, q30=60.0):
    _write(os.path.join(root, "seqkit", f"{sample}.tsv"),
           _SEQKIT_HEADER
           + f"{sample}.chopped.fastq.gz\tFASTQ\tDNA\t{reads}\t"
             f"{reads * mean_len}\t200\t{float(mean_len)}\t9000\t"
             f"{q20}\t{q30}\t15.0\t49.0\t{mean_len + 500}\n")


def write_chopper(root, sample, kept, total, batch=1):
    _write(os.path.join(root, "chopper", sample, "counts",
                        f"{sample}.{batch}.chopper_counts.txt"),
           f"Kept {kept} reads out of {total} reads\n")


def write_batch_stats(root, batch, *, files, estimated_reads):
    _write(os.path.join(root, "realtime_batch_stats",
                        f"batch_{batch}_snapshot.json"),
           json.dumps({"batch_info": {"batch_id": batch},
                       "file_statistics": {
                           "file_count": files,
                           "estimated_total_reads": estimated_reads}}))


def write_nanoplot(root, sample):
    _write(os.path.join(root, "nanoplot", sample, "NanoStats.txt"),
           "General summary:\nMean read length:\t1,200.0\n"
           "Mean read quality:\t14.2\nNumber of reads:\t5,000.0\n")


def tree_fastp(root):
    # fastp kept 800 of 1000 and 1000 of 2000; Kraken2 classified fewer
    # reads than fastp kept, so the Kraken2 total and fastp's own kept
    # count give different shares removed (C12).
    write_fastp(root, "barcode01", before=1000, after=800, low_q=120,
                short=60, many_n=20)
    write_fastp(root, "barcode02", before=2000, after=1000, low_q=700,
                short=250, many_n=50, q20=0.55, q30=0.3)
    write_kreport(root, "barcode01", 600, 100)
    write_kreport(root, "barcode02", 300, 600)


def tree_fastp_good(root):
    write_fastp(root, "barcode01", before=5000, after=4800, low_q=150,
                short=40, many_n=10)
    write_kreport(root, "barcode01", 4500, 300)


def tree_fastp_small(root):
    write_fastp(root, "barcode01", before=600, after=420, low_q=100,
                short=70, many_n=10)
    write_kreport(root, "barcode01", 400, 20)


def tree_chopper(root):
    # Kraken2 lags chopper for barcode01 (100 of chopper's 120 kept).
    write_chopper(root, "barcode01", 120, 150)
    write_chopper(root, "barcode02", 900, 1000)
    write_seqkit(root, "barcode01", 120)
    write_seqkit(root, "barcode02", 900)
    write_kreport(root, "barcode01", 80, 20)
    write_kreport(root, "barcode02", 500, 400)
    write_batch_stats(root, 1, files=3, estimated_reads=999)
    write_batch_stats(root, 2, files=2, estimated_reads=888)


def tree_seqkit_only(root):
    write_seqkit(root, "barcode01", 400)
    write_seqkit(root, "barcode02", 1500, mean_len=800)
    write_batch_stats(root, 1, files=4, estimated_reads=4321)


def tree_kraken_only(root):
    write_kreport(root, "barcode01", 30, 170)
    write_kreport(root, "barcode02", 900, 100)


def tree_nanoplot_only(root):
    write_nanoplot(root, "barcode01")
    write_nanoplot(root, "barcode02")


TREES = {
    "fastp": tree_fastp, "fastp_good": tree_fastp_good,
    "fastp_small": tree_fastp_small, "chopper": tree_chopper,
    "seqkit_only": tree_seqkit_only, "kraken_only": tree_kraken_only,
    "nanoplot_only": tree_nanoplot_only,
}


def build_tree(root, name):
    TREES[name](str(root))
    _backdate(str(root))
    return {"results_output_directory": str(root), "main_dir": str(root)}


@pytest.fixture(autouse=True)
def _fresh_loaders():
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    built = {}
    for name in TREES:
        built[name] = build_tree(tmp_path_factory.mktemp(f"qc_{name}"), name)
    return built


# --------------------------------------------------------------------------- #
# the expected side: the Dash tab as it was before Task 10
# --------------------------------------------------------------------------- #

#: What Dash's ``update_stage_strip``, ``update_qc_action_guidance`` and
#: ``update_qc_stats`` rendered over these trees, recorded before Task 10
#: made them render the view (ruling P2). A strip is its slots
#: (heading, count, note, subtitle), the share removed and the rate with the
#: level its colour stood for (Dash's em dash recorded as ``NO_VALUE_TEXT``);
#: the guidance is (tone, lead, items, body); the lines are the ten texts.
RECORDED = json.loads(
    (Path(__file__).parent / "fixtures" / "qc_oracle" / "qc.json")
    .read_text(encoding="utf-8"))


def _plain(value):
    """``value`` as JSON holds it (tuples become lists)."""
    return json.loads(json.dumps(value))


def _oracle_id(tree, sample, amplicon):
    return f"{tree}-{sample}-{'amp' if amplicon else 'long'}"


def dash_strip(case_id):
    """Texts of Dash's stage strip; None for "Waiting for data..."."""
    return RECORDED["oracle"][case_id]["strip"]


def dash_guidance(case_id):
    """(tone, lead, items, body) of Dash's guidance banner."""
    return RECORDED["oracle"][case_id]["guidance"]


def dash_lines(case_id):
    """The ten technical lines of Dash's ``update_qc_stats``."""
    return tuple(RECORDED["oracle"][case_id]["lines"])


# --------------------------------------------------------------------------- #
# the view side
# --------------------------------------------------------------------------- #

def view_strip(view):
    if view.stage is None:
        return None
    s = view.stage

    def slot(x):
        return (x.heading, x.count_text, x.note, x.subtitle)
    return {"raw": slot(s.raw), "filtered": slot(s.filtered),
            "classified": slot(s.classified),
            "filter_delta": s.filter_delta_text,
            "rate": (s.classification_rate.text, s.classification_rate.level)}


def view_guidance(view):
    g = view.guidance
    return (g.tone, g.lead, g.items, g.body)


def _gather(config, sample, amplicon=False, **kw):
    cfg = dict(config, **(AMPLICON if amplicon else LONG_READ))
    return gather_qc(config=cfg, main_dir=config["main_dir"], sample=sample,
                     **kw)


#: Dash's former label of the N-base line, kept in the recording, and the
#: view's corrected one (final review of plan 3c, item 3).
DASH_N_BASE_LABEL = "Too low complexity"
VIEW_N_BASE_LABEL = "Too many N bases"


def _n_base_label(key, view_text):
    """``view_text`` with Dash's former label of the N-base line, so the
    oracle compares the value of that line and not the corrected label."""
    if key == "qc-low-complexity" and view_text.startswith(VIEW_N_BASE_LABEL):
        return DASH_N_BASE_LABEL + view_text[len(VIEW_N_BASE_LABEL):]
    return view_text


def _c3(dash_text, view_text):
    """True when the two differ exactly by C3: Dash's 0 for the mark."""
    label = view_text.split(":", 1)[0]
    return (view_text == f"{label}: {NO_VALUE_TEXT}"
            and dash_text in (f"{label}: 0", f"{label}: 0 (0%)"))


ORACLE = [
    # (tree, sample, amplicon, C12 applies to the strip's delta)
    ("fastp", "All Samples", False, True),
    ("fastp", "barcode01", False, True),
    ("fastp", "barcode02", False, True),
    ("fastp_good", "barcode01", False, False),
    ("fastp_small", "All Samples", False, False),
    ("chopper", "All Samples", False, False),
    ("chopper", "barcode01", False, False),
    ("chopper", "barcode02", True, False),
    ("seqkit_only", "All Samples", False, False),
    ("seqkit_only", "barcode02", True, False),
    ("kraken_only", "All Samples", False, False),
    ("kraken_only", "barcode01", True, False),
    ("kraken_only", "barcode02", True, False),
    ("nanoplot_only", "All Samples", False, False),
    ("nanoplot_only", "barcode01", False, False),
]


@pytest.mark.parametrize("tree,sample,amplicon,c12", ORACLE,
                         ids=[f"{t}-{s}-{'amp' if a else 'long'}"
                              for t, s, a, _ in ORACLE])
def test_the_view_states_what_dash_shows(trees, tree, sample, amplicon, c12):
    case_id = _oracle_id(tree, sample, amplicon)
    view = _gather(trees[tree], sample, amplicon)

    expected, got = dash_strip(case_id), _plain(view_strip(view))
    if c12:
        # C12: Dash's fastp delta divides by the Kraken2 total; the view
        # by fastp's own kept count.
        expected.pop("filter_delta"), got.pop("filter_delta")
    if expected["filtered"][1] == "0" and got["filtered"][1] == NO_VALUE_TEXT:
        # C3 (None is never shown as 0): nothing measured the reads that
        # passed the filter.
        expected["filtered"] = got["filtered"]
    assert got == expected

    assert _plain(view_guidance(view)) == dash_guidance(case_id)

    dash = dash_lines(case_id)
    lines = tuple(line.text for line in view.technical)
    assert tuple(line.key for line in view.technical) == LINE_KEYS
    # C4: files awaiting processing has its own test.
    for key, d, v in zip(LINE_KEYS[:-1], dash[:-1], lines[:-1]):
        v = _n_base_label(key, v)
        assert d == v or _c3(d, v), (key, d, v)


def test_the_oracle_covers_every_tone_and_band(trees):
    """The oracle cases reach each guidance tone and each rate level."""
    tones, levels = set(), set()
    for tree, sample, amplicon, _ in ORACLE:
        view = _gather(trees[tree], sample, amplicon)
        tones.add(view.guidance.tone)
        levels.add(view.stage.classification_rate.level)
    assert tones == {"none", "good", "review", "action"}
    assert levels == {LEVEL_GOOD, LEVEL_FAIR, LEVEL_POOR, LEVEL_NOT_MEASURED}


def test_the_cards_are_task_2s_views_of_the_same_inputs(trees):
    for tree in ("fastp", "chopper", "seqkit_only"):
        config = trees[tree]
        view = _gather(config, "All Samples", amplicon=True)
        inputs = load_qc_inputs(config=config, main_dir=config["main_dir"],
                                sample="All Samples")
        assert view.amplicon_mode is True
        assert view.base_quality == base_quality_view(inputs, amplicon=True)
        assert view.read_statistics == read_statistics_view(inputs,
                                                            amplicon=True)


# --------------------------------------------------------------------------- #
# corrections and review focus
# --------------------------------------------------------------------------- #

def _line(view, key):
    return next(line for line in view.technical if line.key == key)


@pytest.mark.parametrize("counts_file", ["absent", "incomplete"])
def test_no_pre_filter_count_is_not_recorded_never_estimated(
        tmp_path, counts_file):
    """Review Focus 1, C2: a chopper run with no counts file, or an
    incomplete one, has no pre-filter count, whatever the batch stats
    estimate."""
    write_kreport(str(tmp_path), "barcode01", 800, 200)
    write_batch_stats(str(tmp_path), 1, files=2, estimated_reads=5000)
    if counts_file == "incomplete":
        _write(os.path.join(str(tmp_path), "chopper", "barcode01", "counts",
                            "barcode01.1.chopper_counts.txt"),
               "chopper: reading input\n")      # no "Kept" line yet
    _backdate(str(tmp_path))
    assert os.path.isdir(os.path.join(str(tmp_path), "chopper")) == (
        counts_file == "incomplete")
    config = {"results_output_directory": str(tmp_path),
              "main_dir": str(tmp_path)}
    # Dash stated the estimate as the raw count before Task 10.
    assert RECORDED["no_pre_filter_raw_line"][counts_file] == (
        "Raw reads (before filtering): 5,000")

    for sample in ("barcode01", "All Samples"):
        view = _gather(config, sample)
        raw = _line(view, "qc-reads-pre-filtering")
        assert raw.value is None
        assert raw.text == ("Raw reads (before filtering): not recorded "
                            "(the read filter reports no input count)")
        passed = _line(view, "qc-reads-passed")
        assert "%" not in passed.text
        for key in ("qc-reads-removed", "qc-low-quality", "qc-too-short",
                    "qc-low-complexity"):
            line = _line(view, key)
            assert line.value is None and line.text.endswith("not recorded")
        assert view.stage.raw.heading == "READS PROCESSED"
        assert view.stage.filter_delta_text == "N/A"
        assert not any("Pass rate" in item for item in view.guidance.items)
        assert "5,000" not in qc_csv(view)


def test_qc_without_classification_is_not_a_zero_rate(trees):
    """Review Focus 2, C3: SeqKit output without a Kraken2 report, and the
    reverse, state only what was measured."""
    view = _gather(trees["seqkit_only"], "barcode01")
    for key in ("qc-classified-reads", "qc-unclassified-reads"):
        line = _line(view, key)
        assert line.value is None
        assert line.text.endswith(f": {NO_VALUE_TEXT}")
        assert "0%" not in line.text
    assert view.stage.classified.count is None
    assert view.stage.classification_rate.value is None
    assert view.stage.classification_rate.level == LEVEL_NOT_MEASURED
    assert view.base_quality.read_set.mismatch is None
    assert view.read_statistics.read_set.mismatch is None
    assert not any("identified" in item for item in view.guidance.items)
    # Dash stated the absent counts as zero before Task 10.
    dash = RECORDED["seqkit_only_barcode01_lines"]
    assert dash[6] == "Classified reads: 0 (0%)"

    view = _gather(trees["kraken_only"], "barcode02")
    passed = _line(view, "qc-reads-passed")
    assert passed.value is None
    assert passed.text == f"Reads that passed filtering: {NO_VALUE_TEXT}"
    assert _line(view, "qc-classified-reads").text == (
        "Classified reads: 900 (90.0%)")
    assert view.base_quality is None and view.read_statistics is None
    assert view.guidance.tone == "good"


def test_a_report_counting_zero_reads_is_filtered_zero_and_unclassified_rate(
        tmp_path):
    """A Kraken2 report that counts no reads (nanometanf's placeholder for a
    sample without reads) is a measured 0 entering classification; the
    classified count and the rate have nothing to divide by, so they are
    not measured (Dash's behaviour, kept; checklist row QC-88)."""
    _write(os.path.join(str(tmp_path), "kraken2", "barcode01.kraken2.report.txt"),
           "100.00\t0\t0\tU\t0\tunclassified\n0.00\t0\t0\tR\t1\troot\n")
    _backdate(str(tmp_path))
    config = {"main_dir": str(tmp_path), "results_output_directory": str(tmp_path)}
    for sample in ("barcode01", "All Samples"):
        strip = _gather(config, sample).stage
        assert (strip.filtered.count, strip.filtered.count_text) == (0, "0"), sample
        assert (strip.classified.count, strip.classified.count_text) == (
            None, NO_VALUE_TEXT), sample
        assert strip.classification_rate.value is None
        assert strip.classification_rate.text == NO_VALUE_TEXT
        assert strip.classification_rate.label == "Not measured"


def test_new_chopper_counts_are_read_without_an_epoch_move(tmp_path):
    """Review Focus 5: chopper's counts sit outside the folders the epoch
    watches; the next request reads a new counts file all the same."""
    root = str(tmp_path)
    write_seqkit(root, "barcode01", 120)
    write_kreport(root, "barcode01", 100, 20)
    _backdate(root)
    check_data_freshness(root)               # the loaders' epoch is set
    config = {"results_output_directory": root, "main_dir": root}

    before = _gather(config, "barcode01")
    assert _line(before, "qc-reads-pre-filtering").value is None

    write_chopper(root, "barcode01", 120, 160)
    after = _gather(config, "barcode01")
    raw = _line(after, "qc-reads-pre-filtering")
    assert raw.value == 160
    assert raw.text == "Raw reads (before filtering): 160"
    assert _line(after, "qc-reads-passed").text == (
        "Reads that passed filtering: 120 (75.0%)")
    assert after.stage.raw.heading == "RAW READS"
    assert after.stage.filter_delta_text == "25.0% removed"


def test_files_awaiting_counts_sample_folders(tmp_path):
    """C4: the inbox count is the backend's (sample folders included) less
    the files processed, and exists only for a run in this process."""
    root = str(tmp_path / "results")
    write_kreport(root, "barcode01", 80, 20)
    write_batch_stats(root, 1, files=5, estimated_reads=100)
    inbox = tmp_path / "inbox"
    for barcode in ("barcode01", "barcode02"):
        for i in range(6):
            _write(str(inbox / barcode / f"r{i}.fastq.gz"), "@r\nA\n+\nI\n")
    _backdate(root)
    config = {"results_output_directory": root, "main_dir": root,
              "nanopore_output_directory": str(inbox)}
    # Dash listed only the inbox's top level before Task 10.
    assert RECORDED["by_barcode_inbox_lines"][9] == (
        "Files awaiting processing: 0")

    running = {"running": True, "files_waiting": 12}
    assert inbox_files_from_status(running) == 12
    view = _gather(config, "All Samples",
                   inbox_files=inbox_files_from_status(running))
    waiting = _line(view, "qc-waiting-files")
    assert (waiting.value, waiting.text) == (7, "Files awaiting processing: 7")
    assert _line(view, "qc-processed-files").text == "Files processed: 5"

    clamped = _gather(config, "All Samples", inbox_files=3)
    assert _line(clamped, "qc-waiting-files").value == 0

    for status in ({"running": False, "completed": True, "files_waiting": 9},
                   {"running": False, "stopped_run": True,
                    "files_waiting": 9}):
        assert inbox_files_from_status(status) == 9
    idle = {"running": False, "completed": False, "stopped_run": False,
            "pipeline_status": "idle", "files_waiting": 0}
    for status in (idle, None, {}):
        assert inbox_files_from_status(status) is None
    view = _gather(config, "All Samples",
                   inbox_files=inbox_files_from_status(idle))
    waiting = _line(view, "qc-waiting-files")
    assert waiting.value is None
    assert waiting.text == f"Files awaiting processing: {NO_VALUE_TEXT}"


def test_files_awaiting_needs_a_processed_count(tmp_path):
    """Without a batch snapshot the files processed are not measured, and
    the inbox count alone is not a count of files awaiting processing
    (a finished batch run's inbox holds only processed files)."""
    root = str(tmp_path)
    write_kreport(root, "barcode01", 80, 20)
    _backdate(root)
    view = _gather({"results_output_directory": root, "main_dir": root},
                   "All Samples", inbox_files=12)
    assert _line(view, "qc-processed-files").value is None
    assert _line(view, "qc-processed-files").text == (
        f"Files processed: {NO_VALUE_TEXT}")
    assert _line(view, "qc-waiting-files").value is None


def test_the_strip_dates_the_data_not_the_render(trees):
    """C8: the strip states when the results last changed. Before Task 10
    Dash's strip opened with "Last updated HH:MM:SS", the time of the
    render."""
    config = trees["fastp"]
    assert RECORDED["strip_time_line_prefix"] == "Last updated "

    stamp = 1_764_400_000.0
    first = _gather(config, "All Samples", data_changed_at=stamp)
    with patch("time.time", return_value=stamp + 3600):
        second = _gather(config, "All Samples", data_changed_at=stamp)
    assert first.stage.data_changed_at == stamp
    assert first == second
    assert "Last updated" not in repr(first)
    assert _gather(config, "All Samples").stage.data_changed_at is None


def test_states_follow_the_report(tmp_path):
    """Plan 3a's rule: always load; ``no_output`` only when nothing loaded,
    ``has_output`` is false and no report is on disk."""
    reported = tmp_path / "reported"
    write_kreport(str(reported), "barcode01", 80, 20)
    _backdate(str(reported))
    view = gather_qc(config={}, main_dir=str(reported), sample="barcode01",
                     has_output=False)            # the manifest says failed
    assert view.state == "ok"

    empty = tmp_path / "empty"
    empty.mkdir()
    view = gather_qc(config={}, main_dir=str(empty), sample="barcode01",
                     has_output=False)
    assert (view.state, view.title) == ("no_output", "No Quality Data")
    assert view.message == "This sample has produced no output."
    view = gather_qc(config={}, main_dir=str(empty), sample="barcode01")
    assert view.state == "not_measured"
    assert view.message == "No quality output could be read for this sample yet."

    unread = tmp_path / "unread"                  # inside the stability window
    write_kreport(str(unread), "barcode01", 80, 20)
    view = gather_qc(config={}, main_dir=str(unread), sample="barcode01",
                     has_output=False)
    assert view.state == "not_measured"

    view = gather_qc(config={}, main_dir=str(tmp_path / "absent"),
                     sample="barcode01")
    assert view.state == "no_results"
    assert view.stage is None and view.base_quality is None
    assert all(line.value is None for line in view.technical)

    view = gather_qc(config={"results_output_directory": str(reported)},
                     main_dir=None, sample=None)
    assert (view.state, view.sample) == ("ok", "All Samples")


def test_a_failed_load_is_the_error_state(trees, caplog):
    config = trees["fastp"]
    caplog.set_level("DEBUG", logger="nanometa_live.viewmodels.qc")
    with patch("nanometa_live.viewmodels.qc_inputs.load_fastp_data",
               side_effect=OSError("disk gone")):
        view = _gather(config, "barcode01")
    # The view logs at DEBUG; the routes log once per message.
    records = [r for r in caplog.records if r.name == "nanometa_live.viewmodels.qc"]
    assert records and all(r.levelname == "DEBUG" for r in records)
    assert view.state == "error"
    assert view.message == "disk gone"
    assert view.technical[0].text == (
        "Raw reads (before filtering): error (disk gone)")
    assert all(line.value is None for line in view.technical)
    assert view.stage is None and view.guidance.tone == "none"
    assert error_qc_view("barcode01", "disk gone") == view


def test_the_after_filtering_heading_names_the_cards_source(trees):
    """C11: Dash's heading names SeqKit whatever fed the cards."""
    assert _gather(trees["fastp"], "All Samples").after_filtering_heading == (
        "(fastp)")
    assert _gather(trees["chopper"], "barcode01").after_filtering_heading == (
        "(SeqKit · chopped.fastq.gz)")
    for tree in ("kraken_only", "nanoplot_only"):
        assert _gather(trees[tree], "All Samples").after_filtering_heading is None


def test_the_share_removed_uses_the_filters_own_kept_count(trees):
    """C12: fastp's kept 800 of 1000 is 20% removed, not the 30% that the
    Kraken2 total of 700 gives (Dash's share before Task 10)."""
    config = trees["fastp"]
    assert RECORDED["fastp_barcode01_strip"]["filter_delta"] == (
        "30.0% removed")
    view = _gather(config, "barcode01")
    assert view.stage.filter_delta_text == "20.0% removed"
    assert _line(view, "qc-reads-passed").text == (
        "Reads that passed filtering: 800 (80.0%)")
    assert view.stage.filtered.count == 700        # entered classification

    view = _gather(trees["chopper"], "barcode01")  # kept 120 of 150
    assert view.stage.filter_delta_text == "20.0% removed"


def test_csv_states_the_page_numbers(trees):
    """C10: one row per measured line and card value, as the view states it."""
    for tree, sample in (("fastp", "All Samples"), ("chopper", "barcode01"),
                         ("kraken_only", "barcode02")):
        view = _gather(trees[tree], sample)
        rows = list(csv.DictReader(io.StringIO(qc_csv(view))))
        assert all(row["sample"] == view.sample for row in rows)
        by_metric = {row["metric"]: row for row in rows}
        measured = [line for line in view.technical if line.value is not None]
        expected = {line.text.split(":", 1)[0] for line in measured}
        for line in measured:
            row = by_metric[line.text.split(":", 1)[0]]
            assert row["value"] == str(line.value)
            assert row["text"] == line.text.split(": ", 1)[1]
        cards = []
        if view.base_quality is not None:
            cards += [("Q20 rate (%)", view.base_quality.q20),
                      ("Q30 rate (%)", view.base_quality.q30)]
        if view.read_statistics is not None:
            cards += [("Read length N50 (bp)", view.read_statistics.n50),
                      ("GC content (%)", view.read_statistics.gc)]
        for metric, banded in cards:
            if banded.value is None:
                assert metric not in by_metric
                continue
            expected.add(metric)
            assert float(by_metric[metric]["value"]) == pytest.approx(
                banded.value, abs=1e-3)
            assert by_metric[metric]["text"] == banded.text
        if view.base_quality is not None:
            expected.add("Bases processed")
            assert by_metric["Bases processed"]["value"] == str(
                view.base_quality.total_bases)
        if view.read_statistics is not None:
            expected.add("Mean read length (bp)")
            assert by_metric["Mean read length (bp)"]["text"] == (
                view.read_statistics.mean_length_text)
        assert set(by_metric) == expected
    # A view that states no numbers says why (Task 6 ruling 2).
    view = _gather(trees["nanoplot_only"], "All Samples")
    assert view.state == "not_measured"
    assert qc_csv(view).splitlines() == [
        "sample,metric,value,text",
        "All Samples,State,not_measured,No Quality Data: No quality output "
        "could be read for this sample yet."]


def test_the_view_is_plain_data(trees):
    """Frozen dataclasses of plain values: the API serialises them."""
    view = _gather(trees["chopper"], "All Samples")
    assert isinstance(view, QcView)
    json.dumps(dataclasses.asdict(view))
    with pytest.raises(dataclasses.FrozenInstanceError):
        view.state = "error"


def test_the_filter_subtitle_names_the_filter_that_counted(trees):
    """C14: the strip's first subtitle names the filter whose count it
    shows; without a filter count, the configured QC tool. Dash named
    Chopper whatever ran before Task 10."""
    def subtitle(tree, sample, **config):
        return _gather(dict(trees[tree], **config), sample).stage.raw.subtitle

    # A count from the filter's own file names that filter, whatever the
    # configuration says.
    assert subtitle("fastp", "barcode01", qc_tool="chopper") == "(FASTP)"
    assert subtitle("chopper", "barcode01", qc_tool="fastp") == "(Chopper)"
    # No filter count was read: the configured tool.
    assert RECORDED["seqkit_only_filtlong_barcode01_strip"]["raw"][3] == (
        "(Chopper)")
    for tool, label in (("filtlong", "(Filtlong)"), ("Filtlong", "(Filtlong)"),
                        ("fastp", "(FASTP)"), ("chopper", "(Chopper)")):
        assert subtitle("seqkit_only", "barcode01", qc_tool=tool) == label
        assert subtitle("nanoplot_only", "All Samples", qc_tool=tool) == label
    # Not configured: the configuration's default tool, chopper.
    assert subtitle("kraken_only", "All Samples") == "(Chopper)"


def test_a_kept_count_above_the_raw_count_states_no_share():
    """QC-71, a correction (final review of plan 3c, item 5): when the reads
    that passed exceed the raw count (two counts taken at different moments
    of a running filter), the lines state both counts as read and the pass
    rate and the removal as not recorded, as the stage strip states its
    share removed as N/A. The raw count used to be raised to the passed
    count, so the lines read "1,000 (100.0%)" passed and "0 (0.0%)" removed
    beside the strip's 900 raw reads and N/A."""
    from nanometa_live.viewmodels.qc import (
        build_stage_strip, build_technical_lines)
    from nanometa_live.viewmodels.qc_inputs import QcInputs

    inputs = QcInputs(fastp_payloads=(), seqkit=None, chopper=(900, 1000),
                      classified=None, unclassified=None)
    lines = {line.key: line for line in build_technical_lines(inputs)}
    assert lines["qc-reads-pre-filtering"].value == 900
    assert lines["qc-reads-pre-filtering"].text == (
        "Raw reads (before filtering): 900")
    assert lines["qc-reads-passed"].value == 1000
    assert lines["qc-reads-passed"].text == (
        "Reads that passed filtering: 1,000 (pass rate not recorded: more "
        "reads passed than were counted before filtering)")
    assert lines["qc-reads-removed"].value is None
    assert lines["qc-reads-removed"].text == (
        "Total reads removed: not recorded (more reads passed than were "
        "counted before filtering)")
    for key in ("qc-low-quality", "qc-too-short", "qc-low-complexity"):
        assert lines[key].value is None
        assert "%" not in lines[key].text
    strip = build_stage_strip(inputs, amplicon=False)
    assert strip.raw.count == 900
    assert strip.filter_delta_text == "N/A"
    # The same for fastp's pair.
    fastp = QcInputs(fastp_payloads=(), seqkit=None, classified=None,
                     unclassified=None,
                     fastp_stats={"total_reads_before": 900,
                                  "total_reads_after": 1000,
                                  "low_quality": 0, "too_short": 0,
                                  "too_many_N": 0})
    lines = {line.key: line for line in build_technical_lines(fastp)}
    assert lines["qc-reads-pre-filtering"].value == 900
    assert lines["qc-reads-removed"].value is None
    assert "100.0%" not in lines["qc-reads-passed"].text


def test_a_filter_that_removed_every_read_states_its_share():
    """Final review of plan 3c, item 4: a measured kept count of 0 is a
    measurement, not an absent count, so the strip states 100.0% removed
    (it read N/A), and the lines and the guidance agree with it."""
    from nanometa_live.viewmodels.qc import (
        build_guidance, build_stage_strip, build_technical_lines)
    from nanometa_live.viewmodels.qc_inputs import QcInputs

    chopper = QcInputs(fastp_payloads=(), seqkit=None, chopper=(1000, 0),
                       classified=None, unclassified=None)
    fastp = QcInputs(fastp_payloads=(), seqkit=None, classified=None,
                     unclassified=None,
                     fastp_stats={"total_reads_before": 1000,
                                  "total_reads_after": 0,
                                  "low_quality": 600, "too_short": 300,
                                  "too_many_N": 100})
    for inputs in (chopper, fastp):
        strip = build_stage_strip(inputs, amplicon=False)
        assert strip.raw.count == 1000
        assert strip.filter_delta_text == "100.0% removed"
        lines = {line.key: line for line in build_technical_lines(inputs)}
        assert lines["qc-reads-pre-filtering"].value == 1000
        assert lines["qc-reads-passed"].text == (
            "Reads that passed filtering: 0 (0.0%)")
        assert lines["qc-reads-removed"].text == (
            "Total reads removed: 1,000 (100.0%)")
        guidance = build_guidance(inputs)
        assert guidance.tone == "action"
        assert any("Pass rate is below 60%" in i for i in guidance.items)
    lines = {line.key: line for line in build_technical_lines(fastp)}
    assert lines["qc-low-complexity"].text == "Too many N bases: 100 (10.0%)"


def test_the_n_base_line_names_what_it_counts():
    """Final review of plan 3c, item 3, a correction: the third removal
    reason is fastp's ``too_many_N_reads`` (reads with too many N bases),
    which Dash labelled "Too low complexity"; fastp's low-complexity filter
    is a different count, and no line states it."""
    from nanometa_live.viewmodels.qc import STAT_LINES, build_technical_lines
    from nanometa_live.viewmodels.qc_inputs import QcInputs

    assert dict(STAT_LINES)["qc-low-complexity"] == "Too many N bases"
    inputs = QcInputs(fastp_payloads=(), seqkit=None, classified=None,
                      unclassified=None,
                      fastp_stats={"total_reads_before": 1000,
                                   "total_reads_after": 800,
                                   "low_quality": 100, "too_short": 60,
                                   "too_many_N": 40})
    lines = {line.key: line for line in build_technical_lines(inputs)}
    assert lines["qc-low-complexity"].text == "Too many N bases: 40 (20.0%)"
    assert lines["qc-low-complexity"].value == 40
    assert RECORDED["oracle"]["fastp-barcode01-long"]["lines"][5].startswith(
        "Too low complexity: ")


def test_read_totals_are_root_plus_unclassified(tmp_path):
    """QC-83: every read total of the page (the strip, the classified
    line, the Sample Breakdown and the charts) is Kraken2's root plus
    unclassified (``get_classification_stats``), never the sum of the
    per-rank ``reads`` column. The report below lists only part of the
    reads its root counts (as a pruned report does), so the two differ:
    root plus unclassified is 1,000 and the column sums to 600."""
    from nanometa_live.viewmodels.qc_charts import gather_qc_charts
    from nanometa_live.viewmodels.qc_table import gather_qc_table

    root = str(tmp_path)
    _write(os.path.join(root, "kraken2", "barcode01.kraken2.report.txt"),
           "10.00\t100\t100\tU\t0\tunclassified\n"
           "90.00\t900\t0\tR\t1\troot\n"
           "50.00\t500\t500\tS\t562\t  Escherichia coli\n")
    _backdate(root)
    config = {"results_output_directory": root, "main_dir": root}
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    assert int(load_kraken_data(root, "barcode01")["reads"].sum()) == 600

    for sample in ("barcode01", "All Samples"):
        view = _gather(config, sample)
        assert view.stage.filtered.count == 1000, sample
        assert view.stage.classified.count == 900, sample
        assert _line(view, "qc-classified-reads").text == (
            "Classified reads: 900 (90.0%)")
    [row] = gather_qc_table(config=config, main_dir=None).rows
    assert (row.reads_cumul, row.rate_cumul.value) == (1000, 90.0)
    charts = gather_qc_charts(config=config, main_dir=None)
    assert [(b.sample, b.reads) for b in charts.bars] == [("barcode01", 1000)]


@pytest.mark.parametrize("module", ["qc", "qc_cards", "qc_inputs", "qc_table",
                                    "qc_charts"])
def test_each_qc_view_module_can_be_imported_first(module):
    """A QC view module imported first in a fresh interpreter (a script, a
    single test file, a worker) loads. ``qc_charts`` reaches the app
    package, whose import reaches ``app/layouts/qc_layout.py``; a
    module-level import of ``qc_charts`` there met the module half
    initialised and failed (found in plan 3c Task 12: running
    ``tests/test_viewmodels_qc_charts.py`` alone failed at collection)."""
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-c", f"import nanometa_live.viewmodels.{module}"],
        capture_output=True, text=True, timeout=120,
        cwd=str(Path(__file__).resolve().parents[1]))
    assert proc.returncode == 0, proc.stderr[-2000:]
