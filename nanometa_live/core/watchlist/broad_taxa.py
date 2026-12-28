"""An entry's own report row: a watched family or genus counts its own.

A Kraken2 report row above species rank (``above_species`` in the organism
dicts the verdict screens) is a detection of the one watchlist entry it is:
the entry whose name, in the matcher's normalised form, equals the row's, or
whose NCBI taxid the row carries on a database whose taxids are NCBI's.
Nothing else reaches such a row: no alternative name, name variant, genus and
species form, substring, taxid mapping or ``db_taxid``. A genus holds species
that are other organisms (*Ebolavirus* is an alternative name of the Zaire
entry, and the genus holds the Sudan virus), and a species absent from a
database can be mapped to its genus node; neither may raise the entry.

The row's count is its cumulative reads, which contain its species. Species
rows are matched by the code they always were.

Imports no pydantic and no ``api/`` module: Dash imports it.
"""

from __future__ import annotations

from functools import lru_cache
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional,
                    Tuple)

from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid

#: ``match_method`` of an alert raised by an entry's own row.
OWN_ROW = "own_row"


@lru_cache(maxsize=32768)
def _norm(text: str) -> str:
    """The matcher's normalised form of a name. The rule is fixed and the
    names of a report repeat from poll to poll, so the answer is kept."""
    from nanometa_live.core.watchlist.taxonomy_matcher import (
        get_taxonomy_matcher)
    return get_taxonomy_matcher().normalize_name(text)


def clear_norm_cache() -> None:
    """Empty the name cache (both reset paths call it; the rule is pure and
    fixed, so the answers never go stale and this only bounds memory)."""
    _norm.cache_clear()


def _field(entry: Any, key: str) -> Any:
    if type(entry) is dict or isinstance(entry, Mapping):
        return entry.get(key)
    return getattr(entry, key, None)


def entry_owns_row(entry: Any, row_name: Any, row_taxid: Any,
                   db_is_ncbi: bool) -> bool:
    """Whether a report row above species rank is this watchlist entry.

    The one definition of the rule, for the verdict, the notices, the
    exported report and the Organisms cards. The row is the entry when its
    name equals the entry's name in the matcher's normalised form, or when it
    carries the entry's NCBI taxid on a database whose taxids are NCBI's.
    Nothing else counts: no alternative name, variant, genus and species
    form, substring, taxid mapping or ``db_taxid``. ``entry`` is a
    ``WatchlistEntry`` or an entry dict.
    """
    name = _norm(str(_field(entry, "name") or ""))
    if name and name == _norm(str(row_name or "").strip()):
        return True
    taxid = _field(entry, "taxid")
    return bool(db_is_ncbi and row_taxid and is_real_ncbi_taxid(row_taxid)
                and taxid == row_taxid)


def row_is_the_entrys_own(entry: Any, row_name: Any, row_taxid: Any,
                          db_is_ncbi: bool) -> bool:
    """Whether a report row of any rank is this entry's own row.

    Used for the alerts, where one entry keeps one row (owner question 2 of
    plan 4g, answered 2026-12-19): a species row contains its subspecies, so
    without this rule a watched subspecies was named at its species' count.

    Wider than ``entry_owns_row`` by the entry's own database node: a row at
    that node IS the entry, which is the pair ``_identity_key`` stores it
    under. The rule for a row ABOVE species rank stays the stricter one,
    because a species absent from a database can be mapped to its genus node
    and that node is then not the entry.
    """
    if entry_owns_row(entry, row_name, row_taxid, db_is_ncbi):
        return True
    node = _field(entry, "db_taxid")
    return bool(node and row_taxid and int(node) == int(row_taxid))


def own_row_lookup(rows: Iterable[Tuple[Any, Any, Any, Any]],
                   db_is_ncbi: bool) -> Callable[[Any], Any]:
    """A function entry -> payload of the row above species rank it is, or
    None, over ``rows`` of (name, taxid, reads, payload).

    Names are normalised once, here, and the row with the most reads wins
    (the first on equal reads, a name hit before a taxid hit), so a caller
    that asks for many entries pays per entry only a dictionary lookup.
    ``entry_owns_row`` stays the definition of the rule; a test holds the
    two together.
    """
    by_name: Dict[str, Tuple[Any, Any]] = {}
    by_taxid: Dict[Any, Tuple[Any, Any]] = {}
    for name, taxid, reads, payload in rows:
        key = _norm(str(name or "").strip())
        if key and (key not in by_name or reads > by_name[key][0]):
            by_name[key] = (reads, payload)
        if (db_is_ncbi and taxid and is_real_ncbi_taxid(taxid)
                and (taxid not in by_taxid or reads > by_taxid[taxid][0])):
            by_taxid[taxid] = (reads, payload)

    if not by_name and not by_taxid:
        return lambda entry: None

    def lookup(entry: Any) -> Any:
        key = _norm(str(_field(entry, "name") or ""))
        named = by_name.get(key) if key else None
        taxid = _field(entry, "taxid")
        keyed = by_taxid.get(taxid) if taxid else None
        if named is None and keyed is None:
            return None
        if named is None or (keyed is not None and keyed[0] > named[0]):
            return keyed[1]
        return named[1]

    return lookup


def own_row_owners(entries: Iterable[Any], db_is_ncbi: bool
                   ) -> Callable[[Any, Any], List[Any]]:
    """A function (row name, row taxid) -> every entry of ``entries`` that
    the row above species rank is, in entry order.

    Built once per watchlist state: a map from normalised name to the entries
    carrying it and, on an NCBI database, one from NCBI taxid. Several
    entries can share a name (a built-in and a custom "Norovirus"), and each
    of them owns the row, so a lookup answers a list and costs a dictionary
    access whatever the number of entries. ``entry_owns_row`` decides.
    """
    by_name: Dict[str, List[Any]] = {}
    by_taxid: Dict[Any, List[Any]] = {}
    for entry in entries:
        key = _norm(str(_field(entry, "name") or ""))
        if key:
            by_name.setdefault(key, []).append(entry)
        taxid = _field(entry, "taxid")
        if db_is_ncbi and taxid and is_real_ncbi_taxid(taxid):
            by_taxid.setdefault(taxid, []).append(entry)

    def owners(name: Any, taxid: Any) -> List[Any]:
        found = list(by_name.get(
            _norm(str(name or "").strip()), ()))
        if db_is_ncbi and taxid and is_real_ncbi_taxid(taxid):
            seen = {id(e) for e in found}
            found += [e for e in by_taxid.get(taxid, ())
                      if id(e) not in seen]
        return [e for e in found
                if entry_owns_row(e, name, taxid, db_is_ncbi)]

    return owners


def own_row_entries(organism: Mapping[str, Any],
                    owners: Callable[[Any, Any], List[Any]]) -> List[Any]:
    """The active entries that this row above species rank is, in entry
    order (none for a row no entry owns)."""
    return owners(organism.get("name", ""), organism.get("taxid"))


def _entry_key(alert: Mapping[str, Any]) -> Tuple[Any, Any]:
    return (alert.get("taxid") or alert.get("name"), alert.get("db_taxid"))


def drop_covered(above: List[Dict[str, Any]], below: List[Dict[str, Any]]
                 ) -> List[Dict[str, Any]]:
    """The sub-threshold hits whose entry an own-row alert already raises.

    The row's reads contain the species' reads, so the entry stands once, in
    the list its own row put it in. Does nothing when no own-row alert is
    above threshold, so frames without such a row keep today's lists.
    """
    covered = {_entry_key(a) for a in above
               if a.get("match_method") == OWN_ROW}
    if not covered:
        return below
    return [a for a in below if _entry_key(a) not in covered]


def wins_tie(candidate: Mapping[str, Any], kept: Mapping[str, Any]) -> bool:
    """Whether ``candidate`` replaces ``kept`` for one entry on equal reads:
    the entry's own row does, so the alert names the row that counts."""
    return (candidate.get("match_method") == OWN_ROW
            and kept.get("match_method") != OWN_ROW
            and candidate.get("reads", 0) == kept.get("reads", 0))


def broad_detections(rows: List[Mapping[str, Any]],
                     watched: Optional[List[Mapping[str, Any]]],
                     db_is_ncbi: bool) -> List[Dict[str, Any]]:
    """Detections of the watched entries (dicts, as ``species_of_interest``
    carries them) that the rows above species rank are, in the shape of
    ``check_for_dangerous_pathogens``. The notices' counterpart of
    ``own_row_entries``: the same rule, on entry dicts. With no watchlist there
    is nothing a row can be an entry of.
    """
    if not rows or not watched:
        return []
    from nanometa_live.core.utils.pathogen_database import (
        default_alert_threshold)
    owners = own_row_owners(
        [i for i in watched if i.get("enabled", True) and i.get("name")],
        db_is_ncbi)
    found: List[Dict[str, Any]] = []
    for row in rows:
        for item in owners(str(row.get("name", "")).strip(),
                           row.get("taxid")):
            level = item.get("threat_level", "moderate")
            threshold = item.get("alert_threshold")
            if threshold is None:
                threshold = default_alert_threshold(level)
            reads = row.get("reads", 0)
            if reads < int(threshold):
                continue
            found.append({
                "taxid": item.get("taxid") or row.get("taxid"),
                **({"db_taxid": item["db_taxid"]}
                   if item.get("db_taxid") else {}),
                "detected_taxid": row.get("taxid"),
                "name": item["name"],
                "common_name": item.get("common_name"),
                "reads": reads,
                "abundance": row.get("abundance", 0.0),
                "threat_level": level,
                "bsl": item.get("bsl_level") or item.get("bsl"),
                "category": "Custom Watchlist",
                "notes": item.get("notes", ""),
                "action_required": item.get(
                    "action_required",
                    "Review and follow laboratory protocols"),
                "source": "custom_watchlist",
                "match_method": OWN_ROW,
            })
    return found


def _identity(detection: Mapping[str, Any]) -> Tuple[Any, Any]:
    return (detection.get("taxid") or detection.get("name"),
            detection.get("db_taxid"))


def merge_detections(species: List[Dict[str, Any]],
                     broad: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The species detections plus the broad ones, one per entry.

    Every species detection stays as it is, order included, except those of
    an entry a broad detection covers with at least as many reads (on equal
    reads the entry's own row). An entry is the pair (taxid, db_taxid), so
    several detections of one NCBI taxid (the *E. coli* forks) are told
    apart wherever the dicts carry the pair.
    """
    if not broad:
        return species
    out = list(species)
    for detection in broad:
        key = _identity(detection)
        same = [i for i, d in enumerate(out) if _identity(d) == key]
        if same:
            if detection["reads"] < max(out[i].get("reads", 0) for i in same):
                continue
            out[same[0]] = detection
            for i in reversed(same[1:]):
                del out[i]
        else:
            out.append(detection)
    rank = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
    out.sort(key=lambda d: rank.get(d.get("threat_level", "unknown"), 5))
    return out
