"""Loader for taxpasta standardized profiles.

nanometanf runs ``taxpasta standardise`` and publishes ``taxpasta/*.tsv``. The
GUI never used them. With the pipeline's current (flag-less) invocation the TSV
carries only ``taxonomy_id`` + ``count`` (no names/ranks), so on their own they
are less informative than the Kraken2-based Taxonomy tab. Their value is a single
CROSS-SAMPLE matrix; this loader reads tidy ``{sample, taxid, count}`` rows
(handling both the per-sample standardise output and a merged wide table) and
pivots them into the table the Reports view (``gather_reports``) names with the
organism names of the Kraken2 data.

The table is computed once per change (2026-11-29). The Reports page shows
the top taxa x samples table on every request, and the React page asks on
every run.status; reading and pivoting 96 profiles of 3,100 taxa took about
75 ms per request. ``load_taxpasta_table`` keeps the computed table
(``TaxpastaTable``: the samples and the top ``top_n`` taxa with their total
and per-sample counts) per (folder realpath, ``top_n``) on the tuple of its
profiles' keys (listed path, realpath, inode, ``st_mtime_ns``, ``st_size``,
``st_ctime_ns``), so a call with nothing changed is one listing and one
``stat`` per profile.
A rewritten, added, deleted or replaced profile changes the key and the
table is computed again from every profile: no raw row is kept, because
nanometanf writes the profiles once (the final aggregator) and the rows of
96 profiles of 3,100 taxa took about 90 MB for a table of 25 rows. A table
built while a profile could not be read (``OSError``) is kept too, without
that profile: rebuilding it on every call cost about 0.85 s at 96 profiles
of 3,100 taxa while the profile stayed unreadable. A change of permissions
moves the profile's ctime, which is in its key, so a profile made readable
is read again on the next call (a table read within ``racy_stamps``'s
window of a profile's stamps is read again too: on Linux a change in the
same clock tick moves no stamp); a transient read failure (a full file
table, say) is remembered until a profile of the folder changes. The memo
holds at most ``_MEMO_MAX`` tables, each at most ``top_n`` taxa x the
samples, so whatever the profiles' size it holds about the size of the
tables shown; the table is frozen and shared by every caller.
``clear_taxpasta_cache`` empties it; ``clear_all_loader_caches`` and
``scripts/perf/instrument.reset_caches`` call it. Two shapes of profile are
read: the per-sample ``standardise`` output (``taxonomy_id`` + ``count``; the
sample is the file name) and a merged wide table (``taxonomy_id`` + one count
column per sample); a malformed or empty profile gives no rows.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from nanometa_live.core.utils.racy_stamps import read_started_ns, stored_too_close

logger = logging.getLogger(__name__)

#: At most this many computed tables are held (folders x top_n values).
_MEMO_MAX = 8

_TAXID_COLS = ("taxonomy_id", "taxid", "tax_id")
_META_COLS = {"name", "rank", "lineage"}

_Key = Tuple[str, str, int, int, int, int]


@dataclass(frozen=True)
class TaxpastaTaxon:
    """One taxon of the table: its total and its counts in the order of
    ``TaxpastaTable.samples``."""
    taxid: int
    total: int
    counts: Tuple[int, ...]


@dataclass(frozen=True)
class TaxpastaTable:
    """The top taxa by total count across the samples, the samples sorted."""
    samples: Tuple[str, ...]
    taxa: Tuple[TaxpastaTaxon, ...]


_lock = threading.Lock()
# (folder realpath, top_n) -> (the profiles' keys, the table or None).
_table_memo: "OrderedDict[Tuple[str, int], Tuple[Tuple[_Key, ...], Optional[TaxpastaTable], int]]" = OrderedDict()


def _taxid_column(columns) -> Optional[str]:
    lower = {c.lower(): c for c in columns}
    for cand in _TAXID_COLS:
        if cand in lower:
            return lower[cand]
    return None


def _parse_profile(f: Path) -> Optional[List[Dict[str, Any]]]:
    """The rows of one profile; [] for a profile that holds none (empty,
    no taxid column, malformed); None when the file could not be read."""
    try:
        df = pd.read_csv(f, sep="\t")
    except (FileNotFoundError, PermissionError, OSError) as e:
        logger.debug("taxpasta read failed for %s: %s", f, e)
        return None
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError,
            ValueError) as e:
        logger.debug("taxpasta parse failed for %s: %s", f, e)
        return []
    if df.empty:
        return []
    tax_col = _taxid_column(df.columns)
    if tax_col is None:
        return []

    lower = {c.lower(): c for c in df.columns}
    count_cols = [
        c for c in df.columns
        if c != tax_col and c.lower() not in _META_COLS
    ]
    rows: List[Optional[Dict[str, Any]]] = []
    if "count" in lower:
        # Per-sample standardise output: sample = file stem.
        sample = f.stem
        for taxid, count in zip(df[tax_col].tolist(), df[lower["count"]].tolist()):
            rows.append(_row(sample, taxid, count))
    else:
        # Merged wide: each remaining column is a sample.
        columns = {c: df[c].tolist() for c in count_cols}
        for i, taxid in enumerate(df[tax_col].tolist()):
            for c in count_cols:
                rows.append(_row(str(c), taxid, columns[c][i]))
    return [r for r in rows if r is not None]


def _profiles(base: Path) -> List[Tuple[Path, _Key]]:
    """(path, key) of each profile, in name order; a profile that vanishes
    between the listing and its ``stat`` is left out."""
    out = []
    for f in sorted(base.glob("*.tsv")):
        try:
            st = os.stat(f)
        except OSError:
            continue
        out.append((f, (str(f), os.path.realpath(f), st.st_ino,
                        st.st_mtime_ns, st.st_size, st.st_ctime_ns)))
    return out


def _read_rows(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    """The rows of ``paths``; a profile that could not be read gives none."""
    rows: List[Dict[str, Any]] = []
    for f in paths:
        rows.extend(_parse_profile(f) or [])
    return rows


def _taxpasta_dir(results_dir: Optional[str]) -> Optional[Path]:
    if not results_dir:
        return None
    base = Path(results_dir) / "taxpasta"
    return base if base.is_dir() else None


def pivot_taxpasta(rows: Sequence[Mapping[str, Any]],
                   top_n: int) -> Optional[TaxpastaTable]:
    """Pivot ``{sample, taxid, count}`` rows to the top ``top_n`` taxa by
    total count (ties in the rows' order); None without rows."""
    if not rows:
        return None
    samples = sorted({str(r["sample"]) for r in rows})
    by_taxid: Dict[int, Dict[str, int]] = {}
    totals: Dict[int, int] = {}
    for r in rows:
        tid, s, c = r["taxid"], str(r["sample"]), r["count"]
        cells = by_taxid.setdefault(tid, {})
        cells[s] = cells.get(s, 0) + c
        totals[tid] = totals.get(tid, 0) + c
    top = sorted(totals, key=totals.get, reverse=True)[:top_n]
    return TaxpastaTable(
        samples=tuple(samples),
        taxa=tuple(TaxpastaTaxon(
            taxid=int(tid), total=int(totals[tid]),
            counts=tuple(int(by_taxid[tid].get(s, 0)) for s in samples))
            for tid in top))


def _stamps(keys: Sequence[_Key]):
    """The mtime and ctime of every profile key."""
    for key in keys:
        yield key[3]
        yield key[5]


def load_taxpasta_table(results_dir: Optional[str],
                        top_n: int) -> Optional[TaxpastaTable]:
    """The folder's table of the top ``top_n`` taxa, or None without rows;
    computed once per change of its profiles (module docstring)."""
    base = _taxpasta_dir(results_dir)
    if base is None:
        return None
    memo_key = (os.path.realpath(base), int(top_n))
    started = read_started_ns()
    profiles = _profiles(base)
    keys = tuple(key for _f, key in profiles)
    with _lock:
        held = _table_memo.get(memo_key)
        if (held is not None and held[0] == keys
                and not stored_too_close(_stamps(keys), held[2])):
            _table_memo.move_to_end(memo_key)
            return held[1]
    rows = _read_rows([f for f, _key in profiles])
    table = pivot_taxpasta(rows, top_n)
    with _lock:
        _table_memo[memo_key] = (keys, table, started)
        _table_memo.move_to_end(memo_key)
        while len(_table_memo) > _MEMO_MAX:
            _table_memo.popitem(last=False)
    return table


def clear_taxpasta_cache() -> None:
    """Empty the table memo (both reset paths)."""
    with _lock:
        _table_memo.clear()


def _row(sample: str, taxid: Any, count: Any) -> Optional[Dict[str, Any]]:
    try:
        return {"sample": sample, "taxid": int(taxid), "count": int(float(count))}
    except (TypeError, ValueError):
        return None
