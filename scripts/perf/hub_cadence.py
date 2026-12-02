"""What the state hub and the event stream cost per second, by sample count.

Usage::

    python -m scripts.perf.hub_cadence
    python -m scripts.perf.hub_cadence --n 2,24,96 --batches 60 --tabs 3

The hub checks the results tree for change during a run every
``StateHub.next_interval`` seconds (the floor ``ACTIVE_TICK_S``, or 20 times
the cost of its last tick when that is longer), and every stream event makes
each open tab check it once more (the results-fingerprint callback). Each check is one bounded walk of the
tree (``check_data_freshness``). Before the hub there was one walk per tab
per polling interval. This script measures the walk and the hub's tick on
generated real-time trees and prints the share of one CPU core each cadence
takes, so the change can be judged at 24 and 96 samples and not only at the
two barcodes of the live checks.

It measures wall time on the machine it runs on. The numbers are for
comparing cadences on that machine, not for a gate.

The "hub tick after a change" column is the cost of every sample being read
again, not of one sample's report arriving: the change step touches one
sample and then re-dates every file of the tree (``fx.backdate``), so every
sample's fingerprint moves on that tick.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import List, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.perf import fixtures as fx  # noqa: E402
from scripts.perf import instrument as inst  # noqa: E402


class _Backend:
    """A running backend with a fixed status; the hub reads nothing else."""

    def __init__(self, config):
        self.config = config
        self.status = {"running": True, "pipeline_status": "running",
                       "errors": [], "processes_failed": 0}

    def get_status(self):
        return dict(self.status)


def _median_ms(fn, repeat: int) -> float:
    samples: List[float] = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples)


def _count_files(root: Path) -> int:
    return sum(1 for p in root.rglob("*") if p.is_file())


def measure(n_samples: int, batches: int, taxa: int, base: Path,
            repeat: int) -> dict:
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.app.utils.first_batch import first_batch_seen
    from nanometa_live.core.utils.loader_utils import check_data_freshness

    spec = fx.FixtureSpec(n_samples=n_samples, layout="realtime_cumulative",
                          taxa_per_report=taxa, batches_per_sample=batches)
    root = fx.build_fixture(spec, base)
    inst.reset_caches()
    config = {"main_dir": str(root), "results_output_directory": str(root)}
    backend = _Backend(config)
    hub = StateHub(backend, ConfigService(config, backend=backend))

    t0 = time.perf_counter()
    hub.tick()                                   # first tick: full compute
    first_tick_ms = (time.perf_counter() - t0) * 1000.0

    walk_ms = _median_ms(lambda: check_data_freshness(str(root)), repeat)
    first_batch_ms = _median_ms(lambda: first_batch_seen(str(root)), repeat)
    quiet_tick_ms = _median_ms(hub.tick, repeat)

    changed: List[float] = []
    sample = sorted(p.name for p in (root / "kraken2").iterdir()
                    if p.is_dir())[0] if (root / "kraken2").is_dir() else None
    for _ in range(max(3, repeat // 3)):
        if sample is None:
            break
        fx.touch_sample(root, sample, spec.layout)
        # backdate() re-dates EVERY file of the tree (past the stability
        # window), so every sample is read again on the next tick: the
        # "changed" figure is the every-file-moved case, not the cost of one
        # sample's report arriving (touch_sample alone already restamps that
        # one file past the window).
        fx.backdate(root)
        t0 = time.perf_counter()
        hub.tick()
        changed.append((time.perf_counter() - t0) * 1000.0)

    return {
        "n": n_samples, "files": _count_files(root),
        "walk_ms": walk_ms, "first_batch_ms": first_batch_ms,
        "quiet_tick_ms": quiet_tick_ms,
        "changed_tick_ms": statistics.median(changed) if changed else float("nan"),
        "first_tick_ms": first_tick_ms,
    }


def render(rows: Sequence[dict], tabs: int, next_interval,
           interval_s: float, events_per_min: float) -> str:
    """``next_interval(cost_s)`` is the hub's spacing after a tick of that cost."""
    out = []
    out.append("| samples | files | tree walk | first-batch scan | quiet hub tick "
               "| hub tick after a change | first tick |")
    out.append("|---|---|---|---|---|---|---|")
    for r in rows:
        out.append(
            f"| {r['n']} | {r['files']} | {r['walk_ms']:.1f} ms "
            f"| {r['first_batch_ms']:.1f} ms | {r['quiet_tick_ms']:.1f} ms "
            f"| {r['changed_tick_ms']:.1f} ms | {r['first_tick_ms']:.0f} ms |")
    out.append("")
    out.append(f"Share of one CPU core during a run, {tabs} tab(s), "
               f"{events_per_min:g} stream events per minute:")
    out.append("")
    out.append("| samples | before: tabs x walk per "
               f"{interval_s:g} s | hub: quiet tick per its interval "
               "| tabs: walk and scan per event | after, total |")
    out.append("|---|---|---|---|---|")
    for r in rows:
        before = tabs * (r["walk_ms"] + r["first_batch_ms"]) / (interval_s * 1000.0)
        hub = r["quiet_tick_ms"] / (next_interval(r["quiet_tick_ms"] / 1000.0) * 1000.0)
        per_event = tabs * (r["walk_ms"] + r["first_batch_ms"]) * events_per_min / 60000.0
        after = hub + per_event + before     # the interval still ticks
        out.append(f"| {r['n']} | {before * 100:.2f}% | {hub * 100:.2f}% "
                   f"| {per_event * 100:.2f}% | {after * 100:.2f}% |")
    return "\n".join(out)


def main(argv=None) -> int:
    from nanometa_live.api.hub import StateHub

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", default="2,24,96")
    parser.add_argument("--batches", type=int, default=60)
    parser.add_argument("--taxa", type=int, default=300)
    parser.add_argument("--repeat", type=int, default=15)
    parser.add_argument("--tabs", type=int, default=3)
    parser.add_argument("--interval", type=float, default=10.0,
                        help="the Dash polling interval during a run, seconds")
    parser.add_argument("--events-per-min", type=float, default=12.0,
                        help="stream events that refresh the page, per minute "
                             "(a real-time run at one file every 5 s gave 12)")
    parser.add_argument("--fixture-base", type=Path, default=None)
    args = parser.parse_args(argv)

    base = args.fixture_base or Path(tempfile.gettempdir()) / "nm-hub-cadence"
    base.mkdir(parents=True, exist_ok=True)
    rows = [measure(int(n), args.batches, args.taxa, base, args.repeat)
            for n in args.n.split(",")]
    print(render(rows, args.tabs, lambda cost: StateHub.next_interval(True, cost),
                 args.interval, args.events_per_min))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
