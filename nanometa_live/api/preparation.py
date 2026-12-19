"""The Preparation page's routes (plan 4e, Tasks 7 and 8; design decision 6).

The writes and their jobs are decided in ``api/preparation_jobs.py`` (see
its docstring); ``add_preparation_write_routes`` registers them, each behind
the write guard. The read route:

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
from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.jobs import JobManager
from nanometa_live.api.models.preparation import (
    PrepChanged, PrepJobStarted, PrepUnrecognisedResponse, PreparationRefusal,
    PreparationResponse)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.preparation_jobs import PreparationWrites
from nanometa_live.api.write_guard import require_local_read, require_write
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


# --------------------------------------------------------------------------- #
# The writes (Task 8)
# --------------------------------------------------------------------------- #

_403 = {403: {"model": WriteRefusalView, "description": "Refused by the write guard"}}
_409 = {409: {"model": PreparationRefusal,
              "description": "Nothing was started or changed"}}
_ANSWERS = {**_409, **_403}


def _json(answer) -> AsciiJSONResponse:
    code, model = answer
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


def _body_doc(properties: Dict[str, Any], description: str,
              required=()) -> Dict[str, Any]:
    """The documented JSON body; the route reads the body itself, so a body
    this schema would refuse is answered ``invalid``, never 422."""
    schema: Dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    return {"requestBody": {"required": False, "description": description,
                            "content": {"application/json": {"schema": schema}}}}


_STAGES = ["all", "verify_db", "build_index", "generate_mappings",
           "download_genomes", "build_blast_dbs", "cache_taxonomy",
           "check_tools", "readiness_check"]


_WRITE = [Depends(require_write)]


async def _answer(request: Request, writes: PreparationWrites,
                  decide: Callable[[Optional[Dict[str, Any]]], Any]):
    """Read the body in the event loop, decide in the thread pool."""
    body = read_body(await request.body())
    return _json(await run_in_threadpool(writes.answer, lambda: decide(body)))


def add_preparation_write_routes(router: APIRouter, hub,
                                 config_service: ConfigService,
                                 jobs: JobManager, readiness) -> None:
    """The Preparation page's writes and the list of files waiting for a
    taxid (this machine only)."""
    writes = PreparationWrites(hub, config_service, jobs, readiness)
    _add_job_routes(router, writes)
    _add_change_routes(router, writes)


def _add_job_routes(router: APIRouter, writes: PreparationWrites) -> None:
    """The routes that start a job, and the files waiting for a taxid."""
    write = _WRITE

    async def answer(request, decide):
        return await _answer(request, writes, decide)

    @router.post("/preparation/run", status_code=202,
                 response_model=PrepJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_body_doc({
                     "stage": {"type": "string", "enum": _STAGES},
                     "skip_existing": {
                         "type": "boolean",
                         "description": "Skip the index, the mappings and the "
                                        "taxonomy cache when present (Run "
                                        "All; default true for all, false "
                                        "for a stage)"}},
                     "{stage, skip_existing}", ["stage"]))
    async def preparation_run(request: Request) -> AsciiJSONResponse:
        """Run one stage, or all (``stage`` ``all``), as a cancellable job of
        kind ``preparation`` holding the installation's preparation lock."""
        return await answer(request, writes.start_run)

    @router.post("/preparation/genomes/download", status_code=202,
                 response_model=PrepJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_body_doc({
                     "genome_taxid": {"type": "integer", "minimum": 1}},
                     "{genome_taxid}", ["genome_taxid"]))
    async def preparation_download(request: Request) -> AsciiJSONResponse:
        """Fetch the missing genome of one switched-on organism (named by
        its genome taxid) and build its BLAST database, as a cancellable
        job of kind ``genome_download``; refused in offline mode."""
        return await answer(request, writes.start_download)

    @router.post("/preparation/genomes/import", status_code=202,
                 response_model=PrepJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_body_doc({
                     "kind": {"type": "string", "enum": ["folder", "archive"]},
                     "path": {"type": "string",
                              "description": "A folder, or a .tar.gz, .tgz, "
                                             ".tar or .zip file, as the folder "
                                             "browser lists it"}},
                     "{kind, path}", ["kind", "path"]))
    async def preparation_import(request: Request) -> AsciiJSONResponse:
        """Import the FASTA files named ``<taxid>.fasta`` (.fna, .fa,
        optionally gzipped) of a folder or an archive, as a cancellable job
        of kind ``genome_import``; the other FASTA files wait for a taxid
        (``GET /preparation/genomes/unrecognised``)."""
        return await answer(request, writes.start_import)

    @router.post("/preparation/genomes/import-mapped", status_code=202,
                 response_model=PrepJobStarted, dependencies=write,
                 responses=_ANSWERS, openapi_extra=_body_doc({
                     "files": {"type": "array", "items": {
                         "type": "object", "properties": {
                             "name": {"type": "string"},
                             "taxid": {"type": "integer", "minimum": 1}},
                         "required": ["name", "taxid"]}}},
                     "{files: [{name, taxid}]}", ["files"]))
    async def preparation_import_mapped(request: Request) -> AsciiJSONResponse:
        """Import the waiting files of the last import, each under the taxid
        given, as a cancellable job of kind ``genome_import``."""
        return await answer(request, writes.start_mapped)

    @router.get("/preparation/genomes/unrecognised",
                response_model=PrepUnrecognisedResponse,
                dependencies=[Depends(require_local_read)], responses=_403)
    def preparation_unrecognised() -> AsciiJSONResponse:
        """The files of the last folder or archive import that wait for a
        taxid, by file name; this machine only."""
        return _json((200, writes.unrecognised()))


def _add_change_routes(router: APIRouter, writes: PreparationWrites) -> None:
    """The routes that change something within the request: the deletes,
    the profile override and Check Everything."""
    write = _WRITE

    async def answer(request, decide):
        return await _answer(request, writes, decide)

    @router.delete("/preparation/genomes/{genome_taxid}",
                   response_model=PrepChanged, dependencies=write,
                   responses=_ANSWERS)
    def preparation_delete_one(genome_taxid: str) -> AsciiJSONResponse:
        """Delete one genome and its BLAST database from the genome folder
        the page counts; refused during an analysis."""
        return _json(writes.answer(lambda: writes.delete_one(genome_taxid)))

    @router.delete("/preparation/genomes", response_model=PrepChanged,
                   dependencies=write, responses=_ANSWERS)
    def preparation_delete_all(count: Optional[str] = None) -> AsciiJSONResponse:
        """Delete every genome in the cache. ``count`` is the number the
        confirmation showed; a cache that holds another number now is
        refused (``count_changed``) with the new count, nothing deleted."""
        return _json(writes.answer(lambda: writes.delete_all(count)))

    @router.put("/preparation/profile-override", response_model=PrepChanged,
                dependencies=write, responses=_ANSWERS,
                openapi_extra=_body_doc({
                    "taxids_are_ncbi": {"type": "boolean"},
                    "nomenclature": {"type": "string",
                                     "enum": ["ncbi", "gtdb", "unknown"]}},
                    "{taxids_are_ncbi, nomenclature}",
                    ["taxids_are_ncbi", "nomenclature"]))
    async def preparation_override(request: Request) -> AsciiJSONResponse:
        """Save the operator's override of the database's taxonomy profile;
        the live profile follows at once."""
        return await answer(request, writes.set_override)

    @router.delete("/preparation/profile-override", response_model=PrepChanged,
                   dependencies=write, responses=_ANSWERS)
    def preparation_override_clear() -> AsciiJSONResponse:
        """Clear the override; the detected profile applies again."""
        return _json(writes.answer(writes.clear_override))

    @router.post("/preparation/readiness-check", status_code=202,
                 response_model=PrepChanged, dependencies=write,
                 responses=_ANSWERS)
    def preparation_readiness_check() -> AsciiJSONResponse:
        """Check Everything: submit the readiness check of the
        configuration service's configuration and the live watchlist; read
        the result from ``GET /run/readiness``."""
        return _json(writes.answer(writes.readiness_check))
