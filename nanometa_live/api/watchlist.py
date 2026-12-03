"""The watchlist read routes (plan 4d, Task 7; design decision 10).

- ``GET /watchlist?q=&page=&show=``: the Watchlist page (stats, the lists,
  one page of entries, the notes);
- ``GET /watchlist/lists/{list_id}/entries``: one list's entries (404 with
  a sentence for a list no watchlist folder holds);
- ``GET /watchlist/download.yaml``: the active entries as a v2.0
  watchlist file, as an attachment.

Readable from another computer, as the data pages: a list is named by its
file name, never its path, and a failure names the exception's type only.
Each route first takes on a change another instance on the project wrote
to the state file (``WatchlistService.refresh_if_changed``, one ``stat``
when nothing changed). The queries are texts normalised by the view, so a
malformed one is never 422; a failure is the view's error state (or, for
the file, 409 with the sentence), never 500. Everything is computed in the
request thread; nothing is added to the hub's tick.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.models.watchlist import (
    WatchlistEntryView, WatchlistListEntriesResponse, WatchlistResponse)
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.viewmodels import watchlist as vw

logger = logging.getLogger(__name__)

YAML_MEDIA = "application/x-yaml; charset=utf-8"


def _offline(config_service: ConfigService) -> bool:
    """Whether the service's configuration has offline mode on; False when
    it cannot be read."""
    try:
        return bool(config_service.config().get("offline_mode"))
    except Exception:
        return False


def _refreshed():
    """The process's watchlist service after it took on a change another
    instance wrote, or None when no service is installed."""
    service = get_watchlist_service()
    if service is not None:
        service.refresh_if_changed()
    return service


def _failed(exc: BaseException) -> str:
    vw.log_failure_once("A watchlist route failed", exc)
    return vw.READ_FAILED.format(kind=type(exc).__name__)


def add_watchlist_routes(router: APIRouter, hub,
                         config_service: ConfigService) -> None:
    """Register the watchlist read routes on ``router``."""

    @router.get("/watchlist", response_model=WatchlistResponse)
    def watchlist(q: Optional[str] = None, page: Optional[str] = None,
                  show: Optional[str] = None) -> WatchlistResponse:
        """The Watchlist page: ``q`` searches name, common name, taxid and
        category; ``page`` is the page of 25 entries (a text that is not a
        whole number from 1 is 1, one past the end the last); ``show`` is
        ``all``, ``on`` or ``off`` (anything else ``all``)."""
        offline = _offline(config_service)
        try:
            service = _refreshed()
            view = vw.gather_watchlist(service, q=q or "", page=page or 1,
                                       show=show or "all", offline=offline)
            return WatchlistResponse.from_view(view)
        except Exception as exc:  # a state the page can describe, not a 500
            return WatchlistResponse.from_view(vw.error_watchlist_view(
                _failed(exc), offline=offline))

    @router.get("/watchlist/lists/{list_id}/entries",
                response_model=WatchlistListEntriesResponse,
                responses={404: {"description": "No watchlist of this id; "
                                                "`detail` is the sentence"}})
    def watchlist_list_entries(list_id: str) -> WatchlistListEntriesResponse:
        """The entries of one watchlist file in the file's order. An entry
        of a list that is switched off has ``on_watchlist`` false."""
        try:
            service = _refreshed()
            if service is None:
                return WatchlistListEntriesResponse(
                    list_id=list_id, name="", version="", entries=[],
                    message=vw.NO_SERVICE_SENTENCE)
            name = vw.list_name(service, list_id)
        except vw.UnknownWatchlistList as unknown:
            raise HTTPException(status_code=404, detail=unknown.sentence)
        except Exception as exc:
            return WatchlistListEntriesResponse(
                list_id=list_id, name="", version="", entries=[],
                message=_failed(exc))
        try:
            entries = [WatchlistEntryView.from_view(e)
                       for e in vw.list_entries(service, list_id)]
            message = None
        except vw.UnknownWatchlistList as unknown:
            raise HTTPException(status_code=404, detail=unknown.sentence)
        except Exception as exc:
            entries, message = [], _failed(exc)
        return WatchlistListEntriesResponse(
            list_id=list_id, name=name, version=service.version,
            entries=entries, message=message)

    @router.get("/watchlist/download.yaml", response_class=Response,
                responses={
                    200: {"description": "The active entries as a v2.0 "
                                         "watchlist file",
                          "content": {"application/x-yaml": {}}},
                    409: {"description": "The watchlist could not be read; "
                                         "`detail` is the sentence"}})
    def watchlist_download() -> Response:
        """The switched-on entries as a v2.0 watchlist file named
        ``watchlist-<YYYY-MM-DD_HH-MM-SS>.yaml``; an edited entry is
        written with its edited values."""
        try:
            service = _refreshed()
            if service is None:
                raise HTTPException(status_code=409,
                                    detail=vw.NO_SERVICE_SENTENCE)
            now = vw._now()
            text = vw.watchlist_yaml(service, now)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=409, detail=_failed(exc))
        return Response(content=text.encode("utf-8"), media_type=YAML_MEDIA,
                        headers={
                            "Content-Disposition": (
                                f'attachment; filename="{vw.download_filename(now)}"'),
                            "X-Content-Type-Options": "nosniff",
                            "Cache-Control": "no-store"})
