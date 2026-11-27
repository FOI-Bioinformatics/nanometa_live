"""FastAPI application: read-only, versioned under /api/v1."""

import datetime
import logging
import math
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import ValidationError

import nanometa_live
from nanometa_live.api.events import event_stream
from nanometa_live.api.frontend import add_frontend_routes
from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    AlertPanelView,
    AlertSamplesResponse,
    AlertSampleView,
    AlertsResponse,
    Health,
    RunStatus,
    HeaderStatusView,
    ReadinessResponse,
    RunStatusResponse,
    SamplesResponse,
    VerdictResponse,
)
from nanometa_live.api.session import ActiveSession
from nanometa_live.app.utils.start_gate import readiness_blocks_start
from nanometa_live.viewmodels.run import header_status

logger = logging.getLogger(__name__)


def _json_safe(value, _path=()):
    """Convert a backend status value to what JSON can carry.

    datetime and date become ISO-8601 strings, sets and tuples become lists
    (sets sorted), non-finite floats become null, dict keys become strings,
    a container that contains itself and any other unserialisable value
    become strings. bool, int, str and None are returned unchanged.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        if id(value) in _path:
            return str(value)
        path = _path + (id(value),)
        if isinstance(value, dict):
            return {k if isinstance(k, str) else str(k): _json_safe(v, path)
                    for k, v in value.items()}
        items = [_json_safe(v, path) for v in value]
        if isinstance(value, (set, frozenset)):
            try:
                return sorted(items)
            except TypeError:
                return sorted(items, key=str)
        return items
    try:
        return str(value)
    except Exception:
        return f"<unprintable {type(value).__name__}>"


_warned_malformed_status = False


def _lenient_run_status(status: dict) -> RunStatus:
    """RunStatus from a backend status; a malformed typed field takes its default.

    The offending key is dropped, so a client receives the field's default
    (pipeline_status "stopped", errors [], stop_reason null, and so on)
    and the problem is logged once at warning level.
    """
    global _warned_malformed_status
    data = _json_safe(status)
    try:
        return RunStatus.model_validate(data)
    except ValidationError as exc:
        bad = {err["loc"][0] for err in exc.errors() if err["loc"]}
        if not _warned_malformed_status:
            _warned_malformed_status = True
            logger.warning(
                "Backend status has malformed field(s) %s; "
                "serving their defaults", sorted(map(str, bad)))
        return RunStatus.model_validate(
            {k: v for k, v in data.items() if k not in bad})


def _add_alert_routes(router: APIRouter, hub: StateHub) -> None:
    """GET /alerts and GET /alerts/{taxid}/samples."""

    @router.get("/alerts", response_model=AlertsResponse)
    def alerts() -> AlertsResponse:
        """The alert panel held beside the verdict, of the same epoch.

        A failure to build it is reported in ``panel.error``, not as an
        HTTP error.
        """
        snap = hub.snapshot()
        return AlertsResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            panel=AlertPanelView.from_panel(snap.alerts))

    @router.get("/alerts/{taxid}/samples", response_model=AlertSamplesResponse,
                responses={404: {"description": "No shown card has this "
                                                "attribution_taxid"}})
    def alert_samples(taxid: int) -> AlertSamplesResponse:
        """Every sample row of the shown card whose attribution_taxid is taxid."""
        snap = hub.snapshot()
        card = next((c for c in snap.alerts.cards
                     if c.attribution_taxid == taxid), None)
        if card is None:
            raise HTTPException(status_code=404,
                                detail=f"No alert card for taxid {taxid}")
        return AlertSamplesResponse(
            epoch=snap.epoch, taxid=taxid,
            samples=[AlertSampleView.from_sample(s) for s in card.samples])


# Swagger UI and ReDoc load their scripts from a CDN, which an air-gapped
# machine cannot reach; the schema itself stays available.
_NO_CDN_DOCS = dict(docs_url=None, redoc_url=None,
                    openapi_url="/api/v1/openapi.json")


def create_api(backend_manager, session: ActiveSession, hub: StateHub,
               *, lifespan=None, frontend_dist: Optional[Path] = None
               ) -> FastAPI:
    app = FastAPI(title="Nanometa Live", version=nanometa_live.__version__,
                  lifespan=lifespan, **_NO_CDN_DOCS)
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
            header=HeaderStatusView.from_status(header_status(
                snap.status, session.effective_config(snap.status),
                include_last_update=False)),
            status=_lenient_run_status(snap.status))

    @router.get("/run/readiness", response_model=ReadinessResponse)
    def run_readiness() -> ReadinessResponse:
        """The readiness checklist the readiness service last computed.

        ``blocks_start`` is what the Start gate answers for it. A checklist
        that was never computed is passed to the gate as no state at all,
        so the gate's own "not checked" answer applies; the configuration
        is the active one, so an operator override is applied as the gate
        would apply it.
        """
        snap = hub.snapshot()
        readiness = snap.readiness
        blocks = readiness_blocks_start(
            readiness.state if readiness.checked else None,
            session.effective_config(snap.status))
        return ReadinessResponse.from_snapshot(snap.epoch, readiness, blocks)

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

    _add_alert_routes(router, hub)

    @router.get("/events", response_class=EventSourceResponse)
    async def events(request: Request):
        """Server-sent events: hello, changes, heartbeat.

        The change events are run.status, results.changed, samples.changed,
        verdict.changed and readiness.changed.

        Events published by a hub tick arrive in the order they were made;
        ``hello``, ``heartbeat`` and ``resync`` are made by a stream for its
        own client and their ids interleave with the hub's, so ids serve for
        de-duplication and logging only. Missed events are not replayed: a
        client that reconnects receives ``hello`` and should refetch what it
        shows.
        """
        # The server sets ``should_exit`` on the app it serves (api/server.py);
        # under a test client or another server there is none.
        should_stop = getattr(request.app.state, "should_exit", None)
        async for event in event_stream(hub, request.is_disconnected,
                                        should_stop=should_stop):
            yield ServerSentEvent(
                data=event.data, event=event.type, id=str(event.id))

    app.include_router(router)
    add_frontend_routes(app, frontend_dist)
    return app
