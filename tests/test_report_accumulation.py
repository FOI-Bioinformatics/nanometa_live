"""The "All Samples" aggregate must not re-accumulate every batch file.

Round-3 audit: in the incremental layout the aggregate rebuild parsed and
accumulated ALL batch files of ALL samples on every rebuild -- ~14 min at
96x300 -- and any one sample's new batch triggered it. The per-sample
accumulation cache keeps each sample's summed (agg, order) keyed on that
sample's exact file set, so a rebuild recomputes only the changed sample
and merges per-sample sums.

Byte-identical is the bar: the merge preserves first-occurrence order by
processing samples as contiguous segments of the globally sorted file
list, and falls back to the plain loop when a sample's files interleave
with another's in sort order (possible with prefix names like barcode01 /
barcode010).
"""

import os
import time
from unittest.mock import patch

import pandas as pd
import pytest

pytestmark = pytest.mark.unit

from nanometa_live.core.utils import classification_loaders as cl
from nanometa_live.core.utils import report_accumulation as ra


REPORT = ("100.00\t1000\t10\tR\t1\troot\n"
          " 40.00\t400\t400\tS\t101\tSpecies alpha\n"
          " 30.00\t300\t300\tS\t102\tSpecies beta\n")


def _write(path, text=REPORT, age=120):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    t = time.time() - age
    os.utime(path, (t, t))


def _incremental_tree(tmp_path, samples=3, batches=3):
    for i in range(1, samples + 1):
        sdir = tmp_path / "kraken2" / f"barcode{i:02d}"
        (sdir / "stats").mkdir(parents=True, exist_ok=True)
        for b in range(batches):
            _write(sdir / "batch_reports" / f"batch_{b}.kraken2.report.txt")
            _write(sdir / "stats" / f"batch_{b}_report_stats.json", "{}")
    return tmp_path


@pytest.fixture(autouse=True)
def _fresh():
    from nanometa_live.core.utils import loader_utils
    loader_utils.clear_all_loader_caches()
    loader_utils._freshness_epoch = 0
    yield
    loader_utils.clear_all_loader_caches()


def _aggregate(tmp_path):
    return cl.load_kraken_data(str(tmp_path), "All Samples")


class TestEquivalence:
    def test_cached_aggregate_equals_fresh(self, tmp_path):
        _incremental_tree(tmp_path)
        warm = _aggregate(tmp_path)
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        fresh = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(warm, fresh)

    def test_new_batch_equals_full_recompute(self, tmp_path):
        _incremental_tree(tmp_path)
        _aggregate(tmp_path)  # warm the per-sample cache
        _write(tmp_path / "kraken2" / "barcode02" / "batch_reports"
               / "batch_9.kraken2.report.txt",
               REPORT.replace("400", "888"), age=60)
        incremental = _aggregate(tmp_path)
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        full = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(incremental, full)

    def test_deleted_sample_equals_full_recompute(self, tmp_path):
        import shutil
        _incremental_tree(tmp_path)
        _aggregate(tmp_path)
        shutil.rmtree(tmp_path / "kraken2" / "barcode03")
        after = _aggregate(tmp_path)
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        full = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(after, full)

    def test_mixed_tiers_equal_fresh(self, tmp_path):
        # One cumulative-tier sample, one standard-tier, one incremental.
        _incremental_tree(tmp_path, samples=1)
        _write(tmp_path / "kraken2"
               / "barcode08.cumulative.kraken2.report.txt")
        _write(tmp_path / "kraken2" / "barcode09.kraken2.report.txt")
        warm1 = _aggregate(tmp_path)
        warm2 = _aggregate(tmp_path)
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        fresh = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(warm1, fresh)
        pd.testing.assert_frame_equal(warm2, fresh)

    def test_interleaved_prefix_names_stay_correct(self, tmp_path):
        # barcode01 (nested) and barcode010 (flat legacy) interleave in
        # global sort order; the segment merge must fall back and still
        # produce exactly the plain-loop result.
        _incremental_tree(tmp_path, samples=1)
        _write(tmp_path / "kraken2"
               / "barcode010_batch1.kraken2.report.txt")
        got = _aggregate(tmp_path)
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        fresh = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(got, fresh)


class TestCost:
    """Counted where the loader looks the function up. (These two tests
    used to patch ``ra._accumulate``, which every call overwrites, so they
    counted nothing and could not fail.)"""

    def test_one_new_batch_reaccumulates_one_sample(self, tmp_path):
        _incremental_tree(tmp_path, samples=4, batches=5)
        _aggregate(tmp_path)
        _write(tmp_path / "kraken2" / "barcode02" / "batch_reports"
               / "batch_9.kraken2.report.txt", age=60)

        _df, accumulated = _count_accumulations(lambda: _aggregate(tmp_path))
        assert 1 <= accumulated <= 6, (
            "only the changed sample's files may be re-accumulated "
            f"(got {accumulated} accumulations for a 1-sample change)"
        )

    def test_quiet_rebuild_accumulates_nothing(self, tmp_path):
        _incremental_tree(tmp_path, samples=4, batches=5)
        _aggregate(tmp_path)

        # Force the outer caches to miss so the rebuild path itself runs.
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_data_cache()
        _df, accumulated = _count_accumulations(lambda: _aggregate(tmp_path))
        assert accumulated == 0, (
            f"an unchanged tree re-accumulated {accumulated} reports")


def _count_accumulations(fn):
    """Run ``fn`` and count how many report frames were accumulated."""
    calls = {"n": 0}
    orig = cl._accumulate_kraken_df

    def counting(*a, **kw):
        calls["n"] += 1
        return orig(*a, **kw)

    # Patched where the loader looks it up: both the segment cache and the
    # plain loop receive this function.
    with patch.object(cl, "_accumulate_kraken_df", counting):
        out = fn()
    return out, calls["n"]


def _root(df):
    return int(df.loc[df["taxid"] == 1, "cumul_reads"].iloc[0])


class TestOneUnsettledReportDoesNotCostTheWholeTree:
    """A report inside its stability window made its segment "transient",
    and a transient segment sent the WHOLE aggregate to the uncached loop
    over every file of every sample. In real time that is the first tick
    after most changes. Measured 2026-11-27 on generated trees: 1.4 s per
    load at 24 samples x 30 batches and 4.5 s at 24 x 100, where the same
    load took 92 ms and 293 ms once the report had settled."""

    def _tree(self, tmp_path):
        _incremental_tree(tmp_path, samples=4, batches=5)
        _aggregate(tmp_path)
        return (tmp_path / "kraken2" / "barcode02" / "batch_reports"
                / "batch_9.kraken2.report.txt")

    def test_only_the_changed_sample_is_accumulated(self, tmp_path):
        new = self._tree(tmp_path)
        _write(new, age=0)                       # inside the window
        df, accumulated = _count_accumulations(lambda: _aggregate(tmp_path))
        assert accumulated <= 5, accumulated     # barcode02's settled batches
        assert _root(df) == 20 * 1000            # the new batch is not counted yet

    @staticmethod
    def _time_passes(monkeypatch, seconds=5.0):
        """Settle a report the way it settles in a run: by the clock alone.
        No mtime moves, so nothing keyed on the files changes."""
        from nanometa_live.core.utils import loader_utils
        real = time.time
        monkeypatch.setattr(loader_utils.time, "time", lambda: real() + seconds)

    def test_the_answer_is_not_cached(self, tmp_path, monkeypatch):
        new = self._tree(tmp_path)
        _write(new, age=0)
        assert _root(_aggregate(tmp_path)) == 20 * 1000
        self._time_passes(monkeypatch)
        assert _root(_aggregate(tmp_path)) == 21 * 1000

    def test_the_answer_equals_the_uncached_loop(self, tmp_path):
        from nanometa_live.core.utils import loader_utils
        new = self._tree(tmp_path)
        _write(new, age=0)
        through_the_cache = _aggregate(tmp_path)
        loader_utils.clear_data_cache()
        with patch.object(ra, "aggregate_with_sample_cache", return_value=None):
            plain = _aggregate(tmp_path)
        pd.testing.assert_frame_equal(through_the_cache, plain)

    def test_a_stand_in_is_used_for_the_tick_and_not_cached(self, tmp_path,
                                                            monkeypatch):
        self._tree(tmp_path)
        rewritten = (tmp_path / "kraken2" / "barcode02" / "batch_reports"
                     / "batch_1.kraken2.report.txt")
        _write(rewritten, text=REPORT.replace("1000", "5000"), age=0)
        df, accumulated = _count_accumulations(lambda: _aggregate(tmp_path))
        assert accumulated <= 5, accumulated
        assert _root(df) == 20 * 1000            # the last good parse stands in
        self._time_passes(monkeypatch)
        assert _root(_aggregate(tmp_path)) == 19 * 1000 + 5000

    def test_the_segments_of_the_other_samples_stay_cached(self, tmp_path,
                                                           monkeypatch):
        new = self._tree(tmp_path)
        _write(new, age=0)
        _aggregate(tmp_path)
        self._time_passes(monkeypatch)
        _df, accumulated = _count_accumulations(lambda: _aggregate(tmp_path))
        assert accumulated <= 6, accumulated     # barcode02 alone, 6 batches


class TestTheFrameCacheHoldsTheTree:
    """The cap on parsed reports was max(512, 24 x samples). A barcode with
    more than about 24 batches no longer fitted, and every rebuild of a
    changed barcode parsed its whole history again (100 parses and 293 ms
    for one new batch at 24 x 100, 2026-11-27)."""

    def test_every_report_of_the_aggregate_fits(self, tmp_path, monkeypatch):
        from nanometa_live.core.utils import loader_utils
        monkeypatch.setattr(cl, "_REPORT_FRAME_CACHE_MAX", 4)
        _incremental_tree(tmp_path, samples=3, batches=4)      # 12 reports
        _aggregate(tmp_path)
        assert len(cl._report_frame_cache) == 12
        # Rebuild everything: no report may need to be parsed again.
        loader_utils.clear_data_cache()
        ra.clear_sample_accum_cache()
        with patch.object(cl, "_parse_kraken2_report_uncached",
                          side_effect=AssertionError("parsed again")):
            assert _root(_aggregate(tmp_path)) == 12 * 1000

    def test_a_rewritten_report_replaces_its_older_parse(self, tmp_path):
        _incremental_tree(tmp_path, samples=2, batches=3)
        _aggregate(tmp_path)
        path = (tmp_path / "kraken2" / "barcode01" / "batch_reports"
                / "batch_1.kraken2.report.txt")
        _write(path, text=REPORT.replace("1000", "5000"), age=60)
        _aggregate(tmp_path)
        real = os.path.realpath(path)
        assert len([k for k in cl._report_frame_cache if k[0] == real]) == 1
        assert len(cl._report_frame_cache) == 6
