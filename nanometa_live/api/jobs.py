"""Jobs: long actions of the API process, run on worker threads.

A write route that starts something longer than a request (a start takes
25 to 40 s, a stop up to 30 s) submits a job and answers at once with the
job's record. The job runs on one of a few daemon threads, reports progress
text while it runs and ends with an outcome sentence, which the page reads
from ``GET /api/v1/jobs/{id}`` (ruling 5 of plan 4a).

Each change of a job is announced by an event, ``job.progress`` or
``job.done``, published through the hub's ordered publish path
(``StateHub.publish_job_event``), so job events and the tick's events reach
each client in the order of their ids. As every event is, they are
invalidation signals only: the client refetches the job. Progress events are
throttled to one per job per ``PROGRESS_INTERVAL_S``; the last text of a
burst is announced when the interval closes.

A job's record is kept for ``KEEP_S`` after it ends, and at most
``KEEP_MAX`` records are kept; a queued or running job is never dropped.

A job submitted ``cancellable`` can be cancelled (plan 4c, decision 3): a
queued one never runs, and a running one is told at its next ``report()``,
which raises ``JobCancelled``. Cancelling is cooperative: the job's function
stops there, removes what it wrote and lets the exception through, and the
job ends ``cancelled`` with ``CANCELLED_TEXT``, or with the sentence the
exception carries when the job keeps what it finished before the cancel (a
preparation states what it fetched or imported). A job whose work cannot
call ``report()`` between its items asks ``cancel_requested(job_id)``
instead. A job that is not cancellable refuses a cancel.

This module imports neither Dash nor FastAPI nor pydantic: the routes
serialise ``JobView`` as it is.
"""

import datetime
import itertools
import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, replace
from typing import Callable, Dict, Literal, Optional, Set, Tuple

logger = logging.getLogger(__name__)

JobState = Literal["queued", "running", "done", "failed", "cancelled"]

#: The event types a job publishes; the hub accepts no other type on the
#: job publish path.
JOB_EVENT_TYPES = frozenset({"job.progress", "job.done"})

#: Seconds a job's record is kept after it ends (ruling 5).
KEEP_S = 600.0
#: The most job records kept (ruling 5); ``GET /jobs`` lists at most these.
KEEP_MAX = 50
#: At most one ``job.progress`` event per job in this many seconds.
PROGRESS_INTERVAL_S = 0.25
#: The longest ``shutdown`` waits for a running job it did not cancel, in
#: seconds. The worker threads are daemons, so a job still running after it
#: does not keep the process alive.
SHUTDOWN_WAIT_S = 5.0
#: The longest ``shutdown`` waits for a running cancellable job, which it
#: cancels first, in seconds. A cancelled bundle export or import ends its
#: child process with SIGTERM and, after ``bundle_children.CHILD_GRACE_S``
#: (10 s), SIGKILL; the cancel is seen within ``bundle_children.POLL_S``
#: (0.5 s), and the job then removes its partial archive and its staging
#: folder. Fifteen seconds cover that with about 4.5 s for the removal; a
#: job still running then dies with the process, and a child it started can
#: outlive it.
SHUTDOWN_CANCEL_WAIT_S = 15.0

#: The answer of ``GET /jobs/{id}`` for an id the manager does not hold.
UNKNOWN_JOB = ("This job is not known to the server. A job's outcome is kept "
               "for 10 minutes after it ends, at most 50 jobs are kept, and "
               "a restart of the server forgets every job.")

#: The outcome of a cancelled job. Only a job that removes what it wrote
#: when cancelled may be submitted ``cancellable``.
CANCELLED_TEXT = "Cancelled; nothing was kept."

#: Distinct failure messages remembered for logging once each.
_LOGGED_MAX = 256


@dataclass(frozen=True)
class JobView:
    """One job as the API serves it."""
    id: str
    kind: str
    state: JobState
    progress_text: Optional[str]
    outcome_text: Optional[str]
    #: When the job was submitted (ISO 8601, UTC).
    started_at: str
    #: When the job ended (ISO 8601, UTC), or null while queued or running.
    ended_at: Optional[str]
    #: Whether ``POST /jobs/{id}/cancel`` can cancel the job while it is
    #: queued or running.
    cancellable: bool


#: What a sentence calls a kind whose own name is not words.
_KIND_WORDS = {"on_demand_validation": "on-demand validation"}


def kind_words(kind: str) -> str:
    """``kind`` as a sentence about the job names it."""
    return _KIND_WORDS.get(kind, kind)


def failure_text(kind: str, exc: BaseException) -> str:
    """The outcome of a job that raised: the exception's type only."""
    return type_failure_text(kind, type(exc).__name__)


def type_failure_text(kind: str, type_name: str) -> str:
    """The outcome of a job whose work raised an exception of ``type_name``
    (the type only: its text goes to the log)."""
    return f"The {kind_words(kind)} could not be completed: {type_name}."


class JobFailed(Exception):
    """Raised by a job's function to end the job as failed with ``sentence``
    as its outcome.

    For an outcome the function decided (a start the backend refused), not
    for an unexpected exception: the sentence is shown as it is and nothing
    is logged.
    """

    def __init__(self, sentence: str) -> None:
        super().__init__(sentence)
        self.sentence = sentence


class JobCancelled(Exception):
    """Raised by a cancellable job's ``report()`` once a cancel was
    requested. The job's function lets it through (after removing what it
    wrote), and the job ends ``cancelled`` with ``CANCELLED_TEXT``.

    A job that keeps what it finished before the cancel raises it with a
    ``sentence`` saying what was kept, which becomes the outcome instead.

    An ``Exception``, not a ``BaseException``: a function's own ``except
    Exception`` clean-up sees it.
    """

    def __init__(self, sentence: Optional[str] = None) -> None:
        super().__init__(sentence or "")
        self.sentence = sentence


def not_run_text(kind: str) -> str:
    """The outcome of a job the stopping server did not run."""
    return f"The {kind_words(kind)} did not run: the server is stopping."


@dataclass
class _Job:
    view: JobView
    fn: Optional[Callable[[Callable[[str], None]], Optional[str]]]
    #: Submission order; the list is newest first by it.
    seq: int
    #: ``clock()`` when the job ended, or None.
    ended_at: Optional[float] = None
    #: ``clock()`` of the last progress event, or None.
    last_progress_at: Optional[float] = None
    #: The timer that publishes the trailing progress event, or None.
    trailing: Optional[threading.Timer] = None
    #: Set by ``cancel`` while the job runs; its next ``report()`` raises.
    cancel_requested: bool = False
    #: Why a cancel is refused, once ``refuse_cancel`` made the job no
    #: longer cancellable; None otherwise.
    cancel_refusal: Optional[str] = None
    #: The worker thread running the job, while it runs.
    thread: Optional[threading.Thread] = None


class JobManager:
    """Runs jobs on up to ``workers`` daemon threads and keeps their records.

    ``hub`` is the object job events are published to: anything with
    ``publish_job_event(type, job_id)`` (the ``StateHub``). ``clock`` times
    the throttle and the record lifetime; ``wall_clock`` dates the records.

    Lock rule for a job's function: never call ``report()`` while holding a
    lock the hub tick reads (the backend's status and transition locks, the
    configuration service's, the readiness service's). An event is published under the
    hub's tick lock, so ``report()`` and the end of a job may block for one
    tick; a tick waiting on a lock the job holds would never end, and
    neither would the job.
    """

    def __init__(self, hub, workers: int = 4, keep_s: float = KEEP_S,
                 keep_max: int = KEEP_MAX, *,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time) -> None:
        self._hub = hub
        self._workers = max(1, int(workers))
        self._keep_s = keep_s
        self._keep_max = keep_max
        self._clock = clock
        self._wall_clock = wall_clock
        # Guards the records, the threads and the stopping flag.
        self._lock = threading.Lock()
        # Serialises event publishing, so a job's events are published in
        # the order of its state changes (never a progress after its done).
        # Never held with ``_lock`` taken first.
        self._emit_lock = threading.Lock()
        self._jobs: Dict[str, _Job] = {}
        self._seq = itertools.count()
        self._queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._threads: list = []
        self._thread_numbers = itertools.count(1)
        self._stopping = False
        self._logged: Set[str] = set()

    # ------------------------------------------------------------------
    # Submitting and reading
    # ------------------------------------------------------------------

    def submit(self, kind: str,
               fn: Callable[[Callable[[str], None]], Optional[str]], *,
               cancellable: bool = False) -> JobView:
        """Queue ``fn(report)``; its return value is the outcome sentence.

        ``report(text)`` sets the job's progress text; it may block for one
        hub tick, so never call it while holding a lock the tick reads (see
        the class docstring). After ``shutdown`` the job is recorded as
        failed with ``not_run_text`` and not run. A ``cancellable`` job's
        ``report()`` raises ``JobCancelled`` once ``cancel`` was called.
        """
        view = JobView(id=uuid.uuid4().hex, kind=kind, state="queued",
                       progress_text=None, outcome_text=None,
                       started_at=self._iso(self._wall_clock()), ended_at=None,
                       cancellable=bool(cancellable))
        with self._lock:
            job = _Job(view=view, fn=fn, seq=next(self._seq))
            if self._stopping:
                self._end_locked(job, "failed", not_run_text(kind))
            self._jobs[view.id] = job
            self._prune_locked()
            if job.view.state == "queued":
                self._queue.put(view.id)
                if len(self._threads) < self._workers:
                    self._start_worker_locked()
            return job.view

    def get(self, job_id: str) -> Optional[JobView]:
        with self._lock:
            self._prune_locked()
            job = self._jobs.get(job_id)
            return None if job is None else job.view

    def cancel(self, job_id: str) -> bool:
        """Ask a cancellable job to stop; True when it was queued or running.

        A queued job ends ``cancelled`` at once and never runs. A running
        job is told at its next ``report()`` (``JobCancelled``) and ends
        when its function returns. False for an unknown job, one that is not
        cancellable, and one that has ended.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not job.view.cancellable:
                return False
            if job.view.state == "running":
                job.cancel_requested = True
                return True
            if job.view.state != "queued":
                return False
            self._end_locked(job, "cancelled", CANCELLED_TEXT)
        self._emit("job.done", job_id)
        return True

    def cancel_requested(self, job_id: str) -> bool:
        """Whether a cancel was requested for the running job ``job_id``:
        for a job whose work asks between its items rather than through
        ``report()``."""
        with self._lock:
            job = self._jobs.get(job_id)
            return bool(job is not None and job.cancel_requested)

    def refuse_cancel(self, job_id: str, sentence: str) -> bool:
        """Make a running job no longer cancellable, from a step on that
        cannot be undone (an import's copy, plan 4f decision 4): a later
        cancel is refused with ``sentence``. A cancel requested and not yet
        taken is dropped; returns True when there was one, so that the job
        can state that it ran to its end."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.view.state != "running":
                return False
            requested = job.cancel_requested
            job.cancel_requested = False
            job.cancel_refusal = str(sentence)
            job.view = replace(job.view, cancellable=False)
            return requested

    def cancel_refusal(self, job_id: str) -> Optional[str]:
        """The sentence ``refuse_cancel`` gave for ``job_id``, or None."""
        with self._lock:
            job = self._jobs.get(job_id)
            return None if job is None else job.cancel_refusal

    def list(self) -> Tuple[JobView, ...]:
        """The jobs held, newest first, at most ``keep_max``."""
        with self._lock:
            self._prune_locked()
            jobs = sorted(self._jobs.values(), key=lambda j: j.seq, reverse=True)
            return tuple(j.view for j in jobs[:self._keep_max])

    def shutdown(self) -> None:
        """Stop taking jobs, cancel the running cancellable ones and wait.

        A queued job is recorded as failed with ``not_run_text``; no event
        is published for it: the server is stopping. A running job that can
        be cancelled is cancelled, as ``cancel`` does, so that it ends its
        child processes and removes what it wrote instead of dying with
        the process (a bundle export's child process and partial archive,
        plan 4f final review, I1); it is waited for at most
        ``SHUTDOWN_CANCEL_WAIT_S``. Any other running job is waited for at
        most ``SHUTDOWN_WAIT_S``.
        """
        with self._lock:
            if self._stopping:
                return
            self._stopping = True
            cancelled_threads = set()
            cancelled_kinds = []
            for job in self._jobs.values():
                if job.view.state == "queued":
                    self._end_locked(job, "failed", not_run_text(job.view.kind))
                elif job.view.state == "running" and job.view.cancellable:
                    job.cancel_requested = True
                    cancelled_kinds.append(job.view.kind)
                    if job.thread is not None:
                        cancelled_threads.add(job.thread)
            threads = list(self._threads)
        if cancelled_kinds:
            logger.info("Server stopping: cancelled the running job(s) %s",
                        ", ".join(sorted(cancelled_kinds)))
        for _ in threads:
            self._queue.put(None)
        now = time.monotonic()
        plain_deadline = now + SHUTDOWN_WAIT_S
        cancel_deadline = now + SHUTDOWN_CANCEL_WAIT_S
        for thread in threads:
            deadline = (cancel_deadline if thread in cancelled_threads
                        else plain_deadline)
            thread.join(max(0.0, deadline - time.monotonic()))
        still = sum(t.is_alive() for t in threads)
        if still:
            logger.warning("%d job(s) still running at shutdown; not waited for",
                           still)

    # ------------------------------------------------------------------
    # Running
    # ------------------------------------------------------------------

    def _start_worker_locked(self) -> None:
        thread = threading.Thread(
            target=self._work, name=f"nanometa-job-{next(self._thread_numbers)}",
            daemon=True)
        self._threads.append(thread)
        thread.start()

    def _work(self) -> None:
        try:
            while True:
                job_id = self._queue.get()
                if job_id is None:
                    return
                self._run(job_id)
        except BaseException:
            logger.exception("A job worker ended through an error")
        finally:
            self._leave_pool()

    def _leave_pool(self) -> None:
        """Take this thread out of the pool; replace it while jobs wait."""
        with self._lock:
            me = threading.current_thread()
            if me in self._threads:
                self._threads.remove(me)
            if (not self._stopping and not self._queue.empty()
                    and len(self._threads) < self._workers):
                self._start_worker_locked()

    def _run(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.view.state != "queued":
                return
            job.view = replace(job.view, state="running")
            job.last_progress_at = self._clock()
            job.thread = threading.current_thread()
            fn, kind = job.fn, job.view.kind
        self._emit("job.progress", job_id, only_while_running=True)

        def report(text: str) -> None:
            """Set the progress text. May block for one hub tick: never
            call it holding a lock the tick reads. Raises ``JobCancelled``
            once a cancel was requested."""
            self._report(job_id, text)

        try:
            outcome = fn(report)
            state = "done"
            outcome = outcome if isinstance(outcome, str) else None
        except JobCancelled as cancelled:
            # Before the clauses below: a cancel is neither a failure nor
            # an error to log.
            state = "cancelled"
            outcome = cancelled.sentence or CANCELLED_TEXT
        except JobFailed as failed:
            state, outcome = "failed", str(failed.sentence)
        except BaseException as exc:
            # Any exception ends the job, SystemExit and KeyboardInterrupt
            # too: neither means anything in a worker thread, and re-raised
            # it would end the worker with the job left running for good.
            state, outcome = "failed", failure_text(kind, exc)
            self._log_failure(kind, exc)
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                self._end_locked(job, state, outcome)
        self._emit("job.done", job_id)

    def _report(self, job_id: str, text: str) -> None:
        """Set the progress text; publish now, or when the interval closes."""
        publish_now = False
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.view.state != "running":
                return
            if job.cancel_requested:
                raise JobCancelled()
            job.view = replace(job.view, progress_text=str(text))
            now = self._clock()
            since = None if job.last_progress_at is None else now - job.last_progress_at
            if since is None or since >= PROGRESS_INTERVAL_S:
                job.last_progress_at = now
                publish_now = True
            elif job.trailing is None:
                job.trailing = threading.Timer(
                    PROGRESS_INTERVAL_S - since, self._publish_trailing, (job_id,))
                job.trailing.daemon = True
                job.trailing.start()
        if publish_now:
            self._emit("job.progress", job_id, only_while_running=True)

    def _publish_trailing(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.trailing = None
            job.last_progress_at = self._clock()
        self._emit("job.progress", job_id, only_while_running=True)

    def _emit(self, type: str, job_id: str, *,
              only_while_running: bool = False) -> None:
        """Publish ``type`` for ``job_id``; a failure to publish is logged.

        ``only_while_running`` drops a progress event for a job that has
        ended, so ``job.done`` is a job's last event.
        """
        with self._emit_lock:
            if only_while_running:
                with self._lock:
                    job = self._jobs.get(job_id)
                    if job is None or job.view.state != "running":
                        return
            try:
                self._hub.publish_job_event(type, job_id)
            except Exception:
                logger.exception("Publishing %s for a job failed", type)

    # ------------------------------------------------------------------
    # Records
    # ------------------------------------------------------------------

    def _end_locked(self, job: _Job, state: JobState,
                    outcome: Optional[str]) -> None:
        if job.trailing is not None:
            job.trailing.cancel()
            job.trailing = None
        job.fn = None
        job.thread = None
        job.ended_at = self._clock()
        job.view = replace(job.view, state=state, outcome_text=outcome,
                           ended_at=self._iso(self._wall_clock()))

    def _prune_locked(self) -> None:
        """Drop records ended ``keep_s`` ago, and ended records older than
        the newest ``keep_max``. A queued or running job is kept: it is
        dropped once it has ended, so the kept records are the newest."""
        now = self._clock()
        newest_first = sorted(self._jobs.values(), key=lambda j: j.seq,
                              reverse=True)
        for rank, job in enumerate(newest_first):
            if job.ended_at is None:
                continue
            if rank >= self._keep_max or now - job.ended_at >= self._keep_s:
                del self._jobs[job.view.id]

    def _log_failure(self, kind: str, exc: BaseException) -> None:
        """Log a job's failure with its text, once per message."""
        message = f"The {kind} job failed: {type(exc).__name__}: {exc}"
        with self._lock:
            if message in self._logged:
                return
            if len(self._logged) >= _LOGGED_MAX:
                self._logged.clear()
            self._logged.add(message)
        logger.error("%s", message, exc_info=exc)

    @staticmethod
    def _iso(seconds: float) -> str:
        return datetime.datetime.fromtimestamp(
            seconds, datetime.timezone.utc).isoformat(timespec="seconds")
