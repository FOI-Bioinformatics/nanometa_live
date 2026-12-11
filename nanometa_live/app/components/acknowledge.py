"""The Acknowledge control of an alert card.

What a card states and offers is decided by
``viewmodels/acknowledgements.ack_state``; this module draws it. The button's
id carries the entry the card is of and the reads it shows, because those are
what the operator saw and what is recorded. It does not carry the card's
``report_key``, which depends on the other cards shown.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import dash_bootstrap_components as dbc
from dash import html

if TYPE_CHECKING:  # see components/pathogen_alert.py
    from nanometa_live.viewmodels.acknowledgements import AckState
    from nanometa_live.viewmodels.alerts import EntryIdentity

#: The id type of a card's button.
ACK_BUTTON = "pathogen-acknowledge"
#: The id type of a card's text.
ACK_TEXT = "pathogen-acknowledgement"

_NONE = "none"
_IDENTITY = re.compile(r"(-?[0-9]+|none):(-?[0-9]+|none)")


def identity_text(identity: EntryIdentity) -> str:
    """An entry's identity as one text, ``"<NCBI taxid>:<database taxid>"``
    with ``none`` for a missing number: a component id holds no null."""
    return ":".join(_NONE if n is None else str(n) for n in identity)


def identity_from_text(text: Any) -> Optional[EntryIdentity]:
    """The identity ``identity_text`` wrote; None for any other value."""
    match = _IDENTITY.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        return None
    taxid, db_taxid = (None if part == _NONE else int(part)
                       for part in match.groups())
    if taxid is None and db_taxid is None:
        return None
    return taxid, db_taxid


def ack_button_id(identity: EntryIdentity, reads: int) -> Dict[str, Any]:
    return {"type": ACK_BUTTON, "entry": identity_text(identity),
            "reads": reads}


def ack_button(state: Optional[AckState], identity: EntryIdentity, reads: int,
               **style: Any) -> List[Any]:
    """The card's Acknowledge button, or nothing when none is offered (an
    entry without any number cannot be named by a request)."""
    if state is None or not state.can or identity == (None, None):
        return []
    return [dbc.Button(
        [html.I(className="bi bi-check-lg me-2"), state.button],
        id=ack_button_id(identity, reads), **style)]


def ack_text(state: Optional[AckState], identity: EntryIdentity) -> List[Any]:
    """The card's line on its acknowledgement, or nothing."""
    if state is None or not state.text:
        return []
    return [html.Div(state.text, className="small fw-semibold mt-1",
                     id={"type": ACK_TEXT, "entry": identity_text(identity)})]
