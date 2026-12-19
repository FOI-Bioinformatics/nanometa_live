"""Dash rendering of the Validation page's Consensus sub-tab.

``load_consensus_data`` stores the consensus view of the selection
(``viewmodels/validation_consensus.gather_consensus``) with ``consensus_store``:
each row once under ``results``, the view's other fields under ``view`` and
the results folder the FASTA download opens from. The other callbacks rebuild
the view (``consensus_from_store``) and draw it: the empty state with its
cause (V17), the selector, the statistics badges with their levels (V19) and
the FASTA download through the sandboxed opener (V21). Every state and
sentence is the view's; the badges keep Dash's colours.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Any, Dict, List, Mapping, Optional, Tuple

from dash import html
import dash_bootstrap_components as dbc

from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.viewmodels.validation import Diagnosis
from nanometa_live.viewmodels.validation_consensus import (
    LEVEL_CAUTION,
    NO_CONSENSUS_TITLE,
    NO_FASTA_NOTE,
    ConsensusRow,
    ConsensusView,
    fasta_for,
)
from nanometa_live.viewmodels.validation_texts import ReadGroup

logger = logging.getLogger(__name__)

_HIDDEN = {"display": "none"}
_VISIBLE = {"display": "block"}


def _plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def consensus_store(view: ConsensusView, results_dir: Optional[str],
                    selected_sample: Any) -> Dict[str, Any]:
    """The Store's payload of ``view``: its rows once, under ``results``, the
    view's other fields under ``view``, and the results folder the FASTA
    download opens from (``fasta_for`` confines it to validation/consensus/)."""
    plain = _plain(view)
    rows = plain.pop("rows")
    return {"results": rows, "view": plain, "results_dir": results_dir,
            "selected_sample": selected_sample}


def _row(d: Mapping[str, Any]) -> ConsensusRow:
    return ConsensusRow(**{**d, "badges": tuple(tuple(b) for b in d["badges"])})


def consensus_from_store(data: Any) -> Optional[ConsensusView]:
    """The consensus view a Store payload of ``consensus_store`` holds; None
    for any other payload."""
    if not isinstance(data, Mapping) or not isinstance(data.get("view"), Mapping):
        return None
    v = dict(data["view"])
    try:
        return ConsensusView(**{
            **v,
            "diagnosis": None if v["diagnosis"] is None else Diagnosis(**v["diagnosis"]),
            "rows": tuple(_row(r) for r in data.get("results") or ()),
            "groups": tuple(ReadGroup(**g) for g in v["groups"]),
        })
    except (KeyError, TypeError, ValueError) as exc:
        logger.debug("consensus store holds no view: %s", exc)
        return None


def _find(view: Optional[ConsensusView], key: Optional[str]) -> Optional[ConsensusRow]:
    if view is None or not key:
        return None
    return next((r for r in view.rows if r.key == key), None)


def consensus_empty_state(data: Any):
    """(empty-state style, controls style, empty-state children) of the
    stored view: its rows, else why there are none (V17: the diagnosis, or
    the sentence of a run without consensus generation)."""
    view = consensus_from_store(data)
    if view is not None and view.rows:
        return _HIDDEN, _VISIBLE, []
    if view is None:
        title, message = NO_CONSENSUS_TITLE, "Waiting for validation data..."
    else:
        title, message = view.consensus_title, view.consensus_message
    return _VISIBLE, _HIDDEN, EmptyStateMessage(title=title, message=message,
                                                icon="bi-card-text")


def consensus_selector(data: Any, current: Optional[str]):
    """(options, value) of the consensus selector: the view's sample sections
    and rows; the value is the current one while it is offered, else the
    view's default (the first row with a sequence)."""
    view = consensus_from_store(data)
    if view is None or not view.rows:
        return [], None
    options: List[Dict[str, Any]] = []
    for group in view.groups:
        options.append({"label": group.header, "value": f"__header__:{group.sample}",
                        "disabled": True})
        options.extend({"label": r.label, "value": r.key}
                       for r in view.rows if r.sample_id == group.sample)
    values = {o["value"] for o in options if not o.get("disabled")}
    return options, (current if current in values else view.default_key)


def _badge(label: str, text: str, level: str) -> Any:
    caution = level == LEVEL_CAUTION
    return dbc.Col(dbc.Card(dbc.CardBody([
        html.Div(text, className="h5 mb-0" + (" text-warning" if caution else "")),
        html.Small(label, className="text-muted"),
    ], className="py-2 text-center"), className="border-warning" if caution else "border"),
        md="auto")


def consensus_stats(selected_key: Optional[str], data: Any) -> Any:
    """The statistics of the selected row: Dash's warning for a result
    without a consensus, else its badges (V19: a caution is drawn in Dash's
    warning colour and stated by its sentence), its caption, and the note of
    a sequence whose FASTA is not on disk."""
    row = _find(consensus_from_store(data), selected_key)
    if row is None:
        return ""
    if row.warning is not None:
        return dbc.Alert([html.I(className="bi bi-info-circle me-2"), row.warning],
                         color="warning", className="mb-0")
    children = [dbc.Row([_badge(*b) for b in row.badges], className="g-2 mb-2")]
    if row.caution_text:
        children.append(dbc.Alert(
            [html.I(className="bi bi-exclamation-triangle-fill me-2"), row.caution_text],
            color="warning", className="mb-2 py-2", style={"fontSize": "13px"}))
    children.append(html.Small(row.caption, className="text-muted"))
    if row.fasta_note:
        children.append(html.Div(html.Small(row.fasta_note, className="text-muted")))
    return html.Div(children)


def consensus_download(selected_key: Optional[str], data: Any
                       ) -> Tuple[Optional[dict], Optional[dict]]:
    """(download, toast) of the selected row's FASTA, read only through the
    sandboxed opener (V21); Dash's toasts otherwise."""
    row = _find(consensus_from_store(data), selected_key)
    if row is None:
        return None, {"title": "Nothing to Download",
                      "message": "Select a species with a consensus sequence first.",
                      "color": "warning"}
    opened = fasta_for(data.get("results_dir"), row) if row.fasta_available else None
    if opened is None:
        return None, {"title": "No Consensus", "message": row.fasta_note or NO_FASTA_NOTE,
                      "color": "warning"}
    try:
        content = b"".join(opened.chunks()).decode("utf-8", errors="replace")
    finally:
        opened.close()
    return dict(content=content, filename=f"{row.sample_id}_taxid{row.taxid}_consensus.fasta",
                type="text/plain"), None
