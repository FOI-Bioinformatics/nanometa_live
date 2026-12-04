"""One preparation at a time per installation, and the last stage records.

The lock is an exclusive, non-blocking ``fcntl.flock`` on
``<data_dir>/preparation.lock``. While it is held the file records who holds
it (``v2``, ``dash`` or ``cli``) and what runs, so a second start is refused
at once with a sentence naming the holder. It is never queued. Read routes
do not take it.

The records file ``<project state>/preparation_results.json`` keeps each
stage's last record. A stage that never started because a cancel came first
writes no record; a stage that started and was cancelled writes its
``cancelled`` record.

Imported by Dash, so it imports no pydantic and nothing from ``api/``.
POSIX only (``fcntl``).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, Optional, Tuple

from nanometa_live.core.workflow.preparation_records import StageRecord

logger = logging.getLogger(__name__)

LOCK_NAME = "preparation.lock"
RECORDS_NAME = "preparation_results.json"

HOLDER_WORDS = {
    "v2": "the new interface (/v2)",
    "dash": "Dash",
    "cli": "the command line (nanometa-prepare)",
}


def busy_sentence(holder: str, what: str) -> str:
    where = HOLDER_WORDS.get(holder, holder or "another process")
    named = f" ({what})" if what else ""
    wait = ("Wait for it to finish or cancel it there."
            if holder != "cli" else
            "Wait for it to finish or stop it there.")
    return f"A preparation started from {where} is running{named}. {wait}"


class PreparationBusy(Exception):
    """Another process holds the installation's preparation lock."""

    def __init__(self, holder: str, what: str):
        self.holder = holder
        self.what = what
        self.sentence = busy_sentence(holder, what)
        super().__init__(self.sentence)


def _read_record(path: Path) -> Tuple[str, str, Optional[int]]:
    """(holder, what, pid) of the lock file's record; empty when unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        pid = data.get("pid")
        return (str(data.get("holder", "")), str(data.get("what", "")),
                pid if isinstance(pid, int) and pid > 0 else None)
    except (OSError, ValueError, AttributeError):
        return "", "", None


def _read_holder(path: Path) -> Tuple[str, str]:
    holder, what, _pid = _read_record(path)
    return holder, what


def _alive(pid: Optional[int]) -> bool:
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # PermissionError: the process exists
        return True
    return True


#: Attempts, 10 ms apart, before a start is refused without a live holder.
TAKE_ATTEMPTS = 6


def _take(fd: int, path: Path) -> None:
    """Take the flock or raise ``PreparationBusy``.

    A start is refused at once when the record names a live process. Otherwise
    the flock is retried briefly before the refusal: the holder writes its
    record just after taking the lock (an empty record), and a holder that
    was killed (a Dash Cancel ends its worker, a crash) leaves its record
    behind, so a reader's momentary shared probe (``current_holder``) is
    otherwise read as that dead holder still running."""
    attempts = 0
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            holder, what, pid = _read_record(path)
            if (holder and _alive(pid)) or attempts >= TAKE_ATTEMPTS:
                raise PreparationBusy(holder, what) from None
            attempts += 1
            time.sleep(0.01)


@contextlib.contextmanager
def preparation_lock(data_dir: Path, holder: str, what: str) -> Iterator[None]:
    """Hold the installation's preparation lock for the block, or raise
    ``PreparationBusy`` at once."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / LOCK_NAME
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        _take(fd, path)
        record = {"holder": holder, "what": what, "pid": os.getpid(),
                  "started_at": datetime.now(timezone.utc).isoformat(
                      timespec="seconds")}
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps(record).encode("utf-8"), 0)
        os.fsync(fd)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                os.ftruncate(fd, 0)
    finally:
        os.close(fd)  # closing releases the flock


def current_holder(data_dir: Path) -> Optional[Tuple[str, str]]:
    """(holder, what) when a preparation runs, else None. Never blocks."""
    path = Path(data_dir) / LOCK_NAME
    holder, what = _read_holder(path)
    if not holder:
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
            return holder, what
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


_warned: Dict[str, Tuple[int, int]] = {}


def _warn_once(path: Path, version: Tuple[int, int], message: str,
               *args: object) -> None:
    """Log once per version of the file (mtime_ns, size)."""
    if _warned.get(str(path)) != version:
        _warned[str(path)] = version
        logger.warning(message, *args)


def read_records(project_state: Path) -> Dict[str, StageRecord]:
    """Each stage's last record. A file that is not valid JSON reads as no
    records; a record that does not parse is skipped. Each is logged once per
    version of the file."""
    path = Path(project_state) / RECORDS_NAME
    try:
        st = path.stat()
        version = (st.st_mtime_ns, st.st_size)
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _warned.pop(str(path), None)
        return {}
    except (OSError, ValueError) as exc:
        _warn_once(path, _stat_version(path),
                   "Preparation records are unreadable (%s).",
                   type(exc).__name__)
        return {}
    if not isinstance(data, dict):
        _warn_once(path, version,
                   "Preparation records are unreadable (not a mapping).")
        return {}
    out: Dict[str, StageRecord] = {}
    skipped = []
    for key, item in data.items():
        try:
            rec = StageRecord.from_dict(item)
        except ValueError as exc:
            skipped.append(f"{key!r}: {exc}")
            continue
        out[rec.stage] = rec
    if skipped:
        _warn_once(path, version, "Skipped preparation records: %s",
                   "; ".join(skipped))
    else:
        _warned.pop(str(path), None)
    return out


def _stat_version(path: Path) -> Tuple[int, int]:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def write_record(project_state: Path, record: StageRecord) -> None:
    """Store ``record``, keeping the other stages' records. Atomic."""
    folder = Path(project_state)
    folder.mkdir(parents=True, exist_ok=True)
    records = read_records(folder)
    records[record.stage] = record
    payload = json.dumps({k: v.to_dict() for k, v in records.items()},
                         indent=2, sort_keys=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=RECORDS_NAME + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, folder / RECORDS_NAME)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
