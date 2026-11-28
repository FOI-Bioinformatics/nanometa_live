"""
Debounce utilities for Dash callbacks.

Provides mechanisms to prevent rapid-fire callback execution when multiple
triggers occur simultaneously (e.g., interval + sample change + tab switch).
"""

import time
import threading
import logging
from collections import OrderedDict
from typing import Dict, Optional

logger = logging.getLogger(__name__)


# Global debounce state storage. Bounded by ``_DEBOUNCE_MAX_KEYS`` so
# pattern-matching callback ids (which embed sample names, taxids, etc.
# and can therefore generate one debounce key per pathogen-card-button
# pair) do not grow the dict without limit during long-running 24-barcode
# sessions. Closes P1-T08 from
# docs/audit-2026-04-28-throughput-gui.md. OrderedDict preserves
# insertion order, so when capacity is reached the least-recently-
# inserted key is evicted.
_DEBOUNCE_MAX_KEYS = 512
_debounce_timestamps: "OrderedDict[str, float]" = OrderedDict()
_debounce_lock = threading.Lock()


def should_skip_update(
    callback_id: str,
    debounce_ms: int = 500,
    force_update: bool = False
) -> bool:
    """
    The process-wide timer: True if ``callback_id`` ran within ``debounce_ms``.

    The timer is one value per callback for the whole process, so it cannot
    tell one browser tab from another. Dash callbacks do not call it
    directly: they call :func:`interval_tick_debounced`, which applies it to
    an invocation fired by the interval tick alone
    (``tests/test_debounce_keeps_tab_news.py`` fences this).

    Args:
        callback_id: Unique identifier for this callback
        debounce_ms: Minimum milliseconds between executions (default: 500ms)
        force_update: If True, bypass debounce and always execute

    Returns:
        True if callback should be skipped, False if it should execute

    Example (inside a callback, through the tab-aware wrapper):
        if interval_tick_debounced(ctx, "update_plot", 1000):
            raise PreventUpdate
    """
    if force_update:
        return False

    current_time = time.time() * 1000  # Convert to milliseconds
    debounce_key = callback_id

    with _debounce_lock:
        last_execution = _debounce_timestamps.get(debounce_key, 0)
        time_since_last = current_time - last_execution

        if time_since_last < debounce_ms:
            logger.debug(
                f"Debounce skip: {callback_id} "
                f"(last: {time_since_last:.0f}ms ago, threshold: {debounce_ms}ms)"
            )
            # Mark as recently used so LRU eviction below does not
            # discard a key we just consulted.
            _debounce_timestamps.move_to_end(debounce_key)
            return True

        _stamp_locked(debounce_key, current_time)
        return False


def _stamp_locked(debounce_key: str, current_time_ms: float) -> None:
    """Record an execution; the caller holds ``_debounce_lock``.

    An existing entry is overwritten and moved to the end; past capacity
    the oldest entry is dropped.
    """
    _debounce_timestamps[debounce_key] = current_time_ms
    _debounce_timestamps.move_to_end(debounce_key)
    if len(_debounce_timestamps) > _DEBOUNCE_MAX_KEYS:
        _debounce_timestamps.popitem(last=False)


# Per-callback memo of the results-fingerprint last rendered, so an
# interval-driven "backstop" refresh can be skipped when it would only
# re-render data that is already on screen. Bounded like the debounce dict.
#
# Entries are ``(fingerprint, stamped_at)`` and EXPIRE after
# ``RENDER_MEMO_TTL_SECONDS``. The memo is in-process: it records what the
# server last BUILT, not what the browser holds. If the browser never
# applies one response (superseded/discarded request), the memo still says
# "rendered" and, on a quiet outdir where the fingerprint never changes
# again, every later interval tick is judged redundant -- the panel is
# stale for the rest of the session. That is exactly how the Validation
# tab froze in the 2026-08-19 field report. The TTL converts that into at
# most one TTL of staleness: the next backstop tick past expiry re-renders
# and re-stamps. Cost on a quiet outdir: one re-render per callback per
# TTL, absorbed by the loader mtime caches (a full quiet poll measures
# ~59 ms). Callbacks that need exact self-healing use the store-backed
# ``interval_tick_is_redundant_store`` instead, whose memo rides the same
# response as the data.
RENDER_MEMO_TTL_SECONDS = 120.0
_render_fp: "OrderedDict[str, tuple]" = OrderedDict()
_render_fp_lock = threading.Lock()


def _fp_value(fingerprint) -> object:
    """Extract the content hash from a results-fingerprint store value."""
    if isinstance(fingerprint, dict):
        return fingerprint.get("fp")
    return fingerprint


def interval_render_is_redundant(callback_id: str, fingerprint) -> bool:
    """Return True when an interval tick would re-render unchanged data.

    The results-fingerprint advances only when the output directory actually
    changes. On an interval ("backstop") trigger the callback receives the
    *current* fingerprint; if it equals the one this callback last rendered,
    the refresh is redundant and should be skipped -- this is what stops the
    dashboard from rebuilding every poll when no new data has arrived.

    Always pair a non-redundant proceed with :func:`mark_rendered` so the memo
    tracks what is actually on screen. ``fingerprint`` may be the whole store
    dict or its ``fp`` string.
    """
    fp = _fp_value(fingerprint)
    with _render_fp_lock:
        entry = _render_fp.get(callback_id)
    if entry is None:
        return False
    stored_fp, stamped_at = entry
    if stored_fp != fp:
        return False
    # TTL backstop: an aged memo may describe a response the browser never
    # applied, so let the refresh through (see the memo comment above).
    return (time.time() - stamped_at) <= RENDER_MEMO_TTL_SECONDS


def interval_tick_is_redundant(ctx, callback_id: str, fingerprint) -> bool:
    """Return True when the ``update-interval`` tick alone fired the callback
    AND the data fingerprint is unchanged since it last rendered -- i.e. the
    refresh is redundant and the callback should ``raise PreventUpdate``.

    The one place the "is this an idle tick" rule lives for the results-
    driven callbacks. Pair the proceed path with :func:`mark_rendered`.

    An invocation is an idle tick only when the interval is its only
    trigger (:func:`fired_by_interval_only`). The memo is one value per
    callback for the whole process, so "this fingerprint was rendered" may
    be true of another browser tab only; and any other trigger (the tab's
    results-fingerprint or run-state Store, a watchlist toggle, a sample or
    setting change, the tab switch) can reach the callback together with
    the interval tick, with the interval named by ``ctx.triggered_id``.
    Deciding from ``triggered_id`` let only the fingerprint through: a
    second tab kept its previous verdict for up to the memo's lifetime
    (review of 2026-11-27), and a watchlist toggle that came with a tick
    left the alert panel, and the banner when no run was active, on the
    previous watchlist for up to 120 s (final review, 2026-11-28).
    """
    return (
        fired_by_interval_only(ctx)
        and interval_render_is_redundant(callback_id, fingerprint)
    )


UPDATE_INTERVAL = "update-interval"


def fired_by_interval_only(ctx) -> bool:
    """True when the ``update-interval`` tick, and nothing else, fired the callback.

    Any other trigger (the tab's results-fingerprint or run-state Store, a
    Store the tab wrote, a click, the initial call, any other component
    whose id happens to contain "interval") carries news for this tab,
    which the process-wide timer and memo in this module cannot see.
    """
    prop_ids = getattr(ctx, "triggered_prop_ids", None)
    if isinstance(prop_ids, dict):
        return bool(prop_ids) and all(
            cid == UPDATE_INTERVAL for cid in prop_ids.values())
    return getattr(ctx, "triggered_id", None) == UPDATE_INTERVAL


def interval_tick_debounced(ctx, callback_id: str, debounce_ms: int) -> bool:
    """The debounce for a Dash callback: True to skip this invocation.

    The timer is one value per callback for the whole process, so it may
    discard only an invocation fired by the interval tick alone. An
    invocation with news for its tab is never discarded, and it stamps the
    timer, so interval ticks that follow it within ``debounce_ms`` stay
    cheap. Before 2026-11-28 the dashboard called the bare timer, which
    dropped the second of two results changes 1 s apart (a report seen while
    settling and again once settled, on consecutive hub ticks), the same
    change arriving from a second tab, and a second watchlist toggle.
    """
    if fired_by_interval_only(ctx):
        return should_skip_update(callback_id, debounce_ms)
    with _debounce_lock:
        _stamp_locked(callback_id, time.time() * 1000)
    return False


def triggered_by(ctx, component_id: str) -> bool:
    """True when ``component_id`` is among the inputs that fired the callback.

    ``ctx.triggered_id`` names one trigger. When an interval tick and a Store
    written further down the same chain fire a callback together, that one
    may be the interval, and a gate keyed on it alone would call the
    invocation a redundant tick. This looks at all of them.
    """
    prop_ids = getattr(ctx, "triggered_prop_ids", None)
    if isinstance(prop_ids, dict):
        return component_id in prop_ids.values()
    return getattr(ctx, "triggered_id", None) == component_id


def interval_tick_is_redundant_store(ctx, rendered_fp, fingerprint) -> bool:
    """Cross-process variant of :func:`interval_tick_is_redundant`.

    Same predicate -- "an interval tick whose data fingerprint is unchanged
    since this callback last rendered" -- but the memo is supplied by the
    caller (from a ``dcc.Store`` read as ``State``) rather than read from this
    module's in-process dict.

    Required for ``background=True`` callbacks. DiskcacheManager starts a NEW
    OS process for every invocation and app.py forces the "spawn" start method,
    so ``_render_fp`` is empty on entry every single time: the in-process guard
    always reported "not redundant" and the backstop tick did the full rebuild
    it exists to avoid. The Store round-trips through the browser, which is the
    only channel that survives the process boundary.

    Pair with :func:`fp_to_store`, whose value the callback must return into the
    companion Store on every render path.
    """
    return (
        fired_by_interval_only(ctx)
        and rendered_fp is not None
        and rendered_fp == _fp_value(fingerprint)
    )


def fp_to_store(fingerprint) -> object:
    """The value to write into a callback's rendered-fingerprint Store.

    Companion to :func:`interval_tick_is_redundant_store`; extracts the same
    content hash the predicate compares, so the two cannot drift.
    """
    return _fp_value(fingerprint)


def mark_rendered(callback_id: str, fingerprint) -> None:
    """Record the fingerprint a callback just rendered (see
    :func:`interval_render_is_redundant`). Call on every render path, not only
    interval ticks, so the interval gate reflects the latest displayed state."""
    fp = _fp_value(fingerprint)
    with _render_fp_lock:
        _render_fp[callback_id] = (fp, time.time())
        _render_fp.move_to_end(callback_id)
        if len(_render_fp) > _DEBOUNCE_MAX_KEYS:
            _render_fp.popitem(last=False)


def get_last_update_time(callback_id: str) -> Optional[float]:
    """
    Get the timestamp of the last execution for a callback.

    Args:
        callback_id: Unique identifier for this callback

    Returns:
        Unix timestamp in seconds, or None if never executed
    """
    with _debounce_lock:
        ts = _debounce_timestamps.get(callback_id)
        return ts / 1000 if ts else None


def reset_debounce(callback_id: Optional[str] = None):
    """
    Reset debounce state for one or all callbacks.

    Args:
        callback_id: Specific callback to reset, or None to reset all
    """
    with _debounce_lock:
        if callback_id:
            _debounce_timestamps.pop(callback_id, None)
        else:
            _debounce_timestamps.clear()
    with _render_fp_lock:
        if callback_id:
            _render_fp.pop(callback_id, None)
        else:
            _render_fp.clear()


class CallbackThrottler:
    """
    Throttle callback execution to prevent overwhelming the server.

    Unlike debounce (which delays until quiet), throttle ensures a maximum
    rate of execution - callbacks will run at most once per interval.
    """

    def __init__(self, min_interval_ms: int = 1000):
        """
        Initialize throttler.

        Args:
            min_interval_ms: Minimum milliseconds between executions
        """
        self.min_interval_ms = min_interval_ms
        self._last_calls: Dict[str, float] = {}
        self._lock = threading.Lock()

    def can_execute(self, callback_id: str) -> bool:
        """
        Check if callback can execute based on throttle.

        Args:
            callback_id: Unique callback identifier

        Returns:
            True if callback can execute, False if throttled
        """
        current_time = time.time() * 1000

        with self._lock:
            last_call = self._last_calls.get(callback_id, 0)

            if current_time - last_call >= self.min_interval_ms:
                self._last_calls[callback_id] = current_time
                return True
            return False

    def reset(self, callback_id: Optional[str] = None):
        """Reset throttle state."""
        with self._lock:
            if callback_id:
                self._last_calls.pop(callback_id, None)
            else:
                self._last_calls.clear()


# Global throttler instance for callbacks (1 second minimum between calls)
callback_throttler = CallbackThrottler(min_interval_ms=1000)

# Throttler for centralized data-freshness polling (2 second minimum)
data_update_throttler = CallbackThrottler(min_interval_ms=2000)


def is_triggered_by(ctx, trigger_id: str) -> bool:
    """
    Check if a specific component triggered the callback.

    Useful for callbacks with multiple inputs to determine which one fired.

    Args:
        ctx: Dash callback context (dash.ctx)
        trigger_id: ID of the component to check

    Returns:
        True if the specified component triggered this callback

    Example:
        @app.callback(...)
        def update(n_intervals, sample, config):
            if is_triggered_by(dash.ctx, "sample-selector"):
                # Sample changed - force refresh
                ...
            elif is_triggered_by(dash.ctx, "update-interval"):
                # Regular interval - check debounce
                ...
    """
    triggered = ctx.triggered_id
    if triggered is None:
        return False

    if isinstance(triggered, str):
        return triggered == trigger_id

    # Handle pattern-matching callback IDs (dicts)
    if isinstance(triggered, dict):
        return triggered.get('index') == trigger_id

    return False


def get_trigger_type(ctx) -> str:
    """
    Get the type/category of what triggered the callback.

    Args:
        ctx: Dash callback context

    Returns:
        One of: "interval", "user_action", "store_update", "initial", "unknown"
    """
    triggered_id = ctx.triggered_id

    if triggered_id is None:
        return "initial"

    if isinstance(triggered_id, str):
        if "interval" in triggered_id.lower():
            return "interval"
        if "selector" in triggered_id.lower() or "button" in triggered_id.lower():
            return "user_action"
        if "store" in triggered_id.lower() or "config" in triggered_id.lower():
            return "store_update"

    return "unknown"
