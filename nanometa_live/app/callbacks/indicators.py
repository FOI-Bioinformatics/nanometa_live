"""Live indicator, stale-data warning, last-update tracking and toast renderer."""

import hashlib
import itertools
import json
import os
import logging
import threading
import time
from typing import Tuple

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

# Maximum number of notification / toast nodes kept in the DOM. Older
# entries are dropped so a long real-time session that emits repeated
# notifications does not accumulate an unbounded list in the store.
_MAX_NOTIFICATIONS = 10

# Coalesce identical toasts fired in quick succession into one. A per-entry
# loop (e.g. genome/taxid preparation iterating watchlist entries) can write
# the same "Validated x/x" message to the store many times in a burst; without
# this the operator gets a wall of duplicate pop-ups. Distinct messages are
# unaffected. Decided from the tab's own container (each node carries its
# signature and creation time): a process-wide "last toast" dropped the same
# announcement in every other tab for 5 s (Correction R4, plan 4a Task 9).
_TOAST_DEDUP_WINDOW_S = 5.0
_TOAST_SIGNATURE = "data-toast-signature"
_TOAST_SHOWN_AT = "data-toast-shown-at"
_toast_ids = itertools.count()

# The legacy notification-trigger channel labels severity with a Bootstrap
# "color"; the toast channel uses "type". This maps the former onto the
# latter so both channels' renderers draw into the one toast container.
_COLOR_TO_TOAST_TYPE = {
    "success": "success",
    "danger": "danger",
    "warning": "warning",
    "info": "info",
    "primary": "info",
    "secondary": "info",
}

# Toast types some writers use that the container draws as another type:
# "error" (emit_analyze_error_toast, a crashed run) is drawn as "danger",
# which has the icon and the CSS (final fix wave of plan 4a, S-M1).
_TOAST_TYPE_DRAWN_AS = {"error": "danger"}

# Icon class per toast severity.
_TOAST_ICON_MAP = {
    "success": "bi-check-circle-fill text-success",
    "warning": "bi-exclamation-triangle-fill text-warning",
    "danger": "bi-x-circle-fill text-danger",
    "info": "bi-info-circle-fill text-info",
}


def _toast_signature(toast_type: str, title: str, message: str) -> str:
    return json.dumps([toast_type, title, message])


def _toast_is_duplicate(signature: str, shown, now_ms: int) -> bool:
    """True if the tab's container holds a toast with *signature* shown less
    than the dedup window ago."""
    window_ms = _TOAST_DEDUP_WINDOW_S * 1000
    for node in shown or []:
        props = node.get("props", {}) if isinstance(node, dict) else {}
        shown_at = props.get(_TOAST_SHOWN_AT)
        if (props.get(_TOAST_SIGNATURE) == signature
                and isinstance(shown_at, (int, float))
                and now_ms - shown_at < window_ms):
            return True
    return False


def _build_toast_node(toast_type: str, title: str, message: str,
                      shown_at_ms: int):
    """Build a single floating-notification DOM node."""
    from dash import html

    icon_class = _TOAST_ICON_MAP.get(toast_type, _TOAST_ICON_MAP["info"])
    return html.Div(
        className=f"toast-notification toast-{toast_type}",
        children=[
            html.I(className=f"bi {icon_class} toast-icon"),
            html.Div(
                className="toast-content",
                children=[
                    html.Div(title, className="toast-title"),
                    html.Div(message, className="toast-message") if message else None,
                ]
            ),
            html.Button(
                html.I(className="bi bi-x"),
                className="toast-close",
                n_clicks=0,
                # Use inline onclick to remove parent toast element
                **{"data-dismiss": "toast", "aria-label": "Dismiss notification"}
            )
        ],
        # Unique although two toasts are often built in one millisecond.
        id=f"toast-{int(time.time()*1000)}-{next(_toast_ids)}",
        **{_TOAST_SIGNATURE: _toast_signature(toast_type, title, message),
           _TOAST_SHOWN_AT: shown_at_ms},
    )


def _append_toast(payload, current_toasts):
    """A Patch appending the toast for *payload* to the tab's container, or
    no_update. Both channels feed this one container, so there is one
    notification UI rather than two."""
    if not payload or not isinstance(payload, dict):
        return no_update
    try:
        # toast-message uses "type"; notification-trigger uses "color".
        toast_type = payload.get("type") or _COLOR_TO_TOAST_TYPE.get(
            payload.get("color", "info"), "info"
        )
        toast_type = _TOAST_TYPE_DRAWN_AS.get(toast_type, toast_type)
        title = payload.get("title", "Notification")
        message = payload.get("message", "")

        # Coalesce a burst of identical toasts (e.g. a per-entry prep loop
        # writing the same "Validated x/x" message repeatedly) into one.
        signature = _toast_signature(toast_type, title, message)
        now_ms = int(time.time() * 1000)
        if _toast_is_duplicate(signature, current_toasts, now_ms):
            return no_update
        node = _build_toast_node(toast_type, title, message, shown_at_ms=now_ms)
    except Exception as e:
        log_callback_error("display_toast", e)
        return no_update

    # Auto-remove after 4 seconds (handled by CSS animation). Cap the list so
    # repeated toasts over a long session do not grow the DOM without bound.
    patch = dash.Patch()
    patch.append(node)
    for _ in range(len(current_toasts or []) + 1 - _MAX_NOTIFICATIONS):
        del patch[0]
    return patch


def register_indicators(app, backend_manager):
    @app.callback(
        [
            Output("live-indicator-dot", "className"),
            Output("live-indicator-text", "children"),
            Output("last-update-display", "children"),
        ],
        [
            Input("backend-status", "data"),
            Input("results-fingerprint", "data"),
        ],
        State("app-config", "data"),
    )
    def update_live_indicator(status, fingerprint, config):
        """
        Update the live indicator in the header.

        The displayed timestamp reflects the last time the results
        fingerprint advanced (i.e. real data arrived), not the wall
        clock of the polling tick. When the configured outdir exists
        but no data has arrived yet, render "no data yet" instead of
        a misleading current-time stamp.
        """
        fp_ts = (fingerprint or {}).get("ts") if isinstance(fingerprint, dict) else None
        if fp_ts:
            data_time = time.strftime("%H:%M:%S", time.localtime(fp_ts))
        else:
            data_time = None

        # Check if in visualization-only mode
        if config and config.get("visualization_only", False):
            label = f"Last data: {data_time}" if data_time else "no data yet"
            return (
                "live-indicator-dot offline",
                "View Only",
                label,
            )

        # Check backend status
        if status and status.get("running", False):
            label = f"Updated: {data_time}" if data_time else "no data yet"
            return (
                "live-indicator-dot",  # Animated pulse
                "LIVE",
                label,
            )
        elif status and status.get("completed", False):
            label = f"Finished: {data_time}" if data_time else "no data yet"
            return (
                "live-indicator-dot offline",
                "Complete",
                label,
            )
        else:
            label = f"Last data: {data_time}" if data_time else "no data yet"
            return (
                "live-indicator-dot offline",
                "Standby",
                label,
            )

    # ========================================================================
    # Stale Data Indicator Callback
    # ========================================================================

    # Clientside: pure timestamp arithmetic. The server version fired every
    # tick and re-uploaded the full app-config Store to read one integer --
    # 189 kB per tick at 129 validated watchlist entries (round-2 audit,
    # 2026-08-22). Semantics unchanged: stale only applies to a live,
    # still-running pipeline that has gone quiet for 2x the configured
    # interval; a completed or idle dataset is authoritative, so the
    # warning is hidden.
    app.clientside_callback(
        """
        function(n_intervals, lastUpdateTime, status, config) {
            var hidden = {display: "none"};
            if (!config) { return hidden; }
            if (!(status && status.running && !status.completed)) {
                return hidden;
            }
            var interval = (config.update_interval_seconds || 10) * 1000;
            if (lastUpdateTime) {
                var last = Date.parse(lastUpdateTime);
                if (!isNaN(last) && (Date.now() - last) > 2 * interval) {
                    return {display: "flex"};
                }
            }
            return hidden;
        }
        """,
        Output("stale-data-warning", "style"),
        [
            Input("update-interval", "n_intervals"),
            Input("last-update-time", "data"),
            Input("backend-status", "data"),
        ],
        State("app-config", "data"),
    )

    @app.callback(
        Output("last-update-time", "data"),
        Input("results-fingerprint", "data"),
        State("app-config", "data"),
    )
    def track_last_update_time(fingerprint, config):
        """Track when results last changed.

        Driven by ``results-fingerprint`` rather than the wall-clock
        polling tick: the fingerprint store only emits a new value
        when at least one output file changed. The companion stale
        warning callback can therefore actually fire when data goes
        quiet -- previously this restamped every tick and the warning
        was unreachable.
        """
        import datetime

        if not config:
            return None

        try:
            main_dir = resolve_outdir_for_fingerprint(config)
            if main_dir and os.path.exists(main_dir):
                # Stamp at fingerprint-change time.
                return datetime.datetime.now().isoformat()
            return None
        except Exception as e:
            log_callback_error("track_last_update_time", e, level=logging.WARNING)
            return None

    # ========================================================================
    # Toast Notification Callback
    # ========================================================================

    # One renderer per channel, each answering with a Patch that appends.
    # A run that ends fires both channels on one status update
    # (``surface_backend_transition`` on notification-trigger,
    # ``auto_navigate_on_completion`` on toast-message). With one renderer
    # taking both as Inputs, dash-renderer sent a request for the first,
    # then on the second a newer request for the SAME callback, and dropped
    # the in-flight one's answer (it keeps the newest execution of a
    # callback): "was stopped before it finished" or the stop's own outcome
    # was lost, whichever was requested first (plan 4a Task 9, measured in
    # the browser). Two callbacks are two identities and are not dropped for
    # each other; the Patch is applied to the container as it is when the
    # answer arrives, so neither answer replaces the other's toast. Two
    # writes on ONE channel within one request's round trip still keep only
    # the newer.

    @app.callback(
        Output("toast-container", "children"),
        Input("toast-message", "data"),
        State("toast-container", "children"),
    )
    def display_toast(toast_data, current_toasts):
        """Render a toast-message payload: {"type", "title", "message"}."""
        return _append_toast(toast_data, current_toasts)

    @app.callback(
        Output("toast-container", "children", allow_duplicate=True),
        Input("notification-trigger", "data"),
        State("toast-container", "children"),
        prevent_initial_call=True,
    )
    def display_notification(notification_data, current_toasts):
        """Render a notification-trigger payload:
        {"title", "message", "color"[, "navigate_to"]}. The legacy "color"
        field is normalized to a toast "type"; navigate_to is consumed
        separately by switch_to_results_tab."""
        return _append_toast(notification_data, current_toasts)

    # ========================================================================
    # Theme Toggle Callback (Client-side for immediate response)
    # ========================================================================

    app.clientside_callback(
        """
        function(n_clicks, currentTheme) {
            if (!n_clicks) {
                return [window.dash_clientside.no_update, window.dash_clientside.no_update];
            }

            // Cycle through themes: auto -> dark -> light -> auto
            let newTheme;
            let iconClass;

            if (currentTheme === 'auto' || !currentTheme) {
                newTheme = 'dark';
                iconClass = 'bi bi-sun';
                document.documentElement.setAttribute('data-theme', 'dark');
            } else if (currentTheme === 'dark') {
                newTheme = 'light';
                iconClass = 'bi bi-moon-stars';
                document.documentElement.setAttribute('data-theme', 'light');
            } else {
                newTheme = 'auto';
                iconClass = 'bi bi-circle-half';
                document.documentElement.removeAttribute('data-theme');
            }

            return [newTheme, iconClass];
        }
        """,
        [
            Output("theme-preference", "data"),
            Output("theme-icon", "className"),
        ],
        Input("theme-toggle", "n_clicks"),
        State("theme-preference", "data"),
    )

    # ========================================================================
    # Timer and Progress Display Callbacks
    # ========================================================================

    # update_elapsed_time was a 1 Hz server callback. It is now a
    # clientside callback registered in app.register_callbacks; the
    # browser computes elapsed time directly from backend_status.start_time
    # using Date.now(), which removes one Flask round-trip per second
    # for the lifetime of the session.
