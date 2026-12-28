"""A sample's NanoStats file is read once.

``load_nanoplot_stats(main_dir, sample)`` listed ``nanoplot/<sample>/
NanoStats.txt`` twice (as ``<dir>/<sample>/NanoStats.txt`` and as
``<dir>/<sample>/NanoStats.txt`` spelled with a slash), so the one file was
summed twice and counted as a pool of two: the reads and bases were doubled
and the N50 was dropped as "not derivable from per-sample N50s". The
Dashboard's sample table showed Data Size doubled and Read Length "--" under
NanoPlot QC; the QC tab's per-sample table and the exported report's
per-sample QC read the same loader.
"""

import os
import time
import uuid
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.qc_loaders import (
    get_qc_stats, get_sample_statistics_summary, load_nanoplot_stats,
)
from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit

REPORT = (
    "10.00\t100\t100\tU\t0\tunclassified\n"
    "90.00\t900\t0\tR\t1\troot\n"
    "90.00\t900\t0\tD\t2\t  Bacteria\n"
    "90.00\t900\t0\tG\t100\t    GenusA\n"
    "90.00\t900\t900\tS\t101\t      GenusA speciesA\n"
)
NANOSTATS = ("Mean read length: 1,000.0\nMean read quality: 12.0\n"
             "Number of reads: 1,000\nTotal bases: 1,000,000\n"
             "Read length N50: 1,200\n")


@pytest.fixture
def results(tmp_path, monkeypatch):
    loader_utils.clear_all_loader_caches()
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    for sample in ("barcode01", "barcode02"):
        (tmp_path / "kraken2").mkdir(exist_ok=True)
        (tmp_path / "kraken2" / f"{sample}.kraken2.report.txt").write_text(
            REPORT)
        d = tmp_path / "nanoplot" / sample
        d.mkdir(parents=True)
        (d / "NanoStats.txt").write_text(NANOSTATS)
    old = time.time() - 60
    for dirpath, _dirs, files in os.walk(tmp_path):
        for name in files:
            os.utime(os.path.join(dirpath, name), (old, old))
    yield tmp_path
    loader_utils.clear_all_loader_caches()


def test_one_sample_is_one_file(results):
    stats = load_nanoplot_stats(str(results), "barcode01")
    assert stats["number_of_reads"] == 1_000
    assert stats["total_bases"] == 1_000_000
    assert stats["read_length_n50"] == 1_200
    assert stats["mean_read_quality"] == pytest.approx(12.0)


def test_the_other_per_sample_readers(results):
    qc = get_qc_stats(str(results), "barcode01")
    assert (qc["source"], qc["total_reads"], qc["total_bases"],
            qc["read_length_n50"]) == ("nanoplot", 1_000, 1_000_000, 1_200)
    summary = get_sample_statistics_summary(str(results))
    row = summary[summary["sample"] == "barcode01"].iloc[0]
    assert (row["base_pairs"], row["n50"]) == (1_000_000, 1_200)


def test_the_aggregate_still_pools_the_samples(results):
    stats = load_nanoplot_stats(str(results), None)
    assert (stats["number_of_reads"], stats["total_bases"]) == (
        2_000, 2_000_000)
    assert stats["read_length_n50"] is None


def test_the_dashboard_table_shows_the_file_once(results):
    app = make_callback_app(register_dashboard_callbacks)
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    cache_fn = get_callback_fn(app, "dashboard-overall-status-cache")
    with patch.object(dash_mod, "ctx", fake):
        cache = cache_fn(f"fp-{uuid.uuid4()}", 0, None,
                         {"results_output_directory": str(results)},
                         {"running": False},
                         ["All Samples", "barcode01", "barcode02"], None)[0]
    rows, _count = get_callback_fn(app, "dashboard-sample-count")(cache)
    assert [(r["bases"], r["n50"]) for r in rows] == [
        ("1.0 Mb", "1.2k"), ("1.0 Mb", "1.2k")]
