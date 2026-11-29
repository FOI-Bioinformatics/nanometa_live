"""Dash renderers for the Reports view (no Dash app capture; unit-testable).

``render_reports`` renders a ``ReportsView`` (``viewmodels/reports.py``,
``viewmodels/assembly.py``) as the Reports tab: the live performance card,
the standardized abundance, the assembly card, the pipeline reports card and
the embedded MultiQC report. Every number, state and sentence comes from the
view; what is written here is the tab's fixed vocabulary (its headings and
column names, which the React page reproduces in
``frontend/src/reports/words.ts``) and Dash's colours. Nothing here reads a
file or decides a state.

The ``build_*`` functions take the loaders' raw records and render the view
the view model builds of them (``performance_view``, ``taxpasta_view``,
``assembly_view_of``, ``pipeline_reports_of``); they hold no rule of their
own.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence
from urllib.parse import quote

from dash import html, dcc
import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from nanometa_live.viewmodels.assembly import AssemblyView, assembly_view_of
from nanometa_live.viewmodels.reports import (
    TAXPASTA_TOP_N,
    PerformanceView,
    PipelineReport,
    ReportsView,
    TaxpastaView,
    multiqc_key_of,
    performance_view,
    pipeline_reports_note,
    pipeline_reports_of,
    taxpasta_view,
)

#: A function from a report's key to the link that serves it.
UrlOf = Callable[[str], Optional[str]]

#: The icon of each figure, by the view's key.
_KPI_ICONS = {
    "reads_per_second": "bi-speedometer2", "files_per_second": "bi-files",
    "batches_per_minute": "bi-collection", "estimated_reads": "bi-bar-chart",
    "batches": "bi-stack", "contigs": "bi-diagram-2",
    "total_length": "bi-rulers", "largest_contig": "bi-arrows-expand",
    "n50": "bi-bullseye", "circular_contigs": "bi-arrow-repeat",
    "median_depth": "bi-layers",
}

#: The badge colour of each live-performance alert level (Dash's palette).
_ALERT_COLOURS = {"error": "danger", "warning": "warning", "info": "info"}

#: The decline bar's colour of each depth tone the view decides (Dash's
#: palette: a caution amber, the depth needed green).
_DEPTH_TONE_COLOURS = {"caution": "warning", "neutral": "success"}


def _kpi_tile(value: str, label: str, icon: str,
              title: Optional[str] = None) -> dbc.Col:
    return dbc.Col(html.Div([
        html.I(className=f"bi {icon} text-primary"),
        html.H4(value, className="mb-0 mt-1"),
        html.Small(label, className="text-muted"),
    ], className="text-center", title=title), md=True)


def _kpi_row(kpis: Sequence[Any], note: str = "",
             class_name: str = "g-2 mb-3") -> dbc.Row:
    """One tile per figure; an estimated figure carries ``note`` as its
    title."""
    return dbc.Row([
        _kpi_tile(k.text, k.label, _KPI_ICONS.get(k.key, "bi-dot"),
                  title=note if k.estimated else None)
        for k in kpis], className=class_name)


# --------------------------------------------------------------------------- #
# Live performance
# --------------------------------------------------------------------------- #

def _read_trend(p: PerformanceView) -> List[Any]:
    """The reads of each batch, numbered from the session's first shown,
    and the sentence of the batches it covers."""
    if not p.batch_reads:
        return []
    x = list(range(p.first_batch, p.first_batch + len(p.batch_reads)))
    fig = go.Figure(go.Scatter(
        y=list(p.batch_reads), x=x, mode="lines+markers",
        line=dict(color="#0d6efd"),
    ))
    fig.update_layout(
        height=220, margin=dict(l=40, r=10, t=10, b=30),
        xaxis_title=p.batch_axis_label, yaxis_title=p.reads_axis_label,
        paper_bgcolor="white", plot_bgcolor="white",
    )
    window = " ".join(t for t in (p.batch_reads_window, p.batch_reads_note)
                      if t)
    return [dcc.Graph(figure=fig, config={"displayModeBar": False}),
            html.Small(window, className="text-muted d-block mb-2")]


def _perf_alerts(p: PerformanceView) -> Any:
    if not (p.alerts or p.alerts_hidden_note):
        return ""
    items = [dbc.ListGroupItem(
        [dbc.Badge(a.level_label, color=_ALERT_COLOURS.get(a.level, "secondary"),
                   className="me-2"),
         a.message],
        className="py-1",
    ) for a in p.alerts]
    note = ([html.Small(p.alerts_hidden_note, className="text-muted d-block mt-1")]
            if p.alerts_hidden_note else [])
    return html.Div([html.Strong("Alerts", className="d-block mt-2 mb-1"),
                     dbc.ListGroup(items, flush=True)] + note)


def performance_card(p: Optional[PerformanceView]) -> Any:
    """The Live Performance card of a real-time run; nothing in a batch
    run (``p`` None)."""
    if p is None:
        return ""
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-activity me-2"),
            html.Strong("Live Performance"),
            html.Small(" (realtime run)", className="text-muted ms-1"),
        ]),
        dbc.CardBody([_kpi_row(p.kpis, p.estimate_note), *_read_trend(p),
                      _perf_alerts(p)]),
    ], className="mb-4")


# --------------------------------------------------------------------------- #
# Standardized abundance
# --------------------------------------------------------------------------- #

def taxpasta_card(t: Optional[TaxpastaView]) -> Any:
    """The top taxa x samples table; nothing without profiles."""
    if t is None:
        return ""
    header = html.Thead(html.Tr(
        [html.Th("Taxon"), html.Th("Total")] + [html.Th(s) for s in t.samples]
    ))
    rows = [html.Tr([html.Td(r.name), html.Td(f"{r.total:,}")]
                    + [html.Td(f"{c:,}") for c in r.counts])
            for r in t.taxa]
    table = dbc.Table([header, html.Tbody(rows)],
                      size="sm", striped=True, hover=True, responsive=True,
                      className="mb-0")
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-table me-2"),
            html.Strong("Standardized abundance (taxpasta)"),
            html.Small(f" - {t.summary}", className="text-muted ms-1"),
        ]),
        dbc.CardBody(table),
    ], className="mb-4")


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def _declined_rows(declined: Sequence[Any]) -> List[Any]:
    """One row per declined target: its reason, the bar of the depth
    reached in the colour of the view's tone, and the pipeline's text."""
    rows = []
    for d in declined:
        bar = []
        if d.depth_percent is not None:
            bar = [dbc.Progress(value=d.depth_percent, style={"height": "6px"},
                                color=_DEPTH_TONE_COLOURS.get(d.depth_tone,
                                                              "secondary"),
                                className="mb-1")]
        rows.append(html.Div([
            html.Div([
                html.Strong(d.target),
                dbc.Badge(d.reason_label, color="light", text_color="muted",
                          className="border ms-2"),
            ], className="d-flex align-items-center mb-1"),
            *bar,
            html.Small(d.detail, className="text-muted"),
        ], className="mb-3"))
    return rows


def _unrecognised_rows(a: AssemblyView) -> List[Any]:
    if not a.unrecognised:
        return []
    return [html.Div([
        dbc.Badge(a.unrecognised_title, color="light", text_color="muted",
                  className="border mb-2"),
        *[html.P(u.text, className="small text-muted mb-2")
          for u in a.unrecognised],
    ], className="mt-2")]


def _assembly_block(b: Any) -> Any:
    """One produced assembly: its tiles, the depth and override notes and
    its longest contigs."""
    rows = [
        html.Tr([
            html.Td(c.name),
            html.Td(f"{c.length:,}"),
            html.Td(c.depth_text),
            html.Td("yes" if c.circular else "no"),
        ]) for c in b.contigs
    ]
    table = (
        dbc.Table([
            html.Thead(html.Tr([html.Th("Contig"), html.Th("Length"),
                                html.Th("Depth"), html.Th("Circular")])),
            html.Tbody(rows),
        ], size="sm", striped=True, className="mb-0")
        if rows else html.Small(b.contigs_note, className="text-muted")
    )
    notes = [dbc.Alert(n, color="warning", className="py-2 px-3 small mb-2")
             for n in (b.depth_note, b.override_note) if n]
    return html.Div([
        html.Strong(b.target, className="d-block mb-2"),
        _kpi_row(b.kpis, class_name="g-2 mb-2"),
        *notes, table,
    ], className="mb-3")


def _failed_line(title: str, message: str, class_name: str = "") -> Any:
    return html.Div([
        dbc.Badge(title, color="danger", className="me-2"),
        html.Span(message, className="small"),
    ], className=class_name)


def _assembly_body(a: AssemblyView) -> List[Any]:
    """The card's body in the state the view decided."""
    if a.state == "produced":
        body = [_assembly_block(b) for b in a.assemblies]
        if a.declined:
            body.append(html.Div([
                html.Hr(className="my-3"),
                dbc.Badge(a.declined_title, color="warning", className="mb-2"),
                *_declined_rows(a.declined),
            ]))
        if a.failed_tasks:
            body.append(_failed_line(a.failed_title, a.failed_message, "mt-2"))
    elif a.state == "declined":
        body = [dbc.Badge(a.title, color="warning", className="mb-2"),
                html.P(a.message, className="small text-muted mb-3"),
                *_declined_rows(a.declined)]
    elif a.state == "failed":
        body = [_failed_line(a.title, a.message)]
        if a.declined:
            body += [html.Hr(className="my-3"),
                     dbc.Badge(a.declined_title, color="warning",
                               className="mb-2"),
                     html.P(a.declined_message,
                            className="small text-muted mb-3"),
                     *_declined_rows(a.declined)]
    elif a.state == "awaiting":
        body = [html.Span(a.message, className="small text-muted")]
    else:  # off, unknown
        body = [dbc.Badge(a.title, color="light", text_color="muted",
                          className="border")]
    return body + _unrecognised_rows(a)


def assembly_card(a: AssemblyView) -> Any:
    """The assembly card, never empty: its state's title and message, the
    assemblies, the declined targets, the failed tasks and the records not
    recognised, as the view states them."""
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-diagram-3 me-2"),
            html.Strong("Assembly"),
        ]),
        dbc.CardBody(_assembly_body(a)),
    ], className="mb-4")


# --------------------------------------------------------------------------- #
# Pipeline reports and MultiQC
# --------------------------------------------------------------------------- #

def pipeline_reports_card(reports: Sequence[PipelineReport], note: str,
                          url_of: UrlOf) -> dbc.Card:
    """The pipeline reports of the fixed table: an Open link (new tab) for
    a report produced, its "not produced" badge otherwise, and ``note``."""
    items = []
    for r in reports:
        if r.produced:
            action = dbc.Button(
                [html.I(className="bi bi-box-arrow-up-right me-1"), "Open"],
                href=url_of(r.key), target="_blank", external_link=True,
                color="primary", size="sm", outline=True,
            )
        else:
            action = dbc.Badge(r.label_not_produced, color="light",
                               text_color="muted", className="border")
        items.append(
            dbc.ListGroupItem([
                html.Div([
                    html.Strong(r.label),
                    html.Br(),
                    html.Small(r.description, className="text-muted"),
                ]),
                html.Div(action, className="ms-auto"),
            ], className="d-flex justify-content-between align-items-center")
        )
    body: List[Any] = [dbc.ListGroup(items, flush=True)]
    if note:
        body.append(html.Small(note, className="text-muted d-block mt-2"))
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-file-earmark-text me-2"),
            html.Strong("Pipeline Reports"),
        ]),
        dbc.CardBody(body),
    ], className="mb-4")


def _with_stamp(url: str, stamp: Optional[str]) -> str:
    """``url`` with the report's content stamp as the query parameter ``v``,
    which the report routes do not read."""
    if not stamp:
        return url
    return f"{url}{'&' if '?' in url else '?'}v={quote(stamp, safe='')}"


def multiqc_embed(key: Optional[str], url_of: UrlOf,
                  stamp: Optional[str] = None) -> Any:
    """The MultiQC report in a frame when it exists, else nothing.

    The frame's src carries the file's ``content_stamp``: a browser loads a
    frame again only when its src changes, and the folder's link alone is
    the same before and after a rewrite of the report, so the frame kept
    the previous document. A render on any other change of the folder
    leaves the src, and so the loaded document, as it was."""
    if not key:
        return ""
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-clipboard-data me-2"),
            html.Strong("MultiQC (embedded)"),
        ]),
        dbc.CardBody(
            html.Iframe(
                src=_with_stamp(url_of(key), stamp),
                style={"width": "100%", "height": "70vh", "border": "0"},
            ),
            className="p-0",
        ),
    ], className="mb-4")


def render_reports(view: ReportsView, url_of: UrlOf) -> html.Div:
    """The Reports tab for ``view``, its links from ``url_of``."""
    return html.Div([
        performance_card(view.performance),
        taxpasta_card(view.taxpasta),
        assembly_card(view.assembly),
        pipeline_reports_card(view.pipeline_reports,
                              view.pipeline_reports_note, url_of),
        multiqc_embed(view.multiqc_key, url_of,
                      _stamp_of(view.pipeline_reports, view.multiqc_key)),
    ])


def _stamp_of(reports: Sequence[PipelineReport],
              key: Optional[str]) -> Optional[str]:
    """The content stamp of report ``key`` of ``reports``, or None."""
    return next((r.content_stamp for r in reports if r.key == key), None)


# --------------------------------------------------------------------------- #
# The loaders' records, rendered through the view
# --------------------------------------------------------------------------- #

def _urls(reports: Sequence[Mapping[str, Any]]) -> UrlOf:
    links = {r["key"]: r.get("url") for r in reports}
    return links.get


def build_pipeline_reports_card(reports: List[Dict[str, Any]]) -> dbc.Card:
    """The card of ``reports_loader.detect_reports``'s entries, each given
    its ``url`` by the caller (``report_route.report_link``)."""
    view = pipeline_reports_of(reports)
    return pipeline_reports_card(view, pipeline_reports_note(view),
                                 _urls(reports))


def build_realtime_performance_panel(stats: Optional[Dict[str, Any]]) -> Any:
    """The card of ``realtime_stats_loader.load_realtime_stats``'s dict."""
    return performance_card(performance_view(stats))


def build_assembly_panel(assemblies: List[Dict[str, Any]],
                         enabled: Optional[bool] = None,
                         failed_samples: Optional[List[str]] = None,
                         decisions: Optional[List[Dict[str, Any]]] = None) -> Any:
    """The card of ``assembly_loader``'s statistics and decision records
    and the failed tasks; ``enabled=None`` means the caller could not tell
    whether assembly was enabled."""
    return assembly_card(assembly_view_of(assemblies, decisions or [],
                                          failed_samples or [], enabled))


def build_taxpasta_panel(rows: List[Dict[str, Any]],
                         name_by_taxid: Optional[Dict[int, str]] = None,
                         top_n: int = TAXPASTA_TOP_N) -> Any:
    """The card of ``{sample, taxid, count}`` rows, taxa named from
    ``name_by_taxid``."""
    return taxpasta_card(taxpasta_view(rows, name_by_taxid, top_n))


def build_multiqc_embed(reports: List[Dict[str, Any]]) -> Any:
    """The frame of the MultiQC entry of ``reports``, as for
    ``build_pipeline_reports_card``."""
    view = pipeline_reports_of(reports)
    key = multiqc_key_of(view)
    return multiqc_embed(key, _urls(reports), _stamp_of(view, key))
