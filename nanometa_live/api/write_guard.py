"""The write guard of the API: who may change state through /api/v1.

Every API route that can change state takes ``require_write`` (ruling 1 of
plan 4a; decision record 0014). A write is allowed when, in this order:

0. the connection's peer address is a loopback address (``127.0.0.0/8``,
   ``::1`` or an IPv4-mapped loopback address). The ``Host`` and ``Origin``
   headers are written by the client, so on a ``--host`` bind any machine
   on the network could name ``127.0.0.1`` in both; the peer it cannot;
1. its ``Host`` is in the allow-list: ``127.0.0.1``, ``localhost`` and
   ``[::1]`` with the server's port. Writes are loopback-only whatever the
   bind address: a page loaded from a ``--host`` network address can read
   but not change state. The ``Host`` check also refuses DNS rebinding,
   where a name the attacker controls points at this machine;
2. its ``Origin`` is the page's own origin (``<scheme>://<Host>``). This
   stands without the cookie, which ``SameSite=Strict`` would already
   withhold from a cross-site request;
3. it carries the cookie ``nanometa_write_<port>`` with this process's token,
   compared with ``hmac.compare_digest``. The token is made once per
   process and set with the ``/v2`` page (``HttpOnly``, ``SameSite=Strict``,
   ``Path=/api/v1``) for a loopback peer only, so a restart makes every
   open tab's token stale.

The configuration routes' reads (plan 4b, ruling 3) take
``require_local_read``: a loopback peer that addressed a loopback name, with
no ``Origin`` or token, refused with ``READ_LOOPBACK_SENTENCE`` (code
``loopback``).

A refusal is 403 with ``{"detail": <sentence>, "code": <cause>, "reload":
<bool>}`` and changes nothing: the dependency runs before the route's body.
``code`` names the check that refused (``REFUSAL_CODES``) and ``reload`` says
whether reloading the page can help (a restart, or a page without the
token); the page offers Reload only then (final fix wave of plan 4a, F-M1).
"""

from __future__ import annotations

import hmac
import logging
import secrets
from typing import FrozenSet, Optional

from fastapi import Request
from fastapi.responses import JSONResponse

from nanometa_live.app.utils.network_posture import LOOPBACK_HOSTS
from nanometa_live.app.utils.same_origin import (
    LOOPBACK_SENTENCE, address_is_loopback, host_name, names_the_bind_address,
    origin_matches_host)

logger = logging.getLogger(__name__)

COOKIE_PREFIX = "nanometa_write"
COOKIE_PATH = "/api/v1"


def cookie_name(port: int) -> str:
    """The cookie of the server on ``port``: ``nanometa_write_<port>``.

    Browsers keep cookies per host name, not per port, so instances on one
    machine (the three-port demo kit) would overwrite one shared name, and
    the earlier instance's next write would read as a restart.
    """
    return f"{COOKIE_PREFIX}_{int(port)}"


def peer_is_loopback(request: Request) -> bool:
    """True when the connection comes from this machine.

    ``request.client`` is the peer address the server accepted (uvicorn
    takes ``X-Forwarded-For`` only from a loopback peer, its default
    ``forwarded_allow_ips``), so a machine on the network cannot claim a
    loopback address the way it can write a loopback ``Host``. No peer,
    or one that is not an IP address, is not loopback.
    """
    client = getattr(request, "client", None)
    return address_is_loopback(getattr(client, "host", None))

#: The bind address and port of the command line's defaults, for an app
#: built without them (tests; the e2e servers bind later).
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8050

RESTART_SENTENCE = ("The server was restarted since this page was loaded. "
                    "Reload the page to continue.")
UNKNOWN_HOST_SENTENCE = ("The change was refused because the request was "
                         "addressed to a name this server does not accept "
                         "for changes.")
CROSS_ORIGIN_SENTENCE = ("The change was refused because it did not come "
                         "from a page of this server.")
NO_TOKEN_SENTENCE = ("The change was refused because this page holds no "
                     "permission to make changes. Reload the page to "
                     "continue.")
NO_GUARD_SENTENCE = "The change was refused because no write guard is set."
#: The refusal of a loopback-only read (plan 4b, ruling 3): the
#: configuration names every data path and the pipeline source.
READ_LOOPBACK_SENTENCE = ("The configuration can be read only on the machine "
                          "running Nanometa Live.")
#: The refusal of the export reads (plan 4c): an export names the
#: operator's folders and serves the report written there.
EXPORT_READ_LOOPBACK_SENTENCE = ("Exports can be read only on the machine "
                                 "running Nanometa Live.")
#: The refusal of a lookup's result (plan 4d): a lookup is started only on
#: this machine, so its candidates are read only here.
LOOKUP_READ_LOOPBACK_SENTENCE = ("Lookups can be read only on the machine "
                                 "running Nanometa Live.")
#: The refusal of the Deployment page's reads of this machine (plan 4f):
#: the export defaults, the size estimate and a job's details name bundle
#: folders and sizes, not the configuration.
DEPLOYMENT_READ_LOOPBACK_SENTENCE = ("Bundle folders and sizes can be read "
                                     "only on the machine running Nanometa "
                                     "Live.")

#: The cause of each refusal, sent as ``code``.
REFUSAL_CODES = {
    RESTART_SENTENCE: "restart",
    NO_TOKEN_SENTENCE: "token",
    CROSS_ORIGIN_SENTENCE: "origin",
    UNKNOWN_HOST_SENTENCE: "host",
    LOOPBACK_SENTENCE: "loopback",
    NO_GUARD_SENTENCE: "guard",
    READ_LOOPBACK_SENTENCE: "loopback",
    EXPORT_READ_LOOPBACK_SENTENCE: "loopback",
    LOOKUP_READ_LOOPBACK_SENTENCE: "loopback",
    DEPLOYMENT_READ_LOOPBACK_SENTENCE: "loopback",
}

#: The causes a reload of the page can remove: it fetches the /v2 page,
#: which sets this process's token.
RELOAD_HELPS = frozenset({"restart", "token"})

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
        return (f"{cookie_name(self.port)}={self._token}; Path={COOKIE_PATH}; HttpOnly; "
                f"SameSite=Strict")

    def allowed_hosts(self) -> FrozenSet[str]:
        return self._allowed

    def may_receive_token(self, request: Request) -> bool:
        """The ``/v2`` page carries the token only to a loopback peer that
        addressed a loopback name: elsewhere it could not be used, and it
        would cross the network in clear text."""
        return (peer_is_loopback(request)
                and self.host_allowed(request.headers.get("host")))

    def host_allowed(self, host: Optional[str]) -> bool:
        return (host or "").strip().lower() in self._allowed

    def check_read(self, request: Request) -> Optional[str]:
        """None when a loopback-only read may answer, else its refusal.

        The peer must be loopback, and the ``Host`` one of the loopback
        names with the port: a page whose name an attacker controls but
        resolves to this machine (DNS rebinding) reaches it from a loopback
        peer, and could otherwise read the paths and send them on. A read
        needs no ``Origin`` and no token.
        """
        if peer_is_loopback(request) and self.host_allowed(
                request.headers.get("host")):
            return None
        return READ_LOOPBACK_SENTENCE

    def check(self, request: Request) -> Optional[str]:
        """None when the request may change state, else the refusal sentence."""
        if not peer_is_loopback(request):
            return LOOPBACK_SENTENCE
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
        presented = request.cookies.get(cookie_name(self.port))
        if not presented:
            return NO_TOKEN_SENTENCE
        if not hmac.compare_digest(
                presented.encode("utf-8", "surrogateescape"),
                self._token.encode("ascii")):
            return RESTART_SENTENCE
        return None


class WriteRefused(Exception):
    """Raised by ``require_write``; answered by ``write_refused_response``."""

    def __init__(self, sentence: str) -> None:
        super().__init__(sentence)
        self.sentence = sentence


def refusal_body(sentence: str) -> dict:
    """The 403 body of ``sentence``: the sentence, its cause and whether a
    reload can help."""
    code = REFUSAL_CODES[sentence]
    return {"detail": sentence, "code": code, "reload": code in RELOAD_HELPS}


async def write_refused_response(_request: Request,
                                 exc: WriteRefused) -> JSONResponse:
    """The exception handler the API registers for ``WriteRefused``."""
    return JSONResponse(refusal_body(exc.sentence), status_code=403,
                        headers=_NOSNIFF)


def _require_local(request: Request, refusal: str) -> None:
    guard = getattr(request.app.state, "write_guard", None)
    refused = guard.check_read(request) if guard is not None else refusal
    if refused is None:
        return
    sentence = refusal
    if sentence not in _logged:
        _logged.add(sentence)
        logger.warning("Refused a %s to %s: %s", request.method,
                       request.url.path, sentence)
    raise WriteRefused(sentence)


def require_local_read(request: Request) -> None:
    """FastAPI dependency of a read that only this machine may make (the
    configuration routes, plan 4b ruling 3): 403 with a sentence."""
    _require_local(request, READ_LOOPBACK_SENTENCE)


def require_local_export_read(request: Request) -> None:
    """The same dependency for the export reads (plan 4c), refused with a
    sentence that names exports, not the configuration."""
    _require_local(request, EXPORT_READ_LOOPBACK_SENTENCE)


def require_local_lookup_read(request: Request) -> None:
    """The same dependency for a watchlist lookup's result (plan 4d),
    refused with a sentence that names lookups."""
    _require_local(request, LOOKUP_READ_LOOPBACK_SENTENCE)


def require_local_deployment_read(request: Request) -> None:
    """The same dependency for the Deployment page's reads of this machine
    (plan 4f), refused with a sentence that names bundle folders and
    sizes."""
    _require_local(request, DEPLOYMENT_READ_LOOPBACK_SENTENCE)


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
    raise WriteRefused(sentence)
