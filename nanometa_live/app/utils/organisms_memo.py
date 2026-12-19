"""Shared per-tick memo for the per-sample organism attribution dict.

``_load_per_sample_organisms`` derives, for every real sample, the
species-level organism dicts used for attribution. Three dashboard
callbacks need it in the same tick (pathogen alert panel, dashboard
alerts, verdict banner on detection); before this memo each ran its own
full pass — ~3S+3 sweeps over the species table per tick at S barcodes
(round-2 audit, 2026-08-22).

Key design: the loader ``_freshness_epoch`` is the invalidation
authority — ``check_data_freshness`` bumps it whenever the results tree
changes, once per poll. Epoch 0 means that function never ran in this
process (CLI, tests, one-shot report generation); those callers bypass
the memo entirely so they can never be served stale data. The negative-
control declaration is part of the key because it changes the
``is_negative_control`` flags inside the result.

All consumers are synchronous main-process callbacks (verified in the
round-2 audit), so module-level state is shared correctly. If a consumer
is ever converted to ``background=True`` its worker process starts with
an empty memo — correct results, just uncached; never share this memo
via diskcache.

The returned dict is shared between callers within a tick and MUST be
treated as read-only; attribution consumers build their own structures
from it (``build_pathogen_attribution``, ``samples_for_detection``).

Underneath the memo, each sample's organism rows are cached on their own
(``sample_organism_rows``), because the epoch moves when ANY report changes
and a rebuild used to derive every sample again. Rows are reused exactly
when ``load_kraken_data`` answers with the frame object its own mtime cache
stored for that sample and the rows were derived from (or from a frame of
equal values). A transient answer -- a last-good stand-in, a result built
around a report inside its stability window, a canonical JSON frame -- is
never that object, so its rows are derived on every build. Frames from the
loader are read-only by contract, which is what makes identity a sufficient
key. Entries hold only a weak reference to the frame and are dropped once
the loader lets the frame go.
"""

import threading
import weakref
from collections import OrderedDict
from types import MappingProxyType
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional,
                    Sequence, Tuple)

import pandas as pd

from nanometa_live.core.utils.classification_loaders import cached_kraken_frame

_memo: "OrderedDict[tuple, Dict[int, List[Dict[str, Any]]]]" = OrderedDict()
_MEMO_MAX = 4
_lock = threading.Lock()


def _load_impl(main_dir: str, available_samples: List[str],
               config: Optional[Dict[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
    """Deferred import seam: dashboard_helpers imports this module."""
    from nanometa_live.app.tabs.dashboard_helpers import (
        _load_per_sample_organisms,
    )
    return _load_per_sample_organisms(main_dir, available_samples, config)


def get_per_sample_organisms_cached(
    main_dir: str,
    available_samples: List[str],
    config: Optional[Dict[str, Any]] = None,
) -> Dict[int, List[Dict[str, Any]]]:
    """One attribution build per tick, shared across all dashboard callers.

    Treat the returned dict as read-only (it is shared within the tick).
    """
    from nanometa_live.core.utils import loader_utils

    epoch = loader_utils._freshness_epoch
    if epoch == 0:
        return _load_impl(main_dir, available_samples, config)

    nc_signature = tuple(sorted(
        (config or {}).get("negative_control_samples") or ()))
    samples_key = tuple(
        s for s in available_samples if s != "All Samples")
    key = (main_dir, samples_key, epoch, nc_signature)

    with _lock:
        cached = _memo.get(key)
    if cached is not None:
        return cached

    result = _load_impl(main_dir, available_samples, config)
    with _lock:
        _memo[key] = result
        # Round 3: the epoch is in the key and bumps every batch, so the
        # 4-slot LRU held four dead epochs' worth of 50-120 MB payloads.
        # Keep the current and previous epoch only (the previous covers
        # callbacks still in flight across a bump).
        _evict_stale_epochs(current_epoch=key[2])
        while len(_memo) > _MEMO_MAX:
            _memo.popitem(last=False)
    return result

def _evict_stale_epochs(current_epoch) -> None:
    """Drop memo entries more than one epoch behind. Caller holds the lock
    or is the single writer path."""
    if not isinstance(current_epoch, int):
        return
    for key in [k for k in _memo
                if isinstance(k[2], int) and k[2] < current_epoch - 1]:
        _memo.pop(key, None)


# (main_dir, sample) -> (weak reference to the loader's frame, rows derived
# from it). Rows are read-only mappings: a consumer cannot alter what the
# next build receives.
_sample_lists: "OrderedDict[Tuple[str, str], Tuple[weakref.ref, Tuple[Mapping[str, Any], ...]]]" = OrderedDict()
_SAMPLE_LISTS_FLOOR = 32
_sample_lock = threading.Lock()


def sample_organism_rows(
    main_dir: str,
    sample: str,
    frame: pd.DataFrame,
    derive: Callable[[pd.DataFrame], Iterable[Dict[str, Any]]],
) -> Sequence[Mapping[str, Any]]:
    """``derive(frame)`` as read-only rows, reused while the loader answers
    with the same frame object.

    ``frame`` is what ``load_kraken_data(main_dir, sample)`` answered this
    call. The rows are stored only against the object the loader's mtime
    cache holds for that sample, and only when that object is ``frame`` or
    equal to it in values (on a cache miss the loader answers with the frame
    it parsed and stores a copy, so the copy is what later calls receive).
    Adds no filesystem call to a reused lookup.
    """
    key = (main_dir, sample)
    with _sample_lock:
        entry = _sample_lists.get(key)
        if entry is not None and entry[0]() is frame:
            _sample_lists.move_to_end(key)
            return entry[1]
    rows = tuple(MappingProxyType(row) for row in derive(frame))
    stored = cached_kraken_frame(main_dir, sample)
    if stored is not None and (stored is frame or stored.equals(frame)):
        with _sample_lock:
            _sample_lists[key] = (weakref.ref(stored), rows)
            _sample_lists.move_to_end(key)
    return rows


def retain_sample_organisms(main_dir: str, samples: Iterable[str]) -> None:
    """Drop entries whose frame is gone and samples that left ``main_dir``.

    Called once per attribution build. The total is also capped at twice the
    build's sample count (at least ``_SAMPLE_LISTS_FLOOR``), least recently
    used first, so switching between results directories cannot grow it.
    """
    keep = set(samples)
    with _sample_lock:
        for key in [k for k, (ref, _rows) in _sample_lists.items()
                    if ref() is None or (k[0] == main_dir and k[1] not in keep)]:
            del _sample_lists[key]
        cap = max(_SAMPLE_LISTS_FLOOR, 2 * len(keep))
        while len(_sample_lists) > cap:
            _sample_lists.popitem(last=False)


def clear_sample_organisms() -> None:
    """Forget every per-sample entry (run boundaries, perf cold cells)."""
    with _sample_lock:
        _sample_lists.clear()
