"""State hub: one server thread watches the run and the results tree.

Each browser used to poll the backend status and the results directory on
its own. The hub does it once per tick for every client: it reads the
backend status, fingerprints the results directory with the same
``check_data_freshness`` the Dash fingerprint callback uses, rebuilds the
sample list when the tree moved, and recomputes the verdict through
``server_verdict`` (and so ``gather_verdict`` and ``select_verdict``) when
one of the verdict's inputs changed. The alert panel is built in the same
step from the hits that verdict computation found
(``gather_alert_panel``). The readiness checklist is read from the
readiness service's latest result; the hub never runs a check. Each change
is published as an ``Event`` to every subscription; ``snapshot()`` returns
the current state for the read endpoints.

A tick on an unchanged tree costs one ``check_data_freshness`` call and no
report parse. Calling ``check_data_freshness`` from both the hub and Dash is
safe: it is idempotent on an unchanged tree and advances the loader epoch
only when the fingerprint changes.
"""

import asyncio
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, replace
from typing import Any, Dict, List, Optional, Set, Tuple

from nanometa_live.api.event_types import ACKNOWLEDGED_EVENT, Event
from nanometa_live.api.jobs import JOB_EVENT_TYPES
from nanometa_live.api.models import SampleView, VerdictView
from nanometa_live.api.subscription import Subscription
from nanometa_live.app.tabs.verdict_states import results_unreadable_descriptor
from nanometa_live.core.taxonomy.database_profile import matching_inputs
from nanometa_live.core.utils import walk_snapshot
from nanometa_live.core.utils.loader_utils import check_data_freshness
from nanometa_live.core.watchlist.service import get_watchlist_service
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL,
    AlertPanel,
    failed_alert_panel,
    gather_alert_panel,
)
from nanometa_live.viewmodels.readiness import (
    ReadinessSnapshot,
    not_checked_snapshot,
    readiness_unchanged,
)
from nanometa_live.viewmodels.throughput import (
    IDLE_VIEW, ThroughputBuffer, ThroughputView)
from nanometa_live.viewmodels.run import (
    RunStateView,
    resolve_run_state,
    status_signature,
)
from nanometa_live.viewmodels.samples import build_sample_views
from nanometa_live.viewmodels.verdict import VerdictResult, server_verdict

_now = time.perf_counter      # the tick's cost; a name the tests can replace

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _TickInputs:
    """What one tick read from the backend and the configuration service."""
    status: Dict[str, Any]
    sig: Optional[str]
    version: str
    config: Dict[str, Any]
    inputs_read: bool
    # The active watchlist's content signature; None when the read failed.
    watchlist_sig: Optional[str]
    # The watchlist service's version ("" without a service): moved by every
    # watchlist change, including those the signature does not cover (an
    # edit of a switched-off entry, a verification result).
    watchlist_version: str = ""
    derived: Optional[Tuple[Any, ...]] = None   # matching_inputs(); None: unread


@dataclass(frozen=True)
class _TickResults:
    """The results directory as one tick observed it."""
    results_dir: Optional[str]
    fingerprint: Optional[str]
    dir_exists: bool
    dir_seen: bool
    epoch: int
    #: Wall time (epoch seconds) at which ``epoch`` last moved, or None.
    data_changed_at: Optional[float]
    settling: bool = False  # a watched file inside the stability window


@dataclass(frozen=True)
class HubSnapshot:
    epoch: int
    results_dir: str
    dir_seen: bool
    status: dict
    run: RunStateView
    verdict: VerdictView
    #: The held verdict's sequences analysed (``VerdictResult.total_reads``).
    verdict_total_reads: Optional[int]
    samples: List[SampleView]
    alerts: AlertPanel
    readiness: ReadinessSnapshot
    #: Wall time (epoch seconds) of the tick that last saw the freshness
    #: epoch move: a new fingerprint of the results or a new results
    #: directory. None before the first tick. It is when THIS SERVER FIRST
    #: OBSERVED the data change, not the data's age: after a restart on old
    #: data it is the restart time. A badge built on it must not claim the
    #: age of the data. No file is read for it.
    data_changed_at: Optional[float]
    #: The header throughput tile, advanced once per tick.
    throughput: ThroughputView


def _error_detail(exc: BaseException) -> str:
    # Same form and truncation as gather_verdict's load_error.
    return f"{type(exc).__name__}: {str(exc)[:160]}"


class StateHub:
    #: The shortest interval during a run (2.0 until 2026-11-28). It sets
    #: the pace only where 20 times a tick's cost is less than 1 s; the
    #: duty factor below is what bounds the CPU share.
    ACTIVE_TICK_S = 1.0
    IDLE_TICK_S = 10.0
    #: During a run the next tick waits at least this many times what the
    #: last tick cost, so the hub's own work stays near 1/20 of the time.
    #: A change of results makes every open tab refresh, and that refresh
    #: costs more than the hub's tick (0.65 s against 0.36 s at 96 samples
    #: and 60 batches, 2026-11-27), so at a fixed 2 s a busy run at that
    #: size asked each tab for a third of a CPU core. Measured 2026-11-28:
    #: a change tick of 11 ms at 2 samples, 94 ms at 24 and 346 ms at 96
    #: gives 1.0 s, 1.9 s and 6.9 s.
    TICK_DUTY_FACTOR = 20.0

    @classmethod
    def next_interval(cls, running: bool, last_tick_s: float,
                      settling: bool = False) -> float:
        """Seconds to wait before the next tick.

        What a tick costs depends on what moved. Measured 2026-11-28 on one
        machine: with every file of the tree re-dated (every sample read
        again) 11, 94 and 346 ms at 2, 24 and 96 samples; when one barcode's
        report arrives 67.2 and 263.4 ms at 24 and 96 samples (129 watched
        hits, after 2c1bc29). With the 1 s floor of that day the intervals
        are 1.0, 1.9 and 6.9 s for the first and 1.34 and 5.27 s for the
        second. A tick that found a report inside the loaders' stability
        window (``settling``) is followed at the floor, not shorter than the
        window, so the next tick reads it (2026-12-16; see CLAUDE.md).
        """
        if not running:
            return cls.IDLE_TICK_S
        if settling:
            return cls.ACTIVE_TICK_S
        return min(cls.IDLE_TICK_S,
                   max(cls.ACTIVE_TICK_S, cls.TICK_DUTY_FACTOR * last_tick_s))
    QUEUE_MAX = 256

    def __init__(self, backend_manager, config_service, *, readiness=None,
                 clock=time.monotonic, wall_clock=time.time):
        self._backend = backend_manager
        self._config_service = config_service
        # The ReadinessService whose latest result the hub holds, or None
        # (readiness then reads as not checked).
        self._readiness_service = readiness
        self._clock = clock
        # Dates the throughput samples; ``clock`` paces the ticks.
        self._wall_clock = wall_clock

        # Serialises tick(); snapshot() and subscribe() never wait on it
        # except for the first tick.
        self._tick_lock = threading.Lock()
        # Guards every field below. Never held while computing the
        # verdict, the sample list or the run state.
        self._lock = threading.Lock()

        self._created_at = clock()
        self._last_tick_at: Optional[float] = None
        self._next_id = 1
        self._subscriptions: Set[Subscription] = set()

        self._status: Dict[str, Any] = {}
        self._status_sig: Optional[str] = None
        self._run: Optional[RunStateView] = None
        self._run_key: Optional[Tuple[Any, ...]] = None

        self._results_dir: Optional[str] = None
        self._fingerprint: Optional[str] = None
        self._settling = False
        self._dir_exists = False
        self._dir_seen = False
        self._epoch = 0
        self._data_changed_at: Optional[float] = None

        # The throughput tile's rolling buffer (tick-only) and its view.
        self._throughput_buffer = ThroughputBuffer()
        self._throughput: ThroughputView = IDLE_VIEW
        # (state, reads text, files text) last published with a run.status event (tick-only).
        self._throughput_key: Optional[Tuple[str, str, str]] = None

        self._samples: Optional[List[SampleView]] = None
        self._samples_key: Optional[Tuple[Any, ...]] = None
        self._samples_dir: Optional[str] = None

        self._verdict: Optional[VerdictView] = None
        self._verdict_key: Optional[Tuple[Any, ...]] = None
        # Sample -> reports the held verdict's load could not read
        # (tick-only); the sample list is built from it.
        self._unreadable_by_sample: Dict[str, int] = {}
        # Sequences analysed in the held verdict's load, or None.
        self._verdict_total_reads: Optional[int] = None
        # The RESULTS UNREADABLE message last logged, or None (tick-only).
        self._logged_unreadable: Optional[str] = None
        # The alert panel built with the held verdict.
        self._alerts: AlertPanel = EMPTY_ALERT_PANEL
        # The alert panel error last logged, or None (tick-only).
        self._logged_panel_error: Optional[str] = None
        # The readiness service's result as the last tick read it.
        self._readiness: ReadinessSnapshot = not_checked_snapshot()
        # The key config.changed last compared (_observe_config); None first.
        self._config_key: Optional[Tuple[Any, ...]] = None

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        # Set by wake() and stop(); the run loop waits on it in place of a
        # plain sleep, so either ends the wait early.
        self._wake_event = threading.Event()

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------

    def tick(self) -> List[Event]:
        """Observe once, update the held state and publish what changed."""
        # Publishing happens under the tick lock so that the order in which
        # events reach subscribers is the order of their ids. _publish does
        # not block (call_soon_threadsafe).
        with self._tick_lock:
            events = self._tick_serialised()
            self._publish(events)
        return events

    def _tick_serialised(self) -> List[Event]:
        # Only tick() writes the fields read here, and ticks are
        # serialised, so reading them without self._lock is consistent.
        pending: List[Tuple[str, dict]] = []
        inputs = self._read_inputs()
        run, run_key = self._observe_run(inputs, pending)
        results = self._observe_results(inputs.status, pending)
        config_key = self._observe_config(inputs, results, pending)
        # The verdict is computed first, because the sample list takes the
        # per-sample count of unreadable reports from the verdict's own
        # load; its event is still published after the sample list's.
        verdict_pending: List[Tuple[str, dict]] = []
        (verdict, verdict_key, unreadable, alerts,
         verdict_total) = self._observe_verdict(inputs, results,
                                                verdict_pending)
        samples, samples_key, samples_dir = self._observe_samples(
            inputs, results, unreadable, pending)
        pending.extend(verdict_pending)
        readiness = self._observe_readiness(pending)
        throughput, throughput_key = self._observe_throughput(
            inputs, results, verdict_total, run, pending)

        with self._lock:
            self._status = inputs.status
            self._status_sig = inputs.sig
            self._run = run
            self._run_key = run_key
            self._results_dir = results.results_dir
            self._fingerprint = results.fingerprint
            self._dir_exists = results.dir_exists
            self._dir_seen = results.dir_seen
            self._epoch = results.epoch
            self._data_changed_at = results.data_changed_at
            self._settling = results.settling
            self._samples = samples
            self._samples_key = samples_key
            self._samples_dir = samples_dir
            self._verdict = verdict
            self._verdict_key = verdict_key
            self._unreadable_by_sample = unreadable
            self._verdict_total_reads = verdict_total
            self._alerts = alerts
            self._readiness = readiness
            self._throughput = throughput
            self._throughput_key = throughput_key
            self._config_key = config_key
            self._last_tick_at = self._clock()
            events = []
            for event_type, data in pending:
                events.append(Event(id=self._next_id, type=event_type, data=data))
                self._next_id += 1
        return events

    def _read_inputs(self) -> _TickInputs:
        """Step 1a: the backend status, the configuration version, the config,
        the watchlist signature and the watchlist service's version (an
        attribute read; no file is read for it).

        A failed read keeps the previous status (or uses an empty
        configuration) and clears ``inputs_read``, so step 4 does not record
        a verdict computed from it and the next tick recomputes. A failed
        signature read is logged and gives ``watchlist_sig`` None.
        """
        status = dict(self._status)
        sig = self._status_sig
        inputs_read = True
        try:
            status = dict(self._backend.get_status() or {})
            sig = status_signature(status)
        except Exception:
            logger.exception("State hub: reading the backend status failed")
            inputs_read = False
        # Read before the configuration: a write in between then shows as a
        # newer version on the next tick instead of being missed.
        version = self._config_service.version
        try:
            config = self._config_service.effective_config(status)
        except Exception:
            logger.exception("State hub: reading the configuration failed")
            config = {}
            inputs_read = False
        try:
            watchlist_sig = get_watchlist_manager().watchlist_signature()
        except Exception:
            logger.exception("State hub: reading the watchlist signature failed")
            watchlist_sig = None
        service = get_watchlist_service()
        watchlist_version = service.version if service is not None else ""
        return _TickInputs(status=status, sig=sig, version=version,
                           config=config, inputs_read=inputs_read,
                           watchlist_sig=watchlist_sig,
                           watchlist_version=watchlist_version,
                           derived=matching_inputs())

    def _observe_run(self, inputs: _TickInputs,
                     pending: List[Tuple[str, dict]]):
        """Step 1b: the run state derived from the status; (run, run_key)."""
        run = self._run
        run_key = self._run_key
        try:
            key = (inputs.sig, inputs.version)
            if run is None or key != run_key:
                run = resolve_run_state(inputs.config, inputs.status)
                run_key = key
        except Exception:
            logger.exception("State hub: resolving the run state failed")
            if run is None:
                run = resolve_run_state(None, inputs.status)
        if (inputs.sig is not None and inputs.sig != self._status_sig) or (
                self._run is not None and run != self._run):
            pending.append(("run.status",
                            {"status": inputs.status, "run": asdict(run)}))
        return run, run_key

    def _observe_results(self, status: Dict[str, Any],
                         pending: List[Tuple[str, dict]]) -> _TickResults:
        """Step 2: the results directory and its fingerprint."""
        results_dir = self._results_dir
        fingerprint = self._fingerprint
        dir_exists = self._dir_exists
        dir_seen = self._dir_seen
        epoch = self._epoch
        changed_at, settling = self._data_changed_at, False
        try:
            new_dir = self._config_service.results_dir(status) or ""
            new_fp = check_data_freshness(new_dir) if new_dir else ""
            settling = bool(new_dir) and walk_snapshot.settling(new_dir)
            new_exists = bool(new_dir) and os.path.isdir(new_dir)
            # dir_seen is sticky for one directory; a new directory starts over.
            seen_before = dir_seen if new_dir == results_dir else False
            dir_seen = seen_before or new_exists
            dir_exists = new_exists
            if (new_dir, new_fp) != (results_dir, fingerprint):
                epoch += 1
                changed_at = walk_snapshot.newest(new_dir)
                pending.append(("results.changed",
                                {"epoch": epoch, "results_dir": new_dir}))
            results_dir, fingerprint = new_dir, new_fp
        except Exception:
            logger.exception("State hub: fingerprinting the results failed")
        return _TickResults(results_dir=results_dir, fingerprint=fingerprint,
                            dir_exists=dir_exists, dir_seen=dir_seen,
                            epoch=epoch, data_changed_at=changed_at,
                            settling=settling)

    def _observe_throughput(self, inputs: _TickInputs, results: _TickResults,
                            total_reads: Optional[int], run: RunStateView,
                            pending: List[Tuple[str, dict]]):
        """Step 3b: advance the throughput buffer; (view, published key).

        Arithmetic on the status and the verdict's count of sequences
        analysed: no file is read and nothing is parsed. A failure keeps
        the previous view. Runs after the verdict step, whose total it
        uses. A change of the tile's state or rate texts (not the growing
        age of a stall) publishes run.status, which has no event type of
        its own, so a client that refetches on events learns of a stall
        that appears by time alone, with the status unchanged; a run.status
        already pending covers it.
        """
        try:
            self._throughput_buffer.advance(
                inputs.status, self._wall_clock(), results.results_dir or "",
                total_reads=total_reads)
            view = self._throughput_buffer.view()
        except Exception:
            logger.exception("State hub: advancing the throughput failed")
            return self._throughput, self._throughput_key
        # The stalled text carries a growing age; the age alone is not news.
        key = (view.state, view.reads_text, view.files_text)
        if (self._throughput_key is not None and key != self._throughput_key
                and not any(t == "run.status" for t, _ in pending)):
            pending.append(("run.status", {
                "status": inputs.status,
                "run": asdict(run)}))
        return view, key

    def _observe_config(self, inputs: _TickInputs, results: _TickResults,
                        pending: List[Tuple[str, dict]]
                        ) -> Tuple[Any, ...]:
        """Step 2b: config.changed when the configuration or watchlist moved.

        Compares the configuration version, the watchlist signature, the
        watchlist service's version and the matching inputs (plan 4e, B-I1)
        that step 1a read; it reads nothing itself. The version covers what
        the signature (active entries only) does not: an edit of a switched-off entry, a verification result, a
        deleted list (plan 4d, decision 9). Published on the first tick, as
        the other change events are, and after results.changed, so that a
        tick publishes the change of an input before the views derived from
        it (samples.changed, verdict.changed). A failed signature read is
        not a change: the held signature stands, so a read that fails on
        some ticks does not publish the event on each of them; the same for
        the matching inputs. The data is ``{epoch, version, watchlist_version}``: the configuration's version
        (plan 4b) and the watchlist service's (plan 4d); clients read no
        payload.
        """
        held = self._config_key
        watchlist_sig = inputs.watchlist_sig
        if watchlist_sig is None and held is not None:
            watchlist_sig = held[1]
        derived = inputs.derived if held is None else (inputs.derived or held[3])
        key = (inputs.version, watchlist_sig, inputs.watchlist_version, derived)
        if key != held:
            pending.append(("config.changed", {
                "epoch": results.epoch, "version": inputs.version,
                "watchlist_version": inputs.watchlist_version}))
        return key

    def _observe_samples(self, inputs: _TickInputs, results: _TickResults,
                         unreadable: Dict[str, int],
                         pending: List[Tuple[str, dict]]):
        """Step 4: the sample list; (samples, samples_key, samples_dir).

        Rebuilt when the epoch or the configuration moved (a declared
        negative control changes the list without touching the tree), or
        when the verdict's count of unreadable reports per sample did. A
        failed build leaves samples_key behind, so the next tick tries
        again. samples.changed is published when the list differs AND on
        every switch of results directory, even when the sample names are
        equal: a list from another directory describes other data, and a
        client showing per-sample results must refetch them.
        """
        samples = self._samples
        samples_key = self._samples_key
        samples_dir = self._samples_dir
        new_samples_key = (results.epoch, inputs.version,
                           tuple(sorted(unreadable.items())))
        if new_samples_key != samples_key:
            try:
                built = [SampleView(**asdict(info)) for info in
                         build_sample_views(results.results_dir, inputs.config,
                                            unreadable)]
                samples_key = new_samples_key
                if built != samples or results.results_dir != samples_dir:
                    samples = built
                    samples_dir = results.results_dir
                    pending.append(("samples.changed", {
                        "epoch": results.epoch,
                        "samples": [s.model_dump() for s in samples],
                    }))
            except Exception:
                logger.exception("State hub: building the sample list failed")
        return samples, samples_key, samples_dir

    def _observe_verdict(self, inputs: _TickInputs, results: _TickResults,
                         pending: List[Tuple[str, dict]]):
        """Step 3: the verdict and the alert panel.

        Returns (verdict, verdict_key, unreadable_by_sample, alerts,
        total_reads).
        Recomputed when one of the verdict's inputs changed. The existence
        of the directory is part of the key because an empty directory and
        a missing one share a fingerprint. The third value is the count of
        unreadable reports per sample from the verdict's own load. The
        panel is built from the same computation's hits, so it needs no
        load of its own; verdict.changed is published when the verdict
        view or the panel differs from the held one.
        """
        verdict = self._verdict
        verdict_key = self._verdict_key
        unreadable = self._unreadable_by_sample
        alerts = self._alerts
        total = self._verdict_total_reads
        # An unread signature keys as "" (no real signature is empty).
        key = (results.results_dir, results.fingerprint, results.dir_exists,
               results.dir_seen, inputs.sig, inputs.watchlist_sig or "",
               inputs.version, inputs.derived)
        if key == verdict_key:
            return verdict, verdict_key, unreadable, alerts, total
        try:
            result = server_verdict(
                inputs.config, inputs.status, dir_seen=results.dir_seen)
            view = VerdictView.from_result(result)
            unreadable = dict(result.unreadable_by_sample)
            total = result.total_reads
            if view.state == "RESULTS_UNREADABLE":
                # A loader failure returned by gather_verdict leaves no
                # hits, and an empty panel would read as "measured, no
                # alerts"; it states the verdict's failure instead, which
                # _log_unreadable logs, so the panel adds no log line.
                panel = replace(EMPTY_ALERT_PANEL, error=view.subtitle)
            else:
                panel = self._build_alerts(result, inputs.config)
            # gather_verdict returns a loader failure as RESULTS
            # UNREADABLE rather than raising; like a raised failure, like
            # a verdict built on an unread input and like a panel that
            # could not be built in full, it is not recorded, so the next
            # tick recomputes it.
            if (inputs.inputs_read and view.state != "RESULTS_UNREADABLE"
                    and panel.error is None):
                verdict_key = key
            else:
                verdict_key = None
        except Exception as exc:
            # The key is not recorded, so the next tick retries: a
            # transient failure must not hold RESULTS UNREADABLE until
            # the tree next changes.
            verdict_key = None
            unreadable = {}
            total = None
            view = VerdictView.from_result(VerdictResult(
                descriptor=results_unreadable_descriptor(_error_detail(exc)),
                main_dir=results.results_dir or "",
            ))
            # As for a returned RESULTS UNREADABLE above.
            panel = replace(EMPTY_ALERT_PANEL, error=view.subtitle)
            self._log_unreadable(view, exc)
        else:
            self._log_unreadable(view)
        if view != verdict or panel != alerts:
            verdict = view
            alerts = panel
            pending.append(("verdict.changed", {
                "epoch": results.epoch, "verdict": view.model_dump()}))
        return verdict, verdict_key, unreadable, alerts, total

    def _observe_readiness(self, pending: List[Tuple[str, dict]]
                           ) -> ReadinessSnapshot:
        """Step 5: the readiness service's latest result; never a check.

        readiness.changed (data ``{}``) is published when ``checked``, the
        state apart from ``computed_at``, or the fingerprint of the inputs
        it describes differs from the held one; a client refetches
        ``/run/readiness`` and ``/run/status``, whose run controls open
        Start only for a result that describes the configuration being
        launched (an equal result for another configuration changes them).
        """
        held = self._readiness
        if self._readiness_service is None:
            return held
        try:
            latest = self._readiness_service.latest()
        except Exception:
            logger.exception("State hub: reading readiness failed")
            return held
        if (latest.checked != held.checked
                or latest.fingerprint != held.fingerprint
                or not readiness_unchanged(held.state, latest.state)):
            pending.append(("readiness.changed", {}))
        return latest

    def _build_alerts(self, result: VerdictResult,
                      config: Dict[str, Any]) -> AlertPanel:
        """The alert panel from the hits ``result`` decided on.

        Never raises: a failure is returned as the panel's ``error``. The
        error is logged here once per distinct message, and the recovery
        once, because a panel with an error is built again on every tick
        until it succeeds; ``gather_alert_panel`` logs each attempt at
        DEBUG.
        """
        try:
            panel = gather_alert_panel(result, config,
                                       error_log_level=logging.DEBUG)
        except Exception as exc:
            logger.debug("State hub: alert panel failed", exc_info=True)
            panel = failed_alert_panel(
                result.dangerous,
                f"Alert panel could not be built: {_error_detail(exc)}")
        if panel.error != self._logged_panel_error:
            if panel.error is None:
                logger.info("State hub: alert panel recovered")
            else:
                logger.warning("State hub: alert panel: %s", panel.error)
            self._logged_panel_error = panel.error
        return panel

    def _log_unreadable(self, view: VerdictView,
                        exc: Optional[BaseException] = None) -> None:
        """Log RESULTS UNREADABLE once per message, and the recovery once.

        The verdict is recomputed every tick while it is unreadable, so a
        log per computation repeated the same error on every tick of a run.
        A raised failure is logged with its traceback; one returned by
        gather_verdict carries its message in the subtitle (the traceback
        is at DEBUG in the viewmodel's logger).
        """
        message = view.subtitle if view.state == "RESULTS_UNREADABLE" else None
        if message == self._logged_unreadable:
            if exc is not None:
                logger.debug("State hub: verdict still failing: %s",
                             _error_detail(exc))
            return
        if message is None:
            logger.info("State hub: results readable again; verdict "
                        "recovered (%s)", view.state)
        else:
            logger.error("State hub: verdict is RESULTS UNREADABLE: %s",
                         message, exc_info=exc)
        self._logged_unreadable = message

    # ------------------------------------------------------------------
    # Publishing and subscriptions
    # ------------------------------------------------------------------

    def _publish(self, events: List[Event]) -> None:
        if not events:
            return
        with self._lock:
            subscriptions = list(self._subscriptions)
        for sub in subscriptions:
            for event in events:
                try:
                    sub.loop.call_soon_threadsafe(sub._deliver, event)
                except RuntimeError:
                    # The subscriber's loop is closed; nobody will read it.
                    self.unsubscribe(sub)
                    break

    def publish_job_event(self, type: str, job_id: str) -> Event:
        """Publish ``job.progress`` or ``job.done`` for ``job_id`` to all.

        The job publish path, called from a job's thread (``JobManager``),
        never from the tick. The data names the job; clients read no payload.
        """
        if type not in JOB_EVENT_TYPES:
            raise ValueError(f"{type!r} is not a job event type")
        return self._publish_outside_tick(type, {"job_id": job_id})

    def publish_acknowledged(self) -> Event:
        """Publish ``alerts.acknowledged`` to all (``api/acknowledgements.py``;
        never from the tick)."""
        return self._publish_outside_tick(ACKNOWLEDGED_EVENT, {})

    def _publish_outside_tick(self, type: str, data: dict) -> Event:
        """Stamp and publish an event made by another thread than the tick's.

        Both happen under the tick lock, as a tick's events do, so this waits
        for a tick in progress and every subscriber receives events in the
        order of their ids.
        """
        with self._tick_lock:
            event = self.make_event(type, data)
            self._publish([event])
        return event

    def make_event(self, type: str, data: dict) -> Event:
        """An event stamped with the next id, not published.

        For events made for one client rather than published to all
        (``hello`` and ``heartbeat``, which a stream creates for its own
        client, and the ``resync`` a subscription receives after its queue
        overflowed), so their ids interleave with published ones.
        """
        with self._lock:
            event = Event(id=self._next_id, type=type, data=data)
            self._next_id += 1
        return event

    def _resync_event(self) -> Event:
        """A resync event with the next id; called on a subscriber's loop."""
        return self.make_event("resync", {})

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> Subscription:
        sub = Subscription(loop, self.QUEUE_MAX, self._resync_event)
        with self._lock:
            self._subscriptions.add(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            self._subscriptions.discard(sub)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscriptions)

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    def snapshot(self) -> HubSnapshot:
        """The held state; runs one tick first if none has run."""
        with self._lock:
            ticked = self._last_tick_at is not None
        if not ticked:
            # Re-check under the tick lock so that threads arriving together
            # run one first tick between them.
            with self._tick_lock:
                if self._last_tick_at is None:
                    self._publish(self._tick_serialised())
        with self._lock:
            return HubSnapshot(
                epoch=self._epoch,
                results_dir=self._results_dir or "",
                dir_seen=self._dir_seen,
                status=dict(self._status),
                run=self._run,
                verdict=self._verdict,
                verdict_total_reads=self._verdict_total_reads,
                samples=list(self._samples or []),
                alerts=self._alerts,
                readiness=self._readiness,
                data_changed_at=self._data_changed_at,
                throughput=self._throughput,
            )

    def last_tick_age(self) -> float:
        """Seconds since the last tick, or since construction if none has run."""
        with self._lock:
            since = self._last_tick_at
        if since is None:
            since = self._created_at
        return max(0.0, self._clock() - since)

    # ------------------------------------------------------------------
    # Thread
    # ------------------------------------------------------------------

    def wake(self) -> None:
        """Make the run loop tick now instead of at the end of its interval.

        Called when a backend start or stop begins and ends and when the
        configuration changes, so the API does not lag them by
        up to the idle interval. Not to be called from a signal handler:
        ``threading.Event.set`` takes a lock.
        """
        self._wake_event.set()

    def start(self) -> None:
        """Tick on a daemon thread until stop() is called."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="nanometa-state-hub", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=self.IDLE_TICK_S)
        self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            started = _now()
            try:
                self.tick()
            except Exception:
                logger.exception("State hub: tick failed")
            cost = _now() - started
            with self._lock:
                running = bool(self._status.get("running"))
                settling = self._settling
            interval = self.next_interval(running, cost, settling)
            # A wake during the tick above leaves the event set, so the
            # next tick follows at once and observes what caused it.
            self._wake_event.wait(interval)
            self._wake_event.clear()
