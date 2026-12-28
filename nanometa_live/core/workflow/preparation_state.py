"""One preparation at a time per installation, and the last stage records.

The lock is an exclusive, non-blocking ``fcntl.flock`` on
``<data_dir>/preparation.lock`` (``process_lock``). While it is held the file
records who holds it (``v2``, ``dash`` or ``cli``) and what runs, so a second
start is refused at once with a sentence naming the holder. It is never
queued. Read routes do not take it.

The records file ``<project state>/preparation_results.json`` keeps each
stage's last record. A stage that never started because a cancel came first
writes no record; a stage that started and was cancelled writes its
``cancelled`` record.

Imported by Dash, so it imports no pydantic and nothing from ``api/``.
POSIX only (``fcntl``).
"""

from __future__ import annotations

import contextlib
import fcntl  # noqa: F401 - the lock's flock, reached here by the tests
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Dict, Iterator, Optional, Tuple

from nanometa_live.core.workflow import process_lock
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


@contextlib.contextmanager
def preparation_lock(data_dir: Path, holder: str, what: str) -> Iterator[None]:
    """Hold the installation's preparation lock for the block, or raise
    ``PreparationBusy`` at once."""
    try:
        with process_lock.holding(Path(data_dir) / LOCK_NAME,
                                  {"holder": holder, "what": what}):
            yield
    except process_lock.LockHeld as first:
        raise PreparationBusy(first.holder, first.what) from None


def current_holder(data_dir: Path) -> Optional[Tuple[str, str]]:
    """(holder, what) when a preparation runs, else None. Never blocks."""
    record = process_lock.current(Path(data_dir) / LOCK_NAME)
    if record is None:
        return None
    return str(record.get("holder", "")), str(record.get("what", ""))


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
