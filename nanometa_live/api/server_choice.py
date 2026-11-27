"""Which server to run, decided without importing the API stack.

Kept apart from ``nanometa_live.api.server`` so that the Werkzeug fallback
(``--debug`` or ``NANOMETA_SERVER=werkzeug``) still works when fastapi,
uvicorn or a2wsgi cannot be imported.
"""

import importlib.util
import os
from pathlib import Path
from typing import Any, Mapping, Optional

# Packages the API server imports; find_spec locates them without importing.
_API_STACK = ("fastapi", "uvicorn", "a2wsgi", "pydantic")


def use_legacy_server(debug: bool,
                      environ: Mapping[str, str] = os.environ) -> bool:
    """True when the Werkzeug server (Dash only, no API) is to be used."""
    return bool(debug) or environ.get("NANOMETA_SERVER") == "werkzeug"


def new_interface_offered(debug: bool, backend_manager: Any, *,
                          dist: Optional[Path] = None,
                          environ: Mapping[str, str] = os.environ) -> bool:
    """True when the Dash header should link to /v2.

    The link is offered when the build is present and the server that
    mounts it will run: not the Werkzeug choice, a backend manager is given
    (``_run_server`` serves the API only then) and the API stack is
    installed. The layout is built before ``_run_server`` runs, so the
    decision repeats its conditions without importing the stack.
    """
    from nanometa_live.web import frontend_built

    if (backend_manager is None or use_legacy_server(debug, environ)
            or not frontend_built(dist)):
        return False
    return all(importlib.util.find_spec(m) is not None for m in _API_STACK)
