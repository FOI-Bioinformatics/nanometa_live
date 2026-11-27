"""A report that cannot be opened or parsed is not "nothing classified yet".

Review of 2026-11-27, probed with a permission-denied report and with a
malformed one during a run: the parser catches the error and returns None,
the aggregate load comes back empty, and the banner and the API read
SCREENING IN PROGRESS for as long as the file stays that way. With other
barcodes readable the verdict was built from them alone, and an ALL CLEAR
said nothing about the report that could not be read.

The parser now says why a stable, existing, non-empty file failed. The fact
is kept per FILE, and each load lists the reports it wanted to use and could
not (``kraken_load_issues``). The verdict reads RESULTS UNREADABLE when its
load has nothing else, and carries a clause when it has.

A first version kept the fact per sample in a shared registry. A review
showed three ways that was wrong, each pinned below: a per-batch report the
verdict does not count could flag its sample, a sibling report could clear
the flag of a sample whose counted report was broken, and the flag outlived
the file.
"""
import os
import shutil
import sys
import time
from unittest.mock import patch

import pytest

from nanometa_live.core.utils import classification_loaders as cl
from nanometa_live.core.utils.classification_loaders import (
    kraken_load_issues, load_kraken_data, load_kraken_latest_batch,
)
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

pytestmark = pytest.mark.unit

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures",
                        "realtime_attribution", "kraken2")
GOOD = os.path.join(FIXTURES, "barcode06.cumulative.kraken2.report.txt")  # root 377
MALFORMED = "this\tis\tnot\na kraken2 report\n" * 5
ALL = "All Samples"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    clear_all_loader_caches()
    invalidate_sample_cache()
    yield
    clear_all_loader_caches()
    invalidate_sample_cache()


def _age(path, seconds=30):
    t = time.time() - seconds
    os.utime(path, (t, t))


def _write(path, *, text=None, src=None, age=30):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if src is not None:
        shutil.copyfile(src, path)
    else:
        with open(path, "w") as fh:
            fh.write(text)
    _age(path, age)
    return path


def _report(results, sample, **kw):
    return _write(os.path.join(results, "kraken2",
                               f"{sample}.kraken2.report.txt"), **kw)


def _cumulative(results, sample, **kw):
    return _write(os.path.join(results, "kraken2",
                               f"{sample}.cumulative.kraken2.report.txt"), **kw)


def _batch(results, sample, n, **kw):
    return _write(os.path.join(results, "kraken2", sample, "batch_reports",
                               f"batch_{n}.kraken2.report.txt"), **kw)


def _root(df):
    return int(df.loc[df["taxid"] == 1, "cumul_reads"].iloc[0])


def _samples(results, sample=ALL):
    return [i.sample for i in kraken_load_issues(results, sample)]


@pytest.fixture
def results(tmp_path):
    return str(tmp_path / "results")


# --------------------------------------------------------------------------- #
# What a load reports
# --------------------------------------------------------------------------- #

class TestALoadListsWhatItCouldNotRead:
    def test_a_malformed_report(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert load_kraken_data(results, ALL).empty
        (issue,) = kraken_load_issues(results, ALL)
        assert issue.sample == "barcode01"
        assert "columns" in issue.reason

    @pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                        reason="needs a file the process may not open")
    def test_a_report_the_process_may_not_open(self, results):
        path = _report(results, "barcode01", src=GOOD)
        os.chmod(path, 0)
        try:
            assert load_kraken_data(results, ALL).empty
            (issue,) = kraken_load_issues(results, ALL)
        finally:
            os.chmod(path, 0o644)
        assert issue.sample == "barcode01"
        assert "opened" in issue.reason

    def test_the_per_sample_load_has_its_own_list(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert load_kraken_data(results, "barcode01").empty
        assert _samples(results, "barcode01") == ["barcode01"]
        assert _samples(results, ALL) == [], "the aggregate has not loaded yet"

    def test_nothing_is_listed_before_a_load(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert kraken_load_issues(results, ALL) == []

    def test_a_file_still_being_written_is_not_listed(self, results, monkeypatch):
        # Stability is decided by the loaders' clock, so the test fixes it
        # instead of racing a real one-second window.
        _report(results, "barcode01", text=MALFORMED)
        monkeypatch.setattr(cl, "_is_file_stable", lambda *_a, **_k: False)
        load_kraken_data(results, ALL)
        assert kraken_load_issues(results, ALL) == []

    def test_an_empty_file_is_not_listed(self, results):
        _report(results, "barcode01", text="")
        load_kraken_data(results, ALL)
        assert kraken_load_issues(results, ALL) == []

    def test_a_readable_report_is_not_listed(self, results):
        _report(results, "barcode01", src=GOOD)
        assert not load_kraken_data(results, ALL).empty
        assert kraken_load_issues(results, ALL) == []

    def test_one_bad_report_beside_a_good_one(self, results):
        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        assert _root(load_kraken_data(results, ALL)) == 377
        assert _samples(results) == ["barcode02"]

    def test_a_cached_answer_keeps_its_list(self, results):
        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        load_kraken_data(results, ALL)
        with patch.object(cl, "_parse_kraken_data_uncached",
                          side_effect=AssertionError("must come from cache")):
            assert _root(load_kraken_data(results, ALL)) == 377
        assert _samples(results) == ["barcode02"]

    def test_a_file_replaced_during_the_read_is_not_recorded(self, results):
        # A writer that replaces a report in place can be caught between the
        # stability check and the read. The file the parse started on is
        # gone; what failed was a half-written one. Tested on the parser
        # itself: a full load re-checks stability afterwards and would hide
        # a wrong record.
        path = _report(results, "barcode01", text=MALFORMED)
        real = cl.pd.read_csv

        def read_then_touch(*a, **k):
            out = real(*a, **k)
            with open(path, "a") as fh:
                fh.write("more\n")
            return out

        with patch.object(cl.pd, "read_csv", read_then_touch):
            assert cl._parse_kraken2_report(path) is None
        assert cl._unreadable_reason(path) is None

    def test_a_stable_failure_is_recorded_by_the_parser(self, results):
        path = _report(results, "barcode01", text=MALFORMED)
        assert cl._parse_kraken2_report(path) is None
        assert "columns" in cl._unreadable_reason(path)


# --------------------------------------------------------------------------- #
# The list follows the file
# --------------------------------------------------------------------------- #

class TestTheListFollowsTheFile:
    def test_it_clears_when_the_report_is_rewritten_readable(self, results):
        _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, ALL)
        assert _samples(results) == ["barcode01"]
        _report(results, "barcode01", src=GOOD, age=20)
        assert _root(load_kraken_data(results, ALL)) == 377
        assert kraken_load_issues(results, ALL) == []

    def test_it_clears_when_the_only_report_is_deleted(self, results):
        path = _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, ALL)
        assert _samples(results) == ["barcode01"]
        os.remove(path)
        load_kraken_data(results, ALL)
        assert kraken_load_issues(results, ALL) == []

    def test_it_clears_when_the_bad_report_beside_a_good_one_is_deleted(self, results):
        _report(results, "barcode01", src=GOOD)
        bad = _report(results, "barcode02", text=MALFORMED)
        load_kraken_data(results, ALL)
        assert _samples(results) == ["barcode02"]
        os.remove(bad)
        _age(os.path.dirname(bad))
        assert _root(load_kraken_data(results, ALL)) == 377
        assert kraken_load_issues(results, ALL) == []

    def test_the_reset_of_the_loader_caches_forgets(self, results):
        _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, ALL)
        clear_all_loader_caches()
        assert kraken_load_issues(results, ALL) == []


# --------------------------------------------------------------------------- #
# Only the files the load counts
# --------------------------------------------------------------------------- #

class TestOnlyTheFilesTheLoadCounts:
    def test_a_bad_batch_report_does_not_flag_a_sample_counted_from_its_cumulative(
            self, results):
        # The QC tab reads each sample's latest batch report. That report is
        # not part of the aggregate when a cumulative report exists.
        _cumulative(results, "barcode01", src=GOOD)
        _report(results, "barcode02", src=GOOD)
        _batch(results, "barcode01", 2, text=MALFORMED)
        assert _root(load_kraken_data(results, ALL)) == 754
        load_kraken_latest_batch(results, "barcode01")
        assert _root(load_kraken_data(results, ALL)) == 754
        assert kraken_load_issues(results, ALL) == [], (
            "barcode01 is in the counts; saying its reads are not would be false")

    def test_a_good_batch_report_does_not_clear_a_broken_cumulative(self, results):
        _cumulative(results, "barcode01", text=MALFORMED)
        _batch(results, "barcode01", 1, src=GOOD)
        _report(results, "barcode02", src=GOOD)
        assert _root(load_kraken_data(results, ALL)) == 377
        assert _samples(results) == ["barcode01"]
        load_kraken_latest_batch(results, "barcode01")
        load_kraken_data(results, ALL)
        assert _samples(results) == ["barcode01"], (
            "barcode01 is still absent from the counts")

    @pytest.mark.parametrize("bad", [1, 2])
    def test_one_bad_batch_among_good_ones_is_listed_whatever_its_position(
            self, results, bad):
        for n in (1, 2):
            _batch(results, "barcode01", n,
                   **({"text": MALFORMED} if n == bad else {"src": GOOD}))
        assert _root(load_kraken_data(results, ALL)) == 377
        (issue,) = kraken_load_issues(results, ALL)
        assert issue.path.endswith(f"batch_{bad}.kraken2.report.txt")
        # Asked again, from cache or not, the answer is the same.
        load_kraken_data(results, ALL)
        assert len(kraken_load_issues(results, ALL)) == 1


# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #

class TestOneWarningPerFile:
    def test_repeated_loads_warn_once(self, results, caplog):
        _report(results, "barcode01", text=MALFORMED)
        with caplog.at_level("WARNING"):
            for _ in range(5):
                load_kraken_data(results, ALL)
                load_kraken_data(results, "barcode01")
        lines = [r for r in caplog.records if "in no count" in r.getMessage()]
        assert len(lines) == 1

    def test_a_sibling_that_parses_does_not_reset_the_throttle(self, results, caplog):
        _cumulative(results, "barcode01", text=MALFORMED)
        _batch(results, "barcode01", 1, src=GOOD)
        with caplog.at_level("WARNING"):
            for _ in range(5):
                load_kraken_data(results, "barcode01")
                load_kraken_latest_batch(results, "barcode01")
        lines = [r for r in caplog.records if "in no count" in r.getMessage()]
        assert len(lines) == 1


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #

KW = dict(dir_seen=True, validation_has_results=False, available_samples=None)
WATCHED = [{"taxid": 1392, "name": "B. anthracis"}]


def _gather(results, status, starting=False, dir_seen=True):
    from nanometa_live.viewmodels.verdict import gather_verdict
    kw = dict(KW, dir_seen=dir_seen)
    return gather_verdict(config={"main_dir": results}, status=status,
                          overall_status_starting=starting, **kw).descriptor


def _gather_clear(results, status):
    from nanometa_live.viewmodels import verdict
    with patch.object(verdict, "_get_active_watchlist_entries",
                      return_value=WATCHED), \
            patch.object(verdict, "_check_pathogens_both",
                         return_value=([], [])):
        return _gather(results, status)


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

    def test_the_wording_does_not_promise_it_will_pass(self, results):
        _report(results, "barcode01", text=MALFORMED)
        assert "this poll" not in _gather(results, {"running": True}).subtitle

    def test_the_api_path_agrees(self, results):
        from nanometa_live.viewmodels.verdict import server_verdict

        _report(results, "barcode01", text=MALFORMED)
        result = server_verdict({"main_dir": results}, {"running": True},
                                dir_seen=True)
        assert result.descriptor.state == "RESULTS_UNREADABLE"

    def test_once_the_file_is_gone_a_run_reads_screening_again(self, results):
        path = _report(results, "barcode01", text=MALFORMED)
        assert _gather(results, {"running": True}).state == "RESULTS_UNREADABLE"
        os.remove(path)
        assert _gather(results, {"running": True}).state == "SCREENING"

    def test_a_readable_empty_start_is_still_screening(self, results):
        os.makedirs(os.path.join(results, "kraken2"))
        assert _gather(results, {"running": True}, starting=True).state == "SCREENING"

    def test_a_pipeline_error_still_outranks_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        d = _gather(results, {"running": False, "pipeline_status": "error",
                              "errors": ["exit 1"]})
        assert d.state == "PIPELINE_ERROR"

    def test_a_lost_directory_still_outranks_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        _gather(results, {"running": True})
        shutil.rmtree(results)
        assert _gather(results, {"running": True}).state == "RESULTS_UNAVAILABLE"

    def test_readable_reports_keep_their_verdict_and_name_the_gap(self, results):
        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        d = _gather_clear(results, {"running": False, "completed": True})
        assert d.state == "ALL_CLEAR"
        assert "1 report could not be read - its reads are not in these counts" \
            in d.subtitle

    def test_the_clause_goes_when_the_file_does(self, results):
        _report(results, "barcode01", src=GOOD)
        bad = _report(results, "barcode02", text=MALFORMED)
        assert "could not be read" in _gather_clear(
            results, {"running": False, "completed": True}).subtitle
        os.remove(bad)
        _age(os.path.dirname(bad))
        assert "could not be read" not in _gather_clear(
            results, {"running": False, "completed": True}).subtitle

    def test_no_clause_when_everything_was_read(self, results):
        _report(results, "barcode01", src=GOOD)
        d = _gather_clear(results, {"running": False, "completed": True})
        assert "could not be read" not in d.subtitle

    def test_a_batch_report_the_verdict_does_not_count_adds_no_clause(self, results):
        _cumulative(results, "barcode01", src=GOOD)
        _batch(results, "barcode01", 2, text=MALFORMED)
        load_kraken_latest_batch(results, "barcode01")
        d = _gather_clear(results, {"running": False, "completed": True})
        assert "could not be read" not in d.subtitle


class TestSelectorClause:
    def _verdict(self, **over):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        base = dict(has_config=True, pipeline_running=False,
                    overall_status_starting=False, main_dir_available=True,
                    kraken_has_data=True, dangerous=[], n_watched=5,
                    validation_has_results=True)
        return select_verdict(**{**base, **over})

    def test_an_all_clear_says_how_many_reports_are_missing(self):
        d = self._verdict(unreadable_reports=2)
        assert d.state == "ALL_CLEAR"
        assert "2 reports could not be read - their reads are not in these counts" \
            in d.subtitle

    def test_a_detection_keeps_its_state_and_says_it_too(self):
        d = self._verdict(dangerous=[{"threat_level": "critical"}],
                          unreadable_reports=1)
        assert d.state == "ACTION_REQUIRED"
        assert "1 report could not be read" in d.subtitle

    def test_zero_adds_nothing(self):
        assert "could not be read" not in self._verdict().subtitle


# --------------------------------------------------------------------------- #
# The exported report
# --------------------------------------------------------------------------- #

class TestExportedReport:
    """The archived report builds its own decision banner. It must not print
    a negative result over a tree in which a report could not be read."""

    def _html(self, results, tmp_path):
        from nanometa_live.core.export.report_generator import ReportGenerator

        out = tmp_path / "export"
        ReportGenerator(results, {"analysis_name": "x"}).generate(
            str(out), include_raw=False)
        (page,) = list(out.rglob("*.html"))
        return page.read_text()

    def _banner(self, html):
        start = html.index("<!-- DECISION BANNER -->")
        return html[start:start + 6000]

    def test_a_negative_result_names_the_report_it_could_not_read(
            self, results, tmp_path):
        _report(results, "barcode01", src=GOOD)
        _report(results, "barcode02", text=MALFORMED)
        banner = self._banner(self._html(results, tmp_path))
        assert "1 report could not be read" in banner
        assert "barcode02" in banner

    def test_nothing_is_added_when_every_report_was_read(self, results, tmp_path):
        _report(results, "barcode01", src=GOOD)
        assert "could not be read" not in self._html(results, tmp_path)

    def test_with_no_readable_report_the_banner_says_so(self, results, tmp_path):
        _report(results, "barcode01", text=MALFORMED)
        banner = self._banner(self._html(results, tmp_path))
        assert "1 report could not be read" in banner


# --------------------------------------------------------------------------- #
# Cost while a report stays unreadable (re-review of 99dd776, N1 and N2)
# --------------------------------------------------------------------------- #

class TestOneBadReportDoesNotCostTheWholeTree:
    """The per-sample accumulation cache makes an aggregate rebuild cost the
    changed sample only. A first version of this fix sent the whole
    aggregate to the uncached loop as soon as one segment held a report
    that would not parse: with one malformed batch report in a tree of
    per-batch reports, every change anywhere re-read every file (2.4 s per
    load at 24 samples and 9.3 s at 96, where a healthy tree took 45 ms and
    172 ms)."""

    def _tree(self, results, samples=4, batches=3):
        for s in range(1, samples + 1):
            for n in range(1, batches + 1):
                bad = (s == 2 and n == 2)
                _batch(results, f"barcode{s:02d}", n,
                       **({"text": MALFORMED} if bad else {"src": GOOD}))

    def _count_parses(self, fn):
        real = cl._parse_kraken2_report_uncached
        seen = []

        def counting(path, *a, **k):
            seen.append(os.path.basename(os.path.dirname(os.path.dirname(path)))
                        + "/" + os.path.basename(path))
            return real(path, *a, **k)

        with patch.object(cl, "_parse_kraken2_report_uncached", counting):
            out = fn()
        return out, seen

    def test_a_change_elsewhere_reads_only_the_changed_file(self, results):
        self._tree(results)
        load_kraken_data(results, ALL)
        assert [i.sample for i in kraken_load_issues(results, ALL)] == ["barcode02"]
        # A new batch arrives for another sample.
        _batch(results, "barcode04", 4, src=GOOD, age=20)
        _age(os.path.dirname(_batch(results, "barcode04", 4, src=GOOD, age=20)))
        df, parsed = self._count_parses(lambda: load_kraken_data(results, ALL))
        assert parsed == ["barcode04/batch_4.kraken2.report.txt"], parsed
        assert _root(df) == 377 * 12          # 11 readable batches + the new one
        assert [i.sample for i in kraken_load_issues(results, ALL)] == ["barcode02"]

    def test_an_unchanged_tree_with_no_readable_report_is_not_read_again(
            self, results):
        for s in (1, 2, 3):
            _batch(results, f"barcode{s:02d}", 1, text=MALFORMED)
        load_kraken_data(results, ALL)
        assert len(kraken_load_issues(results, ALL)) == 3
        _df, parsed = self._count_parses(lambda: load_kraken_data(results, ALL))
        assert parsed == [], parsed
        assert len(kraken_load_issues(results, ALL)) == 3

    @pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                        reason="needs a file the process may not open")
    def test_a_permission_repair_is_picked_up_without_any_other_change(
            self, results):
        path = _batch(results, "barcode01", 1, src=GOOD)
        os.chmod(path, 0)
        try:
            assert load_kraken_data(results, ALL).empty
            assert len(kraken_load_issues(results, ALL)) == 1
        finally:
            os.chmod(path, 0o644)
        assert _root(load_kraken_data(results, ALL)) == 377
        assert kraken_load_issues(results, ALL) == []


class TestTheListIsWrittenOnEveryAnswer:
    def test_a_canonical_answer_clears_the_per_sample_list(self, results):
        # The canonical JSON answers before any report is parsed; the list
        # of an earlier report-based load must not survive it.
        _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, "barcode01")
        assert _samples(results, "barcode01") == ["barcode01"]
        import pandas as pd
        with patch.object(cl, "_canonical_is_current", return_value=True), \
                patch.object(cl, "load_canonical_classification",
                             return_value=pd.DataFrame({"taxid": [1]})):
            load_kraken_data(results, "barcode01")
        assert kraken_load_issues(results, "barcode01") == []
