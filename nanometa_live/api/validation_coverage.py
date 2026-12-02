"""The Validation page's Genome Coverage and Consensus routes (plan 3f):
GET /validation/coverage and /samples/{sample}/validation/coverage (the
section), their CSV exports, /samples/{sample}/validation/{taxid}/coverage
(one result's plots and statistics), /validation/consensus and
/samples/{sample}/validation/consensus, and the consensus FASTA.

They follow ``api/validation.py``: each response reads one
``hub.snapshot()`` and hands its results folder to the view; the page data
is computed in the request thread from the views' memos (the Validation
view's, the coverage detail's, the consensus view's), and nothing is added
to a hub tick. A sample name from the URL is used only after it is found in
the hub's sample list. A taxid is used only after it is found among that
sample's coverage-class results (minimap2 or both) of the view that
``view`` and ``batch`` select, or among its consensus results; otherwise
the answer is 404 with a sentence and no file is opened.

The query arrives as text and is normalised, never refused with a 422:
``view`` and ``batch`` as on the page, ``min_mapq`` (0 to 60, default 0)
and ``depth`` (1 to 1000, default 10) by ``normalise_coverage_query``; the
response states what was applied. An unexpected failure, or a view the
response model refuses, is the view's error state, logged once per
message, never a 500; its text names the exception's type only.

The FASTA is opened by ``validation_consensus.fasta_for`` (a regular file
inside ``validation/consensus/``, no link followed; V21) and streamed as
``text/plain`` with an attachment name; a FASTA that is not served is 404
with a sentence that does not describe the folder.
"""

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import StreamingResponse

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    ValidationConsensusResponse, ValidationCoverageDetailResponse,
    ValidationCoverageResponse)
from nanometa_live.api.organisms import _find_sample, safe_export_name
from nanometa_live.api.reports import report_file_response
from nanometa_live.api.config_service import ConfigService
from nanometa_live.api.validation import (
    SAMPLE_FILE_PART, SERIALISE_FAILED, VIEW_PARAMS, ALL_SAMPLES_FILE_PART,
    _TAXID, _attachment, _documented_view, _log_failure, _message, _raw, _view)
from nanometa_live.viewmodels.validation import (
    ERROR_PREFIX, STATE_ERROR, ValidationView, memoised_payload, normalise_validation_query)
from nanometa_live.viewmodels.validation_consensus import (
    ERROR_PREFIX as CONSENSUS_ERROR_PREFIX, ConsensusView, error_consensus,
    fasta_for, fasta_refused, gather_consensus)
from nanometa_live.viewmodels.validation_coverage import (
    CoverageSection, coverage_csv, coverage_section, error_section)
from nanometa_live.viewmodels.validation_coverage_detail import (
    ERROR_PREFIX as DETAIL_ERROR_PREFIX, CoverageDetail, error_detail,
    gather_coverage_detail, normalise_coverage_query)
from nanometa_live.viewmodels.validation_export import state_csv
from nanometa_live.viewmodels.validation_texts import coverage_rows

logger = logging.getLogger(__name__)

#: The coverage detail's own query parameters.
DETAIL_PARAMS = ("min_mapq", "depth")
_CSV_MEDIA = "text/csv; charset=utf-8"
_JSON_MEDIA = "application/json"
_NOSNIFF = {"X-Content-Type-Options": "nosniff"}
_SAMPLE_404 = {404: {"description": "No such sample in the current results"}}
_COVERAGE_404 = {404: {"description": "No such sample in the current results, "
                                      "or no coverage result of that taxid in it"}}
_FASTA_404 = {404: {"description": "No such sample, no consensus result of that "
                                   "taxid in it, or its FASTA is not served"}}
_TAXID_DOC = ("The pipeline's taxid of the result (the database taxid on a "
              "flextaxd/GTDB build)")


def coverage_export_filename(sample: Optional[str]) -> str:
    """``coverage_validation_<sample>.csv``, ``..._all_samples.csv`` for all
    samples; only the safe characters of the name are kept."""
    part = (ALL_SAMPLES_FILE_PART if not sample
            else safe_export_name(sample) or SAMPLE_FILE_PART)
    return f"coverage_validation_{part}.csv"


def consensus_fasta_filename(sample: str, taxid: int) -> str:
    """Dash's ``<sample>_taxid<taxid>_consensus.fasta`` with the sample's
    safe characters only."""
    return (f"{safe_export_name(sample) or SAMPLE_FILE_PART}"
            f"_taxid{taxid}_consensus.fasta")


def _not_found(what: str, sample: str, taxid: str) -> HTTPException:
    return HTTPException(
        status_code=404, headers=dict(_NOSNIFF),
        detail=(f'No {what} result for taxid "{taxid}" in sample "{sample}" '
                "in the current results."))


# --------------------------------------------------------------------------- #
# The section and its export
# --------------------------------------------------------------------------- #

def _section(view: ValidationView, config) -> CoverageSection:
    """The section of ``view``; a failure is the error section."""
    try:
        return coverage_section(view, config)
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("Validation coverage", exc)
        return error_section(ERROR_PREFIX + _message(exc))


def _section_response(snap, config_service: ConfigService, sample: Optional[str],
                      raw: Dict[str, Any]) -> Response:
    """The section's JSON. For a Validation view the memo holds, the bytes
    are built once and kept beside it (``memoised_payload``, tagged
    "coverage" with the snapshot's epoch and folder; the section depends on
    the view and on ``validation_method``, which the view's key holds): at
    129 x 24 a warm request took 29 ms without them. A failed build or a
    section the model refuses is not kept; it is the error section."""
    view = _view(snap, config_service, sample, raw)
    config = config_service.effective_config(snap.status)
    failure: Dict[str, str] = {}

    def build() -> bytes:
        try:
            section = coverage_section(view, config)
        except Exception as exc:
            failure["message"] = _message(exc)
            raise
        return _section_json(snap, view, section)

    try:
        return _json_response(memoised_payload(
            view, ("coverage", snap.epoch, snap.results_dir), build))
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("Validation coverage", exc)
        message = failure.get("message", SERIALISE_FAILED)
        return _json_response(_section_json(snap, view, error_section(
            ERROR_PREFIX + message)))


def _section_json(snap, view: ValidationView, section: CoverageSection) -> bytes:
    return ValidationCoverageResponse.from_view(
        snap.epoch, snap.results_dir, view, section).model_dump_json().encode("utf-8")


def _json_response(body: bytes) -> Response:
    return Response(content=body, media_type=_JSON_MEDIA)


def _csv_response(snap, config_service: ConfigService, sample: Optional[str],
                  raw: Dict[str, Any]) -> Response:
    view = _view(snap, config_service, sample, raw)
    try:
        text = coverage_csv(_section(view, config_service.effective_config(snap.status)), view)
    except Exception as exc:
        _log_failure("Validation coverage export", exc)
        text = state_csv(STATE_ERROR, ERROR_PREFIX + SERIALISE_FAILED)
    return Response(content=text.encode("utf-8"), media_type=_CSV_MEDIA,
                    headers=_attachment(coverage_export_filename(sample)))


# --------------------------------------------------------------------------- #
# The detail
# --------------------------------------------------------------------------- #

def _detail(snap, config_service: ConfigService, sample: str, taxid: str,
            raw: Dict[str, Any]) -> CoverageDetail:
    """The detail of ``sample`` and ``taxid`` among the coverage-class
    results of the view the query selects; 404 when that view holds none
    (and before any view is asked for when the taxid is not a number). A
    view in its error state gives the error detail."""
    if not _TAXID.fullmatch(taxid):
        raise _not_found("coverage", sample, taxid)
    min_mapq, depth = normalise_coverage_query(raw)
    view = _view(snap, config_service, sample, raw)
    if view.state == STATE_ERROR:
        return error_detail(sample_id=sample, message=view.message, min_mapq=min_mapq,
                            depth=depth)
    row = next((r for r in coverage_rows(view.rows)
                if r.sample_id == sample and r.taxid == int(taxid)), None)
    if row is None:
        raise _not_found("coverage", sample, taxid)
    batch = view.batch.batch if view.batch.mode == "batch" else None
    try:
        return gather_coverage_detail(row=row, main_dir=snap.results_dir,
                                      min_mapq=min_mapq, depth=depth, batch=batch)
    except Exception as exc:  # a state the detail can describe, not a 500
        _log_failure("Validation coverage detail", exc)
        return error_detail(sample_id=sample, message=DETAIL_ERROR_PREFIX + _message(exc),
                            min_mapq=min_mapq, depth=depth, key=row.key,
                            species=row.species)


def _detail_response(snap, detail: CoverageDetail) -> Response:
    try:
        body = ValidationCoverageDetailResponse.from_view(
            snap.epoch, snap.results_dir, detail).model_dump_json()
    except Exception as exc:  # a detail the model refuses, not a 500
        _log_failure("Validation coverage detail", exc)
        body = ValidationCoverageDetailResponse.from_view(
            snap.epoch, snap.results_dir, error_detail(
                sample_id=str(getattr(detail, "sample_id", "")),
                message=DETAIL_ERROR_PREFIX + SERIALISE_FAILED)).model_dump_json()
    return Response(content=body.encode("utf-8"), media_type=_JSON_MEDIA)


# --------------------------------------------------------------------------- #
# Consensus
# --------------------------------------------------------------------------- #

def _consensus(snap, config_service: ConfigService, sample: Optional[str],
               raw=None) -> ConsensusView:
    """The consensus view of ``sample``; ``raw`` the request's view and
    batch parameters (the view only adds the run-so-far sentence)."""
    try:
        view_mode, _batch = normalise_validation_query(raw or {})
        return gather_consensus(
            config=config_service.effective_config(snap.status), backend_status=snap.status,
            sample=sample, main_dir=snap.results_dir, view_mode=view_mode)
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("Validation consensus", exc)
        return error_consensus(sample, CONSENSUS_ERROR_PREFIX + _message(exc))


def _consensus_response(snap, sample: Optional[str], view: ConsensusView) -> Response:
    try:
        body = ValidationConsensusResponse.from_view(
            snap.epoch, snap.results_dir, view).model_dump_json()
    except Exception as exc:  # a view the model refuses, not a 500
        _log_failure("Validation consensus", exc)
        body = ValidationConsensusResponse.from_view(
            snap.epoch, snap.results_dir,
            error_consensus(sample, CONSENSUS_ERROR_PREFIX + SERIALISE_FAILED)
        ).model_dump_json()
    return Response(content=body.encode("utf-8"), media_type=_JSON_MEDIA)


def _fasta_response(snap, config_service: ConfigService, sample: str,
                    taxid: str) -> StreamingResponse:
    if not _TAXID.fullmatch(taxid):
        raise _not_found("consensus", sample, taxid)
    view = _consensus(snap, config_service, sample)
    row = next((r for r in view.rows
                if r.sample_id == sample and r.taxid == int(taxid)), None)
    if row is None:
        raise _not_found("consensus", sample, taxid)
    # The headers first: nothing between the open and the response can raise.
    headers = _attachment(consensus_fasta_filename(sample, row.taxid))
    try:
        opened = fasta_for(snap.results_dir, row)
    except Exception as exc:  # refused like any FASTA that is not served
        _log_failure("Validation consensus FASTA", exc)
        opened = None
    if opened is None:
        raise HTTPException(status_code=404, detail=fasta_refused(sample, row.taxid),
                            headers=dict(_NOSNIFF))
    return report_file_response(opened, headers)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

def _text(description: str):
    return Query(None, description=description)


async def _documented_detail(
    min_mapq: Optional[str] = _text("The confidence filter, 0 to 60; anything "
                                    "else is the nearest bound, or 0"),
    depth: Optional[str] = _text("The depth threshold, 1 to 1000; anything "
                                 "else is the nearest bound, or 10"),
) -> None:
    """Documents the detail's own query parameters as optional text."""


def add_validation_coverage_routes(router: APIRouter, hub: StateHub,
                                   config_service: ConfigService) -> None:
    """The coverage section, its CSV export and detail, and consensus."""
    _add_section_routes(router, hub, config_service)
    _add_detail_route(router, hub, config_service)
    _add_consensus_routes(router, hub, config_service)


def _add_section_routes(router: APIRouter, hub: StateHub,
                        config_service: ConfigService) -> None:
    view_doc = [Depends(_documented_view)]
    csv_doc = {200: {"description": "The coverage results as CSV",
                     "content": {"text/csv": {}}}}

    @router.get("/validation/coverage", response_model=ValidationCoverageResponse,
                dependencies=view_doc)
    def validation_coverage(request: Request) -> Response:
        """The Genome Coverage section for all samples together: the
        summary, the cards, the selector, and why there is no card.
        ``view`` and ``batch`` are applied as on ``GET /validation`` and
        stated in ``batch``."""
        snap = hub.snapshot()
        return _section_response(snap, config_service, None, _raw(request, VIEW_PARAMS))

    @router.get("/samples/{sample}/validation/coverage",
                response_model=ValidationCoverageResponse, responses=_SAMPLE_404,
                dependencies=view_doc)
    def sample_validation_coverage(sample: str, request: Request) -> Response:
        """The Genome Coverage section of one sample of the current results."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _section_response(snap, config_service, name, _raw(request, VIEW_PARAMS))

    @router.get("/validation/coverage/export", response_class=Response,
                responses=csv_doc, dependencies=view_doc)
    def validation_coverage_export(request: Request) -> Response:
        """The cards of ``GET /validation/coverage`` as CSV; a section
        without cards states its state and message."""
        snap = hub.snapshot()
        return _csv_response(snap, config_service, None, _raw(request, VIEW_PARAMS))

    @router.get("/samples/{sample}/validation/coverage/export",
                response_class=Response, responses={**csv_doc, **_SAMPLE_404},
                dependencies=view_doc)
    def sample_validation_coverage_export(sample: str, request: Request) -> Response:
        """The cards of ``GET /samples/{sample}/validation/coverage`` as CSV."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _csv_response(snap, config_service, name, _raw(request, VIEW_PARAMS))


def _add_detail_route(router: APIRouter, hub: StateHub,
                      config_service: ConfigService) -> None:
    @router.get("/samples/{sample}/validation/{taxid}/coverage",
                response_model=ValidationCoverageDetailResponse,
                responses=_COVERAGE_404,
                dependencies=[Depends(_documented_view), Depends(_documented_detail)])
    def validation_coverage_detail(
            sample: str, request: Request,
            taxid: str = Path(..., description=_TAXID_DOC),
    ) -> Response:
        """The plots and statistics of one coverage result of the view that
        ``view`` and ``batch`` select, under the confidence filter
        ``min_mapq`` and the depth threshold ``depth`` (both stated as
        applied). In the single-batch view the batch's PAF is read. A
        taxid that is not among the sample's coverage results of that
        view, or is not a number, is 404."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        raw = _raw(request, VIEW_PARAMS + DETAIL_PARAMS)
        return _detail_response(snap, _detail(snap, config_service, name, taxid, raw))


def _add_consensus_routes(router: APIRouter, hub: StateHub,
                          config_service: ConfigService) -> None:
    fasta_doc = {200: {"description": "The consensus sequence as FASTA",
                       "content": {"text/plain": {}}}, **_FASTA_404}

    @router.get("/validation/consensus", response_model=ValidationConsensusResponse,
                dependencies=[Depends(_documented_view)])
    def validation_consensus(request: Request) -> Response:
        """The Consensus section for all samples together: one row per
        (sample, taxid) with its statistics, the selector's sections and
        its default, and why there is no row (the Validation view's
        diagnosis, or a sentence of its own). The rows are the run so far
        in either view; the single-batch view adds a sentence saying so."""
        snap = hub.snapshot()
        return _consensus_response(
            snap, None, _consensus(snap, config_service, None, _raw(request, VIEW_PARAMS)))

    @router.get("/samples/{sample}/validation/consensus",
                response_model=ValidationConsensusResponse, responses=_SAMPLE_404,
                dependencies=[Depends(_documented_view)])
    def sample_validation_consensus(sample: str, request: Request) -> Response:
        """The Consensus section of one sample of the current results."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _consensus_response(
            snap, name, _consensus(snap, config_service, name, _raw(request, VIEW_PARAMS)))

    @router.get("/samples/{sample}/validation/{taxid}/consensus.fasta",
                response_class=StreamingResponse, responses=fasta_doc)
    def validation_consensus_fasta(
            sample: str, taxid: str = Path(..., description=_TAXID_DOC),
    ) -> StreamingResponse:
        """The consensus FASTA of one result, as an attachment named
        ``<sample>_taxid<taxid>_consensus.fasta``. Only a regular file
        inside ``validation/consensus/`` of the results folder is served,
        opened without following any link; anything else is 404."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _fasta_response(snap, config_service, name, taxid)
