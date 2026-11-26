from pathlib import Path
import pytest
from unittest.mock import MagicMock
from dash import Dash

pytestmark = pytest.mark.unit

ASSET = (Path(__file__).resolve().parents[1]
         / "nanometa_live" / "app" / "assets" / "sse_client.js")


def _inputs_by_output(app):
    found = {}
    for key, spec in app.callback_map.items():
        ids = [i["id"] for i in spec["inputs"]]
        found[key] = ids
    return found


def test_only_the_two_status_callbacks_take_sse_tick():
    from nanometa_live.app.callbacks.status import register_status
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_status(app, MagicMock())
    takers = sorted(k for k, ids in _inputs_by_output(app).items()
                    if "sse-tick" in ids)
    assert takers == ["backend-status.data", "results-fingerprint.data"]


def test_the_interval_is_still_an_input_of_both():
    from nanometa_live.app.callbacks.status import register_status
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_status(app, MagicMock())
    inputs = _inputs_by_output(app)
    assert "update-interval" in inputs["backend-status.data"]
    assert "update-interval" in inputs["results-fingerprint.data"]


def test_the_layout_holds_the_store(tmp_path, sample_config, test_datasets):
    from nanometa_live.app.app import create_app
    app = create_app(sample_config, str(tmp_path), MagicMock())
    assert "sse-tick" in str(app.layout)


def test_no_other_callback_in_the_whole_app_takes_sse_tick(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.app.app import create_app
    app = create_app(sample_config, str(tmp_path), MagicMock())
    takers = sorted(k for k, ids in _inputs_by_output(app).items()
                    if "sse-tick" in ids)
    assert takers == ["backend-status.data", "results-fingerprint.data"]


def test_the_client_shares_one_stream():
    text = ASSET.read_text()
    for needle in ("/api/v1/events", "navigator.locks", "BroadcastChannel",
                   "dash_clientside.set_props", "sse-tick"):
        assert needle in text


def test_the_client_does_not_poll_or_retry_by_itself():
    text = ASSET.read_text()
    assert "setInterval(" not in text
    assert text.count("new EventSource(") <= 1
    assert "fetch(" not in text
