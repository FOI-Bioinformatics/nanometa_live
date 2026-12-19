#!/usr/bin/env python3
"""
Entry point for running the app package as a module.

Allows: python -m nanometa_live.app --main_dir /path/to/data
"""

import os
import sys
import argparse
import logging

# Import the main entry point
from nanometa_live.nanometa_live import main as nanometa_main
from nanometa_live import __version__
from nanometa_live.app.app import create_app
from nanometa_live.core.config.config_loader import ConfigLoader
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.utils.logging_utils import setup_logging


def parse_arguments():
    """Parse command-line arguments with support for --main_dir."""
    parser = argparse.ArgumentParser(
        description="Nanometa Live: Real-time metagenomic analysis"
    )

    parser.add_argument(
        "--main_dir",
        "--main-dir",
        dest="main_dir",
        help="Directory containing nanometanf output for visualization only (no pipeline execution)",
    )

    parser.add_argument(
        "--config", help="Path to an existing configuration file to load on startup"
    )

    parser.add_argument(
        "--port",
        type=int,
        default=8050,
        help="Port to run the dashboard on (default: 8050)",
    )

    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help=(
            "Host to bind the server to (default: 127.0.0.1). 0.0.0.0 makes "
            "the dashboard reachable from the network with no authentication; "
            "a warning is printed when a non-loopback host is chosen."
        ),
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Run in debug mode with more verbose output",
    )

    parser.add_argument(
        "--data-dir", help="Directory for shared app data: caches, genomes, "
                           "BLAST/Kraken2 databases (default: ~/.nanometa)"
    )

    parser.add_argument(
        "--project", help="Project directory; per-analysis state is kept in "
                          "<project>/.nanometa/ (default: "
                          "~/nanometa-projects/<analysis name>)"
    )

    parser.add_argument(
        "--version", action="version", version=f"Nanometa Live v{__version__}"
    )

    return parser.parse_args()


logger = logging.getLogger(__name__)


def _build_visualization_config(args, data_dir: str, project_dir: str) -> dict:
    """Build the config for visualization mode, honouring --config.

    This used to be built from scratch inside _run_visualization_mode, which
    silently discarded the entire YAML -- watchlist, kraken_db, thresholds,
    negative-control list. The operator got an unscreened dashboard reading
    NOT SCREENED while believing screening was armed, with nothing on screen
    or in the log to say otherwise.
    """
    config = {}
    if getattr(args, "config", None):
        try:
            config = ConfigLoader(os.path.join(data_dir, "configs")).load_config(
                args.config
            )
            logger.info("Loaded configuration from %s", args.config)
        except Exception as exc:
            # Deliberately fatal, unlike full mode's fall-back-to-defaults.
            # Starting anyway would reproduce the defect this guards against:
            # an app that looks configured and is not. The operator asked for
            # this config; if it cannot be honoured, do not pretend.
            logger.error(
                "Failed to load configuration from %s: %s", args.config, exc
            )
            sys.exit(1)

    # --main_dir is the explicit instruction and overrides whatever results
    # directory the config carries -- a loaded config routinely still points
    # at a previous run, and silently serving that instead would be the same
    # class of misdirection one layer down.
    main_dir = os.path.abspath(args.main_dir)
    config.update({
        "data_dir": data_dir,
        # Per-analysis state (session, watchlist, mappings) lives under
        # <project_dir>/.nanometa/; default to the working directory or
        # --project. See NanometaPaths.
        "project_dir": project_dir,
        "main_dir": main_dir,
        "results_output_directory": main_dir,
        "visualization_only": True,
    })
    return config


def _run_visualization_mode(args) -> None:
    """Serve an existing results directory without running a pipeline.

    Split out of main() so the entry point reads as the two modes it
    actually has, rather than one long branch plus a delegation.
    """
    # Set up minimal logging
    if args.debug:
        logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(levelname)s - %(message)s")
    else:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    # Simple visualization mode - parse existing data and display
    logger.info("Starting Nanometa Live in visualization mode")
    logger.info("Data directory: %s", args.main_dir)
    logger.info("Server: http://localhost:%s", args.port)
    logger.info("No pipeline execution - displaying existing data only")

    # Verify directory exists
    if not os.path.exists(args.main_dir):
        logger.error("Directory not found: %s", args.main_dir)
        sys.exit(1)

    # Create minimal data directory. Precedence is flag > environment >
    # default: this entry point used to only *write* NANOMETA_DATA_DIR, so
    # a run started with the variable set relocated `nanometa-prepare`
    # (which reads it) while the GUI silently stayed on ~/.nanometa.
    from nanometa_live.core.utils.paths import (
        resolve_data_dir, resolve_project_dir, set_data_dir_env,
        set_project_dir_env,
    )

    data_dir = resolve_data_dir(args.data_dir)
    os.makedirs(data_dir, exist_ok=True)

    # Set NANOMETA_DATA_DIR before any singleton (offline cache,
    # background-callback Diskcache) reads the legacy default. The
    # full-mode entry point in nanometa_live.py does the same thing.
    set_data_dir_env(data_dir)

    # --project > environment > the --config file's project_dir when it is
    # the file's own folder (an imported bundle's home) >
    # ~/nanometa-projects/<name>, never the working directory -- see
    # resolve_project_dir for why writing into a checkout is a problem.
    project_dir = resolve_project_dir(
        getattr(args, "project", None),
        config_path=getattr(args, "config", None),
    )
    set_project_dir_env(project_dir)

    config = _build_visualization_config(args, data_dir, project_dir)

    # Initialize backend manager (won't start any processes)
    backend_manager = BackendManager(data_dir)

    # Create app
    serve = resolve_server(args.debug, backend_manager)
    app = create_app(config, data_dir, backend_manager,
                     new_interface_link=new_interface_link_for(serve))

    # Start server
    _run_server(app, host=args.host, port=args.port, debug=args.debug,
                backend_manager=backend_manager, config=config, serve=serve,
                source_name=boot_source_name(getattr(args, "config", None)))


def boot_source_name(config_path) -> "str | None":
    """The name the Configuration page gives a configuration read with
    ``--config``: the file's name; None without one (the defaults)."""
    if not config_path:
        return None
    return os.path.basename(str(config_path).rstrip(os.sep)) or None


def _port_is_free(host: str, port: int) -> None:
    """Bind and close a socket on (host, port); raise OSError if it is taken.

    uvicorn reports a busy port by logging and exiting, so the check is made
    before it starts, and the OSError reaches the same handler that turns
    EADDRINUSE into the port-in-use message on the Werkzeug path.
    """
    import socket

    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        # uvicorn and Werkzeug both set SO_REUSEADDR, so a port held only by
        # TIME_WAIT connections of a previous instance is not reported busy.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))


def resolve_server(debug: bool, backend_manager):
    """The ``serve`` function of the API server, or None for Werkzeug.

    The one place that decides which server runs, including the fallback
    when the API stack cannot be imported (one warning). The header link is
    derived from the result, so Dash never links to a /v2 it does not serve.
    """
    import logging
    import sys

    # server_choice imports nothing heavy, so the Werkzeug fallback works
    # even when the API stack (fastapi, uvicorn, a2wsgi) cannot be imported.
    from nanometa_live.api.server_choice import use_legacy_server

    if backend_manager is None or use_legacy_server(debug):
        return None
    # Only this import is guarded: an ImportError raised later, from
    # inside serve(), is not taken for a missing package.
    try:
        from nanometa_live.api.server import serve
    except ImportError as e:
        # An environment updated by `git pull` without being recreated
        # lacks fastapi/uvicorn/a2wsgi; the analysis must still start.
        missing = e.name or str(e)
        fallback = (
            f"could not import '{missing}', so the API under /api/v1 and "
            f"the event stream are not served; the dashboard runs on the "
            f"Werkzeug server and status follows the polling interval. "
            f"To restore them, install the packages listed in "
            f"requirements.txt or recreate the environment from "
            f"nanometa_live_env.yml."
        )
        logging.warning(fallback)
        print(f"WARNING: {fallback}", file=sys.stderr)
        return None
    return serve


def new_interface_link_for(serve, dist=None) -> bool:
    """The header links to /v2 only when the server that serves it runs."""
    from nanometa_live.web import frontend_built

    return serve is not None and frontend_built(dist)


_RESOLVE = object()


def _install_werkzeug_config_service(config, backend_manager, source_name) -> None:
    """The configuration service of a process served by Werkzeug.

    The Dash callbacks write and read the configuration only through the
    service (plan 4b), so the Werkzeug server, which runs no API, makes one
    too, from the boot configuration and the name of the file ``--config``
    read. Without the hub, a change submits the configuration to the
    readiness service directly, as the API server's hook does.

    The watchlist service is installed beside it from the raw boot
    configuration (``watchlist`` block included), as on the API server;
    with no hub to wake, its ``on_change`` only submits the configuration
    to the readiness service (plan 4d, ruling F).
    """
    from nanometa_live.api.config_service import install_config_service
    from nanometa_live.core.watchlist.service import install_watchlist_service
    from nanometa_live.viewmodels.readiness import (
        get_readiness_service, watchlist_change_hook)

    service = install_config_service(config, backend=backend_manager,
                                     source_name=source_name)
    readiness = get_readiness_service()
    install_watchlist_service(
        config or {}, on_change=watchlist_change_hook(readiness, service))
    service.on_change = lambda: readiness.submit(service.effective_config())


def _run_werkzeug(app, **options) -> None:
    """Serve the Dash app with Werkzeug, and when it stops, cancel a running
    on-demand validation, as the API server's shutdown does."""
    from nanometa_live.app.utils.config_follow import config_service
    from nanometa_live.app.utils.validation_worker import (
        ending_validation, sigterm_as_exit)
    from nanometa_live.core.utils.paths import NanometaPaths

    def data_dir():
        return NanometaPaths.from_config(config_service().config()).data_dir

    try:
        with sigterm_as_exit():
            app.run(threaded=True, **options)
    finally:
        with ending_validation(app, data_dir):
            pass


def _run_server(app, *, host: str, port: int, debug: bool,
                backend_manager=None, config=None,
                serve=_RESOLVE, source_name=None) -> None:
    """Run the server, turning port-in-use into an actionable message.

    By default uvicorn serves the API under /api/v1 and the Dash app
    (``nanometa_live.api.server.serve``). The Werkzeug server, which serves
    the Dash app alone, is used with ``--debug``, with
    ``NANOMETA_SERVER=werkzeug``, when no backend manager is given, or, with
    a warning, when the API stack cannot be imported. ``serve`` is the
    result of ``resolve_server``; when omitted it is resolved here.

    A second GUI instance on the same port used to die with a raw OSError
    traceback (round 3); errno EADDRINUSE now names the port and the fix.
    Other OSErrors propagate unchanged.
    """
    import errno
    import logging
    import sys

    from nanometa_live.app.utils.network_posture import exposure_warning
    from nanometa_live.app.utils.same_origin import set_bind_host

    warning = exposure_warning(host)
    if warning:
        logging.warning(warning)
        print(f"WARNING: {warning}", file=sys.stderr)
    if serve is _RESOLVE:
        serve = resolve_server(debug, backend_manager)
    # The Dash same-origin check accepts the --host name beside the
    # loopback names, on either server (same_origin.py). A stand-in app
    # without a Flask server (tests) has no check to inform.
    server = getattr(app, "server", None)
    if server is not None:
        set_bind_host(server, host)
    try:
        if serve is None:
            logging.info(
                "Serving the Dash app with Werkzeug; the API under /api/v1 "
                "is not served in this mode.")
            _install_werkzeug_config_service(config, backend_manager, source_name)
            _run_werkzeug(app, host=host, port=port, debug=debug)
        else:
            _port_is_free(host, port)
            serve(app, host=host, port=port,
                  backend_manager=backend_manager, config=config,
                  source_name=source_name)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        print(
            f"ERROR: port {port} is already in use -- another Nanometa Live "
            f"(or other server) is listening there.\n"
            f"Either close the other instance, or start this one on a "
            f"different port with --port <number>.",
        )
        raise SystemExit(1)


def main():
    """Main entry point for app module."""
    # Raise the per-process file descriptor soft limit toward the hard
    # limit at startup. See nanometa_live/core/utils/rlimit.py for the
    # rationale -- defaults of 1024-4096 are too low for the GUI's
    # long-running DiskcacheManager + Werkzeug + fingerprint walker
    # combination.
    from nanometa_live.core.utils.rlimit import raise_fd_soft_limit
    _fd_before, _fd_after = raise_fd_soft_limit()
    if _fd_after > _fd_before > 0:
        logger.info(
            "Raised RLIMIT_NOFILE soft limit: %d -> %d",
            _fd_before, _fd_after,
        )

    args = parse_arguments()

    # If --main_dir is provided, run in visualization-only mode
    if args.main_dir:
        _run_visualization_mode(args)
    else:
        # Full mode - use the main nanometa_live entry point
        nanometa_main()


if __name__ == "__main__":
    main()
