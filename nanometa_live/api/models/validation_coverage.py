"""The Validation page's Genome Coverage and Consensus responses (plan 3f).

``ValidationCoverageSectionView`` mirrors
``viewmodels.validation_coverage.CoverageSection``,
``ValidationCoverageDetailView`` ``viewmodels.validation_coverage_detail.
CoverageDetail`` and ``ValidationConsensusViewModel``
``viewmodels.validation_consensus.ConsensusView``, field for field; each
nested model mirrors one dataclass, with one exception: a consensus row's
``fasta_name`` stays on the server (the FASTA route opens the file). A pair
or triple of a dataclass travels as an object with named fields (a
selector entry, an x-range, a badge). Positions and depths along the
plots' x axes are integers; a number that was not measured is null, never
0, and a decimal of a card or a statistic travels beside its text.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.models.validation import (
    ValidationBatchView, ValidationDiagnosisView, ValidationReadGroupView,
    ValidationState, ValidationStatus, ValidationSummaryView)
from nanometa_live.viewmodels.validation import ValidationView
from nanometa_live.viewmodels.validation_consensus import ConsensusRow, ConsensusView
from nanometa_live.viewmodels.validation_coverage import CoverageCard, CoverageSection
from nanometa_live.viewmodels.validation_coverage_detail import (
    CoverageDetail, CoverageSeries, CoverageStat)

ValidationCoverageState = Literal["results", "not_run", "none_confirmed",
                                  "sample_without_results", "none"]
ValidationCoverageDetailState = Literal["ok", "filtered", "no_paf", "error"]
#: The interpretation's level: good (Dash's green), partial, low, none.
ValidationCoverageLevel = Literal["good", "partial", "low", "none"]
ValidationConsensusState = Literal["results", "not_generated",
                                   "sample_without_results", "none"]
ValidationConsensusLevel = Literal["neutral", "caution"]


def _diagnosis(d) -> Optional[ValidationDiagnosisView]:
    return None if d is None else ValidationDiagnosisView.from_view(d)


def _groups(groups) -> List[ValidationReadGroupView]:
    return [ValidationReadGroupView.from_view(g) for g in groups]


class ValidationCoverageCardView(BaseModel):
    """One coverage check (one per sample and taxid). ``metric_*`` is
    Mapping Confidence; ``genome_breadth`` is the share of the reference
    covered (0 to 1, null when not measured), named by
    ``genome_breadth_label``."""
    key: str
    sample_id: str
    taxid: int
    species: str
    method: str
    status: ValidationStatus
    status_rank: int
    badge: str
    explanation: str
    reads_text: str
    percent_validated: Optional[float]
    percent_validated_text: str
    identity_text: str
    metric_label: str
    metric_text: str
    metric_hint: str
    genome_breadth_label: str
    genome_breadth: Optional[float]
    genome_breadth_text: str
    detail_text: str

    @classmethod
    def from_view(cls, c: CoverageCard) -> "ValidationCoverageCardView":
        return cls(
            key=c.key, sample_id=c.sample_id, taxid=c.taxid, species=c.species,
            method=c.method, status=c.status, status_rank=c.status_rank, badge=c.badge,
            explanation=c.explanation, reads_text=c.reads_text,
            percent_validated=c.percent_validated,
            percent_validated_text=c.percent_validated_text,
            identity_text=c.identity_text, metric_label=c.metric_label,
            metric_text=c.metric_text, metric_hint=c.metric_hint,
            genome_breadth_label=c.genome_breadth_label, genome_breadth=c.genome_breadth, genome_breadth_text=c.genome_breadth_text,
            detail_text=c.detail_text)


class ValidationCoverageEntryView(BaseModel):
    """One entry of the coverage selector: the card it opens (``key``), its
    sample and the label shown."""
    key: str
    sample: str
    label: str


class ValidationCoverageSectionView(BaseModel):
    """The Genome Coverage section of one selection. ``state`` is the
    Validation view's (ok, diagnostic with ``diagnosis``, error);
    ``coverage_state`` says why there is no card (``coverage_title`` and
    ``coverage_message``, null with cards). ``summary`` counts each check
    once; ``cards`` are in status order, then measured genome breadth;
    ``selector`` are the selector's sample sections and ``entries`` its
    entries, each sample's in status order."""
    state: ValidationState
    message: str
    diagnosis: Optional[ValidationDiagnosisView]
    coverage_state: ValidationCoverageState
    coverage_title: Optional[str]
    coverage_message: Optional[str]
    summary: ValidationSummaryView
    cards: List[ValidationCoverageCardView]
    selector: List[ValidationReadGroupView]
    entries: List[ValidationCoverageEntryView]

    @classmethod
    def from_view(cls, s: CoverageSection) -> "ValidationCoverageSectionView":
        return cls(
            state=s.state, message=s.message, diagnosis=_diagnosis(s.diagnosis),
            coverage_state=s.coverage_state, coverage_title=s.coverage_title,
            coverage_message=s.coverage_message,
            summary=ValidationSummaryView.from_view(s.summary),
            cards=[ValidationCoverageCardView.from_view(c) for c in s.cards],
            selector=_groups(s.selector),
            entries=[ValidationCoverageEntryView(key=k, sample=sample, label=label)
                     for k, sample, label in s.entries])


class ValidationCoverageResponse(BaseModel):
    """``sample`` and ``batch`` are what the query applied (the Validation
    view's); ``scope_text`` and ``criteria_text`` are that view's banner
    lines, so the page's banner needs no second request."""
    epoch: int
    results_dir: str
    sample: str
    scope_text: str
    criteria_text: str
    batch: ValidationBatchView
    section: ValidationCoverageSectionView

    @classmethod
    def from_view(cls, epoch: int, results_dir: str, view: ValidationView,
                  section: CoverageSection) -> "ValidationCoverageResponse":
        return cls(epoch=epoch, results_dir=results_dir, sample=view.sample,
                   scope_text=view.scope_text, criteria_text=view.criteria_text,
                   batch=ValidationBatchView.from_view(view.batch),
                   section=ValidationCoverageSectionView.from_view(section))


class ValidationRangeView(BaseModel):
    """An x-range of a plot, from ``start`` to ``end`` inclusive."""
    start: int
    end: int


def _range(pair) -> Optional[ValidationRangeView]:
    return None if pair is None else ValidationRangeView(start=pair[0], end=pair[1])


class ValidationCoverageSeriesView(BaseModel):
    """One line plot: ``x`` positions (depth plot, at most about 5,000) or
    depths (cumulative curve), ``y`` the values drawn. ``below`` are the
    x-ranges of the runs of points below the depth threshold (empty on the
    cumulative curve); ``x_range`` the amplicon zoom, else null;
    ``threshold_label`` names the threshold line (empty on the cumulative
    curve); ``note`` the cumulative curve's whole-genome share;
    ``below_label`` names the stretches in ``below`` (empty on the
    cumulative curve) and ``below_note`` states how they were joined or
    capped (at most 50 are sent); ``listed`` says whether the points are
    written as table rows and ``table_note`` why not."""
    x: List[int]
    y: List[float]
    below: List[ValidationRangeView]
    x_range: Optional[ValidationRangeView]
    title: str
    x_label: str
    y_label: str
    threshold_label: str
    note: Optional[str]
    below_label: str
    below_note: Optional[str]
    listed: bool
    table_note: Optional[str]

    @classmethod
    def from_view(cls, s: CoverageSeries) -> "ValidationCoverageSeriesView":
        return cls(x=list(s.x), y=list(s.y), below=[_range(r) for r in s.below],
                   x_range=_range(s.x_range), title=s.title, x_label=s.x_label,
                   y_label=s.y_label, threshold_label=s.threshold_label, note=s.note,
                   below_label=s.below_label, below_note=s.below_note,
                   listed=s.listed, table_note=s.table_note)


class ValidationCoverageStatView(BaseModel):
    """One statistic of the detail, as Dash states it."""
    label: str
    value_text: str
    tooltip: str

    @classmethod
    def from_view(cls, s: CoverageStat) -> "ValidationCoverageStatView":
        return cls(label=s.label, value_text=s.value_text, tooltip=s.tooltip)


class ValidationCoverageDetailView(BaseModel):
    """The coverage detail of one result. ``state`` is ok, filtered (no
    alignment was kept: none passes the confidence filter, or the file
    holds none that can be drawn; ``message`` says which), no_paf or error, with
    ``message`` the sentence of a state other than ok; without plots the
    series are null and the lists empty. ``applied_min_mapq`` and
    ``applied_depth`` are what the query applied. The histogram has one
    more edge than counts and one label per count; ``histogram_note``
    states the deepest positions it leaves out. ``interpretation_level``
    is good, partial, low or none; ``caveat`` is the conserved-region
    caveat of amplicon coverage; ``horizon_note`` names the batch shown in
    the single-batch view."""
    state: ValidationCoverageDetailState
    message: str
    key: str
    species: str
    sample_id: str
    reference_text: str
    applied_min_mapq: int
    applied_depth: int
    depth: Optional[ValidationCoverageSeriesView]
    cumulative: Optional[ValidationCoverageSeriesView]
    histogram_edges: List[float]
    histogram_counts: List[int]
    histogram_labels: List[str]
    histogram_mean: Optional[float]
    histogram_mean_label: str
    histogram_note: Optional[str]
    stats: List[ValidationCoverageStatView]
    interpretation_level: ValidationCoverageLevel
    interpretation_text: str
    caveat: Optional[str]
    horizon_note: Optional[str]

    @classmethod
    def from_view(cls, d: CoverageDetail) -> "ValidationCoverageDetailView":
        def series(s):
            return None if s is None else ValidationCoverageSeriesView.from_view(s)
        return cls(
            state=d.state, message=d.message, key=d.key, species=d.species,
            sample_id=d.sample_id, reference_text=d.reference_text,
            applied_min_mapq=d.applied_min_mapq, applied_depth=d.applied_depth,
            depth=series(d.depth), cumulative=series(d.cumulative),
            histogram_edges=list(d.histogram_edges),
            histogram_counts=list(d.histogram_counts),
            histogram_labels=list(d.histogram_labels), histogram_mean=d.histogram_mean,
            histogram_mean_label=d.histogram_mean_label, histogram_note=d.histogram_note,
            stats=[ValidationCoverageStatView.from_view(s) for s in d.stats],
            interpretation_level=d.interpretation_level,
            interpretation_text=d.interpretation_text, caveat=d.caveat,
            horizon_note=d.horizon_note)


class ValidationCoverageDetailResponse(BaseModel):
    epoch: int
    results_dir: str
    detail: ValidationCoverageDetailView

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  detail: CoverageDetail) -> "ValidationCoverageDetailResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   detail=ValidationCoverageDetailView.from_view(detail))


class ValidationConsensusBadgeView(BaseModel):
    """One statistic of a consensus: its label, its text and its level
    (caution: more than 10% of the consensus masked N)."""
    label: str
    text: str
    level: ValidationConsensusLevel


class ValidationConsensusRowView(BaseModel):
    """One consensus result of a (sample, taxid). ``label`` is the
    selector's entry; ``warning`` the sentence of a result without a
    consensus (then no badge and an empty caption); ``caution_text`` states
    a badge's caution; ``fasta_available`` says the FASTA is on disk (the
    download is offered only then) and ``fasta_note`` is the sentence of a
    sequence whose FASTA is not."""
    key: str
    sample_id: str
    taxid: int
    species: str
    label: str
    has_sequence: bool
    warning: Optional[str]
    badges: List[ValidationConsensusBadgeView]
    caption: str
    caution_text: Optional[str]
    fasta_available: bool
    fasta_note: Optional[str]

    @classmethod
    def from_view(cls, r: ConsensusRow) -> "ValidationConsensusRowView":
        return cls(
            key=r.key, sample_id=r.sample_id, taxid=r.taxid, species=r.species,
            label=r.label, has_sequence=r.has_sequence, warning=r.warning,
            badges=[ValidationConsensusBadgeView(label=label, text=text, level=level)
                    for label, text, level in r.badges],
            caption=r.caption, caution_text=r.caution_text,
            fasta_available=r.fasta_available, fasta_note=r.fasta_note)


class ValidationConsensusViewModel(BaseModel):
    """The Consensus section of one selection. ``state`` is the Validation
    view's (ok, diagnostic with ``diagnosis``) or error; ``consensus_state``
    says why there is no row (``consensus_title`` and
    ``consensus_message``, null with rows). ``groups`` are the selector's
    sample sections and ``default_key`` the row first selected (the first
    with a sequence). ``scope_text`` and ``criteria_text`` are the
    Validation view's banner lines (empty in this view's error state), so
    the page's banner needs no second request. ``horizon_note`` says that
    the consensus covers the run so far when the request named the
    single-batch view and per-batch outputs exist, else null."""
    state: ValidationState
    message: str
    diagnosis: Optional[ValidationDiagnosisView]
    sample: str
    consensus_state: ValidationConsensusState
    consensus_title: Optional[str]
    consensus_message: Optional[str]
    rows: List[ValidationConsensusRowView]
    groups: List[ValidationReadGroupView]
    default_key: Optional[str]
    scope_text: str
    criteria_text: str
    horizon_note: Optional[str]

    @classmethod
    def from_view(cls, v: ConsensusView) -> "ValidationConsensusViewModel":
        return cls(
            state=v.state, message=v.message, diagnosis=_diagnosis(v.diagnosis),
            sample=v.sample, consensus_state=v.consensus_state,
            consensus_title=v.consensus_title, consensus_message=v.consensus_message,
            rows=[ValidationConsensusRowView.from_view(r) for r in v.rows],
            groups=_groups(v.groups), default_key=v.default_key,
            scope_text=v.scope_text, criteria_text=v.criteria_text,
            horizon_note=v.horizon_note)


class ValidationConsensusResponse(BaseModel):
    epoch: int
    results_dir: str
    consensus: ValidationConsensusViewModel

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  view: ConsensusView) -> "ValidationConsensusResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   consensus=ValidationConsensusViewModel.from_view(view))
