"""FastAPI application: read-only, versioned under /api/v1."""

from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

import nanometa_live
from nanometa_live.api.session import ActiveSession


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    api: Literal["v1"]


def create_api(backend_manager, session: ActiveSession, hub=None) -> FastAPI:
    app = FastAPI(title="Nanometa Live", version=nanometa_live.__version__)
    app.state.backend_manager = backend_manager
    app.state.session = session
    app.state.hub = hub

    router = APIRouter(prefix="/api/v1")

    @router.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=nanometa_live.__version__, api="v1")

    app.include_router(router)
    return app
