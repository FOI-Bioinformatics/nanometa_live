"""The Watch star of an organism row (plan 4g, Task 13; design decision 21).

``set_row_watched`` is called by Dash's star and by
``PUT /organisms/{taxid}/watched``. A report row carries a database taxid,
which is no entry's id, so which entry it is has to be decided here; a
watched card names its own entry and does not come this way. The change
itself is the watchlist service's (``core/watchlist/service.py``).
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from nanometa_live.core.taxonomy import database_profile
from nanometa_live.core.taxonomy.ranks import is_species_rank, rank_plain_label
from nanometa_live.core.taxonomy.validation_taxids import entry_node
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.service_outcomes import (
    INVALID, NO_SERVICE_SENTENCE, NOT_SAVED, OK, WatchlistOutcome)
from nanometa_live.core.watchlist.taxonomy_matcher import get_taxonomy_matcher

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
COUNTED_ALREADY = (
    "{names} is on the watchlist and counts this row in the alerts; nothing "
    "was changed.")
SEVERAL_OFF = (
    "{names} are switched off and each could be this row, so nothing was "
    "changed. Switch on the one meant on the Watchlist page.")
ABOVE_SPECIES = (
    "{name} is {rank}; alerts are raised for species only, so it cannot be "
    "watched here.")

#: The lowest score at which the verdict counts a row for an entry, and the
#: lowest that is the entry's own name, an alternative one or a GTDB form of
#: it (``taxonomy_matcher``); between them only the first two words, or a
#: part of the name, agree.
COUNTED_SCORE, NAME_SCORE = 0.7, 0.9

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


def _best_by_name(held: Sequence[Held], taxid: int, name: str,
                  least: float = COUNTED_SCORE) -> List[Held]:
    """The entries that the verdict's name matcher would count this row for,
    switched on or not: those with the best score, ``least`` at least. An
    entry whose own node is another taxid has to carry the row's name in some
    form: *E. coli_E* is not *E. coli*, though the first two words agree."""
    matcher = get_taxonomy_matcher()
    variants = database_profile.loaded_database_generates_gtdb_variants()
    scored = []
    for entry_id, entry in held:
        index = matcher.build_entry_index(
            [entry], generates_gtdb_variants=variants)
        found, score = matcher.match_row_indexed(name, index)
        elsewhere = entry_node(entry.db_taxid, entry.taxid) not in (None, taxid)
        if found and score >= (NAME_SCORE if elsewhere else least):
            scored.append((score, (entry_id, entry)))
    best = max((score for score, _pair in scored), default=0)
    return [pair for score, pair in scored if score == best]


def _names(held: Sequence[Held]) -> str:
    return _joined([entry.name for _i, entry in held])


def _joined(names: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def set_row_watched(*, taxid: int, name: str, rank: Optional[str],
                    watched: bool, counted_by: Sequence[str] = ()) -> WatchlistOutcome:
    """Put the report row ``taxid`` (``name`` in the report) on the watchlist
    or take it off: the state asked for, never a flip.

    ``counted_by`` names the watched cards that count the row, where the
    caller has the Organisms view; ``rank`` is the row's, None when it is
    not known. A row that is watched already stays as it is. Otherwise the
    switched-off entry it is, by its taxid or by the verdict's name matching,
    is switched on: a species added beside it would take the row from it, and
    with it the entry's threat level. A row that no entry is becomes a custom
    species, recorded by its NCBI taxid on a database whose taxids are NCBI's
    and by its database taxid elsewhere; one above species rank is refused,
    because the verdict reads no such row. Only an entry that is certainly
    the row is switched on or off: not one of several, and none is switched
    off that counts the row by name alone.
    """
    service = get_watchlist_service()
    if service is None:
        return WatchlistOutcome(False, NOT_SAVED, NO_SERVICE_SENTENCE, "")
    service.refresh_if_changed()

    def unchanged(sentence: str, code: str = OK) -> WatchlistOutcome:
        return WatchlistOutcome(code == OK, code, sentence, service.version,
                                changed=False)

    held = [(entry_id, entry) for entry_id, (_key, entry)
            in service.manager.entries_by_id().items()]
    own = _entries_of_taxid(held, taxid)
    on = [(i, entry) for i, entry in own if entry.enabled]
    # A part of the name says enough only of a species row that no entry is:
    # a subspecies is an organism of its own beside its watched species,
    # whose row counts the same reads, and without a rank the report was not
    # read and the name is made up.
    alike = [] if on else _best_by_name(
        [(i, entry) for i, entry in held if entry.enabled], taxid, name,
        COUNTED_SCORE if rank == "S" and not own else NAME_SCORE)
    by_name = list(counted_by) or [e.name for _i, e in alike]

    if not watched:
        if len(on) > 1:
            return unchanged(SHARED_NODE.format(
                names=_names(on)), INVALID)
        if on:
            return service.set_entries_enabled([on[0][0]], False)
        if by_name:
            return unchanged(COUNTED_BY_NAME.format(names=_joined(by_name)),
                             INVALID)
        return unchanged(NOT_WATCHED.format(name=name))

    if on or counted_by:
        return unchanged(ALREADY_WATCHED.format(name=name))
    if rank is not None and not is_species_rank(rank):
        word = rank_plain_label(rank).lower()
        article = "an" if word[:1] in "aeiou" else "a"
        return unchanged(ABOVE_SPECIES.format(
            name=name, rank=f"{article} {word}"), INVALID)
    if alike:
        return unchanged(COUNTED_ALREADY.format(names=_names(alike)))
    off = [pair for pair in held if not pair[1].enabled]
    choice = (_best_by_name(own, taxid, name) or own
              or _best_by_name(off, taxid, name,
                               COUNTED_SCORE if rank else NAME_SCORE))
    if len(choice) > 1:
        return unchanged(SEVERAL_OFF.format(names=_names(choice)), INVALID)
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
