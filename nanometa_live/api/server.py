"""The outer server: FastAPI serves the API and mounts the Dash app.

The Dash (Flask) app is mounted at "/" through a WSGI adapter, after the API
routes, so ``/api/v1/...`` reaches FastAPI and every other path reaches Dash.
uvicorn runs the combined app. ``--debug`` and ``NANOMETA_SERVER=werkzeug``
select the previous Werkzeug server, which serves Dash alone and no API
(``use_legacy_server``, defined in ``server_choice`` and re-exported here).
"""

import contextlib
import logging
import os
import sys
import threading
from typing import Any, Mapping, Optional

import uvicorn
from a2wsgi import WSGIMiddleware
from uvicorn.config import STARTUP_FAILURE
from fastapi import FastAPI

from nanometa_live import web
from nanometa_live.api.acknowledgements import announce_acknowledgements
from nanometa_live.api.app import create_api
from nanometa_live.api.compression import RemoteGZipMiddleware
from nanometa_live.api.hub import StateHub
from nanometa_live.api.jobs import JobManager
from nanometa_live.api.server_choice import use_legacy_server  # noqa: F401  (re-export)
from nanometa_live.api.config_service import install_config_service
from nanometa_live.api.write_guard import DEFAULT_HOST, DEFAULT_PORT, WriteGuard
from nanometa_live.app.utils.validation_worker import ending_validation
from nanometa_live.core.taxonomy import live_mappings
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.watchlist.service import install_watchlist_service
from nanometa_live.viewmodels.readiness import (
    get_readiness_service, watchlist_change_hook)

logger = logging.getLogger(__name__)

# Seconds uvicorn waits for open connections at shutdown. With uvicorn's
# default (no limit) an open event stream kept the process alive after
# Ctrl-C and the app's SIGINT handler, which stops the pipeline, never ran
# (spike check C6). With 5 s the handler ran.
GRACEFUL_SHUTDOWN_S = 5

# Threads the WSGI adapter uses to run Dash requests (spike measurement).
DEFAULT_WSGI_WORKERS = 32


def _end_work(dash_app, config_service, jobs: JobManager) -> None:
    """Stop what runs, before the hub: a job's last event still reaches it.

    A running cancellable job (a bundle export, a preparation) is cancelled,
    so it ends its child processes and removes what it wrote (waited for at
    most 15 s; others 5 s). Dash's on-demand validation runs in a process of
    its own and is cancelled beside them, within the same 15 s.
    """
    def data_dir():
        return NanometaPaths.from_config(config_service.config()).data_dir

    with ending_validation(dash_app, data_dir):
        jobs.shutdown()


def _database_follower(config_service, hub):
    """A function that makes the configured database's taxid mappings the
    process's, at start and after a configuration change, in a thread of
    its own (a database on a slow mount must not hold the request or the
    start); the hub is woken when they changed, so the verdict and
    config.changed follow (matching_inputs)."""
    def _load() -> None:
        if live_mappings.load_configured_mappings(
                config_service.effective_config()):
            hub.wake()

    def follow() -> None:
        threading.Thread(target=_load, name="nanometa-live-mappings",
                         daemon=True).start()
    return follow


def build_asgi_app(dash_app, backend_manager,
                   config: Optional[Mapping[str, Any]],
                   *, wsgi_workers: int = DEFAULT_WSGI_WORKERS,
                   host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                   source_name: Optional[str] = None) -> FastAPI:
    """The API with the Dash app mounted at "/".

    ``host`` and ``port`` are the address the server binds; the write
    guard's allow-list is the loopback names with that port.
    ``source_name`` is the name of the file ``--config`` read, which the
    Configuration page states as the configuration's source.

    Registers the configuration service (``install_config_service``), the one
    configuration of the process, for the Dash callbacks. The hub reads the
    process's readiness service, as those callbacks do. The lifespan starts
    the hub's thread, the service's probe thread (a daemon) and the announcing
    of acknowledgements, and shuts down the job manager before the hub.

    Registers the watchlist service (``install_watchlist_service``) with the
    raw boot configuration, ``watchlist`` block included: it loads the
    project's watchlist state file (or seeds it from that block) into the
    watchlist manager, and on every watchlist change wakes the hub and
    submits the effective configuration to the readiness service.
    """
    config_service = install_config_service(config, backend=backend_manager,
                                            source_name=source_name)
    readiness = get_readiness_service()
    hub = StateHub(backend_manager, config_service, readiness=readiness)
    # A watchlist change wakes the hub and submits the configuration to the
    # readiness service: the readiness fingerprint includes the switched-on
    # watchlist (plan 4d, ruling F).
    install_watchlist_service(
        config or {},
        on_change=watchlist_change_hook(readiness, config_service, hub.wake))
    # Long actions (start, stop) run as jobs; their events go through the
    # hub's ordered publish path.
    jobs = JobManager(hub)
    # A start or stop, a configuration change and a new readiness result
    # reach the API at once rather than at the hub's next idle tick (up to
    # 10 s later).
    readiness.on_change = hub.wake

    _follow_database = _database_follower(config_service, hub)

    def _config_changed() -> None:
        _follow_database()
        hub.wake()
        # A new configuration is checked when its fingerprint is not
        # fresh in the service; the result wakes the hub through on_change.
        readiness.submit(config_service.effective_config())

    config_service.on_change = _config_changed
    backend_manager.on_transition = hub.wake

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        hub.start()
        _follow_database()
        stop_announcing = announce_acknowledgements(hub)
        readiness.ensure_started()
        try:
            readiness.submit(config_service.effective_config())
        except Exception:
            logger.exception("Submitting the boot configuration for the "
                             "readiness check failed")
        try:
            yield
        finally:
            _end_work(dash_app, config_service, jobs)
            stop_announcing()
            hub.stop()

    api = create_api(backend_manager, config_service, hub, lifespan=lifespan,
                     frontend_dist=web.dist_dir(),
                     write_guard=WriteGuard(host, port), jobs=jobs,
                     readiness=readiness)
    # /api/v1 and /v2 are registered by create_api; mounted last: "/" matches every path the API routes did not.
    api.mount("/", WSGIMiddleware(dash_app.server, workers=wsgi_workers))
    api.add_middleware(RemoteGZipMiddleware)
    return api


def _wsgi_workers_from_env(environ: Mapping[str, str] = os.environ) -> int:
    raw = environ.get("NANOMETA_WSGI_WORKERS")
    if raw is None or raw.strip() == "":
        return DEFAULT_WSGI_WORKERS
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1:
        logger.warning(
            "NANOMETA_WSGI_WORKERS=%r is not a positive integer; using %d",
            raw, DEFAULT_WSGI_WORKERS)
        return DEFAULT_WSGI_WORKERS
    return value


def serve(dash_app, *, host: str, port: int, backend_manager,
          config: Optional[Mapping[str, Any]],
          source_name: Optional[str] = None) -> None:
    """Run the API and the Dash app under uvicorn until interrupted.

    No signal handler is installed here: uvicorn handles SIGINT/SIGTERM,
    shuts down, and then re-raises the signal to the handler that was
    installed before this call (the one that stops the pipeline).
    """
    app = build_asgi_app(dash_app, backend_manager, config,
                         wsgi_workers=_wsgi_workers_from_env(),
                         host=host, port=port, source_name=source_name)
    # The Server is built here, not by uvicorn.run, so that the event stream
    # can ask it whether it is stopping. An open stream never ends by itself:
    # with a browser tab attached a Ctrl-C waited the whole grace period,
    # logged a CancelledError traceback for the cancelled stream, and only
    # then reached the handler that stops the pipeline (5 s or more from the
    # signal to that handler, against 0.3 s to about 1.5 s now; a stream
    # asks once a second). The grace period stays as the backstop for a
    # stream that does not end. Nothing is called from the signal handler:
    # uvicorn sets the flag and the streams read it. STARTUP_FAILURE is the
    # status uvicorn.run exits with when the server never started.
    server = uvicorn.Server(uvicorn.Config(
        app, host=host, port=port, log_level="warning",
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S))
    app.state.should_exit = lambda: bool(server.should_exit)
    try:
        server.run()
    except KeyboardInterrupt:      # as uvicorn.run does
        pass
    if not server.started:
        sys.exit(STARTUP_FAILURE)
