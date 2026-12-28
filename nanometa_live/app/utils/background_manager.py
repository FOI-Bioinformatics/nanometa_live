"""The background-callback manager used by the app.

Dash's ``DiskcacheManager`` starts one ``multiprocess.Process`` per background
job and keeps no handle to it. It ends a job in two routine situations: the
result is collected while the worker process is still exiting, and a newer
request replaces a job of the same callback. It does so through psutil (kill,
then ``psutil.Process.wait``). For a child process that wait collects the exit
status, after which ``multiprocess`` can never collect it: its own poll gets
ECHILD, reads that as "not finished", and keeps the Process object for the
life of the app together with the two pipe ends the object holds.

Measured on 2026-11-27 in a two-hour real-time run with two barcodes and one
tab: open pipe ends rose from 43 to 463 at a steady rate, about six per
arriving file, with threads and memory flat. ``multiprocess.active_children()``
does not release these handles, which is why the reaping added in round 3
(``callbacks/readiness._reap_spawn_children``) reduced the leak without
ending it.

``ReapingDiskcacheManager`` ends a job through the handle ``multiprocess``
already holds, so the exit status is collected where the handle lives and the
pipes are closed at once.
"""

import logging

import multiprocess
import psutil
from dash import DiskcacheManager

logger = logging.getLogger(__name__)

#: How long to wait for a killed job to be collected: usually milliseconds.
#: A job that has not ended by then (a process blocked on a stalled volume)
#: keeps its handle and is collected by a later ``active_children()`` call.
JOIN_TIMEOUT_S = 1.0


def _kill_descendants(pid: int) -> None:
    """Kill the processes a job started (a Nextflow launch, a download)."""
    try:
        descendants = psutil.Process(pid).children(recursive=True)
    except psutil.Error:
        return
    for process in descendants:
        try:
            process.kill()
        except psutil.Error:
            pass


def kill_job_process(process) -> None:
    """Kill a job and the processes it started, and collect it."""
    _kill_descendants(process.pid)
    try:
        process.kill()
    except OSError as exc:
        logger.debug("Could not kill background job %s: %s", process.pid, exc)
    process.join(JOIN_TIMEOUT_S)


class ReapingDiskcacheManager(DiskcacheManager):
    """A ``DiskcacheManager`` whose ended jobs give their pipes back, and
    which starts and ends no changing job for a page from another
    computer."""

    def make_job_fn(self, fn, progress, key=None):
        """Dash's job function, tagged with the callback's name so that
        ``call_job_fn`` can tell a read-only job from a changing one."""
        from nanometa_live.app.utils.remote_gate import job_name

        job_fn = super().make_job_fn(fn, progress, key)
        try:
            job_fn.__nanometa_job__ = job_name(fn)
        except AttributeError:  # pragma: no cover - a bound or built-in callable
            pass
        return job_fn

    def call_job_fn(self, key, job_fn, args, context):
        """Start a job, unless the request comes from a page on another
        computer and the job changes something (C14; round-3 review, C1).

        This runs in the main process inside the request that asks for the
        job, whichever way the request was made: through the page's gate
        and request Store, or posted straight to the worker callback with
        the Store's value in the body. ``PreventUpdate`` makes Dash answer
        204, and no process is started."""
        from nanometa_live.app.utils.remote_gate import refuse_remote_job

        name = getattr(job_fn, "__nanometa_job__", None)
        refuse_remote_job(name)
        job = super().call_job_fn(key, job_fn, args, context)
        self._job_names()[job] = name
        return job

    def _job_names(self):
        """The name of each job this manager started, by its process id."""
        names = getattr(self, "_nanometa_job_names", None)
        if names is None:
            names = self._nanometa_job_names = {}
        return names

    def running_jobs(self, name):
        """The live processes of the job named ``name`` (``job_name``)."""
        names = self._job_names()
        return [process for process in multiprocess.active_children()
                if names.get(process.pid) == name]

    def terminate_job(self, job):
        """End a running job this process started; ignore anything else.

        The job id arrives in the request's query string. Only a live child
        of this process that ``multiprocess`` holds is ended: a job that has
        already finished needs nothing, and a pid that is not one of this
        app's jobs is not this manager's to kill. That deliberately includes
        a job started by an earlier process of the app: its number may by
        now name an unrelated process.
        """
        if job is None:
            return
        pid = int(job)
        # A Cancel is a change: a page from another computer ends no job
        # that changes something, also when it posts Dash's cancel route
        # (or a replacement's ``oldJob``) with a job number of its own (F11).
        from nanometa_live.app.utils.config_follow import remote_refusal
        from nanometa_live.app.utils.remote_gate import (
            READ_ONLY_BACKGROUND_JOBS)

        name = self._job_names().get(pid)
        if name not in READ_ONLY_BACKGROUND_JOBS and remote_refusal():
            logger.warning("Refused to end background job %s for a page "
                           "from another computer", name or pid)
            return
        self._job_names().pop(pid, None)
        # The cache transaction serialises two requests ending the same job.
        with self.handle.transact():
            process = next(
                (p for p in multiprocess.active_children() if p.pid == pid),
                None)
            if process is None:
                return
            kill_job_process(process)
            if process.exitcode is not None:
                process.close()
