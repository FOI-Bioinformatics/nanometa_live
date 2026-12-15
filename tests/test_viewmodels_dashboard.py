"""The Dashboard view: the tiles, the Sample Quality card, the waiting
banner, the data's age and the sample table.

Every value is compared with what today's Dash callbacks show for the same
results tree (``update_dashboard_metrics``, ``update_quality_card``,
``update_dashboard_sample_table`` and ``toggle_waiting_banner``, extracted
from a throwaway app). The view differs from Dash in one respect, by design:
a number that was not measured is None, where Dash showed "0" beside a state
that already says so (a sample not yet read, a load that failed). Dash now
renders the view and shows its "not available" mark there.
"""

import dataclasses
import json
import os
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from nanometa_live.app.components.modern_components import QualityScoreBadge
from nanometa_live.app.tabs import dashboard_helpers
from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
from nanometa_live.app.utils.first_batch import first_batch_seen
from nanometa_live.viewmodels import dashboard as dv
from nanometa_live.viewmodels.samples import SampleInfo, build_sample_views
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.memo_handshakes import ArrivalLocks
from tests.organism_trees import backdate, report_rows, report_text

pytestmark = pytest.mark.unit

SEQKIT_HEADER = (
    "file\tformat\ttype\tnum_seqs\tsum_len\tmin_len\tavg_len\tmax_len"
    "\tQ1\tQ2\tQ3\tsum_gap\tN50\tQ20(%)\tQ30(%)\tAvgQual\tGC(%)\n")
PLACEHOLDER = "100.00\t0\t0\tU\t0\tunclassified\n"


# --------------------------------------------------------------------------- #
# Trees
# --------------------------------------------------------------------------- #

def _report(seed, share=None, n_species=40):
    """A report; ``share`` sets the unclassified share of all reads."""
    if share is None:
        return report_text(report_rows(n_species, 8, 3, seed=seed))
    rows = report_rows(n_species, 8, 3, seed=seed, unclassified=0)
    classified = next(r.cumul for r in rows if r.name == "root")
    unclassified = round(classified * share / (1.0 - share))
    return report_text(report_rows(n_species, 8, 3, seed=seed,
                                   unclassified=unclassified))


def _seqkit_row(sample, num_seqs, sum_len, n50, q):
    avg = sum_len / num_seqs if num_seqs else 0.0
    return (f"{sample}.fastq.gz\tFASTQ\tDNA\t{num_seqs}\t{sum_len}\t50"
            f"\t{avg:.1f}\t9000\t500\t{avg:.1f}\t1800\t0\t{n50}\t88.5\t70.0"
            f"\t{q:.2f}\t44.0\n")


def _nanostats(mean_q, reads, bases, n50):
    return (f"Mean read length: {bases / max(reads, 1):,.1f}\n"
            f"Mean read quality: {mean_q}\nNumber of reads: {reads:,}\n"
            f"Total bases: {bases:,}\nRead length N50: {n50:,}\n")


def write_tree(root, samples, *, qc=None, shares=None, mean_q=17.3,
               placeholder=(), n_species=40):
    """``<root>/results`` with one report per sample and, per ``qc``, a
    seqkit TSV or a NanoStats file per sample. Back-dated so every loader
    reads every file at once."""
    results = Path(root) / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True, exist_ok=True)
    shares = shares or {}
    for i, sample in enumerate(samples):
        text = (PLACEHOLDER if sample in placeholder
                else _report(i + 1, shares.get(sample), n_species))
        (kraken / f"{sample}.kraken2.report.txt").write_text(text)
        bases = 1_000 * (i + 1) ** 4 + 517
        n50 = (0, 640, 1_500, 12_345)[i % 4]
        if qc == "seqkit":
            d = results / "seqkit"
            d.mkdir(exist_ok=True)
            (d / f"{sample}.tsv").write_text(SEQKIT_HEADER + _seqkit_row(
                sample, 100 + i, bases, n50, mean_q + i / 10))
        elif qc == "nanoplot":
            d = results / "nanoplot" / sample
            d.mkdir(parents=True, exist_ok=True)
            (d / "NanoStats.txt").write_text(
                _nanostats(mean_q + i / 10, 100 + i, bases, n50))
    backdate(results)
    return results


def _infos(samples, *, no_output=(), negative=()):
    return [SampleInfo(name=s, display_name=s, has_output=s not in no_output,
                       negative_control=s in negative) for s in samples]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """No loader or sample cache leaks in or out."""
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

    def clear():
        loader_utils.clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    clear()
    yield
    clear()


# --------------------------------------------------------------------------- #
# The oracle: today's Dash callbacks
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def dash_app():
    return make_callback_app(register_dashboard_callbacks)


def _text(component):
    """The visible text of a component (children strings, depth first)."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return str(component)
    if isinstance(component, (list, tuple)):
        return "".join(_text(c) for c in component)
    return _text(getattr(component, "children", None))


class Dash:
    """What the Dash tab shows for one tree, through its own callbacks."""

    def __init__(self, app, results, samples, status=None):
        self.app = app
        self.config = {"results_output_directory": str(results)}
        self.status = status if status is not None else {"running": False}
        self.available = ["All Samples"] + list(samples)
        fake = MagicMock(triggered_id="results-fingerprint",
                         triggered=[{"prop_id": "results-fingerprint.data"}])
        cache_fn = get_callback_fn(app, "dashboard-overall-status-cache")
        with patch.object(dash_mod, "ctx", fake):
            self.cache = cache_fn(f"fp-{uuid.uuid4()}", 0, None, self.config,
                                  self.status, self.available, None)[0]

    def tiles(self, sample):
        from nanometa_live.app.tabs import dashboard_tab
        fn = get_callback_fn(self.app, "dashboard-sequences-count")
        # Fired by the status cache (the tiles' gate reads the context).
        fired = MagicMock(triggered_id="dashboard-overall-status-cache",
                          triggered_prop_ids={
                              "dashboard-overall-status-cache.data":
                                  "dashboard-overall-status-cache"})
        with patch.object(dashboard_tab, "ctx", fired):
            seq, org, _, _shown = fn(self.cache, sample, 0, self.config,
                                     self.available, None)
        return seq, org

    def quality(self):
        fn = get_callback_fn(self.app, "dashboard-quality-card-content")
        children = fn("fp", self.config, self.status)
        label = _text(children[1])
        q = _text(children[2]) if len(children) == 4 else ""
        return label, q

    def table(self):
        fn = get_callback_fn(self.app, "dashboard-sample-count")
        rows, count = fn(self.cache)
        return rows, count


def _dash_waiting(app, main_dir, status):
    fn = get_callback_fn(app, "waiting-banner-container")
    fingerprint = {"first_batch_seen": first_batch_seen(str(main_dir))}
    style, _elapsed = fn(fingerprint, status, 0)
    return style.get("display") == "block"


def _view(results, sample, **kw):
    kw.setdefault("running", False)
    kw.setdefault("run_started_at", None)
    return dv.gather_dashboard(config={"results_output_directory": str(results)},
                               sample=sample, main_dir=str(results), **kw)


def _assert_tiles_agree(view, dash_tiles):
    seq, org = dash_tiles
    assert view.state == "ok"
    assert f"{view.sequences_analysed:,}" == seq
    assert str(view.organisms_found) == org


def _assert_row_agrees(row, dash_row):
    """Each text is Dash's string; each number the value it came from."""
    assert row.sample == dash_row["sample"]
    assert row.status_label == dash_row["status"]
    assert row.grade_label == dash_row["quality"]
    assert row.bases_text == dash_row["bases"]
    assert row.n50_text == dash_row["n50"]
    assert row.match_rate_text == dash_row["class_rate"]
    if row.reads is None:
        # Not measured: Dash shows its "not available" mark beside its
        # status, as the view states None (a correction of Dash's "0").
        assert row.status in ("processing", "error")
        assert (dash_row["reads"], dash_row["organisms"]) == ("--", "--")
        assert row.species is None
    else:
        assert f"{row.reads:,}" == dash_row["reads"]
        assert row.species == dash_row["organisms"]


def _assert_table_agrees(rows, dash_rows, dash_count):
    assert dash_count == f"{len(rows)} samples"
    assert len(rows) == len(dash_rows)
    for row, dash_row in zip(rows, dash_rows):
        _assert_row_agrees(row, dash_row)


SAMPLES = [f"barcode{i:02d}" for i in range(1, 9)]


@pytest.mark.parametrize("qc", [None, "seqkit", "nanoplot"])
def test_the_view_shows_what_dash_shows(dash_app, tmp_path, qc):
    shares = {"barcode01": 0.1, "barcode02": 0.29, "barcode03": 0.3,
              "barcode04": 0.49, "barcode05": 0.5, "barcode06": 0.9}
    results = write_tree(tmp_path, SAMPLES, qc=qc, shares=shares,
                         placeholder=("barcode07",))
    listed = SAMPLES + ["barcode99"]          # listed, no report on disk
    dash = Dash(dash_app, results, listed)

    _assert_tiles_agree(_view(results, "All Samples"), dash.tiles("All Samples"))
    for sample in ("barcode02", "barcode07"):
        _assert_tiles_agree(_view(results, sample), dash.tiles(sample))

    label, q = dash.quality()
    card = _view(results, "All Samples").quality
    assert (card.label, card.mean_q_text) == (label, q)
    if qc is None:
        assert (card.level, card.mean_q) == ("pending", None)
    else:
        assert card.level == "good" and q.startswith("Q17.")

    rows = dv.build_sample_table(config=dash.config, main_dir=str(results),
                                 samples=_infos(listed))
    _assert_table_agrees(rows, *dash.table())
    if qc is not None:
        # Each sample's QC file is read once (tests/test_nanoplot_read_once.py).
        assert (rows[0].bases, rows[0].bases_text) == (1_517, "1.5 kb")
        assert (rows[1].n50, rows[1].n50_text) == (640, "640")
    words = {(r.status_label, r.grade_label) for r in rows}
    assert {("Complete", "Good"), ("Needs Review", "Fair"),
            ("Issue Detected", "Poor"), ("No reads", "No reads"),
            ("Processing", "Pending")} <= words


def test_96_samples(dash_app, tmp_path):
    samples = [f"barcode{i:02d}" for i in range(1, 97)]
    results = write_tree(tmp_path, samples, qc="seqkit", n_species=30)
    dash = Dash(dash_app, results, samples, status={"running": True})
    _assert_tiles_agree(_view(results, "All Samples"), dash.tiles("All Samples"))
    _assert_tiles_agree(_view(results, "barcode96"), dash.tiles("barcode96"))
    rows = dv.build_sample_table(config=dash.config, main_dir=str(results),
                                 samples=_infos(samples))
    _assert_table_agrees(rows, *dash.table())
    assert len(rows) == 96


def test_a_sample_without_output_and_one_not_measured(dash_app, tmp_path,
                                                       monkeypatch):
    results = write_tree(tmp_path, ["barcode01"])
    dash = Dash(dash_app, results, ["barcode01", "barcode02"])
    # No report and no output by the caller's lists. Dash shows "--".
    view = _view(results, "barcode02", has_output=False)
    assert (view.state, view.message) == ("no_output", dv.NO_OUTPUT_MESSAGE)
    assert (view.sequences_analysed, view.organisms_found) == (None, None)
    assert dash.tiles("barcode02") == ("--", "--")
    # No report, output by the caller's lists: not yet measured.
    view = _view(results, "barcode02", has_output=True)
    assert (view.state, view.message) == ("not_measured",
                                          dv.NOT_MEASURED_MESSAGE)
    assert view.sequences_analysed is None
    rows = dv.build_sample_table(
        config=dash.config, main_dir=str(results),
        samples=_infos(["barcode01", "barcode02"], no_output=("barcode02",)))
    _assert_table_agrees(rows, *dash.table())
    assert (rows[1].status, rows[1].grade, rows[1].has_output) == (
        "processing", "pending", False)


def test_a_sample_with_a_report_is_never_no_output(tmp_path, monkeypatch):
    """The manifest's ``failed_samples`` predicts output; it never decides
    a load. A sample whose report loads is ``ok`` and its row has output;
    one whose report is on disk but was left unread is not yet measured."""
    results = write_tree(tmp_path, ["barcode01", "barcode02"])
    canonical = results / "canonical"
    canonical.mkdir()
    (canonical / "_manifest.json").write_text(json.dumps(
        {"samples": ["barcode01", "barcode02"],
         "failed_samples": ["barcode02"]}))
    backdate(results)
    config = {"results_output_directory": str(results)}
    infos = build_sample_views(str(results), config)
    by_name = {i.name: i for i in infos}
    assert by_name["barcode02"].has_output is False   # the manifest's word

    view = _view(results, "barcode02", has_output=False)
    assert view.state == "ok" and view.sequences_analysed > 0
    rows = dv.build_sample_table(config=config, main_dir=str(results),
                                 samples=infos)
    row = next(r for r in rows if r.sample == "barcode02")
    assert row.has_output is True and row.status == "complete"

    # A report on disk that the load left unread (the load is replaced so
    # the test does not depend on the clock).
    monkeypatch.setattr(dv, "load_kraken_data",
                        lambda main_dir, sample: pd.DataFrame())
    monkeypatch.setattr(dashboard_helpers, "load_kraken_data",
                        lambda main_dir, sample: pd.DataFrame())
    view = _view(results, "barcode02", has_output=False)
    assert view.state == "not_measured"
    rows = dv.build_sample_table(config=config, main_dir=str(results),
                                 samples=infos)
    row = next(r for r in rows if r.sample == "barcode02")
    assert (row.status, row.has_output, row.reads) == ("processing", True,
                                                       None)

    # A report on disk that cannot be read gives the Error row, and that
    # row has output too: the file is there.
    def unreadable(main_dir, sample):
        raise ValueError("malformed report")
    monkeypatch.setattr(dashboard_helpers, "load_kraken_data", unreadable)
    rows = dv.build_sample_table(config=config, main_dir=str(results),
                                 samples=infos)
    row = next(r for r in rows if r.sample == "barcode02")
    assert (row.status, row.has_output, row.reads) == ("error", True, None)
    # Without a report on disk, the Error row keeps the caller's word.
    (row,) = dv.build_sample_table(
        config=config, main_dir=str(results),
        samples=_infos(["barcode09"], no_output=("barcode09",)))
    assert (row.status, row.has_output) == ("error", False)


def test_a_negative_control_is_marked_and_shown_as_dash_shows_it(
        dash_app, tmp_path):
    samples = ["barcode01", "barcode02", "barcode03"]
    results = write_tree(tmp_path, samples, qc="seqkit")
    config = {"results_output_directory": str(results),
              "negative_control_samples": ["barcode03"]}
    infos = build_sample_views(str(results), config)
    assert [i.negative_control for i in infos] == [False, False, True]
    rows = dv.build_sample_table(config=config, main_dir=str(results),
                                 samples=infos)
    _assert_table_agrees(rows, *Dash(dash_app, results, samples).table())
    assert [r.negative_control for r in rows] == [False, False, True]


def test_sequences_analysed_is_root_plus_unclassified(tmp_path):
    """Every classified read parked at root: the per-rank column sums to the
    unclassified reads alone, the tile counts root plus unclassified."""
    kraken = tmp_path / "results" / "kraken2"
    kraken.mkdir(parents=True)
    (kraken / "barcode01.kraken2.report.txt").write_text(
        "40.00\t40\t40\tU\t0\tunclassified\n"
        "60.00\t60\t60\tR\t1\troot\n"
        "10.00\t10\t0\tD\t2\t  Bacteria\n"
        "10.00\t10\t10\tS\t101\t    Genus speciesA\n")
    backdate(tmp_path / "results")
    view = _view(tmp_path / "results", "barcode01")
    assert view.sequences_analysed == 100
    assert view.organisms_found == 1


def test_a_failed_load_is_the_error_state(tmp_path, monkeypatch, dash_app):
    results = write_tree(tmp_path, ["barcode01", "barcode02"])

    def boom(main_dir, sample):
        raise OSError("disk gone")
    monkeypatch.setattr(dv, "load_kraken_data", boom)
    view = _view(results, "All Samples")
    assert (view.state, view.message) == ("error", "disk gone")
    assert view.title == dv.ERROR_TITLE
    assert (view.sequences_analysed, view.organisms_found) == (None, None)

    # One sample of the table fails: Dash shows its Error row.
    real = dashboard_helpers.load_kraken_data

    def one_fails(main_dir, sample):
        if sample == "barcode02":
            raise OSError("bad report")
        return real(main_dir, sample)
    monkeypatch.setattr(dashboard_helpers, "load_kraken_data", one_fails)
    rows = dv.build_sample_table(config={}, main_dir=str(results),
                                 samples=_infos(["barcode01", "barcode02"]))
    _assert_table_agrees(rows, *Dash(dash_app, results,
                                     ["barcode01", "barcode02"]).table())
    assert (rows[1].status, rows[1].status_label, rows[1].grade_label) == (
        "error", "Error", "Error")


def test_no_results_folder(tmp_path):
    view = dv.gather_dashboard(config={}, sample="All Samples",
                               main_dir=str(tmp_path / "missing"),
                               running=False, run_started_at=None)
    assert (view.state, view.title, view.message) == (
        "no_results", dv.NO_DATA_TITLE, dv.NO_RESULTS_MESSAGE)
    assert view.quality.level == "pending"
    assert view.data_changed_at is None
    assert dv.build_sample_table(config={}, main_dir="",
                                 samples=_infos(["barcode01"])) == ()
    # A listed sample of a folder that does not exist: Dash's Processing row.
    (row,) = dv.build_sample_table(config={}, main_dir=str(tmp_path / "missing"),
                                   samples=_infos(["barcode01"]))
    assert (row.status_label, row.grade_label, row.reads) == (
        "Processing", "Pending", None)


def test_the_given_folder_is_read_and_none_is_resolved(tmp_path, monkeypatch):
    results = write_tree(tmp_path, ["barcode01"])
    other = {"results_output_directory": str(tmp_path / "elsewhere")}
    view = dv.gather_dashboard(config=other, sample="barcode01",
                               main_dir=str(results), running=False,
                               run_started_at=None)
    assert view.state == "ok"
    view = dv.gather_dashboard(
        config={"results_output_directory": str(results)}, sample="barcode01",
        main_dir=None, running=False, run_started_at=None)
    assert view.state == "ok"


# --------------------------------------------------------------------------- #
# The Sample Quality card
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("mean_q, level, label", [
    (25.0, "excellent", "Excellent"), (20.0, "excellent", "Excellent"),
    (19.99, "good", "Good"), (15.0, "good", "Good"), (14.99, "fair", "Fair"),
    (10.0, "fair", "Fair"), (9.99, "poor", "Poor"), (3.0, "poor", "Poor"),
])
def test_quality_card_levels_at_each_threshold(dash_app, tmp_path, mean_q,
                                               level, label):
    results = write_tree(tmp_path, ["barcode01"])
    (results / "nanoplot").mkdir()
    (results / "nanoplot" / "NanoStats.txt").write_text(
        _nanostats(mean_q, 100, 150_000, 2_000))
    backdate(results)
    card = _view(results, "All Samples").quality
    assert (card.level, card.label) == (level, label)
    assert card.mean_q == pytest.approx(mean_q)
    assert card.mean_q_text == f"Q{mean_q:.1f}"
    assert Dash(dash_app, results, ["barcode01"]).quality() == (
        label, f"Q{mean_q:.1f}")
    assert QualityScoreBadge(mean_q).children.endswith(f" - {label}")
    assert dv.mean_q_level(mean_q) == level


def test_quality_card_counts_a_qc_without_reads_as_no_reads(tmp_path, dash_app):
    results = write_tree(tmp_path, ["barcode01"])
    (results / "seqkit").mkdir()
    (results / "seqkit" / "barcode01.tsv").write_text(
        SEQKIT_HEADER + _seqkit_row("barcode01", 0, 0, 0, 0.0))
    backdate(results)
    card = _view(results, "All Samples").quality
    assert (card.level, card.label, card.mean_q, card.mean_q_text) == (
        "no_reads", "--", None, "")
    assert Dash(dash_app, results, ["barcode01"]).quality() == ("--", "")


def test_quality_card_error(tmp_path, monkeypatch):
    results = write_tree(tmp_path, ["barcode01"])

    def boom(main_dir, sample=None):
        raise OSError("unreadable")
    monkeypatch.setattr(dv, "load_nanoplot_stats", boom)
    card = _view(results, "All Samples").quality
    assert (card.level, card.label, card.mean_q) == ("error", "--", None)


def test_the_quality_thresholds_have_one_definition(monkeypatch, dash_app,
                                                    tmp_path):
    """Dash's card and ``QualityScoreBadge`` follow the view model's
    constants: changing them changes both."""
    monkeypatch.setattr(dv, "MEAN_Q_LEVELS",
                        ((30.0, "excellent"), (25.0, "good"), (12.0, "fair")))
    assert QualityScoreBadge(26.0).children == "Q26.0 - Good"
    assert QualityScoreBadge(20.0).children == "Q20.0 - Fair"
    results = write_tree(tmp_path, ["barcode01"])
    (results / "nanoplot").mkdir()
    (results / "nanoplot" / "NanoStats.txt").write_text(
        _nanostats(20.0, 100, 150_000, 2_000))
    backdate(results)
    assert Dash(dash_app, results, ["barcode01"]).quality() == ("Fair", "Q20.0")
    source = Path(dash_mod.__file__).read_text()
    assert "mean_quality >= 20" not in source


# --------------------------------------------------------------------------- #
# The waiting banner
# --------------------------------------------------------------------------- #

def _status(started_s_ago):
    if started_s_ago is None:
        return {"running": True}, None
    iso = (datetime.now() - timedelta(seconds=started_s_ago)).isoformat()
    return ({"running": True, "start_time": iso},
            datetime.fromisoformat(iso).timestamp())


def test_waiting_sentence_window(dash_app, tmp_path):
    empty = tmp_path / "empty" / "results"
    (empty / "kraken2").mkdir(parents=True)
    written = write_tree(tmp_path / "written", ["barcode01"])
    cases = [
        # (folder, seconds since start, running, shown)
        (empty, 30, True, True),          # before the first batch
        (empty, None, True, True),        # start time unknown: no cut-off
        (written, 30, True, False),       # after the first batch
        (empty, 610, True, False),        # after 10 minutes
        (empty, 30, False, False),        # not running
    ]
    for folder, ago, running, shown in cases:
        status, started_at = _status(ago)
        status["running"] = running
        view = _view(folder, "All Samples", running=running,
                     run_started_at=started_at)
        assert (view.waiting == dv.WAITING_SENTENCE) is shown, (folder, ago)
        assert view.waiting in (None, dv.WAITING_SENTENCE)
        assert _dash_waiting(dash_app, folder, status) is shown, (folder, ago)


def test_waiting_cut_off_is_ten_minutes():
    now = 1_000_000.0
    for elapsed, shown in ((0, True), (599.9, True), (600, False),
                           (-5, True), (3_600, False)):
        sentence = dv.waiting_sentence(running=True,
                                       run_started_at=now - elapsed,
                                       now=now, main_dir="")
        assert (sentence == dv.WAITING_SENTENCE) is shown, elapsed
    assert dv.WAITING_SENTENCE == "Pipeline running. Waiting for first batch."



def test_waiting_until_is_the_start_plus_the_cut_off(tmp_path):
    """The sentence carries the moment it stops applying, so a client can
    drop it at the cut-off without a new response."""
    empty = tmp_path / "empty" / "results"
    (empty / "kraken2").mkdir(parents=True)
    _status_, started_at = _status(30)
    view = _view(empty, "All Samples", running=True, run_started_at=started_at)
    assert view.waiting == dv.WAITING_SENTENCE
    assert view.waiting_until == started_at + dv.WAITING_MAX_S
    # No start known: no cut-off, so no time at which it stops.
    view = _view(empty, "All Samples", running=True, run_started_at=None)
    assert view.waiting == dv.WAITING_SENTENCE and view.waiting_until is None
    # No sentence: nothing to stop.
    view = _view(empty, "All Samples", running=False, run_started_at=started_at)
    assert view.waiting is None and view.waiting_until is None
    assert dv.error_dashboard_view(None, "x").waiting_until is None


def test_the_waiting_elapsed_text_is_dashs(dash_app, tmp_path):
    empty = tmp_path / "empty" / "results"
    (empty / "kraken2").mkdir(parents=True)
    fn = get_callback_fn(dash_app, "waiting-banner-container")
    status, _started = _status(65)
    _style, elapsed = fn({"first_batch_seen": False}, status, 0)
    assert elapsed == "elapsed: " + dv.waiting_elapsed_label(65) == "elapsed: 1m 05s"
    for seconds, text in ((0, "0m 00s"), (59.9, "0m 59s"), (600, "10m 00s"), (-3, "0m 00s")):
        assert dv.waiting_elapsed_label(seconds) == text, seconds

# --------------------------------------------------------------------------- #
# The data's age
# --------------------------------------------------------------------------- #

def test_data_changed_at_is_the_callers(tmp_path):
    """The caller dates the data (the hub's ``data_changed_at``, Dash's
    fingerprint Store); the view carries it and reads no file for it."""
    results = write_tree(tmp_path, ["barcode01"], qc="seqkit")
    assert _view(results, "All Samples").data_changed_at is None
    view = _view(results, "barcode01", data_changed_at=1_700_000_000.5)
    assert view.data_changed_at == 1_700_000_000.5
    # Without data there is nothing to date.
    view = dv.gather_dashboard(config={}, sample="All Samples",
                               main_dir=str(tmp_path / "missing"),
                               running=False, run_started_at=None,
                               data_changed_at=1_700_000_000.5)
    assert view.data_changed_at is None


def test_the_view_walks_no_watched_folder(tmp_path, monkeypatch):
    """A watched folder the view does not load from (``taxpasta/``) is
    never listed or stat'ed: dating the data used to walk every watched
    folder per request (61 ms on a 96 x 60 real-time tree)."""
    results = write_tree(tmp_path, ["barcode01"])
    extra = results / "taxpasta"
    extra.mkdir()
    for i in range(20):
        (extra / f"t{i}.tsv").write_text("x")
    backdate(results)
    touched = []
    real_stat, real_scandir, real_walk = os.stat, os.scandir, os.walk

    def stat(path, *a, **k):
        touched.append(str(path))
        return real_stat(path, *a, **k)

    def scandir(path=".", *a, **k):
        touched.append(str(path))
        return real_scandir(path, *a, **k)

    def walk(top, *a, **k):
        touched.append(str(top))
        return real_walk(top, *a, **k)
    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(os, "walk", walk)
    view = _view(results, "All Samples", data_changed_at=5.0)
    assert view.state == "ok"
    assert not [p for p in touched if "taxpasta" in p]


# --------------------------------------------------------------------------- #
# The table: numbers and texts
# --------------------------------------------------------------------------- #

def test_table_numbers_and_texts_agree(tmp_path):
    shares = {"barcode02": 0.4, "barcode03": 0.7}
    results = write_tree(tmp_path, SAMPLES, qc="seqkit", shares=shares,
                         placeholder=("barcode05",))
    rows = dv.build_sample_table(config={}, main_dir=str(results),
                                 samples=_infos(SAMPLES + ["barcode99"]))
    texts = {r.sample: r for r in rows}
    for row in rows:
        assert row.bases_text == dashboard_helpers.format_sample_bases(
            row.bases or 0)
        assert row.n50_text == dashboard_helpers.format_sample_n50(row.n50 or 0)
        assert row.match_rate_text == (
            f"{row.match_rate:.1f}%" if row.match_rate is not None else "--")
        assert (row.bases is None) == (row.bases_text == "--")
        assert (row.n50 is None) == (row.n50_text == "--")
        assert row.status_label == dashboard_helpers.SAMPLE_STATUS_LABELS[
            row.status]
        assert row.grade_label == dashboard_helpers.SAMPLE_GRADE_LABELS[
            row.grade]
        assert row.display_name == row.sample
    assert texts["barcode01"].bases == 1_517
    assert texts["barcode01"].bases_text == "1.5 kb"
    assert (texts["barcode02"].n50, texts["barcode02"].n50_text) == (640, "640")
    assert (texts["barcode04"].n50, texts["barcode04"].n50_text) == (
        12_345, "12.3k")
    assert texts["barcode03"].match_rate == pytest.approx(30.0, abs=0.1)
    # A report with no reads is measured: zero, not None.
    assert (texts["barcode05"].reads, texts["barcode05"].species,
            texts["barcode05"].match_rate) == (0, 0, None)
    assert texts["barcode99"].reads is None


def test_the_dash_rows_are_unchanged_by_the_split(tmp_path):
    """``_collect_samples_data`` is built from the same measures and
    formatting functions; its rows are those it produced before."""
    results = write_tree(tmp_path, ["barcode01", "barcode02"], qc="seqkit",
                         placeholder=("barcode02",))
    rows = dashboard_helpers._collect_samples_data(
        str(results), ["All Samples", "barcode01", "barcode02", "barcode99"])
    assert rows == [
        {"sample": "barcode01", "status": "Complete", "quality": "Good",
         "organisms": 40, "reads": "184", "bases": "1.5 kb", "mean_q": "17.3",
         "n50": "--", "class_rate": "90.8%", "pass_rate": "100.0%"},
        {"sample": "barcode02", "status": "No reads", "quality": "No reads",
         "organisms": 0, "reads": "0", "bases": "16.5 kb", "mean_q": "17.4",
         "n50": "640", "class_rate": "--", "pass_rate": "100.0%"},
        {"sample": "barcode99", "status": "Processing", "quality": "Pending",
         "organisms": 0, "reads": "0", "bases": "--", "mean_q": "--",
         "n50": "--", "class_rate": "--", "pass_rate": "100.0%"},
    ]


# --------------------------------------------------------------------------- #
# Shape
# --------------------------------------------------------------------------- #

def _plain(value):
    if isinstance(value, dict):
        return all(isinstance(k, str) and _plain(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return all(_plain(v) for v in value)
    return value is None or type(value) in (bool, int, float, str)


def test_the_view_and_rows_are_json_safe(tmp_path):
    results = write_tree(tmp_path, SAMPLES, qc="nanoplot")
    view = _view(results, "All Samples", running=True,
                 run_started_at=time.time())
    rows = dv.build_sample_table(config={}, main_dir=str(results),
                                 samples=_infos(SAMPLES))
    for obj in (view, *rows):
        data = dataclasses.asdict(obj)
        assert _plain(data), data
        json.dumps(data)
    with pytest.raises(dataclasses.FrozenInstanceError):
        view.state = "error"


def test_viewmodel_imports_no_pydantic_or_fastapi():
    source = Path(dv.__file__).read_text()
    assert "pydantic" not in source and "fastapi" not in source


# --------------------------------------------------------------------------- #
# The table's memo (one build per results folder, epoch and sample list)
# --------------------------------------------------------------------------- #

@pytest.fixture
def table_memo(monkeypatch):
    from nanometa_live.core.utils import loader_utils
    dv.clear_sample_table_memo()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 5)
    yield loader_utils
    dv.clear_sample_table_memo()


def _counted_table(results, infos):
    with patch.object(dv, "build_sample_table",
                      wraps=dv.build_sample_table) as build:
        rows = dv.gather_sample_table(config={}, main_dir=str(results),
                                      samples=infos)
    return rows, build.call_count


def test_the_table_is_built_once_per_epoch_and_sample_list(tmp_path,
                                                           table_memo,
                                                           monkeypatch):
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")
    infos = _infos(SAMPLES)
    first, built = _counted_table(results, infos)
    assert built == 1
    again, built = _counted_table(results, infos)
    assert (again is first, built) == (True, 0)
    # A declared negative control changes the list, not the epoch.
    marked = [dataclasses.replace(infos[0], negative_control=True)] + infos[1:]
    rows, built = _counted_table(results, marked)
    assert built == 1 and rows[0].negative_control
    monkeypatch.setattr(table_memo, "_freshness_epoch", 6)
    _rows, built = _counted_table(results, infos)
    assert built == 1


def test_epoch_zero_bypasses_the_table_memo(tmp_path, table_memo,
                                            monkeypatch):
    monkeypatch.setattr(table_memo, "_freshness_epoch", 0)
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")
    for _ in range(2):
        assert _counted_table(results, _infos(SAMPLES))[1] == 1
    assert not dv._sample_table_memo


def test_a_table_with_an_error_row_is_not_kept(tmp_path, table_memo,
                                               monkeypatch):
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")

    def fail(main_dir, sample):
        raise OSError("unreadable")

    monkeypatch.setattr(dv, "sample_measures", fail)
    rows, built = _counted_table(results, _infos(SAMPLES))
    assert built == 1 and {r.status for r in rows} == {"error"}
    assert _counted_table(results, _infos(SAMPLES))[1] == 1


def test_the_table_memo_holds_at_most_four_entries(tmp_path, table_memo,
                                                   monkeypatch):
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")
    for epoch in range(10, 16):
        monkeypatch.setattr(table_memo, "_freshness_epoch", epoch)
        _counted_table(results, _infos(SAMPLES))
    assert len(dv._sample_table_memo) == 4


def test_the_table_memo_is_reset_by_both_paths(tmp_path, table_memo):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf import instrument
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")
    for reset in (clear_all_loader_caches, instrument.reset_caches):
        _counted_table(results, _infos(SAMPLES))
        assert dv._sample_table_memo
        reset()
        assert not dv._sample_table_memo, reset


def _held_build(counter, gate):
    """``build_sample_table`` that calls ``gate`` inside the build, so a test
    holds a build on an Event or Barrier instead of on the clock."""
    real = dv.build_sample_table

    def build(**kwargs):
        counter.append(kwargs["main_dir"])
        gate()
        return real(**kwargs)
    return build


def test_concurrent_requests_in_one_epoch_build_once(tmp_path, table_memo,
                                                     monkeypatch):
    """Tabs learn of a change together and ask together: four concurrent
    readers of one key build the table once and receive the same rows."""
    import threading
    results = write_tree(tmp_path, SAMPLES, qc="seqkit")
    built = []
    locks = ArrivalLocks()
    monkeypatch.setattr(dv, "_table_computing", locks)
    # The build is held until all four readers have reached the key's lock;
    # without a per-key lock the others build as well.
    monkeypatch.setattr(dv, "build_sample_table",
                        _held_build(built, lambda: locks.wait_for(4)))
    barrier = threading.Barrier(4)
    out = []

    def read():
        barrier.wait()
        out.append(dv.gather_sample_table(config={}, main_dir=str(results),
                                          samples=_infos(SAMPLES)))

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(built) == 1
    assert len(out) == 4 and all(rows is out[0] for rows in out)


def test_two_keys_build_side_by_side_and_a_hit_never_waits(tmp_path,
                                                           table_memo,
                                                           monkeypatch):
    import threading
    a = write_tree(tmp_path / "a", SAMPLES, qc="seqkit")
    b = write_tree(tmp_path / "b", SAMPLES, qc="seqkit")
    c = write_tree(tmp_path / "c", SAMPLES, qc="seqkit")
    dv.gather_sample_table(config={}, main_dir=str(c),
                           samples=_infos(SAMPLES))  # c is held
    built = []
    # The two builds and this test meet inside the builds: that happens only
    # when both are building at once. Both then stay held while c is read.
    meeting = threading.Barrier(3)
    release = threading.Event()

    def gate():
        meeting.wait(10)
        release.wait(10)

    monkeypatch.setattr(dv, "build_sample_table", _held_build(built, gate))

    def read(folder):
        dv.gather_sample_table(config={}, main_dir=str(folder),
                               samples=_infos(SAMPLES))

    threads = [threading.Thread(target=read, args=(f,)) for f in (a, b)]
    for t in threads:
        t.start()
    hit = threading.Thread(target=read, args=(c,))
    try:
        meeting.wait(10)          # raises BrokenBarrierError if not together
        hit.start()
        hit.join(10)
        hit_waited = hit.is_alive()
    finally:
        release.set()
    for t in threads:
        t.join()
    hit.join()
    assert sorted(built) == sorted([str(a), str(b)])
    assert not hit_waited, "a hit waited behind another key's build"
