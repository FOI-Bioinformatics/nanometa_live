"""Reports tab callbacks.

Builds the Reports-tab content from the operator's current results directory:
links to the MultiQC + Nextflow reports (gap 2), the realtime performance panel
(gap 3), and the assembly summary (gap 4). The render is gated on the
results-fingerprint + interval backstop like the other tabs, and only does work
while the Reports tab is active.
"""

from __future__ import annotations

import dash
from dash import Input, Output, State, html, ctx
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.debounce import interval_tick_is_redundant, mark_rendered
from nanometa_live.core.utils.reports_loader import detect_reports
from nanometa_live.core.utils.realtime_stats_loader import load_realtime_stats
from nanometa_live.core.utils.assembly_loader import (
    load_assembly_decisions,
    load_assembly_stats,
)
from nanometa_live.core.utils.taxpasta_loader import load_taxpasta_long
from nanometa_live.app.tabs.reports_helpers import (
    build_pipeline_reports_card,
    build_multiqc_embed,
    build_realtime_performance_panel,
    build_assembly_panel,
    build_taxpasta_panel,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.report_route import report_link
from nanometa_live.viewmodels.assembly import assembly_failed_tasks
from nanometa_live.viewmodels.reports import name_by_taxid


def register_reports_callbacks(app, backend_manager=None):
    @app.callback(
        Output("reports-content", "children"),
        [
            Input("tabs", "active_tab"),
            Input("results-fingerprint", "data"),
            Input("update-interval", "n_intervals"),
        ],
        State("app-config", "data"),
    )
    def render_reports_content(active_tab, _fingerprint, _n_intervals, config):
        # Only do work while the Reports tab is visible.
        if active_tab != "reports-tab":
            raise PreventUpdate
        # Debounce: a tick that found nothing new is a microsecond short-circuit,
        # unless the operator just switched to the tab (then always render).
        if ctx.triggered_id != "tabs" and interval_tick_is_redundant(ctx, "reports_tab", _fingerprint):
            raise PreventUpdate
        mark_rendered("reports_tab", _fingerprint)

        results_dir = ""
        if config:
            results_dir = resolve_outdir_for_fingerprint(config)
        # The links name this tab's folder (report_route.report_link); the
        # render records nothing a request or another tab reads.
        reports = [{**r, "url": report_link(r["key"], results_dir)}
                   for r in detect_reports(results_dir)]
        realtime = load_realtime_stats(results_dir)
        assemblies = load_assembly_stats(results_dir)
        # Off, failed and produced must not render alike (assembly audit, A4).
        assembly_enabled = bool((config or {}).get("enable_assembly")) if config else None
        assembly_failed = assembly_failed_tasks(results_dir)
        assembly_decisions = load_assembly_decisions(results_dir)
        taxpasta_rows = load_taxpasta_long(results_dir)
        taxpasta_names = name_by_taxid(results_dir) if taxpasta_rows else {}
        return html.Div([
            build_realtime_performance_panel(realtime),
            build_taxpasta_panel(taxpasta_rows, taxpasta_names),
            build_assembly_panel(assemblies, enabled=assembly_enabled,
                                 failed_samples=assembly_failed,
                                 decisions=assembly_decisions),
            build_pipeline_reports_card(reports),
            build_multiqc_embed(reports),
        ])
