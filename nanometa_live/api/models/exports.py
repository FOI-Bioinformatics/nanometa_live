"""Export responses (plan 4c): ``POST /exports``, ``GET /exports/defaults``,
``GET /exports/{export_id}``.

``ExportRequest`` documents the body of ``POST /exports``; the route reads
the body itself, so a body it cannot use is the refusal ``not_understood``,
never 422.
"""

from typing import Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.jobs import JobState, JobView

#: Why an export was not started.
ExportRefusalCode = Literal[
    "no_results", "folder_missing", "folder_relative", "folder_not_folder",
    "folder_not_writable", "folder_in_copied", "busy", "not_understood",
    "unexpected"]


class ExportRequest(BaseModel):
    """The body of ``POST /exports``."""
    #: The folder to write into, by its full path (``~`` is expanded). Each
    #: export writes a new subfolder ``nanometa_report_<stamp>`` of it.
    folder: str
    #: Copy the run's result folders into the export's ``raw/`` (capped by
    #: ``export_max_raw_bytes``).
    include_raw: bool = True


class ExportStarted(BaseModel):
    """202: the export's job was started."""
    #: The id of ``GET /exports/{export_id}/report.html``.
    export_id: str
    job: JobView
    #: The chosen folder (expanded); the job writes a new subfolder of it.
    folder: str


class ExportRefusal(BaseModel):
    """409: why no export was started."""
    code: ExportRefusalCode
    title: str
    detail: str


class ExportRunning(BaseModel):
    """The export whose job has not ended: a page that did not start it, or
    lost it (a reload), follows it with these ids."""
    export_id: str
    job_id: str
    #: The chosen folder (expanded); the job writes a new subfolder of it.
    folder: str


class ExportDefaults(BaseModel):
    """What the export dialog opens with."""
    #: ``<results>/reports``, or "" when no results folder is open.
    folder: str
    results_dir: str
    #: The export that is running (one at a time), or null.
    running: Optional[ExportRunning] = None


class ExportStatus(BaseModel):
    """One export as this machine reads it: the job's state, the subfolder
    it wrote and the full sentence, folder and reason included. The job's
    outcome (``GET /jobs/{id}``, readable by any page) names neither."""
    export_id: str
    state: JobState
    #: The subfolder holding ``report.html``; null until it is written.
    folder: Optional[str]
    #: Whether ``GET /exports/{export_id}/report.html`` can serve the file.
    report_available: bool
    sentence: str
