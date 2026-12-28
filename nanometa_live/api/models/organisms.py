"""The Organisms page responses."""

from dataclasses import asdict
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.core.taxonomy.ranks import rank_plain_label
from nanometa_live.core.utils.validation_levels import validation_label_legend
from nanometa_live.viewmodels.organisms import (
    DEFAULT_MIN_ABUNDANCE, DEFAULT_RANKS, DEFAULT_TOP, MAX_VISIBLE_CARDS,
    NO_MATCHES_MESSAGE, NO_MATCHES_TITLE, NO_ROWS_TO_EXPORT,
    ORGANISM_RANKS_OFFERED, TOP_MAX, TOP_MIN, OrganismRow, OrganismsView,
    ValidationBadge, WatchedBanner, WatchedRow)


OrganismsState = Literal["ok", "no_results", "no_output", "not_measured",
                         "error"]
ReadSupport = Literal["high", "moderate", "low", "none"]
BadgeLevel = Literal["validated", "partial", "failed", "no_data"]


class ValidationBadgeView(BaseModel):
    """One validation method's badge. ``method`` is "BLAST" or "minimap2".
    The detail of a result made on demand ends with when that was."""
    method: str
    level: BadgeLevel
    label: str
    detail: str

    @classmethod
    def from_badge(cls, b: ValidationBadge) -> "ValidationBadgeView":
        return cls(**asdict(b))


class OrganismRowView(BaseModel):
    """One report row. ``abundance`` is a number for sorting and bars,
    ``abundance_text`` the page's wording of it. ``validation`` holds the
    organism's result, empty without one and for a watched row, whose
    result is on its own card; ``can_validate`` says whether Validate is
    offered for it, not whether a validation can start now."""
    taxid: int
    name: str
    rank: str
    reads: int
    abundance: float
    abundance_text: str
    read_support: ReadSupport
    watched: bool
    validation: List[ValidationBadgeView]
    can_validate: bool

    @classmethod
    def from_row(cls, r: OrganismRow) -> "OrganismRowView":
        data = {k: v for k, v in vars(r).items() if k != "validation"}
        return cls(**data, validation=[
            ValidationBadgeView.from_badge(b) for b in r.validation])


class WatchedRowView(BaseModel):
    """One watchlist entry. ``threat_level`` stays a plain string: the
    watchlist carries operator-defined levels beside the built-in ones.
    ``counted_taxid`` is the report taxid of the row the card counts (null
    when not detected); ``taxid`` the one the card is shown and opened by,
    null when no report taxid is known; ``entry_key`` the watchlist
    manager's key of the entry (as ``manager_key`` elsewhere), null for an
    entry the manager does not hold; ``entry_id`` the entry's stable id, which
    names it in a request, null with ``entry_key``; ``can_validate`` whether Validate is
    offered for a detected entry, by its ``counted_taxid``."""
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
    entry_id: Optional[str] = None
    can_validate: bool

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
    ``watch_ranks`` are the ranks the Watch star adds (species and below): it
    is offered for a row of one of them, and for one that is watched. A
    family or genus is added on the Watchlist page.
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
    watch_ranks: List[str]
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
            watch_ranks=list(v.watch_ranks),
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
