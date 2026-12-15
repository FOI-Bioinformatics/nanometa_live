"""Three banner findings from the Phase 1 verification, 2026-11-26.

F2: the run state the banner last rendered was kept in one module-level
dictionary for the whole process, so with several browser tabs the first
tab to tick after a run ended consumed the re-render and every other tab
kept ACTIVE with a stopped clock (seen in two of three tabs, four minutes
after the run ended).

F4: the banner takes the backend status as State, so nothing re-rendered
it when a run was started or continued; after Continue it kept "STOPPED
... counts are partial" for 12.8 s while the header read RUNNING, and the
optimistic status written on the click still carried the previous run's
stop record.

F5: while a run is active an unreadable report was shown as SCREENING IN
PROGRESS (the selector part is in tests/test_verdict_selector.py).
"""
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest
from dash import Dash
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.debounce import reset_debounce
from tests.dash_test_utils import get_callback_fn

pytestmark = pytest.mark.callback

FP = {"fp": "quiet", "ts": 1.0}
DONE = {"running": False, "completed": True}
RUNNING = {"running": True, "start_time": None}


@contextmanager
def _ctx(*triggered_ids):
    """A callback context fired by the given component ids, first one first."""
    import nanometa_live.app.tabs.dashboard_tab as dt

    prop = {"update-interval": "n_intervals"}
    prop_ids = {f"{i}.{prop.get(i, 'data')}": i for i in triggered_ids}
    fake = MagicMock(triggered_id=triggered_ids[0] if triggered_ids else None,
                     triggered=[{"prop_id": p, "value": 1} for p in prop_ids],
                     triggered_prop_ids=prop_ids)
    with patch.object(dt, "ctx", fake):
        yield


def _inputs_of(app, output_id):
    for key, spec in app.callback_map.items():
        if output_id in key:
            return [f"{i['id']}.{i['property']}" for i in spec["inputs"]]
    raise AssertionError(f"no callback writes {output_id}")


def _states_of(app, output_id):
    for key, spec in app.callback_map.items():
        if output_id in key:
            return [f"{i['id']}.{i['property']}" for i in spec["state"]]
    raise AssertionError(f"no callback writes {output_id}")


@pytest.fixture()
def dashboard_app():
    import nanometa_live.app.tabs.dashboard_tab as dt

    reset_debounce()
    app = Dash(__name__, suppress_callback_exceptions=True)
    dt.register_dashboard_callbacks(app)
    return app


@pytest.fixture()
def banner_fn(dashboard_app):
    return get_callback_fn(dashboard_app, "dashboard-verdict-banner",
                           input_contains="results-fingerprint")


def _banner(fn, status, shown=None):
    """``shown``: the fingerprint the tab's rendered Store holds."""
    return fn(FP, None, 7, "x", {"analysis_name": "x"}, status, None, shown)


# --------------------------------------------------------------------------- #
# The run-state Store
# --------------------------------------------------------------------------- #

class TestRunStateStore:
    @pytest.fixture()
    def derive(self):
        from nanometa_live.app.callbacks.status import register_status

        app = Dash(__name__, suppress_callback_exceptions=True)
        register_status(app, MagicMock())
        return get_callback_fn(app, "run-state")

    def test_it_follows_the_backend_status(self, derive):
        assert derive(RUNNING, "STANDBY") == "ACTIVE"
        assert derive(DONE, "ACTIVE") == "COMPLETE"
        assert derive({"running": False, "stopped_run": True}, "ACTIVE") == "STOPPED"
        assert derive({"running": False, "pipeline_status": "error"}, "ACTIVE") == "ERROR"

    def test_it_writes_only_when_the_run_state_changes(self, derive):
        # backend-status is rewritten whenever a progress counter moves; the
        # banner and the status cache must not re-render for that.
        with pytest.raises(PreventUpdate):
            derive({"running": True, "processes_complete": 9}, "ACTIVE")
        with pytest.raises(PreventUpdate):
            derive({"running": False}, "STANDBY")

    def test_the_first_value_of_a_new_tab_is_written(self, derive):
        assert derive({"running": False}, None) == "STANDBY"

    def test_it_is_fired_by_the_backend_status(self):
        # As a State the Store would never be written after the first load,
        # and the banner would wait for the interval again.
        from nanometa_live.app.callbacks.status import register_status

        app = Dash(__name__, suppress_callback_exceptions=True)
        register_status(app, MagicMock())
        assert _inputs_of(app, "run-state") == ["backend-status.data"]

    def test_the_layout_holds_the_store(self, tmp_path, sample_config,
                                        test_datasets):
        from nanometa_live.app.app import create_app

        app = create_app(sample_config, str(tmp_path), MagicMock())
        assert "run-state" in str(app.layout)


# --------------------------------------------------------------------------- #
# F2 and F4: the banner follows the run state in every tab
# --------------------------------------------------------------------------- #

class TestBannerFollowsRunStateInEveryTab:
    def test_the_banner_and_the_status_cache_take_the_store(self, dashboard_app):
        assert "run-state.data" in _inputs_of(dashboard_app,
                                              "dashboard-verdict-banner")
        assert "run-state.data" in _inputs_of(dashboard_app,
                                              "dashboard-overall-status-cache")

    def test_backend_status_stays_a_state(self, dashboard_app):
        # As an Input its every-tick writes would defeat the debounce.
        for out in ("dashboard-verdict-banner", "dashboard-overall-status-cache"):
            assert "backend-status.data" not in _inputs_of(dashboard_app, out)

    def test_no_process_wide_run_state_memo_remains(self):
        import nanometa_live.app.tabs.dashboard_tab as dt

        assert not hasattr(dt, "_VERDICT_LAST_RUN_STATE")
        assert not hasattr(dt, "_ALERTS_LAST_RUN_STATE")

    def test_every_tab_shows_the_run_has_ended(self, banner_fn):
        # Both tabs rendered while the run was active.
        for _tab in (1, 2):
            with _ctx("update-interval"):
                assert _banner(banner_fn, RUNNING)[3] == "ACTIVE"
        # The run ends on an unchanged results tree. Each tab's run-state
        # Store changes and fires its own banner, together with the tick.
        for tab in (1, 2):
            with _ctx("update-interval", "run-state"):
                out = _banner(banner_fn, DONE)
            assert out[3] == "COMPLETE", f"tab {tab} still shows the run as active"

    def test_a_quiet_tick_in_an_unchanged_state_is_still_skipped(self, banner_fn):
        with _ctx("update-interval"):
            shown = _banner(banner_fn, DONE)[-1]
        with _ctx("update-interval"):
            with pytest.raises(PreventUpdate):
                _banner(banner_fn, DONE, shown)

    def test_an_active_run_is_never_gated(self, banner_fn):
        for _ in range(2):
            with _ctx("update-interval"):
                assert _banner(banner_fn, RUNNING)[3] == "ACTIVE"

    def test_starting_does_not_outlive_the_run(self, banner_fn, tmp_path):
        # The banner renders the moment the run ends. "Starting" is a
        # statement about an active run; an ended run with nothing read is
        # not screening.
        import json

        cfg_dir = tmp_path / "results"
        cfg_dir.mkdir()
        with _ctx("run-state"):
            out = banner_fn(FP, None, 7, "COMPLETE",
                            {"results_output_directory": str(cfg_dir)}, DONE,
                            None)
        text = json.dumps(out[0], default=str)
        assert "SCREENING" not in text


class TestStartIntoAFolderNotYetCreated:
    """F6, seen live on 2026-11-27: after a Start into a results folder that
    did not exist yet, the banner kept "STANDBY - Start an analysis to
    begin" for 35 s under a RUNNING header while the API read
    SCREENING IN PROGRESS. The banner took "the run is starting" from the
    status cache, a State computed by a callback that the same run-state
    change fires, so it could read the value from before the Start."""

    def test_the_banner_reads_screening_at_the_start(self, banner_fn, tmp_path):
        import json

        config = {"results_output_directory": str(tmp_path / "not-yet-created")}
        never_seen = {"fp": "new", "ts": 1.0, "dir_seen": False}
        with _ctx("run-state"):
            out = banner_fn(never_seen, None, 7, "ACTIVE", config, RUNNING,
                            None)
        text = json.dumps(out, default=str)
        assert "SCREENING IN PROGRESS" in text
        assert "STANDBY" not in text
        assert out[3] == "ACTIVE"

    def test_the_banner_does_not_read_the_status_cache(self, dashboard_app):
        import nanometa_live.app.tabs.dashboard_tab as dt

        assert "dashboard-overall-status-cache.data" not in _states_of(
            dashboard_app, "dashboard-verdict-banner")
        assert not hasattr(dt, "overall_status_starting")


class TestStatusCacheFollowsRunStateInEveryTab:
    def test_an_error_reaches_every_tab(self, dashboard_app, test_datasets):
        fn = get_callback_fn(dashboard_app, "dashboard-overall-status-cache")
        cfg = {"results_output_directory": str(test_datasets["pathogen_detected"])}
        errored = {"running": False, "completed": False,
                   "pipeline_status": "error", "errors": ["boom"]}
        # Both tabs computed the cache while the run was healthy (each from
        # its own fingerprint Store).
        for _tab in (1, 2):
            with _ctx("results-fingerprint"):
                fn("fp-rs", 1, "ACTIVE", cfg, {"running": True, "errors": []},
                   ["All Samples"])
        for tab in (1, 2):
            with _ctx("update-interval", "run-state"):
                out = fn("fp-rs", 2, "ERROR", cfg, errored, ["All Samples"])
            assert isinstance(out, dict) and out["error_count"] == 1, (
                f"tab {tab} did not see the error")

    def test_a_quiet_tick_is_still_skipped(self, dashboard_app, test_datasets):
        fn = get_callback_fn(dashboard_app, "dashboard-overall-status-cache")
        cfg = {"results_output_directory": str(test_datasets["pathogen_detected"])}
        with _ctx("update-interval"):
            fn("fp-q", 1, "ACTIVE", cfg, {"running": True, "errors": []},
               ["All Samples"])
        with _ctx("update-interval"):
            with pytest.raises(PreventUpdate):
                fn("fp-q", 2, "ACTIVE", cfg, {"running": True, "errors": []},
                   ["All Samples"])


# --------------------------------------------------------------------------- #
# F4: the status written on the Start click describes the new run
# --------------------------------------------------------------------------- #

STOPPED_BEFORE = {
    "running": False, "pipeline_status": "stopped", "stopped_run": True,
    "stop_reason": "operator", "ended_at": "2026-11-26T22:29:05",
    "completed": False, "errors": ["old"], "processes_failed": 2,
    "failed_tasks": ["CHOPPER (x)"], "files_processed": 12,
}
READY = {"ready": True, "checks": [
    {"name": "Kraken2 Database", "passed": True, "severity": "critical",
     "message": "ok"}]}


def _assert_describes_a_new_run(status):
    assert status["running"] is True and status["starting"] is True
    assert status["pipeline_status"] == "starting"
    assert not status.get("stopped_run")
    assert status.get("stop_reason") is None
    assert status.get("ended_at") is None
    assert not status.get("completed")
    assert status.get("errors") == []
    assert status.get("processes_failed") == 0
    assert status.get("failed_tasks") == []


class TestTheStartWriteDescribesTheNewRun:
    @pytest.fixture()
    def core(self):
        import dash_bootstrap_components as dbc
        from nanometa_live.app.callbacks import register_core_callbacks

        app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP],
                   suppress_callback_exceptions=True)
        from tests.run_control_scenarios import plan_facts
        backend = plan_facts(MagicMock())
        backend.start_async.return_value = (True, "Starting", 1)
        register_core_callbacks(app, backend)
        app.backend = backend
        return app

    # The start plan reads the process's readiness service (plan 4a).
    CONFIG = {"results_dir_override": "/out"}

    def test_start_after_a_stopped_run(self, core):
        from tests.dash_test_utils import holding
        from tests.run_control_scenarios import process_readiness
        # The configuration pressed is the service's (plan 4b, C10).
        fn = holding(get_callback_fn(core, "collision-decision-pending.data"), 1)
        with process_readiness(READY, self.CONFIG):
            status = fn(1, dict(self.CONFIG), dict(STOPPED_BEFORE))[6]
        _assert_describes_a_new_run(status)

    def test_continue_after_a_stopped_run(self, core):
        from tests.dash_test_utils import ctx_with, holding
        from tests.run_control_scenarios import process_readiness

        core.backend.detect_existing_results.return_value = ["kraken2"]
        # The configuration pressed is the service's (plan 4b, C10).
        start = holding(get_callback_fn(core, "collision-decision-pending.data"), 1)
        fn = holding(get_callback_fn(core, "collision-modal.is_open",
                                     input_contains="collision-archive-btn"), 4)
        with process_readiness(READY, self.CONFIG):
            pending = start(1, dict(self.CONFIG), dict(STOPPED_BEFORE))[5]
            with ctx_with("collision-resume-btn"):
                status = fn(None, 1, None, pending, dict(self.CONFIG),
                            dict(STOPPED_BEFORE))[3]
        _assert_describes_a_new_run(status)

    def test_the_click_and_the_backend_use_one_definition(self):
        from nanometa_live.core.workflow.backend_manager import BackendManager

        out = BackendManager.launch_in_flight_status(
            STOPPED_BEFORE, "2026-11-26T23:00:00")
        _assert_describes_a_new_run(out)
        assert out["start_time"] == "2026-11-26T23:00:00"
        assert out["files_processed"] == 12, "keys that are not an end record stay"
        assert STOPPED_BEFORE["stopped_run"] is True, "the input is not changed"


# --------------------------------------------------------------------------- #
# F5: an unreadable report during a run
# --------------------------------------------------------------------------- #

class TestUnreadableReportDuringARun:
    KW = dict(dir_seen=True, validation_has_results=False,
              available_samples=None)

    def test_the_banner_path_reads_results_unreadable(self, test_datasets):
        from nanometa_live.viewmodels import verdict

        cfg = {"main_dir": str(test_datasets["single_species"])}
        with patch.object(verdict, "load_kraken_data",
                          side_effect=OSError("Input/output error")):
            result = verdict.gather_verdict(
                config=cfg, status={"running": True}, **self.KW)
        assert result.descriptor.state == "RESULTS_UNREADABLE"

    def test_the_api_path_reads_results_unreadable(self, test_datasets):
        from nanometa_live.app.utils import callback_helpers
        from nanometa_live.viewmodels import verdict

        cfg = {"main_dir": str(test_datasets["single_species"])}
        boom = OSError("Input/output error")
        with patch.object(verdict, "load_kraken_data", side_effect=boom), \
                patch.object(callback_helpers, "load_kraken_data",
                             side_effect=boom):
            result = verdict.server_verdict(cfg, {"running": True},
                                            dir_seen=True)
        assert result.descriptor.state == "RESULTS_UNREADABLE"

    def test_a_readable_empty_start_is_still_screening(self, tmp_path):
        from nanometa_live.viewmodels import verdict

        (tmp_path / "results").mkdir()
        cfg = {"main_dir": str(tmp_path / "results")}
        result = verdict.gather_verdict(
            config=cfg, status={"running": True}, **self.KW)
        assert result.descriptor.state == "SCREENING"


# --------------------------------------------------------------------------- #
# New data reaches every tab (review of 71500bf, finding C1)
# --------------------------------------------------------------------------- #

FP2 = {"fp": "moved", "ts": 2.0}


class TestNewDataReachesEveryTab:
    """The render memo behind the redundant-tick gate is one value per
    callback for the whole process. When no run is active and the results
    change, the first tab renders and marks the new fingerprint; the second
    tab's banner is fired by its own fingerprint Store together with the
    interval tick that caused it, and Dash lists the interval first. Judged
    by that first trigger the invocation was a redundant tick, and the second
    tab kept its previous verdict for up to the memo's 120 s."""

    def test_the_gate_lets_a_fingerprint_change_through(self):
        from nanometa_live.app.utils.debounce import (
            interval_tick_is_redundant, mark_rendered,
        )

        reset_debounce()
        mark_rendered("some_callback", FP2)          # another tab rendered it
        merged = MagicMock(
            triggered_id="update-interval",
            triggered_prop_ids={"update-interval.n_intervals": "update-interval",
                                "results-fingerprint.data": "results-fingerprint"})
        assert interval_tick_is_redundant(merged, "some_callback", FP2) is False
        tick_only = MagicMock(
            triggered_id="update-interval",
            triggered_prop_ids={"update-interval.n_intervals": "update-interval"})
        assert interval_tick_is_redundant(tick_only, "some_callback", FP2) is True

    def test_the_second_tab_renders_the_new_results(self, banner_fn):
        for _tab in (1, 2):
            with _ctx("results-fingerprint"):
                _banner(banner_fn, DONE)
        outs = []
        for _tab in (1, 2):
            with _ctx("update-interval", "results-fingerprint"):
                outs.append(banner_fn(FP2, None, 8, "COMPLETE",
                                      {"analysis_name": "x"}, DONE, None))
        assert all(o[3] == "COMPLETE" for o in outs)

    def test_the_second_tab_recomputes_the_status_cache(self, dashboard_app,
                                                        test_datasets):
        fn = get_callback_fn(dashboard_app, "dashboard-overall-status-cache")
        cfg = {"results_output_directory": str(test_datasets["pathogen_detected"])}
        for tab in (1, 2):
            with _ctx("update-interval", "results-fingerprint"):
                out = fn("fp-new-data", 3, "COMPLETE", cfg, DONE,
                         ["All Samples"])
            assert isinstance(out, dict), f"tab {tab} kept the old cache"
