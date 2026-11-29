"""The Dash server's report route, /reports/<key>.

A request is served from the folder its link names, never from a folder held
by the server: the Reports tab's render writes into each link the results
folder it resolved from its own configuration, with an HMAC-SHA256 signature
under a key made at process start (``report_link``). The route uses the
folder only when the signature verifies (``hmac.compare_digest``), so a
client cannot name a folder no tab resolved, and one tab's render, or the
API session's folder, never changes another tab's links. Nothing is stored
per render. The API's own file route, /api/v1/reports/files/{key}, serves
the session snapshot's folder; this route does not read the session.

The file itself is chosen and opened by ``reports_loader.open_report_file``
(fixed keys, inside the folder, a regular file, opened from the folder's own
handle) and streamed under ``REPORT_FILE_HEADERS``. A refusal is a 404 with
a sentence; a link whose signature does not verify (altered, or made by an
earlier run of the server, whose key is gone) says to open the report again
from the Reports tab (``STALE_LINK``).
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

from nanometa_live.core.utils import reports_loader

logger = logging.getLogger(__name__)

#: The 404 sentence of a link whose folder signature does not verify.
STALE_LINK = ("This report link was not made by this session of Nanometa Live "
              "(the application may have been restarted). Open the report "
              "again from the Reports tab.")

#: The longest ``dir`` a link may carry: the base64 of a 4,096-byte path,
#: with room to spare.
_MAX_TOKEN = 8192

#: The signing key of this process's report links. Made once and never
#: changed: a constant of the process, not a record of any tab.
_LINK_KEY = secrets.token_bytes(32)


def _signature(folder: bytes) -> str:
    return hmac.new(_LINK_KEY, folder, hashlib.sha256).hexdigest()


def report_link(key: str, results_dir: Optional[str]) -> str:
    """The URL of report ``key`` for a tab showing ``results_dir``."""
    url = f"/reports/{quote(key, safe='')}"
    if not results_dir:
        return url
    folder = os.fsencode(results_dir)
    token = base64.urlsafe_b64encode(folder).decode("ascii")
    return f"{url}?dir={token}&sig={_signature(folder)}"


def folder_for_request(args: Mapping[str, str]) -> Optional[str]:
    """The folder the request's link names, when its signature verifies;
    otherwise None."""
    token, sig = args.get("dir"), args.get("sig")
    if not token or not sig or len(token) > _MAX_TOKEN:
        return None
    if not (token.isascii() and sig.isascii()):
        return None
    try:
        folder = base64.urlsafe_b64decode(token.encode("ascii"))
    except (binascii.Error, ValueError):
        return None
    if not hmac.compare_digest(_signature(folder).encode("ascii"),
                               sig.encode("ascii")):
        return None
    return os.fsdecode(folder)


def register_report_route(server) -> None:
    """Add /reports/<key> to the Dash app's Flask server."""
    from flask import Response, request

    @server.route("/reports/<key>")
    def serve_pipeline_report(key):
        known = reports_loader.report_label(key) is not None
        folder, opened = None, None
        try:
            folder = folder_for_request(request.args)
            opened = reports_loader.open_report_file(folder, key)
        except Exception as exc:
            logger.debug("Opening report %r failed: %s", key, exc)
        if opened is None:
            sentence = (STALE_LINK if known and folder is None
                        else reports_loader.report_not_available(key))
            return Response(sentence, status=404, mimetype="text/plain",
                            headers={"X-Content-Type-Options": "nosniff"})
        response = Response(opened.chunks(), mimetype=opened.media_type,
                            headers=dict(reports_loader.REPORT_FILE_HEADERS))
        response.call_on_close(opened.close)
        return response
