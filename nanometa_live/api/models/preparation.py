"""The Preparation page's response (plan 4e, Task 7): ``GET /preparation``.

Every count, word and state is decided in ``viewmodels/preparation.py``;
these models carry it. Readable from another computer: the database is
named by its folder, a genome by its genome taxid, and no field holds a
server path.
"""

from dataclasses import asdict
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.preparation_views import PreparationView

PreparationState = Literal["ok", "error"]
PrepStageName = Literal["verify_db", "build_index", "generate_mappings",
                        "download_genomes", "build_blast_dbs",
                        "cache_taxonomy", "check_tools", "readiness_check"]
PrepLevel = Literal["done", "warnings", "failed", "skipped", "cancelled"]
GenomeListShow = Literal["missing", "present"]


class PrepStageRecordView(BaseModel):
    """A stage's last record, written by whichever process ran it (a
    ``/v2`` job, a Dash worker or ``nanometa-prepare``)."""
    level: PrepLevel
    sentence: str
    details: List[str]
    counts: Dict[str, int]
    finished_at: str


class PrepStageView(BaseModel):
    """One stage: ``record`` is None when it never ran (``status_label``
    "Not run"); ``fact`` is what is on disk for it."""
    stage: PrepStageName
    label: str
    record: Optional[PrepStageRecordView]
    status_label: str
    fact: Optional[str]


class PrepDatabaseView(BaseModel):
    """The configured Kraken2 database by its folder name, its profile (of
    the loaded taxid mappings; None before a scan), the operator's override,
    the mapping counts and what the watchlist cannot be screened for."""
    configured: bool
    name: Optional[str]
    complete: bool
    profile_label: Optional[str]
    detected_by: Optional[str]
    overridden: bool
    taxids_are_ncbi: Optional[bool]
    nomenclature: Optional[Literal["ncbi", "gtdb", "unknown"]]
    type_text: str
    mapped: int
    unmapped: int
    total: int
    mapping_count_text: str
    last_scan_at: Optional[str]
    coverage_summary: Optional[str]
    coverage_warnings: List[str]


class PrepGenomeCountsView(BaseModel):
    """The switched-on watchlist's genomes: ``wanted`` in all, ``present``,
    ``missing``, present with a BLAST database, and the present genomes'
    size."""
    wanted: int
    present: int
    missing: int
    with_blast: int
    size_bytes: int
    size_text: str


class PrepGenomeRowView(BaseModel):
    """One organism of a genome list, named by its genome taxid (the
    database taxid where the entry carries one). Only a present genome
    carries ``source``, ``kingdom``, ``accession``, ``blast`` and
    ``size_text``."""
    name: str
    genome_taxid: int
    source: Optional[str]
    kingdom: Optional[str]
    accession: Optional[str]
    blast: Optional[bool]
    size_text: Optional[str]


class PrepGenomesView(BaseModel):
    """The counts and one page (``page`` of ``pages``, ``page_size`` rows)
    of the missing or the present list (``show``); ``empty_sentence`` when
    the list is empty."""
    counts: PrepGenomeCountsView
    show: GenomeListShow
    page: int
    pages: int
    page_size: int
    total_rows: int
    rows: List[PrepGenomeRowView]
    empty_sentence: Optional[str]


class PrepToolView(BaseModel):
    """A tool preparation runs on this computer; its path is not sent."""
    tool: str
    label: str
    purpose: str
    found: bool


class PrepRunningView(BaseModel):
    """The preparation that holds the installation's lock: where it was
    started (``holder``), what runs and the sentence a refused start
    states."""
    holder: str
    what: str
    sentence: str


class PrepDeleteAllView(BaseModel):
    """What Delete All deletes: every genome in the cache (``count``), of
    which ``outside_watchlist`` belong to no switched-on organism."""
    count: int
    outside_watchlist: int
    sentence: str


class PreparationResponse(BaseModel):
    """``GET /preparation``: the Preparation page.

    ``state`` ``error`` with ``message`` (naming an exception's type only)
    when the page cannot be read. ``delete_refused`` is the sentence a
    delete is refused with now (an analysis running or starting, or an
    on-demand validation running), else None. ``running`` names the
    preparation in progress, else None.
    """
    state: PreparationState
    message: Optional[str]
    stages: List[PrepStageView]
    database: Optional[PrepDatabaseView]
    genomes: Optional[PrepGenomesView]
    tools: List[PrepToolView]
    offline: bool
    running: Optional[PrepRunningView]
    delete_all: Optional[PrepDeleteAllView]
    delete_refused: Optional[str]

    @classmethod
    def from_view(cls, view: PreparationView) -> "PreparationResponse":
        return cls.model_validate(asdict(view))
