"""Loader for taxpasta standardized profiles.

nanometanf runs ``taxpasta standardise`` and publishes ``taxpasta/*.tsv``. The
GUI never used them. With the pipeline's current (flag-less) invocation the TSV
carries only ``taxonomy_id`` + ``count`` (no names/ranks), so on their own they
are less informative than the Kraken2-based Taxonomy tab. Their value is a single
CROSS-SAMPLE matrix; this loader returns tidy ``{sample, taxid, count}`` rows
(handling both the per-sample standardise output and a merged wide table) which
the Reports tab pivots and enriches with organism names from the Kraken2 data.

The profiles are read once per change (2026-11-29). The Reports page calls
this loader on every request, and the React page asks on every run.status;
re-reading 96 profiles took about 130 ms per request. Each profile's rows are
kept on ``(realpath, st_mtime_ns, st_size)`` (``_profile_cache``), and each
folder's answer on the tuple of those keys (``_folder_memo``), so a call with
nothing changed is one listing and one ``stat`` per profile. A rewritten
profile changes its key and is read again; a new or deleted one changes the
folder's key. The rows are read-only mappings shared by every caller (no
consumer mutates them: the Reports view and the Dash panel only read); each
caller gets its own list. A read error (``OSError``) is not cached, so a
profile made readable again is read on the next call; a parse outcome is,
since the key moves with the next write. The cache holds at most ``_ROWS_MAX``
rows (``NANOMETA_TAXPASTA_CACHE_ROWS``), the least recently used profile
first out, and the folder memo at most ``_FOLDERS_MAX`` folders. Both are
emptied by ``clear_taxpasta_cache``, which ``clear_all_loader_caches`` and
``scripts/perf/instrument.reset_caches`` call.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

#: At most this many rows are held across all cached profiles: the budget
#: is counted in rows, which the bytes follow. Measured (tracemalloc,
#: 2026-11-29): 96 profiles of 3,100 taxa, 297,600 rows, held 90 MB, about
#: 0.3 kB per row, so the default holds that tree in about 105 MB.
_ROWS_MAX = int(os.environ.get("NANOMETA_TAXPASTA_CACHE_ROWS", "350000"))
#: At most this many folders' answers are held.
_FOLDERS_MAX = 4

Row = Mapping[str, Any]
_Key = Tuple[str, int, int]

_lock = threading.Lock()
# (realpath, st_mtime_ns, st_size) -> the profile's rows, least recent first.
_profile_cache: "OrderedDict[_Key, Tuple[Row, ...]]" = OrderedDict()
_cached_row_count = 0
# Profiles dropped for the budget so far: a folder answer built while one
# was dropped would hold rows the budget no longer counts, and is not kept.
_evictions = 0
# folder realpath -> (the profiles' keys, the folder's rows).
_folder_memo: "OrderedDict[str, Tuple[Tuple[_Key, ...], Tuple[Row, ...]]]" = OrderedDict()

_TAXID_COLS = ("taxonomy_id", "taxid", "tax_id")
_META_COLS = {"name", "rank", "lineage"}


def _taxid_column(columns) -> Optional[str]:
    lower = {c.lower(): c for c in columns}
    for cand in _TAXID_COLS:
        if cand in lower:
            return lower[cand]
    return None


def _parse_profile(f: Path) -> Optional[Tuple[Row, ...]]:
    """The rows of one profile; () for a profile that holds none (empty,
    no taxid column, malformed); None when the file could not be read."""
    try:
        df = pd.read_csv(f, sep="\t")
    except (FileNotFoundError, PermissionError, OSError) as e:
        logger.debug("taxpasta read failed for %s: %s", f, e)
        return None
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError,
            ValueError) as e:
        logger.debug("taxpasta parse failed for %s: %s", f, e)
        return ()
    if df.empty:
        return ()
    tax_col = _taxid_column(df.columns)
    if tax_col is None:
        return ()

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
    return tuple(MappingProxyType(r) for r in rows if r is not None)


def _store(key: _Key, rows: Tuple[Row, ...]) -> None:
    """Keep one profile's rows, dropping the least recently used profiles
    while the cache holds more than ``_ROWS_MAX`` rows (a profile larger
    than the budget is not kept). A drop empties the folder memo, whose
    answers reference the profiles' rows, so the memo never holds a row the
    budget does not count."""
    global _cached_row_count, _evictions
    with _lock:
        if len(rows) > _ROWS_MAX:
            _evictions += 1
            return
        old = _profile_cache.pop(key, None)
        if old is not None:
            _cached_row_count -= len(old)
        _profile_cache[key] = rows
        _cached_row_count += len(rows)
        while _cached_row_count > _ROWS_MAX and _profile_cache:
            _, dropped = _profile_cache.popitem(last=False)
            _cached_row_count -= len(dropped)
            _evictions += 1
            _folder_memo.clear()


def _profile_rows(f: Path, key: _Key) -> Optional[Tuple[Row, ...]]:
    with _lock:
        rows = _profile_cache.get(key)
        if rows is not None:
            _profile_cache.move_to_end(key)
            return rows
    rows = _parse_profile(f)
    if rows is not None:
        _store(key, rows)
    return rows


def _profile_keys(base: Path) -> List[Tuple[Path, _Key]]:
    """(path, cache key) of each profile, in name order; a profile that
    vanishes between the listing and its ``stat`` is left out."""
    out = []
    for f in sorted(base.glob("*.tsv")):
        try:
            st = os.stat(f)
        except OSError:
            continue
        out.append((f, (os.path.realpath(f), st.st_mtime_ns, st.st_size)))
    return out


def load_taxpasta_long(results_dir: Optional[str]) -> List[Row]:
    """Return taxpasta counts as tidy ``{sample, taxid, count}`` rows, or [].

    Handles two shapes: the per-sample ``standardise`` output (``taxonomy_id`` +
    ``count``; the sample is the filename) and a merged wide table (``taxonomy_id``
    + one count column per sample). Malformed/empty files are skipped. The
    rows are read-only and shared; the list is the caller's own.
    """
    if not results_dir:
        return []
    base = Path(results_dir) / "taxpasta"
    if not base.is_dir():
        return []

    folder = os.path.realpath(base)
    profiles = _profile_keys(base)
    keys = tuple(key for _f, key in profiles)
    with _lock:
        memo = _folder_memo.get(folder)
        if memo is not None and memo[0] == keys:
            _folder_memo.move_to_end(folder)
            return list(memo[1])
        evictions = _evictions

    rows: List[Row] = []
    complete = True
    for f, key in profiles:
        parsed = _profile_rows(f, key)
        if parsed is None:
            complete = False          # unreadable now: not part of a cached answer
            continue
        rows.extend(parsed)
    with _lock:
        if complete and _evictions == evictions:
            _folder_memo[folder] = (keys, tuple(rows))
            _folder_memo.move_to_end(folder)
            while len(_folder_memo) > _FOLDERS_MAX:
                _folder_memo.popitem(last=False)
    return rows


def cached_rows() -> int:
    """The number of rows the profile cache holds."""
    with _lock:
        return _cached_row_count


def clear_taxpasta_cache() -> None:
    """Empty the profile cache and the folder memo (both reset paths)."""
    global _cached_row_count
    with _lock:
        _profile_cache.clear()
        _folder_memo.clear()
        _cached_row_count = 0


def _row(sample: str, taxid: Any, count: Any) -> Optional[Dict[str, Any]]:
    try:
        return {"sample": sample, "taxid": int(taxid), "count": int(float(count))}
    except (TypeError, ValueError):
        return None
