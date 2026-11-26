import pytest
from unittest.mock import MagicMock

pytestmark = pytest.mark.unit


def _backend(running=False, config=None):
    b = MagicMock()
    b.get_status.return_value = {"running": running}
    b.config = config
    return b


def test_version_moves_only_on_change():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend())
    s.set_config({"main_dir": "/a"})
    v = s.version
    s.set_config({"main_dir": "/a"})
    s.set_config(None)
    s.set_config({})
    assert s.version == v
    s.set_config({"main_dir": "/b"})
    assert s.version == v + 1


def test_a_running_run_is_the_authority():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend(running=True, config={"main_dir": "/launched"}))
    s.set_config({"main_dir": "/edited-in-a-tab"})
    assert s.results_dir() == "/launched"


def test_the_stored_config_applies_when_idle():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend(running=False, config={"main_dir": "/launched"}),
                      boot_config={"main_dir": "/boot"})
    assert s.results_dir() == "/boot"
    s.set_config({"results_dir_override": "/picked"})
    assert s.results_dir() == "/picked"


def test_nothing_configured_is_an_empty_string():
    from nanometa_live.api.session import ActiveSession
    assert ActiveSession(_backend()).results_dir() == ""


def test_a_mid_run_apply_in_the_runs_folder_is_followed():
    # The banner keeps a mid-run Apply of negative_control_samples or
    # min_reads_for_validation (hydrate_app_config_from_live_run), so the
    # API must too; the run's folders still come from the launched config.
    from nanometa_live.api.session import ActiveSession
    launched = {"results_output_directory": "/run", "nanopore_output_directory": "/in",
                "negative_control_samples": []}
    s = ActiveSession(_backend(running=True, config=launched))
    s.set_config({"results_output_directory": "/run", "nanopore_output_directory": "/moved",
                  "negative_control_samples": ["barcode01"],
                  "min_reads_for_validation": 3})
    cfg = s.effective_config()
    assert cfg["negative_control_samples"] == ["barcode01"]
    assert cfg["min_reads_for_validation"] == 3
    assert cfg["nanopore_output_directory"] == "/in"
    assert s.results_dir() == "/run"


def test_a_session_on_another_folder_gets_the_launched_config_while_running():
    from nanometa_live.api.session import ActiveSession
    launched = {"results_output_directory": "/run", "negative_control_samples": []}
    s = ActiveSession(_backend(running=True, config=launched))
    s.set_config({"results_output_directory": "/elsewhere",
                  "negative_control_samples": ["barcode01"]})
    assert s.effective_config() == launched


def test_the_derive_results_dir_callback_feeds_a_registered_session():
    from dash import Dash
    from nanometa_live.api.session import ActiveSession, set_active_session
    from nanometa_live.app.callbacks.status import register_status
    from tests.dash_test_utils import get_callback_fn
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_status(app, _backend())
    derive = get_callback_fn(app, "results-dir-path.data")
    session = ActiveSession(_backend())
    set_active_session(session)
    try:
        assert derive({"main_dir": "/picked"}, None) == "/picked"
    finally:
        set_active_session(None)
    assert session.version == 1
    assert session.results_dir() == "/picked"
