"""The parsed on-demand validation results of a results folder.

``reload_on_demand_results`` (``app/tabs/main_tab.py``) syncs each tab's
``on-demand-validation-results`` Store with
``<results>/on_demand_validation/*_validation.json`` on every tick. This
module keeps the parse per directory, so an unchanged tick costs one
``scandir`` and no ``json.load``. It is a cache of data, not a memo of what
was rendered: each tab compares the results with its own Store (a memo of
"this directory was read", one value for the process, left a second tab's
Store empty, 2026-11-28).

Kept out of ``main_tab`` so the run-boundary reset in ``loader_utils`` can
clear it without importing the tab's Dash layout code.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

from plotly.io.json import to_json_plotly

# od_dir -> (directory fingerprint, results by taxid, skipped file names).
# A few results folders are viewed in a session; the bound only stops a
# long session that opens many from keeping all of them.
_od_results_cache: "OrderedDict[str, tuple]" = OrderedDict()
_OD_RESULTS_MAX = 8
_od_results_lock = threading.Lock()


def clear_on_demand_results_cache() -> None:
    """Drop every parsed directory (run boundary, perf cold cells, tests)."""
    with _od_results_lock:
        _od_results_cache.clear()


def _fingerprint(od_dir: str) -> Optional[tuple]:
    """(name, mtime_ns, size, inode) of every result file; None if unreadable.

    Size and inode as well as mtime: on a filesystem with a coarse mtime
    (HFS+, exFAT) a result rewritten in place, or replaced by a rename,
    within one mtime tick keeps its mtime, and the cache served the old
    parse. A rewrite of the same size in place within one tick is still not
    seen.
    """
    try:
        entries = []
        with os.scandir(od_dir) as it:
            for e in it:
                if e.name.endswith("_validation.json"):
                    st = e.stat()
                    entries.append((e.name, st.st_mtime_ns, st.st_size,
                                    e.inode()))
    except OSError:
        return None
    return tuple(sorted(entries))


def _as_the_store_holds(results: Dict[str, dict]) -> Dict[str, dict]:
    """The results as a tab's Store holds them after Dash's serialisation.

    Dash writes NaN and infinity as null, so a parsed NaN compared with the
    Store's null forever, and every tick rewrote the Store.
    """
    return json.loads(to_json_plotly(results))


def _parse(od_dir: str) -> Tuple[Dict[str, dict], List[str]]:
    results: Dict[str, dict] = {}
    skipped: List[str] = []
    for f in os.listdir(od_dir):
        if not f.endswith("_validation.json"):
            continue
        try:
            with open(os.path.join(od_dir, f)) as fh:
                data = json.load(fh)
            taxid = str(data.get("taxid", ""))
            if taxid:
                results[taxid] = data
        except Exception:
            logging.warning(
                f"reload_on_demand_results: skipped malformed file {f}",
                exc_info=True,
            )
            skipped.append(f)
    return _as_the_store_holds(results), skipped


def on_demand_results(od_dir: str) -> Tuple[Dict[str, dict], List[str], bool]:
    """(results, skipped files, parsed now), reused while the fingerprint holds.

    Keyed on the directory path, so an Archive / Open Results switch to a
    different run always re-parses (finding C4 stays fixed), and the run
    boundary clears it. A failed scan parses without caching, so the parse
    loop stays authoritative. The results are shared: callers must not
    mutate them.
    """
    fp = _fingerprint(od_dir)
    with _od_results_lock:
        cached = _od_results_cache.get(od_dir)
    if fp is not None and cached is not None and cached[0] == fp:
        return cached[1], cached[2], False
    results, skipped = _parse(od_dir)
    if fp is not None:
        with _od_results_lock:
            _od_results_cache[od_dir] = (fp, results, skipped)
            _od_results_cache.move_to_end(od_dir)
            while len(_od_results_cache) > _OD_RESULTS_MAX:
                _od_results_cache.popitem(last=False)
    return results, skipped, True
