"""Dash components of the Quality Control tab, rendered from the QC views.

Every number, band, word and state on the QC tab is decided in
``viewmodels/qc.py``, ``viewmodels/qc_cards.py``, ``viewmodels/qc_table.py``
and ``viewmodels/qc_charts.py``, which the HTTP API serialises too. The
functions here only lay those decisions out as Dash components, in the
colours the Dash tab gives each level: green, amber, red and grey (the React
page shows a level by its word and icon instead).
"""
from typing import Any, Dict, List, Optional

import dash_bootstrap_components as dbc
from dash import html

from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.components.organism_components import (
    BaseQualityCard,
    ReadStatisticsCard,
)
from nanometa_live.core.utils.time_text import moment
from nanometa_live.viewmodels.qc import (
    TONE_ACTION,
    TONE_GOOD,
    TONE_NONE,
    Guidance,
    QcView,
    StageSlot,
    StageStrip,
)
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_POOR,
    ReadSetNote,
)
from nanometa_live.viewmodels.qc_table import STATUS_GLYPHS, QcTable

#: The stage strip's placeholder, without a strip to show.
WAITING_FOR_DATA = "Waiting for data..."
#: The prefix of the strip's time line; the time is when the results last
#: changed (C8), never the time of the render.
LAST_UPDATED = "Last updated"
#: The two cards' empty states.
NO_QUALITY_TITLE = "No Quality Data"
NO_QUALITY_MESSAGE = "Base quality metrics will appear here once data is loaded"
NO_READ_STATS_TITLE = "No Read Statistics"
NO_READ_STATS_MESSAGE = "Read statistics will appear here once data is loaded"
BASE_ERROR_PREFIX = "Error loading base quality: "
READ_ERROR_PREFIX = "Error loading read statistics: "

#: The strip's arrow colour by level, as Dash's stylesheet names it.
_DELTA_CLASSES = {LEVEL_GOOD: "green", LEVEL_FAIR: "amber",
                  LEVEL_POOR: "red"}
#: The guidance box by tone: (background, text, accent, icon), the locked
#: WCAG AA token pairs of the stage strip and the table cells.
_GUIDANCE_STYLES = {
    TONE_GOOD: ("#d4edda", "#155724", "#155724", "check-circle-fill"),
    TONE_ACTION: ("#f8d7da", "#721c24", "#721c24", "exclamation-octagon-fill"),
}
_REVIEW_STYLE = ("#fff3cd", "#664d03", "#664d03", "exclamation-triangle-fill")


# --------------------------------------------------------------------------- #
# The stage strip
# --------------------------------------------------------------------------- #

def _slot(slot: StageSlot, slot_class: str) -> html.Div:
    count_class = "stage-strip-count" + (
        " stage-strip-count--unavailable" if slot.count is None else "")
    children = [html.Div(slot.heading, className="stage-strip-slot-heading"),
                html.Div(slot.count_text, className=count_class)]
    if slot.note:
        children.append(html.Div(slot.note,
                                 className="stage-strip-unavailable-note"))
    children.append(html.Div(slot.subtitle, className="stage-strip-subtitle"))
    return html.Div(children, className=slot_class)


def _arrow(text: str, level: Optional[str]) -> html.Div:
    colour = _DELTA_CLASSES.get(level, "muted")
    return html.Div([
        html.I(className="bi bi-arrow-right stage-strip-arrow-icon"),
        html.Div(text, className=f"stage-strip-delta stage-strip-delta--{colour}"),
    ], className="stage-strip-arrow-col")


def time_line(data_changed_at: Optional[float]) -> Optional[str]:
    """"Last updated HH:MM:SS" of the time the results last changed, with
    the date unless it is today's (``moment``); None without one."""
    if data_changed_at is None:
        return None
    return f"{LAST_UPDATED} {moment(data_changed_at)}"


def render_stage_strip(stage: Optional[StageStrip]) -> html.Div:
    """Raw, quality-filtered and classified reads joined by two arrows,
    the share removed and the classification rate; the placeholder without
    a strip."""
    if stage is None:
        return html.Div([html.Div(
            WAITING_FOR_DATA,
            className="stage-strip-slot-heading text-center py-3")],
            className="stage-strip-container")
    slots = html.Div([
        _slot(stage.raw, "stage-strip-slot stage-strip-slot--raw"
              if stage.raw.note else "stage-strip-slot"),
        _arrow(stage.filter_delta_text, None),
        _slot(stage.filtered, "stage-strip-slot stage-strip-slot--filtered"),
        _arrow(stage.classification_rate.text, stage.classification_rate.level),
        _slot(stage.classified, "stage-strip-slot stage-strip-slot--classified"),
    ], className="stage-strip-slots")
    line = time_line(stage.data_changed_at)
    children = ([html.Div(line, className="stage-strip-timestamp")]
                if line else []) + [slots]
    return html.Div(children, className="stage-strip-container")


# --------------------------------------------------------------------------- #
# The guidance banner
# --------------------------------------------------------------------------- #

def render_guidance(guidance: Guidance):
    """The banner, or "" when the view has none."""
    if guidance.tone == TONE_NONE:
        return ""
    bg, fg, accent, icon = _GUIDANCE_STYLES.get(guidance.tone, _REVIEW_STYLE)
    if guidance.items:
        body = html.Ul([html.Li(item) for item in guidance.items],
                       className="mb-0 mt-2")
    else:
        body = html.Span(guidance.body)
    return html.Div(
        [html.I(className=f"bi bi-{icon} me-2"), html.Strong(guidance.lead), body],
        style={"backgroundColor": bg, "color": fg,
               "border": "1px solid #e9ecef",
               "borderLeft": f"6px solid {accent}",
               "borderRadius": "8px", "padding": "12px 16px"},
        className="mb-0")


# --------------------------------------------------------------------------- #
# The two cards and the heading above them
# --------------------------------------------------------------------------- #

def with_read_set_note(card, note: Optional[ReadSetNote]):
    """``card`` followed by its read-set caption and any mismatch line."""
    if note is None:
        return card
    lines = [html.Small(note.caption,
                        className="text-muted d-block mt-1 qc-read-set-caption")]
    if note.mismatch:
        lines.append(html.Small(note.mismatch,
                                className="text-warning d-block qc-read-set-mismatch"))
    return html.Div([card, *lines])


def render_base_quality(view: QcView):
    """The Base Quality card, its empty state, or the error of the load."""
    if view.state == "error":
        return dbc.Alert(BASE_ERROR_PREFIX + view.message, color="danger",
                         className="text-center")
    card = view.base_quality
    if card is None:
        return EmptyStateMessage(title=NO_QUALITY_TITLE,
                                 message=NO_QUALITY_MESSAGE,
                                 icon="bi-speedometer2")
    return with_read_set_note(BaseQualityCard(card), card.read_set)


def render_read_statistics(view: QcView):
    """The Read Statistics card, its empty state, or the error of the load."""
    if view.state == "error":
        return dbc.Alert(READ_ERROR_PREFIX + view.message, color="danger",
                         className="text-center")
    card = view.read_statistics
    if card is None:
        return EmptyStateMessage(title=NO_READ_STATS_TITLE,
                                 message=NO_READ_STATS_MESSAGE,
                                 icon="bi-rulers")
    return with_read_set_note(ReadStatisticsCard(card), card.read_set)


def after_filtering_source(view: QcView) -> str:
    """The source beside "After filtering" (C11), e.g. " (fastp)"; empty
    when no card has data."""
    heading = view.after_filtering_heading
    return "" if heading is None else f" {heading}"


# --------------------------------------------------------------------------- #
# The technical lines and the Sample Breakdown rows
# --------------------------------------------------------------------------- #

def technical_texts(view: QcView) -> List[str]:
    """The ten technical lines, in the order of their Dash outputs."""
    return [line.text for line in view.technical]


def table_row_data(table: QcTable) -> List[Dict[str, Any]]:
    """AG Grid's rows: each cell's value and text as the view states them,
    and the level by which the grid colours it. A value that was not
    measured is null and the grid shows "--"."""
    return [{
        "sample": row.sample,
        "display_name": row.display_name,
        "reads_cumul": row.reads_cumul,
        "classified_rate_cumul": row.rate_cumul.text,
        "classified_rate_cumul_num": row.rate_cumul.value,
        "rate_cumul_level": row.rate_cumul.level,
        "reads_latest": row.reads_latest,
        "classified_rate_latest": row.rate_latest.text,
        "classified_rate_latest_num": row.rate_latest.value,
        "rate_latest_level": row.rate_latest.level,
        "mean_quality": row.mean_q.value,
        "mean_q_level": row.mean_q.level,
        "status": f"{STATUS_GLYPHS[row.status]} {row.status_label}",
        "status_code": row.status,
    } for row in table.rows]


def csv_download(sample: Optional[str], csv_text: str,
                 stamp: str) -> Dict[str, str]:
    """The ``dcc.Download`` payload of a view's CSV (``qc_csv``, C10),
    named after the selection and ``stamp``."""
    label = (sample if sample and sample != "All Samples" else "all_samples")
    return {"content": csv_text, "filename": f"qc_report_{label}_{stamp}.csv",
            "type": "text/csv"}
