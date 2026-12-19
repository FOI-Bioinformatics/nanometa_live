"""Dash renderers for the Dashboard's view models.

The tiles, the Sample Quality card and the sample table render a
``DashboardView``, a ``QualityCard`` and ``SampleTableRow`` values
(``viewmodels/dashboard.py``). ``report_dialog_outputs`` renders a
``PathogenReport`` (``viewmodels/pathogen_report.py``) as the 17 outputs of
the Pathogen Report dialog, in the order ``handle_view_report`` declares
them, with the components ``dashboard_helpers`` builds for the same dialog
(the reference buttons, the detection-details rows). Every word and number
comes from the view; nothing here reads a file or decides a state. A number
the view does not state (None: not measured) is shown as Dash's "not
available" mark, ``NO_VALUE_TEXT``, never as 0.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

import dash_bootstrap_components as dbc
from dash import html

from nanometa_live.app.layouts.dashboard_layout import no_active_alerts
from nanometa_live.app.tabs.dashboard_helpers import _meta_row, _ref_button
from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT

#: The Sample Quality card's icon colour of each measured level (Dash's
#: palette; the level itself is the view's).
QUALITY_ICON_COLOURS = {"excellent": "#28a745", "good": "#0dcaf0",
                        "fair": "#ffc107", "poor": "#dc3545"}
_NO_LEVEL_COLOUR = "#6c757d"


def _count_text(value: Any, thousands: bool = True) -> str:
    if value is None:
        return NO_VALUE_TEXT
    return f"{value:,}" if thousands else str(value)


def tile_texts(view: Any) -> Tuple[str, str]:
    """(Sequences Analyzed, Organisms Found) of a ``DashboardView``."""
    return (_count_text(view.sequences_analysed),
            _count_text(view.organisms_found, thousands=False))


def quality_card_children(card: Any) -> List[Any]:
    """The Sample Quality card's children for a ``QualityCard``: the
    level's word and the mean Q, or the view's mark without a level."""
    colour = QUALITY_ICON_COLOURS.get(card.level)
    icon = html.I(className="bi bi-shield-check",
                  style={"fontSize": "28px",
                         "color": colour or _NO_LEVEL_COLOUR})
    label = html.P("Sample Quality",
                   className="dashboard-metric-label text-muted mb-0")
    if colour is None:
        return [icon, html.H3(card.label,
                              className="dashboard-metric-value mb-0"),
                label]
    return [icon,
            html.H3(card.label, className="dashboard-metric-value mb-0",
                    style={"color": colour}),
            html.P(card.mean_q_text, className="text-muted small mb-0"),
            label]


#: The Bootstrap colour of each notice level (Dash's palette).
NOTICE_COLOURS = {"critical": "danger", "warning": "warning", "info": "info",
                  "success": "success"}


def _group_heading(heading: str) -> Any:
    return dbc.ListGroupItem(
        html.Small(heading, className="fw-bold text-uppercase"),
        className="py-1 bg-light", style={"letterSpacing": "0.05em"})


def _notice_item(notice: Any) -> Any:
    colour = NOTICE_COLOURS.get(notice.level, "info")
    item_class = "py-2"
    if notice.level == "critical":
        item_class += " critical-alert-item"
    if notice.resolved:
        item_class += " resolved-alert-item"
    return dbc.ListGroupItem([
        html.Div([
            html.I(className=f"bi {notice.icon} me-2",
                   style={"color": f"var(--bs-{colour})"}),
            html.Span(notice.message),
        ]),
        html.Small(notice.at_text, className="text-muted d-block mt-1"),
    ], className=item_class)


def notice_list_component(notices: Any) -> Any:
    """The general alerts list for a ``NoticeList``: its groups in the
    view's order, each under its heading, and the sentence of the notices
    a group's cap hides. An empty list is the "No Active Alerts" block."""
    if not notices.groups:
        return no_active_alerts()
    items: List[Any] = []
    for group in notices.groups:
        items.append(_group_heading(group.heading))
        items.extend(_notice_item(n) for n in group.notices)
        if group.hidden_text:
            items.append(dbc.ListGroupItem(
                html.Small(group.hidden_text, className="text-muted"),
                className="py-2"))
    return dbc.ListGroup(items, flush=True)


def notices_badge_colour(notices: Any) -> str:
    """The count badge's colour: that of the most severe level present,
    "secondary" without a notice."""
    for level in ("critical", "warning", "info", "success"):
        if notices.counts.get(level):
            return NOTICE_COLOURS[level]
    return "secondary"


def sample_table_rows(rows: Sequence[Any]) -> List[Dict[str, Any]]:
    """The grid's row data for ``SampleTableRow`` values (the fields the
    grid's columns name)."""
    return [{
        "sample": r.sample,
        "status": r.status_label,
        "quality": r.grade_label,
        "reads": _count_text(r.reads),
        "organisms": NO_VALUE_TEXT if r.species is None else r.species,
        "bases": r.bases_text,
        "n50": r.n50_text,
        "class_rate": r.match_rate_text,
    } for r in rows]

#: The label of the time the report was built (parity row DASH-28: Dash
#: labelled the moment the dialog was opened "Reported").
REPORT_TIME_LABEL = "Report generated"

#: The dialog's colour of each report tone (``PathogenReport.tone``): red
#: only for an entry among the hits that put the verdict in ACTION
#: REQUIRED (parity row DASH-68); the threat level is stated in words.
REPORT_TONE_COLOURS = {"alarm": "danger", "warning": "warning",
                       "neutral": "secondary"}


def _threat_banner(report: Any) -> Any:
    """The banner above the dialog, in the colour of the report's tone:
    the threat level of a pathogen record, else the word of the state."""
    colour = REPORT_TONE_COLOURS[report.tone]
    if report.state == "error":
        return html.Div([
            html.I(className="bi bi-exclamation-triangle me-2"),
            report.threat_label,
        ], className=f"alert alert-{colour} text-center py-2")
    if report.state == "not_watched":
        return html.Div([
            html.I(className="bi bi-info-circle me-2"), report.threat_label,
        ], className=f"alert alert-{colour} text-center py-2")
    info = threat_level_info(report.threat_level)
    return html.Div([
        html.I(className=f"bi {info['icon']} me-2",
               style={"fontSize": "20px"}),
        html.Strong(report.threat_label, style={"fontSize": "16px"},
                    title=report.threat_meaning),
        html.Div(report.threat_meaning, className="small fw-normal mt-1"),
    ], className=f"alert alert-{colour} text-center py-2 mb-0",
       style={"borderLeft": f"5px solid var(--bs-{colour})"})


def _references(report: Any) -> Any:
    if not report.references:
        return ""
    return [
        html.Label("References", className="text-muted small d-block mb-2"),
        html.Div([_ref_button(link.label, link.url)
                  for link in report.references]),
    ]


def _detection_meta(report: Any) -> Any:
    """The detection-details rows, in the order Dash's builder uses."""
    if report.state == "error":
        return ""
    items: List[Any] = [_meta_row(REPORT_TIME_LABEL,
                                  report.generated_at_text)]
    if report.taxid_validation_label is not None:
        items.append(_meta_row("Name check", report.taxid_validation_label,
                               badge="secondary"))
    if report.detected_in_text is not None:
        items.append(_meta_row("Detected in", report.detected_in_text))
        items.append(_meta_row("Across samples",
                               report.across_samples_text))
    if report.lineage_text is not None:
        items.append(_meta_row("Lineage", report.lineage_text))
    elif report.gtdb_lineage_text is not None:
        items.append(_meta_row("GTDB lineage", report.gtdb_lineage_text))
    return html.Div(items, className="small")


def _report_data(report: Any, alert: Optional[Dict[str, Any]]
                 ) -> Dict[str, Any]:
    """The dialog's Store: the Taxonomy ID the dialog states (None when it
    states none, as from a watched card's error report, whose number is the
    manager's key), on every opening, with the name and threat level, and
    the ACTION REQUIRED alert its Acknowledge is for
    (``dashboard_acknowledge.dialog_alert``), None when there is none."""
    return {"taxid": report.shown_taxid, "name": report.name,
            "threat_level": report.threat_level, "alert": alert}


def report_dialog_outputs(report: Any, *,
                          alert: Optional[Dict[str, Any]]) -> List[Any]:
    """The 17 outputs of the Pathogen Report dialog for ``report``, opened
    on ``alert`` or on none."""
    return [
        True, report.name, report.common_name, report.annotation,
        report.category, report.bsl,
        "N/A" if report.reads is None else f"{report.reads:,}",
        report.abundance_text, report.read_support_label,
        "N/A" if report.shown_taxid is None else str(report.shown_taxid),
        report.action, REPORT_TONE_COLOURS[report.tone],
        " ".join(report.notes), _references(report),
        _threat_banner(report), _detection_meta(report),
        _report_data(report, alert),
    ]
