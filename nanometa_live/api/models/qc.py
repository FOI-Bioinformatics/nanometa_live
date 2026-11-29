"""The Quality Control page responses.

Mirror ``viewmodels.qc.QcView``, ``viewmodels.qc_table.QcTable`` and
``viewmodels.qc_charts.QcCharts`` field for field; each nested model
mirrors one dataclass of those modules or of ``viewmodels.qc_cards``. A
number that was not measured is null, never 0; a decimal quantity travels
beside its text.
"""

from dataclasses import asdict
from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.qc import QcView
from nanometa_live.viewmodels.qc_charts import QcCharts
from nanometa_live.viewmodels.qc_table import QcTable


QcState = Literal["ok", "no_results", "no_output", "not_measured", "error"]
QcLevel = Literal["good", "fair", "poor", "not_measured"]
QcCardSource = Literal["fastp", "seqkit"]
QcGuidanceTone = Literal["none", "good", "review", "action"]
QcTableState = Literal["ok", "no_results", "empty", "error"]
QcTableStatus = Literal["complete", "review", "issue", "no_data"]
QcChartsState = Literal["ok", "no_results", "empty", "error"]
QcChartsSource = Literal["fastp", "seqkit", "kraken2", "none"]


class QcBandedView(BaseModel):
    """A measured value with its band: ``value`` null when not measured
    (``text`` is then the not-measured mark), ``level`` and its word
    ``label``."""
    value: Optional[float]
    text: str
    level: QcLevel
    label: str


class QcReadSetNoteView(BaseModel):
    """The reads a SeqKit-fed card describes; ``mismatch`` the sentence
    stating that Kraken2 counted another set, null when the two agree or
    one count is absent."""
    caption: str
    mismatch: Optional[str]


class QcBaseQualityView(BaseModel):
    """The Base Quality card. ``curve`` holds at most 150 mean qualities
    per position, empty unless the source is fastp."""
    source: QcCardSource
    q20: QcBandedView
    q30: QcBandedView
    accent: QcLevel
    total_bases: int
    total_bases_text: str
    total_bases_detail: str
    curve: List[float]
    curve_note: Optional[str]
    read_set: Optional[QcReadSetNoteView]


class QcReadStatisticsView(BaseModel):
    """The Read Statistics card. ``length_change_pct`` (with its text) is
    the signed change of the mean length against fastp's raw mean, null
    when there is none or it is at most 1 bp."""
    source: QcCardSource
    mean_length: float
    mean_length_text: str
    mean_length_detail: str
    length_change_pct: Optional[float]
    length_change_text: Optional[str]
    n50: QcBandedView
    gc: QcBandedView
    read_set: Optional[QcReadSetNoteView]


class QcStageSlotView(BaseModel):
    """One slot of the stage strip; ``count`` null when not measured."""
    heading: str
    count: Optional[int]
    count_text: str
    note: Optional[str]
    subtitle: str


class QcStageStripView(BaseModel):
    """Raw, quality-filtered and classified reads. ``data_changed_at`` is
    when this server last saw the results change (epoch seconds), not the
    age of the data; null without a time."""
    raw: QcStageSlotView
    filtered: QcStageSlotView
    classified: QcStageSlotView
    filter_delta_text: str
    classification_rate: QcBandedView
    data_changed_at: Optional[float]


class QcGuidanceView(BaseModel):
    """The guidance banner; ``tone`` "none" means no banner."""
    tone: QcGuidanceTone
    lead: Optional[str]
    items: List[str]
    body: Optional[str]


class QcStatLineView(BaseModel):
    """One technical line: ``key`` the Dash output id, ``text`` the whole
    line, ``value`` the count it states (null when it states none)."""
    key: str
    text: str
    value: Optional[int]


class QcViewModel(BaseModel):
    """The QC page of one sample or of all samples together.

    ``state`` is "ok" or the reason nothing is stated; outside "ok",
    ``title`` and ``message`` say why. ``stage`` is null without a results
    folder or after a failed load; a card is null in its empty state.
    """
    sample: str
    state: QcState
    title: str
    message: str
    amplicon_mode: bool
    stage: Optional[QcStageStripView]
    guidance: QcGuidanceView
    base_quality: Optional[QcBaseQualityView]
    read_statistics: Optional[QcReadStatisticsView]
    after_filtering_heading: Optional[str]
    technical: List[QcStatLineView]

    @classmethod
    def from_view(cls, v: QcView) -> "QcViewModel":
        return cls.model_validate(asdict(v))


class QcResponse(BaseModel):
    epoch: int
    results_dir: str
    view: QcViewModel

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  view: QcView) -> "QcResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   view=QcViewModel.from_view(view))


class QcTableRowView(BaseModel):
    """One sample's row. ``position`` is its place in the sample list
    (Dash's order); ``status_rank`` orders a sort by status, Issue first,
    and is null for No Data (no rate to rank). A count that was not
    measured is null."""
    sample: str
    display_name: str
    position: int
    reads_cumul: Optional[int]
    rate_cumul: QcBandedView
    reads_latest: Optional[int]
    rate_latest: QcBandedView
    mean_q: QcBandedView
    status: QcTableStatus
    status_label: str
    status_rank: Optional[int]
    negative_control: bool


class QcTableView(BaseModel):
    """The Sample Breakdown table; ``message`` says why there are no rows."""
    state: QcTableState
    message: str
    rows: List[QcTableRowView]

    @classmethod
    def from_view(cls, t: QcTable) -> "QcTableView":
        return cls.model_validate(asdict(t))


class QcTableResponse(BaseModel):
    epoch: int
    results_dir: str
    table: QcTableView

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  table: QcTable) -> "QcTableResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   table=QcTableView.from_view(table))


class QcPointView(BaseModel):
    """One sample on the charts over time, at its file time ``at`` (epoch
    seconds; ``at_text`` in the server's local time), with the reads and
    bases of it and every sample before it; bases null when not
    measured."""
    sample: str
    at: float
    at_text: str
    cumul_reads: int
    cumul_bases: Optional[int]


class QcBarView(BaseModel):
    """One sample on the per-sample charts; ``bases`` null when not
    measured."""
    sample: str
    display_name: str
    reads: int
    bases: Optional[int]


class QcChartsView(BaseModel):
    """The four processing charts' series. ``caption`` names the source
    and what a point is (empty when nothing is drawn); ``bases_note`` says
    why the base pairs were not measured."""
    state: QcChartsState
    message: str
    source: QcChartsSource
    caption: str
    bases_note: Optional[str]
    points: List[QcPointView]
    bars: List[QcBarView]

    @classmethod
    def from_view(cls, c: QcCharts) -> "QcChartsView":
        return cls.model_validate(asdict(c))


class QcChartsResponse(BaseModel):
    epoch: int
    results_dir: str
    charts: QcChartsView

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  charts: QcCharts) -> "QcChartsResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   charts=QcChartsView.from_view(charts))
