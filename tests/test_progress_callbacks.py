"""Callback tests for app/callbacks/progress.py (pipeline stage + auto-navigate)."""

from unittest.mock import MagicMock

import pytest
from dash import Dash, no_update
import dash_bootstrap_components as dbc

from nanometa_live.app.callbacks.progress import register_progress
from dash_test_utils import get_callback_fn


@pytest.fixture(scope="module")
def prog_app():
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP], suppress_callback_exceptions=True)
    register_progress(app, MagicMock())
    return app


# --------------------------------------------------------------------------- #
# update_pipeline_stage_display
# --------------------------------------------------------------------------- #

def test_stage_hidden_when_not_running(prog_app):
    fn = get_callback_fn(prog_app, "current-pipeline-stage")
    assert fn(None) == ("", "", {"display": "none"})
    assert fn({"running": False}) == ("", "", {"display": "none"})


def test_stage_shown_with_counts(prog_app):
    fn = get_callback_fn(prog_app, "current-pipeline-stage")
    stage, text, style = fn({
        "running": True, "current_stage": "Kraken2",
        "processes_complete": 2, "processes_running": 1, "processes_failed": 0,
    })
    assert style["display"] == "flex"
    # Clearer than the old "2/3" form (which read N/N at most snapshots).
    assert "2 done" in text and "1 active" in text
    assert "Kraken2" in str(stage)


def test_stage_progress_omits_active_when_zero(prog_app):
    fn = get_callback_fn(prog_app, "current-pipeline-stage")
    _stage, text, _style = fn({
        "running": True, "current_stage": "Kraken2",
        "processes_complete": 7, "processes_running": 0, "processes_failed": 0,
    })
    assert text == "(7 done)"  # no misleading "7/7"


def test_stage_running_without_stage_but_with_processes(prog_app):
    fn = get_callback_fn(prog_app, "current-pipeline-stage")
    stage, text, style = fn({"running": True, "processes_complete": 1})
    assert style["display"] == "flex"
    assert "Processing" in str(stage)


# --------------------------------------------------------------------------- #
# auto_navigate_on_completion
# --------------------------------------------------------------------------- #

def test_auto_navigate_switches_from_setup_tab(prog_app):
    # From a Setup tab (e.g. configuration), completion pulls the operator to
    # the Dashboard so they see results.
    fn = get_callback_fn(prog_app, "previous-running-state")
    tab, prev, toast = fn({"running": False}, True, "config-tab",
                                 {"analysis_name": "Run1"})
    assert tab == "dashboard-tab"
    assert prev is False
    assert toast["title"] == "Analysis Complete"
    assert "Run1" in toast["message"]


def test_auto_navigate_stays_on_results_tab(prog_app):
    # Operator feedback: do NOT yank focus off a results tab mid-investigation.
    fn = get_callback_fn(prog_app, "previous-running-state")
    tab, prev, toast = fn({"running": False}, True, "validation-tab", {})
    assert tab is no_update
    assert prev is False
    assert toast["title"] == "Analysis Complete"


def test_auto_navigate_already_on_dashboard_only_toasts(prog_app):
    fn = get_callback_fn(prog_app, "previous-running-state")
    tab, prev, toast = fn({"running": False}, True, "dashboard-tab", {})
    assert tab is no_update
    assert prev is False
    assert toast["title"] == "Analysis Complete"


def test_auto_navigate_no_transition_is_noupdate(prog_app):
    fn = get_callback_fn(prog_app, "previous-running-state")
    # was not running, still not running -> nothing changes
    assert fn({"running": False}, False, "qc-tab", {}) == (
        no_update, no_update, no_update)


def test_auto_navigate_none_status(prog_app):
    fn = get_callback_fn(prog_app, "previous-running-state")
    assert fn(None, True, "qc-tab", {}) == (
        no_update, False, no_update)


def test_failed_preflight_is_not_announced_as_complete(prog_app):
    """The optimistic Start write must not arm the completion detector.

    Sequence seen live (audit round 5, A16): click writes
    {running: True, starting: True}; the daemon thread's preflight fails
    ("Nextflow not found"); the next poll writes running: False. The old
    detector saw running -> not running and toasted "Analysis Complete.
    Results are up to date." over a launch that never started a process.
    """
    fn = get_callback_fn(prog_app, "previous-running-state")
    _tab, prev, toast = fn({"running": True, "starting": True}, False,
                                  "config-tab", {"analysis_name": "Run1"})
    assert prev is no_update, "the optimistic status must not arm the detector"
    _tab, _prev, toast = fn({"running": False}, False, "config-tab",
                                   {"analysis_name": "Run1"})
    assert toast is no_update


def test_authoritative_running_status_still_arms_the_detector(prog_app):
    fn = get_callback_fn(prog_app, "previous-running-state")
    _tab, prev, _toast = fn({"running": True, "start_time": "2026-09-03T07:06:48"},
                                   False, "config-tab", {"analysis_name": "Run1"})
    assert prev is True


# --------------------------------------------------------------------------- #
# A run that ends in error (plan 4a Task 9, fix round 1)
# --------------------------------------------------------------------------- #
# emit_analyze_error_toast and auto_navigate_on_completion both take
# backend-status. The backend's _fail_run sets pipeline_status "error" and
# running False under one lock, so one poll can carry both; get_status can
# also report "error" while the run still reads running (the monitor thread
# classifies the exit up to 5 s later), so the error can come one poll
# earlier. Two writes of toast-message on one update keep only the newer
# (dash-renderer drops the in-flight renderer request), and the completion
# callback said "has finished. Results are up to date." for a crashed run.

ERRORS = ["Pipeline terminated with 2 failed process(es)"]


def _toasts_written(prog_app, status, toasted, prev_running, tab, config):
    """What the two callbacks write to toast-message for one status, and the
    error text the tab then holds as toasted."""
    error_fn = get_callback_fn(prog_app, "analyze-error-toasted")
    end_fn = get_callback_fn(prog_app, "previous-running-state")
    error_toast, toasted_after = error_fn(status, config, toasted)
    _tab, _prev, end_toast = end_fn(status, prev_running, tab, config)
    written = [t for t in (error_toast, end_toast) if t is not no_update]
    return written, (toasted if toasted_after is no_update else toasted_after)


@pytest.mark.parametrize("tab", ["config-tab", "dashboard-tab"])
def test_an_error_end_on_one_poll_is_one_error_toast(prog_app, tmp_path, tab):
    config = {"analysis_name": "Run1", "results_output_directory": str(tmp_path)}
    status = {"running": False, "pipeline_status": "error", "errors": ERRORS}
    written, _ = _toasts_written(prog_app, status, None, True, tab, config)
    assert len(written) == 1, written
    assert written[0]["title"] == "Analysis error"
    assert ERRORS[0] in written[0]["message"]


def test_an_error_reported_a_poll_before_the_end_is_toasted_once(prog_app, tmp_path):
    config = {"analysis_name": "Run1", "results_output_directory": str(tmp_path)}
    still_running = {"running": True, "pipeline_status": "error", "errors": ERRORS}
    ended = {"running": False, "pipeline_status": "error", "errors": ERRORS}
    first, toasted = _toasts_written(prog_app, still_running, None, True,
                                     "config-tab", config)
    second, _ = _toasts_written(prog_app, ended, toasted, True, "config-tab", config)
    assert [t["title"] for t in first + second] == ["Analysis error"]


def test_an_error_end_is_never_announced_as_finished(prog_app):
    end_fn = get_callback_fn(prog_app, "previous-running-state")
    status = {"running": False, "pipeline_status": "error", "errors": ERRORS}
    for tab in ("config-tab", "dashboard-tab"):
        _tab, prev, toast = end_fn(status, True, tab, {"analysis_name": "Run1"})
        assert prev is False
        assert toast is no_update
