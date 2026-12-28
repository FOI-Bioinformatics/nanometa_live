"""The Deployment page's read routes (plan 4f, Task 6; design decisions 7,
8, 11, 14, 15).

``GET /deployment``: the three engines with their platform sentences, the
image platforms, the export or import that runs, an import that stopped
partway, why an import is refused now, the note for an export during an
analysis, and offline mode. Readable from another computer, as the data
pages: no field names a server path. A response reads one
``hub.snapshot()`` (the backend status the import refusal follows) and the
configuration service's configuration for that status. A failure is the
view's error state naming the exception's type, never 500. Computed in the
request thread; nothing is added to the hub's tick, and the preparation
lock is never taken (``current_holder`` only looks).

``GET /deployment/defaults`` (the export folder, the file name, the Kraken2
database) and ``GET /deployment/estimate?engine=&pre_warm=`` (a size of
this installation) are this machine's only
(``require_local_deployment_read``, whose refusal names bundle folders and
sizes, not the configuration). The estimate's queries are texts normalised by the view, never refused.

The writes (Task 7): ``POST /deployment/export``, ``/deployment/verify``
and ``/deployment/import`` take the write guard and start a job
(``api/deployment_jobs.py``), answering 202 or a 409 refusal, never 422 or
500; ``GET /deployment/jobs/{job_id}`` is a job's details, this machine
only.
"""

from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.deployment_jobs import DeploymentWrites
from nanometa_live.api.jobs import JobManager
from nanometa_live.api.models.deployment import (
    DeploymentDefaultsResponse, DeploymentDetail, DeploymentEstimateResponse,
    DeploymentJobStarted, DeploymentRefusal, DeploymentResponse)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.write_guard import (
    require_local_deployment_read, require_write)
from nanometa_live.viewmodels import deployment as vd
from nanometa_live.viewmodels.deployment_texts import (
    READ_FAILED, UNKNOWN_DEPLOYMENT_JOB)
from nanometa_live.viewmodels.preparation import log_failure_once

_403 = {403: {"model": WriteRefusalView,
              "description": "Refused: this machine only"}}
_LOCAL = [Depends(require_local_deployment_read)]


def deployment_response(hub, config_service: ConfigService
                        ) -> DeploymentResponse:
    """The page for one request; never raises."""
    offline = False
    try:
        snap = hub.snapshot()
        config = config_service.effective_config(snap.status)
        offline = vd.offline_mode(config)
        return DeploymentResponse.from_view(
            vd.gather_deployment(config=config, status=snap.status))
    except Exception as exc:  # a state the page can describe, not a 500
        log_failure_once("The deployment route failed", exc)
        return DeploymentResponse.from_view(vd.error_deployment_view(
            READ_FAILED.format(kind=type(exc).__name__), offline=offline))


def _config(hub, config_service: ConfigService):
    """The configuration service's configuration for the hub's held status;
    an empty one when it cannot be read (the defaults then name no
    database and the estimate reads the environment's data folder)."""
    try:
        return config_service.effective_config(hub.snapshot().status)
    except Exception as exc:
        log_failure_once("The deployment route could not read the "
                         "configuration", exc)
        return {}


def add_deployment_routes(router: APIRouter, hub,
                          config_service: ConfigService) -> None:
    """Register ``GET /deployment``, ``/deployment/defaults`` and
    ``/deployment/estimate``."""

    @router.get("/deployment", response_model=DeploymentResponse)
    def deployment() -> AsciiJSONResponse:
        """The Deployment page before any action."""
        answer = deployment_response(hub, config_service)
        return AsciiJSONResponse(answer.model_dump(mode="json"))

    @router.get("/deployment/defaults",
                response_model=DeploymentDefaultsResponse,
                dependencies=_LOCAL, responses=_403)
    def deployment_defaults() -> AsciiJSONResponse:
        """Where an export starts: the folder, the file name and the
        Kraken2 database; this machine only."""
        answer = DeploymentDefaultsResponse.from_defaults(
            vd.deployment_defaults(_config(hub, config_service)))
        return AsciiJSONResponse(answer.model_dump(mode="json"))

    @router.get("/deployment/estimate",
                response_model=DeploymentEstimateResponse,
                dependencies=_LOCAL, responses=_403)
    def deployment_estimate(engine: Optional[str] = None,
                            pre_warm: Optional[str] = None
                            ) -> AsciiJSONResponse:
        """The estimated size of a bundle for ``engine`` (``conda``,
        ``docker`` or ``singularity``; anything else ``conda``) and
        ``pre_warm`` (``true``, ``1``, ``yes`` or ``on``; counted for conda
        only), before
        compression; this machine only."""
        answer = DeploymentEstimateResponse.from_estimate(
            vd.estimate(_config(hub, config_service), engine, pre_warm))
        return AsciiJSONResponse(answer.model_dump(mode="json"))


# -- the writes (Task 7) -----------------------------------------------------

_WRITE_ANSWERS = {409: {"model": DeploymentRefusal,
                        "description": "Nothing was started"},
                  403: {"model": WriteRefusalView,
                        "description": "Refused by the write guard"}}
_WRITE = [Depends(require_write)]


def _json(answer) -> AsciiJSONResponse:
    code, model = answer
    return AsciiJSONResponse(model.model_dump(mode="json"), status_code=code)


def _body_doc(properties: Dict[str, Any], description: str,
              required=()) -> Dict[str, Any]:
    """The documented JSON body; the route reads the body itself, so a body
    this schema would refuse is answered ``invalid``, never 422."""
    schema: Dict[str, Any] = {"type": "object", "properties": properties,
                              "required": list(required)}
    return {"requestBody": {"required": False, "description": description,
                            "content": {"application/json": {"schema": schema}}}}


_PATH = {"type": "string"}
_FLAG = {"type": "boolean"}
_EXPORT_BODY = _body_doc({
    "folder": {"type": "string",
               "description": "An existing folder, by its full path"},
    "filename": {"type": "string",
                 "description": "A plain name ending in .tar.gz"},
    "engine": {"type": "string", "enum": ["conda", "docker", "singularity"]},
    "pre_warm": {"type": "boolean",
                 "description": "Build the conda environments (conda only)"},
    "target_platform": {"type": "string", "nullable": True,
                        "enum": ["linux/amd64", "linux/arm64"]},
    "replace": {"type": "boolean",
                "description": "Replace a file of that name"},
    "accept_warnings": {"type": "array", "items": {"type": "string"},
                        "nullable": True,
                        "description": "The names of the readiness warnings "
                                       "the operator confirmed"}},
    "{folder, filename, engine, pre_warm, target_platform, replace, "
    "accept_warnings}", ["folder", "filename"])
_VERIFY_BODY = _body_doc({
    "bundle": {"type": "string",
               "description": "A .tar.gz or .tgz file, by its full path"},
    "kraken_db": {"type": "string", "nullable": True,
                  "description": "A Kraken2 database folder to compare the "
                                 "bundle's database hash with"}},
    "{bundle, kraken_db}", ["bundle"])
_IMPORT_BODY = _body_doc({
    "bundle": {"type": "string",
               "description": "A .tar.gz or .tgz file, by its full path"},
    "kraken_db": {"type": "string",
                  "description": "The Kraken2 database folder of this "
                                 "machine"},
    "force": {"type": "boolean",
              "description": "Import past problems that are not fatal"}},
    "{bundle, kraken_db, force}", ["bundle", "kraken_db"])


async def _answer(request: Request, writes: DeploymentWrites,
                  decide: Callable[[Optional[Dict[str, Any]]], Any]):
    """Read the body in the event loop, decide in the thread pool."""
    body = read_body(await request.body())
    return _json(await run_in_threadpool(writes.answer, lambda: decide(body)))


def add_deployment_write_routes(router: APIRouter, hub,
                                config_service: ConfigService,
                                jobs: JobManager, readiness,
                                backend=None) -> None:
    """Register ``POST /deployment/export``, ``/deployment/verify`` and
    ``/deployment/import`` (the write guard) and ``GET
    /deployment/jobs/{job_id}`` (this machine only)."""
    writes = DeploymentWrites(hub, config_service, jobs, readiness, backend)

    @router.post("/deployment/export", status_code=202,
                 response_model=DeploymentJobStarted, dependencies=_WRITE,
                 responses=_WRITE_ANSWERS, openapi_extra=_EXPORT_BODY)
    async def deployment_export(request: Request) -> AsciiJSONResponse:
        """Export a bundle as a cancellable job of kind ``bundle_export``.
        Its first phase is the readiness check for the selected engine:
        critical problems, or warnings not all named in
        ``accept_warnings``, end it with nothing written; otherwise it
        exports under the installation's preparation lock."""
        return await _answer(request, writes, writes.start_export)

    @router.post("/deployment/verify", status_code=202,
                 response_model=DeploymentJobStarted, dependencies=_WRITE,
                 responses=_WRITE_ANSWERS, openapi_extra=_VERIFY_BODY)
    async def deployment_verify(request: Request) -> AsciiJSONResponse:
        """Check a bundle as an import would, writing nothing, as a
        cancellable job of kind ``bundle_verify``."""
        return await _answer(request, writes, writes.start_verify)

    @router.post("/deployment/import", status_code=202,
                 response_model=DeploymentJobStarted, dependencies=_WRITE,
                 responses=_WRITE_ANSWERS, openapi_extra=_IMPORT_BODY)
    async def deployment_import(request: Request) -> AsciiJSONResponse:
        """Import a bundle into this installation as a job of kind
        ``bundle_import``, under the installation's preparation lock, and
        adopt it in this server (offline mode, the watchlist, the taxid
        mappings, the configuration). Cancellable until its copy starts;
        refused during an analysis or an on-demand validation."""
        return await _answer(request, writes, writes.start_import)

    @router.get("/deployment/jobs/{job_id}", response_model=DeploymentDetail,
                dependencies=_LOCAL,
                responses={**_403, 404: {
                    "description": "No deployment job with this id is held"}})
    def deployment_job(job_id: str) -> AsciiJSONResponse:
        """A deployment job's details (paths of this machine): this machine
        only."""
        detail = writes.detail(job_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_DEPLOYMENT_JOB)
        return AsciiJSONResponse(detail.model_dump(mode="json"))
