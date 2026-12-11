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

import logging
import secrets
import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import yaml

from nanometa_live.core.watchlist.entry_fields import _THREATS, entry_values
from nanometa_live.core.watchlist.service_operations import WatchlistOperations
from nanometa_live.core.watchlist.service_outcomes import (
    BUILTIN_LIST,
    BUILTIN_LIST_SENTENCE,
    CHANGED_SENTENCE,
    CHANGED_SINCE_OPENED,
    CONFIRM_ALERT,
    CONFIRM_ALERT_TITLE,
    FILE_NOT_REMOVED,
    FILE_NOT_REMOVED_SENTENCE,
    FILE_NOT_REMOVED_TITLE,
    INVALID,
    LISTS_MISSING,
    NAME_REQUIRED_SENTENCE,
    NO_SERVICE_SENTENCE,
    NOT_CHANGED_TITLE,
    NOT_CUSTOM,
    NOT_CUSTOM_SENTENCE,
    NOT_SAVED,
    NOTHING_APPLIED,
    OK,
    UNKNOWN_ENTRY,
    UNKNOWN_ENTRY_SENTENCE,
    UNKNOWN_LIST,
    StartupNote,
    WatchlistOutcome,
    _never_raises,
    _Refused,
)
from nanometa_live.core.watchlist.service_state import (
    LIST_DIRS_KEYS,
    _copy,
    _empty_state,
    _entry_lists,
    _has_content,
    _list_dirs,
    _names,
    _same,
    _type,
    state_from_manager,
    state_path_for,
)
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
    WatchlistManager,
    _get_watchlist_loader,
    entry_ref,
    get_watchlist_manager,
    ref_of_record,
)

logger = logging.getLogger(__name__)

#: The interface of this module. The outcome codes, sentences and types
#: (``service_outcomes``), ``entry_values`` (``entry_fields``), the state
#: helpers (``service_state``) and the operations (``service_operations``)
#: are defined beside it; importers take them from here.
__all__ = [
    "BUILTIN_LIST", "BUILTIN_LIST_SENTENCE", "CHANGED_SENTENCE",
    "CHANGED_SINCE_OPENED", "CONFIRM_ALERT", "CONFIRM_ALERT_TITLE",
    "FILE_NOT_REMOVED", "FILE_NOT_REMOVED_SENTENCE",
    "FILE_NOT_REMOVED_TITLE", "INVALID", "LISTS_MISSING", "LIST_DIRS_KEYS",
    "NAME_REQUIRED_SENTENCE", "NOTHING_APPLIED", "NOT_CHANGED_TITLE",
    "NOT_CUSTOM", "NOT_CUSTOM_SENTENCE", "NOT_SAVED", "NO_SERVICE_SENTENCE",
    "OK", "RACY_WINDOW_NS", "StartupNote", "UNKNOWN_ENTRY",
    "UNKNOWN_ENTRY_SENTENCE", "UNKNOWN_LIST", "WatchlistOutcome",
    "WatchlistService", "ensure_manager_loaded", "entry_values",
    "get_watchlist_service", "install_watchlist_service",
    "reset_watchlist_service", "state_from_manager", "state_path_for",
]

#: A stamp younger than this (ns) is re-read by ``refresh_if_changed`` even
#: when it equals the held one: on a coarse clock two writes within one tick
#: can share a stamp (the "racy" window of git's index, same remedy).
RACY_WINDOW_NS = 2_000_000_000


class WatchlistService(WatchlistOperations):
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
        so a slow check holds nothing a change needs (the lock is held for
        the copy only)."""
        manager = self.manager
        wanted = None if entry_ids is None else set(map(str, entry_ids))
        # One read under the manager's lock (reentrant), and the ids taken
        # from the copies themselves: one organism's id is never paired
        # with another organism's copy.
        with manager._lock:
            keys = [key for entry_id, (key, _entry) in manager.entries_by_id().items()
                    if wanted is None or entry_id in wanted]
            detached = manager.detached_copy(keys)
        chosen = [(entry_ref(entry).id, key, entry)
                  for key, entry in detached.get_all_entries().items()]
        if wanted is not None:
            chosen = [item for item in chosen if item[0] in wanted]
        order = {level: rank for rank, level in enumerate(_THREATS)}
        chosen.sort(key=lambda item: (
            order.get(item[2].threat_level.value, len(order)), item[2].name))
        return detached, [(key, entry_id) for entry_id, key, _entry in chosen]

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
            parts: List[str] = []
            state, source, recovered_from = self._boot_state(config, parts)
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

    def _boot_state(self, config: Dict[str, Any], parts: List[str]
                    ) -> Tuple[WatchlistState, str, Optional[Path]]:
        """Boot's read step: the state to load, its source and the file a
        recovery moved aside; what happened is appended to ``parts``. Sets
        the held stamp and ``state_unreadable``. The caller holds the
        operation lock."""
        now = self._clock()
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
        return state, source, recovered_from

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
    # Internals
    # ------------------------------------------------------------------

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
        return replace(self._outcome(True, OK, sentence), changed=moved), moved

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
