"""GET /organisms and GET /samples/{sample}/organisms.

Unlike the other routes these are computed when requested, in the request
thread, from the loader caches: nothing is added to a hub tick. A sample
name from the URL is used only after it is found in the hub's sample list,
and the folder that is read is the snapshot's own, so the epoch, the folder,
the sample list and the data of one response agree.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    OrganismFiltersView, OrganismsResponse, OrganismsViewModel)
from nanometa_live.api.session import ActiveSession
from nanometa_live.viewmodels.organisms import (
    OrganismsView, error_organisms_view, gather_organisms)

logger = logging.getLogger(__name__)

_logged_failures: set = set()


def organisms_response(*, epoch: int, results_dir: str,
                       view: OrganismsView) -> OrganismsResponse:
    """The response for ``view``, with the filter defaults and limits."""
    return OrganismsResponse(
        epoch=epoch, results_dir=results_dir,
        filters=OrganismFiltersView.current(),
        view=OrganismsViewModel.from_view(view))


def _log_failure(exc: Exception) -> None:
    """Warn once per distinct message; the traceback goes to DEBUG."""
    message = str(exc)
    if message not in _logged_failures:
        _logged_failures.add(message)
        logger.warning("Organisms response failed: %s", message)
    logger.debug("Organisms response failure", exc_info=True)


def add_organism_routes(router: APIRouter, hub: StateHub,
                        session: ActiveSession) -> None:
    def respond(snap, sample: Optional[str], has_output: bool
                ) -> OrganismsResponse:
        label = sample
        try:
            view = gather_organisms(
                config=session.effective_config(snap.status), sample=sample,
                main_dir=snap.results_dir, has_output=has_output)
            return organisms_response(
                epoch=snap.epoch, results_dir=snap.results_dir, view=view)
        except Exception as exc:  # a state the page can describe, not a 500
            _log_failure(exc)
            return organisms_response(
                epoch=snap.epoch, results_dir=snap.results_dir,
                view=error_organisms_view(label, str(exc)))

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
        entry = next((s for s in snap.samples if s.name == sample), None)
        if entry is None:
            raise HTTPException(
                status_code=404,
                detail=f'No sample named "{sample}" in the current results.')
        return respond(snap, entry.name, entry.has_output)
