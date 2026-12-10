"""Start and stop transitions of the backend, and their outcomes by id.

``start()`` and ``stop()`` block for tens of seconds (preflight probes,
``process.wait``), so the interfaces run them in a daemon thread of this
process -- the subprocess handles live here, so a DiskcacheManager worker
process cannot own them (round-2 audit, 2026-08-22). One transition runs
at a time.

Each transition has an integer id, and its outcome is kept under that id
for the last ``OUTCOMES_KEPT`` transitions, readable by anyone any number
of times (``transition_outcome``). Dash's terminal toast still takes the
finished outcome once per process (``consume_transition_result``); before
plan 4a that was the only record, so an API that launched a run could not
read how the launch ended once a Dash tab had taken it.

A start may archive the existing results first (``archive_outdir``). The
archive runs inside the start transition, under the same one-at-a-time
guard, so a second start during the archive is refused and two decisions
in flight cannot each archive (Correction R7). The Dash collision dialog
archived in its request thread before it launched.
"""

import logging
import os
import threading
import time
try:
    import fcntl
except ImportError:
    fcntl = None  # Windows: file locking not available
from collections import OrderedDict
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.validation_lock import (
    running_sentence, running_validation)

OUTCOMES_KEPT = 50

#: Dash's terminal toast announces an outcome that ended at most this long
#: ago: two idle poll intervals (``idle_update_interval_seconds``, 60 s). A
#: start from /v2 with no Dash tab open was otherwise announced in a tab
#: opened hours later, which then switched to the Dashboard and merged the
#: backend's configuration into its own (final fix wave of plan 4a, S-M3).
ANNOUNCE_WINDOW_S = 120.0

# Correction R5: start(resume=True) falls back to a fresh run when no
# earlier work directory exists; the outcome states it.
RESUME_FELL_BACK = (
    "No earlier work directory was found, so the run started fresh.")


class TransitionOutcomes:
    """The outcome of each transition by id, for the last ``keep`` ids."""

    def __init__(self, keep: int = OUTCOMES_KEPT):
        self._keep = keep
        self._lock = threading.Lock()
        self._next_id = 0
        self._records: "OrderedDict[int, Dict[str, Any]]" = OrderedDict()

    def begin(self, kind: str) -> int:
        """Record a transition that has begun; returns its id."""
        with self._lock:
            self._next_id += 1
            tid = self._next_id
            self._records[tid] = {"kind": kind, "done": False,
                                  "success": None, "message": None}
            while len(self._records) > self._keep:
                self._records.popitem(last=False)
            return tid

    def finish(self, tid: int, success: bool, message: str,
               exception: Optional[str] = None) -> None:
        """Record how transition ``tid`` ended (ignored once evicted).

        ``exception``: the type name of an exception the transition raised;
        recorded under ``"exception"`` only then, because ``message`` is
        then the exception's text, which an API response must not carry.
        """
        with self._lock:
            record = self._records.get(tid)
            if record is not None:
                record.update(done=True, success=bool(success),
                              message=message)
                if exception is not None:
                    record["exception"] = exception

    def note(self, tid: int, key: str, value: Any) -> None:
        """Record ``key`` on transition ``tid`` (ignored once evicted)."""
        with self._lock:
            record = self._records.get(tid)
            if record is not None:
                record[key] = value

    def get(self, tid: int) -> Optional[Dict[str, Any]]:
        """A copy of transition ``tid``'s outcome, or None when unknown."""
        with self._lock:
            record = self._records.get(tid)
            return dict(record) if record is not None else None


class BackendTransitions:
    """Start and stop in a daemon thread, for :class:`BackendManager`.

    The host provides ``start``, ``stop``, ``can_resume``,
    ``archive_existing_results``, ``read_orphan_run``, ``_orphan_message``,
    ``_held_lock_message``, ``status`` and ``config``, and calls
    :meth:`_init_transitions` from its constructor.
    """

    def _init_transitions(self) -> None:
        self._transition_lock = threading.Lock()
        # The current transition; Dash's toast consumes it once finished.
        self._transition: Optional[Dict[str, Any]] = None
        self._outcomes = TransitionOutcomes()
        # Optional callable invoked, outside every lock, when a start/stop
        # transition begins and when it ends. The API server sets it to
        # its state hub's wake(); the backend does not import the hub.
        self.on_transition: Optional[Callable[[], None]] = None

    def _launch_transition(
            self, kind: str,
            fn: Callable[[], Tuple[bool, str]],
            on_accept: Optional[Callable[[int], None]] = None,
    ) -> Tuple[bool, str, Optional[int]]:
        """Run ``fn`` (start or stop) in a daemon thread, one at a time.

        Returns ``(ok, message, transition id)``; the id is None when the
        transition was refused because another one is in progress.
        ``on_accept(transition id)`` runs under the transition lock once the
        transition is accepted, before anything is told of it.
        """
        with self._transition_lock:
            if self._transition is not None and not self._transition.get("done"):
                return False, (
                    f"A {self._transition.get('kind', 'start/stop')} is "
                    f"already in progress."
                ), None
            tid = self._outcomes.begin(kind)
            self._transition = {
                "id": tid, "kind": kind, "done": False,
                "started_at": datetime.now().isoformat(),
            }
            if on_accept is not None:
                on_accept(tid)

        def _run():
            # Every way out of fn() ends the transition: one left open would
            # refuse every later start and stop of the process.
            success, message, exception = False, "", None
            try:
                success, message = fn()
            except BaseException as exc:  # a silent preflight failure is worse
                logging.exception("Async %s failed", kind)
                success, message = False, str(exc)
                exception = type(exc).__name__
            finally:
                with self._transition_lock:
                    self._transition = {
                        "id": tid, "kind": kind, "done": True,
                        "success": bool(success), "message": message,
                        "ended_at": time.monotonic(),
                    }
                    self._outcomes.finish(tid, success, message, exception)
                self._notify_transition()

        self._notify_transition()
        threading.Thread(
            target=_run, name=f"backend-{kind}", daemon=True).start()
        return True, f"{kind.capitalize()} running in the background...", tid

    def _notify_transition(self) -> None:
        """Call ``on_transition``; a failing hook never breaks a start or stop."""
        hook = self.on_transition
        if hook is None:
            return
        try:
            hook()
        except Exception:
            logging.exception("Transition hook failed")

    def _start_transition(self, profile: Optional[str], resume: bool,
                          archive_outdir: Optional[str]) -> Tuple[bool, str]:
        """What a start transition runs: archive if asked, then start.

        Nothing is archived when ``start()`` would refuse for want of a
        configuration or because a run is active, or when another pipeline
        writes the folder (an orphan, or a lock another instance holds):
        moving a live run's folders aside splits its results. The refusals
        of ``setup_project`` and the pipeline launch come after the archive,
        and their message names where the results went.

        Nothing is archived or launched either while an on-demand validation
        runs: the start plan refuses then, and one may have begun between
        the plan and this thread.
        """
        archive_path = None
        startable = bool(self.config) and not self.status.get("running")
        if startable:
            validation = running_validation(
                NanometaPaths.from_config(self.config).data_dir)
            if validation is not None:
                return False, running_sentence(validation)
        if archive_outdir and startable:
            busy = self._folder_in_use(archive_outdir)
            if busy:
                return False, busy
            try:
                archive_path = self.archive_existing_results(archive_outdir)
            except OSError as exc:
                logging.error("Archiving %s failed: %s", archive_outdir, exc)
                return False, f"Archive failed: {type(exc).__name__}"
        fell_back = resume and not self.can_resume()
        success, message = self.start(profile=profile, resume=resume)
        if archive_path:
            message = f"{message}\nPrevious results archived to {archive_path}"
        if success and fell_back:
            message = f"{message} {RESUME_FELL_BACK}"
        return success, message

    def _folder_in_use(self, outdir: str) -> Optional[str]:
        """The refusal ``_acquire_lock`` would give for ``outdir``, or None.

        The lock is probed, not taken: an existing lock file is opened for
        reading (no file is created), a non-blocking exclusive ``flock`` is
        tried and released at once, and the file is not written.
        """
        orphan = self.read_orphan_run(outdir)
        if orphan:
            return self._orphan_message(orphan)
        lock_file = os.path.join(outdir, ".nanometa.lock")
        if fcntl is None or not os.path.exists(lock_file):
            return None
        try:
            with open(lock_file, "r") as probe:
                try:
                    fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return self._held_lock_message(lock_file)
                fcntl.flock(probe.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            # The lock cannot be checked, so the folder is left as it is;
            # _acquire_lock gives the same refusal when it cannot open it.
            return f"Error acquiring lock: {exc}"
        return None

    def start_async(self, profile: Optional[str] = None, resume: bool = False,
                    archive_outdir: Optional[str] = None,
                    config: Optional[Dict[str, Any]] = None,
                    ) -> Tuple[bool, str, Optional[int]]:
        """Non-blocking :meth:`start`; the click path must return instantly.

        With ``archive_outdir`` the existing results there are moved into
        ``_archive_<ts>/`` inside the transition, before the start.

        With ``config``, the configuration to launch is taken under the
        transition lock, and only when this start is accepted and no run is
        active: a start refused because another is in progress, or one
        pressed while a run is active, leaves the configuration of the run
        that holds the backend unchanged. Assigning ``self.config`` before
        calling (Dash's path) replaces it in those cases too. Whether it was
        taken is recorded on the outcome as ``"config_taken"`` (only when
        ``config`` is given).
        """
        def take_config(tid: int) -> None:
            if config is None:
                return
            taken = not self.status.get("running")
            if taken:
                self.config = dict(config)
            self._outcomes.note(tid, "config_taken", taken)

        return self._launch_transition(
            "start",
            lambda: self._start_transition(profile, resume, archive_outdir),
            on_accept=take_config)

    def stop_async(self) -> Tuple[bool, str, Optional[int]]:
        """Non-blocking :meth:`stop` (process.wait can take 30+ s)."""
        return self._launch_transition("stop", self.stop)

    def transition_in_progress(self) -> bool:
        with self._transition_lock:
            return (self._transition is not None
                    and not self._transition.get("done"))

    def transition_kind_in_flight(self) -> Optional[str]:
        """``"start"`` or ``"stop"`` while one is in progress, else None.

        For a request that asks only this: ``get_status()`` answers it too,
        but can list the input folder first.
        """
        with self._transition_lock:
            if self._transition is None or self._transition.get("done"):
                return None
            return self._transition.get("kind")

    def consume_transition_result(self) -> Optional[Dict[str, Any]]:
        """The finished transition's result, exactly once, else None.

        A result that ended more than ``ANNOUNCE_WINDOW_S`` ago is dropped
        unannounced; it stays readable through ``transition_outcome``.
        """
        with self._transition_lock:
            if self._transition is None or not self._transition.get("done"):
                return None
            ended_at = self._transition.get("ended_at")
            if (ended_at is not None
                    and time.monotonic() - ended_at > ANNOUNCE_WINDOW_S):
                self._transition = None
                return None
            result = {
                "kind": self._transition["kind"],
                "success": self._transition["success"],
                "message": self._transition["message"],
            }
            self._transition = None
            return result

    def transition_outcome(self, transition_id: int) -> Optional[Dict[str, Any]]:
        """``{"kind", "done", "success", "message"}`` of a transition by id.

        Readable any number of times; None for an id never issued or one
        older than the last ``OUTCOMES_KEPT`` transitions. ``success`` and
        ``message`` are None while the transition runs. A transition that
        raised also carries ``"exception"``, the exception's type name; its
        ``message`` is then the exception's text. A start given a
        configuration carries ``"config_taken"`` (see ``start_async``).
        """
        return self._outcomes.get(transition_id)
