"""Dash renderers for the Dashboard's view models.

``report_dialog_outputs`` renders a ``PathogenReport``
(``viewmodels/pathogen_report.py``) as the 17 outputs of the Pathogen
Report dialog, in the order ``handle_view_report`` declares them, with
the components ``dashboard_helpers`` builds for the same dialog (the
reference buttons, the detection-details rows, the threat banner). Every
word comes from the view; nothing here reads a file or decides a state.
"""
from typing import Any, Dict, List

from dash import html

from nanometa_live.app.tabs.dashboard_helpers import _meta_row, _ref_button
from nanometa_live.core.config.threat_levels import threat_level_info

#: The label of the time the report was built, the word Dash's own builder
#: (``build_detection_meta``) uses for that moment, so that every path of
#: the dialog says the same. The correction to "Report generated" (parity
#: row DASH-28) is open; it is to be made on all paths together.
REPORT_TIME_LABEL = "Reported"


def _threat_banner(report: Any) -> Any:
    """The banner above the dialog: the threat level of a pathogen
    record, else the word of the state."""
    if report.state == "error":
        return html.Div([
            html.I(className="bi bi-exclamation-triangle me-2"),
            report.threat_label,
        ], className="alert alert-warning text-center py-2")
    if report.state == "not_watched":
        return html.Div([
            html.I(className="bi bi-info-circle me-2"), report.threat_label,
        ], className="alert alert-secondary text-center py-2")
    info = threat_level_info(report.threat_level)
    return html.Div([
        html.I(className=f"bi {info['icon']} me-2",
               style={"fontSize": "20px"}),
        html.Strong(report.threat_label, style={"fontSize": "16px"},
                    title=report.threat_meaning),
        html.Div(report.threat_meaning, className="small fw-normal mt-1"),
    ], className=f"alert alert-{report.action_level} text-center py-2 mb-0",
       style={"borderLeft": f"5px solid {info['hex']}"})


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


def _report_data(report: Any) -> Dict[str, Any]:
    """The dialog's Store: the Taxonomy ID it states, which the
    acknowledgement log names."""
    if report.state == "pathogen":
        return {"taxid": report.shown_taxid, "name": report.name,
                "threat_level": report.threat_level}
    if report.state == "not_watched":
        return {"taxid": report.shown_taxid,
                "ncbi_taxid": report.ncbi_taxid}
    return {"taxid": report.shown_taxid}


def report_dialog_outputs(report: Any) -> List[Any]:
    """The 17 outputs of the Pathogen Report dialog for ``report``."""
    return [
        True, report.name, report.common_name, report.annotation,
        report.category, report.bsl,
        "N/A" if report.reads is None else f"{report.reads:,}",
        report.abundance_text, report.read_support_label,
        "N/A" if report.shown_taxid is None else str(report.shown_taxid),
        report.action, report.action_level,
        " ".join(report.notes), _references(report),
        _threat_banner(report), _detection_meta(report),
        _report_data(report),
    ]
