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
from typing import Any, Mapping, Optional

import uvicorn
from a2wsgi import WSGIMiddleware
from fastapi import FastAPI

from nanometa_live.api.app import create_api
from nanometa_live.api.hub import StateHub
from nanometa_live.api.server_choice import use_legacy_server  # noqa: F401  (re-export)
from nanometa_live.api.session import ActiveSession, set_active_session

logger = logging.getLogger(__name__)

# Seconds uvicorn waits for open connections at shutdown. With uvicorn's
# default (no limit) an open event stream kept the process alive after
# Ctrl-C and the app's SIGINT handler, which stops the pipeline, never ran
# (spike check C6). With 5 s the handler ran.
GRACEFUL_SHUTDOWN_S = 5

# Threads the WSGI adapter uses to run Dash requests (spike measurement).
DEFAULT_WSGI_WORKERS = 32


def build_asgi_app(dash_app, backend_manager,
                   config: Optional[Mapping[str, Any]],
                   *, wsgi_workers: int = DEFAULT_WSGI_WORKERS) -> FastAPI:
    """The API with the Dash app mounted at "/".

    Registers the session with ``set_active_session`` so the Dash callbacks
    can write the active configuration to it. The hub's thread is started by
    the lifespan on server startup and stopped on shutdown, not here.
    """
    session = ActiveSession(backend_manager, boot_config=config)
    set_active_session(session)
    hub = StateHub(backend_manager, session)
    # A start or stop and a configuration change reach the API at once
    # rather than at the hub's next idle tick (up to 10 s later).
    session.on_change = hub.wake
    backend_manager.on_transition = hub.wake

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        hub.start()
        try:
            yield
        finally:
            hub.stop()

    api = create_api(backend_manager, session, hub, lifespan=lifespan)
    # Mounted last: "/" matches every path the API routes did not.
    api.mount("/", WSGIMiddleware(dash_app.server, workers=wsgi_workers))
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
          config: Optional[Mapping[str, Any]]) -> None:
    """Run the API and the Dash app under uvicorn until interrupted.

    No signal handler is installed here: uvicorn handles SIGINT/SIGTERM,
    shuts down, and then re-raises the signal to the handler that was
    installed before this call (the one that stops the pipeline).
    """
    app = build_asgi_app(dash_app, backend_manager, config,
                         wsgi_workers=_wsgi_workers_from_env())
    uvicorn.run(app, host=host, port=port, log_level="warning",
                timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S)
