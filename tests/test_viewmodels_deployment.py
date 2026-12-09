"""The Deployment view (plan 4f, Task 6; design decisions 7, 8, 11, 14, 15).

``gather_deployment`` states, once for the ``/v2`` page: the three engines
with their availability and the platform sentence Dash's banner shows, the
image platforms, the export or import that holds the preparation lock, an
import that stopped partway, why an import is refused now, the note for an
export during an analysis, and offline mode. It never raises and names no
path. ``estimate`` is ``estimate_bundle_size`` memoised on its inputs'
folder stamps; ``list_folders`` in bundle mode lists folders and
``.tar.gz``/``.tgz`` files only.
"""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path
from unittest.mock import patch

import pytest
from dash import Dash

from dash_test_utils import get_callback_fn
from nanometa_live.core.workflow import bundle_manager as bm
from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT, IMPORT_WHAT, write_marker)
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.viewmodels import deployment as vd
from nanometa_live.viewmodels import deployment_texts as texts

pytestmark = pytest.mark.unit


@pytest.fixture
def config(tmp_path, monkeypatch):
    data, project = tmp_path / "data", tmp_path / "project"
    data.mkdir()
    project.mkdir()
    monkeypatch.setenv("NXF_PLUGINS_DIR", str(tmp_path / "plugins"))
    vd.clear_estimate_memo()
    yield {"data_dir": str(data), "project_dir": str(project),
           "kraken_db": str(tmp_path / "db"), "offline_mode": False}
    vd.clear_estimate_memo()


def _strings(view) -> str:
    return json.dumps(vd.view_dict(view))


# -- the view ----------------------------------------------------------------

def test_the_view_states_the_engines_and_platforms(config):
    with patch.object(vd.shutil, "which",
                      lambda tool: "/usr/bin/docker" if tool == "docker" else None):
        view = vd.gather_deployment(config=config, status={})
    assert view.state == "ok", view.message
    engines = {e.engine: e for e in view.engines}
    assert list(engines) == ["conda", "docker", "singularity"]
    assert (engines["conda"].available, engines["docker"].available,
            engines["singularity"].available) == (True, True, False)
    assert engines["conda"].pre_warm_applies
    assert not engines["docker"].pre_warm_applies
    assert engines["docker"].target_platform_applies
    assert not engines["conda"].target_platform_applies
    system, machine = platform.system(), platform.machine()
    for engine in ("conda", "docker", "singularity"):
        sentence = texts.platform_sentence(engine, system, machine)
        assert engines[engine].platform_sentence == sentence
        assert sentence.startswith(engines[engine].platform_lead)
    assert engines["singularity"].label.endswith("(apptainer not detected on build host)")
    assert [p.value for p in view.target_platforms] == ["linux/amd64", "linux/arm64"]
    assert view.running is None and view.interrupted is None
    assert view.import_refused is None and view.export_during_run is None
    assert view.offline is False


def test_the_view_names_no_path(config, tmp_path):
    write_marker(Path(config["data_dir"]), "field.tar.gz", "dash")
    with preparation_lock(Path(config["data_dir"]), "v2", EXPORT_WHAT):
        text = _strings(vd.gather_deployment(config=config,
                                             status={"running": True}))
    assert str(tmp_path) not in text
    assert "field.tar.gz" in text


def test_the_view_states_an_interrupted_import(config):
    data = Path(config["data_dir"])
    write_marker(data, "mobile_lab_bundle.tar.gz", "dash")
    view = vd.gather_deployment(config=config, status={})
    assert view.interrupted is not None
    assert view.interrupted.bundle == "mobile_lab_bundle.tar.gz"
    assert view.interrupted.holder == "dash"
    assert view.interrupted.sentence.startswith(
        "An import of mobile_lab_bundle.tar.gz started at ")
    assert view.interrupted.sentence.endswith("import the bundle again.")
    # An import that holds the lock is running, not interrupted.
    with preparation_lock(data, "v2", IMPORT_WHAT):
        held = vd.gather_deployment(config=config, status={})
    assert held.interrupted is None
    assert held.running is not None and held.running.what == IMPORT_WHAT


def test_the_view_states_the_import_refusal_during_a_run(config):
    running = vd.gather_deployment(config=config, status={"running": True})
    assert running.import_refused == texts.IMPORT_DURING_RUN
    assert running.export_during_run == texts.EXPORT_DURING_RUN
    starting = vd.gather_deployment(
        config=config, status={"pipeline_status": "starting"})
    assert starting.import_refused == texts.IMPORT_DURING_START
    assert starting.export_during_run == texts.EXPORT_DURING_RUN
    idle = vd.gather_deployment(config=config, status={"running": False})
    assert idle.import_refused is None and idle.export_during_run is None


def test_running_is_an_export_or_an_import_only(config):
    data = Path(config["data_dir"])
    with preparation_lock(data, "dash", EXPORT_WHAT):
        view = vd.gather_deployment(config=config, status={})
    assert view.running.holder == "dash"
    assert view.running.what == EXPORT_WHAT
    assert "Export bundle" in view.running.sentence
    with preparation_lock(data, "v2", "Run All"):
        assert vd.gather_deployment(config=config, status={}).running is None


def test_offline_mode_is_stated(config):
    view = vd.gather_deployment(config=dict(config, offline_mode=True),
                                status={})
    assert view.offline is True


def test_a_failure_is_the_error_state_naming_its_type(config, tmp_path):
    boom = OSError(f"cannot read {tmp_path}")
    with patch.object(vd, "_engines", side_effect=boom):
        view = vd.gather_deployment(config=config, status={})
    assert view.state == "error"
    assert view.message == "The deployment state could not be read (OSError)."
    assert str(tmp_path) not in _strings(view)


def _flat(parts) -> str:
    """The text of a list of strings and components with string children,
    spaces kept."""
    return "".join(p if isinstance(p, str) else p.children for p in parts)


def test_the_platform_sentence_matches_dash():
    """Dash's banner renders ``platform_sentence``: its lead in bold and the
    rest after it, for every engine and on this machine."""
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_preparation_callbacks(app)
    banner = get_callback_fn(app, "platform-banner-body.children")
    system, machine = platform.system(), platform.machine()
    for engine in ("conda", "docker", "singularity"):
        parts = banner(engine)
        assert parts[0].children == texts.platform_note(engine, system, machine)[0]
        assert _flat(parts) == texts.platform_sentence(engine, system,
                                                       machine)
    # The banner's first render is the conda sentence too.
    from nanometa_live.app.layouts.preparation_layout import (
        _build_platform_banner)
    body = _build_platform_banner().children[1]
    assert _flat(body.children) == texts.platform_sentence(
        "conda", system, machine)


# -- the defaults --------------------------------------------------------------

def test_the_defaults(config, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    defaults = vd.deployment_defaults(config)
    assert defaults.folder == str(home)
    assert defaults.filename == "mobile_lab_bundle.tar.gz"
    assert defaults.kraken_db == config["kraken_db"]
    (home / "Downloads").mkdir()
    assert vd.deployment_defaults(config).folder == str(home / "Downloads")
    assert vd.deployment_defaults({}).kraken_db == ""


# -- the estimate ---------------------------------------------------------------

def _genome(data: Path, taxid: int, size: int = 4096) -> None:
    (data / "genomes").mkdir(exist_ok=True)
    (data / "genomes" / f"{taxid}.fasta").write_bytes(b"A" * size)


def test_the_estimate_is_memoised_and_follows_a_new_genome(config):
    data = Path(config["data_dir"])
    _genome(data, 562)
    with patch.object(bm, "estimate_bundle_size",
                      wraps=bm.estimate_bundle_size) as estimate:
        first = vd.estimate(config, "conda", False)
        again = vd.estimate(config, "conda", False)
        assert estimate.call_count == 1
        assert again == first
        assert first.bytes >= 4096
        assert first.text == texts.ESTIMATE_TEXT.format(
            size=bm.human_size(first.bytes))
        _genome(data, 1280, size=8192)
        os.utime(data / "genomes", ns=(1, 1))   # a new mtime whatever the clock
        grown = vd.estimate(config, "conda", False)
        assert estimate.call_count == 2
        assert grown.bytes == first.bytes + 8192
        # Pre-warm counts for conda only; another engine is its own entry.
        assert vd.estimate(config, "docker", True).bytes == \
            vd.estimate(config, "docker", False).bytes
        assert vd.estimate(config, "conda", True).bytes > grown.bytes


def test_a_new_plugin_folder_entry_changes_the_estimate(config, tmp_path,
                                                        monkeypatch):
    """The Nextflow plugin cache is summed by the estimate and stamped in
    its key: a plugin added there is counted at the next request."""
    plugins = tmp_path / "nxf_plugins"
    plugins.mkdir()
    monkeypatch.setenv("NXF_PLUGINS_DIR", str(plugins))
    first = vd.estimate(config, "conda", False)
    (plugins / "nf-schema-3.0.0").mkdir()
    (plugins / "nf-schema-3.0.0" / "plugin.jar").write_bytes(b"J" * 5000)
    os.utime(plugins, ns=(1, 1))   # a new mtime whatever the clock
    grown = vd.estimate(config, "conda", False)
    assert grown.bytes == first.bytes + 5000


def test_the_estimate_normalises_its_engine(config):
    assert vd.estimate(config, "sideways", False) == \
        vd.estimate(config, "conda", False)


def test_the_estimate_holds_at_most_8_entries(config, tmp_path):
    for i in range(12):
        other = dict(config, data_dir=str(tmp_path / f"d{i}"))
        Path(other["data_dir"]).mkdir()
        vd.estimate(other, "conda", False)
    assert len(vd._estimate_memo) == 8


def test_a_failed_estimate_is_stated_and_not_kept(config):
    with patch.object(bm, "estimate_bundle_size",
                      side_effect=PermissionError("/secret")):
        view = vd.estimate(config, "conda", False)
    assert view.bytes is None
    assert view.text == "The size could not be estimated (PermissionError)."
    assert not vd._estimate_memo


def test_the_estimate_memo_is_reset_by_both_paths(config):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    vd.estimate(config, "conda", False)
    assert vd._estimate_memo
    clear_all_loader_caches()
    assert not vd._estimate_memo
    vd.estimate(config, "conda", False)
    from scripts.perf.instrument import reset_caches
    reset_caches()
    assert not vd._estimate_memo


# -- the bundle browser ----------------------------------------------------------

def test_bundle_mode_lists_only_tar_gz_and_tgz(tmp_path):
    from nanometa_live.viewmodels.configuration_folders import list_folders
    (tmp_path / "sub").mkdir()
    for name in ("a.tar.gz", "b.tgz", "c.tar", "d.zip", "e.TAR.GZ",
                 ".hidden.tar.gz", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "folder.tgz").mkdir()
    listing = list_folders(str(tmp_path), suffixes=texts.BUNDLE_SUFFIXES)
    assert [f.name for f in listing.files] == ["a.tar.gz", "b.tgz", "e.TAR.GZ"]
    assert [f.name for f in listing.folders] == ["folder.tgz", "sub"]
    archive = list_folders(str(tmp_path), suffixes=(".tar.gz", ".tgz",
                                                    ".tar", ".zip"))
    assert [f.name for f in archive.files] == [
        "a.tar.gz", "b.tgz", "c.tar", "d.zip", "e.TAR.GZ"]
    assert list_folders(str(tmp_path)).files == ()


# -- the shared rules of Task 7 -------------------------------------------------

def test_analysis_active_is_one_definition():
    from nanometa_live.viewmodels.preparation_texts import analysis_active
    assert analysis_active({"running": True})
    assert analysis_active({"starting": True})
    assert analysis_active({"pipeline_status": "starting"})
    assert not analysis_active({"pipeline_status": "stopped"})
    assert not analysis_active(None)
    assert texts.export_during_run({"running": True}) == texts.EXPORT_DURING_RUN
    assert texts.export_during_run({}) is None


def test_the_container_prerequisites_are_one_definition(tmp_path):
    """Dash's preflight and the /v2 route ask the same rules (ruling R2)."""
    from nanometa_live.app.tabs import preparation_tab as prep

    remote = {"pipeline_source": "remote:dev"}
    assert texts.container_prerequisite("conda", remote, False) is None
    with patch.object(bm.BundleManager, "_resolve_pipeline_checkout",
                      return_value=None):
        sentence = texts.container_prerequisite("docker", remote, False)
        assert sentence == texts.CHECKOUT_REQUIRED.format(
            what=texts.PULL_IMAGES, source="remote:dev")
        assert texts.container_prerequisite("conda", remote, True) == \
            texts.CHECKOUT_REQUIRED.format(what=texts.PRE_WARM_ENVS,
                                           source="remote:dev")
        alert = prep._container_export_preflight("docker", remote)
        assert _flat(alert.children[1:]) == f"Cannot export: {sentence}"
    with patch.object(bm.BundleManager, "_resolve_pipeline_checkout",
                      return_value=tmp_path), \
            patch.object(bm, "_docker_daemon_ok", return_value=False):
        assert texts.container_prerequisite("docker", remote) == \
            texts.DOCKER_DAEMON_DOWN
        assert texts.container_prerequisite("singularity", remote) is None
    assert texts.pipeline_checkout_hint({"pipeline_source": "local:/x/nf"}) == "/x/nf"
    assert texts.pipeline_checkout_hint(remote) is None


def test_a_bundle_name_is_a_plain_tar_gz_name():
    ok = texts.bundle_name_accepted
    assert ok("field.tar.gz") and ok("a b.tar.gz")
    for name in ("field.tgz", ".tar.gz", ".hidden.tar.gz", "a/b.tar.gz",
                 "a\\b.tar.gz", "x\x00.tar.gz", None, 5):
        assert not ok(name), name


def test_the_verify_and_import_outcomes():
    assert texts.verify_outcome({"success": True, "warnings": []}) == \
        "Safe to import."
    assert texts.verify_outcome({"success": True, "warnings": ["w", "v"]}) == \
        "Importable, with 2 warnings."
    assert texts.verify_outcome({"success": False,
                                 "warnings": ["Bundle file not found."]}) == \
        "Would not import: 1 problem."
    assert texts.import_outcome(False, 3) == "Not imported."
    assert texts.import_outcome(True, 0) == "Imported."
    assert texts.import_outcome(True, 2) == "Imported with 2 items to act on."
    assert texts.export_not_started(1, 4) == \
        "Export not started: 1 critical problem."
    items = texts.import_action_items({"db_hash_mismatch": True},
                                      texts.REGENERATE_IN_V2)
    assert "Preparation page" in items[0] and "below" not in items[0]
    assert "below" in texts.import_action_items({"db_hash_mismatch": True})[0]
