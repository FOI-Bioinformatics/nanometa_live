"""The watchlist service: the one owner of watchlist changes (plan 4d).

Design decisions 1 to 5, 8b and 9. Every change to the watchlist, from Dash,
the API or the report command, goes through one ``WatchlistService`` per
process. An operation:

1. takes the service's operation lock (changes of this process are applied
   one at a time);
2. applies its one change to the project's state file under the file's own
   lock (``state_file.change_state``), so a change another process made
   since this one last read the file is kept;
3. loads the state written into the ``WatchlistManager`` singleton
   (``apply_state``) and moves the service's version;
4. after both locks are released, calls ``on_change`` once (the hub's wake).

A change that cannot be written is not made: the manager and the version are
left as they were and the outcome says why (``not_saved``). No operation is
a flip: a toggle carries the wanted state. A change callback handed to
``change_state`` is pure (it never reads or writes the state file itself,
which would wait on the lock its caller holds).

A service made with ``read_only=True`` (the report command, decision 8b)
loads the state file and never writes it: its operations change only this
process's manager.

The state file of a project is ``NanometaPaths.watchlist_state``. At boot
the file is used when it can be read; an unreadable file is moved aside and
its previous copy used (``state_file.read_state``); with neither, the
configuration's ``watchlist`` block seeds a new file. A file that exists but
cannot be opened (permissions, I/O error) is never written over: the
configuration's block is used in memory, ``state_unreadable`` is set, and
every change is refused (``not_saved``) until the file can be read again
(``change_state`` re-reads it under the lock each time). What happened is
kept in ``startup_note`` until ``dismiss_startup_note``.

This module imports no pydantic and no ``nanometa_live.api`` module: the
Dash app imports it.
"""

from __future__ import annotations

import copy
import json
import logging
import secrets
import threading
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import yaml

from nanometa_live.core.watchlist.add_checks import custom_species_problem, positive_int
from nanometa_live.core.watchlist.state_file import (
    EntryRef,
    StateFileError,
    StateReadError,
    StateWriteError,
    WatchlistState,
    change_state,
    file_stamp,
    read_state,
    stable_entry_id,
)
from nanometa_live.core.watchlist.watchlist_manager import (
    EDITABLE_FIELDS,
    VERIFICATION_FIELDS,
    WatchlistEntry,
    WatchlistManager,
    WatchlistSource,
    _get_watchlist_loader,
    entry_ref,
    get_watchlist_manager,
    normalize_organism_type,
    ref_of_record,
)

logger = logging.getLogger(__name__)

# Outcome codes.
OK = "ok"
UNKNOWN_ENTRY = "unknown_entry"
UNKNOWN_LIST = "unknown_list"
NOT_CUSTOM = "not_custom"
BUILTIN_LIST = "builtin_list"
CHANGED_SINCE_OPENED = "changed_since_opened"
INVALID = "invalid"
NOT_SAVED = "not_saved"
#: A change that was made (``ok``) and names switched-on lists that no
#: watchlist folder of the project holds (``adopt_state_file``).
LISTS_MISSING = "lists_missing"
#: An operation that was asked for nothing the watchlist holds and changed
#: nothing (``apply_verification`` with no result naming an entry).
NOTHING_APPLIED = "nothing_applied"

#: The keys of a configuration that place the project's watchlist folders.
LIST_DIRS_KEYS = ("data_dir", "project_dir", "results_output_directory", "main_dir")

#: A stamp younger than this (ns) is re-read by ``refresh_if_changed`` even
#: when it equals the held one: on a coarse clock two writes within one tick
#: can share a stamp (the "racy" window of git's index, same remedy).
RACY_WINDOW_NS = 2_000_000_000

_THREATS = ("critical", "high", "moderate", "low")
_TEXT_FIELDS = ("common_name", "notes", "annotation")

UNKNOWN_ENTRY_SENTENCE = "No watchlist entry has this id; the watchlist may have changed."
NOT_CUSTOM_SENTENCE = (
    "Only a custom species can be removed; an entry of a watchlist file can "
    "be switched off.")
BUILTIN_LIST_SENTENCE = "Only custom watchlists can be deleted."
CHANGED_SENTENCE = (
    "This entry was changed since the dialog was opened; nothing was saved. "
    "The current values are shown.")
NAME_REQUIRED_SENTENCE = "A species name is required."
#: The title under which Dash states a refused watchlist change.
NOT_CHANGED_TITLE = "Watchlist not changed"
NO_SERVICE_SENTENCE = (
    "The watchlist service is not running in this process; nothing was "
    "changed.")


@dataclass(frozen=True)
class StartupNote:
    """What boot found and used.

    ``source`` is ``file`` (the state file), ``previous`` (the previous copy,
    after the state file was found unreadable and moved aside), ``seeded``
    (the configuration's block, written as a new state file), ``empty``
    (seeded, and nothing is watched) or ``unreadable`` (the state file could
    not be opened; the configuration's block is used in memory and nothing
    is saved). ``unresolved`` are the state's records that name no organism
    of any available list; ``missing_lists`` the enabled list ids no
    watchlist folder holds. ``sentence`` states all of it, or is None when
    there is nothing to say.
    """

    source: str
    recovered_from: Optional[Path]
    unresolved: List[EntryRef] = field(default_factory=list)
    sentence: Optional[str] = None
    missing_lists: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class WatchlistOutcome:
    """The result of one operation: ``ok``, a ``code`` from the list above,
    a sentence for the operator and the service's version after it."""

    ok: bool
    code: str
    sentence: str
    version: str


def _never_raises(operation):
    """An operation answers with an outcome, never an exception: anything
    unexpected is logged and answered as ``not_saved`` naming its type."""
    import functools

    @functools.wraps(operation)
    def wrapper(self, *args, **kwargs):
        try:
            return operation(self, *args, **kwargs)
        except Exception as exc:
            logger.exception("Watchlist operation %s failed", operation.__name__)
            return self._outcome(False, NOT_SAVED,
                                 f"The change was not saved ({type(exc).__name__}); "
                                 "the watchlist is unchanged.")

    return wrapper


class _Refused(Exception):
    """Raised inside a change to stop it; nothing is written."""

    def __init__(self, code: str, sentence: str):
        super().__init__(sentence)
        self.code = code
        self.sentence = sentence


def _empty_state() -> WatchlistState:
    return WatchlistState(enabled_lists=[], disabled=[], custom=[],
                          overrides=[], verification=[])


def _copy(state: Optional[WatchlistState]) -> WatchlistState:
    return copy.deepcopy(state) if state is not None else _empty_state()


def _same(a: Optional[WatchlistState], b: Optional[WatchlistState]) -> bool:
    if a is None or b is None:
        return a is b
    return a.to_yaml() == b.to_yaml()


def _has_content(state: WatchlistState) -> bool:
    return bool(state.enabled_lists or state.custom)


def _list_dirs(config: Mapping[str, Any]) -> Dict[str, Any]:
    return {key: config.get(key) for key in LIST_DIRS_KEYS if config.get(key)}


def state_path_for(config: Mapping[str, Any]) -> Path:
    """The project's state file, resolved as ``NanometaPaths`` does."""
    from nanometa_live.core.utils.paths import NanometaPaths

    return NanometaPaths.from_config(dict(config or {})).watchlist_state


def _names(refs: Sequence[EntryRef], limit: int = 5) -> str:
    shown = [ref.name or "(unnamed)" for ref in refs[:limit]]
    rest = len(refs) - len(shown)
    return ", ".join(shown) + (f" and {rest} more" if rest > 0 else "")


def _type(exc: BaseException) -> str:
    error = getattr(exc, "error", None)
    return type(error if isinstance(error, BaseException) else exc).__name__


def state_from_manager(manager: WatchlistManager,
                       order: Sequence[str] = (),
                       available: Optional[Set[str]] = None) -> WatchlistState:
    """The state that reproduces what a manager loaded from a configuration.

    Used to seed a project's first state file from the configuration's
    ``watchlist`` block: the block is loaded by ``load_config`` (the path
    boot used before the state file existed), and the result is recorded.
    The enabled lists keep the order of ``order`` (the block's ``builtin``
    list), because load order decides how two lists' entries merge.

    ``available`` is the set of list ids discovery finds in the project's
    watchlist folders (None: every list the manager enabled counts as one).
    A list loaded from a file outside those folders (a ``custom_files``
    path) cannot be loaded again by its id, so its entries are recorded as
    custom species and its id is not recorded as a switched-on list: the
    organisms stay screened after a restart, and no file is copied.
    """
    with manager._lock:
        held = set(manager._enabled_watchlists)
        lists = held if available is None else held & set(available)
        dropped = held - lists
        if available is not None:
            # A list id that discovery cannot find and that holds no entry
            # (a file that could not be read) is kept, so boot states it as
            # missing rather than dropping it without a word.
            holding = set()
            for entry in manager._entries.values():
                holding |= set(entry.watchlist_ids) | {entry.watchlist_id}
            lists |= {wl for wl in dropped if wl not in holding}
        enabled_lists = [wl for wl in dict.fromkeys(str(w) for w in order) if wl in lists]
        enabled_lists += sorted(wl for wl in lists if wl not in enabled_lists)
        custom: List[dict] = []
        overrides: List[dict] = []
        disabled: List[EntryRef] = []
        for entry in manager._entries.values():
            ref = entry_ref(entry)
            from_list = bool(entry.watchlist_ids & lists) or (
                entry.watchlist_id in lists)
            if entry.source != WatchlistSource.BUILTIN and not from_list:
                data = entry.to_dict()
                data.pop("watchlist_id", None)
                data.pop("watchlist_ids", None)
                data["enabled"] = True
                if not ref.taxid:
                    data["taxid"] = 0
                custom.append(data)
            elif entry.user_override:
                overrides.append({
                    **ref.to_yaml(),
                    "fields": {
                        "alert_threshold": entry.alert_threshold,
                        "threat_level": entry.threat_level.value,
                    },
                })
            if not entry.enabled:
                disabled.append(ref)
    return WatchlistState(enabled_lists=enabled_lists, disabled=disabled,
                          custom=custom, overrides=overrides, verification=[])


class WatchlistService:
    """The process's owner of watchlist changes (module docstring).

    Readers never take the operation lock: ``version``, ``startup_note``,
    ``shared_with_another_instance`` and ``state_unreadable`` are plain
    attributes, and the manager has its own lock.
    """

    def __init__(self, *, read_only: bool = False,
                 manager: Optional[WatchlistManager] = None,
                 clock: Callable[[], datetime] = datetime.now):
        self.read_only = bool(read_only)
        self.on_change: Optional[Callable[[], None]] = None
        self._manager_override = manager
        self._clock = clock
        self._boot_id = secrets.token_hex(4)
        self._n = 0
        self._op_lock = threading.Lock()
        self._path: Optional[Path] = None
        self._dirs: Dict[str, Any] = {}
        self._state: WatchlistState = _empty_state()
        self._stamp = None
        self.state_unreadable = False
        self.shared_with_another_instance = False
        self.startup_note: Optional[StartupNote] = None

    # ------------------------------------------------------------------
    # Readers
    # ------------------------------------------------------------------

    @property
    def version(self) -> str:
        return f"{self._boot_id}-{self._n}"

    @property
    def manager(self) -> WatchlistManager:
        return self._manager_override or get_watchlist_manager()

    @property
    def path(self) -> Optional[Path]:
        return self._path

    def state(self) -> WatchlistState:
        """A copy of the state the manager was last loaded from."""
        return _copy(self._state)

    def dismiss_startup_note(self) -> None:
        self.startup_note = None

    def entry_id_of(self, manager_key: int) -> Optional[str]:
        """The stable id of the entry stored under ``manager_key``, or None."""
        for entry_id, (key, _entry) in self.manager.entries_by_id().items():
            if key == manager_key:
                return entry_id
        return None

    def key_of(self, entry_id: str) -> Optional[int]:
        """The storage key of the entry whose stable id is ``entry_id``."""
        return self.manager.entry_ids().get(str(entry_id))

    def verification_copy(self, entry_ids: Optional[Sequence[str]] = None
                          ) -> Tuple[WatchlistManager, List[Tuple[int, str]]]:
        """What a verification checks, detached from the live watchlist.

        A manager holding copies of the entries named by ``entry_ids``
        (every entry, switched on or off, when None, as Dash's Verify
        Taxonomy IDs checks them), and the (storage key, stable id) of each
        in Dash's order: threat level, then name. Ids the watchlist does not
        hold are left out. The stable id is taken before the check, which
        can fill an entry's NCBI taxid and so change its id. Checking the
        copy changes no live entry; the results reach the watchlist only
        through ``apply_verification``. Takes no lock but the manager's own,
        so a slow check holds nothing a change needs."""
        held = self.manager.entries_by_id()
        if entry_ids is None:
            chosen = list(held.items())
        else:
            chosen = [(i, held[i]) for i in dict.fromkeys(map(str, entry_ids))
                      if i in held]
        order = {level: rank for rank, level in enumerate(_THREATS)}

        def sort_key(item):
            _id, (_key, entry) = item
            return (order.get(entry.threat_level.value, len(order)), entry.name)

        chosen.sort(key=sort_key)
        targets = [(key, entry_id) for entry_id, (key, _entry) in chosen]
        return self.manager.detached_copy([key for key, _id in targets]), targets

    def custom_keys(self) -> Set[int]:
        """The storage keys of the custom species (the entries the state's
        ``custom`` records resolve to): the entries ``remove_custom`` can
        remove. One index pass for all of them."""
        refs = [ref_of_record(record) for record in self._state.custom]
        return {key for key in self.manager.keys_for_refs(refs).values()
                if key is not None}

    def removable_keys(self) -> Set[int]:
        """The custom species whose removal removes them: those no
        switched-on list also holds. A species a list holds stays on the
        watchlist through the list, so Dash offers no Remove for it."""
        entries = self.manager.get_all_entries()
        enabled = set(self._state.enabled_lists)
        return {key for key in self.custom_keys()
                if key in entries and not (_entry_lists(entries[key]) & enabled)}

    # ------------------------------------------------------------------
    # Boot and reload
    # ------------------------------------------------------------------

    def boot(self, config: Mapping[str, Any]) -> StartupNote:
        """Load the watchlist of the project ``config`` names.

        The state file when it can be read (or its previous copy after a
        recovery); else the configuration's ``watchlist`` block, which is
        then written as the project's state file (not by a read-only
        service). The startup log names the source used.
        """
        config = dict(config or {})
        with self._op_lock:
            self._dirs = _list_dirs(config)
            self._path = state_path_for(config)
            now = self._clock()
            parts: List[str] = []
            recovered_from: Optional[Path] = None
            try:
                read = read_state(self._path, now, recover=not self.read_only)
            except StateReadError as exc:
                state = self._seed(config)
                self._stamp = None
                self.state_unreadable = True
                source = "unreadable"
                parts.append(
                    f"The watchlist state file could not be opened ({_type(exc)}); "
                    "the watchlist of the configuration is used, and changes "
                    "cannot be saved until the file can be read.")
            else:
                recovered_from = read.recovered_from
                if read.state is not None:
                    state, self._stamp, source = read.state, read.stamp, read.source
                    if source == "previous" and recovered_from is not None:
                        parts.append(
                            "The watchlist state file could not be read; it was "
                            f"moved to {recovered_from.name} and its previous "
                            "copy is used.")
                    elif source == "previous":
                        parts.append(
                            "The watchlist state file could not be read; its "
                            "previous copy is used.")
                else:
                    seeded = self._seed(config)
                    state, self._stamp = seeded, None
                    if not self.read_only:
                        try:
                            state, self._stamp = change_state(
                                self._path,
                                lambda held: held if held is not None else _copy(seeded),
                                now)
                        except StateWriteError as exc:
                            parts.append(
                                "The watchlist could not be saved to its state file "
                                f"({_type(exc)}); it is taken from the configuration "
                                "for this session.")
                    source = "seeded" if _has_content(state) else "empty"
                    if recovered_from is not None:
                        parts.insert(0, (
                            "The watchlist state file and its previous copy could "
                            f"not be read; the file was moved to {recovered_from.name} "
                            "and the watchlist was set up again from the "
                            "configuration."))
                        if source == "empty":
                            parts.insert(1, "No list is switched on and no species "
                                            "is watched.")
            self._state = _copy(state)
            unresolved = self.manager.apply_state(self._state, list_dirs_config=self._dirs)
            stated, missing = self._stated_gaps(unresolved)
            if missing:
                parts.append(
                    f"The watchlist file{'s' if len(missing) > 1 else ''} "
                    f"{', '.join(missing)} named as switched on could not be "
                    "found; nothing is screened from "
                    f"{'them' if len(missing) > 1 else 'it'}.")
            if stated:
                parts.append(
                    f"{len(stated)} saved watchlist record"
                    f"{'s name organisms' if len(stated) > 1 else ' names an organism'} "
                    f"that no watchlist file holds now ({_names(stated)}); "
                    f"{'they are' if len(stated) > 1 else 'it is'} kept and not "
                    "applied to any other entry.")
            note = StartupNote(source=source, recovered_from=recovered_from,
                               unresolved=stated, missing_lists=missing,
                               sentence=" ".join(parts) or None)
            self.startup_note = note
            logger.info("Watchlist taken from %s (%s): %d list(s), %d custom "
                        "species", source, self._path, len(state.enabled_lists),
                        len(state.custom))
            if note.sentence:
                logger.warning("Watchlist: %s", note.sentence)
            return note

    def refresh_if_changed(self) -> bool:
        """Reload when the state file changed since this process last read
        or wrote it (another instance on the project). One ``stat`` when
        nothing changed; a stamp younger than ``RACY_WINDOW_NS`` is read
        again. Never raises; True when the watchlist changed."""
        if self._path is None:
            return False
        stamp = file_stamp(self._path)
        if stamp is None:
            return False
        if (stamp == self._stamp and not self.state_unreadable
                and not self._racy(stamp)):
            return False
        changed = False
        with self._op_lock:
            try:
                read = read_state(self._path, self._clock(),
                                  recover=not self.read_only)
            except StateReadError:
                self.state_unreadable = True
                return False
            except Exception:
                logger.exception("Watchlist: reading the state file failed")
                return False
            if read.state is None:
                return False
            if read.recovered_from is not None:
                self.startup_note = StartupNote(
                    source="previous", recovered_from=read.recovered_from,
                    sentence=("The watchlist state file could not be read; it "
                              f"was moved to {read.recovered_from.name} and its "
                              "previous copy is used."))
                logger.warning("Watchlist: %s", self.startup_note.sentence)
            self.state_unreadable = False
            self._stamp = read.stamp
            if not _same(read.state, self._state):
                self._load_locked(read.state)
                self.shared_with_another_instance = True
                changed = True
        if changed:
            self._notify()
        return changed

    @_never_raises
    def adopt_state_file(self, path: Path) -> WatchlistOutcome:
        """Replace the project's watchlist with the state file at ``path``
        (a deployment bundle's), as one change.

        The state is written to this service's own state file (the running
        session's project), so a restart on that project keeps it. A list
        the state names as switched on that none of the project's watchlist
        folders holds is stated in the sentence (the change is still made:
        its records are kept, and it applies when the file is found)."""
        try:
            with open(path, "rb") as handle:
                imported = WatchlistState.from_yaml(
                    yaml.safe_load(handle.read().decode("utf-8")))
        except (OSError, UnicodeDecodeError, yaml.YAMLError, StateFileError) as exc:
            return self._outcome(False, INVALID,
                                 f"The watchlist state in the bundle could not be "
                                 f"read ({_type(exc)}).")
        outcome = self._run(lambda _held: _copy(imported),
                            "The watchlist of the bundle is used.")
        if not outcome.ok:
            return outcome
        available = self._available_list_ids()
        missing = [w for w in imported.enabled_lists if w not in available]
        if not missing:
            return outcome
        plural = len(missing) > 1
        return replace(outcome, code=LISTS_MISSING, sentence=(
            f"{outcome.sentence} The watchlist file{'s' if plural else ''} "
            f"{', '.join(missing)} named as switched on could not be found in "
            "this project's watchlist folders; nothing is screened from "
            f"{'them' if plural else 'it'}."))

    # ------------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------------

    @_never_raises
    def set_list_enabled(self, list_id: str, on: bool) -> WatchlistOutcome:
        list_id = str(list_id or "")
        # Switching off also takes a list that is on and whose file is gone;
        # any other id is refused rather than answered "x is off.".
        known = list_id in self._available_list_ids() or (
            not on and list_id in self._state.enabled_lists)
        if not known:
            return self._outcome(False, UNKNOWN_LIST,
                                 f"No watchlist named {list_id} was found.")

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held)
            if on and list_id not in state.enabled_lists:
                state.enabled_lists.append(list_id)
            if not on:
                state.enabled_lists = [w for w in state.enabled_lists if w != list_id]
            return state

        return self._run(change, f"{list_id} is {'on' if on else 'off'}.")

    @_never_raises
    def set_all_enabled(self, on: bool) -> WatchlistOutcome:
        """Enable All / Disable All: every entry, one write (ruling B)."""
        targets = [(entry_ref(entry), key)
                   for key, entry in self.manager.entries_by_id().values()]
        return self._set_refs_enabled(
            targets, on, f"Every entry is {'on' if on else 'off'}.")

    @_never_raises
    def set_entries_enabled(self, ids: Sequence[str], on: bool) -> WatchlistOutcome:
        targets = []
        held = self.manager.entries_by_id()
        for entry_id in ids or ():
            found = held.get(str(entry_id))
            if found is None:
                return self._outcome(False, UNKNOWN_ENTRY, UNKNOWN_ENTRY_SENTENCE)
            targets.append((entry_ref(found[1]), found[0]))
        word = "on" if on else "off"
        sentence = (f"{targets[0][0].name} is {word}." if len(targets) == 1
                    else f"{len(targets)} entries are {word}.")
        return self._set_refs_enabled(targets, on, sentence)

    @_never_raises
    def update_entry(self, entry_id: str, fields: Mapping[str, Any],
                     opened: Mapping[str, Any]) -> WatchlistOutcome:
        """Edit an entry's fields, refused when the entry's current values
        differ from ``opened`` (those the dialog opened with)."""
        clean, problem = _checked_fields(fields)
        if problem:
            return self._outcome(False, INVALID, problem)
        self.refresh_if_changed()
        with self._op_lock:
            found = self.manager.entries_by_id().get(str(entry_id))
            if found is None:
                return self._outcome(False, UNKNOWN_ENTRY, UNKNOWN_ENTRY_SENTENCE)
            key, entry = found
            ref = entry_ref(entry)
            targets = [(ref, key)]
            current = entry_values(entry)
            entry_lists = _entry_lists(entry)
            for name, value in (opened or {}).items():
                if name in current and (_norm_value(name, value)
                                        != _norm_value(name, current[name])):
                    return self._outcome(False, CHANGED_SINCE_OPENED, CHANGED_SENTENCE)
            held_record = _record_of(self._state, self._matcher(self._state, targets))

            def change(held: Optional[WatchlistState]) -> WatchlistState:
                state = _copy(held if held is not None else self._state)
                matches = self._matcher(state, targets)
                if _record_of(state, matches) != held_record:
                    raise _Refused(CHANGED_SINCE_OPENED, CHANGED_SENTENCE)
                edited = {k: v for k, v in clean.items() if k != "enabled"}
                customs = _custom_indexes(state, matches)
                if customs:
                    state.custom[customs[0]].update(edited)
                # An entry a switched-on list also holds is merged from the
                # list and the custom record at load, and the merge keeps
                # the list's values: the edit is recorded as an override
                # too, which is applied after the merge.
                held_by_list = bool(entry_lists & set(state.enabled_lists))
                if edited and (not customs or held_by_list):
                    # Every override that resolves to this entry is its
                    # record: merge them into one under the current id.
                    fields: Dict[str, Any] = {}
                    position = None
                    kept = []
                    for item in state.overrides:
                        if matches(ref_of_record(item)):
                            fields.update(item.get("fields") or {})
                            position = len(kept) if position is None else position
                        else:
                            kept.append(item)
                    record = {**ref.to_yaml(), "fields": {**fields, **edited}}
                    kept.insert(len(kept) if position is None else position, record)
                    state.overrides = kept
                if "enabled" in clean:
                    _set_enabled(state, [ref], bool(clean["enabled"]), matches)
                return state

            outcome, moved = self._run_locked(change, f"{entry.name} was saved.")
        return self._finish(outcome, moved)

    @_never_raises
    def add_custom(self, entry: Mapping[str, Any]) -> WatchlistOutcome:
        data = dict(entry or {})
        for key in ("taxid", "db_taxid"):
            if data.get(key) in (0, "0"):
                data[key] = None
        name = str(data.get("name") or "").strip()
        if not name:
            return self._outcome(False, INVALID, NAME_REQUIRED_SENTENCE)
        problem = custom_species_problem(
            name, data.get("taxid"), data.get("db_taxid"),
            data.get("alert_threshold"), self.manager.get_all_entries())
        if problem:
            return self._outcome(False, INVALID, problem)
        fields, field_problem = _checked_fields(
            {k: v for k, v in data.items() if k in EDITABLE_FIELDS})
        if field_problem:
            return self._outcome(False, INVALID, field_problem)
        raw = {**{k: v for k, v in data.items()
                  if k in VERIFICATION_FIELDS or k in ("names_alt", "category",
                                                       "action_required")},
               **fields,
               "name": name,
               "taxid": positive_int(data.get("taxid")) or 0,
               "db_taxid": positive_int(data.get("db_taxid")),
               "enabled": True}
        raw.setdefault("threat_level", "moderate")
        raw.setdefault("alert_threshold", 10)
        record = WatchlistEntry.from_dict(raw, WatchlistSource.USER).to_dict()
        record["enabled"] = True
        for key in VERIFICATION_FIELDS:
            if key in raw:
                record[key] = raw[key]
        ref = ref_of_record(record)

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held if held is not None else self._state)
            if _custom_index(state, ref) is not None:
                raise _Refused(INVALID, f"{name} is already on the watchlist.")
            state.custom.append(record)
            state.disabled = [r for r in state.disabled if r.id != ref.id]
            return state

        return self._run(change, f"Added: {name}")

    @_never_raises
    def remove_custom(self, entry_id: str) -> WatchlistOutcome:
        with self._op_lock:
            found = self.manager.entries_by_id().get(str(entry_id))
            if found is None:
                return self._outcome(False, UNKNOWN_ENTRY, UNKNOWN_ENTRY_SENTENCE)
            key, entry = found
            ref = entry_ref(entry)
            targets = [(ref, key)]
            if not _custom_indexes(self._state, self._matcher(self._state, targets)):
                return self._outcome(False, NOT_CUSTOM, NOT_CUSTOM_SENTENCE)
            entry_lists = _entry_lists(entry)
            holding = sorted(entry_lists & set(self._state.enabled_lists))

            def change(held: Optional[WatchlistState]) -> WatchlistState:
                state = _copy(held if held is not None else self._state)
                matches = self._matcher(state, targets)
                customs = _custom_indexes(state, matches)
                if not customs:
                    raise _Refused(NOT_CUSTOM, NOT_CUSTOM_SENTENCE)
                state.custom = [d for i, d in enumerate(state.custom)
                                if i not in customs]
                if entry_lists & set(state.enabled_lists):
                    # A switched-on list still holds the entry: it stays on
                    # the watchlist, and the operator's switch-off, edits and
                    # verification of it are kept.
                    return state
                for name in ("overrides", "verification"):
                    setattr(state, name, [r for r in getattr(state, name)
                                          if not matches(ref_of_record(r))])
                state.disabled = [r for r in state.disabled if not matches(r)]
                return state

            sentence = f"Removed: {ref.name}"
            if holding:
                sentence = (f"Removed the custom record of {ref.name}; it stays "
                            f"on the watchlist through {', '.join(holding)}, "
                            "and its settings are kept.")
            outcome, moved = self._run_locked(change, sentence)
        return self._finish(outcome, moved)

    @_never_raises
    def delete_list(self, list_id: str) -> WatchlistOutcome:
        """Switch a custom (user) list off and delete its file. The state is
        written first, so a failed write leaves the file in place."""
        list_id = str(list_id or "")
        target = next((meta for meta in self._discover() if meta.id == list_id),
                      None)
        if target is None:
            return self._outcome(False, UNKNOWN_LIST,
                                 f"No watchlist named {list_id} was found.")
        if target.source != "user":
            return self._outcome(False, BUILTIN_LIST, BUILTIN_LIST_SENTENCE)

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held if held is not None else self._state)
            state.enabled_lists = [w for w in state.enabled_lists if w != list_id]
            return state

        outcome = self._run(change, f"Removed: {target.name}",
                            before_load=lambda: self._unlink_list(target),
                            always_moved=True)
        if outcome.ok and self._unlink_failed:
            return self._outcome(
                False, NOT_SAVED,
                f"{target.name} was switched off, but its file could not be "
                f"deleted ({self._unlink_failed}).")
        return outcome

    @_never_raises
    def adopt_imported_list(self, path: Path) -> WatchlistOutcome:
        """Switch on a list the import copied into the user watchlist folder,
        loading its current file content."""
        list_id = Path(path).stem
        self._loader().invalidate_cache()
        if list_id not in self._available_list_ids():
            return self._outcome(False, UNKNOWN_LIST,
                                 f"No watchlist named {list_id} was found.")

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held if held is not None else self._state)
            if list_id not in state.enabled_lists:
                state.enabled_lists.append(list_id)
            return state

        # A replaced file under an id already switched on leaves the state as
        # it was; its entries are still read again, so the version moves.
        return self._run(change, f"Imported: {list_id}", always_moved=True)

    @_never_raises
    def apply_verification(self, results: Sequence[Mapping[str, Any]]) -> WatchlistOutcome:
        """Record verification results (``WatchlistEntry.to_dict()`` payloads,
        or dicts with an ``entry_id``) on the entries they name."""
        held = self.manager.entries_by_id()
        by_key = {key: entry for key, entry in held.values()}
        records: Dict[str, dict] = {}
        targets: Dict[str, Tuple[EntryRef, int]] = {}
        for payload in results or ():
            found = held.get(str(payload.get("entry_id") or ""))
            key = found[0] if found is not None else self.manager.key_for_ref(
                ref_of_record(payload))
            entry = by_key.get(key) if key is not None else None
            if entry is None:
                continue
            ref = entry_ref(entry)
            targets[ref.id] = (ref, key)
            records[ref.id] = {**ref.to_yaml(),
                               **{k: payload.get(k) for k in VERIFICATION_FIELDS}}
            records[ref.id]["validated"] = bool(payload.get("validated", False))
        if not records:
            return self._outcome(True, NOTHING_APPLIED,
                                 "No verification result named an entry.")

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held if held is not None else self._state)
            # A verification record held under another id of the same entry
            # is replaced too.
            matches = self._matcher(state, list(targets.values()))
            kept = [r for r in state.verification if not matches(ref_of_record(r))]
            state.verification = kept + list(records.values())
            return state

        count = len(records)
        return self._run(change, f"{count} verification result"
                                 f"{'s' if count != 1 else ''} saved.")

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    _unlink_failed: Optional[str] = None

    def _unlink_list(self, target) -> None:
        self._unlink_failed = None
        try:
            Path(target.file_path).unlink(missing_ok=True)
        except OSError as exc:
            self._unlink_failed = type(exc).__name__
            logger.warning("Watchlist file %s could not be deleted: %s",
                           target.file_path, exc)
        loader = self._loader()
        loader.invalidate_cache()

    def _matcher(self, state: WatchlistState, targets: Sequence[Tuple[EntryRef, int]]
                 ) -> Matcher:
        """A test of whether a reference held in ``state`` is the record of
        one of ``targets`` ((reference, storage key) pairs): its own id, or
        any id the manager resolves to the same storage key (as
        ``apply_state`` resolves it). Called inside a change, under the
        operation lock, so the manager is the one built from the held
        state; it reads no file."""
        ids = {ref.id for ref, _key in targets}
        keys = {key for _ref, key in targets}
        resolved = self.manager.keys_for_refs(
            [ref for ref in _state_refs(state) if ref.id not in ids])

        def matches(ref: EntryRef) -> bool:
            return ref.id in ids or resolved.get(ref.id) in keys

        return matches

    def _set_refs_enabled(self, targets: List[Tuple[EntryRef, int]], on: bool,
                          sentence: str) -> WatchlistOutcome:
        refs = [ref for ref, _key in targets]

        def change(held: Optional[WatchlistState]) -> WatchlistState:
            state = _copy(held if held is not None else self._state)
            _set_enabled(state, refs, on, self._matcher(state, targets))
            return state

        return self._run(change, sentence)

    def _run(self, change, sentence: str, *, before_load=None,
             always_moved: bool = False) -> WatchlistOutcome:
        with self._op_lock:
            outcome, moved = self._run_locked(change, sentence,
                                              before_load=before_load,
                                              always_moved=always_moved)
        return self._finish(outcome, moved)

    def _finish(self, outcome: WatchlistOutcome, moved: bool) -> WatchlistOutcome:
        """Call ``on_change`` once, outside every lock, when the watchlist
        moved."""
        if moved:
            self._notify()
        return outcome

    def _run_locked(self, change, sentence: str, *, before_load=None,
                    always_moved: bool = False) -> Tuple[WatchlistOutcome, bool]:
        """Apply ``change`` to the state file (or, read-only, to the held
        state), load the result and move the version when the state moved.
        The caller holds the operation lock and calls ``_finish`` after
        releasing it. Returns the outcome and whether the state moved."""
        seen: List[Optional[WatchlistState]] = []

        def recorded(held: Optional[WatchlistState]) -> WatchlistState:
            seen.append(held)
            return change(held)

        try:
            if self.read_only:
                new = change(_copy(self._state))
                stamp = self._stamp
            else:
                new, stamp = change_state(self._path or Path("."), recorded,
                                          self._clock())
        except _Refused as refusal:
            return self._outcome(False, refusal.code, refusal.sentence), False
        except StateWriteError as exc:
            logger.warning("Watchlist change not saved: %s", exc)
            self.state_unreadable = isinstance(exc.__cause__, StateReadError)
            return self._outcome(False, NOT_SAVED,
                                 f"The change was not saved ({_type(exc)}); "
                                 "the watchlist is unchanged."), False
        except Exception as exc:
            logger.exception("Watchlist change failed")
            return self._outcome(False, NOT_SAVED,
                                 f"The change was not saved ({type(exc).__name__}); "
                                 "the watchlist is unchanged."), False
        if not self.read_only:
            self.state_unreadable = False
            if seen and seen[0] is not None and not _same(seen[0], self._state):
                self.shared_with_another_instance = True
        self._stamp = stamp
        if before_load is not None:
            before_load()
        moved = always_moved or not _same(new, self._state)
        self._load_locked(new, bump=moved)
        return self._outcome(True, OK, sentence), moved

    def _load_locked(self, state: WatchlistState, bump: bool = True) -> List[EntryRef]:
        self._state = _copy(state)
        unresolved = self.manager.apply_state(self._state, list_dirs_config=self._dirs)
        if bump:
            self._n += 1
        return unresolved

    def _notify(self) -> None:
        hook = self.on_change
        if hook is None:
            return
        try:
            hook()
        except Exception:
            logger.exception("Watchlist change hook failed")

    def _outcome(self, ok: bool, code: str, sentence: str) -> WatchlistOutcome:
        return WatchlistOutcome(ok=ok, code=code, sentence=sentence,
                                version=self.version)

    def _racy(self, stamp) -> bool:
        now_ns = int(self._clock().timestamp() * 1e9)
        return now_ns - stamp[0] < RACY_WINDOW_NS

    def _seed(self, config: Mapping[str, Any]) -> WatchlistState:
        """The state the configuration's ``watchlist`` block describes."""
        block = config.get("watchlist") or {}
        manager = WatchlistManager()
        try:
            manager.load_config({**dict(config), "watchlist": block})
        except Exception:
            logger.exception("Watchlist: the configuration's block could not be loaded")
            return _empty_state()
        order = block.get("builtin") if isinstance(block, Mapping) else None
        manager._apply_watchlist_search_path()
        try:
            available = {meta.id for meta in self._loader().discover_watchlists()}
        except Exception:
            logger.exception("Watchlist discovery failed while seeding")
            available = None
        return state_from_manager(manager, order or (), available)

    @staticmethod
    def _loader():
        return _get_watchlist_loader()

    def _discover(self) -> list:
        """The watchlist files of the project's folders (metadata only)."""
        self.manager._apply_watchlist_search_path()
        try:
            return list(self._loader().discover_watchlists())
        except Exception:
            logger.exception("Watchlist discovery failed")
            return []

    def _available_list_ids(self) -> Set[str]:
        return {meta.id for meta in self._discover()}

    def _stated_gaps(self, unresolved: List[EntryRef]) -> Tuple[List[EntryRef], List[str]]:
        """The unresolved records worth stating and the missing list ids.

        A record of an entry whose list is merely switched off is dormant,
        not lost: it applies again when the list is switched on, so it is
        not stated. Only a record no available list holds is.
        """
        available = self._available_list_ids()
        missing = [w for w in self._state.enabled_lists if w not in available]
        if not unresolved:
            return [], missing
        dormant_ids: Set[str] = set()
        dormant_names: Set[str] = set()
        enabled = set(self._state.enabled_lists)
        loader = self._loader()
        for list_id in sorted(available - enabled):
            try:
                pathogens = loader.load_watchlist(list_id)
            except Exception:
                continue
            for p in pathogens:
                dormant_ids.add(stable_entry_id(p.taxid_ncbi or None,
                                                getattr(p, "db_taxid", None) or None,
                                                p.name))
                dormant_names.add((p.name or "").strip().casefold())
        stated = [ref for ref in unresolved
                  if ref.id not in dormant_ids
                  and (ref.name or "").strip().casefold() not in dormant_names]
        return stated, missing


# ----------------------------------------------------------------------
# Pure helpers
# ----------------------------------------------------------------------


def _entry_lists(entry: WatchlistEntry) -> Set[str]:
    """The ids of the watchlist files an entry was loaded from."""
    return {str(w) for w in (set(entry.watchlist_ids or ()) | {entry.watchlist_id})
            if w}


def entry_values(entry: WatchlistEntry) -> Dict[str, Any]:
    """An entry's editable values in the form the edit dialog sends."""
    return {
        "common_name": entry.common_name or "",
        "threat_level": entry.threat_level.value,
        "bsl_level": entry.bsl_level.value if entry.bsl_level else None,
        "alert_threshold": entry.alert_threshold,
        "notes": entry.notes or "",
        "organism_type": entry.organism_type,
        "annotation": entry.annotation or "",
        "enabled": bool(entry.enabled),
    }


def _norm_value(name: str, value: Any) -> Any:
    if name in _TEXT_FIELDS:
        return str(value or "").strip()
    if name == "threat_level":
        return str(value or "").strip().lower()
    if name == "bsl_level":
        from nanometa_live.core.watchlist.watchlist_manager import _bsl_level
        level = _bsl_level(value)
        return level.value if level else None
    if name == "alert_threshold":
        return positive_int(value)
    if name == "organism_type":
        return normalize_organism_type(value)
    if name == "enabled":
        return bool(value)
    return value


def _checked_fields(fields: Mapping[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
    """The edited fields in stored form, or a sentence naming what is wrong."""
    clean: Dict[str, Any] = {}
    for name, value in (fields or {}).items():
        if name not in EDITABLE_FIELDS and name != "enabled":
            return {}, f"{name} cannot be edited."
        if name == "threat_level":
            level = str(value or "").strip().lower()
            if level not in _THREATS:
                return {}, "Threat level must be critical, high, moderate or low."
            clean[name] = level
        elif name == "bsl_level":
            if value in (None, ""):
                clean[name] = None
            else:
                from nanometa_live.core.watchlist.watchlist_manager import _bsl_level
                level = _bsl_level(value)
                if level is None:
                    return {}, "Biosafety level must be 1, 2, 3 or 4."
                clean[name] = level.value
        elif name == "alert_threshold":
            number = positive_int(value)
            if number is None:
                return {}, "Alert threshold must be a whole number of reads, 1 or more."
            clean[name] = number
        elif name == "organism_type":
            if value in (None, ""):
                clean[name] = None
            else:
                kind = normalize_organism_type(value)
                if kind is None:
                    return {}, f"{value} is not an organism type."
                clean[name] = kind
        elif name == "enabled":
            if not isinstance(value, bool):
                return {}, "enabled must be true or false."
            clean[name] = value
        else:
            clean[name] = str(value or "").strip()
    return clean, None


#: Whether a record's reference belongs to the entries an operation targets.
Matcher = Callable[[EntryRef], bool]


def _state_refs(state: WatchlistState) -> List[EntryRef]:
    """Every reference a state holds (disabled, custom, override, verification)."""
    return [*state.disabled,
            *(ref_of_record(r) for r in state.custom),
            *(ref_of_record(r) for r in state.overrides),
            *(ref_of_record(r) for r in state.verification)]


def _custom_index(state: WatchlistState, ref: EntryRef) -> Optional[int]:
    for i, data in enumerate(state.custom):
        if ref_of_record(data).id == ref.id:
            return i
    return None


def _custom_indexes(state: WatchlistState, matches: Matcher) -> List[int]:
    return [i for i, data in enumerate(state.custom) if matches(ref_of_record(data))]


def _record_of(state: WatchlistState, matches: Matcher) -> Tuple:
    """Everything the state records about one entry, under any id that
    resolves to it (for the edit check)."""
    custom = [state.custom[i] for i in _custom_indexes(state, matches)]
    overrides = [r.get("fields") for r in state.overrides
                 if matches(ref_of_record(r))]
    disabled = any(matches(r) for r in state.disabled)
    return (json.dumps(custom, sort_keys=True, default=str),
            json.dumps(overrides, sort_keys=True, default=str), disabled)


def _set_enabled(state: WatchlistState, refs: Sequence[EntryRef], on: bool,
                 matches: Matcher) -> None:
    """Switch the targeted entries on or off. Every disabled reference that
    resolves to a targeted entry is that entry's record, whatever id it was
    written under (an entry's id moves with the load order of two lists
    that merge into it); switching off keeps one reference per entry, under
    its current id."""
    state.disabled = [r for r in state.disabled if not matches(r)]
    if on:
        for data in state.custom:
            if matches(ref_of_record(data)):
                data["enabled"] = True
    else:
        held = set()
        for ref in refs:
            if ref.id not in held:
                state.disabled.append(ref)
                held.add(ref.id)


# ----------------------------------------------------------------------
# The process's service
# ----------------------------------------------------------------------

_service: Optional[WatchlistService] = None


def get_watchlist_service() -> Optional[WatchlistService]:
    """The process's service, or None before a server (or the report
    command) installed one."""
    return _service


def install_watchlist_service(config: Mapping[str, Any], *,
                              on_change: Optional[Callable[[], None]] = None,
                              read_only: bool = False) -> WatchlistService:
    """Make the process's service, boot it from ``config`` (the raw boot
    configuration, with its ``watchlist`` block) and register it. The API
    server and the Werkzeug server both call it beside
    ``install_config_service``."""
    global _service
    service = WatchlistService(read_only=read_only)
    service.boot(config)
    service.on_change = on_change
    _service = service
    return service


def reset_watchlist_service() -> None:
    """Forget the process's service (tests and the perf harness)."""
    global _service
    _service = None


def ensure_manager_loaded(config: Optional[Mapping[str, Any]], *,
                          manager: Optional[WatchlistManager] = None) -> None:
    """Load the watchlist manager where no service owns it.

    In a process with an installed service (the app process of either
    server) the service loaded the manager at boot and keeps it current:
    nothing is done. In a process without one (a Dash background worker,
    the report command) an unloaded manager is loaded from the state file
    of the project ``config`` names, by a read-only service: the file is
    never written, and an unreadable file is not moved aside (the owning
    process recovers it). Only when the project has no state file yet is
    the configuration's ``watchlist`` block used, as boot seeds a new
    project (decisions 7, 8 and 8b). A manager already loaded in this
    process is kept.

    ``manager`` is the manager to load (default: the process's singleton).
    A load that fails raises, as the configuration load it replaces did.
    """
    target = manager if manager is not None else get_watchlist_manager()
    if _service is not None and target is _service.manager:
        return
    if getattr(target, "_loaded", False):
        return
    WatchlistService(read_only=True, manager=manager).boot(dict(config or {}))
