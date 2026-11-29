"""
Unit tests for app/tabs/qc_tab_helpers.py (extracted from qc_tab.py).

The measurement helpers, the amplicon-mode heuristic and the figure builder,
which draws the charts view (``viewmodels/qc_charts.py``). The stage strip
and the technical lines are rendered from the QC view since plan 3c Task 10;
their tests are in tests/test_qc_render.py and tests/test_viewmodels_qc.py.
"""

import plotly.graph_objects as go
import pytest

from nanometa_live.app.tabs.qc_tab_helpers import (
    _is_amplicon_mode,
    aggregate_fastp_read_stats,
    build_qc_figures,
)
from nanometa_live.viewmodels import qc_charts as qcc

pytestmark = pytest.mark.unit


class TestAggregateFastpReadStats:
    def _summary(self, reads_before, len_before, reads_after, len_after, gc):
        return {
            "before_filtering": {"total_reads": reads_before, "read1_mean_length": len_before},
            "after_filtering": {"total_reads": reads_after, "read1_mean_length": len_after,
                                 "gc_content": gc},
        }

    def test_empty(self):
        stats = aggregate_fastp_read_stats([])
        assert stats["mean_length"] == 0.0
        assert stats["mean_length_before"] is None
        assert stats["gc_content"] is None

    def test_single_summary(self):
        stats = aggregate_fastp_read_stats([self._summary(100, 1200, 90, 1000, 0.51)])
        assert stats["mean_length"] == pytest.approx(1000.0)
        assert stats["mean_length_before"] == pytest.approx(1200.0)
        assert stats["gc_content"] == pytest.approx(51.0)  # 0.51 -> 51%

    def test_read_count_weighted_mean(self):
        # Two files: 100 reads@1000bp and 300 reads@2000bp ->
        # weighted = (100*1000 + 300*2000) / 400 = 1750.
        summaries = [
            self._summary(100, 1000, 100, 1000, 0.4),
            self._summary(300, 2000, 300, 2000, 0.6),
        ]
        stats = aggregate_fastp_read_stats(summaries)
        assert stats["mean_length"] == pytest.approx(1750.0)
        # GC is a per-base figure, weighted by bases (here reads x mean
        # length): (100k*40 + 600k*60) / 700k. A simple mean of the
        # per-file values (50) let a small file count as much as a large one.
        assert stats["gc_content"] == pytest.approx(
            (100_000 * 40 + 600_000 * 60) / 700_000)

    def test_mean_length_from_total_bases_when_no_mean_length_key(self):
        """fastp summaries always carry total_bases and total_reads; the
        mean-length key varies (read1_mean_length in fastp, and the mock
        generator writes read_length_mean), and the card showed "No Read
        Statistics" beside populated QC cards when it was missing."""
        summaries = [
            {"before_filtering": {"total_reads": 10, "total_bases": 12_000},
             "after_filtering": {"total_reads": 8, "total_bases": 9_000,
                                 "gc_content": 0.5}},
            {"before_filtering": {"total_reads": 30, "total_bases": 60_000},
             "after_filtering": {"total_reads": 30, "total_bases": 60_000,
                                 "gc_content": 0.4}},
        ]
        stats = aggregate_fastp_read_stats(summaries)
        assert stats["mean_length"] == pytest.approx(69_000 / 38)
        assert stats["mean_length_before"] == pytest.approx(72_000 / 40)
        assert stats["gc_content"] == pytest.approx(
            (9_000 * 50 + 60_000 * 40) / 69_000)

    def test_zero_gc_excluded(self):
        stats = aggregate_fastp_read_stats([self._summary(10, 100, 10, 100, 0)])
        assert stats["gc_content"] is None


def _charts(points, bars, *, state="ok", message="", bases_note=None):
    return qcc.QcCharts(state=state, message=message, source="fastp",
                        caption="", bases_note=bases_note,
                        points=tuple(points), bars=tuple(bars))


class TestBuildQcFigures:
    def test_a_view_without_series_states_its_message(self):
        figs = build_qc_figures(_charts((), (), state="empty",
                                        message=qcc.EMPTY_MESSAGE))
        assert len(figs) == 4
        assert all(isinstance(f, go.Figure) for f in figs)
        assert [f.layout.title.text for f in figs] == list(qcc.CHART_TITLES)
        assert all(f.layout.annotations[0].text.replace("<br>", " ")
                   == qcc.EMPTY_MESSAGE for f in figs)

    def test_builds_four_figures_from_the_series(self):
        points = [qcc.QcPoint("bc01", 1.0, "2026-05-31 10:00:00", 1000, 1_500_000),
                  qcc.QcPoint("bc02", 2.0, "2026-05-31 10:05:00", 3000, 4_500_000)]
        bars = [qcc.QcBar("bc01", "bc01", 1000, 1_500_000),
                qcc.QcBar("bc02", "bc02", 2000, 3_000_000)]
        cumul_reads, cumul_bp, reads_bar, bp_bar = build_qc_figures(
            _charts(points, bars))
        # Cumulative reads line ends at the running total (1000 + 2000).
        assert list(cumul_reads.data[0].y) == [1000, 3000]
        assert list(cumul_bp.data[0].y) == [1_500_000, 4_500_000]
        # Per-sample bars carry both samples, in the view's order.
        assert list(reads_bar.data[0].x) == ["bc01", "bc02"]
        assert list(bp_bar.data[0].y) == [1_500_000, 3_000_000]

    def test_bases_not_measured_draw_no_bars(self):
        """C1: the base-pair charts state the view's note instead."""
        points = [qcc.QcPoint("bc01", 1.0, "2026-05-31 10:00:00", 100, None)]
        bars = [qcc.QcBar("bc01", "bc01", 100, None)]
        figs = build_qc_figures(_charts(points, bars,
                                        bases_note=qcc.BASES_NOTE_KRAKEN2))
        for fig in (figs[1], figs[3]):
            assert all(trace.x is None and trace.y is None for trace in fig.data)
            assert fig.layout.annotations[0].text.replace("<br>", " ") == (
                qcc.BASES_NOTE_KRAKEN2)


class TestIsAmpliconMode:
    def test_short_min_length_enables(self):
        assert _is_amplicon_mode({"chopper_minlength": 300}) is True
        assert _is_amplicon_mode({"filtlong_min_length": "200"}) is True

    def test_long_default_disables(self):
        assert _is_amplicon_mode({"chopper_minlength": 1000}) is False

    def test_missing_or_garbage_is_conservative(self):
        assert _is_amplicon_mode({}) is False
        assert _is_amplicon_mode(None) is False
        assert _is_amplicon_mode({"chopper_minlength": ""}) is False
        assert _is_amplicon_mode({"chopper_minlength": "abc"}) is False


# --------------------------------------------------------------------------- #
# Which reads the SeqKit cards describe (Barcelona exercise feedback,
# 2026-11-24: 63.9 Mb over 76,642 reads is 834 bp, beside a mean length of
# 1,282 bp, because SeqKit had measured about 49,900 of them)
# --------------------------------------------------------------------------- #

def test_read_set_note_flags_a_mismatch():
    from nanometa_live.app.tabs.qc_tab_helpers import read_set_note
    caption, mismatch = read_set_note(49860, 76642)
    assert caption == "Based on 49,860 reads measured by SeqKit"
    assert "Kraken2 processed 76,642 reads (classified and unclassified)" in mismatch
    assert "do not describe the same set of reads" in mismatch


def test_read_set_note_within_tolerance():
    from nanometa_live.app.tabs.qc_tab_helpers import read_set_note
    assert read_set_note(76642, 76600)[1] is None      # within 1%
    assert read_set_note(95, 100)[1] is None           # within 10 reads
    assert read_set_note(80, 100)[1] is not None


def test_read_set_note_without_a_count():
    from nanometa_live.app.tabs.qc_tab_helpers import read_set_note
    assert read_set_note(0, 5)[1] is None
    assert read_set_note(5, 0)[1] is None
