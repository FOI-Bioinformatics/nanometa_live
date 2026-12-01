"""
Unit tests for the two previously-untested parser entry points in
core/parsers/blast_validation_parser.py:

- ``ValidationParser.parse_blast_tabular`` — legacy BLAST outfmt-6 parsing,
  including the 12- vs 15-column autodetection and the qseqid-dedup invariant
  that keeps the validated-read count (and hence the hit rate) bounded. This is
  the GUI-side counterpart to the pipeline blastn YAML fix, which dedups hits by
  qseqid so hit_rate stays within [0, 1].
- ``ValidationParser.parse_nanometanf_aggregate_json`` — the current aggregate
  output format, including the combined-method ("both") expansion into separate
  BLAST and minimap2 results, sample/taxid filters, and malformed-input handling.

The well-covered ``parse_validation_json`` path is intentionally left to the
existing test_validation_system.py suite.
"""

import json
import os
import time
from pathlib import Path

import pytest

from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationParser,
    ValidationResult,
    ValidationStatus,
)


@pytest.fixture
def parser(tmp_path):
    # results_dir only drives directory probing; the parse_* methods under test
    # take an explicit filepath, so an empty tmp dir is sufficient.
    return ValidationParser(str(tmp_path))


def _write_blast(path: Path, rows, cols=12):
    """Write BLAST outfmt-6 rows, backdated past the stability window.

    The round-3 mid-write gate skips files younger than the stability
    threshold; a fixture is by definition a settled file.
    """
    assert all(len(r) == cols for r in rows)
    path.write_text("".join("\t".join(str(v) for v in r) + "\n" for r in rows))
    t = time.time() - 120
    os.utime(path, (t, t))


# 12-column outfmt 6: qseqid sseqid pident length mismatch gapopen qstart qend
#                     sstart send evalue bitscore
ROWS_12 = [
    ("read1", "ref1", 98.5, 150, 2, 0, 1, 150, 1, 150, "1e-50", 300),
    ("read1", "ref1", 95.0, 140, 5, 0, 1, 140, 5, 145, "1e-40", 250),  # dup qseqid
    ("read2", "ref1", 92.0, 130, 8, 0, 1, 130, 1, 130, "1e-30", 200),
]


class TestParseBlastTabular:
    def test_dedups_by_qseqid(self, parser, tmp_path):
        # Regression anchor: three HSPs but two unique reads -> validated_reads
        # must be 2, not 3, so hit rate cannot exceed 1.
        f = tmp_path / "barcode01_562.blast.txt"
        _write_blast(f, ROWS_12)
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=4)
        assert result.validated_reads == 2
        assert result.percent_validated == pytest.approx(50.0)

    def test_identity_statistics(self, parser, tmp_path):
        f = tmp_path / "b.blast.txt"
        _write_blast(f, ROWS_12)
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=4)
        assert result.percent_identity_max == pytest.approx(98.5)
        assert result.percent_identity_min == pytest.approx(92.0)
        assert result.percent_identity_mean == pytest.approx((98.5 + 95.0 + 92.0) / 3)
        assert result.alignment_length_mean == pytest.approx((150 + 140 + 130) / 3)

    def test_high_validation_on_thin_support_is_not_confirmed(self, parser, tmp_path):
        """100% of two reads is not a confirmation.

        A confirmation needs read support as well as a percentage: at low n
        the percentage is unstable, and three reads at 99% identity used to
        sort to the top of the tab as CONFIRMED (2026-08-18 audit). The
        result still shows its evidence -- PARTIAL, never NO_DATA.
        """
        f = tmp_path / "b.blast.txt"
        _write_blast(f, ROWS_12)
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=2)
        assert result.percent_validated == pytest.approx(100.0)
        assert result.status == ValidationStatus.PARTIAL

    def test_high_validation_with_ample_reads_is_confirmed(self, parser, tmp_path):
        from nanometa_live.core.parsers.blast_validation_parser import (
            MIN_READS_FOR_CONFIRMED,
        )
        n = MIN_READS_FOR_CONFIRMED + 5
        f = tmp_path / "b2.blast.txt"
        _write_blast(f, [
            (f"read{i}", "NZ_X", 97.0, 150, 1, 0, 1, 150, 10, 160, 1e-50, 900)
            for i in range(n)
        ])
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=n)
        assert result.percent_validated == pytest.approx(100.0)
        assert result.status == ValidationStatus.CONFIRMED

    def test_zero_total_reads_never_claims_full_validation(self, parser, tmp_path):
        """An unknown Kraken2 denominator must not be reported as 100%
        validated: that fallback turned any nonzero hit count into a
        CONFIRMED detection (audit 2026-08-16, finding L3). Hits with an
        unquantified supporting fraction are UNCERTAIN."""
        f = tmp_path / "b.blast.txt"
        _write_blast(f, ROWS_12)
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=0)
        assert result.percent_validated == pytest.approx(0.0)
        assert result.validated_reads == 2
        assert result.status == ValidationStatus.UNCERTAIN
        assert result.status not in (
            ValidationStatus.CONFIRMED, ValidationStatus.PARTIAL
        )

    def test_15_column_format_is_autodetected(self, parser, tmp_path):
        rows15 = [r + (200, 5000, 95) for r in ROWS_12]  # + qlen slen qcovs
        f = tmp_path / "b15.blast.txt"
        _write_blast(f, rows15, cols=15)
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=4)
        # Extra trailing columns must not corrupt the qseqid dedup.
        assert result.validated_reads == 2

    def test_empty_file_is_no_data(self, parser, tmp_path):
        f = tmp_path / "empty.blast.txt"
        f.write_text("")
        result = parser.parse_blast_tabular(f, "barcode01", 562)
        assert result.status == ValidationStatus.NO_DATA
        assert result.validated_reads == 0

    def test_missing_file_is_no_data(self, parser, tmp_path):
        result = parser.parse_blast_tabular(
            tmp_path / "does_not_exist.txt", "barcode01", 562
        )
        assert result.status == ValidationStatus.NO_DATA


class TestCacheFingerprintTracksAggregate:
    """The cache fingerprint must advance when the authoritative aggregate JSON
    (validation/validation_results.json) is rewritten -- it sits one level above
    validation_dir (validation/blast), so a naive iterdir misses it and the
    realtime Validation tab would serve stale results."""

    def test_aggregate_rewrite_advances_fingerprint(self, tmp_path):
        import os
        from nanometa_live.core.parsers.blast_validation_parser import ValidationParser
        vdir = tmp_path / "validation" / "blast"
        vdir.mkdir(parents=True)
        (vdir / "barcode01_taxid562.blast.tsv").write_text("x\n")
        agg = tmp_path / "validation" / "validation_results.json"
        agg.write_text("{}")
        old = time.time() - 100
        os.utime(vdir, (old, old))
        os.utime(vdir / "barcode01_taxid562.blast.tsv", (old, old))
        os.utime(agg, (old, old))

        parser = ValidationParser(str(tmp_path))
        assert parser.validation_dir.name == "blast"
        fp1 = parser._validation_dir_fingerprint()

        # Rewrite only the aggregate, one level above validation_dir.
        newer = time.time()
        agg.write_text('{"results": {}}')
        os.utime(agg, (newer, newer))
        fp2 = parser._validation_dir_fingerprint()
        assert fp2 > fp1


class TestDetermineStatusBoundaries:
    """Exact-threshold behaviour of ValidationResult.determine_status().

    Authoritative rule (blast_validation_parser.py): CONFIRMED iff
    percent_validated >= 80 AND percent_identity_mean >= 90; PARTIAL iff
    percent_validated >= 50; LOW_CONFIDENCE iff > 0 OR (validated_reads == 0 but
    total_reads > 0, i.e. examined-and-negative); NO_DATA only when nothing was
    examined; FAILED on errors. Boundaries are inclusive on the >= side.
    """

    @pytest.mark.parametrize("pv,ident,expected", [
        (80.0, 90.0, ValidationStatus.CONFIRMED),     # both exactly on boundary
        (100.0, 90.0, ValidationStatus.CONFIRMED),
        (80.0, 89.9, ValidationStatus.PARTIAL),       # identity just below floor
        (79.9, 99.0, ValidationStatus.PARTIAL),       # validated just below 80
        (50.0, 99.0, ValidationStatus.PARTIAL),       # 50 boundary inclusive
        (49.9, 99.0, ValidationStatus.LOW_CONFIDENCE),
        # Examined (reads exist) but nothing validated -> low, NOT no_data.
        (0.0, 99.0, ValidationStatus.LOW_CONFIDENCE),
    ])
    def test_threshold_boundaries(self, pv, ident, expected):
        # validated/total kept > 0 so the (0,0) early NO_DATA branch is not hit
        # for the non-zero cases; for the pv==0 case validated_reads stays 0.
        validated = 0 if pv == 0.0 else 10
        r = ValidationResult(
            sample_id="s", taxid=1, total_reads=100,
            validated_reads=validated, percent_validated=pv,
            percent_identity_mean=ident, validation_method="blast",
        )
        assert r.determine_status() == expected

    def test_examined_zero_hits_is_low_not_no_data(self):
        # A watchlist organism Kraken classified but BLAST/minimap2 confirmed
        # none must read as "checked, not confirmed", distinct from "not run".
        r = ValidationResult(
            sample_id="s", taxid=1, total_reads=120, validated_reads=0,
            percent_validated=0.0, validation_method="blast",
        )
        assert r.determine_status() == ValidationStatus.LOW_CONFIDENCE

    def test_errors_force_failed_even_with_high_metrics(self):
        r = ValidationResult(
            sample_id="s", taxid=1, total_reads=100, validated_reads=100,
            percent_validated=100.0, percent_identity_mean=99.0,
            validation_method="blast",
        )
        r.errors.append("boom")
        assert r.determine_status() == ValidationStatus.FAILED

    def test_zero_reads_and_zero_total_is_no_data(self):
        r = ValidationResult(sample_id="s", taxid=1, total_reads=0,
                             validated_reads=0, validation_method="blast")
        assert r.determine_status() == ValidationStatus.NO_DATA


def _aggregate(results, timestamp="2026-05-30T00:00:00", method="blast"):
    return {"timestamp": timestamp, "validation_method": method, "results": results}


class TestParseNanometanfAggregateJson:
    def test_single_blast_entry(self, parser, tmp_path):
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "kraken_reads": 100,
                    "blast_hits": 90,
                    "hit_rate": 0.9,
                    "avg_identity": 97.0,
                }
            }
        })))
        results = parser.parse_nanometanf_aggregate_json(f)
        assert len(results) == 1
        r = results[0]
        assert r.sample_id == "barcode01"
        assert r.taxid == 562
        assert r.species == "Escherichia coli"
        assert r.validated_reads == 90
        assert r.percent_validated == pytest.approx(90.0)
        assert r.status == ValidationStatus.CONFIRMED

    def test_null_numeric_fields_do_not_drop_the_file(self, parser, tmp_path):
        # A JSON null on a numeric field must not make None<=1.0 / float(None)
        # raise and silently empty the whole aggregate (and the Validation tab).
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "kraken_reads": 100,
                    "blast_hits": None,
                    "hit_rate": None,
                    "avg_identity": None,
                    "avg_coverage": None,
                    "avg_mapq": None,
                }
            }
        })))
        results = parser.parse_nanometanf_aggregate_json(f)
        assert len(results) == 1
        r = results[0]
        assert r.validated_reads == 0
        assert r.percent_validated == 0.0
        assert r.percent_identity_mean == 0.0

    def test_hit_rate_above_100_is_clamped(self, parser, tmp_path):
        # A pre-multiplied hit_rate that overshoots 100 (the >1.0 passthrough
        # branch) must be clamped so the UI never shows e.g. 130%.
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {"562": {"species": "E. coli", "kraken_reads": 10,
                                  "blast_hits": 13, "hit_rate": 130.0,
                                  "avg_identity": 98.0}}})))
        r = parser.parse_nanometanf_aggregate_json(f)[0]
        assert r.percent_validated == 100.0

    def test_both_method_expands_to_two_results(self, parser, tmp_path):
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "kraken_reads": 100,
                    "blast_hits": 80,
                    "hit_rate": 0.8,
                    "avg_identity": 96.0,
                    "minimap2_mapped": 85,
                    "minimap2_hit_rate": 0.85,
                    "minimap2_identity": 98.0,
                }
            }
        }, method="both")))
        results = parser.parse_nanometanf_aggregate_json(f)
        # The primary result keeps the entry/default method ("both"); the
        # presence of minimap2 fields appends a second, minimap2-tagged result.
        assert len(results) == 2
        methods = sorted(r.validation_method for r in results)
        assert methods == ["both", "minimap2"]
        mm2 = next(r for r in results if r.validation_method == "minimap2")
        assert mm2.validated_reads == 85
        assert mm2.percent_validated == pytest.approx(85.0)

    def test_sample_filter(self, parser, tmp_path):
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {"562": {"kraken_reads": 10, "blast_hits": 5, "hit_rate": 0.5}},
            "barcode02": {"562": {"kraken_reads": 10, "blast_hits": 5, "hit_rate": 0.5}},
        })))
        results = parser.parse_nanometanf_aggregate_json(f, sample="barcode02")
        assert len(results) == 1
        assert results[0].sample_id == "barcode02"

    def test_taxid_filter(self, parser, tmp_path):
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {"kraken_reads": 10, "blast_hits": 5, "hit_rate": 0.5},
                "1280": {"kraken_reads": 10, "blast_hits": 5, "hit_rate": 0.5},
            },
        })))
        results = parser.parse_nanometanf_aggregate_json(f, taxid=1280)
        assert len(results) == 1
        assert results[0].taxid == 1280

    def test_empty_results_yields_empty_list(self, parser, tmp_path):
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({})))
        assert parser.parse_nanometanf_aggregate_json(f) == []

    def test_missing_file_yields_empty_list(self, parser, tmp_path):
        assert parser.parse_nanometanf_aggregate_json(tmp_path / "nope.json") == []

    def test_malformed_json_yields_empty_list(self, parser, tmp_path):
        f = tmp_path / "bad.json"
        f.write_text("{not valid json")
        assert parser.parse_nanometanf_aggregate_json(f) == []

    def test_both_method_without_minimap2_fields_does_not_expand(self, parser, tmp_path):
        # A "both"-declared run can have an entry where minimap2 produced nothing
        # for this taxid (no ``minimap2_mapped`` key). The parser must NOT
        # synthesise a phantom minimap2 result from absent fields.
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "kraken_reads": 100,
                    "blast_hits": 90,
                    "hit_rate": 0.9,
                    "avg_identity": 97.0,
                }
            }
        }, method="both")))
        results = parser.parse_nanometanf_aggregate_json(f)
        assert len(results) == 1
        assert results[0].validation_method == "both"

    def test_minimap2_mapped_zero_still_expands(self, parser, tmp_path):
        # ``minimap2_mapped: 0`` is a real (mapped-nothing) outcome, distinct from
        # an absent key — it must expand to a result, not be silently dropped.
        # Reads existed (kraken_reads=100) but none mapped, so the status is
        # LOW_CONFIDENCE (examined-and-negative), not NO_DATA.
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "kraken_reads": 100, "blast_hits": 90, "hit_rate": 0.9,
                    "avg_identity": 97.0, "minimap2_mapped": 0,
                    "minimap2_hit_rate": 0.0, "minimap2_identity": 0.0,
                }
            }
        }, method="both")))
        results = parser.parse_nanometanf_aggregate_json(f)
        assert len(results) == 2
        mm2 = next(r for r in results if r.validation_method == "minimap2")
        assert mm2.validated_reads == 0
        assert mm2.status == ValidationStatus.LOW_CONFIDENCE

    def test_mixed_methods_across_taxids_split_correctly(self, parser, tmp_path):
        # One taxid is "both" (-> 2 results), another is blast-only (-> 1). Total 3.
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "kraken_reads": 100, "blast_hits": 90, "hit_rate": 0.9,
                    "avg_identity": 97.0, "minimap2_mapped": 88,
                    "minimap2_hit_rate": 0.88, "minimap2_identity": 98.0,
                },
                "1280": {
                    "kraken_reads": 100, "blast_hits": 70, "hit_rate": 0.7,
                    "avg_identity": 95.0,
                },
            }
        }, method="both")))
        results = parser.parse_nanometanf_aggregate_json(f)
        assert len(results) == 3
        by_taxid = {}
        for r in results:
            by_taxid.setdefault(r.taxid, []).append(r.validation_method)
        assert sorted(by_taxid[562]) == ["both", "minimap2"]
        assert by_taxid[1280] == ["both"]   # blast-only entry, method defaults to run method

    def test_taxid_filter_keeps_both_expansion(self, parser, tmp_path):
        # Filtering to the "both" taxid must still yield both expanded results.
        f = tmp_path / "validation_results.json"
        f.write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "kraken_reads": 100, "blast_hits": 90, "hit_rate": 0.9,
                    "avg_identity": 97.0, "minimap2_mapped": 88,
                    "minimap2_hit_rate": 0.88, "minimap2_identity": 98.0,
                },
                "1280": {"kraken_reads": 100, "blast_hits": 70, "hit_rate": 0.7},
            }
        }, method="both")))
        results = parser.parse_nanometanf_aggregate_json(f, taxid=562)
        assert len(results) == 2
        assert {r.taxid for r in results} == {562}


# --------------------------------------------------------------------------- #
# Bug-hunt: robust column detection + percent_validated clamp
# --------------------------------------------------------------------------- #

class TestBlastColumnRobustness:
    def test_leading_blank_line_does_not_shift_columns(self, parser, tmp_path):
        f = tmp_path / "b.blast.txt"
        row = ['r1', 'ref', '99.0', '150', '1', '0', '1', '150', '1', '150',
               '1e-50', '300', '150', '1000', '90']  # 15 columns
        f.write_text("\n" + "\t".join(row) + "\n")    # leading blank line
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=1)
        import pytest as _pt
        assert result.percent_identity_mean == _pt.approx(99.0)

    def test_percent_validated_clamped_to_100(self, parser, tmp_path):
        f = tmp_path / "b.blast.txt"
        rows = [[f'q{i}', 'ref', '99.0', '150', '1', '0', '1', '150', '1',
                 '150', '1e-50', '300'] for i in range(5)]  # 5 unique qseqid
        f.write_text("".join("\t".join(r) + "\n" for r in rows))
        result = parser.parse_blast_tabular(f, "barcode01", 562, total_reads=2)
        assert result.percent_validated <= 100.0


# 15-column nanometanf outfmt: ROWS_12 fields + qlen slen qcovs
ROWS_15 = [r + (200, 5000, 95) for r in ROWS_12]


class TestAggregateWinsHidesBlast:
    """Regression for the reported symptom: operators see the Coverage
    (minimap2) sub-tab populated but the BLAST sub-tab empty.

    ``get_validation_results`` returns the aggregate ``validation_results.json``
    as soon as it parses to a non-empty list, regardless of whether that list
    contains any *blast*-method entries (blast_validation_parser.py:613). The
    per-(sample, taxid) ``blast/*.blast.tsv`` scan lives only in the fallback
    branch *after* that short-circuit, so an on-disk blast.tsv is never read
    when the aggregate JSON is minimap2-only -- which nanometanf can legitimately
    emit (the aggregator keys entries by stats-file glob; a (sample, taxid) whose
    blast stats did not reach the aggregator's work dir, or a realtime cumulative
    join that dropped the blast key, yields a minimap2-only entry while the
    blast.tsv still lands on disk).

    These tests encode the desired behaviour and FAIL on the current
    short-circuit; they turn green once the loader also scans blast.tsv and
    merges by (sample, taxid, method) instead of returning the aggregate whole.
    This mirrors the unconditional minimap2 individual-file fallback that already
    keeps the Coverage sub-tab live mid-run.
    """

    def _build_results_dir(self, root: Path) -> None:
        """A results dir with a minimap2-ONLY aggregate JSON plus a real
        blast.tsv on disk for a different taxid (562) that the aggregate omits.
        """
        vdir = root / "validation"
        (vdir / "blast").mkdir(parents=True)
        (vdir / "minimap2").mkdir(parents=True)
        # Aggregate JSON: only minimap2, only taxid 1280. No blast anywhere.
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode01": {
                "1280": {
                    "species": "Staphylococcus aureus",
                    "validation_method": "minimap2",
                    "kraken_reads": 500,
                    "mapped_reads": 480,
                    "hit_rate": 0.96,
                    "avg_mapq": 55.0,
                    "ref_name": "NC_007795.1",
                    "ref_length": 2821361,
                },
            }
        }, method="minimap2")))
        # Real BLAST result on disk for taxid 562 (E. coli) -- never in the JSON.
        _write_blast(vdir / "blast" / "barcode01_taxid562.blast.tsv",
                     ROWS_15, cols=15)

    def test_on_disk_blast_surfaces_despite_minimap2_only_aggregate(self, tmp_path):
        self._build_results_dir(tmp_path)
        parser = ValidationParser(str(tmp_path))
        results = parser.get_validation_results()

        methods = {r.validation_method for r in results}
        # The bug: only the minimap2 aggregate entry comes back.
        assert any(m != "minimap2" for m in methods), (
            "BLAST results on disk were hidden by the minimap2-only aggregate "
            f"short-circuit; got methods={methods}"
        )

    def test_on_disk_blast_taxid_is_present(self, tmp_path):
        self._build_results_dir(tmp_path)
        parser = ValidationParser(str(tmp_path))
        taxids = {r.taxid for r in parser.get_validation_results()}
        assert 562 in taxids, (
            "the BLAST-validated taxid 562 (blast.tsv on disk) never reached the "
            f"GUI; got taxids={taxids}"
        )

    def test_partial_aggregate_surfaces_extra_on_disk_blast(self, tmp_path):
        # Aggregate carries blast for taxid 1280 only; blast.tsv on disk for both
        # 1280 (already covered) and 562 (omitted). Expect: 1280 from the
        # aggregate (not re-parsed/duplicated) and 562 from disk.
        vdir = tmp_path / "validation"
        (vdir / "blast").mkdir(parents=True)
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode01": {
                "1280": {
                    "species": "Staphylococcus aureus",
                    "kraken_reads": 500, "blast_hits": 480, "hit_rate": 0.96,
                    "avg_identity": 99.0,
                },
            }
        })))
        _write_blast(vdir / "blast" / "barcode01_taxid1280.blast.tsv", ROWS_15, cols=15)
        _write_blast(vdir / "blast" / "barcode01_taxid562.blast.tsv", ROWS_15, cols=15)

        results = ValidationParser(str(tmp_path)).get_validation_results()
        by_taxid = {}
        for r in results:
            by_taxid.setdefault(r.taxid, []).append(r)
        assert set(by_taxid) == {562, 1280}
        # 1280 came from the aggregate exactly once (disk copy deduped away).
        assert len(by_taxid[1280]) == 1
        assert by_taxid[1280][0].validated_reads == 480   # aggregate value, not the tsv's
        # 562 surfaced from disk.
        assert len(by_taxid[562]) == 1

    def test_complete_aggregate_not_duplicated_by_disk_scan(self, tmp_path):
        # A complete both-method aggregate plus the matching blast.tsv on disk
        # must NOT double-count: the always-on disk scan dedups against the
        # aggregate's (sample, taxid, method) keys.
        vdir = tmp_path / "validation"
        (vdir / "blast").mkdir(parents=True)
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "kraken_reads": 100, "blast_hits": 90, "hit_rate": 0.9,
                    "avg_identity": 97.0, "minimap2_mapped": 88,
                    "minimap2_hit_rate": 0.88, "minimap2_identity": 98.0,
                }
            }
        }, method="both")))
        _write_blast(vdir / "blast" / "barcode01_taxid562.blast.tsv", ROWS_15, cols=15)

        results = ValidationParser(str(tmp_path)).get_validation_results()
        # Exactly the two aggregate results (both + minimap2); no third from disk.
        assert len(results) == 2
        assert sorted(r.validation_method for r in results) == ["both", "minimap2"]

    def test_disk_blast_inherits_species_from_aggregate_minimap2(self, tmp_path):
        # The blast.tsv carries only a taxid (parse_blast_tabular has no species),
        # so a BLAST result surfaced from disk would render with a blank name.
        # When the aggregate has a minimap2 entry for the SAME taxid, the disk
        # blast result must inherit that species name.
        vdir = tmp_path / "validation"
        (vdir / "blast").mkdir(parents=True)
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode05": {
                "263": {
                    "species": "Francisella tularensis",
                    "validation_method": "minimap2",
                    "kraken_reads": 3800, "mapped_reads": 3650, "hit_rate": 0.96,
                    "avg_mapq": 55.0,
                },
            }
        }, method="minimap2")))
        _write_blast(vdir / "blast" / "barcode05_taxid263.blast.tsv", ROWS_15, cols=15)

        results = ValidationParser(str(tmp_path)).get_validation_results()
        blast = next(r for r in results if r.validation_method != "minimap2"
                     and r.taxid == 263)
        assert blast.species == "Francisella tularensis"


class TestDiskFallbackDenominator:
    """The disk-fallback blast.tsv scan must not fabricate a 100% validation.

    The fallback parsed ``blast.tsv`` with no ``total_reads``, and the
    zero-total branch reported any nonzero hit count as 100% validated --
    so 2-3 stray hits against thousands of Kraken2-assigned reads rendered
    CONFIRMED and sorted to the top of the Validation tab. The denominator
    is backfilled from a sibling result for the same (sample, taxid) --
    typically the aggregate's minimap2 entry, whose ``total_reads`` carries
    ``kraken_reads`` -- and when no sibling knows it, the result is
    UNCERTAIN, never CONFIRMED. Audit 2026-08-16, finding L3.
    """

    def _build(self, root: Path, kraken_reads: int = 5000) -> None:
        vdir = root / "validation"
        (vdir / "blast").mkdir(parents=True)
        (vdir / "minimap2").mkdir(parents=True)
        # Aggregate knows the pair only via minimap2, with the Kraken2 total.
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode05": {
                "263": {
                    "species": "Francisella tularensis",
                    "validation_method": "minimap2",
                    "kraken_reads": kraken_reads,
                    "mapped_reads": 10,
                    "hit_rate": 0.002,
                    "avg_mapq": 50.0,
                },
            }
        }, method="minimap2")))
        # 3 HSPs / 2 unique reads on disk, identity mean >= 90.
        _write_blast(vdir / "blast" / "barcode05_taxid263.blast.tsv",
                     ROWS_15, cols=15)

    def test_total_reads_backfilled_from_sibling_entry(self, tmp_path):
        self._build(tmp_path)
        results = ValidationParser(str(tmp_path)).get_validation_results()
        blast = [
            r for r in results
            if r.taxid == 263 and r.validation_method != "minimap2"
        ]
        assert blast, "on-disk blast.tsv did not surface"
        r = blast[0]
        assert r.total_reads == 5000, (
            "the Kraken2 denominator from the sibling aggregate entry was "
            "not backfilled; percent_validated is unquantified"
        )
        assert r.percent_validated < 1.0
        assert r.status not in (
            ValidationStatus.CONFIRMED, ValidationStatus.PARTIAL
        ), (
            f"2 unique hits out of 5000 assigned reads reported as {r.status}"
        )

    def test_no_sibling_denominator_is_uncertain_not_confirmed(self, tmp_path):
        vdir = tmp_path / "validation"
        (vdir / "blast").mkdir(parents=True)
        _write_blast(vdir / "blast" / "barcode05_taxid263.blast.tsv",
                     ROWS_15, cols=15)
        results = ValidationParser(str(tmp_path)).get_validation_results()
        assert len(results) == 1
        assert results[0].status == ValidationStatus.UNCERTAIN


class TestFingerprintTracksMethodDirRewrites:
    """In-place rewrites of per-pair method files must advance the cache
    fingerprint.

    The fingerprint stats only validation_dir's immediate entries plus the
    aggregate JSON. In a minimap2-only layout validation_dir resolves to
    ``validation/`` and an in-place rewrite of ``minimap2/x_stats.json``
    (what the realtime cumulative aggregator does every batch) changes no
    directory mtime -- and with the aggregate now written once at end of
    session (nanometanf N6), nothing else advanced the fingerprint, so the
    Validation tab served stale cached results for the whole run.
    """

    def test_minimap2_stats_rewrite_advances_fingerprint(self, tmp_path):
        import os

        vdir = tmp_path / "validation" / "minimap2"
        vdir.mkdir(parents=True)
        stats = vdir / "barcode01_taxid263.minimap2_stats.json"
        stats.write_text('{"mapped_reads": 1}')
        old = time.time() - 100
        for p in (tmp_path / "validation", vdir, stats):
            os.utime(p, (old, old))

        parser = ValidationParser(str(tmp_path))
        fp1 = parser._validation_dir_fingerprint()

        # Rewrite the stats file IN PLACE; the containing dir mtime is
        # pinned back so only the file itself is newer.
        newer = time.time()
        stats.write_text('{"mapped_reads": 5}')
        os.utime(stats, (newer, newer))
        os.utime(vdir, (old, old))
        os.utime(tmp_path / "validation", (old, old))

        fp2 = parser._validation_dir_fingerprint()
        assert fp2 is not None and fp1 is not None
        assert fp2 > fp1, (
            "an in-place per-pair rewrite did not advance the fingerprint; "
            "the Validation tab serves stale cached results"
        )

    def test_blast_tsv_rewrite_advances_fingerprint_from_parent_dir(self, tmp_path):
        import os

        blast = tmp_path / "validation" / "blast"
        mm2 = tmp_path / "validation" / "minimap2"
        blast.mkdir(parents=True)
        mm2.mkdir(parents=True)
        tsv = mm2 / "barcode01_taxid263.minimap2_stats.json"
        tsv.write_text('{"mapped_reads": 1}')
        old = time.time() - 100
        for p in (tmp_path / "validation", blast, mm2, tsv):
            os.utime(p, (old, old))

        # validation_dir resolves to validation/blast here; the minimap2
        # sibling must still be covered.
        parser = ValidationParser(str(tmp_path))
        assert parser.validation_dir.name == "blast"
        fp1 = parser._validation_dir_fingerprint()

        newer = time.time()
        tsv.write_text('{"mapped_reads": 9}')
        os.utime(tsv, (newer, newer))
        os.utime(mm2, (old, old))

        fp2 = parser._validation_dir_fingerprint()
        assert fp2 > fp1


class TestSupersedeMatchesByMethodClass:
    """An on-demand re-check must replace a pipeline "both" entry in place.

    _supersede keyed on the raw validation_method string, so a pipeline
    aggregate entry stored as "both" and the operator's on-demand re-check
    (method "blast") never matched -- the stale result sat beside the fresh
    one. Audit 2026-08-16, finding L26.
    """

    def test_on_demand_blast_replaces_pipeline_both_entry(self, tmp_path):
        vdir = tmp_path / "validation"
        vdir.mkdir(parents=True)
        # Pipeline aggregate: one "both" entry for (barcode01, 562).
        (vdir / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "validation_method": "both",
                    "kraken_reads": 100, "blast_hits": 10, "hit_rate": 0.1,
                    "avg_identity": 91.0,
                },
            }
        }, method="both")))
        # On-demand re-check for the same pair, method blast, better outcome.
        od = tmp_path / "on_demand_validation"
        od.mkdir()
        (od / "validation_results.json").write_text(json.dumps(_aggregate({
            "barcode01": {
                "562": {
                    "species": "Escherichia coli",
                    "validation_method": "blast",
                    "kraken_reads": 100, "blast_hits": 95, "hit_rate": 0.95,
                    "avg_identity": 99.0,
                },
            }
        })))

        results = ValidationParser(str(tmp_path)).get_validation_results()
        blast_class = [
            r for r in results
            if r.taxid == 562 and r.validation_method != "minimap2"
        ]
        assert len(blast_class) == 1, (
            "the stale pipeline entry sat beside the on-demand re-check "
            f"instead of being replaced: {[(r.validation_method, r.validated_reads) for r in blast_class]}"
        )
        assert blast_class[0].validated_reads == 95


class TestUnstableBlastTsvIsSkipped:
    """A blast.tsv still being written must not be parsed (round 3).

    A mid-write read undercounts qseqids, so validated_reads drops and a
    CONFIRMED organism transiently flips to UNCERTAIN on a live run. The
    kraken/QC loaders already gate on _is_file_stable; the blast disk
    scan did not. An unstable file is skipped for the poll -- the pair
    simply appears one tick later, which is invisible; a downgrade is not.
    """

    def _tsv(self, tmp_path, age_seconds):
        vdir = tmp_path / "validation" / "blast"
        vdir.mkdir(parents=True)
        f = vdir / "barcode01_taxid562.blast.tsv"
        _write_blast(f, ROWS_12)
        t = time.time() - age_seconds
        os.utime(f, (t, t))
        return f

    def test_fresh_file_is_skipped_for_the_poll(self, tmp_path):
        self._tsv(tmp_path, age_seconds=0)
        p = ValidationParser(str(tmp_path))
        results = p.get_validation_results()
        assert not [r for r in results
                    if r.validation_method == "blast"], (
            "a file younger than the stability window was parsed mid-write"
        )

    def test_settled_file_is_parsed(self, tmp_path):
        self._tsv(tmp_path, age_seconds=120)
        p = ValidationParser(str(tmp_path))
        results = p.get_validation_results()
        assert [r for r in results if r.validation_method == "blast"]


class TestUnstableSkipIsNotCached:
    """A skip inside the stability window must not freeze the result cache.

    Audit 2026-11-06, finding 10: the parser cached the result list under a
    directory fingerprint that already included the skipped file's mtime.
    The file then aged past the window -- which changes no mtime -- and
    every later read answered from the cache without it, so a BLAST pair
    caught mid-rewrite in a real-time run disappeared until another file
    changed. The kraken loaders mark such a poll transient; the parser now
    does the same (``StabilitySkips``).
    """

    def _pair(self, tmp_path, sample, age_seconds):
        vdir = tmp_path / "validation" / "blast"
        vdir.mkdir(parents=True, exist_ok=True)
        f = vdir / f"{sample}_taxid562.blast.tsv"
        _write_blast(f, ROWS_12)
        t = time.time() - age_seconds
        os.utime(f, (t, t))

    @staticmethod
    def _let_window_pass(monkeypatch, seconds=5.0):
        # Advance the clock the stability check reads; no mtime changes,
        # exactly as on a live run.
        from nanometa_live.core.utils import loader_utils
        real = time.time
        monkeypatch.setattr(loader_utils.time, "time", lambda: real() + seconds)

    def test_skipped_pair_appears_once_stable(self, tmp_path, monkeypatch):
        self._pair(tmp_path, "barcode01", age_seconds=120)
        self._pair(tmp_path, "barcode02", age_seconds=0)   # just landed
        p = ValidationParser(str(tmp_path))
        first = sorted(r.sample_id for r in p.get_validation_results())
        assert first == ["barcode01"], "precondition: the young file is skipped"

        self._let_window_pass(monkeypatch)
        second = sorted(r.sample_id for r in p.get_validation_results())
        assert second == ["barcode01", "barcode02"], (
            "the reduced result was cached under a fingerprint that already "
            "included the skipped file, so the pair never appeared"
        )

    def test_settled_tree_is_still_cached(self, tmp_path):
        self._pair(tmp_path, "barcode01", age_seconds=120)
        self._pair(tmp_path, "barcode02", age_seconds=120)
        p = ValidationParser(str(tmp_path))
        p.get_validation_results()
        assert p._results_cache is not None, "a result with no skip must be cached"


class TestLayoutIsReprobedPerRead:
    """The parser must not pin the validation layout at construction.

    Audit 2026-11-06, finding 7: with ``validation_method: both`` minimap2
    finishes first, so the shared parser was built while only
    ``validation/minimap2/`` existed and pinned ``validation/``. Every later
    ``blast.tsv`` landed in ``validation/blast/``, which its glob never
    looked at, and the BLAST sub-tab stayed empty for the process lifetime
    while a fresh parser found the result (``audit_loaders/t_valdir.py``).
    """

    def test_singleton_sees_blast_dir_that_appears_later(self, tmp_path):
        from nanometa_live.core.parsers.blast_validation_parser import (
            get_validation_parser, reset_validation_parsers,
        )
        reset_validation_parsers()
        (tmp_path / "validation" / "minimap2").mkdir(parents=True)
        p = get_validation_parser(str(tmp_path))
        assert p.validation_dir == tmp_path / "validation", "precondition"
        assert p.get_validation_results() == []

        blast = tmp_path / "validation" / "blast"
        blast.mkdir()
        _write_blast(blast / "barcode01_taxid562.blast.tsv", ROWS_12)
        p2 = get_validation_parser(str(tmp_path))
        assert p2 is p, "the singleton is reused, so it must re-probe itself"
        got = [(r.sample_id, r.taxid, r.validation_method)
               for r in p2.get_validation_results()]
        assert got == [("barcode01", 562, "blast")]
        assert p2.validation_dir == blast
        reset_validation_parsers()

    def test_validation_blast_is_globbed_even_when_a_legacy_dir_wins(self, tmp_path):
        # A legacy top-level blast_validation/ resolves first; nanometanf's
        # own publish location must still be scanned.
        (tmp_path / "blast_validation").mkdir()
        blast = tmp_path / "validation" / "blast"
        blast.mkdir(parents=True)
        _write_blast(blast / "barcode01_taxid562.blast.tsv", ROWS_12)
        p = ValidationParser(str(tmp_path))
        assert p.validation_dir == tmp_path / "blast_validation"
        got = [(r.sample_id, r.taxid) for r in p.get_validation_results()]
        assert got == [("barcode01", 562)]


class TestFingerprintSeesAddedAndRemovedFiles:
    """A per-pair file added or removed is read on the next call, whatever
    its mtime (plan 3f Task 9b).

    The fingerprint was the newest mtime of the files and of some folders.
    A file added with an mtime older than that maximum (a copy or move that
    keeps the mtime; nanometanf tasks finishing out of order when Nextflow
    publishes by symlink, so ``stat`` follows the link to the work file)
    left it unchanged, and the cache served the previous result list until
    another file changed: the new (sample, taxid) result stayed invisible.
    ``validation/minimap2``'s own mtime was not part of it, so a coverage
    result added there was missed on any filesystem; a BLAST result was
    missed where the folder's mtime does not record the addition (folder
    timestamps of 1 s or 2 s, an addition in the same tick as the last
    read), which the tests reproduce by setting the folders' mtimes back.
    """

    @staticmethod
    def _stats(path, sample, taxid, total):
        path.write_text(json.dumps({
            "sample_id": sample, "taxid": taxid, "species": f"species {taxid}",
            "total_reads": total, "mapped_reads": total - 10,
            "hit_rate": round((total - 10) / total, 4), "avg_identity": 97.0,
            "avg_coverage": 0.8, "avg_mapq": 50.0, "ref_name": "ref"}))

    #: One clock reading per test, so two paths aged by the same amount
    #: carry the same mtime.
    _now = None

    def _age(self, path, seconds):
        if self._now is None:
            self._now = time.time()
        t = self._now - seconds
        os.utime(path, (t, t))

    @staticmethod
    def _pairs(parser):
        return sorted((r.sample_id, r.taxid, r.validation_method)
                      for r in parser.get_validation_results())

    @pytest.fixture(autouse=True)
    def _no_epoch(self, monkeypatch):
        from nanometa_live.core.utils import loader_utils
        monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)

    def _tree(self, tmp_path):
        blast = tmp_path / "validation" / "blast"
        mm2 = tmp_path / "validation" / "minimap2"
        blast.mkdir(parents=True)
        mm2.mkdir(parents=True)
        _write_blast(blast / "barcode01_taxid562.blast.tsv", ROWS_12)
        self._age(blast / "barcode01_taxid562.blast.tsv", 100)
        self._stats(mm2 / "barcode01_taxid562.minimap2_stats.json", "barcode01", 562, 500)
        self._age(mm2 / "barcode01_taxid562.minimap2_stats.json", 100)
        for folder in (blast, mm2, blast.parent):
            self._age(folder, 100)
        return blast, mm2

    def test_a_minimap2_file_added_with_an_older_mtime_is_read(self, tmp_path):
        _blast, mm2 = self._tree(tmp_path)
        p = ValidationParser(str(tmp_path))
        assert self._pairs(p) == [("barcode01", 562, "blast"), ("barcode01", 562, "minimap2")]
        added = mm2 / "barcode02_taxid263.minimap2_stats.json"
        self._stats(added, "barcode02", 263, 400)
        self._age(added, 300)  # older than every file of the tree
        assert ("barcode02", 263, "minimap2") in self._pairs(p)

    def test_a_blast_file_added_with_an_older_mtime_is_read(self, tmp_path):
        blast, _mm2 = self._tree(tmp_path)
        p = ValidationParser(str(tmp_path))
        assert p.validation_dir == blast
        assert ("barcode02", 263, "blast") not in self._pairs(p)
        added = blast / "barcode02_taxid263.blast.tsv"
        _write_blast(added, ROWS_12)
        self._age(added, 300)
        for folder in (blast, blast.parent):
            self._age(folder, 100)  # the folders' mtimes do not record it
        assert ("barcode02", 263, "blast") in self._pairs(p)

    def test_a_removed_file_is_noticed(self, tmp_path):
        _blast, mm2 = self._tree(tmp_path)
        gone = mm2 / "barcode02_taxid263.minimap2_stats.json"
        self._stats(gone, "barcode02", 263, 400)
        self._age(gone, 300)
        p = ValidationParser(str(tmp_path))
        assert ("barcode02", 263, "minimap2") in self._pairs(p)
        gone.unlink()
        assert ("barcode02", 263, "minimap2") not in self._pairs(p)

    def test_an_on_demand_result_added_with_an_older_mtime_is_read(self, tmp_path):
        """on_demand_validation/ supersedes the pipeline's result in
        ``get_validation_results`` and was not part of the fingerprint at
        all, so an on-demand re-check never reached a cached parser."""
        self._tree(tmp_path)
        p = ValidationParser(str(tmp_path))
        before = {(r.sample_id, r.taxid, r.validation_method): r.validated_reads
                  for r in p.get_validation_results()}
        od = tmp_path / "on_demand_validation"
        od.mkdir()
        rec = od / "barcode01_562_validation.json"
        rec.write_text(json.dumps({
            "sample_id": "barcode01", "taxid": 562, "species": "Escherichia coli",
            "validation_method": "blast", "total_reads": 100, "validated_reads": 77,
            "percent_validated": 77.0, "percent_identity_mean": 98.0}))
        self._age(rec, 300)
        self._age(od, 300)
        after = {(r.sample_id, r.taxid, r.validation_method): r.validated_reads
                 for r in p.get_validation_results()}
        assert before[("barcode01", 562, "blast")] != 77
        assert after[("barcode01", 562, "blast")] == 77

    def test_an_addition_is_read_through_the_freshness_epoch(self, tmp_path, monkeypatch):
        """The polled path: ``check_data_freshness`` moves the epoch on the
        addition (it counts the files), and the parser's walk, asked again
        under the new epoch, must see it too."""
        from nanometa_live.core.utils import loader_utils
        # The poll moves module state; restored after the test.
        monkeypatch.setattr(loader_utils, "_freshness_epoch", loader_utils._freshness_epoch)
        monkeypatch.setattr(loader_utils, "_last_freshness_fingerprint",
                            loader_utils._last_freshness_fingerprint)
        _blast, mm2 = self._tree(tmp_path)
        loader_utils.check_data_freshness(str(tmp_path))
        p = ValidationParser(str(tmp_path))
        assert ("barcode02", 263, "minimap2") not in self._pairs(p)
        epoch = loader_utils._freshness_epoch
        added = mm2 / "barcode02_taxid263.minimap2_stats.json"
        self._stats(added, "barcode02", 263, 400)
        self._age(added, 300)
        loader_utils.check_data_freshness(str(tmp_path))
        assert loader_utils._freshness_epoch != epoch, "the epoch follows the addition"
        assert ("barcode02", 263, "minimap2") in self._pairs(p)
