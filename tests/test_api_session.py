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
