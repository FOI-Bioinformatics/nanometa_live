"""A report that cannot be opened or parsed is not "nothing classified yet".

Review of 2026-11-27, probed with a permission-denied report and with a
malformed one during a run: the parser catches the error and returns None,
the aggregate load comes back empty, and the banner and the API read
SCREENING IN PROGRESS for as long as the file stays that way. With other
barcodes readable the verdict was built from them alone, and an ALL CLEAR
said nothing about the report that could not be read.

The parser now says why an existing file that has been left alone for the
stability window failed (a settled file too short to hold a report row
included). The fact
is kept per FILE, and each load lists the reports it wanted to use and could
not, on the frame it answers with (``unreadable_reports_of``). The verdict
reads RESULTS UNREADABLE when its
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
    load_kraken_data, load_kraken_latest_batch, unreadable_reports_of,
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


def kraken_load_issues(main_dir, sample=None):
    """The reports the current answer for (main_dir, sample) could not read."""
    return list(unreadable_reports_of(load_kraken_data(main_dir, sample)))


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

    def test_a_file_still_being_written_is_not_listed(self, results, monkeypatch):
        # Stability is decided by the loaders' clock, so the test fixes it
        # instead of racing a real one-second window.
        _report(results, "barcode01", text=MALFORMED)
        monkeypatch.setattr(cl, "_is_file_settled", lambda *_a, **_k: False)
        load_kraken_data(results, ALL)
        assert kraken_load_issues(results, ALL) == []

    def test_an_empty_file_just_written_is_not_listed(self, results):
        # A writer creates the file before it fills it.
        _report(results, "barcode01", text="", age=0)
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

class TestAnEmptyOrTruncatedReport:
    """A report cut off by a full disk. It used to count as "still being
    written" for ever, because the stability check also demanded ten bytes,
    so nothing said that the sample's reads were missing."""

    def test_a_settled_empty_report_is_listed(self, results):
        _report(results, "barcode01", text="")
        assert load_kraken_data(results, ALL).empty
        (issue,) = kraken_load_issues(results, ALL)
        assert issue.sample == "barcode01"
        assert issue.reason == "is empty"

    def test_a_settled_report_of_a_few_bytes_is_listed(self, results):
        _report(results, "barcode01", text="100.0")
        load_kraken_data(results, ALL)
        (issue,) = kraken_load_issues(results, ALL)
        assert issue.reason == "holds only 5 bytes"

    def test_beside_a_good_report_the_good_one_is_counted(self, results):
        _report(results, "barcode01", text="")
        _report(results, "barcode02", src=GOOD)
        assert _root(load_kraken_data(results, ALL)) == 377
        assert _samples(results) == ["barcode01"]

    def test_the_per_sample_load_lists_it(self, results):
        _report(results, "barcode01", text="")
        load_kraken_data(results, "barcode01")
        assert _samples(results, "barcode01") == ["barcode01"]

    def test_an_empty_batch_report_among_good_ones(self, results):
        _batch(results, "barcode01", 1, src=GOOD)
        _batch(results, "barcode01", 2, text="")
        _batch(results, "barcode01", 3, src=GOOD)
        assert _root(load_kraken_data(results, ALL)) == 2 * 377
        (issue,) = kraken_load_issues(results, ALL)
        assert os.path.basename(issue.path) == "batch_2.kraken2.report.txt"

    def test_the_readable_copy_of_a_batch_report_is_used(self, results):
        # nanometanf publishes each batch report twice; one copy cut off
        # must not displace the copy that can be read.
        _batch(results, "barcode01", 1, src=GOOD)
        _write(os.path.join(results, "kraken2", "barcode01", "batch_reports",
                            "barcode01_batch1.kraken2.report.txt"), text="")
        assert _root(load_kraken_data(results, ALL)) == 377
        assert kraken_load_issues(results, ALL) == []

    def test_with_a_last_good_parse_it_is_stale_not_unreadable(self, results):
        path = _report(results, "barcode01", src=GOOD)
        assert _root(load_kraken_data(results, ALL)) == 377
        _write(path, text="")
        assert _root(load_kraken_data(results, ALL)) == 377
        assert kraken_load_issues(results, ALL) == []

    def test_an_unchanged_tree_is_not_read_again(self, results):
        # A settled failure is a cached answer like any other; treated as
        # "still being written" it was parsed again on every load.
        _report(results, "barcode01", text="")
        _report(results, "barcode02", src=GOOD)
        load_kraken_data(results, ALL)
        with patch.object(cl, "_parse_kraken2_report",
                          side_effect=AssertionError("parsed again")):
            assert _root(load_kraken_data(results, ALL)) == 377
        assert _samples(results) == ["barcode01"]

    @pytest.mark.parametrize("sample", [ALL, "barcode01"])
    def test_an_empty_cumulative_over_good_batches_is_a_cached_answer(
            self, results, sample):
        # The batch tier stands in for a cumulative report that cannot be
        # read. For one that has JUST appeared that is a stand-in for the
        # poll; for one that was cut off and left alone it is the answer,
        # and treating it as pending kept the sample and the aggregate
        # uncached for as long as the file stayed that way.
        _batch(results, "barcode01", 1, src=GOOD)
        _batch(results, "barcode01", 2, src=GOOD)
        _cumulative(results, "barcode01", text="")
        assert _root(load_kraken_data(results, sample)) == 2 * 377
        assert not cl._has_pending_cumulative(os.path.join(results, "kraken2"))
        # The answer came from the loader's own caches, not a new parse.
        with patch.object(cl, "_parse_kraken_data_uncached",
                          side_effect=AssertionError("loaded again")):
            assert _root(load_kraken_data(results, sample)) == 2 * 377

    def test_a_cumulative_that_has_just_appeared_is_still_pending(self, results):
        _batch(results, "barcode01", 1, src=GOOD)
        _cumulative(results, "barcode01", text="", age=0)
        load_kraken_data(results, ALL)
        assert cl._has_pending_cumulative(os.path.join(results, "kraken2"))

    def test_a_tree_of_empty_reports_is_unreadable_when_idle(self, results):
        # What a stub run of the pipeline leaves (its reports are written by
        # ``touch``), and what a disk that was full from the start leaves.
        # Neither is "nothing to do": the reports are there and hold nothing.
        for sample in ("barcode01", "barcode02"):
            _report(results, sample, text="")
        d = _gather(results, {})
        assert d.state == "RESULTS_UNREADABLE"
        assert "barcode01" in d.subtitle and "barcode02" in d.subtitle

    def test_the_verdict_during_a_run(self, results):
        _report(results, "barcode01", text="")
        d = _gather(results, {"running": True})
        assert d.state == "RESULTS_UNREADABLE"
        assert "barcode01" in d.subtitle and "is empty" in d.subtitle


class TestTheListTravelsWithTheFrame:
    """The frame and its list used to be two reads: the load returned the
    frame, and a second call looked the list up by cache key. A parse by
    another thread between the two could pair a frame with the next parse's
    list for one render. The list now rides on the frame."""

    def test_each_answer_keeps_its_own_list(self, results):
        path = _report(results, "barcode01", text=MALFORMED)
        _report(results, "barcode02", src=GOOD)
        before = load_kraken_data(results, ALL)
        _write(path, src=GOOD)
        after = load_kraken_data(results, ALL)
        assert [i.sample for i in unreadable_reports_of(before)] == ["barcode01"]
        assert unreadable_reports_of(after) == ()

    def test_a_cached_frame_carries_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        _report(results, "barcode02", src=GOOD)
        load_kraken_data(results, ALL)
        with patch.object(cl, "_parse_kraken2_report",
                          side_effect=AssertionError("parsed again")):
            cached = load_kraken_data(results, ALL)
        assert [i.sample for i in unreadable_reports_of(cached)] == ["barcode01"]

    def test_an_empty_answer_carries_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        frame = load_kraken_data(results, ALL)
        assert frame.empty
        assert [i.sample for i in unreadable_reports_of(frame)] == ["barcode01"]

    def test_a_single_byte_is_worded_as_one(self, results):
        _report(results, "barcode01", text="1")
        (issue,) = kraken_load_issues(results, ALL)
        assert issue.reason == "holds only 1 byte"

    def test_deriving_a_frame_does_not_copy_the_entries(self, results):
        import copy
        _report(results, "barcode01", text=MALFORMED)
        _report(results, "barcode02", src=GOOD)
        frame = load_kraken_data(results, ALL)
        carried = frame.attrs[cl._ISSUES_ATTR]
        assert copy.deepcopy(frame.attrs)[cl._ISSUES_ATTR] is carried
        assert frame.copy().attrs[cl._ISSUES_ATTR] is carried
        assert unreadable_reports_of(frame[frame["taxid"] == 1]) == tuple(carried)

    def test_a_frame_without_a_list_has_none(self):
        import pandas as pd
        assert unreadable_reports_of(pd.DataFrame({"taxid": [1]})) == ()
        assert unreadable_reports_of(None) == ()

    def test_the_parse_of_one_file_is_never_annotated(self, results):
        # One sample, one good batch report and one bad: the load answers
        # with the good file's frame. The per-file parse is shared with every
        # other load of that file and must not carry this load's list.
        good = _batch(results, "barcode01", 1, src=GOOD)
        _batch(results, "barcode01", 2, text=MALFORMED)
        answer = load_kraken_data(results, "barcode01")
        assert len(unreadable_reports_of(answer)) == 1
        assert unreadable_reports_of(cl._parse_kraken2_report(good)) == ()
        assert unreadable_reports_of(
            load_kraken_latest_batch(results, "barcode01")) == ()

    def test_a_copy_made_by_a_consumer_keeps_it(self, results):
        _report(results, "barcode01", text=MALFORMED)
        _report(results, "barcode02", src=GOOD)
        frame = load_kraken_data(results, ALL).copy()
        assert len(unreadable_reports_of(frame)) == 1

    def test_no_second_lookup_is_left(self):
        from nanometa_live.viewmodels import verdict
        assert not hasattr(cl, "kraken_load_issues")
        assert not hasattr(cl, "_load_issues")
        assert not hasattr(verdict, "kraken_load_issues")

    def test_the_verdict_reads_the_list_from_the_frame_it_was_given(self, results):
        # The loader is replaced after the fact: whatever it would answer
        # now, the verdict must speak about the frame it holds.
        from nanometa_live.viewmodels import verdict
        _report(results, "barcode01", text=MALFORMED)
        _report(results, "barcode02", src=GOOD)
        held = load_kraken_data(results, ALL)
        os.remove(os.path.join(results, "kraken2",
                               "barcode01.kraken2.report.txt"))
        with patch.object(verdict, "load_kraken_data", return_value=held), \
                patch.object(verdict, "_get_active_watchlist_entries",
                             return_value=WATCHED), \
                patch.object(verdict, "_check_pathogens_both",
                             return_value=([], [])):
            d = _gather(results, {})
        assert "1 report could not be read" in d.subtitle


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
        assert cl._unreadable_paths
        clear_all_loader_caches()
        assert not cl._unreadable_paths and not cl._unreadable_warned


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


class TestTheAppProcessOwnsTheWarning:
    """Each background callback runs in a process of its own, with its own
    throttle: one unreadable file gave one warning from the app and one more
    from every worker that met it (three lines for one file in a live run,
    2026-11-27), on every later job as well."""

    def test_a_worker_does_not_warn(self, results, caplog, monkeypatch):
        monkeypatch.setattr(cl, "_in_worker_process", lambda: True)
        _report(results, "barcode01", text=MALFORMED)
        with caplog.at_level("DEBUG"):
            load_kraken_data(results, ALL)
        assert [r for r in caplog.records
                if r.levelname == "WARNING" and "in no count" in r.getMessage()] == []
        assert [r for r in caplog.records
                if r.levelname == "DEBUG" and "in no count" in r.getMessage()]
        assert _samples(results) == ["barcode01"]      # still listed

    def test_the_app_process_is_not_a_worker(self):
        from nanometa_live.core.utils.loader_utils import _in_worker_process
        assert _in_worker_process() is False

    def test_a_background_job_is_a_worker(self, tmp_path):
        import multiprocess
        import background_jobs_helper as jobs

        flag = tmp_path / "flag.txt"
        process = multiprocess.Process(target=jobs.write_worker_flag,
                                       args=(str(flag),))
        process.start()
        process.join(60)
        assert flag.read_text() == "True"


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #

KW = dict(dir_seen=True, validation_has_results=False, available_samples=None)
WATCHED = [{"taxid": 1392, "name": "B. anthracis"}]


def _gather(results, status, dir_seen=True):
    from nanometa_live.viewmodels.verdict import gather_verdict
    kw = dict(KW, dir_seen=dir_seen)
    return gather_verdict(config={"main_dir": results}, status=status,
                          **kw).descriptor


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
        d = _gather(results, {"running": True})
        assert d.state == "RESULTS_UNREADABLE"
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
        assert _gather(results, {"running": True}).state == "SCREENING"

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
        from nanometa_live.core.export.report_generator import (
            ReportGenerator, WatchlistInput)

        out = tmp_path / "export"
        ReportGenerator(results, {"analysis_name": "x"}).generate(
            str(out), include_raw=False, watchlist=WatchlistInput({}, None))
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

    BAD = pytest.mark.parametrize("bad_text", [MALFORMED, ""],
                                  ids=["malformed", "empty"])

    def _tree(self, results, bad_text, samples=4, batches=3):
        for s in range(1, samples + 1):
            for n in range(1, batches + 1):
                bad = (s == 2 and n == 2)
                _batch(results, f"barcode{s:02d}", n,
                       **({"text": bad_text} if bad else {"src": GOOD}))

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

    @BAD
    def test_a_change_elsewhere_reads_only_the_changed_file(self, results,
                                                           bad_text):
        self._tree(results, bad_text)
        load_kraken_data(results, ALL)
        assert [i.sample for i in kraken_load_issues(results, ALL)] == ["barcode02"]
        # A new batch arrives for another sample.
        _batch(results, "barcode04", 4, src=GOOD, age=20)
        _age(os.path.dirname(_batch(results, "barcode04", 4, src=GOOD, age=20)))
        df, parsed = self._count_parses(lambda: load_kraken_data(results, ALL))
        assert parsed == ["barcode04/batch_4.kraken2.report.txt"], parsed
        assert _root(df) == 377 * 12          # 11 readable batches + the new one
        assert [i.sample for i in kraken_load_issues(results, ALL)] == ["barcode02"]

    @BAD
    def test_an_unchanged_tree_with_no_readable_report_is_not_read_again(
            self, results, bad_text):
        for s in (1, 2, 3):
            _batch(results, f"barcode{s:02d}", 1, text=bad_text)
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


class TestAnAnswerWithoutAReport:
    def test_a_canonical_answer_carries_no_list(self, results):
        # The canonical JSON answers before any report is parsed, so the
        # frame it gives has no list, whatever an earlier report-based load
        # of the same sample could not read.
        _report(results, "barcode01", text=MALFORMED)
        load_kraken_data(results, "barcode01")
        assert _samples(results, "barcode01") == ["barcode01"]
        import pandas as pd
        with patch.object(cl, "_canonical_is_current", return_value=True), \
                patch.object(cl, "load_canonical_classification",
                             return_value=pd.DataFrame({"taxid": [1]})):
            answer = load_kraken_data(results, "barcode01")
        assert unreadable_reports_of(answer) == ()
