"""Wall time of the Genome Coverage detail: the cold parse of a large
reference, memo hits, and an entry's resident size (plan 3f).

The plan 3f budget is a detail memo hit under 10 ms, checked serially here
rather than in the suite (under pytest-xdist the clock also measures the
other workers; the suite asserts the work of a hit instead). The script
builds, with ``scripts/perf/fixtures.py``, a results folder holding a 5 Mbp
reference read at about 50x (``LARGE_REFERENCE``, 90,909 alignments) and a
reference of 200 contigs of 25 kbp at about 50x (``MULTICONTIG_REFERENCE``),
each with its minimap2 statistics so that the Validation view lists it, and,
through a TestClient:

- times the first request of each result's detail
  (``GET /samples/{sample}/validation/{taxid}/coverage``: the PAF parsed and
  the numbers derived, the Validation view built beforehand) and prints its
  payload and the number of depth points;
- times 20 further requests of the 5 Mbp detail with the depth threshold
  changing (memo hits: the parse kept, the below-threshold stretches chosen
  again) and prints their median, the budget's figure;
- prints the resident size of one memo entry (its objects, deeply) and its
  pickled size;
- optionally (``--section``) times ``GET /validation/coverage`` at 129
  watched organisms by 24 samples (first build and the median of 20 warm
  requests) with its payload;
- prints the 1-minute load average.

    python -m scripts.perf.validation_coverage_time            # print
    python -m scripts.perf.validation_coverage_time --check    # exit 1 above 10 ms
    python -m scripts.perf.validation_coverage_time --section  # and the section

``measure`` restores the loaders' cache caps on return, so the function
leaves the process as it found it when imported elsewhere. Run it on an
otherwise quiet machine: the load average is printed so that a figure taken
under load can be recognised as such.
"""

import argparse
import os
import pickle
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUDGET_MS = 10.0
REQUESTS = 20
LARGE = ("barcode01", 9001)
CONTIGS = ("barcode02", 9002)


class _Backend:
    """A backend that reports a completed run and holds no configuration."""
    config = None

    def get_status(self):
        return {"running": False, "completed": True,
                "pipeline_status": "completed"}


def _client(results: str, entries=()):
    from fastapi.testclient import TestClient

    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from tests.organism_trees import build_watchlist_manager
    from tests.validation_trees import config_for

    wm._watchlist_manager = build_watchlist_manager(list(entries))
    backend = _Backend()
    session = ConfigService(config_for(results, "minimap2"), backend=backend)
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


def deep_size(value, seen=None) -> int:
    """The bytes of ``value`` and of every object it holds, each once."""
    seen = set() if seen is None else seen
    if id(value) in seen:
        return 0
    seen.add(id(value))
    size = sys.getsizeof(value)
    if hasattr(value, "__dataclass_fields__"):
        size += sum(deep_size(getattr(value, name), seen)
                    for name in value.__dataclass_fields__)
    elif isinstance(value, (tuple, list, set, frozenset)):
        size += sum(deep_size(v, seen) for v in value)
    elif isinstance(value, dict):
        size += sum(deep_size(k, seen) + deep_size(v, seen) for k, v in value.items())
    return size


def _references(tmp: str) -> str:
    from scripts.perf.fixtures import (
        LARGE_REFERENCE, MULTICONTIG_REFERENCE, write_coverage_reference)
    from tests import qc_trees
    results = Path(tmp) / "results"
    for sample, taxid, shape in ((*LARGE, LARGE_REFERENCE),
                                 (*CONTIGS, MULTICONTIG_REFERENCE)):
        write_coverage_reference(results, sample, taxid, **shape)
        qc_trees.write_kreport(str(results), sample, 900, 100)
    qc_trees.backdate(str(results))
    return str(results)


def _detail_path(sample: str, taxid: int, depth: int = 10) -> str:
    return f"/api/v1/samples/{sample}/validation/{taxid}/coverage?depth={depth}"


def _measure_details(client, requests: int) -> dict:
    from nanometa_live.viewmodels import validation_coverage_detail as vcd
    client.get("/api/v1/samples/barcode01/validation/coverage")  # the view
    large, cold = _timed_get(client, _detail_path(*LARGE))
    contigs, cold_contigs = _timed_get(client, _detail_path(*CONTIGS))
    for response in (large, contigs):
        if response.json()["detail"]["state"] != "ok":
            raise RuntimeError(response.json()["detail"]["message"])
    hits = [_timed_get(client, _detail_path(*LARGE, depth=5 + i % 20))[1]
            for i in range(requests)]
    entry = next(v for k, v in vcd._detail_memo.items() if k[-1] == 0
                 and "taxid9001" in k[0])
    return {"cold_ms": cold * 1000, "cold_contigs_ms": cold_contigs * 1000,
            "hit_ms": statistics.median(hits) * 1000,
            "bytes": len(large.content), "contigs_bytes": len(contigs.content),
            "points": len(large.json()["detail"]["depth"]["x"]),
            "contig_points": len(contigs.json()["detail"]["depth"]["x"]),
            "entry_bytes": deep_size(entry), "entry_pickled": len(pickle.dumps(entry))}


def _measure_section(tmp: str, requests: int) -> dict:
    from tests.validation_trees import scale_entries, scale_tree
    client = _client(scale_tree(tmp), scale_entries())
    first_r, first = _timed_get(client, "/api/v1/validation/coverage")
    hits = [_timed_get(client, "/api/v1/validation/coverage")[1]
            for _ in range(requests)]
    return {"section_first_ms": first * 1000,
            "section_hit_ms": statistics.median(hits) * 1000,
            "section_bytes": len(first_r.content),
            "section_cards": len(first_r.json()["section"]["cards"])}


def measure(requests: int = REQUESTS, section: bool = False) -> dict:
    """Times (ms) of the two cold details and the memo hits' median, their
    payloads (bytes), the depth points, a memo entry's sizes; with
    ``section``, the section's first build, warm median and payload at
    129 x 24."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from nanometa_live.core.utils import classification_loaders, loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    caps = (loader_utils.CACHE_MAX_ENTRIES,
            classification_loaders._REPORT_FRAME_CACHE_MAX)
    try:
        with tempfile.TemporaryDirectory(prefix="nm-coverage-time-") as tmp:
            os.environ.setdefault("NANOMETA_DATA_DIR", os.path.join(tmp, "data"))
            client = _client(_references(tmp))
            clear_all_loader_caches()
            result = _measure_details(client, requests)
            if section:
                clear_all_loader_caches()
                result.update(_measure_section(tmp, requests))
    finally:
        (loader_utils.CACHE_MAX_ENTRIES,
         classification_loaders._REPORT_FRAME_CACHE_MAX) = caps
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help=f"exit 1 when the memo-hit median is above "
                             f"{BUDGET_MS:.0f} ms")
    parser.add_argument("--section", action="store_true",
                        help="also time GET /validation/coverage at 129 x 24")
    args = parser.parse_args(argv)
    r = measure(section=args.section)
    print("Coverage detail (GET /samples/{sample}/validation/{taxid}/coverage)")
    print(f"  5 Mbp at about 50x, first request (parse and derive): "
          f"{r['cold_ms']:.0f} ms, {r['bytes']:,} bytes, {r['points']:,} depth points")
    print(f"  200 contigs of 25 kbp, first request: {r['cold_contigs_ms']:.0f} ms, "
          f"{r['contigs_bytes']:,} bytes, {r['contig_points']:,} depth points")
    print(f"  memo hit (5 Mbp, threshold changing): median of {REQUESTS} "
          f"{r['hit_ms']:.2f} ms (budget {BUDGET_MS:.0f} ms)")
    print(f"  one memo entry: {r['entry_bytes']:,} bytes resident, "
          f"{r['entry_pickled']:,} bytes pickled")
    if args.section:
        print(f"GET /validation/coverage at 129 x 24: first {r['section_first_ms']:.0f} ms, "
              f"warm median {r['section_hit_ms']:.1f} ms, {r['section_bytes']:,} bytes, "
              f"{r['section_cards']} cards")
    print(f"  1-minute load average {os.getloadavg()[0]:.2f}")
    if args.check and r["hit_ms"] > BUDGET_MS:
        print(f"Above the {BUDGET_MS:.0f} ms budget.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
