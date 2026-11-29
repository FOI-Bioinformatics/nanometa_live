"""Dash components of the Organisms tab, built from an ``OrganismsView``.

``update_main_results`` (``main_tab.py``) gathers one view and hands it to
``render_organisms``; the HTTP API serialises the same view. Every count,
word, row and badge the tab shows is therefore the view's: this module
decides only layout, which rows the filters select (through the view
model's own rule) and whether a card offers the Validate button.

The DOM holds roughly the visible set (CLAUDE.md, "Large-watchlist
invariants"): cards past ``MAX_VISIBLE_CARDS`` and the not-detected cards
ship as plain dicts in a Store and are built by the toggle callbacks in
``main_tab.py`` when the operator opens them (``card_cols``,
``not_detected_card_cols``).
"""

from dataclasses import asdict
from typing import Any, Dict, List, Optional, Sequence

import dash_bootstrap_components as dbc
from dash import dcc, html

from nanometa_live.app.components.modern_components import EmptyStateMessage
from nanometa_live.app.components.organism_components import (
    OrganismCard,
    OrganismSummaryCard,
)
from nanometa_live.viewmodels.organisms import (
    MAX_VISIBLE_CARDS,
    NO_MATCHES_MESSAGE,
    NO_MATCHES_TITLE,
    OrganismRow,
    OrganismsView,
    WatchedBanner,
    WatchedRow,
    normalise_organism_filters,
    select_organism_rows,
)

HIDDEN = {"display": "none"}
SHOWN = {"display": "block"}


def wrap_cards_with_overflow(cards, collapse_id, button_id, noun="organisms",
                             overflow_data=None, store_id=None):
    """Visible cards in a Row; everything past MAX_VISIBLE_CARDS behind a
    "Show N more" button whose collapse ships EMPTY.

    Since round 2 the hidden cards are NOT mounted: a collapsed
    dbc.Collapse mounts its children, and 109-480 hidden cards were
    serialized and re-diffed on every render (543 kB at 129, 2.1 MB at
    500). Callers pass the overflow card DATA (``overflow_data`` dicts +
    a ``store_id``); the paired toggle callback builds the cards on the
    first click via ``card_cols``. Small lists get a plain Row.
    """
    if len(cards) <= MAX_VISIBLE_CARDS and not overflow_data:
        return dbc.Row(cards)
    visible = cards[:MAX_VISIBLE_CARDS]
    hidden_n = len(overflow_data or []) + max(0, len(cards) - MAX_VISIBLE_CARDS)
    children = [dbc.Row(visible)]
    if store_id is not None:
        children.append(dcc.Store(id=store_id, data=overflow_data or []))
    children.extend([
        dbc.Collapse([], id=collapse_id, is_open=False),
        html.Div(
            dbc.Button(
                f"Show {hidden_n} more {noun}",
                id=button_id,
                color="secondary",
                outline=True,
                size="sm",
                className="mt-2",
            ),
            className="text-center",
        ),
    ])
    return html.Div(children)


def card_cols(card_dicts):
    """OrganismCard columns from the card dicts this module writes (the
    visible cards and an overflow Store's contents)."""
    return [dbc.Col(OrganismCard(
        name=card.get("name", ""),
        abundance=card.get("abundance", 0.0),
        read_count=card.get("reads", 0),
        confidence=card.get("confidence", "low"),
        taxid=card.get("taxid"),
        entry_key=card.get("entry_key"),
        rank=card.get("rank", "S"),
        is_watched=card.get("is_watched", False),
        validation=card.get("validation") or (),
        annotation=card.get("annotation", ""),
        threat_level=card.get("threat_level"),
        show_validate_button=card.get("show_validate", False),
    ), md=6, lg=4, className="mb-3") for card in card_dicts or []]


def not_detected_card_cols(species_dicts):
    """The grey cards of watched organisms without reads, from the dicts in
    ``not-detected-species-store``; built only when the list is opened."""
    return [dbc.Col(OrganismCard(
        name=species.get("name", ""),
        abundance=species.get("abundance", 0.0),
        read_count=species.get("reads", 0),
        confidence="none",
        taxid=species.get("taxid"),
        entry_key=species.get("entry_key"),
        rank="S",
        is_watched=True,
        validation=species.get("validation") or (),
        annotation=species.get("annotation", ""),
        threat_level=species.get("threat_level"),
    ), md=6, lg=4, className="mb-3") for species in species_dicts or []]


def _watched_card_data(row: WatchedRow) -> Dict[str, Any]:
    """A watched row as the card dict the Stores carry (plain JSON)."""
    data = {"name": row.name, "abundance": row.abundance, "reads": row.reads,
            "taxid": row.taxid, "entry_key": row.entry_key,
            "annotation": row.annotation,
            "threat_level": row.threat_level,
            "validation": [asdict(b) for b in row.validation]}
    if row.detected:
        data.update(confidence=row.read_support, rank="S", is_watched=True)
    return data


def _organism_card_data(row: OrganismRow, show_validate: bool
                        ) -> Dict[str, Any]:
    return {"name": row.name, "abundance": row.abundance, "reads": row.reads,
            "confidence": row.read_support, "taxid": row.taxid,
            "rank": row.rank, "show_validate": show_validate}


def _summary(view: OrganismsView, selected: Sequence[OrganismRow]):
    """The summary card; the most abundant organism is the first selected
    row, as the filters order them."""
    most = ({"name": selected[0].name, "abundance": selected[0].abundance}
            if selected else None)
    return OrganismSummaryCard(
        total_organisms=view.organisms_found, total_reads=view.total_reads,
        classification_rate=view.classification_rate, most_abundant=most)


def _table_rows(selected: Sequence[OrganismRow]) -> List[Dict[str, Any]]:
    """The detailed table's rows: the selected rows, watched ones included."""
    return [{"name": r.name, "taxid": r.taxid, "rank": r.rank,
             "reads": r.reads, "abundance": round(r.abundance, 2)}
            for r in selected]


def _watched_count(view: OrganismsView) -> str:
    """The badge beside "Watched Organisms": detected rows of all entries."""
    if not view.watched_total:
        return "0"
    return f"{view.watched_detected}/{view.watched_total}"


def _banner(banner: Optional[WatchedBanner]):
    """The warning over the watched cards, in the view's words."""
    if banner is None:
        return None
    body = ", ".join(banner.names)
    if banner.more:
        body = f"{body} {banner.more}"
    return dbc.Alert([
        html.I(className="bi bi-exclamation-triangle-fill me-2"),
        html.Strong(banner.headline),
        body,
        html.Br(),
        html.Small(banner.footnote, className="text-muted"),
    ], color="warning", className="mb-3")


def _no_watched():
    return EmptyStateMessage(
        title="No Watched Organisms",
        message="No watched organisms detected in this sample.",
        icon="bi-star")


def _detected_block(view: OrganismsView, detected: Sequence[WatchedRow]):
    """"Detected (N)" and its cards, the first MAX_VISIBLE_CARDS mounted."""
    data = [_watched_card_data(w) for w in detected]
    return html.Div([
        html.H6([
            html.I(className="bi bi-exclamation-triangle-fill text-danger me-2"),
            f"Detected ({view.watched_detected})"
        ], className="mb-3 text-danger"),
        wrap_cards_with_overflow(
            card_cols(data[:MAX_VISIBLE_CARDS]),
            collapse_id="watched-cards-overflow",
            button_id="show-more-watched-btn",
            noun="watched organisms",
            overflow_data=data[MAX_VISIBLE_CARDS:],
            store_id="watched-cards-overflow-data",
        ),
    ], className="mb-4")


def _not_detected_block(view: OrganismsView,
                        undetected: Sequence[WatchedRow]) -> list:
    """The depth caveat, ABOVE the closed list on purpose (inside it, it
    would be invisible in the default view), then "Not Detected (N)" whose
    cards are built on first open from the Store."""
    out = []
    if view.not_detected_caveat:
        out.append(dbc.Alert([
            html.I(className="bi bi-exclamation-triangle me-2"),
            view.not_detected_caveat,
        ], color="warning", className="mb-3 py-2"))
    out.append(html.Div([
        dbc.Button(
            [
                html.I(className="bi bi-check-circle text-secondary me-2"),
                f"Not Detected ({view.watched_total - view.watched_detected})",
                html.I(className="bi bi-chevron-down ms-2",
                       id="not-detected-chevron")
            ],
            id="not-detected-collapse-btn",
            color="light",
            className="mb-3 w-100 text-start",
            style={"border": "1px solid #dee2e6"}
        ),
        dcc.Store(id="not-detected-species-store",
                  data=[_watched_card_data(w) for w in undetected]),
        dbc.Collapse([], id="not-detected-collapse", is_open=False),
    ]))
    return out


def _watched_section(view: OrganismsView):
    """(section style, its content): hidden when nothing is watched."""
    if not view.watched:
        return HIDDEN, _no_watched()
    detected = [w for w in view.watched if w.detected]
    undetected = [w for w in view.watched if not w.detected]
    content = []
    if detected:
        content.append(_detected_block(view, detected))
    if undetected:
        content.extend(_not_detected_block(view, undetected))
    return SHOWN, html.Div(content)


def _organism_cards(selected: Sequence[OrganismRow],
                    blast_validation_enabled: bool,
                    min_reads_for_validation: int):
    """Cards of the selected rows that are not watched (the watched ones
    have their own section); "No Matches" when none is left."""
    data = [_organism_card_data(r, show_validate=(
        blast_validation_enabled and r.reads >= min_reads_for_validation
        and r.rank == "S")) for r in selected if not r.watched]
    if not data:
        return EmptyStateMessage(title=NO_MATCHES_TITLE,
                                 message=NO_MATCHES_MESSAGE, icon="bi-funnel")
    return wrap_cards_with_overflow(
        card_cols(data[:MAX_VISIBLE_CARDS]),
        collapse_id="organism-cards-overflow",
        button_id="show-more-organisms-btn",
        noun="organisms",
        overflow_data=data[MAX_VISIBLE_CARDS:],
        store_id="organism-cards-overflow-data",
    )


#: The states in which organism cards can still come: no results folder
#: yet, or a report not yet read.
_AWAITING_STATES = frozenset({"no_results", "not_measured"})


def _state_outputs(view: OrganismsView) -> tuple:
    """The outputs of a view without rows: its title and message. The
    cards area says cards will appear only where they can; beside
    ``no_output`` and ``error`` it repeats the state's own words."""
    if view.state == "error":
        summary = cards = dbc.Alert(
            [html.Strong(view.title), html.Br(), view.message],
            color="danger", className="text-center")
    else:
        summary = EmptyStateMessage(title=view.title, message=view.message,
                                    icon="bi-bug")
        cards = summary
        if view.state in _AWAITING_STATES:
            cards = EmptyStateMessage(
                title="Awaiting Results",
                message=("Organism cards will appear here once analysis "
                         "is complete"),
                icon="bi-hourglass")
    return (summary, cards, [], "0", "0", None, HIDDEN, _no_watched(),
            _watched_count(view))


def render_organisms(view: OrganismsView, *, ranks, min_abundance, top,
                     blast_validation_enabled: bool,
                     min_reads_for_validation: int) -> tuple:
    """The nine display outputs of ``update_main_results``, in its order:
    summary, organism cards, table rows, the two row counts, the watched
    banner, the watched section's style, its content and its count.

    The filter inputs are raw control values; they go through
    ``normalise_organism_filters`` and ``select_organism_rows``, the rule
    the API and the browser apply.
    """
    if view.state != "ok":
        return _state_outputs(view)
    selected = select_organism_rows(
        view.rows, *normalise_organism_filters(ranks, min_abundance, top))
    count = str(len(selected))
    style, watched = _watched_section(view)
    return (
        _summary(view, selected),
        _organism_cards(selected, blast_validation_enabled,
                        min_reads_for_validation),
        _table_rows(selected),
        count,
        count,
        _banner(view.watched_banner),
        style,
        watched,
        _watched_count(view),
    )
