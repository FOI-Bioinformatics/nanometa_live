"""A check the pipeline failed and went on without (plan 4g Task 7, V10).

nanometanf ignores exit 1 and 2 of BLAST and minimap2, so Nextflow ends with
0 and publishes nothing for the pair; an earlier check's files are still
there and must not be read as this one's. The pipeline's lost-input marker is
what names the pair.
"""

import sys

import pytest

from nanometa_live.core.workflow.on_demand_validator import (
    FailedPart, ValidationFailed, ValidationTarget)
from tests.on_demand_rig import Rig

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="POSIX only"),
]

NAME = "Francisella tularensis"
BLAST, MINIMAP2 = "BLASTN_VALIDATION", "MINIMAP2_VALIDATION"


@pytest.fixture
def rig(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.genome(263)
    return rig


def test_an_earlier_result_does_not_stand_in_for_a_failed_check(rig):
    rig.mode("empty")
    rig.blast_result("barcode01", 263, age_s=9000)
    rig.ignores((BLAST, "barcode01", 263))
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    assert NAME in failed.value.sentence
    assert "the check itself failed" in failed.value.sentence
    assert "/" not in failed.value.sentence
    # The log names the task, and the organism is in no later launch.
    assert BLAST in rig.failure_logs()[0].read_text()
    assert rig.cumulative() is None


def test_the_other_samples_results_stand(rig):
    rig.blast_result("barcode01", 263, age_s=9000)
    rig.ignores((BLAST, "barcode01", 263))
    outcome = rig.validate()
    assert outcome.failed == (FailedPart("barcode01", "blast"),)
    assert [line.sample for line in outcome.results] == ["barcode02"]
    assert set(rig.cumulative()) == {"263"}


def test_both_with_one_method_failed_names_it(rig):
    rig.mode("empty")
    rig.blast_result("barcode01", 263, age_s=9000)
    rig.minimap2_result("barcode01", 263)
    rig.ignores((BLAST, "barcode01", 263))
    outcome = rig.validate(ValidationTarget(263, NAME, "both"))
    assert [(r.sample, r.method) for r in outcome.results] == [
        ("barcode01", "minimap2")]
    assert outcome.failed == (FailedPart("barcode01", "blast"),)


def test_an_earlier_launchs_marker_says_nothing_about_this_one(rig):
    """The check that failed an hour ago, or a moment ago, has now passed."""
    rig.mode("empty")
    rig.ignores((BLAST, "barcode01", 263))
    with pytest.raises(ValidationFailed):
        rig.validate()
    rig.ignores()
    rig.mode("ok")
    outcome = rig.validate()
    assert outcome.failed == () and len(outcome.results) == 2


def test_another_organisms_failed_check_is_not_this_ones(rig):
    """A launch checks the earlier organisms too; 2630 is not 263."""
    rig.ignores((BLAST, "barcode01", 29459), (BLAST, "barcode01", 2630),
                ("CHOPPER", "barcode01", 263))
    outcome = rig.validate()
    assert outcome.failed == () and len(outcome.results) == 2


def test_a_marker_that_names_no_organism_counts(rig):
    """Which organism's check failed is then unknown, and an old figure must
    not be given as new."""
    rig.mode("empty")
    for sample in ("barcode01", "barcode02"):
        rig.blast_result(sample, 263)
    rig.minimap2_result("barcode02", 263)
    rig.ignores((BLAST, "barcode01", None), (MINIMAP2, "barcode02", 263))
    outcome = rig.validate(ValidationTarget(263, NAME, "both"))
    assert [(r.sample, r.method) for r in outcome.results] == [
        ("barcode02", "blast")]
    assert outcome.failed == (FailedPart("barcode01", "blast"),
                              FailedPart("barcode02", "minimap2"))


def test_a_validation_that_checked_nothing_joins_no_list(rig):
    rig.mode("empty")
    outcome = rig.validate()
    assert (outcome.results, outcome.failed) == ((), ())
    assert rig.cumulative() is None
