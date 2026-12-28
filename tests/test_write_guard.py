"""The write guard: who may change state through the API and through Dash.

The API's write routes (none yet; Task 6 of plan 4a adds them) take
``require_write``: a per-launch token held in an HttpOnly cookie set with
the ``/v2`` page, an ``Origin`` naming the page's own origin, and a ``Host``
in the loopback allow-list. Dash's own POST routes take a same-origin check
and no token (Correction R11). Until the real write routes exist the guard
is exercised through a test route registered here.
"""

import hmac
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'
PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
WRITE = "/api/v1/test-write"
#: The browser's address as the server sees it: a process on this machine.
LOOPBACK_PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)


def _cookie(port=PORT):
    from nanometa_live.api.write_guard import cookie_name
    return cookie_name(port)


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX)
    (d / "assets" / "app-abc.js").write_text("console.log(1)")
    (d / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    return d


def _api(dist, *, host="127.0.0.1", port=PORT, guard=None):
    """The API with a test write route that records each call it receives."""
    from nanometa_live.api.app import create_api
    from nanometa_live.api.write_guard import WriteGuard, require_write

    app = create_api(MagicMock(), MagicMock(), MagicMock(), frontend_dist=dist,
                     write_guard=guard or WriteGuard(host, port))
    app.state.writes = []

    @app.post(WRITE, dependencies=[Depends(require_write)])
    def test_write():
        app.state.writes.append(1)
        return {"done": True}

    return app


def _client(app, origin=LOCAL, peer=LOOPBACK_PEER):
    return TestClient(app, base_url=origin, client=peer)


def _page_cookie(client):
    """The write cookie the /v2 page sets, as the browser would hold it."""
    r = client.get("/v2/")
    assert r.status_code == 200
    return r.cookies[_cookie()]


def _write(client, origin=LOCAL, **headers):
    return client.post(WRITE, headers={"Origin": origin, **headers})


def _refused(r, sentence=None):
    assert r.status_code == 403, r.text
    assert r.headers["x-content-type-options"] == "nosniff"
    detail = r.json()["detail"]
    assert isinstance(detail, str) and detail.endswith(".")
    if sentence is not None:
        assert detail == sentence
    return detail


# --- the cookie ----------------------------------------------------------------

def _set_cookie(r):
    return r.headers.get("set-cookie")


@pytest.mark.parametrize("path", ["/v2", "/v2/", "/v2/dashboard",
                                  "/v2/index.html"])
def test_the_page_sets_the_write_cookie(dist, path):
    client = _client(_api(dist))
    header = _set_cookie(client.get(path))
    assert header is not None
    parts = [p.strip() for p in header.split(";")]
    name, _, token = parts[0].partition("=")
    assert name == _cookie() and len(token) >= 40
    flags = {p.split("=")[0].lower(): p for p in parts[1:]}
    assert flags["path"] == "Path=/api/v1"
    assert "httponly" in flags
    assert flags["samesite"] == "SameSite=Strict"
    assert "domain" not in flags and "max-age" not in flags
    # Assets and other files carry no cookie.
    for other in ("/v2/assets/app-abc.js", "/v2/favicon.svg",
                  "/v2/assets/nope.js", "/api/v1/health"):
        assert _set_cookie(client.get(other)) is None, other


def test_a_revalidated_page_still_sets_the_cookie(dist):
    # After a restart the browser revalidates the no-cache page; a 304
    # without Set-Cookie would leave the earlier process's token in place.
    client = _client(_api(dist))
    first = client.get("/v2/")
    again = client.get("/v2/", headers={
        "If-None-Match": first.headers.get("etag", '"x"'),
        "If-Modified-Since": first.headers.get("last-modified", "")})
    assert again.status_code == 200 and _set_cookie(again) is not None


def test_one_token_per_process_and_none_to_a_network_address(dist):
    from nanometa_live.api.write_guard import WriteGuard
    guard = WriteGuard("0.0.0.0", PORT)
    local = _client(_api(dist, guard=guard))
    cookie = _cookie()
    assert local.get("/v2/").cookies[cookie] == local.get("/v2/x").cookies[cookie]
    assert guard.cookie_header().startswith(f"{cookie}={local.get('/v2').cookies[cookie]};")
    # A page served to a network address receives no token: it could not
    # use it, and it would cross the network in clear text.
    lan = _client(_api(dist, guard=guard), origin=f"http://192.168.1.5:{PORT}",
                  peer=LAN_PEER)
    r = lan.get("/v2/")
    assert r.status_code == 200 and _set_cookie(r) is None


# --- refusals ------------------------------------------------------------------

def test_a_write_without_the_cookie_is_refused(dist):
    from nanometa_live.api.write_guard import NO_TOKEN_SENTENCE
    app = _api(dist)
    _refused(_write(_client(app)), NO_TOKEN_SENTENCE)
    assert app.state.writes == []


def test_a_write_with_the_page_cookie_is_allowed(dist):
    app = _api(dist)
    client = _client(app)
    _page_cookie(client)
    r = _write(client)
    assert r.status_code == 200 and r.json() == {"done": True}
    assert app.state.writes == [1]


def test_a_token_from_an_earlier_process_is_refused_with_the_restart_sentence(dist):
    from nanometa_live.api.write_guard import RESTART_SENTENCE
    earlier = _client(_api(dist))
    token = _page_cookie(earlier)
    restarted = _api(dist)                    # a new process: a new token
    client = _client(restarted)
    _refused(_write(client, Cookie=f"{_cookie()}={token}"), RESTART_SENTENCE)
    assert restarted.state.writes == []
    # After a reload of the page the write goes through.
    _page_cookie(client)
    assert _write(client).status_code == 200
    assert restarted.state.writes == [1]


@pytest.mark.parametrize("origin", [
    "http://evil.example",
    "http://127.0.0.1:9999",            # another port on this machine
    "https://127.0.0.1:8050",           # another scheme
    "http://localhost:8050",            # another name: another origin
    "http://127.0.0.1:8050.evil.example",
])
def test_a_cross_origin_write_is_refused_and_changes_nothing(dist, origin):
    from nanometa_live.api.write_guard import CROSS_ORIGIN_SENTENCE
    app = _api(dist)
    client = _client(app)
    _page_cookie(client)                # the cookie alone is not enough
    _refused(_write(client, origin=origin), CROSS_ORIGIN_SENTENCE)
    assert app.state.writes == []


def test_a_write_without_an_origin_is_refused(dist):
    from nanometa_live.api.write_guard import CROSS_ORIGIN_SENTENCE
    app = _api(dist)
    client = _client(app)
    _page_cookie(client)
    _refused(client.post(WRITE), CROSS_ORIGIN_SENTENCE)
    assert app.state.writes == []


def test_a_null_origin_is_refused(dist):
    from nanometa_live.api.write_guard import CROSS_ORIGIN_SENTENCE
    app = _api(dist)
    client = _client(app)
    _page_cookie(client)
    _refused(_write(client, origin="null"), CROSS_ORIGIN_SENTENCE)
    assert app.state.writes == []


@pytest.mark.parametrize("host", ["evil.example:8050", "evil.example",
                                  "127.0.0.1:9999", "localhost"])
def test_an_unknown_host_is_refused(dist, host):
    # DNS rebinding: a name the attacker controls resolves to 127.0.0.1, so
    # the page and the server share an origin; the Host header still names it.
    from nanometa_live.api.write_guard import (
        LOOPBACK_SENTENCE, RESTART_SENTENCE)
    app = _api(dist)
    client = _client(app, origin=f"http://{host}")
    token = _page_cookie(_client(app))
    sentence = _refused(_write(client, origin=f"http://{host}",
                               Cookie=f"{_cookie()}={token}"))
    assert sentence not in (LOOPBACK_SENTENCE, RESTART_SENTENCE)
    assert app.state.writes == []


@pytest.mark.parametrize("name", ["127.0.0.1", "localhost", "[::1]"])
def test_localhost_127_and_ipv6_loopback_are_allowed(dist, name):
    app = _api(dist)
    origin = f"http://{name}:{PORT}"
    client = _client(app, origin=origin)
    _page_cookie(client)
    r = _write(client, origin=origin)
    assert r.status_code == 200, r.text
    assert app.state.writes == [1]


def test_allowed_hosts_are_the_loopback_names_with_the_port():
    from nanometa_live.api.write_guard import WriteGuard
    assert WriteGuard("0.0.0.0", 8123).allowed_hosts() == frozenset(
        {"127.0.0.1:8123", "localhost:8123", "[::1]:8123"})
    assert WriteGuard("127.0.0.1", 80).allowed_hosts() >= {"127.0.0.1",
                                                            "localhost", "[::1]"}


@pytest.mark.parametrize("bind", ["192.168.1.5", "0.0.0.0"])
def test_a_write_from_a_network_address_is_refused(dist, bind):
    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE, WriteGuard
    app = _api(dist, guard=WriteGuard(bind, PORT))
    origin = f"http://192.168.1.5:{PORT}"
    client = _client(app, origin=origin, peer=LAN_PEER)
    assert client.get("/api/v1/health").status_code == 200      # reads answer
    assert client.get("/v2/").status_code == 200
    # Even holding the token (taken from a loopback page) the write is refused.
    token = _page_cookie(_client(app))
    _refused(_write(client, origin=origin, Cookie=f"{_cookie()}={token}"),
             LOOPBACK_SENTENCE)
    assert LOOPBACK_SENTENCE == ("Changes can be made only on the machine "
                                 "running Nanometa Live.")
    assert app.state.writes == []


def test_the_comparison_is_constant_time(dist):
    app = _api(dist)
    client = _client(app)
    _page_cookie(client)
    calls = []
    real = hmac.compare_digest

    def record(a, b):
        calls.append((type(a), type(b)))
        return real(a, b)

    with patch("hmac.compare_digest", side_effect=record):
        assert _write(client).status_code == 200
    assert calls == [(bytes, bytes)]


@pytest.mark.parametrize("value", ["", "x" * 5000, "é", "a b", "\udcff"],
                         ids=["empty", "long", "non-ascii", "space", "surrogate"])
def test_a_malformed_cookie_is_refused_never_a_500(dist, value):
    from nanometa_live.api.write_guard import WriteGuard
    guard = WriteGuard("127.0.0.1", PORT)
    request = MagicMock()
    request.client.host = "127.0.0.1"
    request.headers = {"host": f"127.0.0.1:{PORT}", "origin": LOCAL}
    request.url.scheme = "http"
    request.cookies = {_cookie(): value}
    assert isinstance(guard.check(request), str)


def test_the_restart_sentence_is_verbatim():
    from nanometa_live.api.write_guard import RESTART_SENTENCE
    assert _cookie(8050) == "nanometa_write_8050"
    assert RESTART_SENTENCE == ("The server was restarted since this page was "
                                "loaded. Reload the page to continue.")


# --- reads and the fence -------------------------------------------------------

def _guarded(route):
    from nanometa_live.api.write_guard import require_write
    return any(d.call is require_write for d in route.dependant.dependencies)


def _api_routes(app):
    """Every /api/v1 route, including those of included routers (FastAPI
    0.165 nests an included router in ``app.routes`` as one object)."""
    from fastapi.routing import APIRoute

    def walk(routes):
        for r in routes:
            inner = getattr(r, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes)
            elif isinstance(r, APIRoute) and r.path.startswith("/api/v1"):
                yield r
    return list(walk(app.routes))


def test_get_routes_need_no_token(dist):
    from nanometa_live.api.app import create_api
    app = create_api(MagicMock(), MagicMock(), MagicMock(), frontend_dist=dist)
    routes = _api_routes(app)
    gets = [r for r in routes if r.methods <= {"GET", "HEAD"}]
    assert len(gets) >= 30
    assert not [r.path for r in gets if _guarded(r)]
    # A read from any origin, without a cookie and to any host, answers.
    client = TestClient(app, base_url="http://evil.example")
    r = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})
    assert r.status_code == 200


def test_every_api_write_route_takes_the_guard(dist):
    from nanometa_live.api.app import create_api
    production = create_api(MagicMock(), MagicMock(), MagicMock(),
                            frontend_dist=dist)
    writes = [r for r in _api_routes(production)
              if r.methods - {"GET", "HEAD"}]
    assert not [r.path for r in writes if not _guarded(r)]
    # The write routes of plans 4a to 4d, the Acknowledge and the on-demand
    # validation are among them.
    assert {"/api/v1/run/start", "/api/v1/run/stop", "/api/v1/config",
            "/api/v1/exports", "/api/v1/jobs/{job_id}/cancel",
            "/api/v1/alerts/acknowledge",
            "/api/v1/organisms/{taxid}/validate",
            "/api/v1/watchlist/lists/{list_id}",
            "/api/v1/watchlist/entries/enabled",
            "/api/v1/watchlist/entries/{entry_id}",
            "/api/v1/watchlist/custom",
            "/api/v1/watchlist/custom/{entry_id}",
            "/api/v1/watchlist/startup-note/dismiss",
            "/api/v1/watchlist/imports", "/api/v1/watchlist/verify",
            "/api/v1/watchlist/lookup"} <= {
        r.path for r in writes}
    # The fence detects both kinds, so an empty list above is not vacuous.
    test_app = _api(dist)

    @test_app.post("/api/v1/unguarded")
    def unguarded():
        return {}

    found = {r.path: _guarded(r) for r in _api_routes(test_app)
             if r.methods - {"GET", "HEAD"}}
    # The production write routes (plan 4a Task 6) are there too, guarded.
    assert {p: found[p] for p in (WRITE, "/api/v1/unguarded")} == {
        WRITE: True, "/api/v1/unguarded": False}


# --- /v2 answers only GET and HEAD (R9) ----------------------------------------

@pytest.fixture
def composed(dist, monkeypatch):
    """The whole server: the API with a bare Dash app mounted at "/"."""
    import dash
    from dash import html

    import nanometa_live.web as web
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.viewmodels.readiness import get_readiness_service

    monkeypatch.setattr(web, "dist_dir", lambda: dist)
    readiness = get_readiness_service()
    before = readiness.on_change
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    dash_app = dash.Dash(__name__)
    dash_app.layout = html.Div("bare")
    try:
        yield build_asgi_app(dash_app, backend, {"main_dir": str(dist)},
                             wsgi_workers=2, host="127.0.0.1", port=PORT)
    finally:
        readiness.on_change = before
        set_config_service(None)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@pytest.mark.parametrize("path", ["/v2", "/v2/", "/v2/dashboard",
                                  "/v2/assets/app-abc.js"])
def test_other_methods_on_v2_are_405_with_the_csp(composed, method, path):
    from nanometa_live.api.frontend import CSP
    r = _client(composed).request(method, path, headers={"Origin": LOCAL})
    assert r.status_code == 405
    assert r.headers["content-security-policy"] == CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["allow"] == "GET, HEAD"
    assert "_dash" not in r.text and _set_cookie(r) is None


def test_the_composed_server_takes_the_bind_port(composed):
    assert composed.state.write_guard.allowed_hosts() == frozenset(
        {f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"[::1]:{PORT}"})
    client = _client(composed)
    assert _set_cookie(client.get("/v2/")) is not None


# --- Dash's POST routes (R11) --------------------------------------------------

def _dash_app(bind_host=None):
    """A Dash app with one callback, and the same-origin check registered."""
    import dash
    from dash import Input, Output, dcc, html

    from nanometa_live.app.utils.same_origin import (
        register_same_origin_check, set_bind_host)

    app = dash.Dash(__name__)
    app.layout = html.Div([dcc.Input(id="in", value="a"), html.Div(id="out")])

    @app.callback(Output("out", "children"), Input("in", "value"))
    def echo(value):
        return f"echo {value}"

    register_same_origin_check(app.server)
    if bind_host is not None:
        set_bind_host(app.server, bind_host)
    return app


_CALLBACK = {"output": "out.children",
             "outputs": {"id": "out", "property": "children"},
             "inputs": [{"id": "in", "property": "value", "value": "b"}],
             "changedPropIds": ["in.value"], "state": []}


def _dash_post(app, host, origin):
    headers = {} if origin is None else {"Origin": origin}
    return app.server.test_client().post(
        "/_dash-update-component", json=_CALLBACK, headers=headers,
        base_url=f"http://{host}")


@pytest.mark.parametrize("bind,host", [
    (None, "127.0.0.1:8050"),
    (None, "localhost:8050"),
    (None, "[::1]:8050"),
    ("127.0.0.1", "localhost:8050"),
    ("192.168.1.5", "192.168.1.5:8050"),     # a page served to --host
    ("0.0.0.0", "192.168.1.5:8050"),         # a wildcard bind: any address
    ("::", "[fe80::1]:8050"),
    ("Nanometa-Box.local", "nanometa-box.local:8050"),
])
def test_a_same_origin_dash_post_still_works(bind, host):
    r = _dash_post(_dash_app(bind), host, f"http://{host}")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert "echo b" in r.get_data(as_text=True)


@pytest.mark.parametrize("bind,host,origin", [
    (None, "127.0.0.1:8050", "http://evil.example"),
    (None, "127.0.0.1:8050", "null"),
    (None, "127.0.0.1:8050", None),                    # no Origin at all
    (None, "127.0.0.1:8050", "http://127.0.0.1:9999"),
    (None, "127.0.0.1:8050", "https://127.0.0.1:8050"),
    (None, "evil.example:8050", "http://evil.example:8050"),   # DNS rebinding
    ("192.168.1.5", "192.168.1.6:8050", "http://192.168.1.6:8050"),
    ("192.168.1.5", "192.168.1.5:8050", "http://evil.example"),
    ("0.0.0.0", "evil.example:8050", "http://evil.example:8050"),
])
def test_a_cross_origin_dash_post_is_refused(bind, host, origin):
    from nanometa_live.app.utils.same_origin import DASH_REFUSAL
    r = _dash_post(_dash_app(bind), host, origin)
    assert r.status_code == 403
    assert r.get_data(as_text=True) == DASH_REFUSAL
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_dash_gets_are_not_checked():
    app = _dash_app()
    r = app.server.test_client().get(
        "/_dash-layout", headers={"Origin": "http://evil.example"},
        base_url="http://evil.example")
    assert r.status_code == 200


def test_the_dash_app_registers_the_check(tmp_path, sample_config, test_datasets):
    from nanometa_live.app.app import create_app
    from nanometa_live.app.utils.same_origin import DASH_REFUSAL
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    app = create_app(sample_config, str(tmp_path), backend)
    client = app.server.test_client()
    refused = client.post("/_dash-update-component", json=_CALLBACK,
                          headers={"Origin": "http://evil.example"},
                          base_url="http://127.0.0.1:8050")
    assert refused.status_code == 403
    assert refused.get_data(as_text=True) == DASH_REFUSAL
    allowed = client.post("/_dash-update-component", json=_CALLBACK,
                          headers={"Origin": "http://127.0.0.1:8050"},
                          base_url="http://127.0.0.1:8050")
    assert allowed.get_data(as_text=True) != DASH_REFUSAL


@pytest.mark.parametrize("env", [{"NANOMETA_SERVER": "werkzeug"}, {}])
def test_the_bind_host_reaches_the_dash_check_on_both_servers(monkeypatch, env):
    import flask

    from nanometa_live.app import __main__ as entry
    from nanometa_live.app.utils.same_origin import BIND_HOST_KEY

    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    app = MagicMock()
    app.server = flask.Flask(__name__)
    with patch("nanometa_live.api.server.serve") as serve, \
            patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(app, host="192.168.1.5", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    assert app.server.config[BIND_HOST_KEY] == "192.168.1.5"
    assert app.run.called or serve.called


# --- the peer address and the cookie name (review of Task 2) -------------------

def test_a_lan_peer_with_a_forged_loopback_host_is_refused(dist):
    # Under a --host bind any machine on the network can send Host and
    # Origin of its choosing; only the peer address says where it is.
    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE, WriteGuard
    app = _api(dist, guard=WriteGuard("0.0.0.0", PORT))
    lan = _client(app, peer=LAN_PEER)                 # Host 127.0.0.1:8050
    r = lan.get("/v2/")
    assert r.status_code == 200 and _set_cookie(r) is None
    token = _page_cookie(_client(app))
    _refused(_write(lan, Cookie=f"{_cookie()}={token}"), LOOPBACK_SENTENCE)
    assert app.state.writes == []


@pytest.mark.parametrize("peer", [("127.0.0.1", 1), ("127.8.9.10", 1),
                                  ("::1", 1), ("::ffff:127.0.0.1", 1)])
def test_loopback_peers_are_allowed(dist, peer):
    app = _api(dist)
    client = _client(app, peer=peer)
    _page_cookie(client)
    assert _write(client).status_code == 200
    assert app.state.writes == [1]


@pytest.mark.parametrize("peer", [None, "testclient", "", "::ffff:192.168.1.9",
                                  "10.0.0.1", "fe80::1"])
def test_a_request_without_a_loopback_peer_is_refused(peer):
    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE, WriteGuard
    guard = WriteGuard("127.0.0.1", PORT)
    request = MagicMock()
    request.client = None if peer is None else MagicMock(host=peer)
    request.headers = {"host": f"127.0.0.1:{PORT}", "origin": LOCAL}
    request.url.scheme = "http"
    request.cookies = {}
    assert guard.check(request) == LOOPBACK_SENTENCE
    assert not guard.may_receive_token(request)


def test_two_instances_on_one_host_keep_their_own_cookies(dist):
    # A browser keeps cookies per host name, not per port: two instances
    # on 127.0.0.1 (the three-port demo kit) must not overwrite each
    # other's token.
    from http.cookies import SimpleCookie
    first, second = _api(dist, port=8061), _api(dist, port=8062)
    browser = {}                                  # one jar for 127.0.0.1
    for app, port in ((first, 8061), (second, 8062)):
        r = _client(app, origin=f"http://127.0.0.1:{port}").get("/v2/")
        for name, morsel in SimpleCookie(r.headers["set-cookie"]).items():
            browser[name] = morsel.value
    assert len(browser) == 2
    sent = "; ".join(f"{k}={v}" for k, v in browser.items())
    for app, port in ((first, 8061), (second, 8062)):
        origin = f"http://127.0.0.1:{port}"
        client = TestClient(app, base_url=origin, client=LOOPBACK_PEER)
        r = client.post(WRITE, headers={"Origin": origin, "Cookie": sent})
        assert r.status_code == 200, r.text
        assert app.state.writes == [1]


# --- the machine's own names under a wildcard bind (final fix wave, S-I1) ---
#
# Under --host 0.0.0.0 a field laptop is opened as http://fieldlaptop.local:8050
# as often as by its address. Dash refused every POST from such a page with a
# 403 the page never shows: the layout appeared and nothing updated. The
# machine's own names (socket.gethostname(), its ".local" form and
# socket.getfqdn()) are names an attacker's DNS cannot make the browser send
# as the page's own Host, so accepting them leaves the rebinding defence as
# it was. The API's writes stay loopback-only.

@pytest.fixture
def machine_named(monkeypatch):
    import socket

    from nanometa_live.app.utils import same_origin
    monkeypatch.setattr(socket, "gethostname", lambda: "FieldLaptop")
    monkeypatch.setattr(socket, "getfqdn",
                        lambda name="": "fieldlaptop.lab.example")
    same_origin.machine_names.cache_clear()
    same_origin._logged.clear()
    yield
    same_origin.machine_names.cache_clear()
    same_origin._logged.clear()


@pytest.mark.parametrize("bind", ["0.0.0.0", "::"])
@pytest.mark.parametrize("host", ["fieldlaptop:8050", "FieldLaptop.local:8050",
                                  "fieldlaptop.lab.example:8050"])
def test_the_machines_own_names_reach_dash_under_a_wildcard_bind(
        machine_named, bind, host):
    r = _dash_post(_dash_app(bind), host, f"http://{host}")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert "echo b" in r.get_data(as_text=True)


@pytest.mark.parametrize("bind,host,origin", [
    # A specific --host accepts that value only, not the machine's names.
    ("192.168.1.5", "fieldlaptop.local:8050", "http://fieldlaptop.local:8050"),
    (None, "fieldlaptop.local:8050", "http://fieldlaptop.local:8050"),
    # Under a wildcard bind any other name is still a rebinding candidate.
    ("0.0.0.0", "evil.example:8050", "http://evil.example:8050"),
    ("0.0.0.0", "fieldlaptop.evil.example:8050",
     "http://fieldlaptop.evil.example:8050"),
    # The machine's name with another page's Origin is still refused.
    ("0.0.0.0", "fieldlaptop.local:8050", "http://evil.example"),
])
def test_other_names_stay_refused(machine_named, bind, host, origin):
    from nanometa_live.app.utils.same_origin import DASH_REFUSAL
    r = _dash_post(_dash_app(bind), host, origin)
    assert r.status_code == 403
    assert r.get_data(as_text=True) == DASH_REFUSAL


@pytest.mark.parametrize("failing", ["gethostname", "getfqdn"])
def test_a_name_the_resolver_cannot_encode_is_left_out(monkeypatch, failing):
    # getfqdn() -> gethostbyaddr() raises UnicodeError for a host name with a
    # label longer than 63 characters or an empty label; under a wildcard
    # bind that was raised from set_bind_host at start-up.
    import socket

    from nanometa_live.app.utils import same_origin

    def refuse(*_args, **_kwargs):
        raise UnicodeError("label too long")

    monkeypatch.setattr(socket, "gethostname", lambda: "fieldlaptop")
    monkeypatch.setattr(socket, "getfqdn",
                        lambda name="": "fieldlaptop.lab.example")
    monkeypatch.setattr(socket, failing, refuse)
    same_origin.machine_names.cache_clear()
    try:
        names = same_origin.machine_names()
    finally:
        same_origin.machine_names.cache_clear()
    if failing == "getfqdn":
        assert names == {"fieldlaptop", "fieldlaptop.local"}
    else:
        assert names == {"fieldlaptop.lab.example"}


def test_an_api_write_by_the_machines_name_reads_the_loopback_sentence(
        machine_named, dist):
    # The API's writes stay loopback-only; the machine's name under a
    # wildcard bind is answered as a network address, not as an unknown name.
    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE, WriteGuard
    guard = WriteGuard("0.0.0.0", PORT)
    request = MagicMock()
    request.client.host = "127.0.0.1"
    request.headers = {"host": f"fieldlaptop.local:{PORT}",
                       "origin": f"http://fieldlaptop.local:{PORT}"}
    assert guard.check(request) == LOOPBACK_SENTENCE


def test_a_refused_dash_post_is_logged_once_per_host_with_the_reason(
        machine_named, caplog):
    import logging
    app = _dash_app("0.0.0.0")
    with caplog.at_level(logging.WARNING,
                         logger="nanometa_live.app.utils.same_origin"):
        for origin in ("http://proxy.example:8050", "http://other.example"):
            assert _dash_post(app, "proxy.example:8050",
                              origin).status_code == 403
        assert _dash_post(app, "fieldlaptop.local:8050",
                          "http://evil.example").status_code == 403
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 2, lines
    unknown, cross = lines
    assert "proxy.example" in unknown
    assert "fieldlaptop.local" in unknown       # the names that are accepted
    assert "reverse proxy" in unknown and "Host and Origin" in unknown
    assert "Origin" in cross and "evil.example" in cross


# --- the refusal's code (final fix wave, F-M1) ----------------------------------
#
# The page offered Reload under every 403, also under the loopback sentence,
# where reloading cannot help. The refusal now carries a code and whether a
# reload can help, decided here.

def test_a_refusal_names_its_cause_and_whether_a_reload_can_help(dist):
    from nanometa_live.api.write_guard import (
        CROSS_ORIGIN_SENTENCE, LOOPBACK_SENTENCE, NO_TOKEN_SENTENCE,
        RESTART_SENTENCE, UNKNOWN_HOST_SENTENCE)
    app = _api(dist)
    name = _cookie()
    cases = [
        (_write(_client(app)), NO_TOKEN_SENTENCE, "token", True),
        (_client(app).post(WRITE, headers={
            "Origin": LOCAL, "Cookie": f"{name}={'x' * 43}"}),
         RESTART_SENTENCE, "restart", True),
        (_write(_client(app), origin="http://evil.example"),
         CROSS_ORIGIN_SENTENCE, "origin", False),
        (_client(app).post(WRITE, headers={
            "Origin": "http://evil.example:8050",
            "Host": "evil.example:8050"}),
         UNKNOWN_HOST_SENTENCE, "host", False),
        (_write(_client(app, peer=LAN_PEER)), LOOPBACK_SENTENCE, "loopback",
         False),
    ]
    for response, sentence, code, reload in cases:
        _refused(response, sentence)
        assert response.json() == {"detail": sentence, "code": code,
                                   "reload": reload}, code
    assert app.state.writes == []


def test_the_refusal_body_is_in_the_schema(dist):
    schema = _api(dist).openapi()
    for path in ("/api/v1/run/start", "/api/v1/run/stop", "/api/v1/exports",
                 "/api/v1/jobs/{job_id}/cancel"):
        ref = schema["paths"][path]["post"]["responses"]["403"]["content"][
            "application/json"]["schema"]["$ref"]
        model = schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]
        assert set(model["properties"]) == {"detail", "code", "reload"}
    from typing import get_args

    from nanometa_live.api.models.run_control import WriteRefusalCode
    from nanometa_live.api.write_guard import REFUSAL_CODES
    assert set(get_args(WriteRefusalCode)) == set(REFUSAL_CODES.values())
