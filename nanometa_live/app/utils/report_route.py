"""The Dash server's report route, /reports/<key>.

Which folder a request is served from is decided per request, never held:

- With the HTTP API running (an ``ActiveSession`` is registered), the
  session's results folder, the folder the API's own file route serves.
- Without it (the Werkzeug server: ``--debug`` or
  ``NANOMETA_SERVER=werkzeug``), the folder the requesting tab's Reports
  render resolved from its own configuration. The tab's links carry that
  folder with an HMAC-SHA256 signature under a key made at process start
  (``report_link``); the route uses the folder only when the signature
  verifies, so a client cannot name a folder no tab resolved, and no tab's
  render changes another tab's links.

The file itself is chosen and opened by ``reports_loader.open_report_file``
(fixed keys, inside the folder, a regular file, opened from the folder's own
handle) and streamed under ``REPORT_FILE_HEADERS``. A refusal is a 404 with
a sentence.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import os
import secrets
from typing import Mapping, Optional
from urllib.parse import quote

from nanometa_live.api.session import get_active_session
from nanometa_live.core.utils import reports_loader

logger = logging.getLogger(__name__)

#: The signing key of this process's report links. Made once and never
#: changed: a constant of the process, not a record of any tab.
_LINK_KEY = secrets.token_bytes(32)


def _signature(folder: bytes) -> str:
    return hmac.new(_LINK_KEY, folder, hashlib.sha256).hexdigest()


def report_link(key: str, results_dir: Optional[str]) -> str:
    """The URL of report ``key`` for a tab showing ``results_dir``."""
    url = f"/reports/{quote(key, safe='')}"
    if get_active_session() is not None or not results_dir:
        return url
    folder = os.fsencode(results_dir)
    token = base64.urlsafe_b64encode(folder).decode("ascii")
    return f"{url}?dir={token}&sig={_signature(folder)}"


def folder_for_request(args: Mapping[str, str]) -> Optional[str]:
    """The results folder a request is served from, or None."""
    session = get_active_session()
    if session is not None:
        return session.results_dir() or None
    token, sig = args.get("dir"), args.get("sig")
    if not token or not sig:
        return None
    try:
        folder = base64.urlsafe_b64decode(token.encode("ascii"))
    except (binascii.Error, ValueError, UnicodeEncodeError):
        return None
    if not hmac.compare_digest(_signature(folder), sig):
        return None
    return os.fsdecode(folder)


def register_report_route(server) -> None:
    """Add /reports/<key> to the Dash app's Flask server."""
    from flask import Response, request

    @server.route("/reports/<key>")
    def serve_pipeline_report(key):
        try:
            opened = reports_loader.open_report_file(
                folder_for_request(request.args), key)
        except Exception as exc:
            logger.debug("Opening report %r failed: %s", key, exc)
            opened = None
        if opened is None:
            return Response(reports_loader.report_not_available(key),
                            status=404, mimetype="text/plain",
                            headers={"X-Content-Type-Options": "nosniff"})
        response = Response(opened.chunks(), mimetype=opened.media_type,
                            headers=dict(reports_loader.REPORT_FILE_HEADERS))
        response.call_on_close(opened.close)
        return response
