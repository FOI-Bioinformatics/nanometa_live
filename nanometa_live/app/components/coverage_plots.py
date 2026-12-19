"""
Coverage plot components for the validation tab.

Renders one result's coverage detail (``viewmodels/validation_coverage_detail``,
the view the API serialises) as Dash's three Plotly figures and its statistics
row:

1. Genome coverage depth (area chart with range slider)
2. Cumulative coverage curve
3. Depth distribution histogram

Every number, title, label, stretch and sentence is the detail's; this module
only lays them out, in Dash's own colours (the React colour rules of plan 3f
ruling 3 do not reach Dash).
"""

import math

import plotly.graph_objects as go
from dash import html
import dash_bootstrap_components as dbc
# Importing plotly_theme registers the "nanometa" Plotly template as an
# import-time side effect (plotly_theme calls _safe_register_templates() at
# module load); the figures below reference that template by name. The
# previous explicit register_templates() call re-registered it on every
# worker-process import for no benefit.
import nanometa_live.app.utils.plotly_theme  # noqa: F401

#: Dash's colour of each interpretation level.
_LEVEL_COLOURS = {"good": "success", "partial": "warning", "low": "danger",
                  "none": "secondary"}


def _in_stretches(x, stretches) -> list:
    """Whether each of the sorted positions ``x`` lies in one of the sorted
    ``stretches`` (first, last)."""
    out, i = [], 0
    for xv in x:
        while i < len(stretches) and stretches[i][1] < xv:
            i += 1
        out.append(i < len(stretches) and stretches[i][0] <= xv)
    return out


def create_coverage_depth_figure(detail) -> go.Figure:
    """The depth plot of ``detail``: the smoothed depth as a filled line, the
    stretches below the threshold the detail marks (at most 50, joined or
    capped as its note says) filled in red under it, the threshold line, and
    the amplicon zoom as the default x-range (the range slider still reaches
    the whole reference)."""
    series = detail.depth
    threshold = detail.applied_depth
    x, y = list(series.x), list(series.y)
    marked = _in_stretches(x, series.below)

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=y,
        mode="lines",
        fill="tozeroy",
        fillcolor="rgba(31, 119, 180, 0.3)",
        line=dict(color="rgba(31, 119, 180, 0.8)", width=1),
        name="Depth",
        hovertemplate="Position: %{x:,.0f} bp<br>Depth: %{y:.1f}x<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=x, y=[v if m else math.nan for v, m in zip(y, marked)],
        mode="lines",
        fill="tozeroy",
        fillcolor="rgba(220, 53, 69, 0.25)",
        line=dict(color="rgba(220, 53, 69, 0.6)", width=0),
        name=series.below_label,
        hoverinfo="skip",
        showlegend=True,
    ))
    fig.add_hline(
        y=threshold,
        line_dash="dash",
        line_color="#6c757d",
        annotation_text=series.threshold_label,
        annotation_position="top right",
        annotation_font_size=11,
        annotation_font_color="#6c757d",
    )
    fig.update_layout(
        title=dict(text=series.title, font=dict(size=14, color="#374151")),
        xaxis=dict(
            title=series.x_label,
            rangeslider=dict(visible=True, thickness=0.06),
            tickformat=",",
        ),
        yaxis=dict(title=series.y_label),
        template="nanometa",
        height=450,
        margin=dict(l=50, r=30, t=50, b=30),
        font=dict(family="Arial, sans-serif", size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(size=11),
        ),
        showlegend=True,
        hovermode="x unified",
    )
    if series.x_range is not None:
        fig.update_xaxes(range=list(series.x_range))
    return fig


def create_cumulative_coverage_figure(detail) -> go.Figure:
    """The cumulative curve of ``detail``: the share of the genome (or of the
    covered region, for concentrated coverage) at or above each depth, with
    the whole-genome note when the detail has one."""
    series = detail.cumulative
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=list(series.x), y=list(series.y),
        mode="lines",
        fill="tozeroy",
        fillcolor="rgba(40, 167, 69, 0.2)",
        line=dict(color="#28a745", width=2),
        hovertemplate=f"Depth >= %{{x}}x<br>{series.y_label}: %{{y:.1f}}<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text=series.title, font=dict(size=13, color="#374151")),
        xaxis_title=series.x_label,
        yaxis_title=series.y_label,
        yaxis_range=[0, 105],
        template="nanometa",
        height=280,
        margin=dict(l=50, r=20, t=40, b=40),
        font=dict(family="Arial, sans-serif", size=12),
        showlegend=False,
        hovermode="x",
    )
    if series.note:
        fig.add_annotation(
            text=series.note,
            xref="paper", yref="paper", x=0.98, y=0.95,
            showarrow=False, font=dict(size=10, color="#6c757d"),
        )
    return fig


def create_depth_histogram_figure(detail) -> go.Figure:
    """The histogram of ``detail``: covered positions by depth in its 50
    bins, with the covered mean marked."""
    edges = detail.histogram_edges
    centers = [(a + b) / 2 for a, b in zip(edges, edges[1:])]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=centers, y=list(detail.histogram_counts),
        customdata=list(detail.histogram_labels),
        marker_color="rgba(13, 110, 253, 0.7)",
        hovertemplate="Depth: %{customdata}<br>Positions: %{y:,}<extra></extra>",
    ))
    if detail.histogram_mean is not None:
        fig.add_vline(
            x=detail.histogram_mean,
            line_dash="dash",
            line_color="#fd7e14",
            annotation_text=detail.histogram_mean_label,
            annotation_position="top right",
            annotation_font_size=10,
        )
    fig.update_layout(
        title=dict(text="Distribution of coverage depth across covered positions",
                   font=dict(size=13, color="#374151")),
        xaxis_title="Number of overlapping sequences",
        yaxis_title="Number of covered positions",
        yaxis_tickformat=",",
        template="nanometa",
        height=280,
        margin=dict(l=50, r=20, t=40, b=40),
        font=dict(family="Arial, sans-serif", size=12),
        showlegend=False,
        bargap=0.05,
    )
    return fig


def _icon(colour: str) -> str:
    if colour == "success":
        return "check-circle"
    return "exclamation-triangle" if colour in ("warning", "danger") else "info-circle"


def coverage_notes(detail) -> list:
    """The detail's notes, each a small muted line: the horizon of the
    single-batch view, how the stretches below the threshold were marked,
    and what the histogram leaves out (V16)."""
    notes = [detail.horizon_note,
             detail.depth.below_note if detail.depth is not None else None,
             detail.histogram_note]
    return [html.Div(html.Small(text, className="text-muted")) for text in notes if text]


def create_coverage_stats_summary(detail) -> html.Div:
    """The statistics row of ``detail`` (label, value, tooltip), its
    interpretation in Dash's colour for its level, the conserved-region
    caveat when there is one, and the detail's notes."""
    cols = [dbc.Col(
        html.Div([
            html.Small(stat.label, className="text-muted d-block"),
            html.Strong(stat.value_text),
        ], className="text-center", title=stat.tooltip),
        className="col",
    ) for stat in detail.stats]
    colour = _LEVEL_COLOURS.get(detail.interpretation_level, "secondary")
    children = [
        dbc.Row(cols, className="mb-2 g-2"),
        dbc.Alert(
            [html.I(className=f"bi bi-{_icon(colour)}-fill me-2"),
             html.Span(detail.interpretation_text)],
            color=colour,
            className="mb-0 py-2",
            style={"fontSize": "13px"},
        ),
    ]
    if detail.caveat:
        children.append(dbc.Alert(
            [html.I(className="bi bi-info-circle-fill me-2"), html.Span(detail.caveat)],
            color="warning", className="mb-0 mt-2 py-2", style={"fontSize": "12px"},
        ))
    notes = coverage_notes(detail)
    if notes:
        children.append(html.Div(notes, className="mt-2"))
    return html.Div(children)


def create_empty_coverage_figure(
    title: str = "No coverage data",
    message: str = "Select a species to view coverage",
) -> go.Figure:
    """Create a placeholder figure when no data is available."""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper", yref="paper",
        x=0.5, y=0.5,
        showarrow=False,
        font=dict(size=14, color="#9CA3AF"),
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="#374151")),
        template="nanometa",
        height=300,
        margin=dict(l=50, r=30, t=40, b=30),
        font=dict(family="Arial, sans-serif", size=12),
    )
    return fig
