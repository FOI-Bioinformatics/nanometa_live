"""The Quality Control page: GET /qc, /samples/{sample}/qc, /qc/samples,
/qc/charts, /qc/export and /samples/{sample}/qc/export.

As for the Organisms and Dashboard routes, each response is computed when
requested, in the request thread, from the loader caches and the view
models' memos (the table and the charts once per results folder and
freshness epoch; the per-sample view has none): nothing is added to a hub
tick. A response reads one ``hub.snapshot()`` and hands the snapshot's
results folder, its ``data_changed_at`` and the inbox count of its status
(``inbox_files_from_status``) to the view, so its epoch, its folder, its
sample list and its data agree while the session switches folders. A sample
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
from nanometa_live.api.session import ActiveSession
from nanometa_live.viewmodels.qc import QcView, error_qc_view, gather_qc, qc_csv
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


def _message(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def _log_failure(what: str, exc: Exception) -> None:
    """Warn once per distinct message; the traceback goes to DEBUG."""
    message = f"{what}: {_message(exc)}"
    with _logged_lock:
        first = message not in _logged_failures
        if first:
            if len(_logged_failures) >= _LOGGED_FAILURES_MAX:
                _logged_failures.clear()
            _logged_failures.add(message)
    if first:
        logger.warning("%s response failed: %s", what, _message(exc))
    logger.debug("%s response failure", what, exc_info=True)


def qc_export_filename(sample: Optional[str]) -> str:
    """``qc_report_<sample>.csv``, ``qc_report_all_samples.csv`` for all
    samples. Only letters, digits, dot, underscore, hyphen and space of the
    name are kept (``safe_export_name``), as the name goes into a header."""
    part = safe_export_name(sample) if sample else ""
    return f"qc_report_{part or ALL_SAMPLES_FILE_PART}.csv"


def _view(snap, session: ActiveSession, sample: Optional[str],
          has_output: bool) -> QcView:
    """The view of ``sample`` (None: all samples) on the snapshot's folder;
    an unexpected failure is the error view."""
    try:
        return gather_qc(
            config=session.effective_config(snap.status),
            main_dir=snap.results_dir, sample=sample, has_output=has_output,
            data_changed_at=snap.data_changed_at,
            inbox_files=inbox_files_from_status(snap.status))
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure("QC", exc)
        return error_qc_view(sample, _message(exc))


def _csv_response(view: QcView, sample: Optional[str]) -> Response:
    return Response(content=qc_csv(view).encode("utf-8"),
                    media_type=_CSV_MEDIA, headers={
                        "Content-Disposition":
                            f'attachment; filename="{qc_export_filename(sample)}"'})


def _failed_table(exc: Exception) -> QcTable:
    return QcTable(state=TABLE_STATE_ERROR,
                   message=TABLE_ERROR_PREFIX + _message(exc), rows=())


def _failed_charts(exc: Exception) -> QcCharts:
    return QcCharts(state=CHARTS_STATE_ERROR,
                    message=CHARTS_ERROR_PREFIX + _message(exc),
                    source=SOURCE_NONE, caption="", bases_note=None,
                    points=(), bars=())


def add_qc_routes(router: APIRouter, hub: StateHub,
                  session: ActiveSession) -> None:
    def respond(snap, sample: Optional[str], has_output: bool) -> QcResponse:
        return QcResponse.from_view(snap.epoch, snap.results_dir,
                                    _view(snap, session, sample, has_output))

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
        snap = hub.snapshot()
        try:
            table = gather_qc_table(
                config=session.effective_config(snap.status),
                main_dir=snap.results_dir)
        except Exception as exc:  # the table can say it could not be built
            _log_failure("QC table", exc)
            table = _failed_table(exc)
        return QcTableResponse.from_view(snap.epoch, snap.results_dir, table)

    @router.get("/qc/charts", response_model=QcChartsResponse)
    def qc_charts() -> QcChartsResponse:
        """The four processing charts' series, covering all samples. Built
        once per (results folder, loader epoch)."""
        snap = hub.snapshot()
        try:
            charts = gather_qc_charts(
                config=session.effective_config(snap.status),
                main_dir=snap.results_dir)
        except Exception as exc:  # the charts can say they could not be built
            _log_failure("QC charts", exc)
            charts = _failed_charts(exc)
        return QcChartsResponse.from_view(snap.epoch, snap.results_dir,
                                          charts)

    csv_doc = {200: {"description": "The page's numbers as CSV",
                     "content": {"text/csv": {}}}}

    @router.get("/qc/export", response_class=Response, responses=csv_doc)
    def qc_export() -> Response:
        """The numbers of ``GET /qc`` as CSV, one row per measured technical
        line and card value, with the text the page shows beside each."""
        snap = hub.snapshot()
        return _csv_response(_view(snap, session, None, True), None)

    @router.get("/samples/{sample}/qc/export", response_class=Response,
                responses={**csv_doc, **_SAMPLE_404})
    def sample_qc_export(sample: str) -> Response:
        """The numbers of ``GET /samples/{sample}/qc`` as CSV."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return _csv_response(_view(snap, session, entry.name,
                                   entry.has_output), entry.name)
