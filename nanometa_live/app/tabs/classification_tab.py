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

from nanometa_live.app.utils.callback_helpers import (
    validate_config_and_get_main_dir,
)
from nanometa_live.app.utils.debounce import (
    interval_tick_is_redundant_store,
    render_mark,
)
from nanometa_live.app.tabs.main_tab import _has_output
from nanometa_live.app.tabs.taxonomy_render import render_taxonomy
from nanometa_live.app.utils.config_follow import remote_refusal
from nanometa_live.app.utils.export_dir import export_dir_refusal
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.viewmodels import taxonomy as taxonomy_vm
from nanometa_live.viewmodels.taxonomy import gather_taxonomy


def _text(value):
    """A control value as the text the settings normaliser reads; None stays None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def _raw_settings(view_type, preset, levels, domains, min_reads, max_taxa,
                  color, height):
    """The controls' values as the settings' raw text.

    Dash draws what its Individual Levels box shows: the preset is passed
    as chosen only while the box holds exactly its levels; otherwise (a
    level removed or added under a preset, or an empty box) the box's
    levels are passed under ``custom``, which an empty box turns into the
    configured default hierarchy, as before.
    """
    presets = taxonomy_vm.TAXONOMY_PRESETS
    chosen = [lvl for lvl in (levels or []) if isinstance(lvl, str)]
    ordered = tuple(lvl for lvl in taxonomy_vm.CHART_LEVEL_ORDER if lvl in chosen)
    if preset not in presets or ordered != presets[preset]:
        preset = "custom"
    return {"view": view_type, "preset": preset, "levels": chosen,
            "domains": [d for d in (domains or []) if isinstance(d, str)],
            "min_reads": _text(min_reads), "max_taxa": _text(max_taxa),
            "color": color, "height": _text(height)}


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

        # The floor and its hint are decided in the view model
        # (viewmodels/taxonomy.py), which the API shares.
        floor, placeholder = taxonomy_vm.min_reads_default(config, n, is_aggregate)
        configured = taxonomy_vm.min_reads_default(config, 0, False)[0]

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
        if preset == 'custom':
            return no_update
        presets = taxonomy_vm.TAXONOMY_PRESETS
        return list(presets.get(preset, presets['standard']))

    @app.callback(
        [
            Output("classification-plot", "figure"),
            Output("classification-info-message", "children"),
            Output("classification-plot", "style"),
            # What this tab last drew, written with the drawing (see
            # "Known limits of Phase 3c" in CLAUDE.md).
            Output("classification-rendered-fp", "data"),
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
            # Whether the selected sample produced output, judged as the
            # Organisms tab judges it (main_tab._has_output).
            State("available-samples", "data"),
            State("sample-file-mapping", "data"),
            State("classification-rendered-fp", "data"),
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
        available_samples=None,
        file_mapping=None,
        rendered_fp=None,
    ):
        """Draw the Taxonomy view of the selected sample with the controls' settings.

        The settings are applied by ``normalise_taxonomy_settings`` and the
        view is built by ``gather_taxonomy`` (which the HTTP API serves);
        ``render_taxonomy`` draws it. No loader is called here.

        Returns:
            Tuple of (figure, info_message_children, graph_style,
            the fingerprint drawn)
        """

        if active_tab != "classification-tab":
            raise PreventUpdate

        # An interval tick with nothing new since this tab last drew.
        if interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint):
            raise PreventUpdate

        # A list or None is not a sample name: read All Samples.
        if isinstance(selected_sample, list) or selected_sample is None:
            selected_sample = "All Samples"
        samples = [s for s in (available_samples or []) if s != "All Samples"]
        aggregate = selected_sample == "All Samples"
        settings = taxonomy_vm.normalise_taxonomy_settings(
            _raw_settings(view_type, preset, tax_levels, domains, filter_value,
                          max_taxa_value, color_scheme, chart_height),
            config=config, n_samples=len(samples), aggregate=aggregate)
        view = gather_taxonomy(
            config=config, sample=selected_sample,
            main_dir=validate_config_and_get_main_dir(config) or "",
            settings=settings, n_samples=len(samples),
            has_output=_has_output(selected_sample, available_samples,
                                   file_mapping, config))
        return (*render_taxonomy(view), render_mark(ctx, _fingerprint))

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
        refused = remote_refusal()
        if refused:
            title, sentence, level = refused
            return {"title": title, "message": sentence, "color": level}

        try:
            main_dir = resolve_outdir_for_fingerprint(config)

            # Use provided directory or default to reports/
            if export_dir:
                reports_dir = export_dir
            else:
                reports_dir = os.path.join(main_dir, "reports")

            # Written only inside the results folder (E2), as the QC export.
            problem = export_dir_refusal(main_dir, reports_dir)
            if problem:
                return {"title": "Export Failed", "message": problem,
                        "color": "danger"}

            os.makedirs(reports_dir, exist_ok=True)

            # Set default filename if none provided
            if not filename:
                filename = "classification_plot"

            # Ensure .html extension
            if not filename.endswith(".html"):
                filename += ".html"

            # Save the figure. The rule applies to the final path too: the
            # file name could otherwise leave the results folder ("../x",
            # an absolute path; final review of plan 4c, S-I2).
            output_path = os.path.join(reports_dir, filename)
            problem = export_dir_refusal(main_dir, output_path)
            if problem:
                return {"title": "Export Failed", "message": problem,
                        "color": "danger"}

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

