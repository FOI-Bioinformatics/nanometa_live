"""The Preparation view's types (plan 4e, Task 7).

Plain dataclasses; no pydantic (the Dash app imports this module). The
response models in ``api/models/preparation.py`` validate ``asdict`` of
these.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class StageRecordView:
    """A stage's last record (``StageRecord``), as written by whichever
    process ran it."""
    level: str
    sentence: str
    details: List[str]
    counts: Dict[str, int]
    finished_at: str


@dataclass(frozen=True)
class StageView:
    """One stage: its label, its last record (None when never run), the
    record's level label or "Not run", and what is on disk for it."""
    stage: str
    label: str
    record: Optional[StageRecordView]
    status_label: str
    fact: Optional[str]


@dataclass(frozen=True)
class DatabaseView:
    """The configured Kraken2 database, named by its folder only, its
    profile and override, the taxid mappings and the coverage warnings."""
    configured: bool
    name: Optional[str]
    complete: bool
    profile_label: Optional[str]
    detected_by: Optional[str]
    overridden: bool
    taxids_are_ncbi: Optional[bool]
    nomenclature: Optional[str]
    type_text: str
    mapped: int
    unmapped: int
    total: int
    mapping_count_text: str
    last_scan_at: Optional[str]
    coverage_summary: Optional[str]
    coverage_warnings: List[str]


@dataclass(frozen=True)
class GenomeCountsView:
    """The switched-on watchlist's genomes (F5): present, missing, present
    with a BLAST database, and the present genomes' size."""
    wanted: int
    present: int
    missing: int
    with_blast: int
    size_bytes: int
    size_text: str


@dataclass(frozen=True)
class GenomeRowView:
    """One organism of a genome list, named by its genome taxid (F4). The
    present list carries the cache's source, BLAST database and size; the
    missing list carries none of them."""
    name: str
    genome_taxid: int
    source: Optional[str]
    kingdom: Optional[str]
    accession: Optional[str]
    blast: Optional[bool]
    size_text: Optional[str]


@dataclass(frozen=True)
class GenomesView:
    counts: GenomeCountsView
    show: str
    page: int
    pages: int
    page_size: int
    total_rows: int
    rows: List[GenomeRowView]
    empty_sentence: Optional[str]


@dataclass(frozen=True)
class ToolView:
    """A tool preparation runs on this computer, without its path."""
    tool: str
    label: str
    purpose: str
    found: bool


@dataclass(frozen=True)
class RunningView:
    """The preparation that holds the installation's lock."""
    holder: str
    what: str
    sentence: str


@dataclass(frozen=True)
class DeleteAllView:
    """What Delete All deletes (F6)."""
    count: int
    outside_watchlist: int
    sentence: str


@dataclass(frozen=True)
class PreparationView:
    state: str
    message: Optional[str]
    stages: List[StageView]
    database: Optional[DatabaseView]
    genomes: Optional[GenomesView]
    tools: List[ToolView]
    offline: bool
    running: Optional[RunningView]
    delete_all: Optional[DeleteAllView]
    delete_refused: Optional[str]
