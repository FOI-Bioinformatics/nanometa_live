"""Per-read BLAST detail figures and renderers for the validation tab.

Companions to ``coverage_plots.py``: the three per-read histograms (identity,
alignment length, bitscore), drawn from the bins the per-read view sends
(``viewmodels/validation_reads.py``, 30 bins over every read), the
classification-confidence badge with its reasons and the sentence on what
the call weighs, and the column definitions of the two grids. Dash's
colours are kept; the numbers and words are the view's.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

import plotly.graph_objects as go
from dash import html
import dash_bootstrap_components as dbc

import nanometa_live.app.utils.plotly_theme  # noqa: F401  (registers template)

#: Dash's colour of each histogram: identity, alignment length, bitscore.
_HISTOGRAM_COLORS = ("#2c7fb8", "#41b6c4", "#7fcdbb")


def _histogram(hist: Any, color: str) -> go.Figure:
    """One histogram from its bins: a bar per bin over its edges."""
    fig = go.Figure()
    if hist.counts:
        edges = list(hist.edges)
        fig.add_trace(go.Bar(
            x=[(a + b) / 2 for a, b in zip(edges, edges[1:])],
            y=list(hist.counts),
            width=[b - a for a, b in zip(edges, edges[1:])],
            customdata=list(hist.labels),
            hovertemplate="%{customdata}<br>%{y} reads<extra></extra>",
            marker_color=color,
        ))
    fig.update_layout(
        template="nanometa",
        title=hist.title,
        xaxis_title=hist.x_label,
        yaxis_title="Reads",
        margin=dict(l=40, r=20, t=40, b=40),
        showlegend=False,
        bargap=0,
    )
    return fig


def histogram_figures(histograms: Sequence[Any]) -> List[go.Figure]:
    """The identity, alignment-length and bitscore histograms of a per-read
    view (``ReadsView.histograms``)."""
    return [_histogram(h, c) for h, c in zip(histograms, _HISTOGRAM_COLORS)]


_CONFIDENCE_COLORS = {"high": "success", "moderate": "warning", "low": "danger"}


def render_confidence(reads: Any) -> Any:
    """The classification-confidence call of a per-read view: its level
    badge and score in the view's words, the reasons, and the sentence on
    what the call weighs. Empty without a call."""
    if not reads.confidence_level_text:
        return ""
    color = _CONFIDENCE_COLORS.get(reads.confidence_level, "secondary")
    return dbc.Card(
        dbc.CardBody([
            html.Div([
                html.Span("Classification confidence: ", className="fw-bold"),
                dbc.Badge(reads.confidence_level_text, color=color, className="ms-1"),
                html.Span(f"  (score {reads.confidence_score_text})",
                          className="text-muted ms-2"),
            ], className="mb-2"),
            html.Ul([html.Li(r, className="small") for r in reads.confidence_reasons],
                    className="mb-2"),
            html.Div(reads.confidence_help, className="small text-muted"),
        ]),
        className="border mb-3",
    )


def top_subjects_columns() -> List[Dict[str, Any]]:
    """AG-Grid column defs for the top-subject breakdown table."""
    return [
        {"field": "sseqid", "headerName": "Reference subject", "flex": 2,
         "headerTooltip": "Reference accession the reads aligned to."},
        {"field": "reads", "headerName": "Reads", "flex": 1,
         "headerTooltip": "Number of reads whose best hit was this subject."},
        {"field": "mean_pident", "headerName": "Mean identity (%)", "flex": 1},
    ]


def per_read_columns() -> List[Dict[str, Any]]:
    """AG-Grid column defs for the per-read detail table."""
    return [
        {"field": "qseqid", "headerName": "Read", "flex": 2},
        {"field": "sseqid", "headerName": "Best hit", "flex": 2},
        {"field": "pident", "headerName": "Identity (%)", "flex": 1},
        {"field": "length", "headerName": "Aln length", "flex": 1},
        {"field": "bitscore", "headerName": "Bitscore", "flex": 1},
        {"field": "evalue", "headerName": "E-value", "flex": 1},
        {"field": "qcovs", "headerName": "Query cov (%)", "flex": 1},
    ]
