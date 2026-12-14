"""The browser tests' wall-clock budgets fail by default and warn in report
mode (tests/e2e/budgets.py)."""

import pytest

from tests.e2e.budgets import REPORT_ENV, BudgetMissed, check_budget


def test_a_met_budget_passes_in_either_mode(monkeypatch):
    monkeypatch.delenv(REPORT_ENV, raising=False)
    check_budget(True, "unused")
    monkeypatch.setenv(REPORT_ENV, "report")
    check_budget(True, "unused")


def test_a_missed_budget_fails_by_default(monkeypatch):
    monkeypatch.delenv(REPORT_ENV, raising=False)
    with pytest.raises(AssertionError, match="363"):
        check_budget(False, [363.4])


def test_a_missed_budget_is_a_warning_in_report_mode(monkeypatch):
    monkeypatch.setenv(REPORT_ENV, "report")
    with pytest.warns(BudgetMissed, match="budget missed: 4.1"):
        check_budget(False, 4.1)


def test_another_value_of_the_variable_still_fails(monkeypatch):
    monkeypatch.setenv(REPORT_ENV, "1")
    with pytest.raises(AssertionError):
        check_budget(False, 4.1)
