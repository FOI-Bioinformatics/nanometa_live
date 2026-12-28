"""The log of alert acknowledgements, one tab-separated file per run.

``<results>/logs/alert_acknowledgements.tsv`` holds one line per
acknowledgement. It is both the log a person can open and the only record the
screens and the exported report read, so the two cannot disagree (plan 4g,
decision 1). ``logs/`` is among the folders Archive moves
(``BackendManager.RESULT_SUBDIRS``), so a new run starts without
acknowledgements and the archive keeps its own.

Rules:

- A line is appended in one write under an exclusive ``fcntl.flock`` on the
  file and fsynced. When any of that fails the file is cut back to the size it
  had and the ``OSError`` is raised, so a line is never half claimed.
- A line that cannot be parsed is skipped and counted, never a failure of the
  reader. A last line without a line end (a write cut off by a crash) does not
  swallow the next one.
- A file that exists and cannot be read is ``AckLog.error``, never an empty
  log: the reader must not present it as "not acknowledged".
- ``belongs`` is the one rule for which organism a line is about.

Imports no pydantic and no ``nanometa_live.api`` module: Dash and the report
read it.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator, List, Optional, Tuple

from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid

#: The file, below the results folder.
ACK_FILE = os.path.join("logs", "alert_acknowledgements.tsv")

COLUMNS = ("time", "organism", "ncbi_taxid", "db_taxid", "threat_level",
           "reads", "made_in")
HEADER = "\t".join(COLUMNS)

#: The interfaces an acknowledgement can be made in.
MADE_IN = ("v2", "dash")

#: What every reader states in place of a file that cannot be read.
LOG_UNREADABLE = "The acknowledgements could not be read"

#: Folders whose parsed log is kept.
_MEMO_MAX = 8

#: Tab and every character a text reader may take for a line end.
_BREAKS = re.compile("[\t\n\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")

Stamp = Tuple[int, int, int]


@dataclass(frozen=True)
class Acknowledgement:
    """One acknowledgement: which organism, at how many reads, when.

    ``time`` carries its zone. A taxid is None when the entry has none; a
    synthetic NCBI taxid is written as none.
    """
    time: datetime
    name: str
    taxid: Optional[int]
    db_taxid: Optional[int]
    threat_level: str
    reads: int
    made_in: str


@dataclass(frozen=True)
class AckLog:
    """A run's acknowledgements in the order they were made.

    ``skipped`` counts the lines that could not be parsed; ``error`` is the
    exception's type when the file exists and could not be read.
    """
    records: Tuple[Acknowledgement, ...]
    skipped: int
    error: Optional[str]


EMPTY_LOG = AckLog(records=(), skipped=0, error=None)

_log_memo: "OrderedDict[str, Tuple[Stamp, AckLog]]" = OrderedDict()
_memo_lock = threading.Lock()


def clear_ack_log_memo() -> None:
    """Empty the memo of parsed logs (both reset paths call this)."""
    with _memo_lock:
        _log_memo.clear()


# --------------------------------------------------------------------------- #
# Which organism a line is about
# --------------------------------------------------------------------------- #

def single_line(text: Any) -> str:
    """``text`` as one column: tabs and line breaks become spaces."""
    return _BREAKS.sub(" ", str(text or "")).strip()


def known_ncbi_taxid(value: Any) -> Optional[int]:
    """The NCBI taxid, or None when it is missing or synthetic."""
    return int(value) if is_real_ncbi_taxid(value) else None


def known_db_taxid(value: Any) -> Optional[int]:
    """The database taxid, or None when it is missing."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def belongs(ack: Acknowledgement, *, name: str, taxid: Optional[int],
            db_taxid: Optional[int]) -> bool:
    """Whether ``ack`` is about the entry with this name and these taxids.

    With both taxids known on both sides they decide alone. When either side
    lacks one (a taxid can be filled in during a run), the taxids both have
    must be equal and the names must agree, as the watchlist resolves its own
    records (``watchlist_manager._ref_matches``): two fork entries share an
    NCBI taxid and differ in the database taxid and the name.
    """
    recorded = known_ncbi_taxid(ack.taxid), known_db_taxid(ack.db_taxid)
    wanted = known_ncbi_taxid(taxid), known_db_taxid(db_taxid)
    if any(a is not None and b is not None and a != b
           for a, b in zip(recorded, wanted)):
        return False
    if None not in recorded and None not in wanted:
        return True
    return (single_line(ack.name).casefold() == single_line(name).casefold())


def latest(log: AckLog, *, name: str, taxid: Optional[int],
           db_taxid: Optional[int]) -> Optional[Acknowledgement]:
    """The last acknowledgement recorded for the entry, or None."""
    return next((ack for ack in reversed(log.records)
                 if belongs(ack, name=name, taxid=taxid, db_taxid=db_taxid)),
                None)


# --------------------------------------------------------------------------- #
# Lines
# --------------------------------------------------------------------------- #

def _normalised(ack: Acknowledgement) -> Acknowledgement:
    """``ack`` as a line can hold it, which is how it is read back."""
    return Acknowledgement(
        time=ack.time, name=single_line(ack.name),
        taxid=known_ncbi_taxid(ack.taxid),
        db_taxid=known_db_taxid(ack.db_taxid),
        threat_level=single_line(ack.threat_level), reads=int(ack.reads),
        made_in=ack.made_in)


def _format(ack: Acknowledgement) -> bytes:
    ack = _normalised(ack)
    columns = (ack.time.isoformat(), ack.name, ack.taxid, ack.db_taxid,
               ack.threat_level, ack.reads, ack.made_in)
    text = "\t".join("" if c is None else str(c) for c in columns)
    return (text + "\n").encode("utf-8")


def _parse_line(line: bytes) -> Acknowledgement:
    """The acknowledgement a line holds; ``ValueError`` when it holds none.

    ``made_in`` is the last column and has two values, so a line cut off
    anywhere fails here.
    """
    time, name, taxid, db_taxid, level, reads, made_in = (
        line.decode("utf-8").split("\t"))
    when = datetime.fromisoformat(time)
    if when.tzinfo is None:
        raise ValueError("no time zone")
    when.astimezone()  # a time the machine's zone cannot hold is no record
    if not name or made_in not in MADE_IN or int(reads) < 0:
        raise ValueError("not an acknowledgement")
    return Acknowledgement(
        time=when, name=name, taxid=int(taxid) if taxid else None,
        db_taxid=int(db_taxid) if db_taxid else None, threat_level=level,
        reads=int(reads), made_in=made_in)


def _parse(data: bytes) -> AckLog:
    header = HEADER.encode("utf-8")
    records: List[Acknowledgement] = []
    skipped = 0
    for line in data.removeprefix(b"\xef\xbb\xbf").split(b"\n"):
        line = line.rstrip(b"\r")
        if not line or line == header:
            continue
        try:
            records.append(_parse_line(line))
        except (ValueError, OverflowError, OSError):
            skipped += 1
    return AckLog(records=tuple(records), skipped=skipped, error=None)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #

def _stamp_of(st: os.stat_result) -> Stamp:
    return st.st_mtime_ns, st.st_size, st.st_ino


def log_stamp(results_dir: str) -> Optional[Stamp]:
    """(mtime_ns, size, inode) of the run's file, or None without one; one
    ``os.stat``."""
    if not results_dir:
        return None
    try:
        return _stamp_of(os.stat(os.path.join(results_dir, ACK_FILE)))
    except (OSError, ValueError):
        return None


def _read_all(fd: int) -> bytes:
    size = os.fstat(fd).st_size
    chunks = []
    offset = 0
    while offset < size:
        chunk = os.pread(fd, size - offset, offset)
        if not chunk:
            break
        chunks.append(chunk)
        offset += len(chunk)
    return b"".join(chunks)


def read_log(results_dir: str) -> AckLog:
    """The acknowledgements of the run in ``results_dir``.

    An unchanged file is parsed once (memo per folder on its stamp). A file
    that cannot be read is not kept in the memo, so it is tried again on the
    next call.
    """
    if not results_dir:
        return EMPTY_LOG
    folder = os.path.abspath(results_dir)
    stamp = log_stamp(folder)
    with _memo_lock:
        held = _log_memo.get(folder)
        if held is not None and stamp is not None and held[0] == stamp:
            _log_memo.move_to_end(folder)
            return held[1]
    try:
        fd = os.open(os.path.join(folder, ACK_FILE), os.O_RDONLY)
        try:
            # Taken before the read: a line added meanwhile moves the file's
            # stamp past the one kept here.
            stamp = _stamp_of(os.fstat(fd))
            log = _parse(_read_all(fd))
        finally:
            os.close(fd)
    except (FileNotFoundError, NotADirectoryError):
        return EMPTY_LOG
    except OSError as exc:
        return AckLog(records=(), skipped=0, error=type(exc).__name__)
    with _memo_lock:
        _log_memo[folder] = (stamp, log)
        _log_memo.move_to_end(folder)
        while len(_log_memo) > _MEMO_MAX:
            _log_memo.popitem(last=False)
    return log


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #

@contextlib.contextmanager
def _locked(results_dir: str) -> Iterator[int]:
    """The run's file, opened (made when absent) and held under its lock.

    Only ``logs/`` is made, never the results folder: an acknowledgement for
    a folder that is gone fails instead of making an empty one.
    """
    path = os.path.join(results_dir, ACK_FILE)
    with contextlib.suppress(FileExistsError):
        os.mkdir(os.path.dirname(path))
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        # The folder's parsed log is dropped whatever the file's stamp says:
        # a line written here is always read back.
        with _memo_lock:
            _log_memo.pop(os.path.abspath(results_dir), None)
        # Released before the close: a worker process forked meanwhile holds
        # the same open file, and would keep the lock until it ends.
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _write(fd: int, ack: Acknowledgement) -> None:
    """Append the line to the locked file, or leave the file as it was."""
    size = os.fstat(fd).st_size
    data = _format(ack)
    if size == 0:
        data = HEADER.encode("utf-8") + b"\n" + data
    elif os.pread(fd, 1, size - 1) != b"\n":
        data = b"\n" + data
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.ftruncate(fd, size)
        raise


def append(results_dir: str, ack: Acknowledgement) -> None:
    """Add one line to the run's file; ``OSError`` when it cannot be
    written, with the file as it was."""
    with _locked(results_dir) as fd:
        _write(fd, ack)


def append_unless_recorded(results_dir: str, ack: Acknowledgement
                           ) -> Optional[Acknowledgement]:
    """Add the line, unless the organism is already acknowledged at as many
    reads; that earlier acknowledgement is then returned, else None.

    Decided under the file's lock from the file as it is then, so two clicks,
    or two interfaces, at the same reads write one line. Fewer reads than the
    last line has (a page drawn earlier) add nothing either: the line would
    make the alert read as grown since.
    """
    with _locked(results_dir) as fd:
        held = latest(_parse(_read_all(fd)), name=ack.name, taxid=ack.taxid,
                      db_taxid=ack.db_taxid)
        if held is not None and held.reads >= ack.reads:
            return held
        _write(fd, ack)
    return None
