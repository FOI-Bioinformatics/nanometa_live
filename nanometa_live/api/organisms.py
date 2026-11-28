"""GET /organisms and GET /samples/{sample}/organisms.

Unlike the other routes these are computed when requested, in the request
thread, from the loader caches: nothing is added to a hub tick. A sample
name from the URL is used only after it is found in the hub's sample list.
"""

from fastapi import APIRouter, HTTPException

from nanometa_live.api.hub import StateHub
from nanometa_live.api.models import (
    OrganismFiltersView, OrganismsResponse, OrganismsViewModel)
from nanometa_live.api.session import ActiveSession
from nanometa_live.viewmodels.organisms import gather_organisms


def add_organism_routes(router: APIRouter, hub: StateHub,
                        session: ActiveSession) -> None:
    def respond(snap, sample, has_output) -> OrganismsResponse:
        view = gather_organisms(
            config=session.effective_config(snap.status), sample=sample,
            has_output=has_output)
        return OrganismsResponse(
            epoch=snap.epoch, results_dir=snap.results_dir,
            filters=OrganismFiltersView.current(),
            view=OrganismsViewModel.from_view(view))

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
