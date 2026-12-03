"""Watchlist responses (plan 4d, Tasks 7 and 8): ``GET /watchlist``,
``GET /watchlist/lists/{list_id}/entries`` and the answers of the write
routes (``WatchlistChanged``, ``WatchlistRefusal``).

Every count, word and state is decided in ``viewmodels/watchlist.py``;
these models carry it. An entry is named by its stable ``entry_id``, which
the write routes take; a list by its ``list_id`` (the file's stem) and its
file name, never its path.
"""

from dataclasses import asdict
from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels import watchlist as wv

WatchlistState = Literal["ok", "error"]
WatchlistShow = Literal["all", "on", "off"]
WatchlistListKind = Literal["builtin", "custom"]
WatchlistListSource = Literal["builtin", "user", "project"]
WatchlistThreatLevel = Literal["critical", "high", "moderate", "low"]
#: The Kraken2 mapping status of an entry (Dash's database-match badge).
WatchlistMappingState = Literal["exact", "fuzzy", "manual", "partial",
                                "unmapped", "unknown", "operator_set",
                                "declared_absent"]


class WatchlistStatsView(BaseModel):
    """The stats bar: every entry, the switched-on ones, the switched-on
    ones whose name was looked up, and the switched-on ones per threat
    level."""
    total: int
    active: int
    validated: int
    critical: int
    high: int
    moderate: int
    low: int


class WatchlistListView(BaseModel):
    """One watchlist file. ``deletable`` only for an operator's import;
    ``invalid_sentence`` when the file failed validation."""
    list_id: str
    name: str
    description: str
    kind: WatchlistListKind
    source: WatchlistListSource
    source_label: str
    enabled: bool
    entry_count: int
    deletable: bool
    file_name: str
    invalid_sentence: Optional[str]


class WatchlistInvalidFileView(BaseModel):
    """A watchlist file that failed validation, and its first problem."""
    file_name: str
    problem: str


class WatchlistVerificationView(BaseModel):
    """What a name lookup recorded on an entry."""
    date: Optional[str]
    scientific_name: Optional[str]
    common_name: Optional[str]
    rank: Optional[str]
    lineage: List[str]
    gtdb_taxonomy: Optional[str]
    ncbi_link: Optional[str]
    gtdb_link: Optional[str]


class WatchlistEntryView(BaseModel):
    """One entry (``viewmodels.watchlist.EntryView``).

    ``common_name`` to ``enabled`` are the values the edit dialog opens
    with. ``on_watchlist`` is false for an entry of a list that is switched
    off. ``custom``: a custom species; ``removable``: Remove is offered.
    ``has_genome``/``has_blast_db`` are null when they were not read.
    """
    entry_id: str
    name: str
    common_name: str
    taxid: Optional[int]
    db_taxid: Optional[int]
    threat_level: WatchlistThreatLevel
    threat_label: str
    threat_meaning: str
    bsl_level: Optional[int]
    bsl_label: str
    alert_threshold: int
    category: Optional[str]
    organism_type: Optional[str]
    annotation: str
    notes: str
    enabled: bool
    on_watchlist: bool
    custom: bool
    removable: bool
    list_ids: List[str]
    validated: bool
    validation_label: str
    verification: Optional[WatchlistVerificationView]
    mapping_state: WatchlistMappingState
    mapping_label: str
    mapping_db_name: Optional[str]
    mapping_db_taxid: Optional[int]
    has_genome: Optional[bool]
    has_blast_db: Optional[bool]
    genome_label: Optional[str]
    blast_label: Optional[str]
    editable_fields: List[str]

    @classmethod
    def from_view(cls, view: wv.EntryView) -> "WatchlistEntryView":
        return cls.model_validate(asdict(view))


class WatchlistQueryView(BaseModel):
    """The query the page was computed for, after normalisation."""
    q: str
    page: int
    show: WatchlistShow


class WatchlistResponse(BaseModel):
    """``GET /watchlist``: the Watchlist page.

    ``state`` ``error`` with ``message`` (naming an exception's type only)
    when the watchlist cannot be read. ``entries`` is one page of the
    entries matching ``query`` (``page`` of ``pages``, ``page_size`` per
    page, ``total_matches`` in all); ``empty_sentence`` when none match.
    ``version`` is the watchlist service's. ``startup_note``: what boot
    found, until the operator dismisses it; ``shared_note``: another
    instance on the project changed the watchlist; ``index_missing_sentence``:
    the taxonomy index has not been built; ``genome_note``: the genome
    column could not be read; ``validation_note``: validation targets are
    taken at Start.
    """
    state: WatchlistState
    message: Optional[str]
    stats: WatchlistStatsView
    lists: List[WatchlistListView]
    invalid_files: List[WatchlistInvalidFileView]
    invalid_files_sentence: Optional[str]
    entries: List[WatchlistEntryView]
    query: WatchlistQueryView
    page: int
    pages: int
    page_size: int
    total_matches: int
    empty_sentence: Optional[str]
    version: str
    startup_note: Optional[str]
    shared_note: Optional[str]
    index_missing_sentence: Optional[str]
    genome_note: Optional[str]
    validation_note: str
    offline: bool

    @classmethod
    def from_view(cls, view: wv.WatchlistPageView) -> "WatchlistResponse":
        return cls.model_validate(asdict(view))


class WatchlistListEntriesResponse(BaseModel):
    """``GET /watchlist/lists/{list_id}/entries``: the entries of one
    watchlist file in the file's order; ``message`` (and no entries) when
    they could not be read."""
    list_id: str
    name: str
    version: str
    entries: List[WatchlistEntryView]
    message: Optional[str]


#: Why a watchlist change was refused (``core/watchlist/service.py``'s
#: outcome codes; ``invalid`` also for a request body that cannot be read).
WatchlistRefusalCode = Literal[
    "invalid", "unknown_entry", "unknown_list", "not_custom", "builtin_list",
    "changed_since_opened", "not_saved"]


class WatchlistChanged(BaseModel):
    """200 from a watchlist write route: the change was made and saved.
    ``version`` is the watchlist service's after it; ``sentence`` says what
    changed."""
    version: str
    sentence: str


class WatchlistRefusal(BaseModel):
    """409 from a watchlist write route: nothing was changed. ``detail``
    says why (an exception is named by its type only); ``current`` is the
    entry as the watchlist holds it now, for ``changed_since_opened``
    only."""
    code: WatchlistRefusalCode
    title: str
    detail: str
    current: Optional[WatchlistEntryView] = None
