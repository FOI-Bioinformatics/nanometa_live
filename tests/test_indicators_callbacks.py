"""Callback tests for app/callbacks/indicators.py (live indicator, stale warning,
last-update tracking, toast rendering)."""

import datetime
import json
import time
from unittest.mock import MagicMock

import pytest
from dash import Dash
import dash_bootstrap_components as dbc

from nanometa_live.app.callbacks.indicators import register_indicators
from dash_test_utils import get_callback_fn, ctx_with


@pytest.fixture(scope="module")
def ind_app():
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP], suppress_callback_exceptions=True)
    register_indicators(app, MagicMock())
    return app


# --------------------------------------------------------------------------- #
# update_live_indicator
# --------------------------------------------------------------------------- #

def test_live_indicator_running(ind_app):
    fn = get_callback_fn(ind_app, "live-indicator-dot")
    dot, text, label = fn({"running": True}, {"ts": time.time()}, {})
    assert dot == "live-indicator-dot"
    assert text == "LIVE"
    assert label.startswith("Updated:")


def test_live_indicator_viz_only(ind_app):
    fn = get_callback_fn(ind_app, "live-indicator-dot")
    dot, text, label = fn({}, None, {"visualization_only": True})
    assert "offline" in dot
    assert text == "View Only"
    assert label == "no data yet"   # no fingerprint ts


def test_live_indicator_completed_and_standby(ind_app):
    fn = get_callback_fn(ind_app, "live-indicator-dot")
    _, text_done, _ = fn({"completed": True}, {"ts": time.time()}, {})
    assert text_done == "Complete"
    _, text_standby, _ = fn({}, None, {})
    assert text_standby == "Standby"


# --------------------------------------------------------------------------- #
# update_stale_data_warning
# --------------------------------------------------------------------------- #

def test_stale_warning_is_clientside(ind_app):
    """Clientside since round 2; see test_deep_callbacks for the rationale
    and the invariant pin."""
    spec = next(
        (s for key, s in ind_app.callback_map.items()
         if "stale-data-warning.style" in key), None)
    assert spec is not None
    assert "callback" not in spec  # clientside specs carry no server fn


# --------------------------------------------------------------------------- #
# track_last_update_time
# --------------------------------------------------------------------------- #

def test_track_last_update_time(ind_app, tmp_path):
    fn = get_callback_fn(ind_app, "last-update-time")
    assert fn({"ts": 1}, None) is None                         # no config
    assert fn({"ts": 1}, {"results_output_directory": "/nope"}) is None
    stamp = fn({"ts": 1}, {"results_output_directory": str(tmp_path)})
    assert isinstance(stamp, str)
    datetime.datetime.fromisoformat(stamp)                     # parseable ISO


# --------------------------------------------------------------------------- #
# display_toast
# --------------------------------------------------------------------------- #
# One renderer per channel, each answering with a Patch that appends: with
# one renderer taking both channels, dash-renderer dropped the in-flight
# answer when the second channel fired, and an answer built on State
# replaced a concurrent one's toast (plan 4a Task 9).

from dash import Patch, no_update
from plotly.utils import PlotlyJSONEncoder

from dash_test_utils import apply_list_patch


def _toast_texts(nodes):
    """Title and message of each rendered toast node."""
    texts = []
    for node in nodes:
        content = node.children[1].children
        texts.append((content[0].children,
                      content[1].children if content[1] is not None else ""))
    return texts


def _toast_fn(app):
    return get_callback_fn(app, "toast-container", input_contains="toast-message")


def _notification_fn(app):
    return get_callback_fn(app, "toast-container", input_contains="notification-trigger")


def test_display_toast_adds_toast(ind_app):
    result = _toast_fn(ind_app)({"type": "success", "title": "Done", "message": "ok"}, [])
    assert isinstance(result, Patch)
    assert _toast_texts(apply_list_patch([], result)) == [("Done", "ok")]


def test_display_toast_noop_without_payload(ind_app):
    assert _toast_fn(ind_app)(None, []) is no_update
    assert _notification_fn(ind_app)({}, []) is no_update


STOP_OUTCOME = {"title": "Analysis Stopped", "message": "Pipeline stopped",
                "color": "success"}
RUN_END = {"type": "warning", "title": "Analysis Stopped",
           "message": "Run 9 was stopped before it finished. Results are partial."}


def test_each_toast_channel_has_its_own_renderer(ind_app):
    """dash-renderer keeps only the newest execution of a callback: with one
    renderer taking both channels, the status update that ends a run fired
    it twice (``surface_backend_transition`` on notification-trigger,
    ``auto_navigate_on_completion`` on toast-message) and the in-flight
    answer was dropped. In the browser that lost "was stopped before it
    finished" in 1 of 6 Stops, and the stop's outcome in 7 of 8 once the
    answers were Patches (Correction R4)."""
    channels = {"toast-message", "notification-trigger"}
    for cb_id, spec in ind_app.callback_map.items():
        if "toast-container.children" not in cb_id:
            continue
        inputs = {i["id"] for i in spec["inputs"]}
        assert len(inputs & channels) == 1, (cb_id, inputs)
    assert _toast_fn(ind_app) is not _notification_fn(ind_app)


def test_two_answers_in_flight_both_reach_the_container(ind_app):
    """Both renderers read the same State; each answer appends to the
    container as it is when the answer arrives, in either order."""
    shown = [{"props": {"id": "toast-1"}, "type": "Div", "namespace": "dash_html_components"}]
    first = _notification_fn(ind_app)(STOP_OUTCOME, shown)
    second = _toast_fn(ind_app)(RUN_END, shown)
    for order in ((first, second), (second, first)):
        container = list(shown)
        for answer in order:
            container = apply_list_patch(container, answer)
        assert len(container) == 3
        assert set(_toast_texts(container[1:])) == {
            ("Analysis Stopped", "Pipeline stopped"),
            ("Analysis Stopped", RUN_END["message"]),
        }


def test_the_container_keeps_at_most_ten_toasts(ind_app):
    shown = [{"props": {"id": f"toast-{i}"}} for i in range(10)]
    result = _toast_fn(ind_app)({"type": "info", "title": "Eleventh", "message": "x"}, shown)
    container = apply_list_patch(shown, result)
    assert len(container) == 10
    assert container[0]["props"]["id"] == "toast-1"
    assert _toast_texts(container[-1:]) == [("Eleventh", "x")]


def test_a_second_tab_shows_the_toast_the_first_tab_showed(ind_app):
    """The coalescing of identical toasts belongs to the tab: kept for the
    whole process, it dropped the stop announcement in every tab but the
    first to render it within 5 s (Correction R4, two Dash tabs)."""
    first_tab = _toast_fn(ind_app)(RUN_END, [])
    second_tab = _toast_fn(ind_app)(RUN_END, [])
    assert _toast_texts(apply_list_patch([], first_tab)) == [
        ("Analysis Stopped", RUN_END["message"])]
    assert _toast_texts(apply_list_patch([], second_tab)) == [
        ("Analysis Stopped", RUN_END["message"])]


def test_a_burst_of_identical_toasts_in_one_tab_is_shown_once(ind_app):
    fn = _toast_fn(ind_app)
    payload = {"type": "info", "title": "Validated", "message": "3/3"}
    first = fn(payload, [])
    shown = [node.to_plotly_json() for node in apply_list_patch([], first)]
    shown = json.loads(json.dumps(shown, cls=PlotlyJSONEncoder))
    assert fn(payload, shown) is no_update
    assert _notification_fn(ind_app)({**payload, "color": "info"}, shown) is no_update
    other = fn({**payload, "message": "2/3"}, shown)
    assert _toast_texts(apply_list_patch([], other)) == [("Validated", "2/3")]


def test_an_error_toast_is_drawn_as_danger(ind_app):
    """``emit_analyze_error_toast`` writes ``"type": "error"``, the only
    announcement of a crashed run since plan 4a Task 9; with no icon or CSS
    for "error" it was drawn as an info toast (final fix wave, S-M1)."""
    result = _toast_fn(ind_app)(
        {"type": "error", "title": "Analysis error", "message": "boom"}, [])
    node = apply_list_patch([], result)[0]
    props = node.to_plotly_json()["props"] if hasattr(node, "to_plotly_json") else node["props"]
    assert props["className"] == "toast-notification toast-danger"
    icon = props["children"][0]
    icon_class = icon.className if hasattr(icon, "className") else icon["props"]["className"]
    assert "bi-x-circle-fill" in icon_class and "text-danger" in icon_class
