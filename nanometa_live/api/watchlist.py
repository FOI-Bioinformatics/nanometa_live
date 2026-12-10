"""The watchlist routes (plan 4d, Tasks 7 and 8; design decision 10).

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

Writes (Task 8), each one operation of the watchlist service behind the
write guard (``require_write``; a page from another computer changes
nothing, C14):

- ``PUT /watchlist/lists/{list_id}`` ``{enabled}``: a list on or off;
- ``PUT /watchlist/entries/enabled`` ``{entry_ids, enabled}`` or
  ``{all: true, enabled}``: entries on or off, one write (ruling B);
- ``PUT /watchlist/entries/{entry_id}`` ``{fields, opened}``: an edit,
  refused when the entry changed since the dialog opened with ``opened``;
- ``POST /watchlist/custom``: add a custom species (with a lookup's
  result, recorded as Dash records it);
- ``DELETE /watchlist/custom/{entry_id}``: remove a custom species;
- ``DELETE /watchlist/lists/{list_id}``: delete a custom watchlist file;
- ``POST /watchlist/startup-note/dismiss``: dismiss what boot found
  (ruling G).

Answers: 200 ``WatchlistChanged {version, sentence}``; 409
``WatchlistRefusal {code, title, detail, current}`` for a refusal, a body
that cannot be read (``invalid``) included, so never 422; 403 from the
guard. An exception is ``not_saved`` naming its type only, never 500. A
custom list switched off whose file could not be deleted is
``file_not_removed`` under its own title (the version moved). A
toggle carries the wanted state, never a flip. The body is read in the
event loop and the service called in the thread pool.
"""

import logging
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.models.watchlist import (
    WatchlistChanged, WatchlistEntryView, WatchlistListEntriesResponse,
    WatchlistRefusal, WatchlistResponse)
from nanometa_live.api.write_guard import require_write
from nanometa_live.core.watchlist import service as ws
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.viewmodels import watchlist as vw
from nanometa_live.viewmodels.organism_watch import alerts_now, switch_entry_off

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
    """Register the watchlist read and write routes on ``router``."""
    add_watchlist_write_routes(router, hub, config_service)
    _add_page_route(router, config_service)
    _add_list_entries_route(router)
    _add_download_route(router)


def _add_page_route(router: APIRouter, config_service: ConfigService) -> None:
    """``GET /watchlist``."""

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


def _add_list_entries_route(router: APIRouter) -> None:
    """``GET /watchlist/lists/{list_id}/entries``."""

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


def _add_download_route(router: APIRouter) -> None:
    """``GET /watchlist/download.yaml``."""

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


# --------------------------------------------------------------------------- #
# The write routes (Task 8)
# --------------------------------------------------------------------------- #

BODY_NOT_UNDERSTOOD = ("The request could not be read: its body must be a "
                       "JSON object.")
ENABLED_NOT_UNDERSTOOD = ('The request could not be read: "enabled" must be '
                          "true or false.")
CONFIRMED_NOT_UNDERSTOOD = (
    'The request could not be read: "confirmed" must be true or false, and '
    "is of one organism.")
ENTRIES_NOT_UNDERSTOOD = (
    'The request could not be read: it must name the entries either by '
    '"entry_ids", a list of entry ids, or by "all": true, and not both.')
EDIT_NOT_UNDERSTOOD = ('The request could not be read: "fields" and "opened" '
                       "must be objects of field values.")
FIELD_NOT_UNDERSTOOD = 'The request could not be read: "{field}" must be {rule}.'
NOT_SAVED = "The change was not saved ({kind}); the watchlist is unchanged."
DISMISSED_SENTENCE = "The note was dismissed."

#: The fields of ``POST /watchlist/custom``: (rule sentence, required, test).
_TEXT = "a text"
_NUMBER = "a whole number"
_NUMBER_OR_EMPTY = "a whole number or empty"
_TEXT_OR_EMPTY = "a text or empty"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, str)) and not isinstance(value, bool)


_CUSTOM_FIELDS = (
    ("name", _TEXT, True, lambda v: isinstance(v, str)),
    ("threat_level", _TEXT, True, lambda v: isinstance(v, str)),
    ("alert_threshold", _NUMBER, True, _is_number),
    ("taxid", _NUMBER_OR_EMPTY, False, lambda v: v is None or _is_number(v)),
    ("db_taxid", _NUMBER_OR_EMPTY, False, lambda v: v is None or _is_number(v)),
    ("organism_type", _TEXT_OR_EMPTY, False, lambda v: v is None or isinstance(v, str)),
    ("annotation", _TEXT_OR_EMPTY, False, lambda v: v is None or isinstance(v, str)),
)


class _NotUnderstood(Exception):
    """A request body the route cannot read; answered ``invalid``."""

    def __init__(self, sentence: str):
        super().__init__(sentence)
        self.sentence = sentence


Answer = Tuple[int, Any]


_TITLES = {ws.FILE_NOT_REMOVED: ws.FILE_NOT_REMOVED_TITLE}


def _refusal(code: str, detail: str, current=None,
             title: Optional[str] = None) -> Answer:
    title = title or _TITLES.get(code, ws.NOT_CHANGED_TITLE)
    return 409, WatchlistRefusal(code=code, title=title, detail=detail,
                                 current=current)


def _body(body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if body is None:
        raise _NotUnderstood(BODY_NOT_UNDERSTOOD)
    return body


def _enabled(body: Dict[str, Any]) -> bool:
    flag = body.get("enabled")
    if not isinstance(flag, bool):
        raise _NotUnderstood(ENABLED_NOT_UNDERSTOOD)
    return flag


def _confirmed(body: Mapping[str, Any]) -> bool:
    """Whether the operator confirmed that an organism with a present alert
    is switched off; False when the request does not say."""
    flag = body.get("confirmed", False)
    if not isinstance(flag, bool):
        raise _NotUnderstood(CONFIRMED_NOT_UNDERSTOOD)
    return flag


def _current(service, entry_id: str) -> Optional[WatchlistEntryView]:
    """The entry as the watchlist holds it now; None when it cannot be
    built (logged)."""
    try:
        view = vw.entry_view(service, entry_id)
        return WatchlistEntryView.from_view(view) if view is not None else None
    except Exception as exc:
        vw.log_failure_once("A refused watchlist edit's entry could not be built",
                            exc)
        return None


def _answer(operation: Callable[[Any], Any], entry_id: Optional[str] = None
            ) -> Answer:
    """Run ``operation(service)`` and answer its outcome."""
    service = get_watchlist_service()
    if service is None:
        return _refusal(ws.NOT_SAVED, ws.NO_SERVICE_SENTENCE)
    try:
        outcome = operation(service)
    except _NotUnderstood as bad:
        return _refusal(ws.INVALID, bad.sentence)
    except Exception as exc:
        vw.log_failure_once("A watchlist write route failed", exc)
        return _refusal(ws.NOT_SAVED, NOT_SAVED.format(kind=type(exc).__name__))
    if outcome.ok:
        return 200, WatchlistChanged(version=outcome.version,
                                     sentence=outcome.sentence,
                                     changed=outcome.changed)
    current = None
    if outcome.code == ws.CHANGED_SINCE_OPENED and entry_id is not None:
        current = _current(service, entry_id)
    return _refusal(outcome.code, outcome.sentence, current, outcome.title)


def _set_list(list_id: str, body) -> Answer:
    return _answer(lambda s: s.set_list_enabled(list_id, _enabled(_body(body))))


def _set_entries(hub, config_service: ConfigService, body) -> Answer:
    def operation(service):
        held = _body(body)
        on = _enabled(held)
        has_ids, has_all = "entry_ids" in held, "all" in held
        confirmed, asks = _confirmed(held), "confirmed" in held
        if asks and has_all:
            raise _NotUnderstood(CONFIRMED_NOT_UNDERSTOOD)
        if has_all and not has_ids:
            if held["all"] is not True:
                raise _NotUnderstood(ENTRIES_NOT_UNDERSTOOD)
            return service.set_all_enabled(on)
        ids = held.get("entry_ids")
        if has_all or not isinstance(ids, list) or not ids or not all(
                isinstance(i, str) for i in ids):
            raise _NotUnderstood(ENTRIES_NOT_UNDERSTOOD)
        if asks and len(ids) != 1:
            raise _NotUnderstood(CONFIRMED_NOT_UNDERSTOOD)
        if len(ids) == 1 and not on:
            # A star asks first; the Watchlist page's own switch does not.
            snap = hub.snapshot()
            alerts = alerts_now(config_service.effective_config(snap.status),
                                snap.status, snap.dir_seen)
            return switch_entry_off(service, ids[0], alerts,
                                    confirmed=confirmed or not asks)
        return service.set_entries_enabled(ids, on)
    return _answer(operation)


def _edit(entry_id: str, body) -> Answer:
    def operation(service):
        held = _body(body)
        fields, opened = held.get("fields"), held.get("opened")
        if not isinstance(fields, dict) or not isinstance(opened, dict):
            raise _NotUnderstood(EDIT_NOT_UNDERSTOOD)
        return service.update_entry(entry_id, fields, opened)
    return _answer(operation, entry_id)


def _add_custom(body) -> Answer:
    def operation(service):
        held = _body(body)
        data: Dict[str, Any] = {}
        for name, rule, required, accepted in _CUSTOM_FIELDS:
            if name not in held and not required:
                continue
            value = held.get(name)
            if not accepted(value) or (required and value is None):
                raise _NotUnderstood(FIELD_NOT_UNDERSTOOD.format(field=name,
                                                                 rule=rule))
            data[name] = value
        data["name"] = data["name"].strip()
        if data.get("annotation") is not None:
            data["annotation"] = data["annotation"].strip()
        for key in ("taxid", "db_taxid"):
            data[key] = data.get(key) or None
        try:
            data.update(vw.lookup_fields(held.get("lookup"),
                                         has_taxid=bool(data["taxid"])))
        except vw.LookupNotUnderstood as bad:
            raise _NotUnderstood(bad.sentence)
        return service.add_custom(data)
    return _answer(operation)


def _remove_custom(entry_id: str) -> Answer:
    return _answer(lambda s: s.remove_custom(entry_id))


def _delete_list(list_id: str) -> Answer:
    return _answer(lambda s: s.delete_list(list_id))


def _dismiss() -> Answer:
    def operation(service):
        service.dismiss_startup_note()
        return ws.WatchlistOutcome(ok=True, code=ws.OK,
                                   sentence=DISMISSED_SENTENCE,
                                   version=service.version)
    return _answer(operation)


def _json(answer: Answer) -> JSONResponse:
    code, model = answer
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


async def _with_body(request: Request, handler, *args) -> JSONResponse:
    """Read the body in the event loop, then run ``handler(*args, body)``
    in the thread pool."""
    body = read_body(await request.body())
    return _json(await run_in_threadpool(handler, *args, body))


_ANSWERS = {409: {"model": WatchlistRefusal,
                  "description": "Refused; nothing was changed"},
            403: {"model": WriteRefusalView,
                  "description": "Refused by the write guard"}}

_ENABLED = {"enabled": {"type": "boolean",
                        "description": "The wanted state (never a flip)"}}


def _body_doc(properties: Dict[str, Any], description: str,
              required=()) -> Dict[str, Any]:
    """The documented request body; the route reads the body itself, so a
    body this schema would refuse is answered ``invalid``, never 422."""
    schema: Dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    return {"requestBody": {"required": False, "description": description,
                            "content": {"application/json": {"schema": schema}}}}


def add_watchlist_write_routes(router: APIRouter, hub,
                               config_service: ConfigService) -> None:
    """The seven watchlist write routes, each behind the write guard."""
    write = [Depends(require_write)]
    _add_list_write_routes(router, write)
    _add_entry_write_routes(router, hub, config_service, write)
    _add_custom_write_routes(router, write)


def _add_list_write_routes(router: APIRouter, write) -> None:
    """``PUT`` and ``DELETE /watchlist/lists/{list_id}``."""

    @router.put("/watchlist/lists/{list_id}", response_model=WatchlistChanged,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc(_ENABLED, "{enabled}", ["enabled"]))
    async def watchlist_list_set(list_id: str, request: Request) -> JSONResponse:
        """Switch the watchlist file ``list_id`` on or off. Switching off
        also takes a list that is on and whose file is gone."""
        return await _with_body(request, _set_list, list_id)

    @router.delete("/watchlist/lists/{list_id}", response_model=WatchlistChanged,
                   dependencies=write, responses=_ANSWERS)
    def watchlist_list_delete(list_id: str) -> JSONResponse:
        """Switch a custom watchlist file off and delete it; a shipped list
        is refused (``builtin_list``)."""
        return _json(_delete_list(list_id))


def _add_entry_write_routes(router: APIRouter, hub,
                            config_service: ConfigService, write) -> None:
    """``PUT /watchlist/entries/enabled`` and
    ``PUT /watchlist/entries/{entry_id}``."""

    # Registered before ``/watchlist/entries/{entry_id}``, which would
    # otherwise take the path.
    @router.put("/watchlist/entries/enabled", response_model=WatchlistChanged,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc({
                    "entry_ids": {"type": "array", "items": {"type": "string"},
                                  "description": "The entries' stable ids"},
                    "all": {"type": "boolean", "enum": [True],
                            "description": "Every entry, in place of entry_ids"},
                    "confirmed": {
                        "type": "boolean",
                        "description": "Sent by a star, with one entry id: "
                                       "false asks before an organism that "
                                       "has a present alert, or may have "
                                       "one, is switched off "
                                       "(confirm_alert), true does it. "
                                       "Without it nothing is asked."},
                    **_ENABLED},
                    "{entry_ids, enabled} or {all: true, enabled}", ["enabled"]))
    async def watchlist_entries_set(request: Request) -> JSONResponse:
        """Switch the named entries, or every entry, on or off in one
        write. Switching off a single entry whose alert is raised says that
        the alert ends with it."""
        return await _with_body(request, _set_entries, hub, config_service)

    @router.put("/watchlist/entries/{entry_id}", response_model=WatchlistChanged,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc({
                    "fields": {"type": "object",
                               "description": "The edited fields and their new "
                                              "values (editable_fields)"},
                    "opened": {"type": "object",
                               "description": "The values the dialog opened with"}},
                    "{fields, opened}", ["fields", "opened"]))
    async def watchlist_entry_edit(entry_id: str, request: Request) -> JSONResponse:
        """Save an edit of one entry. Refused (``changed_since_opened``,
        with ``current``) when the entry's values are no longer those the
        dialog opened with."""
        return await _with_body(request, _edit, entry_id)


def _add_custom_write_routes(router: APIRouter, write) -> None:
    """``POST /watchlist/custom``, ``DELETE /watchlist/custom/{entry_id}``
    and ``POST /watchlist/startup-note/dismiss``."""

    @router.post("/watchlist/custom", response_model=WatchlistChanged,
                 dependencies=write, responses=_ANSWERS,
                 openapi_extra=_body_doc({
                     "name": {"type": "string"},
                     "taxid": {"type": ["integer", "null"]},
                     "db_taxid": {"type": ["integer", "null"]},
                     "threat_level": {"type": "string",
                                      "enum": ["critical", "high", "moderate", "low"]},
                     "alert_threshold": {"type": "integer"},
                     "organism_type": {"type": ["string", "null"]},
                     "annotation": {"type": ["string", "null"]},
                     "lookup": {"type": ["object", "null"],
                                "description": "A name lookup's result: "
                                               "{ncbi, gtdb}"}},
                     "A custom species",
                     ["name", "threat_level", "alert_threshold"]))
    async def watchlist_custom_add(request: Request) -> JSONResponse:
        """Add a custom species to the watchlist."""
        return await _with_body(request, _add_custom)

    @router.delete("/watchlist/custom/{entry_id}", response_model=WatchlistChanged,
                   dependencies=write, responses=_ANSWERS)
    def watchlist_custom_remove(entry_id: str) -> JSONResponse:
        """Remove a custom species; an entry of a watchlist file is refused
        (``not_custom``: it can be switched off)."""
        return _json(_remove_custom(entry_id))

    @router.post("/watchlist/startup-note/dismiss", response_model=WatchlistChanged,
                 dependencies=write, responses=_ANSWERS)
    def watchlist_startup_note_dismiss() -> JSONResponse:
        """Dismiss what boot found; ``GET /watchlist`` carries the note
        until then."""
        return _json(_dismiss())
