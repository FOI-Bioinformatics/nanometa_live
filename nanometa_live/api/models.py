"""Response models of the HTTP API (pydantic).

Only modules under ``nanometa_live.api`` import this one. The Dash app
imports ``nanometa_live.viewmodels``, which holds plain functions and
dataclasses, so the dashboard still imports and runs on the Werkzeug server
in an environment that lacks pydantic.
"""

from dataclasses import asdict
from typing import Dict, List, Literal, Optional, get_args

from pydantic import BaseModel, ConfigDict

from nanometa_live.core.utils.attribution import (
    ATTRIBUTION_LABEL, _attribution_phrase)
from nanometa_live.core.utils.read_support import (
    READ_SUPPORT_TOOLTIP, read_support_label)
from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.core.utils.validation_levels import validation_label_legend
from nanometa_live.viewmodels.alerts import (
    AlertCard, AlertPanel, AlertSample, Tier, validation_badge_text)
from nanometa_live.viewmodels.dashboard import DashboardView
from nanometa_live.viewmodels.notices import NoticeList
from nanometa_live.viewmodels.pathogen_report import PathogenReport
from nanometa_live.viewmodels.pathogen_report_opening import OpenedFrom
from nanometa_live.viewmodels.organisms import (
    DEFAULT_MIN_ABUNDANCE, DEFAULT_RANKS, DEFAULT_TOP, MAX_VISIBLE_CARDS,
    NO_MATCHES_MESSAGE, NO_MATCHES_TITLE, NO_ROWS_TO_EXPORT,
    ORGANISM_RANKS_OFFERED, TOP_MAX, TOP_MIN, OrganismRow, OrganismsView,
    ValidationBadge, WatchedBanner, WatchedRow)
from nanometa_live.core.taxonomy.ranks import rank_plain_label
from nanometa_live.viewmodels.readiness import (
    ReadinessLevel, ReadinessSnapshot, readiness_badge)
from nanometa_live.viewmodels.run import HeaderColor, HeaderStatus, RunStateView
from nanometa_live.viewmodels.throughput import ThroughputView
from nanometa_live.viewmodels.verdict import (
    ATTRIBUTION_FAILED_NOTE, VERDICT_TONE, Tone, VerdictResult, VerdictState)


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    api: Literal["v1"]


class RunStatus(BaseModel):
    """Backend status: the fields this API's consumers read are typed.

    Other backend keys pass through as extras and are typed when a
    consumer needs them.
    """
    model_config = ConfigDict(extra="allow")

    running: bool = False
    pipeline_status: str = "stopped"
    completed: bool = False
    stopped_run: bool = False
    stop_reason: Optional[str] = None
    errors: list[str] = []


class SampleView(BaseModel):
    name: str
    display_name: str
    has_output: bool
    negative_control: bool
    unreadable_reports: int = 0
    #: Seconds since the epoch of the sample's newest output file, or null
    #: when it has none. Added by ``GET /samples``; the hub does not hold it.
    last_data_at: Optional[float] = None


class PathogenAttributionView(BaseModel):
    """One detection and the samples that carry it, with Python's sentence."""
    pathogen: str
    samples: List[str]
    below_threshold_samples: List[str]
    top_reads: int
    negative_control_samples: List[str]
    negative_control_reads: int
    negative_control_fraction: Optional[float]
    resolved: bool
    phrase: Optional[str]


class VerdictView(BaseModel):
    """Serialisable form of ``VerdictResult``.

    Carries the state, its tone and the two sentences. The tone says how
    the state is coloured; the icon is the frontend's concern.
    ``attribution_label`` is the label the banner writes before the
    attribution phrases ("Triggered by:"), set when any phrase is sent.
    ``attribution_failed_note`` is the sentence the banner shows when
    per-sample attribution did not resolve (set exactly when
    ``attribution_failed``); ``attribution_note`` names samples that could
    not be read this poll. A client shows each whenever it is set.
    """
    state: VerdictState
    tone: Tone
    title: str
    subtitle: str
    total_sample_count: Optional[int]
    triggering_pathogens: List[str]
    attribution: List[PathogenAttributionView]
    attribution_label: Optional[str]
    attribution_failed: bool
    attribution_failed_note: Optional[str]
    attribution_note: Optional[str]

    @classmethod
    def from_result(cls, result: VerdictResult) -> "VerdictView":
        d = result.descriptor
        attribution = [
            PathogenAttributionView(
                pathogen=a.pathogen,
                samples=list(a.samples),
                below_threshold_samples=list(a.below_threshold_samples),
                top_reads=a.top_reads,
                negative_control_samples=list(a.negative_control_samples),
                negative_control_reads=a.negative_control_reads,
                negative_control_fraction=a.negative_control_fraction,
                resolved=a.resolved,
                phrase=_attribution_phrase(a),
            )
            for a in (result.triggering_attribution or [])
        ]
        return cls(
            state=d.state,
            tone=VERDICT_TONE[d.state],
            title=d.title,
            subtitle=d.subtitle,
            total_sample_count=result.total_sample_count,
            triggering_pathogens=list(result.triggering_pathogens or []),
            attribution=attribution,
            attribution_label=(ATTRIBUTION_LABEL
                               if any(a.phrase for a in attribution) else None),
            attribution_failed=result.attribution_failed,
            attribution_failed_note=(ATTRIBUTION_FAILED_NOTE
                                     if result.attribution_failed else None),
            attribution_note=result.attribution_note,
        )


class HeaderStatusView(BaseModel):
    color: HeaderColor
    text: str
    details: str

    @classmethod
    def from_status(cls, h: HeaderStatus) -> "HeaderStatusView":
        return cls(color=h.color, text=h.text, details=h.details)


class ThroughputViewModel(BaseModel):
    """The header throughput tile. Rates are per minute over the buffer's
    window, whatever the hub's tick spacing; each is sent as a number and
    as its text."""
    state: Literal["idle", "normal", "stalled"]
    text: str
    reads_per_min: Optional[float]
    reads_text: str
    files_per_min: Optional[float]
    files_text: str
    last_data_age_s: Optional[float]
    last_data_text: Optional[str]

    @classmethod
    def from_view(cls, v: ThroughputView) -> "ThroughputViewModel":
        return cls(**asdict(v))


class RunStatusResponse(BaseModel):
    epoch: int
    run: RunStateView
    header: HeaderStatusView
    status: RunStatus
    throughput: ThroughputViewModel


class VerdictResponse(BaseModel):
    epoch: int
    results_dir: str
    verdict: VerdictView


class SamplesResponse(BaseModel):
    epoch: int
    samples: list[SampleView]
    #: The server's clock when the response was built, so a client can age
    #: ``last_data_at`` without trusting its own clock.
    server_time: float


#: Sample rows an alert card carries inline; the rest are fetched from
#: ``GET /alerts/{taxid}/samples`` when the card is opened.
ALERT_CARD_SAMPLES_INLINE = 5


class AlertSampleView(BaseModel):
    """One sample of a card. ``sample`` is the folder name (the key);
    ``display_name`` is how the Dash card names it (``display_sample_name``)."""
    sample: str
    display_name: str
    reads: int
    abundance: float
    is_negative_control: bool

    @classmethod
    def from_sample(cls, s: AlertSample) -> "AlertSampleView":
        return cls(sample=s.sample, display_name=display_sample_name(s.sample),
                   reads=s.reads, abundance=s.abundance,
                   is_negative_control=s.is_negative_control)


class AlertValidationView(BaseModel):
    """A card's validation summary; further summary keys pass through.

    ``label`` is the badge text and ``detail`` its explanation line, worded
    by ``validation_badge_text`` as the Dash card's badge words them (every
    tier shows the identity).
    """
    model_config = ConfigDict(extra="allow")

    status: str
    identity: float
    method: str
    n_validated: int
    n_samples: int
    label: str
    detail: str

    @classmethod
    def from_summary(cls, summary: Optional[dict]
                     ) -> Optional["AlertValidationView"]:
        """None when the summary gives no badge (None, "no_data", unknown)."""
        words = validation_badge_text(summary, show_identity=True)
        if words is None:
            return None
        return cls.model_validate(
            {**summary, "label": words.label, "detail": words.detail})


class AlertCardView(BaseModel):
    """One alert card.

    ``samples`` holds the first ``ALERT_CARD_SAMPLES_INLINE`` rows in the
    attribution order (reads, descending); ``sample_count`` counts all of
    them. ``attribution_taxid`` is the key of ``GET /alerts/{taxid}/samples``
    and is null when the card has no samples or shares its key with an
    earlier card. ``validation`` is null when the card shows no validation
    badge: validation never ran, or its status has none ("no_data").
    ``confidence_label`` and ``confidence_detail`` are the read-support
    words of the Dash cards (``read_support_label`` and
    ``READ_SUPPORT_TOOLTIP``; the Dash high-risk card writes the label in
    lower case), null where ``confidence`` is null.
    """
    tier: Tier
    name: str
    common_name: str
    taxid: Optional[int]
    reads: int
    abundance_pct: float
    confidence: Optional[str]
    confidence_label: Optional[str]
    confidence_detail: Optional[str]
    recommendation: Optional[str]
    samples: List[AlertSampleView]
    sample_count: int
    attribution_taxid: Optional[int]
    validation: Optional[AlertValidationView]
    ambiguous_with: List[str]

    @classmethod
    def from_card(cls, c: AlertCard) -> "AlertCardView":
        return cls(
            tier=c.tier, name=c.name, common_name=c.common_name,
            taxid=c.taxid, reads=c.reads, abundance_pct=c.abundance_pct,
            confidence=c.confidence,
            confidence_label=(read_support_label(c.confidence)
                              if c.confidence is not None else None),
            confidence_detail=(READ_SUPPORT_TOOLTIP
                               if c.confidence is not None else None),
            recommendation=c.recommendation,
            samples=[AlertSampleView.from_sample(s)
                     for s in c.samples[:ALERT_CARD_SAMPLES_INLINE]],
            sample_count=len(c.samples),
            attribution_taxid=c.attribution_taxid,
            validation=AlertValidationView.from_summary(c.validation),
            ambiguous_with=list(c.ambiguous_with),
        )


class AlertPanelView(BaseModel):
    """The cards shown and the counts of every hit, shown or not.

    ``overflow_count`` hits have no card (the display cap);
    ``overflow_names`` names the first three of them. ``error`` is set when
    the panel could not be built in full and, when the verdict is RESULTS
    UNREADABLE, carries the verdict's subtitle. An empty panel without an
    error does not say why it is empty; take the reason from the verdict.
    """
    cards: List[AlertCardView]
    total: int
    critical_count: int
    high_count: int
    watched_count: int
    overflow_count: int
    overflow_names: List[str]
    error: Optional[str]

    @classmethod
    def from_panel(cls, panel: AlertPanel) -> "AlertPanelView":
        return cls(
            cards=[AlertCardView.from_card(c) for c in panel.cards],
            total=panel.total,
            critical_count=panel.critical_count,
            high_count=panel.high_count,
            watched_count=panel.watched_count,
            overflow_count=panel.overflow_count,
            overflow_names=list(panel.overflow_names),
            error=panel.error,
        )


class AlertsResponse(BaseModel):
    epoch: int
    results_dir: str
    panel: AlertPanelView


class AlertSamplesResponse(BaseModel):
    epoch: int
    taxid: int
    samples: List[AlertSampleView]


#: The values of ``readiness_checker.Severity`` (pinned by a test).
SeverityName = Literal["critical", "warning", "info"]


class ReadinessCheckView(BaseModel):
    name: str
    passed: bool
    severity: SeverityName
    message: str


class ReadinessSummary(BaseModel):
    total: int
    passed: int
    failed: int
    critical_failures: int
    warnings: int


class ReadinessBadgeView(BaseModel):
    """What the readiness badge says: ``readiness_badge`` decides it.

    ``label`` is shown verbatim ("Ready", "2 blocking", "1 warning",
    "Unknown", "Not configured", "Checking..."); ``level`` is what a client
    colours and picks an icon for; ``note`` explains a badge with no checks.
    """
    label: str
    level: ReadinessLevel
    note: Optional[str] = None


class ReadinessResponse(BaseModel):
    """The readiness checklist as the readiness service last computed it.

    ``checked`` is False until a check has run; ``computed_at`` (seconds
    since the epoch) is then null. ``blocks_start`` is what the Start gate
    (``readiness_blocks_start``) would answer for the state the readiness
    service holds and the active configuration: the refusal reasons, or an
    empty list when a start would proceed. The dashboard's Start reads its
    tab's copy of the checklist, which follows the service on that tab's
    polling interval (10 s during a run, 60 s otherwise, paused while the
    tab is hidden), so the two answers can differ for up to that interval.
    ``badge`` is the label the Dash header shows for
    the same state; a state never computed has no checks and no error, so
    its badge is "Checking...".
    """
    epoch: int
    checked: bool
    ready: bool
    summary: ReadinessSummary
    checks: List[ReadinessCheckView]
    computed_at: Optional[float]
    error: Optional[str]
    blocks_start: List[str]
    badge: ReadinessBadgeView

    @classmethod
    def from_snapshot(cls, epoch: int, snapshot: ReadinessSnapshot,
                      blocks_start: List[str]) -> "ReadinessResponse":
        state = snapshot.state
        summary = state.get("summary") or {}
        return cls(
            epoch=epoch,
            checked=snapshot.checked,
            ready=bool(state.get("ready", False)),
            summary=ReadinessSummary(**{
                k: int(summary.get(k) or 0)
                for k in ReadinessSummary.model_fields}),
            checks=[ReadinessCheckView(
                name=c.get("name", ""), passed=bool(c.get("passed")),
                severity=c.get("severity"), message=c.get("message", ""))
                for c in state.get("checks") or []],
            computed_at=(state.get("computed_at") if snapshot.checked
                         else None),
            error=state.get("error"),
            blocks_start=list(blocks_start),
            badge=ReadinessBadgeView(**asdict(readiness_badge(state))),
        )


# --------------------------------------------------------------------------- #
# Organisms page
# --------------------------------------------------------------------------- #

OrganismsState = Literal["ok", "no_results", "no_output", "not_measured",
                         "error"]
ReadSupport = Literal["high", "moderate", "low", "none"]
BadgeLevel = Literal["validated", "partial", "failed", "no_data"]


class OrganismRowView(BaseModel):
    """One report row. ``abundance`` is a number for sorting and bars,
    ``abundance_text`` the page's wording of it."""
    taxid: int
    name: str
    rank: str
    reads: int
    abundance: float
    abundance_text: str
    read_support: ReadSupport
    watched: bool

    @classmethod
    def from_row(cls, r: OrganismRow) -> "OrganismRowView":
        return cls(**asdict(r))


class ValidationBadgeView(BaseModel):
    """One validation method's badge. ``method`` is "BLAST" or "minimap2"."""
    method: str
    level: BadgeLevel
    label: str
    detail: str

    @classmethod
    def from_badge(cls, b: ValidationBadge) -> "ValidationBadgeView":
        return cls(**asdict(b))


class WatchedRowView(BaseModel):
    """One watchlist entry. ``threat_level`` stays a plain string: the
    watchlist carries operator-defined levels beside the built-in ones.
    ``counted_taxid`` is the report taxid of the row the card counts (null
    when not detected); ``taxid`` the one the card is shown and opened by,
    null when no report taxid is known; ``entry_key`` the watchlist
    manager's key of the entry (as ``manager_key`` elsewhere), null for an
    entry the manager does not hold."""
    taxid: Optional[int]
    ncbi_taxid: int
    name: str
    detected: bool
    status_label: str
    reads: int
    abundance: float
    abundance_text: str
    read_support: ReadSupport
    rank_label: str
    threat_level: str
    threat_label: str
    threat_meaning: str
    annotation: str
    validation: List[ValidationBadgeView]
    counted_taxid: Optional[int] = None
    entry_key: Optional[int] = None

    @classmethod
    def from_row(cls, w: WatchedRow) -> "WatchedRowView":
        data = {k: v for k, v in vars(w).items() if k != "validation"}
        return cls(**data, validation=[
            ValidationBadgeView.from_badge(b) for b in w.validation])


class WatchedBannerView(BaseModel):
    headline: str
    names: List[str]
    more: Optional[str]
    footnote: str

    @classmethod
    def from_banner(cls, b: WatchedBanner) -> "WatchedBannerView":
        return cls(headline=b.headline, names=list(b.names), more=b.more,
                   footnote=b.footnote)


class OrganismsViewModel(BaseModel):
    """The Organisms page of one sample or of all samples together.

    ``state`` is "ok" or the reason there are no rows; in every other state
    ``title`` and ``message`` say why. ``rows`` holds what the filters can
    choose from, not what is shown (the page applies the filters).
    """
    sample: str
    state: OrganismsState
    title: str
    message: str
    total_reads: Optional[int]
    classification_rate: Optional[float]
    classification_rate_text: str
    organisms_found: int
    rows: List[OrganismRowView]
    watched: List[WatchedRowView]
    watched_detected: int
    watched_total: int
    watched_banner: Optional[WatchedBannerView]
    not_detected_caveat: Optional[str]
    notes: List[str]
    rank_labels: Dict[str, str]
    read_support_labels: Dict[str, str]
    read_support_tooltip: str
    validation_enabled: bool
    watchlist_failed: bool

    @classmethod
    def from_view(cls, v: OrganismsView) -> "OrganismsViewModel":
        return cls(
            sample=v.sample, state=v.state, title=v.title, message=v.message,
            total_reads=v.total_reads,
            classification_rate=v.classification_rate,
            classification_rate_text=v.classification_rate_text,
            organisms_found=v.organisms_found,
            rows=[OrganismRowView.from_row(r) for r in v.rows],
            watched=[WatchedRowView.from_row(w) for w in v.watched],
            watched_detected=v.watched_detected,
            watched_total=v.watched_total,
            watched_banner=(WatchedBannerView.from_banner(v.watched_banner)
                            if v.watched_banner else None),
            not_detected_caveat=v.not_detected_caveat,
            notes=list(v.notes), rank_labels=dict(v.rank_labels),
            read_support_labels=dict(v.read_support_labels),
            read_support_tooltip=v.read_support_tooltip,
            validation_enabled=v.validation_enabled,
            watchlist_failed=v.watchlist_failed)


class RankOption(BaseModel):
    code: str
    label: str


class OrganismFiltersView(BaseModel):
    """The page's filter defaults and limits, as Python holds them."""
    ranks_offered: List[RankOption]
    default_ranks: List[str]
    default_min_abundance: float
    min_abundance_max: float = 100.0
    default_top: int
    top_min: int
    top_max: int
    card_cap: int
    no_matches_title: str
    no_matches_message: str
    validation_legend: str
    no_rows_to_export: str

    @classmethod
    def current(cls) -> "OrganismFiltersView":
        return cls(
            ranks_offered=[RankOption(code=c, label=rank_plain_label(c))
                           for c in ORGANISM_RANKS_OFFERED],
            default_ranks=list(DEFAULT_RANKS),
            default_min_abundance=DEFAULT_MIN_ABUNDANCE,
            default_top=DEFAULT_TOP, top_min=TOP_MIN, top_max=TOP_MAX,
            card_cap=MAX_VISIBLE_CARDS, no_matches_title=NO_MATCHES_TITLE,
            no_matches_message=NO_MATCHES_MESSAGE,
            validation_legend=validation_label_legend(),
            no_rows_to_export=NO_ROWS_TO_EXPORT)


class OrganismsResponse(BaseModel):
    epoch: int
    results_dir: str
    filters: OrganismFiltersView
    view: OrganismsViewModel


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
    ``quality``, ``waiting`` (the waiting banner's sentence) and
    ``data_changed_at`` (when this server last saw the results change, not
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


class PathogenReportView(BaseModel):
    """The Pathogen Report of one organism; ``reads`` are of the selected
    sample (null: no row), ``read_support`` a band of them, not an interval;
    ``generated_at`` when it was built. From a watched card ``taxid`` is null
    and ``entry_key`` holds the card's key."""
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
    entry_key: Optional[int] = None

    @classmethod
    def from_report(cls, r: PathogenReport) -> "PathogenReportView":
        return cls.model_validate(asdict(r))


class PathogenReportResponse(BaseModel):
    """A report and the control that opened it: "alert" (an alert card, by
    its taxid), "organism" (an Organisms row, by its report taxid) or
    "watched" (a watched card, by its entry key). ``sample`` is the sample
    the reads are of ("All Samples": the aggregate)."""
    epoch: int
    results_dir: str
    opened_from: OpenedFrom
    sample: str
    report: PathogenReportView
