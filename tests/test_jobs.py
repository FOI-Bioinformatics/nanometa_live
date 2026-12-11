"""The job manager of the API process and the job events (plan 4a, Task 4).

A job runs one long action (a start, a stop) on a worker thread, records
its progress text and its outcome, and publishes ``job.progress`` and
``job.done`` through the hub's ordered publish path. The events are
invalidation signals only: a client refetches ``GET /jobs/{id}``.
"""

import asyncio
import datetime
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


class RecordingHub:
    """Stands in for the hub: records each job event with the job's record
    as it was when the event was published."""

    def __init__(self):
        self.events = []
        self.manager = None
        self._lock = threading.Lock()

    def publish_job_event(self, type, job_id):
        view = self.manager.get(job_id) if self.manager is not None else None
        with self._lock:
            self.events.append((type, job_id, view))

    def of(self, job_id, type=None):
        with self._lock:
            return [e for e in self.events
                    if e[1] == job_id and (type is None or e[0] == type)]


def _manager(**kwargs):
    from nanometa_live.api.jobs import JobManager
    hub = RecordingHub()
    jobs = JobManager(hub, **kwargs)
    hub.manager = jobs
    return jobs, hub


def _wait(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _state(jobs, job_id):
    view = jobs.get(job_id)
    return None if view is None else view.state


def test_a_job_reports_progress_and_its_outcome():
    jobs, hub = _manager()
    release = threading.Event()

    def work(report):
        report("Moving the earlier results to a subfolder")
        release.wait(5)
        return "The run started."

    try:
        view = jobs.submit("start", work)
        assert view.kind == "start"
        assert view.state in ("queued", "running")
        assert view.outcome_text is None and view.ended_at is None
        assert datetime.datetime.fromisoformat(view.started_at).tzinfo
        assert _wait(lambda: jobs.get(view.id).progress_text
                     == "Moving the earlier results to a subfolder")
        assert jobs.get(view.id).state == "running"
        release.set()
        assert _wait(lambda: _state(jobs, view.id) == "done")
        done = jobs.get(view.id)
        assert done.outcome_text == "The run started."
        assert datetime.datetime.fromisoformat(done.ended_at) >= \
            datetime.datetime.fromisoformat(done.started_at)
        events = hub.of(view.id)
        assert [t for t, _, _ in events][-1] == "job.done"
        assert hub.of(view.id, "job.progress")
        # job.done is published when the record already holds the outcome.
        assert events[-1][2].state == "done"
        assert events[-1][2].outcome_text == "The run started."
        assert jobs.list()[0] == done
    finally:
        release.set()
        jobs.shutdown()


def test_job_events_reach_clients_in_order_with_hub_events(test_datasets):
    """A job event made while a tick publishes waits for the tick, so a
    subscriber receives every event in the order of its id."""
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService

    class Backend:
        def __init__(self):
            self.status, self.config = {}, None

        def get_status(self):
            return dict(self.status)

    backend = Backend()
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    hub = StateHub(backend, session)
    hub.tick()
    real_publish = StateHub._publish
    tick_publishing = threading.Event()
    calls = []
    guard = threading.Lock()

    def slow_first(self, events):
        with guard:
            calls.append(1)
            first = len(calls) == 1
        if first:
            tick_publishing.set()
            time.sleep(0.2)
        real_publish(self, events)

    async def scenario():
        sub = hub.subscribe(asyncio.get_running_loop())

        def tick():
            backend.status = {"files_processed": 1}
            hub.tick()

        def job_events():
            assert tick_publishing.wait(5)
            hub.publish_job_event("job.progress", "j1")
            hub.publish_job_event("job.done", "j1")

        with patch.object(StateHub, "_publish", slow_first):
            await asyncio.gather(asyncio.to_thread(tick),
                                 asyncio.to_thread(job_events))
        received = []
        while True:
            event = await sub.get(timeout=0.3)
            if event is None:
                break
            received.append(event)
        hub.unsubscribe(sub)
        return received

    received = asyncio.run(scenario())
    types = [e.type for e in received]
    assert "run.status" in types
    assert types[-2:] == ["job.progress", "job.done"]
    assert received[-1].data == {"job_id": "j1"}
    ids = [e.id for e in received]
    assert ids == sorted(ids)


def test_only_job_types_go_through_the_job_publish_path(test_datasets):
    from nanometa_live.api.event_types import HUB_EVENT_TYPES
    from nanometa_live.api.hub import StateHub
    assert {"job.progress", "job.done"} <= HUB_EVENT_TYPES
    hub = StateHub(MagicMock(), MagicMock())
    with pytest.raises(ValueError):
        hub.publish_job_event("run.status", "j1")


def test_progress_events_are_throttled():
    now = [100.0]
    jobs, hub = _manager(clock=lambda: now[0])
    window_done, go_on = threading.Event(), threading.Event()

    def work(report):
        for i in range(100):
            report(f"step {i}")
        window_done.set()
        go_on.wait(5)
        report("after the window")
        return "stopped"

    try:
        view = jobs.submit("stop", work)
        assert window_done.wait(5)
        # The trailing event of the window is published when it closes, so
        # the last text of a burst is announced without waiting for more.
        assert _wait(lambda: len(hub.of(view.id, "job.progress")) == 2)
        time.sleep(0.4)
        progress = hub.of(view.id, "job.progress")
        assert len(progress) == 2, "the start of the run and one trailing event"
        assert progress[-1][2].progress_text == "step 99"
        now[0] += 0.25
        go_on.set()
        assert _wait(lambda: _state(jobs, view.id) == "done")
        progress = hub.of(view.id, "job.progress")
        assert len(progress) == 3
        assert progress[-1][2].progress_text == "after the window"
        types = [t for t, _, _ in hub.of(view.id)]
        assert types[-1] == "job.done" and types.count("job.done") == 1
    finally:
        go_on.set()
        jobs.shutdown()


def test_a_failing_job_names_the_exception_type_only(caplog):
    jobs, hub = _manager()

    def fails(report):
        raise PermissionError("/Users/someone/secret/results is not writable")

    try:
        with caplog.at_level(logging.ERROR, logger="nanometa_live.api.jobs"):
            first = jobs.submit("start", fails)
            assert _wait(lambda: _state(jobs, first.id) == "failed")
            second = jobs.submit("start", fails)
            assert _wait(lambda: _state(jobs, second.id) == "failed")
            other = jobs.submit("stop", lambda report: (_ for _ in ()).throw(
                ValueError("another message")))
            assert _wait(lambda: _state(jobs, other.id) == "failed")
        failed = jobs.get(first.id)
        assert failed.outcome_text == \
            "The start could not be completed: PermissionError."
        assert "/Users" not in failed.outcome_text
        assert failed.ended_at is not None
        assert jobs.get(other.id).outcome_text == \
            "The stop could not be completed: ValueError."
        assert hub.of(first.id)[-1][0] == "job.done"
        logged = [r for r in caplog.records if r.name == "nanometa_live.api.jobs"]
        assert len(logged) == 2, "once per message"
        assert "secret/results is not writable" in logged[0].getMessage()
    finally:
        jobs.shutdown()


def test_old_jobs_are_dropped_after_10_minutes_or_50_jobs():
    from nanometa_live.api.jobs import JobManager
    now = [0.0]
    hub = RecordingHub()
    jobs = JobManager(hub, clock=lambda: now[0])
    hub.manager = jobs
    try:
        first = jobs.submit("stop", lambda report: "stopped")
        assert _wait(lambda: _state(jobs, first.id) == "done")
        now[0] += 599.0
        assert jobs.get(first.id) is not None
        now[0] += 1.0
        assert jobs.get(first.id) is None
        assert first.id not in [v.id for v in jobs.list()]

        ids = [jobs.submit("stop", lambda report: "stopped").id
               for _ in range(60)]
        assert _wait(lambda: all(_state(jobs, i) in (None, "done") for i in ids))
        listed = jobs.list()
        assert [v.id for v in listed] == ids[::-1][:50]
        assert all(jobs.get(i) is None for i in ids[:10])
    finally:
        jobs.shutdown()


def test_a_running_job_is_never_dropped():
    now = [0.0]
    jobs, _ = _manager(clock=lambda: now[0], keep_max=2)
    hold = threading.Event()
    try:
        running = jobs.submit("start", lambda report: (hold.wait(5), "ok")[1])
        assert _wait(lambda: _state(jobs, running.id) == "running")
        for _ in range(3):
            v = jobs.submit("stop", lambda report: "stopped")
            assert _wait(lambda: _state(jobs, v.id) in (None, "done"))
        now[0] += 10_000.0
        assert jobs.get(running.id).state == "running"
    finally:
        hold.set()
        jobs.shutdown()


def test_shutdown_waits_for_no_job_longer_than_5_s():
    from nanometa_live.api import jobs as jobs_mod
    assert jobs_mod.SHUTDOWN_WAIT_S == 5.0
    jobs, hub = _manager(workers=1)
    hold = threading.Event()
    try:
        stuck = jobs.submit("stop", lambda report: (hold.wait(30), "late")[1])
        assert _wait(lambda: _state(jobs, stuck.id) == "running")
        waiting = jobs.submit("start", lambda report: "never")
        workers = [t for t in threading.enumerate()
                   if t.name.startswith("nanometa-job-")]
        assert workers and all(t.daemon for t in workers), \
            "a stuck job must not keep the process alive at exit"
        with patch.object(jobs_mod, "SHUTDOWN_WAIT_S", 0.3):
            started = time.monotonic()
            jobs.shutdown()
            elapsed = time.monotonic() - started
        assert elapsed < 1.5
        assert jobs.get(stuck.id).state == "running"
        not_run = jobs.get(waiting.id)
        assert not_run.state == "failed"
        assert not_run.outcome_text == \
            "The start did not run: the server is stopping."
        late = jobs.submit("stop", lambda report: "never")
        assert late.state == "failed"
        assert late.outcome_text == \
            "The stop did not run: the server is stopping."
    finally:
        hold.set()


def test_shutdown_cancels_a_running_cancellable_job_and_waits_for_it():
    """A server that stops cancels each running cancellable job and waits
    for it to remove what it wrote (plan 4f final review, I1); a job that
    cannot be cancelled is waited for at most ``SHUTDOWN_WAIT_S`` and is not
    told anything."""
    from nanometa_live.api import jobs as jobs_mod
    from nanometa_live.api.jobs import JobCancelled
    jobs, hub = _manager(workers=3)
    cleaned, hold = threading.Event(), threading.Event()
    told = []

    def cooperative(report):
        try:
            while True:
                report("working")
                time.sleep(0.02)
        except JobCancelled:
            time.sleep(0.6)       # longer than the plain wait below
            cleaned.set()
            raise

    def stubborn(report):
        try:
            hold.wait(30)
            report("still here")
        except JobCancelled:
            told.append(True)
            raise
        return "late"

    try:
        export = jobs.submit("bundle_export", cooperative, cancellable=True)
        start = jobs.submit("start", stubborn)
        assert _wait(lambda: _state(jobs, export.id) == "running"
                     and _state(jobs, start.id) == "running")
        with patch.object(jobs_mod, "SHUTDOWN_WAIT_S", 0.2):
            began = time.monotonic()
            jobs.shutdown()
            elapsed = time.monotonic() - began
        assert cleaned.is_set()
        ended = jobs.get(export.id)
        assert ended.state == "cancelled"
        assert ended.outcome_text == jobs_mod.CANCELLED_TEXT
        assert hub.of(export.id, "job.done")
        # The plain wait bounds the job that cannot be cancelled; the
        # cancelled one's wait does not extend it.
        assert jobs.get(start.id).state == "running"
        assert elapsed < 3.0
    finally:
        hold.set()
    assert _wait(lambda: _state(jobs, start.id) == "done")
    assert told == []


def test_shutdown_waits_long_enough_for_a_child_process_to_be_killed():
    """A cancelled bundle job ends its child with SIGTERM and, after
    ``CHILD_GRACE_S``, SIGKILL, asked every ``POLL_S``; the shutdown's wait
    for a cancelled job covers that and leaves time to remove the partial
    file."""
    from nanometa_live.api import jobs as jobs_mod
    from nanometa_live.core.workflow import bundle_children as children
    assert jobs_mod.SHUTDOWN_CANCEL_WAIT_S >= \
        children.CHILD_GRACE_S + children.POLL_S + 4.0
    assert jobs_mod.SHUTDOWN_CANCEL_WAIT_S <= 20.0


def test_the_quiet_tick_is_unchanged(test_datasets):
    """A job running beside the hub adds nothing to a quiet tick: one
    ``check_data_freshness`` call, no report parse, no event and no call
    into the job manager."""
    from nanometa_live.api import hub as hub_mod
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.jobs import JobManager
    from nanometa_live.api.config_service import ConfigService
    from nanometa_live.viewmodels import verdict

    class Backend:
        status, config = {"running": True, "files_processed": 3}, None

        def get_status(self):
            return dict(self.status)

    backend = Backend()
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    hub = StateHub(backend, session)
    jobs = JobManager(hub)
    hold = threading.Event()
    try:
        running = jobs.submit("stop", lambda report: (hold.wait(5), "ok")[1])
        assert _wait(lambda: _state(jobs, running.id) == "running")
        hub.tick()
        calls = []
        spies = [patch.object(JobManager, name, side_effect=lambda *a, n=name,
                              **k: calls.append(n))
                 for name in ("submit", "get", "list", "shutdown")]
        with patch.object(hub_mod, "check_data_freshness",
                          wraps=hub_mod.check_data_freshness) as fresh, \
             patch.object(verdict, "load_kraken_data") as load:
            for spy in spies:
                spy.start()
            try:
                assert hub.tick() == []
            finally:
                for spy in spies:
                    spy.stop()
        assert fresh.call_count == 1
        load.assert_not_called()
        assert calls == []
    finally:
        hold.set()
        jobs.shutdown()


def test_the_job_manager_imports_no_dash():
    code = ("import sys, nanometa_live.api.jobs; "
            "print(sorted(m for m in sys.modules "
            "if m.split('.')[0] in ('dash', 'fastapi', 'pydantic')))")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"


# ----------------------------------------------------------------------
# GET /jobs and GET /jobs/{id}
# ----------------------------------------------------------------------

def _client(jobs):
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    return TestClient(create_api(MagicMock(), MagicMock(), MagicMock(),
                                 jobs=jobs))


def test_get_jobs_lists_the_jobs_newest_first():
    jobs, _ = _manager()
    try:
        a = jobs.submit("start", lambda report: "The run started.")
        b = jobs.submit("stop", lambda report: "The run stopped.")
        assert _wait(lambda: _state(jobs, a.id) == _state(jobs, b.id) == "done")
        client = _client(jobs)
        body = client.get("/api/v1/jobs").json()
        assert [j["id"] for j in body["jobs"]] == [b.id, a.id]
        one = client.get(f"/api/v1/jobs/{a.id}")
        assert one.status_code == 200
        assert one.json() == {
            "id": a.id, "kind": "start", "state": "done",
            "progress_text": None, "outcome_text": "The run started.",
            "started_at": jobs.get(a.id).started_at,
            "ended_at": jobs.get(a.id).ended_at, "cancellable": False}
    finally:
        jobs.shutdown()


def test_an_unknown_job_is_404_with_a_sentence():
    from nanometa_live.api.jobs import UNKNOWN_JOB
    jobs, _ = _manager()
    try:
        answer = _client(jobs).get("/api/v1/jobs/not-a-job")
        assert answer.status_code == 404
        assert answer.json() == {"detail": UNKNOWN_JOB}
        assert UNKNOWN_JOB.endswith(".") and "10 minutes" in UNKNOWN_JOB
    finally:
        jobs.shutdown()


def test_the_job_routes_are_reads_and_need_no_token():
    jobs, _ = _manager()
    try:
        client = _client(jobs)
        assert client.get("/api/v1/jobs",
                          headers={"Origin": "http://evil.example"}
                          ).status_code == 200
    finally:
        jobs.shutdown()


def test_the_lifespan_shuts_the_job_manager_down(tmp_path, sample_config,
                                                 test_datasets):
    from fastapi.testclient import TestClient
    from nanometa_live.api.jobs import JobManager
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.app.app import create_app
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    dash_app = create_app(sample_config, str(tmp_path), backend)
    try:
        asgi = build_asgi_app(dash_app, backend, sample_config)
        assert isinstance(asgi.state.jobs, JobManager)
        with patch.object(JobManager, "shutdown") as shutdown:
            with TestClient(asgi) as client:
                assert client.get("/api/v1/jobs").json() == {"jobs": []}
                shutdown.assert_not_called()
            shutdown.assert_called_once_with()
    finally:
        set_config_service(None)


# ----------------------------------------------------------------------
# Fix round 1: any exception ends a job; report() waits for a tick
# ----------------------------------------------------------------------

@pytest.mark.parametrize("exc_type", [SystemExit, KeyboardInterrupt])
def test_a_job_ends_on_any_exception_and_its_worker_keeps_working(exc_type):
    """A BaseException from a job ends it failed with job.done, and the one
    worker goes on to run the next job."""
    jobs, hub = _manager(workers=1)

    def leaves(report):
        raise exc_type()

    try:
        first = jobs.submit("start", leaves)
        second = jobs.submit("stop", lambda report: "The run stopped.")
        assert _wait(lambda: _state(jobs, first.id) == "failed", 3)
        assert jobs.get(first.id).outcome_text == \
            f"The start could not be completed: {exc_type.__name__}."
        assert hub.of(first.id)[-1][0] == "job.done"
        assert _wait(lambda: _state(jobs, second.id) == "done", 3)
        workers = [t for t in threading.enumerate()
                   if t.name.startswith("nanometa-job-") and t.is_alive()]
        assert len(jobs._threads) == 1 and jobs._threads[0] in workers
    finally:
        jobs.shutdown()


def test_a_worker_that_dies_is_replaced():
    """Should a worker thread end through an error outside a job, it leaves
    the pool and a replacement runs the jobs still queued."""
    from nanometa_live.api.jobs import JobManager
    jobs, _ = _manager(workers=1)
    real_run = JobManager._run
    calls = []

    def run_once_broken(self, job_id):
        calls.append(job_id)
        if len(calls) == 1:
            raise RuntimeError("worker broken")
        real_run(self, job_id)

    try:
        with patch.object(JobManager, "_run", run_once_broken):
            lost = jobs.submit("start", lambda report: "never")
            later = jobs.submit("stop", lambda report: "The run stopped.")
            assert _wait(lambda: _state(jobs, later.id) == "done", 3)
        assert jobs.get(lost.id).state == "queued"
        assert len(jobs._threads) == 1
    finally:
        jobs.shutdown()


def test_report_waits_for_a_slow_tick_and_then_completes(test_datasets):
    """The premise of report()'s lock rule: a job's event waits for a tick
    in progress and goes on once it ends (no shared lock held, no
    deadlock)."""
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.jobs import JobManager
    from nanometa_live.api.config_service import ConfigService

    class Backend:
        status, config = {}, None

        def get_status(self):
            return dict(self.status)

    backend = Backend()
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    hub = StateHub(backend, session)
    hub.tick()
    jobs = JobManager(hub)
    real_tick = StateHub._tick_serialised
    inside, tick_end = threading.Event(), []

    def slow_tick(self):
        inside.set()
        time.sleep(0.5)
        result = real_tick(self)
        tick_end.append(time.monotonic())
        return result

    reported = []
    try:
        with patch.object(StateHub, "_tick_serialised", slow_tick):
            ticker = threading.Thread(target=hub.tick)
            ticker.start()
            assert inside.wait(5)

            def work(report):
                report("Moving the earlier results to a subfolder")
                reported.append(time.monotonic())
                return "done"

            view = jobs.submit("start", work)
            assert _wait(lambda: _state(jobs, view.id) == "done", 3), \
                "the job must complete once the tick ends"
            ticker.join(5)
        assert tick_end and reported
        assert reported[0] >= tick_end[0], "the job waited for the tick"
    finally:
        jobs.shutdown()


# ----------------------------------------------------------------------
# Plan 4c, Task 3: a job can be cancelled
# ----------------------------------------------------------------------

def test_a_job_that_keeps_its_work_states_what_it_kept_when_cancelled():
    """Plan 4e: a job asks ``cancel_requested`` between its items (its work
    does not call report() there) and ends cancelled with the sentence its
    JobCancelled carries; another job's request is its own."""
    from nanometa_live.api.jobs import JobCancelled
    jobs, _hub = _manager()
    started, go_on = threading.Event(), threading.Event()
    held = {}

    def work(report):
        started.set()
        go_on.wait(5)
        if jobs.cancel_requested(held["id"]):
            raise JobCancelled("Cancelled: 2 genomes were fetched before the "
                               "cancel.")
        return "never"

    try:
        view = jobs.submit("preparation", work, cancellable=True)
        held["id"] = view.id
        other = jobs.submit("preparation", lambda report: "done",
                            cancellable=True)
        assert started.wait(5)
        assert jobs.cancel_requested(view.id) is False
        assert jobs.cancel(view.id) is True
        assert jobs.cancel_requested(view.id) is True
        assert jobs.cancel_requested(other.id) is False
        assert jobs.cancel_requested("unknown") is False
        go_on.set()
        assert _wait(lambda: _state(jobs, view.id) == "cancelled")
        assert jobs.get(view.id).outcome_text == (
            "Cancelled: 2 genomes were fetched before the cancel.")
    finally:
        go_on.set()
        jobs.shutdown()


def test_a_cancel_request_ends_a_cooperative_job_as_cancelled():
    """After a cancel request the job's next report() raises JobCancelled;
    a job ending through it is cancelled with CANCELLED_TEXT and announced
    with job.done."""
    from nanometa_live.api.jobs import CANCELLED_TEXT, JobCancelled
    jobs, hub = _manager()
    started, go_on = threading.Event(), threading.Event()
    seen = []

    def work(report):
        report("Copying raw result files (10%)")
        started.set()
        go_on.wait(5)
        try:
            report("Building the HTML report... (85%)")
        except JobCancelled:
            seen.append("cancelled")
            raise
        return "never"

    try:
        view = jobs.submit("export", work, cancellable=True)
        assert view.cancellable is True
        assert started.wait(5)
        assert jobs.cancel(view.id) is True
        go_on.set()
        assert _wait(lambda: _state(jobs, view.id) == "cancelled")
        ended = jobs.get(view.id)
        assert ended.outcome_text == CANCELLED_TEXT == \
            "Cancelled; nothing was kept."
        assert ended.ended_at is not None
        assert seen == ["cancelled"]
        # The progress text the cancel interrupted is not overwritten.
        assert ended.progress_text == "Copying raw result files (10%)"
        assert hub.of(view.id)[-1][0] == "job.done"
        assert hub.of(view.id)[-1][2].state == "cancelled"
        # A job that has ended cannot be cancelled again.
        assert jobs.cancel(view.id) is False
        assert issubclass(JobCancelled, Exception)
    finally:
        go_on.set()
        jobs.shutdown()


def test_a_queued_job_cancelled_never_runs():
    from nanometa_live.api.jobs import CANCELLED_TEXT
    jobs, hub = _manager(workers=1)
    hold, ran = threading.Event(), []
    try:
        first = jobs.submit("export", lambda report: hold.wait(5) and "done")
        queued = jobs.submit("export", lambda report: ran.append(1) or "ran",
                             cancellable=True)
        assert jobs.get(queued.id).state == "queued"
        assert jobs.cancel(queued.id) is True
        cancelled = jobs.get(queued.id)
        assert cancelled.state == "cancelled"
        assert cancelled.outcome_text == CANCELLED_TEXT
        assert hub.of(queued.id, "job.done")
        hold.set()
        assert _wait(lambda: _state(jobs, first.id) == "done")
        time.sleep(0.1)
        assert ran == [] and jobs.get(queued.id).state == "cancelled"
    finally:
        hold.set()
        jobs.shutdown()


def test_a_job_that_is_not_cancellable_refuses_a_cancel():
    jobs, hub = _manager()
    hold = threading.Event()
    try:
        view = jobs.submit("start", lambda report: hold.wait(5) and "started")
        assert view.cancellable is False
        assert _wait(lambda: _state(jobs, view.id) == "running")
        assert jobs.cancel(view.id) is False
        assert jobs.cancel("not-a-job") is False
        hold.set()
        assert _wait(lambda: _state(jobs, view.id) == "done")
        assert jobs.get(view.id).outcome_text == "started"
    finally:
        hold.set()
        jobs.shutdown()


def test_a_job_can_stop_being_cancellable_and_says_why():
    """refuse_cancel (plan 4f, an import's copy): from then on a cancel is
    refused with the job's sentence, and a cancel asked for but not yet
    taken is dropped and reported, so the job can say it ran to its end."""
    jobs, hub = _manager()
    asked, go_on = threading.Event(), threading.Event()
    seen = []

    def work(report):
        report("Checking the bundle's contents...")
        asked.set()
        go_on.wait(5)
        seen.append(jobs.refuse_cancel(view.id, "This step cannot be cancelled."))
        report("Copying into this installation.")   # does not raise
        return "Imported."

    try:
        view = jobs.submit("bundle_import", work, cancellable=True)
        assert asked.wait(5)
        assert jobs.cancel(view.id) is True          # taken, not yet seen
        go_on.set()
        assert _wait(lambda: _state(jobs, view.id) == "done")
        ended = jobs.get(view.id)
        assert seen == [True]
        assert ended.cancellable is False
        assert ended.outcome_text == "Imported."
        assert jobs.cancel(view.id) is False
        assert jobs.cancel_refusal(view.id) == "This step cannot be cancelled."
        assert jobs.cancel_refusal("not-a-job") is None
        assert jobs.refuse_cancel("not-a-job", "x") is False
    finally:
        go_on.set()
        jobs.shutdown()


def test_cancel_is_a_guarded_route(tmp_path):
    """POST /jobs/{id}/cancel takes the write guard: 202 with the job, 409
    naming why not, 404 for an unknown job, 403 without the page's token."""
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    from nanometa_live.api.jobs import UNKNOWN_JOB
    from nanometa_live.api.write_guard import require_write

    local = "http://127.0.0.1:8050"
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    jobs, _ = _manager()
    hold = threading.Event()
    app = create_api(MagicMock(), MagicMock(), MagicMock(), jobs=jobs,
                     frontend_dist=dist)
    from tests.test_api_exports import api_routes
    route = next(r for r in api_routes(app)
                 if r.path == "/api/v1/jobs/{job_id}/cancel")
    assert any(d.call is require_write for d in route.dependant.dependencies)
    client = TestClient(app, base_url=local, client=("127.0.0.1", 50000))
    stranger = TestClient(app, base_url=local, client=("127.0.0.1", 50001))
    assert client.get("/v2/").status_code == 200
    origin = {"Origin": local}
    try:
        def cooperative(report):
            while not hold.is_set():
                report("Copying raw result files (10%)")
                time.sleep(0.02)
            return "done"

        export = jobs.submit("export", cooperative, cancellable=True)
        start = jobs.submit("start", lambda report: hold.wait(5) and "started")
        assert _wait(lambda: _state(jobs, export.id) == "running")
        assert _wait(lambda: _state(jobs, start.id) == "running")

        refused = stranger.post(f"/api/v1/jobs/{export.id}/cancel",
                                headers=origin)
        assert refused.status_code == 403
        assert jobs.get(export.id).state == "running"

        not_cancellable = client.post(f"/api/v1/jobs/{start.id}/cancel",
                                      headers=origin)
        assert not_cancellable.status_code == 409
        body = not_cancellable.json()
        assert body["code"] == "not_cancellable"
        assert body["detail"].endswith(".")

        unknown = client.post("/api/v1/jobs/nope/cancel", headers=origin)
        assert unknown.status_code == 404
        assert unknown.json() == {"detail": UNKNOWN_JOB}

        accepted = client.post(f"/api/v1/jobs/{export.id}/cancel",
                               headers=origin)
        assert accepted.status_code == 202
        assert accepted.json()["id"] == export.id
        assert accepted.json()["cancellable"] is True
        assert _wait(lambda: _state(jobs, export.id) == "cancelled")

        ended = client.post(f"/api/v1/jobs/{export.id}/cancel", headers=origin)
        assert ended.status_code == 409
        assert ended.json()["code"] == "ended"
        assert ended.json()["detail"].endswith(".")
    finally:
        hold.set()
        jobs.shutdown()
