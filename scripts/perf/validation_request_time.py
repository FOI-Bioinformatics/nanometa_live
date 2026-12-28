"""Wall time of GET /validation at 129 x 24: memo hits, the first build and
the first per-read parse.

The plan 3e budget is a memo hit on ``GET /validation`` under 10 ms on the
validation tree of 129 watched organisms by 24 samples, checked serially
here rather than in the suite (under pytest-xdist the clock also measures
the other workers; the suite asserts the work of a hit instead,
``tests/test_api_validation.py::test_a_memo_hit_does_bounded_work``). The
script builds that tree (``tests/validation_trees.scale_tree``:
``scripts/perf/fixtures.py`` with 3,096 pairs and two batches, barcode01's
first organism holding a BLAST file of 50,000 reads) and, through a
TestClient:

- times the first request of ``GET /validation`` (the view built: the
  validation parser's and the view's caches empty, the hub's first tick
  done beforehand) and prints its payload, in total and per result;
- times 20 further requests (memo hits) and prints their median;
- times the first request of that organism's per-read page (the first
  parse of the 50,000-read file) and a second one (the parse kept), with
  the page's payload;
- prints the 1-minute load average.

    python -m scripts.perf.validation_request_time            # print
    python -m scripts.perf.validation_request_time --check    # exit 1 above 10 ms

Sample detection on 24 samples raises the loaders' cache caps, which only
grow (``set_cache_capacity``); ``measure`` restores them on return, so the
function leaves the process as it found it when imported elsewhere. Run it
on an otherwise quiet machine: the load average is printed so that a figure
taken under load can be recognised as such.
"""

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUDGET_MS = 10.0
REQUESTS = 20
PATH = "/api/v1/validation"


class _Backend:
    """A backend that reports a completed run and holds no configuration."""
    config = None

    def get_status(self):
        return {"running": False, "completed": True,
                "pipeline_status": "completed"}


def _client(results: str):
    from fastapi.testclient import TestClient

    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    from tests.validation_trees import config_for, scale_entries

    wm._watchlist_manager = build_watchlist_manager(scale_entries())
    backend = _Backend()
    session = ConfigService(config_for(results), backend=backend)
    hub = StateHub(backend, session)
    hub.snapshot()                       # the first tick, outside the timing
    return TestClient(create_api(backend, session, hub))


def _timed_get(client, path: str):
    start = time.perf_counter()
    response = client.get(path)
    elapsed = time.perf_counter() - start
    if response.status_code != 200:
        raise RuntimeError(f"{path} did not answer 200")
    return response, elapsed


def measure(requests: int = REQUESTS) -> dict:
    """Times (ms) of the first build, the memo hits' median, the first and
    second per-read request; the payload sizes (bytes) and row count."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from nanometa_live.core.utils import classification_loaders, loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from tests.validation_trees import scale_reads_taxid, scale_tree
    caps = (loader_utils.CACHE_MAX_ENTRIES,
            classification_loaders._REPORT_FRAME_CACHE_MAX)
    try:
        with tempfile.TemporaryDirectory(prefix="nm-validation-time-") as tmp:
            os.environ.setdefault("NANOMETA_DATA_DIR",
                                  os.path.join(tmp, "data"))
            client = _client(scale_tree(tmp))
            clear_all_loader_caches()
            client.get("/api/v1/health")
            response, first = _timed_get(client, PATH)
            view = response.json()["view"]
            if view["state"] != "ok":
                raise RuntimeError(f"{PATH}: {view['state']} {view['message']}")
            hits = [_timed_get(client, PATH)[1] for _ in range(requests)]
            reads_path = (f"/api/v1/samples/barcode01/validation/"
                          f"{scale_reads_taxid()}/reads")
            reads, parse = _timed_get(client, reads_path)
            if reads.json()["reads"]["state"] != "ok":
                raise RuntimeError(f"{reads_path}: not ok")
            _again, kept = _timed_get(client, reads_path)
    finally:
        (loader_utils.CACHE_MAX_ENTRIES,
         classification_loaders._REPORT_FRAME_CACHE_MAX) = caps
    return {"first_ms": first * 1000,
            "hit_ms": statistics.median(hits) * 1000,
            "bytes": len(response.content), "rows": len(view["rows"]),
            "reads_first_ms": parse * 1000, "reads_kept_ms": kept * 1000,
            "reads_bytes": len(reads.content),
            "reads_total": reads.json()["reads"]["total_reads"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help=f"exit 1 when the memo-hit median is above "
                             f"{BUDGET_MS:.0f} ms")
    args = parser.parse_args(argv)
    result = measure()
    load = os.getloadavg()[0]
    rows = result["rows"]
    print(f"GET {PATH} at 129 organisms x 24 samples")
    print(f"  first build: {result['first_ms']:.0f} ms")
    print(f"  memo hit: median of {REQUESTS} {result['hit_ms']:.2f} ms "
          f"(budget {BUDGET_MS:.0f} ms)")
    print(f"  payload: {result['bytes']} bytes, {rows} results, "
          f"{result['bytes'] / max(rows, 1):.0f} bytes per result")
    print(f"  per-read page of {result['reads_total']:,} reads: first parse "
          f"{result['reads_first_ms']:.0f} ms, parse kept "
          f"{result['reads_kept_ms']:.1f} ms, {result['reads_bytes']} bytes")
    print(f"  1-minute load average {load:.2f}")
    if args.check and result["hit_ms"] > BUDGET_MS:
        print(f"Above the {BUDGET_MS:.0f} ms budget.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
