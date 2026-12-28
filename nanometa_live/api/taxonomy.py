"""The Taxonomy page: GET /taxonomy and GET /samples/{sample}/taxonomy.

As for the Organisms and QC routes, each response is computed when
requested, in the request thread, from the loader caches and the view's
memo (``gather_taxonomy``): nothing is added to a hub tick. A response
reads one ``hub.snapshot()`` and hands the snapshot's results folder and
the number of samples in its list to the view, so its epoch, its folder,
its sample list and its figure agree while the configuration service switches folders. A
sample name from the URL is used only after it is found in the hub's sample
list (``_find_sample``), whose ``has_output`` the view takes.

The settings arrive as text. They are read from the query string as sent,
a repeated parameter as a list, and applied by
``normalise_taxonomy_settings``, which maps anything unknown or malformed
to its default; the response states the settings applied. An unexpected
failure, or a view the response model refuses, is the view's error state,
logged once per message, never a 500. A view in its error state was logged
by ``gather_taxonomy`` and is not logged again here.
"""

import logging
import threading
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import TaxonomyResponse
from nanometa_live.api.organisms import _find_sample
from nanometa_live.api.config_service import ConfigService
from nanometa_live.core.export.report_charts import find_local_plotly_js
from nanometa_live.viewmodels.taxonomy_export import (
    NO_LOCAL_PLOTLY, standalone_taxonomy_html, taxonomy_export_name)
from nanometa_live.viewmodels.taxonomy import (
    ALL_SAMPLES, ERROR_PREFIX, STATE_ERROR, TAXONOMY_PRESETS,
    TaxonomySettings, TaxonomyView, gather_taxonomy, min_reads_default,
    normalise_taxonomy_settings)

logger = logging.getLogger(__name__)

_logged_failures: set = set()
_logged_lock = threading.Lock()
#: Distinct messages remembered; the set is emptied when it grows past this.
_LOGGED_FAILURES_MAX = 64

_SAMPLE_404 = {404: {"description": "No such sample in the current results"}}
#: The query parameters that carry the settings.
SETTING_PARAMS = ("view", "preset", "levels", "domains", "min_reads",
                  "max_taxa", "color", "height")
#: The message of a view the response model refused.
SERIALISE_FAILED = "the view could not be serialised"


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
        logger.warning("Taxonomy response failed: %s", message)
    logger.debug("Taxonomy response failure", exc_info=True)


def raw_settings(request: Request) -> Dict[str, Any]:
    """The settings' parameters as sent: a text, or a list of texts when a
    parameter is repeated (which the normaliser treats as malformed for a
    single value). Parameters not sent are left out."""
    raw: Dict[str, Any] = {}
    for name in SETTING_PARAMS:
        values = request.query_params.getlist(name)
        if values:
            raw[name] = values[0] if len(values) == 1 else values
    return raw


def _error_view(sample: Optional[str], settings: TaxonomySettings,
                hint: str, message: str) -> TaxonomyView:
    return TaxonomyView(
        STATE_ERROR, ERROR_PREFIX + message,
        sample=ALL_SAMPLES if sample is None else sample, settings=settings,
        presets=TAXONOMY_PRESETS, min_reads_hint=hint)


def _build(snap, config_service: ConfigService, request: Request,
           sample: Optional[str], has_output: bool):
    """(view, settings, hint) for ``sample`` (None: all samples) on the
    snapshot's folder with the request's settings applied; a failure is
    the error view."""
    n_samples = len(snap.samples)
    aggregate = sample is None
    # The defaults, for a failure before the request's settings are applied.
    settings = normalise_taxonomy_settings(
        {}, config=None, n_samples=n_samples, aggregate=aggregate)
    hint = min_reads_default(None, n_samples, aggregate)[1]
    try:
        config = config_service.effective_config(snap.status)
        settings = normalise_taxonomy_settings(
            raw_settings(request), config=config, n_samples=n_samples,
            aggregate=aggregate)
        hint = min_reads_default(config, n_samples, aggregate)[1]
        view = gather_taxonomy(
            config=config, sample=sample, main_dir=snap.results_dir,
            settings=settings, has_output=has_output, n_samples=n_samples)
    except Exception as exc:  # a state the page can describe, not a 500
        _log_failure(exc)
        view = _error_view(sample, settings, hint, _message(exc))
    return view, settings, hint


def _respond(snap, config_service: ConfigService, request: Request,
             sample: Optional[str], has_output: bool) -> TaxonomyResponse:
    """The response for ``sample`` (None: all samples) on the snapshot's
    folder with the request's settings applied."""
    view, settings, hint = _build(snap, config_service, request, sample,
                                  has_output)
    try:
        return TaxonomyResponse.from_view(snap.epoch, snap.results_dir, view)
    except Exception as exc:  # a view the model refuses, not a 500
        _log_failure(exc)
        return TaxonomyResponse.from_view(
            snap.epoch, snap.results_dir,
            _error_view(sample, settings, hint, SERIALISE_FAILED))


def _export_404(sentence: str) -> HTTPException:
    """A refusal of the chart file, sent with nosniff as every answer of
    the export routes is (final review of plan 4c, S-M5)."""
    return HTTPException(404, sentence, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


def _export_sample(snap, sample: str):
    """``_find_sample`` with its 404 sent as ``_export_404``."""
    try:
        return _find_sample(snap, sample)
    except HTTPException as exc:
        raise _export_404(str(exc.detail)) from None


def _export_html(snap, config_service: ConfigService, request: Request,
                 sample: Optional[str], has_output: bool) -> Response:
    """The chart of the same view ``_respond`` answers, as an attachment.
    A view that draws no chart, or no local plotly.js, is a 404 with a
    sentence."""
    view, _settings, _hint = _build(snap, config_service, request, sample,
                                    has_output)
    if view.state != "ok" or view.figure is None:
        raise _export_404(view.message or view.empty_text
                          or "There is no chart to export.")
    plotly_js = find_local_plotly_js(False)
    if not plotly_js:
        raise _export_404(NO_LOCAL_PLOTLY)
    try:
        body = standalone_taxonomy_html(view, plotly_js=plotly_js)
    except Exception as exc:  # not a 500
        _log_failure(exc)
        raise _export_404("The chart file could not be made: see the log.")
    name = taxonomy_export_name(view, sample, datetime.now())
    return Response(content=body.encode("utf-8"),
                    media_type="text/html; charset=utf-8", headers={
                        "Content-Disposition":
                            f'attachment; filename="{name}"',
                        "X-Content-Type-Options": "nosniff",
                        "Cache-Control": "no-store"})


def _text(description: str):
    return Query(None, description=description)


async def _documented_settings(
    view: Optional[str] = _text("sankey or sunburst"),
    preset: Optional[str] = _text(
        "A preset of levels, or custom to take levels"),
    levels: Optional[str] = _text(
        "Under preset=custom: level codes, comma-separated or repeated"),
    domains: Optional[str] = _text(
        "Domains to draw, comma-separated or repeated; none means all"),
    min_reads: Optional[str] = _text("Minimum reads per taxon, at least 1"),
    max_taxa: Optional[str] = _text(
        "Taxa per level: 5, 10, 15, 20, 30, 50, or 0 for all"),
    color: Optional[str] = _text("lineage, viridis, tableau or dark"),
    height: Optional[str] = _text(
        "auto, 600, 800, 1000, 1200, 1500 or 2000"),
) -> None:
    """Documents the settings' query parameters, each optional text, so no
    value is refused with a 422. The values are read from the request
    (``raw_settings``), so that a repeated parameter reaches the normaliser
    as sent."""


def add_taxonomy_routes(router: APIRouter, hub: StateHub,
                        config_service: ConfigService) -> None:
    documented = [Depends(_documented_settings)]

    @router.get("/taxonomy", response_model=TaxonomyResponse,
                dependencies=documented)
    def taxonomy(request: Request) -> TaxonomyResponse:
        """The Taxonomy page for all samples together.

        The settings are applied as ``normalise_taxonomy_settings`` reads
        them: an unknown, malformed or repeated value takes its default,
        and ``view.settings`` states what was applied. A missing results
        folder, a sample without output and a failed load are states of
        ``view``, not HTTP errors.
        """
        return _respond(hub.snapshot(), config_service, request, None, True)

    @router.get("/samples/{sample}/taxonomy", response_model=TaxonomyResponse,
                responses=_SAMPLE_404, dependencies=documented)
    def sample_taxonomy(sample: str, request: Request) -> TaxonomyResponse:
        """The Taxonomy page for one sample of the current results, with
        the settings of ``GET /taxonomy``."""
        snap = hub.snapshot()
        entry = _find_sample(snap, sample)
        return _respond(snap, config_service, request, entry.name, entry.has_output)

    html_doc = {200: {"description": "The chart as a standalone HTML file",
                      "content": {"text/html": {}}},
                404: {"description": "No chart to export, or no local "
                                     "plotly.js"}}

    @router.get("/taxonomy/export.html", response_class=Response,
                responses=html_doc, dependencies=documented)
    def taxonomy_export(request: Request) -> Response:
        """The chart of ``GET /taxonomy`` for the same query, as one HTML
        file that opens offline."""
        return _export_html(hub.snapshot(), config_service, request, None,
                            True)

    @router.get("/samples/{sample}/taxonomy/export.html",
                response_class=Response, responses=html_doc,
                dependencies=documented)
    def sample_taxonomy_export(sample: str, request: Request) -> Response:
        """The chart of ``GET /samples/{sample}/taxonomy``, as one HTML
        file."""
        snap = hub.snapshot()
        entry = _export_sample(snap, sample)
        return _export_html(snap, config_service, request, entry.name,
                            entry.has_output)
