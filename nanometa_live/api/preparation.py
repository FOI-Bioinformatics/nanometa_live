"""The Preparation page's read route (plan 4e, Task 7; design decision 6).

``GET /preparation?page=&show=``: each stage's last record and what is on
disk for it, the database by its folder name, the switched-on watchlist's
genome counts and one page of 25 of the missing or the present list, the
tools, offline mode, the preparation that runs, what Delete All deletes and
why a delete is refused now.

Readable from another computer, as the data pages: no field names a server
path. A response reads one ``hub.snapshot()`` (the backend status the delete
refusal follows) and the configuration service's configuration for that
status, and first takes on a change another instance wrote to the
watchlist's state file (``refresh_if_changed``). The queries are texts
normalised by the view, so a malformed one is never 422; a failure is the
view's error state naming the exception's type, never 500. Computed in the
request thread; nothing is added to the hub's tick, and the preparation
lock is never taken (``current_holder`` only looks).
"""

import logging
from typing import Optional

from fastapi import APIRouter

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse
from nanometa_live.api.models.preparation import PreparationResponse
from nanometa_live.viewmodels import preparation as vp
from nanometa_live.viewmodels.preparation_texts import READ_FAILED

logger = logging.getLogger(__name__)


def _refresh_watchlist() -> None:
    from nanometa_live.core.watchlist.service import get_watchlist_service
    service = get_watchlist_service()
    if service is not None:
        service.refresh_if_changed()


def preparation_response(hub, config_service: ConfigService,
                         page: Optional[str], show: Optional[str]
                         ) -> PreparationResponse:
    """The page for one request; never raises."""
    offline = False
    try:
        snap = hub.snapshot()
        config = config_service.effective_config(snap.status)
        offline = bool(config.get("offline_mode"))
        _refresh_watchlist()
        view = vp.gather_preparation(config=config, status=snap.status,
                                     page=page or 1, show=show or "missing")
        return PreparationResponse.from_view(view)
    except Exception as exc:  # a state the page can describe, not a 500
        vp.log_failure_once("The preparation route failed", exc)
        return PreparationResponse.from_view(vp.error_preparation_view(
            READ_FAILED.format(kind=type(exc).__name__), offline=offline))


def add_preparation_routes(router: APIRouter, hub,
                           config_service: ConfigService) -> None:
    """Register ``GET /preparation``."""

    @router.get("/preparation", response_model=PreparationResponse)
    def preparation(page: Optional[str] = None,
                    show: Optional[str] = None) -> AsciiJSONResponse:
        """The Preparation page: ``show`` is ``missing`` or ``present`` (the
        genome list paged; anything else ``missing``), ``page`` the page of
        25 (a text that is not a whole number from 1 is 1, one past the end
        the last)."""
        answer = preparation_response(hub, config_service, page, show)
        return AsciiJSONResponse(answer.model_dump(mode="json"))
