"""The FastAPI server that serves the API and mounts the Dash app.

Covers ``nanometa_live.api.server`` and the server choice in
``nanometa_live.app.__main__._run_server``. No test binds a socket on a
non-loopback address.
"""

import errno
import socket
import threading

import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clear_config_service():
    """build_asgi_app registers a module-level session; never leak it."""
    yield
    from nanometa_live.api.config_service import set_config_service
    set_config_service(None)


def _hub_threads():
    return [t for t in threading.enumerate()
            if t.name == "nanometa-state-hub" and t.is_alive()]


def _dash(tmp_path, sample_config):
    from nanometa_live.app.app import create_app
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    return create_app(sample_config, str(tmp_path), backend), backend


def test_api_and_dash_answer_from_one_app(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    dash_app, backend = _dash(tmp_path, sample_config)
    with TestClient(build_asgi_app(dash_app, backend, sample_config)) as client:
        assert client.get("/api/v1/health").status_code == 200
        page = client.get("/")
        assert page.status_code == 200 and "_dash-config" in page.text
        assert client.get("/_dash-layout").status_code == 200
        assert client.get("/api/v1/verdict").status_code == 200


def test_lifespan_starts_and_stops_the_hub(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    dash_app, backend = _dash(tmp_path, sample_config)
    before = len(_hub_threads())
    asgi = build_asgi_app(dash_app, backend, sample_config)
    assert len(_hub_threads()) == before  # not started at construction
    with TestClient(asgi):
        assert len(_hub_threads()) == before + 1
    assert len(_hub_threads()) == before


def test_session_is_registered(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import get_config_service, set_config_service
    dash_app, backend = _dash(tmp_path, sample_config)
    try:
        build_asgi_app(dash_app, backend, sample_config)
        assert get_config_service().results_dir() == sample_config["main_dir"]
    finally:
        set_config_service(None)


@pytest.mark.parametrize("debug,env,expected", [
    (True, {}, True),
    (False, {"NANOMETA_SERVER": "werkzeug"}, True),
    (False, {"NANOMETA_SERVER": "uvicorn"}, False),
    (False, {}, False),
])
def test_use_legacy_server(debug, env, expected):
    from nanometa_live.api.server import use_legacy_server
    assert use_legacy_server(debug, env) is expected


def test_serve_sets_a_shutdown_grace_period(tmp_path, sample_config, test_datasets):
    # Spike check C6: without it an open event stream keeps the process
    # alive after Ctrl-C and the pipeline is never stopped.
    from nanometa_live.api import server
    from nanometa_live.api.config_service import set_config_service
    dash_app, backend = _dash(tmp_path, sample_config)
    servers = []

    class FakeServer:
        def __init__(self, config):
            self.config, self.should_exit, self.started = config, False, False
            servers.append(self)

        def run(self):
            self.started = True

    try:
        with patch.object(server.uvicorn, "Server", FakeServer), \
                patch.object(server.uvicorn, "run",
                             side_effect=AssertionError("serve() builds its own Server")):
            server.serve(dash_app, host="127.0.0.1", port=8050,
                         backend_manager=backend, config=sample_config)
    finally:
        set_config_service(None)
    (fake,) = servers
    assert fake.started
    assert fake.config.timeout_graceful_shutdown == 5
    assert (fake.config.host, fake.config.port) == ("127.0.0.1", 8050)
    # The event stream asks the app whether the server is stopping, so that
    # it can end at once instead of holding the shutdown for the grace period.
    should_exit = fake.config.app.state.should_exit
    assert should_exit() is False
    fake.should_exit = True
    assert should_exit() is True


def test_a_server_that_never_started_exits_with_an_error(tmp_path, sample_config,
                                                         test_datasets):
    from nanometa_live.api import server
    from nanometa_live.api.config_service import set_config_service
    dash_app, backend = _dash(tmp_path, sample_config)

    class NeverStarts:
        def __init__(self, config):
            self.should_exit, self.started = False, False

        def run(self):
            pass

    try:
        with patch.object(server.uvicorn, "Server", NeverStarts), \
                patch.object(server.uvicorn, "run",
                             side_effect=AssertionError("serve() builds its own Server")), \
                pytest.raises(SystemExit) as exc:
            server.serve(dash_app, host="127.0.0.1", port=8050,
                         backend_manager=backend, config=sample_config)
    finally:
        set_config_service(None)
    assert exc.value.code not in (0, None)


def test_fallback_runs_the_old_server(monkeypatch):
    from nanometa_live.app import __main__ as entry
    monkeypatch.setenv("NANOMETA_SERVER", "werkzeug")
    app = MagicMock()
    with patch("nanometa_live.api.server.serve") as serve:
        entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    app.run.assert_called_once()
    serve.assert_not_called()


def test_default_runs_the_new_server(monkeypatch):
    from nanometa_live.app import __main__ as entry
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    app = MagicMock()
    with patch("nanometa_live.api.server.serve") as serve, \
         patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    serve.assert_called_once()
    app.run.assert_not_called()


def test_exposure_warning_is_printed_on_the_new_server_path(monkeypatch, capsys):
    from nanometa_live.app import __main__ as entry
    from nanometa_live.app.utils.network_posture import exposure_warning
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    seen_before_serve = []

    def fake_serve(*args, **kwargs):
        seen_before_serve.append(capsys.readouterr().err)

    with patch("nanometa_live.api.server.serve", side_effect=fake_serve), \
         patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(MagicMock(), host="0.0.0.0", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    assert len(seen_before_serve) == 1
    assert exposure_warning("0.0.0.0") in seen_before_serve[0]


def test_port_is_free_raises_when_the_port_is_taken():
    from nanometa_live.app import __main__ as entry
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        with pytest.raises(OSError) as excinfo:
            entry._port_is_free("127.0.0.1", port)
    assert excinfo.value.errno == errno.EADDRINUSE


def test_busy_port_on_the_new_server_path_gives_the_port_message(monkeypatch, capsys):
    from nanometa_live.app import __main__ as entry
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    busy = OSError(errno.EADDRINUSE, "Address already in use")
    with patch("nanometa_live.api.server.serve") as serve, \
         patch.object(entry, "_port_is_free", side_effect=busy):
        with pytest.raises(SystemExit):
            entry._run_server(MagicMock(), host="127.0.0.1", port=8050,
                              debug=False, backend_manager=MagicMock(), config={})
    serve.assert_not_called()
    assert "port 8050 is already in use" in capsys.readouterr().out


def test_old_server_works_when_the_new_stack_cannot_be_imported(monkeypatch):
    import sys
    from nanometa_live.app import __main__ as entry
    monkeypatch.setenv("NANOMETA_SERVER", "werkzeug")
    # A None entry makes `import nanometa_live.api.server` raise ImportError.
    monkeypatch.setitem(sys.modules, "nanometa_live.api.server", None)
    with pytest.raises(ImportError):
        import nanometa_live.api.server  # noqa: F401
    app = MagicMock()
    entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                      backend_manager=MagicMock(), config={})
    app.run.assert_called_once()


def test_default_start_falls_back_when_a_new_dependency_is_missing(monkeypatch, capsys):
    # A field machine updated by `git pull` without recreating its
    # environment lacks uvicorn/fastapi/a2wsgi; the analysis must still start.
    import sys
    from nanometa_live.app import __main__ as entry
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    monkeypatch.delitem(sys.modules, "nanometa_live.api.server", raising=False)
    app = MagicMock()
    with patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    app.run.assert_called_once()
    assert app.run.call_args.kwargs["host"] == "127.0.0.1"
    assert app.run.call_args.kwargs["port"] == 8050
    err = capsys.readouterr().err
    assert "uvicorn" in err
    assert "requirements" in err


# Run in a fresh interpreter: blocking packages and re-importing app modules
# inside the test process would leave rebound module objects behind.
_WITHOUT_API_STACK = r'''
import importlib.abc
import sys

BLOCKED = {"pydantic", "fastapi", "uvicorn", "a2wsgi"}


class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


sys.meta_path.insert(0, Block())

import nanometa_live.app.callbacks.status  # noqa: E402,F401
import nanometa_live.app.tabs.dashboard_tab  # noqa: E402,F401
from unittest.mock import MagicMock, patch  # noqa: E402
from nanometa_live.app import __main__ as entry  # noqa: E402

app = MagicMock()
with patch.object(entry, "_port_is_free", return_value=None):
    entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                      backend_manager=MagicMock(), config={})
assert app.run.call_count == 1, app.run.call_args_list
assert not [m for m in sys.modules if m.split(".")[0] in BLOCKED]
print("FELL_BACK")
'''


def test_without_pydantic_and_the_api_stack_the_dash_modules_import_and_start_falls_back(
        tmp_path):
    # pydantic was not a requirement before the API; an environment updated
    # without being recreated may lack it as well as fastapi, uvicorn and
    # a2wsgi. The Dash modules must import and the default start must fall
    # back to the Werkzeug server.
    import os
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "NANOMETA_SERVER"}
    env["PYTHONPATH"] = str(root)
    env["HOME"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, "-c", _WITHOUT_API_STACK], cwd=str(tmp_path),
        env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert "FELL_BACK" in proc.stdout
    assert "could not import" in proc.stderr


def test_the_composition_wires_the_hub_wake(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import get_config_service, set_config_service
    dash_app, backend = _dash(tmp_path, sample_config)
    try:
        asgi = build_asgi_app(dash_app, backend, sample_config)
        hub = asgi.state.hub
        assert backend.on_transition == hub.wake
        # A configuration change wakes the hub and submits the new
        # configuration to the readiness service (asserted below).
        with patch.object(hub, "wake") as wake:
            get_config_service().on_change()
        wake.assert_called_once()
    finally:
        set_config_service(None)


def test_the_composition_shares_the_process_readiness_service(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import get_config_service, set_config_service
    from nanometa_live.viewmodels.readiness import get_readiness_service
    dash_app, backend = _dash(tmp_path, sample_config)
    service = get_readiness_service()   # fresh per test (conftest)
    try:
        asgi = build_asgi_app(dash_app, backend, sample_config)
        hub = asgi.state.hub
        assert hub._readiness_service is service
        assert service.on_change == hub.wake
        with patch.object(service, "submit") as submit:
            get_config_service().adopt_launch(
                {**sample_config, "kraken_db": "/elsewhere"})
        submit.assert_called_once()
        assert submit.call_args.args[0]["kraken_db"] == "/elsewhere"
    finally:
        set_config_service(None)


def test_a_watchlist_change_wakes_the_hub_and_resubmits_readiness(
        tmp_path, sample_config, test_datasets):
    # The readiness fingerprint includes the switched-on watchlist, so a
    # watchlist change submits the configuration again (plan 4d, ruling F).
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.core.watchlist.service import get_watchlist_service
    from nanometa_live.viewmodels.readiness import get_readiness_service
    from nanometa_live.api.hub import StateHub
    dash_app, backend = _dash(tmp_path, sample_config)
    service = get_readiness_service()
    try:
        # The hook holds the hub's wake from composition time.
        with patch.object(StateHub, "wake") as wake:
            build_asgi_app(dash_app, backend, sample_config)
            with patch.object(service, "submit") as submit:
                get_watchlist_service().on_change()
        wake.assert_called_once()
        submit.assert_called_once()
        assert submit.call_args.args[0]["main_dir"] == sample_config["main_dir"]
    finally:
        set_config_service(None)


def test_lifespan_starts_the_probes_and_submits_the_boot_config(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.viewmodels.readiness import get_readiness_service
    dash_app, backend = _dash(tmp_path, sample_config)
    service = get_readiness_service()
    asgi = build_asgi_app(dash_app, backend, sample_config)
    assert service._thread is None      # not started at construction
    with patch.object(service, "submit",
                      wraps=service.submit) as submit, TestClient(asgi):
        assert service._thread is not None and service._thread.daemon
        assert submit.call_args.args[0]["main_dir"] == sample_config["main_dir"]


# The header link and the server follow one decision (resolve_server).

def test_the_link_follows_the_resolved_server(monkeypatch, tmp_path):
    import sys
    from nanometa_live.app import __main__ as entry
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    bm = MagicMock()
    assert entry.new_interface_link_for(
        entry.resolve_server(False, bm), dist=tmp_path)
    assert not entry.new_interface_link_for(
        entry.resolve_server(False, bm), dist=tmp_path / "none")
    assert not entry.new_interface_link_for(
        entry.resolve_server(True, bm), dist=tmp_path)
    assert not entry.new_interface_link_for(
        entry.resolve_server(False, None), dist=tmp_path)
    monkeypatch.setenv("NANOMETA_SERVER", "werkzeug")
    assert entry.resolve_server(False, bm) is None
    monkeypatch.delenv("NANOMETA_SERVER")
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    monkeypatch.delitem(sys.modules, "nanometa_live.api.server", raising=False)
    serve = entry.resolve_server(False, bm)
    assert serve is None and not entry.new_interface_link_for(
        serve, dist=tmp_path)


def test_the_fallback_warning_is_printed_once(monkeypatch, capsys):
    import sys
    from nanometa_live.app import __main__ as entry
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    monkeypatch.delitem(sys.modules, "nanometa_live.api.server", raising=False)
    bm = MagicMock()
    serve = entry.resolve_server(False, bm)
    app = MagicMock()
    entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                      backend_manager=bm, config={}, serve=serve)
    app.run.assert_called_once()
    assert capsys.readouterr().err.count("could not import") == 1
