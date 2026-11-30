"""
Pure helpers for the Validation tab.

Extracted from validation_tab.py so the registration function there stays focused
on Dash callback declarations: the status rank, the card pagination, the scope
and criteria lines, the Store of the Validation view, the batch choice and the
empty identity plot, with no Dash ``app`` capture, so they are unit-testable in
isolation. The decisions of the sub-tabs are the views' (``viewmodels/``).
"""

import logging
from typing import Any, List, Optional, Tuple

from dash import html
import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from nanometa_live.viewmodels.validation import (
    batch_state,
    enumerate_batch_ids,
    gather_validation,
)


logger = logging.getLogger(__name__)


# Cards rendered before the "Show all N" expander kicks in.
_CARD_LIST_INITIAL_LIMIT = 30


# Severity order used to float matched/validated results to the top of every
# list and dropdown. Lower rank = stronger evidence = shown first. Mirrors the
# ValidationStatus enum string values in
# core/parsers/blast_validation_parser.py (``low_confidence`` is an accepted
# alias for ``low``); unknown statuses sort with NO_DATA.
_STATUS_RANK = {
    "confirmed": 0,
    "partial": 1,
    "low": 2,
    "low_confidence": 2,
    "uncertain": 3,
    "no_data": 4,
    "failed": 5,
}


def status_rank(status: Any) -> int:
    """Return the sort rank for a validation status string (lower = first)."""
    return _STATUS_RANK.get(str(status or "").lower(), _STATUS_RANK["no_data"])


def _build_paginated_card_list(
    cards: List[Any],
    show_all: bool,
    show_all_button_id: str,
    total: Optional[int] = None,
) -> html.Div:
    """Wrap a list of result cards with a "showing N of M" footer + button.

    When ``show_all`` is False, only the first ``_CARD_LIST_INITIAL_LIMIT``
    cards are rendered with a button below offering to expand. When True
    (or when the list fits under the cap), every card is rendered with
    just the count footer. Empty lists return an empty Div. ``total``, when
    given, is the number of results of which ``cards`` holds the first ones
    (a caller that builds only the cards it shows).
    """
    total = len(cards) if total is None else total
    if total == 0:
        return html.Div([])

    visible_cards = cards if show_all or total <= _CARD_LIST_INITIAL_LIMIT \
        else cards[:_CARD_LIST_INITIAL_LIMIT]
    truncated = total - len(visible_cards)

    footer = []
    if truncated > 0:
        footer.append(
            html.Div(
                [
                    html.Span(
                        f"Showing {len(visible_cards)} of {total} results.",
                        className="text-muted me-2",
                    ),
                    dbc.Button(
                        f"Show all {total}",
                        id=show_all_button_id,
                        color="link",
                        size="sm",
                        n_clicks=0,
                        className="p-0",
                    ),
                ],
                className="text-center small mt-3 pt-2 border-top",
            )
        )
    elif total > _CARD_LIST_INITIAL_LIMIT:
        footer.append(
            html.Div(
                f"Showing all {total} results.",
                className="text-center small text-muted mt-3 pt-2 border-top",
            )
        )

    return html.Div(visible_cards + footer)


def _format_scope_text(selected_sample):
    """Build the scope line for the validation tab's intro banner."""
    if selected_sample and selected_sample != "All Samples":
        return f"Currently showing: {selected_sample}"
    return (
        "Currently showing: all samples (use the sample selector at "
        "the top of the dashboard to narrow to one)."
    )


def _format_criteria_text(config):
    """Build the criteria line for the validation tab's intro banner.

    The hit-rate and identity cutoffs are NOT config-driven: the
    displayed status comes from ``ValidationResult.determine_status``,
    which applies fixed thresholds (``CONFIRMED_THRESHOLD`` = 80%,
    ``MIN_IDENTITY_THRESHOLD`` = 90%, ``PARTIAL_THRESHOLD`` = 50%, defined
    on ``ValidationParser``). The constants are quoted here so the banner
    text cannot drift from the verdict logic. Only the minimap2 MAPQ floor
    is a real pipeline knob (``minimap2_min_mapq``, default 10), so that
    part stays config-driven.
    """
    from nanometa_live.core.parsers.blast_validation_parser import ValidationParser

    cfg = config or {}
    mapq = cfg.get("minimap2_min_mapq", 10)
    try:
        mapq_str = str(int(mapq))
    except (TypeError, ValueError):
        mapq_str = "10"

    confirmed = f"{ValidationParser.CONFIRMED_THRESHOLD:.0f}%"
    identity = f"{ValidationParser.MIN_IDENTITY_THRESHOLD:.0f}%"
    partial = f"{ValidationParser.PARTIAL_THRESHOLD:.0f}%"

    from nanometa_live.core.parsers.blast_validation_parser import (
        MIN_BREADTH_FOR_CONFIRMED, MIN_READS_FOR_CONFIRMED,
    )
    # Every rule determine_status applies, so a Partial beside a high hit
    # rate has a stated reason; MAPQ is a counting filter in the pipeline,
    # not a status rule (an organism at average MAPQ 3 read as if it had to
    # clear it).
    return (
        f"Confirmed: hit rate >= {confirmed} of classified reads, "
        f"mean identity >= {identity} and at least "
        f"{MIN_READS_FOR_CONFIRMED} validated reads; coverage results must "
        f"also cover at least {MIN_BREADTH_FOR_CONFIRMED * 100:.0f}% of the "
        f"reference genome (focused, amplicon-like coverage excepted). "
        f"Partial: hit rate >= {partial}. "
        f"Low Confidence: below that. "
        f"Minimap2 alignments with MAPQ >= {mapq_str} are counted "
        f"(pipeline setting minimap2_min_mapq)."
    )


def build_validation_store(config, backend_status, selected_sample, batch_id):
    """The Store payload of the Validation view of ``selected_sample``
    (``gather_validation``; the batch view when ``batch_id`` is set), as
    ``validation_render.view_store`` writes it: the rows' slim result dicts
    under ``results`` for the Genome Coverage callbacks, and the view under
    ``view`` for the sequence-matching ones. The results folder is resolved
    from ``config`` as everywhere in the app, so an override-only config
    reaches its results before the first Start (2026-08-18 realtime audit).
    """
    from nanometa_live.app.tabs.validation_render import view_store
    view = gather_validation(
        config=config, backend_status=backend_status, sample=selected_sample,
        main_dir=None, view_mode="batch" if batch_id else "cumulative",
        batch=batch_id)
    return view_store(view, selected_sample)


def _slim_result_dict(d: dict) -> dict:
    """Drop empty fields from a store-bound result dict (round 3).

    None, empty-list and empty-string values carry no information across
    the wire; every store consumer reads with ``.get()``. Numeric zeros
    are kept -- 0.0 is a real measurement, not an absence.
    """
    return {k: v for k, v in d.items() if v is not None and v != [] and v != ""}


def _batch_selector_state(config: Optional[dict], view_mode: Optional[str],
                          current_value: Optional[str]):
    """``(controls_style, col_style, options, value)`` of the view-mode row
    from the view's batch choice (``batch_state``): the row is hidden
    without per-batch outputs (a batch-mode run), the batch dropdown shows
    only in the single-batch view, and the overflow sentence is a disabled
    option."""
    hidden = {"display": "none"}
    batch_ids: Tuple[str, ...] = ()
    if config:
        from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
        batch_ids = enumerate_batch_ids(resolve_outdir_for_fingerprint(config))
    state = batch_state(batch_ids, "batch", current_value)
    if not state.available:
        return hidden, hidden, [], None
    options = [{"label": label, "value": value} for label, value in state.options]
    if state.overflow_text:
        options.append({"label": state.overflow_text, "value": "__overflow__",
                        "disabled": True})
    col_style = {} if view_mode == "batch" else hidden
    return {}, col_style, options, state.batch


def _create_empty_identity_plot(message: str = "No identity data available") -> go.Figure:
    """Create an empty placeholder identity plot.

    ``message`` lets the caller distinguish "no BLAST results at all" from
    "results examined but none reached a positive identity" so a tab full of
    rejected/low-confidence cards does not sit beside a plot that merely says
    "no data".
    """
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=14, color="#9CA3AF"),
    )
    fig.update_layout(
        title=dict(
            text="Match Quality by Species",
            font=dict(size=14, color="#374151"),
        ),
        xaxis_title="Species",
        yaxis_title="Match Quality (%)",
        template="plotly_white",
        height=350,
        margin=dict(l=50, r=30, t=50, b=60),
        font=dict(family="Arial, sans-serif", size=12),
    )
    return fig
