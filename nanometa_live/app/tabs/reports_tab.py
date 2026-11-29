"""Reports tab callbacks.

Renders the Reports view of the operator's current results directory
(``viewmodels.reports.gather_reports``, the view the HTTP API serves at
``GET /reports``): the live performance card, the standardized abundance,
the assembly card, the pipeline reports and the embedded MultiQC report.
The render is gated on the results-fingerprint + interval backstop like the
other tabs, and only does work while the Reports tab is active.
"""

from __future__ import annotations

from dash import Input, Output, State, ctx
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.debounce import interval_tick_is_redundant, mark_rendered
from nanometa_live.app.tabs.reports_helpers import render_reports
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.report_route import report_link
from nanometa_live.viewmodels.reports import gather_reports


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

        results_dir = resolve_outdir_for_fingerprint(config) if config else ""
        # The view of the tab's folder; its links name that folder
        # (report_route.report_link), and the render records nothing a
        # request or another tab reads.
        view = gather_reports(config=config, main_dir=results_dir)
        return render_reports(view, lambda key: report_link(key, results_dir))
