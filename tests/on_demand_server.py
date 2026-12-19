"""A server process with the on-demand validation dialog's callbacks, for the
tests of what its end does to a running validation.

``python on_demand_server.py <config.json> <port> <uvicorn|werkzeug>
<full|visualization>``. It is the application's own server code
(``_run_server``), signal handling and background manager around a Dash app
with only the dialog; the validation's ``nextflow`` is the rig's, on PATH.
"""

import json
import os
import sys
from pathlib import Path


def main() -> None:
    config_file, port, server, mode = sys.argv[1:]
    config = json.loads(Path(config_file).read_text())
    os.environ["NANOMETA_DATA_DIR"] = config["data_dir"]
    os.environ["NANOMETA_PROJECT_DIR"] = config["project_dir"]
    if server == "werkzeug":
        os.environ["NANOMETA_SERVER"] = "werkzeug"

    from nanometa_live.app import app as app_module
    from nanometa_live.app.__main__ import _run_server
    from nanometa_live.core.workflow.backend_manager import BackendManager
    from nanometa_live.nanometa_live import handle_exit

    manager = app_module._ensure_background_callback_manager(
        str(Path(config["data_dir"]) / "cache"))
    # After the manager exists, as create_app imports the tabs.
    from dash import Dash, html

    from nanometa_live.app.tabs.on_demand_dialog import (
        register_on_demand_dialog)
    app = Dash(__name__, background_callback_manager=manager,
               suppress_callback_exceptions=True)
    app.layout = html.Div("on-demand validation test")
    register_on_demand_dialog(app)
    backend = BackendManager(config["data_dir"])
    if mode == "full":
        handle_exit(None, backend)
    _run_server(app, host="127.0.0.1", port=int(port), debug=False,
                backend_manager=backend, config=config)


if __name__ == "__main__":
    main()
