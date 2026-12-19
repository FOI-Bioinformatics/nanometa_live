"""One on-demand validation at a time per installation (plan 4g).

An on-demand validation runs Nextflow in the main run's launch folder and
work folder, both in the data folder, so a second validation or an analysis
beside it would be two Nextflows in one launch folder. ``validation_lock``
holds ``<data_dir>/validation.lock`` for the whole validation, taken by the
``/v2`` job and by Dash's worker; a second one is refused at once with a
sentence naming the first (``ValidationBusy``).

The record also names the validation's Nextflow once it runs
(``HeldValidation.started_child``). While that process lives, a validation
counts as running even when the application that started it is gone
(``RunningValidation.orphaned``), the rule the run lock has.

A cancel is a request: ``ask_cancel`` writes the held lock's token to
``<data_dir>/validation.cancel`` and the holder looks for it
(``cancel_asked``). A request for another validation names another token. An
interface that chose its validation's token beforehand can ask before the
lock is held; the validation finds the request when it takes the lock.

The sentences can be read from another computer, so they name no path.
Imports no pydantic and nothing from ``api/``: Dash imports it. POSIX only.
"""

from __future__ import annotations

import contextlib
import logging
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, Literal, Mapping, Optional

from nanometa_live.core.utils.atomic_write import atomic_write_text
from nanometa_live.core.workflow import process_lock

logger = logging.getLogger(__name__)

LOCK_NAME = "validation.lock"
CANCEL_NAME = "validation.cancel"

VALIDATION_RUNNING = (
    "An on-demand validation of {organism} is running; wait for it to end, "
    "or cancel it on the Organisms page it was started from.")
VALIDATION_RUNNING_IN_V2 = (
    "An on-demand validation of {organism}, started from the new interface "
    "(/v2), is running. Wait for it to end, or cancel it there.")
VALIDATION_ORPHANED = (
    "An on-demand validation of {organism} from an earlier session is still "
    "running (Nextflow PID {pid}). Wait for it to finish, or stop it with: "
    "kill {pid}")
#: The organism in a sentence when the record does not name one.
UNNAMED = "an organism"


@dataclass(frozen=True)
class RunningValidation:
    """The validation that runs: ``pid`` is its Nextflow's while that runs;
    ``orphaned`` when only Nextflow is left of it. ``token`` tells it from any
    other validation; it is not part of what two values are compared by."""
    organism: str
    holder: str
    pid: Optional[int]
    orphaned: bool
    token: str = field(default="", compare=False)


def running_sentence(running: RunningValidation) -> str:
    """What a refusal says about the validation that runs."""
    if running.orphaned:
        return VALIDATION_ORPHANED.format(organism=running.organism,
                                          pid=running.pid)
    return VALIDATION_RUNNING.format(organism=running.organism)


class ValidationBusy(Exception):
    """Another validation runs."""

    def __init__(self, running: RunningValidation):
        self.running = running
        self.sentence = running_sentence(running)
        super().__init__(self.sentence)


def _child(record: Mapping[str, Any]) -> Optional[int]:
    """The recorded Nextflow's process id while that process lives."""
    pid = record.get("child_pid")
    return (pid if process_lock.process_alive(pid, record.get("child_created"))
            else None)


def _running(record: Mapping[str, Any], *, orphaned: bool) -> RunningValidation:
    return RunningValidation(
        organism=str(record.get("what") or UNNAMED),
        holder=str(record.get("holder") or ""),
        pid=_child(record), orphaned=orphaned,
        token=str(record.get("token") or ""))


def running_validation(data_dir: Path) -> Optional[RunningValidation]:
    """The validation that runs in this installation, or None: the lock is
    held, or the Nextflow a vanished holder recorded still lives. Never
    blocks."""
    path = Path(data_dir) / LOCK_NAME
    held = process_lock.current(path)
    if held is not None:
        return _running(held, orphaned=False)
    left = _running(process_lock.read_record(path), orphaned=True)
    return left if left.pid is not None else None


class HeldValidation:
    """The validation lock while this process holds it."""

    def __init__(self, data_dir: Path, token: str,
                 record: process_lock.LockRecord, holder: str = ""):
        #: The interface that started it, as the lock's record names it.
        self.holder = holder
        self._request = Path(data_dir) / CANCEL_NAME
        self._token = token
        self._record = record
        self._child: Dict[str, Any] = {}

    def started_child(self, pid: int) -> None:
        """Record the validation's Nextflow: its process id and the creation
        time that tells it from a later process given the same number."""
        self._child = {"child_pid": pid,
                       "child_created": process_lock.creation_time(pid)}
        self._record.update(**self._child)

    def cancel_asked(self) -> bool:
        """Whether a cancel of this validation was asked for."""
        return _requested(self._request.parent) == self._token

    def _release(self) -> None:
        # A Nextflow that outlives the validation (it could not be ended)
        # keeps the record, and so counts as running.
        if _child(self._child) is not None:
            self._record.keep()


def ask_cancel(data_dir: Path, token: Optional[str] = None) -> bool:
    """Ask the validation that holds the lock to stop; False when none does
    or the request cannot be written (a full or read-only volume; logged).

    With ``token`` only the validation of that token is asked: False when
    another one holds the lock. When none holds it the request is kept for
    the one that will take the lock with that token (``validation_lock``).

    The holder looks for the request while it waits. A Nextflow whose holder
    is gone has nobody to ask, so the answer is False; its sentence says how
    to stop it."""
    data_dir = Path(data_dir)
    held = (process_lock.current(data_dir / LOCK_NAME) or {}).get("token")
    if token and held not in (None, token):
        return False
    token = token or held
    if not token:
        return False
    try:
        atomic_write_text(data_dir / CANCEL_NAME, str(token))
    except OSError as exc:
        logger.warning("The cancel of the on-demand validation could not be "
                       "written to %s: %s", data_dir / CANCEL_NAME, exc)
        return False
    return True


def _requested(data_dir: Path) -> Optional[str]:
    """The token of the validation a cancel was asked for, or None."""
    try:
        return (data_dir / CANCEL_NAME).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def _forget_request(data_dir: Path) -> None:
    with contextlib.suppress(OSError):
        (data_dir / CANCEL_NAME).unlink()


@contextlib.contextmanager
def validation_lock(data_dir: Path, *, holder: Literal["v2", "dash"],
                    organism: str, token: Optional[str] = None
                    ) -> Iterator[HeldValidation]:
    """Hold the installation's validation lock for the block, or raise
    ``ValidationBusy`` at once. ``token``, never used before, is given by an
    interface that must know the validation before it holds the lock."""
    data_dir = Path(data_dir)
    token = token or secrets.token_hex(16)

    def taken(left: Dict[str, Any]) -> None:
        orphan = _running(left, orphaned=True)
        if orphan.pid is not None:
            raise ValidationBusy(orphan)
        if _requested(data_dir) != token:
            _forget_request(data_dir)   # one left for an earlier validation

    try:
        with process_lock.holding(
                data_dir / LOCK_NAME,
                {"holder": holder, "what": organism, "token": token},
                taken=taken) as record:
            held = HeldValidation(data_dir, token, record, holder)
            try:
                yield held
            finally:
                _forget_request(data_dir)
                held._release()
    except process_lock.LockHeld as first:
        raise ValidationBusy(RunningValidation(
            first.what or UNNAMED, first.holder, None, False)) from None
