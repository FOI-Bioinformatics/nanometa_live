"""QC guidance judges a pass rate only where one was measured.

update_qc_action_guidance took seqkit read count / Kraken2 read total as the
pass rate on chopper runs (both count FILTERED reads) and 0 when seqkit was
absent, so every sample of a NanoPlot-only run read "Action needed: Pass
rate is below 60% ... Re-sequencing may be needed" at 75% classified (live
test 2026-11-24). The "Fewer than 1,000 sequences" note was gated on the
same pre-filter count, so it never fired on chopper runs.
"""

import pytest

from nanometa_live.app.tabs.qc_tab_helpers import qc_guidance_issues

pytestmark = pytest.mark.unit


def test_no_pre_filter_count_means_no_pass_rate_judgement():
    issues, action = qc_guidance_issues(pre_filter=None, passed=5000,
                                        classified=3750, total_classified_input=5000)
    assert not any("Pass rate" in i for i in issues)
    assert action is False


def test_measured_low_pass_rate_is_an_action():
    issues, action = qc_guidance_issues(pre_filter=10000, passed=5000,
                                        classified=4000, total_classified_input=5000)
    assert any("below 60%" in i for i in issues)
    assert action is True


def test_few_sequences_uses_what_was_sequenced_or_classified():
    issues, _ = qc_guidance_issues(pre_filter=None, passed=600,
                                   classified=500, total_classified_input=600)
    assert any("Fewer than 1,000" in i for i in issues)


def test_low_classification_is_an_action():
    issues, action = qc_guidance_issues(pre_filter=None, passed=5000,
                                        classified=1000, total_classified_input=5000)
    assert any("40%" in i for i in issues)
    assert action is True


@pytest.mark.parametrize("passed,expected", [
    (5990, ("below 60%", True)),
    (6000, ("moderate", False)),
    (7490, ("moderate", False)),
    (7500, (None, False)),
])
def test_the_pass_rate_thresholds_at_their_boundaries(passed, expected):
    """QC-16, carried over for the project owner: below 60% passed is an
    action, from 60% to below 75% a review, from 75% nothing. The figures
    are Dash's own; no documented source beyond this code was found."""
    issues, action = qc_guidance_issues(pre_filter=10000, passed=passed,
                                        classified=passed, total_classified_input=passed)
    words, is_action = expected
    pass_issues = [i for i in issues if "Pass rate" in i]
    if words is None:
        assert pass_issues == []
    else:
        assert len(pass_issues) == 1 and words in pass_issues[0]
    assert action is is_action


@pytest.mark.parametrize("classified,total,flagged", [
    (399, 1000, True), (400, 1000, False), (0, 100, False), (0, 101, True),
])
def test_the_classification_threshold_at_its_boundaries(classified, total, flagged):
    """QC-16: fewer than 40% classified is an action only above 100
    sequences."""
    issues, action = qc_guidance_issues(pre_filter=None, passed=total,
                                        classified=classified,
                                        total_classified_input=total)
    assert any("40%" in i for i in issues) is flagged
    assert action is flagged


@pytest.mark.parametrize("total,flagged", [(999, True), (1000, False)])
def test_the_sequence_count_threshold_at_its_boundary(total, flagged):
    """QC-16: fewer than 1,000 sequences is a review note."""
    issues, action = qc_guidance_issues(pre_filter=None, passed=total,
                                        classified=total, total_classified_input=total)
    assert any("Fewer than 1,000" in i for i in issues) is flagged
    assert action is False
