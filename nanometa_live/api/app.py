"""FastAPI application, versioned under /api/v1."""

import datetime
import logging
import math
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import TypeAdapter, ValidationError

import nanometa_live
from nanometa_live.api.acknowledgements import (
    add_acknowledge_routes, panel_view, verdict_line)
from nanometa_live.api.configuration import add_configuration_routes
from nanometa_live.api.dashboard import (
    add_dashboard_routes, add_report_routes)
from nanometa_live.api.deployment import (
    add_deployment_routes, add_deployment_write_routes)
from nanometa_live.api.events import event_stream
from nanometa_live.api.frontend import add_frontend_routes
from nanometa_live.api.hub import StateHub
from nanometa_live.api.exports import add_export_job_routes
from nanometa_live.api.jobs import UNKNOWN_JOB, JobManager, kind_words
from nanometa_live.api.on_demand import add_on_demand_routes
from nanometa_live.api.organism_watch import add_organism_watch_routes
from nanometa_live.api.organisms import add_export_routes, add_organism_routes
from nanometa_live.api.preparation import (
    add_preparation_routes, add_preparation_write_routes)
from nanometa_live.api.qc import add_qc_routes
from nanometa_live.api.reports import add_reports_routes
from nanometa_live.api.run_control import RunControl, add_run_control_routes
from nanometa_live.api.taxonomy import add_taxonomy_routes
from nanometa_live.api.validation import add_validation_routes
from nanometa_live.api.validation_coverage import add_validation_coverage_routes
from nanometa_live.api.watchlist import add_watchlist_routes
from nanometa_live.api.watchlist_jobs import add_watchlist_job_routes
from nanometa_live.api.models import (
    AlertSamplesResponse,
    AlertSampleView,
    AlertsResponse,
    Health,
    RunStatus,
    HeaderStatusView,
    JobCancelRefusal,
    JobsResponse,
    JobView,
    ReadinessResponse,
    RunStatusResponse,
    SamplesResponse,
    ThroughputViewModel,
    VerdictResponse,
)
from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.write_guard import (
    DEFAULT_HOST, DEFAULT_PORT, WriteGuard, WriteRefused, require_write,
    write_refused_response)
from nanometa_live.app.utils import freshness
from nanometa_live.app.utils.start_gate import readiness_blocks_start
from nanometa_live.viewmodels.readiness import (
    ReadinessService, get_readiness_service)
from nanometa_live.viewmodels.run import header_status
from nanometa_live.viewmodels.sample_alerts import alert_count_and_tone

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
    bad = _malformed_status_keys(data)
    if not bad:
        return RunStatus.model_validate(data)
    if not _warned_malformed_status:
        _warned_malformed_status = True
        logger.warning(
            "Backend status has malformed field(s) %s; "
            "serving their defaults", sorted(map(str, bad)))
    return RunStatus.model_validate(
        {k: v for k, v in data.items() if k not in bad})


def _malformed_status_keys(data) -> set:
    """The keys of a JSON-safe status that the status model refuses."""
    try:
        RunStatus.model_validate(data)
    except ValidationError as exc:
        return {err["loc"][0] for err in exc.errors() if err["loc"]}
    return set()


#: Fields the header reads that the status model does not type, and the
#: types the header can read them as. A value of another type is left out
#: of the header's input, as the status model leaves out a malformed typed
#: field.
_HEADER_FIELD_TYPES = {
    "files_waiting": (int, float),
    "files_processed": (int, float),
    "failed_tasks": (list, tuple),
}

_warned_unbuildable_header = False


def _header_input(status: dict) -> dict:
    """The fields of a backend status the header can read.

    A field the status model refuses is left out, so the header uses its
    own default, and a typed field takes the model's value (``"false"`` is
    False for both). Fields the model does not type are checked against
    ``_HEADER_FIELD_TYPES``; the rest pass unchanged.
    """
    safe = _json_safe(status)
    bad = _malformed_status_keys(safe)
    typed = RunStatus.model_validate(
        {k: v for k, v in safe.items() if k not in bad})
    readable = {
        k: v for k, v in status.items()
        if k not in bad and not (k in _HEADER_FIELD_TYPES
                                 and not isinstance(v, _HEADER_FIELD_TYPES[k]))
    }
    for name in RunStatus.model_fields:
        if name in readable:
            readable[name] = getattr(typed, name)
    return readable


def _lenient_header(status, config) -> HeaderStatusView:
    """The header for a backend status; a malformed field never gives a 500.

    The header is built from the fields that could be read
    (``_header_input``). Should it still fail, the header for an unknown
    status is returned ("Unable to determine backend status") and the
    failure is logged once at warning level.
    """
    global _warned_unbuildable_header
    try:
        readable = _header_input(status) if isinstance(status, dict) else status
        return HeaderStatusView.from_status(header_status(
            readable, config, include_last_update=False))
    except Exception:
        if not _warned_unbuildable_header:
            _warned_unbuildable_header = True
            logger.warning("Could not build the header from the backend "
                           "status; serving the unknown-status header",
                           exc_info=True)
        return HeaderStatusView.from_status(header_status(
            None, config, include_last_update=False))


def _add_snapshot_routes(router: APIRouter, hub: StateHub) -> None:
    """GET /verdict and GET /samples, read from the hub's snapshot."""

    @router.get("/verdict", response_model=VerdictResponse)
    def verdict() -> VerdictResponse:
        snap = hub.snapshot()
        return VerdictResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            verdict=snap.verdict, acknowledgements=verdict_line(snap))

    @router.get("/samples", response_model=SamplesResponse)
    def samples() -> SamplesResponse:
        """The sample list with each sample's newest output time.

        ``last_data_at`` is merged here, not in the hub tick: the map is
        read through the freshness memo, keyed on the snapshot's epoch, so
        two requests in one epoch scan the folder once.
        """
        snap = hub.snapshot()
        names = [s.name for s in snap.samples]
        stamps = freshness.freshness_map_for_fingerprint(
            snap.results_dir, names, f"hub-epoch-{snap.epoch}")
        found = snap.alerts.by_sample

        def view(s):
            count, tone = alert_count_and_tone(found.get(s.name, ()))
            return s.model_copy(update={
                "last_data_at": stamps.get(s.name),
                "alert_count": count, "alert_tone": tone})
        return SamplesResponse(
            epoch=snap.epoch, server_time=time.time(),
            samples=[view(s) for s in snap.samples])


def _add_alert_routes(router: APIRouter, hub: StateHub) -> None:
    """GET /alerts and GET /alerts/{taxid}/samples."""

    @router.get("/alerts", response_model=AlertsResponse)
    def alerts() -> AlertsResponse:
        """The alert panel held beside the verdict, of the same epoch.

        A failure to build it is reported in ``panel.error``, not as an
        HTTP error. Each card's ``acknowledgement`` is read from the run's
        log when the response is made, so it can be newer than the epoch.
        """
        snap = hub.snapshot()
        return AlertsResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            panel=panel_view(snap))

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


def _offline(config_service: ConfigService) -> bool:
    """Whether the service's configuration has offline mode on; False when
    it cannot be read."""
    try:
        return bool(config_service.config().get("offline_mode"))
    except Exception:
        return False


def _add_run_routes(router: APIRouter, hub: StateHub,
                    config_service: ConfigService, control: RunControl) -> None:
    """GET /health, /run/status and /run/readiness."""

    @router.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=nanometa_live.__version__, api="v1")

    @router.get("/run/status", response_model=RunStatusResponse)
    def run_status() -> RunStatusResponse:
        snap = hub.snapshot()
        return RunStatusResponse(
            epoch=snap.epoch, run=snap.run,
            header=_lenient_header(snap.status,
                                   config_service.effective_config(snap.status)),
            status=_lenient_run_status(snap.status),
            throughput=ThroughputViewModel.from_view(snap.throughput),
            server_time=time.time(),
            controls=control.controls(snap),
            offline=_offline(config_service))

    @router.get("/run/readiness", response_model=ReadinessResponse)
    def run_readiness() -> ReadinessResponse:
        """The readiness checklist the readiness service last computed.

        ``blocks_start``: what the Start gate would answer for it (Dash's
        Start reads its tab's copy, up to one polling interval behind; see
        ReadinessResponse). Never computed: passed as no state, so the
        gate's "not checked" applies; the active configuration's override
        is applied as the gate would apply it.
        """
        snap = hub.snapshot()
        readiness = snap.readiness
        blocks = readiness_blocks_start(
            readiness.state if readiness.checked else None,
            config_service.effective_config(snap.status))
        return ReadinessResponse.from_snapshot(snap.epoch, readiness, blocks)


#: The refusals of ``POST /jobs/{id}/cancel`` (plan 4c).
NOT_CANCELLABLE = "The {kind} cannot be cancelled."
ALREADY_ENDED = "The {kind} has already ended; there is nothing to cancel."


def _add_job_routes(router: APIRouter, jobs: JobManager) -> None:
    """GET /jobs and GET /jobs/{job_id}, reads without the write guard;
    POST /jobs/{job_id}/cancel behind it."""

    @router.get("/jobs", response_model=JobsResponse)
    def job_list() -> JobsResponse:
        """The jobs of this process, newest first, at most 50.

        A job's record is kept for 10 minutes after it ends. The events
        ``job.progress`` and ``job.done`` announce a change of a job.
        """
        return JobsResponse(jobs=list(jobs.list()))

    @router.get("/jobs/{job_id}", response_model=JobView,
                responses={404: {"description": "No job with this id is held"}})
    def job(job_id: str) -> JobView:
        view = jobs.get(job_id)
        if view is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_JOB)
        return view

    @router.post(
        "/jobs/{job_id}/cancel", status_code=202, response_model=JobView,
        dependencies=[Depends(require_write)],
        responses={409: {"model": JobCancelRefusal,
                         "description": "The job cannot be cancelled"},
                   404: {"description": "No job with this id is held"},
                   403: {"model": WriteRefusalView,
                         "description": "Refused by the write guard"}})
    def job_cancel(job_id: str) -> JSONResponse:
        """Cancel a cancellable job (an export). A queued job never runs; a
        running one stops at its next progress step, removes what it wrote
        and ends ``cancelled``. The body is ignored."""
        view = jobs.get(job_id)
        if view is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_JOB)
        if jobs.cancel(job_id):
            return JSONResponse(_job_body(jobs.get(job_id) or view),
                                status_code=202)
        view = jobs.get(job_id) or view
        if not view.cancellable:
            refusal = JobCancelRefusal(
                code="not_cancellable",
                detail=(jobs.cancel_refusal(job_id)
                        or NOT_CANCELLABLE.format(kind=kind_words(view.kind))))
        else:
            refusal = JobCancelRefusal(
                code="ended", detail=ALREADY_ENDED.format(
                    kind=kind_words(view.kind)))
        return JSONResponse(refusal.model_dump(mode="json"), status_code=409)


def _job_body(view: JobView) -> dict:
    """``view`` as the job routes serve it."""
    return _JOB_ADAPTER.dump_python(view, mode="json")


_JOB_ADAPTER = TypeAdapter(JobView)


# Swagger UI and ReDoc load their scripts from a CDN, which an air-gapped
# machine cannot reach; the schema itself stays available.
_NO_CDN_DOCS = dict(docs_url=None, redoc_url=None,
                    openapi_url="/api/v1/openapi.json")


def _install_write_guard(app: FastAPI,
                         write_guard: Optional[WriteGuard]) -> WriteGuard:
    """Put the write guard on ``app.state``, where ``require_write`` reads
    it. Without one, a guard for the command line's default address and
    port is made (tests; the composed server passes its own)."""
    guard = write_guard or WriteGuard(DEFAULT_HOST, DEFAULT_PORT)
    app.state.write_guard = guard
    app.add_exception_handler(WriteRefused, write_refused_response)
    return guard


def create_api(backend_manager, config_service: ConfigService, hub: StateHub,
               *, lifespan=None, frontend_dist: Optional[Path] = None,
               write_guard: Optional[WriteGuard] = None,
               jobs: Optional[JobManager] = None,
               readiness: Optional[ReadinessService] = None) -> FastAPI:
    """The API. Without ``jobs``, a job manager publishing to ``hub`` is
    made (its threads start with the first job); the composed server
    passes its own and shuts it down in the lifespan. Without
    ``readiness``, the process's readiness service, which the hub and Dash
    read, gates a start."""
    jobs = jobs if jobs is not None else JobManager(hub)
    readiness = readiness if readiness is not None else get_readiness_service()
    control = RunControl(hub, config_service, backend_manager, readiness, jobs)
    app = FastAPI(title="Nanometa Live", version=nanometa_live.__version__,
                  lifespan=lifespan, **_NO_CDN_DOCS)
    app.state.backend_manager = backend_manager
    app.state.config_service = config_service
    app.state.hub = hub
    app.state.jobs = jobs
    guard = _install_write_guard(app, write_guard)

    router = APIRouter(prefix="/api/v1")

    _add_run_routes(router, hub, config_service, control)
    add_run_control_routes(router, control)
    _add_snapshot_routes(router, hub)
    _add_alert_routes(router, hub)
    add_acknowledge_routes(router, hub, backend_manager)
    _add_job_routes(router, jobs)
    add_export_job_routes(router, hub, config_service, jobs)
    add_watchlist_job_routes(router, config_service, jobs)
    add_preparation_write_routes(router, hub, config_service, jobs, readiness)
    add_deployment_write_routes(router, hub, config_service, jobs, readiness,
                                backend_manager)
    add_on_demand_routes(router, hub, config_service, jobs, readiness,
                         backend_manager)
    for add_page_routes in (
            add_organism_routes, add_organism_watch_routes,
            add_export_routes, add_dashboard_routes,
            add_report_routes, add_reports_routes, add_qc_routes,
            add_taxonomy_routes, add_validation_routes,
            add_validation_coverage_routes, add_configuration_routes,
            add_watchlist_routes, add_preparation_routes,
            add_deployment_routes):
        add_page_routes(router, hub, config_service)

    @router.get("/events", response_class=EventSourceResponse)
    async def events(request: Request):
        """Server-sent events: hello, changes, heartbeat.

        The change events are run.status, results.changed, config.changed,
        samples.changed, verdict.changed and readiness.changed. config.changed
        is published when the configuration or the watchlist changed,
        which can change what a page shows without changing the verdict; its
        data carries the configuration's ``version`` and the watchlist
        service's ``watchlist_version``.
        job.progress and job.done are published when a job's progress text or
        outcome changed (data ``{"job_id": ...}``); a client refetches the
        job from ``GET /jobs/{job_id}``. alerts.acknowledged is published
        when an alert was acknowledged (data ``{}``); no result changed.

        Events published by the hub (a tick's and a job's) arrive in the
        order they were made; ``hello``, ``heartbeat`` and ``resync`` are
        made by a stream for its own client and their ids interleave with
        the hub's, so ids serve for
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
    add_frontend_routes(app, frontend_dist, guard)
    return app
