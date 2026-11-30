"""The Validation page: GET /validation, /samples/{sample}/validation, their
CSV exports, and the per-read detail of one BLAST result with its TSV export.

As for the other data pages, each response is computed when requested, in
the request thread, from the shared parser's caches and the view's memo
(``gather_validation``; the per-read parse has its own, ``gather_reads``):
nothing is added to a hub tick. A response reads one ``hub.snapshot()`` and
hands the snapshot's results folder to the view, so its epoch, its folder,
its sample list and its results agree while the session switches folders.
A sample name from the URL is used only after it is found in the hub's
sample list (``_find_sample``); validation has states of its own, so the
sample's ``has_output`` is not used.

The query arrives as text. ``view`` and ``batch`` are read as sent, a
repeated parameter as a list, and applied by ``normalise_validation_query``
and ``gather_validation`` (an unknown view is the cumulative one, an
unlisted batch the newest); ``offset`` by ``gather_reads`` (a negative or
non-numeric offset is 0). The view states what was applied. Nothing is
refused with a 422.

A per-read route names a result by its sample and its taxid, the
pipeline's taxid as the result carries it (the database taxid on a
flextaxd/GTDB build). The taxid is used only after it is found among that
sample's BLAST-class results in the view the route's ``view`` and ``batch``
select (as on the page); otherwise the answer is 404 with a sentence and no
file is opened. The page's response sends the BLAST-class rows only, and a
memoised view's response bytes are kept beside it (``memoised_payload``). An unexpected failure, or a view
the response model refuses, is the view's error state, logged once per
message, never a 500. A view in its error state was logged by the view
model and is not logged again here.
"""

import dataclasses
import logging
import re
import threading
from typing import Any, Dict, NamedTuple, Optional, Tuple

from fastapi import (
    APIRouter, Depends, HTTPException, Path, Query, Request, Response)

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    ValidationReadsResponse, ValidationResponse)
from nanometa_live.api.organisms import _find_sample, safe_export_name
from nanometa_live.api.session import ActiveSession
from nanometa_live.viewmodels.validation import (
    ALL_SAMPLES, ERROR_PREFIX, NO_BATCHES, REFERENCE_IDENTITY, SORT_OPTIONS,
    STATE_ERROR, STATUS_FILTERS, ValidationRow, ValidationView, method_summary,
    gather_validation, memoised_payload, normalise_validation_query,
    validation_csv)
from nanometa_live.viewmodels.validation_reads import (
    ERROR_PREFIX as READS_ERROR_PREFIX, HISTOGRAMS, PAGE_SIZE,
    NOT_IN_RUN_SO_FAR_MESSAGE, RUN_SO_FAR_NOTE, STATE_ERROR as
    READS_STATE_ERROR, STATE_NO_READS, Histogram, ReadsPage, ReadsView,
    coverage_row_for, gather_reads, not_in_run_so_far, reads_tsv, state_tsv)

logger = logging.getLogger(__name__)

_logged_failures: set = set()
_logged_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

_SAMPLE_404 = {404: {"description": "No such sample in the current results"}}
_RESULT_404 = {404: {"description": "No such sample in the current results, "
                                    "or no BLAST result of that taxid in it"}}
_CSV_MEDIA = "text/csv; charset=utf-8"
_JSON_MEDIA = "application/json"
_TSV_MEDIA = "text/tab-separated-values; charset=utf-8"
#: The query parameters of the page and of the per-read detail.
VIEW_PARAMS = ("view", "batch")
READS_PARAMS = ("offset",)
#: The file name's sample part when the export covers all samples.
ALL_SAMPLES_FILE_PART = "all_samples"
#: The file name's sample part for a sample whose name has no safe character.
SAMPLE_FILE_PART = "sample"
#: The message of a view the response model refused, or whose export could
#: not be written.
SERIALISE_FAILED = "the view could not be serialised"
#: A taxid in a URL: ASCII digits only, at most 18 of them.
_TAXID = re.compile(r"[0-9]{1,18}")


def _message(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def _log_failure(what: str, exc: Exception) -> None:
    """Warn once per distinct (``what``, message); the traceback goes to
    DEBUG."""
    key = f"{what}: {_message(exc)}"
    with _logged_lock:
        first = key not in _logged_failures
        if first:
            if len(_logged_failures) >= _LOGGED_FAILURES_MAX:
                _logged_failures.clear()
            _logged_failures.add(key)
    if first:
        logger.warning("%s response failed: %s", what, _message(exc))
    logger.debug("%s response failure", what, exc_info=True)


def _raw(request: Request, names: Tuple[str, ...]) -> Dict[str, Any]:
    """The parameters ``names`` as sent: a text, or a list of texts when a
    parameter is repeated (which the normalisers treat as malformed).
    Parameters not sent are left out."""
    raw: Dict[str, Any] = {}
    for name in names:
        values = request.query_params.getlist(name)
        if values:
            raw[name] = values[0] if len(values) == 1 else values
    return raw


def validation_export_filename(sample: Optional[str]) -> str:
    """``blast_validation_<sample>.csv``, ``..._all_samples.csv`` for all
    samples; only the safe characters of the name are kept
    (``safe_export_name``), and a name with none left gives ``sample``."""
    part = (ALL_SAMPLES_FILE_PART if not sample
            else safe_export_name(sample) or SAMPLE_FILE_PART)
    return f"blast_validation_{part}.csv"


def reads_export_filename(sample: str, taxid: int) -> str:
    """``<sample>_taxid<taxid>_per_read.tsv`` with the sample's safe
    characters only."""
    return (f"{safe_export_name(sample) or SAMPLE_FILE_PART}"
            f"_taxid{taxid}_per_read.tsv")


def _attachment(filename: str) -> Dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


def error_view(sample: Optional[str], message: str) -> ValidationView:
    """The error state of ``sample`` (None: all samples) with ``message``."""
    return ValidationView(
        STATE_ERROR, ERROR_PREFIX + message,
        sample=ALL_SAMPLES if sample is None else sample, scope_text="",
        criteria_text="", batch=NO_BATCHES, diagnosis=None, blast_state="none",
        blast_message=None, blast_title=None, rows=(),
        blast=method_summary(()), minimap2=method_summary(()),
        status_filters=STATUS_FILTERS, sort_options=SORT_OPTIONS,
        reference_identity=REFERENCE_IDENTITY)


def error_reads(message: str, offset: int = 0) -> ReadsView:
    """The per-read error state with ``message``, for a failure before a
    result was found."""
    return ReadsView(
        state=READS_STATE_ERROR, message=message, key="", species="",
        total_reads=0, confidence_level="", confidence_score=0.0,
        confidence_reasons=(),
        histograms=tuple(Histogram(title, x_label, (), ())
                         for _n, title, x_label in HISTOGRAMS),
        top_subjects=(), subjects_total=0, subjects_remainder=None,
        page=ReadsPage(offset, PAGE_SIZE, 0, ()), sampled_note=None)


def _view(snap, session: ActiveSession, sample: Optional[str],
          raw: Dict[str, Any]) -> ValidationView:
    """The view of ``sample`` (None: all samples) on the snapshot's folder
    with the query ``raw`` applied; an unexpected failure is the error
    view."""
    try:
        mode, batch = normalise_validation_query(raw)
        return gather_validation(
            config=session.effective_config(snap.status),
            backend_status=snap.status, sample=sample,
            main_dir=snap.results_dir, view_mode=mode, batch=batch)
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("Validation", exc)
        return error_view(sample, _message(exc))


def _json(snap, view: ValidationView) -> bytes:
    return ValidationResponse.from_view(
        snap.epoch, snap.results_dir, view).model_dump_json().encode("utf-8")


def _response(snap, sample: Optional[str], view: ValidationView) -> Response:
    """The response's JSON. For a view the memo holds, the bytes are built
    once and kept beside it (``memoised_payload``, tagged with the
    snapshot's epoch and folder), so a memo hit builds no response model
    (ruling T4-b). A view the model refuses is the error view with
    ``SERIALISE_FAILED``."""
    try:
        body = memoised_payload(view, (snap.epoch, snap.results_dir),
                                lambda: _json(snap, view))
    except Exception as exc:  # a view the model refuses, not a 500
        _log_failure("Validation", exc)
        body = _json(snap, error_view(sample, SERIALISE_FAILED))
    return Response(content=body, media_type=_JSON_MEDIA)


def _csv_response(view: ValidationView, sample: Optional[str]) -> Response:
    """The view's CSV; one that cannot be written gives the error view's."""
    try:
        text = validation_csv(view)
    except Exception as exc:
        _log_failure("Validation export", exc)
        text = validation_csv(error_view(sample, SERIALISE_FAILED))
    return Response(content=text.encode("utf-8"), media_type=_CSV_MEDIA,
                    headers=_attachment(validation_export_filename(sample)))


def _no_result(sample: str, taxid: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail=(f'No BLAST result for taxid "{taxid}" in sample "{sample}" '
                "in the current results."))


class _Target(NamedTuple):
    """What a per-read route reads. ``shown`` is the result in the view the
    query selects; ``row`` the run-so-far (cumulative) result of the same
    sample and organism, whose file, identity, breadth and read count the
    detail describes, with its coverage row ``coverage``; ``note`` the
    horizon note of the single-batch view; ``error`` a view's error message
    when no result could be looked up."""
    shown: Optional[ValidationRow]
    row: Optional[ValidationRow]
    coverage: Optional[ValidationRow]
    note: Optional[str]
    error: Optional[str]


def _blast_row(view: ValidationView, sample: str,
               taxid: int) -> Optional[ValidationRow]:
    return next((r for r in view.rows if r.method_class == "blast"
                 and r.sample_id == sample and r.taxid == taxid), None)


def _target(snap, session: ActiveSession, sample: str, taxid: str,
            raw: Dict[str, Any]) -> _Target:
    """The result of ``sample`` and ``taxid`` in the view the query ``raw``
    selects, as the page's; 404 when that view holds none (T4-d), and
    before any view is asked for when the taxid is not a number.

    The detail always describes the run so far (ruling T4-e): from the
    single-batch view it reads the cumulative view's result of the same
    sample and organism, which may not exist yet, and carries
    ``RUN_SO_FAR_NOTE``. A view in its error state gives no result."""
    if not _TAXID.fullmatch(taxid):
        raise _no_result(sample, taxid)
    view = _view(snap, session, sample, raw)
    if view.state == STATE_ERROR:
        return _Target(None, None, None, None, view.message)
    number = int(taxid)
    shown = _blast_row(view, sample, number)
    if shown is None:
        raise _no_result(sample, taxid)
    if view.batch.mode != "batch":
        return _Target(shown, shown, coverage_row_for(view.rows, shown),
                       None, None)
    cumulative = _view(snap, session, sample, {})
    if cumulative.state == STATE_ERROR:
        return _Target(shown, None, None, RUN_SO_FAR_NOTE, cumulative.message)
    row = _blast_row(cumulative, sample, number)
    coverage = None if row is None else coverage_row_for(cumulative.rows, row)
    return _Target(shown, row, coverage, RUN_SO_FAR_NOTE, None)


def _reads_response(snap, session: ActiveSession, sample: str, taxid: str,
                    raw: Dict[str, Any]) -> ValidationReadsResponse:
    offset = raw.get("offset")
    target = _target(snap, session, sample, taxid, raw)
    try:
        if target.error is not None:
            reads = error_reads(target.error)
        elif target.row is None:
            reads = not_in_run_so_far(target.shown, offset)
        else:
            reads = gather_reads(row=target.row, main_dir=snap.results_dir,
                                 offset=offset, breadth_from=target.coverage)
        reads = dataclasses.replace(reads, horizon_note=target.note)
    except Exception as exc:  # a state the detail can describe, not a 500
        _log_failure("Validation reads", exc)
        reads = error_reads(READS_ERROR_PREFIX + _message(exc))
    try:
        return ValidationReadsResponse.from_view(snap.epoch, snap.results_dir,
                                                 reads)
    except Exception as exc:  # a view the model refuses, not a 500
        _log_failure("Validation reads", exc)
        return ValidationReadsResponse.from_view(
            snap.epoch, snap.results_dir,
            error_reads(READS_ERROR_PREFIX + SERIALISE_FAILED))


def _reads_tsv_response(snap, session: ActiveSession, sample: str,
                        taxid: str, raw: Dict[str, Any]) -> Response:
    target = _target(snap, session, sample, taxid, raw)
    try:
        if target.error is not None:
            text = state_tsv(READS_STATE_ERROR, target.error)
        elif target.row is None:
            text = state_tsv(STATE_NO_READS, NOT_IN_RUN_SO_FAR_MESSAGE)
        else:
            text = reads_tsv(row=target.row, main_dir=snap.results_dir)
    except Exception as exc:
        _log_failure("Validation reads export", exc)
        text = state_tsv(READS_STATE_ERROR,
                         READS_ERROR_PREFIX + _message(exc))
    return Response(content=text.encode("utf-8"), media_type=_TSV_MEDIA,
                    headers=_attachment(reads_export_filename(sample,
                                                              int(taxid))))


def _text(description: str):
    return Query(None, description=description)


async def _documented_view(
    view: Optional[str] = _text("cumulative or batch; anything else is "
                                "cumulative"),
    batch: Optional[str] = _text("Under view=batch: a listed batch id; "
                                 "otherwise the newest batch"),
) -> None:
    """Documents the page's query parameters, each optional text, so no
    value is refused with a 422. The values are read from the request."""


async def _documented_offset(
    offset: Optional[str] = _text("The first row of the page of 50; a "
                                  "negative or non-numeric value is 0"),
) -> None:
    """Documents the per-read query parameter as optional text."""


def add_validation_routes(router: APIRouter, hub: StateHub,
                          session: ActiveSession) -> None:
    """The page, its CSV exports and the per-read detail."""
    _add_page_routes(router, hub, session)
    _add_reads_routes(router, hub, session)


def _add_page_routes(router: APIRouter, hub: StateHub,
                     session: ActiveSession) -> None:
    view_doc = [Depends(_documented_view)]
    csv_doc = {200: {"description": "The BLAST results as CSV",
                     "content": {"text/csv": {}}}}

    @router.get("/validation", response_model=ValidationResponse,
                dependencies=view_doc)
    def validation(request: Request) -> Response:
        """The Validation page for all samples together.

        ``view`` and ``batch`` are applied as ``gather_validation`` reads
        them, and ``view.batch`` states what was applied. A diagnosis (no
        results yet, validation disabled, a missing results folder) and a
        failed read are states of ``view``, not HTTP errors.
        """
        snap = hub.snapshot()
        return _response(snap, None, _view(snap, session, None,
                                           _raw(request, VIEW_PARAMS)))

    @router.get("/samples/{sample}/validation",
                response_model=ValidationResponse, responses=_SAMPLE_404,
                dependencies=view_doc)
    def sample_validation(sample: str,
                          request: Request) -> Response:
        """The Validation page for one sample of the current results, with
        the query of ``GET /validation``."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _response(snap, name, _view(snap, session, name,
                                           _raw(request, VIEW_PARAMS)))

    @router.get("/validation/export", response_class=Response,
                responses=csv_doc, dependencies=view_doc)
    def validation_export(request: Request) -> Response:
        """The BLAST results of ``GET /validation`` as CSV; a view without
        BLAST results states its state and message."""
        snap = hub.snapshot()
        return _csv_response(_view(snap, session, None,
                                   _raw(request, VIEW_PARAMS)), None)

    @router.get("/samples/{sample}/validation/export",
                response_class=Response,
                responses={**csv_doc, **_SAMPLE_404}, dependencies=view_doc)
    def sample_validation_export(sample: str, request: Request) -> Response:
        """The BLAST results of ``GET /samples/{sample}/validation`` as
        CSV."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _csv_response(_view(snap, session, name,
                                   _raw(request, VIEW_PARAMS)), name)



def _add_reads_routes(router: APIRouter, hub: StateHub,
                      session: ActiveSession) -> None:
    view_doc = [Depends(_documented_view)]
    offset_doc = [Depends(_documented_view), Depends(_documented_offset)]
    tsv_doc = {200: {"description": "Every read's best hit as TSV",
                     "content": {"text/tab-separated-values": {}}}}
    taxid_doc = ("The pipeline's taxid of the result (the database taxid "
                 "on a flextaxd/GTDB build)")

    @router.get("/samples/{sample}/validation/{taxid}/reads",
                response_model=ValidationReadsResponse, responses=_RESULT_404,
                dependencies=offset_doc)
    def validation_reads(
            sample: str, request: Request,
            taxid: str = Path(..., description=taxid_doc),
    ) -> ValidationReadsResponse:
        """The per-read detail of one BLAST result of the view that
        ``view`` and ``batch`` select (as on ``GET /validation``): the
        histograms, the confidence call, the reference subjects and the page
        of 50 reads from ``offset``. The reads are those of the result's
        cumulative BLAST file, as in Dash. A taxid that is not among the
        sample's BLAST results of that view, or is not a number, is 404."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _reads_response(snap, session, name, taxid,
                               _raw(request, VIEW_PARAMS + READS_PARAMS))

    @router.get("/samples/{sample}/validation/{taxid}/reads/export",
                response_class=Response,
                responses={**tsv_doc, **_RESULT_404}, dependencies=view_doc)
    def validation_reads_export(
            sample: str, request: Request,
            taxid: str = Path(..., description=taxid_doc),
    ) -> Response:
        """Every read's best hit of one BLAST result as TSV, not only the
        rows of the table; the result is looked up as on the per-read
        route."""
        snap = hub.snapshot()
        name = _find_sample(snap, sample).name
        return _reads_tsv_response(snap, session, name, taxid,
                                   _raw(request, VIEW_PARAMS))
