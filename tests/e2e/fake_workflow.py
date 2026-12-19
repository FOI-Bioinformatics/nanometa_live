"""A workflow manager that runs nothing, for a real ``BackendManager`` in the
browser tests of run control (plan 4a Task 9).

``FakeWorkflow`` stands where ``NextflowManager`` stands: ``BackendManager``
calls its ``set_pipeline_source``, ``validate_pipeline_source``, ``setup``,
``start``, ``stop`` and ``get_status``, and reads its ``status`` and
``launch_warnings``, exactly as it does the real one. Everything else is the
backend's own code: the start and stop transitions, the run lock, the run
record (``write_run_metadata`` at Start, ``_record_final_status`` at the
end), the archive, the resume fallback and the status monitor thread.

The fake walks a run through its states on command:

- ``start`` creates what a pipeline run leaves behind (a Nextflow work
  directory under the data directory, and one file under
  ``<results>/pipeline_info/``, so a second Start meets a collision) and
  reports running. With ``hold_start()`` it first waits for
  ``release_start()``: meanwhile the backend's status is the start in flight
  ("starting").
- ``complete()`` reports a clean exit with one task done; the backend's
  monitor thread classifies the run as completed on its next poll (within
  5 s).
- ``fail(errors)`` reports an exit with errors; the backend reads "error"
  at once and the monitor thread ends the run within 5 s.
- ``stop`` reports the pipeline stopped at once.

Readiness is decided by a fake checker (``ReadyChecker``, ``FailingChecker``)
that the process's readiness service runs: the gate is the real one, never
the operator override.

Run as a module, this file serves a second server process for the restart
test: ``python -m tests.e2e.fake_workflow --port P --config FILE``. It binds
the port, starts the configuration's run through the backend before
serving (the run a page opened before the restart then meets), and serves
until it is terminated.
"""

import argparse
import json
import os
import socket
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from tests.run_control_scenarios import FAILING, READY

ANALYSIS_NAME = "E2E run control"
TRACE_NAME = "execution_trace_fake.txt"
START_WAIT_S = 30


class FakeWorkflow:
    """What ``BackendManager`` uses of ``NextflowManager``; runs nothing."""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.pipeline_source: Optional[str] = None
        self.launch_warnings: List[str] = []
        self.starts: List[Dict[str, Any]] = []
        self.stops = 0
        self._outdir: Optional[str] = None
        self._lock = threading.Lock()
        self._released = threading.Event()
        self._released.set()
        self.status: Dict[str, Any] = {
            "running": False, "errors": [], "processes_running": 0,
            "processes_complete": 0, "processes_failed": 0, "failed_tasks": [],
            "exit_code": None, "nextflow_pid": None, "files_processed": 0,
        }

    # What BackendManager.setup_project calls.
    def set_pipeline_source(self, source: str) -> None:
        self.pipeline_source = source

    def validate_pipeline_source(self, config) -> Tuple[bool, str]:
        return True, "Pipeline source accepted (fake workflow)"

    def setup(self, config_path: str) -> Tuple[bool, str]:
        with open(config_path, encoding="utf-8") as handle:
            config = json.load(handle)
        self._outdir = config.get("results_output_directory") or config.get("main_dir")
        return True, "Workflow set up (fake workflow)"

    # The run.
    def hold_start(self) -> None:
        """The next ``start`` waits for ``release_start`` (the backend then
        reports the start in flight)."""
        self._released.clear()

    def release_start(self) -> None:
        self._released.set()

    def start(self, profile: Optional[str] = None, resume: bool = False
              ) -> Tuple[bool, str]:
        self.starts.append({"profile": profile, "resume": resume})
        if not self._released.wait(START_WAIT_S):
            return False, "Start error: the fake workflow was not released"
        # What a Nextflow run leaves behind: a task directory in the work
        # directory (BackendManager.can_resume reads it) and a file in a
        # result subfolder (BackendManager.detect_existing_results).
        os.makedirs(os.path.join(self.data_dir, "work", "ab"), exist_ok=True)
        if self._outdir:
            info = os.path.join(self._outdir, "pipeline_info")
            os.makedirs(info, exist_ok=True)
            with open(os.path.join(info, TRACE_NAME), "a", encoding="utf-8") as handle:
                handle.write(f"run {len(self.starts)} resume={resume}\n")
        with self._lock:
            self.status.update(running=True, errors=[], processes_running=1,
                               processes_complete=0, exit_code=None)
        return True, "Pipeline started (fake workflow)"

    def complete(self) -> None:
        """A clean exit with one task done."""
        with self._lock:
            self.status.update(running=False, processes_running=0,
                               processes_complete=1, exit_code=0)

    def fail(self, errors: List[str]) -> None:
        """An exit with errors; the backend reports "error" at its next
        poll and its monitor thread ends the run within 5 s."""
        with self._lock:
            self.status.update(running=False, processes_running=0, exit_code=1,
                               errors=list(errors))

    def stop(self) -> Tuple[bool, str]:
        self.stops += 1
        with self._lock:
            if not self.status["running"]:
                return False, "Pipeline is not running"
            self.status.update(running=False, processes_running=0, exit_code=143)
        return True, "Pipeline stopped (fake workflow)"

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.status, errors=list(self.status["errors"]))


class _Checker:
    """A readiness checker whose report is fixed per class; probes nothing."""

    state: Dict[str, Any] = READY

    def check_readiness(self, config, watchlist_entries=None,
                        reload_genomes=False):
        from nanometa_live.core.workflow.readiness_checker import (
            CheckResult, ReadinessReport, Severity)
        return ReadinessReport(checks=[
            CheckResult(c["name"], c["passed"], Severity(c["severity"]),
                        c["message"])
            for c in self.state["checks"]])


class ReadyChecker(_Checker):
    state = READY


class FailingChecker(_Checker):
    state = FAILING


def run_control_config(root: Path, watchlist: Optional[Path] = None
                       ) -> Dict[str, Any]:
    """A configuration a start can launch: an input folder with one barcode,
    and a results folder (not yet created) named by the override and as the
    computed folder, so the configuration the session holds after a launch
    (Correction R8) is the one it held before."""
    inbox = root / "inbox"
    (inbox / "barcode01").mkdir(parents=True, exist_ok=True)
    (inbox / "barcode01" / "reads.fastq").write_text("@r1\nACGT\n+\nIIII\n")
    results = str(root / "results")
    config: Dict[str, Any] = {
        "analysis_name": ANALYSIS_NAME,
        "results_dir_override": results,
        "results_output_directory": results,
        "main_dir": results,
        "nanopore_output_directory": str(inbox),
        "sample_handling": "by_barcode",
        "processing_mode": "batch",
        "kraken_db": str(root / "kraken_db"),
        "pipeline_source": str(root / "pipeline"),
        "pipeline_profile": "conda",
        "auto_report": False,
        "data_dir": str(root / "data"),
        "project_dir": str(root / "project"),
    }
    if watchlist is not None:
        config["watchlist"] = {"custom_files": [str(watchlist)]}
    return config


def fake_backend(data_dir: str):
    """A real ``BackendManager`` whose workflow manager is a ``FakeWorkflow``."""
    from nanometa_live.core.workflow.backend_manager import BackendManager
    backend = BackendManager(data_dir)
    workflow = FakeWorkflow(data_dir)
    backend.workflow_manager = workflow
    return backend, workflow


def end_run(backend, workflow, timeout: float = 30.0) -> None:
    """Release a held start, wait for any transition, and stop a run still
    active, so no monitor thread or lock outlives a test."""
    import time
    workflow.release_start()
    deadline = time.monotonic() + timeout
    while backend.transition_in_progress() and time.monotonic() < deadline:
        time.sleep(0.05)
    if backend.status.get("running"):
        backend.stop()


def _serve(port: int, config_file: str) -> None:
    """The second server process of the restart test."""
    import dash
    import uvicorn
    from dash import html

    from nanometa_live.api.server import GRACEFUL_SHUTDOWN_S, build_asgi_app
    from nanometa_live.viewmodels import readiness

    with open(config_file, encoding="utf-8") as handle:
        config = json.load(handle)
    readiness._service = readiness.ReadinessService(checker_factory=ReadyChecker)
    backend, _workflow = fake_backend(config["data_dir"])
    # The run the page meets after the restart, started here as setup; a
    # page's Start is what goes through the readiness gate.
    backend.config = dict(config)
    ok, message = backend.start()
    if not ok:
        raise SystemExit(f"the fake run did not start: {message}")
    dash_app = dash.Dash(__name__)
    dash_app.layout = html.Div("end-to-end test, second server process")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    app = build_asgi_app(dash_app, backend, config, wsgi_workers=4,
                         host="127.0.0.1", port=port)
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning",
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S))
    app.state.should_exit = lambda: bool(server.should_exit)
    try:
        server.run(sockets=[sock])
    finally:
        end_run(backend, _workflow)
        sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    _serve(args.port, args.config)


if __name__ == "__main__":
    main()
