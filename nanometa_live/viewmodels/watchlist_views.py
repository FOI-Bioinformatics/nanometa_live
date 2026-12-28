"""The Watchlist page's view types (plan 4d).

The dataclasses ``gather_watchlist``, ``list_entries`` and ``entry_view``
answer with, and the error a list that no watchlist folder holds raises.
``nanometa_live.viewmodels.watchlist`` imports every name from here;
import them from there.

Plain dataclasses; no pydantic (the Dash app imports this module).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from nanometa_live.viewmodels.watchlist_texts import UNKNOWN_LIST

@dataclass(frozen=True)
class WatchlistStats:
    """The stats bar: every entry, the active (switched-on) ones, the active
    ones whose name was looked up, and the active ones per threat level."""
    total: int
    active: int
    validated: int
    critical: int
    high: int
    moderate: int
    low: int


@dataclass(frozen=True)
class ListView:
    """One watchlist file. ``kind`` is ``builtin`` (shipped with the
    program) or ``custom`` (the project's or the operator's folder);
    ``deletable`` only for an operator's import (``source`` ``user``), the
    one kind ``delete_list`` removes. ``invalid_sentence`` when the file
    failed validation."""
    list_id: str
    name: str
    description: str
    kind: str
    source: str
    source_label: str
    enabled: bool
    entry_count: int
    deletable: bool
    file_name: str
    invalid_sentence: Optional[str]


@dataclass(frozen=True)
class InvalidFileView:
    """A watchlist file that failed validation and its first problem."""
    file_name: str
    problem: str


@dataclass(frozen=True)
class VerificationView:
    """What a name lookup found (Dash's API details dialog)."""
    date: Optional[str]
    scientific_name: Optional[str]
    common_name: Optional[str]
    rank: Optional[str]
    lineage: List[str]
    gtdb_taxonomy: Optional[str]
    ncbi_link: Optional[str]
    gtdb_link: Optional[str]


@dataclass(frozen=True)
class EntryView:
    """One watchlist entry as the table (or a list's accordion) shows it.

    ``entry_id`` is the stable id every write route takes. ``taxid`` is the
    NCBI taxid (null for a name-only entry). The values the edit dialog
    opens with are ``common_name`` to ``enabled`` (``entry_values``).
    ``on_watchlist`` is false only for an entry of a list that is switched
    off (its switch can do nothing). ``custom``: a custom species;
    ``removable``: a custom species no switched-on list also holds (Remove
    is offered). ``has_genome``/``has_blast_db`` are null when they were not
    read (another page than the visible one, a list's accordion, or a
    genome manager that could not be read).
    """
    entry_id: str
    name: str
    common_name: str
    taxid: Optional[int]
    db_taxid: Optional[int]
    threat_level: str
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
    verification: Optional[VerificationView]
    mapping_state: str
    mapping_label: str
    mapping_db_name: Optional[str]
    mapping_db_taxid: Optional[int]
    has_genome: Optional[bool]
    has_blast_db: Optional[bool]
    genome_label: Optional[str]
    blast_label: Optional[str]
    editable_fields: List[str]


@dataclass(frozen=True)
class WatchlistQuery:
    """The query the page was computed for, after normalisation."""
    q: str
    page: int
    show: str


@dataclass(frozen=True)
class WatchlistPageView:
    """The Watchlist page. ``state`` is ``ok`` or ``error`` (``message``
    then says why, naming an exception's type only)."""
    state: str
    message: Optional[str]
    stats: WatchlistStats
    lists: List[ListView]
    invalid_files: List[InvalidFileView]
    invalid_files_sentence: Optional[str]
    entries: List[EntryView]
    query: WatchlistQuery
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
    #: Disable All's confirmation: how many switched-on organisms it stops
    #: screening (``stats.active``, every entry, not the search's rows).
    disable_all_sentence: str


class UnknownWatchlistList(LookupError):
    """``list_entries`` was asked for a list no watchlist folder holds."""

    def __init__(self, list_id: str):
        self.sentence = UNKNOWN_LIST.format(list_id=list_id)
        super().__init__(self.sentence)
