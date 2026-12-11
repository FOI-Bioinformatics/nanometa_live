"""Run control responses (plan 4a): ``POST /run/start``, ``POST /run/stop``
and the ``controls`` field of ``GET /run/status``.

Every word is decided in ``viewmodels/run_control.py``; these models carry
it. A refusal's colour is its ``level``, a collision section's colour its
``level``; the browser maps neither from a code.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.jobs import JobView
from nanometa_live.viewmodels import run_control as rc

#: A refusal of the API that the start plan does not give: an unexpected
#: exception while deciding, named by its type only.
UNEXPECTED_CODE = "unexpected"

WriteRefusalCode = Literal["restart", "token", "origin", "host", "loopback",
                           "guard"]


class WriteRefusalView(BaseModel):
    """The write guard's 403 (``api/write_guard.py``): the sentence, the
    check that refused (``code``) and whether reloading the page can help
    (``reload``: a restart, or a page without the token)."""
    detail: str
    code: WriteRefusalCode
    reload: bool


RefusalCode = Literal[
    "no_config", "not_ready", "readiness_other_config", "visualization_only",
    "in_progress", "orphan", "no_folder", "resume_without_record",
    "input_differs", "not_running", "not_understood", "import_running",
    "validation_running", "unexpected"]
RefusalLevel = Literal["danger", "warning", "info"]
SectionLevel = Literal["danger", "warning"]


class RefusalView(BaseModel):
    """A Start, a collision decision or a Stop that was refused."""
    title: str
    message: str
    code: RefusalCode
    level: RefusalLevel

    @classmethod
    def from_view(cls, view: rc.RefusalView) -> "RefusalView":
        return cls(title=view.title, message=view.message, code=view.code,
                   level=view.level)


class CollisionSectionView(BaseModel):
    """One warning of the collision dialog: its colour, heading and sentence."""
    level: SectionLevel
    heading: str
    sentence: str


class CollisionView(BaseModel):
    """The results already in the run's folder, and the choices offered.

    ``key`` is sent back with the decision; a decision whose key no longer
    describes the folder is answered with the new description.
    """
    outdir: str
    found: List[str]
    has_metadata: bool
    input_match: Optional[bool]
    watchlist_match: Optional[bool]
    #: "<label>: <before> -> <after>" rows (with the arrow character),
    #: at most six and a "...and N more" row.
    settings_rows: List[str]
    sections: List[CollisionSectionView]
    #: What Continue does; null when Continue is not offered.
    resume_text: Optional[str]
    archive_text: str
    cancel_text: str
    can_continue: bool
    key: str
    #: Why the dialog is shown again: set when a decision is answered with
    #: this description because the folder or what the dialog stated
    #: changed; null on a first press.
    notice: Optional[str]

    @classmethod
    def from_view(cls, view: rc.CollisionView) -> "CollisionView":
        return cls(
            outdir=view.outdir, found=list(view.found),
            has_metadata=view.has_metadata, input_match=view.input_match,
            watchlist_match=view.watchlist_match,
            settings_rows=list(view.settings_rows),
            sections=[CollisionSectionView(level=level, heading=heading,
                                           sentence=sentence)
                      for level, heading, sentence in view.sections],
            resume_text=view.resume_text, archive_text=view.archive_text,
            cancel_text=view.cancel_text, can_continue=view.can_continue,
            key=view.key, notice=view.notice)


class RunStartRequest(BaseModel):
    """The body of ``POST /run/start``; documentation only.

    The route reads the body itself, so that a body this model would refuse
    is answered with the refusal ``not_understood``, never with 422.
    """
    decision: Optional[Literal["archive", "continue"]] = None
    #: The folder the collision dialog showed.
    outdir: Optional[str] = None
    #: The ``CollisionView.key`` the dialog showed.
    key: Optional[str] = None


class RunStartResponse(BaseModel):
    """The answer of ``POST /run/start``: ``job`` (202), ``collision`` or
    ``refusal`` (409), at most one set. A 202 whose ``job`` is null is a
    start that began although no job could be made to follow it; the run
    status reports it."""
    #: The epoch of the hub snapshot the decision read (0 when it could not
    #: be read).
    epoch: int
    #: The folder the run writes to (202) or the collision describes (409);
    #: null for a refusal.
    outdir: Optional[str]
    job: Optional[JobView]
    collision: Optional[CollisionView]
    refusal: Optional[RefusalView]


class RunStopResponse(BaseModel):
    """The answer of ``POST /run/stop``: ``job`` (202) or ``refusal`` (409).
    A 202 whose ``job`` is null is a stop that began although no job could
    be made to follow it; the run status reports it."""
    epoch: int
    job: Optional[JobView]
    refusal: Optional[RefusalView]


class StartControlView(BaseModel):
    available: bool
    label: str
    #: Why Start is not available; null when it is.
    reason: Optional[str]
    #: True when no event announces the end of ``reason`` (a bundle import or
    #: an on-demand validation, which can run in another process): read the
    #: status again after a while.
    recheck: bool


class StopControlView(BaseModel):
    available: bool
    label: str


class RunControlsView(BaseModel):
    """Whether Start and Stop are available, and why Start is not."""
    start: StartControlView
    stop: StopControlView

    @classmethod
    def from_controls(cls, controls) -> "RunControlsView":
        return cls(start=StartControlView(**controls["start"]),
                   stop=StopControlView(**controls["stop"]))

    @classmethod
    def unavailable(cls, reason: str) -> "RunControlsView":
        """Neither control, with ``reason`` as Start's reason."""
        return cls(start=StartControlView(available=False,
                                          label=rc.START_LABEL, reason=reason,
                                          recheck=False),
                   stop=StopControlView(available=False, label=rc.STOP_LABEL))
