"""Backend status, results-fingerprint, status display and control-button callbacks."""

import hashlib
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
from nanometa_live.api.session import get_active_session
from nanometa_live.app.utils.previous_run import previous_run_header, previous_run_status
from nanometa_live.app.utils.batch_progress import batch_progress
from nanometa_live.app.utils.debounce import (
    should_skip_update, get_trigger_type,
    interval_render_is_redundant, mark_rendered,
)
from nanometa_live.app.app import background_callback_manager


def _unprocessed_input_note(status: Dict[str, Any], config: Optional[Dict[str, Any]]) -> str:
    """" -- N input files were not processed" for a finished real-time run.

    In real-time mode the pipeline's timer (or a Stop) ends the run while
    files may still be landing; those files are never classified and the
    run is reported complete (round-4 audit, H5: 14 of 47 input files
    unprocessed, nothing on any surface). files_waiting is the inbox as of
    the last poll, files_processed what the pipeline reported.
    """
    if (config or {}).get("processing_mode") != "realtime":
        return ""
    # Exact when the backend recorded it from the pipeline's processed-inputs
    # ledger at the end of the run.
    recorded = status.get("unprocessed_input_files")
    if isinstance(recorded, (int, float)):
        n = int(recorded)
        if n <= 0:
            return ""
        return (f" -- {n} input file{'s' if n != 1 else ''} in the watched "
                f"folder {'were' if n != 1 else 'was'} not classified by this run")
    # Fallback (no ledger): the inbox minus files_processed. It also counts
    # files the age filter skipped or an earlier run classified, so it states
    # the difference and claims no cause -- "arrived after the run ended"
    # was false for exactly those files.
    try:
        waiting = int(status.get("files_waiting") or 0)
        processed = int(status.get("files_processed") or 0)
    except (TypeError, ValueError):
        return ""
    gap = waiting - processed
    if gap <= 0:
        return ""
    return (f" -- the watched folder holds {gap} more input "
            f"file{'s' if gap != 1 else ''} than this run processed")


def _disk_note(status: Dict[str, Any]) -> str:
    """" -- <disk clause>" while the results volume is below the floor
    (field audit 2026-10-28, M3). Set per poll by the backend."""
    text = status.get("disk_low")
    return f" -- {text}" if text else ""


def _completion_note(status: Dict[str, Any]) -> str:
    """" -- <note>" when a run completed without running a task."""
    text = status.get("completion_note")
    return f" -- {text}" if text else ""


def _input_layout_note(status: Dict[str, Any]) -> str:
    """" -- <mismatch>" when the inbox layout contradicts the declared
    sample handling (round-5 drills, C13). Set per poll by the backend."""
    text = status.get("input_layout_mismatch")
    return f" -- {text}" if text else ""


def _running_progress_notes(status: Dict[str, Any], config: Optional[Dict[str, Any]]) -> list:
    """Header notes for an active run beyond the file count.

    A failed-and-ignored task is otherwise invisible while the run is active
    (round-4 H20), so its count is named. Chunked batch mode classifies a
    sample's chunks incrementally (Task 4), so the barcodes complete, in
    progress and pending are counted, in words that avoid "preliminary",
    which the verdict clause uses for a different count.
    """
    notes = []
    try:
        n_failed = int(status.get("processes_failed") or 0)
    except (TypeError, ValueError):
        n_failed = 0
    if n_failed:
        notes.append(f"{n_failed} task{'s' if n_failed != 1 else ''} failed (skipped)")
    try:
        results_dir = resolve_outdir_for_fingerprint(config)
        summary = batch_progress(results_dir).summary_line() if results_dir else None
        if summary:
            notes.append(summary)
    except Exception:
        pass
    return notes


def _skipped_tasks_note(status: Dict[str, Any]) -> str:
    """" -- N tasks failed (skipped): labels" for a finished run.

    While running, the header already names the count (round-4 H20); after
    the run the isolated failures were absent from every surface although
    the reads they carried are missing from every count. Up to three task
    labels are named; the rest are counted.
    """
    try:
        n_failed = int(status.get("processes_failed") or 0)
    except (TypeError, ValueError):
        return ""
    if n_failed <= 0:
        return ""
    labels = [str(t) for t in (status.get("failed_tasks") or [])]
    note = f" -- {n_failed} task{'s' if n_failed != 1 else ''} failed (skipped)"
    if labels:
        shown = ", ".join(labels[:3])
        more = len(labels) - 3
        note += f": {shown}" + (f" +{more} more" if more > 0 else "")
    return note


from nanometa_live.viewmodels.run import (  # noqa: E402
    VOLATILE_STATUS_KEYS as _VOLATILE_STATUS_KEYS,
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
        session = get_active_session()
        if session is not None and config:
            session.set_config(config)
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

        # Keep the Flask /reports/<key> route pointed at the directory the
        # operator is viewing. It used to be set only by the Reports-tab
        # callback, so after a run switch the route kept serving the
        # PREVIOUS run's MultiQC/execution HTML until that tab was
        # revisited (2026-08-17 audit, finding C8). This callback already
        # runs every poll with the resolved outdir; the refresh is one
        # lock-protected assignment.
        from nanometa_live.core.utils.reports_loader import set_reports_dir
        set_reports_dir(main_dir)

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
        if not status:
            return "gray", "STANDBY", "Unable to determine backend status"

        # Check if in visualization-only mode
        if config and config.get("visualization_only", False):
            prev = previous_run_status(resolve_outdir_for_fingerprint(config))
            if prev is not None:
                return ("blue", "VIEWING",
                        "Visualization mode - " + previous_run_header(prev)[2])
            return "blue", "VIEWING", "Visualization mode - displaying existing results"

        if status.get("running", False):
            color = "green"
            text = "RUNNING"

            # Cap files_processed against the inbox size only in batch
            # mode. In realtime mode the inbox grows during the run via
            # watchPath, so files_waiting is a moving snapshot rather
            # than a fixed total -- clamping there undercounts processed
            # files while streaming.
            total_files = status.get("files_waiting", 0)
            raw_processed = status.get("files_processed", 0)
            processing_mode = (config or {}).get("processing_mode", "batch")
            if processing_mode == "realtime":
                files_processed = raw_processed
            else:
                files_processed = min(raw_processed, total_files) if total_files > 0 else raw_processed

            details = [
                f"Files processed: {files_processed} / {total_files}",
            ]
            details.extend(_running_progress_notes(status, config))
            if status.get("input_layout_mismatch"):
                details.append(str(status["input_layout_mismatch"]))
            if status.get("disk_low"):
                details.append(str(status["disk_low"]))

            if status.get("last_update"):
                timestamp = time.strftime(
                    "%H:%M:%S", time.localtime(status.get("last_update"))
                )
                details.append(f"Last update: {timestamp}")

            return color, text, ", ".join(details)

        if status.get("pipeline_status") == "error":
            return "red", "ERROR", ", ".join(status.get("errors", ["Unknown error"]))

        unprocessed_note = _unprocessed_input_note(status, config)

        if status.get("pipeline_status") == "completed":
            return ("blue", "Complete",
                    "Pipeline finished successfully" + _completion_note(status)
                    + unprocessed_note
                    + _skipped_tasks_note(status) + _input_layout_note(status)
                    + _disk_note(status))

        # A stopped run is neither idle nor complete (round-4 audit, H2): say
        # why it ended, when, and how far it got, instead of inviting a Start.
        if status.get("stopped_run") or status.get("stop_reason"):
            reason = status.get("stop_reason") or "stopped"
            details = [f"Run stopped ({reason})"]
            ended_at = status.get("ended_at")
            if ended_at:
                details.append(f"at {str(ended_at)[11:19] or ended_at}")
            processed = status.get("files_processed")
            if processed is not None:
                details.append(f"{processed} files processed")
            return "orange", "Stopped", ", ".join(details) + unprocessed_note

        # A restarted app opened on a finished run's results: name that run
        # instead of inviting a Start (Barcelona exercise feedback).
        prev = previous_run_status(resolve_outdir_for_fingerprint(config))
        if prev is not None:
            return previous_run_header(prev)
        return "gray", "STANDBY", "Click 'Start Analysis' to begin processing"

    @app.callback(
        [
            Output("start-stop-button", "children"),
            Output("start-stop-button", "color"),
            Output("start-stop-button", "disabled"),
        ],
        Input("backend-status", "data"),
        Input("app-config", "data"),
        Input("readiness-state", "data"),
    )
    def update_control_button(status, config, readiness):
        """Update the start/stop button based on backend status and readiness."""
        if not status or not config:
            return "Start Analysis", "primary", True

        # Disable control buttons in visualization-only mode
        if config.get("visualization_only", False):
            return "Start Analysis", "secondary", True

        if status.get("running", False):
            return [
                dbc.Spinner(size="sm", spinner_class_name="me-2"),
                "Stop Analysis"
            ], "danger", False

        # Gate on readiness checks
        is_ready = readiness.get("ready", False) if readiness else False
        return "Start Analysis", "primary", not is_ready

    @app.callback(
        Output("start-stop-button", "title"),
        Input("app-config", "data"),
        Input("backend-status", "data"),
    )
    def update_start_tooltip(config, status):
        """Update the Start/Stop button's hover text for mode and state.

        Writes the button's native ``title``; see the header component for
        why this is not a ``dbc.Tooltip``.
        """
        if config and config.get("visualization_only", False):
            return "Not available in visualization mode - displaying existing results only"
        if status and status.get("running", False):
            return "Stop the running analysis pipeline"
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
    # has been folded into the single display_toast renderer below, so there is
    # one notification UI instead of two. notification-trigger is still written
    # by ~14 call sites and read for navigation by switch_to_results_tab; only
    # its rendering moved.
