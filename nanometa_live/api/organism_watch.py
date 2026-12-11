"""``PUT /organisms/{taxid}/watched`` ``{sample, watched, confirmed}``: the
Watch star of an organism row (plan 4g, Task 13; design decision 21).

The row is found in the Organisms view of the sample in view, as the
validate route finds it, and named by the sample's report;
``viewmodels/organism_watch.set_row_watched`` decides which entry it is, for
Dash's star as well. A watched card names its entry and uses
``PUT /watchlist/entries/enabled``. The answers are the watchlist's: 200
``WatchlistChanged``, 409 ``WatchlistRefusal``, 403 from the write guard,
never 422 or 500. ``config.changed`` announces the change, as it does every
change of the watchlist.
"""

from typing import Any, Mapping, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.models.watchlist import WatchlistChanged
from nanometa_live.api.organisms import (
    organism_of_request, organisms_in_view)
from nanometa_live.api.watchlist import (
    _ANSWERS, Answer, _answer, _body_doc, _confirmed, _NotUnderstood,
    _with_body)
from nanometa_live.api.write_guard import require_write
from nanometa_live.core.watchlist.service_outcomes import WatchlistOutcome
from nanometa_live.viewmodels.alerts import EMPTY_ALERT_PANEL
from nanometa_live.viewmodels.on_demand import UNKNOWN_SAMPLE, VIEW_UNREAD
from nanometa_live.viewmodels.organism_watch import (
    alerts_now, set_row_watched)

NOT_UNDERSTOOD = (
    'The request could not be read: it must name the organism by its taxid, '
    'the "sample" in view as a text or null, and the state asked for as '
    '"watched", true or false.')
NOT_IN_VIEW = ("This organism is not in the results in view; "
               "nothing was changed.")

_BODY = _body_doc({
    "sample": {"type": ["string", "null"],
               "description": "The sample in view; null or \"All Samples\" "
                              "for all samples together"},
    "watched": {"type": "boolean",
                "description": "The wanted state (never a flip)"},
    "confirmed": {"type": "boolean",
                  "description": "The operator confirmed that an organism "
                                 "with a present alert is switched off; "
                                 "without it such a request is answered "
                                 "with the question (confirm_alert)"}},
    "{sample, watched, confirmed}", ["watched"])


def _set_watched(hub, config_service: ConfigService, taxid: str,
                 body: Optional[Mapping[str, Any]]) -> Answer:
    def operation(_service) -> WatchlistOutcome:
        request = body or {}
        organism = organism_of_request(taxid, request.get("sample"))
        watched = request.get("watched")
        if organism is None or not isinstance(watched, bool):
            raise _NotUnderstood(NOT_UNDERSTOOD)
        confirmed = _confirmed(request)
        number, sample = organism
        snap = hub.snapshot()
        config = config_service.effective_config(snap.status)
        view = organisms_in_view(snap, config, sample)
        if view is None:
            raise _NotUnderstood(UNKNOWN_SAMPLE)
        if view.state != "ok":
            raise _NotUnderstood(VIEW_UNREAD if view.state == "error"
                                 else view.message)
        cards = [w.name for w in view.watched if w.counted_taxid == number]
        row = next((r for r in view.rows if r.taxid == number), None)
        if row is None and not cards:
            raise _NotUnderstood(NOT_IN_VIEW)
        return set_row_watched(taxid=number,
                               name=row.name if row else cards[0],
                               rank=row.rank if row else None,
                               watched=watched, counted_by=cards,
                               alerts=EMPTY_ALERT_PANEL if watched
                               else alerts_now(config, snap.status,
                                               snap.dir_seen),
                               confirmed=confirmed)
    return _answer(operation)


def add_organism_watch_routes(router: APIRouter, hub,
                              config_service: ConfigService) -> None:
    @router.put("/organisms/{taxid}/watched", response_model=WatchlistChanged,
                dependencies=[Depends(require_write)], responses=_ANSWERS,
                openapi_extra=_BODY)
    async def organism_watched(taxid: str, request: Request) -> JSONResponse:
        """Put an organism row on the watchlist or take it off. ``taxid`` is
        the one its reads are counted under in the Organisms view of
        ``sample``. One that is on no watchlist becomes a custom species
        (threat level moderate, alert threshold 10); one whose entry is
        switched off has it switched on. A taxid that several watched
        organisms share, or that is not recorded for the organism that
        counts the row, switches nothing off (``invalid``): the watched card
        names its entry. An organism behind ACTION REQUIRED, or one of
        which that could not be checked, is switched off only with
        ``confirmed`` true (else ``confirm_alert``, the question)."""
        return await _with_body(request, _set_watched, hub, config_service,
                                taxid)
