"""A BLAST check of a random subsample is measured and stated as one.

nanometanf 1.12.1 checks at most ``blast_max_reads`` reads per BLAST task (500
by default): 7,843 reads against a ~350 Mb plant genome took 1 h 38 min on the
Phase 5 rehearsal. The hits are then of the reads checked, which must be the
denominator: against every read of the organism a clean check of 450 hits in
500 reads would read 6% and Low Confidence. And the page must say that the
figures are of a subsample.
"""

import json

import pytest

from nanometa_live.core.parsers.blast_stats import apply_blast_stats
from nanometa_live.core.parsers.blast_validation_parser import (
    BlastValidationParser, ValidationResult, ValidationStatus)
from nanometa_live.core.utils.validation_levels import subsample_clause
from nanometa_live.viewmodels.organism_validation import validation_badges

pytestmark = pytest.mark.unit

SUBSAMPLED = {
    "taxid": 3816, "species": "Abrus precatorius", "validation_method": "blast",
    "kraken_reads": 7843, "extracted_reads": 7843, "blast_hits": 450,
    "blast_reads_checked": 500, "blast_reads_available": 7843,
    "blast_subsampled": True, "hit_rate": 0.9, "avg_identity": 97.0,
    "avg_coverage": 0.9, "validation_status": "confirmed",
}


def _parsed(tmp_path, entry):
    path = tmp_path / "validation_results.json"
    path.write_text(json.dumps({"results": {"barcode12": {"3816": entry}}}))
    return BlastValidationParser(str(tmp_path)).parse_nanometanf_aggregate_json(path)


def test_the_aggregate_denominator_is_the_reads_checked(tmp_path):
    (result,) = _parsed(tmp_path, SUBSAMPLED)
    assert (result.validated_reads, result.total_reads) == (450, 500)
    assert result.reads_available == 7843
    assert result.percent_validated == pytest.approx(90.0)
    assert result.status == ValidationStatus.CONFIRMED


def test_a_check_of_every_read_has_no_subsample(tmp_path):
    entry = {k: v for k, v in SUBSAMPLED.items() if not k.startswith("blast_r")
             and k != "blast_subsampled"}
    (result,) = _parsed(tmp_path, entry)
    assert result.total_reads == 7843 and result.reads_available is None


def test_the_minimap2_half_of_a_both_entry_keeps_every_read(tmp_path):
    entry = {**SUBSAMPLED, "minimap2_mapped": 7700, "minimap2_hit_rate": 0.98,
             "minimap2_identity": 99.0, "minimap2_status": "confirmed"}
    blast, minimap2 = _parsed(tmp_path, entry)
    assert (blast.total_reads, blast.reads_available) == (500, 7843)
    assert (minimap2.total_reads, minimap2.reads_available) == (7843, None)


def test_the_stats_file_sets_the_denominator_on_the_disk_path():
    """A hit file read from disk is given its sibling's total (every read of
    the organism); the stats file beside it says what BLAST checked."""
    result = ValidationResult(sample_id="barcode12", taxid=3816,
                              total_reads=7843, validated_reads=450)
    apply_blast_stats(result, {"total_reads": 500, "reads_available": 7843,
                               "subsampled": True, "avg_identity": 97.0})
    assert (result.total_reads, result.reads_available) == (500, 7843)
    assert result.percent_validated == pytest.approx(90.0)
    assert result.status == ValidationStatus.CONFIRMED


def test_the_clause_names_the_reads_given():
    assert subsample_clause(7843, 500) == ", a random subsample of 7,843"
    assert subsample_clause(None, 500) == ""
    assert subsample_clause(500, 500) == ""


def test_the_validation_page_row_says_so(tmp_path):
    from nanometa_live.viewmodels.validation import _row
    (result,) = _parsed(tmp_path, SUBSAMPLED)
    row = _row(result.to_dict(), {}, "barcode12|3816|blast")
    assert row.reads_text == "450 of 500, a random subsample of 7,843"
    assert row.percent_validated_text == "90.0%"


def test_the_organisms_badges_say_so():
    data = {"total_reads": 500, "validated_reads": 450, "validation_rate": 90.0,
            "status": "validated", "reads_available": 7843}
    (badge,) = validation_badges(data)
    assert badge.detail == ("90% verified (450 of 500 reads, "
                            "a random subsample of 7,843)")
    both = validation_badges({**data, "minimap2_validated_reads": 7700,
                              "minimap2_total_reads": 7843,
                              "minimap2_validation_rate": 98.2,
                              "minimap2_status": "validated"})
    assert both[0].detail == "90% (450/500, a random subsample of 7,843)"
    assert both[1].detail == "98% (7,700/7,843)"


def test_the_per_read_detail_says_so(tmp_path):
    from nanometa_live.viewmodels.validation import _row
    from nanometa_live.viewmodels.validation_reads import subsample_note
    (result,) = _parsed(tmp_path, SUBSAMPLED)
    from nanometa_live.app.tabs.validation_tab_helpers import _slim_result_dict
    row = _row(_slim_result_dict(result.to_dict()), {}, "barcode12|3816|blast")
    assert subsample_note(row) == (
        "BLAST checked a random subsample of 500 of the 7,843 reads; the "
        "reads and figures below are of the subsample.")
    every = {k: v for k, v in SUBSAMPLED.items() if not k.startswith("blast_r")
             and k != "blast_subsampled"}
    (result,) = _parsed(tmp_path, every)
    assert subsample_note(_row(result.to_dict(), {}, "k")) is None
