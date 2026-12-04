"""Dash's preparation actions run on the stage entry points (plan 4e, Task 6).

Run Preparation, Scan Database, Download Missing, Build Search Index,
Regenerate mappings and the Deploy Offline wizard's steps 1 to 6 call
``MobileLabPreparer.run_stage`` / ``run_all``, take the installation's
preparation lock as ``dash`` and write each stage record as it is produced.
What Dash shows follows the record's level and sentence (F7); the Run
Preparation card names all eight stages (F13); every Cancel of these actions
is refused for a page from another computer (F11); ``nanometa-prepare
deploy`` takes the lock as ``cli`` and prints the records.
"""

import ast
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import preparation_records as records
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, make_record)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, current_holder, preparation_lock, read_records)
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_configuration_dual_rendering import LAN_PEER, _request_from

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "nanometa_live"
LOOPBACK = "127.0.0.1"
PREPARER = "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _config(tmp_path, **extra):
    config = {"data_dir": str(tmp_path / "data"),
              "project_dir": str(tmp_path / "proj"),
              "kraken_db": str(tmp_path / "db")}
    config.update(extra)
    return config


def _paths(config):
    return NanometaPaths.from_config(config)


def _text(component):
    out = []

    def walk(node):
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
        elif node is not None:
            children = getattr(node, "children", None)
            if children is not None:
                walk(children)

    walk(component)
    return " ".join(out)


class FakePreparer:
    """Stands in for MobileLabPreparer: returns the records it is given and
    notes, while each stage runs, who holds the preparation lock."""

    outcomes = {}
    calls = []
    holders = []
    instances = []

    def __init__(self, config, nanometa_home=None, progress_callback=None,
                 watchlist_entries=None):
        self.config = config
        self.watchlist_entries = watchlist_entries
        FakePreparer.instances.append(self)

    @classmethod
    def reset(cls, outcomes=None):
        cls.outcomes = dict(outcomes or {})
        cls.calls = []
        cls.holders = []
        cls.instances = []

    def _record(self, stage):
        level, sentence, details = self.outcomes.get(
            stage, ("done", f"{STAGE_LABELS[stage]}: done.", ()))
        return make_record(stage, level, sentence, details)

    def run_stage(self, stage, *, skip_existing=False, cancelled=lambda: False):
        stage = PrepStage(stage)
        FakePreparer.calls.append((stage.value, skip_existing))
        FakePreparer.holders.append(
            current_holder(_paths(self.config).data_dir))
        return self._record(stage)

    def run_all(self, *, skip_existing=True, cancelled=lambda: False,
                on_record=lambda r: None):
        done = []
        for stage in PrepStage:
            record = self.run_stage(stage, skip_existing=skip_existing)
            on_record(record)
            done.append(record)
            if record.level == "failed" and stage in records.CRITICAL_STAGES:
                break
        return done


@pytest.fixture
def fake():
    FakePreparer.reset()
    with patch(PREPARER, FakePreparer):
        yield FakePreparer


def _prep_app():
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)
    return make_callback_app(register_preparation_callbacks)


def _run_preparation(app):
    return get_callback_fn(app, "prep-result-area.children",
                           input_contains="prep-request")


# --------------------------------------------------------------------------- #
# Run Preparation
# --------------------------------------------------------------------------- #

def test_run_preparation_takes_the_lock_and_writes_records(tmp_path, fake):
    config = _config(tmp_path)
    fake.outcomes = {PrepStage.DOWNLOAD_GENOMES: (
        "warnings", "2 reference genome(s) could not be downloaded.",
        ("Francisella tularensis", "Bacillus anthracis"))}
    run = _run_preparation(_prep_app())
    announced = []
    with patch("nanometa_live.app.tabs.preparation_stage_runs.set_props",
               lambda cid, props: announced.append((cid, props))):
        progress, result, disabled = run(
            lambda _v: None, 1, config, ["skip_existing"], [{"taxid": 263}])

    # Every stage ran while Dash held the installation's lock.
    assert [c[0] for c in fake.calls] == [s.value for s in PrepStage]
    assert set(fake.holders) == {("dash", "Run Preparation")}
    assert all(skip for _stage, skip in fake.calls)
    assert fake.instances[0].watchlist_entries == [{"taxid": 263}]
    # The lock is released and every record was written.
    assert current_holder(_paths(config).data_dir) is None
    stored = read_records(_paths(config).project_state)
    assert set(stored) == {s.value for s in PrepStage}
    assert stored["download_genomes"].level == "warnings"
    # The banner shows the record, amber.
    assert result.color == "warning"
    assert "could not be downloaded" in _text(result)
    assert "Bacillus anthracis" in _text(result)
    assert disabled is False
    # The main process is told the preparation ended.
    assert announced and announced[-1][0] == "preparation-finished"


def test_a_busy_lock_is_stated_not_waited_for(tmp_path, fake):
    config = _config(tmp_path)
    run = _run_preparation(_prep_app())
    with preparation_lock(_paths(config).data_dir, "v2", "Run All"):
        started = time.monotonic()
        _progress, result, _disabled = run(
            lambda _v: None, 1, config, ["skip_existing"], [])
        elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert busy_sentence("v2", "Run All") in _text(result)
    assert fake.instances == [] and fake.calls == []
    assert read_records(_paths(config).project_state) == {}


def test_the_result_banner_renders_the_records():
    from nanometa_live.app.tabs.preparation_stage_runs import build_prep_result

    done = [make_record(s, "done", f"{STAGE_LABELS[s]}: done.")
            for s in PrepStage]
    assert build_prep_result(done).color == "success"

    warned = list(done)
    warned[3] = records.genomes_with_failures(1, 2, ["Yersinia pestis"])
    banner = build_prep_result(warned)
    assert banner.color == "warning"
    assert records.GENOMES_FAILED_SENTENCE.format(failed=1) in _text(banner)
    assert "Yersinia pestis" in _text(banner)
    assert "Preparation complete." not in _text(banner)

    failed = [records.failed(PrepStage.VERIFY_DB,
                             records.NO_DATABASE_SENTENCE)]
    banner = build_prep_result(failed)
    assert banner.color == "danger"
    assert records.NO_DATABASE_SENTENCE in _text(banner)

    # A non-critical failure is never green either.
    later = list(done)
    later[5] = records.failed(PrepStage.CACHE_TAXONOMY, "disk full")
    assert build_prep_result(later).color == "warning"


def test_the_run_preparation_card_names_all_eight_stages():
    from nanometa_live.app.layouts.preparation_layout import (
        build_run_preparation_card)

    text = _text(build_run_preparation_card())
    for label in STAGE_LABELS.values():
        assert label in text, label


# --------------------------------------------------------------------------- #
# Wizard and Regenerate mappings
# --------------------------------------------------------------------------- #

WIZARD_STAGES = {
    1: [("verify_db", False)],
    2: [("build_index", True), ("generate_mappings", True)],
    3: [("download_genomes", True)],
    4: [("build_blast_dbs", True)],
    5: [("cache_taxonomy", False)],
    6: [("readiness_check", False)],
}


def test_the_wizard_steps_use_the_records(tmp_path, fake):
    from nanometa_live.app.tabs import preparation_helpers as helpers
    from nanometa_live.app.tabs import preparation_tab as tab

    config = _config(tmp_path)
    for step, expected in WIZARD_STAGES.items():
        fake.calls = []
        fake.holders = []
        alert = helpers._execute_wizard_step(step, config)
        assert fake.calls == expected, step
        assert set(fake.holders) == {("dash", "Deploy Offline wizard")}, step
        assert alert.color == "success", step
    assert set(read_records(_paths(config).project_state)) == {
        "verify_db", "build_index", "generate_mappings", "download_genomes",
        "build_blast_dbs", "cache_taxonomy", "readiness_check"}

    # A download with failures is not green.
    fake.outcomes = {PrepStage.DOWNLOAD_GENOMES: (
        "warnings", records.GENOMES_FAILED_SENTENCE.format(failed=1),
        ("Yersinia pestis",))}
    alert = helpers._execute_wizard_step(3, config)
    assert alert.color == "warning"
    assert "Yersinia pestis" in _text(alert)

    # Run All: its summary does not claim readiness after a warnings record.
    app = _prep_app()
    run_all = get_callback_fn(app, "wizard-step-state",
                              input_contains="wizard-run-all-request")
    manager = MagicMock()
    manager.get_active_entries.return_value = {263: MagicMock()}
    import dash_bootstrap_components as dbc
    seen = []
    with patch("nanometa_live.core.watchlist.watchlist_manager."
               "get_watchlist_manager", return_value=manager), \
            patch.object(helpers, "_run_export",
                         return_value=dbc.Alert("exported", color="success")), \
            patch.object(tab, "ensure_manager_loaded"):
        state = run_all(lambda v: seen.append(v), 1, None, config,
                        "/tmp", "b.tar.gz", False, "conda")
    summary = _text(seen[-1][0])
    assert "All 8 steps completed" not in summary
    assert state["steps"]["3"] == "warning"
    assert state["steps"]["0"] == "done" and state["steps"]["7"] == "done"

    # A failed database check is a failed step and stops Run All.
    fake.outcomes = {PrepStage.VERIFY_DB: (
        "failed", "Verifying Kraken2 database failed: no database.", ())}
    fake.calls = []
    seen = []
    with patch("nanometa_live.core.watchlist.watchlist_manager."
               "get_watchlist_manager", return_value=manager), \
            patch.object(helpers, "_run_export") as export, \
            patch.object(tab, "ensure_manager_loaded"):
        state = run_all(lambda v: seen.append(v), 1, None, config,
                        "/tmp", "b.tar.gz", False, "conda")
    assert state["steps"]["1"] == "failed"
    assert state["steps"]["2"] == "pending"
    assert not export.called
    assert fake.calls == [("verify_db", False)]


def test_run_all_of_the_wizard_states_a_busy_lock(tmp_path, fake):
    config = _config(tmp_path)
    run_all = get_callback_fn(_prep_app(), "wizard-step-state",
                              input_contains="wizard-run-all-request")
    seen = []
    with preparation_lock(_paths(config).data_dir, "cli", "deploy"):
        state = run_all(lambda v: seen.append(v), 1, None, config,
                        "/tmp", "b.tar.gz", False, "conda")
    assert busy_sentence("cli", "deploy") in _text(seen[-1][0])
    assert set(state["steps"].values()) == {"pending"}
    assert fake.calls == []


def test_regenerate_mappings_uses_the_stage_entry_points(tmp_path, fake):
    from nanometa_live.app.tabs.preparation_helpers import _regenerate_mappings

    config = _config(tmp_path)
    Path(config["kraken_db"]).mkdir()
    (Path(config["kraken_db"]) / "inspect.txt").write_text("# inspect\n")
    snapshot = [{"name": "Francisella tularensis", "taxid": 263}]
    alert = _regenerate_mappings(config, watchlist_entries=snapshot)
    assert fake.calls == [("verify_db", False), ("build_index", False),
                          ("generate_mappings", False)]
    assert set(fake.holders) == {("dash", "Regenerate mappings")}
    assert fake.instances[0].watchlist_entries == snapshot
    assert alert.color == "success"
    assert "Generating taxid mappings: done." in _text(alert)
    assert set(read_records(_paths(config).project_state)) == {
        "verify_db", "build_index", "generate_mappings"}

    # A failed index is red and stops before the mappings.
    fake.reset({PrepStage.BUILD_INDEX: (
        "failed", "Building taxonomy index failed: RuntimeError (see the log).",
        ())})
    alert = _regenerate_mappings(config, watchlist_entries=snapshot)
    assert alert.color == "danger"
    assert [c[0] for c in fake.calls] == ["verify_db", "build_index"]


# --------------------------------------------------------------------------- #
# Advanced cards that are stages
# --------------------------------------------------------------------------- #

def test_download_missing_and_build_search_index_are_the_stages(tmp_path, fake):
    app = _prep_app()
    config = _config(tmp_path)
    download = get_callback_fn(app, "genome-download-complete",
                               input_contains="genome-download-all-request")
    build = get_callback_fn(app, "blast-build-complete",
                            input_contains="blast-build-request")

    fake.outcomes = {PrepStage.DOWNLOAD_GENOMES: (
        "warnings", records.GENOMES_FAILED_SENTENCE.format(failed=1),
        ("Yersinia pestis",))}
    seen = []
    download(lambda v: seen.append(v), 1, config, [{"taxid": 263}])
    assert [c[0] for c in fake.calls] == ["download_genomes", "build_blast_dbs"]
    assert set(fake.holders) == {("dash", "Download Missing")}
    last = seen[-1]
    assert "Complete" not in _text(last[4])
    assert "Yersinia pestis" in _text(last[3])

    fake.reset()
    seen = []
    with patch("shutil.which", return_value="/usr/bin/makeblastdb"):
        build(lambda v: seen.append(v), 1, config, [{"taxid": 263}])
    assert fake.calls == [("build_blast_dbs", False)]
    assert set(fake.holders) == {("dash", "Build Search Index")}
    assert "build_blast_dbs" in read_records(_paths(config).project_state)


def test_scan_database_is_the_index_and_mappings_stages(tmp_path, fake):
    from nanometa_live.app.tabs import preparation_stage_runs as runs

    app = _prep_app()
    config = _config(tmp_path)
    Path(config["kraken_db"]).mkdir()
    scan = get_callback_fn(app, "taxmap-rescan-progress-label",
                           input_contains="taxmap-rescan-request")
    outputs = ({"mappings": {}}, {"type": "NCBI"}, "2026-12-04", 1,
               "Mapped 3 entries", {"display": "none"}, 100, "Completed")
    with patch.object(runs, "scan_outputs", return_value=outputs) as built:
        got = scan(lambda _v: None, 1, config, 0, [{"taxid": 263}])
    assert fake.calls == [("build_index", False), ("generate_mappings", False)]
    assert set(fake.holders) == {("dash", "Scan Database")}
    assert built.called
    assert got[:4] == outputs[:4]

    fake.reset({PrepStage.BUILD_INDEX: (
        "failed", "Building taxonomy index failed: ValueError (see the log).",
        ())})
    with patch.object(runs, "scan_outputs") as built:
        got = scan(lambda _v: None, 1, config, 0, [{"taxid": 263}])
    assert not built.called
    assert got[:4] == (no_update,) * 4
    assert "Building taxonomy index failed" in _text(got[4])


# --------------------------------------------------------------------------- #
# F11: every Cancel refuses a page from another computer
# --------------------------------------------------------------------------- #

CANCELLABLE = ("run_preparation", "run_rescan", "download_missing_genomes",
               "build_missing_blast_dbs", "run_all_wizard_steps",
               "run_wizard_step")


def _spec_of(app, name):
    for spec in app.callback_map.values():
        fn = spec.get("callback")
        fn = getattr(fn, "__wrapped__", fn)
        if getattr(fn, "__name__", None) == name:
            return spec
    raise AssertionError(f"no callback {name}")


def _gate_for(app, store):
    """The one main-process callback that writes ``store``."""
    writers = [spec for key, spec in app.callback_map.items()
               if f"{store}.data" in key and not spec.get("background")]
    assert len(writers) == 1, (store, len(writers))
    return writers[0]


def test_every_preparation_cancel_refuses_a_page_from_another_machine():
    from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE

    app = _prep_app()
    for name in CANCELLABLE:
        cancels = _spec_of(app, name)["background"]["cancel"]
        assert cancels, name
        for cancel in cancels:
            # The cancel reaches the worker manager only through a Store a
            # main-process gate writes, never straight from a button.
            assert cancel["property"] == "data", (name, cancel)
            gate_spec = _gate_for(app, cancel["id"])
            gate = getattr(gate_spec["callback"], "__wrapped__")
            with _request_from(LAN_PEER):
                out = gate(1)
            assert out[-1] is no_update, (name, out)
            assert LOOPBACK_SENTENCE in " ".join(
                _text(o) if not isinstance(o, dict) else str(o.get("message"))
                for o in out[:-1]), (name, out)
            with _request_from(LOOPBACK):
                out = gate(1)
            assert out[-1] == 1, (name, out)
            assert all(o is no_update for o in out[:-1]), (name, out)
            with pytest.raises(PreventUpdate):
                gate(None)


def test_a_crafted_cancel_from_another_machine_ends_no_job(tmp_path):
    """A page can post straight to Dash's cancel route with a job number;
    the manager ends no changing job for a page from another computer."""
    import diskcache

    from nanometa_live.app.utils import background_manager as bm

    manager = bm.ReapingDiskcacheManager(diskcache.Cache(str(tmp_path / "c")))
    job = MagicMock()
    job.__nanometa_job__ = "nanometa_live.app.tabs.preparation_tab.run_preparation"
    with patch("dash.DiskcacheManager.call_job_fn", return_value=4242):
        with _request_from(LOOPBACK):
            pid = manager.call_job_fn("k", job, [], {})
    child = MagicMock(pid=pid)
    with patch.object(bm.multiprocess, "active_children", return_value=[child]), \
            patch.object(bm, "_kill_descendants"):
        with _request_from(LAN_PEER):
            manager.terminate_job(pid)
        assert not child.kill.called
        with _request_from(LOOPBACK):
            manager.terminate_job(pid)
        assert child.kill.called


# --------------------------------------------------------------------------- #
# nanometa-prepare deploy and the readiness stage
# --------------------------------------------------------------------------- #

class _Args:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_the_cli_deploy_takes_the_lock_and_prints_the_records(
        tmp_path, fake, capsys, monkeypatch):
    from nanometa_live.cli import prepare as cli

    monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"data_dir: {tmp_path / 'data'}\n")
    project = tmp_path / "proj"
    fake.outcomes = {PrepStage.READINESS_CHECK: (
        "warnings", "The readiness check found 1 critical problem.",
        ("Readiness: Kraken2 Database (no database configured)",))}
    args = _Args(config=str(cfg), db=None, watchlists=None,
                 home=str(tmp_path / "data"), no_skip=False, output=None,
                 project=str(project))
    with pytest.raises(SystemExit) as exc:
        cli._deploy(args)
    assert exc.value.code == 0
    assert set(fake.holders) == {("cli", "nanometa-prepare deploy")}
    out = capsys.readouterr().out
    assert "The readiness check found 1 critical problem." in out
    assert "Kraken2 Database (no database configured)" in out
    for label in STAGE_LABELS.values():
        assert label in out
    stored = read_records(project / ".nanometa")
    assert set(stored) == {s.value for s in PrepStage}

    # Busy: refused at once with the holder's sentence, exit 1.
    fake.reset()
    with preparation_lock(tmp_path / "data", "dash", "Scan Database"):
        with pytest.raises(SystemExit) as exc:
            cli._deploy(args)
    assert exc.value.code == 1
    assert busy_sentence("dash", "Scan Database") in capsys.readouterr().err
    assert fake.calls == []


def test_the_readiness_stage_keeps_pathless_reasons_and_passes_the_entries(
        tmp_path, caplog):
    from nanometa_live.core.workflow.mobile_lab_preparer import (
        MobileLabPreparer)

    seen = {}

    class Fail:
        def __init__(self, name, message):
            self.name, self.message = name, message

    class Report:
        ready = False
        critical_failures = [Fail("Kraken2 Database", "No database configured"),
                             Fail("Input Directory", "/data/run1 does not exist")]

    class Checker:
        def check_readiness(self, config, home=None, watchlist_entries=None):
            seen["entries"] = watchlist_entries
            return Report()

    entries = [{"taxid": 263, "name": "Francisella tularensis"}]
    preparer = MobileLabPreparer({}, nanometa_home=str(tmp_path),
                                 watchlist_entries=entries)
    with patch("nanometa_live.core.workflow.readiness_checker.ReadinessChecker",
               Checker), caplog.at_level("WARNING"):
        record = preparer.run_stage(PrepStage.READINESS_CHECK)
    assert seen["entries"] == entries
    assert record.details == (
        "Readiness: Kraken2 Database (No database configured)",
        "Readiness: Input Directory")
    assert "/data/run1 does not exist" in caplog.text
    assert not any("/" in d for d in record.details)


# --------------------------------------------------------------------------- #
# No module reaches past the entry points
# --------------------------------------------------------------------------- #

def test_no_module_calls_a_private_stage_method():
    private = {f"_run_{stage.value}" for stage in PrepStage}
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        if path.name == "mobile_lab_preparer.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in private):
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert offenders == []
