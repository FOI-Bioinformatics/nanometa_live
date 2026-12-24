"""The Dashboard responses: tiles, sample table, general alerts and
the pathogen report."""

from dataclasses import asdict
from typing import List, Literal, Optional, get_args

from pydantic import BaseModel

from nanometa_live.api.models.acknowledgements import AckStateView, EntryRef
from nanometa_live.api.models.organisms import ReadSupport
from nanometa_live.viewmodels.dashboard import DashboardView
from nanometa_live.viewmodels.notices import NoticeList
from nanometa_live.viewmodels.pathogen_report import PathogenReport
from nanometa_live.viewmodels.pathogen_report_opening import OpenedFrom


DashboardState = Literal["ok", "no_results", "no_output", "not_measured",
                         "error"]
QualityLevel = Literal["excellent", "good", "fair", "poor", "pending",
                       "no_reads", "error"]


class QualityCardView(BaseModel):
    """The Sample Quality card: the results folder's mean read quality.
    ``mean_q`` is a number (null: not measured) and ``mean_q_text`` its
    text ("Q17.3", empty without a value); ``label`` the word shown."""
    level: QualityLevel
    label: str
    mean_q: Optional[float]
    mean_q_text: str


class DashboardViewModel(BaseModel):
    """The Dashboard's tiles of one sample or of all samples together. The
    two counts are null in every state but "ok" (not measured, never zero).
    ``quality``, ``waiting`` (the waiting banner's sentence, with
    ``waiting_until``, when it stops applying) and ``data_changed_at`` (when this server last saw the results change, not
    the age of the data) describe the results folder."""
    sample: str
    state: DashboardState
    title: str
    message: str
    sequences_analysed: Optional[int]
    organisms_found: Optional[int]
    quality: QualityCardView
    waiting: Optional[str]
    data_changed_at: Optional[float]
    #: When ``waiting`` stops applying (epoch seconds, server clock); null
    #: without a sentence or a known start.
    waiting_until: Optional[float]

    @classmethod
    def from_view(cls, v: DashboardView) -> "DashboardViewModel":
        return cls.model_validate(asdict(v))


class DashboardResponse(BaseModel):
    epoch: int
    results_dir: str
    view: DashboardViewModel


SampleStatus = Literal["processing", "no_reads", "complete", "needs_review",
                       "issue", "error"]
SampleGrade = Literal["pending", "no_reads", "good", "fair", "poor", "error"]


class SampleTableRowView(BaseModel):
    """One row of the sample table. Each number is sent beside the text
    the Dashboard shows for it; null means not measured (or, for the
    ``_text`` columns, a "--" text), never zero. ``grade`` is the table's
    "Sample Quality" column, from the share of unclassified reads."""
    sample: str
    display_name: str
    status: SampleStatus
    status_label: str
    grade: SampleGrade
    grade_label: str
    reads: Optional[int]
    bases: Optional[int]
    bases_text: str
    n50: Optional[int]
    n50_text: str
    species: Optional[int]
    match_rate: Optional[float]
    match_rate_text: str
    negative_control: bool
    has_output: bool
    #: The watched organisms of the run's alerts in this sample
    #: (``viewmodels/sample_alerts.py``): how many reach their alert
    #: threshold in this sample alone (null: not known), the words of the
    #: table's cell, the fuller list, and how it is coloured.
    alert_count: Optional[int]
    alert_text: str
    alert_detail: Optional[str]
    alert_tone: Literal["danger", "caution", "neutral"]


class SampleTableResponse(BaseModel):
    """The sample table: one row per sample of the hub's sample list, in
    its order. ``error`` is the reason the table could not be built (then
    ``rows`` is empty); a sample whose measures could not be read is its
    own Error row."""
    epoch: int
    results_dir: str
    rows: List[SampleTableRowView]
    error: Optional[str]


NoticeLevel = Literal["critical", "warning", "info", "success"]


class NoticeView(BaseModel):
    """One general alert. ``kind`` is the engine's category; ``at`` the
    time its list was computed (epoch seconds) and ``at_text`` that time as
    the Dashboard writes it."""
    kind: str
    level: NoticeLevel
    icon: str
    message: str
    at: float
    at_text: str
    resolved: bool
    subject: Optional[str]


class NoticeGroupView(BaseModel):
    """``hidden_count`` notices are left out of the pathogen group (at most
    the alert panel's 30 are listed) and ``hidden_text`` says so."""
    kind: str
    heading: str
    notices: List[NoticeView]
    hidden_count: int
    hidden_text: Optional[str]


class NoticesResponse(BaseModel):
    """The general alerts, grouped and ordered as the Dashboard lists them;
    each notice appears once. ``count`` is the number of notices (the
    count badge), ``level`` the most severe level among them (null with
    none). ``computed_at`` is when the list was computed (null: no list is
    computed for these results, as on the Dashboard); an answer from the
    once-per-epoch memo carries the time of that computation."""
    epoch: int
    results_dir: str
    computed_at: Optional[float]
    count: int
    level: Optional[NoticeLevel]
    groups: List[NoticeGroupView]

    @classmethod
    def from_list(cls, epoch: int, results_dir: str,
                  notices: NoticeList) -> "NoticesResponse":
        level = next((lv for lv in get_args(NoticeLevel)
                      if notices.counts.get(lv)), None)
        return cls(epoch=epoch, results_dir=results_dir,
                   computed_at=notices.computed_at,
                   count=notices.counts.get("total", 0), level=level,
                   groups=[asdict(g) for g in notices.groups])


ReportState = Literal["pathogen", "not_watched", "error"]


class ReferenceLinkView(BaseModel):
    label: str
    url: str


class ReportSampleView(BaseModel):
    name: str
    display_name: str
    reads: int
    negative_control: bool


class ReportValidationView(BaseModel):
    """The confirmatory validation badge's label and its detail line."""
    label: str
    detail: str


class ReportResultView(BaseModel):
    """The organism's result on the Validation page: its sample, its method
    and its row there (``result_key``), in the Genome Coverage section when
    ``method`` is ``minimap2``."""
    sample: str
    method: Literal["blast", "minimap2"]
    result_key: str


#: The dialog's colour, decided in ``viewmodels/pathogen_report.py``: alarm
#: (a watched entry at or above its alert threshold), warning (detected
#: below it), neutral (anything else).
ReportTone = Literal["alarm", "warning", "neutral"]


class PathogenReportView(BaseModel):
    """The Pathogen Report of one organism; ``reads`` are of the selected
    sample (null: no row), ``read_support`` a band of them, not an interval,
    and ``read_support_tooltip`` the explanation of the bands (the title of
    the dialog's Read support label); ``generated_at`` when it was built.
    From a watched card ``taxid`` is null and ``entry_key`` holds the card's
    key. ``result`` is the organism's result on the Validation page in the
    sample in view (all samples: the one ``validation`` states), null
    without one."""
    state: ReportState
    taxid: Optional[int]
    ncbi_taxid: Optional[int]
    shown_taxid: Optional[int]
    name: str
    common_name: str
    annotation: str
    category: str
    bsl: str
    threat_level: Optional[str]
    threat_label: str
    threat_meaning: str
    reads: Optional[int]
    abundance: Optional[float]
    abundance_text: str
    read_support: ReadSupport
    read_support_label: str
    taxid_validation_label: Optional[str]
    action: Optional[str]
    action_level: str
    tone: ReportTone
    notes: List[str]
    references: List[ReferenceLinkView]
    samples: List[ReportSampleView]
    samples_total_reads: int
    detected_in_text: Optional[str]
    across_samples_text: Optional[str]
    lineage_text: Optional[str]
    gtdb_lineage_text: Optional[str]
    validation: List[ReportValidationView]
    generated_at: float
    generated_at_text: str
    read_support_tooltip: str
    entry_key: Optional[int] = None
    result: Optional[ReportResultView] = None

    @classmethod
    def from_report(cls, r: PathogenReport) -> "PathogenReportView":
        return cls.model_validate(asdict(r))


class PathogenReportResponse(BaseModel):
    """A report and the control that opened it: "alert" (an alert card, by
    its taxid), "organism" (an Organisms row, by its report taxid) or
    "watched" (a watched card, by its entry key). ``sample`` is the sample
    the reads are of ("All Samples": the aggregate).

    ``entry`` is the watchlist entry the report is of (null for an organism
    on no watchlist and for a report that could not be built) and
    ``acknowledgement`` what its alert states of one, null when the entry is
    not among the hits that put the verdict in ACTION REQUIRED; a hit no card
    shows has both. ``alert_reads`` is set with it: the reads the alert
    counts, over all samples, which an acknowledgement made from the report
    names (``report.reads`` are those of ``sample``), and
    ``alert_reads_text`` is the sentence that states them."""
    epoch: int
    results_dir: str
    opened_from: OpenedFrom
    sample: str
    report: PathogenReportView
    entry: Optional[EntryRef]
    acknowledgement: Optional[AckStateView]
    alert_reads: Optional[int]
    alert_reads_text: Optional[str]
