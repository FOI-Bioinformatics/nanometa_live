"""Watchlist responses (plan 4d, Tasks 7 to 9): ``GET /watchlist``,
``GET /watchlist/lists/{list_id}/entries``, the answers of the write
routes (``WatchlistChanged``, ``WatchlistRefusal``) and of the job routes
(``WatchlistJobStarted``, ``WatchlistJobRefusal``, ``GET
/watchlist/lookups/{job_id}``'s ``WatchlistLookupResponse``).

Every count, word and state is decided in ``viewmodels/watchlist.py``;
these models carry it. An entry is named by its stable ``entry_id``, which
the write routes take; a list by its ``list_id`` (the file's stem) and its
file name, never its path.
"""

from dataclasses import asdict
from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.jobs import JobState, JobView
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
    column could not be read; ``disable_all_sentence``: Disable All's
    confirmation; ``validation_note``: validation targets are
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
    disable_all_sentence: str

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
#: ``file_not_removed`` is the one partial change: a custom list was
#: switched off and its file could not be deleted. ``confirm_alert`` is a
#: question: the organism has a present alert, or the results could not be
#: read for one, and the same request with ``confirmed: true`` switches it
#: off.
WatchlistRefusalCode = Literal[
    "invalid", "unknown_entry", "unknown_list", "not_custom", "builtin_list",
    "changed_since_opened", "not_saved", "file_not_removed",
    "confirm_alert"]


class WatchlistChanged(BaseModel):
    """200 from a watchlist write route: the watchlist is as asked, and
    saved. ``version`` is the watchlist service's after it; ``sentence`` says
    what changed, or with ``changed`` false that the watchlist held this
    already and nothing was changed."""
    version: str
    sentence: str
    changed: bool


class WatchlistRefusal(BaseModel):
    """409 from a watchlist write route: nothing was changed, except under
    ``file_not_removed`` (the list was switched off, its file stays; the
    title says so). ``detail`` says why (an exception is named by its type
    only); ``current`` is the entry as the watchlist holds it now, for
    ``changed_since_opened`` only."""
    code: WatchlistRefusalCode
    title: str
    detail: str
    current: Optional[WatchlistEntryView] = None


#: Why an import, a verification or a lookup was not started.
WatchlistJobRefusalCode = Literal[
    "invalid", "invalid_name", "too_large", "builtin_collision", "exists",
    "no_databases", "unknown_entry", "no_entries", "busy", "no_service",
    "unexpected"]


class WatchlistJobStarted(BaseModel):
    """202 from ``POST /watchlist/imports``, ``/watchlist/verify`` or
    ``/watchlist/lookup``: the job was started; ``GET /jobs/{id}`` follows
    its progress and outcome sentence."""
    job: JobView


class WatchlistJobRefusal(BaseModel):
    """409: why no job was started; nothing was changed. ``exists`` is the
    replace offer: the same import with ``replace=true`` replaces the
    file."""
    code: WatchlistJobRefusalCode
    title: str
    detail: str


class LookupResult(BaseModel):
    """One candidate of a name lookup. ``taxid`` is NCBI's (null for a
    GTDB candidate); ``lineage`` is NCBI's lineage, or the GTDB taxonomy
    string's ranks."""
    source: Literal["ncbi", "gtdb"]
    taxid: Optional[int]
    name: str
    rank: Optional[str]
    lineage: List[str]
    link: Optional[str]


class WatchlistNcbiLookup(BaseModel):
    """The NCBI part of a lookup, as Add custom species records it."""
    taxid: int
    sciname: str
    commonname: str
    rank: str
    ncbi_link: str
    lineage: List[str]


class WatchlistGtdbLookup(BaseModel):
    """The GTDB part of a lookup, as Add custom species records it."""
    species: str
    gtdb_taxonomy: str
    gtdb_link: str


class WatchlistLookupRecord(BaseModel):
    """A lookup's result in the shape ``POST /watchlist/custom`` takes as
    ``lookup`` (Dash's ``api-lookup-result``)."""
    ncbi: Optional[WatchlistNcbiLookup]
    gtdb: Optional[WatchlistGtdbLookup]


class WatchlistLookupResponse(BaseModel):
    """``GET /watchlist/lookups/{job_id}`` (this machine only): the name
    looked up, the job's state, its sentence and, once it is done, the
    candidates and the record Add custom species takes. ``offline``: only
    cached data was searched."""
    job_id: str
    name: str
    state: JobState
    sentence: str
    candidates: List[LookupResult]
    lookup: Optional[WatchlistLookupRecord]
    offline: bool
