"""
Dashboard tab callbacks for non-technical operators.

This module implements the callback logic for the overview dashboard,
translating technical bioinformatics data into plain language status
information for first responders and laboratory personnel.
"""

import os
import glob
import time
import pandas as pd
from typing import Dict, Any, List, Tuple, Optional
from dataclasses import replace
from datetime import datetime
import logging

from dash import Dash, Input, Output, State, ctx, no_update, html, ALL, MATCH
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.app.tabs.dashboard_helpers import _fingerprint_marks_dir_seen
from nanometa_live.app.utils.countdown import remaining_from_deadline
from nanometa_live.core.utils.alert_engine import get_alert_engine
from nanometa_live.core.utils.pathogen_database import check_for_dangerous_pathogens
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.app.utils.callback_helpers import (
    safe_load_kraken_data,
    format_bp,
    validate_config_and_get_main_dir,
    log_callback_error,
)
from nanometa_live.app.utils.debounce import (
    interval_tick_debounced, interval_tick_is_redundant,
    mark_rendered, triggered_by,
)
from nanometa_live.app.components.modern_components import (
    LastUpdatedBadge,
)
from nanometa_live.app.components.pathogen_alert import (
    CriticalPathogenAlert,
    HighRiskPathogenAlert,
    WatchedSpeciesAlert,
)
from nanometa_live.app.tabs.dashboard_helpers import (
    _species_discovery_df,
    _species_df_to_organisms,
    _check_pathogens_both,
    _count_input_files,
    _make_banner_content,
    _verdict_banner_style,
    augment_attribution_for_unresolved,
    _calculate_overall_status,
    _estimate_quality_score,
    _count_processed_samples,
    _generate_status_display,
    _format_time_elapsed,
    run_status_for_alerts,
    _estimate_pass_rate_from_quality,
    _estimate_classified_rate,
    render_alert_panel,
    build_reference_links,
    compute_detection_confidence,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.config_follow import notification
from nanometa_live.app.utils.remote_gate import register_request_gate
from nanometa_live.app.utils.previous_run import format_duration
from nanometa_live.viewmodels.alerts import (
    attribution_failure_text, build_alert_panel, build_failure_text,
    failed_alert_panel,
)
from nanometa_live.app.tabs.dashboard_render import (
    notice_list_component, notices_badge_colour, quality_card_children,
    sample_table_rows, tile_texts)
from nanometa_live.viewmodels.notices import EMPTY_NOTICES, gather_notices
from nanometa_live.viewmodels.dashboard import (
    gather_dashboard, gather_quality, gather_sample_table, run_start_seconds,
    waiting_elapsed_label, waiting_sentence)
from nanometa_live.viewmodels.organisms import ALL_SAMPLES
from nanometa_live.viewmodels.samples import SampleInfo
from nanometa_live.viewmodels.throughput import ThroughputBuffer
from nanometa_live.viewmodels.run import resolve_run_state
from nanometa_live.viewmodels.verdict import (
    batch_progress_verdict_clause as _batch_progress_verdict_clause,
    gather_verdict,
    resolve_samples,
)
from nanometa_live.app.utils.organisms_memo import get_per_sample_organisms_cached
from nanometa_live.app.app import background_callback_manager

logger = logging.getLogger(__name__)


def _report_taxid(value):
    """The taxid a View Report click names, or None when it names none.

    0 (a card without a taxid) and anything unreadable open nothing,
    where they opened a "TaxID 0" dialog. A watched card's Details id
    ("entry:<manager key>") is no taxid: see ``_watched_entry_key``."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


#: The backend-status keys the general alerts read (run_status_for_alerts).
_ALERT_STATUS_KEYS = ("running", "completed", "files_waiting",
                      "files_processed", "errors")


def _table_samples(config, names):
    """The sample table's samples: each name of the status cache's list
    ("All Samples" left out), in its order."""
    from nanometa_live.core.utils.attribution import is_negative_control
    from nanometa_live.core.utils.sample_labels import display_sample_name
    return [SampleInfo(name=n, display_name=display_sample_name(n),
                       has_output=True,
                       negative_control=is_negative_control(n, config or {}))
            for n in (names or ()) if n != ALL_SAMPLES]


def _watched_entry_key(value):
    """The manager key a watched card's Details id carries
    ("entry:<key>"), or None for any other id."""
    if not (isinstance(value, str) and value.startswith("entry:")):
        return None
    try:
        return int(value.split(":", 1)[1])
    except ValueError:
        return None


def _panel_attribution(main_dir, available_samples, config,
                       dangerous, subthreshold):
    """Per-sample attribution for the alert cards, or {} when nothing hit.

    Applies the same second look the verdict banner does, so a card and
    the banner above it cannot disagree about which barcodes carry a
    detection.
    """
    if not (dangerous or subthreshold):
        return {}
    panel_samples = resolve_samples(main_dir, available_samples)
    taxid_to_samples = get_per_sample_organisms_cached(
        main_dir, panel_samples, config)
    return augment_attribution_for_unresolved(
        main_dir, panel_samples, dangerous + subthreshold,
        taxid_to_samples, config,
    )


def _dash_alert_panel(main_dir, available_samples, config):
    """The alert panel the Dashboard's cards render, or None when the
    aggregate report has no rows; only the load may raise. As in the API's
    ``gather_alert_panel``: a failed attribution gives the cards without
    samples and an ``error``, and a failed card build a panel with no cards,
    the hits' identity sets and an ``error`` (``failed_alert_panel``), so
    the Pathogen Report of an ACTION REQUIRED entry keeps its alarm tone."""
    kraken_df = load_kraken_data(main_dir, "All Samples")
    if kraken_df.empty:
        return None
    detected_organisms = _species_df_to_organisms(
        _species_discovery_df(kraken_df))
    # Attribution only when something is hit (the memoized check answers
    # that for free); an all-clear tick used to pay S kraken loads here
    # unconditionally.
    dangerous, subthreshold = _check_pathogens_both(detected_organisms,
                                                    config)
    error = None
    try:
        taxid_to_samples = _panel_attribution(
            main_dir, available_samples, config, dangerous, subthreshold)
    except Exception as exc:  # noqa: BLE001 - the cards are built without samples
        error = attribution_failure_text(exc)
        logger.error("Dashboard: %s", error)
        taxid_to_samples = {}
    # main_dir lets the panel load validation_results.json so each card
    # can show whether the detection has been validated.
    try:
        panel = build_alert_panel(dangerous, taxid_to_samples, main_dir)
    except Exception as exc:  # noqa: BLE001 - the hits stay known
        # A panel without cards that keeps the hits' identities, as the
        # API's does: the Pathogen Report of an ACTION REQUIRED entry keeps
        # its alarm tone and an alert click states this failure.
        error = build_failure_text(exc)
        logger.error("Dashboard: %s", error)
        return failed_alert_panel(dangerous, error)
    return replace(panel, error=error) if error else panel


def _shown_card(key, config):
    """The alert card a control's number names on the panel the Dashboard
    shows (``card_by_report_key``: its ``report_key``, no other field), or
    None when no shown card carries it."""
    from nanometa_live.viewmodels.alerts import card_by_report_key
    main_dir = resolve_outdir_for_fingerprint(config) if config else ""
    try:
        panel = (_dash_alert_panel(main_dir, None, config) if main_dir
                 else None)
    except Exception as exc:  # noqa: BLE001 - the click is answered anyway
        logger.debug("Alert panel for an alert card's control: %s", exc)
        panel = None
    return card_by_report_key(panel, key) if panel is not None else None


def _card_not_shown(key):
    """The notification of a control whose card the panel no longer shows:
    the sentence the API answers an alert report request for it with."""
    from nanometa_live.viewmodels.pathogen_report import NOT_SHOWN
    logger.info("Alert card control for %s: no shown card carries it", key)
    return {"message": NOT_SHOWN["alert"].format(key=key), "type": "warning",
            "timestamp": datetime.now().isoformat()}


#: The report opening of each View Report id type: the Dashboard's alert
#: cards and the Organisms tab's cards (a watched card's id carries
#: "entry:<key>", the "watched" opening).
_OPENED_FROM = {"pathogen-view-report": "alert",
                "organism-view-report": "organism"}


def _report_outputs(number, opened_from, config, selected_sample):
    """The dialog's 17 outputs for a click: the report view
    (``gather_pathogen_report``) of the number the control carries, read
    with the alert panel the Dashboard's cards show, rendered by
    ``report_dialog_outputs``. A number its control no longer shows (the
    panel or the page changed after the card was drawn) opens the dialog
    with the sentence the API answers that request with."""
    from nanometa_live.app.tabs.dashboard_render import report_dialog_outputs
    from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
    from nanometa_live.viewmodels.pathogen_report import (
        gather_pathogen_report, not_shown_report,
    )
    main_dir = resolve_outdir_for_fingerprint(config) if config else ""
    try:
        panel = (_dash_alert_panel(main_dir, None, config) if main_dir
                 else None)
    except Exception as exc:  # noqa: BLE001 - the dialog opens without it
        logger.debug("Alert panel for the pathogen report: %s", exc)
        panel = None
    report = gather_pathogen_report(
        config=config, main_dir=main_dir, taxid=number,
        sample=selected_sample, snapshot_alerts=panel or EMPTY_ALERT_PANEL,
        opened_from=opened_from)
    if report is None:
        report = not_shown_report(number, opened_from)
    return report_dialog_outputs(report)


def register_dashboard_callbacks(app: Dash):
    """
    Register callbacks for the dashboard tab.

    Args:
        app: Dash application instance

    Callbacks registered:
        - update_dashboard: Main dashboard update (status, metrics, samples, alerts)
        - handle_sample_selection: Handle sample row selection for drill-down
    """

    # ---- Helper: check if dashboard should load data ----
    def _should_load_data(config, status, available_samples):
        """Check if conditions are met to load dashboard data."""
        if not config or not status:
            return False, ""
        visualization_mode = config.get("visualization_only", False)
        pipeline_running = status.get("running", False)
        pipeline_completed = status.get("completed", False)
        has_data = available_samples and len(available_samples) > 1
        main_dir = resolve_outdir_for_fingerprint(config)
        has_results_dir = main_dir and os.path.isdir(os.path.join(main_dir, "kraken2"))
        should_load = visualization_mode or pipeline_running or pipeline_completed or has_data or has_results_dir
        return should_load, main_dir

    def _resolve_samples(main_dir, available_samples):
        """Resolve available_samples, detecting directly if needed."""
        return resolve_samples(main_dir, available_samples)

    # ================================================================
    # D3-pre: Compute overall status once, cache in dcc.Store
    # ================================================================
    @app.callback(
        Output("dashboard-overall-status-cache", "data"),
        [
            Input("results-fingerprint", "data"),
            Input("update-interval", "n_intervals"),
            Input("run-state", "data"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            State("available-samples", "data"),
        ]
    )
    def compute_overall_status_cache(_fingerprint, _n_intervals, _run_state,
                                     config, status, available_samples):
        """Compute overall status once per interval and cache for other callbacks."""
        # A run-state change (e.g. running -> error, or -> completed) must
        # recompute the cache even when no new output files landed: the alert
        # engine's error and completion branches read the run state merged in
        # below (run_status_for_alerts), and the results fingerprint does NOT
        # change on an output-less errored run, so a fingerprint-only gate let
        # the dashboard Alerts panel miss the error (bug audit 2026-11-08,
        # finding 2). The change arrives through the run-state Store, which
        # each tab writes for itself (callbacks/status.py); backend-status
        # stays a State so its every-tick churn does not defeat the gate.
        if (interval_tick_is_redundant(
                    ctx, "dashboard_overall_status", _fingerprint)
                and not triggered_by(ctx, "run-state")):
            raise PreventUpdate
        mark_rendered("dashboard_overall_status", _fingerprint)

        should_load, main_dir = _should_load_data(config, status, available_samples)
        if not should_load:
            return None

        try:
            available_samples = _resolve_samples(main_dir, available_samples)
            pipeline_running = status.get("running", False)
            overall_status = _calculate_overall_status(main_dir, config, available_samples, pipeline_running)
            # The alert engine's run-state inputs (completion, error and
            # backlog alerts) come from the backend status this callback
            # already holds; the general alerts' view reads them.
            overall_status.update(run_status_for_alerts(status))
            # The folder and the sample list the tiles, the table and the
            # general alerts read; the backend status the alerts' view takes
            # (the keys run_status_for_alerts reads), as the cache saw it.
            overall_status["_main_dir"] = main_dir
            overall_status["_available_samples"] = available_samples
            overall_status["_status"] = {k: status.get(k)
                                         for k in _ALERT_STATUS_KEYS}
            return overall_status
        except Exception as e:
            logger.error(f"Error computing overall status cache: {e}", exc_info=True)
            return None

    # ================================================================
    # Zone 1: Verdict Banner callback
    # Merges previous D3a (status) and threat summary into one banner.
    # ================================================================
    @app.callback(
        [
            Output("dashboard-verdict-banner", "children"),
            Output("dashboard-verdict-banner", "style"),
            Output("dashboard-time-elapsed", "children"),
            Output("dashboard-run-state-badge", "children"),
            Output("dashboard-run-state-badge", "color"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("watchlist-tab-state", "data"),
            Input("update-interval", "n_intervals"),
            Input("run-state", "data"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            State("validation-data-store", "data"),
            State("available-samples", "data"),
        ]
    )
    def update_verdict_banner(_fingerprint, watchlist_state, _n_intervals,
                              _run_state, config, status,
                              validation_data, available_samples):
        """Update the clinical verdict banner based on analysis status and pathogen screening."""
        # While the pipeline is running we must re-render every interval tick so
        # the wall-clock auto-stop countdown and elapsed time keep advancing. The
        # fingerprint stops changing once Kraken2 finishes (~5 min) but the run
        # continues through validation, so a fingerprint-only debounce would
        # freeze the countdown. The redundant-render short-circuit therefore
        # applies only when the pipeline is not actively running.
        #
        # A RUN-STATE change also bypasses the gate. backend-status is a State
        # here (as an Input its every-tick churn would defeat the gate), and
        # the session-end files land BEFORE the status poll flips, leaving
        # the fingerprint already quiet. Measured on the 2026-08-19 banner
        # audit: pipeline exit 14:18:59, header "Complete" 14:19:17, banner
        # chip still "ACTIVE" until the render-memo TTL fired at 14:21:23.
        # The change arrives through the run-state Store, which each tab
        # writes for itself when its backend-status changes run state
        # (callbacks/status.py), so the banner follows a start, an end, a
        # stop and a failure at once and in every tab. A module-level memo
        # did this before and was one value for the whole process.
        pipeline_running_now = bool(status and status.get("running"))
        pipeline_error_now = bool(
            status and status.get("pipeline_status") == "error"
        )
        # ERROR bypasses the render gate like ACTIVE does: the first render
        # after a crash lands during the starting->error transition with the
        # data gather skipped, and gating then froze that transitional
        # wording ("produced no results" over a tree full of detections --
        # live drill, 2026-08-24). Re-rendering per tick while in ERROR is
        # a few cache-hit loads; the state is rare and operator-visible.
        if (not pipeline_running_now
                and not pipeline_error_now
                and interval_tick_is_redundant(ctx, "dashboard_verdict_banner", _fingerprint)
                and not triggered_by(ctx, "run-state")):
            raise PreventUpdate
        mark_rendered("dashboard_verdict_banner", _fingerprint)

        pipeline_running = status.get("running", False) if status else False
        pipeline_completed = status.get("completed", False) if status else False
        start_time = status.get("start_time") if status else None
        ended_at = (status.get("ended_at")
                    if status and not pipeline_running else None)
        time_elapsed = _format_time_elapsed(start_time, ended_at)
        last_updated_str = "Last updated " + datetime.now().strftime("%H:%M:%S")
        # U3: realtime-timeout countdown. Surfaced inside the verdict
        # banner's right column when the pipeline is running and the
        # operator configured a timeout. None = render nothing.
        auto_stop_remaining_s = remaining_from_deadline(
            status.get("auto_stop_deadline") if status else None, time.time())

        # Check whether any validation results exist (used for confidence qualifier)
        validation_has_results = bool(
            validation_data and validation_data.get("results")
        )

        run_view = resolve_run_state(config, status)
        run_state, run_state_color = run_view.run_state, run_view.color
        if run_view.from_previous_run:
            time_elapsed = format_duration(run_view.previous_duration_s)

        # The decision inputs, the verdict and its per-sample attribution
        # come from the view model the API also calls.
        result = gather_verdict(
            config=config, status=status,
            dir_seen=_fingerprint_marks_dir_seen(_fingerprint),
            validation_has_results=validation_has_results,
            available_samples=available_samples,
        )
        descriptor = result.descriptor

        return (
            _make_banner_content(
                descriptor.icon, descriptor.icon_color,
                descriptor.title, descriptor.subtitle,
                run_state, time_elapsed,
                sub_color=descriptor.sub_color,
                show_icon_mobile=descriptor.show_icon_mobile,
                last_updated_str=last_updated_str,
                auto_stop_remaining_s=auto_stop_remaining_s,
                icon_extra_class=descriptor.icon_extra_class,
                total_sample_count=result.total_sample_count,
                triggering_pathogens=result.triggering_pathogens,
                triggering_attribution=result.triggering_attribution,
                attribution_failed=result.attribution_failed,
                attribution_note=result.attribution_note,
            ),
            _verdict_banner_style(descriptor.bg_color, descriptor.border_color),
            time_elapsed, run_state, run_state_color
        )

    # ================================================================
    # Zone 3: Quality card callback
    # Replaces the old update_nanoplot_badges callback.
    # ================================================================
    @app.callback(
        Output("dashboard-quality-card-content", "children"),
        Input("results-fingerprint", "data"),
        State("app-config", "data"),
        State("backend-status", "data"),
    )
    def update_quality_card(_fingerprint, config, status):
        """Update the Sample Quality card with Q-score level and value.

        Its only Input is the tab's results-fingerprint, so every invocation
        carries news for the tab and none is debounced: a 2 s process-wide
        debounce here dropped the settled refresh that follows a settling
        one 1 s later, and the same change in a second tab, and this card
        has no interval backstop. The tab's fingerprint can move at most
        once per write of ``sse-tick`` (the bridge writes it at most every
        250 ms) or polling tick; hub events usually come one hub interval
        apart (at least ``StateHub.ACTIVE_TICK_S``), and sooner only after
        a ``StateHub.wake()`` (a start, a stop, a configuration or readiness
        change).
        """

        main_dir = resolve_outdir_for_fingerprint(config) if config else ""
        return quality_card_children(gather_quality(main_dir))

    # ================================================================
    # D3b: Metrics callback (sequences + organisms counts)
    # ================================================================
    @app.callback(
        [
            Output("dashboard-sequences-count", "children"),
            Output("dashboard-organisms-count", "children"),
            Output("dashboard-data-cache", "data"),
        ],
        [
            Input("dashboard-overall-status-cache", "data"),
            # The selected-sample STORE, never the sample-selector component.
            # The selector's options are rebuilt from sample-freshness on
            # every polling tick (the per-sample age pills) and that callback
            # returns no_update for .value, so the component is almost
            # continuously marked pending -- and Dash defers any callback
            # keyed on a pending component's property. Keying these tiles on
            # the component starved them for an entire realtime run:
            # "Sequences Analyzed" and "Species Detected" read 0 while the
            # store held 3,985 reads / 85 organisms and the banner showed 14
            # pathogens above threshold (2026-08-19 multi-pathogen run).
            # Every other tab already follows this Store.
            Input("selected-sample", "data"),
            # Backstop tick: it repairs the tile if the response for a cache
            # update was dropped. Observed live (2026-08-19 banner audit):
            # Sequences Analyzed sat at 12,798 for ~5 minutes mid-run while
            # the cache Store already carried 51,669. A tick with nothing
            # new is skipped by the render memo, so a quiet tab does no
            # load, and the repair comes when the memo's TTL (120 s) lets a
            # tick through, not on the next poll.
            Input("update-interval", "n_intervals"),
        ],
        [
            State("app-config", "data"),
            State("available-samples", "data"),
            # What the memo keys on: the results this tab has seen.
            State("results-fingerprint", "data"),
        ]
    )
    def update_dashboard_metrics(overall_status, selected_dashboard_sample,
                                 _n_intervals, config, available_samples,
                                 fingerprint=None):
        """The two tiles of the selected sample (or of all samples), from
        the Dashboard view. A count the view does not state is "--"."""
        sample = selected_dashboard_sample or ALL_SAMPLES
        fp = fingerprint.get("fp") if isinstance(fingerprint, dict) \
            else fingerprint
        rendered = {"fp": f"{fp}|{sample}"}
        if interval_tick_is_redundant(ctx, "dashboard_metrics", rendered):
            raise PreventUpdate
        mark_rendered("dashboard_metrics", rendered)
        main_dir = (overall_status or {}).get("_main_dir") or (
            resolve_outdir_for_fingerprint(config) if config else "")
        # The tiles do not show the waiting banner, so the run is not
        # described here (toggle_waiting_banner renders the sentence), and
        # the quality card is rendered by update_quality_card.
        view = gather_dashboard(
            config=config, sample=sample, main_dir=main_dir, running=False,
            run_started_at=None, with_quality=False)
        sequences_count, organisms_count = tile_texts(view)
        return sequences_count, organisms_count, {
            "reads": view.sequences_analysed,
            "organisms": view.organisms_found}

    # ================================================================
    # D3c: Sample table callback
    # ================================================================
    @app.callback(
        [
            Output("dashboard-sample-table", "rowData"),
            Output("dashboard-sample-count", "children"),
        ],
        [
            Input("dashboard-overall-status-cache", "data"),
        ],
        State("app-config", "data"),
    )
    def update_dashboard_sample_table(overall_status, config=None):
        """The sample table: one row per sample of the status cache's list,
        built once per (results folder, epoch, list) by the view."""
        if not overall_status:
            return [], "0 samples"
        rows = gather_sample_table(
            config=config, main_dir=overall_status.get("_main_dir", ""),
            samples=_table_samples(
                config, overall_status.get("_available_samples")))
        return sample_table_rows(rows), f"{len(rows)} samples"

    # ================================================================
    # D3d: Alerts panel callback (reads cached overall status)
    # ================================================================
    @app.callback(
        [
            Output("dashboard-alerts-panel", "children"),
            Output("dashboard-alerts-count", "children"),
            Output("dashboard-alerts-count", "color"),
        ],
        [
            Input("dashboard-overall-status-cache", "data"),
        ],
        [
            State("app-config", "data"),
            State("available-samples", "data"),
        ]
    )
    def update_dashboard_alerts(overall_status, config, available_samples):
        """The general alerts list: ``gather_notices``, computed once per
        (results folder, epoch, signature) for Dash and the API alike. The
        sample list is passed as the API passes it ("All Samples" first,
        then the samples in the cache's order), so the two share one
        computation; without a status cache there is no list."""
        if not overall_status:
            notices = EMPTY_NOTICES
        else:
            samples = [s for s in overall_status.get("_available_samples")
                       or available_samples or () if s != ALL_SAMPLES]
            notices = gather_notices(
                config=config, main_dir=overall_status.get("_main_dir", ""),
                status=overall_status.get("_status"),
                available_samples=[ALL_SAMPLES] + samples)
        return (notice_list_component(notices),
                str(notices.counts.get("total", 0)),
                notices_badge_colour(notices))

    @app.callback(
        Output("sample-selector", "value", allow_duplicate=True),
        Input("dashboard-sample-table", "selectedRows"),
        prevent_initial_call=True
    )
    def handle_sample_selection(selected_rows: List[Dict]) -> str:
        """
        Handle sample selection from the dashboard AG Grid table.

        Writes the header dropdown, NOT the ``selected-sample`` store. The grid
        promises "Click a row to filter all tabs to this sample", and the store
        drives most tabs -- but the Dashboard's own metric tiles and the
        Pathogen Report modal read ``sample-selector.value``, and
        update_sample_selector_options never re-asserts that value once the
        option is still valid. Writing the store directly therefore left the
        visible dropdown reading "All Samples (Aggregated)" while the other
        tabs showed one barcode, with no path back to agreement.

        Routing through the dropdown keeps ``update_selected_sample`` the
        single writer of ``selected-sample``, so the two can no longer diverge.

        Args:
            selected_rows: List of selected row data dicts from AG Grid

        Returns:
            Selected sample name
        """
        if not selected_rows:
            return no_update

        try:
            selected_sample = selected_rows[0]["sample"]
            logger.info(f"Dashboard: User selected sample {selected_sample}")
            return selected_sample
        except (IndexError, KeyError) as e:
            logger.error(f"Error handling sample selection: {e}")
            return no_update

    @app.callback(
        Output("dashboard-sample-table", "selectedRows"),
        # The Store, not the dropdown: it mirrors the dropdown (one writer,
        # update_selected_sample) and dashboard callbacks key on it.
        Input("selected-sample", "data"),
        State("dashboard-sample-table", "selectedRows"),
        prevent_initial_call=True,
    )
    def sync_table_selection_to_selector(value, selected_rows):
        """Clear the grid's row selection when the dropdown names another sample.

        Otherwise the row stayed highlighted after the dropdown went back to
        All Samples, and clicking it again changed nothing: AG Grid does not
        re-emit an unchanged selection (live test 2026-11-24).
        """
        if not selected_rows or selected_rows[0].get("sample") == value:
            raise PreventUpdate
        return []

    @app.callback(
        [
            Output("dashboard-pathogen-alert-container", "children"),
            Output("dashboard-pathogen-alert-container", "style")
        ],
        [
            # Mirrors the verdict banner's trigger set. With only the
            # fingerprint as Input, enabling a watchlist on a static
            # results dir (post-run review, the normal audit workflow)
            # never re-ran this callback: the verdict flipped to ACTION
            # REQUIRED while the alert cards stayed hidden forever
            # (2026-08-17 reaudit, live E2E walkthrough).
            Input("results-fingerprint", "data"),
            Input("watchlist-tab-state", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            State("available-samples", "data"),
        ],
        prevent_initial_call=False
    )
    def update_pathogen_alert_panel(
        _fingerprint: Dict[str, Any],
        _watchlist_state: Dict[str, Any],
        _n_intervals: int,
        config: Dict[str, Any],
        status: Dict[str, Any],
        available_samples: Optional[List[str]]
    ) -> Tuple[html.Div, Dict[str, str]]:
        """
        Update the pathogen alert panel with detected dangerous organisms.

        Checks CDC Category A/B/C agents, WHO priority pathogens, and the
        configured watchlist. Per-sample attribution (which barcodes carry
        each pathogen) comes from the shared per-tick organisms memo, and
        only when something is hit.
        """
        # Interval ticks re-render only when the fingerprint moved; direct
        # triggers (fingerprint change, watchlist toggle) always render.
        if interval_tick_is_redundant(ctx, "dashboard_pathogen_alert", _fingerprint):
            raise PreventUpdate
        # Stamp the memo only after the debounce: a debounced tick never
        # reached the screen, and recording it as rendered made every
        # backstop tick for the memo TTL (120 s) skip the refresh. The
        # debounce discards interval ticks only; a change of this tab's
        # fingerprint or watchlist state always renders.
        if interval_tick_debounced(ctx, "dashboard_pathogen_alert", 2000):
            raise PreventUpdate
        mark_rendered("dashboard_pathogen_alert", _fingerprint)

        if not config:
            return html.Div(), {"display": "none"}

        visualization_mode = config.get("visualization_only", False)
        pipeline_running = status.get("running", False) if status else False
        pipeline_completed = status.get("completed", False) if status else False
        main_dir = resolve_outdir_for_fingerprint(config)

        # Only check when we have data
        if not (visualization_mode or pipeline_running or pipeline_completed):
            if not (main_dir and os.path.isdir(main_dir)):
                return html.Div(), {"display": "none"}

        try:
            panel = _dash_alert_panel(main_dir, available_samples, config)
            if panel is None:
                return html.Div(), {"display": "none"}
            return render_alert_panel(panel)

        except Exception as e:
            logger.error(f"Error updating pathogen alert panel: {e}")
            return html.Div(), {"display": "none"}

    @app.callback(
        Output({"type": "attr-popover-body", "taxid": MATCH}, "children"),
        Input({"type": "attr-popover", "taxid": MATCH}, "is_open"),
        State("app-config", "data"),
        State("available-samples", "data"),
        prevent_initial_call=True,
    )
    def fill_attribution_popover(is_open, config, available_samples):
        """Build the attribution popover's per-sample rows ON OPEN.

        The eager version serialized one row per sample per card on every
        tick (17.8k-55k components at 24-96 barcodes x 129 hits, round-2
        audit). The rows come from the shared per-tick organisms memo, so
        opening costs one dict lookup; the popover id carries the resolved
        report taxid the card's chips were built from.
        """
        if not is_open:
            return []
        try:
            taxid = int(ctx.triggered_id.get("taxid"))
        except (TypeError, ValueError, AttributeError):
            raise PreventUpdate
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir:
            raise PreventUpdate
        resolved = _resolve_samples(main_dir, available_samples)
        taxid_to_samples = get_per_sample_organisms_cached(
            main_dir, resolved, config)
        from nanometa_live.app.components.pathogen_alert import (
            attribution_popover_rows,
        )
        return attribution_popover_rows(taxid_to_samples.get(taxid, []))

    # Pattern-matching callbacks for pathogen alert buttons
    @app.callback(
        [
            Output("pathogen-report-modal", "is_open"),
            Output("pathogen-modal-name", "children"),
            Output("pathogen-modal-common-name", "children"),
            Output("pathogen-modal-annotation", "children"),
            Output("pathogen-modal-category", "children"),
            Output("pathogen-modal-bsl", "children"),
            Output("pathogen-modal-reads", "children"),
            Output("pathogen-modal-abundance", "children"),
            Output("pathogen-modal-confidence", "children"),
            Output("pathogen-modal-taxid", "children"),
            Output("pathogen-modal-action", "children"),
            Output("pathogen-modal-action-alert", "color"),
            Output("pathogen-modal-notes", "children"),
            Output("pathogen-modal-references", "children"),
            Output("pathogen-modal-threat-banner", "children"),
            Output("pathogen-modal-detection-meta", "children"),
            Output("pathogen-report-data", "data")
        ],
        [
            # Two id types open the same modal: the Dashboard alert cards
            # ("pathogen-view-report") and the Organisms tab cards
            # ("organism-view-report"). They MUST stay distinct types -- a
            # shared type put duplicate dict ids in the layout whenever an
            # organism appeared on both surfaces, which tore the n_clicks
            # bookkeeping and made real clicks arrive with a None triggered
            # value (swallowed by the spurious-reopen guard below).
            Input({"type": "pathogen-view-report", "taxid": ALL}, "n_clicks"),
            Input({"type": "organism-view-report", "taxid": ALL}, "n_clicks"),
            Input("pathogen-modal-close", "n_clicks"),
            Input("pathogen-modal-acknowledge", "n_clicks"),
        ],
        [
            State("pathogen-report-modal", "is_open"),
            State("pathogen-report-data", "data"),
            State("app-config", "data"),
            State("sample-selector", "value"),
        ],
        prevent_initial_call=True
    )
    def handle_view_report(
        view_clicks: List[Optional[int]],
        organism_clicks: List[Optional[int]],
        close_clicks: Optional[int],
        ack_clicks: Optional[int],
        is_open: bool,
        report_data: dict,
        config: dict,
        selected_sample: str,
    ):
        """
        Handle 'View Report' button clicks on pathogen alerts.

        Opens a modal with detailed pathogen information from the database.
        Also handles modal close and acknowledge actions.
        """
        triggered = ctx.triggered_id

        # Handle close button
        if triggered == "pathogen-modal-close":
            return [False] + [no_update] * 16

        # Handle acknowledge button - close modal and log acknowledgment
        if triggered == "pathogen-modal-acknowledge":
            taxid = report_data.get("taxid", "unknown") if report_data else "unknown"
            name = report_data.get("name", f"TaxID {taxid}") if report_data else f"TaxID {taxid}"
            logger.warning(
                f"PATHOGEN ALERT ACKNOWLEDGED (modal): {name} (TaxID {taxid}) "
                f"at {datetime.now().isoformat()}"
            )
            return [False] + [no_update] * 16

        # Handle view report buttons (either surface)
        all_clicks = list(view_clicks or []) + list(organism_clicks or [])
        if not any(all_clicks):
            return [no_update] * 17

        if not isinstance(triggered, dict):
            return [no_update] * 17

        # Guard against a spurious reopen. The per-pathogen view-report buttons
        # are pattern-matching inputs; when the alert panel refreshes (on the
        # results fingerprint) the buttons are recreated and this callback can
        # fire without a real click (a persisted/re-asserted n_clicks), which
        # reopened the modal after the operator had closed it. A genuine click
        # carries a positive value as the triggered prop; a recreate carries
        # None/0. Bail unless it was a real click.
        triggered_value = ctx.triggered[0].get("value") if ctx.triggered else None
        if not triggered_value:
            return [no_update] * 17

        # The id names the opening and its number: an alert card's report
        # taxid, an Organisms row's taxid, or a watched card's entry key.
        # The view decides the report; a genuine click always opens the
        # dialog, with the report or a sentence that says why there is none.
        clicked = triggered.get("taxid", 0)
        key = _watched_entry_key(clicked)
        if key is not None:
            return _report_outputs(key, "watched", config, selected_sample)
        taxid = _report_taxid(clicked)
        opened_from = _OPENED_FROM.get(triggered.get("type"))
        if taxid is None or opened_from is None:
            return [no_update] * 17
        return _report_outputs(taxid, opened_from, config, selected_sample)

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input({"type": "pathogen-acknowledge", "taxid": ALL}, "n_clicks"),
        State("app-config", "data"),
        prevent_initial_call=True
    )
    def handle_acknowledge_pathogen(n_clicks_list: List[Optional[int]],
                                    config=None):
        """
        Handle 'Acknowledge' button clicks on critical pathogen alerts.

        Logs the acknowledgment for audit purposes.
        """
        if not n_clicks_list or not any(n_clicks_list):
            return no_update

        triggered_id = ctx.triggered_id
        if not triggered_id:
            return no_update

        # The card's number is its report_key; the card it names gives the
        # name (fork entries share an NCBI taxid, and a database node can
        # equal another card's NCBI taxid).
        taxid = triggered_id.get("taxid", 0)
        card = _shown_card(taxid, config)
        if card is None:
            return _card_not_shown(taxid)
        pathogen_name = card.name

        # Log the acknowledgment
        logger.warning(f"PATHOGEN ALERT ACKNOWLEDGED: {pathogen_name} "
                       f"(card {taxid}) at {datetime.now().isoformat()}")

        return {
            "message": f"Alert acknowledged for {pathogen_name}. This action has been logged for audit purposes.",
            "type": "success",
            "timestamp": datetime.now().isoformat()
        }

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input({"type": "pathogen-dismiss", "taxid": ALL}, "n_clicks"),
        State("app-config", "data"),
        prevent_initial_call=True
    )
    def handle_dismiss_pathogen(n_clicks_list: List[Optional[int]],
                                config=None):
        """
        Handle 'Dismiss' button clicks on high-risk pathogen alerts.

        Allows dismissing alerts for pathogens that have been reviewed.
        """
        if not n_clicks_list or not any(n_clicks_list):
            return no_update

        triggered_id = ctx.triggered_id
        if not triggered_id:
            return no_update

        taxid = triggered_id.get("taxid", 0)
        card = _shown_card(taxid, config)
        if card is None:
            return _card_not_shown(taxid)
        pathogen_name = card.name

        # Log the dismissal
        logger.info(f"Pathogen alert dismissed: {pathogen_name} (card {taxid}) "
                    f"at {datetime.now().isoformat()}")

        return {
            "message": f"Alert for {pathogen_name} dismissed. The pathogen will still appear in classification results.",
            "type": "info",
            "timestamp": datetime.now().isoformat()
        }


    @app.callback(
        [
            Output("dashboard-last-updated", "data"),
            Output("dashboard-last-updated-badge", "children")
        ],
        Input("results-fingerprint", "data"),
        [
            State("app-config", "data"),
            State("dashboard-last-updated", "data")
        ]
    )
    def update_data_freshness(fingerprint, config, last_updated):
        """
        Update data freshness timestamp and badge.

        Driven by ``results-fingerprint`` rather than the polling tick
        so the badge reflects when results actually changed on disk.
        Wall-clock-driven updates made the badge wobble forward on
        every tick and the stale check could not fire.
        """
        if not config:
            return None, LastUpdatedBadge(timestamp=None)
        if not fingerprint:
            # Fingerprint store has not produced a value yet; preserve any
            # existing badge instead of stamping a wall-clock time.
            raise PreventUpdate

        now = datetime.now().isoformat()
        update_interval = config.get("update_interval_seconds", 10)
        stale_threshold = update_interval * 2

        # Check staleness against previous timestamp
        stale = False
        if last_updated:
            try:
                last_dt = datetime.fromisoformat(last_updated)
                age_seconds = (datetime.now() - last_dt).total_seconds()
                if age_seconds > stale_threshold:
                    stale = True
            except (ValueError, TypeError):
                pass

        return now, LastUpdatedBadge(timestamp=now, stale=stale)

    # ---- Export Results callbacks ----
    @app.callback(
        Output("report-export-modal", "is_open"),
        Input("dashboard-export-btn", "n_clicks"),
        Input("export-cancel-btn", "n_clicks"),
        Input("export-generate-btn", "n_clicks"),
        State("report-export-modal", "is_open"),
        prevent_initial_call=True
    )
    def toggle_export_modal(open_clicks, cancel_clicks, gen_clicks, is_open):
        trigger = ctx.triggered_id
        if trigger == "dashboard-export-btn":
            return True
        if trigger == "export-cancel-btn":
            return False
        if trigger == "export-generate-btn":
            # Stay open: the background export reports its progress and its
            # terminal status INSIDE this modal. Closing here rendered the
            # status message into a closed modal (round-2 audit).
            return True
        return is_open

    # Main-process gate in front of the export worker, which serves no
    # request (C14 as extended on 2026-12-03; app/utils/remote_gate.py). A
    # refusal is stated as the worker states a failure: in the dialog and
    # as a notification.
    #
    # The request carries the live manager's watchlist, read here in the
    # main process at the click, so the report screens what the verdict
    # screens at that moment. The tab's watchlist-entries-snapshot Store is
    # refreshed only by this tab's watchlist edits and could hold an older
    # list (plan 4c Task 2 review, I1). A failed read travels as a
    # load_error, never as an empty list. The slim rows (about 0.3 kB per
    # entry) are written once per click.
    def _export_request(n_clicks):
        from nanometa_live.api.config_service import get_config_service
        from nanometa_live.core.export.report_inputs import (
            live_watchlist_request)
        # A raise here reaches the worker as a load error, stated in the
        # report and the toast; outside the try it made the click do
        # nothing visible (Task 2 minor, fixed in the final fix wave).
        try:
            service = get_config_service()
            config = service.config() if service is not None else None
        except Exception as exc:  # noqa: BLE001 -- stated, never hidden
            logger.warning("The configuration could not be read for the "
                           "export: %s", exc, exc_info=True)
            return {"clicks": n_clicks,
                    "load_error": f"{type(exc).__name__}: {exc}"}
        return {"clicks": n_clicks, **live_watchlist_request(config)}

    register_request_gate(
        app, button="export-generate-btn", request="export-request",
        refusal_outputs=[
            Output("export-status-message", "children", allow_duplicate=True),
            Output("notification-trigger", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (
            html.Div(f"{refused[0]}: {refused[1]}", className="text-warning mt-2"),
            notification(*refused)),
        accept=_export_request,
    )

    @app.callback(
        [
            Output("export-status-message", "children"),
            Output("notification-trigger", "data", allow_duplicate=True),
        ],
        Input("export-request", "data"),
        State("export-output-dir", "value"),
        State("export-include-raw", "value"),
        State("app-config", "data"),
        # The watchlist the report screens comes in the request, from the
        # live manager at the click (the gate above): the worker's
        # WatchlistManager singleton is empty (CLAUDE.md, "Background
        # callback isolation"), and the tab's snapshot Store can be older.
        # Minutes of raw-file copying (up to the 5 GiB cap) plus chart and
        # report builds ran synchronously on the request thread until
        # round 2.
        background=True,
        manager=background_callback_manager,
        progress=[
            Output("export-progress-area", "style"),
            Output("export-progress", "value"),
            Output("export-progress-label", "children"),
        ],
        running=[
            (Output("export-generate-btn", "disabled"), True, False),
        ],
        # Round 3: Cancel actually cancels. It used to be DISABLED while
        # the export ran (its only job was closing the modal), so a
        # multi-minute 5 GiB copy -- or a dead worker -- left the operator
        # with no exit but a browser refresh.
        cancel=[Input("export-cancel-btn", "n_clicks")],
        prevent_initial_call=True,
    )
    def generate_export(set_progress, request, output_dir, include_raw,
                        config):
        if not request or not config:
            raise PreventUpdate

        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir:
            return html.Div(
                "No results directory configured.",
                className="text-danger"
            ), no_update

        # The destination rule of POST /exports: ~ expanded, a relative
        # folder refused, a folder inside a result folder the export
        # copies refused (final review of plan 4c, S-M2 and S-M4).
        from nanometa_live.core.export.destination import check_destination
        folder, refused = check_destination(output_dir, main_dir)
        if refused:
            return html.Div(refused[1], className="text-danger"), no_update

        def _progress(percent, label):
            set_progress(({"display": "block"}, percent, label))

        try:
            from nanometa_live.core.export.report_generator import (
                ReportGenerator, WatchlistInput)

            watchlist = WatchlistInput.from_request(request)
            generator = ReportGenerator(main_dir, config)
            # Each export writes a new subfolder of the chosen folder, so an
            # earlier export is never overwritten (plan 4c, E3).
            report_path = generator.generate(
                folder,
                watchlist=watchlist,
                include_raw=include_raw,
                progress_cb=_progress,
            )
            # Whatever the report states beside NOT SCREENED (a watchlist
            # not loaded, a screen that failed, no Kraken2 report read) is
            # stated here too, never "Export complete".
            note = generator.unscreened[1]
            if note:
                return html.Div([
                    html.I(className="bi bi-exclamation-triangle-fill "
                                     "text-warning me-2"),
                    f"Report exported to: {report_path}. {note}",
                ], className="text-warning mt-2"), {
                    "title": "Export complete, not screened",
                    "message": f"Report exported to {report_path}. {note}",
                    "color": "warning",
                }
            return html.Div([
                html.I(className="bi bi-check-circle-fill text-success me-2"),
                f"Report exported to: {report_path}"
            ], className="text-success mt-2"), {
                "title": "Export complete",
                "message": f"Report exported to {report_path}",
                "color": "success",
            }
        except Exception as e:
            logger.error("Export failed: %s", e)
            return html.Div(
                f"Export failed: {e}",
                className="text-danger mt-2"
            ), {
                "title": "Export failed",
                "message": str(e),
                "color": "danger",
            }

    # ========================================================================
    # Pathogen Modal Print (clientside)
    # ========================================================================

    app.clientside_callback(
        """
        function(n_clicks) {
            if (n_clicks) {
                window.print();
            }
            return window.dash_clientside.no_update;
        }
        """,
        Output("pathogen-report-data", "data", allow_duplicate=True),
        Input("pathogen-modal-print", "n_clicks"),
        prevent_initial_call=True
    )

    # ========================================================================
    # Pathogen Modal -> Validation tab jump
    # ========================================================================

    @app.callback(
        Output("tabs", "active_tab", allow_duplicate=True),
        Output("pathogen-report-modal", "is_open", allow_duplicate=True),
        Input("pathogen-modal-goto-validation", "n_clicks"),
        prevent_initial_call=True,
    )
    def goto_validation_from_report(n_clicks):
        """Close the report and switch to the Validation tab for the
        confirmatory BLAST/minimap2 results on the detected organism."""
        if not n_clicks:
            return no_update, no_update
        return "validation-tab", False

    # ========================================================================
    # Dashboard Refresh Button
    # ========================================================================

    @app.callback(
        Output("update-interval", "n_intervals", allow_duplicate=True),
        Input("dashboard-refresh-btn", "n_clicks"),
        State("update-interval", "n_intervals"),
        prevent_initial_call=True,
    )
    def manual_dashboard_refresh(n_clicks, current_n):
        """Trigger an immediate data refresh by incrementing the interval counter."""
        if not n_clicks:
            return no_update
        return (current_n or 0) + 1

    # ========================================================================
    # Dashboard Help Modal
    # ========================================================================

    @app.callback(
        Output("dashboard-help-modal", "is_open"),
        [
            Input("dashboard-help-btn", "n_clicks"),
            Input("dashboard-help-close", "n_clicks"),
        ],
        State("dashboard-help-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_help_modal(open_clicks, close_clicks, is_open):
        """Open or close the dashboard help modal."""
        if ctx.triggered_id in ("dashboard-help-btn", "dashboard-help-close"):
            return not is_open
        return is_open

    # Pre-flight checklist removed — readiness checks are in the top bar

    # ========================================================================
    # U4 — Waiting-for-first-batch banner
    # ========================================================================

    @app.callback(
        [
            Output("waiting-banner-container", "style"),
            Output("waiting-banner-elapsed", "children"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("backend-status", "data"),
            Input("update-interval", "n_intervals"),
        ],
    )
    def toggle_waiting_banner(fingerprint, status, _n_intervals):
        """The waiting banner while the view's rule holds
        (``waiting_sentence``: running, before the first batch, within the
        cut-off of the start), with the time since the start; hidden
        otherwise. The first batch is the fingerprint Store's flag."""
        now = time.time()
        started = run_start_seconds(status)
        sentence = waiting_sentence(
            running=bool(status and status.get("running")),
            run_started_at=started, now=now,
            first_batch=bool((fingerprint or {}).get("first_batch_seen")))
        if sentence is None:
            return {"display": "none"}, ""
        elapsed = ("" if started is None
                   else f"elapsed: {waiting_elapsed_label(now - started)}")
        return {"display": "block"}, elapsed

    # ========================================================================
    # U1 — Throughput tile (header)
    # ========================================================================

    @app.callback(
        [
            Output("throughput-tile", "children"),
            Output("throughput-tile", "className"),
            Output("throughput-buffer", "data"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("throughput-buffer", "data"),
            State("backend-status", "data"),
            State("dashboard-overall-status-cache", "data"),
            State("app-config", "data"),
        ],
    )
    def update_throughput_tile(_fp, _n, buffer, status, overall_status, config):
        """The header throughput tile from this tab's buffer
        (``ThroughputBuffer``, kept in the ``throughput-buffer`` Store),
        advanced once per tick with the backend status and the status
        cache's total reads (None when the cache has none: the last total
        is kept). The buffer is reset when the results folder changes."""
        now = time.time()
        buf = ThroughputBuffer.from_store(buffer)
        total = (overall_status or {}).get("total_reads")
        buf.advance(status or {}, now,
                    resolve_outdir_for_fingerprint(config) if config else "",
                    total_reads=total)
        children, class_name = _render_throughput_tile(buf.view(now))
        return children, class_name, buf.to_store()

# Helper functions


def _render_throughput_tile(view):
    """(children, className) of the header throughput tile for a
    ``ThroughputView``."""
    if view.state == "idle":
        return (
            [
                html.I(className="bi bi-speedometer2 me-2"),
                html.Span(view.reads_text, className="me-2"),
                html.Span(view.files_text),
            ],
            "throughput-tile ms-3 small text-muted",
        )
    if view.state == "stalled":
        return (
            [
                html.I(className="bi bi-exclamation-triangle me-2 text-warning"),
                html.Span("Throughput stalled ", className="fw-semibold"),
                html.Span(
                    f"  {view.reads_text}   last data {view.last_data_text}",
                    className="ms-2",
                ),
            ],
            # Amber tokens reused from _verdict_banner_style call sites.
            "throughput-tile ms-3 small fw-semibold throughput-tile-stalled",
        )
    return (
        [
            html.I(className="bi bi-speedometer2 me-2 text-primary"),
            html.Span(view.reads_text, className="fw-semibold me-2"),
            html.Span(view.files_text, className="text-muted"),
        ],
        "throughput-tile ms-3 small",
    )
