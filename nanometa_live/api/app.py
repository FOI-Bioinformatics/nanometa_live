"""FastAPI application: read-only, versioned under /api/v1."""

import json
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

import nanometa_live
from nanometa_live.api.hub import StateHub
from nanometa_live.api.session import ActiveSession
from nanometa_live.viewmodels.run import RunStateView, RunStatus
from nanometa_live.viewmodels.samples import SampleView
from nanometa_live.viewmodels.verdict import VerdictView


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    api: Literal["v1"]


class RunStatusResponse(BaseModel):
    epoch: int
    run: RunStateView
    status: RunStatus


class VerdictResponse(BaseModel):
    epoch: int
    results_dir: str
    verdict: VerdictView


class SamplesResponse(BaseModel):
    epoch: int
    samples: list[SampleView]


def _json_safe(status: dict) -> dict:
    """Backend status with non-JSON values (paths, sets, objects) as strings."""
    return json.loads(json.dumps(status, default=str))


def create_api(backend_manager, session: ActiveSession, hub: StateHub) -> FastAPI:
    app = FastAPI(title="Nanometa Live", version=nanometa_live.__version__)
    app.state.backend_manager = backend_manager
    app.state.session = session
    app.state.hub = hub

    router = APIRouter(prefix="/api/v1")

    @router.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=nanometa_live.__version__, api="v1")

    @router.get("/run/status", response_model=RunStatusResponse)
    def run_status() -> RunStatusResponse:
        snap = hub.snapshot()
        return RunStatusResponse(
            epoch=snap.epoch, run=snap.run,
            status=RunStatus.model_validate(_json_safe(snap.status)))

    @router.get("/verdict", response_model=VerdictResponse)
    def verdict() -> VerdictResponse:
        snap = hub.snapshot()
        return VerdictResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            verdict=snap.verdict)

    @router.get("/samples", response_model=SamplesResponse)
    def samples() -> SamplesResponse:
        snap = hub.snapshot()
        return SamplesResponse(epoch=snap.epoch, samples=snap.samples)

    app.include_router(router)
    return app
