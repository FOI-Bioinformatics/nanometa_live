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


class ReapingDiskcacheManager(DiskcacheManager):
    """A ``DiskcacheManager`` whose ended jobs give their pipes back."""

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
        # The cache transaction serialises two requests ending the same job.
        with self.handle.transact():
            process = next(
                (p for p in multiprocess.active_children() if p.pid == pid),
                None)
            if process is None:
                return
            _kill_descendants(pid)
            try:
                process.kill()
            except OSError as exc:
                logger.debug("Could not kill background job %s: %s", pid, exc)
            process.join(JOIN_TIMEOUT_S)
            if process.exitcode is not None:
                process.close()
