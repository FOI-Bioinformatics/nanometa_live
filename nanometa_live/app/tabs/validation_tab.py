"""
Validation tab callbacks for Nanometa Live v2.1.

Split into BLAST (read validation), minimap2 (coverage validation) and
consensus sub-tab callbacks matching the layout. The shared Store holds the
Validation view (``viewmodels/validation.py``); the sequence-matching
callbacks draw it through ``validation_render`` (plan 3e), the Genome
Coverage callbacks its coverage section and each result's coverage detail,
and the Consensus callbacks the consensus view in its own Store, through
``validation_coverage_render`` (plan 3f).
"""

import logging
from datetime import datetime

from dash import Dash, Input, Output, State, ctx, no_update, ALL
from dash.exceptions import PreventUpdate

from nanometa_live.app.utils.debounce import (
    interval_tick_is_redundant_store, fp_to_store,
)
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.tabs import validation_render as render
from nanometa_live.app.tabs import consensus_helpers as consensus
from nanometa_live.app.tabs import validation_coverage_render as cov
# Pure helpers live in validation_tab_helpers.py; the pagination, selector
# and summary helpers are re-exported for their importers.
from nanometa_live.app.tabs.validation_tab_helpers import (  # noqa: F401
    _CARD_LIST_INITIAL_LIMIT,
    _build_coverage_selector_options,
    _build_paginated_card_list,
    _compute_summary,
    _format_scope_text,
    _format_criteria_text,
    _batch_selector_state,
    build_validation_store,
)
from nanometa_live.viewmodels.validation import validation_csv
from nanometa_live.viewmodels.validation_consensus import gather_consensus

logger = logging.getLogger(__name__)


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
        """The summary of the stored view's coverage section (V13: each
        check once), or the sentence of a selection without results."""
        return cov.summary(cov.coverage_section(data))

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
        """Show or hide the coverage empty state with the section's words:
        the diagnosis in coverage terms, "Coverage Not Run", "No Coverage
        Confirmed" or the sentence of a sample without results (a run that
        could not be screened never reads as one screened and clean)."""
        return cov.empty_state(cov.coverage_section(data, config), config)

    @app.callback(
        Output("coverage-results-container", "children"),
        Input("validation-data-store", "data"),
        Input("coverage-show-all", "data"),
    )
    def update_coverage_cards(data, show_all):
        """The section's cards (V14 metrics, V15 order) with View Coverage."""
        return cov.cards(cov.coverage_section(data), show_all)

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
        """The section's per-sample selector, named by the view (V7);
        preserves the current selection across refreshes."""
        return cov.selector(cov.coverage_section(data), current_value)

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
        """The selected result's coverage detail (``gather_coverage_detail``):
        the cumulative PAF, or the batch's in the single-batch view. The
        parse is kept per file version, so a control change is a memo hit."""
        batch_id = batch_value if view_mode == "batch" and batch_value else None
        return cov.plots(selected_key, min_mapq, depth_threshold, batch_id, config)

    @app.callback(
        Output("download-coverage-report", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("export-coverage-button", "n_clicks"),
        State("validation-data-store", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def export_coverage_report(n_clicks, data, config):
        """Export the stored view's coverage section to CSV (V18).

        Returns ``(download, toast)``; see ``export_blast_report`` -- a failed
        or empty export emits a toast rather than failing silently.
        """
        if not n_clicks or not data:
            return no_update, no_update

        try:
            analysis_name = config.get("analysis_name", "analysis") if config else "analysis"
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            download, toast = cov.export(
                data, config, f"coverage_validation_{analysis_name}_{timestamp}.csv")
            return (no_update, toast) if download is None else (download, no_update)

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
            State("backend-status", "data"),
        ],
        prevent_initial_call=True,
    )
    def load_consensus_data(_fingerprint, selected_sample, _n_intervals,
                            rendered_fp, config, backend_status=None):
        """Store the consensus view of the selection (``gather_consensus``:
        the small statistics files only, never a FASTA; V17's diagnosis
        follows the backend status), each row once.

        Kept off the main validation poll path. Store-backed rendered-fp gate
        for the same reason as ``load_validation_data`` above: the memo must
        ride the response so a lost write self-heals on the next tick.
        """
        if interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint):
            raise PreventUpdate

        from nanometa_live.app.utils.outdir_resolution import (
            resolve_outdir_for_fingerprint,
        )
        results_dir = resolve_outdir_for_fingerprint(config) if config else None
        view = gather_consensus(config=config, backend_status=backend_status,
                                sample=selected_sample, main_dir=results_dir)
        store = consensus.consensus_store(view, results_dir, selected_sample)
        # A failed read is not stamped: the next tick must retry.
        stamped = no_update if view.state == "error" else fp_to_store(_fingerprint)
        return store, stamped

    @app.callback(
        [
            Output("consensus-empty-message", "style"),
            Output("consensus-controls-section", "style"),
            Output("consensus-empty-message", "children"),
        ],
        Input("consensus-data-store", "data"),
    )
    def update_consensus_empty_state(data):
        """Show the controls when the view has rows, else the empty state
        with its cause (V17)."""
        return consensus.consensus_empty_state(data)

    @app.callback(
        [
            Output("consensus-species-selector", "options"),
            Output("consensus-species-selector", "value"),
        ],
        Input("consensus-data-store", "data"),
        State("consensus-species-selector", "value"),
    )
    def populate_consensus_selector(data, current_value):
        """The view's per-sample selector, preserving the selection."""
        return consensus.consensus_selector(data, current_value)

    @app.callback(
        Output("consensus-stats-container", "children"),
        Input("consensus-species-selector", "value"),
        State("consensus-data-store", "data"),
    )
    def update_consensus_stats(selected_key, data):
        """The selected row's statistics badges, levels and caption (V19)."""
        return consensus.consensus_stats(selected_key, data)

    @app.callback(
        Output("download-consensus-fasta", "data"),
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("download-consensus-button", "n_clicks"),
        State("consensus-species-selector", "value"),
        State("consensus-data-store", "data"),
        prevent_initial_call=True,
    )
    def download_consensus_fasta(n_clicks, selected_key, data):
        """The selected row's FASTA, opened only inside validation/consensus/
        of the results folder (V21)."""
        if not n_clicks:
            return no_update, no_update
        try:
            download, toast = consensus.consensus_download(selected_key, data)
            return (no_update, toast) if download is None else (download, no_update)
        except Exception as e:
            log_callback_error("download_consensus_fasta", e)
            return no_update, {
                "title": "Download Failed",
                "message": f"Could not read the consensus FASTA: {e}",
                "color": "danger",
            }
