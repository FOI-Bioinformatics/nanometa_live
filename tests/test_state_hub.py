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
    from nanometa_live.api.session import ActiveSession
    backend = Backend(status)
    session = ActiveSession(backend, {"main_dir": str(main_dir)})
    return StateHub(backend, session), backend, session


def _types(events):
    return [e.type for e in events]


def test_first_tick_publishes_everything(test_datasets):
    hub, _, _ = _hub(test_datasets["single_species"])
    assert set(_types(hub.tick())) == {
        "run.status", "results.changed", "samples.changed", "verdict.changed"}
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
    session.set_config({"main_dir": str(test_datasets["pathogen_detected"])})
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


def test_lost_directory_during_a_run_matches_dash(test_datasets, tmp_path):
    # Records present behaviour, shared with the Dash banner: while the
    # pipeline runs, a deleted results directory loads as zero reads, so
    # the "starting" branch of select_verdict wins and both paths show
    # SCREENING. The intended behaviour documented in verdict_states.py
    # (and _no_data_verdict) is RESULTS_UNAVAILABLE; the difference is
    # reported to the project owner as a separate finding outside this
    # task. This test pins that the hub and Dash agree until it is fixed.
    import shutil
    from nanometa_live.app.tabs.dashboard_helpers import _calculate_overall_status
    from nanometa_live.viewmodels.verdict import gather_verdict
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    status = {"running": True}
    hub, _, _ = _hub(main_dir, status)
    hub.tick()
    shutil.rmtree(main_dir)
    hub.tick()
    dash_cache = _calculate_overall_status(
        str(main_dir), {}, ["All Samples"], True)
    dash = gather_verdict(
        config={"main_dir": str(main_dir)}, status=status, dir_seen=True,
        validation_has_results=False,
        overall_status_starting=dash_cache["status"] == "starting",
        available_samples=None)
    assert hub.snapshot().verdict.state == dash.descriptor.state == "SCREENING"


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
