"""GET /organisms and GET /samples/{sample}/organisms.

Unlike the other routes these are computed when requested, in the request
thread, from the loader caches: nothing is added to a hub tick. A sample
name from the URL is used only after it is found in the hub's sample list,
and the folder that is read is the snapshot's own, so the epoch, the folder,
the sample list and the data of one response agree.
"""

import base64
import logging
import re
from typing import Any, List, Literal, Mapping, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, Response

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    OrganismFiltersView, OrganismsResponse, OrganismsViewModel)
from nanometa_live.api.config_service import ConfigService
from nanometa_live.app.tabs.main_tab_helpers import build_organism_export
from nanometa_live.viewmodels.organisms import (
    ALL_SAMPLES, OrganismsView, error_organisms_view, gather_organisms,
    NO_ROWS_TO_EXPORT, normalise_organism_filters, select_organism_rows)

logger = logging.getLogger(__name__)

_logged_failures: set = set()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

#: Characters kept in an export file name, and its length (before the suffix).
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._ \-]")
_NAME_MAX = 100
_EXPORT_MEDIA = {"text/csv": "text/csv; charset=utf-8",
                 "text/plain": "text/plain; charset=utf-8"}
_XLSX_MEDIA = ("application/vnd.openxmlformats-officedocument."
               "spreadsheetml.sheet")


def organisms_response(*, epoch: int, results_dir: str,
                       view: OrganismsView) -> OrganismsResponse:
    """The response for ``view``, with the filter defaults and limits."""
    return OrganismsResponse(
        epoch=epoch, results_dir=results_dir,
        filters=OrganismFiltersView.current(),
        view=OrganismsViewModel.from_view(view))


def _log_failure(exc: Exception) -> None:
    """Warn once per distinct message; the traceback goes to DEBUG."""
    message = str(exc) or type(exc).__name__
    if message not in _logged_failures:
        if len(_logged_failures) >= _LOGGED_FAILURES_MAX:
            _logged_failures.clear()
        _logged_failures.add(message)
        logger.warning("Organisms response failed: %s", message)
    logger.debug("Organisms response failure", exc_info=True)


def safe_export_name(raw: Optional[str]) -> str:
    """A file name base made only of letters, digits, dot, underscore, hyphen
    and space; empty (the helper then names the file) when nothing is left.

    The value comes from the URL, so everything else (separators, quotes,
    control characters, non-ASCII) is dropped, and leading or trailing dots
    and spaces are trimmed so a name cannot be ``..``.
    """
    kept = _UNSAFE_NAME.sub("", raw or "")[:_NAME_MAX]
    return kept.strip(" .")


def export_response(view: OrganismsView, rows: list, fmt: str,
                    filename: Optional[str]) -> Response:
    """The helper's download payload as a file response.

    The helper decides the file name and, for ``xlsx`` without openpyxl,
    falls back to CSV; the media type follows what it returned.
    """
    table = [{"name": r.name, "taxid": r.taxid, "rank": r.rank,
              "reads": r.reads, "abundance": round(r.abundance, 2)}
             for r in rows]
    payload = build_organism_export(
        table, fmt, safe_export_name(filename),
        total_reads=view.total_reads or None, sample=view.sample)
    if payload.get("base64"):
        body, media = base64.b64decode(payload["content"]), _XLSX_MEDIA
    else:
        body = payload["content"].encode("utf-8")
        media = _EXPORT_MEDIA.get(payload.get("type"), "text/plain; "
                                                      "charset=utf-8")
    return Response(content=body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{payload["filename"]}"'})


def _listed(snap, sample: str):
    """The sample of the hub's list named ``sample``, or None."""
    return next((s for s in snap.samples if s.name == sample), None)


def organism_of_request(taxid: str, sample: Any
                        ) -> Optional[Tuple[int, Optional[str]]]:
    """``(taxid, sample or None for all samples)`` as a write that acts on
    one organism of the page names them, or None when they cannot be read."""
    number = (int(taxid) if taxid.isascii() and taxid.isdigit()
              and len(taxid) <= 18 else 0)
    if not number or not (sample is None or isinstance(sample, str)):
        return None
    return number, None if sample in (None, "", ALL_SAMPLES) else sample


def organisms_in_view(snap, config: Mapping[str, Any], sample: Optional[str]
                      ) -> Optional[OrganismsView]:
    """The Organisms view that a write from the page of ``sample`` (None: all
    samples) acts on, or None for a sample that the hub does not list: the
    list is asked before any report is read."""
    has_output = True
    if sample is not None:
        entry = _listed(snap, sample)
        if entry is None:
            return None
        has_output = entry.has_output
    return gather_organisms(config=config, sample=sample,
                            main_dir=snap.results_dir, has_output=has_output)


def _find_sample(snap, sample: str):
    """The sample of the hub's list named ``sample``, else HTTP 404. Every
    route that takes a sample from the URL goes through here, before any
    loader."""
    entry = _listed(snap, sample)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f'No sample named "{sample}" in the current results.')
    return entry


def add_organism_routes(router: APIRouter, hub: StateHub,
                        config_service: ConfigService) -> None:
    def respond(snap, sample: Optional[str], has_output: bool
                ) -> OrganismsResponse:
        label = sample
        try:
            # All samples: the sequences analysed are the held verdict's
            # figure, which the Dashboard states (as Dash takes its status
            # cache), so the two pages agree near the depth floor.
            view = gather_organisms(
                config=config_service.effective_config(snap.status), sample=sample,
                main_dir=snap.results_dir, has_output=has_output,
                aggregate_total_reads=(snap.verdict_total_reads
                                       if sample is None else None))
            return organisms_response(
                epoch=snap.epoch, results_dir=snap.results_dir, view=view)
        except Exception as exc:  # a state the page can describe, not a 500
            _log_failure(exc)
            return organisms_response(
                epoch=snap.epoch, results_dir=snap.results_dir,
                view=error_organisms_view(
                    label, str(exc) or type(exc).__name__))

    @router.get("/organisms", response_model=OrganismsResponse)
    def organisms() -> OrganismsResponse:
        """The Organisms page for all samples together.

        A missing results folder, a sample without output and a failed load
        are states of ``view``, not HTTP errors.
        """
        return respond(hub.snapshot(), None, True)

    @router.get("/samples/{sample}/organisms",
                response_model=OrganismsResponse,
                responses={404: {"description": "No such sample in the "
                                                "current results"}})
    def sample_organisms(sample: str) -> OrganismsResponse:
        """The Organisms page for one sample of the current results."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return respond(snap, entry.name, entry.has_output)


def _export_responses(with_404: bool = False) -> dict:
    """The documented responses of an export route."""
    out = {
        200: {"description": "The organism table as a file",
              "content": {"text/plain": {}, "text/csv": {},
                          _XLSX_MEDIA: {}}},
        409: {"description": "Nothing to export: the view holds no rows, no "
                             "row passes the filters, or the read failed; "
                             "`detail` is the sentence"},
        422: {"description": "A parameter is invalid (format)"},
    }
    if with_404:
        out[404] = {"description": "No such sample in the current results"}
    return out


def add_export_routes(router: APIRouter, hub: StateHub,
                      config_service: ConfigService) -> None:
    def _export(snap, sample: Optional[str], has_output: bool, fmt: str,
                ranks: Optional[List[str]], min_abundance: Optional[str],
                top: Optional[str], filename: Optional[str]) -> Response:
        try:
            view = gather_organisms(
                config=config_service.effective_config(snap.status), sample=sample,
                main_dir=snap.results_dir, has_output=has_output)
            if view.state != "ok":
                raise HTTPException(status_code=409, detail=view.message)
            chosen = select_organism_rows(
                view.rows, *normalise_organism_filters(
                    ranks, min_abundance, top))
            if not chosen:  # not a failure: nothing to put in a file
                raise HTTPException(status_code=409, detail=NO_ROWS_TO_EXPORT)
            return export_response(view, chosen, fmt, filename)
        except HTTPException:
            raise
        except Exception as exc:  # no 500: the page can say it could not
            _log_failure(exc)
            raise HTTPException(status_code=409, detail=str(exc) or type(exc).__name__)

    @router.get("/organisms/export", response_class=Response,
                responses=_export_responses())
    def organisms_export(
            format: Literal["txt", "csv", "xlsx"],
            ranks: Optional[List[str]] = Query(None),
            min_abundance: Optional[str] = None, top: Optional[str] = None,
            filename: Optional[str] = None) -> Response:
        """The organism table of all samples as a text report, CSV or Excel
        file. The filters are the page's and go through the same rule."""
        return _export(hub.snapshot(), None, True, format, ranks,
                       min_abundance, top, filename)

    @router.get("/samples/{sample}/organisms/export",
                response_class=Response, responses=_export_responses(True))
    def sample_organisms_export(
            sample: str, format: Literal["txt", "csv", "xlsx"],
            ranks: Optional[List[str]] = Query(None),
            min_abundance: Optional[str] = None, top: Optional[str] = None,
            filename: Optional[str] = None) -> Response:
        """The organism table of one sample as a file (see ``/organisms/export``)."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return _export(snap, entry.name, entry.has_output, format, ranks,
                       min_abundance, top, filename)
