"""The lock an analysis holds on its results folder, for any process to read.

``BackendManager`` holds ``<results folder>/.nanometa.lock`` (an exclusive
``flock``, with a JSON record of the application and, once known, of its
Nextflow) from before the launch until the run has ended. A process without
that backend, such as a Dash worker, asks ``analysis_lock_held``.

An analysis and an on-demand validation exclude each other because each takes
its own lock first and then reads the other's: ``BackendManager.start`` takes
this lock and then reads ``validation_lock.running_validation``; a validation
takes the validation lock and then calls ``analysis_lock_held``. Whichever
order the four steps fall in, at least one of the two sees the other. When
both do, neither launches.

The lock is per results folder, so a validation sees the analysis that writes
the folder it reads; an analysis of another application instance into another
folder is not seen. POSIX only (``fcntl``). Dash and the command line import
this module: no pydantic, nothing from ``api/``.
"""

import fcntl
import json
import os
import time
from typing import IO, Any, Dict, Optional

from nanometa_live.core.workflow.process_lock import TAKE_ATTEMPTS

LOCK_NAME = ".nanometa.lock"


def process_exists(pid: int) -> bool:
    """Whether a process with the given process id is running."""
    try:
        os.kill(pid, 0)  # Signal 0 checks existence without affecting process
        return True
    except PermissionError:
        # The process exists but belongs to another user: signal 0 is
        # refused, which is proof of life, not of death. Returning False
        # here called another operator's live lock stale (audit
        # 2026-11-06, finding 27).
        return True
    except (OSError, ProcessLookupError):
        return False


def read_orphan_run(results_dir: Optional[str]) -> Optional[Dict[str, Any]]:
    """A pipeline still running in ``results_dir`` that no live GUI owns.

    Returns the lock's record (``nextflow_pid``, ``acquired_at``,
    ``nextflow_started_at``, ``user``, ``hostname``, ``lock_file``)
    when the lock names a Nextflow PID that is alive and the GUI that
    took the lock is not, or is not this process. None otherwise:
    no lock, no PID recorded, the pipeline finished, or the lock
    belongs to this very process.
    """
    if not results_dir:
        return None
    lock_file = os.path.join(results_dir, LOCK_NAME)
    try:
        with open(lock_file, "r") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    nf_pid = data.get("nextflow_pid")
    try:
        nf_pid = int(nf_pid)
    except (TypeError, ValueError):
        return None
    if nf_pid <= 0 or not process_exists(nf_pid):
        return None
    if data.get("pid") == os.getpid():
        return None
    record = {k: data.get(k) for k in (
        "nextflow_pid", "nextflow_started_at", "acquired_at", "user",
        "hostname", "pid",
    )}
    record["nextflow_pid"] = nf_pid
    record["results_dir"] = results_dir
    record["lock_file"] = lock_file
    return record


def take_flock(lock: IO) -> None:
    """Take the exclusive flock on the open lock file, or raise
    ``BlockingIOError``. Retried briefly (60 ms): a reader's shared probe
    (``flock_held``) holds the file for a moment, and is not a run."""
    for attempt in range(TAKE_ATTEMPTS + 1):
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if attempt == TAKE_ATTEMPTS:
                raise
            time.sleep(0.01)


def flock_held(results_dir: str) -> bool:
    """Whether a run holds the flock of ``results_dir``. Raises ``OSError``
    when the lock file cannot be opened.

    The lock is probed, not taken: an existing file is opened for reading (no
    file is created), a shared flock is tried and released at once, and the
    file is not written."""
    try:
        with open(os.path.join(results_dir, LOCK_NAME), "r") as probe:
            try:
                fcntl.flock(probe.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(probe.fileno(), fcntl.LOCK_UN)
    except FileNotFoundError:
        pass
    return False


def analysis_lock_held(results_dir: Optional[str]) -> bool:
    """Whether an analysis runs in ``results_dir``, or is being launched
    there: the run lock is held, or the Nextflow of an application that is
    gone still lives. A lock that cannot be read counts as held."""
    if not results_dir:
        return False
    if read_orphan_run(results_dir) is not None:
        return True
    try:
        return flock_held(results_dir)
    except OSError:
        return True
