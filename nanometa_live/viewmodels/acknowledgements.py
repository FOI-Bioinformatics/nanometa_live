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
from typing import Any, Callable, List, Mapping, Optional

from nanometa_live.core.workflow.acknowledgements import (
    LOG_UNREADABLE, MADE_IN, Acknowledgement, AckLog, append_unless_recorded,
    latest, single_line,
)
from nanometa_live.viewmodels.alerts import (
    ActionHit, AlertPanel, EntryIdentity,
)
from nanometa_live.viewmodels.preparation_texts import analysis_starting

logger = logging.getLogger(__name__)

#: The title of every refusal; its sentence says why.
NOT_RECORDED = "Not recorded"
ACKNOWLEDGE = "Acknowledge"
ACKNOWLEDGE_AGAIN = "Acknowledge again"
NONE_YET = "No alerts acknowledged yet"
FOLDER_CHANGED = ("Not recorded: this page showed another results folder. "
                  "Reload it and look at the alert again.")
ALERT_CHANGED = ("Not recorded: {name} has {now:,} reads in the current "
                 "results, fewer than the {shown:,} this page showed. Look at "
                 "the alert again.")
NOT_UNDERSTOOD = "Not recorded: the request could not be read."
STARTING = ("Not recorded: an analysis is starting. Look at the alert again "
            "when it runs.")

RESULTS_UNREAD = ("Not recorded: the results could not be read. Look at the "
                  "alert again when they can be.")

#: The verdicts that say the results were not read.
_UNREAD_VERDICTS = ("RESULTS_UNAVAILABLE", "RESULTS_UNREADABLE")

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
    ``not_an_alert``, ``alert_changed``, ``results_unread``,
    ``not_recorded``, ``invalid`` or ``starting`` (``starting_refusal``). ``sentence`` names no path.
    """
    ok: bool
    code: str
    sentence: str


# --------------------------------------------------------------------------- #
# What is shown
# --------------------------------------------------------------------------- #

def hit_of(panel: AlertPanel,
           identity: Optional[EntryIdentity]) -> Optional[ActionHit]:
    """The ACTION REQUIRED hit of the entry with exactly this identity, one
    the card cap hides included; None when it has none."""
    return next((h for h in panel.action_hits if h.identity == identity), None)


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


def alert_reads_text(hit: ActionHit) -> str:
    """What a report states beside its Acknowledge: the reads that are
    recorded. A report opened for one sample shows that sample's reads, while
    the alert counts all samples."""
    unit = "read" if hit.reads == 1 else "reads"
    return f"The alert counts {hit.reads:,} {unit} in all samples."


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


def _results_unread(panel: AlertPanel, verdict_state: str,
                    total_reads: Optional[int]) -> bool:
    """Whether a panel without a hit says nothing about the organism.

    The panel is empty, without an error, while the results folder is gone,
    and a crashed run's verdict hides that its results could not be read: it
    then counted no read. A panel whose build failed before any hit was
    identified has an error and no identity.
    """
    return (verdict_state in _UNREAD_VERDICTS
            or (verdict_state == "PIPELINE_ERROR" and total_reads is None)
            or bool(panel.error and not panel.above_threshold))


def _acknowledge(results_dir: str, shown_dir: Any, identity: Any, reads: Any,
                 panel: AlertPanel, made_in: str, verdict_state: str,
                 total_reads: Optional[int]) -> AckOutcome:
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
    # The exact entry only. A hit that shares one taxid may be a fork of the
    # organism shown, which the operator has not looked at, and the request
    # carries no name to tell them apart; after a taxid was filled in, the
    # page reads the alert again.
    hit = hit_of(panel, requested)
    if hit is None and _results_unread(panel, verdict_state, total_reads):
        return AckOutcome(False, "results_unread", RESULTS_UNREAD)
    if hit is None:
        name = next((card.name for card in panel.cards
                     if card.identity == requested), None)
        return AckOutcome(
            False, "not_an_alert",
            f"Not recorded: {name or 'this organism'} no longer needs action "
            f"in the current results.")
    if reads > hit.reads:
        # The page still shows an earlier run of the folder. Recorded, its
        # figure would count this alert as seen up to that many reads.
        return AckOutcome(False, "alert_changed", ALERT_CHANGED.format(
            name=hit.name, now=hit.reads, shown=reads))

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


def not_recorded(exc: BaseException) -> AckOutcome:
    """The outcome of an exception, named by its type only."""
    return AckOutcome(
        False, "not_recorded",
        f"Not recorded: the acknowledgement could not be written "
        f"({type(exc).__name__}). Nothing was changed.")


def transition_in_flight(backend_manager: Any) -> Optional[str]:
    """The start or stop in progress now, for ``starting_refusal``; None when
    it cannot be read (the status is asked as well)."""
    try:
        return backend_manager.transition_kind_in_flight()
    except Exception:  # noqa: BLE001 - an unknown transition refuses nothing
        logger.debug("No transition for an acknowledgement", exc_info=True)
        return None


def starting_refusal(status: Optional[Mapping[str, Any]],
                     transition: Optional[str]) -> Optional[AckOutcome]:
    """The refusal while an analysis starts, or None.

    A start can archive the folder's results, its log with them, so an
    acknowledgement made meanwhile could be moved away with the earlier run
    or begin the new run's log. Dash and the API ask this before
    ``acknowledge``. ``transition`` is what the backend has in flight now
    (``BackendManager.transition_kind_in_flight``); a stop refuses nothing.
    ``status`` is the backend status read together with the panel: a start
    that ended since then still refuses, because that panel is of the results
    before it.
    """
    if transition == "start" or analysis_starting(status):
        return AckOutcome(False, "starting", STARTING)
    return None


def acknowledge(*, results_dir: str, shown_dir: Any, identity: Any,
                reads: Any, panel: AlertPanel, made_in: str,
                verdict_state: str, total_reads: Optional[int]) -> AckOutcome:
    """Record that the operator has seen an alert.

    ``shown_dir``, ``identity`` ((NCBI taxid, database taxid), as the hit's
    ``ActionHit.identity``) and ``reads`` are what the page showed;
    ``results_dir`` and ``panel`` are the session's. Only a hit with exactly
    that identity is acknowledged. The reads recorded are the ones shown,
    also when the alert has more by now; more than it has are refused
    (``alert_changed``).
    ``verdict_state`` and ``total_reads`` are those of the verdict the panel
    was built from (``VerdictResult``): with no hit they tell results that
    were not read (``results_unread``) from an organism that is no longer an
    alert (``not_an_alert``). Success
    is answered only after the line is on disk. Never raises.
    """
    try:
        return _acknowledge(results_dir, shown_dir, identity, reads, panel,
                            made_in, verdict_state, total_reads)
    except Exception as exc:  # noqa: BLE001 - stated, with the type only
        logger.warning("An alert acknowledgement was not recorded",
                       exc_info=True)
        return not_recorded(exc)
