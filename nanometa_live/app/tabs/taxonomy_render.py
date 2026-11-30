"""Dash's Taxonomy figures from a chart build or the Taxonomy view.

The view (``viewmodels/taxonomy.py``) sends the figure without its title and
legend annotation, and the Sankey's labels without a colour of their own,
because the caption and legend are data and the light-theme colours are
unreadable on React's dark theme. Dash draws them back into the figure here,
exactly as the builders did before (``decorate_figure``), and draws the
placeholders when there is nothing to chart. ``render_taxonomy`` gives the
three outputs of the tab's plot callback from a view: the figure, the
message beside it and the graph's style. Each state that draws no chart
says why in the view's own words (C1, C3), and the view's notes (C2, C4)
are a caution line beside a drawn chart.
"""
from typing import Any, Sequence

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from nanometa_live.app.components.modern_components import EmptyStateMessage

from nanometa_live.app.tabs.classification_helpers import (
    CHART_TITLE,
    NO_MATCH_TEXT,
    SANKEY_RANK_LEGEND,
    SUNBURST_RANK_LEGEND,
    WATCHED_COLOR,
    _sankey_info_figure,
    create_empty_sunburst,
    create_placeholder_sankey,
)

#: The Sankey's label colour on Dash's light page.
SANKEY_LABEL_COLOR = "#1F2937"
_TITLE_FONT = dict(size=18, color="#1F2937", family="Arial, sans-serif")


def _swatches(items: Sequence[Any], glyph: str, sep: str) -> str:
    return sep.join(f"<span style='color:{i.color}'>{glyph}</span> {i.label}" for i in items)


def legend_html(view: str, title: str, legend: Sequence[Any]) -> str:
    """The legend line Dash draws under the chart."""
    plain = [i for i in legend if not i.watched]
    if title == SANKEY_RANK_LEGEND:
        text = " (broad) " + _swatches(plain, "&#9632;", "  ") + " (specific)"
    elif title == SUNBURST_RANK_LEGEND:
        text = f"{title}: " + _swatches(plain, "●", " | ")
    else:
        text = f"{title}: " + _swatches(plain, "&#9632;", "  ") if plain else ""
    for item in legend:
        if item.watched:
            mark = "&#9632; " if view == "sankey" else ""
            text += f"   <span style='color:{WATCHED_COLOR}'>{mark}{item.label}</span>"
    return text


def _parts(build_or_view):
    """(view name, figure, empty text) of a ChartBuild or a TaxonomyView."""
    settings = getattr(build_or_view, "settings", None)
    view = settings.view if settings is not None else build_or_view.view
    text = build_or_view.empty_text
    if text is None and build_or_view.figure is None:
        text = getattr(build_or_view, "message", "") or NO_MATCH_TEXT
    return view, build_or_view.figure, text


def decorate_figure(build_or_view) -> go.Figure:
    """Dash's figure: the build's (or view's) figure with the title, caption
    and legend annotation, and the Sankey's labels in ``SANKEY_LABEL_COLOR``;
    a placeholder saying why when there is no figure."""
    view, figure, text = _parts(build_or_view)
    if figure is None:
        if view == "sunburst":
            return create_empty_sunburst(text)
        if text == NO_MATCH_TEXT:
            return create_placeholder_sankey(text)
        return _sankey_info_figure(text.replace("\n", "<br>"))
    fig = go.Figure(figure)
    sankey = view == "sankey"
    title = dict(text=(f"<b>{CHART_TITLE}</b><br>"
                       f"<span style='font-size:12px;color:#4B5563'>"
                       f"{build_or_view.caption}</span>"),
                 font=_TITLE_FONT, x=0.5, xanchor="center")
    if not sankey:
        title["y"] = 0.97
    fig.update_layout(title=title, annotations=[dict(
        text=legend_html(view, build_or_view.legend_title, build_or_view.legend),
        x=0.5, y=-0.03 if sankey else -0.05, xref="paper", yref="paper",
        showarrow=False, xanchor="center",
        font=dict(size=11, color="#6B7280") if sankey else dict(size=12, color="#4B5563"),
    )])
    if sankey:
        fig.update_traces(textfont_color=SANKEY_LABEL_COLOR, selector=dict(type="sankey"))
    return fig


GRAPH_VISIBLE = {"width": "100%"}
GRAPH_HIDDEN = {"width": "100%", "display": "none"}

#: The heading of each state that draws no chart; the view's message is the text.
STATE_TITLES = {
    "no_results": "No Classification Data Yet",
    "not_measured": "No Classification Data Yet",
    "no_output": "No Classification Data",
}
STATE_ICONS = {"no_results": "bi-diagram-3", "not_measured": "bi-hourglass",
               "no_output": "bi-inbox"}
#: not_measured because reports could not be read: waiting does not mend it,
#: so the heading does not say "Yet".
UNREADABLE_TITLE = "Classification Report Could Not Be Read"
UNREADABLE_ICON = "bi-exclamation-triangle"


def _state_heading(view):
    """(title, icon) of a state that draws no chart. ``not_measured`` is
    headed by its cause: no report readable yet, or reports listed as
    unreadable (the view's message says which)."""
    from nanometa_live.viewmodels.taxonomy import (
        NOT_MEASURED_AGGREGATE_MESSAGE, NOT_MEASURED_MESSAGE)
    if view.state == "not_measured" and view.message not in (
            NOT_MEASURED_MESSAGE, NOT_MEASURED_AGGREGATE_MESSAGE):
        return UNREADABLE_TITLE, UNREADABLE_ICON
    return (STATE_TITLES.get(view.state, "No Classification Data"),
            STATE_ICONS.get(view.state, "bi-diagram-3"))


def _hidden_figure() -> go.Figure:
    """A minimal figure while the graph is hidden."""
    fig = go.Figure()
    fig.update_layout(height=50, margin=dict(l=0, r=0, t=0, b=0),
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


def notes_caution(notes: Sequence[str]):
    """The view's notes as one caution line each, or None without notes."""
    if not notes:
        return None
    return dbc.Alert(
        [html.Div([html.I(className="bi bi-exclamation-triangle-fill me-2"), note],
                  className="taxonomy-note") for note in notes],
        color="warning", className="py-2 small mb-0")


def render_taxonomy(view):
    """(figure, info message, graph style) of the Dash Taxonomy tab for ``view``.

    ``ok``: the decorated figure, or the placeholder saying why nothing is
    drawn, with the notes beside it. ``error``: the view's message as an
    error, the graph hidden; the exception is never a label on a chart.
    Any other state: the empty-state component with the view's message.
    """
    notes = notes_caution(view.notes)
    if view.state == "ok":
        return decorate_figure(view), notes, GRAPH_VISIBLE
    if view.state == "error":
        alert = dbc.Alert([html.I(className="bi bi-exclamation-octagon-fill me-2"),
                           view.message], color="danger", className="mb-2")
        return _hidden_figure(), html.Div([alert, notes] if notes else [alert]), GRAPH_HIDDEN
    title, icon = _state_heading(view)
    empty = EmptyStateMessage(title=title, message=view.message, icon=icon)
    return _hidden_figure(), html.Div([empty, notes] if notes else [empty]), GRAPH_HIDDEN
