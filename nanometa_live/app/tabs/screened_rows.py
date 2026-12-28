"""The report rows the watchlist is screened against.

One definition for the verdict, the alert panel, the notices and the
exported report's alerts (design of 2026-12-11): the species rows at or above
the discovery floor, as the screening always read them, plus the rows above
species rank (family, genus and the other ranks of
``ranks.is_above_species_rank``) at or above the same floor, each marked
``above_species``. The marked rows are matched by
``core/watchlist/broad_taxa`` alone and are never organisms: no count, list or
per-sample build reads them (``_organisms_above_floor`` stays species-only).
"""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd

from nanometa_live.app.tabs import dashboard_helpers as _helpers
from nanometa_live.app.tabs.dashboard_helpers import PER_SAMPLE_DISCOVERY_FLOOR
from nanometa_live.core.taxonomy.ranks import is_above_species_rank


def above_species_df(kraken_df: pd.DataFrame,
                     floor: int = PER_SAMPLE_DISCOVERY_FLOOR) -> pd.DataFrame:
    """Rows above species rank at or above the floor (cumulative reads, as
    ``_species_discovery_df`` gates). The floor is applied first, so the
    rank test runs on the rows that survive it."""
    if "rank" not in kraken_df.columns:
        return kraken_df.iloc[0:0]
    floor_col = "cumul_reads" if "cumul_reads" in kraken_df.columns else "reads"
    ranks = kraken_df["rank"]
    # The rank rule runs once per distinct code, not once per row.
    above = {r for r in ranks.unique() if is_above_species_rank(r)}
    if not above:
        return kraken_df.iloc[0:0]
    return kraken_df[ranks.isin(above) & (kraken_df[floor_col] >= floor)]


def above_species_organisms(kraken_df: pd.DataFrame,
                            floor: int = PER_SAMPLE_DISCOVERY_FLOOR
                            ) -> List[Dict[str, Any]]:
    """The marked rows above species rank at or above the floor, to follow
    the species rows (``_species_df_to_organisms`` of ``_species_discovery_df``)
    in the list a screening reads."""
    above = above_species_df(kraken_df, floor)
    return _marked_rows(above) if not above.empty else []


def screened_organisms(kraken_df: pd.DataFrame,
                       floor: int = PER_SAMPLE_DISCOVERY_FLOOR
                       ) -> List[Dict[str, Any]]:
    """The species rows as today, then the marked rows above species rank.
    Goes through the helpers' module, so the one definition of each step
    stays the helpers' own (and a test can replace it there)."""
    return (_helpers._species_df_to_organisms(
        _helpers._species_discovery_df(kraken_df, floor))
        + above_species_organisms(kraken_df, floor))


def _marked_rows(above: pd.DataFrame) -> List[Dict[str, Any]]:
    """Organism dicts of ``_species_df_to_organisms``' shape, marked. Built
    from the columns' lists: the frame-to-dict route costs more than the
    matching of these rows."""
    reads_col = "cumul_reads" if "cumul_reads" in above.columns else "reads"
    if "%" in above.columns:
        abundance = above["%"].fillna(0).astype(float).tolist()
    elif "fraction_total_reads" in above.columns:
        abundance = (above["fraction_total_reads"].fillna(0)
                     .astype(float) * 100).tolist()
    else:
        abundance = [0.0] * len(above)
    return [
        {"taxid": taxid, "name": name, "reads": reads,
         "abundance": share, "above_species": True}
        for taxid, name, reads, share in zip(
            above["taxid"].fillna(0).astype(int).tolist(),
            above["name"].fillna("Unknown").tolist(),
            above[reads_col].fillna(0).astype(int).tolist(),
            abundance)
    ]
