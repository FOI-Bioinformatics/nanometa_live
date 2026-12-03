"""What the exported report is handed by its caller (plan 4c, Task 2).

``WatchlistInput`` is the watchlist the report screens: the generator never
loads one itself. It used to load the process's ``WatchlistManager`` behind a
broad ``except``, so a failed load rendered NOT SCREENED with nothing to say
why, and in a Dash worker the manager it loaded was not the one the
Dashboard's verdict screens (correction E1, decisions 8 and 9).
``ExportCancelled`` is how a progress callback cancels an export.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.core.watchlist.watchlist_manager import WatchlistEntry

logger = logging.getLogger(__name__)


#: What a caller that never read the watchlist states (the Dash worker,
#: before the page's ``watchlist-entries-snapshot`` Store was filled).
SNAPSHOT_NOT_READ = "this page had not received the watchlist yet"


#: What the worker states for an export request that carries no watchlist
#: (a request not written by the gate, e.g. posted to the worker directly).
REQUEST_WITHOUT_WATCHLIST = "the export request carried no watchlist"

#: What the gate states when this process's manager was never loaded and no
#: configuration is at hand to load it from.
MANAGER_NOT_LOADED = "the watchlist has not been loaded in this process"


def live_watchlist_request(config: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The live manager's watchlist, for an export request Store.

    Runs in the main process, at the click, so the report screens what the
    verdict screens at that moment (plan 4c, decision 8; Task 2 review I1).
    Returns ``{"entries": <watchlist_entries_snapshot rows>}``, or
    ``{"load_error": "<Type>: <message>"}`` when the snapshot fails: a
    failure is never sent as an empty list, which would read as a watchlist
    with nothing active.
    """
    from nanometa_live.core.watchlist.snapshot import (
        watchlist_entries_snapshot,
    )
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager,
    )
    try:
        if not getattr(get_watchlist_manager(), "_loaded", False) and not config:
            return {"load_error": MANAGER_NOT_LOADED}
        return {"entries": watchlist_entries_snapshot(
            dict(config) if config else None)}
    except Exception as exc:  # noqa: BLE001 -- stated, never hidden
        logger.warning("The watchlist could not be read for the export: %s",
                       exc, exc_info=True)
        return {"load_error": f"{type(exc).__name__}: {exc}"}


def not_screened_sentence(load_error: str) -> str:
    """The one sentence every surface states for a failed watchlist load."""
    return (f"The watchlist could not be loaded ({load_error}); "
            "this report is not screened.")


#: The note of a report with active watched entries and no Kraken2 report
#: read: none on disk, or none that could be read (final review of plan 4c,
#: S-I1). Never "no watchlist was active", which would be false.
NO_REPORT_READ = ("No Kraken2 report could be read, so no organisms were "
                  "checked; this report is not screened.")


def screen_failed_sentence(screen_error: str) -> str:
    """The sentence stated when the watchlist was read but the screen
    itself failed."""
    return (f"The watchlist screen failed ({screen_error}); "
            "this report is not screened.")


def unscreened(load_error: Optional[str], screen_error: Optional[str],
               no_report_read: bool) -> Tuple[Optional[str], Optional[str]]:
    """``(cause, note)`` of a report that screened nothing for a reason:
    ``"load"`` (the watchlist could not be loaded), ``"screen"`` (the screen
    failed) or ``"no_report"`` (watched entries were active and no Kraken2
    report was read), with the sentence the report states beside NOT
    SCREENED; ``(None, None)`` otherwise."""
    if load_error:
        return "load", not_screened_sentence(load_error)
    if screen_error:
        return "screen", screen_failed_sentence(screen_error)
    if no_report_read:
        return "no_report", NO_REPORT_READ
    return None, None


class ExportCancelled(Exception):
    """Raised by a ``progress_cb`` to cancel an export.

    ``ReportGenerator.generate`` then removes the subfolder it created and
    re-raises. Deliberately not an ``OSError``: the raw copy's error handling
    must not mistake a cancel for a failed copy and carry on.
    """


@dataclass(frozen=True)
class WatchlistInput:
    """The watchlist a report screens, handed in by its caller.

    ``entries`` holds the active entries keyed as the manager keys them, or
    None when the watchlist could not be read; ``load_error`` then says why
    (the exception's type and message). An empty mapping is a watchlist that
    was read and has nothing active, which reads NOT SCREENED without a
    reason. The generator never loads a watchlist itself: it used to load
    the process's manager behind a broad ``except``, so a failed load read
    NOT SCREENED with nothing to say why (plan 4c, E1).
    """

    entries: Optional[Mapping[Any, WatchlistEntry]]
    load_error: Optional[str]

    @classmethod
    def from_manager(cls, manager: Any,
                     config: Optional[Mapping[str, Any]]) -> "WatchlistInput":
        """The manager's active entries. In a process without a watchlist
        service an unloaded manager is loaded first from the project's
        state file that ``config`` names (``ensure_manager_loaded``). Any
        exception becomes ``load_error``."""
        try:
            if not getattr(manager, "_loaded", False):
                from nanometa_live.core.watchlist.service import (
                    ensure_manager_loaded,
                )
                ensure_manager_loaded(config, manager=manager)
            return cls(dict(manager.get_active_entries()), None)
        except Exception as exc:  # noqa: BLE001 -- stated, never hidden
            logger.warning("The watchlist could not be loaded for the "
                           "report: %s", exc, exc_info=True)
            return cls(None, f"{type(exc).__name__}: {exc}")

    @classmethod
    def from_request(cls, request: Any) -> "WatchlistInput":
        """The watchlist an export request carries (``live_watchlist_request``
        in the gate). Anything else is a load error, never an empty list."""
        if not isinstance(request, Mapping):
            return cls(None, REQUEST_WITHOUT_WATCHLIST)
        if request.get("load_error"):
            return cls(None, str(request["load_error"]))
        entries = request.get("entries")
        if not isinstance(entries, list):
            return cls(None, REQUEST_WITHOUT_WATCHLIST)
        return cls.from_snapshot(entries)

    @classmethod
    def from_snapshot(cls, snapshot: Optional[list]) -> "WatchlistInput":
        """The enabled entries of a ``watchlist-entries-snapshot`` Store.

        The Store is the main process's copy of the manager, the sanctioned
        way to reach a background worker (CLAUDE.md, "Background callback
        isolation"). None means the page never received it, which is a
        failed load, not an empty watchlist.
        """
        if snapshot is None:
            return cls(None, SNAPSHOT_NOT_READ)
        try:
            entries: Dict[Any, WatchlistEntry] = {}
            for row in snapshot:
                if not row.get("enabled", True):
                    continue
                data = {k: v for k, v in row.items() if v is not None}
                data["enabled"] = True
                entry = WatchlistEntry.from_dict(data)
                key = row.get("manager_key")
                if key is None:
                    key = (entry.taxid, entry.db_taxid)
                entries[key] = entry
            return cls(entries, None)
        except Exception as exc:  # noqa: BLE001 -- stated, never hidden
            logger.warning("The watchlist snapshot could not be read for the "
                           "report: %s", exc, exc_info=True)
            return cls(None, f"{type(exc).__name__}: {exc}")
