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

import errno
import fcntl
import json
import os
import time
from typing import IO, Any, Dict, Optional

from nanometa_live.core.workflow.process_lock import (
    TAKE_ATTEMPTS, creation_time)

LOCK_NAME = ".nanometa.lock"

#: Seconds a process may have been created after the creation time recorded
#: for the pipeline and still be it. On Linux the time moves with a step of
#: the clock, and a pipeline taken for another program would let a second one
#: into its folder; a number is given again only after a restart of the
#: machine, or much later.
CREATED_LATER_S = 600.0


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


def _given_to_another(pid: int, recorded: Any) -> bool:
    """Whether process ``pid`` was created clearly later than the pipeline
    recorded under that number; False when either time is not known."""
    if not isinstance(recorded, (int, float)):
        return False
    created = creation_time(pid)
    return created is not None and created > recorded + CREATED_LATER_S


def read_orphan_run(results_dir: Optional[str]) -> Optional[Dict[str, Any]]:
    """A pipeline still running in ``results_dir`` that no live GUI owns.

    Returns the lock's record (``nextflow_pid``, ``acquired_at``,
    ``nextflow_started_at``, ``user``, ``hostname``, ``lock_file``)
    when the lock names a Nextflow PID that is alive and the GUI that
    took the lock is not, or is not this process. None otherwise:
    no lock, no PID recorded, the pipeline finished, its number has been
    given to another program since (``nextflow_created``), or the lock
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
    if _given_to_another(nf_pid, data.get("nextflow_created")):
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


def is_lock_file(lock: IO, lock_file: str) -> bool:
    """Whether the open file ``lock`` is the one now at ``lock_file``. A
    release removes the file, and a flock on a removed file excludes nobody."""
    try:
        return os.path.samestat(os.fstat(lock.fileno()), os.stat(lock_file))
    except FileNotFoundError:
        return False


def open_locked(results_dir: str) -> IO:
    """The lock file of ``results_dir``, created if needed, with its exclusive
    flock held; ``BlockingIOError`` when a run holds it.

    Tried for a short time (60 ms), because a reader's shared probe
    (``flock_held``) holds the file for a moment and is not a run. Each
    attempt opens the file again and keeps it only if it is still the one at
    the path: a run that ends meanwhile removes its file. The file is not
    truncated here, so a refused start leaves the holder's record readable."""
    lock_file = os.path.join(results_dir, LOCK_NAME)
    for attempt in range(TAKE_ATTEMPTS + 1):
        if attempt:
            time.sleep(0.01)
        lock = open(lock_file, "a+")
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            if is_lock_file(lock, lock_file):
                return lock
        except BlockingIOError:
            pass
        except BaseException:
            lock.close()
            raise
        lock.close()
    raise BlockingIOError(errno.EWOULDBLOCK, "The run lock is held", lock_file)


def remove_unwritable_stale(results_dir: str) -> bool:
    """Remove a lock file this user can read and not write, left in a shared
    folder by another user's application that is gone. Whether it was
    removed: not when somebody holds its flock or the recorded process lives.
    The flock is held meanwhile, so nobody can take the file before it goes.
    Raises ``OSError`` when the file cannot be read or removed."""
    lock_file = os.path.join(results_dir, LOCK_NAME)
    with open(lock_file, "r") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        try:
            pid = int(json.load(lock)["pid"])
        except (ValueError, TypeError, KeyError):
            return False
        if process_exists(pid) or not is_lock_file(lock, lock_file):
            return False
        os.remove(lock_file)
    return True


def flock_held(results_dir: str) -> bool:
    """Whether a run holds the flock of ``results_dir``. Raises ``OSError``
    when the lock file cannot be opened.

    The lock is probed, not taken: an existing file is opened for reading (no
    file is created), a shared flock is tried and released at once, and the
    file is not written. A file that was replaced meanwhile is probed again;
    one that keeps being replaced is in use."""
    lock_file = os.path.join(results_dir, LOCK_NAME)
    for _attempt in range(TAKE_ATTEMPTS + 1):
        try:
            with open(lock_file, "r") as probe:
                try:
                    fcntl.flock(probe.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(probe.fileno(), fcntl.LOCK_UN)
                if is_lock_file(probe, lock_file):
                    return False
        except FileNotFoundError:
            return False
    return True


def analysis_lock_held(results_dir: Optional[str]) -> bool:
    """Whether an analysis runs in ``results_dir``, or is being launched
    there: the run lock is held, or the Nextflow of an application that is
    gone still lives. Raises ``OSError`` when the lock cannot be read: it may
    be held, and the caller says which of the two it is."""
    if not results_dir:
        return False
    if read_orphan_run(results_dir) is not None:
        return True
    return flock_held(results_dir)
