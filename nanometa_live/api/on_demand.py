"""The on-demand validation's routes (plan 4g, Task 9).

``GET /validation/on-demand`` and ``GET /validation/on-demand/jobs/{id}`` are
readable from another computer, as the data pages: neither names a path.
``POST /organisms/{taxid}/validate`` takes the write guard and starts a job
(``api/on_demand_jobs.py``), answering 202 or a 409 refusal, never 422 or 500.
Computed in the request thread; nothing is added to the hub's tick.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.configuration import AsciiJSONResponse, read_body
from nanometa_live.api.jobs import JobManager
from nanometa_live.api.models.on_demand import (
    OnDemandJobStarted, OnDemandRefusal, OnDemandResult, OnDemandView)
from nanometa_live.api.models.run_control import WriteRefusalView
from nanometa_live.api.on_demand_jobs import OnDemandWrites
from nanometa_live.api.write_guard import require_write
from nanometa_live.viewmodels.on_demand import (
    NO_RESULT_HELD, gather_on_demand, unread_offer)
from nanometa_live.viewmodels.preparation import log_failure_once

#: The documented body; the route reads the body itself, so a body this
#: schema would refuse is answered ``invalid``, never 422.
_BODY = {"requestBody": {
    "required": True, "description": "{sample, method, entry_id}",
    "content": {"application/json": {"schema": {
        "type": "object", "required": ["method"], "properties": {
            "sample": {"type": "string", "nullable": True,
                       "description": "The sample in view; null or \"All "
                                      "Samples\" for all samples together. "
                                      "Every sample is validated; this one's "
                                      "result is stated"},
            "entry_id": {"type": "string", "nullable": True,
                         "description": "The watched card's entry_id; needed "
                                        "where several watched organisms "
                                        "are counted under the taxid"},
            "method": {"type": "string",
                       "enum": ["blast", "minimap2", "both"]}}}}}}}


def _json(model, status_code: int = 200) -> AsciiJSONResponse:
    return AsciiJSONResponse(model.model_dump(mode="json"),
                             status_code=status_code)


def add_on_demand_routes(router: APIRouter, hub, config_service: ConfigService,
                         jobs: JobManager, readiness, backend=None) -> None:
    writes = OnDemandWrites(hub, config_service, jobs, readiness, backend)

    @router.get("/validation/on-demand", response_model=OnDemandView)
    def on_demand_offer() -> AsciiJSONResponse:
        """Whether an organism can be validated now and why not, the methods
        on offer, and the validation that runs. What can change it is
        announced by ``run.status``, ``config.changed`` and ``job.done``, but
        what another process runs by no event: while ``recheck`` is true the
        page asks again."""
        try:
            snap = hub.snapshot()
            offer = gather_on_demand(writes.config_of(snap), snap.status,
                                     own=writes.active())
        except Exception as exc:  # a state the page can describe, not a 500
            log_failure_once("The on-demand validation could not be read", exc)
            offer = unread_offer(exc)
        return _json(OnDemandView.from_offer(offer))

    @router.post(
        "/organisms/{taxid}/validate", status_code=202,
        response_model=OnDemandJobStarted,
        dependencies=[Depends(require_write)], openapi_extra=_BODY,
        responses={409: {"model": OnDemandRefusal,
                         "description": "Nothing was started"},
                   403: {"model": WriteRefusalView,
                         "description": "Refused by the write guard"}})
    async def organism_validate(request: Request,
                                taxid: str) -> AsciiJSONResponse:
        """Validate one organism against its reference genome, in every
        sample of the current results, as a cancellable job of kind
        ``on_demand_validation``. ``taxid`` is the one its reads are counted
        under, and the Organisms page of ``sample`` must offer it
        (``can_validate``). ``entry_id`` names the watched card: two watched
        organisms can be counted under one taxid."""
        body = read_body(await request.body())
        code, model = await run_in_threadpool(writes.answer, taxid, body)
        return _json(model, code)

    @router.get("/validation/on-demand/jobs/{job_id}",
                response_model=OnDemandResult,
                responses={404: {"description": "No result is held for this "
                                                "job"}})
    def on_demand_result(job_id: str) -> AsciiJSONResponse:
        """What a finished validation said; the last 50 are held."""
        result = writes.result(job_id)
        if result is None:
            raise HTTPException(status_code=404, detail=NO_RESULT_HELD)
        return _json(result)
