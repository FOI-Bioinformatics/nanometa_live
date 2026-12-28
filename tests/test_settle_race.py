"""A report that settles while a load is looking at it is not lost.

The parser skips a report that is still inside the stability window, and the
caller then decides whether that skip was transient (do not cache) or final.
Both used to read the clock for themselves. A report that crossed the
one-second mark between the two reads was skipped as mid-write by the first
and judged settled by the second, so the result was cached without it under
a key that nothing later changes: for the last batch of a run, for good
(review of 2026-11-27, probed: 1508 reads kept where 1885 were on disk).
"""
import os
import shutil
import time

import pytest

from nanometa_live.core.utils import classification_loaders as cl
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

pytestmark = pytest.mark.unit

GOOD = os.path.join(os.path.dirname(__file__), "fixtures",
                    "realtime_attribution", "kraken2",
                    "barcode06.cumulative.kraken2.report.txt")   # root 377


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    clear_all_loader_caches()
    invalidate_sample_cache()
    yield
    clear_all_loader_caches()
    invalidate_sample_cache()


def _put(path, mtime):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(GOOD, path)
    os.utime(path, (mtime, mtime))
    return path


def _root(df):
    return int(df.loc[df["taxid"] == 1, "cumul_reads"].iloc[0])


LAYOUTS = {
    "standard reports": lambda k, s: os.path.join(k, f"{s}.kraken2.report.txt"),
    "batch reports": lambda k, s: os.path.join(
        k, s, "batch_reports", "batch_1.kraken2.report.txt"),
}


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("sample", [None, "barcode02"],
                         ids=["aggregate", "one sample"])
def test_a_report_that_settles_during_the_load_is_read_by_the_next(
        tmp_path, monkeypatch, layout, sample):
    results = str(tmp_path / "results")
    kraken = os.path.join(results, "kraken2")
    written = time.time()
    _put(LAYOUTS[layout](kraken, "barcode01"), written - 60)
    fresh = _put(LAYOUTS[layout](kraken, "barcode02"), written)

    # The loaders' clock: 0.9 s after the report was written when the load
    # starts, and past the one-second mark once the parser has looked at it.
    clock = {"now": written + 0.9}
    monkeypatch.setattr(loader_utils.time, "time", lambda: clock["now"])
    real_parse = cl._parse_kraken2_report

    def parse_then_time_passes(path, *args, **kwargs):
        frame = real_parse(path, *args, **kwargs)
        if os.path.samefile(path, fresh):
            clock["now"] = written + 1.2
        return frame

    monkeypatch.setattr(cl, "_parse_kraken2_report", parse_then_time_passes)
    # Whether this load already counts the report is not the point (a
    # retry inside the same load may read it once it has settled); what it
    # must not do is cache an answer without it.
    load_kraken_data(results, sample)

    monkeypatch.setattr(cl, "_parse_kraken2_report", real_parse)
    clock["now"] = written + 5
    second = load_kraken_data(results, sample)
    expected = 377 if sample else 2 * 377
    assert not second.empty and _root(second) == expected
