"""The Deployment page's read responses (plan 4f, Task 6): ``GET
/deployment``, ``GET /deployment/defaults`` and ``GET
/deployment/estimate``.

Every word and state is decided in ``viewmodels/deployment.py`` and
``viewmodels/deployment_texts.py``; these models carry it.
``DeploymentResponse`` is readable from another computer and holds no
server path; the defaults and the estimate are this machine's only.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.deployment import (
    DeploymentDefaults, DeploymentView, EstimateView, view_dict)

DeploymentState = Literal["ok", "error"]
DeploymentEngine = Literal["conda", "docker", "singularity"]


class DeploymentEngineView(BaseModel):
    """One containerization engine: whether its tool is found on this
    machine, its label, the platform sentence (``platform_lead`` is its
    first words, shown in bold) and whether the conda pre-warm and the
    image platform apply to it."""
    engine: DeploymentEngine
    label: str
    available: bool
    platform_lead: str
    platform_sentence: str
    pre_warm_applies: bool
    target_platform_applies: bool


class DeploymentTargetPlatformView(BaseModel):
    """One choice of the image platform (docker and singularity)."""
    value: str
    label: str


class DeploymentRunningView(BaseModel):
    """The export or import that holds the installation's preparation
    lock: who started it (``v2``, ``dash`` or ``cli``), what it is, and the
    busy sentence a second start is refused with."""
    holder: str
    what: str
    sentence: str


class DeploymentInterruptedView(BaseModel):
    """An import that stopped partway (its marker is present and no import
    holds the lock): the bundle's file name, the start time as recorded,
    who started it and the sentence with the remedy."""
    bundle: str
    started_at: str
    holder: str
    sentence: str


class DeploymentResponse(BaseModel):
    """The Deployment page before any action. ``import_refused`` is why an
    import is refused now (an analysis starting or running, an on-demand
    validation); ``export_during_run`` is stated while an analysis starts
    or runs. In the ``error`` state ``message`` names the exception's
    type and the lists are empty."""
    state: DeploymentState
    message: Optional[str]
    engines: List[DeploymentEngineView]
    target_platforms: List[DeploymentTargetPlatformView]
    running: Optional[DeploymentRunningView]
    interrupted: Optional[DeploymentInterruptedView]
    import_refused: Optional[str]
    export_during_run: Optional[str]
    offline: bool

    @classmethod
    def from_view(cls, view: DeploymentView) -> "DeploymentResponse":
        return cls.model_validate(view_dict(view))


class DeploymentDefaultsResponse(BaseModel):
    """Where an export starts: ``~/Downloads`` when it exists, else the home
    folder; the default file name; the configuration's Kraken2 database
    (empty when none). Paths of this machine."""
    folder: str
    filename: str
    kraken_db: str

    @classmethod
    def from_defaults(cls, defaults: DeploymentDefaults
                      ) -> "DeploymentDefaultsResponse":
        return cls.model_validate(view_dict(defaults))


class DeploymentEstimateResponse(BaseModel):
    """The estimated size of a bundle of this installation for the options
    asked for, before compression; ``bytes`` is None when it could not be
    estimated, and ``text`` then says why."""
    bytes: Optional[int]
    text: str

    @classmethod
    def from_estimate(cls, estimate: EstimateView
                      ) -> "DeploymentEstimateResponse":
        return cls.model_validate(view_dict(estimate))
