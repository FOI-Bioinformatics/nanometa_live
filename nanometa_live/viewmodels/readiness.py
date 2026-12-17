"""Readiness: one main-process service holds the latest checklist result.

``ReadinessChecker`` shells out to ``docker info`` (5 s), ``nextflow
-version`` (10 s) and other probes, up to 15-20 s on a cold run. The
periodic recompute runs in one daemon thread of the app process (round 3:
a DiskcacheManager worker per tick leaked parent-side pipe fds). That thread,
its inputs and its result used to be module globals of
``app/callbacks/readiness.py``; they are held here so that Dash and the HTTP
API read the same result:

- Dash's gate callback and the API session ``submit`` their configuration,
  which wakes the thread when the probe window for those inputs has lapsed;
- Dash's publisher and the state hub read ``latest()``;
- the "Check Everything" button still runs in a background worker, a
  separate OS process with its own empty instance of this service, and its
  result is ``adopt``-ed here by a main-process callback.

This module holds plain functions and a class and imports neither pydantic
nor fastapi, so it works on the Werkzeug server with no API.
"""

import copy
from collections import OrderedDict
import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Literal, Mapping, Optional

from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot

logger = logging.getLogger(__name__)

# Probe window: inputs whose fingerprint was checked less than this many
# seconds ago are not checked again, unless a check is forced or the genome
# set changed. The thread also wakes on its own once per window.
READINESS_TTL_S = 60.0


def serialize_report(report) -> Dict[str, Any]:
    """Serialize a ReadinessReport into the readiness-state Store schema.

    The schema is a superset of the legacy ``{ready, checks}`` shape so
    existing consumers (e.g. the Start button gate in status.py) keep working
    while the renderers gain ``summary`` and per-check ``severity``/``message``.
    """
    return {
        "ready": report.ready,
        "summary": report.summary(),
        "checks": [
            {
                "name": c.name,
                "passed": c.passed,
                "severity": c.severity.value,
                "message": c.message,
            }
            for c in report.checks
        ],
        "computed_at": time.time(),
        "error": None,
    }


def empty_readiness_state(message: str) -> Dict[str, Any]:
    """Readiness-state value when there is no config or the check errored."""
    return {
        "ready": False,
        "summary": {"total": 0, "passed": 0, "failed": 0,
                    "critical_failures": 0, "warnings": 0},
        "checks": [],
        "computed_at": time.time(),
        "error": message,
    }


def _not_checked_state() -> Dict[str, Any]:
    """The state before any check has run: nothing computed, no error."""
    return {
        "ready": False,
        "summary": {"total": 0, "passed": 0, "failed": 0,
                    "critical_failures": 0, "warnings": 0},
        "checks": [],
        "computed_at": None,
        "error": None,
    }


def probe_window_is_fresh(stamp: Optional[Dict[str, Any]],
                          fingerprint: str,
                          now: float,
                          ttl_s: float = READINESS_TTL_S) -> bool:
    """True when the last probe run covers *fingerprint* and is within the TTL.

    ``stamp`` is ``{fingerprint, ts}`` of a probe run: the service's held
    result (``ReadinessService.submit``), or, in the "Check Everything"
    worker, the ``readiness-probe-stamp`` Store value. That Store is written
    on every recompute and every publication (unlike ``readiness-state``,
    which is deliberately left alone when the result is unchanged so the
    checklist does not re-open under the operator), so an unchanged result
    still refreshes the window; folding the timestamp into readiness-state
    would have made the window unrenewable, and the probes would resume
    every tick after the first expiry.
    """
    if not isinstance(stamp, dict):
        return False
    if stamp.get("fingerprint") != fingerprint:
        return False
    try:
        ts = float(stamp.get("ts") or 0.0)
    except (TypeError, ValueError):
        return False
    return (now - ts) < ttl_s


def readiness_fingerprint(
    config: Optional[Dict[str, Any]],
    watchlist_entries: Optional[list] = None,
) -> str:
    """Hash only the inputs the readiness checks actually read.

    Includes the enabled-watchlist signature so toggling pathogens in the
    Watchlist & Preparation tab recomputes the watchlist checks instead of
    being skipped by the TTL/dedup short-circuit.
    """
    if not config:
        return "no-config"
    relevant = {
        k: config.get(k) for k in (
            "kraken_db", "main_dir", "results_output_directory",
            # The run's folder is resolved from these (readiness_checker
            # ._run_folder), so a changed override is a new configuration.
            "results_dir_override", "analysis_name", "project_dir",
            "nanopore_output_directory", "pipeline_source", "pipeline_profile",
            "pipeline_cache_dir", "blast_validation", "network_check_enabled",
            "offline_mode",
        )
    }
    relevant["_watchlist"] = sorted(
        e.get("taxid") for e in (watchlist_entries or [])
        if e.get("enabled", True) and e.get("taxid")
    )
    return hashlib.md5(json.dumps(relevant, sort_keys=True).encode()).hexdigest()


_SUMMARY_KEYS = ("total", "passed", "failed", "critical_failures", "warnings")


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def store_schema_problem(state) -> Optional[str]:
    """Why ``state`` lacks the readiness-state Store schema, or None.

    The schema is what ``serialize_report`` and ``empty_readiness_state``
    write: ``ready`` a bool, ``summary`` a dict of int counts, ``checks`` a
    list of dicts each with a str ``name``, a bool ``passed``, a
    ``severity`` among ``Severity``'s values and a str ``message``,
    ``computed_at`` a number and ``error`` None or a str. A state adopted
    from a browser Store is checked against it, so a malformed one cannot
    reach a client of the API.
    """
    from nanometa_live.core.workflow.readiness_checker import Severity
    if not isinstance(state, Mapping):
        return "not a mapping"
    if not isinstance(state.get("ready"), bool):
        return "ready is not a bool"
    summary = state.get("summary")
    if not isinstance(summary, Mapping) or not all(
            _is_int(summary.get(k)) for k in _SUMMARY_KEYS):
        return "summary does not hold the five int counts"
    computed_at = state.get("computed_at")
    if not isinstance(computed_at, (int, float)) or isinstance(computed_at, bool):
        return "computed_at is not a number"
    error = state.get("error")
    if error is not None and not isinstance(error, str):
        return "error is neither None nor a str"
    checks = state.get("checks")
    if not isinstance(checks, list):
        return "checks is not a list"
    severities = {s.value for s in Severity}
    for c in checks:
        if not isinstance(c, Mapping):
            return "a check is not a mapping"
        if not (isinstance(c.get("name"), str)
                and isinstance(c.get("passed"), bool)
                and c.get("severity") in severities
                and isinstance(c.get("message"), str)):
            return f"check {c.get('name')!r} lacks the check schema"
    return None


def readiness_unchanged(prev: Optional[Dict[str, Any]],
                        new: Dict[str, Any]) -> bool:
    """True when two readiness states are equivalent ignoring ``computed_at``.

    Used to skip rewriting the Store (and thus re-firing the renderers, which
    would re-open the checklist every interval tick) when nothing meaningful
    changed.
    """
    if not prev:
        return False
    return (
        prev.get("ready") == new.get("ready")
        and prev.get("error") == new.get("error")
        and prev.get("summary") == new.get("summary")
        and prev.get("checks") == new.get("checks")
    )


#: What the readiness badge says, as a word a client colours and picks an
#: icon for. "checking" covers a state that was never computed.
ReadinessLevel = Literal["ready", "blocking", "warning", "unknown",
                         "unconfigured", "checking"]

#: The error ``empty_readiness_state`` carries when there is no configuration.
NO_CONFIGURATION = "No configuration loaded"


@dataclass(frozen=True)
class ReadinessBadge:
    """The readiness badge: its label, its level and an optional note."""
    label: str
    level: ReadinessLevel
    note: Optional[str] = None


def readiness_badge(state: Optional[Mapping[str, Any]]) -> ReadinessBadge:
    """The badge for a readiness-state Store value; the one place it is decided.

    A failed state names what is wrong ("2 blocking", "1 warning") rather
    than a passed/total count: "17/25 checks" in red was read as seventeen
    (or eight) failures when most of the rest were warnings. With no checks
    the badge says why: the check errored, there is no configuration, or no
    check has run yet (also the state of a service that computed nothing).
    """
    state = state or {}
    error = state.get("error")
    if not (state.get("checks") or []):
        if error and error != NO_CONFIGURATION:
            return ReadinessBadge("Unknown", "unknown", f"Error: {error}")
        if error == NO_CONFIGURATION:
            return ReadinessBadge("Not configured", "unconfigured",
                                  "Load a configuration to see readiness checks.")
        return ReadinessBadge("Checking...", "checking", "Running readiness checks...")
    if state.get("ready", False):
        return ReadinessBadge("Ready", "ready")
    summary = state.get("summary") or {}
    n_crit = summary.get("critical_failures", 0)
    if n_crit:
        return ReadinessBadge(f"{n_crit} blocking", "blocking")
    n_warn = summary.get("warnings", 0)
    return ReadinessBadge(f"{n_warn} warning{'s' if n_warn != 1 else ''}", "warning")


#: How many inputs' first-submit dates the service keeps.
SUBMITS_KEPT = 16

@dataclass(frozen=True)
class ReadinessSnapshot:
    """The service's latest result."""
    state: Dict[str, Any]     # the readiness-state Store schema
    ts: float                 # 0.0 when never computed
    fingerprint: str
    checked: bool


def not_checked_snapshot() -> ReadinessSnapshot:
    """The snapshot of a service that has computed nothing."""
    return ReadinessSnapshot(state=_not_checked_state(), ts=0.0,
                             fingerprint="", checked=False)


def _default_checker():
    # Imported at call time: the checker module is heavy, and a test that
    # patches ReadinessChecker reaches the thread as it did before the move.
    from nanometa_live.core.workflow.readiness_checker import ReadinessChecker
    return ReadinessChecker()


class ReadinessService:
    """The readiness probe thread, its inputs and its latest result."""

    #: Called, outside the lock, when the held result changes (by
    #: ``checked``, by the state apart from ``computed_at``, or by the
    #: fingerprint of the inputs it describes, which the run controls
    #: compare with the configuration being launched). The server
    #: composition sets it to ``StateHub.wake``.
    on_change: Optional[Callable[[], None]] = None

    def __init__(self, *, ttl_s: float = READINESS_TTL_S,
                 checker_factory=None, clock=time.time):
        self._ttl_s = ttl_s
        self._checker_factory = checker_factory or _default_checker
        self._clock = clock
        # Guards the inputs and the result below. Never held while a check
        # runs or a hook is called.
        self._lock = threading.Lock()
        self._wakeup = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._input: Dict[str, Any] = {}
        self._first_submitted: "OrderedDict[str, float]" = OrderedDict()
        self._snapshot = not_checked_snapshot()

    # ------------------------------------------------------------------
    # Thread
    # ------------------------------------------------------------------

    def ensure_started(self) -> None:
        """Start the daemon probe thread once; later calls do nothing."""
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(
                target=self._run, daemon=True, name="readiness-probes")
            self._thread.start()

    def _run(self) -> None:
        while True:
            self._wakeup.wait(timeout=self._ttl_s)
            self._wakeup.clear()
            try:
                self._probe_once()
            except Exception:
                logger.exception("Readiness probe thread step failed")

    def _probe_once(self) -> None:
        """Check the latest submitted inputs and hold the result."""
        with self._lock:
            config = self._input.get("config")
            entries = self._input.get("watchlist_entries")
            genome = self._input.get("genome_changed", False)
            self._input["genome_changed"] = False
        if not config:
            return
        try:
            report = self._checker_factory().check_readiness(
                config, watchlist_entries=entries, reload_genomes=genome)
            new = serialize_report(report)
        except Exception as e:
            logging.error(f"Readiness probe thread failed: {e}")
            new = empty_readiness_state(str(e))
        self._hold(new, readiness_fingerprint(config, entries))

    # ------------------------------------------------------------------
    # Inputs and results
    # ------------------------------------------------------------------

    def submit(self, config, watchlist_entries=None, *,
               genome_changed: bool = False, force: bool = False) -> None:
        """Hand the thread the latest inputs; wake it when a check is due.

        ``watchlist_entries`` None means "read the live watchlist":
        ``watchlist_entries_snapshot(config)`` resolves it here, in the
        caller's (main) process. A check is due when the probe window for
        these inputs has lapsed, the genome set changed, or ``force``.
        """
        if watchlist_entries is None:
            try:
                watchlist_entries = watchlist_entries_snapshot(config)
            except Exception:
                logger.exception("Readiness: reading the watchlist failed")
        fingerprint = readiness_fingerprint(config, watchlist_entries)
        with self._lock:
            # Each inputs' first submit is kept (a few, most recent last):
            # the gate resubmits on every tick, and two tabs on different
            # configurations submit in turn (submitted_age).
            if fingerprint not in self._first_submitted:
                self._first_submitted[fingerprint] = self._clock()
                while len(self._first_submitted) > SUBMITS_KEPT:
                    self._first_submitted.popitem(last=False)
            else:
                self._first_submitted.move_to_end(fingerprint)
            self._input["config"] = config
            self._input["watchlist_entries"] = watchlist_entries
            self._input["fingerprint"] = fingerprint
            if genome_changed:
                self._input["genome_changed"] = True
            held = self._snapshot
            fresh = held.checked and probe_window_is_fresh(
                {"fingerprint": held.fingerprint, "ts": held.ts},
                fingerprint, self._clock(), self._ttl_s)
        if genome_changed or force or not fresh:
            self._wakeup.set()

    def adopt(self, state: Mapping[str, Any], fingerprint: str) -> bool:
        """Hold a state computed elsewhere for the inputs ``fingerprint`` names.

        Used for the "Check Everything" worker's result, with the fingerprint
        of the inputs that worker checked. Refused (False returned) when the
        state lacks the Store schema (``store_schema_problem``; one DEBUG
        line), when it is not newer than the held state, and when it was
        computed for other inputs than the current ones while the held
        result is for the current ones: the operator changed the
        configuration after asking for the check, and the later result
        describes the earlier configuration. Taken for other inputs, it
        does not stand for the current ones: their window is not renewed
        and the thread is woken to check them.
        """
        problem = store_schema_problem(state)
        if problem is not None:
            logger.debug("Readiness: refused an adopted state: %s", problem)
            return False
        return self._hold(copy.deepcopy(dict(state)), fingerprint,
                          not_before=float(state["computed_at"]))

    def _hold(self, new: Dict[str, Any], fingerprint: str, *,
              not_before: Optional[float] = None) -> bool:
        """Store ``new`` as the latest result; call on_change if it differs.

        ``not_before`` (an adopted state's ``computed_at``) applies the
        rules of ``adopt`` under the lock, so an adopt that races the thread
        cannot replace a newer result or one for the current inputs.
        """
        wake = False
        with self._lock:
            held = self._snapshot
            if not_before is not None:
                held_at = held.state.get("computed_at")
                if held_at is not None and not_before <= float(held_at):
                    return False
                current = self._input.get("fingerprint")
                if current is not None and fingerprint != current:
                    if held.checked and held.fingerprint == current:
                        return False
                    wake = bool(self._input.get("config"))
            changed = (not held.checked
                       or held.fingerprint != fingerprint
                       or not readiness_unchanged(held.state, new))
            self._snapshot = ReadinessSnapshot(
                state=new, ts=self._clock(), fingerprint=fingerprint,
                checked=True)
        if wake:
            self._wakeup.set()
        hook = self.on_change
        if changed and hook is not None:
            try:
                hook()
            except Exception:
                logger.exception("Readiness change hook failed")
        return True

    def current_input(self) -> Optional[str]:
        """The fingerprint of the inputs last submitted; None before any."""
        with self._lock:
            return self._input.get("fingerprint")

    def submitted_age(self, fingerprint: str) -> Optional[float]:
        """Seconds since the inputs ``fingerprint`` names were first
        submitted (a resubmit keeps the date, also after other inputs came
        in between); None when they were never submitted, or are older than
        the last ``SUBMITS_KEPT`` inputs."""
        with self._lock:
            first = self._first_submitted.get(fingerprint)
            return None if first is None else self._clock() - first

    def latest(self) -> ReadinessSnapshot:
        """The latest result; ``checked`` is False when none was computed."""
        with self._lock:
            held = self._snapshot
        return ReadinessSnapshot(state=copy.deepcopy(held.state), ts=held.ts,
                                 fingerprint=held.fingerprint,
                                 checked=held.checked)


_service: Optional[ReadinessService] = None
_service_lock = threading.Lock()


def get_readiness_service() -> ReadinessService:
    """The process's readiness service, created on first use.

    In a DiskcacheManager worker process this is that process's own, empty
    instance: only main-process callbacks may use it.
    """
    global _service
    with _service_lock:
        if _service is None:
            _service = ReadinessService()
        return _service


def watchlist_change_hook(readiness: ReadinessService, config_service,
                          wake: Optional[Callable[[], None]] = None
                          ) -> Callable[[], None]:
    """The watchlist service's ``on_change`` on both servers (plan 4d,
    ruling F).

    The readiness fingerprint includes the switched-on watchlist, so after a
    watchlist change the held result describes the previous watchlist and
    Start reads "readiness for another configuration" until the inputs are
    submitted again. The hook wakes the hub (``wake``; the Werkzeug server
    has none) and submits the configuration service's effective
    configuration, whose watchlist ``submit`` reads from the live manager.
    One submit per change; the watchlist service calls it outside its locks.
    """
    def hook() -> None:
        if wake is not None:
            wake()
        readiness.submit(config_service.effective_config())

    return hook
