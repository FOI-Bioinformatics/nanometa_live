"""The Reports page response.

Mirrors ``viewmodels.reports.ReportsView`` and ``viewmodels.assembly``
field for field; a pipeline report adds ``url``, the file route that serves
it (null when it was not produced).
"""

from dataclasses import asdict
from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.reports import ReportsView

#: The file route's prefix; a report's ``url`` is this and its key.
REPORT_FILES_PREFIX = "/api/v1/reports/files/"


class KpiView(BaseModel):
    """One tile: ``value`` the number (null: not stated), ``text`` what the
    tile shows; ``estimated`` marks a figure estimated from file size."""
    key: str
    label: str
    value: Optional[float]
    text: str
    estimated: bool


class PerfAlertView(BaseModel):
    level: str
    level_label: str
    message: str


class PerformanceViewModel(BaseModel):
    """The Live Performance card of a real-time run (see
    ``viewmodels.reports.PerformanceView``)."""
    kpis: List[KpiView]
    estimate_note: str
    batch_reads: List[Optional[int]]
    batch_reads_dropped: int
    first_batch: int
    batch_reads_window: str
    batch_reads_note: str
    batch_axis_label: str
    reads_axis_label: str
    alerts: List[PerfAlertView]
    alerts_hidden: int
    alerts_unreadable: int
    alerts_hidden_note: str


class TaxpastaRowView(BaseModel):
    taxid: int
    name: str
    total: int
    counts: List[int]


class TaxpastaViewModel(BaseModel):
    samples: List[str]
    taxa: List[TaxpastaRowView]
    summary: str


class ContigRowView(BaseModel):
    name: str
    length: int
    depth: Optional[float]
    depth_text: str
    circular: bool


class AssemblyBlockView(BaseModel):
    target: str
    sample: str
    taxid: Optional[int]
    kpis: List[KpiView]
    median_depth: Optional[float]
    depth_note: str
    low_depth_override: bool
    override_note: str
    contigs: List[ContigRowView]
    contigs_note: str


class DeclinedTargetView(BaseModel):
    target: str
    sample: str
    taxid: Optional[int]
    reason: str
    reason_label: str
    detail: str
    depth: Optional[float]
    required_depth: Optional[float]
    depth_percent: Optional[float]
    shortfall_bases: Optional[int]
    #: The bar's colour: short of the depth needed, or at it; null without a bar.
    depth_tone: Optional[Literal["caution", "neutral"]]


class UnrecognisedRecordView(BaseModel):
    target: str
    sample: str
    taxid: Optional[int]
    text: str


class AssemblyViewModel(BaseModel):
    """The assembly card (see ``viewmodels.assembly.AssemblyView``)."""
    state: str
    title: str
    message: str
    assemblies: List[AssemblyBlockView]
    declined: List[DeclinedTargetView]
    declined_title: str
    declined_message: str
    failed_tasks: List[str]
    failed_title: str
    failed_message: str
    unrecognised: List[UnrecognisedRecordView]
    unrecognised_title: str


class PipelineReportView(BaseModel):
    """One report of the fixed table. ``url`` serves it, null when it was
    not produced. ``content_stamp`` identifies the produced file's content
    (its modification time in ns, size and inode), null when it was not
    produced or could not be stat'ed; it moves when the file is rewritten,
    which the epoch does not follow for ``multiqc/``."""
    key: str
    label: str
    description: str
    produced: bool
    label_not_produced: str
    url: Optional[str]
    content_stamp: Optional[str]


class ReportsViewModel(BaseModel):
    performance: Optional[PerformanceViewModel]
    taxpasta: Optional[TaxpastaViewModel]
    assembly: AssemblyViewModel
    pipeline_reports: List[PipelineReportView]
    pipeline_reports_note: str
    multiqc_key: Optional[str]

    @classmethod
    def from_view(cls, v: ReportsView) -> "ReportsViewModel":
        data = asdict(v)
        for report in data["pipeline_reports"]:
            report["url"] = (REPORT_FILES_PREFIX + report["key"]
                             if report["produced"] else None)
        return cls.model_validate(data)


class ReportsResponse(BaseModel):
    """The Reports page of the hub snapshot's results folder, the folder
    the file route serves from. ``error`` is set, and ``view`` null, when
    the page could not be built."""
    epoch: int
    results_dir: str
    view: Optional[ReportsViewModel]
    error: Optional[str]
