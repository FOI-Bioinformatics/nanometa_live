"""Start / stop analysis and output-collision handling callbacks."""

import hashlib
import json
import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

import dash
from dash import ALL, Dash, Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.utils.sample_detector import get_available_samples, get_sample_file_mapping
from nanometa_live.core.utils.loader_utils import check_data_freshness
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.debounce import (
    should_skip_update, get_trigger_type,
    interval_render_is_redundant, mark_rendered,
)
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.config_follow import (
    config_service, held_for_tab, notification, remote_refusal)
from nanometa_live.viewmodels import run_control as rc
from nanometa_live.viewmodels.readiness import get_readiness_service


def _refusal_toast(refusal) -> Dict[str, Any]:
    """Dash's toast for a refusal of the start plan: its words, its level
    as the colour, and, for failing readiness, the move to the checklist."""
    toast = {"title": refusal.title, "message": refusal.message,
             "color": refusal.level}
    if refusal.code == "not_ready":
        toast["navigate_to"] = "watchlist-tab"
    return toast


def _collision_pending(view) -> Dict[str, Any]:
    """The collision-decision-pending Store: what the dialog showed, with
    its key, which the decision sends back (``decided_key``)."""
    return {"outdir": view.outdir, "found": list(view.found),
            "input_match": view.input_match,
            "watchlist_match": view.watchlist_match,
            "has_metadata": view.has_metadata,
            "can_continue": view.can_continue, "key": view.key}


def _remote_toast():
    """The toast refusing a page from another machine (C14), or None."""
    refused = remote_refusal()
    return notification(*refused) if refused else None


def register_start_stop(app, backend_manager):
    def plan(status, decision=None, pending=None):
        """The start plan for this press or decision, for the configuration
        service's configuration (Correction C10 of plan 4b: the one the API
        launches, not this tab's copy) and the readiness service's result
        (Correction R6). The watchlist is read in this process, as the
        service reads it; a refusal for readiness asks the service to check
        this configuration."""
        pending = pending or {}
        config = config_service().effective_config(status)
        service = get_readiness_service()
        result = rc.plan_start(
            config=config, status=status, readiness=service.latest(),
            entries=None, decision=decision,
            decided_outdir=pending.get("outdir") if decision else None,
            decided_key=pending.get("key") if decision else None,
            backend=backend_manager)
        if (result.kind == "refuse"
                and result.refusal.code in rc.READINESS_REFUSAL_CODES):
            service.submit(dict(config), None)
        return result

    def launch(result, status, deciding, tab_config):
        """Start the planned run in the backend's transition thread.

        The backend takes the configuration only when it accepts the start
        (``start_async(config=)``), so a refused press cannot replace the
        configuration of a run another tab or the API launched; when it
        takes it, the configuration service holds it (Correction R8, as the
        API does). Returns the toast, the app-config, the optimistic
        backend-status and the config-version.
        """
        success, message, transition_id = backend_manager.start_async(
            resume=result.resume,
            archive_outdir=result.outdir if result.archive else None,
            config=dict(result.config))
        if not success:
            # Another start began between the plan and the launch.
            return (_refusal_toast(rc.in_progress_refusal(deciding)),
                    no_update, no_update, no_update)
        service = config_service()
        service.adopt_launch_if_taken(backend_manager, transition_id, result.config)
        app_config, held = held_for_tab(service, tab_config)
        # The same dictionary get_status() reports while the launch is in
        # flight, so the header and the verdict flip at once and the
        # previous run's stop record, errors and failure counts do not ride
        # along into the new run's first seconds (2026-11-26). The next
        # status poll overwrites it. start_time is ISO-8601.
        optimistic_status = BackendManager.launch_in_flight_status(
            status, datetime.now().isoformat())
        return ({"title": "Starting Analysis", "message": message,
                 "color": "info",
                 # Explicit navigation intent (see switch_to_results_tab).
                 "navigate_to": "dashboard-tab"},
                app_config, optimistic_status, held)

    @app.callback(
        [
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("app-config", "data", allow_duplicate=True),
            Output("stop-confirm-modal", "is_open", allow_duplicate=True),
            Output("collision-modal", "is_open", allow_duplicate=True),
            Output("collision-modal-body", "children", allow_duplicate=True),
            Output("collision-decision-pending", "data", allow_duplicate=True),
            Output("backend-status", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
        ],
        Input("start-stop-button", "n_clicks"),
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def start_or_prompt_stop(n_clicks, config, status):
        """Start analysis, prompt to stop, or describe an output collision.

        During a run the click opens the Stop confirmation. Otherwise the
        start plan decides (``viewmodels/run_control.py``, the function the
        API's ``POST /run/start`` calls): a refusal is a toast, results
        already in the run's folder open the collision dialog, else the run
        is launched. The plan reads the readiness service on the server on
        every click; the header button's disabled attribute is a courtesy
        (field audit 2026-10-28, H5). The configuration launched is the
        configuration service's (C10); this tab's copy gives only its
        watchlist block to the copy written back. A page from another
        machine changes nothing (C14).
        """
        from nanometa_live.app.components.collision_modal import (
            render_collision_body,
        )

        if not n_clicks:
            return (no_update,) * 8
        refused = _remote_toast()
        if refused:
            return (refused,) + (no_update,) * 7
        status = status or {}
        if status.get("running", False):
            # Open stop-confirmation modal instead of stopping directly
            return (no_update, no_update, True) + (no_update,) * 5

        result = plan(status)
        if result.kind == "refuse":
            return (_refusal_toast(result.refusal),) + (no_update,) * 7
        if result.kind == "collision":
            return (no_update, no_update, no_update, True,
                    render_collision_body(result.collision),
                    _collision_pending(result.collision), no_update, no_update)
        toast, updated_config, optimistic_status, held = launch(
            result, status, False, config)
        return (toast, updated_config, no_update, no_update, no_update,
                no_update, optimistic_status, held)

    @app.callback(
        Output("collision-resume-btn", "style"),
        Input("collision-decision-pending", "data"),
        prevent_initial_call=True,
    )
    def toggle_collision_resume_button(pending):
        """Show the Resume button only when the dialog offers Continue: a
        run record on disk recording the same input (Correction R10)."""
        if pending and not pending.get("can_continue"):
            return {"display": "none"}
        return {}

    @app.callback(
        [
            Output("collision-modal", "is_open", allow_duplicate=True),
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("app-config", "data", allow_duplicate=True),
            Output("backend-status", "data", allow_duplicate=True),
            Output("collision-modal-body", "children", allow_duplicate=True),
            Output("collision-decision-pending", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
        ],
        [
            Input("collision-archive-btn", "n_clicks"),
            Input("collision-resume-btn", "n_clicks"),
            Input("collision-cancel-btn", "n_clicks"),
        ],
        [
            State("collision-decision-pending", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
        prevent_initial_call=True,
    )
    def handle_collision_choice(
        archive_clicks, resume_clicks, cancel_clicks, pending, config, status
    ):
        """Dispatch the collision dialog's three buttons.

        Cancel closes the dialog with an info toast. Archive and Continue
        are decided again by the start plan from the server's state
        (ruling 3 of plan 4a): readiness (R1), the run record on disk (R2),
        the input (R10) and the folder and key the dialog showed. A dialog
        whose description changed is shown again with the new one; the
        archive runs inside the start transition (R7).
        """
        from nanometa_live.app.components.collision_modal import (
            render_collision_body,
        )

        triggered = dash.ctx.triggered_id
        if not triggered:
            raise PreventUpdate

        if triggered == "collision-cancel-btn":
            return (
                False,
                {
                    "title": "Run cancelled",
                    "message": (
                        "Update the Nanometa Live Results Folder (output) in the "
                        "Configuration tab and try again."
                    ),
                    "color": "info",
                },
                no_update, no_update, no_update, no_update, no_update,
            )
        decision = {"collision-archive-btn": "archive",
                    "collision-resume-btn": "continue"}.get(triggered)
        if decision is None:
            raise PreventUpdate
        refused = _remote_toast()
        if refused:
            return (False, refused) + (no_update,) * 5

        result = plan(status or {}, decision=decision, pending=pending)
        if result.kind == "refuse":
            return (False, _refusal_toast(result.refusal),
                    no_update, no_update, no_update, no_update, no_update)
        if result.kind == "collision":
            return (True, no_update, no_update, no_update,
                    render_collision_body(result.collision),
                    _collision_pending(result.collision), no_update)
        toast, updated_config, optimistic_status, held = launch(
            result, status or {}, True, config)
        return (False, toast, updated_config, optimistic_status,
                no_update, no_update, held)

    @app.callback(
        [
            Output("stop-confirm-modal", "is_open"),
            Output("notification-trigger", "data", allow_duplicate=True),
        ],
        [
            Input("confirm-stop-analysis", "n_clicks"),
            Input("cancel-stop-analysis", "n_clicks"),
        ],
        State("stop-confirm-modal", "is_open"),
        prevent_initial_call=True,
    )
    def handle_stop_confirmation(confirm_clicks, cancel_clicks, is_open):
        """Handle the Stop confirmation's buttons.

        A confirmed Stop is decided by ``plan_stop`` (the function the API's
        ``POST /run/stop`` calls) over the backend's own status, and runs in
        the backend's transition thread; the terminal toast comes from
        surface_backend_transition. How the run ended is announced from the
        run's recorded stop reason (auto_navigate_on_completion), so this
        tab keeps no flag of its own (Correction R4).
        """
        if not is_open:
            return no_update, no_update

        triggered = dash.ctx.triggered_id
        if triggered == "confirm-stop-analysis" and confirm_clicks:
            refused = _remote_toast()
            if refused:
                return False, refused
            refusal = rc.plan_stop(status=backend_manager.get_status(),
                                   backend=backend_manager)
            if refusal is None:
                # Non-blocking: stop() waits on the process for up to 30 s.
                success, _message, _transition_id = backend_manager.stop_async()
                if success:
                    return False, {
                        "title": "Stopping Analysis",
                        "message": "Stopping the pipeline; this can take up "
                                   "to 30 seconds. A toast will confirm when "
                                   "it has stopped.",
                        "color": "info",
                    }
                refusal = rc.in_progress_refusal(False)
            return False, _refusal_toast(refusal)
        elif triggered == "cancel-stop-analysis" and cancel_clicks:
            return False, no_update

        return no_update, no_update

    @app.callback(
        [
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("app-config", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
        ],
        Input("backend-status", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def surface_backend_transition(_status, config):
        """Post the terminal toast for an async start/stop, exactly once.

        The click callbacks return instantly with an optimistic "Starting/
        Stopping..." toast; the daemon thread's real outcome -- including a
        preflight FAILURE, which must never be silent -- is picked up here
        on the next status tick. A successful start also writes the
        configuration service's effective configuration (the run's folders
        from the launched configuration) into this tab's copy.
        """
        # The outcome is announced once per process: a page on another
        # computer must not take it from the operator's tab (round-3
        # review, M5).
        if remote_refusal():
            raise PreventUpdate
        result = backend_manager.consume_transition_result()
        if not result:
            raise PreventUpdate

        if result["kind"] == "start":
            if result["success"]:
                updated_config, held = held_for_tab(config_service(), config)
                return {
                    "title": "Analysis Started",
                    "message": result["message"],
                    "color": "success",
                    "navigate_to": "dashboard-tab",
                }, updated_config, held
            return {
                "title": "Start failed",
                "message": result["message"],
                "color": "danger",
            }, no_update, no_update

        return {
            "title": "Analysis Stopped" if result["success"] else
                     "Stop failed",
            "message": result["message"],
            "color": "success" if result["success"] else "danger",
        }, no_update, no_update

    @app.callback(
        Output("tabs", "active_tab"),
        Input("notification-trigger", "data"),
        State("tabs", "active_tab"),
        prevent_initial_call=True,
    )
    def switch_to_results_tab(notification, current_tab):
        """Switch to the Dashboard tab after starting analysis.

        Keys on the explicit ``navigate_to`` field set by the start
        callbacks rather than matching the notification title string, which
        was locale-sensitive and would fire for any unrelated toast that
        happened to use the same title/color.
        """
        if not notification or not isinstance(notification, dict):
            return no_update

        target = notification.get("navigate_to")
        if target:
            return target

        return no_update

    # ========================================================================
    # Readiness Indicator
    # ========================================================================
