"""The Quality Control page: GET /qc, /samples/{sample}/qc, /qc/samples,
/qc/charts, /qc/export and /samples/{sample}/qc/export.

As for the Organisms and Dashboard routes, each response is computed when
requested, in the request thread, from the loader caches and the view
models' memos (the table and the charts once per results folder and
freshness epoch; the per-sample view has none): nothing is added to a hub
tick. A response reads one ``hub.snapshot()`` and hands the snapshot's
results folder, its ``data_changed_at`` and the inbox count of its status
(``inbox_files_from_status``) to the view, so its epoch, its folder, its
sample list and its data agree while the configuration service switches folders. A sample
name from the URL is used only after it is found in the hub's sample list
(``_find_sample``), whose ``has_output`` the view takes. An unexpected
failure is the view's error state, logged once per message, never a 500.
"""

import logging
import threading
from typing import Optional

from fastapi import APIRouter, Response

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    QcChartsResponse, QcResponse, QcTableResponse)
from nanometa_live.api.organisms import _find_sample, safe_export_name
from nanometa_live.api.config_service import ConfigService
from nanometa_live.viewmodels.qc import (
    STATE_ERROR as QC_STATE_ERROR, QcView, error_qc_view, gather_qc, qc_csv)
from nanometa_live.viewmodels.qc_charts import (
    ERROR_PREFIX as CHARTS_ERROR_PREFIX, SOURCE_NONE, STATE_ERROR as
    CHARTS_STATE_ERROR, QcCharts, gather_qc_charts)
from nanometa_live.viewmodels.qc_inputs import inbox_files_from_status
from nanometa_live.viewmodels.qc_table import (
    ERROR_PREFIX as TABLE_ERROR_PREFIX, STATE_ERROR as TABLE_STATE_ERROR,
    QcTable, gather_qc_table)

logger = logging.getLogger(__name__)

_logged_failures: set = set()
_logged_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

_SAMPLE_404 = {404: {"description": "No such sample in the current results"}}
_CSV_MEDIA = "text/csv; charset=utf-8"
#: The file name's sample part when the export covers all samples, or when
#: nothing of the sample's name is safe to put in a header.
ALL_SAMPLES_FILE_PART = "all_samples"
#: The file name's sample part for a sample whose name has no safe character.
SAMPLE_FILE_PART = "sample"
#: The message of a view, table or chart set the response model refused,
#: or whose CSV could not be written.
SERIALISE_FAILED = "the view could not be serialised"


def _message(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def _warn_once(what: str, message: str) -> None:
    """Warn once per distinct (``what``, ``message``)."""
    key = f"{what}: {message}"
    with _logged_lock:
        first = key not in _logged_failures
        if first:
            if len(_logged_failures) >= _LOGGED_FAILURES_MAX:
                _logged_failures.clear()
            _logged_failures.add(key)
    if first:
        logger.warning("%s response failed: %s", what, message)


def _log_failure(what: str, exc: Exception) -> None:
    """Warn once per distinct message; the traceback goes to DEBUG."""
    _warn_once(what, _message(exc))
    logger.debug("%s response failure", what, exc_info=True)


def _log_error_state(what: str, state: str, error_state: str,
                     message: str) -> None:
    """Warn once per message when a view model returned its error state.

    ``gather_qc``, ``gather_qc_table`` and ``gather_qc_charts`` catch a
    loader's failure themselves and log it at DEBUG only (a background or
    Dash caller may not want it), so the route is where the failure is
    reported (final review of plan 3c, item 1)."""
    if state == error_state:
        _warn_once(what, message)


def qc_export_filename(sample: Optional[str]) -> str:
    """``qc_report_<sample>.csv``, ``qc_report_all_samples.csv`` for all
    samples. Only letters, digits, dot, underscore, hyphen and space of the
    name are kept (``safe_export_name``), as the name goes into a header;
    a sample's name with none left gives ``qc_report_sample.csv``."""
    if not sample:
        return f"qc_report_{ALL_SAMPLES_FILE_PART}.csv"
    return f"qc_report_{safe_export_name(sample) or SAMPLE_FILE_PART}.csv"


def _view(snap, config_service: ConfigService, sample: Optional[str],
          has_output: bool) -> QcView:
    """The view of ``sample`` (None: all samples) on the snapshot's folder;
    an unexpected failure is the error view."""
    try:
        view = gather_qc(
            config=config_service.effective_config(snap.status),
            main_dir=snap.results_dir, sample=sample, has_output=has_output,
            data_changed_at=snap.data_changed_at,
            inbox_files=inbox_files_from_status(snap.status))
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("QC", exc)
        return error_qc_view(sample, _message(exc))
    _log_error_state("QC", view.state, QC_STATE_ERROR, view.message)
    return view


def _csv_response(view: QcView, sample: Optional[str]) -> Response:
    """The view's CSV; a view whose CSV cannot be written gives the error
    view's (its state and message), never a 500."""
    try:
        text = qc_csv(view)
    except Exception as exc:
        _log_failure("QC export", exc)
        text = qc_csv(error_qc_view(sample, SERIALISE_FAILED))
    return Response(content=text.encode("utf-8"),
                    media_type=_CSV_MEDIA, headers={
                        "Content-Disposition":
                            f'attachment; filename="{qc_export_filename(sample)}"'})


def _failed_table(message: str) -> QcTable:
    return QcTable(state=TABLE_STATE_ERROR,
                   message=TABLE_ERROR_PREFIX + message, rows=())


def _failed_charts(message: str) -> QcCharts:
    return QcCharts(state=CHARTS_STATE_ERROR,
                    message=CHARTS_ERROR_PREFIX + message,
                    source=SOURCE_NONE, caption="", bases_note=None,
                    points=(), bars=())


def _qc_response(snap, sample: Optional[str], view: QcView) -> QcResponse:
    """The response for ``view``, the view of ``sample`` (None: all
    samples); one the model refuses is the error view with
    ``SERIALISE_FAILED``."""
    try:
        return QcResponse.from_view(snap.epoch, snap.results_dir, view)
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("QC", exc)
        return QcResponse.from_view(
            snap.epoch, snap.results_dir,
            error_qc_view(sample, SERIALISE_FAILED))


def _table_response(snap, config_service: ConfigService) -> QcTableResponse:
    """The table of the snapshot's folder; a failed build, or a table the
    model refuses, is the table's error state."""
    try:
        table = gather_qc_table(
            config=config_service.effective_config(snap.status),
            main_dir=snap.results_dir)
    except Exception as exc:  # the table can say it could not be built
        _log_failure("QC table", exc)
        table = _failed_table(_message(exc))
    else:
        _log_error_state("QC table", table.state, TABLE_STATE_ERROR,
                         table.message)
    try:
        return QcTableResponse.from_view(snap.epoch, snap.results_dir, table)
    except Exception as exc:  # a table the model refuses, not a 500
        _log_failure("QC table", exc)
        return QcTableResponse.from_view(
            snap.epoch, snap.results_dir, _failed_table(SERIALISE_FAILED))


def _charts_response(snap, config_service: ConfigService) -> QcChartsResponse:
    """The charts of the snapshot's folder; a failed build, or a chart set
    the model refuses, is the charts' error state."""
    try:
        charts = gather_qc_charts(
            config=config_service.effective_config(snap.status),
            main_dir=snap.results_dir)
    except Exception as exc:  # the charts can say they could not be built
        _log_failure("QC charts", exc)
        charts = _failed_charts(_message(exc))
    else:
        _log_error_state("QC charts", charts.state, CHARTS_STATE_ERROR,
                         charts.message)
    try:
        return QcChartsResponse.from_view(snap.epoch, snap.results_dir,
                                          charts)
    except Exception as exc:  # a chart set the model refuses, not a 500
        _log_failure("QC charts", exc)
        return QcChartsResponse.from_view(
            snap.epoch, snap.results_dir, _failed_charts(SERIALISE_FAILED))


def add_qc_routes(router: APIRouter, hub: StateHub,
                  config_service: ConfigService) -> None:
    def respond(snap, sample: Optional[str], has_output: bool) -> QcResponse:
        return _qc_response(snap, sample,
                            _view(snap, config_service, sample, has_output))

    @router.get("/qc", response_model=QcResponse)
    def qc() -> QcResponse:
        """The Quality Control page for all samples together.

        A missing results folder, a sample without output and a failed load
        are states of ``view``, not HTTP errors.
        """
        return respond(hub.snapshot(), None, True)

    @router.get("/samples/{sample}/qc", response_model=QcResponse,
                responses=_SAMPLE_404)
    def sample_qc(sample: str) -> QcResponse:
        """The Quality Control page for one sample of the current results."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return respond(snap, entry.name, entry.has_output)

    @router.get("/qc/samples", response_model=QcTableResponse)
    def qc_samples() -> QcTableResponse:
        """The Sample Breakdown table: one row per sample, whatever sample
        is selected. Built once per (results folder, loader epoch)."""
        return _table_response(hub.snapshot(), config_service)

    @router.get("/qc/charts", response_model=QcChartsResponse)
    def qc_charts() -> QcChartsResponse:
        """The four processing charts' series, covering all samples. Built
        once per (results folder, loader epoch)."""
        return _charts_response(hub.snapshot(), config_service)

    csv_doc = {200: {"description": "The page's numbers as CSV",
                     "content": {"text/csv": {}}}}

    @router.get("/qc/export", response_class=Response, responses=csv_doc)
    def qc_export() -> Response:
        """The numbers of ``GET /qc`` as CSV, one row per measured technical
        line and card value, with the text the page shows beside each."""
        snap = hub.snapshot()
        return _csv_response(_view(snap, config_service, None, True), None)

    @router.get("/samples/{sample}/qc/export", response_class=Response,
                responses={**csv_doc, **_SAMPLE_404})
    def sample_qc_export(sample: str) -> Response:
        """The numbers of ``GET /samples/{sample}/qc`` as CSV."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return _csv_response(_view(snap, config_service, entry.name,
                                   entry.has_output), entry.name)
