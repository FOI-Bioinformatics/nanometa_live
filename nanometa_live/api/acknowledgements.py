"""Acknowledging an alert (plan 4g, Task 3; design decisions 3 to 7 and 9).

``POST /alerts/acknowledge`` ``{results_dir, entry: {taxid, db_taxid},
reads}``: the operator has seen this alert at this many reads. The request
returns what the page showed (the response's ``results_dir``, the card's or
the report's ``entry``, and the reads of the alert); only a hit with exactly
that entry that puts the verdict in ACTION REQUIRED is acknowledged
(``viewmodels/acknowledgements.acknowledge``, which Dash calls too).

Answers: 200 ``AckChanged {sentence}`` when the line is on disk, by this
request or an earlier one; 409 ``AckRefusal {code, title, detail}`` for a
refusal, a body that cannot be read (``invalid``) included, so never 422; 403
from the write guard (C14: a page from another computer changes nothing, and
reads the acknowledgements).

What is stated of an acknowledgement (on the cards, in the Pathogen Report
and beside the verdict) is joined to the held snapshot when a response is
made. The log's parse is memoised on the file's stamp; nothing is added to
the hub's tick. A recorded acknowledgement is announced to every client by
the event ``alerts.acknowledged``, whichever interface made it.
"""

import logging
import threading
from datetime import datetime
from typing import Any, Callable, Dict, Mapping, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.hub import HubSnapshot, StateHub
from nanometa_live.api.models.acknowledgements import (
    AckChanged, AckRefusal, AckStateView, EntryRef)
from nanometa_live.api.models.alerts import AlertPanelView
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.write_guard import require_write
from nanometa_live.core.workflow.acknowledgements import read_log
from nanometa_live.viewmodels import acknowledgements as va
from nanometa_live.viewmodels.alerts import EntryIdentity

logger = logging.getLogger(__name__)

#: The title of every refusal; its sentence says why.
NOT_RECORDED = "Not recorded"


# --------------------------------------------------------------------------- #
# What the responses state
# --------------------------------------------------------------------------- #

def _now() -> datetime:
    return datetime.now().astimezone()


def panel_view(snap: HubSnapshot) -> AlertPanelView:
    """The held alert panel, each card with its acknowledgement."""
    return AlertPanelView.from_panel(
        snap.alerts, log=read_log(snap.results_dir), now=_now())


def verdict_line(snap: HubSnapshot) -> Optional[str]:
    """The line beside an ACTION REQUIRED verdict; None beside any other."""
    if snap.verdict.state != "ACTION_REQUIRED":
        return None
    return va.summary_line(snap.alerts, read_log(snap.results_dir))


def report_fields(snap: HubSnapshot,
                  identity: Optional[EntryIdentity]) -> Dict[str, Any]:
    """``entry``, ``acknowledgement`` and ``alert_reads`` of the Pathogen
    Report of the entry ``identity``, on a card or hidden by the card cap."""
    hit = va.hit_of(snap.alerts, identity)
    return {
        "entry": EntryRef.from_identity(identity),
        "acknowledgement": None if hit is None else AckStateView.for_entry(
            snap.alerts, identity, read_log(snap.results_dir), _now()),
        "alert_reads": None if hit is None else hit.reads,
    }


# --------------------------------------------------------------------------- #
# The event
# --------------------------------------------------------------------------- #

def announce_acknowledgements(hub: StateHub) -> Callable[[], None]:
    """Publish ``alerts.acknowledged`` after each acknowledgement made in this
    process, by Dash or the API. Returns the function that stops it.

    Published from a thread of its own: the hub orders its events under the
    tick's lock, which a tick with many samples holds for longer than a write
    may take to answer.
    """
    def publish() -> None:
        try:
            hub.publish_acknowledged()
        except Exception:  # noqa: BLE001 - the line is on disk already
            logger.warning("An acknowledgement was not announced",
                           exc_info=True)

    return va.add_listener(lambda: threading.Thread(
        target=publish, name="nanometa-ack-event", daemon=True).start())


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #

_ANSWERS = {409: {"model": AckRefusal,
                  "description": "Refused; nothing was recorded"},
            403: {"model": WriteRefusalView,
                  "description": "Refused by the write guard"}}

#: The documented request body. The route reads the body itself, so one this
#: schema would refuse is answered ``invalid``, never 422.
_BODY = {"requestBody": {
    "required": True,
    "description": "The alert as the page showed it",
    "content": {"application/json": {"schema": {
        "type": "object",
        "properties": {
            "results_dir": {"type": "string",
                            "description": "The response's results_dir"},
            "entry": {
                "type": "object",
                "description": "The card's or the report's entry, unchanged",
                "properties": {"taxid": {"type": ["integer", "null"]},
                               "db_taxid": {"type": ["integer", "null"]}},
                "required": ["taxid", "db_taxid"]},
            "reads": {"type": "integer",
                      "description": "The card's reads, or the report's "
                                     "alert_reads"}},
        "required": ["results_dir", "entry", "reads"]}}}}}


def _identity(entry: Any) -> Optional[tuple]:
    """The pair a request's ``entry`` names; None unless it names both
    numbers (an absent one is not a null one: it would name another entry)."""
    if not isinstance(entry, Mapping) or not {"taxid", "db_taxid"} <= set(entry):
        return None
    return entry["taxid"], entry["db_taxid"]


def _transition_in_flight(backend_manager) -> Optional[str]:
    """The start or stop in progress now; None when it cannot be read (the
    status of the last tick is asked as well)."""
    try:
        return backend_manager.transition_kind_in_flight()
    except Exception:  # noqa: BLE001 - an unknown transition refuses nothing
        logger.debug("No transition for an acknowledgement", exc_info=True)
        return None


def _record(hub: StateHub, backend_manager,
            body: Optional[Dict[str, Any]]) -> va.AckOutcome:
    if body is None:
        return va.AckOutcome(False, "invalid", va.NOT_UNDERSTOOD)
    snap = hub.snapshot()
    refusal = va.starting_refusal(snap.status,
                                  _transition_in_flight(backend_manager))
    if refusal is not None:
        return refusal
    return va.acknowledge(
        results_dir=snap.results_dir, shown_dir=body.get("results_dir"),
        identity=_identity(body.get("entry")), reads=body.get("reads"),
        panel=snap.alerts, made_in="v2", verdict_state=snap.verdict.state,
        total_reads=snap.verdict_total_reads)


def add_acknowledge_routes(router: APIRouter, hub: StateHub,
                           backend_manager) -> None:
    """``POST /alerts/acknowledge``, behind the write guard."""

    @router.post("/alerts/acknowledge", response_model=AckChanged,
                 dependencies=[Depends(require_write)], responses=_ANSWERS,
                 openapi_extra=_BODY)
    async def alert_acknowledge(request: Request) -> JSONResponse:
        """Record that the operator has seen an ACTION REQUIRED alert, in the
        run's ``logs/alert_acknowledgements.tsv``. No verdict, card or count
        changes."""
        body = read_body(await request.body())
        outcome = await run_in_threadpool(_record, hub, backend_manager, body)
        if outcome.ok:
            return AsciiJSONResponse(
                AckChanged(sentence=outcome.sentence).model_dump(mode="json"))
        return AsciiJSONResponse(AckRefusal(
            code=outcome.code, title=NOT_RECORDED,
            detail=outcome.sentence).model_dump(mode="json"), status_code=409)
