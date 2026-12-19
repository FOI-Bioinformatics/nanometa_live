"""Wall time of a warm GET /samples/{sample}/qc at 96 samples.

The plan 3c budget is a warm per-sample QC request under 5 ms at 96
samples. The test suite asserts the request's work instead
(``tests/test_api_qc.py::test_warm_sample_view_does_bounded_work_at_96``),
because under pytest-xdist both wall time and CPU time also measure the
other workers. This script measures the time, serially: it builds the
96-sample tree of the browser tests (``tests/qc_trees.tree_96``: SeqKit,
chopper's counts and Kraken2 reports of 129 species per barcode), sends one
warm-up request and then 20 more through a TestClient, and prints their
median wall time with the 1-minute load average.

    python -m scripts.perf.qc_request_time            # print
    python -m scripts.perf.qc_request_time --check    # exit 1 above 5 ms
    python -m scripts.perf.qc_request_time --batches 1920

Run it on an otherwise quiet machine: the load average is printed so that
a figure taken under load can be recognised as such.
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
SAMPLE = "barcode48"


class _Backend:
    """A backend that reports a completed run and holds no configuration."""
    config = None

    def get_status(self):
        return {"running": False, "completed": True,
                "pipeline_status": "completed"}


def measure(batches: int = 0, requests: int = REQUESTS) -> float:
    """Median wall time (ms) of ``requests`` warm requests."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient

    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from tests import qc_trees

    with tempfile.TemporaryDirectory(prefix="nm-qc-time-") as tmp:
        os.environ.setdefault("NANOMETA_DATA_DIR", os.path.join(tmp, "data"))
        results = qc_trees.tree_96(os.path.join(tmp, "results"),
                                   batches=batches)
        backend = _Backend()
        session = ConfigService({"results_output_directory": results},
                                backend=backend)
        client = TestClient(create_api(backend, session,
                                       StateHub(backend, session)))
        path = f"/api/v1/samples/{SAMPLE}/qc"
        if client.get(path).status_code != 200:
            raise RuntimeError(f"{path} did not answer 200")
        times = []
        for _ in range(requests):
            start = time.perf_counter()
            response = client.get(path)
            times.append(time.perf_counter() - start)
            if response.status_code != 200:
                raise RuntimeError(f"{path} did not answer 200")
    return statistics.median(times) * 1000


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help=f"exit 1 when the median is above {BUDGET_MS} ms")
    parser.add_argument("--batches", type=int, default=0,
                        help="real-time batch snapshots written beside the "
                             "tree (default 0, as the browser tests' tree)")
    args = parser.parse_args(argv)
    median_ms = measure(args.batches)
    load = os.getloadavg()[0]
    print(f"warm GET /samples/{SAMPLE}/qc at 96 samples, "
          f"{args.batches} batch snapshots: median of {REQUESTS} "
          f"{median_ms:.2f} ms (budget {BUDGET_MS:.0f} ms); "
          f"1-minute load average {load:.2f}")
    if args.check and median_ms > BUDGET_MS:
        print(f"Above the {BUDGET_MS:.0f} ms budget.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
