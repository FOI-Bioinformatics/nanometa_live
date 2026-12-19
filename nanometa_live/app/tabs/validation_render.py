"""Dash rendering of the Validation view's sequence-matching (BLAST) sub-tab.

``load_validation_data`` stores the view of ``gather_validation`` as JSON
(``view_store``): ``results`` holds each row's slim result dict, which the
Genome Coverage and Consensus callbacks read as before, and ``view`` the
view's own fields. The BLAST callbacks rebuild the view from the store
(``view_from_store``) and draw it: the summary, the empty state, the cards,
the match-quality chart, the table, the per-read selector and detail and
both exports. Every count, state and sentence is the view's, the one the
API serialises; this module only lays them out, in Dash's own colours (the
React colour corrections of plan 3e do not reach Dash).
"""
from __future__ import annotations

import dataclasses
import logging
from typing import Any, Dict, List, Mapping, Optional, Tuple

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import html

from nanometa_live.app.components.blast_detail_plots import (
    histogram_figures,
    per_read_columns,
    render_confidence,
    top_subjects_columns,
)
from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.layouts.validation_layout import (
    result_card_frame,
    status_card_frame,
)
from nanometa_live.app.tabs.validation_status_helpers import empty_state_view
from nanometa_live.app.tabs.validation_tab_helpers import (
    _build_paginated_card_list,
    _create_empty_identity_plot,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.viewmodels import validation_reads as vr
from nanometa_live.viewmodels.validation import (
    NO_IDENTITY_TEXT,
    STATE_DIAGNOSTIC,
    STATE_ERROR,
    BatchState,
    Diagnosis,
    MethodSummary,
    ValidationRow,
    ValidationView,
    build_rows,
    gather_validation,
    sort_rows,
)
from nanometa_live.viewmodels.validation_texts import ReadGroup, row_key_parts

logger = logging.getLogger(__name__)

_HIDDEN = {"display": "none"}
_VISIBLE = {"display": "block"}
#: Dash's colour of a match-quality bar by mean identity (>= 95, >= 90, else).
_BAR_GREEN, _BAR_AMBER, _BAR_RED = "#28a745", "#fd7e14", "#dc3545"


# --------------------------------------------------------------------------- #
# The view in the Store
# --------------------------------------------------------------------------- #

def _plain(value: Any) -> Any:
    """A dataclass tree as JSON-plain data; a row's ``store`` is left out
    (the Store's ``results`` holds it)."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name))
                for f in dataclasses.fields(value) if f.name != "store"}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    return value


def view_store(view: ValidationView, selected_sample: Any) -> Dict[str, Any]:
    """The Store's payload of ``view``.

    ``results``, ``message`` and ``status`` keep the shape the Genome
    Coverage callbacks read: the rows' slim dicts, the sentence of a view
    without results (the diagnosis, the error, or correction V5's sentence
    for a sample without results) and the diagnosis. ``view`` holds the
    view's other fields for the BLAST callbacks. Each row is stored once,
    as its slim dict: ``view_from_store`` rebuilds the view's rows from
    them (``validation.build_rows``) with ``row_names``, the names the view gave
    results whose dict has none (V7: decided when the view was built). Up
    to nine callbacks upload the Store per change."""
    if view.state != "ok":
        message = view.message
    elif not view.rows:
        message = view.blast_message
    else:
        message = None
    plain = _plain(view)
    del plain["rows"]
    plain["row_names"] = {str(r.taxid): r.species for r in view.rows
                          if not r.store.get("species") and r.species != f"taxid {r.taxid}"}
    store: Dict[str, Any] = {
        "results": [dict(r.store) for r in view.rows], "message": message,
        "selected_sample": selected_sample, "view": plain}
    if view.diagnosis is not None:
        d = view.diagnosis
        store["status"] = {"code": d.code, "severity": d.severity, "headline": d.headline,
                           "detail": d.detail, "message": view.message}
    return store


def _pairs(values) -> Tuple[Tuple[str, str], ...]:
    return tuple(tuple(v) for v in values)


def view_from_store(data: Any) -> Optional[ValidationView]:
    """The view a Store payload of ``view_store`` holds; None for any other
    payload (the empty Store of a page that has not loaded yet)."""
    if not isinstance(data, Mapping) or not isinstance(data.get("view"), Mapping):
        return None
    v = dict(data["view"])
    try:
        names = {int(taxid): name for taxid, name in v.pop("row_names").items()}
        rows = build_rows(data.get("results") or [], names)
        b = v["batch"]
        return ValidationView(**{
            **v,
            "batch": BatchState(b["available"], b["mode"], b["batch"],
                                _pairs(b["options"]), b["overflow_text"]),
            "diagnosis": None if v["diagnosis"] is None else Diagnosis(**v["diagnosis"]),
            "rows": rows,
            "blast": MethodSummary(**v["blast"]),
            "minimap2": MethodSummary(**v["minimap2"]),
            "status_filters": _pairs(v["status_filters"]),
            "sort_options": _pairs(v["sort_options"]),
            "read_groups": tuple(ReadGroup(**g) for g in v["read_groups"]),
            "chart_keys": tuple(v.get("chart_keys") or ()),
        })
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        logger.debug("validation store holds no view: %s", exc)
        return None


def _blast(view: ValidationView) -> List[ValidationRow]:
    return [r for r in view.rows if r.method_class == "blast"]


# --------------------------------------------------------------------------- #
# The summary, the empty state and the cards
# --------------------------------------------------------------------------- #

def _note(text: str, color: str = "info") -> dbc.Alert:
    return dbc.Alert([html.I(className="bi bi-info-circle me-2"), html.Span(text)],
                     color=color, className="text-center")


def shown_state(data: Any) -> Any:
    """What the summary and the empty state draw from a Store payload: its
    view, else the message of a Store written when the load failed
    (``load_validation_data``), else None (nothing loaded yet)."""
    view = view_from_store(data)
    if view is None and isinstance(data, Mapping) and data.get("message"):
        return str(data["message"])
    return view


def summary(view: Any) -> Any:
    """The summary above the cards (``shown_state``): a load failure's
    message, the diagnosis, the error, the sentence
    of a sample without results, or the "Validation Summary" card of the
    BLAST-class results (V1: checks and species; V10: the reads line)."""
    if view is None:
        return ""
    if isinstance(view, str):
        return _note(view)
    if view.state == STATE_DIAGNOSTIC:
        d = view.diagnosis
        children = [html.I(className="bi bi-info-circle me-2"), html.Strong(d.headline)]
        if d.detail:
            children.append(html.Div(d.detail, className="small mt-1"))
        return dbc.Alert(children, color=d.severity)
    if view.state == STATE_ERROR:
        return _note(view.message)
    if view.blast_state == "sample_without_results":
        return _note(view.blast_message)
    s = view.blast
    return status_card_frame(
        s.confirmed, s.partial, s.low, s.no_data, s.failed_text,
        html.Small(s.checks_text, className="text-muted d-block"),
        html.Small(s.reads_text, className="d-block"))


def empty_state(view: Any):
    """(empty-state style, its children, results-section style) of
    ``shown_state``'s answer."""
    if view is None:
        return _VISIBLE, EmptyStateMessage(
            title="No Validation Results", message="Waiting for validation data...",
            icon="bi-shield-check"), _HIDDEN
    if isinstance(view, str):
        title, icon = empty_state_view({}, view)
        return _VISIBLE, EmptyStateMessage(title=title, message=view, icon=icon), _HIDDEN
    if view.state == STATE_DIAGNOSTIC:
        _title, icon = empty_state_view({"code": view.diagnosis.code}, view.message)
        return _VISIBLE, EmptyStateMessage(
            title=view.diagnosis.title, message=view.message, icon=icon), _HIDDEN
    if view.state == STATE_ERROR:
        title, icon = empty_state_view({}, view.message)
        return _VISIBLE, EmptyStateMessage(title=title, message=view.message,
                                           icon=icon), _HIDDEN
    if view.blast_state == "results":
        return _HIDDEN, [], _VISIBLE
    return _VISIBLE, EmptyStateMessage(title=view.blast_title, message=view.blast_message,
                                       icon="bi-shield-check"), _HIDDEN


def result_card(row: ValidationRow) -> dbc.Card:
    """A BLAST-class result's card from the row's texts."""
    return result_card_frame(
        species=row.species, status=row.status, badge=row.badge,
        explanation=row.explanation, reads_text=row.reads_text,
        percent_text=row.percent_validated_text, identity_text=row.identity_text,
        metric=("Read Alignment %", row.read_alignment_text, "Higher = stronger"),
        detail_text=row.detail_text, progress=row.percent_validated or 0.0,
        sample_id=row.sample_id)


def cards(view: Optional[ValidationView], status_filter: Optional[str],
          sort_by: Optional[str], show_all: bool) -> Any:
    """The cards of the BLAST-class results, filtered by status (V2: the
    filter's words are the status words) and in the view's order."""
    rows = [] if view is None else _blast(view)
    if not rows:
        return ""
    if status_filter and status_filter != "all":
        rows = [r for r in rows if r.status == status_filter]
    if not rows:
        label = dict((value, label) for label, value in view.status_filters).get(
            status_filter, status_filter)
        return dbc.Alert(f"No BLAST results match the filter: {label}",
                         color="info", className="text-center")
    shown = [result_card(r) for r in sort_rows(rows, sort_by or "percent_validated")]
    return _build_paginated_card_list(shown, show_all=bool(show_all),
                                      show_all_button_id="blast-show-all-btn")


# --------------------------------------------------------------------------- #
# The chart and the table
# --------------------------------------------------------------------------- #

def _bar_colour(mean: float) -> str:
    return _BAR_GREEN if mean >= 95 else _BAR_AMBER if mean >= 90 else _BAR_RED


def identity_figure(view: Optional[ValidationView]) -> go.Figure:
    """The match-quality chart: one bar per BLAST-class result whose mean
    identity was measured, labelled "species (sample)", with its min-max
    range when that was measured, and the view's reference line."""
    if view is None:
        return _create_empty_identity_plot()
    bars = [r for r in _blast(view) if r.identity_mean is not None]
    if not bars:
        return _create_empty_identity_plot(view.identity_chart_empty_text or NO_IDENTITY_TEXT)
    ranged = [r.identity_max is not None for r in bars]
    fig = go.Figure(go.Bar(
        x=[f"{r.species} ({r.sample_id})" for r in bars],
        y=[r.identity_mean for r in bars],
        error_y=dict(
            type="data", symmetric=False, color="#6c757d", thickness=1.5,
            visible=any(ranged),
            array=[r.identity_max - r.identity_mean if has else 0.0
                   for r, has in zip(bars, ranged)],
            arrayminus=[r.identity_mean - r.identity_min if has else 0.0
                        for r, has in zip(bars, ranged)]),
        marker_color=[_bar_colour(r.identity_mean) for r in bars],
        marker_line_width=0,
        text=[r.identity_text for r in bars],
        textposition="outside",
        textfont=dict(size=11, color="#374151"),
        customdata=[f"Range: {r.identity_range_text}%" if r.identity_range_text
                    else "Min/max range not available" for r in bars],
        hovertemplate="<b>%{x}</b><br>Mean identity: %{text}<br>"
                      "%{customdata}<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Match Quality by Species", font=dict(size=14, color="#374151")),
        xaxis_title="Species", yaxis_title="Match Quality (%)", yaxis_range=[0, 108],
        showlegend=False, template="nanometa", margin=dict(l=50, r=30, t=50, b=100),
        font=dict(family="Arial, sans-serif", size=12), bargap=0.3)
    fig.add_hline(
        y=view.reference_identity, line_dash="dash", line_color="#6c757d", line_width=1,
        annotation_text=view.reference_label, annotation_position="top right",
        annotation_font_size=10, annotation_font_color="#6c757d")
    return fig


def _rounded(value: Optional[float], digits: int) -> Optional[float]:
    return None if value is None else round(value, digits)


def table_rows(view: Optional[ValidationView]) -> List[Dict[str, Any]]:
    """The Detailed Results rows in the cards' default order; a value not
    measured is None (an empty cell), never 0."""
    if view is None:
        return []
    return [{
        "species": r.species, "sample_id": r.sample_id,
        "total_reads": r.total_reads, "validated_reads": r.validated_reads,
        "percent_validated": _rounded(r.percent_validated, 1),
        "percent_identity_mean": _rounded(r.identity_mean, 1),
        "identity_range": r.identity_range_text,
        "alignment_length_mean": _rounded(r.alignment_length_mean, 0),
        "coverage_breadth": (None if r.read_alignment is None
                             else round(r.read_alignment * 100, 1)),
        "reference_accession": r.reference_accession,
        "reference_length": r.reference_length,
        "status": r.status,
    } for r in sort_rows(_blast(view), "percent_validated")]


# --------------------------------------------------------------------------- #
# The per-read detail
# --------------------------------------------------------------------------- #

def _entry_label(row: ValidationRow) -> str:
    """Dash's selector entry: "{species} (taxid N)", or "taxid N" for a
    result the view could not name (V7: names come from the view)."""
    if row.species == f"taxid {row.taxid}":
        return row.species
    return f"{row.species} (taxid {row.taxid})"


def detail_options(view: Optional[ValidationView], current: Optional[str]):
    """(options, value) of the per-read selector: the view's sample sections
    (``read_groups``), each sample's organisms in status order; the value
    is the current one when it is still offered, else the first."""
    if view is None:
        return [], None
    options: List[Dict[str, Any]] = []
    blast = _blast(view)
    for group in view.read_groups:
        options.append({"label": group.header, "value": f"__header__:{group.sample}",
                        "disabled": True})
        seen, entries = set(), []
        for r in blast:
            if r.sample_id == group.sample and r.taxid not in seen:
                seen.add(r.taxid)
                entries.append(r)
        options.extend({"label": _entry_label(r), "value": r.key}
                       for r in sorted(entries, key=lambda r: r.status_rank))
    values = [o["value"] for o in options if not o.get("disabled")]
    if current in values:
        return options, current
    return options, (values[0] if values else None)


def _blank_detail():
    empty = go.Figure().update_layout(template="nanometa")
    return ("", empty, empty, empty, [], [], [], [], "")


def detail_outputs(reads: vr.ReadsView):
    """The detail panel of a per-read view: the confidence call, the three
    histograms, the subjects grid, the reads grid and the notes."""
    figures = histogram_figures(reads.histograms)
    notes = [reads.subjects_remainder, reads.horizon_note, reads.sampled_note]
    if reads.state != vr.STATE_OK:
        notes = [reads.message, reads.horizon_note]
        return ("", *figures, [], [], [], [], [html.Div(t) for t in notes if t])
    return (render_confidence(reads), *figures, top_subjects_columns(),
            [dict(s) for s in reads.top_subjects], per_read_columns(),
            [dict(r) for r in reads.page.rows], [html.Div(t) for t in notes if t])


def detail(selected_key: Optional[str], data: Any, config: Optional[dict],
           backend_status: Optional[dict] = None):
    """The detail of the result ``selected_key`` of the stored view. It
    describes the run so far (``run_so_far_target``); Dash's grid holds the
    whole table of 5,000 rows and pages itself."""
    view = view_from_store(data) if selected_key else None
    shown = None if view is None else next(
        (r for r in _blast(view) if r.key == selected_key), None)
    if shown is None:
        return _blank_detail()
    main_dir = resolve_outdir_for_fingerprint(config) if config else None
    # The backend status the page holds, as load_validation_data passes it,
    # so the run-so-far view is the memo's when the page loaded it.
    target = vr.run_so_far_target(view, shown, lambda: gather_validation(
        config=config, backend_status=backend_status, sample=view.sample,
        main_dir=main_dir))
    return detail_outputs(vr.target_reads(target, main_dir, limit=vr.TABLE_MAX_ROWS))


# --------------------------------------------------------------------------- #
# The exports
# --------------------------------------------------------------------------- #

def _toast(title: str, message: str, color: str = "warning") -> Dict[str, str]:
    return {"title": title, "message": message, "color": color}


def reads_export(selected_key: Optional[str], config: Optional[dict],
                 backend_status: Optional[dict] = None):
    """(download, toast) of the per-read export of ``selected_key``: every
    read's best hit (V4), from the run-so-far result of its sample and
    organism; a toast when there is nothing to export."""
    parts = row_key_parts(selected_key)
    main_dir = resolve_outdir_for_fingerprint(config) if config else None
    if parts is None or not main_dir:
        return None, _toast("Nothing to Export", "Select a species first.")
    sample, taxid = parts
    run = gather_validation(config=config, backend_status=backend_status,
                            sample=sample, main_dir=main_dir)
    row = vr.blast_row(run, sample, taxid)
    if row is None:
        return None, _toast("Nothing to Export", run.message if run.state == STATE_ERROR
                            else vr.NOT_IN_RUN_SO_FAR_MESSAGE)
    reads = vr.gather_reads(row=row, main_dir=main_dir)
    if reads.state != vr.STATE_OK:
        return None, _toast("Nothing to Export", reads.message)
    return dict(content=vr.reads_tsv(row=row, main_dir=main_dir),
                filename=f"{sample}_taxid{taxid}_per_read.tsv",
                type="text/tab-separated-values"), None
