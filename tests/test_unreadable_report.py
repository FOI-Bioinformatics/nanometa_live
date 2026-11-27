"""A report that cannot be opened or parsed is not "nothing classified yet".

Review of 2026-11-27, probed with a permission-denied report and with a
malformed one during a run: the parser catches the error and returns None,
the aggregate load comes back empty, and the banner and the API read
SCREENING IN PROGRESS for as long as the file stays that way. With other
barcodes readable the verdict was built from them alone, and an ALL CLEAR
said nothing about the barcode that could not be read.

The parser now says why a stable, existing, non-empty file failed; the
staleness registry records it per sample; the verdict reads RESULTS
UNREADABLE when nothing else is readable and carries a clause when
something is.
"""
import os
import shutil
import sys
import time
from unittest.mock import patch

import pytest

from nanometa_live.core.utils import staleness
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

pytestmark = pytest.mark.unit

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures",
                        "realtime_attribution", "kraken2")
GOOD = os.path.join(FIXTURES, "barcode06.cumulative.kraken2.report.txt")
MALFORMED = "this\tis\tnot\na kraken2 report\n" * 5


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    clear_all_loader_caches()
    invalidate_sample_cache()
    staleness.clear()
    yield
    clear_all_loader_caches()
    invalidate_sample_cache()
    staleness.clear()


def _age(path, seconds=30):
    t = time.time() - seconds
    os.utime(path, (t, t))


def _report(results, sample, *, text=None, src=None, age=30):
    path = os.path.join(results, "kraken2", f"{sample}.kraken2.report.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if src is not None:
        shutil.copyfile(src, path)
    else:
        with open(path, "w") as fh:
            fh.write(text)
    _age(path, age)
    return path


@pytest.fixture
def results(tmp_path):
    return str(tmp_path / "results")


# --------------------------------------------------------------------------- #
# The registry
# --------------------------------------------------------------------------- #

class TestRegistry:
    def test_an_unreadable_report_is_listed_with_its_reason(self):
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        (entry,) = staleness.unreadable_entries("/r/run")
        assert (entry.sample, entry.reason) == ("barcode01", "malformed")
        assert staleness.unreadable_sample_count("/r/run") == 1

    def test_it_is_listed_at_once(self):
        # No grace period: the file had already passed the loaders' stability
        # window when its parse failed, and a state that changes with time
        # alone would never reach consumers that recompute on a change of
        # the results tree.
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        assert staleness.unreadable_sample_count("/r/run") == 1

    def test_a_successful_parse_clears_it(self):
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        staleness.record_parse_ok("/r/run", "barcode01")
        assert staleness.unreadable_entries("/r/run") == []

    def test_serving_a_last_good_copy_is_stale_not_unreadable(self):
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        staleness.record_last_good_served("/r/run", "barcode01")
        assert staleness.unreadable_entries("/r/run") == []

    def test_scopes_are_separate_and_clear_forgets(self):
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        assert staleness.unreadable_entries("/r/other") == []
        staleness.clear("/r/run")
        assert staleness.unreadable_entries("/r/run") == []

    def test_the_reset_of_the_loader_caches_forgets(self):
        staleness.record_unreadable("/r/run", "barcode01", "malformed")
        clear_all_loader_caches()
        assert staleness.unreadable_entries("/r/run") == []


# --------------------------------------------------------------------------- #
# The loader
# --------------------------------------------------------------------------- #

class TestLoaderRecordsWhatItCouldNotRead:
    def test_a_malformed_report(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert load_kraken_data(results, "All Samples").empty
        (entry,) = staleness.unreadable_entries(results)
        assert entry.sample == "barcode01"
        assert entry.reason

    @pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                        reason="needs a file the process may not open")
    def test_a_report_the_process_may_not_open(self, results):
        path = _report(results, "barcode01", src=GOOD)
        os.chmod(path, 0)
        try:
            assert load_kraken_data(results, "All Samples").empty
            (entry,) = staleness.unreadable_entries(results)
        finally:
            os.chmod(path, 0o644)
        assert entry.sample == "barcode01"

    def test_the_per_sample_load_records_it_too(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert load_kraken_data(results, "barcode01").empty
        assert staleness.unreadable_sample_count(results) == 1

    def test_a_file_still_being_written_is_not_called_unreadable(self, results):
        _report(results, "barcode01", text=MALFORMED, age=0)
        load_kraken_data(results, "All Samples")
        assert staleness.unreadable_entries(results) == []

    def test_an_empty_file_is_not_called_unreadable(self, results):
        _report(results, "barcode01", text="")
        load_kraken_data(results, "All Samples")
        assert staleness.unreadable_entries(results) == []

    def test_a_readable_report_is_not_listed(self, results):
        _report(results, "barcode01", src=GOOD)
        assert not load_kraken_data(results, "All Samples").empty
        assert staleness.unreadable_entries(results) == []

    def test_it_clears_when_the_report_is_rewritten_readable(self, results):
        _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, "All Samples")
        assert staleness.unreadable_sample_count(results) == 1
        _report(results, "barcode01", src=GOOD, age=20)
        assert not load_kraken_data(results, "All Samples").empty
        assert staleness.unreadable_entries(results) == []

    def test_one_bad_report_beside_a_good_one(self, results):
        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        assert not load_kraken_data(results, "All Samples").empty
        assert [e.sample for e in staleness.unreadable_entries(results)] == ["barcode02"]


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #

KW = dict(dir_seen=True, validation_has_results=False, available_samples=None)


def _gather(results, status, starting=False):
    from nanometa_live.viewmodels.verdict import gather_verdict
    return gather_verdict(config={"main_dir": results}, status=status,
                          overall_status_starting=starting, **KW).descriptor


class TestVerdict:
    def test_during_a_run_it_is_not_screening(self, results):
        _report(results, "barcode01", text=MALFORMED)
        for starting in (False, True):
            d = _gather(results, {"running": True}, starting=starting)
            assert d.state == "RESULTS_UNREADABLE", f"starting={starting}"
            assert "barcode01" in d.subtitle

    def test_when_idle_it_is_not_standby(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert _gather(results, {"running": False}).state == "RESULTS_UNREADABLE"

    def test_the_api_path_agrees(self, results):
        from nanometa_live.viewmodels.verdict import server_verdict

        _report(results, "barcode01", text=MALFORMED)
        result = server_verdict({"main_dir": results}, {"running": True},
                                dir_seen=True)
        assert result.descriptor.state == "RESULTS_UNREADABLE"

    def test_a_readable_empty_start_is_still_screening(self, results):
        os.makedirs(os.path.join(results, "kraken2"))
        assert _gather(results, {"running": True}, starting=True).state == "SCREENING"

    def test_a_lost_directory_and_a_pipeline_error_still_outrank_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        d = _gather(results, {"running": False, "pipeline_status": "error",
                              "errors": ["exit 1"]})
        assert d.state == "PIPELINE_ERROR"

    def test_readable_barcodes_keep_their_verdict_and_name_the_gap(self, results):
        from nanometa_live.viewmodels import verdict

        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        with patch.object(verdict, "_get_active_watchlist_entries",
                          return_value=[{"taxid": 1392, "name": "B. anthracis"}]), \
                patch.object(verdict, "_check_pathogens_both",
                             return_value=([], [])):
            d = _gather(results, {"running": False, "completed": True})
        assert d.state in ("ALL_CLEAR", "INSUFFICIENT_READS")
        assert "1 sample could not be read" in d.subtitle

    def test_no_clause_when_everything_was_read(self, results):
        from nanometa_live.viewmodels import verdict

        _report(results, "barcode01", src=GOOD)
        with patch.object(verdict, "_get_active_watchlist_entries",
                          return_value=[{"taxid": 1392, "name": "B. anthracis"}]), \
                patch.object(verdict, "_check_pathogens_both",
                             return_value=([], [])):
            d = _gather(results, {"running": False, "completed": True})
        assert "could not be read" not in d.subtitle


class TestSelectorClause:
    def _verdict(self, **over):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        base = dict(has_config=True, pipeline_running=False,
                    overall_status_starting=False, main_dir_available=True,
                    kraken_has_data=True, dangerous=[], n_watched=5,
                    validation_has_results=True)
        return select_verdict(**{**base, **over})

    def test_an_all_clear_names_the_unread_samples(self):
        d = self._verdict(unreadable_samples=2)
        assert d.state == "ALL_CLEAR"
        assert "2 samples could not be read" in d.subtitle

    def test_a_detection_keeps_its_state_and_names_them(self):
        d = self._verdict(dangerous=[{"threat_level": "critical"}],
                          unreadable_samples=1)
        assert d.state == "ACTION_REQUIRED"
        assert "1 sample could not be read" in d.subtitle

    def test_zero_adds_nothing(self):
        assert "could not be read" not in self._verdict().subtitle
