"""
Validation tab callbacks for Nanometa Live v2.1.

Split into BLAST (read validation) and minimap2 (coverage validation)
sub-tab callbacks matching the two-panel layout. The shared Store holds the
Validation view (``viewmodels/validation.py``); the sequence-matching
callbacks draw it through ``validation_render`` (plan 3e), the Genome
Coverage and Consensus callbacks read its result rows as before.
"""

import os
import logging
from pathlib import Path
from datetime import datetime

from dash import Dash, Input, Output, State, ctx, no_update, html, ALL
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
import pandas as pd

from nanometa_live.app.utils.debounce import (
    interval_tick_is_redundant_store, fp_to_store,
)
from nanometa_live.app.layouts.validation_layout import create_validation_status_card
from nanometa_live.app.components.coverage_plots import (
    create_coverage_depth_figure,
    create_cumulative_coverage_figure,
    create_depth_histogram_figure,
    create_coverage_stats_summary,
    create_empty_coverage_figure,
)
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.tabs.validation_status_helpers import empty_state_view
from nanometa_live.app.tabs import validation_render as render
from nanometa_live.viewmodels.validation import validation_csv

logger = logging.getLogger(__name__)


# Initial visible-card cap for the BLAST and minimap2 result-card
# containers. Closes P1-T07 from
# docs/audit-2026-04-28-throughput-ux.md: a 24-barcode x 5-species run
# produces ~120 cards, which is heavy DOM and pushes initial render
# past the 30-second-scan budget. The first page renders 30 cards;
# operators who want the full list click "Show all".
# Pure helpers extracted to validation_tab_helpers.py; re-exported so the
# callbacks below (and any importers) keep working.
from nanometa_live.app.tabs.validation_tab_helpers import (  # noqa: E402
    _result_card,
    _CARD_LIST_INITIAL_LIMIT,
    _build_coverage_selector_options,
    _build_paginated_card_list,
    sort_results_validated_first,
    watchlist_species_by_taxid,
    _filter_by_method,
    _format_scope_text,
    _format_criteria_text,
    _compute_summary,
    _load_real_coverage,
    _batch_selector_state,
    build_validation_store,
)
from nanometa_live.app.tabs.consensus_helpers import (  # noqa: E402
    build_consensus_selector_options,
    find_consensus_result,
    consensus_stats_badges,
)
from nanometa_live.core.parsers.consensus_parser import (  # noqa: E402
    collect_consensus_results,
    read_consensus_fasta,
)


def register_validation_callbacks(app: Dash):
    """Register callbacks for the validation results tab.

    Args:
        app: Dash application instance.
    """

    # -----------------------------------------------------------------
    # Shared: load validation data
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("validation-sample-scope-note", "children"),
            Output("validation-criteria-note", "children"),
        ],
        [
            Input("selected-sample", "data"),
            Input("app-config", "data"),
        ],
    )
    def update_validation_scope_note(selected_sample, config):
        """Live-update the scope-and-criteria banner so operators always
        see which sample is in view + the active cutoffs.

        Pulls thresholds from the config: ``validation_identity_threshold``
        (post-aggregation identity gate, default 90%),
        ``validation_hit_rate_threshold`` (fraction of reads that must
        hit, default 0.5), and ``minimap2_min_mapq`` (mapq floor,
        default 10). Falls back to the documented defaults when the
        config does not supply a value.
        """
        return _format_scope_text(selected_sample), _format_criteria_text(config)

    @app.callback(
        [
            Output("validation-data-store", "data"),
            Output("validation-rendered-fp", "data"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
            Input("validation-view-mode", "value"),
            Input("validation-batch-selector", "value"),
        ],
        [
            State("validation-rendered-fp", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
        prevent_initial_call=True,
    )
    def load_validation_data(_fingerprint, selected_sample, _n_intervals,
                             view_mode, batch_value, rendered_fp, config,
                             backend_status):
        """Load validation data filtered by the selected sample.

        The Validation tab honours the same sample selector as the
        Dashboard and Organism tabs: when the operator chooses a
        specific barcode, the validation results, summary card, cards,
        and stats table all narrow to that sample. ``All Samples`` (or
        an empty value) returns the full result set so cross-sample
        aggregates still work.

        ``view_mode``/``batch_value`` select cumulative vs a single batch.

        The interval-tick gate uses the STORE-backed rendered-fp memo, not
        the in-process one: the memo rides the same response as the data, so
        a response the browser discards also discards the memo update and
        the next tick rebuilds. With the in-process memo, one lost response
        froze the stale payload for the rest of a quiet realtime run -- the
        2026-08-19 field report's "validation never appears" (the panel kept
        showing the pre-run diagnostic while confirmed results sat on disk).
        """
        batch_id = batch_value if view_mode == "batch" and batch_value else None
        # Interval ticks are a backstop only; skip them when the browser
        # provably holds a payload built from the current fingerprint.
        if interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint):
            raise PreventUpdate

        try:
            return build_validation_store(
                config, backend_status, selected_sample, batch_id
            ), fp_to_store(_fingerprint)

        except Exception as e:
            log_callback_error("load_validation_data", e)
            # Do not stamp the memo on failure -- the next tick must retry.
            return {"results": [], "message": f"Error loading data: {e}",
                    "selected_sample": selected_sample}, no_update

    @app.callback(
        [
            Output("validation-view-controls", "style"),
            Output("validation-batch-selector-col", "style"),
            Output("validation-batch-selector", "options"),
            Output("validation-batch-selector", "value"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("validation-view-mode", "value"),
        ],
        [
            State("app-config", "data"),
            State("validation-batch-selector", "value"),
        ],
    )
    def populate_validation_batch_selector(_fingerprint, view_mode, config, current_value):
        """Show the cumulative/single-batch control only when per-batch outputs
        exist, and populate the batch dropdown. Pure logic in
        ``_batch_selector_state`` (validation_tab_helpers)."""
        return _batch_selector_state(config, view_mode, current_value)

    # =================================================================
    # BLAST sub-tab callbacks
    # =================================================================

    @app.callback(
        Output("blast-summary-container", "children"),
        Input("validation-data-store", "data"),
    )
    def update_blast_summary(data):
        """The summary of the stored view's BLAST-class results, or why
        there are none."""
        return render.summary(render.shown_state(data))

    @app.callback(
        [
            Output("blast-empty-message", "style"),
            Output("blast-empty-message", "children"),
            Output("blast-results-section", "style"),
        ],
        Input("validation-data-store", "data"),
        State("app-config", "data"),
    )
    def update_blast_empty_state(data, config):
        """Show or hide the BLAST empty state with the view's words: the
        diagnosis, "BLAST Not Run", "No BLAST Results" or the sentence of a
        sample without results."""
        return render.empty_state(render.shown_state(data))

    @app.callback(
        Output("blast-results-container", "children"),
        [
            Input("validation-data-store", "data"),
            Input("blast-status-filter", "value"),
            Input("blast-sort-select", "value"),
            Input("blast-show-all", "data"),
        ],
    )
    def update_blast_cards(data, status_filter, sort_by, show_all):
        """Render the stored view's BLAST result cards, filtered and sorted."""
        return render.cards(render.view_from_store(data), status_filter, sort_by,
                            show_all)

    @app.callback(
        Output("blast-show-all", "data"),
        Input("blast-show-all-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def expand_blast_card_list(n_clicks):
        """Flip blast-show-all to True when the operator clicks Show all."""
        return bool(n_clicks)

    @app.callback(
        Output("blast-identity-plot", "figure"),
        Input("validation-data-store", "data"),
    )
    def update_blast_identity_plot(data):
        """The match-quality chart of the stored view."""
        return render.identity_figure(render.view_from_store(data))

    @app.callback(
        Output("blast-stats-table", "rowData"),
        Input("validation-data-store", "data"),
    )
    def update_blast_table(data):
        """The Detailed Results rows of the stored view."""
        return render.table_rows(render.view_from_store(data))

    @app.callback(
        Output("download-blast-report", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("export-blast-button", "n_clicks"),
        State("validation-data-store", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def export_blast_report(n_clicks, data, config):
        """Export the stored view's BLAST results to CSV (``validation_csv``).

        Returns ``(download, toast)``. An export with nothing to export, or
        one that fails, emits a toast on the ``notification-trigger``
        channel so the operator gets explicit feedback instead of a button
        click that silently does nothing.
        """
        if not n_clicks or not data:
            return no_update, no_update

        try:
            view = render.view_from_store(data)
            if view is None or not any(r.method_class == "blast" for r in view.rows):
                return no_update, {
                    "title": "Nothing to Export",
                    "message": "No BLAST validation results are available to export.",
                    "color": "warning",
                }
            analysis_name = config.get("analysis_name", "analysis") if config else "analysis"
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"blast_validation_{analysis_name}_{timestamp}.csv"
            return dict(content=validation_csv(view), filename=filename,
                        type="text/csv"), no_update

        except Exception as e:
            log_callback_error("export_blast_report", e)
            return no_update, {
                "title": "Export Failed",
                "message": f"Could not export the BLAST report: {e}",
                "color": "danger",
            }

    # =================================================================
    # Coverage (minimap2) sub-tab callbacks
    # =================================================================

    @app.callback(
        Output("coverage-summary-container", "children"),
        Input("validation-data-store", "data"),
    )
    def update_coverage_summary(data):
        """Render summary card for minimap2 coverage results."""
        if not data or not data.get("results"):
            message = data.get("message") if data else None
            if not message:
                return ""
            return dbc.Alert([html.I(className="bi bi-info-circle me-2"), html.Span(message)],
                             color="info", className="text-center")

        cov_results = _filter_by_method(data["results"], "minimap2")
        if not cov_results:
            return ""

        counts = _compute_summary(cov_results)
        return create_validation_status_card(
            confirmed=counts["confirmed"],
            partial=counts["partial"],
            low_confidence=counts["low_confidence"],
            no_data=counts["no_data"],
            total=len(cov_results),
            reads_validated=counts["reads_validated"],
            reads_total=counts["reads_total"],
            failed=counts["failed"],
        )

    @app.callback(
        [
            Output("coverage-empty-message", "style"),
            Output("coverage-empty-message", "children"),
            Output("coverage-controls-section", "style"),
        ],
        Input("validation-data-store", "data"),
        State("app-config", "data"),
    )
    def update_coverage_empty_state(data, config):
        """Show or hide the coverage empty state, naming the actual cause.

        Mirrors the BLAST side: classify on the diagnostic ``code`` the store
        carries, not on substrings of the message. Before this, disabled /
        never-ran / running / missing-genome / method-not-selected /
        ran-and-found-nothing all collapsed into "No Coverage Data — run the
        pipeline with minimap2 validation enabled", so a run that could not
        be screened looked exactly like one screened and clean
        (2026-08-18 audit).
        """
        from nanometa_live.app.components.modern_components import EmptyStateMessage

        hidden = {"display": "none"}
        visible = {"display": "block"}

        if not data:
            return visible, EmptyStateMessage(
                title="No Coverage Data",
                message="Waiting for validation data...",
                icon="bi-bar-chart-line",
            ), hidden

        method = str((config or {}).get("validation_method", "") or "").lower()

        if not data.get("results"):
            status = data.get("status") or {}
            message = status.get("message") or data.get("message") \
                or "No minimap2 coverage data available."
            title, icon = empty_state_view(status, message)
            # empty_state_view speaks for BLAST ("No Validation Results");
            # say it in coverage terms when the diagnosis is method-agnostic.
            if title == "No Validation Results":
                title = "No Coverage Data"
                icon = "bi-bar-chart-line"
            if method == "blast":
                return visible, EmptyStateMessage(
                    title="Coverage Not Run",
                    message=(
                        "minimap2 coverage validation was not run for this "
                        "analysis — the validation method is set to 'blast'. "
                        "The BLAST tab shows the read-level results. To add "
                        "genome coverage, set the validation method to 'both' "
                        "(or 'minimap2') in the Configuration tab and re-run."
                    ),
                    icon="bi-bar-chart-line",
                ), hidden
            return visible, EmptyStateMessage(
                title=title, message=message, icon=icon,
            ), hidden

        cov_results = _filter_by_method(data["results"], "minimap2")
        if cov_results:
            return hidden, [], visible
        if method == "blast":
            return visible, EmptyStateMessage(
                title="Coverage Not Run",
                message=(
                    "minimap2 coverage validation was not run — the validation "
                    "method is set to 'blast'. Set it to 'both' (or "
                    "'minimap2') to add genome coverage."
                ),
                icon="bi-bar-chart-line",
            ), hidden
        # Other methods produced results but minimap2 produced none: that is
        # a screened-and-empty state, distinct from never having run.
        return visible, EmptyStateMessage(
            title="No Coverage Confirmed",
            message=(
                "minimap2 ran but confirmed no coverage for the detected "
                "organisms. Other validation results are shown on the BLAST "
                "tab."
            ),
            icon="bi-bar-chart-line",
        ), hidden

    @app.callback(
        Output("coverage-results-container", "children"),
        Input("validation-data-store", "data"),
        Input("coverage-show-all", "data"),
    )
    def update_coverage_cards(data, show_all):
        """Render minimap2 result cards with View Coverage buttons."""
        if not data or not data.get("results"):
            return ""

        results = _filter_by_method(data["results"], "minimap2")
        if not results:
            return ""

        results = sort_results_validated_first(results, "coverage_breadth")
        cards = [
            _result_card(result, show_coverage_button=True, default_method="minimap2")
            for result in results
        ]

        return _build_paginated_card_list(
            cards, show_all=bool(show_all),
            show_all_button_id="coverage-show-all-btn",
        )

    @app.callback(
        Output("coverage-show-all", "data"),
        Input("coverage-show-all-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def expand_coverage_card_list(n_clicks):
        """Flip coverage-show-all to True when the operator clicks Show all."""
        return bool(n_clicks)

    @app.callback(
        [
            Output("coverage-species-selector", "options"),
            Output("coverage-species-selector", "value"),
        ],
        Input("validation-data-store", "data"),
        State("coverage-species-selector", "value"),
    )
    def populate_coverage_selector(data, current_value):
        """Populate species selector from minimap2 validation results.

        Preserves the current selection across auto-refresh intervals. Resolves
        species names from the watchlist (taxid -> name) so an entry whose
        validation JSON lacks a name still shows one instead of a bare taxid.
        """
        return _build_coverage_selector_options(
            data, current_value, species_by_taxid=watchlist_species_by_taxid()
        )

    @app.callback(
        [
            Output("coverage-species-selector", "value", allow_duplicate=True),
            Output("validation-sub-tabs", "active_tab", allow_duplicate=True),
        ],
        Input({"type": "view-coverage-btn", "index": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def handle_view_coverage_click(n_clicks_list):
        """Set coverage selector and switch to coverage sub-tab when a View Coverage button is clicked."""
        if not n_clicks_list or not any(n_clicks_list):
            return no_update, no_update
        triggered = ctx.triggered_id
        if triggered and isinstance(triggered, dict):
            return triggered.get("index", no_update), "coverage-tab"
        return no_update, no_update

    @app.callback(
        [
            Output("coverage-depth-plot", "figure"),
            Output("coverage-cumulative-plot", "figure"),
            Output("coverage-histogram-plot", "figure"),
            Output("coverage-stats-container", "children"),
            Output("coverage-plots-section", "style"),
        ],
        [
            Input("coverage-species-selector", "value"),
            Input("coverage-mapq-filter", "value"),
            Input("coverage-depth-threshold", "value"),
            Input("validation-view-mode", "value"),
            Input("validation-batch-selector", "value"),
        ],
        State("app-config", "data"),
    )
    def update_coverage_plots(selected_key, min_mapq, depth_threshold,
                              view_mode, batch_value, config):
        """Load PAF data and render coverage plots.

        Reads the cumulative PAF by default; in single-batch view it reads the
        preserved per-batch PAF for the chosen batch.
        """
        empty = create_empty_coverage_figure
        hidden = {"display": "none"}
        visible = {"display": "block"}

        if not selected_key:
            return empty(), empty(), empty(), "", hidden

        try:
            min_mapq = int(min_mapq or 0)
        except (ValueError, TypeError):
            min_mapq = 0

        try:
            threshold = int(depth_threshold) if depth_threshold is not None else 10
            if threshold < 1:
                threshold = 1
        except (ValueError, TypeError):
            threshold = 10

        batch_id = batch_value if view_mode == "batch" and batch_value else None
        coverage, load_state = _load_real_coverage(
            selected_key, config, min_mapq, batch_id=batch_id)

        if coverage is None:
            # Name the actual cause: a PAF whose every alignment fails the
            # MAPQ filter is fixed at the on-screen control, not by re-running
            # the pipeline -- the old blanket "No PAF file found" sent the
            # operator to the wrong place.
            if load_state == "filtered":
                empty_msg = (
                    f"Alignments exist, but none has MAPQ >= {min_mapq}. "
                    "Lower the confidence filter above (0 shows all alignments)."
                )
            else:
                empty_msg = ("No PAF file found for this species/sample. Ensure "
                             "minimap2 validation ran and results are in "
                             "validation/minimap2/.")
            placeholder = lambda: create_empty_coverage_figure(
                title="No coverage data",
                message=empty_msg,
            )
            # Keep the section VISIBLE: coverage-stats-container (where this
            # warning lands) and the placeholder figures live inside
            # coverage-plots-section, so hiding the section would blank the tab
            # and swallow the explanation.
            return placeholder(), placeholder(), placeholder(), dbc.Alert(
                empty_msg,
                color="warning",
                className="text-center",
            ), visible

        depth_fig = create_coverage_depth_figure(coverage, threshold=threshold)
        cum_fig = create_cumulative_coverage_figure(coverage)
        hist_fig = create_depth_histogram_figure(coverage)
        stats = create_coverage_stats_summary(coverage)

        return depth_fig, cum_fig, hist_fig, stats, visible

    @app.callback(
        Output("download-coverage-report", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("export-coverage-button", "n_clicks"),
        State("validation-data-store", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def export_coverage_report(n_clicks, data, config):
        """Export minimap2 coverage results to CSV.

        Returns ``(download, toast)``; see ``export_blast_report`` -- a failed
        or empty export emits a toast rather than failing silently.
        """
        if not n_clicks or not data or not data.get("results"):
            return no_update, no_update

        try:
            cov_results = _filter_by_method(data["results"], "minimap2")
            if not cov_results:
                return no_update, {
                    "title": "Nothing to Export",
                    "message": "No minimap2 coverage results are available to export.",
                    "color": "warning",
                }

            df = pd.DataFrame(cov_results)
            analysis_name = config.get("analysis_name", "analysis") if config else "analysis"
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"coverage_validation_{analysis_name}_{timestamp}.csv"

            return dict(content=df.to_csv(index=False), filename=filename, type="text/csv"), no_update

        except Exception as e:
            log_callback_error("export_coverage_report", e)
            return no_update, {
                "title": "Export Failed",
                "message": f"Could not export the coverage report: {e}",
                "color": "danger",
            }

    # -----------------------------------------------------------------
    # BLAST per-read detail (lazy: parses the TSV only on selection)
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("blast-detail-selector", "options"),
            Output("blast-detail-selector", "value"),
        ],
        Input("validation-data-store", "data"),
        State("blast-detail-selector", "value"),
    )
    def populate_blast_detail_selector(data, current_value):
        """The per-read selector of the stored view: its sample sections and
        names (V7), preserving the current choice while it is offered."""
        return render.detail_options(render.view_from_store(data), current_value)

    @app.callback(
        [
            Output("blast-confidence-container", "children"),
            Output("blast-identity-hist", "figure"),
            Output("blast-length-hist", "figure"),
            Output("blast-bitscore-hist", "figure"),
            Output("blast-top-subjects-table", "columnDefs"),
            Output("blast-top-subjects-table", "rowData"),
            Output("blast-perread-table", "columnDefs"),
            Output("blast-perread-table", "rowData"),
            Output("blast-perread-note", "children"),
        ],
        Input("blast-detail-selector", "value"),
        [
            State("validation-data-store", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_blast_detail(selected_key, data, config, backend_status):
        """The per-read detail of the chosen result (``gather_reads``).

        Gated on an explicit selector inside a collapsed accordion, never on
        the poll path; the parse is kept per file version by the view.
        """
        try:
            return render.detail(selected_key, data, config, backend_status)
        except Exception as e:
            log_callback_error("update_blast_detail", e)
            return render.detail(None, None, None)

    @app.callback(
        Output("download-perread-tsv", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("export-perread-button", "n_clicks"),
        State("blast-detail-selector", "value"),
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def export_perread_tsv(n_clicks, selected_key, config, backend_status):
        """Export every read's best hit of the chosen result as TSV."""
        if not n_clicks:
            return no_update, no_update
        try:
            download, toast = render.reads_export(selected_key, config, backend_status)
            if download is None:
                return no_update, toast
            return download, no_update
        except Exception as e:
            log_callback_error("export_perread_tsv", e)
            return no_update, {
                "title": "Export Failed",
                "message": f"Could not export the per-read table: {e}",
                "color": "danger",
            }

    # -----------------------------------------------------------------
    # Consensus sub-tab
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("consensus-data-store", "data"),
            Output("consensus-rendered-fp", "data"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("consensus-rendered-fp", "data"),
            State("app-config", "data"),
        ],
        prevent_initial_call=True,
    )
    def load_consensus_data(_fingerprint, selected_sample, _n_intervals,
                            rendered_fp, config):
        """Load consensus stats (small JSON only) into a dedicated store.

        Kept off the main validation poll path. The FASTA itself is never read
        here -- only on download. Store-backed rendered-fp gate for the same
        reason as ``load_validation_data`` above: the memo must ride the
        response so a lost write self-heals on the next tick.
        """
        if interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint):
            raise PreventUpdate
        stamped = fp_to_store(_fingerprint)

        if not config:
            return {"results": [], "selected_sample": selected_sample}, stamped
        from nanometa_live.app.utils.outdir_resolution import (
            resolve_outdir_for_fingerprint,
        )
        results_dir = resolve_outdir_for_fingerprint(config)
        if not results_dir or not os.path.isdir(results_dir):
            return {"results": [], "selected_sample": selected_sample}, stamped

        try:
            sample = (
                selected_sample
                if selected_sample and selected_sample != "All Samples"
                else None
            )
            results = collect_consensus_results(Path(results_dir), sample=sample)
            payload = []
            for r in results:
                d = r.__dict__.copy()
                d["has_sequence"] = r.has_sequence
                payload.append(d)
            return {"results": payload, "selected_sample": selected_sample}, stamped
        except Exception as e:
            log_callback_error("load_consensus_data", e)
            # No stamp on failure -- the next tick must retry.
            return ({"results": [], "selected_sample": selected_sample},
                    no_update)

    @app.callback(
        [
            Output("consensus-empty-message", "style"),
            Output("consensus-controls-section", "style"),
        ],
        Input("consensus-data-store", "data"),
    )
    def update_consensus_empty_state(data):
        """Show controls when consensus results exist, else the empty state."""
        hidden = {"display": "none"}
        visible = {"display": "block"}
        if data and data.get("results"):
            return hidden, visible
        return visible, hidden

    @app.callback(
        [
            Output("consensus-species-selector", "options"),
            Output("consensus-species-selector", "value"),
        ],
        Input("consensus-data-store", "data"),
        State("consensus-species-selector", "value"),
    )
    def populate_consensus_selector(data, current_value):
        """Populate the consensus species selector, preserving the selection."""
        results = data.get("results") if data else None
        return build_consensus_selector_options(
            results, current_value, species_by_taxid=watchlist_species_by_taxid()
        )

    @app.callback(
        Output("consensus-stats-container", "children"),
        Input("consensus-species-selector", "value"),
        State("consensus-data-store", "data"),
    )
    def update_consensus_stats(selected_key, data):
        """Render the depth-window stats badges for the selected consensus."""
        results = data.get("results") if data else None
        result = find_consensus_result(results, selected_key)
        return consensus_stats_badges(result)

    @app.callback(
        Output("download-consensus-fasta", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("download-consensus-button", "n_clicks"),
        State("consensus-species-selector", "value"),
        State("consensus-data-store", "data"),
        prevent_initial_call=True,
    )
    def download_consensus_fasta(n_clicks, selected_key, data):
        """Stream the selected consensus FASTA to the operator."""
        if not n_clicks:
            return no_update, no_update
        results = data.get("results") if data else None
        result = find_consensus_result(results, selected_key)
        if not result:
            return no_update, {
                "title": "Nothing to Download",
                "message": "Select a species with a consensus sequence first.",
                "color": "warning",
            }
        try:
            content = read_consensus_fasta(result.get("fasta_path", ""))
            if not content:
                return no_update, {
                    "title": "No Consensus",
                    "message": "This organism has no consensus sequence on disk.",
                    "color": "warning",
                }
            sample_id = result.get("sample_id", "sample")
            taxid = result.get("taxid", "0")
            filename = f"{sample_id}_taxid{taxid}_consensus.fasta"
            return dict(content=content, filename=filename, type="text/plain"), no_update
        except Exception as e:
            log_callback_error("download_consensus_fasta", e)
            return no_update, {
                "title": "Download Failed",
                "message": f"Could not read the consensus FASTA: {e}",
                "color": "danger",
            }

