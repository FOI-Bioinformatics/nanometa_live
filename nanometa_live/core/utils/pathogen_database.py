"""
Pathogen Database for Nanometa Live.

Pre-configured lists of dangerous pathogens based on CDC Bioterrorism Categories
and WHO Priority Pathogens. These lists help operators identify potentially
dangerous organisms in sequencing results.

This module provides backward-compatible access to the pathogen database.
The actual pathogen data is now externalized to a YAML configuration file
located at: nanometa_live/core/config/data/pathogens.yaml

Users can override or extend the built-in database by:
1. Creating a custom pathogens.yaml file
2. Adding entries to species_of_interest in their analysis config

References:
- Federal Select Agent Program (select agents and toxins): https://www.selectagents.gov/sat/list.htm
- WHO Priority Pathogens: https://www.who.int/publications/i/item/9789240093461
"""

import logging
import threading
from typing import Any, Dict, List, Optional

# Import classes and functions from the new loader module for backward compatibility
from nanometa_live.core.config.pathogen_loader import (
    BiosaftyLevel,
    PathogenDatabase,
    PathogenEntry,
    ThreatLevel,
    clear_cache,
    default_alert_threshold,
    export_watchlist_template as _export_template,
    get_pathogen_database,
    validate_watchlist_yaml,
)

logger = logging.getLogger(__name__)

# Re-export enums and dataclass for backward compatibility
__all__ = [
    "ThreatLevel",
    "BiosaftyLevel",
    "PathogenEntry",
    "get_all_dangerous_pathogens",
    "get_pathogens_by_threat_level",
    "get_critical_pathogens",
    "get_pathogen_by_taxid",
    "get_pathogen_by_name",
    "check_for_dangerous_pathogens",
    "export_watchlist_template",
    "PathogenDatabase",
    "get_pathogen_database",
    "validate_watchlist_yaml",
    "clear_cache",
]


# Module-level database instance (lazy-loaded, thread-safe)
_database: Optional[PathogenDatabase] = None
_database_lock = threading.Lock()

# (custom-watchlist digest, merged pathogen dict). check_for_dangerous_
# pathogens runs on dashboard alert ticks with the full active watchlist as
# custom_watchlist, and constructing a fresh PathogenDatabase re-parsed
# pathogens.yaml from disk on every call (~11 ms plus the merge). The
# digest is content-derived, so an edited watchlist reloads by construction.
_merged_db_cache: Optional[tuple] = None


def _merged_pathogen_db(
    custom_watchlist: List[Dict[str, Any]],
) -> Dict[Any, PathogenEntry]:
    global _merged_db_cache
    import json

    digest = json.dumps(custom_watchlist, sort_keys=True, default=str)
    cached = _merged_db_cache
    if cached is not None and cached[0] == digest:
        return cached[1]
    db = PathogenDatabase(user_watchlist=custom_watchlist)
    db.load()
    merged = db.get_all_pathogens()
    _merged_db_cache = (digest, merged)
    return merged


def _get_database() -> PathogenDatabase:
    """Get the module-level database instance, initializing if needed (thread-safe)."""
    global _database
    if _database is not None:
        return _database
    with _database_lock:
        if _database is None:
            _database = get_pathogen_database()
        return _database


def get_all_dangerous_pathogens(
    custom_watchlist: Optional[List[Dict[str, Any]]] = None,
) -> Dict[int, PathogenEntry]:
    """
    Return a dictionary of all dangerous pathogens keyed by taxonomy ID.

    This function loads pathogens from the YAML database file and optionally
    merges user-defined watchlist entries.

    Args:
        custom_watchlist: Optional list of additional pathogens to include.

    Returns:
        Dict mapping taxid to PathogenEntry.
    """
    if custom_watchlist:
        # Create a new database instance with custom watchlist
        db = PathogenDatabase(user_watchlist=custom_watchlist)
        db.load()
        return db.get_all_pathogens()
    else:
        return _get_database().get_all_pathogens()


def get_pathogens_by_threat_level(level: ThreatLevel) -> List[PathogenEntry]:
    """
    Get all pathogens of a specific threat level.

    Args:
        level: ThreatLevel enum value.

    Returns:
        List of PathogenEntry objects matching the threat level.
    """
    return _get_database().get_pathogens_by_threat_level(level)


def get_critical_pathogens() -> List[PathogenEntry]:
    """Get all critical threat level pathogens (BSL-3/4)."""
    return _get_database().get_critical_pathogens()


def get_pathogen_by_taxid(taxid: int) -> Optional[PathogenEntry]:
    """
    Look up a pathogen by taxonomy ID.

    Args:
        taxid: NCBI taxonomy ID.

    Returns:
        PathogenEntry if found, None otherwise.
    """
    return _get_database().get_pathogen_by_taxid(taxid)


def get_pathogen_by_name(name: str) -> Optional[PathogenEntry]:
    """
    Look up a pathogen by scientific name (case-insensitive partial match).

    Args:
        name: Scientific name or partial name.

    Returns:
        PathogenEntry if found, None otherwise.
    """
    return _get_database().get_pathogen_by_name(name)


def _database_taxids_are_ncbi() -> bool:
    """Whether a raw NCBI-taxid comparison against this database means anything.

    Mirrors WatchlistManager._database_taxids_are_ncbi: False whenever it
    cannot be established. This path (the Alerts panel and the dashboard's
    exception fallback) previously compared report taxids straight against
    the NCBI-keyed pathogen database with no profile consult, so on a
    remapped-taxid database a colliding taxid raised an alert for the wrong
    organism (2026-08-17 reaudit, G3).
    """
    from nanometa_live.core.taxonomy import database_profile
    return database_profile.loaded_database_taxids_are_ncbi()


def _database_generates_gtdb_variants() -> bool:
    """Whether to index entries' speculative GTDB genus-suffix forms.

    True for a GTDB or undetectable database, so a custom NCBI watchlist
    name reaches a grafted GTDB report name on a mapping-less build; False
    on an NCBI database where the suffixes are absent. No profile yet:
    generate, matching the unknown-nomenclature default. Mirrors
    WatchlistManager._database_generates_gtdb_variants.
    """
    from nanometa_live.core.taxonomy import database_profile
    return database_profile.loaded_database_generates_gtdb_variants()


# (organisms digest, custom digest) -> detections. The alert engine calls
# check_for_dangerous_pathogens with identical inputs on every tick; the
# merged-db build is cached below, but the O(M x |db|) matching loop still
# re-ran per call. Two keys: the ticking callers share one, an edit in
# flight can coexist. Content-derived, so nothing can serve stale results.
_dangerous_check_memo: Dict[tuple, List[Dict[str, Any]]] = {}
_DANGEROUS_CHECK_MEMO_KEYS = 2


def check_for_dangerous_pathogens(
    detected_organisms: List[Dict[str, Any]],
    custom_watchlist: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Memoizing wrapper over the matching pass; semantics unchanged.

    Returns per-call copies of the detection dicts because callers may
    annotate them in place.
    """
    import json as _json

    if any(o.get("above_species") for o in detected_organisms):
        # Rows above species rank are an entry's own row or nothing
        # (core/watchlist/broad_taxa); species rows keep the code below.
        from nanometa_live.core.watchlist import broad_taxa
        species = [o for o in detected_organisms if not o.get("above_species")]
        marked = [o for o in detected_organisms if o.get("above_species")]
        return broad_taxa.merge_detections(
            check_for_dangerous_pathogens(species, custom_watchlist),
            broad_taxa.broad_detections(
                marked, custom_watchlist, _database_taxids_are_ncbi()))

    try:
        organisms_digest = hash(tuple(
            (o.get("taxid"), o.get("name"), o.get("reads"), o.get("abundance"))
            for o in detected_organisms
        ))
        custom_digest = (
            _json.dumps(custom_watchlist, sort_keys=True, default=str)
            if custom_watchlist is not None else None
        )
        # The profile decides the matching (the raw-taxid shortcut and the
        # GTDB name variants), and a profile loads after the first ticks.
        key = (organisms_digest, custom_digest,
               _database_taxids_are_ncbi(),
               _database_generates_gtdb_variants())
    except TypeError:
        return _check_for_dangerous_pathogens_uncached(
            detected_organisms, custom_watchlist)

    cached = _dangerous_check_memo.get(key)
    if cached is None:
        cached = _check_for_dangerous_pathogens_uncached(
            detected_organisms, custom_watchlist)
        _dangerous_check_memo[key] = cached
        while len(_dangerous_check_memo) > _DANGEROUS_CHECK_MEMO_KEYS:
            _dangerous_check_memo.pop(next(iter(_dangerous_check_memo)))
    return [dict(d) for d in cached]


def _custom_name_resolver(
    custom_watchlist: Optional[List[Dict[str, Any]]],
    detected_organisms: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Map each detected name to the custom entry it denotes, or nothing.

    One pass with ``TaxonomyMatcher``'s entry index, so the cost is
    O(rows + entries) rather than the product, and the rule is the one the
    WatchlistManager pass applies: best match wins, first entry wins ties,
    nothing below the 0.7 alert floor. Returns an empty map when there is no
    custom watchlist, so the caller's exact-name lookup is unchanged.
    """
    if not custom_watchlist:
        return {}
    try:
        from types import SimpleNamespace

        from nanometa_live.core.watchlist.taxonomy_matcher import (
            get_taxonomy_matcher,
        )
        matcher = get_taxonomy_matcher()
        shims = [
            SimpleNamespace(
                name=item.get("name", "") or "",
                names_alt=item.get("names_alt") or [],
                _item=item,
            )
            for item in custom_watchlist
            if item.get("name")
        ]
        if not shims:
            return {}
        index = matcher.build_entry_index(
            shims, generates_gtdb_variants=_database_generates_gtdb_variants())
        resolved: Dict[str, Dict[str, Any]] = {}
        for organism in detected_organisms:
            name = (organism.get("name") or "").lower().strip()
            if not name or name in resolved:
                continue
            shim, score = matcher.match_row_indexed(name, index)
            if shim is not None and score >= 0.7:
                resolved[name] = shim._item
        return resolved
    except Exception as exc:  # matching must never break alerting
        logger.debug("Custom watchlist name resolution failed: %s", exc)
        return {}


def _entry_of_resolved_name(
    by_substring: PathogenEntry,
    resolved: Dict[str, Any],
    database: Dict[Any, PathogenEntry],
) -> Optional[PathogenEntry]:
    """The record a row is reported under when the matcher resolved its name
    to a watched entry.

    The first substring hit of the built-in loop is an inference; the entry
    the watchlist matcher resolved is the one the verdict names. A row
    "Enterovirus coxsackiepol" with Enterovirus and Poliovirus both watched
    belongs to Poliovirus, whatever the loop met first. When they are the
    same entry nothing changes. Otherwise the resolved entry's own record is
    used, or None, which sends the row to the custom-watchlist branch.
    """
    def norm(text: Any) -> str:
        return " ".join(str(text or "").replace("_", " ").lower().split())

    if (by_substring.taxid == resolved.get("taxid")
            and norm(by_substring.name) == norm(resolved.get("name"))):
        return by_substring
    own = database.get(resolved.get("taxid"))
    if own is not None and norm(own.name) == norm(resolved.get("name")):
        return own
    return None


def _check_for_dangerous_pathogens_uncached(
    detected_organisms: List[Dict[str, Any]],
    custom_watchlist: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Check a list of detected organisms against the dangerous pathogen database.

    This function compares detected organisms against both the built-in pathogen
    database and any user-defined custom watchlist. It returns detailed alert
    information for any matches that exceed their alert threshold.

    Args:
        detected_organisms: List of dicts with 'taxid', 'name', 'reads' keys.
        custom_watchlist: Optional additional watchlist from user config.

    Returns:
        List of detected dangerous pathogens with full information including:
        - taxid: NCBI taxonomy ID
        - name: Scientific name
        - common_name: Common/disease name
        - reads: Number of reads detected
        - abundance: Relative abundance percentage
        - threat_level: critical, high, moderate, low
        - bsl: Biosafety level (1-4)
        - category: CDC/WHO category
        - notes: Additional information
        - action_required: Recommended action
        - source: 'database' or 'custom_watchlist'
    """
    # Get database with custom watchlist merged
    # Note: Use 'is not None' to distinguish between None (no watchlist)
    # and [] (empty watchlist means no alerts wanted)
    if custom_watchlist is not None:
        dangerous_db = _merged_pathogen_db(custom_watchlist)
    else:
        dangerous_db = _get_database().get_all_pathogens()

    alerts = []

    # Build custom watchlist lookup for entries not in database
    custom_lookup: Dict[Any, Dict[str, Any]] = {}
    if custom_watchlist is not None:
        for item in custom_watchlist:
            taxid = item.get("taxid")
            name = item.get("name", "").lower().strip()
            if taxid:
                custom_lookup[taxid] = item
            if name:
                custom_lookup[name] = item

    # The name half of that lookup is an exact lowercase compare, so a
    # detected name spelled differently from the watchlist entry -- a GTDB
    # polyphyly suffix, an underscore spelling, a strain suffix -- found
    # nothing. That was not merely a missed custom threshold: where the
    # built-in database DID match the row by substring, the
    # "watchlist exists but this pathogen is not in it" branch below SKIPPED
    # the alert entirely, so a differently spelled name suppressed the
    # detection (audit 2026-11-06, finding 33). The resolver below answers
    # the same question through TaxonomyMatcher, the matcher the dashboard's
    # own watchlist pass uses, at its 0.7 floor.
    custom_by_name = _custom_name_resolver(custom_watchlist, detected_organisms)

    db_is_ncbi = _database_taxids_are_ncbi()

    for organism in detected_organisms:
        taxid = organism.get("taxid")
        name = organism.get("name", "").lower().strip()
        reads = organism.get("reads", 0)

        # Check against dangerous pathogen database. The direct taxid
        # shortcut is only meaningful when the database's taxid space is
        # NCBI; otherwise name matching decides (G3).
        pathogen_entry: Optional[PathogenEntry] = None
        if db_is_ncbi and taxid and taxid in dangerous_db:
            pathogen_entry = dangerous_db[taxid]
        elif name:
            # Name-based lookup. Match when the detected name EQUALS the pathogen
            # name or is MORE specific than it (e.g. "Francisella tularensis
            # subsp. novicida" -> "Francisella tularensis"). Do NOT match when the
            # detected name is a less-specific prefix of the pathogen name: a bare
            # genus read "Bacillus" must not be attributed to "Bacillus anthracis"
            # and raise a false CRITICAL alert.
            for p in dangerous_db.values():
                pname = p.name.lower()
                cname = (p.common_name or "").lower()
                if name == pname or pname in name:
                    pathogen_entry = p
                    break
                if cname and (name == cname or cname in name):
                    pathogen_entry = p
                    break

        # Check against custom watchlist - this takes priority over built-in database
        # because user can enable/disable specific pathogens
        custom_entry = (
            (custom_lookup.get(taxid) if db_is_ncbi else None)
            or custom_lookup.get(name)
            or custom_by_name.get(name)
        )

        if (pathogen_entry is not None and custom_entry is not None
                and not (db_is_ncbi and taxid and taxid in dangerous_db)):
            pathogen_entry = _entry_of_resolved_name(
                pathogen_entry, custom_entry, dangerous_db)

        # If pathogen is in custom watchlist, respect its enabled status
        # If custom watchlist exists but pathogen is disabled, skip alerting
        if custom_entry is not None:
            if not custom_entry.get("enabled", True):
                continue  # User explicitly disabled this pathogen

        if pathogen_entry:
            # Check if user has this in their watchlist and it's enabled
            # If watchlist exists but entry is not in it, don't alert (user hasn't enabled it)
            # Use 'is not None' to handle empty list [] as "watchlist enabled but empty"
            if custom_watchlist is not None and custom_entry is None:
                # Watchlist exists but this pathogen is not in it - skip
                continue

            if reads >= pathogen_entry.alert_threshold:
                alerts.append({
                    "taxid": pathogen_entry.taxid,
                    **({"db_taxid": custom_entry["db_taxid"]}
                       if custom_entry and custom_entry.get("db_taxid")
                       else {}),
                    "detected_taxid": taxid,
                    "name": pathogen_entry.name,
                    "common_name": pathogen_entry.common_name,
                    "reads": reads,
                    "abundance": organism.get("abundance", 0.0),
                    "threat_level": pathogen_entry.threat_level.value,
                    "bsl": pathogen_entry.bsl.value if pathogen_entry.bsl else None,
                    "category": pathogen_entry.category,
                    "notes": pathogen_entry.notes,
                    "action_required": pathogen_entry.action_required,
                    "source": "database",
                })
        elif custom_entry:
            # Only alert for enabled entries (default to enabled if not specified)
            if not custom_entry.get("enabled", True):
                continue
            # A custom entry that states no threshold screens at its threat
            # level's default, the same table every other path uses; a flat
            # 10 here made an unstated critical entry half as sensitive as
            # the dashboard's own watchlist pass (audit 2026-11-06, finding 33).
            alert_threshold = custom_entry.get("alert_threshold")
            if alert_threshold is None:
                alert_threshold = default_alert_threshold(
                    custom_entry.get("threat_level", "moderate"))
            if reads >= int(alert_threshold):
                alerts.append({
                    "taxid": custom_entry.get("taxid") or taxid,
                    **({"db_taxid": custom_entry["db_taxid"]}
                       if custom_entry.get("db_taxid") else {}),
                    "detected_taxid": taxid,
                    "name": organism.get("name", "Unknown"),
                    "common_name": custom_entry.get("common_name"),
                    "reads": reads,
                    "abundance": organism.get("abundance", 0.0),
                    "threat_level": custom_entry.get("threat_level", "moderate"),
                    "bsl": custom_entry.get("bsl_level") or custom_entry.get("bsl"),
                    "category": "Custom Watchlist",
                    "notes": custom_entry.get("notes", ""),
                    "action_required": custom_entry.get(
                        "action_required",
                        "Review and follow laboratory protocols",
                    ),
                    "source": "custom_watchlist",
                })

    # Sort by threat level (critical first)
    threat_order = {"critical": 0, "high": 1, "moderate": 2, "low": 3, "unknown": 4}
    alerts.sort(key=lambda x: threat_order.get(x.get("threat_level", "unknown"), 5))

    return alerts


def export_watchlist_template() -> List[Dict[str, Any]]:
    """
    Export a template for custom watchlist configuration.

    Returns a list of example pathogen entries that can be used as a template
    for the species_of_interest section in config.yaml.

    Returns:
        List of dicts suitable for config.yaml species_of_interest.
    """
    critical = get_critical_pathogens()

    template = []
    for pathogen in critical[:5]:  # Top 5 critical pathogens as example
        template.append({
            "taxid": pathogen.taxid,
            "name": pathogen.name,
            "common_name": pathogen.common_name,
            "threat_level": pathogen.threat_level.value,
            "bsl_level": pathogen.bsl.value if pathogen.bsl else None,
            "alert_threshold": pathogen.alert_threshold,
            "notes": pathogen.notes,
        })

    return template


def reload_database() -> bool:
    """
    Reload the pathogen database from YAML files.

    Useful after modifying the pathogens.yaml file or when testing.

    Returns:
        True if reload succeeded, False otherwise.
    """
    global _database
    clear_cache()
    _database = None
    try:
        _database = get_pathogen_database(force_reload=True)
        return True
    except (FileNotFoundError, PermissionError, OSError, UnicodeDecodeError, KeyError, ValueError, TypeError, AttributeError) as e:
        logger.exception(f"Failed to reload pathogen database: {e}")
        return False

