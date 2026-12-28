"""The readiness service: one main-process holder of the readiness result.

The periodic readiness probes (``docker info``, ``nextflow -version`` and the
rest of ``ReadinessChecker``) run in one daemon thread of the app process.
Dash's gate callback and the API session submit their configuration to it,
Dash's publisher and the state hub read its latest result, and the "Check
Everything" worker's result is adopted into it. These tests drive the
thread's step directly (``_drain``) so the time-to-live decisions can be
checked with an injected clock; one test runs the real thread.
"""

import threading
import time

import pytest

from nanometa_live.core.workflow.readiness_checker import (
    CheckResult,
    ReadinessReport,
    Severity,
)
from nanometa_live.viewmodels import readiness as vm
from nanometa_live.viewmodels.readiness import (
    READINESS_TTL_S,
    ReadinessService,
    readiness_fingerprint,
)

pytestmark = pytest.mark.unit

CONFIG = {"kraken_db": "/db", "pipeline_profile": "conda"}
ENTRIES = [{"name": "Escherichia coli", "taxid": 562, "enabled": True}]


def _report(passed=True):
    return ReadinessReport(checks=[
        CheckResult("Kraken2 Database", passed, Severity.CRITICAL,
                    "found" if passed else "not found"),
        CheckResult("Docker", True, Severity.WARNING, "running"),
    ])


class FakeChecker:
    """A checker factory and checker in one; records every check."""

    def __init__(self):
        self.calls = []
        self.report = _report()
        self.error = None

    def __call__(self):
        return self

    def check_readiness(self, config, watchlist_entries=None,
                        reload_genomes=False):
        self.calls.append({"config": config, "entries": watchlist_entries,
                           "reload_genomes": reload_genomes})
        if self.error is not None:
            raise self.error
        return self.report


class Clock:
    def __init__(self):
        self.now = 10_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def fake_checker():
    return FakeChecker()


@pytest.fixture
def clock():
    return Clock()


def _service(fake_checker, clock=None):
    if clock is None:
        return ReadinessService(checker_factory=fake_checker)
    return ReadinessService(checker_factory=fake_checker, clock=clock)


def _drain(service):
    """Run the step the probe thread runs when it is woken; True if it was."""
    if not service._wakeup.is_set():
        return False
    service._wakeup.clear()
    service._probe_once()
    return True


def test_submit_computes_once_and_latest_returns_it(fake_checker):
    service = _service(fake_checker)
    service.ensure_started()
    service.submit(CONFIG, ENTRIES)
    deadline = time.monotonic() + 10
    while not service.latest().checked and time.monotonic() < deadline:
        time.sleep(0.01)
    snap = service.latest()
    assert snap.checked is True
    assert len(fake_checker.calls) == 1
    assert fake_checker.calls[0]["entries"] == ENTRIES
    assert snap.state["ready"] is True
    assert [c["name"] for c in snap.state["checks"]] == [
        "Kraken2 Database", "Docker"]
    assert snap.fingerprint == readiness_fingerprint(CONFIG, ENTRIES)
    assert snap.ts > 0.0


def test_ensure_started_is_idempotent_across_threads(fake_checker):
    service = _service(fake_checker)

    def _probe_threads():
        return [t for t in threading.enumerate()
                if t.name == "readiness-probes" and t.is_alive()]

    before = len(_probe_threads())
    callers = [threading.Thread(target=service.ensure_started)
               for _ in range(8)]
    for t in callers:
        t.start()
    for t in callers:
        t.join()
    assert len(_probe_threads()) == before + 1
    assert service._thread.daemon is True


def test_same_inputs_within_the_ttl_do_not_recompute(fake_checker, clock):
    service = _service(fake_checker, clock)
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    assert len(fake_checker.calls) == 1

    clock.now += READINESS_TTL_S / 2
    service.submit(CONFIG, ENTRIES)
    assert not _drain(service)
    assert len(fake_checker.calls) == 1

    clock.now += READINESS_TTL_S
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    assert len(fake_checker.calls) == 2


def test_a_changed_fingerprint_recomputes(fake_checker):
    service = _service(fake_checker)
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    other = {**CONFIG, "kraken_db": "/other-db"}
    service.submit(other, ENTRIES)
    assert _drain(service)
    assert len(fake_checker.calls) == 2
    assert fake_checker.calls[1]["config"] == other
    assert service.latest().fingerprint == readiness_fingerprint(other, ENTRIES)
    # Disabling the only watched organism changes the fingerprint too.
    service.submit(other, [dict(ENTRIES[0], enabled=False)])
    assert _drain(service)
    assert len(fake_checker.calls) == 3


def test_force_and_genome_change_recompute_inside_the_ttl(fake_checker):
    service = _service(fake_checker)
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)

    service.submit(CONFIG, ENTRIES, force=True)
    assert _drain(service)
    assert fake_checker.calls[-1]["reload_genomes"] is False

    service.submit(CONFIG, ENTRIES, genome_changed=True)
    assert _drain(service)
    assert fake_checker.calls[-1]["reload_genomes"] is True

    # The genome flag is consumed by the probe that read it.
    service.submit(CONFIG, ENTRIES, force=True)
    assert _drain(service)
    assert fake_checker.calls[-1]["reload_genomes"] is False
    assert len(fake_checker.calls) == 4


def test_none_entries_are_read_from_the_live_watchlist(monkeypatch):
    seen = []

    def snapshot(config):
        seen.append(config)
        return list(ENTRIES)

    monkeypatch.setattr(vm, "watchlist_entries_snapshot", snapshot)
    checker = FakeChecker()
    service = ReadinessService(checker_factory=checker)
    service.submit(CONFIG)
    assert seen == [CONFIG]
    assert _drain(service)
    assert checker.calls[0]["entries"] == ENTRIES

    explicit = ReadinessService(checker_factory=FakeChecker())
    explicit.submit(CONFIG, list(ENTRIES))
    assert _drain(explicit)
    assert service.latest().fingerprint == explicit.latest().fingerprint
    assert len(seen) == 1, "an explicit list must not read the live watchlist"


def test_checker_exception_becomes_an_error_state(fake_checker):
    fake_checker.error = RuntimeError("docker info hung")
    service = _service(fake_checker)
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    snap = service.latest()
    assert snap.checked is True
    assert snap.state["ready"] is False
    assert snap.state["checks"] == []
    assert snap.state["error"] == "docker info hung"


def test_no_configuration_runs_no_check(fake_checker):
    service = _service(fake_checker)
    service.submit(None, [])
    service._wakeup.set()   # the thread also wakes on its own every TTL
    assert _drain(service)
    assert fake_checker.calls == []
    assert service.latest().checked is False


def test_on_change_fires_only_when_the_result_differs(fake_checker):
    service = _service(fake_checker)
    fired = []
    service.on_change = lambda: fired.append(1)

    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    assert len(fired) == 1, "the first result is a change from not checked"

    first = service.latest().state
    service.submit(CONFIG, ENTRIES, force=True)
    assert _drain(service)
    assert len(fake_checker.calls) == 2
    assert len(fired) == 1, "a new computed_at alone is not a change"
    assert service.latest().state["computed_at"] >= first["computed_at"]

    fake_checker.report = _report(passed=False)
    service.submit(CONFIG, ENTRIES, force=True)
    assert _drain(service)
    assert len(fired) == 2


def test_on_change_fires_when_an_equal_result_describes_another_configuration(fake_checker):
    # The hub is woken at once, so the run controls (which compare the held
    # fingerprint with the configuration being launched) follow without
    # waiting for the hub's idle interval.
    service = _service(fake_checker)
    fired = []
    service.on_change = lambda: fired.append(1)
    assert service.adopt(_state(1000.0), "fp-one")
    assert len(fired) == 1
    assert service.adopt(_state(2000.0), "fp-two")
    assert len(fired) == 2
    assert service.adopt(_state(3000.0), "fp-two")
    assert len(fired) == 2, "the same configuration and content is not a change"


def test_a_failing_on_change_hook_does_not_lose_the_result(fake_checker):
    service = _service(fake_checker)

    def boom():
        raise RuntimeError("hook failed")

    service.on_change = boom
    service.submit(CONFIG, ENTRIES)
    assert _drain(service)
    assert service.latest().checked is True


def _state(computed_at, passed=True):
    return {
        "ready": passed,
        "summary": {"total": 1, "passed": int(passed), "failed": int(not passed),
                    "critical_failures": int(not passed), "warnings": 0},
        "checks": [{"name": "Kraken2 Database", "passed": passed,
                    "severity": "critical",
                    "message": "found" if passed else "not found"}],
        "computed_at": computed_at,
        "error": None,
    }


def test_adopt_takes_a_newer_state_and_refuses_an_older_one(fake_checker):
    service = _service(fake_checker)
    fired = []
    service.on_change = lambda: fired.append(1)
    fingerprint = readiness_fingerprint(CONFIG, ENTRIES)

    assert service.adopt(_state(2000.0), fingerprint) is True
    snap = service.latest()
    assert snap.checked is True
    assert snap.state == _state(2000.0)
    assert snap.fingerprint == fingerprint
    assert len(fired) == 1

    assert service.adopt(_state(1500.0, passed=False), fingerprint) is False
    assert service.adopt(_state(2000.0, passed=False), fingerprint) is False
    assert service.adopt({"ready": False, "checks": []}, fingerprint) is False
    assert service.latest().state == _state(2000.0)
    assert len(fired) == 1

    # An adopted result renews the probe window: the same inputs submitted
    # right after it do not run the probes a second time.
    service.submit(CONFIG, ENTRIES)
    assert not _drain(service)
    assert fake_checker.calls == []


def test_never_submitted_reads_not_checked():
    snap = ReadinessService().latest()
    assert snap.checked is False and snap.state["ready"] is False
    assert snap.ts == 0.0
    assert snap.state["computed_at"] is None
    assert snap.state["error"] is None


def test_get_readiness_service_returns_one_instance_per_process():
    assert vm.get_readiness_service() is vm.get_readiness_service()


def test_a_late_worker_result_for_old_inputs_does_not_replace_the_current_one(
        fake_checker):
    # The review's sequence: Check Everything is requested with config A,
    # the operator applies B, the thread checks B, and A's result arrives
    # afterwards with a newer computed_at.
    config_a = CONFIG
    config_b = {**CONFIG, "kraken_db": "/db-b"}
    fp_a = readiness_fingerprint(config_a, ENTRIES)
    fp_b = readiness_fingerprint(config_b, ENTRIES)
    service = _service(fake_checker)
    service.submit(config_a, ENTRIES)       # the worker starts on A
    service.submit(config_b, ENTRIES)       # the operator applies B
    assert _drain(service)                  # the thread checks B
    held_b = service.latest()
    assert held_b.fingerprint == fp_b

    late_a = _state(held_b.state["computed_at"] + 10.0, passed=False)
    assert service.adopt(late_a, fp_a) is False
    snap = service.latest()
    assert snap.fingerprint == fp_b and snap.state == held_b.state
    # B's window stands: the next submission of B runs no second check.
    service.submit(config_b, ENTRIES)
    assert not _drain(service)
    assert len(fake_checker.calls) == 1


def test_a_result_for_other_inputs_does_not_renew_the_window_of_the_current(
        fake_checker):
    # Nothing is held for the current inputs (B) yet, so a result for A may
    # be shown, but it must not stand for B: the thread is woken to check B.
    config_b = {**CONFIG, "kraken_db": "/db-b"}
    fp_a = readiness_fingerprint(CONFIG, ENTRIES)
    service = _service(fake_checker)
    service.submit(config_b, ENTRIES)
    service._wakeup.clear()
    assert service.adopt(_state(2000.0), fp_a) is True
    assert service._wakeup.is_set(), "B must still be checked"
    assert _drain(service)
    assert fake_checker.calls[-1]["config"] == config_b
    assert service.latest().fingerprint == readiness_fingerprint(config_b, ENTRIES)


def _malformed(kind):
    state = _state(2000.0)
    if kind == "unknown severity":
        state["checks"][0]["severity"] = "fatal"
    elif kind == "None message":
        state["checks"][0]["message"] = None
    elif kind == "None name":
        state["checks"][0]["name"] = None
    elif kind == "passed not a bool":
        state["checks"][0]["passed"] = "yes"
    elif kind == "checks not a list":
        state["checks"] = {"Kraken2 Database": True}
    elif kind == "check not a dict":
        state["checks"] = ["Kraken2 Database"]
    elif kind == "summary count not an int":
        state["summary"]["total"] = "one"
    elif kind == "ready not a bool":
        state["ready"] = "true"
    elif kind == "error not a str":
        state["error"] = {"message": "x"}
    elif kind == "not a dict":
        state = ["ready"]
    return state


_MALFORMED = ["unknown severity", "None message", "None name",
              "passed not a bool", "checks not a list", "check not a dict",
              "summary count not an int", "ready not a bool",
              "error not a str", "not a dict"]


@pytest.mark.parametrize("kind", _MALFORMED)
def test_adopt_refuses_a_state_without_the_store_schema(kind, caplog):
    import logging
    service = ReadinessService(checker_factory=FakeChecker())
    assert service.adopt(_state(1000.0), "fp")
    caplog.set_level(logging.DEBUG, logger="nanometa_live.viewmodels.readiness")
    assert service.adopt(_malformed(kind), "fp") is False
    assert service.latest().state == _state(1000.0)
    lines = [r for r in caplog.records
             if r.name == "nanometa_live.viewmodels.readiness"]
    assert len(lines) == 1 and lines[0].levelno == logging.DEBUG


def test_adopt_takes_both_shapes_the_store_is_written_in():
    service = ReadinessService(checker_factory=FakeChecker())
    assert service.adopt(vm.serialize_report(_report()), "fp")
    error_state = vm.empty_readiness_state("docker info hung")
    error_state["computed_at"] += 1.0
    assert service.adopt(error_state, "fp")


# --------------------------------------------------------------------------- #
# Dash reads and feeds the process service
# --------------------------------------------------------------------------- #

class TestDashUsesTheService:
    """The Dash publisher reads the service; the adopt callback feeds it.

    The conftest fixture makes ``get_readiness_service()`` a fresh service
    for each test.
    """

    @staticmethod
    def _app():
        from unittest.mock import MagicMock
        from dash import Dash
        from nanometa_live.app.callbacks.readiness import register_readiness
        app = Dash(__name__, suppress_callback_exceptions=True)
        register_readiness(app, MagicMock())
        return app

    def _publisher(self, app):
        from dash_test_utils import get_callback_fn
        return get_callback_fn(app, "readiness-state.data",
                               input_contains="update-interval")

    def _adopter(self, app):
        from dash_test_utils import get_callback_fn
        return get_callback_fn(app, "readiness-adopted.data")

    def test_the_publisher_waits_for_a_first_result(self):
        from dash.exceptions import PreventUpdate
        fn = self._publisher(self._app())
        with pytest.raises(PreventUpdate):
            fn(1, None, {"ready": False, "checks": []})

    def test_the_publisher_copies_the_result_once_per_tab(self):
        from dash import no_update
        from dash.exceptions import PreventUpdate
        service = vm.get_readiness_service()
        assert service.adopt(_state(2000.0), "fp")
        fn = self._publisher(self._app())
        state, stamp = fn(1, None, {"ready": False, "checks": []})
        assert state == _state(2000.0)
        assert stamp == {"fingerprint": "fp", "ts": service.latest().ts}
        # The tab already holds this result.
        with pytest.raises(PreventUpdate):
            fn(2, stamp, state)
        # A newer result equal apart from computed_at renews the stamp and
        # leaves the Store alone, so the checklist does not re-open.
        assert service.adopt(_state(3000.0), "fp")
        state2, stamp2 = fn(3, stamp, state)
        assert state2 is no_update
        assert stamp2["ts"] == service.latest().ts

    def test_adopt_takes_the_fingerprint_the_worker_checked(self):
        # The worker writes its state and its stamp in one response; the
        # stamp names the inputs it checked, which the tab's current
        # app-config may no longer be.
        from dash.exceptions import PreventUpdate
        fn = self._adopter(self._app())
        stamp = {"fingerprint": "fp-worker", "ts": 1999.0}
        assert fn(_state(2000.0), stamp) == 2000.0
        snap = vm.get_readiness_service().latest()
        assert snap.checked and snap.state == _state(2000.0)
        assert snap.fingerprint == "fp-worker"
        # The publisher's copy of the same state is not adopted again.
        with pytest.raises(PreventUpdate):
            fn(_state(2000.0), stamp)

    @pytest.mark.parametrize("stamp", [None, {}, {"ts": 1.0},
                                       {"fingerprint": "", "ts": 1.0},
                                       {"fingerprint": 7, "ts": 1.0}])
    def test_adopt_without_a_usable_stamp_adopts_nothing(self, stamp):
        from dash.exceptions import PreventUpdate
        fn = self._adopter(self._app())
        with pytest.raises(PreventUpdate):
            fn(_state(2000.0), stamp)
        assert vm.get_readiness_service().latest().checked is False

    def test_every_readiness_callback_is_registered(self, tmp_path,
                                                     sample_config,
                                                     test_datasets):
        # Dash keys callback_map on Output plus Inputs: a new callback with
        # another's Output and Inputs silently replaces it.
        from unittest.mock import MagicMock
        from nanometa_live.app.app import create_app
        app = create_app(sample_config, str(tmp_path), MagicMock())
        keys = list(app.callback_map)

        def has(output_id):
            return any(output_id in k for k in keys)

        for output_id in ("readiness-adopted.data",
                          "readiness-recompute-due.data",
                          "readiness-badge.children",
                          "readiness-results.children",
                          "prep-db-prerequisite.children"):
            assert has(output_id), output_id
        writers = [k for k in keys if "readiness-state.data" in k]
        assert len(writers) == 2, writers   # the worker and the publisher


def test_each_input_is_dated_by_its_first_submit(fake_checker, clock):
    """The inputs the service is checking, and how long ago each inputs
    were first submitted: a resubmit keeps the date, also after other
    inputs came in between (two tabs on different configurations submit in
    turn), so a bound on that age cannot be renewed by resubmitting (plan
    4a Task 7: a tab polls fast only while its own check is pending)."""
    service = _service(fake_checker, clock)
    a = readiness_fingerprint({"kraken_db": "/a"}, [])
    b = readiness_fingerprint({"kraken_db": "/b"}, [])
    assert service.current_input() is None
    assert service.submitted_age(a) is None
    service.submit({"kraken_db": "/a"}, [])
    assert (service.current_input(), service.submitted_age(a)) == (a, 0.0)
    clock.now += 30
    service.submit({"kraken_db": "/a"}, [])
    assert service.submitted_age(a) == 30.0
    service.submit({"kraken_db": "/b"}, [])
    assert (service.current_input(), service.submitted_age(b)) == (b, 0.0)
    clock.now += 10
    service.submit({"kraken_db": "/a"}, [])
    assert (service.current_input(), service.submitted_age(a)) == (a, 40.0)
    for n in range(vm.SUBMITS_KEPT):
        service.submit({"kraken_db": f"/x{n}"}, [])
    assert service.submitted_age(b) is None      # only the latest are kept
