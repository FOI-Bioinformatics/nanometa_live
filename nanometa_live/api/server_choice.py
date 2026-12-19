"""Which server to run, decided without importing the API stack.

Kept apart from ``nanometa_live.api.server`` so that the Werkzeug fallback
(``--debug`` or ``NANOMETA_SERVER=werkzeug``) still works when fastapi,
uvicorn or a2wsgi cannot be imported.
"""

import os
from typing import Mapping


def use_legacy_server(debug: bool,
                      environ: Mapping[str, str] = os.environ) -> bool:
    """True when the Werkzeug server (Dash only, no API) is to be used."""
    return bool(debug) or environ.get("NANOMETA_SERVER") == "werkzeug"
