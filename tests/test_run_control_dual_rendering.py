"""Dash's run control decides through the start plan (plan 4a, Task 7).

Dash keeps its button, dialogs, toasts and colours; what a press of Start,
a collision decision or a Stop does is decided by
``viewmodels/run_control.py`` (``plan_start``, ``plan_stop``,
``run_controls``), the same functions the API's routes call. So for every
scenario of the oracle (``tests/fixtures/run_control_oracle/``, recorded
from Dash before this change) Dash's toast and dialog text are the API's
refusal and collision texts, and both equal what Dash showed before except
for the corrections of plan 4a.
"""
from __future__ import annotations

import inspect
import json
import os
import threading
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from dash import no_update

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.workflow.transition_outcomes import RESUME_FELL_BACK
from nanometa_live.viewmodels import run_control as rc
from tests.dash_test_utils import ctx_with, get_callback_fn, holding, make_callback_app
from tests.fixtures.run_control_oracle.record_oracle import texts
from tests.run_control_scenarios import (
    BASE_CONFIG,
    DECISION_CASES,
    FAILING,
    READY,
    ROOT_TOKEN,
    START_CASES,
    FakeBackend,
    body_cases,
    config_for,
    decision_button,
    decision_case,
    process_readiness,
    start_case,
    write_folder,
)

ORACLE = json.loads(
    (Path(__file__).parent / "fixtures" / "run_control_oracle" / "oracle.json")
    .read_text(encoding="utf-8"))
IDLE = {"running": False}
BUTTON_CLICKS = {"collision-archive-btn": (1, None, None),
                 "collision-resume-btn": (None, 1, None),
                 "collision-cancel-btn": (None, None, 1)}
DECISION_OF = {"collision-archive-btn": "archive",
               "collision-resume-btn": "continue"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dash(backend):
    """Dash's run-control callbacks registered over ``backend``."""
    from nanometa_live.app.callbacks.start_stop import register_start_stop
    app = make_callback_app(lambda a: register_start_stop(a, backend))
    return SimpleNamespace(
        app=app,
        # The tab's app-config is the configuration the service holds
        # (plan 4b, C10: Dash's Start plans from the service).
        start=holding(get_callback_fn(app, "collision-modal",
                                      input_contains="start-stop-button"), 1),
        decide=holding(get_callback_fn(app, "collision-modal.is_open",
                                       input_contains="collision-archive-btn"), 4),
        stop=get_callback_fn(app, "stop-confirm-modal",
                             input_contains="confirm-stop-analysis"),
        resume_style=get_callback_fn(app, "collision-resume-btn.style"),
        surface=holding(get_callback_fn(app, "notification-trigger",
                                        input_contains="backend-status"), 1),
    )


def _decide(dash, button, pending, config, status=IDLE):
    with ctx_with(button):
        return dash.decide(*BUTTON_CLICKS[button], pending, config, status)


def _api(config, backend, held, status=IDLE):
    """The API's run control (``api/run_control.py``) over the same facts."""
    from nanometa_live.api.run_control import RunControl
    hub = SimpleNamespace(snapshot=lambda: SimpleNamespace(
        epoch=1, status=dict(status)))
    session = SimpleNamespace(effective_config=lambda status: config)
    jobs = SimpleNamespace(submit=lambda kind, fn: None)
    return RunControl(hub, session, backend, held, jobs)


@pytest.fixture(autouse=True)
def _no_live_watchlist(monkeypatch):
    """The API route reads the enabled watchlist itself; it is empty here,
    as in ``process_readiness``."""
    monkeypatch.setattr(
        "nanometa_live.api.run_control.watchlist_entries_snapshot",
        lambda config: [])


def toast_of(refusal):
    """The toast Dash shows for a refusal of the plan or the API."""
    return {"title": refusal.title, "message": refusal.message,
            "color": refusal.level}


def dialog_text(c):
    """The API's collision as the text Dash's dialog shows, concatenated."""
    parts = [c.notice] if c.notice else []
    for s in c.sections:
        parts += [s.heading, " ", s.sentence]
    parts += list(c.settings_rows)
    parts += ["Output directory:", c.outdir,
              "The following result subdirectories already contain files "
              "from a previous run:"]
    parts += [f"{name}/" for name in c.found]
    parts += ["What would you like to do?",
              "Move existing & start fresh", " -- ", c.archive_text]
    if c.resume_text is not None:
        parts += ["Continue (resume)", " -- ", c.resume_text]
    parts += ["Cancel", " -- ", c.cancel_text]
    return "".join(parts)


def without_continue(body):
    start = body.index("Continue (resume)")
    end = body.index("Cancel", start)
    return body[:start] + body[end:]


def norm(value, root):
    return json.loads(json.dumps(value).replace(str(root), ROOT_TOKEN))


def shown_pending(pending):
    """The pending Store the dialog showed for these facts: Dash's first
    press writes the collision's key and whether Continue is offered."""
    view = rc.collision_view(
        pending["outdir"], pending["found"],
        has_metadata=pending["has_metadata"],
        input_match=pending.get("input_match"),
        watchlist_match=pending.get("watchlist_match"),
        settings_diff=None, realtime=False)
    return dict(pending, key=view.key, can_continue=view.can_continue)


# ---------------------------------------------------------------------------
# Dash states what the API states
# ---------------------------------------------------------------------------

def _start_both(name, base):
    root = os.path.join(base, "start")
    config, state, dash_backend = start_case(name, root)
    _c, _s, api_backend = start_case(name, root)
    with process_readiness(state, config or BASE_CONFIG) as held:
        out = _dash(dash_backend).start(1, config, dict(IDLE))
        code, api = _api(config, api_backend, held).start((None, None, None))
    return out, (code, api), dash_backend, api_backend


def _check_start(name, root):
    """``root`` is the folder whose path the oracle writes as <root>."""
    out, (code, api), dash_backend, api_backend = _start_both(name, root)
    notif, app_config, stop_open, opened, body, pending, status, _held = out
    rec = ORACLE["start"][name]
    assert stop_open is no_update, name
    if api.refusal is not None:
        expected = toast_of(api.refusal)
        if api.refusal.code == "not_ready":
            expected["navigate_to"] = "watchlist-tab"
        assert notif == expected, name
        assert opened is no_update and status is no_update, name
        assert dash_backend.start_calls == api_backend.start_calls, name
        if name == "visualization_only":
            assert rec["start_calls"], "R3: Dash launched"
        elif name == "launch_refused":
            # The plan said launch and start_async refused: the API's
            # in-progress words, where Dash showed the backend's sentence.
            assert len(api_backend.start_calls) == 1
            assert rec["toast"]["title"] == "Error"
        else:
            assert notif == rec["toast"], name
        return
    if api.collision is not None:
        assert opened is True and notif is no_update, name
        assert "".join(texts(body)) == dialog_text(api.collision), name
        assert pending["key"] == api.collision.key, name
        assert pending["can_continue"] is api.collision.can_continue, name
        oracle_body = rec["body"]
        if api.collision.has_metadata and api.collision.input_match is False:
            oracle_body = without_continue(oracle_body)          # R10
        assert norm("".join(texts(body)), root) == "".join(oracle_body), name
        for field, value in rec["pending"].items():
            assert norm(pending[field], root) == value, (name, field)
        return
    assert code == 202, name
    assert notif == rec["toast"], name
    assert dash_backend.start_calls == api_backend.start_calls, name
    assert norm(dash_backend.start_calls, root) == rec["start_calls"], name
    for backend in (dash_backend, api_backend):
        assert norm(backend.config["results_output_directory"], root) == (
            rec["backend_outdir"]), name
    assert norm(app_config["results_output_directory"], root) == (
        rec["app_config_outdir"]), name
    assert status["running"] is rec["optimistic_running"], name


def _decide_both(name, base):
    root = os.path.join(base, "decision")
    config, pending, dash_backend = decision_case(name, root)
    _c, _p, api_backend = decision_case(name, root)
    shown = shown_pending(pending) if pending["outdir"] else dict(pending)
    button = decision_button(name)
    with process_readiness(READY, config or BASE_CONFIG) as held:
        with (patch("nanometa_live.app.utils.outdir_resolution."
                    "resolve_run_outdir", return_value="")
              if name == "no_folder" else nullcontext()):
            out = _decide(_dash(dash_backend), button, shown, config)
            code, api = _api(config, api_backend, held).start(
                (DECISION_OF[button], shown["outdir"], shown.get("key")))
    return out, (code, api), dash_backend, api_backend


def _check_decision(name, root):
    """``root`` is the folder whose path the oracle writes as <root>."""
    rec = ORACLE["decision"][name]
    if name == "cancel":
        config, pending, backend = decision_case(
            name, os.path.join(root, "decision"))
        is_open, notif, *rest = _decide(_dash(backend), "collision-cancel-btn",
                                        shown_pending(pending), config)
        assert (is_open, notif) == (False, rec["toast"])
        assert all(r is no_update for r in rest) and backend.start_calls == []
        return
    out, (code, api), dash_backend, api_backend = _decide_both(name, root)
    is_open, notif, app_config, status, body, pending, _held = out
    if api.refusal is not None:
        assert is_open is False and notif == toast_of(api.refusal), name
        assert dash_backend.start_calls == api_backend.start_calls, name
        if name == "continue_input_differs":
            assert rec["start_calls"][0]["resume"] is True     # R10
            assert api.refusal.code == "input_differs"
        elif name == "launch_refused":
            assert rec["toast"]["title"] == "Error"
        else:
            assert notif == rec["toast"], name
        return
    if api.collision is not None:
        # The dialog's description changed (here, the run record is gone,
        # R2): it is shown again, never acted on.
        assert name == "continue_record_gone"
        assert rec["start_calls"][0]["resume"] is True          # Dash resumed
        assert is_open is True and notif is no_update
        assert "".join(texts(body)) == dialog_text(api.collision)
        assert pending["key"] == api.collision.key
        assert api.collision.can_continue is False
        assert dash_backend.start_calls == []
        return
    assert code == 202 and is_open is False, name
    assert notif == rec["toast"], name
    assert dash_backend.start_calls == api_backend.start_calls, name
    assert norm(dash_backend.start_calls, root) == rec["start_calls"], name
    assert norm(dash_backend.config["results_output_directory"], root) == (
        rec["backend_outdir"]), name
    assert status["running"] is True and status["starting"] is True


def test_dash_states_what_the_api_states(tmp_path):
    root = os.path.realpath(str(tmp_path))
    for name in START_CASES:
        _check_start(name, root)
    for name in DECISION_CASES:
        _check_decision(name, root)
    # Every combination of the dialog's sections: Dash draws the view the
    # API sends, and it shows what it showed except Continue under R10.
    from nanometa_live.api.models.run_control import CollisionView
    from nanometa_live.app.components.collision_modal import render_collision_body
    for name, kwargs in body_cases():
        if not kwargs["found"]:
            continue
        view = rc.collision_view(
            kwargs["outdir"], kwargs["found"],
            has_metadata=kwargs["has_metadata"],
            input_match=kwargs["input_match"],
            watchlist_match=kwargs["watchlist_match"],
            settings_diff=kwargs["settings_diff"], realtime=kwargs["realtime"])
        shown = "".join(texts(render_collision_body(view)))
        assert shown == dialog_text(CollisionView.from_view(view)), name
        oracle = ORACLE["body"][name]
        if kwargs["has_metadata"] and kwargs["input_match"] is False:
            oracle = without_continue(oracle)
        assert shown == "".join(oracle), name
    # Stop: Dash's refusal toasts are the API's.
    for running, transition in ((False, False), (True, True)):
        backend = SimpleNamespace(
            transition_in_progress=lambda t=transition: t,
            get_status=lambda r=running: {"running": r},
            stop_async=lambda: (True, "Stop running in the background...", 1))
        with ctx_with("confirm-stop-analysis"):
            is_open, notif = _dash(backend).stop(1, None, True)
        code, api = _api(None, backend, None,
                         status={"running": running}).stop()
        assert code == 409 and is_open is False
        assert notif == toast_of(api.refusal)


# ---------------------------------------------------------------------------
# The decisions are the plan's
# ---------------------------------------------------------------------------

SENTINEL = rc.RefusalView("SENTINEL TITLE", "SENTINEL MESSAGE", "no_config",
                          "warning")


def test_the_callbacks_decide_through_the_plan(tmp_path):
    calls = []

    def recording_plan(**kwargs):
        calls.append(kwargs)
        return rc.StartPlan(kind="refuse", refusal=SENTINEL, collision=None,
                            config=None, outdir=None, resume=False,
                            archive=False)

    backend = FakeBackend()
    dash = _dash(backend)
    config = config_for(str(tmp_path / "run"))
    with process_readiness(READY, config) as held, \
            patch.object(rc, "plan_start", recording_plan):
        out = dash.start(1, config, dict(IDLE))
        assert out[0] == toast_of(SENTINEL)
        assert calls[-1]["readiness"] is held.snapshot
        assert calls[-1]["config"] == config and calls[-1]["decision"] is None
        assert calls[-1]["backend"] is backend
        pending = {"outdir": "/o", "found": ["kraken2"], "key": "K1"}
        out = _decide(dash, "collision-resume-btn", pending, config)
        assert out[:2] == (False, toast_of(SENTINEL))
        assert (calls[-1]["decision"], calls[-1]["decided_outdir"],
                calls[-1]["decided_key"]) == ("continue", "/o", "K1")
        assert calls[-1]["readiness"] is held.snapshot
    assert len(calls) == 2 and backend.start_calls == []

    stops = []
    stop_backend = SimpleNamespace(get_status=lambda: {"running": True},
                                   transition_in_progress=lambda: False)
    with patch.object(rc, "plan_stop",
                      lambda **kw: stops.append(kw) or SENTINEL), \
            ctx_with("confirm-stop-analysis"):
        _is_open, notif = _dash(stop_backend).stop(1, None, True)
    assert notif == toast_of(SENTINEL)
    assert stops == [{"status": {"running": True}, "backend": stop_backend}]

    from nanometa_live.app.callbacks.status import register_status
    status_app = make_callback_app(lambda a: register_status(a, backend))
    button = get_callback_fn(status_app, "start-stop-button.children")
    controls = []

    def recording_controls(**kwargs):
        controls.append(kwargs)
        return {"start": {"available": True, "label": "Start Analysis",
                          "reason": None, "recheck": False},
                "stop": {"available": False, "label": "Stop Analysis"}}

    with process_readiness(FAILING, config) as held, \
            patch.object(rc, "run_controls", recording_controls):
        assert button(dict(IDLE), config, {"ready": False})[2] is False
    assert controls[0]["readiness"] is held.snapshot

    # The inline checks the plan replaced are gone from Dash.
    import nanometa_live.app.callbacks.start_stop as start_stop
    source = inspect.getsource(start_stop)
    for gone in ("readiness_blocks_start", "refusal_message",
                 "detect_existing_results", "fingerprint_matches",
                 "read_run_metadata", "watchlist_matches",
                 "analysis_settings_diff", "resolve_run_outdir",
                 'get("has_metadata"', "backend_manager.config =",
                 "No configuration loaded", "Resume not allowed",
                 "Results folder unknown", "already in progress",
                 "readiness-state"):
        assert gone not in source, gone
    from nanometa_live.app.callbacks import status as status_module
    assert 'get("ready"' not in inspect.getsource(status_module)


# ---------------------------------------------------------------------------
# R4: a Stop made elsewhere
# ---------------------------------------------------------------------------

def _completion():
    from nanometa_live.app.callbacks.progress import register_progress
    app = make_callback_app(lambda a: register_progress(a, None))
    return app, get_callback_fn(app, "previous-running-state.data")


STOPPED = {"running": False, "pipeline_status": "stopped",
           "stopped_run": True, "stop_reason": "operator"}


def test_a_stop_made_elsewhere_is_announced_as_stopped():
    app, announce = _completion()
    # No per-tab flag: the toast reads the run's own record.
    for key, spec in app.callback_map.items():
        ids = [s["id"] for s in spec.get("state", [])]
        assert "user-stop-requested" not in key and \
            "user-stop-requested" not in ids, key
    for status in (STOPPED, dict(
            STOPPED, stop_reason="inactivity timeout: no task progress "
                                 "for 30 minutes")):
        tab, prev, toast = announce(dict(status), True, "dashboard-tab",
                                    {"analysis_name": "Run A"})
        assert toast == {"type": "warning", "title": "Analysis Stopped",
                         "message": "Run A was stopped before it finished. "
                                    "Results are partial."}
        assert (tab, prev) == (no_update, False)
    tab, _prev, toast = announce(dict(STOPPED), True, "config-tab",
                                 {"analysis_name": "Run A"})
    assert tab == "dashboard-tab"
    assert toast["message"].endswith("Results are partial. "
                                     "Viewing results on Dashboard.")
    _tab, _prev, toast = announce(
        {"running": False, "pipeline_status": "completed", "completed": True},
        True, "dashboard-tab", {"analysis_name": "Run A"})
    assert toast["title"] == "Analysis Complete"
    assert toast["message"] == "Run A has finished. Results are up to date."
    # The Store that carried the per-tab flag is gone from the layout.
    import nanometa_live.app.app as app_module
    assert "user-stop-requested" not in inspect.getsource(app_module)


# ---------------------------------------------------------------------------
# R6: the gate reads the readiness service
# ---------------------------------------------------------------------------

def test_dash_start_reads_the_readiness_service(tmp_path):
    backend = FakeBackend()
    dash = _dash(backend)
    spec = next(s for k, s in dash.app.callback_map.items()
                if "collision-decision-pending" in k
                and any(i["id"] == "start-stop-button" for i in s["inputs"]))
    assert "readiness-state" not in [s["id"] for s in spec.get("state", [])]
    config = config_for(str(tmp_path / "run"))
    with process_readiness(FAILING, config) as held:
        notif = dash.start(1, config, dict(IDLE))[0]
    assert notif["title"] == rc.NOT_READY_TITLE
    assert "Kraken2 Database: Database not found at /db/k2" in notif["message"]
    assert held.submitted == [(config, None)]
    with process_readiness(READY, config_for(str(tmp_path / "other"),
                                             kraken_db="/db/other")) as held:
        notif = dash.start(1, config, dict(IDLE))[0]
    assert notif == {"title": rc.READINESS_OTHER_CONFIG_TITLE,
                     "message": rc.READINESS_OTHER_CONFIG, "color": "info"}
    assert held.submitted == [(config, None)]
    assert backend.start_calls == []
    with process_readiness(READY, config) as held:
        notif = dash.start(1, config, dict(IDLE))[0]
    assert notif["title"] == "Starting Analysis" and held.submitted == []
    assert len(backend.start_calls) == 1
    # The button reads the same result.
    from nanometa_live.app.callbacks.status import register_status
    status_app = make_callback_app(lambda a: register_status(a, backend))
    button = get_callback_fn(status_app, "start-stop-button.children")
    with process_readiness(READY, config):
        assert button(dict(IDLE), config, {"ready": False})[2] is False
    with process_readiness(FAILING, config):
        assert button(dict(IDLE), config, {"ready": True})[2] is True


# ---------------------------------------------------------------------------
# The corrections reach Dash
# ---------------------------------------------------------------------------

def _real_backend(tmp_path, gate=None):
    """A BackendManager whose start records its call and can be held."""
    backend = BackendManager(str(tmp_path / "data"))
    backend.watchlist_matches = lambda outdir: None
    starts = []

    def start(profile=None, resume=False):
        starts.append({"resume": resume, "config": dict(backend.config)})
        if gate is not None:
            gate.wait(10)
        return True, "Backend started successfully with profile: conda"

    backend.start = start
    return backend, starts


def _wait_done(backend):
    for _ in range(500):
        if not backend.transition_in_progress():
            return
        time.sleep(0.01)
    raise AssertionError("the transition did not end")


def test_the_corrections_reach_dash(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "nmdata"))
    recorded = write_folder(str(tmp_path), "recorded",
                            record_config=config_for("x"))
    config = config_for(recorded)

    # R1: a decision asks the readiness gate again.
    backend = FakeBackend()
    dash = _dash(backend)
    with process_readiness(READY, config):
        pending = dash.start(1, config, dict(IDLE))[5]
    with process_readiness(FAILING, config) as held:
        is_open, notif, *_ = _decide(dash, "collision-archive-btn", pending,
                                     config)
    assert (is_open, notif["title"]) == (False, rc.NOT_READY_TITLE)
    assert held.submitted == [(config, None)] and backend.start_calls == []

    # R2: Continue reads the run record from disk, not the dialog's copy.
    gone = write_folder(str(tmp_path), "gone", record_config=config_for("x"))
    with process_readiness(READY, config_for(gone)):
        pending = dash.start(1, config_for(gone), dict(IDLE))[5]
        os.remove(os.path.join(gone, BackendManager.RUN_METADATA_FILENAME))
        is_open, notif, _c, _s, _body, again, _held = _decide(
            dash, "collision-resume-btn", pending, config_for(gone))
        assert is_open is True and again["can_continue"] is False
        # Even with the dialog's current key, Continue is refused.
        is_open, notif, *_ = _decide(dash, "collision-resume-btn", again,
                                     config_for(gone))
    assert notif["title"] == rc.RESUME_NOT_ALLOWED_TITLE
    assert notif["message"] == rc.RESUME_WITHOUT_RECORD
    assert backend.start_calls == []

    # R3: visualization-only mode is refused by the plan, not the button.
    vis = dict(config, visualization_only=True)
    with process_readiness(READY, vis):
        notif = dash.start(1, vis, dict(IDLE))[0]
    assert notif == {"title": rc.VISUALIZATION_ONLY_TITLE,
                     "message": rc.VISUALIZATION_ONLY, "color": "info"}

    # R4: the completion toast reads the run's stop record.
    _app, announce = _completion()
    assert announce(dict(STOPPED), True, "dashboard-tab", {})[2]["title"] == (
        "Analysis Stopped")

    # R6: readiness held for another configuration does not open the gate.
    with process_readiness(READY, dict(config, kraken_db="/db/other")):
        notif = dash.start(1, config, dict(IDLE))[0]
    assert notif["message"] == rc.READINESS_OTHER_CONFIG

    # R10: over a different input the dialog offers no Continue, the button
    # is hidden, and a Continue is refused.
    differs = write_folder(str(tmp_path), "differs", record_config=config_for(
        "x", nanopore_output_directory="/data/other"))
    with process_readiness(READY, config_for(differs)):
        out = dash.start(1, config_for(differs), dict(IDLE))
        body, pending = out[4], out[5]
        assert "Continue (resume)" not in "".join(texts(body))
        assert pending["can_continue"] is False
        assert dash.resume_style(pending) == {"display": "none"}
        is_open, notif, *_ = _decide(dash, "collision-resume-btn", pending,
                                     config_for(differs))
    assert notif["message"] == rc.INPUT_DIFFERS
    assert backend.start_calls == []

    # R5: a Continue without a work directory says it started fresh, in
    # Dash's terminal toast.
    real, starts = _real_backend(tmp_path)
    dash = _dash(real)
    with process_readiness(READY, config):
        pending = dash.start(1, config, dict(IDLE))[5]
        out = _decide(dash, "collision-resume-btn", pending, config)
    assert out[1]["title"] == "Starting Analysis"
    _wait_done(real)
    toast, _config, _held = dash.surface({"running": True}, config)
    assert toast["title"] == "Analysis Started"
    assert toast["message"].endswith(" " + RESUME_FELL_BACK)
    assert starts[0]["resume"] is True

    # R7: two Archive decisions in flight archive once.
    gate = threading.Event()
    real, starts = _real_backend(tmp_path / "r7", gate)
    dash = _dash(real)
    with process_readiness(READY, config):
        pending = dash.start(1, config, dict(IDLE))[5]
        first = _decide(dash, "collision-archive-btn", pending, config)
        second = _decide(dash, "collision-archive-btn", pending, config)
    gate.set()
    _wait_done(real)
    assert first[1]["title"] == "Starting Analysis"
    assert second[1] == {"title": rc.IN_PROGRESS_AT_DECISION_TITLE,
                         "message": rc.IN_PROGRESS, "color": "warning"}
    assert len(starts) == 1
    assert len([n for n in os.listdir(recorded)
                if n.startswith("_archive_")]) == 1


# ---------------------------------------------------------------------------
# Fix round 1: the button follows the service's result after an Apply; a
# changed dialog says so
# ---------------------------------------------------------------------------

def _status_callbacks(backend=None):
    from nanometa_live.app.callbacks.readiness import register_readiness
    from nanometa_live.app.callbacks.status import register_status
    from nanometa_live.app.callbacks.interval_offline import (
        register_interval_offline)

    def register(app):
        register_status(app, backend)
        register_readiness(app, backend)
        register_interval_offline(app, backend)
    app = make_callback_app(register)
    return SimpleNamespace(
        app=app,
        button=get_callback_fn(app, "start-stop-button.children"),
        title=get_callback_fn(app, "start-stop-button.title"),
        publish=get_callback_fn(app, "readiness-probe-stamp.data",
                                input_contains="update-interval"),
        cadence=get_callback_fn(app, "update-interval.interval"),
    )


def _inputs_of(app, output):
    spec = next(s for k, s in app.callback_map.items() if output in k)
    return [i["id"] for i in spec["inputs"]]


def test_after_an_apply_the_button_follows_the_service(tmp_path):
    """An Apply moves the readiness fingerprint; the service then holds a
    result for the new configuration whose content equals the previous one.
    The publisher writes only the probe stamp then, and the button, which
    decides from the service, must follow that stamp."""
    cb = _status_callbacks()
    for output in ("start-stop-button.children", "start-stop-button.title"):
        assert "readiness-probe-stamp" in _inputs_of(cb.app, output), output
    before = config_for(str(tmp_path / "run"))
    after = dict(before, kraken_db="/db/other")      # a fingerprint key
    with process_readiness(READY, before):
        stamp = cb.publish(1, None, None)[1]
        assert cb.button(dict(IDLE), before, stamp)[2] is False
        # The Apply: the button runs at once, before the check of `after`.
        assert cb.button(dict(IDLE), after, stamp)[2] is True
        assert cb.title(after, dict(IDLE), stamp) == rc.READINESS_OTHER_CONFIG
    with process_readiness(READY, after) as held:
        held.snapshot = replace(held.snapshot, ts=2.0)
        state, new_stamp = cb.publish(2, stamp, READY)
        assert state is no_update            # equal content: Store unchanged
        assert new_stamp != stamp            # the stamp is what moves
        assert cb.button(dict(IDLE), after, new_stamp)[2] is False
        assert cb.title(after, dict(IDLE), new_stamp) == (
            "Begin processing the nanopore sequence data")


def test_the_title_states_why_start_is_not_available(tmp_path):
    cb = _status_callbacks()
    config = config_for(str(tmp_path / "run"))
    with process_readiness(FAILING, config):
        title = cb.title(config, dict(IDLE), None)
        assert title == rc.plan_start(
            config=config, status=IDLE,
            readiness=rc_readiness_latest(), entries=None,
            backend=FakeBackend()).refusal.message
    # Dash's own texts stay where they apply.
    assert cb.title(dict(config, visualization_only=True), dict(IDLE), None) == (
        "Not available in visualization mode - displaying existing results only")
    with process_readiness(READY, config):
        assert cb.title(config, {"running": True}, None) == (
            "Stop the running analysis pipeline")
        assert cb.title(config, dict(IDLE), None) == (
            "Begin processing the nanopore sequence data")


def rc_readiness_latest():
    from nanometa_live.viewmodels.readiness import get_readiness_service
    return get_readiness_service().latest()


def test_a_pending_readiness_check_keeps_the_active_cadence(tmp_path):
    """While the service is checking this tab's configuration and holds no
    result for it (an Apply's check is running), the tab polls at the
    active cadence, so the publisher and the button follow the check within
    one active interval instead of the idle one."""
    cb = _status_callbacks()
    config = dict(config_for(str(tmp_path / "run")),
                  update_interval_seconds=10, idle_update_interval_seconds=60)
    with process_readiness(READY, config):
        assert cb.cadence(config, dict(IDLE), 9) == 60000
    with process_readiness(READY, dict(config, kraken_db="/db/other"),
                           submitted=config):
        assert cb.cadence(config, dict(IDLE), 9) == 10000
    with process_readiness(None, config):
        assert cb.cadence(config, dict(IDLE), 9) == 10000


def _real_service(monkeypatch, clock):
    from nanometa_live.viewmodels import readiness as readiness_module
    service = readiness_module.ReadinessService(clock=clock)
    monkeypatch.setattr(readiness_module, "_service", service)
    monkeypatch.setattr(
        "nanometa_live.viewmodels.run_control.watchlist_entries_snapshot",
        lambda config: [])
    return service


def test_two_tabs_with_different_configurations_poll_at_the_idle_cadence(
        tmp_path, monkeypatch):
    """Two tabs holding different configurations each submit their own on
    every tick (the last-writer-wins limit), so the service's result is
    usually the other tab's. A tab polls fast only while the service is
    checking its own configuration; otherwise both stayed at 10 s and the
    probes ran on almost every tick."""
    cb = _status_callbacks()
    a = dict(config_for(str(tmp_path / "a")), update_interval_seconds=10,
             idle_update_interval_seconds=60)
    b = dict(a, kraken_db="/db/other")
    now = [1000.0]
    service = _real_service(monkeypatch, lambda: now[0])
    service.submit(a, [])               # both tabs open: both submitted
    service.submit(b, [])
    for own, other in ((a, b), (b, a)):
        service.submit(other, [])
        assert cb.cadence(own, dict(IDLE), 9) == 60000
        assert cb.cadence(other, dict(IDLE), 9) == 10000
        now[0] += 5


def test_a_hung_check_stops_the_fast_cadence(tmp_path, monkeypatch):
    """A check that never returns keeps a lone tab fast only for a bounded
    time after its configuration was submitted; resubmitting the same
    configuration on every tick does not extend it."""
    from nanometa_live.app.callbacks import interval_offline
    cb = _status_callbacks()
    config = dict(config_for(str(tmp_path / "a")), update_interval_seconds=10,
                  idle_update_interval_seconds=60)
    now = [1000.0]
    service = _real_service(monkeypatch, lambda: now[0])
    service.submit(config, [])
    assert cb.cadence(config, dict(IDLE), 9) == 10000
    bound = interval_offline.READINESS_FAST_POLL_S
    assert 30 <= bound <= 300
    now[0] += bound - 1
    service.submit(config, [])                    # the gate, every tick
    assert cb.cadence(config, dict(IDLE), 9) == 10000
    now[0] += 2
    service.submit(config, [])
    assert cb.cadence(config, dict(IDLE), 9) == 60000


def test_tabs_replacing_each_other_are_fast_for_a_bounded_time(
        tmp_path, monkeypatch):
    """In the worst callback order each tab's gate submits its own
    configuration just before the tab decides its cadence, so each finds
    its own check pending. The bound is dated by each configuration's first
    submit, which the alternation does not renew: both tabs back off."""
    from nanometa_live.app.callbacks import interval_offline
    cb = _status_callbacks()
    a = dict(config_for(str(tmp_path / "a")), update_interval_seconds=10,
             idle_update_interval_seconds=60)
    b = dict(a, kraken_db="/db/other")
    now = [1000.0]
    service = _real_service(monkeypatch, lambda: now[0])
    seen = []
    while now[0] < 1000.0 + interval_offline.READINESS_FAST_POLL_S + 30:
        for own in (a, b):
            service.submit(own, [])
            seen.append((now[0] - 1000.0, cb.cadence(own, dict(IDLE), 9)))
            now[0] += 5
    assert all(c == 10000 for t, c in seen
               if t <= interval_offline.READINESS_FAST_POLL_S - 5)
    assert all(c == 60000 for t, c in seen
               if t > interval_offline.READINESS_FAST_POLL_S + 5)


def test_an_apply_is_fast_before_the_gate_submits_it(tmp_path, monkeypatch):
    """On an Apply this callback can run before the readiness gate submits
    the new configuration: a configuration the service was never given is
    being submitted in this same tick, and counts as pending."""
    cb = _status_callbacks()
    before = dict(config_for(str(tmp_path / "a")), update_interval_seconds=10,
                  idle_update_interval_seconds=60)
    after = dict(before, kraken_db="/db/other")
    service = _real_service(monkeypatch, lambda: 1000.0)
    service.submit(before, [])
    service._hold(dict(READY), service.current_input())
    assert cb.cadence(before, dict(IDLE), 9) == 60000
    assert cb.cadence(after, dict(IDLE), 9) == 10000      # not yet submitted


def test_a_changed_dialog_says_so_in_dash(tmp_path):
    """A decision answered with a new collision states why the dialog is
    shown again; a first press does not."""
    first = write_folder(str(tmp_path), "first", record_config=config_for("x"))
    config = config_for(first)
    dash = _dash(FakeBackend(watchlist_match=True))
    with process_readiness(READY, config):
        out = dash.start(1, config, dict(IDLE))
        assert rc.COLLISION_CHANGED not in "".join(texts(out[4]))
        os.makedirs(os.path.join(first, "seqkit"))
        with open(os.path.join(first, "seqkit", "s1.tsv"), "w") as fh:
            fh.write("x\n")
        is_open, notif, _c, _s, body, pending, _held = _decide(
            dash, "collision-archive-btn", out[5], config)
    assert is_open is True and notif is no_update
    assert "".join(texts(body)).startswith(rc.COLLISION_CHANGED)
    assert "seqkit" in pending["found"]


def test_while_a_start_is_in_flight_the_title_says_so(tmp_path):
    """S-M4: during a start transition the button shows Stop, disabled (the
    run controls make Stop unavailable while ``starting``), with the title
    "Stop the running analysis pipeline", which describes an action the
    button refuses. The title is the in-progress sentence then."""
    cb = _status_callbacks()
    config = config_for(str(tmp_path / "run"))
    starting = {"running": True, "starting": True,
                "pipeline_status": "starting"}
    with process_readiness(READY, config):
        assert cb.button(dict(starting), config, None)[2] is True
        assert cb.title(config, dict(starting), None) == rc.IN_PROGRESS
        assert cb.title(config, {"running": True}, None) == (
            "Stop the running analysis pipeline")
