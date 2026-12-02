"""The readiness recompute must not spawn a worker process per tick.

Round-3 soak measurement: ``update_readiness_state`` had
``update-interval`` as a direct Input, so DiskcacheManager spawned a NEW
OS process on every tick just to evaluate the TTL guard and return
no_update -- and each spawn left parent-side pipe fds behind (4,500+
pipes after two hours; ~28-34 fds/min during a run). The fix is a cheap
synchronous MAIN-PROCESS gate: it applies the same fingerprint/TTL check
in-process and bumps ``readiness-recompute-due`` only when a recompute
is genuinely due; the background callback fires from that Store alone.
The gate also reaps finished spawn children so their plumbing is
released promptly.
"""

import time
from unittest.mock import MagicMock, patch

import pytest
from dash import Dash
from dash.exceptions import PreventUpdate

pytestmark = pytest.mark.unit

from tests.dash_test_utils import ctx_with, get_callback_fn, holding


def _app():
    from nanometa_live.app.callbacks.readiness import register_readiness
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_readiness(app, MagicMock())
    return app


def _gate(app):
    # The gate submits the configuration service's configuration (plan 4b,
    # C12); the tab's copy it is given is the one the service holds.
    return holding(get_callback_fn(app, "readiness-recompute-due",
                                   input_contains="update-interval"), 1)


CONFIG = {"kraken_db": "/db", "pipeline_profile": "conda"}


@pytest.fixture
def service(monkeypatch):
    """The process readiness service the gate talks to, thread not started.

    The probe thread would consume the wake-up these tests look for, so
    ``ensure_started`` is replaced by a recorder; the conftest fixture has
    already made the service a fresh one.
    """
    from nanometa_live.viewmodels.readiness import get_readiness_service
    svc = get_readiness_service()
    monkeypatch.setattr(svc, "ensure_started", MagicMock())
    return svc


def _fresh_result(svc, fingerprint):
    from nanometa_live.viewmodels.readiness import serialize_report
    from nanometa_live.core.workflow.readiness_checker import ReadinessReport
    assert svc.adopt(serialize_report(ReadinessReport()), fingerprint)
    svc._wakeup.clear()


class TestGate:
    def test_fresh_ttl_prevents_update_without_wakeup(self, service):
        from nanometa_live.viewmodels.readiness import readiness_fingerprint
        app = _app()
        fn = _gate(app)
        _fresh_result(service, readiness_fingerprint(CONFIG, []))
        with ctx_with("update-interval"):
            with pytest.raises(PreventUpdate):
                fn(5, CONFIG, 0, None, [], {"n": 3})
        service.ensure_started.assert_called_once()
        assert not service._wakeup.is_set(), (
            "a fresh window must not wake the probe thread")

    def test_expired_ttl_wakes_the_probe_thread(self, service, monkeypatch):
        # The periodic path never spawns a worker: an expired TTL wakes
        # the main-process probe thread and PreventUpdates.
        from nanometa_live.viewmodels.readiness import readiness_fingerprint
        app = _app()
        fn = _gate(app)
        _fresh_result(service, readiness_fingerprint(CONFIG, []))
        later = time.time() + 999
        monkeypatch.setattr(service, "_clock", lambda: later)
        with ctx_with("update-interval"):
            with pytest.raises(PreventUpdate):
                fn(5, CONFIG, 0, None, [], {"n": 3})
        assert service._wakeup.is_set()

    def test_button_forces_and_flags(self, service):
        from nanometa_live.viewmodels.readiness import readiness_fingerprint
        app = _app()
        fn = _gate(app)
        _fresh_result(service, readiness_fingerprint(CONFIG, []))
        with ctx_with("check-readiness-btn"):
            due = fn(5, CONFIG, 1, None, [], None)  # fresh -- still forced
        assert due["forced"] is True

    def test_genome_completion_wakes_thread_with_genome_flag(self, service):
        from nanometa_live.viewmodels.readiness import readiness_fingerprint
        app = _app()
        fn = _gate(app)
        _fresh_result(service, readiness_fingerprint(CONFIG, []))
        with ctx_with("genome-download-complete"):
            with pytest.raises(PreventUpdate):
                fn(5, CONFIG, 0, {"x": 1}, [], {"n": 0})
        assert service._wakeup.is_set()
        with service._lock:
            assert service._input.get("genome_changed") is True

    def test_no_snapshot_reads_the_live_watchlist(self, service, monkeypatch):
        # At boot the watchlist-entries-snapshot Store may not be hydrated
        # yet; the service then reads the live watchlist in this process.
        from nanometa_live.viewmodels import readiness as vm
        entries = [{"name": "Escherichia coli", "taxid": 562, "enabled": True}]
        seen = []
        monkeypatch.setattr(vm, "watchlist_entries_snapshot",
                            lambda config: seen.append(config) or list(entries))
        app = _app()
        fn = _gate(app)
        with ctx_with("update-interval"):
            with pytest.raises(PreventUpdate):
                fn(5, CONFIG, 0, None, None, {"n": 3})
        assert seen == [CONFIG]
        with service._lock:
            assert service._input.get("watchlist_entries") == entries
        assert service._wakeup.is_set()

    def test_gate_reaps_finished_children(self, service):
        import nanometa_live.app.callbacks.readiness as rd
        app = _app()
        fn = _gate(app)
        with patch.object(rd, "_reap_spawn_children") as reap:
            with ctx_with("update-interval"):
                try:
                    fn(5, CONFIG, 0, None, [], None)
                except PreventUpdate:
                    pass
        reap.assert_called_once()


class TestWorkerFiresFromTheStoreOnly:
    def test_worker_input_is_the_due_store(self):
        import inspect
        import nanometa_live.app.callbacks.readiness as rd
        src = inspect.getsource(rd)
        import re
        before = src.split("def update_readiness_state(")[0]
        dec = before[before.rindex("@app.callback("):]
        assert 'Input("readiness-recompute-due"' in dec
        assert 'Input("update-interval"' not in dec, (
            "the per-tick Input is exactly what spawned a process per tick"
        )


class TestNoBackgroundCallbackFiresPerTick:
    """Structural fence: no background callback may take a per-tick Input.

    Each DiskcacheManager invocation spawns an OS process and leaks
    parent-side pipe fds; the soak measured three per-tick background
    callbacks (readiness, Organisms, QC summary) driving 28-34 fds/min.
    All three now fire from gate-bumped due Stores. This test greps every
    background=True decorator for update-interval so the class of defect
    cannot quietly return.
    """

    def test_no_update_interval_input_on_background_callbacks(self):
        import re
        from pathlib import Path
        import nanometa_live
        pkg = Path(nanometa_live.__file__).parent / "app"
        offenders = []
        for f in pkg.rglob("*.py"):
            src = f.read_text()
            for m in re.finditer(
                    r"@app\.callback\((.*?)\n    \)\s*\n\s*def (\w+)\(",
                    src, re.DOTALL):
                dec, name = m.group(1), m.group(2)
                if "background=True" not in dec:
                    continue
                inputs = re.findall(r'Input\("([^"]+)"', dec)
                for per_tick in ("update-interval", "sse-tick"):
                    if per_tick in inputs:
                        offenders.append(f"{f.name}::{name} ({per_tick})")
        assert not offenders, (
            f"background callbacks with a per-tick Input: {offenders} -- "
            "each tick or stream event spawns a worker process that leaks pipe fds; use a "
            "synchronous main-process gate bumping a due Store instead"
        )
