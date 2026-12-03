"""The configuration service (plan 4b, Task 4): one configuration for the
process, a version that never repeats, and the operations of the
Configuration page.

Replaces ``tests/test_api_session.py`` (the session it tested is removed);
each of its cases has an equivalent here, named in its docstring.
"""

import os
import re
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _backend(running=False, config=None):
    b = MagicMock()
    b.get_status.return_value = {"running": running}
    b.config = config
    return b


def _inputs(tmp_path):
    """An input folder with one FASTQ file and a folder with the Kraken2
    database files, as the Apply's folder checks want them."""
    reads = tmp_path / "reads"
    reads.mkdir(exist_ok=True)
    (reads / "a.fastq").write_text("@r\nACGT\n+\nIIII\n")
    db = tmp_path / "db"
    db.mkdir(exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"x")
    return str(reads), str(db)


def _config(tmp_path, **extra):
    from nanometa_live.core.config.config_loader import default_config
    reads, db = _inputs(tmp_path)
    config = default_config()
    config.update({
        "nanopore_output_directory": reads, "kraken_db": db,
        "sample_handling": "single_sample", "processing_mode": "batch",
        "data_dir": str(tmp_path / "data"), "project_dir": "",
        "analysis_name": "Run A",
    })
    config.update(extra)
    return config


def _service(tmp_path, backend=None, **extra):
    from nanometa_live.api.config_service import ConfigService
    return ConfigService(_config(tmp_path, **extra),
                         backend=backend or _backend())


def _configs_dir(service):
    from nanometa_live.core.utils.paths import NanometaPaths
    return str(NanometaPaths.from_config(service.config()).configs)


def _last_session(service):
    return os.path.join(_configs_dir(service), "last-session.yaml")


# --------------------------------------------------------------------------- #
# The version
# --------------------------------------------------------------------------- #

def test_the_version_moves_only_on_a_change():
    """Equivalent of test_api_session::test_version_moves_only_on_change."""
    from nanometa_live.api.config_service import ConfigService
    s = ConfigService({"main_dir": "/a"}, backend=_backend())
    v = s.version
    s.adopt_launch({"main_dir": "/a"})
    s.adopt_launch(None)
    s.adopt_launch({})
    assert s.version == v
    s.adopt_launch({"main_dir": "/b"})
    boot, n = v.rsplit("-", 1)
    assert s.version == f"{boot}-{int(n) + 1}"


def test_the_version_never_repeats_across_a_restart():
    """The boot id is random per process, so a page that loaded the
    configuration before a restart is stale after it, even when both
    processes made the same number of changes."""
    from nanometa_live.api.config_service import ConfigService
    first = ConfigService({"main_dir": "/a"}, backend=_backend())
    second = ConfigService({"main_dir": "/a"}, backend=_backend())
    seen_first, seen_second = {first.version}, {second.version}
    for n in range(5):
        first.adopt_launch({"main_dir": f"/run{n}"})
        second.adopt_launch({"main_dir": f"/run{n}"})
        seen_first.add(first.version)
        seen_second.add(second.version)
    assert not seen_first & seen_second
    for version in seen_first | seen_second:
        assert re.fullmatch(r"[0-9a-f]{8}-\d+", version)
    assert len(seen_first) == 6


# --------------------------------------------------------------------------- #
# The running-run rule (equivalents of test_api_session)
# --------------------------------------------------------------------------- #

def test_a_running_run_is_the_authority():
    """Equivalent of test_api_session::test_a_running_run_is_the_authority:
    a configuration naming another folder reads the launched one while a run
    is active."""
    from nanometa_live.api.config_service import ConfigService
    s = ConfigService({"main_dir": "/edited-in-a-tab"},
                      backend=_backend(running=True, config={"main_dir": "/launched"}))
    assert s.results_dir() == "/launched"


def test_the_stored_config_applies_when_idle(tmp_path):
    """Equivalent of test_api_session::test_the_stored_config_applies_when_idle."""
    from nanometa_live.api.config_service import ConfigService
    s = ConfigService({"main_dir": "/boot"},
                      backend=_backend(running=False, config={"main_dir": "/launched"}))
    assert s.results_dir() == "/boot"
    s = _service(tmp_path, backend=_backend(running=False,
                                            config={"main_dir": "/launched"}))
    result = s.apply({"results_dir_override": str(tmp_path / "picked")}, s.version)
    assert result.ok
    assert s.results_dir() == str(tmp_path / "picked")


def test_nothing_configured_is_an_empty_string():
    """Equivalent of test_api_session::test_nothing_configured_is_an_empty_string."""
    from nanometa_live.api.config_service import ConfigService
    assert ConfigService({}, backend=_backend()).results_dir() == ""
    assert ConfigService(None).results_dir() == ""


def test_a_mid_run_apply_in_the_runs_folder_is_followed():
    """Equivalent of test_api_session::test_a_mid_run_apply_in_the_runs_folder_is_followed:
    the banner keeps a mid-run change of negative_control_samples or
    min_reads_for_validation, so the API does too; the run's folders still
    come from the launched configuration."""
    from nanometa_live.api.config_service import ConfigService
    launched = {"results_output_directory": "/run", "nanopore_output_directory": "/in",
                "negative_control_samples": []}
    s = ConfigService({"results_output_directory": "/run",
                       "nanopore_output_directory": "/moved",
                       "negative_control_samples": ["barcode01"],
                       "min_reads_for_validation": 3},
                      backend=_backend(running=True, config=launched))
    cfg = s.effective_config()
    assert cfg["negative_control_samples"] == ["barcode01"]
    assert cfg["min_reads_for_validation"] == 3
    assert cfg["nanopore_output_directory"] == "/in"
    assert s.results_dir() == "/run"


def test_a_configuration_on_another_folder_gets_the_launched_config_while_running():
    """Equivalent of
    test_api_session::test_a_session_on_another_folder_gets_the_launched_config_while_running."""
    from nanometa_live.api.config_service import ConfigService
    launched = {"results_output_directory": "/run", "negative_control_samples": []}
    s = ConfigService({"results_output_directory": "/elsewhere",
                       "negative_control_samples": ["barcode01"]},
                      backend=_backend(running=True, config=launched))
    assert s.effective_config() == launched


# --------------------------------------------------------------------------- #
# Apply
# --------------------------------------------------------------------------- #

def test_a_stale_version_is_refused_and_changes_nothing(tmp_path):
    """Review Focus 1: two writes made from the same starting version. The
    second is refused with the current configuration and the stale
    sentence, and changes nothing: no value, no version, no file, no hook."""
    from nanometa_live.api.config_service import STALE_MESSAGE
    s = _service(tmp_path)
    calls = []
    s.on_change = lambda: calls.append(s.version)
    v0 = s.version
    first = s.apply({"update_interval_seconds": "20"}, v0)
    assert first.ok and not first.stale
    assert calls == [first.version]
    before_file = open(_last_session(s)).read()
    for stale in (s.apply({"update_interval_seconds": "40"}, v0),
                  s.reset(v0),
                  s.load_preset("last-session", v0)):
        assert not stale.ok and stale.stale
        assert stale.refusal.message == STALE_MESSAGE
        assert stale.config == s.config()
        assert stale.config["update_interval_seconds"] == 20
        assert stale.version == first.version
    assert s.version == first.version
    assert s.config()["update_interval_seconds"] == 20
    assert calls == [first.version]
    assert open(_last_session(s)).read() == before_file


def test_a_refused_apply_changes_nothing(tmp_path):
    s = _service(tmp_path)
    calls = []
    s.on_change = lambda: calls.append(1)
    v0, before = s.version, s.config()
    result = s.apply({"update_interval_seconds": "abc"}, v0)
    assert not result.ok and not result.stale
    assert set(result.refusal.fields) == {"update_interval_seconds"}
    assert s.version == v0 and s.config() == before and calls == []
    assert not os.path.exists(_last_session(s))


def test_an_unmounted_database_does_not_refuse_an_unrelated_edit(tmp_path):
    """Ruling (folder checks for the API Apply): a folder is checked when
    the Apply edits it. Readiness reports a vanished folder and gates
    Start; it does not stop an Update Interval change."""
    s = _service(tmp_path, kraken_db=str(tmp_path / "unmounted"),
                 nanopore_output_directory=str(tmp_path / "gone"))
    result = s.apply({"update_interval_seconds": "20"}, s.version)
    assert result.ok, result.refusal
    assert s.config()["update_interval_seconds"] == 20


def test_an_edited_database_path_that_does_not_exist_is_refused(tmp_path):
    s = _service(tmp_path)
    missing = str(tmp_path / "unmounted")
    result = s.apply({"kraken_db": missing}, s.version)
    assert not result.ok
    assert result.refusal.fields == {
        "kraken_db": f"Kraken2 database does not exist: {missing}"}
    # A layout edit re-checks the input folder it applies to.
    s2 = _service(tmp_path, nanopore_output_directory=str(tmp_path / "gone"))
    assert not s2.apply({"sample_handling": "per_file"}, s2.version).ok


def test_a_required_folder_left_empty_is_refused_whatever_the_edit(tmp_path):
    from nanometa_live.viewmodels.configuration_apply import REQUIRED_SENTENCES
    s = _service(tmp_path, kraken_db="")
    result = s.apply({"update_interval_seconds": "20"}, s.version)
    assert not result.ok
    assert result.refusal.fields == {"kraken_db": REQUIRED_SENTENCES["kraken_db"]}


def test_dash_apply_still_checks_every_folder(tmp_path):
    """Dash sends every field and calls the parser with its default: an
    unmounted database still refuses Dash's Apply, as before."""
    from nanometa_live.viewmodels.configuration_apply import parse_config_values
    current = _config(tmp_path, kraken_db=str(tmp_path / "unmounted"))
    config, refusal = parse_config_values({"update_interval_seconds": "20"}, current)
    assert config is None and "kraken_db" in refusal.fields


def test_a_mid_run_apply_pins_the_launched_folders(tmp_path):
    """Review Focus 2 (ruling of fix round 1). During a run an Apply that
    changes the input folder, the results folder and the run name: the run
    keeps all its folders, read from the LAUNCHED configuration (not from the
    service's own copy), and they stay the run's afterwards, so the next
    Start continues the run's folder (with its collision dialog) instead of
    moving silently (CLAUDE.md round 5, RT4). Display settings act now."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.viewmodels.configuration_apply import NEXT_RUN_FOLDER
    run = str(tmp_path / "run")
    launched = _config(tmp_path, results_dir_override=run,
                       results_output_directory=run)
    backend = _backend(running=True, config=launched)
    # The service's own copy names other folders: the pin must not come
    # from it.
    s = _service(tmp_path, backend=backend,
                 results_output_directory=str(tmp_path / "copy"),
                 results_dir_override=str(tmp_path / "copy"),
                 negative_control_samples=[])
    new_reads = tmp_path / "new_reads"
    new_reads.mkdir()
    (new_reads / "b.fastq").write_text("@r\nACGT\n+\nIIII\n")
    result = s.apply({"nanopore_output_directory": str(new_reads),
                      "results_dir_override": str(tmp_path / "next"),
                      "analysis_name": "Run B",
                      "negative_control_samples": ["barcode01"]}, s.version)
    assert result.ok, result.refusal
    title, message, level = result.notice
    assert title == "Changes Applied (run in progress)"
    assert "the negative controls and the minimum reads take effect now" in message
    assert "The next Start writes to" not in message
    assert level == "warning"
    held = s.config()
    for key in ("results_output_directory", "results_dir_override",
                "nanopore_output_directory"):
        assert held[key] == launched[key], key
    assert held["analysis_name"] == "Run B"
    assert held["negative_control_samples"] == ["barcode01"]
    running = {"running": True}
    assert s.effective_config(running)["negative_control_samples"] == ["barcode01"]
    assert s.results_dir(running) == run
    backend.get_status.return_value = {"running": False}
    assert s.results_dir() == run
    assert resolve_run_outdir(s.config()) == run
    assert NEXT_RUN_FOLDER


def test_a_mid_run_run_name_change_names_the_next_runs_folder(tmp_path):
    """Start derives the folder from the run name, so a mid-run change of
    the name still moves the next run: the notice says where it will write."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.viewmodels.configuration_apply import NEXT_RUN_FOLDER
    launched = _config(tmp_path)
    launched["results_output_directory"] = resolve_run_outdir(launched)
    s = _service(tmp_path, backend=_backend(running=True, config=launched),
                 results_output_directory=launched["results_output_directory"])
    same = s.apply({"negative_control_samples": ["barcode01"]}, s.version)
    assert "The next Start writes to" not in same.notice[1]
    renamed = s.apply({"analysis_name": "Run B"}, s.version)
    assert renamed.ok
    following = resolve_run_outdir(s.config())
    assert following != launched["results_output_directory"]
    assert renamed.notice[1].endswith(" " + NEXT_RUN_FOLDER.format(folder=following))
    assert s.config()["results_output_directory"] == launched["results_output_directory"]


def test_a_write_without_the_version_it_was_based_on_is_stale(tmp_path):
    """Apply, Reset and Load need the version they were based on: a missing
    or malformed one is answered as stale (the current configuration and the
    stale sentence), changing nothing."""
    from nanometa_live.api.config_service import STALE_MESSAGE
    s = _service(tmp_path)
    s.save_preset("p")
    v0, before = s.version, s.config()
    for result in (s.apply({"update_interval_seconds": "20"}, None),
                   s.apply({"update_interval_seconds": "20"}, 0),
                   s.reset(None),
                   s.load_preset("p", None),
                   s.load_preset("p", ["x"])):
        assert not result.ok and result.stale
        assert result.refusal.message == STALE_MESSAGE
        assert result.config == before and result.version == v0
    assert s.version == v0 and s.config() == before


def test_an_idle_apply_derives_the_results_folder(tmp_path):
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    s = _service(tmp_path)
    result = s.apply({"analysis_name": "Run C"}, s.version)
    assert result.ok
    assert result.notice[0] == "Changes Applied"
    assert s.results_dir() == resolve_run_outdir(s.config())
    assert s.results_dir().endswith("Run_C")


def test_an_unexpected_failure_is_a_refusal_naming_its_type(tmp_path, caplog):
    from nanometa_live.api import config_service
    s = _service(tmp_path)
    v0 = s.version
    with patch.object(config_service, "parse_config_values",
                      side_effect=ValueError("secret /private/path")):
        first = s.apply({"update_interval_seconds": "20"}, v0)
        second = s.apply({"update_interval_seconds": "20"}, v0)
    assert not first.ok and "ValueError" in first.refusal.message
    assert "secret" not in first.refusal.message
    assert second.refusal == first.refusal
    assert s.version == v0
    logged = [r for r in caplog.records if "secret" in r.getMessage()]
    assert len(logged) == 1


# --------------------------------------------------------------------------- #
# Reset
# --------------------------------------------------------------------------- #

def test_c9_reset_keeps_the_viewed_folder_derived(tmp_path):
    """C9: Reset recomputes the derived results folder (Dash emptied it, so
    the Dashboard left the folder), keeps the session identity keys, and
    during a run keeps the run's folder."""
    from nanometa_live.app.tabs.config_tab_helpers import SESSION_IDENTITY_KEYS
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    s = _service(tmp_path, offline_mode=True, gui_port=8123)
    s.apply({"analysis_name": "Run C"}, s.version)
    identity = {k: s.config().get(k) for k in SESSION_IDENTITY_KEYS}
    result = s.reset(s.version)
    assert result.ok
    assert result.notice == ("Configuration Reset",
                             "All settings have been restored to defaults", "info")
    held = s.config()
    assert held["analysis_name"] == "Nanometa Live Analysis"
    assert {k: held.get(k) for k in SESSION_IDENTITY_KEYS} == identity
    assert held["results_output_directory"] == resolve_run_outdir(held) != ""
    assert s.results_dir() == held["results_output_directory"]

    launched = _config(tmp_path, results_output_directory=str(tmp_path / "run"))
    running = _service(tmp_path, backend=_backend(running=True, config=launched))
    assert running.reset(running.version).ok
    assert running.config()["results_output_directory"] == str(tmp_path / "run")
    assert running.results_dir() == str(tmp_path / "run")


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #

def _write_preset(service, name, config):
    from nanometa_live.core.config.config_loader import ConfigLoader
    return ConfigLoader(_configs_dir(service)).save_config(dict(config), f"{name}.yaml")


def test_loading_a_preset_keeps_this_sessions_identity(tmp_path):
    """Review Focus 3 (C5). A preset saved on another machine: its data,
    project and home folders and its offline mode are not taken, offline
    mode is not switched, and every other key is the preset's."""
    from nanometa_live.app.tabs.config_tab_helpers import SESSION_IDENTITY_KEYS
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    s = _service(tmp_path, offline_mode=False)
    identity = {k: s.config().get(k) for k in SESSION_IDENTITY_KEYS}
    (tmp_path / "x").mkdir()
    other = _config(tmp_path / "x", data_dir="/other/machine/data", project_dir="/other/project",
                    nanometa_home="/other/home", genome_cache_dir="/other/genomes",
                    offline_mode=True, gui_port=9001, analysis_name="Field Run",
                    min_reads_for_validation=7, negative_control_samples=["barcode16"],
                    results_output_directory="/other/machine/results/Field_Run")
    _write_preset(s, "field", other)
    v0 = s.version
    with patch("nanometa_live.app.app._init_offline_mode") as init:
        result = s.load_preset("field", v0)
    assert result.ok, result.refusal
    assert result.notice == ("Configuration Loaded",
                             "Successfully loaded configuration: field", "success")
    init.assert_not_called()
    held = s.config()
    assert {k: held.get(k) for k in SESSION_IDENTITY_KEYS} == identity
    assert held["offline_mode"] is False
    skip = set(SESSION_IDENTITY_KEYS) | {"results_output_directory", "timestamp"}
    for key, value in other.items():
        if key not in skip:
            assert held[key] == value, key
    assert held["results_output_directory"] == resolve_run_outdir(held)
    assert not held["results_output_directory"].startswith("/other")
    assert s.version != v0
    # A Load is not persisted (Dash did not persist it).
    assert not os.path.exists(_last_session(s))


def test_an_unknown_preset_is_not_found_and_reads_no_file(tmp_path):
    from nanometa_live.core.config.config_loader import ConfigLoader
    s = _service(tmp_path)
    _write_preset(s, "known", s.config())
    with patch.object(ConfigLoader, "load_config") as load:
        for name in ("unknown", "../known", "known.yaml", "", None, 3):
            result = s.load_preset(name, s.version)
            assert not result.ok and result.not_found, name
            assert result.refusal.message
    load.assert_not_called()
    assert s.delete_preset("unknown").not_found


def test_c6_save_sanitises_and_never_touches_the_live_configuration(tmp_path):
    """C6: the name is sanitised to [A-Za-z0-9 _.-]{1,80} and cannot escape
    the configurations folder; "last-session" and dot-only names are
    refused; Save writes the applied configuration where Load looks and
    changes nothing in the live configuration."""
    s = _service(tmp_path)
    calls = []
    s.on_change = lambda: calls.append(1)
    before, v0 = s.config(), s.version
    folder = _configs_dir(s)
    result = s.save_preset("../../evil/My Run*")
    assert result.ok, result.refusal
    name = result.notice[1].split(": ", 1)[1]
    assert re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}", name)
    assert os.path.dirname(result.saved_path) == folder
    assert os.path.basename(result.saved_path) == f"{name}.yaml"
    assert result.notice[0] == "Configuration Saved"
    assert name in [n for n, _date in s.presets()]
    assert s.config() == before and s.version == v0 and calls == []
    assert sorted(os.listdir(folder)) == [f"{name}.yaml"]
    assert len(s.save_preset("x" * 200).notice[1].split(": ", 1)[1]) == 80
    for refused in ("last-session", "Last-Session", "last-session.yaml",
                    "...", ".", " . "):
        r = s.save_preset(refused)
        assert not r.ok and r.refusal.message, refused
    assert not os.path.exists(_last_session(s))
    assert not s.save_preset(None).ok
    # A saved preset loads back as the applied configuration.
    s.apply({"update_interval_seconds": "45"}, s.version)
    assert s.load_preset(name, s.version).ok
    assert s.config()["update_interval_seconds"] == before["update_interval_seconds"]


def test_presets_are_listed_newest_first_by_name_and_date(tmp_path):
    s = _service(tmp_path)
    assert s.presets() == ()
    s.save_preset("first")
    time.sleep(0.01)
    s.apply({"update_interval_seconds": "20"}, s.version)
    names = [n for n, _d in s.presets()]
    assert names == ["last-session", "first"]
    for _name, date in s.presets():
        assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", date)


def test_deleting_a_preset(tmp_path):
    s = _service(tmp_path)
    s.save_preset("old")
    s.apply({"update_interval_seconds": "20"}, s.version)
    v = s.version
    result = s.delete_preset("old")
    assert result.ok
    assert result.notice == ("Configuration Deleted", "Deleted: old", "info")
    assert [n for n, _d in s.presets()] == ["last-session"]
    refused = s.delete_preset("last-session")
    assert not refused.ok and not refused.not_found
    assert refused.refusal.title == "Cannot Delete"
    assert refused.refusal.message == "The auto-save configuration cannot be deleted."
    assert os.path.exists(_last_session(s))
    assert s.version == v


# --------------------------------------------------------------------------- #
# Offline mode, Open Results, launches
# --------------------------------------------------------------------------- #

def test_offline_calls_init_offline_mode_once(tmp_path):
    s = _service(tmp_path, offline_mode=False, genome_cache_dir=str(tmp_path / "g"))
    with patch("nanometa_live.app.app._init_offline_mode") as init:
        on = s.set_offline(True)
        assert on.ok and on.notice == (
            "Offline mode enabled",
            "Network calls are now disabled; using local caches only.", "info")
        init.assert_called_once_with(True, str(tmp_path / "g"))
        v = s.version
        again = s.set_offline(True)
        assert again.ok and again.notice is None and s.version == v
        init.assert_called_once()
        off = s.set_offline(False)
        assert off.notice[0] == "Offline mode disabled"
        assert init.call_count == 2
    assert s.config()["offline_mode"] is False


def test_each_operation_persists_as_dash_did(tmp_path):
    """last-session.yaml is written by Apply, Reset and the offline switch,
    and by nothing else (Load, Save, Delete, Open Results, a launch)."""
    from nanometa_live.core.config.config_loader import ConfigLoader
    s = _service(tmp_path)
    path = _last_session(s)
    loader = ConfigLoader(os.path.dirname(path))

    def written():
        present = os.path.exists(path)
        if present:
            os.remove(path)
        return present

    assert s.apply({"update_interval_seconds": "20"}, s.version).ok
    assert loader.load_config(path)["update_interval_seconds"] == 20
    assert written()
    assert s.save_preset("kept").ok and not written()
    assert s.load_preset("kept", s.version).ok and not written()
    assert s.delete_preset("kept").ok and not written()
    results = tmp_path / "finished"
    results.mkdir()
    assert s.view_folder(str(results)).ok and not written()
    s.adopt_launch({**s.config(), "analysis_name": "Launched"})
    assert not written()
    assert s.reset(s.version).ok and written()
    with patch("nanometa_live.app.app._init_offline_mode"):
        assert s.set_offline(True).ok
    assert loader.load_config(path)["offline_mode"] is True
    assert written()


def test_view_folder_points_every_reader_at_the_folder(tmp_path):
    s = _service(tmp_path)
    results = tmp_path / "finished"
    results.mkdir()
    result = s.view_folder(str(results))
    assert result.ok
    assert result.notice == ("Viewing results",
                             f"Now displaying results from {results}.", "success")
    held = s.config()
    assert held["results_output_directory"] == held["main_dir"] == str(results)
    assert held["visualization_only"] is True
    assert s.results_dir() == str(results)
    missing = s.view_folder(str(tmp_path / "nowhere"))
    assert not missing.ok
    assert missing.refusal.message == "The selected folder does not exist."


def test_c13_view_folder_is_refused_during_a_run(tmp_path):
    launched = _config(tmp_path, results_output_directory=str(tmp_path / "run"))
    s = _service(tmp_path, backend=_backend(running=True, config=launched))
    results = tmp_path / "finished"
    results.mkdir()
    v, before = s.version, s.config()
    result = s.view_folder(str(results))
    assert not result.ok
    assert result.refusal.message == (
        "Another run's results can be opened once this run has ended.")
    assert s.version == v and s.config() == before


def test_adopt_launch_holds_the_launched_configuration(tmp_path):
    s = _service(tmp_path)
    calls = []
    s.on_change = lambda: calls.append(1)
    launched = {**s.config(), "results_output_directory": str(tmp_path / "run")}
    s.adopt_launch(launched)
    assert s.config() == launched and calls == [1]
    s.adopt_launch(dict(launched))
    assert calls == [1]


# --------------------------------------------------------------------------- #
# Locking and notification
# --------------------------------------------------------------------------- #

def test_on_change_is_called_once_outside_the_lock(tmp_path):
    s = _service(tmp_path)
    held = []
    s.on_change = lambda: held.append(s._lock.locked())
    results = tmp_path / "finished"
    results.mkdir()
    s.apply({"update_interval_seconds": "20"}, s.version)
    assert held == [False]
    s.apply({"update_interval_seconds": "20"}, s.version)     # no change
    s.apply({"update_interval_seconds": "abc"}, s.version)    # refused
    s.apply({"update_interval_seconds": "30"}, "stale-0")     # stale
    s.save_preset("p")
    s.delete_preset("p")
    assert held == [False]
    s.reset(s.version)
    s.view_folder(str(results))
    with patch("nanometa_live.app.app._init_offline_mode"):
        s.set_offline(True)
    s.adopt_launch({**s.config(), "analysis_name": "L"})
    assert held == [False] * 5

    def failing():
        raise RuntimeError("hook")
    fresh = _service(tmp_path)
    fresh.on_change = failing
    assert fresh.apply({"update_interval_seconds": "25"}, fresh.version).ok
    assert fresh.config()["update_interval_seconds"] == 25


def test_concurrent_applies_serialise(tmp_path):
    """Eight writers, each retrying with the version it last read: every
    Apply lands exactly once, one at a time, and each version is used once."""
    from nanometa_live.api import config_service
    real = config_service.parse_config_values
    inside = []
    peak = []
    guard = threading.Lock()

    def slow_parse(values, current, **kwargs):
        with guard:
            inside.append(1)
            peak.append(len(inside))
        time.sleep(0.005)
        try:
            return real(values, current, **kwargs)
        finally:
            with guard:
                inside.pop()

    s = _service(tmp_path)
    v0 = s.version
    accepted = []

    def writer(n):
        while True:
            result = s.apply({"update_interval_seconds": str(10 + n)}, s.version)
            if result.ok:
                accepted.append(result.version)
                return
            assert result.stale

    with patch.object(config_service, "parse_config_values", slow_parse):
        threads = [threading.Thread(target=writer, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
    assert max(peak) == 1
    assert len(accepted) == len(set(accepted)) == 8
    boot = v0.rsplit("-", 1)[0]
    assert sorted(int(v.rsplit("-", 1)[1]) for v in accepted) == list(range(1, 9))
    assert all(v.startswith(boot + "-") for v in accepted)
    assert s.version == f"{boot}-8"
    # Two writers from one starting version: one is stale.
    a = s.apply({"update_interval_seconds": "60"}, s.version)
    b = s.apply({"update_interval_seconds": "61"}, a.version.replace("-9", "-8"))
    assert a.ok and b.stale


def test_reset_after_open_results_keeps_the_viewed_folder(tmp_path):
    """Reset keeps the visualization-only view of a folder Open Results
    chose (main_dir and visualization_only are identity keys)."""
    s = _service(tmp_path)
    results = tmp_path / "finished"
    results.mkdir()
    assert s.view_folder(str(results)).ok
    assert s.reset(s.version).ok
    assert s.results_dir() == str(results)
    assert s.config()["visualization_only"] is True


def test_a_linked_preset_is_not_listed(tmp_path):
    s = _service(tmp_path)
    s.save_preset("real")
    folder = _configs_dir(s)
    os.symlink(os.path.join(folder, "real.yaml"), os.path.join(folder, "linked.yaml"))
    assert [n for n, _d in s.presets()] == ["real"]
    assert s.load_preset("linked", s.version).not_found


# --------------------------------------------------------------------------- #
# Notices of a mid-run Apply (Task 4 re-review, carried into Task 5)
# --------------------------------------------------------------------------- #

def test_a_mid_run_apply_that_edits_a_folder_says_it_was_not_applied(tmp_path):
    """(a) A mid-run Apply that changes a folder the run keeps says so; one
    that sends the run's own folders (Dash sends every field) does not."""
    from nanometa_live.viewmodels.configuration_apply import FOLDERS_NOT_APPLIED
    run = str(tmp_path / "run")
    launched = _config(tmp_path, results_dir_override=run,
                       results_output_directory=run)
    s = _service(tmp_path, backend=_backend(running=True, config=launched),
                 results_dir_override=run, results_output_directory=run)
    same = s.apply({"nanopore_output_directory": launched["nanopore_output_directory"] + "/",
                    "results_dir_override": run,
                    "min_reads_for_validation": "12"}, s.version)
    assert same.ok and FOLDERS_NOT_APPLIED not in same.notice[1]
    other_reads = tmp_path / "other_reads"
    other_reads.mkdir()
    (other_reads / "b.fastq").write_text("@r\nACGT\n+\nIIII\n")
    for edit in ({"results_dir_override": str(tmp_path / "next")},
                 {"nanopore_output_directory": str(other_reads)}):
        result = s.apply(edit, s.version)
        assert result.ok, result.refusal
        assert result.notice[1].endswith(" " + FOLDERS_NOT_APPLIED), edit
    assert FOLDERS_NOT_APPLIED == ("Folder changes were not applied; change "
                                   "them after the run has ended.")
    # A run launched without an override keeps none: setting one is not
    # applied either.
    bare = dict(launched, results_dir_override="")
    u = _service(tmp_path, backend=_backend(running=True, config=bare))
    result = u.apply({"results_dir_override": str(tmp_path / "next")}, u.version)
    assert f" {FOLDERS_NOT_APPLIED}" in result.notice[1]
    assert u.config()["results_dir_override"] == ""
    (tmp_path / "idle").mkdir()
    idle = _service(tmp_path / "idle")
    moved = idle.apply({"results_dir_override": str(tmp_path / "next")},
                       idle.version)
    assert FOLDERS_NOT_APPLIED not in moved.notice[1]


def test_the_next_folder_sentence_compares_normalised_paths(tmp_path):
    """(b) The next-folder sentence compares normalised paths, and is not
    added when the launched configuration names no folder."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    launched = _config(tmp_path)
    following = resolve_run_outdir(launched)
    launched["results_output_directory"] = following + "/"
    s = _service(tmp_path, backend=_backend(running=True, config=launched),
                 results_output_directory=following)
    result = s.apply({"min_reads_for_validation": "12"}, s.version)
    assert "The next Start writes to" not in result.notice[1]
    unnamed = dict(launched)
    unnamed.pop("results_output_directory")
    t = _service(tmp_path, backend=_backend(running=True, config=unnamed))
    result = t.apply({"analysis_name": "Run B"}, t.version)
    assert result.ok and "The next Start writes to" not in result.notice[1]


# --------------------------------------------------------------------------- #
# Final fix wave of plan 4b (final-findings.md)
# --------------------------------------------------------------------------- #

def test_load_after_open_results_takes_the_session_out_of_viewing(tmp_path):
    """S-I1. Open Results, then Load a preset that names an input folder and
    a database: the session leaves visualization-only mode as an Apply of
    the same values would (``_built``), the pages show the preset's derived
    folder, and Start is not refused "Not available in visualization mode"."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.viewmodels.run_control import plan_start
    s = _service(tmp_path)
    old_run = tmp_path / "old_run"
    old_run.mkdir()
    assert s.view_folder(str(old_run)).ok
    (tmp_path / "x").mkdir()
    _write_preset(s, "field", _config(tmp_path / "x", analysis_name="Field Run"))
    result = s.load_preset("field", s.version)
    assert result.ok, result.refusal
    held = s.config()
    assert not held.get("visualization_only")
    assert s.results_dir() == resolve_run_outdir(held) != str(old_run)
    plan = plan_start(config=s.effective_config(), status={}, readiness=None,
                      entries=[], backend=MagicMock())
    assert plan.refusal is None or plan.refusal.code != "visualization_only"


def test_load_of_a_preset_without_inputs_keeps_the_viewed_folder(tmp_path):
    """S-I1, the other branch. A preset that names no input folder or no
    database leaves the session viewing the folder Open Results chose, as
    Reset does."""
    s = _service(tmp_path)
    old_run = tmp_path / "old_run"
    old_run.mkdir()
    assert s.view_folder(str(old_run)).ok
    (tmp_path / "x").mkdir()
    _write_preset(s, "bare", _config(tmp_path / "x", nanopore_output_directory="",
                                     analysis_name="Bare"))
    assert s.load_preset("bare", s.version).ok
    assert s.config()["visualization_only"] is True
    assert s.results_dir() == str(old_run)


def test_a_reader_is_not_blocked_by_an_operation_in_disk_io(tmp_path):
    """S-I2. While an Apply waits in a database check on a hung mount, the
    readers (``version``, ``config()``, ``held()``, ``effective_config()``)
    answer at once, and a second operation waits for the first rather than
    running beside it."""
    from nanometa_live.core.utils import kraken_utils
    s = _service(tmp_path)
    v0 = s.version
    entered, release = threading.Event(), threading.Event()
    real = kraken_utils.check_kraken_db

    def hung(path):
        entered.set()
        release.wait(10)
        return real(path)

    other_db = tmp_path / "db2"
    other_db.mkdir()
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (other_db / name).write_bytes(b"x")
    results = {}
    read = {}

    def readers():
        read["version"] = s.version
        read["config"] = s.config()
        s.held()
        s.effective_config({})

    with patch.object(kraken_utils, "check_kraken_db", hung):
        first = threading.Thread(target=lambda: results.setdefault(
            "a", s.apply({"kraken_db": str(other_db)}, v0)), daemon=True)
        first.start()
        try:
            assert entered.wait(5)
            reader = threading.Thread(target=readers, daemon=True)
            reader.start()
            reader.join(1.0)
            assert not reader.is_alive(), "a reader waited for the operation's disk I/O"
            assert read["version"] == v0
            assert read["config"]["kraken_db"] != str(other_db)
            second = threading.Thread(target=lambda: results.setdefault(
                "b", s.apply({"update_interval_seconds": "20"}, v0)), daemon=True)
            second.start()
            second.join(0.3)
            assert second.is_alive()          # waits for the operation lock
        finally:
            release.set()
        first.join(5)
        second.join(5)
    assert results["a"].ok and s.config()["kraken_db"] == str(other_db)
    assert results["b"].stale            # based on the version before "a"


def test_a_version_moved_during_an_operation_is_stale_at_commit(tmp_path):
    """S-I2. A change that does not take the operation lock (a launch's
    ``adopt_launch``) and lands while an operation computes makes that
    operation stale at its commit, and nothing of it is held."""
    from nanometa_live.api import config_service
    s = _service(tmp_path)
    v0 = s.version
    real = config_service.parse_config_values

    def parse_then_launch(values, current, **kwargs):
        out = real(values, current, **kwargs)
        s.adopt_launch({**current, "analysis_name": "Launched"})
        return out

    answer = {}
    with patch.object(config_service, "parse_config_values", parse_then_launch):
        worker = threading.Thread(target=lambda: answer.setdefault(
            "r", s.apply({"update_interval_seconds": "20"}, v0)), daemon=True)
        worker.start()
        worker.join(5)
    assert not worker.is_alive(), "the launch waited for the operation"
    result = answer["r"]
    assert result.stale and not result.ok
    assert s.config()["analysis_name"] == "Launched"
    assert s.config()["update_interval_seconds"] != 20


def test_the_offline_switch_does_not_make_a_draft_stale(tmp_path):
    """F-I1. A page edits on version v, the header's offline switch moves
    the version, and the page's Apply of v is accepted with its edits; the
    Apply leaves offline mode as the switch set it. The edit version is the
    one a page bases a draft on: the switch does not move it."""
    s = _service(tmp_path, offline_mode=False)
    v, e = s.version, s.edit_version
    assert e == v
    with patch("nanometa_live.app.app._init_offline_mode"):
        assert s.set_offline(True).ok
    assert s.version != v and s.edit_version == e
    result = s.apply({"analysis_name": "Typed", "update_interval_seconds": "20"}, v)
    assert result.ok, result.refusal
    assert s.config()["analysis_name"] == "Typed"
    assert s.config()["offline_mode"] is True
    assert s.edit_version == s.version


def test_a_real_change_after_the_offline_switch_is_still_stale(tmp_path):
    """F-I1. A change made elsewhere between the draft and its Apply is
    refused as before, whether the offline switch moved before or after
    it, and a version from before that change is not accepted either."""
    s = _service(tmp_path, offline_mode=False)
    v = s.version
    with patch("nanometa_live.app.app._init_offline_mode"):
        s.set_offline(True)
        between = s.version
        assert s.apply({"update_interval_seconds": "25"}, s.version).ok
        s.set_offline(False)
    for base in (v, between):
        result = s.apply({"analysis_name": "Typed"}, base)
        assert result.stale, base
    assert s.config()["analysis_name"] == "Run A"
    assert s.reset(v).stale and s.load_preset("p", v).stale
    # A version of another process is stale.
    boot, n = s.version.rsplit("-", 1)
    assert s.apply({"analysis_name": "X"}, f"00000000-{n}").stale
    assert s.apply({"analysis_name": "X"}, f"{boot}-{int(n) + 1}").stale


def test_a_mid_run_database_change_says_it_applies_at_the_next_start(tmp_path):
    """S-m4. During a run the database a download points at is used from
    the next Start, and the notice says so; idle, it says nothing more."""
    from nanometa_live.api.config_service import DATABASE_NEXT_START
    _reads, db = _inputs(tmp_path)
    launched = _config(tmp_path)
    s = _service(tmp_path, backend=_backend(running=True, config=launched))
    result = s.use_database(db)
    assert result.ok, result.refusal
    assert result.notice[1].endswith(" " + DATABASE_NEXT_START)
    (tmp_path / "idle").mkdir()
    idle = _service(tmp_path / "idle")
    _r, idle_db = _inputs(tmp_path / "idle")
    assert DATABASE_NEXT_START not in idle.use_database(idle_db).notice[1]


# --------------------------------------------------------------------------- #
# Plan 4d, Task 4: the configuration holds no watchlist
# --------------------------------------------------------------------------- #

WATCHLIST_BLOCK = {"enabled": True, "builtin": ["clinical_pathogens"],
                   "custom": [{"name": "Examplea fictiva", "taxid": 999991}]}


def _yaml(path):
    import yaml
    with open(path) as handle:
        return yaml.safe_load(handle) or {}


def test_the_configuration_holds_no_watchlist(tmp_path):
    """Decision 7: the service drops the ``watchlist`` key at boot and in
    every operation, a saved preset carries none, and last-session.yaml
    carries none, also when the file held one before."""
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.core.config.config_loader import ConfigLoader
    launched = _config(tmp_path, watchlist=WATCHLIST_BLOCK)
    s = ConfigService(_config(tmp_path, watchlist=WATCHLIST_BLOCK),
                      backend=_backend())
    assert "watchlist" not in s.config()
    assert "watchlist" not in s.effective_config()
    assert "watchlist" not in s.held()[0]

    # A last-session.yaml written before plan 4d holds a block.
    os.makedirs(_configs_dir(s), exist_ok=True)
    ConfigLoader(_configs_dir(s)).save_config(
        {"watchlist": WATCHLIST_BLOCK}, "last-session.yaml")
    result = s.apply({"update_interval_seconds": "20"}, s.version)
    assert result.ok, result.refusal
    assert "watchlist" not in result.config and "watchlist" not in s.config()
    assert "watchlist" not in _yaml(_last_session(s))

    saved = s.save_preset("kept")
    assert saved.ok and "watchlist" not in _yaml(saved.saved_path)

    assert s.reset(s.version).ok
    assert "watchlist" not in s.config()
    assert "watchlist" not in _yaml(_last_session(s))

    _reads, db = _inputs(tmp_path)
    assert s.use_database(db).ok
    assert "watchlist" not in s.config()
    assert "watchlist" not in _yaml(_last_session(s))

    ConfigLoader(_configs_dir(s)).save_config(
        {"watchlist": WATCHLIST_BLOCK}, "last-session.yaml")
    with patch("nanometa_live.app.app._init_offline_mode"):
        assert s.set_offline(True).ok
    assert "watchlist" not in s.config()
    assert "watchlist" not in _yaml(_last_session(s))

    assert s.adopt_import(_config(tmp_path, watchlist=WATCHLIST_BLOCK)).ok
    assert "watchlist" not in s.config()
    s.adopt_launch(launched)
    assert "watchlist" not in s.config()

    running = ConfigService(_config(tmp_path),
                            backend=_backend(running=True, config=launched))
    assert "watchlist" not in running.effective_config()


def test_loading_a_preset_with_a_watchlist_states_it_was_not_loaded(tmp_path):
    """A preset saved before plan 4d carries a watchlist block: it is not
    loaded (the watchlist is kept as it is), and Load's notice says so. A
    preset without one says nothing about the watchlist."""
    from nanometa_live.api.config_service import PRESET_WATCHLIST_IGNORED
    assert PRESET_WATCHLIST_IGNORED == (
        "This configuration's watchlist settings were not loaded; the "
        "watchlist is kept as it is and is changed on the Watchlist page.")
    s = _service(tmp_path)
    _write_preset(s, "old", {**s.config(), "watchlist": WATCHLIST_BLOCK,
                             "analysis_name": "Old"})
    _write_preset(s, "new", {**s.config(), "analysis_name": "New"})
    result = s.load_preset("old", s.version)
    assert result.ok, result.refusal
    assert "watchlist" not in s.config()
    assert result.notice == (
        "Configuration Loaded",
        f"Successfully loaded configuration: old {PRESET_WATCHLIST_IGNORED}",
        "success")
    result = s.load_preset("new", s.version)
    assert result.notice == ("Configuration Loaded",
                             "Successfully loaded configuration: new", "success")


def test_an_import_keeps_the_sessions_project(tmp_path):
    """An imported bundle's configuration names its home as the project, for
    a relaunch with --config <home>/config.yaml (Ruling H). The running
    session keeps its own project, as Load keeps it: its watchlist service,
    mappings, results folder and last-session.yaml stay where they are
    (plan 4d, Task 6 fix round 1)."""
    session = tmp_path / "session-project"
    home = tmp_path / "home"
    s = _service(tmp_path, project_dir=str(session))
    imported = _config(tmp_path, project_dir=str(home), data_dir=str(home),
                       analysis_name="Field")
    assert s.adopt_import(imported).ok
    held = s.config()
    assert held["project_dir"] == str(session)
    assert held["data_dir"] == str(home) and held["analysis_name"] == "Field"
    assert held["results_output_directory"].startswith(str(session / "results"))
    assert imported["project_dir"] == str(home)  # the caller's copy is untouched

    # A session without a project keeps having none.
    bare = _service(tmp_path)
    assert bare.adopt_import(imported).ok
    assert not bare.config().get("project_dir")
