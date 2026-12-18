"""
Unit tests for core/export/report_generator.py.

ReportGenerator turns a nanometanf results directory into a self-contained HTML
report plus copied raw files and a metadata sidecar. Tests run it end-to-end
against the shared batch_output_dir fixture (populated kraken2/ + fastp/) and
write the export under tmp_path, asserting the report is produced, the
include_raw toggle is honoured, and the sample filter is respected.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from contextlib import contextmanager

from nanometa_live.core.export.report_generator import (
    ReportGenerator, WatchlistInput)
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistEntry,
    ThreatLevel,
)


@pytest.fixture
def generator(batch_output_dir):
    return ReportGenerator(str(batch_output_dir), {"analysis_name": "Test Run"})


def _kraken_df():
    """Minimal kraken frame: root + unclassified totals plus one species."""
    return pd.DataFrame([
        {"taxid": 0, "name": "unclassified", "rank": "U", "reads": 100, "cumul_reads": 100},
        {"taxid": 1, "name": "root", "rank": "R", "reads": 0, "cumul_reads": 900},
        {"taxid": 1392, "name": "Bacillus anthracis", "rank": "S", "reads": 500, "cumul_reads": 500},
    ])


def _mock_manager(entries):
    """A watchlist manager whose get_active_entries returns the given dict."""
    mgr = MagicMock()
    mgr._loaded = True
    mgr.get_active_entries.return_value = entries
    return mgr


#: A watchlist that was read and has nothing active (plan 4c: generate()
#: takes the watchlist from its caller and never loads one itself).
NO_WATCHLIST = WatchlistInput({}, None)


def _handed(entries):
    """The watchlist a caller hands generate(), holding ``entries``."""
    return WatchlistInput(entries, None)


@contextmanager
def _screening(generator, entries):
    """Hand ``entries`` to ``generator`` as generate() does, for tests that
    call ``_screen_watchlist`` directly."""
    generator._watchlist = _handed(entries)
    yield generator


class TestGenerate:
    def test_writes_html_report(self, generator, tmp_path):
        out = tmp_path / "export"
        report = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST)
        assert report.name == "report.html"
        assert report.exists()
        content = report.read_text()
        assert "html" in content.lower()
        assert len(content) > 500

    def test_writes_metadata_sidecar(self, generator, tmp_path):
        out = tmp_path / "export"
        out = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST).parent
        metadata_files = list(out.glob("*.json"))
        assert metadata_files, "no metadata json written"
        # The metadata is valid JSON carrying the results dir.
        data = json.loads(metadata_files[0].read_text())
        assert isinstance(data, dict)

    def test_metadata_drops_redundant_fastp_summary(self, generator, tmp_path):
        out = tmp_path / "export"
        out = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST).parent
        metadata = json.loads((out / "metadata.json").read_text())
        # qc_summary covers both fastp and seqkit; the fastp-only block is gone.
        assert "fastp_summary" not in metadata
        assert "qc_summary" in metadata

    def test_generated_at_is_timezone_aware(self, generator, tmp_path):
        from datetime import datetime

        out = tmp_path / "export"
        out = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST).parent
        summary = json.loads((out / "summary.json").read_text())
        ts = datetime.fromisoformat(summary["generated_at"])
        assert ts.tzinfo is not None  # carries a UTC offset, not naive

    def test_include_raw_copies_kraken2(self, generator, tmp_path):
        out = tmp_path / "export"
        out = generator.generate(
            str(out), include_raw=True, watchlist=NO_WATCHLIST).parent
        # Raw kraken2 outputs are copied somewhere under the export dir.
        assert any(out.rglob("*kraken2*"))

    def test_include_raw_false_skips_copy(self, generator, tmp_path):
        out = tmp_path / "export"
        out = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST).parent
        assert not any(out.rglob("*.kraken2.report.txt"))

    def test_unknown_sample_filter_falls_back_to_aggregate(self, generator, tmp_path):
        out = tmp_path / "export"
        # No matching sample -> aggregated-only report, still produced.
        report = generator.generate(
            str(out), samples=["no_such_sample"], include_raw=False,
            watchlist=NO_WATCHLIST)
        assert report.exists()


_MGR_PATH = "nanometa_live.core.watchlist.watchlist_manager.get_watchlist_manager"


class TestScreenWatchlist:
    """Regression cover for the iteration/matching bug that left every
    exported report's threat screen empty (get_active_entries returns a dict
    of WatchlistEntry, not a list of dicts)."""

    def test_detected_entry_screened(self, generator):
        entries = {1392: WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}
        with _screening(generator, entries):
            rows = generator._screen_watchlist(_kraken_df())
        assert len(rows) == 1
        row = rows[0]
        assert row["detected"] is True
        assert row["name"] == "Bacillus anthracis"
        assert row["threat_level"] == "critical"  # enum -> string
        assert row["reads"] == 500
        assert row["abundance"] == 50.0  # 500 / (900 + 100) total reads

    def test_absent_entry_marked_not_detected(self, generator):
        entries = {99999: WatchlistEntry(
            taxid=99999, name="Yersinia pestis",
            threat_level=ThreatLevel.HIGH, enabled=True,
        )}
        with _screening(generator, entries):
            rows = generator._screen_watchlist(_kraken_df())
        assert len(rows) == 1
        assert rows[0]["detected"] is False
        assert rows[0]["reads"] == 0

    def test_gtdb_db_taxid_match(self, generator):
        # NCBI taxid differs from the Kraken2 db taxid; db_taxid must drive the
        # match against the kraken frame (GTDB / custom DB case).
        df = _kraken_df()
        df.loc[df["name"] == "Bacillus anthracis", "taxid"] = 77643
        entries = {1392: WatchlistEntry(
            taxid=1392, name="Bacillus anthracis", db_taxid=77643,
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}
        with _screening(generator, entries):
            rows = generator._screen_watchlist(df)
        assert rows[0]["detected"] is True
        assert rows[0]["reads"] == 500

    def test_name_fallback_when_no_taxid_match(self, generator):
        # Entry has no usable taxid match but the name matches a kraken row.
        df = _kraken_df()
        df.loc[df["name"] == "Bacillus anthracis", "taxid"] = 55555
        entries = {0: WatchlistEntry(
            taxid=0, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}
        with _screening(generator, entries):
            rows = generator._screen_watchlist(df)
        assert rows[0]["detected"] is True
        assert rows[0]["reads"] == 500


class TestScreenWatchlistPerSample:
    """The archived report has to say WHICH barcode a hit came from; an
    aggregate-only screen tells the operator a pathogen is in the run but not
    where, which is not actionable."""

    def _entries(self):
        return {1392: WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}

    def _sample_frame(self, reads):
        df = _kraken_df()
        df.loc[df["name"] == "Bacillus anthracis", "reads"] = reads
        df.loc[df["name"] == "Bacillus anthracis", "cumul_reads"] = reads
        return df

    def test_detected_rows_carry_a_sample_breakdown(self, generator):
        frames = {
            "barcode01": self._sample_frame(400),
            "barcode02": self._sample_frame(100),
        }
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df(), frames)
        breakdown = rows[0]["samples"]
        # Sorted by read support, highest first.
        assert [s["sample"] for s in breakdown] == ["barcode01", "barcode02"]
        assert [s["reads"] for s in breakdown] == [400, 100]

    def test_samples_without_the_organism_are_omitted(self, generator):
        clean = _kraken_df()
        clean = clean[clean["name"] != "Bacillus anthracis"]
        frames = {"barcode01": self._sample_frame(400), "barcode02": clean}
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df(), frames)
        assert [s["sample"] for s in rows[0]["samples"]] == ["barcode01"]

    def test_undetected_entry_has_no_breakdown(self, generator):
        entries = {99999: WatchlistEntry(
            taxid=99999, name="Yersinia pestis",
            threat_level=ThreatLevel.HIGH, enabled=True,
        )}
        with _screening(generator, entries):
            rows = generator._screen_watchlist(
                _kraken_df(), {"barcode01": _kraken_df()}
            )
        assert rows[0]["samples"] == []

    def test_aggregate_only_call_still_works(self, generator):
        """Callers that pass no per-sample frames keep the old behaviour."""
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df())
        assert rows[0]["detected"] is True
        assert rows[0]["samples"] == []


class TestNegativeControlReporting:
    """A watchlist detection carried by a declared negative control must be
    reported (per CLAUDE.md's "Negative controls" contract), never treated as
    an ordinary triggering sample and never suppressed. Mirrors
    core.utils.attribution.build_pathogen_attribution, which the dashboard
    uses for the same contract."""

    def _entries(self):
        return {1392: WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}

    def _sample_frame(self, reads):
        df = _kraken_df()
        df.loc[df["name"] == "Bacillus anthracis", "reads"] = reads
        df.loc[df["name"] == "Bacillus anthracis", "cumul_reads"] = reads
        return df

    def _gen(self, results_dir, negative_control_samples):
        g = ReportGenerator(
            str(results_dir),
            {"analysis_name": "Test Run",
             "negative_control_samples": negative_control_samples},
        )
        g.results_dir = str(results_dir)
        return g

    def test_control_excluded_from_triggering_samples(self, tmp_path):
        generator = self._gen(tmp_path, ["barcode02"])
        frames = {
            "barcode01": self._sample_frame(400),
            "barcode02": self._sample_frame(6),
        }
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df(), frames)
        w = rows[0]
        assert [s["sample"] for s in w["triggering_samples"]] == ["barcode01"]
        assert [s["sample"] for s in w["negative_control_rows"]] == ["barcode02"]
        assert w["negative_control_rows"][0]["reads"] == 6
        assert w["control_only"] is False
        # The full breakdown (back-compat) still carries both samples.
        assert {s["sample"] for s in w["samples"]} == {"barcode01", "barcode02"}

    def test_control_only_detection_is_flagged_not_suppressed(self, tmp_path):
        generator = self._gen(tmp_path, ["barcode02"])
        frames = {
            "barcode01": self._sample_frame(0),
            "barcode02": self._sample_frame(6),
        }
        clean = _kraken_df()
        clean.loc[clean["name"] == "Bacillus anthracis", "reads"] = 0
        clean.loc[clean["name"] == "Bacillus anthracis", "cumul_reads"] = 0
        frames["barcode01"] = clean
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df(), frames)
        w = rows[0]
        # Still a detection -- a control never removes a real aggregate hit.
        assert w["detected"] is True
        assert w["triggering_samples"] == []
        assert w["control_only"] is True
        assert [s["sample"] for s in w["negative_control_rows"]] == ["barcode02"]

    def test_no_negative_controls_declared_behaves_as_before(self, generator):
        frames = {
            "barcode01": self._sample_frame(400),
            "barcode02": self._sample_frame(100),
        }
        with _screening(generator, self._entries()):
            rows = generator._screen_watchlist(_kraken_df(), frames)
        w = rows[0]
        assert w["negative_control_rows"] == []
        assert w["control_only"] is False
        assert [s["sample"] for s in w["triggering_samples"]] == ["barcode01", "barcode02"]

    def test_report_html_renders_negative_control_note(self, tmp_path):
        generator = self._gen(tmp_path, ["barcode02"])
        per_sample = {
            "barcode01": self._sample_frame(400),
            "barcode02": self._sample_frame(6),
        }

        def _load(results_dir, sample=None):
            return per_sample.get(sample, _kraken_df())

        out = tmp_path / "export"
        with patch(
            "nanometa_live.core.export.report_generator.load_kraken_data",
            side_effect=_load,
        ), patch(
            "nanometa_live.core.export.report_generator.get_available_samples",
            return_value=["barcode01", "barcode02"],
        ):
            out = generator.generate(str(out), include_raw=False,
                                     watchlist=_handed(self._entries())).parent
        html = (out / "report.html").read_text()
        assert "negative control" in html.lower()
        assert "barcode02" in html

    def test_report_html_control_only_says_so(self, tmp_path):
        generator = self._gen(tmp_path, ["barcode02"])
        clean = _kraken_df()
        clean.loc[clean["name"] == "Bacillus anthracis", "reads"] = 0
        clean.loc[clean["name"] == "Bacillus anthracis", "cumul_reads"] = 0
        per_sample = {
            "barcode01": clean,
            "barcode02": self._sample_frame(6),
        }

        def _load(results_dir, sample=None):
            return per_sample.get(sample, _kraken_df())

        out = tmp_path / "export"
        with patch(
            "nanometa_live.core.export.report_generator.load_kraken_data",
            side_effect=_load,
        ), patch(
            "nanometa_live.core.export.report_generator.get_available_samples",
            return_value=["barcode01", "barcode02"],
        ):
            out = generator.generate(str(out), include_raw=False,
                                     watchlist=_handed(self._entries())).parent
        html = (out / "report.html").read_text()
        assert "negative control only" in html.lower()


class TestPerSampleAttemptedNoOutput:
    """_manifest.json predicts a sample's output files without verifying
    them; a stage failure absorbed by nanometanf's error isolation must not
    render identically to a genuine zero-read negative. Mirrors the
    dashboard's available-samples-vs-sample-file-mapping comparison
    (CLAUDE.md), applied on the export side. Audit 2026-08-16, finding W9."""

    def test_sample_with_no_files_is_flagged(self, generator):
        with patch(
            "nanometa_live.core.export.report_generator.get_sample_file_mapping",
            return_value={"barcode01": {"kraken2": ["/x/barcode01.kraken2.report.txt"]}},
        ):
            per_sample = generator._per_sample_data(
                ["barcode01", "barcode02"],
                {"barcode01": _kraken_df(), "barcode02": pd.DataFrame()},
            )
        assert per_sample["barcode01"]["attempted_no_output"] is False
        assert per_sample["barcode02"]["attempted_no_output"] is True

    def test_report_html_flags_the_sample_visibly(self, tmp_path):
        g = ReportGenerator(str(tmp_path), {"analysis_name": "Test Run"})
        g.results_dir = str(tmp_path)
        out = tmp_path / "export"

        def _load(results_dir, sample=None):
            return _kraken_df() if sample == "barcode01" else pd.DataFrame()

        with patch(
            "nanometa_live.core.export.report_generator.load_kraken_data",
            side_effect=_load,
        ), patch(
            "nanometa_live.core.export.report_generator.get_available_samples",
            return_value=["barcode01", "barcode02"],
        ), patch(
            "nanometa_live.core.export.report_generator.get_sample_file_mapping",
            return_value={"barcode01": {"kraken2": ["/x/barcode01.kraken2.report.txt"]}},
        ):
            out = g.generate(
                str(out), include_raw=False, watchlist=NO_WATCHLIST).parent

        html = (out / "report.html").read_text()
        assert "no output" in html.lower()
        # The caveat must be attached to the flagged sample only.
        assert html.index("barcode02") < html.index("No output files found")

    def test_sample_with_files_is_not_flagged_in_html(self, tmp_path):
        g = ReportGenerator(str(tmp_path), {"analysis_name": "Test Run"})
        g.results_dir = str(tmp_path)
        out = tmp_path / "export"
        with patch(
            "nanometa_live.core.export.report_generator.load_kraken_data",
            return_value=_kraken_df(),
        ), patch(
            "nanometa_live.core.export.report_generator.get_available_samples",
            return_value=["barcode01"],
        ), patch(
            "nanometa_live.core.export.report_generator.get_sample_file_mapping",
            return_value={"barcode01": {"kraken2": ["/x/barcode01.kraken2.report.txt"]}},
        ):
            out = g.generate(
                str(out), include_raw=False, watchlist=NO_WATCHLIST).parent
        html = (out / "report.html").read_text()
        assert "No output files found" not in html


class TestReportSurfacesThreat:
    """End-to-end: a detected watchlist pathogen must reach the rendered
    report and the machine-readable summary -- the user-visible payoff of the
    screening fix."""

    def test_detected_threat_in_html_and_summary(self, generator, tmp_path):
        entries = {1392: WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, enabled=True,
        )}
        out = tmp_path / "export"
        with patch(
            "nanometa_live.core.export.report_generator.load_kraken_data",
            return_value=_kraken_df(),
        ):
            out = generator.generate(str(out), include_raw=False,
                                     watchlist=_handed(entries)).parent

        html = (out / "report.html").read_text()
        assert "Bacillus anthracis" in html
        assert "DETECTED" in html
        assert "ACTION REQUIRED" in html  # critical detected -> banner

        summary = json.loads((out / "summary.json").read_text())
        detected = summary["watched_species_detected"]
        assert detected and detected[0]["name"] == "Bacillus anthracis"


class TestRawCopy:
    """Cover the expanded raw-dir set, AppleDouble exclusion, and size cap."""

    def _gen(self, results_dir, config=None):
        g = ReportGenerator(str(results_dir), config or {})
        # Pin results_dir to the controlled tree (bypass auto-resolution).
        g.results_dir = str(results_dir)
        return g

    def test_copies_seqkit_and_excludes_sidecars(self, tmp_path):
        res = tmp_path / "res"
        (res / "seqkit").mkdir(parents=True)
        (res / "seqkit" / "sampleA.tsv").write_text("data")
        (res / "seqkit" / "._sampleA.tsv").write_text("apple-double junk")
        (res / "kraken2").mkdir()
        (res / "kraken2" / "a.kraken2.report.txt").write_text("data")
        out = tmp_path / "export"
        out.mkdir()

        copied = self._gen(res)._copy_raw_files(str(out))

        assert "seqkit" in copied and "kraken2" in copied
        assert (out / "raw" / "seqkit" / "sampleA.tsv").exists()
        assert not (out / "raw" / "seqkit" / "._sampleA.tsv").exists()

    def test_size_cap_skips_copy(self, tmp_path):
        res = tmp_path / "res"
        (res / "kraken2").mkdir(parents=True)
        (res / "kraken2" / "big.txt").write_text("x" * 4096)
        out = tmp_path / "export"
        out.mkdir()

        g = self._gen(res, {"export_max_raw_bytes": 100})  # 100-byte ceiling
        copied = g._copy_raw_files(str(out))

        assert copied == []
        assert not (out / "raw").exists()

    def test_metadata_records_raw_included(self, tmp_path):
        res = tmp_path / "res"
        (res / "kraken2").mkdir(parents=True)
        (res / "kraken2" / "a.kraken2.report.txt").write_text("data")
        out = tmp_path / "export"

        out = self._gen(res).generate(
            str(out), include_raw=True, watchlist=NO_WATCHLIST).parent

        meta = json.loads((out / "metadata.json").read_text())
        assert "kraken2" in meta["raw_files_included"]


class TestRawSkipDoesNotDangle:
    """W10: Pipeline Reports links must never point at a raw/ tree that was
    skipped (size cap) or a subdir that failed to copy, and the skip must be
    visible in both the HTML and metadata.json rather than a silent 404.
    Audit 2026-08-16, finding W10."""

    def _gen(self, results_dir, config=None):
        g = ReportGenerator(str(results_dir), config or {})
        g.results_dir = str(results_dir)
        return g

    def _with_multiqc_report(self, res):
        (res / "multiqc").mkdir(parents=True)
        (res / "multiqc" / "multiqc_report.html").write_text("<html>mqc</html>")

    def test_size_cap_skip_produces_no_pipeline_report_links(self, tmp_path):
        res = tmp_path / "res"
        self._with_multiqc_report(res)
        (res / "multiqc" / "big.bin").write_bytes(b"x" * 4096)
        out = tmp_path / "export"

        g = self._gen(res, {"export_max_raw_bytes": 100})
        report_file = g.generate(
            str(out), include_raw=True, watchlist=NO_WATCHLIST)
        out = report_file.parent

        # No dangling href: the whole raw/ tree was skipped by the cap.
        assert not (out / "raw").exists()
        html = report_file.read_text()
        assert 'href="raw/' not in html
        assert "omitted" in html.lower()

        meta = json.loads((out / "metadata.json").read_text())
        assert meta["raw_files_included"] == []
        assert meta["raw_skip_reason"]
        assert "gib" in meta["raw_skip_reason"].lower() or "cap" in meta["raw_skip_reason"].lower()

    def test_normal_copy_has_no_skip_reason_and_links_resolve(self, tmp_path):
        res = tmp_path / "res"
        self._with_multiqc_report(res)
        out = tmp_path / "export"

        g = self._gen(res)
        report_file = g.generate(
            str(out), include_raw=True, watchlist=NO_WATCHLIST)
        out = report_file.parent

        html = report_file.read_text()
        assert 'href="raw/multiqc/multiqc_report.html"' in html
        assert (out / "raw" / "multiqc" / "multiqc_report.html").exists()

        meta = json.loads((out / "metadata.json").read_text())
        assert meta["raw_skip_reason"] is None

    def test_partial_subdir_failure_omits_only_that_subdirs_links(self, tmp_path, monkeypatch):
        res = tmp_path / "res"
        self._with_multiqc_report(res)
        (res / "kraken2").mkdir()
        (res / "kraken2" / "a.kraken2.report.txt").write_text("data")
        out = tmp_path / "export"

        import shutil as _sh
        real_copytree = _sh.copytree

        def failing_copytree(src, dst, *a, **kw):
            if str(src).endswith("multiqc"):
                raise OSError("simulated copy failure")
            return real_copytree(src, dst, *a, **kw)

        monkeypatch.setattr(
            "nanometa_live.core.export.report_generator.shutil.copytree",
            failing_copytree,
        )

        g = self._gen(res)
        report_file = g.generate(
            str(out), include_raw=True, watchlist=NO_WATCHLIST)
        out = report_file.parent

        html = report_file.read_text()
        # multiqc failed to copy -> its link must not appear.
        assert 'href="raw/multiqc/' not in html
        # kraken2 copied fine -> unaffected.
        assert (out / "raw" / "kraken2" / "a.kraken2.report.txt").exists()
        assert "omitted" in html.lower()

        meta = json.loads((out / "metadata.json").read_text())
        assert "multiqc" in meta["raw_skip_reason"]
        assert "multiqc" not in meta["raw_files_included"]
        assert "kraken2" in meta["raw_files_included"]


class TestExtractOrganisms:
    """Top-organisms extraction: species-only, kraken %-column abundance."""

    def _df(self):
        # A genus row whose reads include its species (clade semantics) plus a
        # standalone species. The genus must NOT appear in the output.
        return pd.DataFrame([
            {"taxid": 1386, "name": "Bacillus", "rank": "G", "reads": 800, "%": 80.0},
            {"taxid": 1392, "name": "Bacillus anthracis", "rank": "S", "reads": 500, "%": 50.0},
            {"taxid": 1423, "name": "Bacillus subtilis", "rank": "S", "reads": 300, "%": 30.0},
        ])

    def test_species_only_no_genus_double_count(self, generator):
        orgs = generator._extract_organisms(self._df())
        names = [o["name"] for o in orgs]
        assert "Bacillus" not in names  # genus excluded
        assert names == ["Bacillus anthracis", "Bacillus subtilis"]  # reads desc

    def test_abundance_from_percent_column(self, generator):
        orgs = generator._extract_organisms(self._df())
        anthracis = next(o for o in orgs if o["name"] == "Bacillus anthracis")
        assert anthracis["abundance"] == 50.0  # kraken % column, not reads/sum
        assert all(o["abundance"] <= 100 for o in orgs)

    def test_fallback_uses_total_reads_denominator(self, generator):
        # No %/fraction columns -> fall back to fraction of total (classified +
        # unclassified) reads, not the per-rank reads sum.
        df = pd.DataFrame([
            {"taxid": 0, "name": "unclassified", "rank": "U", "reads": 100, "cumul_reads": 100},
            {"taxid": 1, "name": "root", "rank": "R", "reads": 0, "cumul_reads": 900},
            {"taxid": 1392, "name": "Bacillus anthracis", "rank": "S", "reads": 500, "cumul_reads": 500},
        ])
        orgs = generator._extract_organisms(df)
        # 500 / (900 + 100) total reads = 50%
        assert orgs[0]["abundance"] == 50.0


class TestDecisionBannerCannotClaimAnUnearnedNegative:
    """The banner must not announce a finding that was never produced.

    Found 2026-07-29 by generating a report from a real results tree with no
    watchlist configured. The banner read

        NO WATCHED ORGANISMS DETECTED

    in the green "safe" style, while Francisella tularensis -- an HHS Tier 1
    select agent -- appeared in the report's own organism table at 34,096
    reads. Nothing had been screened, so there was no negative result to
    report.

    This is the same defect fixed on the dashboard in round 2
    (select_verdict -> NOT_SCREENED). It matters more here: the report is the
    artifact handed to someone else, and it outlives the session that made it.

    The template branch is report.html: `{% elif not data.watched_results %}`.
    """

    def _render(self, generator, watched_results):
        """Render the banner region with a given screened set."""
        from jinja2 import Environment, FileSystemLoader
        import pathlib

        template_dir = (
            pathlib.Path(generator.__class__.__module__.replace(".", "/")).parent
        )
        import nanometa_live.core.export.report_generator as rg

        tdir = pathlib.Path(rg.__file__).parent / "templates"
        env = Environment(loader=FileSystemLoader(str(tdir)), autoescape=True)
        env.filters["format_number"] = lambda v: f"{v:,}" if isinstance(v, (int, float)) else str(v)
        env.filters["format_pct"] = lambda v: f"{v:.1f}%" if isinstance(v, (int, float)) else str(v)
        src = (tdir / "report.html").read_text()
        # Render only the banner block, so this test does not depend on the
        # rest of the report's data contract.
        start = src.index("{% if critical_threats or high_threats %}")
        # Find the MATCHING endif: the banner divs carry inline
        # {% if %}...{% endif %} clauses (pipeline-error notes), so the
        # first endif is no longer the block's own.
        import re as _re
        depth = 0
        end = None
        for m in _re.finditer(r"{%-?\s*(if|endif)\b.*?%}", src[start:]):
            if m.group(1) == "if":
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    end = start + m.end()
                    break
        assert end is not None
        block = (
            "{% set detected_threats = data.watched_results | selectattr('detected') | list %}"
            "{% set critical_threats = detected_threats | selectattr('threat_level', 'equalto', 'critical') | list %}"
            "{% set high_threats = detected_threats | selectattr('threat_level', 'equalto', 'high') | list %}"
            # The counts the banner states (detection_counts), set just
            # above the block.
            + src[src.index("{% set counts = "):start]
            + src[start:end]
        )
        return env.from_string(block).render(data={"watched_results": watched_results})

    def test_nothing_screened_does_not_claim_a_negative(self, generator):
        out = self._render(generator, [])
        assert "NOT SCREENED" in out, (
            f"with an empty watchlist the banner should say screening did not "
            f"happen; got: {out.strip()[:200]}"
        )
        assert "NO WATCHED ORGANISMS DETECTED" not in out, (
            "the banner still announces a negative finding that was never produced"
        )

    def test_nothing_screened_is_not_styled_safe(self, generator):
        """Wording alone is not enough: a green banner reads as reassurance."""
        out = self._render(generator, [])
        assert "banner-safe" not in out, (
            "the not-screened banner uses the safe (green) style, which reads "
            "as an all-clear regardless of its wording"
        )

    def test_a_genuine_negative_still_reads_as_clear(self, generator):
        """The real all-clear must survive, and say what was screened."""
        screened = [
            {"detected": False, "threat_level": "critical", "name": "Bacillus anthracis"},
            {"detected": False, "threat_level": "high", "name": "Yersinia pestis"},
        ]
        out = self._render(generator, screened)
        assert "NO WATCHED ORGANISMS DETECTED" in out
        assert "banner-safe" in out
        assert "2 organisms screened" in out, (
            f"a genuine all-clear should state how many organisms were "
            f"screened, so it cannot be confused with the unscreened case: "
            f"{out.strip()[:200]}"
        )

    def test_a_detection_still_raises_action_required(self, generator):
        detected = [
            {"detected": True, "threat_level": "critical", "name": "Francisella tularensis"},
        ]
        out = self._render(generator, detected)
        assert "ACTION REQUIRED" in out
        assert "banner-action" in out


class TestChartJsonCannotBreakOutOfScript:
    """The inlined chart JSON must not be able to terminate its <script>.

    ``json.dumps`` does not escape "/", and the template embeds the charts
    dict with ``| safe`` inside a <script> element -- so a string reaching
    the chart payload (a sample or organism name; watchlist YAML upload is
    an external-input path) containing the literal "</script>" closed the
    element at the HTML-parser level and any following markup executed in
    the reader's browser. The report is designed to leave the machine.
    Audit 2026-08-16, finding W4.
    """

    def test_script_close_tag_in_chart_payload_is_escaped(
        self, generator, tmp_path, monkeypatch
    ):
        hostile = {
            "donut": '{"title": "a</script><script>alert(1)</script>"}'
        }
        monkeypatch.setattr(generator, "_build_charts", lambda data: hostile)

        out = tmp_path / "export"
        report = generator.generate(
            str(out), include_raw=False, watchlist=NO_WATCHLIST)
        out = report.parent
        html = report.read_text()

        assert "</script><script>alert(1)" not in html, (
            "a chart string terminated the script element; following "
            "markup executes in the reader's browser"
        )
        # The payload survives, JSON-escaped so the HTML parser cannot
        # see a close tag.
        assert "<\\/script>" in html


class TestScreenWatchlistEntryIsolation:
    """One malformed watchlist entry must cost only that entry.

    The whole per-entry loop sat in a single try/except, so an exception on
    entry N dropped entries N+1..end and returned a partial (often empty)
    list -- rendering the false "NOT SCREENED" banner while a true positive
    later in iteration order was silently unscreened. Audit 2026-08-16,
    finding W3.
    """

    class _ExplodingEntry:
        """Attribute access raises, as a corrupt/malformed entry would."""
        name = "Broken entry"
        taxid = 632
        db_taxid = None

        @property
        def threat_level(self):
            raise ValueError("corrupt entry")

    def test_bad_entry_does_not_blank_the_screen(self, generator):
        good = WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.HIGH, enabled=True,
        )
        bad = self._ExplodingEntry()

        # The bad entry iterates FIRST, so without per-entry isolation the
        # good entry is never screened.
        entries = {632: bad, 1392: good}
        with _screening(generator, entries):
            results = generator._screen_watchlist(_kraken_df(), {})

        names = [r["name"] for r in results]
        assert "Bacillus anthracis" in names, (
            "a malformed sibling entry unscreened every entry after it"
        )
        detected = [r for r in results if r["detected"]]
        assert detected and detected[0]["reads"] == 500


class TestPipelineErrorParity:
    """The exported report must carry the PIPELINE ERROR verdict too.

    Round-3 rule: every verdict surface says the same thing. The dashboard
    banner gained PIPELINE_ERROR; the report -- the artifact that leaves
    the building -- reads the run's terminal status from
    .nanometa.run.json (final_status, written by BackendManager at
    termination) because the export worker cannot see the live backend.
    """

    def _write_final_status(self, results_dir, status="error",
                            errors=("Nextflow exited with code 137",)):
        import json
        meta = {
            "fingerprint": "x", "written_at": "2026-08-24T00:00:00",
            "final_status": status, "final_errors": list(errors),
        }
        (Path(results_dir) / ".nanometa.run.json").write_text(
            json.dumps(meta))

    def test_error_run_renders_pipeline_error_banner(
            self, batch_output_dir, tmp_path):
        self._write_final_status(batch_output_dir)
        gen = ReportGenerator(str(batch_output_dir),
                              {"analysis_name": "Test Run"})
        report = gen.generate(str(tmp_path / "export"), include_raw=False,
                             watchlist=NO_WATCHLIST)
        content = report.read_text()
        assert "PIPELINE ERROR" in content
        assert "NO WATCHED ORGANISMS DETECTED" not in content

    def test_error_banner_names_the_failure(
            self, batch_output_dir, tmp_path):
        self._write_final_status(batch_output_dir)
        gen = ReportGenerator(str(batch_output_dir),
                              {"analysis_name": "Test Run"})
        content = gen.generate(str(tmp_path / "export"),
                               include_raw=False,
                               watchlist=NO_WATCHLIST).read_text()
        assert "137" in content

    def test_clean_run_is_unchanged(self, batch_output_dir, tmp_path):
        self._write_final_status(batch_output_dir, status="completed",
                                 errors=())
        gen = ReportGenerator(str(batch_output_dir),
                              {"analysis_name": "Test Run"})
        content = gen.generate(str(tmp_path / "export"),
                               include_raw=False,
                               watchlist=NO_WATCHLIST).read_text()
        assert "PIPELINE ERROR" not in content

    def test_no_metadata_is_unchanged(self, batch_output_dir, tmp_path):
        gen = ReportGenerator(str(batch_output_dir),
                              {"analysis_name": "Test Run"})
        content = gen.generate(str(tmp_path / "export"),
                               include_raw=False,
                               watchlist=NO_WATCHLIST).read_text()
        assert "PIPELINE ERROR" not in content


class TestRunStateParity:
    """A stopped run, or an export taken mid-run, must say so in the report.

    Round-4 audit (H2/H13): three live Stop drills and one mid-run export
    produced reports worded identically to one over a run that drained its
    input. The clause qualifies coverage; a detection above still wins.
    """

    def _write_meta(self, results_dir, **meta):
        import json
        base = {"fingerprint": "x", "written_at": "2026-09-01T23:07:22"}
        base.update(meta)
        (Path(results_dir) / ".nanometa.run.json").write_text(json.dumps(base))

    def _content(self, batch_output_dir, tmp_path):
        gen = ReportGenerator(str(batch_output_dir), {"analysis_name": "Test Run"})
        return gen.generate(str(tmp_path / "export"), include_raw=False,
                            watchlist=NO_WATCHLIST).read_text()

    def test_stopped_run_is_marked_partial(self, batch_output_dir, tmp_path):
        self._write_meta(batch_output_dir, final_status="stopped",
                         stop_reason="operator", files_processed=58)
        content = self._content(batch_output_dir, tmp_path)
        assert "run stopped" in content
        assert "coverage is partial" in content

    def test_mid_run_export_is_an_interim_snapshot(self, batch_output_dir, tmp_path):
        self._write_meta(batch_output_dir)
        (Path(batch_output_dir) / ".nanometa.lock").write_text("pid 1")
        content = self._content(batch_output_dir, tmp_path)
        assert "interim snapshot" in content

    def test_completed_run_carries_no_run_clause(self, batch_output_dir, tmp_path):
        self._write_meta(batch_output_dir, final_status="completed")
        content = self._content(batch_output_dir, tmp_path)
        assert "run stopped" not in content
        assert "interim snapshot" not in content

    def test_recorded_unprocessed_count_is_stated_as_unclassified(
            self, batch_output_dir, tmp_path):
        self._write_meta(batch_output_dir, final_status="completed",
                         files_processed=33, input_files_at_end=47,
                         unprocessed_input_files=2)
        content = self._content(batch_output_dir, tmp_path)
        assert "2 input files in the watched folder were not classified" in content

    def test_fallback_gap_claims_no_cause(self, batch_output_dir, tmp_path):
        """Without the pipeline's ledger the gap also counts files the age
        filter skipped, so it is stated as a difference, not as "never
        processed"."""
        self._write_meta(batch_output_dir, final_status="completed",
                         files_processed=33, input_files_at_end=47)
        content = self._content(batch_output_dir, tmp_path)
        assert "never processed" not in content
        assert "14 more input files than were processed" in content

    def test_lost_input_markers_name_the_files(self, batch_output_dir, tmp_path):
        """H20, pipeline side: the afterScript markers name the lost inputs."""
        self._write_meta(batch_output_dir, final_status="completed")
        d = Path(batch_output_dir) / "pipeline_info" / "lost_inputs"
        d.mkdir(parents=True, exist_ok=True)
        (d / "CHOPPER.barcode06.ab12.json").write_text(json.dumps({
            "stage": "CHOPPER", "sample": "barcode06", "exit_status": 1,
            "input_files": ["/watch/barcode06/chunk3.fastq.gz"],
        }))
        try:
            content = self._content(batch_output_dir, tmp_path)
        finally:
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
        assert "1 input file lost to failed pipeline tasks" in content
        assert "chunk3.fastq.gz [CHOPPER, barcode06]" in content

    def test_isolated_task_failures_are_named(self, batch_output_dir, tmp_path):
        """H20: a QC-stage loss is invisible to the manifest and to
        aggregation_stats.json; the report names it from the run metadata."""
        self._write_meta(batch_output_dir, final_status="completed",
                         processes_failed=1,
                         failed_tasks=["CHOPPER (barcode06_chunk3.fastq.gz)"])
        content = self._content(batch_output_dir, tmp_path)
        assert "1 pipeline task failed and was skipped" in content
        assert "CHOPPER (barcode06_chunk3.fastq.gz)" in content
        assert "absent from every count" in content

    #: Every process of nanometanf's validation subworkflow, as the trace
    #: names them.
    CHECKS = [
        "EXTRACT_READS_BY_TAXID (barcode01:taxid263)",
        "BLASTN_VALIDATION (barcode01:taxid263)",
        "MINIMAP2_VALIDATION (barcode01:taxid263)",
        "CONSENSUS_VALIDATION (barcode01:taxid263)",
        "AGGREGATE_VALIDATION_RESULTS (aggregate)",
        "AGGREGATE_VALIDATION_LIVE (aggregate)",
        "CANONICAL_VALIDATION_WRITER (barcode01:taxid263)",
        "MINIMAP2_CUMULATIVE_AGGREGATOR (barcode01:taxid263:minimap2)",
        "BLAST_CUMULATIVE_AGGREGATOR (barcode01:taxid263:blast)"]

    def test_a_failed_confirmation_check_takes_no_read_out_of_a_count(
            self, batch_output_dir, tmp_path):
        """It is named, and no read is said to be missing because of it."""
        self._write_meta(batch_output_dir, final_status="completed",
                         processes_failed=len(self.CHECKS),
                         failed_tasks=self.CHECKS)
        content = self._content(batch_output_dir, tmp_path)
        assert "absent from every count" not in content
        assert ("9 confirmation testing tasks failed: " + ", ".join(self.CHECKS)
                + " - the counts in this report are not affected") in content

    def test_a_lost_input_beside_a_failed_check_is_told_apart(
            self, batch_output_dir, tmp_path):
        lost = "CHOPPER (barcode06_chunk3.fastq.gz)"
        self._write_meta(batch_output_dir, final_status="completed",
                         processes_failed=3,       # the check was retried
                         failed_tasks=[lost, "BLASTN_VALIDATION (barcode01)"])
        content = self._content(batch_output_dir, tmp_path)
        assert (f"1 pipeline task failed and was skipped: {lost} - reads from "
                "it are absent from every count") in content
        assert ("1 confirmation testing task failed: BLASTN_VALIDATION "
                "(barcode01) - the counts in this report are not affected"
                ) in content


class TestUnassignedBarcodeLabel:
    """The exported report names MinKNOW's unassigned folder for what it
    holds (Barcelona exercise feedback; final review, finding 5)."""

    def test_triggering_sample_is_labelled(self, generator, tmp_path):
        row = {
            "name": "Bacillus anthracis", "taxid": 1392, "threat_level": "critical",
            "detected": True, "reads": 500, "abundance": 50.0,
            "triggering_samples": [{"sample": "unclassified", "reads": 300},
                                   {"sample": "barcode01", "reads": 200}],
            "negative_control_rows": [], "control_only": False,
        }
        with patch.object(ReportGenerator, "_screen_watchlist", return_value=[row]):
            report = generator.generate(str(tmp_path / "export"),
                                        include_raw=False,
                                        watchlist=NO_WATCHLIST)
        html = report.read_text()
        assert "unclassified (no barcode)" in html


# --------------------------------------------------------------------------- #
# Plan 4c, Task 2: the watchlist is handed in, each export writes a new
# subfolder, and an export can be cancelled.
# --------------------------------------------------------------------------- #

_ANTHRACIS_REPORT = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t0\tR\t1\troot\n"
    " 90.00\t900\t0\tD\t2\t  Bacteria\n"
    " 50.00\t500\t500\tS\t1392\t    Bacillus anthracis\n"
)


def _settled_tree(base, subdirs=("kraken2",)):
    """A results tree whose files are past the loaders' stability window."""
    import os
    import time as _time
    (base / "kraken2").mkdir(parents=True, exist_ok=True)
    (base / "kraken2" / "barcode01.kraken2.report.txt").write_text(
        _ANTHRACIS_REPORT)
    for sub in subdirs:
        (base / sub).mkdir(parents=True, exist_ok=True)
        (base / sub / f"{sub}_file.txt").write_text("x")
    back = _time.time() - 60
    for root, _d, files in os.walk(base):
        for f in files:
            os.utime(os.path.join(root, f), (back, back))
    return base


def _anthracis_entries():
    return {1392: WatchlistEntry(
        taxid=1392, name="Bacillus anthracis",
        threat_level=ThreatLevel.CRITICAL, enabled=True,
    )}


class TestTheWatchlistIsHandedIn:
    """E1: the report never screens with an unloaded watchlist without
    saying so, and it screens the watchlist its caller hands it."""

    def test_a_watchlist_that_failed_to_load_reads_not_screened_with_its_reason(
            self, generator, tmp_path):
        from nanometa_live.core.export.report_generator import WatchlistInput
        report = generator.generate(
            str(tmp_path / "export"), include_raw=False,
            watchlist=WatchlistInput(None, "OSError: no such file"))
        html = report.read_text()
        assert "NOT SCREENED" in html
        assert "NO WATCHED ORGANISMS DETECTED" not in html
        assert ("The watchlist could not be loaded (OSError: no such file); "
                "this report is not screened.") in html
        summary = json.loads((report.parent / "summary.json").read_text())
        assert summary["watchlist_load_error"] == "OSError: no such file"

    def test_the_report_screens_the_entries_it_is_handed(self, tmp_path):
        from nanometa_live.core.export.report_generator import WatchlistInput
        results = _settled_tree(tmp_path / "results")
        gen = ReportGenerator(str(results), {"analysis_name": "t"})
        with patch(_MGR_PATH, side_effect=AssertionError(
                "the generator read the process's watchlist manager")):
            report = gen.generate(
                str(tmp_path / "export"), include_raw=False,
                watchlist=WatchlistInput(_anthracis_entries(), None))
        html = report.read_text()
        assert "ACTION REQUIRED" in html
        summary = json.loads((report.parent / "summary.json").read_text())
        detected = summary["watched_species_detected"]
        assert [d["name"] for d in detected] == ["Bacillus anthracis"]
        assert detected[0]["reads"] == 500
        assert summary["watchlist_load_error"] is None

    def test_watchlist_is_a_required_keyword(self, generator, tmp_path):
        with pytest.raises(TypeError):
            generator.generate(str(tmp_path / "export"), include_raw=False)


class TestWatchlistInput:
    def test_from_snapshot_screens_enabled_entries_only(self):
        from nanometa_live.core.export.report_generator import WatchlistInput
        snap = [
            {"name": "Bacillus anthracis", "taxid": 1392, "enabled": True,
             "db_taxid": 4005020, "manager_key": 1392,
             "threat_level": "critical", "alert_threshold": 7,
             "action_required": "Notify the duty officer",
             "names_alt": ["Bacillus_A anthracis"]},
            {"name": "Yersinia pestis", "taxid": 632, "enabled": False,
             "manager_key": 632, "threat_level": "critical"},
        ]
        wl = WatchlistInput.from_snapshot(snap)
        assert wl.load_error is None
        assert list(wl.entries) == [1392]
        entry = wl.entries[1392]
        assert isinstance(entry, WatchlistEntry)
        assert entry.db_taxid == 4005020
        assert entry.threat_level is ThreatLevel.CRITICAL
        assert entry.alert_threshold == 7
        assert entry.action_required == "Notify the duty officer"
        assert entry.names_alt == ["Bacillus_A anthracis"]

    def test_an_unread_snapshot_is_a_load_error(self):
        from nanometa_live.core.export.report_generator import WatchlistInput
        wl = WatchlistInput.from_snapshot(None)
        assert wl.entries is None
        assert wl.load_error

    def test_from_manager_uses_a_loaded_manager(self):
        from nanometa_live.core.export.report_generator import WatchlistInput
        mgr = _mock_manager(_anthracis_entries())
        wl = WatchlistInput.from_manager(mgr, {"x": 1})
        assert list(wl.entries) == [1392] and wl.load_error is None
        mgr.load_config.assert_not_called()
        mgr.apply_state.assert_not_called()

    def test_from_manager_loads_an_unloaded_manager(self):
        """Plan 4d: an unloaded manager is loaded from the project's
        watchlist state (``ensure_manager_loaded``), never from the
        configuration (``load_config``)."""
        from nanometa_live.core.export.report_generator import WatchlistInput
        mgr = _mock_manager(_anthracis_entries())
        mgr._loaded = False
        config = {"watchlist": {"builtin": ["x"]}}
        wl = WatchlistInput.from_manager(mgr, config)
        mgr.load_config.assert_not_called()
        mgr.apply_state.assert_called_once()
        assert list(wl.entries) == [1392]

    def test_from_manager_states_a_failed_load(self):
        from nanometa_live.core.export.report_generator import WatchlistInput
        mgr = _mock_manager({})
        mgr._loaded = False
        mgr.apply_state.side_effect = OSError("no such file")
        wl = WatchlistInput.from_manager(mgr, {})
        assert wl.entries is None
        assert wl.load_error == "OSError: no such file"

    def test_the_snapshot_carries_what_the_report_screens_by(self):
        """The Dash worker screens the snapshot, so the snapshot must carry
        the entry's own alert threshold and action guidance."""
        from nanometa_live.core.watchlist import snapshot as snap_mod
        mgr = MagicMock()
        mgr._loaded = True
        mgr.get_entries_with_toggle_state.return_value = [
            {**WatchlistEntry(
                taxid=1392, name="Bacillus anthracis",
                threat_level=ThreatLevel.CRITICAL, alert_threshold=7,
                action_required="Notify the duty officer", enabled=True,
            ).to_dict(), "manager_key": 1392},
        ]
        with patch(_MGR_PATH, return_value=mgr):
            rows = snap_mod.watchlist_entries_snapshot(None)
        assert rows[0]["alert_threshold"] == 7
        assert rows[0]["action_required"] == "Notify the duty officer"


class TestEachExportWritesANewSubfolder:
    def test_each_export_writes_a_new_subfolder(self, tmp_path):
        from datetime import datetime as _dt

        from nanometa_live.core.export import report_generator as rg
        from nanometa_live.core.export.report_generator import WatchlistInput

        class _Fixed(_dt):
            @classmethod
            def now(cls, tz=None):
                return _dt(2026, 12, 3, 14, 5, 9)

        results = _settled_tree(tmp_path / "results")
        base = tmp_path / "exports"
        gen = ReportGenerator(str(results), {"analysis_name": "t"})
        wl = WatchlistInput({}, None)
        with patch.object(rg, "datetime", _Fixed):
            first = gen.generate(str(base), include_raw=False, watchlist=wl)
            (first.parent / "marker.txt").write_text("kept")
            first_html = first.read_text()
            second = gen.generate(str(base), include_raw=False, watchlist=wl)
        stamp = "nanometa_report_2026-12-03_14-05-09"
        assert first == base / stamp / "report.html"
        assert second == base / f"{stamp}_2" / "report.html"
        assert first.read_text() == first_html
        assert (first.parent / "marker.txt").read_text() == "kept"
        assert second.exists() and (second.parent / "summary.json").exists()

    def test_in_place_writes_into_the_folder_itself(self, tmp_path):
        """The run-end report and the CLI keep <outdir>/report/report.html,
        which the Reports page lists (plan 4c, decision 1)."""
        from nanometa_live.core.export.report_generator import WatchlistInput
        results = _settled_tree(tmp_path / "results")
        out = tmp_path / "report"
        report = ReportGenerator(str(results), {}).generate(
            str(out), include_raw=False, watchlist=WatchlistInput({}, None),
            new_subfolder=False)
        assert report == out / "report.html"


class TestCancellingAnExport:
    def test_cancelling_removes_the_partial_subfolder(self, tmp_path):
        from nanometa_live.core.export.report_generator import (
            ExportCancelled, WatchlistInput)
        results = _settled_tree(
            tmp_path / "results", subdirs=("kraken2", "multiqc", "pipeline_info"))
        base = tmp_path / "exports"
        gen = ReportGenerator(str(results), {})

        # A full run: the raw copy reports once per copied subdirectory.
        labels = []
        report = gen.generate(
            str(base), include_raw=True, watchlist=WatchlistInput({}, None),
            progress_cb=lambda pct, label: labels.append(label))
        copied = json.loads(
            (report.parent / "metadata.json").read_text())["raw_files_included"]
        assert set(copied) == {"kraken2", "multiqc", "pipeline_info"}
        for sub in copied:
            assert any(sub in label for label in labels), (sub, labels)

        # A cancelled run leaves nothing behind and re-raises.
        before = set(base.iterdir())
        calls = []

        def cancel_in_raw_copy(pct, label):
            calls.append(pct)
            if 10 < pct < 60:
                raise ExportCancelled()

        with pytest.raises(ExportCancelled):
            gen.generate(str(base), include_raw=True,
                         watchlist=WatchlistInput({}, None),
                         progress_cb=cancel_in_raw_copy)
        assert set(base.iterdir()) == before
        assert any(10 < p < 60 for p in calls)

    def test_a_failure_after_the_subfolder_is_made_removes_it(self, tmp_path):
        from nanometa_live.core.export.report_generator import WatchlistInput
        results = _settled_tree(tmp_path / "results")
        base = tmp_path / "exports"
        gen = ReportGenerator(str(results), {})
        with patch.object(gen, "_build_html_report",
                          side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                gen.generate(str(base), include_raw=False,
                             watchlist=WatchlistInput({}, None))
        assert list(base.iterdir()) == []

    def test_other_progress_callback_failures_still_never_fail_the_export(
            self, tmp_path):
        from nanometa_live.core.export.report_generator import WatchlistInput
        results = _settled_tree(tmp_path / "results")

        def broken(_pct, _label):
            raise RuntimeError("ui went away")

        report = ReportGenerator(str(results), {}).generate(
            str(tmp_path / "exports"), include_raw=True,
            watchlist=WatchlistInput({}, None), progress_cb=broken)
        assert report.exists()


class TestDashExportScreensTheLiveManager:
    """The export screens the watchlist the verdict screens at the moment of
    the click: the main-process gate puts the live manager's snapshot into
    the request, and the worker screens that. The tab's own
    ``watchlist-entries-snapshot`` Store is refreshed only by this tab's
    watchlist edits, so an entry changed in another tab or through the
    configuration service left it on the old list (Task 2 review, I1)."""

    _GATE_REFUSAL = "nanometa_live.app.utils.remote_gate.remote_refusal"

    def _app(self):
        from tests.dash_test_utils import make_callback_app
        from nanometa_live.app.tabs.dashboard_tab import (
            register_dashboard_callbacks,
        )
        return make_callback_app(register_dashboard_callbacks)

    def _gate_and_worker(self, app):
        from tests.dash_test_utils import get_callback_fn
        gate = get_callback_fn(app, "export-request.data",
                               input_contains="export-generate-btn")
        worker = get_callback_fn(app, "export-status-message",
                                 input_contains="export-request")
        return gate, worker

    def _live_manager(self, rows=None, error=None):
        mgr = MagicMock()
        mgr._loaded = True
        if error is not None:
            mgr.get_entries_with_toggle_state.side_effect = error
        else:
            mgr.get_entries_with_toggle_state.return_value = rows
        return mgr

    def test_dash_export_screens_the_live_manager_not_the_tab_store(
            self, tmp_path):
        app = self._app()
        spec = next(
            s for k, s in app.callback_map.items()
            if "export-status-message" in k
            and any(i["id"] == "export-request" for i in s["inputs"]))
        assert "watchlist-entries-snapshot" not in [
            st["id"] for st in spec["state"]], (
            "the worker must not screen the tab's Store, which can hold an "
            "older list than the live manager")

        gate, worker = self._gate_and_worker(app)
        live = [{**WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, alert_threshold=1,
            enabled=True).to_dict(), "manager_key": 1392}]
        with patch(self._GATE_REFUSAL, return_value=None), \
                patch(_MGR_PATH, return_value=self._live_manager(live)):
            out = gate(1)
        request = out[2]
        assert out[3] is True

        results = _settled_tree(tmp_path / "results")
        with patch(_MGR_PATH, side_effect=AssertionError(
                "the worker read the process's watchlist manager")):
            status, toast = worker(
                lambda _payload: None, request, str(tmp_path / "out"), False,
                {"results_dir_override": str(results)})
        text = str(status)
        assert "nanometa_report_" in text and "report.html" in text
        assert toast["color"] == "success"
        reports = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
        assert len(reports) == 1
        assert "ACTION REQUIRED" in reports[0].read_text()

    def test_a_snapshot_failure_in_the_gate_reaches_the_report_as_not_screened(
            self, tmp_path):
        app = self._app()
        gate, worker = self._gate_and_worker(app)
        with patch(self._GATE_REFUSAL, return_value=None), patch(
                _MGR_PATH,
                return_value=self._live_manager(error=OSError("disk gone"))):
            request = gate(1)[2]
        assert request is not None and request.get("entries") is None

        results = _settled_tree(tmp_path / "results")
        status, toast = worker(
            lambda _payload: None, request, str(tmp_path / "out"), False,
            {"results_dir_override": str(results)})
        sentence = ("The watchlist could not be loaded (OSError: disk gone); "
                    "this report is not screened.")
        assert sentence in str(status)
        assert sentence in toast["message"] and toast["color"] == "warning"
        (report,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
        html = report.read_text()
        assert "NOT SCREENED" in html and sentence in html

    def test_a_request_without_a_watchlist_is_a_load_error(self):
        from nanometa_live.core.export.report_generator import WatchlistInput
        for request in (None, 1, {}, {"clicks": 1}):
            wl = WatchlistInput.from_request(request)
            assert wl.entries is None and wl.load_error, request


def _unreadable_tree(base):
    """A results tree whose only Kraken2 report holds no report row, past
    the loaders' stability window."""
    import os
    import time as _time
    (base / "kraken2").mkdir(parents=True, exist_ok=True)
    (base / "kraken2" / "barcode01.kraken2.report.txt").write_text(
        "this is not a Kraken2 report\nnor is this line\n")
    back = _time.time() - 60
    for root, _d, files in os.walk(base):
        for f in files:
            os.utime(os.path.join(root, f), (back, back))
    return base


class TestNoReportReadIsNotNoWatchlist:
    """S-I1 of plan 4c's final review: with active watched entries and no
    Kraken2 report read, NOT SCREENED states that no report could be read,
    for every caller (Dash, /v2, the CLI, the run-end report), never that
    no watchlist was active."""

    def test_the_report_states_that_no_report_could_be_read(self, tmp_path):
        from nanometa_live.core.export.report_inputs import NO_REPORT_READ
        results = _unreadable_tree(tmp_path / "results")
        gen = ReportGenerator(str(results), {"analysis_name": "t"})
        report = gen.generate(
            str(tmp_path / "export"), include_raw=False,
            watchlist=WatchlistInput(_anthracis_entries(), None))
        html = report.read_text()
        assert "NOT SCREENED" in html and NO_REPORT_READ in html
        assert "no watchlist was active" not in html
        assert gen.unscreened == ("no_report", NO_REPORT_READ)

    def test_no_active_entry_still_reads_no_watchlist(self, tmp_path):
        results = _unreadable_tree(tmp_path / "results")
        gen = ReportGenerator(str(results), {"analysis_name": "t"})
        report = gen.generate(str(tmp_path / "export"), include_raw=False,
                              watchlist=WatchlistInput({}, None))
        assert "no watchlist was active" in report.read_text()
        assert gen.unscreened == (None, None)

    def test_the_cli_and_the_run_end_report_state_it_too(self, tmp_path):
        """Both call generate() with new_subfolder=False; the note is the
        generator's, so the same sentence reaches their report."""
        from nanometa_live.core.export.report_inputs import NO_REPORT_READ
        results = _unreadable_tree(tmp_path / "results")
        gen = ReportGenerator(str(results), {"analysis_name": "t"})
        report = gen.generate(
            str(results / "report"), include_raw=False, new_subfolder=False,
            watchlist=WatchlistInput(_anthracis_entries(), None))
        assert NO_REPORT_READ in report.read_text()


class TestDashExportStatesWhatTheReportStates:
    """Dash's export toast states the report's NOT SCREENED reason, whatever
    it is (Task 2 minor M2 and S-I1), and refuses the destinations
    ``POST /exports`` refuses (S-M2, S-M4)."""

    _GATE_REFUSAL = TestDashExportScreensTheLiveManager._GATE_REFUSAL
    _app = TestDashExportScreensTheLiveManager._app
    _gate_and_worker = TestDashExportScreensTheLiveManager._gate_and_worker
    _live_manager = TestDashExportScreensTheLiveManager._live_manager

    def _request(self, app, rows):
        gate, _worker = self._gate_and_worker(app)
        with patch(self._GATE_REFUSAL, return_value=None), \
                patch(_MGR_PATH, return_value=self._live_manager(rows)):
            return gate(1)[2]

    def _anthracis_rows(self):
        return [{**WatchlistEntry(
            taxid=1392, name="Bacillus anthracis",
            threat_level=ThreatLevel.CRITICAL, alert_threshold=1,
            enabled=True).to_dict(), "manager_key": 1392}]

    def test_a_failed_screen_is_not_export_complete(self, tmp_path):
        app = self._app()
        _gate, worker = self._gate_and_worker(app)
        request = self._request(app, self._anthracis_rows())
        results = _settled_tree(tmp_path / "results")
        with patch("nanometa_live.core.export.report_generator."
                   "EntryRowResolver", side_effect=RuntimeError("index")):
            status, toast = worker(
                lambda _payload: None, request, str(tmp_path / "out"), False,
                {"results_dir_override": str(results)})
        sentence = ("The watchlist screen failed (RuntimeError: index); "
                    "this report is not screened.")
        assert toast["color"] == "warning", toast
        assert toast["title"] == "Export complete, not screened"
        assert sentence in toast["message"] and sentence in str(status)

    def test_no_report_read_is_not_export_complete(self, tmp_path):
        from nanometa_live.core.export.report_inputs import NO_REPORT_READ
        app = self._app()
        _gate, worker = self._gate_and_worker(app)
        request = self._request(app, self._anthracis_rows())
        results = _unreadable_tree(tmp_path / "results")
        status, toast = worker(
            lambda _payload: None, request, str(tmp_path / "out"), False,
            {"results_dir_override": str(results)})
        assert toast["color"] == "warning", toast
        assert NO_REPORT_READ in toast["message"]
        assert NO_REPORT_READ in str(status)

    def test_a_configuration_service_that_raises_reaches_the_worker(self,
                                                                    tmp_path):
        """Deferred from Task 2: get_config_service()/config() sat outside
        the try, so a raise there made the click do nothing visible."""
        app = self._app()
        gate, worker = self._gate_and_worker(app)
        with patch(self._GATE_REFUSAL, return_value=None), patch(
                "nanometa_live.api.config_service.get_config_service",
                side_effect=RuntimeError("service gone")):
            request = gate(1)[2]
        assert request is not None
        assert request.get("load_error") == "RuntimeError: service gone"
        results = _settled_tree(tmp_path / "results")
        status, toast = worker(
            lambda _payload: None, request, str(tmp_path / "out"), False,
            {"results_dir_override": str(results)})
        assert toast["color"] == "warning"
        assert "RuntimeError: service gone" in toast["message"]

    def test_a_tilde_folder_is_expanded_and_a_relative_one_refused(
            self, tmp_path, monkeypatch):
        """S-M4: as POST /exports, ~ is expanded and a relative folder is
        refused (it would be read from the server's working directory)."""
        from nanometa_live.core.export.destination import FOLDER_RELATIVE
        app = self._app()
        _gate, worker = self._gate_and_worker(app)
        request = self._request(app, [])
        results = _settled_tree(tmp_path / "results")
        config = {"results_dir_override": str(results)}
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.chdir(tmp_path)
        status, toast = worker(lambda _p: None, request, "~/exports", False,
                               config)
        assert toast["color"] == "success", status
        assert list((home / "exports").glob("nanometa_report_*/report.html"))
        assert not (tmp_path / "~").exists()

        status, toast = worker(lambda _p: None, request, "exports/today",
                               False, config)
        assert status.children == FOLDER_RELATIVE.format(text="exports/today")
        assert not (tmp_path / "exports").exists()

    def test_a_folder_inside_a_copied_result_folder_is_refused(self,
                                                               tmp_path):
        """S-M2: Dash refuses <results>/kraken2/out as POST /exports does."""
        app = self._app()
        _gate, worker = self._gate_and_worker(app)
        request = self._request(app, [])
        results = _settled_tree(tmp_path / "results")
        target = results / "kraken2" / "out"
        status, _toast = worker(lambda _p: None, request, str(target), True,
                                {"results_dir_override": str(results)})
        assert "a result folder the export copies" in str(status)
        assert not target.exists()
