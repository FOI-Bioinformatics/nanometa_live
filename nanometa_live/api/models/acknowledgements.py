"""What the API states of an alert's acknowledgement, and the answers of
``POST /alerts/acknowledge``."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel

from nanometa_live.core.workflow.acknowledgements import AckLog
from nanometa_live.viewmodels.acknowledgements import ack_state, hit_of
from nanometa_live.viewmodels.alerts import AlertPanel, EntryIdentity


class EntryRef(BaseModel):
    """The watchlist entry an alert is of, as ``POST /alerts/acknowledge``
    names it: return both numbers as they were received.

    ``taxid`` is the entry's NCBI taxid and ``db_taxid`` its node in the
    loaded database, each null when the entry has none. ``taxid`` is the
    number the watchlist keys the entry by, so for an entry without an NCBI
    taxid it can be a synthetic one, which no taxonomy service knows: it is
    for this request, not for display or a link.
    """
    taxid: Optional[int]
    db_taxid: Optional[int]

    @classmethod
    def from_identity(cls, identity: Optional[EntryIdentity]
                      ) -> Optional["EntryRef"]:
        """None without an entry."""
        if identity is None or identity == (None, None):
            return None
        return cls(taxid=identity[0], db_taxid=identity[1])


class AckStateView(BaseModel):
    """What an alert states of its acknowledgement: ``can`` offers a button
    with the label ``button``; ``text`` says when it was acknowledged and at
    how many reads, or that this could not be read, null when there is
    nothing to state. It changes nothing else of the alert."""
    can: bool
    text: Optional[str]
    button: Optional[str]

    @classmethod
    def for_entry(cls, panel: AlertPanel, identity: Optional[EntryIdentity],
                  log: AckLog, now: datetime) -> Optional["AckStateView"]:
        """The state of the entry's hit in ``panel``; None below ACTION
        REQUIRED, where an alert is not acknowledged."""
        hit = hit_of(panel, identity)
        if hit is None:
            return None
        state = ack_state(hit, log, now=now)
        return cls(can=state.can, text=state.text, button=state.button)


class AckChanged(BaseModel):
    """200 from ``POST /alerts/acknowledge``: the acknowledgement is on disk,
    by this request or, as ``sentence`` then says, by an earlier one."""
    sentence: str


#: Why an acknowledgement was not recorded
#: (``viewmodels/acknowledgements.AckOutcome``).
AckRefusalCode = Literal["invalid", "folder_changed", "not_an_alert",
                         "alert_changed", "results_unread", "not_recorded",
                         "starting"]


class AckRefusal(BaseModel):
    """409 from ``POST /alerts/acknowledge``: nothing was recorded.

    ``invalid``: the request could not be read. ``folder_changed``: the page
    showed another results folder. ``not_an_alert``: the entry has no ACTION
    REQUIRED hit in the current results. ``alert_changed``: the page showed
    more reads than the alert has now. ``results_unread``: it has none
    because the results could not be read, which says nothing about the
    organism. ``starting``: an analysis is starting. ``not_recorded``: the
    line could not be written; ``detail`` names the exception's type only.
    """
    code: AckRefusalCode
    title: str
    detail: str
