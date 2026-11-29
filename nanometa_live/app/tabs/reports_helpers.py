"""Pure builders for the Reports tab (no Dash app capture; unit-testable).

Renders the run-level artifacts the pipeline produces but the GUI did not
previously surface: links to the MultiQC + Nextflow execution reports (gap 2),
the realtime performance panel (gap 3), and the assembly summary (gap 4).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from dash import html, dcc
import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from nanometa_live.viewmodels.assembly import (
    ASSEMBLY_AWAITING_MESSAGE,
    ASSEMBLY_DECLINED_MESSAGE,
    ASSEMBLY_DECLINED_TITLE,
    ASSEMBLY_FAILED_TITLE,
    ASSEMBLY_OFF_TITLE,
    CONTIG_CAP,
    NO_CONTIG_DETAIL,
    assembly_coverage,
    decision_target,
    declined_section_title,
    declined_target,
    depth_note,
    failed_alone_message,
    failed_beside_message,
)
from nanometa_live.viewmodels.report_tiles import NOT_PRODUCED, format_quantity
from nanometa_live.viewmodels.reports import (
    BATCH_AXIS_LABEL,
    ESTIMATE_NOTE,
    NO_PIPELINE_REPORTS,
    PERF_ALERT_CAP,
    READS_AXIS_LABEL,
    TAXPASTA_TOP_N,
    taxpasta_summary,
)


def _kpi_tile(value: str, label: str, icon: str,
              title: Optional[str] = None) -> dbc.Col:
    return dbc.Col(html.Div([
        html.I(className=f"bi {icon} text-primary"),
        html.H4(value, className="mb-0 mt-1"),
        html.Small(label, className="text-muted"),
    ], className="text-center", title=title), md=True)


def build_pipeline_reports_card(reports: List[Dict[str, Any]]) -> dbc.Card:
    """Card linking the MultiQC + Nextflow reports that exist for the run.

    ``reports`` is the output of ``reports_loader.detect_reports``, each
    entry given its ``url`` by the caller (``report_route.report_link``,
    which names the tab's folder). Present
    reports get an "Open" link (new tab); absent ones are shown muted so the
    operator knows the artifact was not produced (e.g. MultiQC skipped/failed,
    or a batch run with no pipeline_info).
    """
    items = []
    for r in reports:
        if r["exists"]:
            action = dbc.Button(
                [html.I(className="bi bi-box-arrow-up-right me-1"), "Open"],
                href=r["url"], target="_blank", external_link=True,
                color="primary", size="sm", outline=True,
            )
        else:
            action = dbc.Badge(NOT_PRODUCED, color="light", text_color="muted",
                                className="border")
        items.append(
            dbc.ListGroupItem([
                html.Div([
                    html.Strong(r["label"]),
                    html.Br(),
                    html.Small(r["desc"], className="text-muted"),
                ]),
                html.Div(action, className="ms-auto"),
            ], className="d-flex justify-content-between align-items-center")
        )

    any_present = any(r["exists"] for r in reports)
    body: List[Any] = [dbc.ListGroup(items, flush=True)]
    if not any_present:
        body.append(
            html.Small(NO_PIPELINE_REPORTS, className="text-muted d-block mt-2")
        )

    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-file-earmark-text me-2"),
            html.Strong("Pipeline Reports"),
        ]),
        dbc.CardBody(body),
    ], className="mb-4")


def build_realtime_performance_panel(stats: Optional[Dict[str, Any]]) -> Any:
    """Realtime throughput / trends / alerts panel, or empty in batch mode.

    ``stats`` is the output of ``realtime_stats_loader.load_realtime_stats``
    (None => batch run, render nothing). Shows throughput KPIs, a per-batch read
    trend, and any alerts.
    """
    if not stats:
        return ""
    perf = stats.get("performance", {})
    totals = stats.get("totals", {})
    session = stats.get("session", {})
    trends = stats.get("trends", {})
    alerts = stats.get("alerts", [])

    kpis = dbc.Row([
        _kpi_tile(format_quantity(perf.get("reads_per_second"), "/s"), "Est. reads/sec",
                  "bi-speedometer2", title=ESTIMATE_NOTE),
        _kpi_tile(format_quantity(perf.get("files_per_second"), "/s"), "Files/sec", "bi-files"),
        _kpi_tile(format_quantity(perf.get("batches_per_minute"), "/min"), "Batches/min", "bi-collection"),
        _kpi_tile(format_quantity(totals.get("total_estimated_reads"), nd=0), "Reads (estimated)",
                  "bi-bar-chart", title=ESTIMATE_NOTE),
        _kpi_tile(format_quantity(session.get("total_batches"), nd=0), "Batches", "bi-stack"),
    ], className="g-2 mb-3")

    # Per-batch read trend (if available).
    reads = trends.get("batch_read_counts") or []
    trend = ""
    if reads:
        fig = go.Figure(go.Scatter(
            y=reads, x=list(range(1, len(reads) + 1)),
            mode="lines+markers", line=dict(color="#0d6efd"),
        ))
        fig.update_layout(
            height=220, margin=dict(l=40, r=10, t=10, b=30),
            xaxis_title=BATCH_AXIS_LABEL, yaxis_title=READS_AXIS_LABEL, paper_bgcolor="white",
            plot_bgcolor="white",
        )
        trend = dcc.Graph(figure=fig, config={"displayModeBar": False})

    # Alerts.
    alert_items = []
    _level_color = {"error": "danger", "warning": "warning", "info": "info"}
    for a in alerts[:PERF_ALERT_CAP]:
        lvl = str(a.get("level", "info"))
        alert_items.append(dbc.ListGroupItem(
            [dbc.Badge(lvl.upper(), color=_level_color.get(lvl, "secondary"), className="me-2"),
             a.get("message", "")],
            className="py-1",
        ))
    alerts_block = (
        html.Div([html.Strong("Alerts", className="d-block mt-2 mb-1"),
                  dbc.ListGroup(alert_items, flush=True)])
        if alert_items else ""
    )

    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-activity me-2"),
            html.Strong("Live Performance"),
            html.Small(" (realtime run)", className="text-muted ms-1"),
        ]),
        dbc.CardBody([kpis, trend, alerts_block]),
    ], className="mb-4")


def _assembly_absent_card(body: Any) -> Any:
    """The Assembly card with an explanation instead of statistics."""
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-diagram-3 me-2"),
            html.Strong("Assembly"),
        ]),
        dbc.CardBody(body),
    ], className="mb-4")


def _declined_rows(declined: List[Dict[str, Any]]) -> Any:
    """One row per declined candidate (``viewmodels.reports.declined_target``
    decides the words and the share of the depth needed)."""
    rows = []
    for d in map(declined_target, declined):
        bar = None
        if d.depth_percent is not None:
            bar = dbc.Progress(value=d.depth_percent, style={"height": "6px"},
                               color="warning" if d.depth_percent < 100 else "success",
                               className="mb-1")
        rows.append(html.Div([
            html.Div([
                html.Strong(d.target),
                dbc.Badge(d.reason_label, color="light", text_color="muted",
                          className="border ms-2"),
            ], className="d-flex align-items-center mb-1"),
        ] + ([bar] if bar is not None else []) + [
            html.Small(d.detail, className="text-muted"),
        ], className="mb-3"))
    return rows


def _assembly_absent_panel(enabled: Optional[bool],
                           failed_samples: Optional[List[str]],
                           decisions: Optional[List[Dict[str, Any]]] = None) -> Any:
    """Why there is no assembly, as a card rather than a blank space."""
    failed = [str(s) for s in (failed_samples or [])]
    declined = [d for d in (decisions or []) if d.get("decision") == "declined"]
    if declined and not failed:
        # The pipeline measured and said no. That is a result, not an absence.
        return _assembly_absent_card([
            dbc.Badge(ASSEMBLY_DECLINED_TITLE, color="warning", className="mb-2"),
            html.P(ASSEMBLY_DECLINED_MESSAGE, className="small text-muted mb-3"),
        ] + _declined_rows(declined))
    if failed:
        return _assembly_absent_card([
            dbc.Badge(ASSEMBLY_FAILED_TITLE, color="danger", className="me-2"),
            html.Span(failed_alone_message(failed), className="small"),
        ])
    # A recorded failure outranks "not enabled": the caller may not know
    # whether assembly was on, but a marker proves a task ran and failed.
    if enabled is False:
        return _assembly_absent_card(
            dbc.Badge(ASSEMBLY_OFF_TITLE, color="light",
                      text_color="muted", className="border"))
    if enabled:
        return _assembly_absent_card(
            html.Span(ASSEMBLY_AWAITING_MESSAGE, className="small text-muted"))
    return _assembly_absent_card(
        dbc.Badge(NOT_PRODUCED, color="light", text_color="muted",
                  className="border"))


def _assembly_block(a: Dict[str, Any]) -> Any:
    """One assembly: KPI row, depth caveat and its longest contigs."""
    s = a.get("summary", {})
    coverage = assembly_coverage(a)
    kpis = dbc.Row([
        _kpi_tile(format_quantity(s.get("total_contigs"), nd=0), "Contigs", "bi-diagram-2"),
        _kpi_tile(format_quantity(s.get("total_length"), nd=0), "Total bp", "bi-rulers"),
        _kpi_tile(format_quantity(s.get("largest_contig"), nd=0), "Largest bp", "bi-arrows-expand"),
        _kpi_tile(format_quantity(s.get("n50"), nd=0), "N50", "bi-bullseye"),
        _kpi_tile(format_quantity(s.get("circular_contigs"), nd=0), "Circular", "bi-arrow-repeat"),
        _kpi_tile(f"{coverage:.0f}x" if coverage is not None else "--",
                  "Median depth", "bi-layers"),
    ], className="g-2 mb-2")
    # Top contigs by length.
    contigs = sorted(a.get("contigs", []), key=lambda c: c.get("length", 0), reverse=True)[:CONTIG_CAP]
    rows = [
        html.Tr([
            html.Td(c.get("name", "")),
            html.Td(f"{c.get('length', 0):,}"),
            html.Td(f"{c.get('coverage', 0):.1f}x" if c.get("coverage") else "--"),
            html.Td("yes" if c.get("is_circular") else "no"),
        ]) for c in contigs
    ]
    table = (
        dbc.Table([
            html.Thead(html.Tr([html.Th("Contig"), html.Th("Length"),
                                html.Th("Depth"), html.Th("Circular")])),
            html.Tbody(rows),
        ], size="sm", striped=True, className="mb-0")
        if rows else html.Small(NO_CONTIG_DETAIL, className="text-muted")
    )
    # An assembly built at low coverage is a set of fragments, not a
    # genome, and the contig count and N50 read as though it were one.
    note = depth_note(coverage)
    depth_alert = (dbc.Alert(note, color="warning", className="py-2 px-3 small mb-2")
                   if note else None)
    return html.Div([
        html.Strong(decision_target(a) if a.get("taxid") else a.get("sample", ""),
                    className="d-block mb-2"),
        kpis,
    ] + ([depth_alert] if depth_alert else []) + [table], className="mb-3")


def _assembly_outcome_blocks(decisions, failed_samples) -> List[Any]:
    """Declined targets and failed tasks, shown beside produced assemblies."""
    blocks: List[Any] = []
    # Targets the pipeline measured and declined belong in the same panel:
    # rendered only when nothing assembled, one assembly hid all of them.
    declined = [d for d in (decisions or []) if d.get("decision") == "declined"]
    if declined:
        blocks.append(html.Div([
            html.Hr(className="my-3"),
            dbc.Badge(declined_section_title(len(declined)),
                      color="warning", className="mb-2"),
        ] + _declined_rows(declined)))
    failed = [str(x) for x in (failed_samples or [])]
    if failed:
        blocks.append(html.Div([
            dbc.Badge(ASSEMBLY_FAILED_TITLE, color="danger", className="me-2"),
            html.Span(failed_beside_message(failed), className="small"),
        ], className="mt-2"))

    return blocks


def build_assembly_panel(assemblies: List[Dict[str, Any]],
                         enabled: Optional[bool] = None,
                         failed_samples: Optional[List[str]] = None,
                         decisions: Optional[List[Dict[str, Any]]] = None) -> Any:
    """Per-sample assembly summary and contigs, or why there are none.

    ``assemblies`` is the output of ``assembly_loader.load_assembly_stats``.

    This used to return the empty string for an empty list, with the docstring
    "assembly not run, render nothing" -- so a run with assembly off, a run
    whose assemblies all failed, and a run still assembling were the same
    blank space. A failed assembly reached no surface at all (assembly audit,
    2026-09-03, A4). ``enabled`` and ``failed_samples`` separate those cases;
    ``enabled=None`` means the caller could not tell, and the panel says only
    that nothing was produced.
    """
    if not assemblies:
        return _assembly_absent_panel(enabled, failed_samples, decisions)
    blocks = [_assembly_block(a) for a in assemblies]
    blocks.extend(_assembly_outcome_blocks(decisions, failed_samples))

    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-diagram-3 me-2"),
            html.Strong("Assembly"),
        ]),
        dbc.CardBody(blocks),
    ], className="mb-4")


def build_taxpasta_panel(rows: List[Dict[str, Any]],
                         name_by_taxid: Optional[Dict[int, str]] = None,
                         top_n: int = TAXPASTA_TOP_N) -> Any:
    """Cross-sample standardized abundance (taxpasta), or empty when none.

    ``rows`` are ``{sample, taxid, count}`` from ``taxpasta_loader``. Pivots to a
    taxon x sample matrix (top ``top_n`` taxa by total count) and labels taxa with
    ``name_by_taxid`` (from the Kraken2 data) since the taxpasta TSV has no names.
    """
    if not rows:
        return ""
    name_by_taxid = name_by_taxid or {}
    samples = sorted({r["sample"] for r in rows})

    by_taxid: Dict[int, Dict[str, int]] = {}
    totals: Dict[int, int] = {}
    for r in rows:
        tid, s, c = r["taxid"], r["sample"], r["count"]
        by_taxid.setdefault(tid, {})[s] = by_taxid.setdefault(tid, {}).get(s, 0) + c
        totals[tid] = totals.get(tid, 0) + c

    top = sorted(totals, key=totals.get, reverse=True)[:top_n]
    header = html.Thead(html.Tr(
        [html.Th("Taxon"), html.Th("Total")] + [html.Th(s) for s in samples]
    ))
    body_rows = []
    for tid in top:
        label = name_by_taxid.get(tid) or f"taxid {tid}"
        cells = [html.Td(f"{by_taxid[tid].get(s, 0):,}") for s in samples]
        body_rows.append(html.Tr(
            [html.Td(label), html.Td(f"{totals[tid]:,}")] + cells
        ))
    table = dbc.Table([header, html.Tbody(body_rows)],
                      size="sm", striped=True, hover=True, responsive=True,
                      className="mb-0")

    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-table me-2"),
            html.Strong("Standardized abundance (taxpasta)"),
            html.Small(f" - {taxpasta_summary(len(top), len(samples))}",
                       className="text-muted ms-1"),
        ]),
        dbc.CardBody(table),
    ], className="mb-4")


def build_multiqc_embed(reports: List[Dict[str, Any]]) -> Any:
    """Inline iframe of the MultiQC report when present, else empty;
    ``reports`` as for ``build_pipeline_reports_card``."""
    mqc = next((r for r in reports if r["key"] == "multiqc" and r["exists"]), None)
    if not mqc:
        return ""
    return dbc.Card([
        dbc.CardHeader([
            html.I(className="bi bi-clipboard-data me-2"),
            html.Strong("MultiQC (embedded)"),
        ]),
        dbc.CardBody(
            html.Iframe(
                src=mqc["url"],
                style={"width": "100%", "height": "70vh", "border": "0"},
            ),
            className="p-0",
        ),
    ], className="mb-4")
