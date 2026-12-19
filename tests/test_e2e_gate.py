"""The rule that decides whether the browser tests skip, run or fail."""

import pytest

from tests.e2e_gate import e2e_gate

pytestmark = pytest.mark.unit


def test_without_the_variable_the_tests_skip():
    for env in (None, "", "0"):
        action, reason = e2e_gate(env, playwright_importable=False, built=False)
        assert action == "skip" and "NANOMETA_E2E=1" in reason


def test_with_everything_present_they_run():
    assert e2e_gate("1", playwright_importable=True, built=True) == ("run", "")


def test_a_missing_playwright_fails_and_says_how_to_get_it():
    action, reason = e2e_gate("1", playwright_importable=False, built=True)
    assert action == "fail"
    assert "playwright" in reason and "pip install" in reason


def test_a_missing_build_fails_and_says_how_to_build():
    action, reason = e2e_gate("1", playwright_importable=True, built=False)
    assert action == "fail"
    assert "npm --prefix frontend" in reason
