"""Dash rendering of the Validation page's Genome Coverage sub-tab.

The Genome Coverage callbacks rebuild the Validation view from
``validation-data-store`` (``validation_render.view_from_store``) and draw its
coverage section (``viewmodels/validation_coverage.coverage_section``): the
summary, the empty state, the cards, the selector and the export. The plots
and the statistics draw one result's coverage detail
(``viewmodels/validation_coverage_detail.gather_coverage_detail``) through
``app/components/coverage_plots.py``. The Consensus sub-tab's rendering is
``consensus_helpers``.

Every count, state and sentence is the view's, the one the API serialises;
this module only lays them out, in Dash's own colours (plan 3f ruling 3 is
React only). Dash's selector values and View Coverage indexes stay
"{sample}_{taxid}".
"""
from __future__ import annotations

import dataclasses
import logging
from typing import Any, Dict, List, Mapping, Optional

import dash_bootstrap_components as dbc
from dash import html

from nanometa_live.app.components.coverage_plots import (
    create_coverage_depth_figure,
    create_coverage_stats_summary,
    create_cumulative_coverage_figure,
    create_depth_histogram_figure,
    create_empty_coverage_figure,
)
from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.layouts.validation_layout import result_card_frame, status_card_frame
from nanometa_live.app.tabs.validation_render import shown_state, view_from_store
from nanometa_live.app.tabs.validation_status_helpers import empty_state_view
from nanometa_live.app.tabs.validation_tab_helpers import (
    _CARD_LIST_INITIAL_LIMIT,
    _build_paginated_card_list,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.viewmodels import validation_coverage as vc
from nanometa_live.viewmodels import validation_coverage_detail as vcd
from nanometa_live.viewmodels.validation import ValidationView
from nanometa_live.viewmodels.validation_coverage_statements import GENOME_COVERED
from nanometa_live.viewmodels.validation_texts import row_key_parts

logger = logging.getLogger(__name__)

_HIDDEN = {"display": "none"}
_VISIBLE = {"display": "block"}
_COVERAGE_ICON = "bi-bar-chart-line"


# --------------------------------------------------------------------------- #
# The coverage section
# --------------------------------------------------------------------------- #

def dash_value(sample: str, taxid: int) -> str:
    """Dash's selector value and View Coverage index of a result."""
    return f"{sample}_{taxid}"


def coverage_section(data: Any, config: Optional[Mapping[str, Any]] = None):
    """The coverage section of the stored view, the message of a Store written
    when the load failed, or None (nothing loaded yet)."""
    shown = shown_state(data)
    if isinstance(shown, ValidationView):
        return vc.coverage_section(shown, config)
    return shown


def _note(text: str) -> dbc.Alert:
    return dbc.Alert([html.I(className="bi bi-info-circle me-2"), html.Span(text)],
                     color="info", className="text-center")


def summary(section: Any) -> Any:
    """The summary above the cards: the sentence of a selection without any
    result (or of a failed load), else the "Validation Summary" card of the
    checks (V13: each check once; V1's checks and reads lines)."""
    if section is None:
        return ""
    if isinstance(section, str):
        return _note(section)
    if section.message:
        return _note(section.message)
    if not section.cards:
        return ""
    s = section.summary
    return status_card_frame(
        s.confirmed, s.partial, s.low, s.no_data, s.failed_text,
        html.Small(s.checks_text, className="text-muted d-block"),
        html.Small(s.reads_text, className="d-block"))


def _icon(section: vc.CoverageSection) -> str:
    if section.coverage_state != "none" or section.coverage_title == vc.NO_COVERAGE_DATA_TITLE:
        return _COVERAGE_ICON
    status = {"code": section.diagnosis.code} if section.diagnosis is not None else {}
    return empty_state_view(status, section.message)[1]


def empty_state(section: Any, config: Optional[Mapping[str, Any]]):
    """(empty-state style, its children, controls style) of ``section``."""
    if section is None:
        return _VISIBLE, EmptyStateMessage(
            title=vc.NO_COVERAGE_DATA_TITLE, message="Waiting for validation data...",
            icon=_COVERAGE_ICON), _HIDDEN
    if isinstance(section, str):
        method = str((config or {}).get("validation_method", "") or "").lower()
        if method == "blast":
            title, message, icon = (vc.COVERAGE_NOT_RUN_TITLE, vc.COVERAGE_NOT_RUN_MESSAGE,
                                    _COVERAGE_ICON)
        else:
            title, icon = empty_state_view({}, section)
            if title == "No Validation Results":
                title, icon = vc.NO_COVERAGE_DATA_TITLE, _COVERAGE_ICON
            message = section
        return _VISIBLE, EmptyStateMessage(title=title, message=message, icon=icon), _HIDDEN
    if section.coverage_state == "results":
        return _HIDDEN, [], _VISIBLE
    return _VISIBLE, EmptyStateMessage(
        title=section.coverage_title, message=section.coverage_message,
        icon=_icon(section)), _HIDDEN


def coverage_card(card: vc.CoverageCard) -> dbc.Card:
    """A coverage card from its texts: Mapping Confidence and the measured
    genome breadth (V14), and View Coverage."""
    return result_card_frame(
        species=card.species, status=card.status, badge=card.badge,
        explanation=card.explanation, reads_text=card.reads_text,
        percent_text=card.percent_validated_text, identity_text=card.identity_text,
        metric=(card.metric_label, card.metric_text, card.metric_hint),
        extra_metric=(GENOME_COVERED, card.genome_breadth_text, ""),
        detail_text=card.detail_text, progress=card.percent_validated or 0.0,
        sample_id=card.sample_id, coverage_index=dash_value(card.sample_id, card.taxid))


def cards(section: Any, show_all: bool) -> Any:
    """The section's cards in its order (V15), 30 until Show all; only the
    cards shown are built (3,096 cards took about 5 s at 129 x 24)."""
    if not isinstance(section, vc.CoverageSection) or not section.cards:
        return ""
    shown = section.cards if show_all else section.cards[:_CARD_LIST_INITIAL_LIMIT]
    return _build_paginated_card_list(
        [coverage_card(c) for c in shown], show_all=bool(show_all),
        show_all_button_id="coverage-show-all-btn", total=len(section.cards))


def selector(section: Any, current: Optional[str]):
    """(options, value) of the coverage selector: the section's sample
    sections and entries, named by the view (V7); the value is the current
    one while it is offered, else the first."""
    if not isinstance(section, vc.CoverageSection) or not section.entries:
        return [], None
    options: List[Dict[str, Any]] = []
    for group in section.selector:
        options.append({"label": group.header, "value": f"__header__:{group.sample}",
                        "disabled": True})
        for key, sample, label in section.entries:
            if sample == group.sample:
                options.append({"label": label,
                                "value": dash_value(sample, row_key_parts(key)[1])})
    values = [o["value"] for o in options if not o.get("disabled")]
    return options, (current if current in values else values[0])


def export(data: Any, config: Optional[Mapping[str, Any]], filename: str):
    """(download, toast) of the coverage export: the section's CSV (V18), or
    Dash's toast when the stored view holds no coverage result."""
    view = view_from_store(data)
    section = vc.coverage_section(view, config) if view is not None else None
    if section is None or not section.cards:
        return None, {"title": "Nothing to Export",
                      "message": "No minimap2 coverage results are available to export.",
                      "color": "warning"}
    return dict(content=vc.coverage_csv(section, view), filename=filename,
                type="text/csv"), None


# --------------------------------------------------------------------------- #
# One result's plots and statistics
# --------------------------------------------------------------------------- #

def coverage_target(selected_key: Optional[str]) -> Optional[vcd.CoverageTarget]:
    """The result a Dash selector value "{sample}_{taxid}" names, or None."""
    sample, _sep, taxid = str(selected_key or "").rpartition("_")
    if not sample or not taxid.isdigit():
        return None
    return vcd.CoverageTarget(sample, int(taxid))


def plots(selected_key: Optional[str], min_mapq: Any, depth: Any, batch: Optional[str],
          config: Optional[Mapping[str, Any]]):
    """(depth figure, cumulative figure, histogram, statistics, section style)
    of the selected result's coverage detail. A state other than ok keeps the
    section visible, with the detail's sentence beside placeholder figures."""
    empty = create_empty_coverage_figure
    if not selected_key:
        return empty(), empty(), empty(), "", _HIDDEN
    target = coverage_target(selected_key)
    main_dir = resolve_outdir_for_fingerprint(dict(config)) if config else None
    if target is None:
        detail = vcd.error_detail(sample_id="", message=vcd.NO_PAF_MESSAGE)
        detail = dataclasses.replace(detail, state=vcd.STATE_NO_PAF)
    else:
        detail = vcd.gather_coverage_detail(row=target, main_dir=main_dir,
                                            min_mapq=min_mapq, depth=depth, batch=batch)
    if detail.state != vcd.STATE_OK:
        colour = "danger" if detail.state == vcd.STATE_ERROR else "warning"
        alert = [dbc.Alert(detail.message, color=colour, className="text-center")]
        if detail.horizon_note:
            alert.append(html.Div(html.Small(detail.horizon_note, className="text-muted")))
        figure = lambda: empty(title="No coverage data", message=detail.message)  # noqa: E731
        return figure(), figure(), figure(), html.Div(alert), _VISIBLE
    return (create_coverage_depth_figure(detail), create_cumulative_coverage_figure(detail),
            create_depth_histogram_figure(detail), create_coverage_stats_summary(detail),
            _VISIBLE)
