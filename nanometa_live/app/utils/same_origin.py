"""Same-origin check on the Dash app's state-changing requests (Correction R11).

Every Dash interaction, Start, Stop and Apply included, is a POST to
``/_dash-update-component``. Without a check, a web page on any site open
in the same browser could send that POST to the dashboard. A request whose
method can change state is refused (403) unless:

- its ``Origin`` names the request's own ``Host`` (scheme, name and port),
  so a page of another site or another port is refused; and
- the name in its ``Host`` is a loopback name or the address the server was
  bound to with ``--host``, so a name that an attacker's DNS points at this
  machine (DNS rebinding, where page and server share an origin) is refused.
  When the server is bound to a wildcard address (``0.0.0.0``, ``::``) any
  IP address is accepted, because a client then reaches it by whichever
  address it has; a host name other than a loopback name is not.

A POST without an ``Origin`` is refused: browsers send ``Origin`` on every
POST, including the same-origin ``fetch`` POSTs of dash-renderer, so only a
client that is not a browser omits it.

Dash gets no token (it is removed in Phase 6). This module imports Flask
only and no part of the API stack, so the Dash app still starts where
fastapi or pydantic is missing (``tests/test_server_composition.py``).
"""

from __future__ import annotations

import ipaddress
import logging
from typing import Optional
from urllib.parse import urlsplit

from nanometa_live.app.utils.network_posture import LOOPBACK_HOSTS

logger = logging.getLogger(__name__)

#: Methods that cannot change state; never checked.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: Addresses that bind every interface of the machine.
WILDCARD_BINDS = frozenset({"0.0.0.0", "::", ""})

#: Where the entry point records the ``--host`` value on the Flask app.
BIND_HOST_KEY = "NANOMETA_BIND_HOST"

DASH_REFUSAL = ("The request was refused because it did not come from a "
                "page of this server.")

#: (Origin, Host) pairs already logged; at most ``_LOG_LIMIT``, so a page
#: that varies its headers cannot grow it without bound.
_logged: set = set()
_LOG_LIMIT = 64


def host_name(host: Optional[str]) -> Optional[str]:
    """The name in a ``Host`` header value, lower case, without the port.

    ``[::1]:8050`` gives ``::1``. None when the value cannot be parsed.
    """
    if not host or not host.isascii():
        return None
    try:
        name = urlsplit(f"//{host.strip()}").hostname
    except ValueError:
        return None
    return name.lower() if name else None


def is_ip_literal(name: Optional[str]) -> bool:
    try:
        ipaddress.ip_address(name or "")
    except ValueError:
        return False
    return True


def _bind_name(bind_host: Optional[str]) -> Optional[str]:
    if bind_host is None:
        return None
    return bind_host.strip().strip("[]").lower()


def names_the_bind_address(name: Optional[str],
                           bind_host: Optional[str]) -> bool:
    """True when ``name`` is the ``--host`` value, or any IP address under
    a wildcard bind. A loopback name is not counted here."""
    bind = _bind_name(bind_host)
    if not name or bind is None:
        return False
    if bind in WILDCARD_BINDS:
        return is_ip_literal(name)
    return name == bind


def origin_matches_host(origin: Optional[str], scheme: str,
                        host: Optional[str]) -> bool:
    """True when ``origin`` is exactly ``<scheme>://<host>``.

    ``null``, an absent ``Origin`` and any other scheme, name or port are
    not a match.
    """
    if not origin or not host or not origin.isascii() or not host.isascii():
        return False
    return origin.strip().lower() == f"{scheme}://{host.strip()}".lower()


def dash_refusal(method: str, origin: Optional[str], host: Optional[str],
                 scheme: str, bind_host: Optional[str]) -> Optional[str]:
    """None when a Dash request may proceed, else the refusal sentence."""
    if method.upper() in SAFE_METHODS:
        return None
    name = host_name(host)
    known = name in LOOPBACK_HOSTS or names_the_bind_address(name, bind_host)
    if known and origin_matches_host(origin, scheme, host):
        return None
    return DASH_REFUSAL


def set_bind_host(server, host: str) -> None:
    """Record the ``--host`` value for the check; called by the entry point
    for the Werkzeug and the uvicorn server alike. Without it only loopback
    names are accepted."""
    server.config[BIND_HOST_KEY] = host


def register_same_origin_check(server) -> None:
    """Add the check to the Dash app's Flask server as a ``before_request``."""
    from flask import Response, request

    @server.before_request
    def refuse_cross_origin_writes():
        sentence = dash_refusal(
            request.method, request.headers.get("Origin"),
            request.headers.get("Host"), request.scheme,
            server.config.get(BIND_HOST_KEY))
        if sentence is None:
            return None
        key = (request.headers.get("Origin"), request.headers.get("Host"))
        if key not in _logged and len(_logged) < _LOG_LIMIT:
            _logged.add(key)
            logger.warning("Refused a %s to %s from Origin %r with Host %r",
                           request.method, request.path, key[0], key[1])
        return Response(sentence, status=403, mimetype="text/plain",
                        headers={"X-Content-Type-Options": "nosniff",
                                 "Cache-Control": "no-store"})
