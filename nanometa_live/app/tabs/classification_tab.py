"""
Classification tab callbacks for Nanometa Live v2.0.

This module combines Sankey and Sunburst visualizations into a single tab
with toggleable views, supporting both per-sample and aggregated analysis.
"""

import os
import logging

from dash import Dash, Input, Output, State, no_update, html, ctx
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.app.utils.callback_helpers import (
    validate_config_and_get_main_dir,
)
from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.utils.debounce import (
    interval_tick_is_redundant,
    mark_rendered,
)
from nanometa_live.app.tabs.kraken2_helpers import (
    COLORS_TABLEAU,
    COLOR_SCHEMES,
    load_kraken2_taxonomy,
    apply_authoritative_taxonomy,
)
from nanometa_live.app.tabs.classification_helpers import (
    create_placeholder_sankey,
    create_sankey_data,
    create_empty_sunburst,
    create_sunburst_data,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint


#: Levels the charts can draw, broadest first. "S1" (subspecies / strain)
#: is offered by the level checklist and the Subspecies Focus preset; the
#: order the callback filtered against had no "S1", so selecting it did
#: nothing (live test 2026-11-24).
CHART_LEVEL_ORDER = ["D", "K", "P", "C", "O", "F", "G", "S", "S1"]


def _watched_taxa(kraken_df):
    """{kraken taxid: 'name (threat level)'} for watched organisms in the report.

    Same matching as the Organisms tab's watched list (taxid, database
    taxid mapping, name). Used to keep watched organisms on the charts and
    outline them; an empty dict when nothing is watched or matching fails.
    """
    try:
        from nanometa_live.app.tabs.main_tab_helpers import filter_detected_species
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager

        detected = filter_detected_species(kraken_df, [])
        if not detected:
            return {}
        # Entry identity is (NCBI taxid, db_taxid): entries that share an
        # NCBI taxid (E. coli / E. coli_E; B. mallei / subsp. mallei) are
        # told apart by their database node, so the node is asked first.
        by_db, by_ncbi = {}, {}
        for entry in get_watchlist_manager().get_active_entries().values():
            if entry.db_taxid:
                by_db.setdefault(int(entry.db_taxid), entry)
            by_ncbi.setdefault(entry.taxid, entry)
        out = {}
        for row in detected:
            entry = (by_db.get(row.get("taxid"))
                     or by_ncbi.get(row.get("ncbi_taxid"))
                     or by_ncbi.get(row.get("taxid")))
            level = getattr(getattr(entry, "threat_level", None), "value", None)
            name = getattr(entry, "name", None) or str(row.get("name", "")).strip()
            out[int(row["taxid"])] = f"{name} ({level})" if level else name
        return out
    except Exception as e:  # noqa: BLE001 - a highlight must never break the chart
        logging.debug("watched-taxa lookup failed: %s", e)
        return {}


def register_classification_callbacks(app: Dash):
    """
    Register callbacks for the unified Classification tab.

    Args:
        app: Dash application
    """

    @app.callback(
        Output("classification-filter-input", "value"),
        Output("classification-filter-input", "placeholder"),
        Output("classification-autoscale-applied", "data"),
        Input("available-samples", "data"),
        Input("selected-sample", "data"),
        State("classification-filter-input", "value"),
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def scale_min_reads_default(available_samples, selected_sample, current_value,
                                config=None):
        """Scale the minimum-DNA-sequences default upward when an
        aggregated 24-barcode view is selected.

        Closes P1-T04 from docs/audit-2026-04-28-throughput-ux.md: a
        per-sample 1-read detection becomes 24 reads in the All-Samples
        aggregate view and survives the static ``min_reads=10`` default,
        producing taxonomic noise chains that look real on the
        Sankey/Sunburst.

        Heuristic: when "All Samples" is selected and >=12 barcodes are
        loaded, set the default floor to ``max(10, 5 * N)``. Only
        applied when the input still holds the static layout default
        of 10, so an operator who typed a custom value keeps it.
        """
        is_aggregate = selected_sample in (None, "All Samples")
        real_samples = [s for s in (available_samples or []) if s != "All Samples"]
        n = len(real_samples)

        # The operator's configured floor, which the layout cannot apply
        # itself (it is built without config). `default_reads_per_level` is
        # documented as "minimum reads to display at each level" and was read
        # by nothing at all: the layout hardcoded 10 and so did this callback,
        # so setting it in config.yaml had no effect anywhere.
        try:
            configured = int((config or {}).get("default_reads_per_level") or 10)
        except (TypeError, ValueError):
            configured = 10
        configured = max(1, configured)

        # Recommended floor is independent of which view is selected --
        # operator can see it in the placeholder even when looking at a
        # single sample. max() so a configured floor is never lowered by the
        # heuristic; it is a floor, not a suggestion.
        floor = max(configured, 5 * n) if n >= 12 else configured
        placeholder = f"min reads ({floor} recommended at {n} samples)" if n >= 12 \
            else f"min reads ({configured} default)"

        # "Untouched" now means the layout default OR the configured value --
        # otherwise seeding the control from config would immediately look
        # like an operator edit and block the aggregate scaling below.
        untouched = current_value in (None, 10, configured)
        if is_aggregate and n >= 12 and untouched:
            # Announce the programmatic rewrite so update_classification_plot
            # re-renders with the new floor. That callback reads the input as
            # State (deliberately -- the Apply button owns manual edits), and
            # both callbacks share the selected-sample trigger, so on a sample
            # switch the plot captured the PRE-scaling value: the box read 120
            # while the Sankey was still drawn at 10, which is exactly the
            # taxonomic noise chain this scaling exists to suppress. Nothing
            # reconciled them afterwards on a quiet outdir.
            return floor, placeholder, {"floor": floor, "sample": selected_sample}
        # Only update the placeholder hint, leave value as-is.
        return (
            current_value if current_value is not None else configured,
            placeholder,
            no_update,
        )

    @app.callback(
        Output("classification-levels-input", "value"),
        Input("classification-level-preset", "value"),
        prevent_initial_call=False
    )
    def update_levels_from_preset(preset):
        """
        Sync the multi-select levels dropdown with the selected preset.

        Args:
            preset: Selected preset value

        Returns:
            List of taxonomy levels corresponding to the preset
        """
        presets = {
            'standard': ['P', 'C', 'O', 'F', 'G', 'S'],
            'overview': ['D', 'K', 'P', 'C'],
            'species_focus': ['F', 'G', 'S'],
            'clinical': ['F', 'G', 'S'],
            'full': ['D', 'K', 'P', 'C', 'O', 'F', 'G', 'S'],
            # Subspecies below species, for databases that resolve them
            # (e.g. F. tularensis holarctica vs tularensis -- Type B vs A).
            'subspecies_focus': ['G', 'S', 'S1'],
        }
        if preset == 'custom':
            return no_update
        return presets.get(preset, ['P', 'C', 'O', 'F', 'G', 'S'])

    @app.callback(
        [
            Output("classification-plot", "figure"),
            Output("classification-info-message", "children"),
            Output("classification-plot", "style"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("apply-classification-settings", "n_clicks"),
            Input("classification-view-type", "value"),
            Input("selected-sample", "data"),  # Sample changes trigger updates
            Input("classification-levels-input", "value"),  # CRITICAL FIX: Level changes trigger updates
            Input("classification-level-preset", "value"),  # CRITICAL FIX: Preset changes trigger updates
            Input("classification-color-scheme", "value"),  # Color scheme selection
            Input("classification-max-taxa", "value"),  # Max taxa per level filter
            Input("classification-chart-height", "value"),  # Chart height control
            # Domains redraw at once, like levels and presets; as a State
            # they waited for the Apply button beside the min-reads box.
            Input("classification-domains-input", "value"),
            # Programmatic min-reads rescale (see scale_min_reads_default). The
            # filter input itself stays a State so manual edits still wait for
            # Apply; only the auto-scaled floor forces a re-render.
            Input("classification-autoscale-applied", "data"),
            Input("update-interval", "n_intervals"),  # Polling backstop
            # Tab-aware rendering (round-2 audit): the Sankey/Sunburst is
            # pure display; skip while the Taxonomy tab is hidden.
            # Detection callbacks are NEVER gated this way.
            Input("tabs", "active_tab"),
        ],
        [
            State("classification-filter-input", "value"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_classification_plot(
        _fingerprint,
        filter_clicks,
        view_type,
        selected_sample,
        tax_levels,       # Now an Input - triggers on change
        preset,           # Now an Input - triggers on preset selection
        color_scheme,     # Color scheme selection
        max_taxa_value,   # Max taxa per level filter
        chart_height,     # Chart height control
        domains,          # Life domains (Input: redraws at once)
        _autoscale,       # Programmatic min-reads rescale
        _n_intervals,     # Polling backstop
        active_tab,       # Tab-aware rendering gate
        filter_value,     # State
        config,
        status,
    ):
        """
        Update classification visualization based on view type and filters.

        Switches between Sankey and Sunburst based on view_type selection.
        Supports per-sample and aggregated data views.

        Returns:
            Tuple of (figure, info_message_children, graph_style)
        """

        if active_tab != "classification-tab":
            raise PreventUpdate

        # Debounce interval-triggered refreshes
        if interval_tick_is_redundant(ctx, "classification_plot", _fingerprint):
            raise PreventUpdate
        mark_rendered("classification_plot", _fingerprint)

        # Style constants for showing/hiding the graph
        graph_visible = {"width": "100%"}
        graph_hidden = {"width": "100%", "display": "none"}

        # Empty state for when no data is available
        empty_state = EmptyStateMessage(
            title="No Classification Data Yet",
            message="This view will show how detected organisms are grouped and "
                    "related once analysis results are available. "
                    "Check that a sample is selected and the pipeline is running.",
            icon="bi-diagram-3"
        )

        # Helper to create a minimal empty figure (used when graph is hidden)
        def _empty_figure():
            fig = go.Figure()
            fig.update_layout(
                height=50,
                margin=dict(l=0, r=0, t=0, b=0),
                xaxis=dict(visible=False),
                yaxis=dict(visible=False),
            )
            return fig

        # Validate config and get output directory using centralized helper
        main_dir = validate_config_and_get_main_dir(config)
        if not main_dir or not os.path.isdir(main_dir):
            return _empty_figure(), empty_state, graph_hidden

        # CRITICAL FIX: Ensure selected_sample is a string, not a list
        # If it's a list, it means parameters are mismatched - use default
        if isinstance(selected_sample, list) or selected_sample is None:
            logging.warning(f"selected_sample has wrong type: {type(selected_sample)} = {selected_sample}")
            logging.debug(f"  filter_value={filter_value}, domains={domains}, tax_levels={tax_levels}")
            selected_sample = "All Samples"  # Use safe default

        # Set defaults
        filter_value = filter_value or 10
        domains = domains or ["Bacteria", "Archaea", "Eukaryota", "Viruses"]

        # Process max_taxa parameter
        max_taxa = int(max_taxa_value) if max_taxa_value else 10
        if max_taxa == 0:
            max_taxa = 9999  # Effectively no limit

        if not tax_levels:
            tax_levels = config.get("default_hierarchy_letters", ["D", "C", "G", "S"])

        # Keep only valid taxonomy levels, broadest first
        tax_levels = [level for level in CHART_LEVEL_ORDER if level in tax_levels]

        try:
            # Load Kraken2 data (per-sample or aggregated)
            logging.debug(f"Loading Kraken data for sample='{selected_sample}' (type={type(selected_sample)})")
            kraken_df = load_kraken_data(main_dir, selected_sample)

            if kraken_df.empty:
                return _empty_figure(), empty_state, graph_hidden

            # Replace indentation-derived parent_taxid with authoritative values
            # from the Kraken2 database's inspect.txt. Per-sample reports from
            # PlusPFP can have out-of-order nodes that break the indentation
            # parser; inspect.txt is always in correct DFS order.
            kraken_db_path = config.get("kraken_db", "") if config else ""
            if kraken_db_path:
                taxonomy = load_kraken2_taxonomy(kraken_db_path)
                if taxonomy:
                    kraken_df = apply_authoritative_taxonomy(kraken_df, taxonomy)

            # Colour: "lineage" (default) colours by branch; the named
            # palettes colour by rank, as before.
            color_mode = "lineage" if (color_scheme or "lineage") == "lineage" else "rank"
            color_palette = COLOR_SCHEMES.get(color_scheme or "tableau", COLORS_TABLEAU)
            # Watched organisms stay on the chart whatever the filters and
            # are outlined; a select agent at 100 reads vanished under the
            # auto-scaled floor of 120 reads.
            protected = _watched_taxa(kraken_df)

            # Generate visualization based on type
            if view_type == "sunburst":
                figure = create_sunburst_data(
                    kraken_df, domains, tax_levels, filter_value, config, color_palette,
                    max_taxa_per_level=max_taxa, chart_height=chart_height,
                    color_mode=color_mode, protected_taxa=protected)
                if figure is None:
                    return create_empty_sunburst("No data matches the selected filters"), None, graph_visible
                return figure, None, graph_visible
            else:  # sankey
                figure = create_sankey_data(
                    kraken_df, domains, tax_levels, filter_value, max_taxa, chart_height,
                    color_palette, color_mode=color_mode, protected_taxa=protected)
                if figure is None:
                    return create_placeholder_sankey("No data matches the selected filters"), None, graph_visible
                return figure, None, graph_visible

        except Exception as e:
            logging.error(f"Error updating classification plot: {e}")
            if view_type == "sunburst":
                return create_empty_sunburst(f"Error: {str(e)}"), None, graph_visible
            else:
                return create_placeholder_sankey(f"Error: {str(e)}"), None, graph_visible

    # NOTE: toggle_levels_visibility callback removed (Dash 4 cleanup).
    # It always returned {"display": "block"} regardless of input.
    # The classification-levels-container should have style={"display": "block"}
    # set directly in the layout instead.

    @app.callback(
        Output("classification-help-section", "children"),
        Input("classification-view-type", "value"),
    )
    def update_help_section(view_type):
        """Update help section to show guidance for the selected visualization."""
        if view_type == "sunburst":
            chart_help = [
                html.H6("Reading the Sunburst Chart", className="fw-bold mb-2"),
                html.Ul([
                    html.Li([html.Strong("Center: "), "Broadest categories (Domain)"]),
                    html.Li([html.Strong("Outer rings: "), "More specific classifications (toward Species)"]),
                    html.Li([html.Strong("Slice size: "), "Proportion of DNA sequences - larger = more abundant"]),
                    html.Li([html.Strong("Click slices: "), "Zoom in to explore sub-categories"]),
                ], className="mb-1"),
                html.Small("Best for seeing overall community structure and relative abundances at a glance.",
                           className="text-muted"),
            ]
        else:
            chart_help = [
                html.H6("Reading the Sankey Diagram", className="fw-bold mb-2"),
                html.Ul([
                    html.Li([html.Strong("Left side: "), "Broad classification categories (Domain, Class)"]),
                    html.Li([html.Strong("Right side: "), "Specific organisms (Genus, Species)"]),
                    html.Li([html.Strong("Flow width: "), "Number of DNA sequences - wider = more abundant"]),
                    html.Li([html.Strong("Follow paths: "), "Trace classification from general to specific"]),
                ], className="mb-1"),
                html.Small("Best for understanding how the analysis classified your sequences step-by-step.",
                           className="text-muted"),
            ]

        return dbc.Accordion([
            dbc.AccordionItem(
                dbc.Row([
                    dbc.Col(chart_help, md=7),
                    dbc.Col([
                        html.H6([html.I(className="bi bi-lightbulb me-2"), "Tips"], className="fw-bold mb-2"),
                        html.Ul([
                            html.Li("Increase 'Minimum DNA Sequences' to focus on abundant organisms"),
                            html.Li("Try both views for different perspectives on the same data"),
                            html.Li("Use the Export button to save for reports"),
                        ], className="mb-0", style={"fontSize": "0.9rem"})
                    ], md=5),
                ]),
                title="How to Read This Visualization",
            )
        ], start_collapsed=True, className="mb-4")

    @app.callback(
        Output("classification-export-modal", "is_open"),
        [
            Input("export-classification-button", "n_clicks"),
            Input("confirm-classification-export", "n_clicks"),
            Input("cancel-classification-export", "n_clicks"),
        ],
        State("classification-export-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_export_modal(export_clicks, confirm_clicks, cancel_clicks, is_open):
        """Toggle the export modal."""
        if export_clicks or confirm_clicks or cancel_clicks:
            return not is_open
        return is_open

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("confirm-classification-export", "n_clicks"),
        [
            State("classification-export-filename", "value"),
            State("classification-export-dir", "value"),
            State("classification-plot", "figure"),
            State("app-config", "data"),
        ],
        prevent_initial_call=True,
    )
    def export_classification_plot(n_clicks, filename, export_dir, figure, config):
        """Export the classification plot as an HTML file."""
        if not n_clicks or not figure:
            return no_update

        try:
            main_dir = resolve_outdir_for_fingerprint(config)

            # Use provided directory or default to reports/
            if export_dir:
                reports_dir = export_dir
            else:
                reports_dir = os.path.join(main_dir, "reports")

            os.makedirs(reports_dir, exist_ok=True)

            # Set default filename if none provided
            if not filename:
                filename = "classification_plot"

            # Ensure .html extension
            if not filename.endswith(".html"):
                filename += ".html"

            # Save the figure
            output_path = os.path.join(reports_dir, filename)

            import plotly.io as pio
            pio.write_html(figure, file=output_path, auto_open=False)

            return {
                "title": "Export Successful",
                "message": f"Classification plot exported to {output_path}",
                "color": "success",
            }

        except Exception as e:
            logging.warning(f"Failed to export classification plot: {e}", exc_info=True)
            return {
                "title": "Export Failed",
                "message": f"Failed to export plot: {str(e)}",
                "color": "danger",
            }

    # Note: Sankey label repositioning is handled by a MutationObserver
    # in assets/custom.js (workaround for plotly.js#7445).

