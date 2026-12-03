"""Export responses (plan 4c): ``POST /exports``, ``GET /exports/defaults``.

``ExportRequest`` documents the body of ``POST /exports``; the route reads
the body itself, so a body it cannot use is the refusal ``not_understood``,
never 422.
"""

from typing import Literal

from pydantic import BaseModel

from nanometa_live.api.jobs import JobView

#: Why an export was not started.
ExportRefusalCode = Literal[
    "no_results", "folder_relative", "folder_not_folder",
    "folder_not_writable", "busy", "not_understood", "unexpected"]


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


class ExportDefaults(BaseModel):
    """What the export dialog opens with."""
    #: ``<results>/reports``, or "" when no results folder is open.
    folder: str
    results_dir: str
