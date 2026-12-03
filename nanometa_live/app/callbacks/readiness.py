"""Readiness-checklist indicator callback (with its cached ReadinessReport)."""

import os
import logging
import time

import dash
from dash import ALL, Dash, Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.utils.sample_detector import get_available_samples, get_sample_file_mapping
from nanometa_live.core.utils.loader_utils import check_data_freshness
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.config_follow import (
    config_service, remote_refusal, toast_message)
from nanometa_live.viewmodels.readiness import (
    NO_CONFIGURATION,
    empty_readiness_state,
    get_readiness_service,
    probe_window_is_fresh,
    readiness_fingerprint,
    readiness_badge,
    readiness_unchanged,
    serialize_report,
)

# Readiness single source of truth. ONE callback runs ReadinessChecker and
# writes the ``readiness-state`` Store; the header pill and the
# Preparation-tab checklist are both pure renderers of that Store, so they
# cannot drift out of sync. (The previous header-only TTL cache keyed on a
# partial config fingerprint was the cause of the reported mismatch.)

# Severity-string -> icon class for the header popover/pill (the Store carries
# severity as the enum's string value, not the enum object).
_SEVERITY_ICON = {
    "critical": "bi bi-x-circle-fill text-danger",
    "warning": "bi bi-exclamation-triangle-fill text-warning",
    "info": "bi bi-info-circle-fill text-info",
}

# The header pill's icon and Bootstrap colour per badge level
# (``readiness_badge`` decides the level and the label).
_BADGE_ICON = {
    "ready": "bi bi-check-circle-fill me-1",
    "blocking": "bi bi-exclamation-triangle-fill me-1",
    "warning": "bi bi-exclamation-triangle-fill me-1",
    "unknown": "bi bi-dash-circle me-1",
    "unconfigured": "bi bi-dash-circle me-1",
    "checking": "bi bi-hourglass-split me-1",
}
_BADGE_COLOR = {
    "ready": "success",
    "blocking": "danger",
    "warning": "warning",
    "unknown": "secondary",
    "unconfigured": "secondary",
    "checking": "secondary",
}


# The readiness-state Store schema, the probe window and the dedup rule live
# in ``viewmodels/readiness.py`` with the probe thread (``ReadinessService``),
# which Dash and the HTTP API share. A background worker runs in its own OS
# process, where ``get_readiness_service()`` is a separate, empty instance:
# only the main-process callbacks below may use it. For the same reason the
# worker's own probe window lives in the ``readiness-probe-stamp`` Store: a
# module-level value in a spawned process is re-initialised on every call.


def _reap_spawn_children() -> None:
    """Reap finished DiskcacheManager worker processes (round 3).

    dash's call_job_fn starts a multiprocess.Process per background job
    and never joins it; the soak measured the parent accumulating pipe
    fds for every spawn (4,500+ over two hours). active_children() joins
    the finished ones and drops their references, releasing the plumbing.
    Called from the main-process gate below, so it runs once per tick.

    It cannot release a job that Dash ended through psutil, because the
    exit status is then gone and multiprocess reads the job as unfinished;
    ``app/utils/background_manager.ReapingDiskcacheManager`` covers those.
    """
    try:
        import multiprocess
        multiprocess.active_children()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main-process probe thread (round 3, phase 6 follow-up)
#
# Even with the TTL gate, the idle 60 s tick meets an expired 60 s TTL every
# time, so the background worker still spawned once per minute -- and each
# DiskcacheManager spawn leaks parent-side pipe fds that reaping does not
# reclaim (measured 5-7 fds/min on the soak; traced on 2026-11-27 to Dash
# ending jobs through psutil, see app/utils/background_manager.py, and
# fixed there. A thread is still the cheaper design.) The PERIODIC recompute
# therefore runs in a plain daemon THREAD in the main process (the round-2
# start/stop pattern): no process spawn, no pipes, and the probes were
# in-process before round 2 anyway. The thread is held by ReadinessService;
# the gate feeds it the latest config/snapshot (threads cannot read
# dcc.Stores) and the publisher copies its finished results into the Store.
# The background worker remains only for the explicit "Check Everything"
# button, where a spawn per click is fine; its result is adopted into the
# service by adopt_checked_readiness.
# ---------------------------------------------------------------------------


def register_readiness(app, backend_manager):
    # Recompute callback: the ONLY place that runs ReadinessChecker. It writes
    # the shared readiness-state Store; both the header pill (below) and the
    # Preparation-tab checklist render from that Store, so they stay in sync.
    #
    # Backgrounded because the cold path shells out to ``docker info`` (5 s) and
    # ``nextflow -version`` (10 s) plus other probes -- up to ~15-20 s on the
    # first run after a config change. A DiskcacheManager worker keeps the
    # Werkzeug request thread responsive. ``check-readiness-btn`` is a direct
    # Input so the operator's "Check Everything" forces an immediate recompute.
    @app.callback(
        Output("readiness-recompute-due", "data"),
        Input("update-interval", "n_intervals"),
        Input("app-config", "data"),
        Input("check-readiness-btn", "n_clicks"),
        Input("genome-download-complete", "data"),
        State("watchlist-entries-snapshot", "data"),
        State("readiness-recompute-due", "data"),
        State("backend-status", "data"),
        prevent_initial_call=False,
    )
    def gate_readiness_recompute(_n, _config, _clicks, _genome,
                                 watchlist_entries, due, status=None):
        """Main-process gate: feed the probe thread of the readiness service.

        Round 3: the worker had update-interval as a direct Input, so
        DiskcacheManager spawned a process per tick (leaking pipe fds).
        The periodic path now never spawns: this callback submits the
        current config/snapshot to the service, which wakes its daemon
        probe thread when the probe window for those inputs has lapsed or
        a genome event landed; the synchronous publisher below copies the
        thread's finished result into the Store. Only the explicit "Check
        Everything" button still routes to the background worker.
        """
        _reap_spawn_children()
        service = get_readiness_service()
        service.ensure_started()

        trig = None
        try:
            trig = dash.ctx.triggered_id
        except Exception:
            pass

        if trig == "check-readiness-btn":
            # The "Check Everything" worker is not read-only (it builds a
            # genome manager for the page's genome folder), so a page from
            # another computer writes no request; the refusal is stated by
            # refuse_remote_readiness_check (round-4 review, N2).
            if remote_refusal():
                raise PreventUpdate
            return {
                "n": int((due or {}).get("n", 0)) + 1,
                "forced": True,
                "genome": False,
            }

        # The configuration service's configuration, not this tab's copy
        # (Correction C12 of plan 4b): every tab submits the one
        # configuration, so tabs no longer overwrite each other's input.
        # The tab's copy (an Input) still brings the submission at once
        # when it changes. The tab's backend-status gives the run state, so
        # a tick asks the backend for nothing.
        service.submit(config_service().effective_config(status or {}),
                       watchlist_entries,
                       genome_changed=(trig == "genome-download-complete"))
        raise PreventUpdate

    @app.callback(
        Output("toast-message", "data", allow_duplicate=True),
        Input("check-readiness-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def refuse_remote_readiness_check(n_clicks):
        """The refusal of "Check Everything" for a page from another computer
        (C14; round-4 review, N2). Only the click asks: the periodic tick,
        which never starts the worker, says nothing."""
        refused = remote_refusal() if n_clicks else None
        if not refused:
            raise PreventUpdate
        return toast_message(*refused)

    @app.callback(
        Output("readiness-state", "data", allow_duplicate=True),
        Output("readiness-probe-stamp", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        State("readiness-probe-stamp", "data"),
        State("readiness-state", "data"),
        prevent_initial_call="initial_duplicate",
    )
    def publish_probe_result(_n, probe_stamp, prev_state):
        """Publish the readiness service's latest result, deduplicated."""
        latest = get_readiness_service().latest()
        if not latest.checked:
            raise PreventUpdate
        ts = latest.ts
        if isinstance(probe_stamp, dict) and \
                float(probe_stamp.get("ts") or 0.0) >= ts:
            raise PreventUpdate
        stamp = {"fingerprint": latest.fingerprint, "ts": ts}
        new = latest.state
        if readiness_unchanged(prev_state, new):
            return no_update, stamp
        return new, stamp

    @app.callback(
        Output("readiness-state", "data"),
        Output("readiness-probe-stamp", "data"),
        Input("readiness-recompute-due", "data"),
        State("app-config", "data"),
        State("readiness-state", "data"),
        State("watchlist-entries-snapshot", "data"),
        State("readiness-probe-stamp", "data"),
        background=True,
        manager=background_callback_manager,
        # "Check Everything" is 15-20 s of probes on a cold run; without
        # this the click was dead air (round-2 audit, 2026-08-22).
        running=[
            (Output("check-readiness-btn", "disabled"), True, False),
            (Output("check-readiness-btn", "children"),
             [dbc.Spinner(size="sm", spinner_class_name="me-1"),
              "Checking..."],
             [html.I(className="bi bi-arrow-clockwise me-1"),
              "Check Everything"]),
        ],
    )
    def update_readiness_state(due, config,
                               prev_state, watchlist_entries, probe_stamp):
        """Compute readiness and publish it to the shared Store, deduplicated.

        Idle update-interval ticks must not re-run the checker's subprocess
        probes or rewrite the Store -- a Store rewrite re-fires the renderers and
        would re-open the checklist every 30 s, fighting the operator's manual
        collapse. So: a manual "Check Everything" click always recomputes; an
        unchanged config within the TTL skips the recompute entirely; and even
        when we do recompute, an unchanged result returns no_update so the Store
        (and the renderers) stay put.
        """
        from nanometa_live.core.workflow.readiness_checker import ReadinessChecker

        # A genome import/download/delete changes neither config nor watchlist,
        # so the fingerprint/TTL gate below would skip the recompute and the
        # Watchlist-Genomes / BLAST-Databases checks would stay stale. Treat
        # genome-download-complete as a forcing trigger, and reload the (stale)
        # worker-process genome singleton before the checks read it.
        # The gate encodes why the recompute is due; ctx is not consulted
        # here because the only Input is the due Store (round 3).
        genome_set_changed = bool((due or {}).get("genome"))
        forced = bool((due or {}).get("forced"))
        if due is None:
            # Initial fire on app boot: run one baseline recompute.
            forced = False

        if not config:
            # The state carries a stamp of its own, so that the adopter files
            # it under "no-config" and not under the previous inputs' stamp.
            new = empty_readiness_state(NO_CONFIGURATION)
            return (
                no_update if readiness_unchanged(prev_state, new) else new,
                {"fingerprint": readiness_fingerprint(None), "ts": time.time()},
            )

        fingerprint = readiness_fingerprint(config, watchlist_entries)
        now = time.time()
        if not forced and probe_window_is_fresh(probe_stamp, fingerprint, now):
            # Same readiness-relevant config, probed recently: skip the whole
            # recompute, including the docker/nextflow subprocess probes.
            return no_update, no_update

        try:
            # Pass the watchlist snapshot: this callback runs in a background
            # worker where the WatchlistManager singleton is empty, so the
            # watchlist checks would otherwise always report "not enabled".
            report = ReadinessChecker().check_readiness(
                config, watchlist_entries=watchlist_entries,
                reload_genomes=genome_set_changed,
            )
            new = serialize_report(report)
        except Exception as e:
            logging.error(f"Readiness check failed: {e}")
            new = empty_readiness_state(str(e))

        # Always refresh the probe window, even when the report itself is
        # unchanged and readiness-state is left alone below. No renderer reads
        # this Store, so writing it cannot disturb the operator's checklist.
        stamp = {"fingerprint": fingerprint, "ts": now}

        if forced:
            return new, stamp
        return (
            no_update if readiness_unchanged(prev_state, new) else new,
            stamp,
        )

    @app.callback(
        Output("readiness-adopted", "data"),
        Input("readiness-state", "data"),
        State("readiness-probe-stamp", "data"),
        prevent_initial_call=True,
    )
    def adopt_checked_readiness(state, probe_stamp):
        """Hand a worker-computed readiness state to the readiness service.

        The "Check Everything" worker runs in its own OS process, so its
        result reaches the service (and through it the API and the other
        tabs) only through this main-process callback; the probes do not
        run a second time. The fingerprint is the one the worker wrote into
        ``readiness-probe-stamp`` in the same response as the state: the
        inputs it checked, which the tab's configuration may no longer be
        (an Apply while the check ran). Without a stamp naming them nothing
        is adopted. The service refuses a state that is not newer than the
        one it holds, which is every state the publisher above copied from
        it. This callback has its own Output Store because Dash keys
        callbacks on Output plus Inputs: one sharing another's Output and
        Input set would silently replace it.
        """
        # The service's result is shared and opens the Start gate: a state
        # from a page on another computer (which could post any state) is
        # never adopted; that page keeps its own checklist (round-3 review,
        # I1).
        from nanometa_live.app.utils.config_follow import remote_refusal
        if remote_refusal():
            raise PreventUpdate
        fingerprint = (probe_stamp.get("fingerprint")
                       if isinstance(probe_stamp, dict) else None)
        if not isinstance(fingerprint, str) or not fingerprint:
            raise PreventUpdate
        if not isinstance(state, dict) or not get_readiness_service().adopt(
                state, fingerprint):
            raise PreventUpdate
        return state.get("computed_at")

    @app.callback(
        Output("readiness-badge", "children"),
        Output("readiness-badge", "color"),
        Output("readiness-popover-body", "children"),
        Input("readiness-state", "data"),
    )
    def render_readiness_badge(state):
        """Render the header readiness pill from the shared Store (no I/O).

        The label, the note and the level come from ``readiness_badge``,
        which the API sends as well.
        """
        state = state or {}
        checks = state.get("checks") or []
        badge = readiness_badge(state)
        children = [html.I(className=_BADGE_ICON[badge.level]), badge.label]
        color = _BADGE_COLOR[badge.level]
        if not checks:
            note_class = "text-danger small" if badge.level == "unknown" else "text-muted small"
            return children, color, html.Div(badge.note, className=note_class)
        ready = badge.level == "ready"

        popover_items = []
        for c in checks:
            if c.get("passed"):
                icon_cls = "bi bi-check-circle-fill text-success"
            else:
                icon_cls = _SEVERITY_ICON.get(c.get("severity"), "bi bi-dash-circle text-muted")
            popover_items.append(
                html.Div([
                    html.I(className=f"{icon_cls} me-2"),
                    html.Span(c.get("name", ""), className="small"),
                ], className="mb-1", title=c.get("message", ""))
            )
        popover_content = html.Div(popover_items, style={"maxHeight": "300px", "overflowY": "auto"})
        if not ready:
            popover_content = html.Div([
                popover_content,
                html.Hr(className="my-2"),
                html.Div("Click badge to go to Watchlist & Preparation",
                         className="text-muted small fst-italic"),
            ])
        return children, color, popover_content

    app.clientside_callback(
        """
        function(n_clicks, readiness) {
            if (!n_clicks || !readiness) return dash_clientside.no_update;
            if (readiness.ready) return dash_clientside.no_update;
            return "watchlist-tab";
        }
        """,
        Output("tabs", "active_tab", allow_duplicate=True),
        Input("readiness-badge", "n_clicks"),
        State("readiness-state", "data"),
        prevent_initial_call=True,
    )

    # ========================================================================
    # Config Status Badge (Auto-save indicator)
    # ========================================================================

    @app.callback(
        [
            Output("config-status-badge", "children"),
            Output("config-status-badge", "color"),
            Output("config-status-badge", "style"),
        ],
        Input("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_config_badge(config):
        """Show config save status in header badge."""
        from nanometa_live.core.utils.paths import NanometaPaths
        paths = NanometaPaths.from_config(config or {})
        last_session = str(paths.last_session_yaml)
        badge_style = {"fontSize": "0.75rem", "display": "inline-block"}
        if os.path.exists(last_session):
            return "Session saved", "success", badge_style
        return "Not saved", "secondary", badge_style

    # ========================================================================
    # Sample Management Callbacks (Multi-sample/Barcode Support)
    # ========================================================================
