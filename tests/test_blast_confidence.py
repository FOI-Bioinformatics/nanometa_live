"""Unit tests for the classification_confidence verdict."""

import pytest

from nanometa_live.core.parsers.blast_confidence import classification_confidence

pytestmark = pytest.mark.unit


def test_high_confidence_whole_genome():
    c = classification_confidence(
        mean_identity=98.0, coverage_breadth=0.7, subject_agreement=0.95,
        n_reads=500, is_concentrated=False,
    )
    assert c["level"] == "high"
    assert c["score"] >= 0.8


def test_low_confidence_ambiguous_subjects():
    c = classification_confidence(
        mean_identity=85.0, coverage_breadth=0.6, subject_agreement=0.3,
        n_reads=200, is_concentrated=False,
    )
    assert c["level"] == "low"


def test_amplicon_low_breadth_not_penalised():
    # An amplicon: tiny genome-wide breadth but strong identity + agreement.
    amp = classification_confidence(
        mean_identity=98.0, coverage_breadth=0.02, subject_agreement=0.95,
        n_reads=400, is_concentrated=True,
    )
    wgs = classification_confidence(
        mean_identity=98.0, coverage_breadth=0.02, subject_agreement=0.95,
        n_reads=400, is_concentrated=False,
    )
    # With breadth excluded, the amplicon scores higher than the same numbers
    # treated as whole-genome (where 2% breadth drags it down).
    assert amp["score"] > wgs["score"]
    assert amp["level"] == "high"
    assert any("amplicon" in r.lower() or "concentrated" in r.lower()
               for r in amp["reasons"])


def test_thin_read_support_capped_to_moderate():
    c = classification_confidence(
        mean_identity=99.0, coverage_breadth=0.8, subject_agreement=1.0,
        n_reads=5, is_concentrated=False,
    )
    # Strong numbers but only 5 reads -> cannot be "high".
    assert c["level"] != "high"


def test_zero_reads_is_low():
    c = classification_confidence(0, 0, 0, 0)
    assert c["level"] == "low"
    assert c["score"] == 0.0


def test_reasons_are_populated():
    c = classification_confidence(96.0, 0.5, 0.9, 100)
    assert isinstance(c["reasons"], list) and c["reasons"]


def test_unmeasured_breadth_is_left_out_and_stated():
    """V3 (plan 3e): when the reference coverage was not measured, the
    breadth component is left out of the score and the reasons say so;
    the number passed as breadth is not used."""
    c = classification_confidence(
        mean_identity=98.0, coverage_breadth=0.95, subject_agreement=0.95,
        n_reads=400, breadth_measured=False,
    )
    assert "Reference coverage was not measured for this result." in c["reasons"]
    assert not any("reference coverage (" in r for r in c["reasons"])
    # Identity and agreement only: (1.0 + 1.0) / 2.
    assert c["score"] == 1.0 and c["level"] == "high"
    narrow = classification_confidence(98.0, 0.02, 0.95, 400, breadth_measured=False)
    assert narrow["score"] == c["score"]


def test_measured_breadth_is_the_default():
    c = classification_confidence(98.0, 0.02, 0.95, 400)
    assert "Narrow reference coverage (2%)." in c["reasons"]
    assert c["score"] == round((1.0 + 1.0 + 0.3) / 3, 3)
