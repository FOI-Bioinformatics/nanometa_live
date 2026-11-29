"""
Quality Control (QC) tab callbacks for Nanometa Live v2.0.

This module defines the callbacks for the QC tab, which displays quality metrics
and processing statistics with multi-sample/barcode support.
"""

import os
import logging
import pandas as pd
import time
import json
import glob
from datetime import datetime

from dash import Dash, Input, Output, State, html, no_update, ctx
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
import plotly.express as px

from nanometa_live.core.utils.chopper_counts import load_chopper_counts
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.qc_loaders import (
    get_qc_stats,
    load_fastp_card_payloads,
    load_fastp_data,
    load_seqkit_stats,
    sample_statistics_records,
    summarize_seqkit_rows,
)
from nanometa_live.app.components.organism_components import (
    BaseQualityCard,
    ReadStatisticsCard
)
from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.callback_helpers import (
    validate_config_and_get_main_dir,
    log_callback_error,
    get_classification_stats,
)
from nanometa_live.app.utils.debounce import (
    should_skip_update, interval_tick_is_redundant,
    interval_tick_is_redundant_store, fp_to_store,
    mark_rendered,
)


# Stage-strip + amplicon-mode pure helpers extracted to qc_tab_helpers.py;
# re-exported so the callbacks below (and any importers) keep working.
from nanometa_live.app.tabs.qc_tab_helpers import (  # noqa: E402
    _build_stage_strip_slot,
    _is_amplicon_mode,
    _build_stage_strip,
    _build_stage_strip_empty,
    _get_empty_qc_figures,
    _kreport_sample_name,
    compute_qc_stat_lines,
    with_read_set_note,
    build_qc_figures,
    aggregate_fastp_read_stats,
    qc_guidance_issues,
    seqkit_plot_rows,
    fastp_quality_rates,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint


def _fastp_files_for_sample(fastp_dir: str, selected_sample):
    """FASTP reports belonging to ``selected_sample``, or all of them.

    The QC cards take ``selected-sample`` as an Input and label themselves
    with it, but globbed the whole directory and summed everything -- so they
    reported the all-samples total under a single sample's name. Worst on a
    sample that produced nothing: it was credited with the other barcodes'
    bases while every other tile correctly showed zero.

    ``None`` and "All Samples" mean the aggregate view, which is legitimate;
    anything else is scoped.
    """
    if not selected_sample or selected_sample == "All Samples":
        return sorted(glob.glob(os.path.join(fastp_dir, "*.fastp.json")))

    # Match "<sample>.fastp.json" exactly rather than by prefix, so barcode1
    # does not pick up barcode10's report.
    exact = os.path.join(fastp_dir, f"{selected_sample}.fastp.json")
    return [exact] if os.path.isfile(exact) else []


def _kraken_total(main_dir, sample):
    """Reads Kraken2 classified or left unclassified for this selection."""
    kraken_df = load_kraken_data(main_dir, sample)
    if kraken_df is None or kraken_df.empty:
        return 0
    classified, unclassified, _ = get_classification_stats(kraken_df)
    return classified + unclassified


def _seqkit_card_note(card, source, seqkit_reads, main_dir, sample):
    """A SeqKit-sourced card with the reads it describes named under it."""
    if source != "seqkit" or not seqkit_reads:
        return card
    return with_read_set_note(card, seqkit_reads, _kraken_total(main_dir, sample))


#: Measures the table's view reads that today's grid rows do not carry.
_VIEW_ONLY_MEASURES = ("qc_reads", "kraken_reads_cumul", "kraken_reads_latest")


def _dash_table_records(main_dir):
    """Today's per-sample grid rows, built from the loader's measures.

    The status words and symbols are ``viewmodels/qc_table``'s, applied to
    the zero-filled measures the grid has always shown (a rate without
    Kraken2 reads counts as 0% here: C3, corrected in the view). Task 10
    renders the view instead.
    """
    from nanometa_live.viewmodels import qc_table

    rows = []
    for rec in sample_statistics_records(main_dir):
        row = {k: v for k, v in rec.items() if k not in _VIEW_ONLY_MEASURES}
        code = qc_table.table_status(rec["classified_rate_cumul_num"],
                                     rec["reads_cumul"])
        row["status"] = (f"{qc_table.STATUS_GLYPHS[code]} "
                         f"{qc_table.STATUS_LABELS[code]}")
        row["classified_rate_cumul"] = f"{rec['classified_rate_cumul_num']}%"
        row["classified_rate"] = row["classified_rate_cumul"]
        row["classified_rate_latest"] = (
            f"{rec['classified_rate_latest_num']}%" if rec["reads_latest"] > 0
            else "N/A")
        rows.append(row)
    return pd.DataFrame(rows).to_dict("records") if rows else []


def register_qc_callbacks(app: Dash):
    """
    Register callbacks for the QC tab.

    Args:
        app: Dash application
    """

    # =========================================================================
    # QC PLOTS (Processing Graphs)
    # =========================================================================

    @app.callback(
        [
            Output("cumul-reads-graph", "figure"),
            Output("cumul-bp-graph", "figure"),
            Output("reads-graph", "figure"),
            Output("bp-graph", "figure"),
        ],
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
            # Tab-aware rendering (round-2 audit): pure display work for a
            # possibly-hidden tab. Switching here fires this Input and
            # renders the latest fingerprint. Detection callbacks are
            # NEVER gated this way (see test_tab_gating).
            Input("tabs", "active_tab"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_qc_plots(_fingerprint, selected_sample, _n_intervals, active_tab, config, status):
        """
        Update the QC plots based on actual processed data from FASTP/Kraken2.

        Shows actual reads and base pairs that passed through the pipeline,
        ordered by file modification time to show processing progress.
        """
        if active_tab != "qc-tab":
            raise PreventUpdate
        if interval_tick_is_redundant(ctx, "qc_plots", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_plots", _fingerprint)

        # Check if we have valid config and main_dir
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return _get_empty_qc_figures()

        try:
            fastp_dir = os.path.join(main_dir, "fastp")
            seqkit_dir = os.path.join(main_dir, "seqkit")
            kraken_dir = os.path.join(main_dir, "kraken2")

            # Collect actual processed data from FASTP, seqkit, or Kraken2
            sample_data = []

            # Try FASTP first (most detailed). Routed through the
            # cached per-sample loader so concurrent QC callbacks share
            # one parse per tick (P1-T01).
            if os.path.exists(fastp_dir):
                from nanometa_live.core.utils.qc_loaders import (
                    load_fastp_per_sample,
                )
                for row in load_fastp_per_sample(main_dir):
                    sample_data.append({
                        "Sample": row["sample"],
                        "Time": datetime.fromtimestamp(row["mtime"]),
                        "Reads": row["reads_after"],
                        "Bp": row["bases_after"],
                    })

            # Fallback to seqkit stats if no FASTP (chopper QC tool)
            if not sample_data and os.path.exists(seqkit_dir):
                seqkit_df = load_seqkit_stats(main_dir)
                if not seqkit_df.empty and 'num_seqs' in seqkit_df.columns:
                    sample_data.extend(seqkit_plot_rows(seqkit_df, seqkit_dir))

            # Last resort: use Kraken2 reports.
            #
            # The plain "*.kraken2.report.txt" glob also matches the per-batch
            # reports ("<sample>_batch3.kraken2.report.txt"), which are
            # cumulative snapshots of the same reads. Summing them alongside
            # the end-of-run report double-counts the cumulative charts and
            # invents phantom samples, because the name derivation below only
            # strips the report suffix and not "_batchN". _is_standard_report
            # is the central four-clause exclusion rule the loaders use for
            # exactly this; going through it keeps the two from drifting.
            if not sample_data and os.path.exists(kraken_dir):
                from nanometa_live.core.utils.classification_loaders import (
                    _is_standard_report,
                )
                kreport_files = glob.glob(os.path.join(kraken_dir, "*.cumulative.kraken2.report.txt"))
                if not kreport_files:
                    kreport_files = [
                        f for f in glob.glob(os.path.join(kraken_dir, "*.kraken2.report.txt"))
                        if _is_standard_report(os.path.basename(f))
                    ]

                for kreport_file in kreport_files:
                    try:
                        kraken_df = pd.read_csv(
                            kreport_file, sep="\t", header=None,
                            names=["%", "cumul_reads", "reads", "rank", "taxid", "name"]
                        )
                        # Total reads = root + unclassified
                        root = kraken_df[kraken_df['name'].str.strip() == 'root']
                        unclass = kraken_df[kraken_df['name'].str.strip() == 'unclassified']

                        classified = int(root.iloc[0]['cumul_reads']) if not root.empty else 0
                        unclassified = int(unclass.iloc[0]['cumul_reads']) if not unclass.empty else 0
                        total_reads = classified + unclassified

                        if total_reads > 0:
                            mtime = os.path.getmtime(kreport_file)
                            sample_name = _kreport_sample_name(kreport_file)

                            sample_data.append({
                                "Sample": sample_name,
                                "Time": datetime.fromtimestamp(mtime),
                                "Reads": total_reads,
                                "Bp": total_reads * 1500  # Estimate bp
                            })
                    except Exception as e:
                        # Promote to warning: a skipped report leaves the QC
                        # table incomplete, which the operator should see
                        # rather than silently missing a sample's row.
                        logging.warning(f"Error reading Kraken report {kreport_file}: {e}")
                        continue

            # Figure construction is a pure function in qc_tab_helpers.
            return build_qc_figures(sample_data)

        except Exception as e:
            logging.error(f"Error updating QC plots: {e}")
            # Return empty plots on error
            error_figures = [
                px.line(title=f"Error: {str(e)}"),
                px.line(title=f"Error: {str(e)}"),
                px.bar(title=f"Error: {str(e)}"),
                px.bar(title=f"Error: {str(e)}"),
            ]
            return error_figures

    @app.callback(
        Output("qc-stats-due", "data"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("qc-stats-rendered-fp", "data"),
            State("qc-stats-due", "data"),
            State("app-config", "data"),
        ],
        prevent_initial_call=True,
    )
    def gate_qc_stats(_fingerprint, _sample, _n, rendered_fp, due, config):
        """Main-process gate for the QC summary rebuild (round 3).

        Same defect class as gate_main_results: the background worker was
        spawned every tick just to PreventUpdate. The guard runs here.

        chopper's counts are read here, where the per-sample memo lives, and
        handed to the worker: it runs in a fresh process whose caches are
        empty, and would otherwise re-open every batch's counts file.
        """
        if interval_tick_is_redundant_store(ctx, rendered_fp, _fingerprint):
            raise PreventUpdate
        main_dir = resolve_outdir_for_fingerprint(config)
        chopper = load_chopper_counts(main_dir, _sample) if main_dir else None
        return {"n": int((due or {}).get("n", 0)) + 1,
                "chopper": [chopper.reads_in, chopper.reads_kept] if chopper else None}

    @app.callback(
        [
            Output("qc-reads-pre-filtering", "children"),
            Output("qc-reads-passed", "children"),
            Output("qc-reads-removed", "children"),
            Output("qc-low-quality", "children"),
            Output("qc-too-short", "children"),
            Output("qc-low-complexity", "children"),
            Output("qc-classified-reads", "children"),
            Output("qc-unclassified-reads", "children"),
            Output("qc-processed-files", "children"),
            Output("qc-waiting-files", "children"),
            # Rendered-fingerprint memo -- see the State below and
            # interval_tick_is_redundant_store.
            Output("qc-stats-rendered-fp", "data"),
        ],
        Input("qc-stats-due", "data"),
        [
            State("results-fingerprint", "data"),
            State("selected-sample", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
            # The interval-backstop memo has to round-trip through a Store:
            # this callback is background=True and DiskcacheManager spawns a
            # fresh process per invocation, so a module-level memo is empty on
            # entry every time and the guard never fired.
            State("qc-stats-rendered-fp", "data"),
        ],
        # Audit item #3 (docs/audit/threading-2026-05-10.md): the QC summary
        # aggregation walks fastp / seqkit output for every sample and was
        # blocking the Werkzeug request thread on a 1-2 s pandas parse
        # under the GIL. All Inputs / States are dcc.Store values, no
        # singletons, so the callback is safe to isolate in a worker.
        background=True,
        manager=background_callback_manager,
    )
    def update_qc_stats(_due, _fingerprint, selected_sample, config,
                        status, rendered_fp):
        """Update the QC statistics based on the latest data."""
        # Redundancy is decided by the main-process gate (round 3); this
        # worker fires only when qc-stats-due bumps.
        rendered = fp_to_store(_fingerprint)

        # Default values for when no data is available
        default_values = [
            "Raw reads (before filtering): \u2014",
            "Reads that passed filtering: 0",
            "Total reads removed: 0",
            "Too low quality: 0 (0%)",
            "Too short: 0 (0%)",
            "Too low complexity: 0 (0%)",
            "Classified reads: 0 (0%)",
            "Unclassified reads: 0 (0%)",
            "Files processed: 0",
            "Files awaiting processing: 0",
        ]

        # Check if we have valid config and main_dir
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return [*default_values, rendered]

        try:
            # Load necessary files from nanometanf structure
            batch_stats_dir = os.path.join(main_dir, "realtime_batch_stats")
            nanopore_dir = config.get("nanopore_output_directory", "")

            # Initialize variables
            tot_reads_pre_filt = 0
            tot_passed_reads = 0
            tot_low_quality_reads = 0
            tot_too_many_N_reads = 0
            tot_too_short_reads = 0
            tot_removed_reads = 0

            processed_files = 0
            waiting_files = 0
            chopper_estimated = False
            breakdown_recorded = True

            # Get batch statistics for read counts
            if os.path.exists(batch_stats_dir):
                # Support both naming conventions
                batch_files = glob.glob(os.path.join(batch_stats_dir, "batch_*_snapshot.json"))
                if not batch_files:
                    batch_files = glob.glob(os.path.join(batch_stats_dir, "batch_*.json"))
                # Exclude non-JSON files
                batch_files = [f for f in batch_files if f.endswith('.json')]

                for batch_file in batch_files:
                    try:
                        with open(batch_file, 'r') as f:
                            batch = json.load(f)
                            # Support both new nested format and legacy flat format
                            if "batch_info" in batch:
                                file_stats = batch.get("file_statistics", {})
                                tot_reads_pre_filt += file_stats.get("estimated_total_reads", 0)
                                processed_files += file_stats.get("file_count", 0)
                            else:
                                tot_reads_pre_filt += batch.get("reads_in_batch", 0)
                                processed_files += batch.get("files_in_batch", 0)
                    except (json.JSONDecodeError, IOError, KeyError) as e:
                        logging.debug(f"Error reading batch file {batch_file}: {e}")
                        continue

            # Get filtering stats from FASTP (sample-filtered) or seqkit if chopper is used
            fastp_found = False
            fastp_stats = load_fastp_data(main_dir, selected_sample)
            if fastp_stats.get('total_reads_after', 0) > 0:
                reads_before = fastp_stats['total_reads_before']
                reads_after = fastp_stats['total_reads_after']
                # When chopper is the QC tool, before_filtering is absent (before=0).
                # Only treat as fastp-found when genuine pre-filter count exists.
                fastp_found = reads_before > 0
                tot_passed_reads = reads_after
                tot_reads_pre_filt = reads_before
                tot_low_quality_reads = fastp_stats['low_quality']
                tot_too_many_N_reads = fastp_stats['too_many_N']
                tot_too_short_reads = fastp_stats['too_short']
                tot_removed_reads = tot_low_quality_reads + tot_too_many_N_reads + tot_too_short_reads

            # Fallback to seqkit stats if FASTP not found (used with chopper QC tool)
            if not fastp_found:
                seqkit_dir = os.path.join(main_dir, "seqkit")
                if os.path.exists(seqkit_dir):
                    seqkit_df = load_seqkit_stats(main_dir, selected_sample)
                    if not seqkit_df.empty and 'num_seqs' in seqkit_df.columns:
                        tot_passed_reads = int(seqkit_df['num_seqs'].sum())
                        # seqkit runs on the filtered reads and Kraken2
                        # classifies the same filtered reads, so neither is
                        # a "raw" count. Using the Kraken2 total made every
                        # run "pass 100%" and the removal breakdown a fixed
                        # 60/30/10 split. The only input count is chopper's
                        # own; without it the lines say "not recorded".
                        tot_reads_pre_filt = 0
                # The gate hands chopper's (in, kept) over; this worker's
                # own caches are empty in every fresh process.
                handed = (_due or {}).get("chopper", "absent")
                if handed == "absent":
                    loaded = load_chopper_counts(main_dir, selected_sample)
                    handed = [loaded.reads_in, loaded.reads_kept] if loaded else None
                if handed:
                    # chopper's kept and input counts are one pair; mixing
                    # its input with SeqKit's output count would pair two
                    # different read sets.
                    tot_reads_pre_filt, tot_passed_reads = handed
                    tot_removed_reads = tot_reads_pre_filt - tot_passed_reads
                    breakdown_recorded = False

            # Get classification stats from Kraken2 (sample-filtered)
            classified_reads = 0
            unclassified_reads = 0
            kraken_df = load_kraken_data(main_dir, selected_sample)
            if not kraken_df.empty:
                classified_reads, unclassified_reads, _ = get_classification_stats(kraken_df)

            # Get waiting files
            if os.path.exists(nanopore_dir):
                all_files = [
                    f
                    for f in os.listdir(nanopore_dir)
                    if f.endswith((".fastq", ".fastq.gz"))
                ]
                waiting_files = len(all_files) - processed_files
                if waiting_files < 0:
                    waiting_files = 0

            # Percentage math + stat-tile string formatting is a pure function
            # extracted to qc_tab_helpers.compute_qc_stat_lines.
            return [*compute_qc_stat_lines(
                tot_reads_pre_filt=tot_reads_pre_filt,
                tot_passed_reads=tot_passed_reads,
                tot_removed_reads=tot_removed_reads,
                tot_low_quality_reads=tot_low_quality_reads,
                tot_too_short_reads=tot_too_short_reads,
                tot_too_many_N_reads=tot_too_many_N_reads,
                classified_reads=classified_reads,
                unclassified_reads=unclassified_reads,
                processed_files=processed_files,
                waiting_files=waiting_files,
                chopper_estimated=chopper_estimated,
                breakdown_recorded=breakdown_recorded,
            ), rendered]

        except Exception as e:
            logging.error(f"Error updating QC stats: {e}")
            # Return default values on error
            return [
                f"Raw reads (before filtering): error ({str(e)})",
                "Reads that passed filtering: 0",
                "Total reads removed: 0",
                "Too low quality: 0 (0%)",
                "Too short: 0 (0%)",
                "Too low complexity: 0 (0%)",
                "Classified reads: 0 (0%)",
                "Unclassified reads: 0 (0%)",
                "Files processed: 0",
                "Files awaiting processing: 0",
                rendered,
            ]

    @app.callback(
        Output("qc-help-modal", "is_open"),
        Input("qc-help-button", "n_clicks"),
        Input("close-qc-help", "n_clicks"),
        State("qc-help-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_qc_help_modal(help_clicks, close_clicks, is_open):
        """Toggle the QC help modal."""
        if help_clicks or close_clicks:
            return not is_open
        return is_open

    @app.callback(
        Output("qc-export-modal", "is_open"),
        [
            Input("export-qc-plots", "n_clicks"),
            Input("confirm-qc-export", "n_clicks"),
            Input("cancel-qc-export", "n_clicks"),
        ],
        State("qc-export-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_qc_export_modal(export_clicks, confirm_clicks, cancel_clicks, is_open):
        """Toggle the QC export modal."""
        if export_clicks or confirm_clicks or cancel_clicks:
            return not is_open
        return is_open

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("confirm-qc-export", "n_clicks"),
        [
            State("qc-export-dir", "value"),
            State("qc-export-filename", "value"),
            State("app-config", "data"),
            State("cumul-reads-graph", "figure"),
            State("cumul-bp-graph", "figure"),
            State("reads-graph", "figure"),
            State("bp-graph", "figure"),
        ],
        # pio.write_image spawns a headless Chromium via kaleido -- 5-30 s
        # cold, on the request thread until round 2. Pure file I/O from
        # figure JSON, so a plain background conversion suffices; the
        # progress toast tells the operator the export is underway since
        # the modal closes on confirm.
        background=True,
        manager=background_callback_manager,
        progress=[Output("notification-trigger", "data", allow_duplicate=True)],
        running=[(Output("confirm-qc-export", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def export_qc_plots(set_progress, n_clicks, export_dir, export_filename,
                        config, *figures):
        """Export QC plots to image files (background worker)."""
        if not n_clicks:
            return no_update

        try:
            set_progress(({
                "title": "Exporting QC plots",
                "message": "Rendering figures to PNG; a toast will confirm "
                           "when the files are written.",
                "color": "info",
            },))
            # Determine export directory
            main_dir = resolve_outdir_for_fingerprint(config)
            if export_dir:
                export_path = export_dir
            else:
                export_path = os.path.join(main_dir, "reports")

            # Path traversal protection: ensure export path is within main_dir
            if main_dir:
                resolved_export = os.path.realpath(export_path)
                resolved_base = os.path.realpath(main_dir)
                if not resolved_export.startswith(resolved_base + os.sep) and resolved_export != resolved_base:
                    return {
                        "title": "Export Failed",
                        "message": "Export directory must be within the results directory.",
                        "color": "danger",
                    }

            # Create directory if it doesn't exist
            os.makedirs(export_path, exist_ok=True)

            # Determine base filename
            base_filename = export_filename or "qc_plots"
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            # Export each figure
            figure_names = ["cumul_reads", "cumul_bp", "batch_reads", "batch_bp"]
            export_files = []

            for i, fig in enumerate(figures):
                if fig:
                    filename = f"{base_filename}_{figure_names[i]}_{timestamp}.png"
                    filepath = os.path.join(export_path, filename)

                    import plotly.io as pio

                    pio.write_image(fig, filepath)
                    export_files.append(filepath)

            return {
                "title": "Export Successful",
                "message": f"Exported {len(export_files)} plots to {export_path}",
                "color": "success",
            }

        except Exception as e:
            return {
                "title": "Export Failed",
                "message": f"Failed to export plots: {str(e)}",
                "color": "danger",
            }

    @app.callback(
        Output("per-sample-table", "rowData"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
            # Tab-aware rendering (round-2 audit): pure display work for a
            # possibly-hidden tab. Switching here fires this Input and
            # renders the latest fingerprint. Detection callbacks are
            # NEVER gated this way (see test_tab_gating).
            Input("tabs", "active_tab"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_per_sample_table(_fingerprint, selected_sample, _n_intervals, active_tab, config, status):
        """
        Update the per-sample breakdown table with statistics for each barcode.

        This table shows individual stats for each detected sample/barcode.
        """
        if active_tab != "qc-tab":
            raise PreventUpdate
        if interval_tick_is_redundant(ctx, "qc_per_sample_table", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_per_sample_table", _fingerprint)

        # Check if we have valid config and main_dir
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return []

        try:

            return _dash_table_records(main_dir)

        except Exception as e:
            logging.error(f"Error updating per-sample table: {e}")
            return []

    @app.callback(
        Output("base-quality-card-container", "children"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
            # Tab-aware rendering (round-2 audit): pure display work for a
            # possibly-hidden tab. Switching here fires this Input and
            # renders the latest fingerprint. Detection callbacks are
            # NEVER gated this way (see test_tab_gating).
            Input("tabs", "active_tab"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_base_quality_card(_fingerprint, selected_sample, _n_intervals, active_tab, config, status):
        """
        Update the base quality card showing Q20/Q30 rates and optional sparkline.

        Data sources:
        - FASTP: q20_bases, q30_bases, total_bases, quality_curves
        - Seqkit (Chopper): Q20(%), Q30(%), sum_len
        """
        if active_tab != "qc-tab":
            raise PreventUpdate
        if interval_tick_is_redundant(ctx, "qc_base_quality", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_base_quality", _fingerprint)

        # Default empty state
        empty_state = EmptyStateMessage(
            title="No Quality Data",
            message="Base quality metrics will appear here once data is loaded",
            icon="bi-speedometer2"
        )

        # Check if we have valid config and main_dir
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return empty_state

        try:
            fastp_dir = os.path.join(main_dir, "fastp")

            # Initialize metrics. Quality rates are None until a source
            # actually records them: a QC output without q20/q30 fields
            # must render as "not recorded", not as 0.0% "Poor"
            # (2026-08-17 audit, finding Q2).
            q20_rate = None
            q30_rate = None
            total_bases = 0
            quality_curve = None
            source, seqkit_reads = "unknown", 0

            # Try FASTP first (cached reduced payloads; the inline
            # json.load-per-file version cost 2 x S parses per tick)
            if os.path.exists(fastp_dir):
                fastp_payloads = load_fastp_card_payloads(
                    main_dir, selected_sample)
                if fastp_payloads:
                    source = "fastp"
                    rates = fastp_quality_rates(fastp_payloads)
                    total_bases = rates["total_bases"]
                    q20_rate, q30_rate = rates["q20"], rates["q30"]
                    for fastp_data in fastp_payloads:
                        # Get quality curve (use first file's curve)
                        read1_after = fastp_data.get("read1_after_filtering", {})
                        curve = read1_after.get("quality_curves", {}).get("mean", [])
                        if curve:
                            quality_curve = curve
                            break

            # Fallback to seqkit if no FASTP data
            if total_bases == 0:
                seqkit_df = load_seqkit_stats(main_dir, selected_sample)
                if not seqkit_df.empty:
                    source = "seqkit"
                    # Base-weighted over samples (a plain mean let a 10-read
                    # sample count as much as a 1,000-read one).
                    pooled = summarize_seqkit_rows(seqkit_df)
                    total_bases, seqkit_reads = pooled["total_bases"], pooled["total_reads"]
                    q20_rate, q30_rate = pooled["q20_percent"], pooled["q30_percent"]

            # If no data, show empty state
            if total_bases == 0:
                return empty_state

            # Generate BaseQualityCard component. Amplicon-mode flag
            # comes from the operator's config (chopper_minlength<500
            # or filtlong_min_length<500).
            card = BaseQualityCard(
                q20_rate=q20_rate,
                q30_rate=q30_rate,
                total_bases=total_bases,
                quality_curve=quality_curve,
                source=source,
                amplicon_mode=_is_amplicon_mode(config),
            )
            return _seqkit_card_note(card, source, seqkit_reads, main_dir, selected_sample)

        except Exception as e:
            logging.error(f"Error updating base quality card: {e}")
            return dbc.Alert(
                f"Error loading base quality: {str(e)}",
                color="danger",
                className="text-center"
            )

    @app.callback(
        Output("read-statistics-card-container", "children"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
            # Tab-aware rendering (round-2 audit): pure display work for a
            # possibly-hidden tab. Switching here fires this Input and
            # renders the latest fingerprint. Detection callbacks are
            # NEVER gated this way (see test_tab_gating).
            Input("tabs", "active_tab"),
        ],
        [
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
    )
    def update_read_statistics_card(_fingerprint, selected_sample, _n_intervals, active_tab, config, status):
        """
        Update the read statistics card showing mean length, N50, and GC content.

        Data sources:
        - FASTP: read1_mean_length (before/after), gc_content
        - Seqkit (Chopper): avg_len, N50, GC(%)
        """
        if active_tab != "qc-tab":
            raise PreventUpdate
        if interval_tick_is_redundant(ctx, "qc_read_stats", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_read_stats", _fingerprint)

        # Default empty state
        empty_state = EmptyStateMessage(
            title="No Read Statistics",
            message="Read statistics will appear here once data is loaded",
            icon="bi-rulers"
        )

        # Check if we have valid config and main_dir
        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return empty_state

        try:
            fastp_dir = os.path.join(main_dir, "fastp")

            # Initialize metrics
            mean_length = 0.0
            mean_length_before = None
            n50 = gc_content = None
            source, seqkit_reads = "unknown", 0

            # Try FASTP first (cached reduced payloads)
            if os.path.exists(fastp_dir):
                fastp_payloads = load_fastp_card_payloads(
                    main_dir, selected_sample)
                if fastp_payloads:
                    source = "fastp"
                    summaries = [p.get("summary", {}) for p in fastp_payloads]

                    # Weighted-average aggregation is a pure helper.
                    _stats = aggregate_fastp_read_stats(summaries)
                    mean_length = _stats["mean_length"]
                    mean_length_before = _stats["mean_length_before"]
                    gc_content = _stats["gc_content"]

            # Fallback to seqkit if no FASTP data
            if mean_length == 0:
                seqkit_df = load_seqkit_stats(main_dir, selected_sample)
                if not seqkit_df.empty:
                    source = "seqkit"
                    summary = summarize_seqkit_rows(seqkit_df)  # n50 None if pooled
                    mean_length, n50, gc_content, seqkit_reads = (
                        summary["mean_length"], summary["n50"],
                        summary["gc_percent"], summary["total_reads"])

            # If no data, show empty state
            if mean_length == 0:
                return empty_state

            card = ReadStatisticsCard(
                mean_length=mean_length,
                mean_length_before=mean_length_before,
                n50=n50,
                gc_content=gc_content,
                source=source,
                amplicon_mode=_is_amplicon_mode(config),
            )
            return _seqkit_card_note(card, source, seqkit_reads, main_dir, selected_sample)

        except Exception as e:
            logging.error(f"Error updating read statistics card: {e}")
            return dbc.Alert(
                f"Error loading read statistics: {str(e)}",
                color="danger",
                className="text-center"
            )

    @app.callback(
        Output("qc-stage-strip", "children"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("app-config", "data"),
        ],
    )
    def update_stage_strip(_fingerprint, selected_sample, _n_intervals, config):
        """
        Render the Stage Strip: Raw -> Quality-filtered -> Classified pipeline overview.

        All counts are cumulative-since-run-start so that every tab shows the
        same time horizon for the same sample.

        Slot data sources:
        - Raw: FASTP before_filtering count (unavailable for Chopper pipelines)
        - Quality-filtered: derived from Kraken2 cumulative as classified + unclassified
          (total reads Kraken2 processed = total reads that passed chopper filtering,
          since chopper feeds Kraken2 in the pipeline order)
        - Classified: Kraken2 cumulative root.cumul_reads (classified reads)
        """
        if interval_tick_is_redundant(ctx, "qc_stage_strip", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_stage_strip", _fingerprint)

        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return _build_stage_strip_empty()

        try:
            # Raw count only exists when FASTP produced before_filtering stats.
            # For Chopper pipelines this branch is skipped and raw stays None.
            raw_reads = kept_reads = None
            is_chopper = True
            filter_tool = "Chopper"

            fastp_stats = load_fastp_data(main_dir, selected_sample)
            reads_before = fastp_stats.get("total_reads_before", 0)
            if reads_before > 0:
                raw_reads = reads_before
                is_chopper = False
                filter_tool = "FASTP"
            elif (chopper := load_chopper_counts(main_dir, selected_sample)):
                raw_reads, kept_reads, is_chopper = (
                    chopper.reads_in, chopper.reads_kept, False)

            # Classification counts from cumulative Kraken2 — the authoritative
            # run-total view. Filtered is derived from the same source to keep
            # the horizon consistent.
            cumul_df = load_kraken_data(main_dir, selected_sample)
            classified_reads = 0
            unclassified_reads = 0
            if not cumul_df.empty:
                classified_reads, unclassified_reads, _ = get_classification_stats(cumul_df)

            filtered_reads = classified_reads + unclassified_reads

            # If Kraken2 has not yet produced output (pipeline still warming up)
            # but SeqKit stats are available, fall back to SeqKit's filtered count.
            if filtered_reads == 0:
                seqkit_df = load_seqkit_stats(main_dir, selected_sample)
                if not seqkit_df.empty and "num_seqs" in seqkit_df.columns:
                    filtered_reads = int(seqkit_df["num_seqs"].sum())

            timestamp_str = datetime.now().strftime("%H:%M:%S")
            return _build_stage_strip(
                raw_reads=raw_reads,
                filtered_reads=filtered_reads,
                classified_reads=classified_reads,
                unclassified_reads=unclassified_reads,
                is_chopper=is_chopper,
                filter_tool=filter_tool,
                timestamp_str=timestamp_str,
                amplicon_mode=_is_amplicon_mode(config),
                kept_reads=kept_reads,
            )

        except Exception as e:
            logging.error(f"Error updating stage strip: {e}")
            return _build_stage_strip_empty()

    # =========================================================================
    # QC REPORT EXPORT
    # =========================================================================

    @app.callback(
        Output("download-qc-report", "data"),
        Input("export-qc-report", "n_clicks"),
        [
            State("selected-sample", "data"),
            State("app-config", "data"),
        ],
        prevent_initial_call=True,
    )
    def export_qc_report(n_clicks, selected_sample, config):
        """Export QC metrics as a CSV report."""
        if not n_clicks or not config:
            return no_update

        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir:
            return no_update

        try:
            fastp_data = load_fastp_data(main_dir, selected_sample)
            seqkit_data = load_seqkit_stats(main_dir, selected_sample)

            rows = []

            if fastp_data and fastp_data.get("total_reads_before", 0) > 0:
                rows.append({
                    "metric": "Total Reads (pre-filter)",
                    "value": fastp_data.get("total_reads_before", 0),
                })
                rows.append({
                    "metric": "Total Reads (post-filter)",
                    "value": fastp_data.get("total_reads_after", 0),
                })
                before = fastp_data.get("total_reads_before", 0)
                after = fastp_data.get("total_reads_after", 0)
                rate = (after / before * 100) if before > 0 else 0
                rows.append({
                    "metric": "Pass Rate (%)",
                    "value": f"{min(rate, 100.0):.1f}",
                })
                # The card's computation: the loader's flat dict carries no
                # q20/q30/gc keys, so the export wrote "N/A" beside the card.
                rates = fastp_quality_rates(load_fastp_card_payloads(main_dir, selected_sample))
                for label, key in (("Q20 Rate (%)", "q20"), ("Q30 Rate (%)", "q30"),
                                   ("GC Content (%)", "gc")):
                    rows.append({
                        "metric": label,
                        "value": f"{rates[key]:.1f}" if rates[key] is not None else "not recorded",
                    })

            if not seqkit_data.empty:
                rows.append({
                    "metric": "SeqKit Total Sequences",
                    "value": int(seqkit_data["num_seqs"].sum()) if "num_seqs" in seqkit_data.columns else "N/A",
                })
                pooled = summarize_seqkit_rows(seqkit_data)
                if "avg_len" in seqkit_data.columns:
                    rows.append({
                        "metric": "Average Read Length",
                        "value": f"{pooled['mean_length']:.0f}",
                    })
                for label, key in (("Mean Read Quality (Phred)", "mean_quality"),
                                   ("Q20 Rate (%)", "q20_percent"),
                                   ("Q30 Rate (%)", "q30_percent"),
                                   ("GC Content (%)", "gc_percent"),
                                   ("Read Length N50", "n50")):
                    if pooled.get(key) is not None:
                        rows.append({"metric": label, "value": f"{pooled[key]:.1f}"
                                     if isinstance(pooled[key], float) else pooled[key]})

            if not rows:
                return no_update

            df = pd.DataFrame(rows)
            sample_label = selected_sample if selected_sample and selected_sample != "All Samples" else "all_samples"
            filename = f"qc_report_{sample_label}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

            return {
                "content": df.to_csv(index=False),
                "filename": filename,
                "type": "text/csv",
            }

        except Exception as e:
            logging.error(f"Error exporting QC report: {e}")
            return no_update

    # =========================================================================
    # ACTION GUIDANCE BANNER
    # Provides plain-language next-step guidance based on current QC metrics.
    # =========================================================================

    @app.callback(
        Output("qc-action-guidance-container", "children"),
        [
            Input("results-fingerprint", "data"),
            Input("selected-sample", "data"),
            Input("update-interval", "n_intervals"),
        ],
        [
            State("app-config", "data"),
        ],
    )
    def update_qc_action_guidance(_fingerprint, selected_sample, _n_intervals, config):
        """
        Generate a contextual action guidance banner based on QC metrics.

        Translates raw metrics into plain-language recommendations for
        operators who may not have bioinformatics expertise.
        """
        if interval_tick_is_redundant(ctx, "qc_action_guidance", _fingerprint):
            raise PreventUpdate
        mark_rendered("qc_action_guidance", _fingerprint)

        main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return ""

        try:
            # Gather metrics
            tot_reads_pre_filt = 0
            tot_passed_reads = 0
            classified_reads = 0
            total_kraken_reads = 0

            fastp_stats = load_fastp_data(main_dir, selected_sample)
            if fastp_stats.get("total_reads_after", 0) > 0:
                tot_reads_pre_filt = fastp_stats["total_reads_before"]
                tot_passed_reads = fastp_stats["total_reads_after"]

            chopper = (None if tot_reads_pre_filt
                       else load_chopper_counts(main_dir, selected_sample))
            if chopper:
                # chopper's input and kept counts are one measured pair;
                # its input over SeqKit's (lagging) count is not a pass rate.
                tot_reads_pre_filt, tot_passed_reads = chopper.reads_in, chopper.reads_kept

            kraken_df = load_kraken_data(main_dir, selected_sample)

            if tot_passed_reads == 0:
                # Filtered read count only: chopper/filtlong record no
                # pre-filter count, and Kraken2 classifies FILTERED reads.
                seqkit_data = load_seqkit_stats(main_dir, selected_sample)
                if not seqkit_data.empty and "num_seqs" in seqkit_data.columns:
                    tot_passed_reads = int(seqkit_data["num_seqs"].sum())

            if not kraken_df.empty:
                classified_reads, unclassified_reads, _ = get_classification_stats(kraken_df)
                total_kraken_reads = classified_reads + unclassified_reads

            if tot_reads_pre_filt == 0 and tot_passed_reads == 0 and total_kraken_reads == 0:
                return ""

            issues, is_action = qc_guidance_issues(
                pre_filter=tot_reads_pre_filt or None,
                passed=tot_passed_reads,
                classified=classified_reads,
                total_classified_input=total_kraken_reads,
            )

            # Render guidance with the locked WCAG AA token pairs
            # (matches Stage Strip delta + AgGrid cell colors).
            def _guidance_box(bg, fg, accent, icon, lead, body):
                return html.Div(
                    [
                        html.I(className=f"bi bi-{icon} me-2"),
                        html.Strong(lead),
                        body,
                    ],
                    style={
                        "backgroundColor": bg,
                        "color": fg,
                        "border": "1px solid #e9ecef",
                        "borderLeft": f"6px solid {accent}",
                        "borderRadius": "8px",
                        "padding": "12px 16px",
                    },
                    className="mb-0",
                )

            if not issues:
                if tot_reads_pre_filt > 0 or tot_passed_reads > 0 or total_kraken_reads > 0:
                    return _guidance_box(
                        bg="#d4edda", fg="#155724", accent="#155724",
                        icon="check-circle-fill",
                        lead="Data quality looks good. ",
                        body=html.Span(
                            "Proceed to the Organisms or Validation tabs to review findings."
                        ),
                    )
                return ""

            if is_action:
                bg, fg, accent, icon = "#f8d7da", "#721c24", "#721c24", "exclamation-octagon-fill"
                lead = "Action needed: "
            else:
                bg, fg, accent, icon = "#fff3cd", "#664d03", "#664d03", "exclamation-triangle-fill"
                lead = "Review recommended: "

            return _guidance_box(
                bg=bg, fg=fg, accent=accent, icon=icon, lead=lead,
                body=html.Ul([html.Li(issue) for issue in issues], className="mb-0 mt-2"),
            )

        except Exception as e:
            logging.error(f"Error generating QC action guidance: {e}")
            return ""
