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


def _read_holder(path: Path) -> Tuple[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("holder", "")), str(data.get("what", ""))
    except (OSError, ValueError, AttributeError):
        return "", ""


@contextlib.contextmanager
def preparation_lock(data_dir: Path, holder: str, what: str) -> Iterator[None]:
    """Hold the installation's preparation lock for the block, or raise
    ``PreparationBusy`` at once."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / LOCK_NAME
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            h, w = _read_holder(path)
            raise PreparationBusy(h, w) from None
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
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return _read_holder(path)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def read_records(project_state: Path) -> Dict[str, StageRecord]:
    """Each stage's last record. A file that is not valid JSON reads as no
    records; a record that does not parse is skipped. Both are logged."""
    path = Path(project_state) / RECORDS_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Preparation records are unreadable (%s).",
                       type(exc).__name__)
        return {}
    if not isinstance(data, dict):
        logger.warning("Preparation records are unreadable (not a mapping).")
        return {}
    out: Dict[str, StageRecord] = {}
    for key, item in data.items():
        try:
            rec = StageRecord.from_dict(item)
        except ValueError as exc:
            logger.warning("Skipped a preparation record for %r: %s", key, exc)
            continue
        out[rec.stage] = rec
    return out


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
