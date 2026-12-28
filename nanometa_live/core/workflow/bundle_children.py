"""Child processes that a cancel can end: those of a bundle export or import,
and the Nextflow of an on-demand validation.

A bundle export runs child processes for minutes to an hour (``docker
pull``, ``docker save``, ``apptainer pull``, the Nextflow pre-warm).
``subprocess.run`` cannot be interrupted from outside, so a cancelled export
waited for each of them, and a killed worker left them running (plan 4f,
defect D4). ``run_child`` behaves like ``subprocess.run`` and, in addition,
asks ``cancelled()`` every ``POLL_S`` seconds; on a cancel it sends SIGTERM to
the child's process group, waits ``CHILD_GRACE_S`` seconds, sends SIGKILL and
raises ``BundleCancelled``.

The child is started in its own session, so the signal reaches what it
started too (the Nextflow launcher's JVM and its task processes, or a
grandchild holding an output pipe). Imports no pydantic and no ``api/``
module: Dash and the command line import it.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

#: Seconds between SIGTERM and SIGKILL when a cancel ends a child process.
CHILD_GRACE_S = 10

#: Seconds between two questions to ``cancelled()`` while a child runs.
POLL_S = 0.5

BUNDLE_EXISTS_SENTENCE = (
    "A file named {name} already exists in {folder}. "
    "Choose another name or replace it."
)


class BundleCancelled(Exception):
    """An export or import stopped because a cancel was asked for."""


class BundleExists(Exception):
    """The destination file of an export exists and ``replace`` was false."""

    def __init__(self, path) -> None:
        self.path = Path(path)
        self.sentence = BUNDLE_EXISTS_SENTENCE.format(
            name=self.path.name, folder=self.path.parent)
        super().__init__(self.sentence)


def _never() -> bool:
    return False


def _signal_group(proc: subprocess.Popen, sig: int) -> None:
    """Send ``sig`` to the child's process group (the child alone where
    process groups are not available)."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, sig)
        else:  # pragma: no cover - POSIX is the supported platform
            proc.send_signal(sig)
    except (ProcessLookupError, PermissionError):
        pass


def _end(proc: subprocess.Popen, grace: float) -> None:
    """SIGTERM, then SIGKILL after ``grace`` seconds; reap the child."""
    _signal_group(proc, signal.SIGTERM)
    try:
        proc.communicate(timeout=grace)
        # The child is gone; anything it started that ignored SIGTERM is not.
        _signal_group(proc, signal.SIGKILL)
        return
    except subprocess.TimeoutExpired:
        pass
    _signal_group(proc, getattr(signal, "SIGKILL", signal.SIGTERM))
    proc.communicate()


def _as_popen_takes_them(kwargs: dict) -> Any:
    """Turn ``subprocess.run``'s keywords into ``Popen``'s, in place, with a
    session of the child's own; returns what is to be written to its input."""
    if kwargs.pop("capture_output", False):
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
    if not kwargs.get("start_new_session", True):
        raise ValueError(
            "run_child starts the child in a session of its own; "
            "start_new_session cannot be turned off.")
    kwargs["start_new_session"] = True
    pending_input = kwargs.pop("input", None)
    if pending_input is not None:
        if "stdin" in kwargs:
            raise ValueError("stdin and input arguments may not both be used.")
        kwargs["stdin"] = subprocess.PIPE
    return pending_input


def run_child(
    cmd: Sequence[str],
    *,
    timeout: float,
    cancelled: Callable[[], bool] = _never,
    on_start: Optional[Callable[[int], None]] = None,
    **popen_kwargs,
) -> subprocess.CompletedProcess:
    """Run ``cmd`` as ``subprocess.run(cmd, timeout=timeout, **popen_kwargs)``
    would, and end it when ``cancelled()`` answers true.

    ``check``, ``capture_output`` and ``input`` are taken as
    ``subprocess.run`` takes them; every other keyword goes to
    ``subprocess.Popen``. The child always starts in a session of its own,
    because a cancel and a timeout signal its process group:
    ``start_new_session=False`` raises ``ValueError``.

    ``on_start`` is given the child's process id once, as soon as it runs; a
    child whose ``on_start`` raises is ended and the exception goes on.

    Returns a ``CompletedProcess``; raises ``CalledProcessError`` for a
    non-zero exit when ``check`` is true, ``TimeoutExpired`` after
    ``timeout`` seconds (the child's process group killed), and
    ``BundleCancelled`` on a cancel, asked before the start and every
    ``POLL_S`` seconds while the child runs.
    """
    check = popen_kwargs.pop("check", False)
    pending_input = _as_popen_takes_them(popen_kwargs)

    if cancelled():
        raise BundleCancelled()

    deadline = time.monotonic() + timeout
    proc = subprocess.Popen(cmd, **popen_kwargs)
    try:
        if on_start is not None:
            on_start(proc.pid)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _signal_group(proc, getattr(signal, "SIGKILL", signal.SIGTERM))
                stdout, stderr = proc.communicate()
                raise subprocess.TimeoutExpired(
                    proc.args, timeout, output=stdout, stderr=stderr)
            # The input goes with the first call; a later call carries on
            # writing what is left of it.
            chunk, pending_input = pending_input, None
            try:
                stdout, stderr = proc.communicate(
                    chunk, timeout=min(POLL_S, remaining))
                break
            except subprocess.TimeoutExpired:
                pass
            if cancelled():
                _end(proc, CHILD_GRACE_S)
                raise BundleCancelled()
    except BaseException:
        # As subprocess.run does on any exception (KeyboardInterrupt
        # included): the child does not outlive the call.
        if proc.poll() is None:
            _signal_group(proc, getattr(signal, "SIGKILL", signal.SIGTERM))
            proc.wait()
        raise
    finally:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()

    returncode = proc.returncode
    if check and returncode:
        raise subprocess.CalledProcessError(
            returncode, proc.args, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(proc.args, returncode, stdout, stderr)
