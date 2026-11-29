"""What a Pathogen Report was opened for: the watched entry, its alert card
and the report taxid its reads are read from.

A report is opened from an alert card ("alert"), from a watched card of the
Organisms page ("watched") or from an organism row of that page
("organism"), and they hand over different numbers. An alert card gives
its ``report_key``, matched against that field of the shown cards and no
other; a watched card gives the entry's key (the manager's); a row gives
a report row's taxid, a database taxid: on a database whose taxids are not
NCBI's the number 1392 is whatever that database numbered 1392, not
*Bacillus anthracis*.

Which report row a watched entry counts is decided once, by the Organisms
watched matching (``get_all_watchlist_with_detection``), and carried on the
Organisms view's watched card as ``counted_taxid``. The report reads that
decision: a watched card's report reads its counted row; a row is a watched
entry's report exactly when it is that entry's counted row; an alert with
no card reads the entry's counted row in the selected sample, and no row
when the entry counts none. An alert with a card reads the report taxid the
card counts.

The alert path's gate reads only the hub's cards and the watchlist manager,
no loader. The other two read the sample's Organisms view, which comes from
the loaders' caches.
"""
from dataclasses import dataclass, replace
from typing import Any, List, Literal, Optional, Tuple

from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.utils import pathogen_database
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.alerts import (
    AlertCard, AlertPanel, card_by_report_key)

OpenedFrom = Literal["alert", "watched", "organism"]
OPENED_FROM = ("alert", "watched", "organism")


@dataclass(frozen=True)
class Opening:
    """The organism a report describes.

    ``entry`` is the watched entry (None: on no watchlist); ``ncbi_taxid``
    the entry's own taxid, or the row's taxid for an unwatched organism;
    ``card`` the alert card of the entry, if the panel has one;
    ``reads_taxids`` the report taxids the reads are looked up by, in
    order, or None when they are to be taken from the Organisms view
    (``with_counted_row``); ``card_samples`` whether the card's sample rows
    are the report's (they are when the card's samples were found under the
    taxid the reads are read from)."""
    taxid: int
    entry: Any
    ncbi_taxid: int
    card: Optional[AlertCard]
    reads_taxids: Optional[Tuple[int, ...]]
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


def _counted_opening(taxid: int, panel: AlertPanel, found,
                     counted: Optional[int]) -> Opening:
    """A watched entry read from the row it counts (none: no reads)."""
    key, entry = found
    ncbi = _entry_ncbi(key, entry) or taxid
    card = _card_of_entry(panel, ncbi, entry)
    reads = (counted,) if counted is not None else ()
    return Opening(taxid, entry, ncbi, card, reads,
                   card is not None and counted is not None
                   and card.attribution_taxid == counted)


def _watched_card(view: Any, ncbi: int, entry: Any = None):
    """The Organisms view's watched card of an entry (by its NCBI taxid; on
    its own database node among fork entries sharing it)."""
    cards = [w for w in view.watched if w.ncbi_taxid == ncbi]
    db = entry_db_taxid(entry) if entry is not None else None
    for card in cards:
        if db is not None and card.taxid == db:
            return card
    return cards[0] if cards else None


def with_counted_row(opening: Opening, panel: AlertPanel,
                     view: Any) -> Opening:
    """``opening`` with its reads taken from the row the Organisms view's
    watched card of its entry counts (an opening whose ``reads_taxids`` is
    None: an alert with no card)."""
    if opening.reads_taxids is not None or opening.entry is None:
        return opening
    card = _watched_card(view, opening.ncbi_taxid, opening.entry)
    counted = card.counted_taxid if card is not None else None
    counted_opening = _counted_opening(
        opening.taxid, panel, (opening.ncbi_taxid, opening.entry), counted)
    # An alert card the entry's own lookup does not find (its attribution
    # key is None) stays the opening's card; its samples are not the
    # report's (card_samples stays False).
    if counted_opening.card is None and opening.card is not None:
        return replace(counted_opening, card=opening.card)
    return counted_opening


def open_from_alert(key: int, panel: AlertPanel) -> Optional[Opening]:
    """An alert control's number. A shown card is identified only by its
    ``report_key`` (``card_by_report_key``, no other field compared), so a
    database node equal to another card's NCBI taxid opens its own card.
    On a database whose taxids are NCBI's (``taxids_are_ncbi``) a number no
    card carries may still name a watched entry (its NCBI taxid, else its
    database taxid), whose report is read from the row it counts; elsewhere
    it opens nothing. None for anything else. Reads the panel, the
    watchlist manager and the database profile only."""
    entries = _active_entries()
    card = card_by_report_key(panel, key)
    if card is None:
        # Only where the profile says taxids are NCBI's is a number no card
        # carries an entry's taxid; elsewhere it is a database node (a card
        # that left the panel) and may equal another entry's NCBI taxid.
        if not taxids_are_ncbi():
            return None
        found = _entry_by_ncbi(entries, key) or _entry_by_db(entries, key)
        if found is None:
            return None
        entry_key, entry = found
        return Opening(key, entry, _entry_ncbi(entry_key, entry) or key,
                       None, None, False)
    found = _entry_by_ncbi(entries, card.taxid,
                           card.identity[1] or card.attribution_taxid)
    if found is None:
        return Opening(key, None, card.taxid or key, card,
                       (card.attribution_taxid or key,), True)
    entry_key, entry = found
    ncbi = _entry_ncbi(entry_key, entry) or card.taxid or key
    if card.attribution_taxid:
        return Opening(key, entry, ncbi, card, (card.attribution_taxid,),
                       True)
    # A card with no attribution key: the opening keeps it, and the reads
    # are taken from the entry's counted row.
    return Opening(key, entry, ncbi, card, None, False)


def open_from_watched(key: int, panel: AlertPanel,
                      view: Any) -> Optional[Opening]:
    """A watched card's entry key (the manager's key, ``entry_key``, as the
    card carries it), read from the row the card counts. By the NCBI taxid
    alone, fork entries sharing it (E. coli, E. coli_E, E. coli_F) all
    opened the first fork's report. None when the sample's Organisms view
    shows no watched card with that key or the manager holds no such
    entry."""
    card = next((w for w in view.watched if w.entry_key == key), None)
    entry = dict(_active_entries()).get(key)
    if card is None or entry is None:
        return None
    return _counted_opening(key, panel, (key, entry), card.counted_taxid)


def open_from_organism(taxid: int, panel: AlertPanel,
                       view: Any) -> Optional[Opening]:
    """An Organisms card's taxid, a report row's (database) taxid, in the
    sample's Organisms view ``view``. A row some watched card counts is that
    entry's report (on a node two entries count, the alert card's entry);
    the taxid a watched card carries without counting a row is that entry's;
    any other row is its own. None when the page shows no card with it."""
    rows = {row.taxid for row in view.rows}
    shown = {w.taxid: w for w in view.watched if w.taxid is not None}
    if taxid not in rows and taxid not in shown:
        return None
    counting = [w for w in view.watched if w.counted_taxid == taxid]
    if counting:
        card = _card_by_node(panel, taxid)
        chosen = next((w for w in counting
                       if card is not None and w.ncbi_taxid == card.taxid),
                      counting[0])
        found = _entry_by_ncbi(_active_entries(), chosen.ncbi_taxid,
                               chosen.taxid)
        if found is not None:
            return _counted_opening(taxid, panel, found, taxid)
    elif taxid in shown and taxid not in rows:
        watched = shown[taxid]
        found = _entry_by_ncbi(_active_entries(), watched.ncbi_taxid, taxid)
        if found is not None:
            return _counted_opening(taxid, panel, found,
                                    watched.counted_taxid)
    return Opening(taxid, None, taxid, None, (taxid,), False)
