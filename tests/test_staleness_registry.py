"""The staleness registry: frozen data must announce itself.

Round-3 finding: a permanently corrupt kraken2 report is retried forever
and served from ``_last_good_frame`` indefinitely, at ``logging.debug`` --
the operator sees live-looking numbers for a sample whose data stopped
updating (the disk-full compound case: ENOSPC truncates reports, the
dashboard keeps rendering the last good parse as if it were current).

The registry records, per report path, when a parse last succeeded and
since when the last-good fallback has been served. The verdict banner
reads ``stale_sample_count`` to append "N samples serving stale data".
"""

import time

import pytest

pytestmark = pytest.mark.unit

from nanometa_live.core.utils import staleness


@pytest.fixture(autouse=True)
def _clean_registry():
    staleness.clear()
    yield
    staleness.clear()


MAIN = "/results/run1"


class TestRecording:
    def test_fresh_registry_reports_nothing_stale(self):
        assert staleness.stale_sample_count(MAIN) == 0

    def test_last_good_served_past_grace_is_stale(self):
        staleness.record_last_good_served(
            MAIN, "barcode01", when=time.time() - 999)
        assert staleness.stale_sample_count(MAIN, grace_seconds=30) == 1

    def test_within_grace_is_not_yet_stale(self):
        # A single transient mid-write miss must not flag the sample.
        staleness.record_last_good_served(MAIN, "barcode01")
        assert staleness.stale_sample_count(MAIN, grace_seconds=30) == 0

    def test_successful_parse_clears_the_flag(self):
        staleness.record_last_good_served(
            MAIN, "barcode01", when=time.time() - 999)
        staleness.record_parse_ok(MAIN, "barcode01")
        assert staleness.stale_sample_count(MAIN) == 0

    def test_first_served_timestamp_is_kept(self):
        # Repeated fallbacks must not slide the window forward -- staleness
        # is measured from the FIRST fallback, not the latest retry.
        t0 = time.time() - 999
        staleness.record_last_good_served(MAIN, "barcode01", when=t0)
        staleness.record_last_good_served(MAIN, "barcode01")
        assert staleness.stale_sample_count(MAIN, grace_seconds=30) == 1
        assert staleness.stale_entries(MAIN)[0].since == pytest.approx(t0)

    def test_scoped_to_the_results_dir(self):
        staleness.record_last_good_served(
            "/results/other", "barcode01", when=time.time() - 999)
        assert staleness.stale_sample_count(MAIN) == 0

    def test_counts_samples_not_paths(self):
        t = time.time() - 999
        staleness.record_last_good_served(MAIN, "barcode01", when=t)
        staleness.record_last_good_served(MAIN, "barcode01", when=t)
        staleness.record_last_good_served(MAIN, "barcode02", when=t)
        assert staleness.stale_sample_count(MAIN, grace_seconds=30) == 2


class TestClear:
    def test_clear_scoped(self):
        t = time.time() - 999
        staleness.record_last_good_served(MAIN, "a", when=t)
        staleness.record_last_good_served("/results/other", "b", when=t)
        staleness.clear(MAIN)
        assert staleness.stale_sample_count(MAIN) == 0
        assert staleness.stale_sample_count("/results/other",
                                            grace_seconds=30) == 1

    def test_clear_all(self):
        staleness.record_last_good_served(MAIN, "a", when=time.time() - 999)
        staleness.clear()
        assert staleness.stale_sample_count(MAIN) == 0


class TestLoaderIntegration:
    """The classification loader records into the registry: a corrupt
    report that falls back to last-good marks its sample stale; a
    successful re-parse clears it."""

    def _write_report(self, path, rows=3):
        lines = ["100.00\t100\t10\tR\t1\troot\n"]
        for i in range(rows):
            lines.append(
                f" 10.00\t{10+i}\t{10+i}\tS\t{100+i}\tSpecies organismus{i}\n")
        path.write_text("".join(lines))

    @pytest.fixture(autouse=True)
    def _fresh_loader_state(self):
        # The loader path is cache-layered (TTL, mtime, frame). Under the
        # full suite another test may have advanced the freshness epoch,
        # which lets the mtime cache serve without a filesystem check and
        # this test's rewrites never reach the parser. Epoch 0 = the
        # unconditional path (CLI/test semantics).
        from nanometa_live.core.utils import loader_utils
        from nanometa_live.core.utils import classification_loaders as cl
        loader_utils.clear_all_loader_caches()
        loader_utils._freshness_epoch = 0
        cl.clear_report_frame_cache()
        yield

    def test_corrupt_rewrite_marks_stale_and_reparse_clears(self, tmp_path):
        import os
        from nanometa_live.core.utils import classification_loaders as cl

        report = tmp_path / "kraken2" / "barcode01.kraken2.report.txt"
        report.parent.mkdir(parents=True)
        self._write_report(report)
        back = time.time() - 120
        os.utime(report, (back, back))

        df = cl.load_kraken_data(str(tmp_path), "barcode01")
        assert not df.empty
        assert staleness.stale_sample_count(str(tmp_path)) == 0

        # Corrupt the report (permanently truncated by a full disk).
        report.write_text("garbage\tnot\ta\treport")
        os.utime(report, (back + 1, back + 1))
        df2 = cl.load_kraken_data(str(tmp_path), "barcode01")
        assert not df2.empty, "last-good fallback must still serve data"
        entries = staleness.stale_entries(str(tmp_path), grace_seconds=0)
        assert len(entries) == 1

        # A good rewrite clears the flag.
        self._write_report(report, rows=4)
        os.utime(report, (back + 2, back + 2))
        cl.load_kraken_data(str(tmp_path), "barcode01")
        assert staleness.stale_sample_count(str(tmp_path),
                                            grace_seconds=0) == 0


class TestCacheHitClearsTheFlag:
    """A frame-cache hit proves the CURRENT file state parses, so it must
    clear the sample's stale flag.

    Round-3 soak observation: three samples stayed flagged after the run
    completed although every report on disk parsed cleanly -- the flags
    were set by transient mid-write catches on the final ticks, and the
    hit path skipped the staleness bookkeeping, so a quiet tree could
    never clear them."""

    def test_hit_on_previously_cached_state_clears(self, tmp_path):
        import os
        from nanometa_live.core.utils import classification_loaders as cl
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        loader_utils._freshness_epoch = 0

        report = tmp_path / "kraken2" / "barcode01.kraken2.report.txt"
        report.parent.mkdir(parents=True)
        good = ("100.00\t100\t10\tR\t1\troot\n"
                " 10.00\t50\t50\tS\t101\tSpecies testus\n")
        t0 = time.time() - 120
        report.write_text(good)
        os.utime(report, (t0, t0))
        cl._parse_kraken2_report(str(report))  # good state cached

        # Transient corruption at a new mtime -> fallback + flag.
        report.write_text("garbage")
        os.utime(report, (t0 + 5, t0 + 5))
        cl._parse_kraken2_report(str(report))
        assert staleness.stale_sample_count(str(tmp_path),
                                            grace_seconds=0) == 1

        # The file returns to the EXACT cached state (same mtime/size):
        # the next parse is a cache hit, which must clear the flag.
        report.write_text(good)
        os.utime(report, (t0, t0))
        cl._parse_kraken2_report(str(report))
        assert staleness.stale_sample_count(str(tmp_path),
                                            grace_seconds=0) == 0
        loader_utils.clear_all_loader_caches()


class TestScopeNormalization:
    def test_symlinked_scope_matches_its_realpath(self, tmp_path):
        """Live drill (2026-08-24): the loader records under the report's
        REALPATH (discovery realpaths every file; /tmp is a symlink to
        /private/tmp on macOS) while the banner queries the config's
        path. abspath does not resolve symlinks, so the flag was
        invisible to the query. The registry normalizes with realpath."""
        real = tmp_path / "real_results"
        real.mkdir()
        link = tmp_path / "link_results"
        link.symlink_to(real)
        staleness.record_last_good_served(str(real), "barcode05",
                                          when=time.time() - 999)
        assert staleness.stale_sample_count(str(link),
                                            grace_seconds=0) == 1


class TestScopeIsTheResultsTree:
    """The scope is the parent of the LAST ``kraken2`` path component.

    Audit 2026-11-06, 37: ``_record_staleness`` split the report path and
    took the FIRST ``kraken2`` component, so a results tree that lives under
    a directory itself named ``kraken2`` (``/data/kraken2/run/kraken2/...``)
    was recorded under ``/data``, and the banner's query for the real
    results dir never saw the flag.
    """

    def test_results_dir_under_a_kraken2_parent(self, tmp_path):
        import os
        from nanometa_live.core.utils import classification_loaders as cl
        from nanometa_live.core.utils import loader_utils
        loader_utils.clear_all_loader_caches()
        loader_utils._freshness_epoch = 0
        staleness.clear()

        results_dir = tmp_path / "kraken2" / "run"
        report = results_dir / "kraken2" / "barcode01.kraken2.report.txt"
        report.parent.mkdir(parents=True)
        report.write_text("100.00\t100\t10\tR\t1\troot\n 10.00\t10\t10\tS\t100\tSpecies x\n")
        back = time.time() - 120
        os.utime(report, (back, back))
        assert not cl.load_kraken_data(str(results_dir), "barcode01").empty

        report.write_text("garbage\tnot\ta\treport")
        os.utime(report, (back + 1, back + 1))
        cl.load_kraken_data(str(results_dir), "barcode01")
        assert staleness.stale_sample_count(str(results_dir), grace_seconds=0) == 1, (
            "the fallback was recorded under the first 'kraken2' component, "
            "not the results tree")
        assert staleness.stale_sample_count(str(tmp_path), grace_seconds=0) == 0
        staleness.clear()
        loader_utils.clear_all_loader_caches()


class TestTheWarningWaitsForTheGracePeriod:
    """Soak of 2026-11-27: 39 "Serving last-good (stale) data ... check disk
    space" warnings in two hours in which every report was sound. Each was a
    report read while the pipeline rewrote it, which heals on the next read;
    a successful parse reset the throttle, so every new miss warned again."""

    def _warnings(self, caplog):
        return [r for r in caplog.records
                if r.levelname == "WARNING" and "last-good" in r.getMessage()]

    def test_a_first_miss_does_not_warn(self, caplog):
        with caplog.at_level("DEBUG"):
            staleness.record_last_good_served(MAIN, "barcode01")
        assert self._warnings(caplog) == []

    def test_a_miss_that_heals_and_recurs_does_not_warn(self, caplog):
        with caplog.at_level("DEBUG"):
            for _ in range(5):
                staleness.record_last_good_served(MAIN, "barcode01")
                staleness.record_parse_ok(MAIN, "barcode01")
        assert self._warnings(caplog) == []

    def test_a_fallback_that_outlasts_the_grace_period_warns_once(self, caplog):
        long_ago = time.time() - staleness.DEFAULT_GRACE_SECONDS - 1
        with caplog.at_level("DEBUG"):
            staleness.record_last_good_served(MAIN, "barcode01", when=long_ago)
            staleness.record_last_good_served(MAIN, "barcode01")
            staleness.record_last_good_served(MAIN, "barcode01")
        assert len(self._warnings(caplog)) == 1
        assert "barcode01" in self._warnings(caplog)[0].getMessage()

    def test_the_banner_and_the_log_use_one_threshold(self, caplog):
        # Whenever the log warns, the banner's clause is already showing.
        long_ago = time.time() - staleness.DEFAULT_GRACE_SECONDS - 1
        with caplog.at_level("DEBUG"):
            staleness.record_last_good_served(MAIN, "barcode01", when=long_ago)
        assert len(self._warnings(caplog)) == staleness.stale_sample_count(MAIN) == 1

    def test_a_fallback_that_is_never_parsed_again_is_logged_when_asked(self, caplog):
        # A tree that has gone quiet: one miss was recorded, nothing parses
        # the report again, and the banner asks half a minute later.
        with caplog.at_level("DEBUG"):
            staleness.record_last_good_served(MAIN, "barcode01")
            assert self._warnings(caplog) == []
            entry_key = staleness._key(MAIN, "barcode01")
            staleness._serving_since[entry_key] -= staleness.DEFAULT_GRACE_SECONDS + 1
            assert staleness.stale_sample_count(MAIN) == 1
            assert staleness.stale_sample_count(MAIN) == 1
        assert len(self._warnings(caplog)) == 1
