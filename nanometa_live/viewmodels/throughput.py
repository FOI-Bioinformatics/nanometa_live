"""Throughput tile view model.

The header tile shows reads and files per minute and whether the run has
stalled. The state hub keeps one buffer per process and advances it once per
tick from values the tick already holds (the backend status and the verdict's
count of sequences analysed). The Dash tab keeps one per browser tab in its
``throughput-buffer`` Store (``to_store``, ``from_store``) and advances it on
its own ticks with the same rules, and renders ``view``. Advancing it is
arithmetic: no file is read.

Rates are per minute over a fixed time window, ``RATE_WINDOW_S``: the
span Dash's tile averages over, which is four poll intervals (``BUFFER_LIMIT``
samples at the default 10 s interval are four intervals apart: 40 s). The
hub's tick spacing varies (1 to 10 s), so the window is held in seconds, not
in ticks, and the same progress gives the same rate in both interfaces
whatever the spacing. The span a rate is computed over is never shorter than
one poll interval (``MIN_RATE_SPAN_S``, 10 s), so the first samples after a
start, a directory switch or a restart cannot inflate it; Dash's first two
samples are one poll apart. Stall detection keeps the count-based buffer of
``advance_throughput`` and is unchanged. The stall limit is ``STALL_THRESHOLD_S`` of ``app.utils.throughput``, the
one definition; the words are those of the Dash tile.
"""
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional

from nanometa_live.app.utils.throughput import (
    BUFFER_LIMIT, advance_throughput, format_age_seconds,
    last_nonzero_delta_ts)
from nanometa_live.core.config.config_loader import default_config

_ACTIVE_INTERVAL_S = default_config()["update_interval_seconds"]
#: Seconds the rate is averaged over: BUFFER_LIMIT samples one active poll
#: apart span BUFFER_LIMIT - 1 intervals (40 s by default), as in Dash.
RATE_WINDOW_S = (BUFFER_LIMIT - 1) * _ACTIVE_INTERVAL_S
#: The shortest span a rate is computed over: one active poll interval.
MIN_RATE_SPAN_S = _ACTIVE_INTERVAL_S

IDLE = "idle"
NORMAL = "normal"
STALLED = "stalled"

_IDLE_READS = "--- reads/min"
_IDLE_FILES = "--- files/min"


@dataclass(frozen=True)
class ThroughputView:
    """What the tile shows. A rate is sent as a number and as its text."""
    state: str  # idle | normal | stalled
    #: The whole tile's words, as Dash renders them.
    text: str
    reads_per_min: Optional[float]
    reads_text: str
    files_per_min: Optional[float]
    #: Empty, with ``files_per_min`` None, when the state shows no files
    #: rate (stalled: Dash's words name reads only).
    files_text: str
    #: Seconds since reads last advanced; set when stalled.
    last_data_age_s: Optional[float]
    last_data_text: Optional[str]
    #: When reads last advanced (epoch seconds, the server's clock): the
    #: time ``last_data_age_s`` is measured from, so a client can age the
    #: stall itself after the view was sent. Set when stalled; None in the
    #: idle and normal states, which show no age.
    last_data_at: Optional[float] = None


IDLE_VIEW = ThroughputView(
    state=IDLE, text=f"{_IDLE_READS} {_IDLE_FILES}", reads_per_min=None,
    reads_text=_IDLE_READS, files_per_min=None, files_text=_IDLE_FILES,
    last_data_age_s=None, last_data_text=None)


def _rates(window):
    """(reads/min, files/min) over the window; None with fewer than two
    samples. The span is floored at ``MIN_RATE_SPAN_S``."""
    if len(window) < 2:
        return None, None
    first, last = window[0], window[-1]
    span = max(float(last["ts"]) - float(first["ts"]), MIN_RATE_SPAN_S)
    d_reads = max(0, int(last["reads"]) - int(first["reads"]))
    d_files = max(0, int(last["files"]) - int(first["files"]))
    return d_reads * 60.0 / span, d_files * 60.0 / span


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


class ThroughputBuffer:
    """The rolling buffer of one process, keyed to a results directory."""

    def __init__(self) -> None:
        self._state: Dict[str, Any] = {}
        # (ts, reads, files) samples of the last RATE_WINDOW_S seconds.
        self._window: list = []
        self._dir: Optional[str] = None
        self._tile_state = IDLE
        self._now = 0.0

    def advance(self, status: Mapping[str, Any], now: float,
                results_dir: str, *, total_reads: Optional[int]) -> None:
        """Add one tick. ``total_reads`` None (not determined) keeps the
        last total rather than reading as a drop to zero."""
        if self._dir is not None and results_dir != self._dir:
            # A buffer carried across a directory switch would take its
            # first delta between two runs' totals (audit C9).
            self._state = {}
            self._window = []
        self._dir = results_dir
        if total_reads is None:
            ticks = self._state.get("ticks") or []
            total_reads = ticks[-1]["reads"] if ticks else 0
        self._state, self._tile_state = advance_throughput(
            self._state, now, _int(total_reads),
            _int((status or {}).get("files_processed")),
            bool((status or {}).get("running")))
        self._now = now
        last = self._state["ticks"][-1]
        self._window.append(last)
        self._window = [t for t in self._window
                        if t["ts"] >= now - RATE_WINDOW_S]

    def to_store(self) -> Dict[str, Any]:
        """The buffer as JSON-safe data: the Dash tab keeps one per browser
        tab in its ``throughput-buffer`` Store and advances it per tick."""
        return {**self._state, "dir": self._dir, "window": list(self._window),
                "tile_state": self._tile_state, "now": self._now}

    @classmethod
    def from_store(cls, data: Optional[Mapping[str, Any]]) -> "ThroughputBuffer":
        """The buffer ``to_store`` wrote (empty data: a new buffer)."""
        buf = cls()
        state = dict(data or {})
        buf._dir = state.pop("dir", None)
        buf._window = list(state.pop("window", None) or [])
        buf._tile_state = state.pop("tile_state", None) or IDLE
        buf._now = float(state.pop("now", None) or 0.0)
        buf._state = state
        return buf

    def view(self, now: Optional[float] = None) -> ThroughputView:
        """The tile for the buffer as last advanced, aged to ``now``."""
        now = self._now if now is None else now
        ticks = self._state.get("ticks") or []
        rpm, fpm = _rates(self._window)
        state = self._tile_state
        if state == IDLE:
            return IDLE_VIEW
        if state == STALLED:
            last = self._state.get("last_progress")
            if last is None:
                last = last_nonzero_delta_ts(ticks)
            if last is None:
                last = self._state.get("watch_since")
            since = last if last else (
                float(ticks[0]["ts"]) if ticks else now)
            age = now - since
            age_text = format_age_seconds(age)
            reads_text = "0 reads/min"
            return ThroughputView(
                state=STALLED,
                text=f"Throughput stalled {reads_text} last data {age_text}",
                reads_per_min=0.0, reads_text=reads_text,
                files_per_min=None, files_text="", last_data_age_s=max(0.0, float(age)),
                last_data_text=age_text, last_data_at=float(since))
        # A rate not yet measured (fewer than two samples in the window) is
        # not a measured zero: it takes the idle tile's words for "no value".
        reads_text = (_IDLE_READS if rpm is None
                      else f"{int(round(rpm)):,} reads/min")
        files_text = (_IDLE_FILES if fpm is None
                      else f"{int(round(fpm))} files/min")
        return ThroughputView(
            state=NORMAL, text=f"{reads_text} {files_text}",
            reads_per_min=rpm, reads_text=reads_text, files_per_min=fpm,
            files_text=files_text, last_data_age_s=None, last_data_text=None)
