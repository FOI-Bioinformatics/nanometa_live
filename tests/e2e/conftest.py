"""Fixtures for the end-to-end tests of the interface at /v2.

Each test starts its own server: ``build_asgi_app`` on a bare Dash app and a
mock backend whose ``get_status()`` the test controls, run by
``uvicorn.Server`` in a thread on a socket bound to a free port on 127.0.0.1
(a secure context, so the page can take the Web Lock of the shared event
stream). One headless browser is launched per test process (Chromium, or the
engine ``NANOMETA_BROWSER`` names: firefox or webkit); every test
gets its own browser context at 1366 by 768. Every server, context and page
is closed in teardown, also when the test fails.

The run control tests (plan 4a Task 9) use ``run_control_server`` instead:
a server of a real ``BackendManager`` whose workflow manager is the
``FakeWorkflow`` of ``tests/e2e/fake_workflow.py`` (no Nextflow), with the
real readiness gate over a fixed checklist and, on request, the full Dash
app beside ``/v2``. ``live_server.with_backend`` builds it; the fixture
ends a run still active before the servers stop. The configuration tests
(plan 4b Task 9) use ``configuration_server``, the same harness with the
configuration of ``tests/e2e/configuration_rig.py`` (the results folder
derived from the run name) and a workflow that records each launched
configuration.

The tests are marked ``e2e`` and skipped unless ``NANOMETA_E2E=1`` is set; with it set, a missing
Playwright, build, Chromium or axe-core fails (``tests/e2e_gate.py``).
Under pytest-xdist each worker process starts its own browser and its own
servers on free ports, and the state the hub reads (loader caches, the
watchlist singleton, the active session) is per process, so the tests are
safe to run in parallel; the latency test measures wall time and is the one
that a loaded machine can push past its bound.
"""

import json
import os
import random
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit
from urllib.request import urlopen

import pytest

REPO = Path(__file__).resolve().parents[2]
AXE_JS = REPO / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
VIEWPORT = {"width": 1366, "height": 768}
# The key of the colour scheme manager (frontend/src/theme/theme.ts).
SCHEME_KEY = "nanometa-color-scheme"
SETTLED_AGE_S = 120          # well past the loaders' 1 s stability window
WATCHED = "Bacillus anthracis"


# --------------------------------------------------------------------------- #
# Process state the hub reads
# --------------------------------------------------------------------------- #

def _clear_process_state() -> None:
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from nanometa_live.core.watchlist.service import reset_watchlist_service
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager,
    )
    clear_all_loader_caches()
    invalidate_sample_cache()
    organisms_memo._memo.clear()
    dashboard_helpers._pathogen_check_memo.clear()
    reset_watchlist_manager()
    reset_watchlist_service()
    set_config_service(None)


def _forget_watchlist_files() -> None:
    """Forget what the watchlist loader read (its discovery and parsed
    files), as a new process would: the loader is a process singleton that
    outlives a stopped server."""
    from nanometa_live.core.watchlist import watchlist_loader, watchlist_manager
    loader = watchlist_manager._get_watchlist_loader()
    loader.set_project_dir(None)
    loader.invalidate_cache()
    watchlist_manager._watchlist_loader = None
    watchlist_loader.reset_watchlist_loader()


@pytest.fixture(autouse=True)
def _isolated_state(_fresh_readiness_service, monkeypatch, tmp_path):
    """The resets tests/test_api_alerts.py applies, before and after each test.

    The readiness service is the fresh one ``_fresh_readiness_service``
    (tests/conftest.py) installs for each test, named here so it is in place
    before any server is built: ``build_asgi_app`` reads the process's
    service, and a service shared across tests would carry one test's
    result and its ``on_change`` hook into the next. A stopped server also
    clears that hook (``LiveServer.stop``).
    """
    from nanometa_live.core.utils import loader_utils
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    _clear_process_state()
    yield
    _clear_process_state()


# --------------------------------------------------------------------------- #
# Datasets
# --------------------------------------------------------------------------- #

@dataclass
class Dataset:
    results_dir: Path
    watchlist: Path
    samples: List[str] = field(default_factory=list)


def backdate(root: Path, age_s: float = SETTLED_AGE_S) -> None:
    """Set every file and directory under ``root`` (and root) to ``age_s`` ago."""
    then = time.time() - age_s
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            os.utime(os.path.join(dirpath, name), (then, then))
        os.utime(dirpath, (then, then))


def write_watchlist(path: Path, entries: List[Dict[str, Any]]) -> Path:
    """A v2.0 watchlist YAML with ``entries``."""
    import yaml
    path.write_text(yaml.safe_dump({
        "version": "2.0",
        "metadata": {"name": "End-to-end test watchlist",
                     "description": "Generated by tests/e2e/conftest.py"},
        "pathogens": entries,
    }, sort_keys=False))
    return path


WATCHED_ENTRY = {
    "name": WATCHED, "taxid_ncbi": 1392, "common_name": "Anthrax",
    "threat_level": "critical", "bsl_level": 3, "alert_threshold": 5,
    "action_required": "Contact the biosafety officer.",
}


def generated_dataset(root: Path, scenario: str, num_samples: int,
                      seed: int = 20261127) -> Dataset:
    """A results tree from ``generate_test_dataset`` and a watchlist of B. anthracis."""
    from nanometa_live.core.testing.mock_data_generator import (
        generate_test_dataset,
    )
    results = root / "results"
    state = random.getstate()
    random.seed(seed)
    try:
        generate_test_dataset(str(results), scenario=scenario,
                              num_samples=num_samples)
    finally:
        random.setstate(state)
    backdate(results)
    watchlist = write_watchlist(root / "watchlist.yaml", [WATCHED_ENTRY])
    samples = sorted(p.name.split(".")[0]
                     for p in (results / "kraken2").glob("*.kraken2.report.txt"))
    return Dataset(results, watchlist, samples)


@pytest.fixture
def dataset_with_detection(tmp_path) -> Dataset:
    """Eight barcodes, B. anthracis in each above its threshold of 5 reads."""
    from nanometa_live.core.testing.mock_data_generator import MockDataScenario
    return generated_dataset(tmp_path, MockDataScenario.PATHOGEN_DETECTED, 8)


@pytest.fixture
def dataset_clear(tmp_path) -> Dataset:
    """Three barcodes of a normal run: B. anthracis is watched and absent."""
    from nanometa_live.core.testing.mock_data_generator import MockDataScenario
    return generated_dataset(tmp_path, MockDataScenario.NORMAL_RUN, 3)


def kraken_report(rows: List[tuple], unclassified: int) -> str:
    """A flat Kraken2 report: unclassified, root, then species ``(taxid, name, reads)``."""
    classified = sum(r for _t, _n, r in rows)
    total = classified + unclassified
    pct = lambda n: f"{100.0 * n / total:6.2f}"  # noqa: E731
    lines = [f"{pct(unclassified)}\t{unclassified}\t{unclassified}\tU\t0\tunclassified",
             f"{pct(classified)}\t{classified}\t0\tR\t1\troot"]
    lines += [f"{pct(r)}\t{r}\t{r}\tS\t{t}\t    {n}" for t, n, r in rows]
    return "\n".join(lines) + "\n"


SCALE_SAMPLES = 96
SCALE_HITS = 129


def scale_dataset(root: Path) -> Dataset:
    """96 barcodes, each carrying 129 watched organisms above their threshold.

    A real results tree and a real watchlist: every entry names the report's
    taxid as its ``db_taxid``, so the verdict, the alert panel and the
    per-sample attribution are computed by the application itself.
    """
    results = root / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True)
    organisms = [(4_000_000 + i, f"Burkholderia pseudomallei lineage {i:03d}")
                 for i in range(SCALE_HITS)]
    samples = [f"barcode{j:02d}" for j in range(1, SCALE_SAMPLES + 1)]
    for j, sample in enumerate(samples, start=1):
        rows = [(t, n, 40 + (i * 7 + j * 13) % 400)
                for i, (t, n) in enumerate(organisms)]
        (kraken / f"{sample}.kraken2.report.txt").write_text(
            kraken_report(rows, unclassified=5000))
    backdate(results)
    levels = ("critical", "high", "moderate")
    watchlist = write_watchlist(root / "watchlist.yaml", [
        {"name": n, "db_taxid": t, "common_name": f"Melioidosis agent {i:03d}",
         "threat_level": levels[i % 3], "alert_threshold": 10,
         "action_required": "Notify the biosafety officer."}
        for i, (t, n) in enumerate(organisms)])
    return Dataset(results, watchlist, samples)


@pytest.fixture
def dataset_96x129(tmp_path) -> Dataset:
    return scale_dataset(tmp_path)


def _report_total(report: Path) -> int:
    """Unclassified plus root reads of a flat report: the reads Kraken2 saw."""
    unclassified, root = report.read_text().splitlines()[:2]
    return int(unclassified.split("\t")[1]) + int(root.split("\t")[1])


def scale_qc_dataset(root: Path) -> Dataset:
    """``scale_dataset`` with the QC output of a chopper run beside it.

    Each barcode gets a SeqKit TSV of the filtered reads (as many as its
    Kraken2 report holds, so the read sets agree) and one chopper counts file
    stating those reads kept out of a few hundred more; the Kraken2 reports
    and the watchlist are those of ``dataset_96x129``, so the Dashboard's
    budgets measured on that tree are unchanged.
    """
    from tests.qc_trees import write_chopper, write_seqkit
    dataset = scale_dataset(root)
    for j, sample in enumerate(dataset.samples, start=1):
        kept = _report_total(dataset.results_dir / "kraken2" / f"{sample}.kraken2.report.txt")
        write_seqkit(str(dataset.results_dir), sample, kept, mean_len=900 + 7 * j)
        write_chopper(str(dataset.results_dir), sample, kept, kept + 400 + j)
    backdate(dataset.results_dir)
    return dataset


@pytest.fixture
def dataset_96x129_qc(tmp_path) -> Dataset:
    return scale_qc_dataset(tmp_path)


TAXA_SAMPLES = ["barcode01", "barcode02", "barcode03", "barcode04"]
TAXA_SPECIES = 3_100
TAXA_GENERA = 600
TAXA_FAMILIES = 150
TAXA_WATCHED = 129
TAXA_WATCHED_PRESENT = 25


def taxa_dataset(root: Path) -> Dataset:
    """4 barcodes of about 3,100 species each and a 129-entry watchlist, 25 present.

    The reports come from ``tests.organism_trees`` (families, genera, species
    and a few subspecies, heavy-tailed read counts, reports back-dated past
    the loaders' stability window). The watchlist names every entry by the
    database taxid of its report row; the 104 entries that are not present
    have no row in any report, so each barcode shows 25 detected and 104 not
    detected watched organisms.
    """
    from tests.organism_trees import (
        WatchedTaxon, watchlist_entries, write_results_tree)

    levels = ("critical", "high", "moderate", "low")
    watched = [WatchedTaxon(4_000_000 + i, f"Watched organism {i:03d}",
                            reads=(60 + (i * 37) % 900 if i < TAXA_WATCHED_PRESENT else 0),
                            threat_level=levels[i % 4], alert_threshold=10,
                            use_db_taxid=True)
               for i in range(TAXA_WATCHED)]
    results = write_results_tree(root, TAXA_SAMPLES, TAXA_SPECIES, TAXA_GENERA,
                                 TAXA_FAMILIES, seed=20261128, subspecies=40,
                                 watched=watched)
    entries = [{"name": e["name"], "db_taxid": e["db_taxid"],
                "common_name": f"Watched agent {i:03d}",
                "threat_level": e["threat_level"], "alert_threshold": 10,
                "action_required": "Notify the biosafety officer."}
               for i, e in enumerate(watchlist_entries(watched))]
    watchlist = write_watchlist(root / "watchlist.yaml", entries)
    return Dataset(results, watchlist, list(TAXA_SAMPLES))


@pytest.fixture
def dataset_3100_taxa(tmp_path) -> Dataset:
    return taxa_dataset(tmp_path)


@pytest.fixture
def dataset_96x3100(tmp_path) -> Dataset:
    """96 barcodes, each a report of the same 3,100 species in seven ranks,
    and a watchlist of 129 of them by database taxid, all present: the
    Taxonomy page's worst case (``tests.taxonomy_trees.scale_tree``).

    ``dataset_96x129`` is left as it is: the budgets of the earlier pages
    were measured on it.
    """
    from tests.taxonomy_trees import scale_tree
    tree = scale_tree(tmp_path)
    return Dataset(tree.results, tree.watchlist, list(tree.samples))


@pytest.fixture
def dataset_validation_129x24(tmp_path) -> Dataset:
    """The validation tree of plan 3e's working budgets (ruling P3): 129
    watched organisms by 24 samples, every pair with a BLAST and a minimap2
    result and two batches, built by ``scripts/perf/fixtures.py`` exactly as
    tests/test_api_validation.py builds it (``tests.validation_trees.scale_tree``;
    barcode01's first organism holds 50,000 reads). The watchlist names the
    129 organisms by the tree's database taxids (``scale_entries``), so the
    view holds results and not the "no species" diagnosis.
    """
    from tests.validation_trees import scale_entries, scale_tree
    results = Path(scale_tree(tmp_path / "validation"))
    watchlist = write_watchlist(tmp_path / "watchlist.yaml", [
        {"name": e["name"], "taxid_ncbi": e["taxid"], "db_taxid": e["db_taxid"],
         "threat_level": e["threat_level"], "alert_threshold": 10}
        for e in scale_entries()])
    samples = sorted({p.name.split(".")[0].split("_")[0]
                      for p in (results / "kraken2").glob("*.kraken2.report.txt")})
    return Dataset(results, watchlist, samples)


#: The sample and the database taxid of the coverage result whose PAF is a
#: 5 Mbp reference at about 50x in ``dataset_coverage_129x24``.
LARGE_COVERAGE_SAMPLE = "barcode02"


def large_coverage_taxid() -> int:
    from scripts.perf.fixtures import _TAXID_VALIDATION_BASE
    return _TAXID_VALIDATION_BASE


@pytest.fixture
def dataset_coverage_129x24(dataset_validation_129x24) -> Dataset:
    """The validation tree of ``dataset_validation_129x24`` (129 watched
    organisms by 24 samples, every pair with a BLAST and a minimap2 result,
    each PAF one alignment) with one coverage result's PAF replaced by a
    5 Mbp reference at about 50x (90,909 alignments): barcode02's first
    organism, written by ``scripts/perf/fixtures.py``
    ``write_coverage_reference`` with ``LARGE_REFERENCE``, as plan 3f Task 4
    measured the detail. Only that one large PAF is written."""
    from scripts.perf.fixtures import LARGE_REFERENCE, write_coverage_reference
    write_coverage_reference(dataset_validation_129x24.results_dir, LARGE_COVERAGE_SAMPLE,
                             large_coverage_taxid(), **LARGE_REFERENCE)
    backdate(dataset_validation_129x24.results_dir)
    return dataset_validation_129x24


# --------------------------------------------------------------------------- #
# The live server
# --------------------------------------------------------------------------- #

class MockBackend:
    """What the hub and the session read from a backend manager."""

    def __init__(self, running: bool):
        self.status: Dict[str, Any] = {"running": running}
        self.config = None
        self.on_transition = None

    def get_status(self) -> Dict[str, Any]:
        return dict(self.status)

    def transition_in_progress(self) -> bool:
        """No start or stop is in progress: a start is then refused by the
        start planner for a real reason (readiness), not by an exception."""
        return False


class FullDashBackend(MockBackend):
    """What the application's Dash callbacks read besides the status: no
    transition in progress, and None from any other method (no run to start,
    stop or describe)."""

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: None


class LiveServer(str):
    """The base URL (a str), with the server's parts as attributes."""

    app: Any
    backend: MockBackend
    _server: Any
    _thread: threading.Thread
    _socket: socket.socket
    _readiness: Any

    @property
    def hub(self):
        return self.app.state.hub

    @property
    def origin(self) -> str:
        return str(self)

    def get_json(self, path: str) -> Dict[str, Any]:
        with urlopen(self + path, timeout=30) as response:
            return json.loads(response.read())

    def get_bytes(self, path: str) -> bytes:
        with urlopen(self + path, timeout=30) as response:
            return response.read()

    def stop(self) -> None:
        """Stop the server and wait for its thread; idempotent.

        The readiness service's ``on_change`` (set by ``build_asgi_app`` to
        this server's ``hub.wake``) is cleared, so a stopped hub is never
        woken by the service.
        """
        self._server.should_exit = True
        self._thread.join(timeout=30)
        if self._readiness.on_change == self.hub.wake:
            self._readiness.on_change = None
        if self._thread.is_alive():
            raise RuntimeError(f"the server at {self} did not stop")


def _start_server(results, *, running: bool, watchlist: Optional[Path],
                  config_dir: Path, full_dash: bool = False,
                  backend: Any = None,
                  config: Optional[Dict[str, Any]] = None) -> LiveServer:
    """A live server; with ``backend`` and ``config`` given (the run-control
    servers), those are served in place of a mock backend and a
    configuration naming ``results``."""
    import dash
    import uvicorn
    from dash import html

    from nanometa_live.api.server import GRACEFUL_SHUTDOWN_S, build_asgi_app
    from nanometa_live.viewmodels.readiness import get_readiness_service

    if config is None:
        if isinstance(results, Dataset):
            watchlist = watchlist or results.watchlist
            results = results.results_dir
        config = {
            "main_dir": str(results),
            "data_dir": str(config_dir / "data"),
            "project_dir": str(config_dir / "project"),
        }
        if watchlist is not None:
            config["watchlist"] = {"custom_files": [str(watchlist)]}

    if backend is None:
        backend = FullDashBackend(running) if full_dash else MockBackend(running)
    if full_dash:
        # The application's own Dash interface at "/", as the server serves it.
        # Offline mode: the pipeline-source picker then lists its fallback
        # branches instead of asking api.github.com (github_branches.py).
        from nanometa_live.app.app import create_app
        dash_app = create_app(dict(config, offline_mode=True),
                              config["data_dir"], backend)
    else:
        dash_app = dash.Dash(__name__)
        dash_app.layout = html.Div("end-to-end test")
    # Bound before the app is built: the write guard's allow-list names the
    # port, so a page loaded from this server holds a token its writes use.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = build_asgi_app(dash_app, backend, config, wsgi_workers=4,
                         host="127.0.0.1", port=port)
    readiness = get_readiness_service()      # the one build_asgi_app wired
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning",
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S))
    # As serve() does: open event streams end when the server stops.
    app.state.should_exit = lambda: bool(server.should_exit)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]},
                              name=f"e2e-uvicorn-{port}", daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            sock.close()
            raise RuntimeError("the end-to-end server did not start")
        time.sleep(0.02)
    url = LiveServer(f"http://127.0.0.1:{port}")
    url.app, url.backend, url._server, url._thread = app, backend, server, thread
    url._socket, url._readiness = sock, readiness
    url.boot_config, url.full_dash = config, full_dash
    return url


class ServerFactory:
    """``factory(results_dir, *, running=False, watchlist=None, full_dash=False) -> LiveServer``."""

    def __init__(self, config_root: Path):
        self._config_root = config_root
        self.servers: List[LiveServer] = []

    def __call__(self, results, *, running: bool = False,
                 watchlist: Optional[Path] = None,
                 full_dash: bool = False) -> LiveServer:
        url = _start_server(
            results, running=running, watchlist=watchlist,
            config_dir=self._config_root / f"server{len(self.servers)}",
            full_dash=full_dash)
        self.servers.append(url)
        return url

    def with_backend(self, backend, config: Dict[str, Any], *,
                     full_dash: bool = False) -> LiveServer:
        """A server of ``backend`` (a real ``BackendManager``) and ``config``."""
        url = _start_server(
            None, running=False, watchlist=None,
            config_dir=self._config_root / f"server{len(self.servers)}",
            full_dash=full_dash, backend=backend, config=config)
        self.servers.append(url)
        return url

    def with_config(self, config: Dict[str, Any], *,
                    full_dash: bool = False) -> LiveServer:
        """A server of a mock backend (not running) and ``config`` as it is."""
        url = _start_server(
            None, running=False, watchlist=None,
            config_dir=self._config_root / f"server{len(self.servers)}",
            full_dash=full_dash, config=config)
        self.servers.append(url)
        return url

    def restart(self, url: LiveServer) -> LiveServer:
        """Stop ``url`` and start a server on the same configuration, after
        forgetting what this process held (the watchlist service and
        manager, the configuration service, the loader caches and the
        watchlist loader), as a restarted program would. Only what is on
        disk carries over. The new server listens on another port."""
        url.stop()
        url._socket.close()
        _clear_process_state()
        _forget_watchlist_files()
        again = _start_server(
            None, running=False, watchlist=None,
            config_dir=self._config_root / f"server{len(self.servers)}",
            full_dash=url.full_dash, config=url.boot_config)
        self.servers.append(again)
        return again

    def origins(self) -> set:
        return {u.origin for u in self.servers}

    def stop_all(self) -> None:
        errors = []
        for url in self.servers:
            try:
                url.stop()
            except Exception as exc:   # stop every server before reporting
                errors.append(exc)
            finally:
                url._socket.close()
        if errors:
            raise errors[0]


@pytest.fixture
def live_server(tmp_path):
    """``live_server(results_dir, *, running=False, watchlist=None, full_dash=False) -> str``.

    ``results_dir`` may be a ``Dataset``, whose watchlist is then used. With
    ``full_dash`` the application's Dash interface (``create_app``) is
    mounted at "/" in place of a bare Dash page. The
    returned base URL carries ``.hub``, ``.backend`` (its ``status`` is what
    ``get_status()`` returns) and ``.stop()``.
    """
    factory = ServerFactory(tmp_path)
    try:
        yield factory
    finally:
        factory.stop_all()


@pytest.fixture
def run_control_server(live_server, tmp_path, monkeypatch):
    """``run_control_server(*, checker=ReadyChecker, full_dash=False) -> LiveServer``.

    A server of a real ``BackendManager`` whose workflow manager is a
    ``FakeWorkflow`` (tests/e2e/fake_workflow.py), with a configuration a
    start can launch (``run_control_config``; the watchlist of B. anthracis).
    The process's readiness service runs ``checker``, so the Start gate is
    the real one over a fixed checklist. The returned URL carries
    ``.backend``, ``.workflow``, ``.config`` and ``.root``. Teardown releases
    a held start and stops a run still active, before the servers stop.
    """
    from nanometa_live.viewmodels import readiness

    from .fake_workflow import ReadyChecker, end_run, fake_backend, run_control_config

    rigs: List[LiveServer] = []

    def make(*, checker=ReadyChecker, full_dash: bool = False) -> LiveServer:
        monkeypatch.setattr(readiness, "_service",
                            readiness.ReadinessService(checker_factory=checker))
        root = tmp_path / f"run_control{len(rigs)}"
        root.mkdir()
        watchlist = write_watchlist(root / "watchlist.yaml", [WATCHED_ENTRY])
        config = run_control_config(root, watchlist)
        backend, workflow = fake_backend(config["data_dir"])
        url = live_server.with_backend(backend, config, full_dash=full_dash)
        url.workflow, url.config, url.root = workflow, config, root
        rigs.append(url)
        return url

    try:
        yield make
    finally:
        for url in rigs:
            end_run(url.backend, url.workflow)


@pytest.fixture
def configuration_server(live_server, tmp_path, monkeypatch):
    """``configuration_server(*, configured=True, full_dash=False, **values) -> LiveServer``.

    4a's run-control server (a real ``BackendManager``, the real readiness
    gate over ``ReadyChecker``) with the configuration of
    ``tests/e2e/configuration_rig.py``: the results folder derived from the
    run name, and with ``configured=False`` no input folder and no database.
    ``values`` replace keys of that configuration. The workflow is a
    ``RecordingWorkflow``, whose ``launched`` lists the configuration of
    every Start. The returned URL carries ``.backend``, ``.workflow``,
    ``.config`` and ``.root``. Teardown releases a held start and stops a
    run still active, before the servers stop.
    """
    from nanometa_live.viewmodels import readiness

    from .configuration_rig import configuration_config, recording_backend
    from .fake_workflow import ReadyChecker, end_run

    rigs: List[LiveServer] = []

    def make(*, configured: bool = True, full_dash: bool = False,
             **values: Any) -> LiveServer:
        monkeypatch.setattr(readiness, "_service",
                            readiness.ReadinessService(checker_factory=ReadyChecker))
        root = tmp_path / f"configuration{len(rigs)}"
        root.mkdir()
        watchlist = write_watchlist(root / "watchlist.yaml", [WATCHED_ENTRY])
        config = dict(configuration_config(root, watchlist, configured=configured),
                      **values)
        backend, workflow = recording_backend(config["data_dir"])
        url = live_server.with_backend(backend, config, full_dash=full_dash)
        url.workflow, url.config, url.root = workflow, config, root
        rigs.append(url)
        return url

    try:
        yield make
    finally:
        for url in rigs:
            end_run(url.backend, url.workflow)


@pytest.fixture
def on_demand(live_server, tmp_path, monkeypatch):
    """The installation of ``tests/e2e/on_demand_rig.py``: a finished run, a
    real ``BackendManager`` and validation engine, a fake Nextflow;
    ``on_demand.serve(full_dash=False)`` starts its server. Teardown ends a
    validation and a run still active, before the servers stop, and fails
    when a process of the fake Nextflow is left."""
    from .fake_workflow import end_run
    from .on_demand_rig import OnDemandServerRig, ready_checklist

    ready_checklist(monkeypatch)
    rig = OnDemandServerRig(tmp_path / "on_demand", monkeypatch, live_server)
    try:
        yield rig
    finally:
        try:
            rig.end()
        finally:
            end_run(rig.backend, rig.workflow)


# --------------------------------------------------------------------------- #
# The browser
# --------------------------------------------------------------------------- #

BROWSERS = ("chromium", "firefox", "webkit")


def browser_name() -> str:
    """The engine ``NANOMETA_BROWSER`` names; Chromium when it names none.

    WebKit is the engine of Safari, not Safari itself.
    """
    name = os.environ.get("NANOMETA_BROWSER", "").strip().lower() or "chromium"
    if name not in BROWSERS:
        pytest.fail(f"NANOMETA_BROWSER={name!r}: use one of {', '.join(BROWSERS)}")
    return name


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    name = browser_name()
    playwright = sync_playwright().start()
    try:
        try:
            engine = getattr(playwright, name).launch(headless=True)
        except Exception as exc:
            pytest.fail(f"{name} could not be launched: run "
                        f"python -m playwright install {name} "
                        f"({str(exc).splitlines()[0] if str(exc) else exc!r})")
        try:
            yield engine
        finally:
            engine.close()
    finally:
        playwright.stop()


def new_context(browser, scheme: str = "light"):
    """A context at 1366 by 768 whose stored colour scheme is ``scheme``."""
    context = browser.new_context(viewport=VIEWPORT, color_scheme=scheme)
    # Only when nothing is stored, so a theme chosen in the page outlives a reload.
    key, value = json.dumps(SCHEME_KEY), json.dumps(scheme)
    context.add_init_script(
        f"try {{ if (localStorage.getItem({key}) === null) "
        f"localStorage.setItem({key}, {value}) }} catch (e) {{}}")
    return context


@pytest.fixture
def context(browser):
    ctx = new_context(browser)
    try:
        yield ctx
    finally:
        ctx.close()


@pytest.fixture
def page(context):
    p = context.new_page()
    try:
        yield p
    finally:
        p.close()


def _same_origin(url: str, origins) -> bool:
    parts = urlsplit(url)
    if parts.scheme in ("data", "blob", "about"):
        return True
    return f"{parts.scheme}://{parts.netloc}" in origins


@pytest.fixture
def external_requests(page, live_server):
    """Every request of ``page`` whose origin is not one of this test's servers."""
    found: List[str] = []
    page.on("request", lambda request: None if _same_origin(
        request.url, live_server.origins()) else found.append(request.url))
    return found


@pytest.fixture(scope="session")
def _axe_source() -> str:
    if not AXE_JS.is_file():
        pytest.fail(f"axe-core is not installed: {AXE_JS} "
                    "(npm --prefix frontend ci --ignore-scripts)")
    return AXE_JS.read_text(encoding="utf-8")


@pytest.fixture
def run_axe(_axe_source):
    """``run_axe(page) -> list``: axe's violations on the page as it is now.

    axe is evaluated through ``page.evaluate``, which the page's content
    security policy does not govern; ``add_script_tag`` would be refused.
    """
    def run(p) -> list:
        p.evaluate(_axe_source)
        return p.evaluate(
            "async () => (await axe.run(document, "
            "{resultTypes: ['violations']})).violations")
    return run


# --------------------------------------------------------------------------- #
# Helpers shared by the test modules
# --------------------------------------------------------------------------- #

#: The axe impacts a test refuses.
SERIOUS = ("serious", "critical")


def wait_until(predicate, timeout_s: float, what: str):
    """Poll ``predicate`` every 50 ms until it returns a true value (returned)."""
    deadline = time.monotonic() + timeout_s
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout_s} s waiting for {what}")
        time.sleep(0.05)


def outside_requests(origin: str, found: list):
    """A request listener that records every URL whose origin is not ``origin``."""
    def record(request):
        parts = urlsplit(request.url)
        if parts.scheme in ("data", "blob"):
            return
        if f"{parts.scheme}://{parts.netloc}" != origin:
            found.append(request.url)
    return record


def dialog_opened(page):
    """Wait for the open dialog's transition to end: axe measures contrast
    against what is painted, and a dialog still fading in reads as faint."""
    page.wait_for_function(
        "() => [...document.querySelectorAll('.mantine-Modal-content')]"
        ".some((el) => getComputedStyle(el).opacity === '1')")
    page.wait_for_timeout(300)          # the overlay's own transition


def serious_violations(violations):
    """axe's serious and critical violations, one line each."""
    return [f"{v['id']} ({v['impact']}): "
            + "; ".join(str(n.get("target")) for n in v["nodes"])
            for v in violations if v["impact"] in SERIOUS]
