# 0014. Writes need a launch token, the page's own origin and a loopback host

**Status:** accepted (2026-12-01), pending the project owner's confirmation
of three rulings: API writes are loopback-only whatever the bind address,
Dash's POST routes take a same-origin check without a token, and (final fix
wave of plan 4a, 2026-12-02) under a wildcard bind Dash accepts the
machine's own host names.

## Context

Phase 4 adds state-changing routes to the API (`POST /run/start`,
`POST /run/stop`, later the configuration and watchlist services). Until now
the API was read-only and nothing in the server checked where a request came
from: no token, no `Origin` check, no `Host` allow-list. The Dash app had the
same gap: every Dash interaction, Start and Stop included, is a POST to
`/_dash-update-component`, and any web page open in the same browser could
send one to `127.0.0.1:8050` (Correction R11). A `Host` header that names an
attacker's domain resolving to this machine (DNS rebinding) makes the
attacker's page and the server share an origin, so an origin check alone does
not refuse it.

The `/v2` page is a static `index.html` under a content security policy that
refuses inline scripts, so a token cannot be written into the page. `fetch`
sends same-origin cookies by default. Methods other than GET and HEAD on
`/v2` reached the Dash mount at "/" and were answered without the policy
(Correction R9).

## Decision

**The API.** Every non-GET `/api/v1` route takes the FastAPI dependency
`require_write` (`nanometa_live/api/write_guard.py`). A write is allowed
when, in this order:

1. the connection's peer address (`request.client`) is a loopback address
   (`127.0.0.0/8`, `::1`, or an IPv4-mapped loopback address); no peer, or
   a peer that is not an IP address, is refused. The `Host` and `Origin`
   headers are written by the client, so under a `--host` bind any machine
   on the network could name `127.0.0.1` in both; the peer address it
   cannot. uvicorn takes `X-Forwarded-For` only from a loopback peer (its
   default `forwarded_allow_ips`), so a network peer cannot claim a
   loopback address that way either;
2. the `Host` header is `127.0.0.1`, `localhost` or `[::1]` with the
   server's port. Writes are loopback-only whatever the bind address: a page
   loaded from a `--host` network address can read but not change state,
   and its writes answer "Changes can be made only on the machine running
   Nanometa Live." (also the answer to a peer that is not loopback);
3. the `Origin` header is the page's own origin (`<scheme>://<Host>`); an
   absent `Origin`, `null`, another port, scheme or name is refused. This
   check stands without the cookie;
4. the cookie `nanometa_write_<port>` holds this process's token, compared with
   `hmac.compare_digest`. The token is `secrets.token_urlsafe(32)`, made
   once per process, and set with the `/v2` page (`index.html` only, not
   the assets) as `nanometa_write_<port>=<token>; Path=/api/v1; HttpOnly;
   SameSite=Strict`, only when a loopback peer requests the page through a
   loopback address. The port is in the name because browsers keep cookies
   per host name, not per port: two instances on one machine (the
   three-port demo kit) would overwrite one shared name, and the earlier
   instance's next write would be answered with the restart sentence. A token from an earlier process answers "The server was
   restarted since this page was loaded. Reload the page to continue."

A refusal is 403 with `{"detail": <sentence>, "code": <cause>, "reload":
<bool>}` (`WriteRefusalView`), `X-Content-Type-Options: nosniff` and
`Cache-Control: no-store`, and changes nothing: the dependency runs before
the route's body. `code` is `restart`, `token`, `origin`, `host`,
`loopback` or `guard`; `reload` is true for `restart` and `token` only, the
causes a reload of the page removes, and the page offers Reload only then
(final fix wave, F-M1). GET routes take no token.

**`/v2`.** POST, PUT, PATCH, DELETE and OPTIONS on `/v2` and `/v2/{path}`
answer 405 with the content security policy, nosniff and `Allow: GET, HEAD`.

**Dash.** A Flask `before_request` (`nanometa_live/app/utils/same_origin.py`)
refuses with 403 a request whose method can change state when its `Origin`
is not `<scheme>://<Host>` of the request itself, or when the name in its
`Host` is neither a loopback name nor the `--host` value. Under a wildcard
bind (`0.0.0.0`, `::`) any IP address is accepted, since a client reaches
the server by whichever address it has, and so are the machine's own names:
`socket.gethostname()`, its `.local` form (its first label with `.local`)
and `socket.getfqdn()`, read once per process. An attacker's DNS cannot make
a browser send one of those as the page's own `Host`, so the rebinding
defence is unchanged; any other host name is refused. The first refusal for
each `Host` is logged with its reason and the names accepted, because
dash-renderer drops a refused callback without showing anything. A POST without `Origin` is refused: browsers send `Origin` on
every POST, dash-renderer's same-origin `fetch` included. The port is not
compared, because the `Origin` must already equal the `Host`. The entry
point records the `--host` value on the Flask app for either server
(`_run_server`); an app built without it accepts loopback names only. Dash
gets no token.

## Consequences

- Dash's POST routes take a same-origin check but no token until Phase 6,
  when Dash is removed. A Dash page served to a network address keeps
  working, as it did. Under `--host 0.0.0.0` a Dash page opened by the
  machine's own name (for example `machine.local`) works; one opened by any
  other name (a DNS alias, a name a reverse proxy rewrote `Host` to) is
  refused and must be opened by an accepted name or its IP address. Until
  2026-12-02 the machine's own names were refused too, which left the
  layout drawn and every callback refused without a word.
- A reverse proxy in front of the Dash interface must pass the original
  `Host` and `Origin` headers through unchanged; the exposure warning says
  so.
- A server restart invalidates every open `/v2` tab: its writes answer the
  restart sentence until the page is reloaded. Nothing retries silently.
- API writes are loopback-only whatever the bind address. An operator who
  serves the interface to the network can read results there but must make
  changes on the machine itself.
- The token never leaves the machine: a page requested from another
  machine, or through a network address, receives no cookie.
- Instances on one machine keep separate tokens, one cookie per port.
- Setting uvicorn's `FORWARDED_ALLOW_IPS` to a network address (or `*`)
  would let that address claim any peer address; Nanometa Live does not
  set it, and a reverse proxy in front of the server is outside this
  decision.
- Every future write route must take `require_write`;
  `test_every_api_write_route_takes_the_guard` fails otherwise.
- A browser that omits `Origin` on a POST cannot use the Dash interface.
  No current browser does.

## Evidence

- `tests/test_write_guard.py`: the cookie and its attributes on the page
  only, a network peer refused (and given no cookie) even with a forged
  loopback `Host` and `Origin`, loopback peers allowed, a missing or
  non-IP peer refused, two instances on one machine keeping their own
  cookies, a revalidated page that still carries it, one token per process and
  none for a network-address page; refusals without the cookie, with an
  earlier process's token (the restart sentence), from another origin, with
  `Origin: null` or none, to an unknown host and from a network address (the
  loopback sentence); the three loopback names allowed; the constant-time
  comparison; no GET route guarded and every write route guarded; 405 with
  the policy for the other methods on `/v2` through the composed server;
  the Dash check refusing cross-origin and rebinding POSTs and accepting
  same-origin ones, also for a page served to the `--host` address and
  under a wildcard bind, registered by `create_app` and fed the bind host
  by `_run_server` on both servers; the machine's own names accepted under
  a wildcard bind only, other names refused, and the first refusal per
  `Host` logged with its reason (`test_the_machines_own_names_reach_dash_under_a_wildcard_bind`,
  `test_other_names_stay_refused`,
  `test_a_refused_dash_post_is_logged_once_per_host_with_the_reason`); each
  refusal's `code` and `reload`
  (`test_a_refusal_names_its_cause_and_whether_a_reload_can_help`).
- `tests/test_frontend_serving.py`: `/v2` still serves only files inside the
  build with the policy on every answer.
- `tests/test_server_composition.py`: the Dash modules still import and
  start without pydantic and the API stack.
