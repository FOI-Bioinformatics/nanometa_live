"""One finished run with a server on it, for the browser tests of plan 4g
(Acknowledge, on-demand validation, the Watch star).

It joins two rigs and fakes nothing itself. ``tests/on_demand_rig.py`` gives
the installation and the ``nextflow`` on PATH, a child process that runs
nothing but publishes results as nanometanf does, hangs or fails on command
(``rig.engine.mode``). ``tests/e2e/fake_workflow.py`` gives a real
``BackendManager`` whose workflow manager is the ``FakeWorkflow``, and the
fixed readiness checklist. The validation engine, its lock, the ``/v2`` job
and Dash's background worker (a process of its own) are the application's.

The results are two barcodes with *Francisella tularensis* (watched,
critical, threshold 10), its genus, *Escherichia coli* (60 reads, not
watched), *Bacillus subtilis* (4 reads) and the database node 4005050.

No test reaches the network: this process's ``requests`` answer from
``rig.engine.web``, and the configuration is offline with the genome of
*F. tularensis* in the cache, so Dash's worker asks no server either.
"""

import os
import time
from pathlib import Path
from typing import Any, Dict, List

from nanometa_live.core.workflow.validation_lock import (
    ask_cancel, running_validation)
from tests.on_demand_rig import Rig as EngineRig
from tests.test_api_on_demand import REPORT

from .conftest import LiveServer, backdate, write_watchlist
from .fake_workflow import ReadyChecker, fake_backend, run_control_config

TULARENSIS = "Francisella tularensis"
COLI = "Escherichia coli"
SAMPLES = {"barcode01": 200, "barcode02": 40}
TOTAL = sum(SAMPLES.values())
WATCHED_TULARENSIS = {
    "name": TULARENSIS, "taxid_ncbi": 263, "common_name": "Tularemia",
    "threat_level": "critical", "bsl_level": 3, "alert_threshold": 10,
    "action_required": "Contact the biosafety officer."}


class OnDemandServerRig:
    """The installation, its engine and, once ``serve`` ran, its server."""

    def __init__(self, root: Path, monkeypatch, live_server):
        root.mkdir()
        self.root = root
        self.engine = EngineRig(root, monkeypatch)
        self.data, self.results = self.engine.data, self.engine.results
        self.project = root / "project"
        # Dash's worker is a process of its own: it knows the installation
        # from the configuration it is handed and from these.
        monkeypatch.setenv("NANOMETA_DATA_DIR", str(self.data))
        monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(self.project))
        for sample, reads in SAMPLES.items():
            self.report(sample, reads)
            self.engine.classified(sample)
        backdate(self.results)
        self.engine.genome(263, TULARENSIS)
        watchlist = write_watchlist(root / "watchlist.yaml",
                                    [WATCHED_TULARENSIS])
        self.config: Dict[str, Any] = {
            **run_control_config(root, watchlist), **self.engine.config,
            "genome_cache_dir": str(self.data), "blast_validation": True,
            "min_reads_for_validation": 10, "offline_mode": True}
        self.backend, self.workflow = fake_backend(str(self.data))
        # The run's record, so that a next Start can continue it.
        self.backend.write_run_metadata(str(self.results), self.config)
        self._live_server = live_server

    def report(self, sample: str, reads: int, *, age_s: float = 30) -> float:
        """Write the sample's report with ``reads`` reads of *F. tularensis*,
        as settled ``age_s`` ago; the time of the write."""
        path = self.results / "kraken2" / f"{sample}.kraken2.report.txt"
        staging = self.root / f".{sample}.staging"
        staging.write_text(REPORT.format(un=30, all=reads + 124, ft=reads))
        then = time.time() - age_s
        os.utime(staging, (then, then))
        os.replace(staging, path)
        return time.time()

    def serve(self, *, full_dash: bool = False) -> LiveServer:
        server = self._live_server.with_backend(
            self.backend, self.config, full_dash=full_dash)
        server.workflow, server.config = self.workflow, self.config
        return server

    def running(self):
        """The validation that holds this installation's lock, or None."""
        return running_validation(self.data)

    def log_lines(self) -> List[List[str]]:
        """The acknowledgement log's lines, its header included."""
        path = self.results / "logs" / "alert_acknowledgements.tsv"
        if not path.exists():
            return []
        return [line.split("\t") for line
                in path.read_text(encoding="utf-8").splitlines()]

    def end(self) -> None:
        """End a validation that still runs, and fail when a process of a
        launch is left. One that is left is this rig's own and is killed, so
        it does not outlive the test that is reported."""
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and (
                self.running() is not None or self.engine.left()):
            ask_cancel(self.data)
            time.sleep(0.1)
        left = self.engine.left()
        for pid in left:
            os.kill(pid, 9)
        assert not left, f"processes of the fake Nextflow were left: {left}"
        assert self.running() is None


def ready_checklist(monkeypatch) -> None:
    """The process's readiness service over the fixed checklist."""
    from nanometa_live.viewmodels import readiness
    monkeypatch.setattr(readiness, "_service", readiness.ReadinessService(
        checker_factory=ReadyChecker))
