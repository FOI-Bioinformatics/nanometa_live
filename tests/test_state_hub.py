import asyncio
import os
import time
import pytest
from unittest.mock import MagicMock, patch

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self, status=None, config=None):
        self.status, self.config, self.fail = status or {}, config, False

    def get_status(self):
        if self.fail:
            raise RuntimeError("backend unavailable")
        return dict(self.status)


def _hub(main_dir, status=None):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend(status)
    session = ConfigService({"main_dir": str(main_dir)}, backend=backend)
    return StateHub(backend, session), backend, session


def _types(events):
    return [e.type for e in events]


def test_first_tick_publishes_everything(test_datasets):
    hub, _, _ = _hub(test_datasets["single_species"])
    assert set(_types(hub.tick())) == {
        "run.status", "results.changed", "config.changed", "samples.changed",
        "verdict.changed"}
    assert hub.snapshot().epoch == 1


def test_quiet_tick_publishes_nothing_and_parses_nothing(test_datasets):
    from nanometa_live.api import hub as hub_mod
    from nanometa_live.viewmodels import verdict
    hub, _, _ = _hub(test_datasets["single_species"])
    hub.tick()
    with patch.object(hub_mod, "check_data_freshness",
                      wraps=hub_mod.check_data_freshness) as fresh, \
         patch.object(verdict, "load_kraken_data") as load:
        assert hub.tick() == []
    assert fresh.call_count == 1
    load.assert_not_called()


def test_status_change_publishes_run_status(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    hub.tick()
    backend.status = {"running": True}
    types = _types(hub.tick())
    assert "run.status" in types
    assert set(types) <= {"run.status", "verdict.changed"}
    assert hub.snapshot().run.run_state == "ACTIVE"


def test_new_file_advances_the_epoch(test_datasets, tmp_path):
    import shutil
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    # Freshly generated datasets are only seconds old, so back-date the
    # whole copy first: the report touched below must then be the newest
    # file in its directory, or the fingerprint does not move.
    settled = time.time() - 120
    for root, _dirs, files in os.walk(main_dir):
        for name in files:
            os.utime(os.path.join(root, name), (settled, settled))
    hub, _, _ = _hub(main_dir)
    hub.tick()
    report = next((main_dir / "kraken2").glob("*.txt"))
    old = time.time() - 30
    os.utime(report, (old, old))
    assert "results.changed" in _types(hub.tick())
    assert hub.snapshot().epoch == 2


def test_switching_results_dir_republishes(test_datasets):
    hub, _, session = _hub(test_datasets["single_species"])
    hub.tick()
    session.adopt_launch({"main_dir": str(test_datasets["pathogen_detected"])})
    events = hub.tick()
    changed = next(e for e in events if e.type == "results.changed")
    assert changed.data["results_dir"] == str(test_datasets["pathogen_detected"])
    assert "samples.changed" in _types(events)
    assert hub.snapshot().results_dir == str(test_datasets["pathogen_detected"])


def test_lost_directory_is_reported_not_raised(test_datasets, tmp_path):
    import shutil
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    hub, backend, _ = _hub(main_dir, {})
    hub.tick()
    shutil.rmtree(main_dir)
    hub.tick()
    assert hub.snapshot().verdict.state == "RESULTS_UNAVAILABLE"


def test_lost_directory_during_a_run_is_reported_lost(test_datasets, tmp_path):
    # A results directory that existed and is gone outranks the starting
    # state in select_verdict, so a running pipeline whose results folder
    # was removed reads RESULTS_UNAVAILABLE, in the hub and in the Dash
    # path alike (fixed 2026-11-26).
    import shutil
    from nanometa_live.viewmodels.verdict import gather_verdict
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    status = {"running": True}
    hub, _, _ = _hub(main_dir, status)
    hub.tick()
    shutil.rmtree(main_dir)
    hub.tick()
    dash = gather_verdict(
        config={"main_dir": str(main_dir)}, status=status, dir_seen=True,
        validation_has_results=False, available_samples=None)
    assert hub.snapshot().verdict.state == dash.descriptor.state == "RESULTS_UNAVAILABLE"


def test_a_failing_backend_does_not_stop_the_hub(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    backend.fail = True
    hub.tick()
    backend.fail = False
    assert "run.status" in _types(hub.tick())


def test_a_raising_verdict_is_results_unreadable(test_datasets):
    from nanometa_live.api import hub as hub_mod
    hub, _, _ = _hub(test_datasets["single_species"])
    with patch.object(hub_mod, "server_verdict",
                      side_effect=ValueError("invalid literal for int()")):
        events = hub.tick()
    assert "verdict.changed" in _types(events)
    view = hub.snapshot().verdict
    assert view.state == "RESULTS_UNREADABLE"
    assert "ValueError: invalid literal for int()" in view.subtitle


def test_event_ids_increase(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    ids = [e.id for e in hub.tick()]
    backend.status = {"running": True}
    ids += [e.id for e in hub.tick()]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_make_event_ids_interleave_with_published_ids(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    ids = [e.id for e in hub.tick()]
    for i in range(3):
        made = hub.make_event("heartbeat", {"hub_age_s": 0.0})
        assert made.type == "heartbeat"
        ids.append(made.id)
        backend.status = {"files_processed": i}
        published = [e.id for e in hub.tick()]
        assert published
        ids += published
    assert all(a < b for a, b in zip(ids, ids[1:]))


def test_slow_subscriber_gets_resync(test_datasets, monkeypatch):
    from nanometa_live.api.hub import StateHub
    monkeypatch.setattr(StateHub, "QUEUE_MAX", 4)

    async def scenario():
        hub, backend, _ = _hub(test_datasets["single_species"])
        hub.tick()
        sub = hub.subscribe(asyncio.get_running_loop())
        for i in range(StateHub.QUEUE_MAX + 5):
            backend.status = {"files_processed": i}
            hub.tick()
        await asyncio.sleep(0)
        first = await sub.get(timeout=1)
        hub.unsubscribe(sub)
        return first, hub.subscriber_count()

    first, remaining = asyncio.run(scenario())
    assert first.type == "resync"
    assert remaining == 0


def test_a_transient_load_failure_recovers_on_the_next_tick(test_datasets):
    # gather_verdict catches a loader exception and returns RESULTS
    # UNREADABLE as an ordinary result; the hub must not hold it until the
    # tree next changes.
    from nanometa_live.viewmodels import verdict
    main_dir = str(test_datasets["pathogen_detected"])
    hub, _, _ = _hub(main_dir)
    with patch.object(verdict, "load_kraken_data",
                      side_effect=ValueError("truncated report")):
        hub.tick()
    assert hub.snapshot().verdict.state == "RESULTS_UNREADABLE"
    events = hub.tick()
    assert "verdict.changed" in _types(events)
    healthy = verdict.server_verdict(
        {"main_dir": main_dir}, {}, dir_seen=True).descriptor.state
    assert healthy != "RESULTS_UNREADABLE"
    assert hub.snapshot().verdict.state == healthy


def test_a_failed_configuration_read_is_retried(test_datasets):
    main_dir = str(test_datasets["pathogen_detected"])
    hub, _, session = _hub(main_dir)
    real = session.effective_config
    calls = []

    def fail_once(*args, **kwargs):
        # Only the tick's own read fails; the results directory, which the
        # session resolves through the same method, is still found.
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("config unavailable")
        return real(*args, **kwargs)

    with patch.object(session, "effective_config", side_effect=fail_once):
        hub.tick()
    assert hub.snapshot().results_dir == main_dir
    assert hub.snapshot().verdict.state == "STANDBY"
    events = hub.tick()
    assert "verdict.changed" in _types(events)
    assert hub.snapshot().verdict.state != "STANDBY"


def _running_hub(main_dir):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    launched = {"results_output_directory": str(main_dir),
                "negative_control_samples": []}
    backend = Backend({"running": True}, config=launched)
    session = ConfigService(dict(launched), backend=backend)
    return StateHub(backend, session), backend, session


def test_a_mid_run_negative_control_reaches_the_verdict_and_samples(test_datasets):
    from nanometa_live.api import hub as hub_mod
    main_dir = str(test_datasets["pathogen_detected"])
    hub, _, session = _running_hub(main_dir)
    hub.tick()
    first = hub.snapshot().samples[0].name
    session.adopt_launch({"results_output_directory": main_dir,
                        "negative_control_samples": [first]})
    with patch.object(hub_mod, "server_verdict",
                      wraps=hub_mod.server_verdict) as verdict:
        events = hub.tick()
    assert verdict.call_args.args[0]["negative_control_samples"] == [first]
    assert "samples.changed" in _types(events)
    assert [s.name for s in hub.snapshot().samples if s.negative_control] == [first]


def test_a_mid_run_folder_change_does_not_move_the_hub(test_datasets):
    main_dir = str(test_datasets["pathogen_detected"])
    hub, _, session = _running_hub(main_dir)
    hub.tick()
    session.adopt_launch({"results_output_directory": str(test_datasets["single_species"])})
    hub.tick()
    assert hub.snapshot().results_dir == main_dir


def test_an_idle_negative_control_declaration_changes_samples(test_datasets):
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    main_dir = str(test_datasets["medium_diversity"])
    hub, backend, session = _hub(main_dir)
    client = TestClient(create_api(backend, session, hub))
    before = client.get("/api/v1/samples").json()["samples"]
    assert not any(s["negative_control"] for s in before)
    first = before[0]["name"]
    session.adopt_launch({"main_dir": main_dir, "negative_control_samples": [first]})
    assert "samples.changed" in _types(hub.tick())
    after = client.get("/api/v1/samples").json()["samples"]
    assert [s["name"] for s in after if s["negative_control"]] == [first]


class CountingBackend(Backend):
    """Signals each get_status call, so a test can wait for a tick."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        import threading
        self.calls = 0
        self.called = threading.Condition()

    def get_status(self):
        with self.called:
            self.calls += 1
            self.called.notify_all()
        return super().get_status()

    def wait_for_calls(self, n, timeout):
        with self.called:
            return self.called.wait_for(lambda: self.calls >= n, timeout)


def test_a_wake_makes_an_idle_hub_tick_promptly(test_datasets, monkeypatch):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    monkeypatch.setattr(StateHub, "IDLE_TICK_S", 60.0)
    backend = CountingBackend()
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    hub = StateHub(backend, session)
    hub.start()
    try:
        assert backend.wait_for_calls(1, timeout=10)
        after_first = backend.calls
        hub.wake()
        assert backend.wait_for_calls(after_first + 1, timeout=1.0)
    finally:
        started = time.monotonic()
        hub.stop()
        stopped_in = time.monotonic() - started
    assert stopped_in < 1.0


def test_a_session_change_wakes_the_hub():
    from nanometa_live.api.config_service import ConfigService
    woken = []
    s = ConfigService({"main_dir": "/a"}, on_change=lambda: woken.append(1), backend=Backend())
    s.adopt_launch({"main_dir": "/a"})
    assert woken == []
    s.adopt_launch({"main_dir": "/b"})
    assert woken == [1]


def test_an_unreadable_report_is_logged_once_per_message(test_datasets, caplog):
    # The hub retries the load every tick while the verdict is RESULTS
    # UNREADABLE; it logs a given error once, again when the message
    # changes, and the recovery once at INFO.
    import logging
    from nanometa_live.viewmodels import verdict
    hub, _, _ = _hub(test_datasets["pathogen_detected"])
    loggers = {"nanometa_live.api.hub", "nanometa_live.viewmodels.verdict"}

    def records(level):
        return [r for r in caplog.records
                if r.name in loggers and r.levelno == level]

    caplog.set_level(logging.DEBUG)
    with patch.object(verdict, "load_kraken_data",
                      side_effect=ValueError("truncated report")):
        for _ in range(3):
            hub.tick()
    assert len(records(logging.ERROR)) == 1
    assert "truncated report" in records(logging.ERROR)[0].getMessage()
    with patch.object(verdict, "load_kraken_data",
                      side_effect=ValueError("bad column")):
        for _ in range(2):
            hub.tick()
    assert len(records(logging.ERROR)) == 2
    assert "bad column" in records(logging.ERROR)[1].getMessage()
    for _ in range(2):
        hub.tick()
    assert hub.snapshot().verdict.state != "RESULTS_UNREADABLE"
    infos = [r for r in records(logging.INFO) if "recovered" in r.getMessage()]
    assert len(infos) == 1
    assert len(records(logging.ERROR)) == 2


# --------------------------------------------------------------------------- #
# The tick interval follows what a tick costs (scale measurement, 2026-11-27)
# --------------------------------------------------------------------------- #

class TestTickIntervalFollowsCost:
    """A change of results makes every open tab refresh. At 96 samples one
    refresh was measured at about 0.65 s of loader work and one hub tick
    after a change at 0.36 s, so a fixed 2 s tick during a busy run asked
    each tab for a third of a CPU core, where the 10 s polling interval
    before the hub asked for a fifteenth. The hub spaces its ticks so that
    its own work stays near 5% of the time. The floor of 1 s (2 s until
    2026-11-28) sets the pace only where 20 times a tick's cost is less."""

    def _interval(self, running, cost):
        from nanometa_live.api.hub import StateHub
        return StateHub.next_interval(running, cost)

    def test_the_floor_is_one_second(self):
        from nanometa_live.api.hub import StateHub
        assert StateHub.ACTIVE_TICK_S == 1.0

    def test_a_cheap_tick_keeps_the_active_interval(self):
        from nanometa_live.api.hub import StateHub
        assert self._interval(True, 0.0) == StateHub.ACTIVE_TICK_S
        assert self._interval(True, 0.015) == 1.0      # 2 samples

    def test_an_expensive_tick_is_spaced_out(self):
        assert self._interval(True, 0.067) == pytest.approx(1.34)  # 24 samples
        assert self._interval(True, 0.150) == pytest.approx(3.0)
        assert self._interval(True, 0.36) == pytest.approx(7.2)    # 96 samples

    def test_it_never_exceeds_the_old_polling_interval(self):
        assert self._interval(True, 0.600) == 10.0
        assert self._interval(True, 5.0) == 10.0

    def test_an_idle_hub_keeps_the_idle_interval(self):
        assert self._interval(False, 0.0) == 10.0
        assert self._interval(False, 0.36) == 10.0

    def test_the_loop_uses_the_cost_of_the_tick_it_just_made(self, test_datasets):
        import threading
        from nanometa_live.api import hub as hub_mod

        hub, backend, _ = _hub(test_datasets["single_species"],
                               {"running": True})
        seen, done = [], threading.Event()
        clock = iter([100.0, 100.4])                   # one tick of 0.4 s

        def fake_wait(interval):
            seen.append(interval)
            hub._stop_event.set()
            done.set()
            return True

        with patch.object(hub_mod, "_now", lambda: next(clock)), \
             patch.object(hub._wake_event, "wait", fake_wait):
            hub._run_loop()
        assert done.is_set()
        assert seen == [pytest.approx(8.0)]


class TestASettlingReportIsReadAtTheFloor:
    """A tick that sees a report inside the loaders' stability window reads
    it as not yet there; the report is read by the next tick. With the
    interval at 20 times the tick's cost, that tick came about 3 s later at
    96 samples (a tick of 130 to 175 ms in the live server): measured in a
    browser on 2026-12-16, 16 of 40 arrivals reached the screen after more
    than 3 s, one after 6.8 s. The next tick now follows at the floor, which
    is not shorter than the window, so it reads the report; the tick it
    brings forward was due anyway."""

    def _fresh_tree(self, test_datasets, tmp_path):
        import shutil
        main_dir = tmp_path / "run"
        shutil.copytree(test_datasets["single_species"], main_dir)
        settled = time.time() - 120
        for root, _dirs, files in os.walk(main_dir):
            for name in files:
                os.utime(os.path.join(root, name), (settled, settled))
        return main_dir

    def test_the_floor_is_not_shorter_than_the_stability_window(self):
        from nanometa_live.api.hub import StateHub
        from nanometa_live.core.utils.loader_utils import _stability_window_seconds
        assert StateHub.ACTIVE_TICK_S >= _stability_window_seconds()

    def test_a_settling_tick_during_a_run_is_followed_at_the_floor(self):
        from nanometa_live.api.hub import StateHub
        assert StateHub.next_interval(True, 0.150, settling=True) == 1.0
        assert StateHub.next_interval(True, 0.360, settling=True) == 1.0
        assert StateHub.next_interval(True, 0.150) == pytest.approx(3.0)

    def test_an_idle_hub_keeps_its_interval_while_a_file_settles(self):
        from nanometa_live.api.hub import StateHub
        assert StateHub.next_interval(False, 0.150, settling=True) == 10.0

    def test_the_loop_follows_a_report_inside_its_window_at_the_floor(
            self, test_datasets, tmp_path):
        import threading
        from nanometa_live.api import hub as hub_mod

        main_dir = self._fresh_tree(test_datasets, tmp_path)
        report = next((main_dir / "kraken2").glob("*.txt"))
        os.utime(report, None)                         # written now
        hub, _, _ = _hub(main_dir, {"running": True})
        seen = []
        clock = iter([100.0, 100.4])                   # one tick of 0.4 s

        def fake_wait(interval):
            seen.append(interval)
            hub._stop_event.set()
            return True

        with patch.object(hub_mod, "_now", lambda: next(clock)), \
             patch.object(hub._wake_event, "wait", fake_wait):
            hub._run_loop()
        assert seen == [1.0]

    def test_once_settled_the_cost_spaces_the_ticks_again(
            self, test_datasets, tmp_path):
        from nanometa_live.api import hub as hub_mod

        main_dir = self._fresh_tree(test_datasets, tmp_path)
        hub, _, _ = _hub(main_dir, {"running": True})
        seen = []
        clock = iter([100.0, 100.4])

        def fake_wait(interval):
            seen.append(interval)
            hub._stop_event.set()
            return True

        with patch.object(hub_mod, "_now", lambda: next(clock)), \
             patch.object(hub._wake_event, "wait", fake_wait):
            hub._run_loop()
        assert seen == [pytest.approx(8.0)]


class TestTheSampleListUsesTheVerdictsLoad:
    """The sample list says how many of a sample's reports could not be
    read. A first version loaded the aggregate itself, before the verdict
    did: on a tick whose result cannot be cached (a report still inside its
    stability window, the usual first tick after a change) the whole load
    ran twice (review of 2026-11-27: 67 -> 121 ms at 8 samples x 30
    batches), and the hub spaces its ticks by their cost."""

    GOOD = os.path.join(os.path.dirname(__file__), "fixtures",
                        "realtime_attribution", "kraken2",
                        "barcode06.cumulative.kraken2.report.txt")

    @pytest.fixture
    def tree(self, tmp_path):
        import shutil
        from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
        from nanometa_live.core.utils.sample_detector import invalidate_sample_cache

        kraken = tmp_path / "results" / "kraken2"
        kraken.mkdir(parents=True)
        for name in ("barcode01", "barcode02"):
            shutil.copyfile(self.GOOD, kraken / f"{name}.kraken2.report.txt")
        self._age(kraken)
        clear_all_loader_caches()
        invalidate_sample_cache()
        yield tmp_path / "results"
        clear_all_loader_caches()
        invalidate_sample_cache()

    @staticmethod
    def _age(kraken, seconds=30):
        old = time.time() - seconds
        for path in list(kraken.iterdir()) + [kraken]:
            os.utime(path, (old, old))

    def test_a_change_tick_loads_the_aggregate_once(self, tree):
        from nanometa_live.core.utils import classification_loaders as cl
        hub, _, _ = _hub(tree)
        hub.tick()
        # A report rewritten just now: inside the window, so nothing the
        # load returns may be cached.
        (tree / "kraken2" / "barcode02.kraken2.report.txt").write_text(
            open(self.GOOD).read())
        with patch.object(cl, "_parse_kraken_data_uncached",
                          wraps=cl._parse_kraken_data_uncached) as parse:
            hub.tick()
        aggregate = [c for c in parse.call_args_list if c.args[1] in (None, "All Samples")]
        assert len(aggregate) == 1, len(aggregate)

    def test_the_count_reaches_the_sample_list(self, tree):
        (tree / "kraken2" / "barcode02.kraken2.report.txt").write_text(
            "this\tis\tnot\na kraken2 report\n" * 5)
        self._age(tree / "kraken2")
        hub, _, _ = _hub(tree)
        hub.tick()
        counts = {s.name: s.unreadable_reports for s in hub.snapshot().samples}
        assert counts == {"barcode01": 0, "barcode02": 1}

    @pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                        reason="needs a file the process may not open")
    def test_a_count_that_changes_alone_publishes_samples_changed(self, tree):
        # A report made readable by a change of permissions: no mtime moves,
        # so the epoch stays. The verdict recovers on the hub's retry, and
        # the sample list has to follow it.
        os.remove(tree / "kraken2" / "barcode01.kraken2.report.txt")
        locked = tree / "kraken2" / "barcode02.kraken2.report.txt"
        self._age(tree / "kraken2")
        os.chmod(locked, 0)
        try:
            hub, _, _ = _hub(tree)
            hub.tick()
            before = hub.snapshot()
            assert before.verdict.state == "RESULTS_UNREADABLE"
            assert [s.unreadable_reports for s in before.samples] == [1]
        finally:
            os.chmod(locked, 0o644)
        events = {e.type: e for e in hub.tick()}
        after = hub.snapshot()
        assert after.epoch == before.epoch
        assert after.verdict.state != "RESULTS_UNREADABLE"
        assert [s["unreadable_reports"]
                for s in events["samples.changed"].data["samples"]] == [0]

    def test_samples_are_still_published_before_the_verdict(self, tree):
        hub, _, _ = _hub(tree)
        types = _types(hub.tick())
        assert types.index("samples.changed") < types.index("verdict.changed")


class TestEventsArriveInOrder:
    def test_overlapping_ticks_deliver_in_id_order(self, test_datasets):
        import threading
        from nanometa_live.api.hub import StateHub

        hub, backend, _ = _hub(test_datasets["single_species"])
        hub.tick()
        real_publish = StateHub._publish
        calls = []
        guard = threading.Lock()

        def slow_first(self, events):
            with guard:
                calls.append(1)
                first = len(calls) == 1
            if first:
                time.sleep(0.2)
            real_publish(self, events)

        async def scenario():
            loop = asyncio.get_running_loop()
            sub = hub.subscribe(loop)

            def tick_with(n, delay):
                time.sleep(delay)
                backend.status = {"files_processed": n}
                hub.tick()

            with patch.object(StateHub, "_publish", slow_first):
                await asyncio.gather(
                    asyncio.to_thread(tick_with, 1, 0.0),
                    asyncio.to_thread(tick_with, 2, 0.05))
            ids = []
            while True:
                try:
                    ids.append((await sub.get(timeout=0.3)).id)
                except Exception:
                    break
            hub.unsubscribe(sub)
            return ids

        delivered_ids = asyncio.run(scenario())
        assert len(delivered_ids) >= 2
        assert delivered_ids == sorted(delivered_ids)

    def test_concurrent_first_snapshots_tick_once(self, test_datasets):
        import threading
        from nanometa_live.api.hub import StateHub

        hub, _, _ = _hub(test_datasets["single_species"])
        real_tick = StateHub._tick_serialised
        tick_calls = []

        def counting(self):
            tick_calls.append(1)
            time.sleep(0.1)
            return real_tick(self)

        barrier = threading.Barrier(8)

        def call():
            barrier.wait()
            hub.snapshot()

        with patch.object(StateHub, "_tick_serialised", counting):
            threads = [threading.Thread(target=call) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        assert len(tick_calls) == 1

    def test_config_changed_is_delivered_in_tick_order(self, watched_tree,
                                                       test_datasets):
        # A new configuration with another results folder: the folder's
        # change, then the configuration's, then the views derived from
        # both (samples, verdict), as one tick made them. The new folder
        # holds no watched organism, so the verdict moves too.
        async def scenario():
            hub, _, session = _hub(watched_tree)
            hub.tick()
            assert hub.snapshot().verdict.state == "ACTION_REQUIRED"
            sub = hub.subscribe(asyncio.get_running_loop())
            session.adopt_launch(
                {"main_dir": str(test_datasets["single_species"])})
            made = await asyncio.to_thread(hub.tick)
            delivered = []
            for _ in made:
                delivered.append(await sub.get(timeout=1))
            hub.unsubscribe(sub)
            return made, delivered

        made, delivered = asyncio.run(scenario())
        assert [e.id for e in delivered] == [e.id for e in made]
        assert [e.id for e in made] == sorted(e.id for e in made)
        assert _types(made) == ["results.changed", "config.changed",
                                "samples.changed", "verdict.changed"]


_WATCHED_REPORT = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t10\tR\t1\troot\n"
    " 50.00\t500\t500\tS\t263\t    Francisella tularensis\n"
    " 39.00\t390\t390\tS\t562\t    Escherichia coli\n"
)


@pytest.fixture
def watched_tree(tmp_path, monkeypatch):
    """Two samples carrying F. tularensis, which is the one watched entry."""
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from nanometa_live.core.watchlist.watchlist_manager import (
        get_watchlist_manager, reset_watchlist_manager)

    def clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()
        reset_watchlist_manager()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)
    clear()
    kraken = tmp_path / "results" / "kraken2"
    kraken.mkdir(parents=True)
    for name in ("barcode01", "barcode02"):
        (kraken / f"{name}.kraken2.report.txt").write_text(_WATCHED_REPORT)
    old = time.time() - 30
    for path in list(kraken.iterdir()) + [kraken]:
        os.utime(path, (old, old))
    manager = get_watchlist_manager()
    manager._entries.clear()
    manager._name_index.clear()
    manager.add_custom_entry({
        "taxid": 263, "name": "Francisella tularensis",
        "threat_level": "critical", "enabled": True,
        "alert_threshold": 10})
    manager._loaded = True
    yield tmp_path / "results"
    clear()


class TestTheAlertPanelFollowsTheVerdict:
    """The hub holds the alert panel beside the verdict and builds it from
    the hits the verdict's own computation found, under the verdict's
    recompute key: the tick after a change loads the "All Samples"
    aggregate once, as it did before the panel existed, and a quiet tick
    builds nothing."""

    REPORT = _WATCHED_REPORT

    @pytest.fixture
    def tree(self, watched_tree):
        return watched_tree

    def test_the_snapshot_holds_the_panel(self, tree):
        hub, _, _ = _hub(tree)
        hub.tick()
        snap = hub.snapshot()
        assert snap.verdict.state == "ACTION_REQUIRED"
        assert [c.name for c in snap.alerts.cards] == ["Francisella tularensis"]
        assert snap.alerts.error is None

    def test_one_aggregate_load_per_tick_with_alerts(self, tree):
        from nanometa_live.api import hub as hub_mod
        from nanometa_live.core.utils import classification_loaders as cl
        hub, _, _ = _hub(tree)
        hub.tick()
        # A report rewritten just now: inside the stability window, so
        # nothing the load returns may be cached.
        (tree / "kraken2" / "barcode02.kraken2.report.txt").write_text(
            self.REPORT)
        with patch.object(cl, "_parse_kraken_data_uncached",
                          wraps=cl._parse_kraken_data_uncached) as parse, \
             patch.object(hub_mod, "gather_alert_panel",
                          wraps=hub_mod.gather_alert_panel) as gather:
            hub.tick()
        aggregate = [c for c in parse.call_args_list
                     if c.args[1] in (None, "All Samples")]
        assert len(aggregate) == 1, len(aggregate)
        assert gather.call_count == 1
        assert [c.name for c in hub.snapshot().alerts.cards] == [
            "Francisella tularensis"]

    def test_a_quiet_tick_builds_no_panel(self, tree, monkeypatch):
        from nanometa_live.api import hub as hub_mod
        from nanometa_live.app.tabs import dashboard_helpers
        from nanometa_live.app.utils import organisms_memo
        from nanometa_live.viewmodels import verdict
        hub, _, _ = _hub(tree)
        hub.tick()
        held = hub.snapshot().alerts
        assert held.cards
        called = []

        def record(name):
            def fn(*_a, **_kw):
                called.append(name)
                raise AssertionError(f"{name} called on a quiet tick")
            return fn

        monkeypatch.setattr(hub_mod, "gather_alert_panel",
                            record("gather_alert_panel"))
        monkeypatch.setattr(organisms_memo, "get_per_sample_organisms_cached",
                            record("organisms memo"))
        monkeypatch.setattr(dashboard_helpers, "_load_validation_lookup",
                            record("validation lookup"))
        monkeypatch.setattr(verdict, "resolve_samples",
                            record("sample listing"))
        monkeypatch.setattr(verdict, "load_kraken_data",
                            record("load_kraken_data"))
        assert hub.tick() == []
        assert called == []
        assert hub.snapshot().alerts is held

    def test_alert_change_alone_publishes_verdict_changed(self, tree):
        # The verdict view is equal, a card's read count moved: one
        # verdict.changed event.
        from dataclasses import replace
        from nanometa_live.api import hub as hub_mod
        hub, _, session = _hub(tree)
        hub.tick()
        before = hub.snapshot()
        card = before.alerts.cards[0]
        moved = replace(before.alerts,
                        cards=(replace(card, reads=card.reads + 1),))
        result = hub_mod.server_verdict(
            {"main_dir": str(tree)}, {}, dir_seen=True)
        with patch.object(hub_mod, "server_verdict",
                          lambda *a, **kw: result), \
             patch.object(hub_mod, "gather_alert_panel",
                          lambda *a, **kw: moved):
            # A configuration change moves the verdict's recompute key
            # without changing the tree.
            session.adopt_launch({"main_dir": str(tree), "note": "x"})
            events = hub.tick()
        after = hub.snapshot()
        assert after.verdict == before.verdict
        assert _types(events).count("verdict.changed") == 1
        assert after.alerts.cards[0].reads == card.reads + 1

    def test_an_unchanged_panel_and_verdict_publish_nothing(self, tree):
        hub, _, session = _hub(tree)
        hub.tick()
        session.adopt_launch({"main_dir": str(tree), "note": "x"})
        assert "verdict.changed" not in _types(hub.tick())

    def test_a_panel_failure_is_logged_once_and_retried(self, tree, caplog):
        # A failed panel is not recorded under the verdict's key, so the
        # next tick builds it again; the hub logs a given message once and
        # the recovery once, and gather_alert_panel's own message stays at
        # DEBUG on this path.
        import logging
        from nanometa_live.viewmodels import alerts
        hub, _, _ = _hub(tree)
        caplog.set_level(logging.DEBUG)

        def broken(*_a, **_kw):
            raise RuntimeError("memo unavailable")

        with patch.object(alerts, "_attribution_for_hits", broken):
            for _ in range(3):
                hub.tick()
            assert "memo unavailable" in hub.snapshot().alerts.error
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING
                    and "memo unavailable" in r.getMessage()]
        assert len(warnings) == 1
        assert warnings[0].name == "nanometa_live.api.hub"
        hub.tick()
        assert hub.snapshot().alerts.error is None
        assert [c.name for c in hub.snapshot().alerts.cards] == [
            "Francisella tularensis"]
        recovered = [r for r in caplog.records
                     if r.name == "nanometa_live.api.hub"
                     and "alert panel recovered" in r.getMessage()]
        assert len(recovered) == 1

    def test_a_raising_verdict_holds_an_empty_panel_with_its_message(
            self, tree):
        from nanometa_live.api import hub as hub_mod
        hub, _, _ = _hub(tree)
        with patch.object(hub_mod, "server_verdict",
                          side_effect=ValueError("bad column")):
            hub.tick()
        snap = hub.snapshot()
        assert snap.alerts.cards == ()
        assert snap.alerts.error == snap.verdict.subtitle
        assert "bad column" in snap.alerts.error

    def test_a_returned_unreadable_verdict_holds_an_empty_panel_with_its_message(
            self, tree, caplog):
        # gather_verdict returns a loader failure as RESULTS UNREADABLE
        # rather than raising, and its hits are then empty: the panel must
        # state the failure, not read as "measured, no alerts". The hub's
        # retry each tick must log the message once, from _log_unreadable,
        # and the panel path must add no line of its own.
        import logging
        from nanometa_live.viewmodels import verdict
        hub, _, _ = _hub(tree)
        caplog.set_level(logging.DEBUG)
        with patch.object(verdict, "load_kraken_data",
                          side_effect=ValueError("truncated report")):
            for _ in range(3):
                hub.tick()
        snap = hub.snapshot()
        assert snap.verdict.state == "RESULTS_UNREADABLE"
        assert snap.alerts.cards == ()
        assert snap.alerts.error == snap.verdict.subtitle
        assert "truncated report" in snap.alerts.error
        loud = [r for r in caplog.records if r.levelno >= logging.WARNING
                and r.name.startswith("nanometa_live")]
        assert len(loud) == 1, [r.getMessage() for r in loud]
        assert loud[0].name == "nanometa_live.api.hub"
        assert "RESULTS UNREADABLE" in loud[0].getMessage()


class TestReadinessIsReadNotComputed:
    """The hub reads the readiness service's latest result; it never checks.

    A readiness check shells out to ``docker info`` and ``nextflow
    -version`` (up to 15-20 s cold), so a tick that ran one would stall
    every other event. The hub holds what the service last computed and
    publishes ``readiness.changed`` (data ``{}``) when that differs, by
    ``checked`` or by the state apart from ``computed_at``.
    """

    class _Checker:
        def __init__(self):
            self.calls = 0

        def __call__(self):
            return self

        def check_readiness(self, *a, **kw):
            self.calls += 1
            raise AssertionError("the hub ran a readiness check")

    @pytest.fixture
    def fake_checker(self):
        return self._Checker()

    @pytest.fixture
    def service(self, fake_checker):
        from nanometa_live.viewmodels.readiness import ReadinessService
        return ReadinessService(checker_factory=fake_checker)

    @pytest.fixture
    def hub(self, tmp_path, service):
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService
        backend = Backend()
        session = ConfigService({"main_dir": str(tmp_path)}, backend=backend)
        return StateHub(backend, session, readiness=service)

    @staticmethod
    def _state(computed_at, ready=True):
        return {"ready": ready,
                "summary": {"total": 1, "passed": int(ready),
                            "failed": int(not ready),
                            "critical_failures": int(not ready), "warnings": 0},
                "checks": [{"name": "Kraken2 Database", "passed": ready,
                            "severity": "critical", "message": "m"}],
                "computed_at": computed_at, "error": None}

    def test_a_tick_never_calls_the_checker(self, hub, service, fake_checker):
        # Inputs are waiting for the probe thread (not started here); the
        # hub must not run the check in their place.
        service.submit({"kraken_db": "/db"}, [])
        hub.tick()
        hub.tick()
        assert fake_checker.calls == 0
        assert hub.snapshot().readiness.checked is False

    def test_a_changed_result_publishes_readiness_changed_once(self, hub, service):
        assert "readiness.changed" not in _types(hub.tick())
        assert service.adopt(self._state(100.0), "fp")
        events = [e for e in hub.tick() if e.type == "readiness.changed"]
        assert len(events) == 1 and events[0].data == {}
        assert hub.snapshot().readiness.checked is True
        assert hub.snapshot().readiness.state == self._state(100.0)
        assert "readiness.changed" not in _types(hub.tick())
        # A newer computation with the same result is not a change.
        assert service.adopt(self._state(200.0), "fp")
        assert "readiness.changed" not in _types(hub.tick())
        assert hub.snapshot().readiness.state["computed_at"] == 200.0
        assert service.adopt(self._state(300.0, ready=False), "fp")
        assert _types(hub.tick()).count("readiness.changed") == 1

    def test_a_result_for_another_configuration_publishes_readiness_changed(
            self, hub, service):
        # The run controls of /run/status depend on whether the held result
        # describes the session's configuration (its fingerprint), not only
        # on its content: an equal result for a new configuration opens or
        # closes Start, so a client must be told to refetch.
        assert service.adopt(self._state(100.0), "fp-one")
        assert _types(hub.tick()).count("readiness.changed") == 1
        assert service.adopt(self._state(200.0), "fp-two")
        assert _types(hub.tick()).count("readiness.changed") == 1
        assert hub.snapshot().readiness.fingerprint == "fp-two"
        assert "readiness.changed" not in _types(hub.tick())

    def test_hub_without_a_service_reports_not_checked(self, tmp_path):
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService
        backend = Backend()
        hub = StateHub(backend, ConfigService({"main_dir": str(tmp_path)}, backend=backend))
        assert "readiness.changed" not in _types(hub.tick())
        snap = hub.snapshot()
        assert snap.readiness.checked is False
        assert snap.readiness.state["ready"] is False


def test_an_event_of_an_unknown_type_is_refused():
    from nanometa_live.api.hub import Event
    with pytest.raises(ValueError, match="'verdict.updated'"):
        Event(id=1, type="verdict.updated", data={})


def test_every_listed_type_makes_an_event():
    from nanometa_live.api.event_types import HUB_EVENT_TYPES, Event
    assert {Event(id=1, type=t, data={}).type for t in HUB_EVENT_TYPES} == HUB_EVENT_TYPES


class TestConfigChanged:
    """config.changed tells open pages that the configuration or the
    watchlist moved, which can change what a page shows (the not-detected
    list, a negative-control mark) without changing the verdict or a file.
    The hub compares the session version and the watchlist signature it
    already reads each tick; it reads nothing more for this."""

    NOT_DETECTED = {"taxid": 1392, "name": "Bacillus anthracis",
                    "threat_level": "critical", "enabled": True,
                    "alert_threshold": 10}

    def test_config_changed_when_the_session_version_moves(self, test_datasets):
        main_dir = str(test_datasets["single_species"])
        hub, _, session = _hub(main_dir)
        hub.tick()
        session.adopt_launch({"main_dir": main_dir,
                            "negative_control_samples": ["x"]})
        events = [e for e in hub.tick() if e.type == "config.changed"]
        assert len(events) == 1
        assert events[0].data == {"epoch": hub.snapshot().epoch,
                                  "version": session.version,
                                  "watchlist_version": ""}

    def test_config_changed_when_the_watchlist_signature_moves(self, watched_tree):
        # Under BELOW ALERT THRESHOLD the verdict names what it found and
        # does not count the watched entries, so enabling or disabling an
        # entry that is not detected leaves its view as it was. (ACTION
        # REQUIRED, ALL CLEAR and INSUFFICIENT READS count them: "1 of 2
        # watched pathogens", so there the toggle also moves the verdict.)
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        manager = get_watchlist_manager()
        manager.add_custom_entry(dict(self.NOT_DETECTED))
        manager.get_entry_by_taxid(263).alert_threshold = 100_000
        hub, _, _ = _hub(watched_tree)
        hub.tick()
        before = hub.snapshot()
        assert before.verdict.state == "MONITORING"
        assert manager.toggle_entry(1392, False)
        types = _types(hub.tick())
        assert types.count("config.changed") == 1
        assert "verdict.changed" not in types
        assert hub.snapshot().verdict == before.verdict

    def test_a_toggle_that_changes_the_verdict_publishes_both(self, watched_tree):
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        hub, _, _ = _hub(watched_tree)
        hub.tick()
        assert hub.snapshot().verdict.state == "ACTION_REQUIRED"
        assert get_watchlist_manager().toggle_entry(263, False)
        types = _types(hub.tick())
        assert hub.snapshot().verdict.state != "ACTION_REQUIRED"
        assert types == ["config.changed", "verdict.changed"]

    def test_no_config_changed_on_a_quiet_tick(self, test_datasets):
        hub, _, _ = _hub(test_datasets["single_species"])
        # Like the other change events, it is published on the first tick.
        assert "config.changed" in _types(hub.tick())
        assert hub.tick() == []

    def test_no_config_changed_when_only_results_change(self, watched_tree):
        hub, _, _ = _hub(watched_tree)
        assert "config.changed" in _types(hub.tick())
        report = watched_tree / "kraken2" / "barcode01.kraken2.report.txt"
        newer = time.time() - 20
        os.utime(report, (newer, newer))
        types = _types(hub.tick())
        assert "results.changed" in types
        assert "config.changed" not in types

    def test_a_failing_watchlist_read_does_not_publish_config_changed(
            self, watched_tree):
        # _read_inputs logs a failed read and the verdict's key takes an
        # empty signature, as before. For config.changed a failed read
        # means "unknown", not "changed": the held signature stands, so a
        # read that fails on every second tick publishes nothing.
        from nanometa_live.api import hub as hub_mod
        real = hub_mod.get_watchlist_manager
        hub, _, _ = _hub(watched_tree)
        assert "config.changed" in _types(hub.tick())

        def failing():
            raise RuntimeError("watchlist unavailable")

        published = []
        for i in range(4):
            if i % 2 == 0:
                with patch.object(hub_mod, "get_watchlist_manager", failing):
                    published += _types(hub.tick())
            else:
                published += _types(hub.tick())
        assert real is hub_mod.get_watchlist_manager
        assert "config.changed" not in published

    def test_a_watchlist_change_that_leaves_the_signature_publishes_config_changed(
            self, watched_tree, monkeypatch):
        # The signature covers the active entries only: editing the notes of
        # a switched-off entry leaves it, so the hub follows the watchlist
        # service's version as well (decision 9).
        from nanometa_live.core.watchlist import service as svc
        from nanometa_live.core.watchlist.state_file import stable_entry_id
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        project = watched_tree.parent / "project"
        project.mkdir()
        monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
        service = svc.install_watchlist_service({"project_dir": str(project)})
        try:
            assert service.add_custom({"name": "Bacillus anthracis", "taxid": 1392}).ok
            assert service.add_custom({"name": "Francisella tularensis",
                                       "taxid": 263}).ok
            anthracis = stable_entry_id(1392, None, "Bacillus anthracis")
            assert service.set_entries_enabled([anthracis], False).ok
            hub, _, _ = _hub(watched_tree)
            first = [e for e in hub.tick() if e.type == "config.changed"]
            assert first[0].data["watchlist_version"] == service.version
            signature = get_watchlist_manager().watchlist_signature()
            entry = get_watchlist_manager().get_all_entries()[service.key_of(anthracis)]
            assert service.update_entry(anthracis, {"notes": "edited"},
                                        svc.entry_values(entry)).ok
            assert get_watchlist_manager().watchlist_signature() == signature
            events = [e for e in hub.tick() if e.type == "config.changed"]
            assert len(events) == 1
            assert events[0].data["watchlist_version"] == service.version
            assert hub.tick() == []
        finally:
            svc.reset_watchlist_service()

    def test_a_mapping_or_profile_change_republishes_the_verdict(
            self, watched_tree, monkeypatch):
        """A Generate taxid mappings, a Run All or a profile override moves
        neither a results file nor the configuration, yet the verdict reads
        the mappings and the profile: the hub compares the mapping
        collection's signature and the two profile flags (in-memory reads),
        recomputes the verdict and publishes config.changed (final review of
        plan 4e, B-I1). A quiet tick after it stays quiet."""
        from nanometa_live.api import hub as hub_mod
        from nanometa_live.core.taxonomy import taxid_mapping
        from nanometa_live.core.taxonomy.database_profile import (
            DatabaseProfile, Nomenclature)
        held = {"collection": None}
        monkeypatch.setattr(taxid_mapping, "get_mapping_collection",
                            lambda: held["collection"])
        hub, _, _ = _hub(watched_tree)
        hub.tick()
        assert hub.tick() == []

        def recomputed():
            with patch.object(hub_mod, "server_verdict",
                              wraps=hub_mod.server_verdict) as verdict:
                types = _types(hub.tick())
            return verdict.call_count, types

        # New mappings (a /v2 Generate taxid mappings made them live).
        held["collection"] = taxid_mapping.TaxidMappingCollection(
            database_path="/db", database_hash="h")
        calls, types = recomputed()
        assert calls == 1 and "config.changed" in types
        assert recomputed() == (0, [])

        # An override applied in place: same collection, other flags.
        held["collection"].profile = DatabaseProfile(
            taxids_are_ncbi=True, nomenclature=Nomenclature.NCBI)
        calls, types = recomputed()
        assert calls == 1 and "config.changed" in types
        assert recomputed() == (0, [])

    def test_a_quiet_tick_costs_what_it_did(self, watched_tree):
        # Before config.changed: one check_data_freshness call, no report
        # parse and one watchlist_signature call (the verdict's key). The
        # event must reuse that read, not add one.
        from nanometa_live.api import hub as hub_mod
        from nanometa_live.core.utils import classification_loaders as cl
        from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager
        hub, _, _ = _hub(watched_tree)
        hub.tick()
        with patch.object(hub_mod, "check_data_freshness",
                          wraps=hub_mod.check_data_freshness) as fresh, \
             patch.object(cl, "_parse_kraken2_report_uncached",
                          wraps=cl._parse_kraken2_report_uncached) as parse, \
             patch.object(WatchlistManager, "watchlist_signature",
                          autospec=True,
                          side_effect=WatchlistManager.watchlist_signature) as sig:
            assert hub.tick() == []
        assert (fresh.call_count, parse.call_count, sig.call_count) == (1, 0, 1)


class TestDataChangedAt:
    """``HubSnapshot.data_changed_at`` is when the newest result file was
    written, taken from the tick's own walk when the epoch moves. It was the
    time the hub first saw the change, so an old folder opened now read
    "Updated" now (operator review of 2026-12-24)."""

    def _hub(self, tmp_path):
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService
        from tests.organism_trees import write_results_tree
        results = write_results_tree(tmp_path, ["barcode01"], 20, 4, 2)
        wall = iter(1_000.0 + i for i in range(1_000))
        backend = Backend()
        session = ConfigService({"main_dir": str(results)}, backend=backend)
        hub = StateHub(backend, session, wall_clock=lambda: next(wall))
        return hub, results

    def test_it_moves_exactly_when_the_epoch_moves(self, tmp_path):
        hub, results = self._hub(tmp_path)
        hub.tick()
        first = hub.snapshot()
        assert first.epoch == 1
        newest = max(p.stat().st_mtime for p in results.rglob("*")
                     if p.is_file())
        assert first.data_changed_at == pytest.approx(newest)
        for _ in range(3):
            assert hub.tick() == []
            snap = hub.snapshot()
            assert (snap.epoch, snap.data_changed_at) == (
                1, first.data_changed_at)
        report = results / "kraken2" / "barcode01.kraken2.report.txt"
        later = newest + 5
        assert later < time.time()
        os.utime(report, (later, later))
        hub.tick()
        moved = hub.snapshot()
        assert moved.epoch == 2
        assert moved.data_changed_at == pytest.approx(later)
        assert hub.tick() == []
        assert hub.snapshot().data_changed_at == moved.data_changed_at

    def test_a_quiet_tick_reads_no_file_for_it(self, tmp_path):
        from nanometa_live.api import hub as hub_mod
        from nanometa_live.viewmodels import verdict
        hub, _ = self._hub(tmp_path)
        hub.tick()
        before = hub.snapshot().data_changed_at
        with patch.object(hub_mod, "check_data_freshness",
                          wraps=hub_mod.check_data_freshness) as fresh, \
             patch.object(verdict, "load_kraken_data") as load:
            assert hub.tick() == []
        assert fresh.call_count == 1
        load.assert_not_called()
        assert hub.snapshot().data_changed_at == before

    def test_a_folder_without_results_has_no_time(self, tmp_path):
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.config_service import ConfigService
        backend = Backend()
        hub = StateHub(backend, ConfigService({"main_dir": str(tmp_path)}, backend=backend))
        hub.tick()
        assert hub.snapshot().data_changed_at is None


def test_quiet_tick_cost_unchanged_with_throughput(test_datasets):
    """The throughput step adds no file access and no parse to a quiet tick."""
    import builtins
    import pathlib
    from nanometa_live.api import hub as hub_mod
    from nanometa_live.viewmodels import throughput, verdict
    hub, backend, _ = _hub(test_datasets["single_species"],
                           {"running": True, "files_processed": 3})
    hub.tick()
    inside, counts = [], []
    real = {"stat": os.stat, "scandir": os.scandir, "listdir": os.listdir,
            "open": builtins.open, "pstat": pathlib.Path.stat}
    original_advance = throughput.ThroughputBuffer.advance

    def wrapped(self, *a, **k):
        inside.append(1)
        counts.append(0)

        def count(fn):
            def w(*aa, **kk):
                counts[-1] += 1
                return fn(*aa, **kk)
            return w
        with patch("os.stat", count(real["stat"])), \
             patch("os.scandir", count(real["scandir"])), \
             patch("os.listdir", count(real["listdir"])), \
             patch("builtins.open", count(real["open"])), \
             patch.object(pathlib.Path, "stat", count(real["pstat"])):
            return original_advance(self, *a, **k)

    with patch.object(hub_mod, "check_data_freshness",
                      wraps=hub_mod.check_data_freshness) as fresh, \
         patch.object(verdict, "load_kraken_data") as load, \
         patch.object(throughput.ThroughputBuffer, "advance", wrapped):
        assert hub.tick() == []
    assert fresh.call_count == 1
    load.assert_not_called()
    assert inside == [1], "the throughput step ran once"
    assert counts == [0]


def test_hub_snapshot_carries_the_throughput_view(test_datasets):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend({"running": True, "files_processed": 0})
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    now = [1_000.0]
    hub = StateHub(backend, session, wall_clock=lambda: now[0])
    hub.tick()
    assert hub.snapshot().throughput.state == "idle"
    for files in (6, 12):
        now[0] += 100.0
        backend.status = {"running": True, "files_processed": files}
        hub.tick()
    # Running for 200 s with a constant read total: no progress was ever
    # seen (last_progress is None), so the stall comes from watch_since and
    # the hub's own clock, with no file access of its own.
    view = hub.snapshot().throughput
    assert view.state == "stalled"
    assert view.last_data_text == "3m20s"


def _stall_hub(test_datasets):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend({"running": True, "files_processed": 0})
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    now = [1_000.0]
    return StateHub(backend, session, wall_clock=lambda: now[0]), backend, now


def test_a_stall_that_appears_by_time_alone_is_announced_once(test_datasets):
    """Status and results constant; only the clock moves past the stall limit."""
    from nanometa_live.app.utils.throughput import STALL_THRESHOLD_S
    hub, _, now = _stall_hub(test_datasets)
    hub.tick()
    types_by_tick = []
    for _ in range(int((STALL_THRESHOLD_S + 60) / 20) + 2):
        now[0] += 20.0
        types_by_tick.append(_types(hub.tick()))
    announced = [i for i, t in enumerate(types_by_tick) if "run.status" in t]
    assert hub.snapshot().throughput.state == "stalled"
    assert len(announced) == 1, types_by_tick
    # and none on the quiet ticks after it
    assert all(t == [] for t in types_by_tick[announced[0] + 1:])


def test_a_failing_throughput_step_does_not_stop_the_tick(test_datasets):
    from nanometa_live.viewmodels import throughput
    hub, backend, _ = _stall_hub(test_datasets)
    with patch.object(throughput.ThroughputBuffer, "advance",
                      side_effect=RuntimeError("boom")):
        events = hub.tick()
    assert {"results.changed", "verdict.changed", "samples.changed"} <= set(
        _types(events))
    assert hub.snapshot().throughput.state == "idle"
