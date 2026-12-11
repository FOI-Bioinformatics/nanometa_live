"""The configuration routes (plan 4b, Task 5).

Reads that only this machine may make (``require_local_read``; ruling 3:
the configuration names every data path and the pipeline source):

- ``GET /config``: the Configuration form of the service's configuration
  (``ConfigService.config``, not the run's: a value applied during a run
  shows, with the pinned note);
- ``GET /config/presets``: the saved configurations, by name and date;
- ``GET /config/path-check?field=&text=``: the sentence a typed path earns;
- ``GET /config/folders?path=&field=&mode=``: the folders inside one
  folder, and with ``mode=archive`` its archive files, with ``mode=bundle``
  its bundle files (``viewmodels/configuration_folders.py`` states the
  rule).

Writes, behind 4a's write guard (``require_write``), each one operation of
the configuration service: ``PUT /config`` (``{version, values}``),
``POST /config/reset`` (``{version}``), ``POST /config/presets``
(``{name}``), ``POST /config/presets/{name}/load`` (``{version}``),
``DELETE /config/presets/{name}`` and ``PUT /config/offline``
(``{offline}``).

Answers: 200 ``{view, notice}``; 409 ``{refusal}`` for a refusal (a body
that cannot be read included: never 422) or ``{stale: {view, message}}``
for a version that is not current; 404 with a sentence for a saved
configuration that is not listed (Load looks the name up before it reads
the body or any file); 403 from the guards. An unexpected exception is a
refusal naming its type only, logged once per message; never 500.

Every answer is computed in the request thread; nothing is added to the
hub's tick. The body is read in the event loop and the service called in
the thread pool, as the run-control routes do.
"""

import json
import logging
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from nanometa_live.api.config_service import (
    LAST_SESSION, LAST_SESSION_LABEL, PRESET_NOT_FOUND, ConfigService,
    ServiceResult)
from nanometa_live.api.models.configuration import (
    ConfigFileView, ConfigFolderView, ConfigFoldersResponse,
    ConfigNotFoundView,
    ConfigNoticeView, ConfigPathCheckResponse, ConfigPathFeedbackView,
    ConfigPresetsResponse, ConfigPresetView, ConfigRefusalView,
    ConfigStaleView, ConfigurationResponse, ConfigurationViewModel)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.write_guard import require_local_read, require_write
from nanometa_live.viewmodels.configuration import gather_configuration, path_check
from nanometa_live.viewmodels.configuration_folders import (
    FILE_MODES, FOLDER_UNREADABLE, list_folders, start_folder)

logger = logging.getLogger(__name__)

NOT_APPLIED_TITLE = "Not Applied"
BODY_NOT_UNDERSTOOD = ("The request could not be read: its body must be a "
                       "JSON object.")
VALUES_NOT_UNDERSTOOD = ('The request could not be read: "values" must be an '
                         "object of field values.")
OFFLINE_NOT_UNDERSTOOD = "The offline setting must be on or off."
READ_FAILED = "The configuration could not be read: {kind}."
SHOWN_FAILED = ("The change was made, but the configuration could not be "
                "shown: {kind}. Reload the page.")
SHOWN_FAILED_TITLE = "Applied, not shown"
PRESETS_FAILED = "The saved configurations could not be listed: {kind}."
CHECK_FAILED = "The path could not be checked: {kind}."

_LOGGED_MAX = 256
_logged: set = set()


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """Log ``message`` (with ``exc``'s traceback), once per distinct text."""
    if message in _logged:
        return
    if len(_logged) >= _LOGGED_MAX:
        _logged.clear()
    _logged.add(message)
    logger.error("%s", message, exc_info=exc)


def _failed(template: str, exc: BaseException) -> str:
    """The sentence of ``template`` naming the exception's type; the text
    is logged once."""
    _log_once(f"A configuration route failed: {type(exc).__name__}: {exc}", exc)
    return template.format(kind=type(exc).__name__)


def read_body(raw: bytes) -> Optional[Dict[str, Any]]:
    """The body as a JSON object, or None when it is not one (a body nested
    too deeply for the parser included)."""
    try:
        body = json.loads(raw) if raw and raw.strip() else None
    except (ValueError, RecursionError):
        return None
    return body if isinstance(body, dict) else None


def _refusal_view(title: str, message: str, level: str = "danger",
                  fields: Optional[Mapping[str, str]] = None) -> ConfigRefusalView:
    return ConfigRefusalView(title=title, message=message, level=level,
                             fields=dict(fields or {}))


class AsciiJSONResponse(JSONResponse):
    """JSON written with every non-ASCII character escaped. A name that is
    not valid UTF-8 on disk reaches Python as a lone surrogate, which the
    default (UTF-8) rendering cannot encode, so a configured path holding
    one gave a 500; escaped, it travels as ``\\udcff`` and the page shows
    it as the browser decodes it. Listings leave such names out
    (``is_valid_text``); this covers every path text an answer echoes."""

    def render(self, content: Any) -> bytes:
        return json.dumps(content, ensure_ascii=True, allow_nan=False,
                          separators=(",", ":")).encode("ascii")


def _json(code: int, model) -> JSONResponse:
    """The model as an ``AsciiJSONResponse``."""
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


class ConfigurationRoutes:
    """The objects the configuration routes read and act on."""

    def __init__(self, hub, service: ConfigService) -> None:
        self.hub = hub
        self.service = service

    # -- the view ---------------------------------------------------------- #

    def _view(self, config: Mapping[str, Any], version: str,
              source_name: Optional[str], edit_version: Optional[str] = None
              ) -> Tuple[int, ConfigurationViewModel]:
        """(epoch, view) of ``config`` at ``version`` (and ``edit_version``),
        with the run status and the sample names of one hub snapshot."""
        snap = self.hub.snapshot()
        view = gather_configuration(
            config=config, status=snap.status,
            samples=[s.name for s in snap.samples], version=version,
            source_name=source_name, edit_version=edit_version)
        return snap.epoch, ConfigurationViewModel.from_view(view)

    def _epoch(self) -> int:
        try:
            return self.hub.snapshot().epoch
        except Exception:
            return 0

    def _refused(self, refusal: ConfigRefusalView) -> Tuple[int, ConfigurationResponse]:
        return 409, ConfigurationResponse(epoch=self._epoch(), refusal=refusal)

    def read(self) -> Tuple[int, ConfigurationResponse]:
        try:
            config, version, source, edit_version = self.service.held()
            epoch, view = self._view(config, version, source, edit_version)
            return 200, ConfigurationResponse(epoch=epoch, view=view)
        except Exception as exc:
            return self._refused(_refusal_view(
                "Error", _failed(READ_FAILED, exc)))

    def answer(self, result: ServiceResult):
        """The response of a service operation's result."""
        if result.not_found:
            return 404, ConfigNotFoundView(detail=result.refusal.message)
        if result.stale:
            epoch, view = self._view(result.config, result.version,
                                     result.source_name, result.edit_version)
            return 409, ConfigurationResponse(epoch=epoch, stale=ConfigStaleView(
                view=view, message=result.refusal.message))
        if not result.ok:
            r = result.refusal
            return self._refused(_refusal_view(r.title, r.message, r.level, r.fields))
        try:
            epoch, view = self._view(result.config, result.version,
                                     result.source_name, result.edit_version)
        except Exception as exc:
            return self._refused(_refusal_view(
                SHOWN_FAILED_TITLE, _failed(SHOWN_FAILED, exc), "warning"))
        notice = None
        if result.notice:
            title, message, level = result.notice
            notice = ConfigNoticeView(title=title, message=message, level=level)
        return 200, ConfigurationResponse(epoch=epoch, view=view, notice=notice)

    def run(self, operation: Callable[[], Any]):
        """Run one operation of the service and answer it; an exception is
        a refusal naming its type."""
        try:
            return self.answer(operation())
        except Exception as exc:
            return self._refused(_refusal_view(
                "Error", _failed("The configuration could not be changed: {kind}.",
                                 exc)))

    # -- the writes -------------------------------------------------------- #

    def apply(self, body: Optional[Dict[str, Any]]):
        if body is None:
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, BODY_NOT_UNDERSTOOD))
        values = body.get("values")
        if not isinstance(values, dict):
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, VALUES_NOT_UNDERSTOOD))
        return self.run(lambda: self.service.apply(values, body.get("version")))

    def reset(self, body: Optional[Dict[str, Any]]):
        if body is None:
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, BODY_NOT_UNDERSTOOD))
        return self.run(lambda: self.service.reset(body.get("version")))

    def save(self, body: Optional[Dict[str, Any]]):
        if body is None:
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, BODY_NOT_UNDERSTOOD))
        return self.run(lambda: self.service.save_preset(body.get("name")))

    def load(self, name: str, body: Optional[Dict[str, Any]]):
        if body is None:
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, BODY_NOT_UNDERSTOOD))
        return self.run(lambda: self.service.load_preset(name, body.get("version")))

    def delete(self, name: str):
        return self.run(lambda: self.service.delete_preset(name))

    def offline(self, body: Optional[Dict[str, Any]]):
        flag = body.get("offline") if body is not None else None
        if not isinstance(flag, bool):
            return self._refused(_refusal_view(NOT_APPLIED_TITLE, OFFLINE_NOT_UNDERSTOOD))
        return self.run(lambda: self.service.set_offline(flag))

    def preset_listed(self, name: str) -> bool:
        try:
            return self.service.preset_exists(name)
        except Exception as exc:
            _log_once(f"A configuration route failed: {type(exc).__name__}: {exc}", exc)
            return False

    @staticmethod
    def not_found(name: str):
        return 404, ConfigNotFoundView(detail=PRESET_NOT_FOUND.format(name=name))

    # -- the other reads --------------------------------------------------- #

    def presets(self) -> ConfigPresetsResponse:
        try:
            held = self.service.presets()
        except Exception as exc:
            return ConfigPresetsResponse(presets=[], error=_failed(PRESETS_FAILED, exc))
        listed = []
        for name, saved_at in held:
            auto = name == LAST_SESSION
            listed.append(ConfigPresetView(
                name=name, label=LAST_SESSION_LABEL if auto else name,
                saved_at=saved_at, deletable=not auto))
        return ConfigPresetsResponse(presets=listed, error=None)

    def path_check(self, field: Optional[str], text: Optional[str]
                   ) -> ConfigPathCheckResponse:
        field = field if isinstance(field, str) else ""
        try:
            feedback = path_check(field, text, self.service.config())
        except Exception as exc:
            return ConfigPathCheckResponse(field=field, feedback=ConfigPathFeedbackView(
                level="danger", sentence=_failed(CHECK_FAILED, exc)))
        if feedback is None:
            return ConfigPathCheckResponse(field=field, feedback=None)
        return ConfigPathCheckResponse(field=field, feedback=ConfigPathFeedbackView(
            level=feedback.level, sentence=feedback.sentence))

    def folders(self, path: Optional[str], field: Optional[str],
                mode: Optional[str] = None) -> ConfigFoldersResponse:
        """The listing of ``path``; ``mode`` ``archive`` adds the archive
        files and ``bundle`` the bundle files (any other mode lists folders
        only)."""
        try:
            if not (path and path.strip()):
                path = start_folder(field, self.service.config())
            listing = list_folders(path, suffixes=FILE_MODES.get(mode, ())
                                   if isinstance(mode, str) else ())
        except Exception as exc:
            return ConfigFoldersResponse(
                path=path or "", parent=None, folders=[], more=None,
                error=_failed(FOLDER_UNREADABLE, exc), files=[])
        return ConfigFoldersResponse(
            path=listing.path, parent=listing.parent,
            folders=[ConfigFolderView(name=f.name, path=f.path, link=f.link)
                     for f in listing.folders],
            more=listing.more, error=listing.error,
            files=[ConfigFileView(name=f.name, path=f.path, link=f.link)
                   for f in listing.files])


_GUARD_403 = {403: {"model": WriteRefusalView,
                    "description": "Refused by a guard"}}
_ANSWERS = {409: {"model": ConfigurationResponse,
                  "description": "A refusal, or a version that is not current"},
            **_GUARD_403}
_NOT_FOUND = {404: {"model": ConfigNotFoundView,
                    "description": "No saved configuration has this name"}}


def _body_doc(properties: Dict[str, Any], description: str) -> Dict[str, Any]:
    """The documented request body; the route reads the body itself, so a
    body this schema would refuse is a refusal, never 422."""
    return {"requestBody": {"required": False, "description": description,
                            "content": {"application/json": {"schema": {
                                "type": "object", "properties": properties}}}}}


_VERSION = {"version": {"type": "string",
                        "description": "The version of the view the page edited"}}


def add_configuration_routes(router: APIRouter, hub, service: ConfigService) -> None:
    """The ten configuration routes (see the module docstring)."""
    routes = ConfigurationRoutes(hub, service)
    _add_read_routes(router, routes)
    _add_write_routes(router, routes)


async def _answer(request: Request, handler, *args) -> JSONResponse:
    """Read the body in the event loop, run ``handler(*args, body)`` in the
    thread pool and answer its (code, model)."""
    body = read_body(await request.body())
    code, model = await run_in_threadpool(handler, *args, body)
    return _json(code, model)


def _add_read_routes(router: APIRouter, routes: ConfigurationRoutes) -> None:
    """The four reads, each from this machine only."""
    local = [Depends(require_local_read)]

    @router.get("/config", response_model=ConfigurationResponse,
                dependencies=local, responses=_ANSWERS)
    def config_read() -> JSONResponse:
        """The Configuration form of the current configuration version."""
        return _json(*routes.read())

    @router.get("/config/presets", response_model=ConfigPresetsResponse,
                dependencies=local, responses=_GUARD_403)
    def config_presets() -> JSONResponse:
        """The saved configurations, newest first."""
        return _json(200, routes.presets())

    @router.get("/config/path-check", response_model=ConfigPathCheckResponse,
                dependencies=local, responses=_GUARD_403)
    def config_path_check(field: Optional[str] = None,
                          text: Optional[str] = None) -> JSONResponse:
        """The sentence the path ``text`` earns in the field ``field``."""
        return _json(200, routes.path_check(field, text))

    @router.get("/config/folders", response_model=ConfigFoldersResponse,
                dependencies=local, responses=_GUARD_403)
    def config_folders(path: Optional[str] = None,
                       field: Optional[str] = None,
                       mode: Optional[str] = None) -> JSONResponse:
        """The folders inside ``path``, or inside the field's folder (else
        the home directory) when no path is given. ``mode=archive`` lists
        the ``.tar.gz``, ``.tgz``, ``.tar`` and ``.zip`` files as well (the
        Preparation page's genome import), ``mode=bundle`` the ``.tar.gz``
        and ``.tgz`` files (the Deployment page's bundle)."""
        return _json(200, routes.folders(path, field, mode))


def _add_write_routes(router: APIRouter, routes: ConfigurationRoutes) -> None:
    """The six writes, each behind the write guard."""
    write = [Depends(require_write)]

    @router.put("/config", response_model=ConfigurationResponse,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc({
                    **_VERSION, "values": {
                        "type": "object", "description":
                            "Field key to text, a boolean or a list of texts: "
                            "only the fields the page edits"}},
                    "{version, values}"))
    async def config_apply(request: Request) -> JSONResponse:
        """Apply the edited fields, or answer why not (409)."""
        return await _answer(request, routes.apply)

    @router.post("/config/reset", response_model=ConfigurationResponse,
                 dependencies=write, responses=_ANSWERS,
                 openapi_extra=_body_doc(_VERSION, "{version}"))
    async def config_reset(request: Request) -> JSONResponse:
        """Restore the defaults, keeping this session's identity keys."""
        return await _answer(request, routes.reset)

    @router.post("/config/presets", response_model=ConfigurationResponse,
                 dependencies=write, responses=_ANSWERS,
                 openapi_extra=_body_doc({"name": {"type": "string"}}, "{name}"))
    async def config_preset_save(request: Request) -> JSONResponse:
        """Save the applied configuration under a name; the configuration
        does not change."""
        return await _answer(request, routes.save)

    @router.post("/config/presets/{name}/load", response_model=ConfigurationResponse,
                 dependencies=write, responses={**_ANSWERS, **_NOT_FOUND},
                 openapi_extra=_body_doc(_VERSION, "{version}"))
    async def config_preset_load(name: str, request: Request) -> JSONResponse:
        """Load a saved configuration, keeping this session's identity keys.
        A name that is not listed is 404 before the body or a file is read."""
        listed = await run_in_threadpool(routes.preset_listed, name)
        if not listed:
            return _json(*routes.not_found(name))
        return await _answer(request, routes.load, name)

    @router.delete("/config/presets/{name}", response_model=ConfigurationResponse,
                   dependencies=write, responses={**_ANSWERS, **_NOT_FOUND})
    def config_preset_delete(name: str) -> JSONResponse:
        """Delete a saved configuration; the automatic save cannot be."""
        return _json(*routes.delete(name))

    @router.put("/config/offline", response_model=ConfigurationResponse,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc({"offline": {"type": "boolean"}},
                                        "{offline}"))
    async def config_offline(request: Request) -> JSONResponse:
        """Switch offline mode for this process, and keep it for the next."""
        return await _answer(request, routes.offline)
