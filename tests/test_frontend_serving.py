"""The server serves the built interface at /v2 and nothing outside it."""

import os
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from nanometa_live.web import BUILD_COMMAND, frontend_built

pytestmark = pytest.mark.integration

INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "site" / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX)
    (d / "assets" / "app-abc.js").write_text("console.log(1)")
    (d / "assets" / "inter-xyz.woff2").write_bytes(b"wOF2")
    (d / "assets" / "style-abc.css").write_text("body{}")
    (d / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (d / "assets" / "sub").mkdir()
    (tmp_path / "site" / "secret.txt").write_text("OUTSIDE-SECRET")
    return d


def _api(dist):
    from nanometa_live.api.app import create_api
    return create_api(MagicMock(), MagicMock(), MagicMock(),
                      frontend_dist=dist)


@pytest.fixture
def client(dist):
    return TestClient(_api(dist))


@pytest.fixture
def client_without_build(tmp_path):
    return TestClient(_api(tmp_path / "absent"))


def _csp():
    from nanometa_live.api.frontend import CSP
    return CSP


@pytest.mark.parametrize("path", ["/v2", "/v2/", "/v2/dashboard", "/v2/a/b/c"])
def test_any_page_path_gets_the_app(client, path):
    r = client.get(path)
    assert r.status_code == 200 and '<div id="root">' in r.text
    assert r.headers["content-security-policy"] == _csp()
    assert r.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/v2/", "/v2/assets/app-abc.js"])
def test_head_is_answered_here_not_by_the_mount(client, path):
    r = client.head(path)
    assert r.status_code == 200
    assert r.headers["content-security-policy"] == _csp()


def test_v2_csp_allows_same_origin_frames_only(client):
    """The plan 2 policy plus exactly ``frame-src 'self'``, for the embedded
    MultiQC report (served from this origin under the report sandbox)."""
    assert _csp() == ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                      "img-src 'self' data:; frame-src 'self'")
    assert client.get("/v2").headers["content-security-policy"] == _csp()


def test_a_built_file_is_served_as_itself(client):
    r = client.get("/v2/assets/app-abc.js")
    assert r.status_code == 200 and r.text == "console.log(1)"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["content-security-policy"] == _csp()


@pytest.mark.parametrize("path", [
    "/v2/../site/secret.txt",
    "/v2/%2e%2e/secret.txt",
    "/v2/%2e%2e/%2e%2e/etc/passwd",
    "/v2/assets/../../secret.txt",
    "/v2/assets/%2e%2e/%2e%2e/secret.txt",
    "/v2/..%2fsecret.txt",
    "/v2/assets/..%2f..%2fsecret.txt",
    "/v2//etc/passwd",
    "/v2/%2fetc/passwd",
    "/v2/..\\secret.txt",
    "/v2/assets/..\\..\\secret.txt",
])
def test_no_path_reaches_a_file_outside_the_build(client, path):
    r = client.get(path)
    assert "OUTSIDE-SECRET" not in r.text and "root:" not in r.text
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert '<div id="root">' in r.text
    if r.url.path.startswith("/v2"):    # the client resolves "/v2/../x" itself
        assert r.headers["content-security-policy"] == _csp()


def test_a_symlink_pointing_outside_is_refused(client, dist):
    os.symlink(dist.parent / "secret.txt", dist / "assets" / "link.js")
    r = client.get("/v2/assets/link.js")
    assert r.status_code == 404 and "OUTSIDE-SECRET" not in r.text
    os.symlink(dist.parent / "secret.txt", dist / "link.txt")
    r = client.get("/v2/link.txt")
    assert "OUTSIDE-SECRET" not in r.text


def test_a_directory_is_never_listed(client):
    assert client.get("/v2/assets/sub").status_code == 404
    r = client.get("/v2/assets")
    assert r.status_code == 404 or '<div id="root">' in r.text
    assert "app-abc.js" not in client.get("/v2/assets/").text


def test_a_missing_asset_is_404_not_the_app(client):
    r = client.get("/v2/assets/nope.js")
    assert r.status_code == 404 and '<div id="root">' not in r.text
    assert r.headers["content-security-policy"] == _csp()


def test_missing_build_names_the_command(client_without_build):
    for path in ("/v2", "/v2/", "/v2/assets/x.js", "/v2/dashboard"):
        r = client_without_build.get(path)
        assert r.status_code == 404 and BUILD_COMMAND in r.text
        assert r.headers["content-security-policy"] == _csp()


def test_api_is_unaffected(client):
    assert client.get("/api/v1/health").status_code == 200


def test_no_swagger_page_is_served(client):
    assert "swagger" not in client.get("/docs").text.lower()
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_v2_routes_are_not_in_the_schema(client):
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith("/v2")]


def test_v2_is_not_swallowed_by_a_mount_at_root(dist):
    """The routes are registered before a mount at "/", which matches all."""
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    app = _api(dist)
    app.mount("/", Starlette(routes=[Route(
        "/{p:path}", lambda r: PlainTextResponse("mounted"))]))
    c = TestClient(app)
    assert '<div id="root">' in c.get("/v2/").text
    assert c.get("/api/v1/health").status_code == 200
    assert c.get("/").text == "mounted"


def test_real_server_keeps_dash_at_root(tmp_path, sample_config, test_datasets,
                                        dist, monkeypatch):
    import nanometa_live.web as web
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.app.app import create_app

    monkeypatch.setattr(web, "dist_dir", lambda: dist)
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    try:
        dash_app = create_app(sample_config, str(tmp_path), backend)
        with TestClient(build_asgi_app(dash_app, backend, sample_config)) as c:
            assert '<div id="root">' in c.get("/v2/").text
            assert "_dash-config" in c.get("/").text
    finally:
        set_config_service(None)


def _has_href(component, href):
    found = []

    def walk(c):
        if getattr(c, "href", None) == href:
            found.append(c)
        kids = getattr(c, "children", None)
        if isinstance(kids, (list, tuple)):
            for k in kids:
                walk(k)
        elif kids is not None:
            walk(kids)
    walk(component)
    return bool(found)


def test_header_link_only_with_a_build():
    from nanometa_live.app.components.header import create_header
    assert _has_href(create_header(new_interface_link=True), "/v2/")
    assert not _has_href(create_header(), "/v2/")


def test_frontend_built_follows_index_html(tmp_path):
    assert not frontend_built(tmp_path)
    (tmp_path / "index.html").write_text(INDEX)
    assert frontend_built(tmp_path)


IMMUTABLE = "public, max-age=31536000, immutable"


def test_only_hashed_assets_get_the_long_cache(client):
    assert client.get("/v2/assets/app-abc.js").headers["cache-control"] == IMMUTABLE
    for path in ("/v2/index.html", "/v2/favicon.svg"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.headers["cache-control"] == "no-cache", path
        assert r.headers["content-security-policy"] == _csp()


@pytest.mark.parametrize("path,kind", [
    ("/v2/assets/style-abc.css", "text/css"),
    ("/v2/assets/inter-xyz.woff2", "font/woff2"),
    ("/v2/favicon.svg", "image/svg+xml"),
    ("/v2/assets/app-abc.js", "javascript"),
])
def test_content_types(client, path, kind):
    assert kind in client.get(path).headers["content-type"]


@pytest.mark.parametrize("path", [
    "/v2/" + "a" * 300,
    "/v2/" + "a" * 300 + ".js",
    "/v2/assets/" + "b" * 300,
    "/v2/" + "/".join(["d"] * 2000),
    "/v2/assets/" + "/".join(["d"] * 2000),
])
def test_an_unresolvable_path_is_never_a_500(client, dist, path, caplog):
    r = client.get(path)
    assert r.status_code in (200, 404)
    assert r.headers["content-security-policy"] == _csp()
    if "/assets/" in path:
        assert r.status_code == 404
    else:
        assert '<div id="root">' in r.text
    assert not [x for x in caplog.records if x.exc_info]
