"""The Deployment page's read responses (plan 4f, Task 6): ``GET
/deployment``, ``GET /deployment/defaults`` and ``GET
/deployment/estimate``.

Every word and state is decided in ``viewmodels/deployment.py`` and
``viewmodels/deployment_texts.py``; these models carry it.
``DeploymentResponse`` is readable from another computer and holds no
server path; the defaults and the estimate are this machine's only.

The write routes (Task 7) answer ``DeploymentJobStarted`` or
``DeploymentRefusal``; ``DeploymentDetail`` is a job's details on this
machine.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.jobs import JobState, JobView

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


# -- the write routes (Task 7) ------------------------------------------------

DeploymentRefusalCode = Literal["busy", "running", "invalid", "exists",
                                "space", "not_saved"]
DeploymentJobKind = Literal["bundle_export", "bundle_verify", "bundle_import"]


class DeploymentRefusal(BaseModel):
    """409 from a Deployment write route: nothing was started.

    ``busy``: a deployment job of this server runs, or another preparation
    holds the installation's lock (``detail`` names where it was started
    and what runs); ``running``: an import while an analysis starts or runs
    or an on-demand validation runs; ``invalid``: a request that cannot be
    read, or a folder, file name, bundle or database that cannot be used;
    ``exists``: a file of the export's name is in the folder and
    ``replace`` was false; ``space``: an import's bundle needs more free
    space in the data folder than there is; ``not_saved``: the request
    could not be completed (an exception, by its type only). An export's
    free space and its engine's prerequisites are checked by its job (its
    details' ``refusal``), so that the request answers at once."""
    code: DeploymentRefusalCode
    title: str
    detail: str


class DeploymentJobStarted(BaseModel):
    """202 from ``POST /deployment/export``, ``/deployment/verify`` or
    ``/deployment/import``: the job was started; ``GET /jobs/{id}`` follows
    its progress and outcome sentence (no path), ``GET
    /deployment/jobs/{id}`` its details on this machine, and ``POST
    /jobs/{id}/cancel`` cancels it (an import only until its copy starts)."""
    job: JobView


class DeploymentConfirmItem(BaseModel):
    """A readiness warning an export waits for: confirm it by ``name`` in
    ``accept_warnings``."""
    name: str
    message: str


class DeploymentNote(BaseModel):
    """One sentence of the adoption of an imported bundle in this process,
    with its level."""
    sentence: str
    level: Literal["info", "warning", "danger"]


class DeploymentStageLink(BaseModel):
    """A Preparation stage an action item of an import points at (the
    stage's value, ``build_index`` or ``generate_mappings``, and its
    label): the bundled taxid mappings were built for another Kraken2
    database, and these stages rebuild them here."""
    stage: str
    label: str


class DeploymentDetail(BaseModel):
    """A deployment job's details, on this machine only (paths of this
    machine). ``path``: the bundle written (export) or read (verify,
    import); ``size_text``: the written bundle's size; ``warnings``: the
    export's, the verify's (without its blockers) or the import's;
    ``blockers``: the export's critical readiness problems ("name:
    message") or what would stop an import; ``action_items``: the setup an
    import left to do; ``needs_confirmation``: every readiness warning of
    an export that waits for a confirmation; ``notes``: the adoption's
    sentences; ``restart_note``: how to start on the imported
    configuration after a restart; ``stage_links``: the Preparation stages
    that rebuild the index and the mappings after an import whose bundled
    mappings were built for another Kraken2 database (empty otherwise);
    ``refusal``: why an export stopped before its readiness check (not
    enough free space at the folder or in the staging area, or the
    engine's prerequisites: a local pipeline checkout, a responding Docker
    daemon), or null."""
    kind: DeploymentJobKind
    state: JobState
    path: Optional[str]
    size_text: Optional[str]
    warnings: List[str]
    blockers: List[str]
    action_items: List[str]
    needs_confirmation: List[DeploymentConfirmItem]
    notes: List[DeploymentNote]
    restart_note: Optional[str]
    stage_links: List[DeploymentStageLink]
    refusal: Optional[str]
