"""The write guard of the API: who may change state through /api/v1.

Every API route that can change state takes ``require_write`` (ruling 1 of
plan 4a; decision record 0014). A write is allowed when, in this order:

1. its ``Host`` is in the allow-list: ``127.0.0.1``, ``localhost`` and
   ``[::1]`` with the server's port. Writes are loopback-only whatever the
   bind address: a page loaded from a ``--host`` network address can read
   but not change state. The ``Host`` check also refuses DNS rebinding,
   where a name the attacker controls points at this machine;
2. its ``Origin`` is the page's own origin (``<scheme>://<Host>``). This
   stands without the cookie, which ``SameSite=Strict`` would already
   withhold from a cross-site request;
3. it carries the cookie ``nanometa_write`` with this process's token,
   compared with ``hmac.compare_digest``. The token is made once per
   process and set with the ``/v2`` page (``HttpOnly``, ``SameSite=Strict``,
   ``Path=/api/v1``), so a restart makes every open tab's token stale.

A refusal is 403 with ``{"detail": <sentence>}`` and changes nothing: the
dependency runs before the route's body.
"""

from __future__ import annotations

import hmac
import logging
import secrets
from typing import FrozenSet, Optional

from fastapi import HTTPException, Request

from nanometa_live.app.utils.network_posture import LOOPBACK_HOSTS
from nanometa_live.app.utils.same_origin import (
    host_name, names_the_bind_address, origin_matches_host)

logger = logging.getLogger(__name__)

COOKIE = "nanometa_write"
COOKIE_PATH = "/api/v1"

#: The bind address and port of the command line's defaults, for an app
#: built without them (tests; the e2e servers bind later).
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8050

RESTART_SENTENCE = ("The server was restarted since this page was loaded. "
                    "Reload the page to continue.")
LOOPBACK_SENTENCE = ("Changes can be made only on the machine running "
                     "Nanometa Live.")
UNKNOWN_HOST_SENTENCE = ("The change was refused because the request was "
                         "addressed to a name this server does not accept "
                         "for changes.")
CROSS_ORIGIN_SENTENCE = ("The change was refused because it did not come "
                         "from a page of this server.")
NO_TOKEN_SENTENCE = ("The change was refused because this page holds no "
                     "permission to make changes. Reload the page to "
                     "continue.")
NO_GUARD_SENTENCE = "The change was refused because no write guard is set."

#: Loopback names as they appear in a Host header.
_LOOPBACK_HOST_FORMS = ("127.0.0.1", "localhost", "[::1]")

_NOSNIFF = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}

_logged: set = set()


class WriteGuard:
    """The token and the allow-list of one server process."""

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = int(port)
        self._token = secrets.token_urlsafe(32)
        hosts = {f"{name}:{self.port}" for name in _LOOPBACK_HOST_FORMS}
        if self.port == 80:            # a browser omits the default port
            hosts.update(_LOOPBACK_HOST_FORMS)
        self._allowed = frozenset(hosts)

    def cookie_header(self) -> str:
        """The ``Set-Cookie`` value the ``/v2`` page is answered with."""
        return (f"{COOKIE}={self._token}; Path={COOKIE_PATH}; HttpOnly; "
                f"SameSite=Strict")

    def allowed_hosts(self) -> FrozenSet[str]:
        return self._allowed

    def host_allowed(self, host: Optional[str]) -> bool:
        return (host or "").strip().lower() in self._allowed

    def check(self, request: Request) -> Optional[str]:
        """None when the request may change state, else the refusal sentence."""
        headers = request.headers
        host = headers.get("host")
        if not self.host_allowed(host):
            name = host_name(host)
            if name not in LOOPBACK_HOSTS and names_the_bind_address(
                    name, self.host):
                return LOOPBACK_SENTENCE
            return UNKNOWN_HOST_SENTENCE
        if not origin_matches_host(headers.get("origin"), request.url.scheme,
                                   host):
            return CROSS_ORIGIN_SENTENCE
        presented = request.cookies.get(COOKIE)
        if not presented:
            return NO_TOKEN_SENTENCE
        if not hmac.compare_digest(
                presented.encode("utf-8", "surrogateescape"),
                self._token.encode("ascii")):
            return RESTART_SENTENCE
        return None


def require_write(request: Request) -> None:
    """FastAPI dependency of every write route: 403 with a sentence."""
    guard = getattr(request.app.state, "write_guard", None)
    sentence = guard.check(request) if guard is not None else NO_GUARD_SENTENCE
    if sentence is None:
        return
    if sentence not in _logged:
        _logged.add(sentence)
        logger.warning("Refused a %s to %s: %s", request.method,
                       request.url.path, sentence)
    raise HTTPException(status_code=403, detail=sentence, headers=_NOSNIFF)
