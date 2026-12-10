"""The Preparation page (plan 4e, Task 7; design decisions 2, 6, 9, 13).

``gather_preparation`` decides, once for Dash and the ``/v2`` page, what
the page states:

- the eight stages in order, each with its last record (written by
  whichever process ran it: a ``/v2`` job, a Dash worker or
  ``nanometa-prepare``) or "Not run", beside what is on disk for it;
- the configured database, named by its folder only, with its profile,
  the operator's override, the taxid mappings and the coverage warnings;
- the switched-on watchlist's genomes (F4, F5): counts, and one page of
  25 of the missing or the present list;
- the tools preparation runs here, offline mode and the preparation that
  holds the installation's lock (never taken: ``current_holder``);
- what Delete All deletes (F6) and why a delete is refused now (D13).

Readable from another computer: no sentence, row or field names a server
path. The view never raises: a failure is its ``error`` state naming the
exception's type, logged once. It reads the genome manager without a scan
(``preparation_genomes``) and takes no lock.

Plain dataclasses and functions; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import preparation_state
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, StageRecord)
from nanometa_live.viewmodels import preparation_genomes as pg
from nanometa_live.viewmodels import preparation_texts as texts
from nanometa_live.viewmodels.preparation_views import (
    DatabaseView, DeleteAllView, GenomeCountsView, GenomeRowView,
    GenomesView, PreparationView, RunningView, StageRecordView, StageView,
    ToolView)

logger = logging.getLogger(__name__)

__all__ = ["gather_preparation", "error_preparation_view",
           "normalise_preparation_query", "log_failure_once",
           "delete_all_view", "offline_mode"]

_PAGE_TEXT = re.compile(r"[0-9]+")
#: A page text of more digits than this is past the last page.
_PAGE_DIGITS = 9
_PAST_THE_END = 10 ** _PAGE_DIGITS

_logged: set = set()
_LOGGED_MAX = 64


def log_failure_once(what: str, exc: BaseException,
                     level: int = logging.ERROR) -> None:
    """Log ``what`` once per distinct exception type and message (a page
    polled every few seconds would repeat it); the traceback goes to
    DEBUG."""
    key = (what, type(exc).__name__, str(exc))
    if key not in _logged:
        if len(_logged) >= _LOGGED_MAX:
            _logged.clear()
        _logged.add(key)
        logger.log(level, "%s: %s: %s", what, type(exc).__name__, exc)
    logger.debug("%s", what, exc_info=exc)


# --------------------------------------------------------------------------- #
# Queries
# --------------------------------------------------------------------------- #

def normalise_preparation_query(page: Any, show: Any) -> Tuple[int, str]:
    """``(page, show)`` as applied; nothing is refused. ``page`` is a whole
    number of ASCII digits from 1 up (surrounding whitespace allowed),
    anything else 1; a number past the last page (any text of more than nine
    digits included) is clamped when the page is computed. ``show`` is ``missing`` or ``present`` (case and surrounding
    whitespace ignored), anything else ``missing``."""
    number = 1
    if isinstance(page, int) and not isinstance(page, bool):
        number = page if page >= 1 else 1
    elif isinstance(page, str):
        text = page.strip()
        if _PAGE_TEXT.fullmatch(text):
            # A text longer than any page count is past the end: clamped to
            # the last page, never parsed (int() refuses over 4,300 digits).
            number = (max(int(text), 1) if len(text) <= _PAGE_DIGITS
                      else _PAST_THE_END)
    chosen = show.strip().lower() if isinstance(show, str) else ""
    if chosen not in texts.SHOW_CHOICES:
        chosen = texts.SHOW_CHOICES[0]
    return number, chosen


def offline_mode(config: Mapping[str, Any]) -> bool:
    """Whether ``config`` asks for offline mode (a text "true", "yes" or
    "1" counts)."""
    value = (config or {}).get("offline_mode")
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def error_preparation_view(message: str, *, offline: bool = False
                           ) -> PreparationView:
    return PreparationView(
        state="error", message=message, stages=[], database=None,
        genomes=None, tools=[], offline=offline, running=None,
        delete_all=None, delete_refused=None)


def gather_preparation(*, config: Mapping[str, Any],
                       status: Optional[Mapping[str, Any]],
                       page: Any = 1, show: Any = "missing",
                       entries: Optional[Sequence[Mapping[str, Any]]] = None,
                       genome_manager=None) -> PreparationView:
    """The Preparation page for ``config`` while the backend reports
    ``status``. ``entries`` (the watchlist snapshot) and ``genome_manager``
    default to the live ones. Never raises."""
    offline = offline_mode(config)
    try:
        return _gather(dict(config or {}), status or {}, page, show,
                       entries, genome_manager, offline)
    except Exception as exc:  # a state the page can describe
        log_failure_once("The preparation view could not be built", exc)
        return error_preparation_view(
            texts.READ_FAILED.format(kind=type(exc).__name__),
            offline=offline)


def _gather(config: Dict[str, Any], status: Mapping[str, Any], page: Any,
            show: Any, entries, genome_manager, offline: bool
            ) -> PreparationView:
    paths = NanometaPaths.from_config(config)
    if entries is None:
        from nanometa_live.core.watchlist.snapshot import (
            watchlist_entries_snapshot)
        entries = watchlist_entries_snapshot(config)
    manager = (genome_manager if genome_manager is not None
               else _genome_manager(config, paths))
    metadata = pg.cached_metadata(manager)
    count = pg.count_genomes(entries, manager, metadata)
    number, chosen = normalise_preparation_query(page, show)
    genomes = _genomes_section(count, metadata, manager, number, chosen)
    database, db_facts = _database_section(config)
    tools = _tools()
    return PreparationView(
        state="ok", message=None,
        stages=_stages(paths, db_facts, count, tools),
        database=database, genomes=genomes, tools=tools, offline=offline,
        running=_running(paths.data_dir),
        delete_all=delete_all_view(entries, metadata),
        delete_refused=texts.delete_refusal(status, paths.data_dir))


def _genome_manager(config: Mapping[str, Any], paths: NanometaPaths):
    """The genome cache of the folder preparation uses (the configured
    genome folder, else the data folder, as ``after_preparation`` and the
    preparer), read without constructing a manager (``genome_cache``)."""
    return pg.genome_cache(config.get("genome_cache_dir")
                           or str(paths.data_dir))


def delete_all_view(entries: Sequence[Mapping[str, Any]],
                    metadata: Mapping[int, Any]) -> DeleteAllView:
    """What Delete All deletes (F6), for the view and Dash's dialog."""
    count, outside = pg.delete_all_counts(entries, metadata)
    return DeleteAllView(count=count, outside_watchlist=outside,
                         sentence=texts.delete_all_sentence(count, outside))


# --------------------------------------------------------------------------- #
# Genomes
# --------------------------------------------------------------------------- #

def _genomes_section(count: pg.GenomeCount, metadata: Mapping[int, Any],
                     manager, page: int, show: str) -> GenomesView:
    counts = GenomeCountsView(
        wanted=count.wanted, present=len(count.present),
        missing=len(count.missing), with_blast=count.with_blast,
        size_bytes=count.size_bytes, size_text=pg.size_text(count.size_bytes))
    chosen = count.missing if show == "missing" else count.present
    pages = max(1, math.ceil(len(chosen) / texts.PAGE_SIZE))
    page = min(page, pages)
    start = (page - 1) * texts.PAGE_SIZE
    rows = [_row(taxid, entry, metadata, manager, show)
            for taxid, entry in chosen[start:start + texts.PAGE_SIZE]]
    empty = None
    if not chosen:
        if not count.wanted:
            empty = texts.NO_ORGANISM_SWITCHED_ON
        elif show == "missing":
            empty = texts.ALL_GENOMES_PRESENT
        else:
            empty = texts.NO_GENOME_PRESENT
    return GenomesView(counts=counts, show=show, page=page, pages=pages,
                       page_size=texts.PAGE_SIZE, total_rows=len(chosen),
                       rows=rows, empty_sentence=empty)


def _row(taxid: int, entry: Mapping[str, Any], metadata: Mapping[int, Any],
         manager, show: str) -> GenomeRowView:
    name = pg.entry_name(entry, taxid)
    if show == "missing":
        return GenomeRowView(name=name, genome_taxid=taxid, source=None,
                             kingdom=None, accession=None, blast=None,
                             size_text=None)
    fields = pg.present_row_fields(taxid, metadata.get(taxid),
                                   manager.has_blast_db(taxid))
    return GenomeRowView(name=name, genome_taxid=taxid, **fields)


# --------------------------------------------------------------------------- #
# The database
# --------------------------------------------------------------------------- #

def _database_section(config: Mapping[str, Any]
                      ) -> Tuple[DatabaseView, Dict[str, Optional[str]]]:
    """The database view and the on-disk facts of the three stages that
    read the database (verify, index, mappings)."""
    kraken_db = str(config.get("kraken_db") or "").strip()
    if not kraken_db:
        facts = dict.fromkeys(("verify_db", "build_index",
                               "generate_mappings"), texts.NO_DATABASE)
        return _database_view(None, False, None), facts
    name = Path(kraken_db.rstrip("/\\")).name or None
    from nanometa_live.core.utils.kraken_utils import check_kraken_db
    if not os.path.isdir(kraken_db):
        facts = dict.fromkeys(("verify_db", "build_index",
                               "generate_mappings"), texts.DATABASE_MISSING)
        return _database_view(name, False, None), facts
    complete, missing = check_kraken_db(kraken_db)
    facts: Dict[str, Optional[str]] = {
        "verify_db": (texts.DATABASE_COMPLETE if complete
                      else texts.database_incomplete(missing))}
    from nanometa_live.core.taxonomy.live_mappings import database_hash
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env
    db_hash = database_hash(kraken_db)
    folder = Path(get_mappings_dir_from_env())
    has_index = bool(db_hash) and (folder / f"{db_hash}_index.json").exists()
    facts["build_index"] = texts.INDEX_PRESENT if has_index else texts.INDEX_ABSENT
    collection = _live_collection(db_hash)
    if collection is not None:
        facts["generate_mappings"] = texts.mappings_present(
            len(collection.mappings))
    elif db_hash and (folder / f"{db_hash}_mappings.json").exists():
        facts["generate_mappings"] = texts.MAPPINGS_PRESENT
    else:
        facts["generate_mappings"] = texts.MAPPINGS_ABSENT
    return _database_view(name, complete, collection), facts


def _live_collection(db_hash: str):
    """The process's taxid mapping collection when it is this database's."""
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_collection)
    collection = get_mapping_collection()
    if collection is None:
        return None
    held = getattr(collection, "database_hash", "") or ""
    if held and db_hash and held != db_hash:
        return None
    return collection


def _database_view(name: Optional[str], complete: bool,
                   collection) -> DatabaseView:
    profile = getattr(collection, "profile", None) if collection else None
    label = profile.display_label if profile is not None else None
    detected_by = (profile.detected_by or None) if profile is not None else None
    overridden = bool(profile.overridden) if profile is not None else False
    mapped = unmapped = total = 0
    summary, warnings, scanned_at = None, [], None
    if collection is not None:
        from nanometa_live.core.taxonomy.taxid_mapping import (
            MappingConfidence)
        mappings = list(collection.mappings.values())
        total = len(mappings)
        unmapped = sum(1 for m in mappings
                       if m.confidence == MappingConfidence.UNMAPPED)
        mapped = total - unmapped
        updated = getattr(collection, "updated_at", None)
        scanned_at = updated.isoformat() if updated is not None else None
        summary, warnings = _coverage(collection)
    return DatabaseView(
        configured=name is not None, name=name, complete=complete,
        profile_label=label, detected_by=detected_by, overridden=overridden,
        taxids_are_ncbi=(bool(profile.taxids_are_ncbi)
                         if profile is not None else None),
        nomenclature=(profile.nomenclature.value
                      if profile is not None else None),
        type_text=texts.database_type_text(label, overridden,
                                           detected_by or ""),
        mapped=mapped, unmapped=unmapped, total=total,
        mapping_count_text=texts.mapping_count_text(mapped, total, unmapped),
        last_scan_at=scanned_at, coverage_summary=summary,
        coverage_warnings=warnings)


def _coverage(collection) -> Tuple[Optional[str], List[str]]:
    """What the watchlist can be screened for against this database, from
    the live mappings (with the loaded taxonomy index's ranks when it is
    this database's). A failure is logged and states nothing."""
    from nanometa_live.core.taxonomy import taxid_mapping
    from nanometa_live.core.taxonomy.coverage import analyse_coverage
    try:
        mapper = getattr(taxid_mapping, "_mapper", None)
        index = getattr(mapper, "_index", None) if mapper is not None else None
        if index is not None and getattr(index, "database_path", None) != \
                getattr(collection, "database_path", None):
            index = None
        coverage = analyse_coverage(collection, index)
    except Exception as exc:
        log_failure_once("The watchlist coverage could not be analysed", exc,
                         logging.WARNING)
        return None, []
    genus_only = [f"{entry} (genus {genus})"
                  for entry, genus in coverage.genus_only]
    return coverage.summary(), texts.coverage_lines(
        coverage.absent, genus_only, coverage.ambiguous)


# --------------------------------------------------------------------------- #
# Stages, tools and what runs
# --------------------------------------------------------------------------- #

def _tools() -> List[ToolView]:
    return [ToolView(tool=tool, label=label, purpose=purpose,
                     found=shutil.which(tool) is not None)
            for tool, label, purpose in texts.TOOLS]


def _stages(paths: NanometaPaths, db_facts: Mapping[str, Optional[str]],
            count: pg.GenomeCount, tools: Sequence[ToolView]
            ) -> List[StageView]:
    records = preparation_state.read_records(paths.project_state)
    snapshot = paths.data_dir / "cache" / "taxonomy_snapshot.json"
    facts: Dict[str, Optional[str]] = dict(db_facts)
    facts.update({
        PrepStage.DOWNLOAD_GENOMES.value: texts.genomes_fact(
            len(count.present), count.wanted),
        PrepStage.BUILD_BLAST_DBS.value: texts.blast_fact(
            count.with_blast, len(count.present)),
        PrepStage.CACHE_TAXONOMY.value: (
            texts.TAXONOMY_PRESENT if snapshot.exists()
            else texts.TAXONOMY_ABSENT),
        PrepStage.CHECK_TOOLS.value: texts.tools_fact(
            sum(1 for t in tools if t.found), len(tools)),
        PrepStage.READINESS_CHECK.value: texts.READINESS_FACT,
    })
    views = []
    for stage in PrepStage:
        record = records.get(stage.value)
        views.append(StageView(
            stage=stage.value, label=STAGE_LABELS[stage],
            record=_record_view(record),
            status_label=texts.level_label(record.level if record else None),
            fact=facts.get(stage.value)))
    return views


def _record_view(record: Optional[StageRecord]) -> Optional[StageRecordView]:
    if record is None:
        return None
    return StageRecordView(level=record.level, sentence=record.sentence,
                           details=list(record.details),
                           counts=dict(record.counts),
                           finished_at=record.finished_at)


def _running(data_dir: Path) -> Optional[RunningView]:
    held = preparation_state.current_holder(data_dir)
    if held is None:
        return None
    holder, what = held
    return RunningView(holder=holder, what=what,
                       sentence=preparation_state.busy_sentence(holder, what))
