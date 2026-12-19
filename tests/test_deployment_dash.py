"""Dash's and the command line's bundle export and import under plan 4f
(decisions 3, 6, 9 and 14).

- Dash's finalize runs the shared adoption (``adopt_imported_bundle``) and
  renders each of its notes.
- Dash's export, force export and import workers and the command line's
  ``export`` and ``import`` take the installation's preparation lock; a busy
  lock refuses at once with the holder's sentence and no bundle work starts.
- An import is refused while an analysis runs (Dash: the backend status at
  the gate; the command line: a run visible in the results folder of the
  ``--config`` given).
- An existing bundle file is refused unless Replace is ticked (Dash) or
  ``--replace`` is given (the command line).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from dash import Dash, no_update

from dash_test_utils import get_callback_fn
import nanometa_live.app.tabs.preparation_tab as prep
from nanometa_live.app.tabs.preparation_helpers import _alert_text
from nanometa_live.app.tabs.preparation_tab import register_preparation_callbacks
from nanometa_live.cli import prepare as cli
from nanometa_live.core.workflow.bundle_adoption import AdoptionNote
from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT, IMPORT_WHAT)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, preparation_lock)
from nanometa_live.viewmodels.deployment_texts import (
    IMPORT_DURING_RUN, IMPORT_DURING_START, import_refusal)

pytestmark = pytest.mark.callback

BUNDLE_MANAGER = "nanometa_live.core.workflow.bundle_manager.BundleManager"


def _app(backend_manager=None):
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_preparation_callbacks(app, backend_manager)
    return app


def _text(component) -> str:
    return _alert_text(component) if component is not None else ""


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


# -- the shared adoption -------------------------------------------------------

def test_dash_finalize_uses_the_shared_adoption():
    from tests.dash_test_utils import hold_config
    hold_config({})
    finalize = get_callback_fn(_app(), "import-result.children",
                               input_contains="import-bundle-result-store")
    result = {"success": True, "imported_config": {"kraken_db": "/field/db"}}
    notes = [AdoptionNote("The watchlist was adopted.", "info"),
             AdoptionNote("The configuration could not be changed: X.", "danger")]
    with patch.object(prep, "adopt_imported_bundle", return_value=notes) as adopt:
        out, _tab, _held = finalize({"_click": 1, "result": result})
    adopt.assert_called_once()
    assert adopt.call_args.args[0] == result
    assert adopt.call_args.kwargs == {"holder": "dash"}
    text = _text(out)
    assert "The watchlist was adopted." in text
    assert "The configuration could not be changed: X." in text


def test_the_import_refusal_shares_the_delete_reading(tmp_path):
    assert import_refusal({"running": True}, tmp_path) == IMPORT_DURING_RUN
    assert import_refusal(
        {"pipeline_status": "starting"}, tmp_path) == IMPORT_DURING_START
    assert import_refusal({}, tmp_path) is None


# -- the preparation lock ------------------------------------------------------

def _all_pass_readiness():
    checker = MagicMock()
    checker.check_readiness.return_value = SimpleNamespace(
        critical_failures=[], warnings=[])
    return patch("nanometa_live.core.workflow.readiness_checker.ReadinessChecker",
                 return_value=checker)


def test_dash_export_force_export_and_import_take_the_lock(tmp_path, data):
    config = {"data_dir": str(data), "kraken_db": ""}
    app = _app()
    export = get_callback_fn(app, "export-result.children",
                             input_contains="export-bundle-request")
    force = get_callback_fn(app, "export-result.children",
                            input_contains="export-force-request")
    worker = get_callback_fn(app, "import-bundle-result-store.data",
                             input_contains="import-bundle-request")
    bundle = tmp_path / "b.tar.gz"
    bundle.write_bytes(b"x" * 10)
    busy = busy_sentence("v2", EXPORT_WHAT)
    with preparation_lock(data, "v2", EXPORT_WHAT), _all_pass_readiness(), \
            patch.object(prep, "_export_preflight", return_value=None), \
            patch.object(prep, "_container_export_preflight", return_value=None), \
            patch(BUNDLE_MANAGER) as manager:
        out = export(MagicMock(), 1, str(tmp_path), "b2.tar.gz", False, "conda",
                     "linux/amd64", config, [])
        assert busy in _text(out[2])
        out = force(MagicMock(), 1, str(tmp_path), "b2.tar.gz", False, "conda",
                    "linux/amd64", config)
        assert busy in _text(out)
        payload = worker(MagicMock(), 1, str(bundle), str(tmp_path), False, config)
        assert payload["result"]["early_error"] == busy
    assert not manager.called


def test_dash_import_passes_its_holder_and_home(tmp_path, data):
    worker = get_callback_fn(_app(), "import-bundle-result-store.data",
                             input_contains="import-bundle-request")
    bundle = tmp_path / "b.tar.gz"
    bundle.write_bytes(b"x" * 10)
    with patch(BUNDLE_MANAGER) as manager:
        manager.return_value.import_bundle.return_value = {"success": True,
                                                           "warnings": []}
        worker(MagicMock(), 1, str(bundle), str(tmp_path), False,
               {"data_dir": str(data)})
    kwargs = manager.return_value.import_bundle.call_args.kwargs
    assert kwargs["holder"] == "dash"
    assert kwargs["nanometa_home"] == str(data)


def test_dash_import_is_refused_during_a_run(tmp_path):
    backend = MagicMock()
    backend.get_status.return_value = {"running": True}
    gate = get_callback_fn(_app(backend), "import-bundle-request.data",
                           input_contains="import-bundle-btn")
    with patch(BUNDLE_MANAGER) as manager:
        out, request, _disabled = gate(1)
    assert request is no_update
    assert IMPORT_DURING_RUN in _text(out)
    assert not manager.called

    backend.get_status.return_value = {"running": False}
    out, request, disabled = gate(1)
    assert request["clicks"] == 1 and out is no_update and disabled is True


# -- an existing bundle file (decision 6) ---------------------------------------

def test_dash_export_states_an_existing_file_and_replaces_when_ticked(tmp_path, data):
    force = get_callback_fn(_app(), "export-result.children",
                            input_contains="export-force-request")
    existing = tmp_path / "bundle.tar.gz"
    existing.write_bytes(b"old bundle")
    config = {"data_dir": str(data), "kraken_db": ""}
    with patch.object(prep, "_export_preflight", return_value=None), \
            patch.object(prep, "_container_export_preflight", return_value=None):
        out = force(MagicMock(), 1, str(tmp_path), "bundle.tar.gz", False,
                    "conda", None, config, False)
        assert out.color == "danger"
        assert "bundle.tar.gz" in _text(out) and str(tmp_path) in _text(out)
        assert existing.read_bytes() == b"old bundle"

        def written(output, _config, **kwargs):
            assert kwargs["replace"] is True
            Path(output).write_bytes(b"new bundle")
            return SimpleNamespace(path=Path(output), warnings=[])

        with patch(BUNDLE_MANAGER) as manager:
            manager.return_value.export_bundle.side_effect = written
            out = force(MagicMock(), 1, str(tmp_path), "bundle.tar.gz", False,
                        "conda", None, config, True)
    assert out.color == "success"
    assert existing.read_bytes() == b"new bundle"


def test_the_layout_offers_the_replace_checkbox():
    from nanometa_live.app.layouts.preparation_layout import (
        build_export_bundle_card)
    text = str(build_export_bundle_card())
    assert "bundle-export-replace" in text
    assert "Replace the existing file" in text


def test_the_wizard_is_gone():
    """The Deploy Offline wizard was removed (owner, 2026-12-09)."""
    from nanometa_live.app.layouts.deployment_layout import (
        create_deployment_layout)

    text = str(create_deployment_layout())
    assert "deployment-tab-content" in text
    assert "wizard" not in text.lower()

    app = _app()
    for spec in app.callback_map.values():
        assert "wizard-" not in str(spec["output"]), spec["output"]
        assert "wizard-" not in str(spec["inputs"]), spec["inputs"]

    import nanometa_live.app.tabs.preparation_helpers as helpers
    import nanometa_live.app.tabs.preparation_tab as tab
    assert not hasattr(helpers, "_execute_wizard_step")
    assert not hasattr(tab, "_execute_wizard_step")
    with pytest.raises(ImportError):
        from nanometa_live.app.tabs.preparation_helpers import (  # noqa: F401
            _execute_wizard_step)


# -- the command line ----------------------------------------------------------

class _Args(SimpleNamespace):
    pass


def _config_file(tmp_path, **values):
    import yaml
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(values))
    return str(path)


@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    # _use_project sets NANOMETA_PROJECT_DIR; monkeypatch restores it.
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    return tmp_path


def _export_args(tmp_path, data, **extra):
    values = dict(config=_config_file(tmp_path, data_dir=str(data)),
                  output=str(tmp_path / "out.tar.gz"), db=None, pipeline=None,
                  pre_warm=False, no_pre_warm=True, containerization="conda",
                  target_platform=None, home=None, project=None, replace=False)
    values.update(extra)
    return _Args(**values)


def _import_args(tmp_path, data, **extra):
    bundle = tmp_path / "b.tar.gz"
    bundle.write_bytes(b"x")
    values = dict(bundle=str(bundle), db=str(tmp_path), home=str(data),
                  force=False, config=None)
    values.update(extra)
    return _Args(**values)


def test_the_cli_export_and_import_take_the_lock(cli_env, data, capsys):
    tmp_path = cli_env
    with preparation_lock(data, "v2", EXPORT_WHAT), patch(BUNDLE_MANAGER) as manager:
        with pytest.raises(SystemExit) as exc:
            cli._export(_export_args(tmp_path, data))
        assert exc.value.code == 1
        with pytest.raises(SystemExit) as exc:
            cli._import_bundle(_import_args(tmp_path, data))
        assert exc.value.code == 1
    assert not manager.return_value.export_bundle.called
    assert not manager.return_value.import_bundle.called
    assert capsys.readouterr().err.count(busy_sentence("v2", EXPORT_WHAT)) == 2


def test_the_cli_import_holds_the_lock_as_cli(cli_env, data):
    seen = {}

    def importing(*_args, **kwargs):
        from nanometa_live.core.workflow.preparation_state import current_holder
        seen["holder"] = kwargs["holder"]
        seen["held"] = current_holder(data)
        return {"success": True, "warnings": [], "manifest": {}}

    with patch(f"{BUNDLE_MANAGER}.import_bundle", side_effect=importing):
        with pytest.raises(SystemExit) as exc:
            cli._import_bundle(_import_args(cli_env, data))
    assert exc.value.code == 0
    assert seen == {"holder": "cli", "held": ("cli", IMPORT_WHAT)}


def _visible_run(results: Path):
    results.mkdir(parents=True)
    (results / ".nanometa.lock").write_text(json.dumps(
        {"nextflow_pid": os.getpid(), "pid": os.getpid() + 100000}))


def test_the_cli_import_refuses_a_visible_run(cli_env, data, capsys):
    tmp_path = cli_env
    results = tmp_path / "results"
    _visible_run(results)
    config = _config_file(tmp_path, results_dir_override=str(results))
    with patch(f"{BUNDLE_MANAGER}.import_bundle") as importing:
        with pytest.raises(SystemExit) as exc:
            cli._import_bundle(_import_args(tmp_path, data, config=config))
    assert exc.value.code == 1
    assert IMPORT_DURING_RUN in capsys.readouterr().err
    assert not importing.called

    # Without --config nothing is checked.
    with patch(f"{BUNDLE_MANAGER}.import_bundle",
               return_value={"success": True, "warnings": [], "manifest": {}}) as importing:
        with pytest.raises(SystemExit) as exc:
            cli._import_bundle(_import_args(tmp_path, data))
    assert exc.value.code == 0 and importing.called


def test_the_cli_import_refuses_during_an_on_demand_validation(
        cli_env, data, capsys):
    """The lock names a validation of another process, so the command line
    sees it with or without --config."""
    from nanometa_live.core.workflow.validation_lock import validation_lock
    from nanometa_live.viewmodels.deployment_texts import IMPORT_DURING_ON_DEMAND
    with patch(f"{BUNDLE_MANAGER}.import_bundle") as importing:
        with validation_lock(data, holder="dash", organism="A"):
            with pytest.raises(SystemExit) as exc:
                cli._import_bundle(_import_args(cli_env, data))
    assert exc.value.code == 1
    assert IMPORT_DURING_ON_DEMAND in capsys.readouterr().err
    assert not importing.called


def test_the_cli_import_help_says_what_config_checks(capsys):
    with patch("sys.argv", ["nanometa-prepare", "import", "--help"]), \
            pytest.raises(SystemExit):
        cli.main()
    text = " ".join(capsys.readouterr().out.split())
    assert "Without --config no run is checked." in text


def test_the_cli_refuses_an_existing_bundle_and_replaces_on_request(
        cli_env, data, capsys):
    tmp_path = cli_env
    (tmp_path / "out.tar.gz").write_bytes(b"old")
    with pytest.raises(SystemExit) as exc:
        cli._export(_export_args(tmp_path, data))
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "out.tar.gz" in err and "--replace" in err
    assert "Choose another name or replace it." not in err

    def written(output, _config, **kwargs):
        assert kwargs["replace"] is True
        Path(output).write_bytes(b"new")
        return SimpleNamespace(path=Path(output), warnings=[])

    with patch(f"{BUNDLE_MANAGER}.export_bundle", side_effect=written):
        with pytest.raises(SystemExit) as exc:
            cli._export(_export_args(tmp_path, data, replace=True))
    assert exc.value.code == 0
    assert (tmp_path / "out.tar.gz").read_bytes() == b"new"


def test_deploy_refuses_an_existing_bundle_before_preparing(cli_env, data, capsys):
    tmp_path = cli_env
    (tmp_path / "out.tar.gz").write_bytes(b"old")
    args = _Args(config=_config_file(tmp_path, data_dir=str(data)), db=None,
                 watchlists=None, output=str(tmp_path / "out.tar.gz"),
                 no_skip=False, home=None, project=None, replace=False)
    with patch("nanometa_live.core.workflow.mobile_lab_preparer."
               "MobileLabPreparer") as preparer:
        with pytest.raises(SystemExit) as exc:
            cli._deploy(args)
    assert exc.value.code == 1
    assert "--replace" in capsys.readouterr().err
    assert not preparer.return_value.run_all.called
