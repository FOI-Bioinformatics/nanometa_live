"""The Dashboard beside the verdict and the alert panel, the general alerts
and the Pathogen Report.

GET /dashboard, /samples/{sample}/dashboard, /dashboard/samples,
/run/notices, /alerts/{taxid}/report, /organisms/{taxid}/report and
/watched/{entry_key}/report.

As for the Organisms routes, each response is computed when requested, in
the request thread, from the loader caches and the view models' memos:
nothing is added to a hub tick. A response reads one ``hub.snapshot()`` and
hands the snapshot's results folder to the view, so its epoch, its folder,
its sample list and its data agree while the configuration service switches folders. A
sample name from the URL is used only after it is found in the hub's sample
list (``_find_sample``), and a taxid or entry key only after the view it
belongs to shows it: the report view returns None otherwise, and the route
answers 404. The alert route's gate reads only the hub's alert panel and the
watchlist manager; the organism and watched routes read the sample's
Organisms view from the loader caches. An unexpected failure is the view's
error state, logged once per message, never a 500.
"""

import logging
import threading
from dataclasses import asdict
from typing import List, Optional

from fastapi import APIRouter, HTTPException

from nanometa_live.api.acknowledgements import report_fields
from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    DashboardResponse, DashboardViewModel, NoticesResponse,
    PathogenReportResponse, PathogenReportView, SampleTableResponse,
    SampleTableRowView)
from nanometa_live.api.organisms import _find_sample
from nanometa_live.api.config_service import ConfigService
from nanometa_live.viewmodels.dashboard import (
    error_dashboard_view, gather_dashboard, gather_sample_table,
    run_start_seconds)
from nanometa_live.viewmodels.notices import error_notices, gather_notices
from nanometa_live.viewmodels.organisms import ALL_SAMPLES, low_read_floor
from nanometa_live.viewmodels.pathogen_report import (
    NOT_SHOWN, error_report, gather_pathogen_report)
from nanometa_live.viewmodels.sample_alerts import sample_alerts_cell
from nanometa_live.viewmodels.samples import SampleInfo

logger = logging.getLogger(__name__)

_logged_failures: set = set()
_logged_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

_SAMPLE_404 = {404: {"description": "No such sample in the current results"}}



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


def _sample_infos(snap) -> List[SampleInfo]:
    return [SampleInfo(name=s.name, display_name=s.display_name,
                       has_output=s.has_output,
                       negative_control=s.negative_control,
                       unreadable_reports=s.unreadable_reports)
            for s in snap.samples]


def _table_rows(snap, rows, floor: int) -> List[SampleTableRowView]:
    """The memoised rows with each sample's alerts, which change with the
    watchlist and so are joined here and not in the memo."""
    unreadable = {s.name: s.unreadable_reports for s in snap.samples}
    out = []
    for r in rows:
        cell = sample_alerts_cell(
            r.sample, panel=snap.alerts, verdict_state=snap.verdict.state,
            reads=r.reads, unreadable_reports=unreadable.get(r.sample, 0),
            low_read_floor=floor)
        out.append(SampleTableRowView(
            **asdict(r), alert_count=cell.count, alert_text=cell.text,
            alert_detail=cell.detail, alert_tone=cell.tone))
    return out


def _available_samples(snap) -> List[str]:
    """The sample list as Dash's ``available-samples`` Store holds it."""
    return [ALL_SAMPLES] + [s.name for s in snap.samples]


def _report_sample(snap, sample: Optional[str]) -> Optional[str]:
    """The URL's ``sample`` found in the hub's list (404 otherwise); None,
    the aggregate, when the URL names none."""
    return None if sample is None else _find_sample(snap, sample).name


def add_dashboard_routes(router: APIRouter, hub: StateHub,
                         config_service: ConfigService) -> None:
    def respond(snap, sample: Optional[str],
                has_output: bool) -> DashboardResponse:
        try:
            view = gather_dashboard(
                config=config_service.effective_config(snap.status), sample=sample,
                main_dir=snap.results_dir,
                running=bool(snap.status.get("running")),
                run_started_at=run_start_seconds(snap.status),
                has_output=has_output,
                data_changed_at=snap.data_changed_at)
            model = DashboardViewModel.from_view(view)
        except Exception as exc:  # a state the page can describe, not a 500
            _log_failure("Dashboard", exc)
            model = DashboardViewModel.from_view(error_dashboard_view(
                sample, _message(exc), snap.data_changed_at))
        return DashboardResponse(epoch=snap.epoch,
                                 results_dir=snap.results_dir, view=model)

    @router.get("/dashboard", response_model=DashboardResponse)
    def dashboard() -> DashboardResponse:
        """The Dashboard's tiles for all samples together.

        A missing results folder, a sample without output and a failed load
        are states of ``view``, not HTTP errors.
        """
        return respond(hub.snapshot(), None, True)

    @router.get("/samples/{sample}/dashboard",
                response_model=DashboardResponse, responses=_SAMPLE_404)
    def sample_dashboard(sample: str) -> DashboardResponse:
        """The Dashboard's tiles for one sample of the current results."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return respond(snap, entry.name, entry.has_output)

    @router.get("/dashboard/samples", response_model=SampleTableResponse)
    def dashboard_samples() -> SampleTableResponse:
        """The sample table: one row per sample of the hub's list.

        Built once per (results folder, loader epoch, sample list)."""
        snap = hub.snapshot()
        try:
            config = config_service.effective_config(snap.status)
            rows = gather_sample_table(
                config=config,
                main_dir=snap.results_dir, samples=_sample_infos(snap))
            out = _table_rows(snap, rows, low_read_floor(config))
            error = None
        except Exception as exc:  # the table can say it could not be built
            _log_failure("Sample table", exc)
            out, error = [], _message(exc)
        return SampleTableResponse(epoch=snap.epoch,
                                   results_dir=snap.results_dir, rows=out,
                                   error=error)

    @router.get("/run/notices", response_model=NoticesResponse)
    def run_notices() -> NoticesResponse:
        """The general alerts, computed once per (results folder, epoch).

        A failed computation is one critical notice that says why.
        """
        snap = hub.snapshot()
        try:
            notices = gather_notices(
                config=config_service.effective_config(snap.status),
                main_dir=snap.results_dir, status=snap.status,
                available_samples=_available_samples(snap))
            return NoticesResponse.from_list(snap.epoch, snap.results_dir,
                                             notices)
        except Exception as exc:  # one notice that says why, not a 500
            _log_failure("Notices", exc)
            return NoticesResponse.from_list(snap.epoch, snap.results_dir,
                                             error_notices(exc))


def add_report_routes(router: APIRouter, hub: StateHub,
                      config_service: ConfigService) -> None:
    def report(key: int, sample: Optional[str],
               opened_from: str) -> PathogenReportResponse:
        snap = hub.snapshot()
        name = _report_sample(snap, sample)
        try:
            built = gather_pathogen_report(
                config=config_service.effective_config(snap.status),
                main_dir=snap.results_dir, taxid=key, sample=name,
                snapshot_alerts=snap.alerts, opened_from=opened_from)
            if built is None:
                raise HTTPException(
                    status_code=404,
                    detail=NOT_SHOWN[opened_from].format(key=key))
            view = PathogenReportView.from_report(built)
            ack = report_fields(snap, built.identity)
        except HTTPException:
            raise
        except Exception as exc:  # the dialog can say it could not be built
            _log_failure("Pathogen report", exc)
            # The watched route's number is an entry key, not a taxid.
            watched = opened_from == "watched"
            view = PathogenReportView.from_report(error_report(
                None if watched else key, _message(exc),
                entry_key=key if watched else None))
            ack = report_fields(snap, None)
        return PathogenReportResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            opened_from=opened_from, sample=name or ALL_SAMPLES,
            report=view, **ack)

    responses = {404: {"description": "No such sample in the current "
                                      "results, or the opening control "
                                      "shows nothing with this number"}}

    @router.get("/alerts/{taxid}/report",
                response_model=PathogenReportResponse, responses=responses)
    def alert_report(taxid: int,
                     sample: Optional[str] = None) -> PathogenReportResponse:
        """The Pathogen Report opened from an alert card: ``taxid`` is a
        card's ``report_key`` in the current panel, the only field a card is
        matched by. On a database whose taxids are NCBI's, a number no card
        carries may name a watched entry (its NCBI taxid, else its database
        taxid); elsewhere it is 404. ``sample`` (absent: all samples) is the
        sample whose reads the report states."""
        return report(taxid, sample, "alert")

    @router.get("/organisms/{taxid}/report",
                response_model=PathogenReportResponse, responses=responses)
    def organism_report(taxid: int, sample: Optional[str] = None
                        ) -> PathogenReportResponse:
        """The Pathogen Report opened from an Organisms row: ``taxid`` is a
        report row's (database) taxid shown in the sample's Organisms view,
        or the taxid a watched card shows."""
        return report(taxid, sample, "organism")

    @router.get("/watched/{entry_key}/report",
                response_model=PathogenReportResponse, responses=responses)
    def watched_report(entry_key: int, sample: Optional[str] = None
                       ) -> PathogenReportResponse:
        """The Pathogen Report opened from a watched card: ``entry_key`` is
        the card's ``entry_key`` in the sample's Organisms view."""
        return report(entry_key, sample, "watched")
