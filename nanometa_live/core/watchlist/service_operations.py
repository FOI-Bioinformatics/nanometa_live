"""The watchlist service's operations (plan 4d).

``WatchlistOperations`` is the base class of ``WatchlistService``
(``nanometa_live.core.watchlist.service``) and holds its operations: lists
and entries switched on or off, an entry edited, a custom species added or
removed, a custom list deleted, an imported list switched on, verification
results recorded. Each builds its one change and applies it through the
service's ``_run`` (or ``_run_locked`` under the operation lock, then
``_finish``), which ``service.py`` defines with the state file's locking;
the module docstring there states the rules every operation follows.

This module imports no pydantic and no ``nanometa_live.api`` module: the
Dash app imports it.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.watchlist.add_checks import custom_species_problem, positive_int
from nanometa_live.core.watchlist.entry_fields import (
    _checked_fields,
    _norm_value,
    entry_values,
)
from nanometa_live.core.watchlist.service_outcomes import (
    BUILTIN_LIST,
    BUILTIN_LIST_SENTENCE,
    CHANGED_SENTENCE,
    CHANGED_SINCE_OPENED,
    FILE_NOT_REMOVED,
    FILE_NOT_REMOVED_SENTENCE,
    INVALID,
    NAME_REQUIRED_SENTENCE,
    NOT_CUSTOM,
    NOT_CUSTOM_SENTENCE,
    NOT_SAVED,
    NOTHING_APPLIED,
    UNKNOWN_ENTRY,
    UNKNOWN_ENTRY_SENTENCE,
    UNKNOWN_LIST,
    WatchlistOutcome,
    _never_raises,
    _Refused,
)
from nanometa_live.core.watchlist.service_state import (
    Matcher,
    _copy,
    _custom_index,
    _custom_indexes,
    _entry_lists,
    _record_of,
    _set_enabled,
    _state_refs,
)
from nanometa_live.core.watchlist.state_file import EntryRef, WatchlistState
from nanometa_live.core.watchlist.watchlist_manager import (
    EDITABLE_FIELDS,
    VERIFICATION_FIELDS,
    WatchlistEntry,
    WatchlistSource,
    entry_ref,
    ref_of_record,
)

logger = logging.getLogger(__name__)


class WatchlistOperations:
    """The operations of ``WatchlistService`` (module docstring). Every
    attribute and helper they use besides these (``manager``, ``_state``,
    ``_op_lock``, ``_run``, ``_run_locked``, ``_finish``, ``_outcome``,
    ``_discover``, ``_available_list_ids``, ``_loader``,
    ``refresh_if_changed``) is the service's."""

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
            # No readable file (a seed write that failed at boot, or a file
            # removed while the app runs): the held state, never an empty
            # one, so a switch keeps every other list and species.
            state = _copy(held if held is not None else self._state)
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
                # Only what the edit changed: a field sent with the value
                # the entry holds is not recorded, so a later release of
                # the list that changes it still takes effect.
                edited = {k: v for k, v in clean.items()
                          if k != "enabled" and _norm_value(k, v)
                          != _norm_value(k, current.get(k))}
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
        written first, so a failed write leaves the file in place. A file
        that cannot be deleted after the switch-off was written is its own
        outcome (``file_not_removed``): the list is off and no longer
        screened, and its file is still listed."""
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

        failed: List[str] = []
        outcome = self._run(change, f"Removed: {target.name}",
                            before_load=lambda: failed.extend(
                                self._unlink_list(target)),
                            always_moved=True)
        if outcome.ok and failed:
            return self._outcome(False, FILE_NOT_REMOVED,
                                 FILE_NOT_REMOVED_SENTENCE.format(
                                     name=target.name, kind=failed[0]))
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
            return replace(self._outcome(
                True, NOTHING_APPLIED,
                "No verification result named an entry."), changed=False)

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

    def _unlink_list(self, target) -> List[str]:
        """Delete the list's file; the exception's type in a list when it
        could not be deleted (logged), else an empty list."""
        failed: List[str] = []
        try:
            Path(target.file_path).unlink(missing_ok=True)
        except OSError as exc:
            failed.append(type(exc).__name__)
            logger.warning("Watchlist file %s could not be deleted: %s",
                           target.file_path, exc)
        loader = self._loader()
        loader.invalidate_cache()
        return failed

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
