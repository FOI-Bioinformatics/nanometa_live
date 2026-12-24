import pytest
from types import SimpleNamespace

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("status,expected", [
    ({"running": True, "pipeline_status": "error"}, "ACTIVE"),
    ({"pipeline_status": "error"}, "ERROR"),
    ({"completed": True}, "COMPLETE"),
    ({"stopped_run": True}, "STOPPED"),
    ({}, "STANDBY"),
    (None, "STANDBY"),
])
def test_live_run_state(status, expected):
    from nanometa_live.viewmodels.run import live_run_state
    assert live_run_state(status) == expected


@pytest.mark.parametrize("state,color", [
    ("ACTIVE", "success"), ("ERROR", "danger"), ("COMPLETE", "info"),
    ("STOPPED", "warning"), ("STANDBY", "secondary"),
])
def test_colors(state, color, monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(run, "live_run_state", lambda s: state)
    monkeypatch.setattr(run, "previous_run_status", lambda d: None)
    assert run.resolve_run_state({}, {}).color == color


def test_standby_adopts_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(
        run, "previous_run_status",
        lambda d: SimpleNamespace(run_state="stopped", duration_s=91.0))
    view = run.resolve_run_state({"main_dir": "/x"}, {})
    assert (view.run_state, view.color) == ("STOPPED", "warning")
    assert view.from_previous_run is True
    assert view.previous_duration_s == 91.0


def test_a_live_run_never_reads_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    def boom(_):
        raise AssertionError("previous_run_status read during a live run")
    monkeypatch.setattr(run, "previous_run_status", boom)
    assert run.resolve_run_state({"main_dir": "/x"}, {"running": True}).run_state == "ACTIVE"


def test_signature_ignores_last_update():
    from nanometa_live.viewmodels.run import status_signature
    assert status_signature({"running": True, "last_update": 1}) == \
        status_signature({"running": True, "last_update": 2})


_PREV = SimpleNamespace(
    run_state="completed", started_at="2026-09-01T23:00:00",
    ended_at="2026-09-01T23:01:31", duration_s=91, stop_reason=None)

HEADER_CASES = [
    pytest.param({"running": True, "files_processed": 3, "files_waiting": 5},
                 {"processing_mode": "batch"}, id="running-batch"),
    pytest.param({"running": True, "files_processed": 7, "files_waiting": 5},
                 {"processing_mode": "realtime"}, id="running-realtime"),
    pytest.param({"running": False, "pipeline_status": "error",
                  "errors": ["boom"]}, {}, id="error"),
    pytest.param({"pipeline_status": "completed", "processes_failed": 2,
                  "failed_tasks": ["A (x)"]}, {}, id="completed-skipped"),
    pytest.param({"stopped_run": True, "stop_reason": "operator",
                  "ended_at": "2026-09-01T23:23:45", "files_processed": 58},
                 {"processing_mode": "realtime"}, id="stopped"),
    pytest.param({"running": False}, {"visualization_only": True},
                 id="visualization"),
    pytest.param({"running": False}, {}, id="idle"),
    pytest.param(None, {}, id="none"),
]


_GOLDEN_STATUSES = [
    ({"running": True, "files_processed": 3, "files_waiting": 5},
     {"processing_mode": "batch"}),
    ({"running": True, "files_processed": 7, "files_waiting": 5},
     {"processing_mode": "realtime"}),
    ({"running": True, "files_processed": 7, "files_waiting": 5,
      "processes_failed": 2, "disk_low": "Low disk: 3 GB",
      "input_layout_mismatch": "flat folder"},
     {"processing_mode": "batch", "main_dir": "/x"}),
    ({"running": False, "pipeline_status": "error",
      "errors": ["boom", "bang"]}, {}),
    ({"running": False, "pipeline_status": "error"}, {}),
    ({"pipeline_status": "completed", "processes_failed": 5,
      "failed_tasks": ["A (x)", "B", "C", "D", "E"],
      "completion_note": "no tasks", "unprocessed_input_files": 3},
     {"processing_mode": "realtime"}),
    ({"pipeline_status": "completed", "files_waiting": 9,
      "files_processed": 4}, {"processing_mode": "realtime"}),
    ({"stopped_run": True, "stop_reason": "operator",
      "ended_at": "2026-09-01T23:23:45", "files_processed": 58},
     {"processing_mode": "realtime"}),
    ({"stop_reason": "inactivity"}, {}),
    ({"running": False}, {"visualization_only": True}),
    ({"running": False}, {}),
    (None, {}),
    ({}, {}),
]

_LAST_RUN = ("Completed on 2026-09-01 at 23:01 (ran 1 min). Results shown are from that "
             "run; Start Analysis begins a new one.")

#: (colour, text, details) for each status above, without and with a
#: previous run on disk. Taken from the Dash header callback at the branch
#: base (b67c3e3); a changed word or colour in ``header_status`` fails here.
_GOLDEN = {
    "no-prev": [
        ("green", "RUNNING", "Files processed: 3 / 5"),
        ("green", "RUNNING", "Files processed: 7 / 5"),
        ("green", "RUNNING", "Files processed: 5 / 5, 2 tasks failed "
         "(skipped), flat folder, Low disk: 3 GB"),
        ("red", "ERROR", "boom, bang"),
        ("red", "ERROR", "Unknown error"),
        ("blue", "Complete", "Pipeline finished successfully -- no tasks "
         "-- 3 input files in the watched folder were not classified by "
         "this run -- 5 tasks failed (skipped): A (x), B, C +2 more"),
        ("blue", "Complete", "Pipeline finished successfully -- the "
         "watched folder holds 5 more input files than this run processed"),
        ("orange", "Stopped",
         "Run stopped (operator), on 2026-09-01 at 23:23:45, 58 files processed"),
        ("orange", "Stopped", "Run stopped (inactivity)"),
        ("blue", "VIEWING", "Visualization mode - displaying existing results"),
        ("gray", "STANDBY", "Click 'Start Analysis' to begin processing"),
        ("gray", "STANDBY", "Unable to determine backend status"),
        ("gray", "STANDBY", "Unable to determine backend status"),
    ],
    "prev": [
        ("green", "RUNNING", "Files processed: 3 / 5"),
        ("green", "RUNNING", "Files processed: 7 / 5"),
        ("green", "RUNNING", "Files processed: 5 / 5, 2 tasks failed "
         "(skipped), flat folder, Low disk: 3 GB"),
        ("red", "ERROR", "boom, bang"),
        ("red", "ERROR", "Unknown error"),
        ("blue", "Complete", "Pipeline finished successfully -- no tasks "
         "-- 3 input files in the watched folder were not classified by "
         "this run -- 5 tasks failed (skipped): A (x), B, C +2 more"),
        ("blue", "Complete", "Pipeline finished successfully -- the "
         "watched folder holds 5 more input files than this run processed"),
        ("orange", "Stopped",
         "Run stopped (operator), on 2026-09-01 at 23:23:45, 58 files processed"),
        ("orange", "Stopped", "Run stopped (inactivity)"),
        ("blue", "VIEWING", "Visualization mode - " + _LAST_RUN),
        ("blue", "LAST RUN", _LAST_RUN),
        ("gray", "STANDBY", "Unable to determine backend status"),
        ("gray", "STANDBY", "Unable to determine backend status"),
    ],
}


class TestHeaderStatus:
    @pytest.mark.parametrize("status,config", HEADER_CASES)
    @pytest.mark.parametrize("previous", [None, _PREV], ids=["no-prev", "prev"])
    def test_dash_header_equals_the_view_model(self, status, config, previous,
                                               monkeypatch):
        from dataclasses import astuple
        from unittest.mock import MagicMock
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from nanometa_live.viewmodels import run
        from tests.dash_test_utils import get_callback_fn

        monkeypatch.setattr(run, "previous_run_status", lambda d: previous)
        app = Dash(__name__)
        register_status(app, MagicMock())
        fn = get_callback_fn(app, "status-indicator",
                             input_contains="backend-status")
        assert tuple(fn(status, config)) == astuple(
            run.header_status(status, config))

    @pytest.mark.parametrize("previous", [None, _PREV], ids=["no-prev", "prev"])
    @pytest.mark.parametrize("index", range(len(_GOLDEN_STATUSES)))
    def test_golden_table(self, index, previous, monkeypatch):
        from dataclasses import astuple
        from nanometa_live.viewmodels import run
        monkeypatch.setattr(run, "previous_run_status", lambda d: previous)
        status, config = _GOLDEN_STATUSES[index]
        expected = _GOLDEN["prev" if previous else "no-prev"][index]
        assert astuple(run.header_status(status, config)) == expected

    def test_standby_text_when_idle_without_a_previous_run(self, monkeypatch):
        from nanometa_live.viewmodels import run
        monkeypatch.setattr(run, "previous_run_status", lambda d: None)
        assert run.header_status({"running": False}, {}).text == "STANDBY"

    def test_api_form_omits_the_clock_reading(self):
        from nanometa_live.viewmodels.run import header_status
        with_clock = header_status({"running": True, "last_update": 1.0}, {})
        without = header_status({"running": True, "last_update": 1.0}, {},
                                include_last_update=False)
        assert "Last update" in with_clock.details
        assert "Last update" not in without.details


def test_the_run_view_carries_the_runs_times(monkeypatch):
    """started_at and ended_at (epoch seconds) let a client show the run
    time as Dash does: the clock runs from the start, and stops at the end
    only once the run is no longer running."""
    from datetime import datetime
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(run, "previous_run_status", lambda d: None)
    start, end = "2026-11-27T09:00:00", "2026-11-27T09:12:30"
    at = lambda iso: datetime.fromisoformat(iso).timestamp()
    running = run.resolve_run_state({}, {"running": True, "start_time": start,
                                         "ended_at": end})
    assert (running.started_at, running.ended_at) == (at(start), None)
    stopped = run.resolve_run_state({}, {"running": False, "stopped_run": True,
                                         "stop_reason": "operator",
                                         "start_time": start, "ended_at": end})
    assert (stopped.started_at, stopped.ended_at) == (at(start), at(end))
    none = run.resolve_run_state({}, {"running": False})
    assert (none.started_at, none.ended_at) == (None, None)
    odd = run.resolve_run_state({}, {"running": True, "start_time": "not a time"})
    assert odd.started_at is None


def test_a_previous_run_carries_its_duration_and_no_live_times(monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(
        run, "previous_run_status",
        lambda d: SimpleNamespace(run_state="completed", duration_s=91.0))
    view = run.resolve_run_state({"main_dir": "/x"}, {"start_time": "2026-11-27T09:00:00"})
    assert view.from_previous_run and view.previous_duration_s == 91.0
    assert view.started_at is None and view.ended_at is None
