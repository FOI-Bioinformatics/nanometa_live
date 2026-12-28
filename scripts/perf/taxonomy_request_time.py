"""Wall time of GET /taxonomy at 96 samples: memo hits and the cold build.

The plan 3d budget is a memo hit on ``GET /taxonomy`` under 5 ms at 96
samples, checked serially here rather than in the suite (under pytest-xdist
the clock also measures the other workers; the suite asserts the work of a
hit instead, ``tests/test_api_taxonomy.py::test_a_memo_hit_does_bounded_work``).
The script builds the scale tree of the browser tests
(``tests/taxonomy_trees.scale_tree``: 96 barcodes of 3,100 species in
D > P > C > O > F > G > S lineages, 129 watched by database taxid) and,
through a TestClient:

- times the first request at the default settings (cold: loader caches
  and the view's memo empty, the hub's first tick done beforehand);
- times 20 further requests at the default settings (memo hits) and
  prints their median;
- prints the payload size, node count and first-request time (loaders
  warm, the view built) at the defaults, at ``max_taxa=50`` and uncapped
  (``max_taxa=0``, Sankey and Sunburst), with the 1-minute load average.

    python -m scripts.perf.taxonomy_request_time            # print
    python -m scripts.perf.taxonomy_request_time --check    # exit 1 above 5 ms

Run it on an otherwise quiet machine: the load average is printed so that a
figure taken under load can be recognised as such.
"""

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUDGET_MS = 5.0
REQUESTS = 20
PATH = "/api/v1/taxonomy"
PAYLOAD_QUERIES = ("", "max_taxa=50", "max_taxa=0",
                   "view=sunburst&max_taxa=0")


class _Backend:
    """A backend that reports a completed run and holds no configuration."""
    config = None

    def get_status(self):
        return {"running": False, "completed": True,
                "pipeline_status": "completed"}


def _client(tmp: str):
    from fastapi.testclient import TestClient

    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    from tests.taxonomy_trees import scale_tree

    tree = scale_tree(Path(tmp))
    wm._watchlist_manager = build_watchlist_manager(tree.entries)
    backend = _Backend()
    session = ConfigService({
        "results_output_directory": str(tree.results),
        "default_reads_per_level": 10}, backend=backend)
    hub = StateHub(backend, session)
    hub.snapshot()                       # the first tick, outside the timing
    return TestClient(create_api(backend, session, hub))


def _get(client, query: str = ""):
    response = client.get(PATH + (f"?{query}" if query else ""))
    if response.status_code != 200:
        raise RuntimeError(f"{PATH}?{query} did not answer 200")
    view = response.json()["view"]
    if view["state"] != "ok":
        raise RuntimeError(f"{PATH}?{query}: {view['state']} {view['message']}")
    return response, view


def measure(requests: int = REQUESTS) -> dict:
    """Cold and memo-hit times (ms), and by query the payload (bytes,
    nodes, first-request ms)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    with tempfile.TemporaryDirectory(prefix="nm-taxonomy-time-") as tmp:
        os.environ.setdefault("NANOMETA_DATA_DIR", os.path.join(tmp, "data"))
        client = _client(tmp)
        clear_all_loader_caches()
        start = time.perf_counter()
        _get(client)
        cold = (time.perf_counter() - start) * 1000
        hits = []
        for _ in range(requests):
            start = time.perf_counter()
            _get(client)
            hits.append(time.perf_counter() - start)
        payloads = {}
        for query in PAYLOAD_QUERIES:
            start = time.perf_counter()
            response, view = _get(client, query)
            payloads[query or "defaults"] = (
                len(response.content), view["node_count"],
                (time.perf_counter() - start) * 1000)
    return {"cold_ms": cold, "hit_ms": statistics.median(hits) * 1000,
            "payloads": payloads}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help=f"exit 1 when the memo-hit median is above "
                             f"{BUDGET_MS} ms")
    args = parser.parse_args(argv)
    result = measure()
    load = os.getloadavg()[0]
    print(f"GET {PATH} at 96 samples, 3,100 species, 129 watched")
    print(f"  cold build at the defaults: {result['cold_ms']:.0f} ms")
    print(f"  memo hit at the defaults: median of {REQUESTS} "
          f"{result['hit_ms']:.2f} ms (budget {BUDGET_MS:.0f} ms)")
    for query, (size, nodes, ms) in result["payloads"].items():
        print(f"  payload {query}: {size} bytes, {nodes} nodes; first "
              f"request {ms:.0f} ms (loaders warm)")
    print(f"  1-minute load average {load:.2f}")
    if args.check and result["hit_ms"] > BUDGET_MS:
        print(f"Above the {BUDGET_MS:.0f} ms budget.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
