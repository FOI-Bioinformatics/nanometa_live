"""The Watchlist page's pieces (plan 4d).

The builders ``gather_watchlist`` and ``list_entries`` assemble the page
from: the stats bar, the watchlist files (with the files that failed
validation), the Kraken2 mapping badge, the name lookup's details, one
entry as the table shows it and the genome status of an entry. Each reads
what it is handed; none changes the watchlist.

Plain functions; no pydantic (the Dash app imports this module).
"""

from __future__ import annotations

import logging
from typing import List, Optional, Sequence, Tuple

from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
from nanometa_live.core.watchlist.watchlist_manager import WatchlistEntry
from nanometa_live.viewmodels.watchlist_texts import (
    _SOURCE_LABELS,
    _THREAT_ORDER,
    BLAST_LABELS,
    BUILTIN_ORDER,
    EDITABLE,
    GENOME_LABELS,
    INVALID_FILES_SHOWN,
    MAPPING_LABELS,
    NOT_VALIDATED_LABEL,
    VALIDATED_LABEL,
    https_link,
    safe_problem,
)
from nanometa_live.viewmodels.watchlist_views import (
    EntryView,
    InvalidFileView,
    ListView,
    VerificationView,
    WatchlistStats,
)

logger = logging.getLogger(__name__)


def _stats(entries: Sequence[WatchlistEntry]) -> WatchlistStats:
    active = [e for e in entries if getattr(e, "enabled", True)]
    levels = {level: 0 for level in _THREAT_ORDER}
    for entry in active:
        level = entry.threat_level.value
        if level in levels:
            levels[level] += 1
    return WatchlistStats(
        total=len(entries), active=len(active),
        validated=sum(1 for e in active if e.validated),
        critical=levels["critical"], high=levels["high"],
        moderate=levels["moderate"], low=levels["low"])


def _invalid_files(loader) -> List[InvalidFileView]:
    try:
        return [InvalidFileView(file_name=str(name),
                                problem=safe_problem(problem, str(name)))
                for name, problem in loader.find_invalid_watchlist_files()]
    except Exception:
        logger.exception("The invalid watchlist files could not be listed")
        return []


def _invalid_sentence(invalid: Sequence[InvalidFileView]) -> Optional[str]:
    if not invalid:
        return None
    count = len(invalid)
    sentence = (f"{count} watchlist file{'s' if count != 1 else ''} failed "
                f"validation and may be skipped or load incompletely.")
    if count > INVALID_FILES_SHOWN:
        sentence += f" The first {INVALID_FILES_SHOWN} are listed."
    return sentence


def _lists(manager, invalid: Sequence[InvalidFileView]) -> List[ListView]:
    """The watchlist files: built-in in quick-start order (others after, in
    discovery order), then the project's and the operator's lists."""
    problems = {f.file_name: f.problem for f in invalid}
    order = {list_id: i for i, list_id in enumerate(BUILTIN_ORDER)}
    available = manager.get_available_watchlists()
    builtin = [wl for wl in available if wl.get("source") == "builtin"]
    custom = [wl for wl in available if wl.get("source") in ("user", "project")]
    builtin.sort(key=lambda wl: order.get(wl.get("id", ""), 999))
    views = []
    for wl in builtin + custom:
        source = str(wl.get("source") or "builtin")
        path = str(wl.get("file_path") or "")
        file_name = path.replace("\\", "/").rsplit("/", 1)[-1] if path else ""
        problem = problems.get(file_name)
        views.append(ListView(
            list_id=str(wl.get("id", "")),
            name=str(wl.get("name") or wl.get("id", "")),
            description=str(wl.get("description") or ""),
            kind="builtin" if source == "builtin" else "custom",
            source=source,
            source_label=_SOURCE_LABELS.get(source, source.title()),
            enabled=bool(wl.get("enabled")),
            entry_count=int(wl.get("pathogen_count") or 0),
            deletable=source == "user",
            file_name=file_name,
            invalid_sentence=(f"This file failed validation and may load "
                              f"incompletely: {problem}") if problem else None,
        ))
    return views


def _mapping_collection(mapping):
    if mapping is not None:
        return mapping
    try:
        from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
        return get_mapping_collection()
    except Exception:
        logger.debug("No taxid mapping collection", exc_info=True)
        return None


def _index_missing(collection) -> bool:
    """Dash's banner: no mapping is loaded at all."""
    return collection is None or not getattr(collection, "mappings", None)


def _mapping(entry: WatchlistEntry, collection) -> Tuple[str, Optional[str], Optional[int]]:
    """(state, database name, database taxid) of Dash's mapping badge.

    Looked up by the NCBI taxid in the loaded collection, as Dash does; an
    operator-declared database taxid with no mapping is "operator_set".
    """
    info = None
    taxid = entry.taxid
    if collection is not None and taxid:
        try:
            info = collection.get_mapping(taxid)
        except Exception:
            info = None
    if info is None:
        if entry.db_taxid:
            return "operator_set", None, int(entry.db_taxid)
        return "unknown", None, None
    method = getattr(info, "match_method", "") or ""
    db_taxid = getattr(info, "db_taxid", None)
    db_name = getattr(info, "db_name", None) or None
    if method == "operator_db_taxid":
        state = "operator_set"
    elif method == "operator_db_taxid_absent":
        state = "declared_absent"
    else:
        confidence = getattr(info, "confidence", None)
        state = getattr(confidence, "value", confidence) or "unknown"
        if state not in MAPPING_LABELS:
            state = "unknown"
    return state, db_name, int(db_taxid) if db_taxid else None


def _verification(entry: WatchlistEntry) -> Optional[VerificationView]:
    if not entry.validated:
        return None
    return VerificationView(
        date=entry.validation_date, scientific_name=entry.api_sciname,
        common_name=entry.api_commonname, rank=entry.api_rank,
        lineage=[str(t) for t in (entry.lineage or [])],
        gtdb_taxonomy=entry.gtdb_taxonomy, ncbi_link=https_link(entry.ncbi_link),
        gtdb_link=https_link(entry.gtdb_link))


def _entry_lists(entry: WatchlistEntry) -> List[str]:
    return sorted({str(w) for w in (set(entry.watchlist_ids or ())
                                    | {entry.watchlist_id}) if w})


def _entry_view(entry: WatchlistEntry, *, entry_id: str, collection,
                custom: bool, removable: bool, on_watchlist: bool = True,
                genome: Optional[Tuple[bool, bool]] = None) -> EntryView:
    level = entry.threat_level.value
    info = threat_level_info(level)
    bsl = entry.bsl_level.value if entry.bsl_level else None
    state, db_name, db_taxid = _mapping(entry, collection)
    has_genome, has_blast = genome if genome is not None else (None, None)
    return EntryView(
        entry_id=entry_id,
        name=entry.name or "Unknown",
        common_name=entry.common_name or "",
        taxid=int(entry.taxid) if is_real_ncbi_taxid(entry.taxid) else None,
        db_taxid=int(entry.db_taxid) if entry.db_taxid else None,
        threat_level=level,
        threat_label=info["label"],
        threat_meaning=info["meaning"],
        bsl_level=bsl,
        bsl_label=f"BSL-{bsl}" if bsl else "N/A",
        alert_threshold=int(entry.alert_threshold),
        category=entry.category or None,
        organism_type=entry.organism_type,
        annotation=entry.annotation or "",
        notes=entry.notes or "",
        enabled=bool(entry.enabled) and on_watchlist,
        on_watchlist=on_watchlist,
        custom=custom,
        removable=removable,
        list_ids=_entry_lists(entry),
        validated=bool(entry.validated),
        validation_label=VALIDATED_LABEL if entry.validated else NOT_VALIDATED_LABEL,
        verification=_verification(entry),
        mapping_state=state,
        mapping_label=MAPPING_LABELS[state],
        mapping_db_name=db_name,
        mapping_db_taxid=db_taxid,
        has_genome=has_genome,
        has_blast_db=has_blast,
        genome_label=GENOME_LABELS[has_genome] if has_genome is not None else None,
        # Dash shows the BLAST database only beside a downloaded genome.
        blast_label=BLAST_LABELS[bool(has_blast)] if has_genome else None,
        editable_fields=list(EDITABLE),
    )


def _genome_status(genome_manager, taxid: Optional[int]
                   ) -> Optional[Tuple[bool, bool]]:
    """(has genome, has BLAST database) for an NCBI taxid; (False, False)
    for an entry without one; raises when the manager cannot be read."""
    if not taxid:
        return False, False
    has_genome = bool(genome_manager.has_genome(taxid))
    return has_genome, bool(has_genome and genome_manager.has_blast_db(taxid))


def _genome_manager(genome_manager):
    if genome_manager is not None:
        return genome_manager
    from nanometa_live.core.utils.genome_manager import get_genome_manager
    return get_genome_manager()
