"""Callback tests for the Dashboard tab."""

import os
import time
from contextlib import contextmanager
from unittest.mock import patch, MagicMock

import pytest
from dash import Dash, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
from nanometa_live.core.testing.mock_data_generator import (
    generate_test_dataset,
    MockDataScenario,
)
from dash_test_utils import get_callback_fn, make_callback_app


@pytest.fixture(scope="module")
def dash_app():
    return make_callback_app(register_dashboard_callbacks)


@pytest.fixture(scope="module")
def populated_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("dashboard_populated")
    generate_test_dataset(str(d), scenario=MockDataScenario.PATHOGEN_DETECTED, num_samples=3)
    old = time.time() - 30
    for dp, _dirs, files in os.walk(str(d)):
        for f in files:
            try:
                os.utime(os.path.join(dp, f), (old, old))
            except OSError:
                pass
    return str(d)


@contextmanager
def ctx_trigger(triggered_id):
    fake = MagicMock(triggered_id=triggered_id,
                     triggered=[{"prop_id": f"{triggered_id}.data"}])
    with patch.object(dash_mod, "ctx", fake):
        yield


# --------------------------------------------------------------------------- #
# compute_overall_status_cache
# --------------------------------------------------------------------------- #

class TestViewReportModalGuard:
    """Operator feedback #5: the View Report modal reopened on its own after
    being closed, because the alert-panel refresh recreated the pattern-matched
    buttons and re-fired the callback with a persisted/None click value."""

    def _fn(self, app):
        return get_callback_fn(app, "pathogen-report-modal",
                               input_contains="pathogen-view-report")

    def test_spurious_rerender_does_not_reopen(self, dash_app):
        fn = self._fn(dash_app)
        trig = {"type": "pathogen-view-report", "taxid": 263}
        fake = MagicMock(triggered_id=trig, triggered=[{"value": None}])
        with patch.object(dash_mod, "ctx", fake):
            # view_clicks carries a persisted click from before, but the trigger
            # value is None (recreate) -> the modal must stay closed.
            out = fn([1], [], None, None, False, {}, {}, "All Samples")
        assert out[0] is no_update

    def test_close_button_closes(self, dash_app):
        fn = self._fn(dash_app)
        fake = MagicMock(triggered_id="pathogen-modal-close", triggered=[{"value": 1}])
        with patch.object(dash_mod, "ctx", fake):
            out = fn([1], [], 1, None, True, {}, {}, "All Samples")
        assert out[0] is False

    def test_genuine_click_opens_modal(self, dash_app):
        """A real click (truthy triggered value) must open the modal even while
        an active run keeps recreating the pattern-matched buttons."""
        fn = self._fn(dash_app)
        trig = {"type": "pathogen-view-report", "taxid": 263}
        fake = MagicMock(triggered_id=trig, triggered=[{"value": 1}])
        with patch.object(dash_mod, "ctx", fake):
            out = fn([1], [], None, None, False, {}, {}, "All Samples")
        assert out[0] is True  # is_open
        assert str(out[9])  # a taxid string is rendered

    def test_report_build_error_still_opens_with_message(self, dash_app):
        """If the report body cannot be assembled the modal must still open with
        a legible error rather than failing the callback to a silent 500."""
        fn = self._fn(dash_app)
        trig = {"type": "pathogen-view-report", "taxid": 263}
        fake = MagicMock(triggered_id=trig, triggered=[{"value": 1}])
        with patch.object(dash_mod, "ctx", fake), \
             patch("nanometa_live.app.tabs.dashboard_helpers._build_report_payload_inner",
                   side_effect=RuntimeError("boom")):
            out = fn([1], [], None, None, False, {}, {}, "All Samples")
        assert out[0] is True
        assert "could not be built" in str(out[12])  # notes carry the error


class TestVerdictCountdownRefresh:
    """Operator feedback: the auto-stop countdown froze. The verdict banner is
    debounced on the results fingerprint, which stops advancing once Kraken2
    finishes; while the pipeline runs the banner must still re-render each tick
    so the wall-clock countdown keeps moving."""

    def _fn(self, app):
        return get_callback_fn(app, "dashboard-verdict-banner")

    def _call(self, fn, fingerprint, running):
        fake = MagicMock(triggered_id="update-interval",
                         triggered=[{"prop_id": "update-interval.n_intervals"}])
        with patch.object(dash_mod, "ctx", fake):
            return fn(fingerprint, None, 1, None, {}, {"running": running},
                      {}, {}, [])

    def test_running_run_rerenders_on_redundant_interval(self, dash_app):
        fn = self._fn(dash_app)
        first = self._call(fn, "cd_running", running=True)
        assert isinstance(first, (list, tuple))
        # Same fingerprint again on an interval tick: would be debounced, but a
        # running pipeline must still re-render so the countdown advances.
        second = self._call(fn, "cd_running", running=True)
        assert isinstance(second, (list, tuple))

    def test_idle_run_still_debounces_redundant_interval(self, dash_app):
        fn = self._fn(dash_app)
        self._call(fn, "cd_idle", running=False)
        with pytest.raises(PreventUpdate):
            self._call(fn, "cd_idle", running=False)


def test_overall_status_cache_none_when_nothing_to_load(dash_app):
    fn = get_callback_fn(dash_app, "dashboard-overall-status-cache")
    with ctx_trigger("results-fingerprint"):
        # no config/status and no data -> should_load False -> None
        assert fn("fp", 0, None, {}, {}, ["All Samples"]) is None


def test_overall_status_cache_populated(dash_app, populated_dir):
    fn = get_callback_fn(dash_app, "dashboard-overall-status-cache")
    with ctx_trigger("results-fingerprint"):
        result = fn(
            "fp2", 0, None,
            {"results_output_directory": populated_dir},
            {"running": True},
            ["All Samples"],
        )
    assert isinstance(result, dict)
    # cache carries the resolved main_dir + per-sample data for downstream callbacks
    assert result.get("_main_dir") == populated_dir
    assert "_samples_data" in result


class TestStatusCacheCarriesRunStateForAlerts:
    """Bug audit 2026-11-06, item 37: ``_generate_alerts`` read
    ``running`` / ``completed`` / ``error_count`` / ``pending_files`` /
    ``processed_files`` off the overall-status dict, which nothing wrote, so
    the alert engine saw a run that never completed and never erred. The
    cache now carries them from the backend status, under the engine's
    names."""

    COMPLETED = {"running": False, "completed": True, "files_processed": 12,
                 "files_waiting": 3, "errors": ["e1", "e2"]}

    def _cache(self, dash_app, populated_dir, status):
        fn = get_callback_fn(dash_app, "dashboard-overall-status-cache")
        with ctx_trigger("results-fingerprint"):
            return fn("fp-alerts", 0, None,
                      {"results_output_directory": populated_dir},
                      status, ["All Samples"])

    def test_cache_translates_the_backend_status_keys(self, dash_app, populated_dir):
        cache = self._cache(dash_app, populated_dir, self.COMPLETED)
        assert cache["running"] is False
        assert cache["completed"] is True
        assert cache["processed_files"] == 12
        # files_waiting is the whole input folder, processed files included;
        # pending is what has not been processed (3 in the folder, 12
        # processed -> nothing pending).
        assert cache["pending_files"] == 0
        assert cache["error_count"] == 2
        assert "active_alerts" not in cache, "dead key, computed by nothing"

    def test_completed_run_yields_the_completion_alert(self, dash_app, populated_dir):
        from nanometa_live.app.tabs import dashboard_helpers
        from nanometa_live.app.tabs.dashboard_helpers import _generate_alerts
        from nanometa_live.core.utils.alert_engine import AlertEngine

        cache = self._cache(dash_app, populated_dir, self.COMPLETED)
        with patch.object(dashboard_helpers, "get_alert_engine",
                          return_value=AlertEngine()), \
             patch.object(dashboard_helpers, "_get_active_watchlist_entries",
                          return_value=[]):
            alerts = _generate_alerts(
                cache, populated_dir,
                {"results_output_directory": populated_dir},
                cache["_samples_data"],
            )
        completion = [a for a in alerts if a.get("category") == "completion"]
        assert completion, [a.get("message") for a in alerts]
        assert "Analysis completed" in completion[0]["message"]

    def test_running_run_yields_no_completion_alert(self, dash_app, populated_dir):
        from nanometa_live.app.tabs import dashboard_helpers
        from nanometa_live.app.tabs.dashboard_helpers import _generate_alerts
        from nanometa_live.core.utils.alert_engine import AlertEngine

        cache = self._cache(dash_app, populated_dir,
                            {"running": True, "completed": False,
                             "files_processed": 4, "files_waiting": 0,
                             "errors": []})
        with patch.object(dashboard_helpers, "get_alert_engine",
                          return_value=AlertEngine()), \
             patch.object(dashboard_helpers, "_get_active_watchlist_entries",
                          return_value=[]):
            alerts = _generate_alerts(
                cache, populated_dir,
                {"results_output_directory": populated_dir},
                cache["_samples_data"],
            )
        assert not [a for a in alerts if a.get("category") == "completion"]


def test_pending_files_are_the_unprocessed_part_of_the_input_folder():
    """files_waiting counts every read file in the watched folder, processed
    or not. Passed straight through as pending_files, a real-time run with
    a 400-file folder of which 390 were classified raised "High number of
    pending files: 400" (threshold 50) while 10 were waiting."""
    from nanometa_live.app.tabs.dashboard_helpers import run_status_for_alerts
    status = {"running": True, "files_waiting": 400, "files_processed": 390}
    assert run_status_for_alerts(status)["pending_files"] == 10


def test_pending_files_alert_does_not_fire_on_a_mostly_processed_folder():
    from nanometa_live.app.tabs.dashboard_helpers import run_status_for_alerts
    from nanometa_live.core.utils.alert_engine import get_alert_engine
    run = run_status_for_alerts(
        {"running": True, "files_waiting": 400, "files_processed": 390})
    alerts = get_alert_engine()._check_data_processing(run, [])
    assert not any("pending files" in a.message for a in alerts)


def test_run_status_for_alerts_tolerates_a_missing_status():
    from nanometa_live.app.tabs.dashboard_helpers import run_status_for_alerts
    assert run_status_for_alerts(None) == {
        "running": False, "completed": False, "error_count": 0,
        "pending_files": 0, "processed_files": 0,
    }


# --------------------------------------------------------------------------- #
# handle_sample_selection
# --------------------------------------------------------------------------- #

def test_handle_sample_selection(dash_app):
    # Writes the header dropdown, not the selected-sample Store: the Dashboard
    # tiles and the Pathogen Report modal read sample-selector.value, so
    # writing the Store directly left the two views disagreeing.
    fn = get_callback_fn(dash_app, "sample-selector.value",
                         input_contains="dashboard-sample-table")
    assert fn([{"sample": "barcode01"}]) == "barcode01"
    assert fn([]) is no_update
    assert fn([{"no_sample_key": 1}]) is no_update   # KeyError path


def test_grid_selection_follows_the_dropdown(dash_app):
    """A row stayed selected after the dropdown went back to All Samples, so
    clicking that row again changed nothing (live test 2026-11-24). The
    selection is cleared whenever the dropdown names another sample."""
    from dash.exceptions import PreventUpdate
    fn = get_callback_fn(dash_app, "dashboard-sample-table.selectedRows",
                         input_contains="selected-sample")
    assert fn("All Samples", [{"sample": "barcode02"}]) == []
    assert fn("barcode03", [{"sample": "barcode02"}]) == []
    with pytest.raises(PreventUpdate):
        fn("barcode02", [{"sample": "barcode02"}])
    with pytest.raises(PreventUpdate):
        fn("All Samples", [])


# --------------------------------------------------------------------------- #
# update_quality_card (empty path)
# --------------------------------------------------------------------------- #

def test_quality_card_empty_does_not_raise(dash_app):
    fn = get_callback_fn(dash_app, "dashboard-quality-card-content")
    with ctx_trigger("results-fingerprint"):
        result = fn("fp", {}, {})
    assert result is not None


class TestStatusCacheRecomputesOnRunStateChange:
    """Bug audit 2026-11-08, finding 2: an output-less errored run does not
    change the results fingerprint, so a fingerprint-only redundant-interval
    gate never recomputed the status cache and the dashboard Alerts panel
    missed the error. A run-state change bypasses the gate. It arrives through
    the run-state Store, which each browser tab writes for itself; a module
    memo did this until 2026-11-26 and served only one tab."""

    FP = "fp-runstate-f2"

    def _fn(self, dash_app):
        return get_callback_fn(dash_app, "dashboard-overall-status-cache")

    def test_error_transition_recomputes_without_a_fingerprint_change(
            self, dash_app, populated_dir):
        fn = self._fn(dash_app)
        cfg = {"results_output_directory": populated_dir}

        # Tick 1: running. First render of this fingerprint -> proceeds.
        with ctx_trigger("update-interval"):
            first = fn(self.FP, 1, "ACTIVE", cfg,
                       {"running": True, "errors": []}, ["All Samples"])
        assert isinstance(first, dict)
        assert first["error_count"] == 0

        # Tick 2: still running, same fingerprint, interval trigger -> the gate
        # still debounces a genuinely redundant refresh.
        with ctx_trigger("update-interval"):
            with pytest.raises(PreventUpdate):
                fn(self.FP, 2, "ACTIVE", cfg,
                   {"running": True, "errors": []}, ["All Samples"])

        # Tick 3: the run errored with no new output (same fingerprint). The
        # run-state Store changes (ACTIVE -> ERROR) and fires the callback
        # together with the tick; the error must reach the alert engine even
        # though the interval is the trigger listed first.
        fake = MagicMock(
            triggered_id="update-interval",
            triggered_prop_ids={"update-interval.n_intervals": "update-interval",
                                "run-state.data": "run-state"})
        with patch.object(dash_mod, "ctx", fake):
            errored = fn(self.FP, 3, "ERROR", cfg,
                         {"running": False, "completed": False,
                          "pipeline_status": "error", "errors": ["boom"]},
                         ["All Samples"])
        assert isinstance(errored, dict), "error transition must recompute the cache"
        assert errored["error_count"] == 1
