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
  address it has, and so are the machine's own names (``machine_names``:
  ``socket.gethostname()``, its ``.local`` form and ``socket.getfqdn()``).
  Those are names an attacker's DNS cannot make a browser send as the
  page's own ``Host``; any other host name is refused (final fix wave of
  plan 4a, S-I1; a ruling pending the owner's confirmation).

A refusal is a 403 the page does not show (dash-renderer drops a failed
callback silently), so the first refusal for each ``Host`` is logged with
its reason and what would be accepted.

A POST without an ``Origin`` is refused: browsers send ``Origin`` on every
POST, including the same-origin ``fetch`` POSTs of dash-renderer, so only a
client that is not a browser omits it.

Dash gets no token (it is removed in Phase 6). This module imports Flask
only and no part of the API stack, so the Dash app still starts where
fastapi or pydantic is missing (``tests/test_server_composition.py``).
"""

from __future__ import annotations

import functools
import ipaddress
import logging
import socket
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

#: The refusal of a change asked for by a page from another machine: the
#: API's write guard and Dash's controls (Correction C14 of plan 4b) say it
#: in these words.
LOOPBACK_SENTENCE = ("Changes can be made only on the machine running "
                     "Nanometa Live.")

#: Host names already logged; at most ``_LOG_LIMIT``, so a page that varies
#: its headers cannot grow it without bound.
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


def address_is_loopback(address: Optional[str]) -> bool:
    """True for a loopback peer address (``127.0.0.0/8``, ``::1`` or an
    IPv4-mapped loopback address). No address, or text that is not an IP
    address, is not loopback."""
    try:
        parsed = ipaddress.ip_address(address or "")
    except ValueError:
        return False
    mapped = getattr(parsed, "ipv4_mapped", None)
    return (mapped or parsed).is_loopback


def request_from_another_machine() -> bool:
    """True when the Dash request being served comes from a peer that is not
    this machine (Correction C14 of plan 4b).

    ``flask.request.remote_addr`` is the peer the server accepted (under
    uvicorn, the ASGI scope's client, which takes ``X-Forwarded-For`` only
    from a loopback peer), so a page from the network cannot claim a
    loopback address. Outside a request (a callback called by the process
    itself) there is no page, and nothing is refused.
    """
    from flask import has_request_context, request

    if not has_request_context():
        return False
    return not address_is_loopback(request.remote_addr)


def is_ip_literal(name: Optional[str]) -> bool:
    try:
        ipaddress.ip_address(name or "")
    except ValueError:
        return False
    return True


@functools.lru_cache(maxsize=1)
def machine_names() -> frozenset:
    """This machine's own names, lower case: ``socket.gethostname()``, its
    ``.local`` form (the first label with ``.local``) and
    ``socket.getfqdn()``. Accepted under a wildcard bind only. Read once per
    process (``getfqdn`` may ask the resolver); a name that cannot be read,
    or that the resolver cannot encode (``UnicodeError``), is left out."""
    names = set()
    try:
        hostname = socket.gethostname().strip().lower()
    except (OSError, UnicodeError):
        hostname = ""
    if hostname:
        names.update({hostname, hostname.split(".")[0] + ".local"})
    try:
        names.add(socket.getfqdn().strip().lower())
    except (OSError, UnicodeError):     # a label over 63 characters or empty
        pass
    names.discard("")
    names.discard(".local")
    return frozenset(names)


def _bind_name(bind_host: Optional[str]) -> Optional[str]:
    if bind_host is None:
        return None
    return bind_host.strip().strip("[]").lower()


def names_the_bind_address(name: Optional[str],
                           bind_host: Optional[str]) -> bool:
    """True when ``name`` is the ``--host`` value, or, under a wildcard
    bind, any IP address or one of ``machine_names``. A loopback name is not
    counted here."""
    bind = _bind_name(bind_host)
    if not name or bind is None:
        return False
    if bind in WILDCARD_BINDS:
        return is_ip_literal(name) or name in machine_names()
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


def refusal_reason(origin: Optional[str], host: Optional[str],
                   scheme: str, bind_host: Optional[str]) -> str:
    """Why ``dash_refusal`` refused a request, for the log: the name the
    page was opened by is not accepted (with the names that are), or its
    ``Origin`` is not the page's own address."""
    name = host_name(host)
    if not (name in LOOPBACK_HOSTS or names_the_bind_address(name, bind_host)):
        accepted = ["a loopback name"]
        bind = _bind_name(bind_host)
        if bind in WILDCARD_BINDS:
            accepted.append("any IP address of this machine")
            accepted.extend(sorted(machine_names()))
        elif bind is not None:
            accepted.append(bind)
        return (f"the page was opened by the name {name!r}, which this "
                f"server does not accept (accepted: {', '.join(accepted)}). "
                "Open the page by one of those names; a reverse proxy in "
                "front of the server must pass the original Host and Origin "
                "headers through unchanged")
    return (f"its Origin {origin!r} is not the page's own address "
            f"{scheme}://{host}: a page of another site or port, or a "
            "reverse proxy that rewrote the Host or Origin header")


def set_bind_host(server, host: str) -> None:
    """Record the ``--host`` value for the check; called by the entry point
    for the Werkzeug and the uvicorn server alike. Without it only loopback
    names are accepted. Under a wildcard bind the machine's names are read
    here, so that the first request does not wait for the resolver."""
    server.config[BIND_HOST_KEY] = host
    if _bind_name(host) in WILDCARD_BINDS:
        machine_names()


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
        origin, host = request.headers.get("Origin"), request.headers.get("Host")
        key = host_name(host) or host
        if key not in _logged and len(_logged) < _LOG_LIMIT:
            _logged.add(key)
            logger.warning(
                "Refused a %s to %s with Host %r and Origin %r: %s.",
                request.method, request.path, host, origin,
                refusal_reason(origin, host, request.scheme,
                               server.config.get(BIND_HOST_KEY)))
        return Response(sentence, status=403, mimetype="text/plain",
                        headers={"X-Content-Type-Options": "nosniff",
                                 "Cache-Control": "no-store"})
