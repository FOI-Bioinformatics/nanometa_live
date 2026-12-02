"""The Reports page and its report files.

GET /reports and GET /reports/files/{key}.

Both read one ``hub.snapshot()`` and work on the snapshot's results folder
(the folder the configuration service resolved at the hub's last tick), so the listing and
the files of one moment describe one folder. A file is named only by a key
of ``reports_loader.REPORT_SPECS``; ``open_report_file`` refuses a key
outside it, a file whose real path leaves the folder and anything that is not
a regular file, and opens the file from the folder's own handle. It is
streamed from that handle (a trace beyond ``TRACE_CAP_BYTES`` is cut with a
stated last line) under ``REPORT_FILE_HEADERS``. Every refusal is a 404 with
a sentence, never a 500; a failure to build the page is the response's
``error``, logged once per message.
"""

import logging
import threading
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import ReportsResponse, ReportsViewModel
from nanometa_live.api.config_service import ConfigService
from nanometa_live.core.utils import reports_loader
from nanometa_live.viewmodels.reports import gather_reports

logger = logging.getLogger(__name__)

_logged_failures: set = set()
_logged_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

_FILE_RESPONSES = {
    200: {"description": "The report file, streamed",
          "content": {"text/html": {}, "text/plain": {}}},
    404: {"description": "No such report in the current results folder"},
}


def _message(exc: Exception) -> str:
    return str(exc) or type(exc).__name__


def _log_failure(exc: Exception) -> None:
    """Warn once per distinct message; the traceback goes to DEBUG."""
    message = _message(exc)
    with _logged_lock:
        first = message not in _logged_failures
        if first:
            if len(_logged_failures) >= _LOGGED_FAILURES_MAX:
                _logged_failures.clear()
            _logged_failures.add(message)
    if first:
        logger.warning("Reports response failed: %s", message)
    logger.debug("Reports response failure", exc_info=True)


class _ReportFileResponse(StreamingResponse):
    """Streams an open report and closes it however the response ends: a
    client that disconnects ends ``StreamingResponse`` with
    ``ClientDisconnect`` (ASGI 2.4) or a cancellation, past any background
    task, with the body generator left suspended."""

    def __init__(self, opened: reports_loader.OpenedReport,
                 headers: Optional[Dict[str, str]] = None):
        super().__init__(opened.chunks(), media_type=opened.media_type,
                         headers={**reports_loader.REPORT_FILE_HEADERS,
                                  **(headers or {})})
        self._opened = opened

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._opened.close()


def report_file_response(opened: reports_loader.OpenedReport,
                         headers: Optional[Dict[str, str]] = None
                         ) -> StreamingResponse:
    """The response that serves ``opened`` under ``REPORT_FILE_HEADERS``
    and ``headers`` (the consensus FASTA adds its attachment name)."""
    return _ReportFileResponse(opened, headers)


def add_reports_routes(router: APIRouter, hub: StateHub,
                       config_service: ConfigService) -> None:
    @router.get("/reports", response_model=ReportsResponse)
    def reports() -> ReportsResponse:
        """The Reports page of the current results folder.

        No results folder is a state of the view (no report produced); a
        failure to build it is ``error``, not an HTTP error.
        """
        snap = hub.snapshot()
        view, error = None, None
        try:
            view = ReportsViewModel.from_view(gather_reports(
                config=config_service.effective_config(snap.status),
                main_dir=snap.results_dir))
        except Exception as exc:  # a state the page can describe, not a 500
            _log_failure(exc)
            error = _message(exc)
        return ReportsResponse(epoch=snap.epoch, results_dir=snap.results_dir,
                               view=view, error=error)

    @router.get("/reports/files/{key:path}", response_class=StreamingResponse,
                responses=_FILE_RESPONSES)
    def report_file(key: str) -> StreamingResponse:
        """One pipeline report of the current results folder, by its key.

        The page runs sandboxed in a unique origin and makes no external
        request; a trace beyond 5 MiB is cut with a stated last line.
        """
        snap = hub.snapshot()
        try:
            opened = reports_loader.open_report_file(snap.results_dir, key)
        except Exception as exc:
            logger.debug("Opening report %r failed: %s", key, exc)
            opened = None
        if opened is None:
            raise HTTPException(
                status_code=404,
                detail=reports_loader.report_not_available(key),
                headers={"X-Content-Type-Options": "nosniff"})
        return report_file_response(opened)
