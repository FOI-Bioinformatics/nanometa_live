"""The Watch star of an organism row (plan 4g, Task 13; design decision 21).

``set_row_watched`` is called by Dash's star and by
``PUT /organisms/{taxid}/watched``. A report row carries a database taxid,
which is no entry's id, so which entry it is has to be decided here; a
watched card names its own entry and does not come this way. The change
itself is the watchlist service's (``core/watchlist/service.py``).
"""

from __future__ import annotations

from typing import List, Sequence, Tuple

from nanometa_live.core.taxonomy import database_profile
from nanometa_live.core.taxonomy.validation_taxids import entry_node
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.service_outcomes import (
    INVALID, NO_SERVICE_SENTENCE, NOT_SAVED, OK, WatchlistOutcome)

#: What a species added by its star is recorded with.
THREAT_LEVEL, ALERT_THRESHOLD = "moderate", 10

ALREADY_WATCHED = "{name} is already on the watchlist."
NOT_WATCHED = "{name} is not on the watchlist; nothing was changed."
SHARED_NODE = (
    "{names} are counted under the same taxid, so nothing was changed. "
    "Switch off the one meant on its own card.")
COUNTED_BY_NAME = (
    "The watched organism {names} counts this row, but the row's taxid is "
    "not recorded for it, so nothing was changed. Switch it off on its own "
    "card.")

#: (stable id, entry)
Held = Tuple[str, object]


def _entries_of_taxid(held: Sequence[Held], taxid: int) -> List[Held]:
    """The entries that a row with this database taxid is: those whose node
    in the database it is, and on a database whose taxids are NCBI's those
    with this NCBI taxid that name no node (*E. coli_E*, 562 with a node of
    its own, is not the row 562). Elsewhere the NCBI taxid says nothing: the
    GTDB row 1392 is not *B. anthracis*. Entries switched off count."""
    ncbi = database_profile.loaded_database_taxids_are_ncbi()
    found = []
    for entry_id, entry in held:
        if (entry_node(entry.db_taxid, entry.taxid) == taxid
                or (ncbi and not entry.db_taxid and entry.taxid == taxid)):
            found.append((entry_id, entry))
    return found


def _same_name(entry, name: str) -> bool:
    return (entry.name or "").strip().casefold() == name.strip().casefold()


def _joined(names: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def set_row_watched(*, taxid: int, name: str, watched: bool,
                    counted_by: Sequence[str] = ()) -> WatchlistOutcome:
    """Put the report row ``taxid`` (``name`` in the report) on the watchlist
    or take it off: the state asked for, never a flip.

    ``counted_by`` names the watched cards that count the row, where the
    caller has the Organisms view. A row that is watched already stays as it
    is. Otherwise the entry it is, or one of its name, is switched on; one
    that no entry is becomes a custom species, recorded by its NCBI taxid on
    a database whose taxids are NCBI's and by its database taxid elsewhere.
    Only an entry that is certainly the row is switched off: not one of
    several with its taxid, and not one that counts it by name alone.
    """
    service = get_watchlist_service()
    if service is None:
        return WatchlistOutcome(False, NOT_SAVED, NO_SERVICE_SENTENCE, "")
    service.refresh_if_changed()

    def unchanged(sentence: str, code: str = OK) -> WatchlistOutcome:
        return WatchlistOutcome(code == OK, code, sentence, service.version)

    held = [(entry_id, entry) for entry_id, (_key, entry)
            in service.manager.entries_by_id().items()]
    own = _entries_of_taxid(held, taxid)
    named = [(i, entry) for i, entry in held if _same_name(entry, name)]
    on = [(i, entry) for i, entry in own if entry.enabled]
    by_name = list(counted_by) or [e.name for _i, e in named if e.enabled]

    if not watched:
        if len(on) > 1:
            return unchanged(SHARED_NODE.format(
                names=_joined([e.name for _i, e in on])), INVALID)
        if on:
            return service.set_entries_enabled([on[0][0]], False)
        if by_name:
            return unchanged(COUNTED_BY_NAME.format(names=_joined(by_name)),
                             INVALID)
        return unchanged(NOT_WATCHED.format(name=name))

    if on or by_name:
        return unchanged(ALREADY_WATCHED.format(name=name))
    # Switched off: the one of the row's name before another of its taxid.
    choice = [pair for pair in own if pair in named] or own or named
    if choice:
        return service.set_entries_enabled([choice[0][0]], True)
    ncbi = database_profile.loaded_database_taxids_are_ncbi()
    species = {"name": name, "threat_level": THREAT_LEVEL,
               "alert_threshold": ALERT_THRESHOLD, "enabled": True,
               "taxid" if ncbi else "db_taxid": taxid}
    if any(entry.taxid == taxid for _i, entry in held):
        # An entry with this NCBI taxid and another node: without a node of
        # its own the species would be merged into that entry.
        species["db_taxid"] = taxid
    return service.add_custom(species)
