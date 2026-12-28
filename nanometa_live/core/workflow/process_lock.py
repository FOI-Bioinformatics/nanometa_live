"""A lock file one process holds, with a record of who holds it.

The lock is an exclusive, non-blocking ``fcntl.flock``: a second taker is
refused at once (``LockHeld``), never queued. While the lock is held the
file is a JSON record of the holder (``holder``, ``what``, the process and
its creation time, the start time, and what the caller adds); a release
empties it. The preparation lock (``preparation_state``) and the validation
lock (``validation_lock``) are this mechanism with their own words.

A record can outlive its holder (a killed worker, a crash), so the flock
decides whether the lock is held, and the record only says by whom.

A process forked while a lock is held shares the holder's open file, and a
flock lasts until the last copy of it is closed: a fork closes its copies
(``_close_in_child``), or a worker forked by the holder would keep the lock
after the holder's death. A program started through ``subprocess`` inherits
nothing (Python opens files non-inheritable).

POSIX only (``fcntl``). Imports no pydantic and nothing from ``api/``: Dash
and the command line import it.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Mapping, Optional

import psutil

#: Attempts, 10 ms apart, before a start is refused without a live holder.
TAKE_ATTEMPTS = 6

#: Seconds two readings of one process's creation time may differ: Linux
#: derives it from the boot time, which is known to the second.
CREATED_TOLERANCE_S = 2.0

#: The lock files this process has open, closed in a forked child.
_held: set = set()
_guard = threading.Lock()


def _close_in_child() -> None:
    for fd in _held:
        with contextlib.suppress(OSError):
            os.close(fd)
    _held.clear()
    _guard.release()


os.register_at_fork(before=_guard.acquire, after_in_parent=_guard.release,
                    after_in_child=_close_in_child)


class LockHeld(Exception):
    """Another process holds the lock."""

    def __init__(self, holder: str, what: str):
        self.holder = holder
        self.what = what
        super().__init__(f"{holder}: {what}")


# -- processes ---------------------------------------------------------------

def creation_time(pid: int) -> Optional[float]:
    """When process ``pid`` was created, or None when it cannot be read."""
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError):
        return None


def process_alive(pid: Any, created: Any = None) -> bool:
    """Whether the process recorded as ``pid``, created at ``created``, runs.

    A live process with another creation time is a different program that was
    given the number since (a restart), so it does not count; nor does a
    process that has ended and waits to be collected. When the creation time
    was not recorded or cannot be read, a live process counts: refusing a
    start is the safe direction, a second Nextflow in one folder is not.

    Limit: the creation time is derived from the system clock, so a live
    process whose time is read before and after a step of the clock of more
    than ``CREATED_TOLERANCE_S`` reads as another program and does not count,
    which is not the safe direction. The flock does not depend on the clock:
    only a process whose holder is gone can be missed this way."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        process = psutil.Process(pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return False
        now = process.create_time()
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, OSError):
        return True
    if not isinstance(created, (int, float)):
        return True
    return abs(now - created) <= CREATED_TOLERANCE_S


# -- the record --------------------------------------------------------------

def read_record(path: Path) -> Dict[str, Any]:
    """The lock file's record, whoever left it; empty when there is none or
    it cannot be read."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class LockRecord:
    """The record of a held lock, which its holder may add to."""

    def __init__(self, fd: int, record: Mapping[str, Any]):
        self._fd = fd
        self._record = dict(record)
        self._keep = False
        self._write()

    def _write(self) -> None:
        # One write that covers the old text (spaces are valid after JSON),
        # never an emptied file first: a reader would take the lock for free.
        text = json.dumps(self._record).encode("utf-8")
        os.pwrite(self._fd, text.ljust(os.fstat(self._fd).st_size), 0)
        os.fsync(self._fd)

    def update(self, **fields: Any) -> None:
        """Add ``fields`` to the record."""
        self._record.update(fields)
        self._write()

    def keep(self) -> None:
        """Leave the record in the file when the lock is released, without
        this process: it no longer holds the lock, and a take that meets a
        reader's probe would read it as the live holder (``take``)."""
        self._keep = True
        with contextlib.suppress(OSError):
            self.update(pid=None, pid_created=None)

    def close(self) -> None:
        if not self._keep:
            os.ftruncate(self._fd, 0)


# -- the lock ----------------------------------------------------------------

def take(fd: int, path: Path) -> None:
    """Take the flock on ``fd`` (the open file ``path``) or raise ``LockHeld``.

    A start is refused at once when the record names a live process. Otherwise
    the flock is retried briefly before the refusal: the holder writes its
    record just after taking the lock (an empty record), and a holder that
    was killed (a Dash Cancel ends its worker, a crash) leaves its record
    behind, so a reader's momentary shared probe (``current``) is otherwise
    read as that dead holder still running."""
    attempts = 0
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            record = read_record(path)
            holder = str(record.get("holder", ""))
            alive = bool(holder) and process_alive(record.get("pid"),
                                                   record.get("pid_created"))
            if alive or attempts >= TAKE_ATTEMPTS:
                raise LockHeld(holder, str(record.get("what", ""))) from None
            attempts += 1
            time.sleep(0.01)


@contextlib.contextmanager
def _open(path: Path) -> Iterator[int]:
    """``path`` opened for a lock, closed at the end and in a forked child."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _guard:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        _held.add(fd)
    try:
        yield fd
    finally:
        with _guard:
            _held.discard(fd)
            os.close(fd)  # closing releases the flock


@contextlib.contextmanager
def holding(path: Path, record: Mapping[str, Any], *,
            taken: Optional[Callable[[Dict[str, Any]], None]] = None
            ) -> Iterator[LockRecord]:
    """Hold the lock file ``path`` for the block, or raise ``LockHeld`` at
    once. ``record`` is written to the file with this process and the start
    time. ``taken``, called once the flock is held and before the record is
    written, gets the record an earlier holder left (empty normally); when it
    raises, the lock is released and that record stays."""
    path = Path(path)
    with _open(path) as fd:
        take(fd, path)
        if taken is not None:
            taken(read_record(path))
        held = LockRecord(fd, {
            **record, "pid": os.getpid(),
            "pid_created": creation_time(os.getpid()),
            "started_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds")})
        try:
            yield held
        finally:
            with contextlib.suppress(OSError):
                held.close()


def current(path: Path) -> Optional[Dict[str, Any]]:
    """The holder's record while the lock is held, else None. Never blocks."""
    record = read_record(path)
    if not record.get("holder"):
        return None
    # A record may outlive a crashed holder: rule that out with the flock,
    # on a read-only descriptor.
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return record
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)
