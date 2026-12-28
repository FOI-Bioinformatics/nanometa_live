"""The Watch star of an organism row (plan 4g, Task 13; design decision 21).

``set_row_watched`` is called by Dash's star and by
``PUT /organisms/{taxid}/watched``. A report row carries a database taxid,
which is no entry's id, so which entry it is has to be decided here; a
watched card names its own entry and does not come this way. The change
itself is the watchlist service's (``core/watchlist/service.py``).

A press never lowers the row's alarm (ruling R26): an entry that is switched
on or added takes the row from the one that counts it, so the verdict's own
matching is asked which one that is, and nothing that would alarm less is put
in its place.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import replace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.taxonomy import database_profile, taxid_mapping
from nanometa_live.core.taxonomy.ranks import is_species_rank, rank_plain_label
from nanometa_live.core.taxonomy.validation_taxids import entry_node
from nanometa_live.core.watchlist.broad_taxa import entry_owns_row
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.service_outcomes import (
    CONFIRM_ALERT, CONFIRM_ALERT_TITLE, CONFIRM_UNCHECKED_TITLE, INVALID,
    NO_SERVICE_SENTENCE, NOT_SAVED, OK, WatchlistOutcome)
from nanometa_live.core.watchlist.taxonomy_matcher import get_taxonomy_matcher
from nanometa_live.viewmodels.acknowledgements import results_unread
from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL, AlertPanel, entry_identity, raised_alerts)
from nanometa_live.viewmodels.verdict import gather_verdict

logger = logging.getLogger(__name__)

#: What a species added by its star is recorded with when no entry is
#: related to it.
THREAT_LEVEL, ALERT_THRESHOLD = "moderate", 10

#: The title under which Dash states what a star changed.
CHANGED_TITLE = "Watchlist changed"
ALREADY_WATCHED = (
    "{name} is on the watchlist already and counts this row; nothing was "
    "changed.")
NOT_WATCHED = "{name} is not on the watchlist; nothing was changed."
SHARED_NODE = (
    "{names} are counted under the same taxid, so nothing was changed. "
    "Switch off the one meant on its own card.")
COUNTED_BY_NAME = (
    "The watched organism {names} counts this row, but the row's taxid is "
    "not recorded for it, so nothing was changed. Switch it off on its own "
    "card.")
SEVERAL_OFF = (
    "{names} are switched off and each could be this row, so nothing was "
    "changed. Switch on the one meant on the Watchlist page.")
ALARMS_LESS = (
    "{name} is switched off and would alarm less than {counting}, which "
    "counts this row in the alerts, so nothing was changed. It can be "
    "switched on on the Watchlist page.")
ON_FOR_THE_ROW = "{name} is on; the reads of this row are counted there."
ADDED_WITH_LEVEL = "Added: {name}, with the threat level of {related}."
#: Switched off while its alert is shown (ruling R30).
ALERT_GONE = "{name} is off. Its alert is no longer raised."
#: Asked before an organism behind ACTION REQUIRED is switched off (R32).
ENDS_AN_ALERT = (
    "{name} has a present alert with {reads:,} reads. If it is switched off, "
    "its alert is no longer raised and the verdict no longer counts it. The "
    "other organisms on the watchlist are still watched.")
#: Asked when the results cannot be read for such an alert.
UNCHECKED = (
    "It could not be checked whether {name} is behind a present alert. If it "
    "is switched off, no alert is raised for it and the verdict does not "
    "count it.")
ABOVE_SPECIES = (
    "{name} is {rank}; the star watches species. To watch it, use Add "
    "Custom Species on the Watchlist page.")

#: The lowest score at which the verdict counts a row for an entry, and the
#: lowest that is the entry's own name, an alternative one or a GTDB form of
#: it (``taxonomy_matcher``); between them only the first two words, or a
#: part of the name, agree. ``OWN`` is added for an entry that the row is by
#: its number.
COUNTED_SCORE, NAME_SCORE, OWN = 0.7, 0.9, 2

#: The threat levels, the most severe first.
_SEVERITY = ("critical", "high", "moderate", "low")

#: (stable id, entry)
Held = Tuple[str, object]
#: (score, (stable id, entry))
Scored = Tuple[float, Held]


def _scored(held: Sequence[Held], taxid: int, name: str) -> List[Scored]:
    """The entries that count the row, or would if they were on, each with
    its score: the verdict's name matcher's, and ``OWN`` more where the row's
    number is the entry's node in the database, or on a database whose taxids
    are NCBI's the NCBI taxid of an entry that names no node (*E. coli_E*,
    562 with a node of its own, is not the row 562). Elsewhere the NCBI taxid
    says nothing: the GTDB row 1392 is not *B. anthracis*."""
    matcher = get_taxonomy_matcher()
    variants = database_profile.loaded_database_generates_gtdb_variants()
    ncbi = database_profile.loaded_database_taxids_are_ncbi()
    scored = []
    for entry_id, entry in held:
        _found, score = matcher.match_row_indexed(
            name, matcher.build_entry_index(
                [entry], generates_gtdb_variants=variants))
        if (entry_node(entry.db_taxid, entry.taxid) == taxid
                or (ncbi and not entry.db_taxid and entry.taxid == taxid)):
            score += OWN
        if score >= COUNTED_SCORE:
            scored.append((score, (entry_id, entry)))
    return scored


def _best(scored: Sequence[Scored]) -> List[Held]:
    top = max((score for score, _pair in scored), default=0)
    return [pair for score, pair in scored if score == top]


def _counting(manager, taxid: int, name: str) -> Optional[Dict[str, Any]]:
    """The alert that the verdict raises for this species row when it holds
    reads enough: that of the switched-on entry that counts it, or None."""
    row = {"taxid": taxid, "name": name, "reads": sys.maxsize}
    above, _below = manager.check_organisms_with_mapping_split(
        [row], taxid_mapping.get_mapping_collection())
    return above[0] if above else None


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


def alerts_now(config: Mapping[str, Any], status: Mapping[str, Any],
               dir_seen: bool) -> AlertPanel:
    """The entries behind the alerts that the results raise now, with the
    watchlist as it is now (no cards), for a star that switches one off. The
    hub's held panel can be one tick older than the watchlist: of two
    organisms that share a database node it names the one just switched off.

    ``error`` is set when an alert may be missing: the results, or a report
    of them, could not be read. A results folder that this session never saw
    (``dir_seen``) is none yet, and raises none. Never raises."""
    try:
        result = gather_verdict(
            config=config, status=status, dir_seen=dir_seen,
            validation_has_results=False, available_samples=None)
        alerts = raised_alerts(result.dangerous)
        if (result.unreadable_by_sample
                or results_unread(alerts, result.descriptor.state,
                                  result.total_reads)):
            return replace(alerts, error=result.descriptor.state)
        return alerts
    except Exception as exc:  # noqa: BLE001 - the star asks instead
        logger.warning("The raised alerts could not be read for a watch "
                       "star: %s", type(exc).__name__)
        return replace(EMPTY_ALERT_PANEL, error=type(exc).__name__)


def alert_gone(entry, alerts: AlertPanel) -> Optional[str]:
    """What switching ``entry`` off ends, or None when it has no alert among
    ``alerts``, those raised before the press."""
    if entry_identity(entry.taxid, entry.db_taxid) not in alerts.above_threshold:
        return None
    return ALERT_GONE.format(name=entry.name)


def _question(entry, alerts: AlertPanel) -> Optional[Tuple[str, str]]:
    """What is asked before ``entry`` is switched off, as (title, sentence),
    or None: it is off already, or its alert would not be one of ACTION
    REQUIRED, or it has none. A moderate alert ends with a word
    (``alert_gone``) and no question. Where no alert was found but one may be
    missing (``alerts.error``), that is what is asked about."""
    identity = entry_identity(entry.taxid, entry.db_taxid)
    hit = next((h for h in alerts.action_hits if h.identity == identity), None)
    if not entry.enabled:
        return None
    if hit is not None:
        return CONFIRM_ALERT_TITLE, ENDS_AN_ALERT.format(
            name=entry.name, reads=hit.reads)
    if alerts.error and raised_alerts([{
            "taxid": entry.taxid, "db_taxid": entry.db_taxid,
            "threat_level": entry.threat_level.value}]).action_required:
        return CONFIRM_UNCHECKED_TITLE, UNCHECKED.format(name=entry.name)
    return None


def switch_entry_off(service, entry_id: str, alerts: AlertPanel,
                     confirmed: bool) -> WatchlistOutcome:
    """Switch one entry off, and say so when an alert ends with it. Unless
    ``confirmed``, an entry behind ACTION REQUIRED, or one of which that
    could not be checked, is not switched off: the outcome is the question to
    ask (``CONFIRM_ALERT``, ruling R32). ``alerts`` are those of
    ``alerts_now``."""
    _key, entry = service.manager.entries_by_id().get(entry_id, (None, None))
    if entry is not None and not confirmed:
        question = _question(entry, alerts)
        if question is not None:
            title, sentence = question
            return WatchlistOutcome(False, CONFIRM_ALERT, sentence,
                                    service.version, changed=False,
                                    entry_id=entry_id, title=title)
    gone = entry is not None and alert_gone(entry, alerts)
    outcome = service.set_entries_enabled([entry_id], False)
    if outcome.ok and outcome.changed and gone:
        return replace(outcome, sentence=gone)
    return outcome


def _unchanged(service, sentence: str, code: str = OK) -> WatchlistOutcome:
    return WatchlistOutcome(code == OK, code, sentence, service.version,
                            changed=False)


def _switch_off(service, scored: Sequence[Scored], name: str,
                counted_by: Sequence[str], alerts: AlertPanel,
                confirmed: bool) -> WatchlistOutcome:
    """Switch off the one entry that is certainly the row, by its number."""
    on = [(score, pair) for score, pair in scored if pair[1].enabled]
    own = [pair for score, pair in on if score >= OWN]
    if len(own) > 1:
        return _unchanged(service, SHARED_NODE.format(names=_names(own)), INVALID)
    if own:
        return switch_entry_off(service, own[0][0], alerts, confirmed)
    by_name = list(counted_by) or [
        entry.name for _i, entry in _best(
            [item for item in on if item[0] >= NAME_SCORE])]
    if by_name:
        return _unchanged(service, COUNTED_BY_NAME.format(
            names=_joined(by_name)), INVALID)
    return _unchanged(service, NOT_WATCHED.format(name=name))


def _switch_on(service, pair: Held, its_card: bool,
               counting: Optional[Dict[str, Any]]) -> WatchlistOutcome:
    """Switch an entry on, unless the row would alarm less for it than for
    the entry that counts it now (``counting``, its alert)."""
    entry_id, entry = pair
    if counting and (_severity(entry.threat_level.value)
                     > _severity(counting["threat_level"])
                     or entry.alert_threshold > counting["threshold"]):
        return _unchanged(service, ALARMS_LESS.format(
            name=entry.name, counting=counting["name"]), INVALID)
    outcome = service.set_entries_enabled([entry_id], True)
    if outcome.ok and not its_card:
        return replace(outcome, sentence=ON_FOR_THE_ROW.format(name=entry.name))
    return outcome


def _add(service, taxid: int, name: str, related: Sequence[Held],
         counting: Optional[Dict[str, Any]]) -> WatchlistOutcome:
    """Add the row as a custom species, recorded by its database taxid --
    the number is a node of the loaded database and nothing more -- with the
    alarm of the entries it is related to.

    It is not recorded as an NCBI taxid, not even on a database whose taxids
    are NCBI's: a hybrid (flextaxd) build is such a database as a whole while
    its grafted nodes carry numbers of their own, and nothing marks them. The
    preparation then asked NCBI about a grafted number, which is unassigned
    there today and would be another organism's once assigned (owner question
    4 of plan 4g, answered 2026-12-19). The entry therefore has no NCBI taxid
    and its genome is looked up by name; a node of its own also keeps it from
    being merged into an entry that carries the same number.
    """
    alarm, taken_from = _alarm_of(related, counting)
    species = {"name": name, **alarm, "enabled": True, "db_taxid": taxid}
    outcome = service.add_custom(species)
    if outcome.ok and taken_from is not None:
        return replace(outcome, sentence=ADDED_WITH_LEVEL.format(
            name=name, related=taken_from))
    return outcome


def set_row_watched(*, taxid: int, name: str, rank: Optional[str],
                    watched: bool, counted_by: Sequence[str] = (),
                    alerts: AlertPanel = EMPTY_ALERT_PANEL,
                    confirmed: bool = False) -> WatchlistOutcome:
    """Put the report row ``taxid`` (``name`` in the report) on the watchlist
    or take it off: the state asked for, never a flip.

    ``counted_by`` names the watched cards that count the row, where the
    caller has the Organisms view; ``rank`` is the row's, None when the
    report was not read and the name is made up.

    On: every entry, switched on or not, is scored once (``_scored``: the
    row's number first, then the verdict's name matching) and the best one is
    the row's. If that one is on, the row is counted already; where one that
    is on and one that is off score the same, the one that is on is taken. If
    it is off, it is switched on, unless the row would then alarm less than
    it does; several that score the same are named and none is switched on.
    Without any, the row is added as a custom species. A part of the name is enough
    for a species row only: a subspecies is an organism of its own beside its
    species, and is added with that one's threat level and threshold. A row
    above species rank that no entry on the watchlist counts is refused with
    the way to watch it: Add Custom Species on the Watchlist page (the
    verdict counts such an entry's own row, ``core/watchlist/broad_taxa``).

    Off: only the entry that is certainly the row is switched off, not one of
    several and not one that counts it by name alone. With ``alerts``
    (``alerts_now``), an organism that is behind ACTION REQUIRED, or may be,
    is switched off only when ``confirmed``, and the answer says that an
    alert ends.
    """
    service = get_watchlist_service()
    if service is None:
        return WatchlistOutcome(False, NOT_SAVED, NO_SERVICE_SENTENCE, "")
    service.refresh_if_changed()
    known = name if rank else ""
    scored = _scored([(entry_id, entry) for entry_id, (_key, entry)
                      in service.manager.entries_by_id().items()], taxid, known)
    if not watched:
        return _switch_off(service, scored, name, counted_by, alerts,
                           confirmed)

    least = COUNTED_SCORE if rank == "S" else NAME_SCORE
    top = max((score for score, _pair in scored), default=0)
    best = _best(scored) if top >= least else []
    if rank is not None and not is_species_rank(rank):
        # Above species rank only an entry that owns the row is the row's:
        # a name that merely matches does not count it.
        ncbi = database_profile.loaded_database_taxids_are_ncbi()
        best = [pair for pair in best
                if entry_owns_row(pair[1], name, taxid, ncbi)]
    on = list(counted_by) or [e.name for _i, e in best if e.enabled]
    if on:
        return _unchanged(service, ALREADY_WATCHED.format(name=on[0]))
    if rank is not None and not is_species_rank(rank) and not best:
        word = rank_plain_label(rank).lower()
        article = "an" if word[:1] in "aeiou" else "a"
        return _unchanged(service, ABOVE_SPECIES.format(
            name=name, rank=f"{article} {word}"), INVALID)
    if len(best) > 1:
        return _unchanged(service, SEVERAL_OFF.format(names=_names(best)), INVALID)
    counting = _counting(service.manager, taxid, known)
    if best:
        return _switch_on(service, best[0], top >= NAME_SCORE, counting)
    return _add(service, taxid, name, _best(scored), counting)
