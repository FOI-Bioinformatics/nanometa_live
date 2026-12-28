"""The watchlist state file of a project (plan 4d, design decisions 2, 2b, 5).

One YAML file, ``<project state>/watchlist_state.yaml``, holds the watchlist
choices of a project: the enabled list ids, the disabled entries, the custom
entries in full, per-entry overrides of edited fields and verification results.
Several processes may serve one project, so every change follows one rule:

1. take an exclusive ``fcntl.flock`` on ``watchlist_state.lock`` beside the file;
2. read the file again (recovering an unreadable one, see ``read_state``);
3. apply exactly one change to what was read;
4. write the result atomically (temporary file in the same folder, ``fsync``,
   ``os.replace``), keeping the file it replaces as ``watchlist_state.yaml.previous``;
5. release the lock.

A change that cannot be written is not made: the state file and the previous
copy are left as they were and ``StateWriteError`` is raised.

A copy is moved aside only when its content is invalid (bytes were read but
are not UTF-8 YAML of this schema). A copy that cannot be opened or read
(EMFILE, ENFILE, EIO, EACCES, ...) is never moved: ``read_state`` raises
``StateReadError`` so the caller keeps the state it holds, and
``change_state`` raises ``StateWriteError`` with nothing written. Without the
lock nothing is moved either.

This module stores plain dicts and imports neither the watchlist manager, nor
pydantic, nor any ``nanometa_live.api`` module, because the Dash app imports it.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import logging
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Literal, Optional, Tuple

import yaml

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
LOCK_FILE_NAME = "watchlist_state.lock"
PREVIOUS_SUFFIX = ".previous"
UNREADABLE_SUFFIX = ".unreadable-"
STAMP_FORMAT = "%Y-%m-%d_%H-%M-%S"

#: (mtime_ns, size, inode, ctime_ns) of a copy. The change time is included
#: because on a filesystem with a coarse modification clock two writes of
#: equal size within one tick, the second reusing the inode the first freed,
#: give one (mtime, size, inode); the change time also moves on a rename,
#: chmod or chown. A coarse change time can still repeat; readers that need
#: certainty re-read a copy whose stamp is younger than the clock's grain.
Stamp = Tuple[int, int, int, int]


class StateFileError(Exception):
    """The state file holds data that is not a watchlist state of this schema."""


class StateReadError(Exception):
    """A copy of the state file exists but could not be opened or read.

    ``error`` is the ``OSError``. Nothing was moved or changed; the caller
    keeps the state it holds and may try again.
    """

    def __init__(self, error: OSError):
        super().__init__(f"{type(error).__name__}: {error}")
        self.error = error


class StateWriteError(Exception):
    """The state file could not be written; nothing was changed.

    ``error`` is the ``OSError`` that stopped the write.
    """

    def __init__(self, error: OSError):
        super().__init__(f"{type(error).__name__}: {error}")
        self.error = error


def stable_entry_id(taxid: Optional[int], db_taxid: Optional[int], name: str) -> str:
    """An entry id that does not depend on load order.

    The first 20 hex characters of sha256 over the NCBI taxid, the database
    taxid and the case-folded, stripped name. A fork pair (one NCBI taxid, two
    database nodes) gives two ids.
    """
    text = f"{taxid or ''}\x1f{db_taxid or ''}\x1f{(name or '').strip().casefold()}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


@dataclass(frozen=True)
class EntryRef:
    """What identifies an entry in the state file: NCBI taxid, database taxid, name."""

    taxid: Optional[int]
    db_taxid: Optional[int]
    name: str

    @property
    def id(self) -> str:
        return stable_entry_id(self.taxid, self.db_taxid, self.name)

    def to_yaml(self) -> Dict[str, Any]:
        return {"taxid": self.taxid, "db_taxid": self.db_taxid, "name": self.name}


@dataclass
class WatchlistState:
    """The watchlist choices of a project, as held in the state file.

    ``custom`` holds entries in ``WatchlistEntry.to_dict()`` form;
    ``overrides`` holds ``{taxid, db_taxid, name, fields: {...}}``;
    ``verification`` holds ``{taxid, db_taxid, name, validated, ...}``.
    """

    enabled_lists: List[str] = field(default_factory=list)
    disabled: List[EntryRef] = field(default_factory=list)
    custom: List[dict] = field(default_factory=list)
    overrides: List[dict] = field(default_factory=list)
    verification: List[dict] = field(default_factory=list)

    def to_yaml(self) -> Dict[str, Any]:
        return {
            "schema": SCHEMA_VERSION,
            "enabled_lists": list(self.enabled_lists),
            "disabled": [ref.to_yaml() for ref in self.disabled],
            "custom": [dict(entry) for entry in self.custom],
            "overrides": [dict(item) for item in self.overrides],
            "verification": [dict(item) for item in self.verification],
        }

    @classmethod
    def from_yaml(cls, data: Any) -> "WatchlistState":
        """Build a state from parsed YAML; raise ``StateFileError`` on a wrong schema."""
        if not isinstance(data, dict):
            raise StateFileError("the state file does not hold a mapping")
        schema = data.get("schema")
        if schema != SCHEMA_VERSION or isinstance(schema, bool):
            raise StateFileError(f"unsupported schema version: {schema!r}")
        enabled = _list_of(data, "enabled_lists")
        for item in enabled:
            if not isinstance(item, str):
                raise StateFileError("enabled_lists holds a value that is not text")
        disabled = [
            EntryRef(**_ref_fields(item, "disabled"))
            for item in _list_of(data, "disabled")
        ]
        custom = []
        for item in _list_of(data, "custom"):
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise StateFileError("a custom entry has no name")
            custom.append(dict(item))
        overrides = []
        for item in _list_of(data, "overrides"):
            _ref_fields(item, "overrides")
            if not isinstance(item.get("fields"), dict):
                raise StateFileError("an override has no fields mapping")
            overrides.append(dict(item))
        verification = []
        for item in _list_of(data, "verification"):
            _ref_fields(item, "verification")
            verification.append(dict(item))
        return cls(
            enabled_lists=list(enabled),
            disabled=disabled,
            custom=custom,
            overrides=overrides,
            verification=verification,
        )


def _list_of(data: dict, key: str) -> list:
    value = data.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise StateFileError(f"{key} is not a list")
    return value


def _optional_int(value: Any, key: str, section: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise StateFileError(f"{section}: {key} is not an integer")
    return value


def _ref_fields(item: Any, section: str) -> Dict[str, Any]:
    if not isinstance(item, dict):
        raise StateFileError(f"{section} holds a value that is not a mapping")
    name = item.get("name")
    if not isinstance(name, str):
        raise StateFileError(f"{section}: an entry has no name")
    return {
        "taxid": _optional_int(item.get("taxid"), "taxid", section),
        "db_taxid": _optional_int(item.get("db_taxid"), "db_taxid", section),
        "name": name,
    }


@dataclass(frozen=True)
class StateRead:
    """The outcome of reading the state file.

    ``source`` names the copy used (``file``, ``previous``) or ``none`` when no
    readable copy exists; ``recovered_from`` is where an unreadable state file
    was moved, else None; ``stamp`` is (mtime_ns, size, inode, ctime_ns) of
    the copy read.
    """

    state: Optional[WatchlistState]
    source: Literal["file", "previous", "none"]
    recovered_from: Optional[Path]
    stamp: Optional[Stamp]


def _stamp_of(st: os.stat_result) -> Stamp:
    return (st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns)


def file_stamp(path: Path) -> Optional[Stamp]:
    """(mtime_ns, size, inode, ctime_ns) of ``path``, or None when it cannot
    be stat'ed."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return _stamp_of(st)


def previous_path(path: Path) -> Path:
    return path.with_name(path.name + PREVIOUS_SUFFIX)


def lock_path(path: Path) -> Path:
    return path.with_name(LOCK_FILE_NAME)


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """Hold an exclusive flock on the lock file beside ``path``.

    The lock file is created when absent and never deleted, so every process
    locks the same inode.
    """
    fd = os.open(lock_path(path), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


@dataclass
class _Copy:
    state: Optional[WatchlistState]
    raw: Optional[bytes]
    stamp: Optional[Stamp]
    exists: bool


def _read_copy(path: Path) -> _Copy:
    """Read and parse one copy.

    ``state`` is None when the copy is absent or its content is invalid. An
    open or read failure other than "not found" raises ``StateReadError``:
    it says nothing about the content, so the copy must not be recovered.
    """
    try:
        with open(path, "rb") as handle:
            st = os.fstat(handle.fileno())
            raw = handle.read()
    except FileNotFoundError:
        return _Copy(None, None, None, False)
    except OSError as exc:
        logger.warning("Watchlist state %s could not be opened: %s", path, exc)
        raise StateReadError(exc) from exc
    stamp = _stamp_of(st)
    try:
        state = WatchlistState.from_yaml(yaml.safe_load(raw.decode("utf-8")))
    except (yaml.YAMLError, UnicodeDecodeError, StateFileError) as exc:
        logger.warning("Watchlist state %s could not be read: %s", path, exc)
        return _Copy(None, raw, stamp, True)
    return _Copy(state, raw, stamp, True)


def _move_aside(path: Path, now: datetime) -> Optional[Path]:
    """Move an unreadable state file to ``<name>.unreadable-<stamp>``.

    A second recovery within the same second takes ``_2``, ``_3``, ... so no
    unreadable copy is overwritten. Returns None when the move failed.
    """
    base = path.name + UNREADABLE_SUFFIX + now.strftime(STAMP_FORMAT)
    target = path.with_name(base)
    n = 2
    while os.path.lexists(target):
        target = path.with_name(f"{base}_{n}")
        n += 1
    try:
        os.rename(path, target)
    except OSError as exc:
        logger.warning("Unreadable watchlist state %s could not be moved aside: %s", path, exc)
        return None
    logger.warning("Unreadable watchlist state moved to %s", target)
    return target


def _read_unlocked(
    path: Path, now: datetime, recover: bool = True
) -> Tuple[StateRead, Optional[bytes]]:
    """Read, moving an invalid state file aside when ``recover`` is set.

    ``recover`` is set only by callers that hold the lock. Returns the outcome
    and, when ``source == "file"``, the bytes read (which become the previous
    copy on the next write). Raises ``StateReadError`` when a copy cannot be
    opened or read.
    """
    current = _read_copy(path)
    if current.state is not None:
        return StateRead(current.state, "file", None, current.stamp), current.raw
    recovered = _move_aside(path, now) if (current.exists and recover) else None
    previous = _read_copy(previous_path(path))
    if previous.state is not None:
        return StateRead(previous.state, "previous", recovered, previous.stamp), None
    return StateRead(None, "none", recovered, None), None


def read_state(path: Path, now: datetime, recover: bool = True) -> StateRead:
    """Read the state file, recovering from an unreadable one.

    An unreadable file is moved aside (``.unreadable-<YYYY-MM-DD_HH-MM-SS>``)
    and the previous copy is read instead; with neither readable (or present)
    the outcome is ``source="none"``. The read takes the lock, so a recovery
    never races a change. When the folder is missing nothing is read; when the
    lock cannot be taken the copies are read without it and nothing is moved
    (``recovered_from`` is None, an invalid state file stays in place).

    With ``recover=False`` (a read-only reader: a background worker, the
    report command) the copies are read without the lock and nothing is
    moved or created; a write replaces the file atomically, so a read
    without the lock sees one whole version or the other.

    Raises ``StateReadError`` when a copy exists but cannot be opened or read;
    nothing is moved then, and the caller should keep the state it holds.
    """
    path = Path(path)
    if not path.parent.is_dir():
        return StateRead(None, "none", None, None)
    if not recover:
        return _read_unlocked(path, now, recover=False)[0]
    try:
        lock = _locked(path)
        lock.__enter__()
    except OSError as exc:
        logger.warning(
            "Watchlist state lock unavailable (%s); reading without recovery", exc
        )
        return _read_unlocked(path, now, recover=False)[0]
    try:
        return _read_unlocked(path, now)[0]
    finally:
        lock.__exit__(None, None, None)


def _write_bytes(folder: Path, prefix: str, data: bytes) -> str:
    """Write ``data`` to a new temporary file in ``folder`` and fsync it."""
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=folder)
    try:
        os.fchmod(fd, 0o644)
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    os.close(fd)
    return tmp


def _fsync_folder(folder: Path) -> None:
    """fsync the folder so the rename is durable, where the platform allows."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def change_state(
    path: Path,
    change: Callable[[Optional[WatchlistState]], WatchlistState],
    now: datetime,
) -> Tuple[WatchlistState, Stamp]:
    """Apply one change to the state file under the project's lock.

    ``change`` receives the state read (None when no readable copy exists) and
    returns the new state; it runs with the lock held. When it raises, nothing
    is written and the lock is released. ``change`` must be pure: it must not
    call ``read_state`` or ``change_state`` (the lock is an ``flock`` on a
    new descriptor each time, so a nested call from the callback waits on the
    lock its caller holds, for ever), and it should not mutate the state it
    receives in a way the caller relies on afterwards (copy it first). The new state is written to a
    temporary file in the same folder and fsync'ed; the bytes of the file it
    replaces are staged the same way; the temporary file then replaces the
    state file and, after that, the staged bytes replace ``.previous``. The
    previous copy is refreshed only from a state file that was readable, so a
    recovery never copies an unreadable file over a good previous copy.

    A copy that cannot be opened or read (``StateReadError``) is a
    ``StateWriteError`` carrying its ``OSError``: nothing is moved or written.

    On an ``OSError`` up to and including the replacement of the state file,
    the temporary files are removed, the state file and ``.previous`` are left
    as they were, and ``StateWriteError`` is raised. A failure to refresh
    ``.previous`` after the state file was replaced does not undo the change
    (it was saved); it is logged.
    """
    path = Path(path)
    folder = path.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = _locked(path)
        lock.__enter__()
    except OSError as exc:
        raise StateWriteError(exc) from exc
    try:
        try:
            read, current_raw = _read_unlocked(path, now)
        except StateReadError as exc:
            raise StateWriteError(exc.error) from exc
        new_state = change(read.state)
        if not isinstance(new_state, WatchlistState):
            raise TypeError("change must return a WatchlistState")
        payload = yaml.safe_dump(
            new_state.to_yaml(), sort_keys=False, allow_unicode=True
        ).encode("utf-8")
        tmp: Optional[str] = None
        prev_tmp: Optional[str] = None
        try:
            tmp = _write_bytes(folder, path.name + ".", payload)
            if current_raw is not None:
                prev_tmp = _write_bytes(
                    folder, path.name + PREVIOUS_SUFFIX + ".", current_raw
                )
            os.replace(tmp, path)
            tmp = None
        except OSError as exc:
            for leftover in (tmp, prev_tmp):
                if leftover is not None:
                    with contextlib.suppress(OSError):
                        os.unlink(leftover)
            raise StateWriteError(exc) from exc
        if prev_tmp is not None:
            try:
                os.replace(prev_tmp, previous_path(path))
            except OSError as exc:
                logger.warning(
                    "Watchlist state saved; its previous copy was not refreshed: %s", exc
                )
                with contextlib.suppress(OSError):
                    os.unlink(prev_tmp)
        _fsync_folder(folder)
        stamp = file_stamp(path)
        if stamp is None:  # pragma: no cover - the file was just written under the lock
            raise StateWriteError(OSError("the state file vanished after it was written"))
        return new_state, stamp
    finally:
        lock.__exit__(None, None, None)
