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


# The Web Locks API exists only in a secure context (https, or http on a
# loopback address). On http://<LAN address> each tab would hold its own
# stream, and six tabs would take every connection the browser allows to
# the origin; there the client opens no stream and the polling interval
# drives the page, as before the stream existed.
_FALLBACK_BRANCH = "if (!('locks' in navigator) || !('BroadcastChannel' in window)) {"


def _fallback_branch_text():
    text = ASSET.read_text()
    start = text.index(_FALLBACK_BRANCH)
    end = text.index("}", start + len(_FALLBACK_BRANCH))
    return text[start:end]


def test_without_locks_or_a_channel_the_client_opens_no_stream():
    branch = _fallback_branch_text()
    assert "return;" in branch
    assert "openSource(" not in branch
    assert "EventSource" not in branch


_NODE_HARNESS = r'''
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const secure = process.argv[3] === "secure";
let opened = 0;
const ctx = {
    setTimeout: setTimeout, Date: Date,
    EventSource: function () { opened++; this.addEventListener = function () {}; },
    navigator: {},
};
if (secure) {
    ctx.navigator.locks = {request: function (name, cb) { cb(); }};
    ctx.BroadcastChannel = function () { this.postMessage = function () {}; };
}
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
console.log(opened);
'''


@pytest.mark.parametrize("context,expected", [("insecure", "0"), ("secure", "1")])
def test_streams_opened_by_context_in_node(tmp_path, context, expected):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "harness.js"
    harness.write_text(_NODE_HARNESS)
    out = subprocess.run([node, str(harness), str(ASSET), context],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == expected


def _js_list(name):
    import re
    text = ASSET.read_text()
    m = re.search(r"var " + name + r" = (\[.*?\]|\{.*?\});", text, re.DOTALL)
    assert m, name
    return re.findall(r"'([a-z.]+)'", m.group(1))


def test_readiness_changed_is_forwarded_but_is_not_a_refresh():
    # The stream is shared with other clients through the channel, so the
    # tab holding it must listen for readiness.changed; the Dash Stores
    # do not need a refresh for it (their readiness callbacks poll the
    # service), so it must not bump sse-tick.
    assert "readiness.changed" in _js_list("TYPES")
    assert "readiness.changed" not in _js_list("REFRESH")
    assert "verdict.changed" in _js_list("REFRESH")


def test_config_changed_is_forwarded_but_is_not_a_refresh():
    # A React tab of the same browser may not hold the stream, so the Dash
    # tab that holds it must listen for config.changed and relay it. It must
    # not bump sse-tick: that would run compute_results_fingerprint, which
    # walks the results tree, on every watchlist toggle ("the fingerprint
    # keys on results-dir-path, not app-config"); the Dash tabs follow a
    # configuration or watchlist change through their own Stores.
    assert "config.changed" in _js_list("TYPES")
    assert "config.changed" not in _js_list("REFRESH")


def test_job_events_are_forwarded_but_are_not_a_refresh():
    # A React tab may follow a job while a Dash tab holds the stream, so the
    # holder must listen for job.progress and job.done and relay them. They
    # must not bump sse-tick: a write would run compute_results_fingerprint,
    # which walks the results tree, up to four times a second while a job
    # reports progress. The run's own change reaches Dash as run.status;
    # job.done only marks the tab's job-announced Store, which the
    # preparation follow gate reads (plan 4e Task 11b).
    for job_type in ("job.progress", "job.done"):
        assert job_type in _js_list("TYPES")
        assert job_type not in _js_list("REFRESH")


@pytest.mark.parametrize("event_type", ["job.progress", "job.done"])
def test_the_holder_relays_a_job_event_without_a_refresh(tmp_path, event_type):
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "relay.js"
    harness.write_text(_NODE_RELAY_HARNESS)
    out = subprocess.run([node, str(harness), str(ASSET), event_type],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"posted": [event_type], "ticks": 0}


_NODE_RELAY_HARNESS = r'''
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const type = process.argv[3];
const listeners = {}, posted = [];
let ticks = 0;
const ctx = {
    setTimeout: setTimeout, Date: Date,
    EventSource: function () {
        this.addEventListener = function (t, fn) { listeners[t] = fn; };
    },
    navigator: {locks: {request: function (name, cb) { cb(); }}},
    BroadcastChannel: function () {
        this.postMessage = function (m) { posted.push(m); };
    },
    // Only sse-tick writes are counted: config.changed writes the tab's
    // config-version Store, which is not a refresh (plan 4b, Task 6).
    dash_clientside: {set_props: function (id) { if (id === 'sse-tick') { ticks++; } }},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
listeners[type]();
setTimeout(function () {
    console.log(JSON.stringify({posted: posted, ticks: ticks}));
}, 600);
'''


def test_an_acknowledgement_is_forwarded_but_is_not_a_refresh():
    # A React tab of the same browser may not hold the stream. No result
    # changed, so nothing walks the results tree for it; the tab follows the
    # log through its acknowledgements-announced Store.
    assert "alerts.acknowledged" in _js_list("TYPES")
    assert "alerts.acknowledged" not in _js_list("REFRESH")


@pytest.mark.parametrize("event_type,ticks", [
    ("config.changed", 0), ("alerts.acknowledged", 0), ("verdict.changed", 1)])
def test_the_holder_relays_an_event_and_bumps_only_for_a_refresh(
        tmp_path, event_type, ticks):
    # The tab holding the stream posts every listed type on the channel;
    # only a REFRESH type writes sse-tick. verdict.changed is the control
    # that shows the harness sees a write.
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "relay.js"
    harness.write_text(_NODE_RELAY_HARNESS)
    out = subprocess.run([node, str(harness), str(ASSET), event_type],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"posted": [event_type], "ticks": ticks}


def test_an_acknowledgement_marks_only_its_own_store(tmp_path):
    """alerts.acknowledged writes acknowledgements-announced, which the Dash
    follow takes; a job's end writes another Store, and neither bumps
    sse-tick."""
    import json
    import shutil
    import subprocess
    from tests.test_preparation_dash_follows import _HARNESS
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "stores.js"
    harness.write_text(_HARNESS)
    for event_type, written in (
            ("alerts.acknowledged", ["acknowledgements-announced"]),
            ("job.done", ["job-announced"]), ("heartbeat", [])):
        out = subprocess.run([node, str(harness), str(ASSET), event_type],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        assert json.loads(out.stdout) == written, event_type
