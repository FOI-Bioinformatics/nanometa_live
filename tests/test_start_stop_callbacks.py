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

from dash_test_utils import get_callback_fn
from nanometa_live.app.callbacks import register_core_callbacks

# Output tuple indices for readability.
NOTIF, CONFIG, STOP_MODAL, COLLISION_MODAL, COLLISION_BODY, PENDING, STATUS = range(7)

# A computed readiness Store with nothing failing: the gate lets the click
# through. Every launch-path test passes it explicitly.
READY = {"ready": True, "checks": [{"name": "Kraken2 Database", "passed": True, "severity": "critical", "message": "ok"}]}


@pytest.fixture
def start_stop():
    app = Dash(__name__, suppress_callback_exceptions=True)
    backend = MagicMock()
    register_core_callbacks(app, backend)
    return get_callback_fn(app, "collision-decision-pending.data"), backend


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
        fn, backend = start_stop
        backend.detect_existing_results.return_value = []
        backend.transition_in_progress.return_value = False
        backend.start_async.return_value = (False, "conda env broken", None)
        result = fn(1, {"results_dir_override": "/out"}, {"running": False}, READY)
        assert result[NOTIF]["title"] == "Error"
        assert result[NOTIF]["color"] == "danger"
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
        app = Dash(__name__, suppress_callback_exceptions=True)
        backend = MagicMock()
        backend.transition_in_progress.return_value = False
        backend.start_async.return_value = (True, "started", 1)
        register_core_callbacks(app, backend)
        fn = get_callback_fn(app, "collision-modal.is_open",
                             input_contains="collision-resume-btn")
        return fn, backend, ctx_with

    def test_resume_uses_the_directory_the_modal_described(self, decision, tmp_path):
        fn, backend, ctx_with = decision
        outdir = str(tmp_path / "results" / "r2")
        pending = {"outdir": outdir, "found": ["kraken2/"], "has_metadata": True}
        config = {"analysis_name": "R2", "results_dir_override": outdir,
                  "results_output_directory": ""}
        with ctx_with("collision-resume-btn"):
            fn(None, 1, None, pending, config, {"running": False})
        backend.start_async.assert_called_once_with(resume=True)
        assert backend.config["results_output_directory"] == outdir

    def test_archive_uses_the_directory_the_modal_described(self, decision, tmp_path):
        fn, backend, ctx_with = decision
        outdir = str(tmp_path / "results" / "r2")
        pending = {"outdir": outdir, "found": ["kraken2/"], "has_metadata": True}
        with ctx_with("collision-archive-btn"):
            fn(1, None, None, pending, {"analysis_name": "R2", "results_dir_override": outdir}, {})
        assert backend.config["results_output_directory"] == outdir
        backend.start_async.assert_called_once_with(
            resume=False, archive_outdir=outdir)
