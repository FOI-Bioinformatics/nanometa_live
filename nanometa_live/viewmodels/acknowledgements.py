"""Acknowledging an alert, and the words every screen states it with.

An acknowledgement is a line of the run's log
(``core/workflow/acknowledgements.py``). It changes no verdict, tone, count,
order or card: these functions only add a text and a button beside a hit that
puts the verdict in ACTION REQUIRED (``AlertPanel.action_hits``), and one line
beside the verdict. Dash and the HTTP API call the same functions, so they
record and state the same thing.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, List, Optional, Sequence

from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.core.workflow.acknowledgements import (
    MADE_IN, Acknowledgement, AckLog, append_unless_recorded, known_db_taxid,
    known_ncbi_taxid, latest, single_line,
)
from nanometa_live.viewmodels.alerts import (
    ActionHit, AlertPanel, EntryIdentity, entry_identity,
)

logger = logging.getLogger(__name__)

ACKNOWLEDGE = "Acknowledge"
ACKNOWLEDGE_AGAIN = "Acknowledge again"
NONE_YET = "No alerts acknowledged yet"
LOG_UNREADABLE = "The acknowledgements could not be read"
FOLDER_CHANGED = ("Not recorded: this page showed another results folder. "
                  "Reload it and look at the alert again.")
NOT_UNDERSTOOD = "Not recorded: the request could not be read."

#: More reads than any run counts; a larger number is not a count a card
#: showed, and would hide every later rise.
MAX_READS = 10 ** 12


@dataclass(frozen=True)
class AckState:
    """What an alert's card says of its acknowledgement.

    ``can``: an Acknowledge button is offered, with the label ``button``.
    ``text``: when it was acknowledged, or that this could not be read; None
    when there is nothing to state.
    """
    can: bool
    text: Optional[str]
    button: Optional[str]


@dataclass(frozen=True)
class AckOutcome:
    """The answer to one Acknowledge.

    ``code`` is ``recorded``, ``already`` (both ``ok``), ``folder_changed``,
    ``not_an_alert``, ``not_recorded`` or ``invalid``. ``sentence`` names no
    path.
    """
    ok: bool
    code: str
    sentence: str


# --------------------------------------------------------------------------- #
# What is shown
# --------------------------------------------------------------------------- #

def _latest_for(hit: ActionHit, log: AckLog) -> Optional[Acknowledgement]:
    taxid, db_taxid = hit.identity
    return latest(log, name=hit.name, taxid=taxid, db_taxid=db_taxid)


def ack_state(hit: Optional[ActionHit], log: AckLog, *,
              now: datetime) -> AckState:
    """What the card of ``hit`` states and offers.

    ``hit`` is None for a card below ACTION REQUIRED, which has no
    Acknowledge. Times are stated in the machine's zone, with the date when
    it is not ``now``'s. An unreadable log offers no button and says so.
    """
    if hit is None:
        return AckState(can=False, text=None, button=None)
    if log.error:
        return AckState(can=False, text=LOG_UNREADABLE, button=None)
    ack = _latest_for(hit, log)
    if ack is None:
        return AckState(can=True, text=None, button=ACKNOWLEDGE)
    when = ack.time.astimezone()
    today = when.date() == now.astimezone().date()
    text = (f"Acknowledged {when:{'%H:%M' if today else '%Y-%m-%d %H:%M'}} "
            f"at {ack.reads:,} reads")
    if hit.reads <= ack.reads:
        return AckState(can=False, text=text, button=None)
    return AckState(can=True, text=f"{text}; now {hit.reads:,}",
                    button=ACKNOWLEDGE_AGAIN)


def summary_line(panel: AlertPanel, log: AckLog) -> Optional[str]:
    """The line beside an ACTION REQUIRED verdict: how many of its alerts,
    the ones the card cap hides included, are acknowledged. None without
    such an alert."""
    hits = panel.action_hits
    if not hits:
        return None
    if log.error:
        return LOG_UNREADABLE
    held = [(hit, _latest_for(hit, log)) for hit in hits]
    done = sum(ack is not None for _, ack in held)
    if not done:
        return NONE_YET
    line = f"{done} of {len(hits)} alerts acknowledged"
    grown = sum(ack is not None and hit.reads > ack.reads for hit, ack in held)
    if grown:
        line += f"; {grown} {'has' if grown == 1 else 'have'} more reads since"
    return line


# --------------------------------------------------------------------------- #
# Listeners
# --------------------------------------------------------------------------- #

_listeners: List[List[Callable[[], None]]] = []
_listeners_lock = threading.Lock()


def add_listener(callback: Callable[[], None]) -> Callable[[], None]:
    """Call ``callback`` after each recorded acknowledgement, whichever
    interface made it. Returns the function that removes it."""
    entry = [callback]  # its own object: the same callback may be added twice

    with _listeners_lock:
        _listeners.append(entry)

    def remove() -> None:
        with _listeners_lock:
            _listeners[:] = [held for held in _listeners if held is not entry]

    return remove


def _announce() -> None:
    with _listeners_lock:
        callbacks = [entry[0] for entry in _listeners]
    for callback in callbacks:
        try:
            callback()
        except Exception:  # noqa: BLE001 - the line is on disk already
            logger.warning("An acknowledgement listener failed", exc_info=True)


# --------------------------------------------------------------------------- #
# Acknowledging
# --------------------------------------------------------------------------- #

def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _requested_identity(identity: Any) -> Optional[EntryIdentity]:
    """The pair (taxid, database taxid) a request names, or None when it is
    not one."""
    if not isinstance(identity, (list, tuple)) or len(identity) != 2:
        return None
    if any(value is not None and not _is_count(value) for value in identity):
        return None
    if identity[0] is None and identity[1] is None:
        return None
    return identity[0], identity[1]


def _same_folder(results_dir: Any, shown_dir: str) -> bool:
    """Whether the page showed the session's folder; ``ValueError`` for a
    text that is no path."""
    shown = os.path.realpath(shown_dir)
    return bool(results_dir) and shown == os.path.realpath(results_dir)


def _could_be(requested: EntryIdentity, held: EntryIdentity) -> bool:
    """Whether two identities share a taxid and contradict each other in
    none: one of them was completed after the other was read."""
    pairs = [(known(a), known(b)) for known, a, b in zip(
        (known_ncbi_taxid, known_db_taxid), requested, held)]
    both = [(a, b) for a, b in pairs if a is not None and b is not None]
    return bool(both) and all(a == b for a, b in both)


def _watched_name(identity: EntryIdentity) -> Optional[str]:
    """The name of the watchlist entry with exactly this identity."""
    for entry in get_watchlist_manager().get_all_entries().values():
        if entry_identity(entry.taxid, entry.db_taxid) == identity:
            return entry.name or None
    return None


def _shown_name(identity: EntryIdentity, panel: AlertPanel) -> Optional[str]:
    return (next((card.name for card in panel.cards
                  if card.identity == identity), None)
            or _watched_name(identity))


def _hit_named(identity: EntryIdentity, hits: Sequence[ActionHit],
               name: Optional[str]) -> Optional[ActionHit]:
    """The hit a request names, or None.

    An exact identity first. Otherwise a taxid may have been filled in since
    the page was drawn: the one hit that agrees with the taxids given is
    taken, unless ``name`` says another organism holds the requested identity
    still, or two hits agree (fork entries share an NCBI taxid).
    """
    for hit in hits:
        if hit.identity == identity:
            return hit
    if name is not None:
        return None
    agreeing = [hit for hit in hits if _could_be(identity, hit.identity)]
    return agreeing[0] if len(agreeing) == 1 else None


def _acknowledge(results_dir: str, shown_dir: Any, identity: Any, reads: Any,
                 panel: AlertPanel, made_in: str) -> AckOutcome:
    invalid = AckOutcome(False, "invalid", NOT_UNDERSTOOD)
    requested = _requested_identity(identity)
    if (requested is None or not _is_count(reads)
            or not 0 <= reads <= MAX_READS or made_in not in MADE_IN
            or not isinstance(shown_dir, str) or not shown_dir):
        return invalid
    try:
        same = _same_folder(results_dir, shown_dir)
    except ValueError:
        return invalid
    if not same:
        return AckOutcome(False, "folder_changed", FOLDER_CHANGED)
    name = _shown_name(requested, panel)
    hit = _hit_named(requested, panel.action_hits, name)
    if hit is None:
        return AckOutcome(
            False, "not_an_alert",
            f"Not recorded: {name or 'this organism'} no longer needs action "
            f"in the current results.")

    taxid, db_taxid = hit.identity
    held = append_unless_recorded(results_dir, Acknowledgement(
        time=datetime.now().astimezone().replace(microsecond=0),
        name=hit.name, taxid=taxid, db_taxid=db_taxid,
        threat_level=hit.threat_level, reads=reads, made_in=made_in))
    if held is not None:
        return AckOutcome(
            True, "already",
            f"{hit.name} was already acknowledged at {held.reads:,} reads.")
    logger.warning("PATHOGEN ALERT ACKNOWLEDGED: %s at %s reads (%s)",
                   single_line(hit.name), f"{reads:,}", made_in)
    _announce()
    return AckOutcome(True, "recorded",
                      f"Acknowledged {hit.name} at {reads:,} reads.")


def acknowledge(*, results_dir: str, shown_dir: Any, identity: Any,
                reads: Any, panel: AlertPanel, made_in: str) -> AckOutcome:
    """Record that the operator has seen an alert.

    ``shown_dir``, ``identity`` ((NCBI taxid, database taxid), either None)
    and ``reads`` are what the page showed; ``results_dir`` and ``panel`` are
    the session's. The reads recorded are the ones shown, also when the panel
    held here is ahead of the page or behind it. Success is answered only
    after the line is on disk. Never raises.
    """
    try:
        return _acknowledge(results_dir, shown_dir, identity, reads, panel,
                            made_in)
    except Exception as exc:  # noqa: BLE001 - stated, with the type only
        logger.warning("An alert acknowledgement was not recorded",
                       exc_info=True)
        return AckOutcome(
            False, "not_recorded",
            f"Not recorded: the acknowledgement could not be written "
            f"({type(exc).__name__}). Nothing was changed.")
