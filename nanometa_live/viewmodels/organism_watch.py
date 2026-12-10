"""The Watch star of an organism row (plan 4g, Task 13; design decision 21).

``set_row_watched`` is called by Dash's star and by
``PUT /organisms/{taxid}/watched``. A report row carries a database taxid,
which is no entry's id, so which entry it is has to be decided here; a
watched card names its own entry and does not come this way. The change
itself is the watchlist service's (``core/watchlist/service.py``).

A press never lowers an alarm (ruling R26). An entry that is switched on or
added takes the row from the one that counts it, with that one's threat level
and alert threshold: so the verdict's own matching is asked which entry that
is, and nothing that would alarm less is put in its place.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

from nanometa_live.core.taxonomy import database_profile, taxid_mapping
from nanometa_live.core.taxonomy.ranks import is_species_rank, rank_plain_label
from nanometa_live.core.taxonomy.validation_taxids import entry_node
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.service_outcomes import (
    INVALID, NO_SERVICE_SENTENCE, NOT_SAVED, OK, WatchlistOutcome)
from nanometa_live.core.watchlist.taxonomy_matcher import get_taxonomy_matcher

#: What a species added by its star is recorded with when no entry is
#: related to it.
THREAT_LEVEL, ALERT_THRESHOLD = "moderate", 10

#: The title under which Dash states what a star changed.
CHANGED_TITLE = "Watchlist changed"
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
    "{name} is on the watchlist and counts this row in the alerts; nothing "
    "was changed.")
SEVERAL_OFF = (
    "{names} are switched off and each could be this row, so nothing was "
    "changed. Switch on the one meant on the Watchlist page.")
ALARMS_LESS = (
    "{name} is switched off and would alarm less than {counting}, which "
    "counts this row in the alerts, so nothing was changed. Edit {name} on "
    "the Watchlist page, then switch it on.")
ON_FOR_THE_ROW = "{name} is on; the reads of this row are counted there."
ADDED_WITH_LEVEL = "Added: {name}, with the threat level of {related}."
ABOVE_SPECIES = (
    "{name} is {rank}; alerts are raised for species only, so it cannot be "
    "watched here.")

#: The lowest score at which the verdict counts a row for an entry, and the
#: lowest that is the entry's own name, an alternative one or a GTDB form of
#: it (``taxonomy_matcher``); between them only the first two words, or a
#: part of the name, agree.
COUNTED_SCORE, NAME_SCORE = 0.7, 0.9

#: The threat levels, the most severe first.
_SEVERITY = ("critical", "high", "moderate", "low")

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


def _counting(manager, taxid: int, name: str) -> Optional[Dict[str, Any]]:
    """The alert that the verdict raises for this species row when it holds
    reads enough: that of the switched-on entry that counts it, or None."""
    row = {"taxid": taxid, "name": name, "reads": sys.maxsize}
    above, _below = manager.check_organisms_with_mapping_split(
        [row], taxid_mapping.get_mapping_collection())
    return above[0] if above else None


def _scored(held: Sequence[Held], name: str) -> List[Tuple[float, Held]]:
    """The entries that the verdict's name matcher would count a row of this
    name for, switched on or not, each with its score."""
    matcher = get_taxonomy_matcher()
    variants = database_profile.loaded_database_generates_gtdb_variants()
    scored = []
    for entry_id, entry in held:
        index = matcher.build_entry_index(
            [entry], generates_gtdb_variants=variants)
        found, score = matcher.match_row_indexed(name, index)
        if found and score >= COUNTED_SCORE:
            scored.append((score, (entry_id, entry)))
    return scored


def _best(scored: Sequence[Tuple[float, Held]]) -> List[Held]:
    top = max((score for score, _pair in scored), default=0)
    return [pair for score, pair in scored if score == top]


def _could_be(scored: Sequence[Tuple[float, Held]], taxid: int
              ) -> List[Tuple[float, Held]]:
    """Those that could be the row itself. One whose own node is another
    taxid has to carry the row's name in some form: *E. coli_E* is not
    *E. coli*, though the first two words agree."""
    return [(score, (i, entry)) for score, (i, entry) in scored
            if score >= NAME_SCORE
            or entry_node(entry.db_taxid, entry.taxid) in (None, taxid)]


def _severity(level: str) -> int:
    return _SEVERITY.index(level) if level in _SEVERITY else len(_SEVERITY)


def _alarm_of(related: Sequence[Held], counting: Optional[Dict[str, Any]]
              ) -> Tuple[Dict[str, Any], Optional[str]]:
    """What an added species is recorded with, and the name of the entry it
    was taken from: the most severe of the related entries and the one that
    counts the row now, with the lowest alert threshold among them."""
    found = [(e.threat_level.value, e.action_required, e.alert_threshold,
              e.name) for _i, e in related]
    if counting is not None:
        found.append((counting["threat_level"], counting["action_required"],
                      counting["threshold"], counting["name"]))
    if not found:
        return {"threat_level": THREAT_LEVEL,
                "alert_threshold": ALERT_THRESHOLD}, None
    level, action, _threshold, name = min(
        found, key=lambda item: _severity(item[0]))
    return {"threat_level": level, "action_required": action,
            "alert_threshold": min(item[2] for item in found)}, name


def _names(held: Sequence[Held]) -> str:
    return _joined([entry.name for _i, entry in held])


def _joined(names: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _unchanged(service, sentence: str, code: str = OK) -> WatchlistOutcome:
    return WatchlistOutcome(code == OK, code, sentence, service.version,
                            changed=False)


def _switch_on_or_add(service, held: Sequence[Held], own: Sequence[Held],
                      counting: Optional[Dict[str, Any]], *, taxid: int,
                      name: str, known: str) -> WatchlistOutcome:
    """Switch the switched-off entry on that the row is, or add the row as a
    custom species. ``own`` are the entries of its taxid, none of them on,
    ``counting`` is the alert of the entry that counts it now, if any, and
    ``known`` its name, empty where that is made up."""
    alike = _scored(held, known)
    off = _could_be([pair for pair in alike if not pair[1][1].enabled], taxid)
    choice = (_best([pair for pair in off if pair[1] in own]) or own
              or _best(off))
    if len(choice) > 1:
        return _unchanged(service, SEVERAL_OFF.format(names=_names(choice)), INVALID)
    if choice:
        entry_id, entry = choice[0]
        if counting and (
                _severity(entry.threat_level.value)
                > _severity(counting["threat_level"])
                or entry.alert_threshold > counting["threshold"]):
            return _unchanged(service, ALARMS_LESS.format(
                name=entry.name, counting=counting["name"]), INVALID)
        outcome = service.set_entries_enabled([entry_id], True)
        its_card = own or any(pair[0] == entry_id and score >= NAME_SCORE
                              for score, pair in off)
        if outcome.ok and not its_card:
            return replace(outcome,
                           sentence=ON_FOR_THE_ROW.format(name=entry.name))
        return outcome
    ncbi = database_profile.loaded_database_taxids_are_ncbi()
    alarm, related = _alarm_of(_best(alike), counting)
    species = {"name": name, **alarm, "enabled": True,
               "taxid" if ncbi else "db_taxid": taxid}
    if any(entry.taxid == taxid for _i, entry in held):
        # An entry with this NCBI taxid and another node: without a node of
        # its own the species would be merged into that entry.
        species["db_taxid"] = taxid
    outcome = service.add_custom(species)
    if outcome.ok and related is not None:
        return replace(outcome, sentence=ADDED_WITH_LEVEL.format(
            name=name, related=related))
    return outcome


def set_row_watched(*, taxid: int, name: str, rank: Optional[str],
                    watched: bool, counted_by: Sequence[str] = ()) -> WatchlistOutcome:
    """Put the report row ``taxid`` (``name`` in the report) on the watchlist
    or take it off: the state asked for, never a flip.

    ``counted_by`` names the watched cards that count the row, where the
    caller has the Organisms view; ``rank`` is the row's, None when it is
    not known. A row that is watched already stays as it is. Otherwise the
    switched-off entry it is, by its taxid or by the verdict's name matching,
    is switched on. A species row that a switched-on entry counts in the
    alerts is left to it; a subspecies is an organism of its own beside its
    species. A row that no entry is becomes a custom species, recorded by its
    NCBI taxid on a database whose taxids are NCBI's and by its database
    taxid elsewhere, with the alarm of the entry related to it by name, if
    any. One above species rank is refused, because the verdict reads no such
    row. Only an entry that is certainly the row is switched on or off: not
    one of several, and none is switched off that counts the row by name
    alone.
    """
    service = get_watchlist_service()
    if service is None:
        return WatchlistOutcome(False, NOT_SAVED, NO_SERVICE_SENTENCE, "")
    service.refresh_if_changed()

    held = [(entry_id, entry) for entry_id, (_key, entry)
            in service.manager.entries_by_id().items()]
    own = _entries_of_taxid(held, taxid)
    on = [(i, entry) for i, entry in own if entry.enabled]
    # Without a rank the report was not read and the name is made up.
    known = name if rank else ""
    counting = (_counting(service.manager, taxid, known)
                if not on and (rank is None or is_species_rank(rank)) else None)
    by_name = list(counted_by) or (
        [counting["name"]] if counting
        and counting["match_score"] >= NAME_SCORE else [])

    if not watched:
        if len(on) > 1:
            return _unchanged(service, SHARED_NODE.format(names=_names(on)), INVALID)
        if on:
            return service.set_entries_enabled([on[0][0]], False)
        if by_name:
            return _unchanged(service, COUNTED_BY_NAME.format(names=_joined(by_name)),
                              INVALID)
        return _unchanged(service, NOT_WATCHED.format(name=name))

    if on or counted_by:
        return _unchanged(service, ALREADY_WATCHED.format(name=name))
    if rank is not None and not is_species_rank(rank):
        word = rank_plain_label(rank).lower()
        article = "an" if word[:1] in "aeiou" else "a"
        return _unchanged(service, ABOVE_SPECIES.format(
            name=name, rank=f"{article} {word}"), INVALID)
    if counting and rank == "S" and not own:
        return _unchanged(service, COUNTED_ALREADY.format(name=counting["name"]))
    return _switch_on_or_add(service, held, own, counting, taxid=taxid,
                             name=name, known=known)
