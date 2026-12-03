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
from typing import Any, Dict, Mapping, Optional

from nanometa_live.core.watchlist.watchlist_manager import WatchlistEntry

logger = logging.getLogger(__name__)


#: What a caller that never read the watchlist states (the Dash worker,
#: before the page's ``watchlist-entries-snapshot`` Store was filled).
SNAPSHOT_NOT_READ = "this page had not received the watchlist yet"


def not_screened_sentence(load_error: str) -> str:
    """The one sentence every surface states for a failed watchlist load."""
    return (f"The watchlist could not be loaded ({load_error}); "
            "this report is not screened.")


def screen_failed_sentence(screen_error: str) -> str:
    """The sentence stated when the watchlist was read but the screen
    itself failed."""
    return (f"The watchlist screen failed ({screen_error}); "
            "this report is not screened.")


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
        """The manager's active entries, loading it from ``config`` when it
        has not been loaded. Any exception becomes ``load_error``."""
        try:
            if not getattr(manager, "_loaded", False):
                manager.load_config(dict(config or {}))
            return cls(dict(manager.get_active_entries()), None)
        except Exception as exc:  # noqa: BLE001 -- stated, never hidden
            logger.warning("The watchlist could not be loaded for the "
                           "report: %s", exc, exc_info=True)
            return cls(None, f"{type(exc).__name__}: {exc}")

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
