"""Every reader of the watchlist uses the live one (plan 4d, Task 4).

The configuration no longer holds a watchlist (design decision 7): readiness,
the start gate, Start's parameters, Dash's background workers, the export
and the report command read the watchlist the watchlist service owns. In a
process without an installed service (a Dash background worker, the report
command) ``ensure_manager_loaded`` loads the manager from the project's state
file, read-only; it never loads it from a configuration's ``watchlist``
block, which may be a stale copy (decision 8).
"""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import pytest
import yaml

from nanometa_live.core.watchlist.service import (
    WatchlistService,
    ensure_manager_loaded,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    _get_watchlist_loader,
    get_watchlist_manager,
    reset_watchlist_manager,
    unresolved_watchlist_ids,
)

pytestmark = pytest.mark.unit

ALPHA = {
    "version": "2.0",
    "metadata": {"name": "Alpha list"},
    "pathogens": [
        {"name": "Francisella tularensis", "taxid_ncbi": 263,
         "threat_level": "critical", "alert_threshold": 10},
        {"name": "Examplea fictiva", "taxid_ncbi": 999_991,
         "threat_level": "high", "alert_threshold": 5},
    ],
}
BETA = {
    "version": "2.0",
    "metadata": {"name": "Beta list"},
    "pathogens": [
        {"name": "Bacillus anthracis", "taxid_ncbi": 1392,
         "threat_level": "critical", "alert_threshold": 5},
    ],
}
TULARENSIS = stable_entry_id(263, None, "Francisella tularensis")

#: A stale block, as a configuration file written before plan 4d carries
#: one: it names another list than the live watchlist holds.
STALE_BLOCK = {"enabled": True, "builtin": ["beta"]}


def _write_list(folder: Path, list_id: str, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{list_id}.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    _write_list(project / "watchlists", "alpha", ALPHA)
    _write_list(project / "watchlists", "beta", BETA)
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    yield project
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


def _config(project: Path, watchlist=None) -> dict:
    config = {"project_dir": str(project), "data_dir": str(project.parent / "data")}
    if watchlist is not None:
        config["watchlist"] = watchlist
    return config


def _state_path(project: Path) -> Path:
    return project / ".nanometa" / "watchlist_state.yaml"


def _live_watchlist(project: Path) -> WatchlistService:
    """A service that switched alpha on and Francisella tularensis off."""
    service = install_watchlist_service(_config(project))
    assert service.set_list_enabled("alpha", True).ok
    assert service.set_entries_enabled([TULARENSIS], False).ok
    return service


def _active_names() -> set:
    return {e.name for e in get_watchlist_manager().get_active_entries().values()}


def _a_new_process() -> None:
    """What a Dash background worker or the report command starts with: no
    installed service and an empty manager."""
    reset_watchlist_service()
    reset_watchlist_manager()
    _get_watchlist_loader().invalidate_cache()


# ---------------------------------------------------------------------------
# Readiness "Watchlist Files" (closes plan 4b ruling 17)
# ---------------------------------------------------------------------------


def test_readiness_watchlist_files_reads_the_live_watchlist(project):
    """A list switched on through the service and absent from the
    configuration is found, a list only a stale configuration block names
    is not asked about, and a list switched on whose file is gone is
    reported missing although the configuration names none."""
    from nanometa_live.core.workflow.readiness_checker import ReadinessChecker

    _live_watchlist(project)
    stale = _config(project, {"enabled": True, "builtin": ["bioshield_agents"]})
    row = ReadinessChecker()._check_watchlist_names_resolve(stale)
    assert row.passed, row.message
    assert unresolved_watchlist_ids(stale) == {}

    (project / "watchlists" / "alpha.yaml").unlink()
    _get_watchlist_loader().invalidate_cache()
    row = ReadinessChecker()._check_watchlist_names_resolve(_config(project))
    assert not row.passed
    assert "alpha" in row.message
    assert set(unresolved_watchlist_ids(_config(project))) == {"alpha"}


def test_readiness_in_a_worker_reads_the_state_file(project):
    """"Check Everything" runs in a worker: there too the lists switched on
    are the state file's."""
    from nanometa_live.core.workflow.readiness_checker import ReadinessChecker

    _live_watchlist(project)
    (project / "watchlists" / "alpha.yaml").unlink()
    _a_new_process()
    row = ReadinessChecker()._check_watchlist_names_resolve(
        _config(project, STALE_BLOCK))
    assert not row.passed
    assert "alpha" in row.message and "beta" not in row.message


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------


def test_start_sends_the_live_watchlist(project, monkeypatch):
    """Start's validation species are the live watchlist's active entries,
    whatever the configuration handed to it carries (anti-goal: "Start with
    a different watchlist")."""
    from nanometa_live.core.config import parameter_mapping

    monkeypatch.setattr("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
                        lambda: None)
    _live_watchlist(project)
    expected = _active_names()
    assert expected == {"Examplea fictiva"}

    species, _genomes = parameter_mapping.get_validation_species_from_watchlist(
        _config(project, STALE_BLOCK))
    assert {s["name"] for s in species} == expected

    # A process that did not boot the service (the launch of a worker or a
    # restarted backend) reads the same state file, not the block.
    _a_new_process()
    species, _genomes = parameter_mapping.get_validation_species_from_watchlist(
        _config(project, STALE_BLOCK))
    assert {s["name"] for s in species} == expected
    assert _active_names() == expected


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------


def test_a_worker_reads_the_state_file_not_app_config(project):
    """A fresh manager in a process without a service is loaded from the
    project's state file, read-only; the configuration's block is a stale
    copy and is not used, and the state file is not written."""
    service = _live_watchlist(project)
    expected = {(e.name, e.enabled) for e in
                get_watchlist_manager().get_all_entries().values()}
    path = _state_path(project)
    before = (path.read_bytes(), os.stat(path).st_mtime_ns)
    assert service.version

    _a_new_process()
    ensure_manager_loaded(_config(project, STALE_BLOCK))
    manager = get_watchlist_manager()
    assert {(e.name, e.enabled) for e in manager.get_all_entries().values()} == expected
    assert "Bacillus anthracis" not in _active_names()
    assert (path.read_bytes(), os.stat(path).st_mtime_ns) == before


def test_ensure_does_nothing_where_a_service_is_installed(project):
    """In a process with an installed service the manager is the service's:
    ``ensure_manager_loaded`` neither reloads it nor reads a block."""
    _live_watchlist(project)
    before = _active_names()
    ensure_manager_loaded(_config(project, STALE_BLOCK))
    assert _active_names() == before


def test_a_worker_never_moves_an_unreadable_state_file(project):
    """A read-only load does not recover an unreadable state file: the
    process that owns the watchlist does that. The previous copy is used."""
    _live_watchlist(project)
    path = _state_path(project)
    path.write_text("{{ not: valid")
    _a_new_process()
    ensure_manager_loaded(_config(project))
    assert path.read_text() == "{{ not: valid"
    assert not list(path.parent.glob("watchlist_state.yaml.unreadable-*"))


def test_the_export_screens_the_state_file_in_a_worker(project):
    """``WatchlistInput.from_manager`` in a process without a service screens
    the state file's active entries."""
    from nanometa_live.core.export.report_inputs import WatchlistInput

    _live_watchlist(project)
    expected = _active_names()
    _a_new_process()
    watchlist = WatchlistInput.from_manager(get_watchlist_manager(),
                                            _config(project, STALE_BLOCK))
    assert watchlist.load_error is None
    assert {e.name for e in watchlist.entries.values()} == expected


def test_the_snapshot_reads_the_state_file_in_a_worker(project):
    from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot

    _live_watchlist(project)
    _a_new_process()
    rows = watchlist_entries_snapshot(_config(project, STALE_BLOCK))
    assert {r["name"] for r in rows if r["enabled"]} == {"Examplea fictiva"}
    assert "Bacillus anthracis" not in {r["name"] for r in rows}


# ---------------------------------------------------------------------------
# The report command (decision 8b)
# ---------------------------------------------------------------------------


def test_the_report_command_never_writes_the_state_file(project, tmp_path, monkeypatch):
    """``nanometa-report`` switches lists on for its own run only: the
    project's state file is unchanged after it."""
    from nanometa_live.cli import report as report_cli

    _live_watchlist(project)
    path = _state_path(project)
    before = (path.read_bytes(), os.stat(path).st_mtime_ns)
    _a_new_process()

    results = tmp_path / "results"
    results.mkdir()
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.safe_dump(_config(project, STALE_BLOCK)))
    seen = {}

    class _Generator:
        def __init__(self, *_a, **_k):
            pass

        def generate(self, output, *, watchlist, **_k):
            seen["names"] = {e.name for e in watchlist.entries.values()}
            return str(Path(output) / "report.html")

    monkeypatch.setattr("nanometa_live.core.export.report_generator.ReportGenerator",
                        _Generator)
    monkeypatch.setattr("sys.argv", ["nanometa-report", "-r", str(results),
                                     "-o", str(tmp_path / "out"),
                                     "--config", str(config_file),
                                     "--watchlist", "beta"])
    report_cli.main()
    assert seen["names"] == {"Examplea fictiva", "Bacillus anthracis"}
    assert (path.read_bytes(), os.stat(path).st_mtime_ns) == before


# ---------------------------------------------------------------------------
# Fence
# ---------------------------------------------------------------------------

_PACKAGE = Path(__file__).resolve().parents[1] / "nanometa_live"
#: Receivers of ``load_config`` that are configuration loaders, not a
#: watchlist manager.
_CONFIG_LOADERS = re.compile(r"^(ConfigLoader\(.*\)|config_loader|loader|import_loader)$")


def test_no_module_loads_the_watchlist_from_a_configuration():
    """No module outside ``core/watchlist/`` loads a watchlist manager from a
    configuration: the manager is loaded by the watchlist service, or in a
    process without one by ``ensure_manager_loaded`` from the state file."""
    found = []
    for path in sorted(_PACKAGE.rglob("*.py")):
        rel = path.relative_to(_PACKAGE).as_posix()
        if rel.startswith("core/watchlist/"):
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "load_config"):
                continue
            receiver = ast.unparse(node.func.value)
            if _CONFIG_LOADERS.match(receiver):
                continue
            if receiver == "self" and rel == "core/config/config_loader.py":
                continue
            found.append(f"{rel}:{node.lineno}: {receiver}.load_config(...)")
    assert found == [], "\n".join(found)
