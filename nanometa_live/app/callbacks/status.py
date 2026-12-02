"""Backend status, results-fingerprint, status display and control-button callbacks."""

import hashlib
from dataclasses import astuple
import json
import os
import logging
import threading
import time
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
from nanometa_live.api.config_service import get_config_service
from nanometa_live.app.utils.debounce import (
    should_skip_update, get_trigger_type,
    interval_render_is_redundant, mark_rendered,
)
from nanometa_live.app.app import background_callback_manager
from nanometa_live.viewmodels import run_control as rc
from nanometa_live.viewmodels.readiness import get_readiness_service


from nanometa_live.viewmodels.run import (  # noqa: E402
    VOLATILE_STATUS_KEYS as _VOLATILE_STATUS_KEYS,
    header_status,
    live_run_state,
    status_signature as _status_signature,
)


def register_status(app, backend_manager):
    @app.callback(
        Output("backend-status", "data"),
        Input("update-interval", "n_intervals"),
        Input("sse-tick", "data"),
        State("backend-status", "data"),
    )
    def update_backend_status(_n, _sse, previous):
        """Update the backend status, only when it changed.

        About 13 callbacks take backend-status as an Input, and Dash fires
        them whenever the Store is written, equal value or not. The monitor
        thread restamps ``last_update`` every 5 s, so a write per tick
        re-fired all of them on a run where nothing happened. A tick whose
        status differs from the stored one only in ``last_update`` writes
        nothing. (The auto-stop countdown is published as a deadline for the
        same reason.)
        """
        status = backend_manager.get_status()
        if previous and _status_signature(previous) == _status_signature(status):
            raise PreventUpdate
        return status

    @app.callback(
        Output("run-state", "data"),
        Input("backend-status", "data"),
        State("run-state", "data"),
    )
    def derive_run_state(status, previous):
        """Publish the run state of this tab, only when it changes.

        The verdict banner and the status cache keep backend-status as a
        State, because it is rewritten whenever a progress counter moves and
        as an Input that would defeat their debounce. They still have to
        re-render when a run starts, ends, stops or fails, in every open tab.
        This Store changes exactly then, and each tab has its own. It
        replaces two module-level memos of "the run state last rendered",
        which were one value for the whole process: with three tabs open,
        two kept ACTIVE with a stopped clock after the run ended, and after
        Continue the banner kept the previous run's STOPPED wording for
        12.8 s (Phase 1 verification, 2026-11-26).
        """
        run_state = live_run_state(status)
        if run_state == previous:
            raise PreventUpdate
        return run_state

    @app.callback(
        Output("results-dir-path", "data"),
        Input("app-config", "data"),
        State("results-dir-path", "data"),
    )
    def derive_results_dir(config, prev):
        """Resolve the results directory, emitting only on actual change.

        This is the decoupler that keeps the original intent (pointing the
        app at a NEW results folder via Open Results or Apply Settings
        rescans immediately) without the amplification: with app-config as
        the fingerprint's own Input, every watchlist toggle and settings
        write re-walked the whole results tree and re-fired the entire
        fingerprint-gated cascade (round-2 audit, 2026-08-22).
        """
        # Transitional (plan 4b, removed in Task 6): the tab's configuration
        # is handed to the configuration service until Dash writes through
        # the service's operations.
        service = get_config_service()
        if service is not None and config:
            service.adopt_tab_config(config)
        if not config:
            raise PreventUpdate
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or main_dir == prev:
            raise PreventUpdate
        return main_dir

    @app.callback(
        Output("results-fingerprint", "data"),
        Input("update-interval", "n_intervals"),
        # The derived dir Store, NOT app-config: see derive_results_dir.
        Input("results-dir-path", "data"),
        Input("sse-tick", "data"),
        State("results-fingerprint", "data"),
    )
    def compute_results_fingerprint(_n_intervals, main_dir, _sse, prev):
        """
        Scan the nanometanf output directories and emit a fingerprint
        update only when at least one of them has changed.

        Data-bound callbacks consume this Store as their Input instead of
        ``update-interval``. PreventUpdate on an unchanged fingerprint
        means downstream callbacks do not run, so unchanged ticks become
        zero-cost.

        The gate itself is four bounded recursive ``os.walk`` calls (one per
        watched output subdirectory) plus an MD5, so its cost scales with the
        total file count of the results tree rather than being constant. The
        walk is required: real-time output lands in nested subdirectories
        such as ``kraken2/<sample>/batch_reports/``, which a non-recursive
        scan would never see. It also sets the freshness epoch that lets the
        loader caches skip their own per-key fingerprint walks for the rest
        of the poll, so this is the only tree traversal a quiet poll pays.
        """
        if not main_dir:
            raise PreventUpdate

        try:
            fp = check_data_freshness(main_dir)
        except Exception as e:
            log_callback_error("compute_results_fingerprint", e)
            raise PreventUpdate

        # U4: 'first batch arrived' flag. Downstream callbacks use it to
        # hide the waiting banner without re-checking the filesystem.
        #
        # Recomputed on every fingerprint change rather than kept sticky:
        # the sticky version survived an Archive (same outdir, now empty)
        # and an Open Results switch onto a fresh outdir, suppressing run
        # B's waiting banner with run A's flag (2026-08-17 audit, finding
        # C5). The check is one early-exit walk and only runs when the
        # tree changed, so honesty costs nothing here. Between changes the
        # stored value is reused via the PreventUpdate below.
        from nanometa_live.app.utils.first_batch import first_batch_seen
        prev_seen = bool((prev or {}).get("first_batch_seen", False))
        try:
            seen = first_batch_seen(main_dir)
        except Exception as e:
            logging.debug("first_batch_seen(%s) failed: %s", main_dir, e)
            seen = False

        # Sticky "this directory has existed": the fingerprint string is
        # never empty (it hashes the path), so its presence cannot mean "we
        # read data here". Without this flag a results directory that had
        # not been created yet rendered as RESULTS UNAVAILABLE with the
        # mounted-volume wording, before every Start (round-4 audit, H23).
        #
        # The flag belongs to ONE directory. The Store names the directory
        # it describes, and a previous value counts only when it is about
        # the same one: carried across a directory switch, it made a folder
        # that had never been created read as "seen" once any other results
        # folder had been viewed in the session (2026-11-26). A Store
        # written before the name was recorded is not trusted either.
        prev_same_dir = (prev or {}).get("dir") == main_dir
        prev_dir_seen = bool(
            prev_same_dir and (prev or {}).get("dir_seen", False))
        dir_seen = prev_dir_seen or os.path.isdir(main_dir)

        if (fp == (prev or {}).get("fp") and seen == prev_seen
                and dir_seen == prev_dir_seen and prev_same_dir):
            raise PreventUpdate
        return {"fp": fp, "ts": time.time(), "first_batch_seen": seen,
                "dir_seen": dir_seen, "dir": main_dir}

    @app.callback(
        [
            Output("status-indicator", "color"),
            Output("status-text", "children"),
            Output("status-details", "children"),
        ],
        Input("backend-status", "data"),
        Input("app-config", "data"),
    )
    def update_status_display(status, config):
        """Update the status display based on backend status."""
        return astuple(header_status(status, config))

    @app.callback(
        [
            Output("start-stop-button", "children"),
            Output("start-stop-button", "color"),
            Output("start-stop-button", "disabled"),
        ],
        Input("backend-status", "data"),
        Input("app-config", "data"),
        Input("readiness-probe-stamp", "data"),
    )
    def update_control_button(status, config, _probe_stamp):
        """Update the start/stop button from the run controls.

        Whether Start or Stop is available is ``run_controls`` (the
        decision the API's ``/run/status`` sends), over the readiness
        service's result (Correction R6). The probe stamp is the trigger:
        it moves with every result the service holds, also one whose content
        equals the previous result for a new configuration, where the tab's
        readiness-state copy is deliberately left unchanged and the button
        stayed disabled after an Apply.
        """
        if not status or not config:
            return rc.START_LABEL, "primary", True

        # Disable control buttons in visualization-only mode
        if config.get("visualization_only", False):
            return rc.START_LABEL, "secondary", True

        controls = rc.run_controls(
            config=config, status=status,
            readiness=get_readiness_service().latest(), entries=None)
        if status.get("running", False):
            return [
                dbc.Spinner(size="sm", spinner_class_name="me-2"),
                controls["stop"]["label"]
            ], "danger", not controls["stop"]["available"]
        return (controls["start"]["label"], "primary",
                not controls["start"]["available"])

    @app.callback(
        Output("start-stop-button", "title"),
        Input("app-config", "data"),
        Input("backend-status", "data"),
        Input("readiness-probe-stamp", "data"),
    )
    def update_start_tooltip(config, status, _probe_stamp=None):
        """Update the Start/Stop button's hover text for mode and state.

        While Start is not available, the text is the reason the run
        controls give (readiness, a start in progress); otherwise Dash's
        own texts. Writes the button's native ``title``; see the header
        component for why this is not a ``dbc.Tooltip``.
        """
        if config and config.get("visualization_only", False):
            return "Not available in visualization mode - displaying existing results only"
        if status and status.get("running", False):
            if status.get("starting"):
                # Stop is not available during a start (run_controls); the
                # title says why, as the API's start reason does.
                return rc.IN_PROGRESS
            return "Stop the running analysis pipeline"
        if config and status:
            reason = rc.run_controls(
                config=config, status=status,
                readiness=get_readiness_service().latest(),
                entries=None)["start"]["reason"]
            if reason:
                return reason
        return "Begin processing the nanopore sequence data"

    @app.callback(
        Output("header-title", "children"),
        Input("app-config", "data")
    )
    def update_header_title(config):
        """Update the header title based on the analysis name in config."""
        if config and "analysis_name" in config and config["analysis_name"]:
            return config["analysis_name"]
        return "Nanometa Live Analysis"

    # NOTE: the former show_notification callback (which rendered the
    # notification-trigger channel into a separate header notification-container)
    # has been folded into the toast container, so there is one notification
    # UI instead of two: display_notification (callbacks/indicators.py) draws
    # this channel and display_toast the toast-message channel, one renderer
    # per channel (plan 4a Task 9). notification-trigger is still written by
    # ~14 call sites and read for navigation by switch_to_results_tab; only
    # its rendering moved.
