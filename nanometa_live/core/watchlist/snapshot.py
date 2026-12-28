"""The watchlist entries as plain dicts, read from the live WatchlistManager.

A DiskcacheManager background worker runs in a separate OS process, where the
WatchlistManager singleton is empty. The Dash callback
``hydrate_watchlist_entries_snapshot`` therefore mirrors the entries into the
``watchlist-entries-snapshot`` Store, and the readiness service reads the
same list in the app process when no snapshot is supplied. Both call
``watchlist_entries_snapshot`` so the two cannot describe the watchlist
differently.
"""

from typing import Any, Dict, List, Mapping, Optional


def watchlist_entries_snapshot(
    config: Optional[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """The current watchlist entries, with their enabled state.

    The live watchlist: the watchlist service's in the app process; where no
    service is installed, the project's state file that ``config`` names is
    loaded first (``ensure_manager_loaded``).
    """
    from nanometa_live.core.watchlist.service import ensure_manager_loaded
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager,
    )

    ensure_manager_loaded(config)
    manager = get_watchlist_manager()

    entries = manager.get_entries_with_toggle_state()
    return [
        {
            "name": e.get("name", ""),
            "taxid": e.get("taxid", 0),
            "rank": e.get("api_rank", "species"),
            "names_alt": e.get("names_alt", []),
            # Carry the enabled flag so background-worker consumers (e.g.
            # the readiness checker) can filter to the active set without
            # the empty WatchlistManager singleton.
            "enabled": e.get("enabled", True),
            # Operator-declared database taxid. Dropping it here made
            # every snapshot consumer blind to it: the mapping rescan
            # reported the entry "Not Found" while live detection
            # matched it (2026-08-17 reaudit, G1/G2).
            "db_taxid": e.get("db_taxid"),
            # The key the manager stores the entry under (its identity
            # key): watched cards carry it so their controls act on the
            # entry, fork entries sharing an NCBI taxid included.
            "manager_key": e.get("manager_key"),
            # What the Organisms tab's watched cards show; its builder
            # runs in a background worker whose singleton is empty, and
            # without these every card read threat "Unknown".
            "threat_level": e.get("threat_level"),
            "category": e.get("category"),
            "annotation": e.get("annotation"),
            "organism_type": e.get("organism_type"),
            # What the exported report screens by: the Dash export worker
            # builds its entries from this snapshot (plan 4c, decision 8),
            # and without the entry's own threshold a detection below it
            # would read ACTION REQUIRED in the report.
            "alert_threshold": e.get("alert_threshold"),
            "action_required": e.get("action_required"),
        }
        for e in entries
    ]
