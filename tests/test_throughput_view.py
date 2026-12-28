"""The header throughput tile, computed on the server (Phase 3b, Task 3)."""
import os
import pathlib
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.unit

RUNNING = {"running": True, "files_processed": 0}


def _dash_text(children):
    parts = []
    for child in children:
        inner = getattr(child, "children", None)
        if isinstance(inner, str):
            parts.append(inner)
    return " ".join(" ".join(parts).split())


def _dash_tile(buf, now):
    """What Dash's renderer shows: Dash renders the buffer's view (plan 3b,
    Task 11; it used to decide the tile from the ticks itself)."""
    from nanometa_live.app.tabs.dashboard_tab import _render_throughput_tile
    children, _ = _render_throughput_tile(buf.view(now))
    return _dash_text(children)


def _step(buf, now, files, reads, running=True, results_dir="/r"):
    buf.advance({"running": running, "files_processed": files}, now,
                results_dir, total_reads=reads)
    return buf.view(now)


def test_the_view_equals_dash_for_a_sequence_of_statuses():
    from nanometa_live.app.utils.throughput import STALL_THRESHOLD_S
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    t0 = 1_000_000.0
    sequence = [
        (t0, 0, 0, False),                       # idle, not running
        (t0 + 10, 0, 0, True),                   # running, first tick
        (t0 + 20, 2, 1500, True),                # files arriving
        (t0 + 30, 5, 4200, True),
        (t0 + 40, 5, 4200, True),                # no progress yet
        (t0 + 40 + STALL_THRESHOLD_S + 5, 5, 4200, True),  # stalled
    ]
    seen = set()
    for now, files, reads, running in sequence:
        view = _step(buf, now, files, reads, running)
        seen.add(view.state)
        assert view.text == _dash_tile(buf, now)
    assert seen == {"idle", "normal", "stalled"}


def test_a_stalled_view_says_how_long_ago_the_last_data_came():
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    t0 = 5_000.0
    for i, reads in enumerate((0, 100, 200)):
        _step(buf, t0 + 10 * i, i, reads)
    view = _step(buf, t0 + 20 + 192, 2, 200)
    assert view.state == "stalled"
    assert view.last_data_text == "3m12s"
    assert view.last_data_age_s == pytest.approx(192.0)
    assert view.reads_text == "0 reads/min"


def test_a_results_directory_switch_resets_the_buffer():
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    _step(buf, 100.0, 1, 10_000, results_dir="/a")
    _step(buf, 110.0, 2, 11_000, results_dir="/a")
    # Another run's totals: without a reset the first delta would span two runs.
    view = _step(buf, 120.0, 0, 50, results_dir="/b")
    assert view.state == "idle"
    assert view.reads_per_min is None
    assert len(buf._state["ticks"]) == 1


def test_tick_spacings_of_1_2_and_10_seconds_give_the_same_rate():
    """Batches of 500 reads and 5 files every 10 s: 3000 reads/min, 30 files/min."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    rates = {}
    for spacing in (1.0, 2.0, 10.0):
        buf = ThroughputBuffer()
        view = None
        for i in range(int(120 / spacing) + 1):
            t = i * spacing
            view = _step(buf, 1_000.0 + t, files=int(t // 10) * 5,
                         reads=int(t // 10) * 500)
        rates[spacing] = (view.reads_per_min, view.files_per_min)
    for spacing, (reads, files) in rates.items():
        # Read at a batch boundary; within 5 percent of the true rate.
        assert reads == pytest.approx(3000.0, rel=0.05), spacing
        assert files == pytest.approx(30.0, rel=0.05), spacing


def test_an_unknown_read_total_is_not_a_drop_to_zero():
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    _step(buf, 0.0, 1, 1000)
    buf.advance({"running": True, "files_processed": 1}, 10.0, "/r",
                total_reads=None)
    view = _step(buf, 20.0, 1, 1100)
    # 100 reads over the 20 s window: the missing total added nothing.
    assert view.reads_per_min == pytest.approx(300.0)


def test_the_step_does_no_file_access():
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    calls = []

    def counting(real):
        def wrapper(*a, **k):
            calls.append(real.__name__)
            return real(*a, **k)
        return wrapper

    with patch("os.stat", counting(os.stat)), \
         patch("os.scandir", counting(os.scandir)), \
         patch("os.listdir", counting(os.listdir)), \
         patch("builtins.open", counting(open)), \
         patch.object(pathlib.Path, "stat", counting(pathlib.Path.stat)):
        for i in range(6):
            _step(buf, 100.0 + 10 * i, i, i * 100)
    assert calls == []


def test_the_first_sample_cannot_inflate_the_rate():
    """3000 reads/min with 1 s ticks: the span is floored at one poll."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    _step(buf, 1_000.0, 0, 0)
    view = _step(buf, 1_001.0, 0, 50)
    # 50 reads over a span floored to 10 s, not 1 s (30,000/min).
    assert view.state == "idle" or view.reads_per_min <= 3000.0 * 1.05
    from nanometa_live.viewmodels.throughput import _rates
    assert _rates([{"ts": 0.0, "reads": 0, "files": 0},
                   {"ts": 1.0, "reads": 50, "files": 1}]) == (300.0, 6.0)


def test_the_rate_window_is_dashs_averaging_span():
    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.app.utils.throughput import BUFFER_LIMIT
    from nanometa_live.viewmodels.throughput import RATE_WINDOW_S
    interval = default_config()["update_interval_seconds"]
    assert RATE_WINDOW_S == (BUFFER_LIMIT - 1) * interval == 40


def test_every_number_in_a_stalled_view_has_its_text():
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    for i, reads in enumerate((0, 100, 200)):
        _step(buf, 5_000.0 + 10 * i, i, reads)
    view = _step(buf, 5_212.0, 2, 200)
    assert view.state == "stalled"
    assert view.reads_per_min == 0.0 and view.reads_text == "0 reads/min"
    assert view.files_per_min is None and view.files_text == ""


def test_a_stall_carries_the_time_its_age_is_measured_from():
    """``last_data_at`` is when reads last advanced, so a client can age the
    stall itself; it is null in the states that show no age."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    t0 = 5_000.0
    idle = _step(buf, t0, 0, 0)
    assert idle.state == "idle" and idle.last_data_at is None
    normal = _step(buf, t0 + 10, 1, 100)
    assert normal.state == "normal" and normal.last_data_at is None
    _step(buf, t0 + 20, 2, 200)
    stalled = _step(buf, t0 + 20 + 192, 2, 200)
    assert stalled.state == "stalled"
    assert stalled.last_data_at == pytest.approx(t0 + 20)
    assert stalled.last_data_at + stalled.last_data_age_s == pytest.approx(t0 + 212)
    # Aged later without a new tick, the timestamp stays the same.
    assert buf.view(t0 + 400).last_data_at == pytest.approx(t0 + 20)


def test_a_run_that_never_produced_reads_dates_its_stall_from_the_watch():
    from nanometa_live.app.utils.throughput import STALL_THRESHOLD_S
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    _step(buf, 100.0, 0, 0)
    _step(buf, 110.0, 0, 0)
    view = _step(buf, 110.0 + STALL_THRESHOLD_S + 5, 0, 0)
    assert view.state == "stalled"
    assert view.last_data_at == pytest.approx(100.0)


def test_the_stall_age_case_file_is_format_age_seconds():
    """The browser ages a stall with the rule Python writes it with."""
    import json
    from nanometa_live.app.utils.throughput import format_age_seconds
    root = pathlib.Path(__file__).resolve().parent / "fixtures" / "api"
    cases = json.loads((root / "rules.duration_label.json").read_text())["cases"]
    assert {c["seconds"] for c in cases} >= {None, 0, 59.9, 192, 3665, -1}
    for c in cases:
        assert c["stall_age"] == format_age_seconds(c["seconds"]), c


def test_a_rate_not_yet_measured_does_not_read_as_zero():
    """Final review of plan 3b, M1: in the normal state with fewer than two
    samples in the window (ticks further apart than ``RATE_WINDOW_S``) the
    rate is not measured; the tile read "0 reads/min", a measured zero.
    It shows the idle tile's words for a value it does not have, in Dash
    and in the API alike."""
    from nanometa_live.viewmodels.throughput import ThroughputBuffer
    buf = ThroughputBuffer()
    _step(buf, 1_000.0, 0, 0)
    view = _step(buf, 1_050.0, 3, 2500)
    assert view.state == "normal"
    assert view.reads_per_min is None and view.files_per_min is None
    assert view.reads_text == "--- reads/min"
    assert view.files_text == "--- files/min"
    assert view.text == "--- reads/min --- files/min"
    assert view.text == _dash_tile(buf, 1_050.0)
