"""
Quality Control (QC) tab callbacks for Nanometa Live v2.0.

Each callback gathers a QC view model and renders it: ``gather_qc`` (the
stage strip, guidance, the two cards and the "After filtering" heading, the
ten technical lines and the CSV of one sample or of all samples),
``gather_qc_table`` (the Sample Breakdown) and ``gather_qc_charts`` (the four
processing charts and their caption). The HTTP API serialises the same views
(``api/qc.py``), so the two interfaces state the same numbers; nothing here
loads a report or decides a band, word or state. The components are laid out
by ``qc_render.py`` and ``build_qc_figures``.
"""

import glob
import os
import logging
import threading
from datetime import datetime

from dash import Dash, Input, Output, State, no_update, ctx
from dash.exceptions import PreventUpdate

from nanometa_live.core.utils.chopper_counts import load_chopper_counts
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.debounce import (
    fp_to_store, gate_tick_is_redundant, interval_tick_is_redundant_store,
    other_inputs, render_mark,
)
from nanometa_live.app.tabs.qc_render import (
    after_filtering_source,
    csv_download,
    render_base_quality,
    render_guidance,
    render_read_statistics,
    render_stage_strip,
    table_row_data,
    technical_texts,
)
from nanometa_live.app.tabs.qc_tab_helpers import build_qc_figures
from nanometa_live.app.layouts.qc_layout import QC_RENDERED_STORES
from nanometa_live.app.utils.export_dir import export_dir_refusal
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.config_follow import notification
from nanometa_live.app.utils.remote_gate import register_request_gate
from nanometa_live.viewmodels.qc import gather_qc, qc_csv
from nanometa_live.viewmodels.qc_charts import gather_qc_charts
from nanometa_live.viewmodels.qc_inputs import _UNSET, inbox_files_from_status
from nanometa_live.viewmodels.qc_table import (
    STATE_ERROR as TABLE_STATE_ERROR, gather_qc_table)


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


def _main_dir(config) -> str:
    """The results folder the tab shows; "" without one (the views' no
    results state)."""
    return resolve_outdir_for_fingerprint(config) if config else ""


def _data_changed_at(fingerprint):
    """When the results last changed: the time the tab's
    ``results-fingerprint`` Store carries (C8), as the Dashboard's freshness
    badge reads it; None without one."""
    if isinstance(fingerprint, dict):
        ts = fingerprint.get("ts")
        if isinstance(ts, (int, float)) and not isinstance(ts, bool):
            return float(ts)
    return None


def _sample_view(config, sample, status, fingerprint=None, chopper=_UNSET):
    """The QC view of ``sample`` in the tab's results folder."""
    return gather_qc(config=config or {}, main_dir=_main_dir(config),
                     sample=sample,
                     data_changed_at=_data_changed_at(fingerprint),
                     inbox_files=inbox_files_from_status(status),
                     chopper=chopper)


def _per_sample_inputs(*, tab_gated: bool):
    """The Inputs of the callbacks that follow the selected sample. A
    tab-gated callback also takes ``tabs.active_tab`` (round-2 audit): pure
    display work for a possibly hidden tab, rendered on switching to it.
    Detection callbacks are never gated this way (see test_tab_gating)."""
    inputs = [Input("results-fingerprint", "data"),
              Input("selected-sample", "data"),
              Input("update-interval", "n_intervals")]
    if tab_gated:
        inputs.append(Input("tabs", "active_tab"))
    return inputs


#: Sample Breakdown failure messages already logged in this process. A log
#: record, not render state: which tab sees the error is decided by the
#: table view each render returns.
_table_failures_logged: set = set()
_table_failures_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_TABLE_FAILURES_MAX = 64


def _warn_table_failure_once(message: str) -> None:
    """Warn once per distinct message, as the API routes do (final review
    of plan 3c, item 1); it was logged at ERROR on every render."""
    with _table_failures_lock:
        if message in _table_failures_logged:
            return
        if len(_table_failures_logged) >= _TABLE_FAILURES_MAX:
            _table_failures_logged.clear()
        _table_failures_logged.add(message)
    logging.getLogger(__name__).warning("QC table: %s", message)


def _rendered(name):
    """The Output and the State of the Store in which a callback keeps the
    results fingerprint it last put on this tab's screen. It is written in
    the response that carries the render, so a render the browser discards
    leaves it unchanged and the next interval tick renders again (a
    process-wide memo stamped before the browser had the answer kept a
    tab stale for up to 120 s; see "Known limits of Phase 3c")."""
    store = f"qc-{name}-rendered-fp"
    assert store in QC_RENDERED_STORES, store
    return Output(store, "data"), State(store, "data")


def _skip(fingerprint, rendered_fp, active_tab=None, *, tab_gated=True):
    """Raise PreventUpdate for a hidden tab or a redundant interval tick."""
    if tab_gated and active_tab != "qc-tab":
        raise PreventUpdate
    if interval_tick_is_redundant_store(ctx, rendered_fp, fingerprint):
        raise PreventUpdate


def register_qc_callbacks(app: Dash):
    """
    Register callbacks for the QC tab.

    Args:
        app: Dash application
    """
    _register_charts(app)
    _register_technical_statistics(app)
    _register_modals_and_exports(app)
    _register_table_and_cards(app)
    _register_strip_and_guidance(app)


# =========================================================================
# QC PLOTS (Processing Graphs)
# =========================================================================

def _register_charts(app: Dash):
    @app.callback(
        [
            Output("cumul-reads-graph", "figure"),
            Output("cumul-bp-graph", "figure"),
            Output("reads-graph", "figure"),
            Output("bp-graph", "figure"),
            _rendered("plots")[0],
        ],
        _per_sample_inputs(tab_gated=True),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("plots")[1],
        ],
    )
    def update_qc_plots(_fingerprint, selected_sample, _n_intervals, active_tab, config, status,
                        rendered_fp=None):
        """The four processing charts, drawn from the charts view.

        The charts cover all samples whatever sample is selected (C6); the
        selection stays an Input so a change of sample still renders the
        latest fingerprint.
        """
        _skip(_fingerprint, rendered_fp, active_tab)
        return (*build_qc_figures(gather_qc_charts(config=config or {},
                                                   main_dir=_main_dir(config))),
                render_mark(ctx, _fingerprint))

    @app.callback(
        [Output("qc-charts-caption", "children"),
         _rendered("charts-caption")[0]],
        [
            Input("results-fingerprint", "data"),
            Input("update-interval", "n_intervals"),
            Input("tabs", "active_tab"),
        ],
        [State("app-config", "data"), _rendered("charts-caption")[1]],
    )
    def update_qc_charts_caption(_fingerprint, _n_intervals, active_tab, config,
                                 rendered_fp=None):
        """The caption under the charts (C6): the source, that the charts
        cover all samples, and what a point over time is. The charts view
        is built once per epoch, so this reads the build the figures used."""
        _skip(_fingerprint, rendered_fp, active_tab)
        return (gather_qc_charts(config=config or {},
                                 main_dir=_main_dir(config)).caption,
                render_mark(ctx, _fingerprint))


# =========================================================================
# TECHNICAL STATISTICS (main-process gate + background worker)
# =========================================================================

_TECHNICAL_OUTPUTS = (
    "qc-reads-pre-filtering", "qc-reads-passed", "qc-reads-removed",
    "qc-low-quality", "qc-too-short", "qc-low-complexity",
    "qc-classified-reads", "qc-unclassified-reads", "qc-processed-files",
    "qc-waiting-files")


def _register_technical_statistics(app: Dash):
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
        if gate_tick_is_redundant(ctx, rendered_fp, due, _fingerprint):
            raise PreventUpdate
        main_dir = resolve_outdir_for_fingerprint(config)
        chopper = load_chopper_counts(main_dir, _sample) if main_dir else None
        return {"n": int((due or {}).get("n", 0)) + 1,
                "asked": other_inputs(ctx),
                "chopper": [chopper.reads_in, chopper.reads_kept] if chopper else None}

    @app.callback(
        [Output(key, "children") for key in _TECHNICAL_OUTPUTS] + [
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
        # The gate starts it at a page load, when the fingerprint is in.
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
    )
    def update_qc_stats(_due, _fingerprint, selected_sample, config,
                        status, rendered_fp):
        """The ten technical lines of the QC view.

        Redundancy is decided by the main-process gate (round 3); this
        worker fires only when qc-stats-due bumps. It reads no process
        singleton: chopper's (input, kept) pair comes from the gate (a due
        Store without the key loads the counts here), the inbox count from
        backend-status (C4).
        """
        chopper = (_due or {}).get("chopper", _UNSET)
        view = _sample_view(config, selected_sample, status, chopper=chopper)
        return [*technical_texts(view), fp_to_store(_fingerprint)]


# =========================================================================
# MODALS AND EXPORTS
# =========================================================================

def _register_modals_and_exports(app: Dash):
    _register_help_modal(app)
    _register_export_modal(app)
    _register_plot_export(app)
    _register_csv_export(app)


def _register_help_modal(app: Dash):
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


def _register_export_modal(app: Dash):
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


def _register_plot_export(app: Dash):
    # The plot export writes files on this machine: it starts from a request
    # Store that this main-process gate writes only for a page on this
    # machine (C14 as extended on 2026-12-03; app/utils/remote_gate.py).
    register_request_gate(
        app, button="confirm-qc-export", request="qc-export-request",
        refusal_outputs=[Output("notification-trigger", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (notification(*refused),),
    )

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("qc-export-request", "data"),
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
        return _write_plot_images(set_progress, export_dir, export_filename,
                                  config, figures)


def _register_csv_export(app: Dash):
    @app.callback(
        Output("download-qc-report", "data"),
        Input("export-qc-report", "n_clicks"),
        [
            State("selected-sample", "data"),
            State("app-config", "data"),
            State("backend-status", "data"),
        ],
        prevent_initial_call=True,
    )
    def export_qc_report(n_clicks, selected_sample, config, status=None):
        """The selected sample's QC view as CSV (C10): the numbers the page
        shows, with the view's state when it holds none."""
        if not n_clicks or not config:
            return no_update
        view = _sample_view(config, selected_sample, status)
        return csv_download(selected_sample, qc_csv(view),
                            datetime.now().strftime('%Y%m%d_%H%M%S'))


def _write_plot_images(set_progress, export_dir, export_filename, config,
                       figures):
    """Write the four figures as PNG files under the results folder."""
    try:
        set_progress(({
            "title": "Exporting QC plots",
            "message": "Rendering figures to PNG; a toast will confirm "
                       "when the files are written.",
            "color": "info",
        },))
        # Determine export directory
        main_dir = resolve_outdir_for_fingerprint(config)
        export_path = export_dir or os.path.join(main_dir, "reports")

        # Path traversal protection: within the results folder only
        problem = export_dir_refusal(main_dir, export_path)
        if problem:
            return {
                "title": "Export Failed",
                "message": problem,
                "color": "danger",
            }

        base_filename = export_filename or "qc_plots"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        figure_names = ["cumul_reads", "cumul_bp", "batch_reads", "batch_bp"]
        # Every file's own path is checked too, before any is written: the
        # file name could otherwise leave the results folder (S-I2).
        paths = [os.path.join(export_path, f"{base_filename}_{name}_"
                              f"{timestamp}.png") for name in figure_names]
        for path in paths:
            problem = export_dir_refusal(main_dir, path)
            if problem:
                return {"title": "Export Failed", "message": problem,
                        "color": "danger"}
        os.makedirs(export_path, exist_ok=True)
        export_files = []

        import plotly.io as pio
        for fig, filepath in zip(figures, paths):
            if fig:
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


# =========================================================================
# SAMPLE BREAKDOWN AND THE TWO CARDS
# =========================================================================

def _register_table_and_cards(app: Dash):
    @app.callback(
        [Output("per-sample-table", "rowData"), _rendered("table")[0]],
        _per_sample_inputs(tab_gated=True),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("table")[1],
        ],
    )
    def update_per_sample_table(_fingerprint, selected_sample, _n_intervals, active_tab, config, status,
                                rendered_fp=None):
        """The Sample Breakdown rows, one per sample whatever the selection,
        from the table view (built once per results folder and epoch)."""
        _skip(_fingerprint, rendered_fp, active_tab)
        table = gather_qc_table(config=config or {}, main_dir=_main_dir(config))
        if table.state == TABLE_STATE_ERROR:
            _warn_table_failure_once(table.message)
        return table_row_data(table), render_mark(ctx, _fingerprint)

    @app.callback(
        [Output("base-quality-card-container", "children"), _rendered("base-quality")[0]],
        _per_sample_inputs(tab_gated=True),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("base-quality")[1],
        ],
    )
    def update_base_quality_card(_fingerprint, selected_sample, _n_intervals, active_tab, config, status,
                                 rendered_fp=None):
        """The Base Quality card of the selected sample's view."""
        _skip(_fingerprint, rendered_fp, active_tab)
        return (render_base_quality(_sample_view(config, selected_sample,
                                                 status, _fingerprint)),
                render_mark(ctx, _fingerprint))

    @app.callback(
        [Output("read-statistics-card-container", "children"), _rendered("read-stats")[0]],
        _per_sample_inputs(tab_gated=True),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("read-stats")[1],
        ],
    )
    def update_read_statistics_card(_fingerprint, selected_sample, _n_intervals, active_tab, config, status,
                                    rendered_fp=None):
        """The Read Statistics card of the selected sample's view."""
        _skip(_fingerprint, rendered_fp, active_tab)
        return (render_read_statistics(_sample_view(config, selected_sample,
                                                    status, _fingerprint)),
                render_mark(ctx, _fingerprint))

    @app.callback(
        [Output("qc-after-filtering-source", "children"), _rendered("after-filtering")[0]],
        _per_sample_inputs(tab_gated=True),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("after-filtering")[1],
        ],
    )
    def update_after_filtering_source(_fingerprint, selected_sample, _n_intervals, active_tab, config, status,
                                      rendered_fp=None):
        """The source beside "After filtering" (C11): the tool the cards
        were read from, decided by the view."""
        _skip(_fingerprint, rendered_fp, active_tab)
        return (after_filtering_source(_sample_view(config, selected_sample,
                                                    status, _fingerprint)),
                render_mark(ctx, _fingerprint))


# =========================================================================
# STAGE STRIP AND ACTION GUIDANCE (not tab-gated)
# =========================================================================

def _register_strip_and_guidance(app: Dash):
    @app.callback(
        [Output("qc-stage-strip", "children"), _rendered("stage-strip")[0]],
        _per_sample_inputs(tab_gated=False),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("stage-strip")[1],
        ],
    )
    def update_stage_strip(_fingerprint, selected_sample, _n_intervals, config, status=None,
                           rendered_fp=None):
        """Raw -> quality-filtered -> classified, from the selected sample's
        view, dated by when the results last changed (C8)."""
        _skip(_fingerprint, rendered_fp, tab_gated=False)
        return (render_stage_strip(_sample_view(config, selected_sample,
                                                status, _fingerprint).stage),
                render_mark(ctx, _fingerprint))

    @app.callback(
        [Output("qc-action-guidance-container", "children"), _rendered("guidance")[0]],
        _per_sample_inputs(tab_gated=False),
        [
            State("app-config", "data"),
            State("backend-status", "data"),
            _rendered("guidance")[1],
        ],
    )
    def update_qc_action_guidance(_fingerprint, selected_sample, _n_intervals, config, status=None,
                                  rendered_fp=None):
        """The plain-language guidance banner of the selected sample's view."""
        _skip(_fingerprint, rendered_fp, tab_gated=False)
        return (render_guidance(_sample_view(config, selected_sample, status,
                                             _fingerprint).guidance),
                render_mark(ctx, _fingerprint))
