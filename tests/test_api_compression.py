"""Responses are compressed for other computers only."""
import gzip
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse, StreamingResponse

from nanometa_live.api.compression import RemoteGZipMiddleware

pytestmark = pytest.mark.unit

ROWS = {"rows": [{"name": "Francisella tularensis", "reads": n}
                 for n in range(500)]}


@pytest.fixture
def client_at():
    api = FastAPI()

    @api.get("/large")
    def large():
        return JSONResponse(ROWS)

    @api.get("/small")
    def small():
        return JSONResponse({"a": 1})

    @api.get("/events")
    def events():
        return StreamingResponse(iter(["data: 1\n\n", "data: 2\n\n"]),
                                 media_type="text/event-stream")

    api.add_middleware(RemoteGZipMiddleware)
    return lambda host: TestClient(api, client=(host, 50000))


def _raw(client, path, encoding="gzip"):
    with client.stream("GET", path,
                       headers={"Accept-Encoding": encoding}) as r:
        return r.headers, b"".join(r.iter_raw())


def test_another_computer_gets_a_compressed_answer(client_at):
    headers, body = _raw(client_at("192.168.1.20"), "/large")
    assert headers["content-encoding"] == "gzip"
    assert "accept-encoding" in headers["vary"].lower()
    assert int(headers["content-length"]) == len(body)
    assert len(body) < len(json.dumps(ROWS)) / 5
    assert json.loads(gzip.decompress(body)) == ROWS


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_this_machine_gets_it_as_it_is(client_at, host):
    headers, body = _raw(client_at(host), "/large")
    assert "content-encoding" not in headers and json.loads(body) == ROWS


def test_a_client_that_takes_no_gzip_and_a_small_answer_are_left_alone(client_at):
    client = client_at("192.168.1.20")
    assert "content-encoding" not in _raw(client, "/large", "identity")[0]
    assert "content-encoding" not in _raw(client, "/small")[0]


def test_the_event_stream_is_never_compressed(client_at):
    headers, body = _raw(client_at("192.168.1.20"), "/events")
    assert "content-encoding" not in headers
    assert body == b"data: 1\n\ndata: 2\n\n"


def test_the_composed_server_puts_everything_behind_it(sample_config, tmp_path):
    """The API, the React page and the Dash mount alike: the middleware is
    added after the mount at "/"."""
    import dash
    from dash import html
    from nanometa_live.api.server import build_asgi_app
    app = dash.Dash(__name__)
    app.layout = html.Div("x")
    asgi = build_asgi_app(app, _Backend(), dict(sample_config))
    assert any(m.cls is RemoteGZipMiddleware for m in asgi.user_middleware)


class _Backend:
    config: dict = {}

    def get_status(self):
        return {"running": False}

    def on_transition(self, _hook):
        pass
