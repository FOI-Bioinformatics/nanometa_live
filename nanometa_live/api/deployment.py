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
this installation) are this machine's only (``require_local_read``). The
estimate's queries are texts normalised by the view, never refused.
"""

from typing import Optional

from fastapi import APIRouter, Depends

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse
from nanometa_live.api.models.deployment import (
    DeploymentDefaultsResponse, DeploymentEstimateResponse,
    DeploymentResponse)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.write_guard import require_local_read
from nanometa_live.viewmodels import deployment as vd
from nanometa_live.viewmodels.deployment_texts import READ_FAILED
from nanometa_live.viewmodels.preparation import log_failure_once

_403 = {403: {"model": WriteRefusalView,
              "description": "Refused: this machine only"}}
_LOCAL = [Depends(require_local_read)]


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
