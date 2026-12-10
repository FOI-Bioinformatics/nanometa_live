"""The alerts the Dashboard has on a report's own data.

The report screens the watchlist by its own resolver
(``watchlist_screen.EntryRowResolver``), which answers per watched organism
and not per alert: two entries on one database node are two rows and one
alert, a watched genus is one row of the genus and an alert through its
species. What could be acknowledged is therefore asked of the Dashboard's
matching itself, never derived from the report's rows (plan 4g, ruling R11).

The matching runs on a detached manager that holds the entries the report
screens, with the taxid mappings and database profile the report resolved.
The process's own watchlist manager is not read: in a background worker it is
empty, and the command line may screen another watchlist.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Mapping, Optional, Tuple

import pandas as pd

from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistEntry, WatchlistManager,
)

logger = logging.getLogger(__name__)


class _DetachedManager(WatchlistManager):
    """The given entries under the given collection's database profile.

    Without a collection the profile is the process's, as on the Dashboard.
    """

    def __init__(self, entries: Mapping[Any, WatchlistEntry],
                 mapping_collection: Optional[Any]):
        super().__init__()
        self._entries = dict(entries)
        self._loaded = True
        self._profile = getattr(mapping_collection, "profile", None)

    def _database_taxids_are_ncbi(self) -> bool:
        if self._profile is None:
            return super()._database_taxids_are_ncbi()
        return bool(self._profile.taxids_are_ncbi)

    def _database_generates_gtdb_variants(self) -> bool:
        if self._profile is None:
            return super()._database_generates_gtdb_variants()
        return bool(self._profile.generates_gtdb_variants)


def dashboard_alerts(entries: Optional[Mapping[Any, WatchlistEntry]],
                     kraken_df: pd.DataFrame,
                     mapping_collection: Optional[Any]
                     ) -> Optional[Tuple[Dict[str, Any], ...]]:
    """The alerts above their entry's threshold, as ``gather_verdict`` gets
    them from ``_check_pathogens_both``; None when the matching failed
    (logged), which is not the same as no alert."""
    try:
        from nanometa_live.app.tabs.dashboard_helpers import (
            _species_df_to_organisms, _species_discovery_df,
        )
        organisms = _species_df_to_organisms(_species_discovery_df(kraken_df))
        above, _below = _DetachedManager(
            entries or {}, mapping_collection
        ).check_organisms_with_mapping_split(organisms, mapping_collection)
        return tuple(above)
    except Exception:  # noqa: BLE001 - stated in the report, not its failure
        logger.warning("The Dashboard's alerts could not be determined for "
                       "the report", exc_info=True)
        return None
