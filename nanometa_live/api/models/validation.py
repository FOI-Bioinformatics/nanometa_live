"""The Validation page responses.

``ValidationViewModel`` mirrors ``viewmodels.validation.ValidationView`` and
``ValidationReadsViewModel`` mirrors ``viewmodels.validation_reads.ReadsView``,
field for field; each nested model mirrors one dataclass of those modules,
with one exception (ruling T4-a): the page draws the sequence-matching
results only, so ``rows`` holds the BLAST-class rows (``method_class``
"blast"), and a row carries the texts the page shows and the numbers it
sorts or draws by. The coverage rows and their fields (mapping quality,
genome breadth, the Dash Store's dict) stay in the view for Dash; the
minimap2 summary's counts are sent. A decimal of a row, a read or a
subject also travels with its text (``alignment_length_mean_text``,
``pident_text`` and the like), written by the view models' functions.
A pair of texts (a choice's label and its value) travels as an object with
``label`` and ``value``. A number that was not measured is null, never 0; a
decimal quantity of a row travels beside its text.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.validation import (
    BatchState, Diagnosis, MethodSummary, ValidationRow, ValidationView)
from nanometa_live.viewmodels.validation_texts import (
    ReadGroup, alignment_length_text)
from nanometa_live.viewmodels.validation_reads import (
    Histogram, ReadsPage, ReadsView, decimal_text, read_row_texts)

ValidationState = Literal["ok", "diagnostic", "error"]
ValidationBlastState = Literal["results", "not_run", "none",
                               "sample_without_results"]
ValidationStatus = Literal["confirmed", "partial", "low", "no_data", "failed"]
ValidationViewMode = Literal["cumulative", "batch"]
#: The diagnoses a view without results can carry
#: (``compute_validation_status`` with no results, and no configuration).
ValidationDiagnosisCode = Literal[
    "no_config", "disabled", "no_results_viz", "no_results_dir",
    "no_species", "missing_dbs", "running_realtime", "running_batch",
    "waiting"]
ValidationSeverity = Literal["secondary", "info", "warning"]
ValidationReadsState = Literal["ok", "no_reads", "error"]
ConfidenceLevel = Literal["high", "moderate", "low", ""]


class ValidationChoiceView(BaseModel):
    """One choice of a selector: the text shown and the value applied."""
    label: str
    value: str


def _choices(pairs) -> List[ValidationChoiceView]:
    return [ValidationChoiceView(label=label, value=value)
            for label, value in pairs]


class ValidationBatchView(BaseModel):
    """The cumulative or single-batch choice. ``available`` is false
    without per-batch files; ``mode`` and ``batch`` are what was applied;
    ``options`` are the newest batches first, at most 100, and
    ``overflow_text`` states how many more exist."""
    available: bool
    mode: ValidationViewMode
    batch: Optional[str]
    options: List[ValidationChoiceView]
    overflow_text: Optional[str]

    @classmethod
    def from_view(cls, b: BatchState) -> "ValidationBatchView":
        return cls(available=b.available, mode=b.mode, batch=b.batch,
                   options=_choices(b.options),
                   overflow_text=b.overflow_text)


class ValidationDiagnosisView(BaseModel):
    """Why there are no results, in Dash's words."""
    code: ValidationDiagnosisCode
    severity: ValidationSeverity
    title: str
    headline: str
    detail: str

    @classmethod
    def from_view(cls, d: Diagnosis) -> "ValidationDiagnosisView":
        return cls(code=d.code, severity=d.severity, title=d.title,
                   headline=d.headline, detail=d.detail)


class ValidationSummaryView(BaseModel):
    """The summary of one method class. ``checks`` counts (sample,
    organism) pairs and ``species`` the organisms among them; the status
    counts are per result. ``reads_total`` sums the totals that were
    recorded; ``checks_without_total`` counts the checks without one."""
    confirmed: int
    partial: int
    low: int
    no_data: int
    failed: int
    checks: int
    species: int
    reads_validated: int
    reads_total: int
    checks_without_total: int
    reads_text: str
    failed_text: Optional[str]
    checks_text: str

    @classmethod
    def from_view(cls, s: MethodSummary) -> "ValidationSummaryView":
        return cls(
            confirmed=s.confirmed, partial=s.partial, low=s.low,
            no_data=s.no_data, failed=s.failed, checks=s.checks,
            species=s.species, reads_validated=s.reads_validated,
            reads_total=s.reads_total,
            checks_without_total=s.checks_without_total,
            reads_text=s.reads_text, failed_text=s.failed_text,
            checks_text=s.checks_text)


class ValidationRowView(BaseModel):
    """One sequence-matching result. ``key`` is unique in the view;
    ``taxid`` is the pipeline's (the database taxid on a flextaxd/GTDB
    build) and names the result in the per-read routes; ``method`` is the
    method the result names (blast or both). ``status_rank`` orders
    Confirmed first and Failed last. ``identity_below_reference`` is
    whether the mean identity is below the view's ``reference_identity``
    (null when it was not measured)."""
    key: str
    sample_id: str
    taxid: int
    species: str
    method: str
    status: ValidationStatus
    status_rank: int
    badge: str
    explanation: str
    total_reads: Optional[int]
    validated_reads: int
    reads_text: str
    percent_validated: Optional[float]
    percent_validated_text: str
    identity_mean: Optional[float]
    identity_min: Optional[float]
    identity_max: Optional[float]
    identity_text: str
    identity_range_text: str
    identity_below_reference: Optional[bool]
    alignment_length_mean: Optional[float]
    alignment_length_mean_text: str
    read_alignment: Optional[float]
    read_alignment_text: str
    reference_accession: str
    reference_length: Optional[int]
    detail_text: str

    @classmethod
    def from_view(cls, r: ValidationRow) -> "ValidationRowView":
        return cls(
            key=r.key, sample_id=r.sample_id, taxid=r.taxid,
            species=r.species, method=r.method, status=r.status,
            status_rank=r.status_rank, badge=r.badge,
            explanation=r.explanation, total_reads=r.total_reads,
            validated_reads=r.validated_reads, reads_text=r.reads_text,
            percent_validated=r.percent_validated,
            percent_validated_text=r.percent_validated_text,
            identity_mean=r.identity_mean, identity_min=r.identity_min,
            identity_max=r.identity_max, identity_text=r.identity_text,
            identity_range_text=r.identity_range_text,
            identity_below_reference=r.identity_below_reference,
            alignment_length_mean=r.alignment_length_mean,
            alignment_length_mean_text=alignment_length_text(
                r.alignment_length_mean),
            read_alignment=r.read_alignment,
            read_alignment_text=r.read_alignment_text,
            reference_accession=r.reference_accession,
            reference_length=r.reference_length, detail_text=r.detail_text)


class ValidationReadGroupView(BaseModel):
    """One sample's section of the per-read selector: ``count`` distinct
    organisms among its BLAST results, Dash's section label (``header``)
    and the same words without the dashes (``label``), the option of the
    sample select."""
    sample: str
    count: int
    header: str
    label: str

    @classmethod
    def from_view(cls, g: ReadGroup) -> "ValidationReadGroupView":
        return cls(sample=g.sample, count=g.count, header=g.header, label=g.label)


class ValidationViewModel(BaseModel):
    """The Validation page of one sample or of all samples together.

    ``state`` is ok, diagnostic (``diagnosis`` says why there are no
    results) or error (``message`` says why). ``blast_state`` is results,
    not_run, none or sample_without_results, with ``blast_title`` and
    ``blast_message`` when there is no BLAST result to show. ``rows`` are
    the BLAST-class results in the parser's order; ``blast`` summarises
    them and ``minimap2`` the coverage results, which are not sent. ``identity_chart_empty_text`` says why the
    match-quality chart has no bar, null when it has one;
    ``reference_identity`` is the identity floor of the Confirmed status.
    ``read_groups`` are the per-read selector's sample sections, in order.
    ``reference_label`` names the chart's line at ``reference_identity``;
    ``identity_below_reference_text`` states how many results have a mean
    identity below it, null when none has. ``chart_keys`` are the keys of
    the results the chart draws, in its order (at most 100: the lowest mean
    identities when more were measured), and ``chart_remainder_text`` says
    how many it leaves to the table, null when it draws them all.
    """
    state: ValidationState
    message: str
    sample: str
    scope_text: str
    criteria_text: str
    batch: ValidationBatchView
    diagnosis: Optional[ValidationDiagnosisView]
    blast_state: ValidationBlastState
    blast_message: Optional[str]
    blast_title: Optional[str]
    rows: List[ValidationRowView]
    blast: ValidationSummaryView
    minimap2: ValidationSummaryView
    status_filters: List[ValidationChoiceView]
    sort_options: List[ValidationChoiceView]
    reference_identity: float
    identity_chart_empty_text: Optional[str]
    read_groups: List[ValidationReadGroupView]
    reference_label: str
    identity_below_reference_text: Optional[str]
    chart_keys: List[str]
    chart_remainder_text: Optional[str]

    @classmethod
    def from_view(cls, v: ValidationView) -> "ValidationViewModel":
        return cls(
            state=v.state, message=v.message, sample=v.sample,
            scope_text=v.scope_text, criteria_text=v.criteria_text,
            batch=ValidationBatchView.from_view(v.batch),
            diagnosis=(None if v.diagnosis is None
                       else ValidationDiagnosisView.from_view(v.diagnosis)),
            blast_state=v.blast_state, blast_message=v.blast_message,
            blast_title=v.blast_title,
            rows=[ValidationRowView.from_view(r) for r in v.rows
                  if r.method_class == "blast"],
            blast=ValidationSummaryView.from_view(v.blast),
            minimap2=ValidationSummaryView.from_view(v.minimap2),
            status_filters=_choices(v.status_filters),
            sort_options=_choices(v.sort_options),
            reference_identity=v.reference_identity,
            identity_chart_empty_text=v.identity_chart_empty_text,
            read_groups=[ValidationReadGroupView.from_view(g)
                         for g in v.read_groups],
            reference_label=v.reference_label,
            identity_below_reference_text=v.identity_below_reference_text,
            chart_keys=list(v.chart_keys), chart_remainder_text=v.chart_remainder_text)


class ValidationResponse(BaseModel):
    epoch: int
    results_dir: str
    view: ValidationViewModel

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  view: ValidationView) -> "ValidationResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   view=ValidationViewModel.from_view(view))


class ValidationHistogramView(BaseModel):
    """Reads per bin over every read: ``edges`` has one more value than
    ``counts``; both are empty without reads. ``labels`` names each bin by
    its edges, one per count, as the page draws it."""
    title: str
    x_label: str
    edges: List[float]
    counts: List[int]
    labels: List[str]

    @classmethod
    def from_view(cls, h: Histogram) -> "ValidationHistogramView":
        return cls(title=h.title, x_label=h.x_label, edges=list(h.edges),
                   counts=list(h.counts), labels=list(h.labels))


class ValidationReadRowView(BaseModel):
    """One read's best hit; a value that could not be read is null and its
    text "--". Identity, bitscore and query coverage are written to one
    decimal, the E-value with two significant digits in scientific
    notation (correction V12)."""
    qseqid: str
    sseqid: str
    pident: Optional[float]
    pident_text: str
    length: Optional[int]
    bitscore: Optional[float]
    bitscore_text: str
    evalue: Optional[float]
    evalue_text: str
    qcovs: Optional[float]
    qcovs_text: str

    @classmethod
    def from_record(cls, r) -> "ValidationReadRowView":
        return cls(**r, **read_row_texts(r))


class ValidationSubjectView(BaseModel):
    """A reference subject and the reads whose best hit it is; the mean
    identity to one decimal in ``mean_pident_text``."""
    sseqid: str
    reads: int
    mean_pident: Optional[float]
    mean_pident_text: str

    @classmethod
    def from_record(cls, s) -> "ValidationSubjectView":
        return cls(**s, mean_pident_text=decimal_text(s.get("mean_pident")))


class ValidationReadsPageView(BaseModel):
    """``rows`` from ``offset``, at most ``limit``; ``total`` is the number
    of rows available for paging (at most 5,000)."""
    offset: int
    limit: int
    total: int
    rows: List[ValidationReadRowView]

    @classmethod
    def from_view(cls, p: ReadsPage) -> "ValidationReadsPageView":
        return cls(offset=p.offset, limit=p.limit, total=p.total,
                   rows=[ValidationReadRowView.from_record(r)
                         for r in p.rows])


class ValidationReadsViewModel(BaseModel):
    """The per-read detail of one BLAST result. ``state`` is ok, no_reads
    or error (``message`` says why). ``total_reads`` counts the reads (best
    hit per read) that the histograms and the confidence call cover; the
    confidence fields are empty unless ok. ``top_subjects`` holds the first
    20 subjects by reads, ``subjects_total`` counts them all and
    ``subjects_remainder`` states the rest; ``sampled_note`` says when the
    table holds only the top reads; ``horizon_note`` that the detail is the
    run so far, when it is shown from the single-batch view.
    ``confidence_level_text`` and ``confidence_score_text`` are the level
    and the score as Dash writes them (empty unless ok);
    ``confidence_help`` states, in one sentence, what the confidence call
    weighs."""
    state: ValidationReadsState
    message: str
    key: str
    species: str
    total_reads: int
    confidence_level: ConfidenceLevel
    confidence_score: float
    confidence_reasons: List[str]
    histograms: List[ValidationHistogramView]
    top_subjects: List[ValidationSubjectView]
    subjects_total: int
    subjects_remainder: Optional[str]
    page: ValidationReadsPageView
    sampled_note: Optional[str]
    horizon_note: Optional[str]
    confidence_level_text: str
    confidence_score_text: str
    confidence_help: str

    @classmethod
    def from_view(cls, v: ReadsView) -> "ValidationReadsViewModel":
        return cls(
            state=v.state, message=v.message, key=v.key, species=v.species,
            total_reads=v.total_reads, confidence_level=v.confidence_level,
            confidence_score=v.confidence_score,
            confidence_reasons=list(v.confidence_reasons),
            histograms=[ValidationHistogramView.from_view(h)
                        for h in v.histograms],
            top_subjects=[ValidationSubjectView.from_record(s)
                          for s in v.top_subjects],
            subjects_total=v.subjects_total,
            subjects_remainder=v.subjects_remainder,
            page=ValidationReadsPageView.from_view(v.page),
            sampled_note=v.sampled_note, horizon_note=v.horizon_note,
            confidence_level_text=v.confidence_level_text,
            confidence_score_text=v.confidence_score_text,
            confidence_help=v.confidence_help)


class ValidationReadsResponse(BaseModel):
    epoch: int
    results_dir: str
    reads: ValidationReadsViewModel

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  view: ReadsView) -> "ValidationReadsResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   reads=ValidationReadsViewModel.from_view(view))
