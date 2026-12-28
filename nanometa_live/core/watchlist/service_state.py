"""The watchlist service's state helpers (plan 4d).

Pure functions over a ``WatchlistState``: copies and comparisons, the
project's state file and watchlist folders, the state that reproduces what
a manager loaded from a configuration (``state_from_manager``), and the
record helpers an operation's change applies (which records belong to an
entry, switching entries on or off). They read no file and take no lock.
``nanometa_live.core.watchlist.service`` imports the public names from
here.

This module imports no pydantic and no ``nanometa_live.api`` module: the
Dash app imports it.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from nanometa_live.core.watchlist.state_file import EntryRef, WatchlistState
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistEntry,
    WatchlistManager,
    WatchlistSource,
    entry_ref,
    ref_of_record,
)

#: The keys of a configuration that place the project's watchlist folders.
LIST_DIRS_KEYS = ("data_dir", "project_dir", "results_output_directory", "main_dir")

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


def _entry_lists(entry: WatchlistEntry) -> Set[str]:
    """The ids of the watchlist files an entry was loaded from."""
    return {str(w) for w in (set(entry.watchlist_ids or ()) | {entry.watchlist_id})
            if w}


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
