"""
Tests for the start/stop orchestration callback in app/callbacks.py.

start_or_prompt_stop is the most stateful core callback: it either starts a run,
prompts to stop a running one, warns about an output collision, or errors on a
missing config. backend_manager is injected into register_core_callbacks, so a
MagicMock lets us drive every branch and assert the 7-output tuple (notification,
config, stop-modal, collision-modal, collision-body, pending, backend-status)
without launching any pipeline.
"""

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.callback
from dash import Dash, no_update

from dash_test_utils import get_callback_fn, holding
from nanometa_live.app.callbacks import register_core_callbacks

# Output tuple indices for readability.
NOTIF, CONFIG, STOP_MODAL, COLLISION_MODAL, COLLISION_BODY, PENDING, STATUS = range(7)

# A computed readiness Store with nothing failing: the gate lets the click
# through. Every launch-path test passes it explicitly.
READY = {"ready": True, "checks": [{"name": "Kraken2 Database", "passed": True, "severity": "critical", "message": "ok"}]}


@pytest.fixture
def start_stop():
    """Dash's Start callback; the readiness result each test names is held
    by the process's readiness service for the configuration pressed (the
    gate reads the service, Correction R6, not the tab's copy)."""
    from tests.run_control_scenarios import plan_facts, process_readiness
    app = Dash(__name__, suppress_callback_exceptions=True)
    backend = plan_facts(MagicMock())
    register_core_callbacks(app, backend)
    # The tab's app-config is the configuration the service holds (plan 4b,
    # C10: Dash's Start plans from the service).
    start = holding(get_callback_fn(app, "collision-decision-pending.data"), 1)

    def press(n_clicks, config, status, readiness):
        with process_readiness(readiness, config or {}):
            return start(n_clicks, config, status)
    return press, backend


class TestStartOrPromptStop:
    def test_no_clicks_is_all_noop(self, start_stop):
        fn, _ = start_stop
        result = fn(0, {"main_dir": "/x"}, {"running": False}, READY)
        assert all(r is no_update for r in result)

    def test_running_opens_stop_modal(self, start_stop):
        fn, _ = start_stop
        result = fn(1, {"main_dir": "/x"}, {"running": True}, READY)
        assert result[STOP_MODAL] is True

    def test_missing_config_errors(self, start_stop):
        fn, _ = start_stop
        result = fn(1, None, {"running": False}, READY)
        assert result[NOTIF]["color"] == "danger"

    def test_clean_outdir_starts_run(self, start_stop):
        fn, backend = start_stop
        backend.detect_existing_results.return_value = []
        backend.transition_in_progress.return_value = False
        backend.start_async.return_value = (True, "Starting in background", 1)
        result = fn(1, {"results_dir_override": "/out"}, {"running": False}, READY)
        backend.start_async.assert_called_once()
        assert result[NOTIF]["title"] == "Starting Analysis"
        # Optimistic backend-status flips running True on success.
        assert result[STATUS]["running"] is True
        assert result[STATUS]["starting"] is True

    def test_start_failure_reports_error_without_status_flip(self, start_stop):
        # start_async refuses only while another start or stop runs: the
        # toast is the plan's in-progress refusal, as the API answers it
        # (plan 4a Task 7), and the status does not flip.
        fn, backend = start_stop
        backend.detect_existing_results.return_value = []
        backend.transition_in_progress.return_value = False
        backend.start_async.return_value = (False, "A start is already in progress.", None)
        result = fn(1, {"results_dir_override": "/out"}, {"running": False}, READY)
        assert result[NOTIF] == {"title": "Please wait",
                                 "message": "A start or stop is already in progress.",
                                 "color": "info"}
        assert result[CONFIG] is no_update
        assert result[STATUS] is no_update

    def test_existing_results_opens_collision_modal(self, start_stop):
        fn, backend = start_stop
        backend.detect_existing_results.return_value = ["kraken2", "fastp"]
        backend.fingerprint_matches.return_value = True
        result = fn(1, {"results_dir_override": "/out"}, {"running": False}, READY)
        assert result[COLLISION_MODAL] is True
        assert result[PENDING]["outdir"] == "/out"
        assert result[PENDING]["found"] == ["kraken2", "fastp"]
        # A collision must NOT start the pipeline.
        backend.start_async.assert_not_called()


class TestCollisionDecisionResolvesTheOutdir:
    """H33 (round-4 audit): Continue/Archive launched with the app-config
    State as is. A tab whose Store carried no results_output_directory sent
    an empty one, nanometanf fell back to a fresh ~/.nanometa/data/analysis_<ts>,
    and the modal had just promised to continue in the described folder."""

    @pytest.fixture
    def decision(self):
        from dash_test_utils import ctx_with
        from tests.run_control_scenarios import plan_facts
        app = Dash(__name__, suppress_callback_exceptions=True)
        backend = plan_facts(MagicMock(), found=["kraken2"])
        backend.start_async.return_value = (True, "started", 1)
        register_core_callbacks(app, backend)
        fn = holding(get_callback_fn(app, "collision-modal.is_open",
                                     input_contains="collision-resume-btn"), 4)
        start = holding(get_callback_fn(app, "collision-decision-pending.data"), 1)
        return fn, start, backend, ctx_with

    def _decide(self, decision, button, config):
        """Open the dialog with a first press of ``config``, then press
        ``button`` on the dialog it showed."""
        from tests.run_control_scenarios import READY, process_readiness
        fn, start, _backend, ctx_with = decision
        clicks = {"collision-archive-btn": (1, None, None),
                  "collision-resume-btn": (None, 1, None)}[button]
        with process_readiness(READY, config):
            pending = start(1, config, {"running": False})[PENDING]
            with ctx_with(button):
                return fn(*clicks, pending, config, {"running": False})

    def test_resume_uses_the_directory_the_modal_described(self, decision, tmp_path):
        backend = decision[2]
        outdir = str(tmp_path / "results" / "r2")
        config = {"analysis_name": "R2", "results_dir_override": outdir,
                  "results_output_directory": ""}
        self._decide(decision, "collision-resume-btn", config)
        backend.start_async.assert_called_once()
        kwargs = backend.start_async.call_args.kwargs
        assert (kwargs["resume"], kwargs["archive_outdir"]) == (True, None)
        assert kwargs["config"]["results_output_directory"] == outdir

    def test_archive_uses_the_directory_the_modal_described(self, decision, tmp_path):
        backend = decision[2]
        outdir = str(tmp_path / "results" / "r2")
        self._decide(decision, "collision-archive-btn",
                     {"analysis_name": "R2", "results_dir_override": outdir})
        backend.start_async.assert_called_once()
        kwargs = backend.start_async.call_args.kwargs
        assert (kwargs["resume"], kwargs["archive_outdir"]) == (False, outdir)
        assert kwargs["config"]["results_output_directory"] == outdir
