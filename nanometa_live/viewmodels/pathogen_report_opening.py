"""What a Pathogen Report was opened for: the watched entry, its alert card
and the report taxid its reads are read from.

A report is opened from an alert card ("alert") or from a card of the
Organisms page ("organism"), and the two hand over different taxids. An
alert card gives a watched entry's identity (its NCBI taxid, or the report
taxid its samples were found under). An Organisms card gives a report row's
taxid, which is a database taxid: on a database whose taxids are not NCBI's
the number 1392 is whatever that database numbered 1392, not
*Bacillus anthracis*. So a row reaches a watched entry only as that entry's
database taxid, or as its NCBI taxid when the loaded database's profile
says its taxids are NCBI's; a watched card that no report row carries
(an entry not detected in the sample) is the entry's own.

The alert path's gate reads only the hub's cards and the watchlist manager,
no loader. The organism path's gate reads the sample's Organisms view,
which comes from the loaders' caches.
"""
from dataclasses import dataclass
from typing import Any, List, Literal, Optional, Tuple

from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.utils import pathogen_database
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.alerts import AlertCard, AlertPanel

OpenedFrom = Literal["alert", "organism"]
OPENED_FROM = ("alert", "organism")


@dataclass(frozen=True)
class Opening:
    """The organism a report describes.

    ``entry`` is the watched entry (None: on no watchlist); ``ncbi_taxid``
    the entry's own taxid, or the row's taxid for an unwatched organism;
    ``card`` the alert card of the entry, if the panel has one;
    ``reads_taxids`` the report taxids the reads are looked up by, in
    order; ``card_samples`` whether the card's sample rows are the report's
    (they are when the card's samples were found under the taxid the reads
    are read from)."""
    taxid: int
    entry: Any
    ncbi_taxid: int
    card: Optional[AlertCard]
    reads_taxids: Tuple[int, ...]
    card_samples: bool


def taxids_are_ncbi() -> bool:
    """Whether the loaded database's taxids are NCBI's
    (``DatabaseProfile.taxids_are_ncbi`` of the mapping collection, as the
    alert path reads it); False when that cannot be established."""
    return pathogen_database._database_taxids_are_ncbi()


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _active_entries() -> List[Tuple[int, Any]]:
    return list(get_watchlist_manager().get_active_entries().items())


def _entry_ncbi(key: Any, entry: Any) -> Optional[int]:
    """The entry's own taxid: its NCBI taxid, else its manager key."""
    return _int(getattr(entry, "taxid", None)) or _int(key)


def entry_db_taxid(entry: Any) -> Optional[int]:
    """The entry's database taxid: its own, else the taxid mapping's."""
    own = _int(getattr(entry, "db_taxid", None))
    if own:
        return own
    try:
        collection = taxid_mapping.get_mapping_collection()
        mapping = (collection.mappings.get(int(entry.taxid))
                   if collection is not None else None)
        return _int(getattr(mapping, "db_taxid", None))
    except (TypeError, ValueError, AttributeError):
        return None


def _entry_by_ncbi(entries, taxid: int, db_taxid: Optional[int] = None):
    """The entry whose own taxid (or key) is ``taxid``; among several
    (fork entries share an NCBI taxid), the one on ``db_taxid``."""
    found = [(k, e) for k, e in entries
             if taxid in (_int(k), _int(getattr(e, "taxid", None)))]
    for key, entry in found:
        if db_taxid is not None and entry_db_taxid(entry) == db_taxid:
            return key, entry
    return found[0] if found else None


def _entry_by_db(entries, taxid: int):
    for key, entry in entries:
        if entry_db_taxid(entry) == taxid:
            return key, entry
    return None


def _card_of_entry(panel: AlertPanel, ncbi: int,
                   entry: Any) -> Optional[AlertCard]:
    """The entry's alert card: the card of its taxid, on its own database
    node when it names one (fork entries share an NCBI taxid)."""
    db = entry_db_taxid(entry)
    for card in panel.cards:
        if card.taxid == ncbi and (db is None or card.attribution_taxid == db):
            return card
    return None


def _card_by_node(panel: AlertPanel, taxid: int) -> Optional[AlertCard]:
    """The card whose samples were found under report taxid ``taxid``. On
    a node two entries share, it names the entry the matcher chose (the
    other is its ``ambiguous_with``)."""
    for card in panel.cards:
        if card.attribution_taxid == taxid:
            return card
    return None


def _entry_reads_taxids(entry: Any, ncbi: int) -> Tuple[int, ...]:
    """An entry's report taxids: the database taxid first, the NCBI taxid
    first only on a database whose taxids are NCBI's."""
    db = entry_db_taxid(entry)
    order = (ncbi, db) if taxids_are_ncbi() else (db, ncbi)
    out: List[int] = []
    for value in order:
        if value and value not in out:
            out.append(value)
    return tuple(out)


def _watched_opening(taxid: int, panel: AlertPanel, found,
                     card: Optional[AlertCard] = None) -> Opening:
    """A watched entry opened by its identity: the reads are those its card
    counts (the card's report taxid), else its own report taxids."""
    key, entry = found
    ncbi = _entry_ncbi(key, entry) or taxid
    card = card if card is not None else _card_of_entry(panel, ncbi, entry)
    if card is not None and card.attribution_taxid:
        reads = (card.attribution_taxid,)
    else:
        reads = _entry_reads_taxids(entry, ncbi)
    return Opening(taxid, entry, ncbi, card, reads, card is not None)


def open_from_alert(taxid: int, panel: AlertPanel) -> Optional[Opening]:
    """An alert card's taxid: a card's taxid or report taxid, or a watched
    entry's NCBI taxid, key or database taxid. None for anything else.
    Reads the panel and the watchlist manager only."""
    entries = _active_entries()
    card = (next((c for c in panel.cards if c.taxid == taxid), None)
            or _card_by_node(panel, taxid))
    if card is not None:
        found = _entry_by_ncbi(entries, card.taxid, card.attribution_taxid)
        if found is None:
            return Opening(taxid, None, card.taxid or taxid, card,
                           (card.attribution_taxid or taxid,), True)
        return _watched_opening(taxid, panel, found, card)
    found = _entry_by_ncbi(entries, taxid) or _entry_by_db(entries, taxid)
    return _watched_opening(taxid, panel, found) if found else None


def open_from_organism(taxid: int, panel: AlertPanel,
                       view: Any) -> Optional[Opening]:
    """An Organisms card's taxid, a report row's (database) taxid, in the
    sample's Organisms view ``view``. None when the page shows no card
    with it."""
    rows = {row.taxid for row in view.rows}
    watched = {row.taxid: row for row in view.watched if row.taxid}
    if taxid not in rows and taxid not in watched:
        return None
    entries = _active_entries()
    card = _card_by_node(panel, taxid)
    found = None
    if card is not None:
        found = _entry_by_ncbi(entries, card.taxid, card.attribution_taxid)
    found = found or _entry_by_db(entries, taxid)
    if found is None and taxids_are_ncbi():
        found = _entry_by_ncbi(entries, taxid)
    if found is None and taxid not in rows:
        # A watched card that no report row carries: the entry not
        # detected in this sample, shown under its own taxid.
        row = watched[taxid]
        found = _entry_by_ncbi(entries, row.ncbi_taxid, taxid)
        return _watched_opening(taxid, panel, found) if found else None
    if found is None:
        return Opening(taxid, None, taxid, None, (taxid,), False)
    key, entry = found
    ncbi = _entry_ncbi(key, entry) or taxid
    card = card if card is not None else _card_of_entry(panel, ncbi, entry)
    return Opening(taxid, entry, ncbi, card, (taxid,),
                   card is not None and card.attribution_taxid == taxid)
