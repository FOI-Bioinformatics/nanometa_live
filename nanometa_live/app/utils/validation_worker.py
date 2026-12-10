"""The background process that runs Dash's on-demand validation, seen from the
application's process (plan 4g, Task 10).

Dash starts a background callback as a process of its own, which is not a
daemon. What happened to a running validation when the application ended
depended on how it was ended (measured on macOS, 2026-12-10, both servers):
a Ctrl-C in the terminal reached it as well, and it ended its Nextflow; a
SIGTERM in full mode waited in ``multiprocess``'s exit handler until the
validation was done (minutes to hours); a SIGTERM in visualization mode left
the process and its Nextflow running without the application.

``ending_validation`` closes that: the validation is asked to cancel as the
dialog's Cancel does, so it ends Nextflow's process group and releases its
lock, and after ``STOP_WAIT_S`` the process and everything below it is killed.

Only processes this application started are ended. A validation of another
instance on the same data folder is not its to stop.
"""

from __future__ import annotations

import contextlib
import logging
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Union

from nanometa_live.app.utils.background_manager import (
    ReapingDiskcacheManager, kill_job_process)
from nanometa_live.core.workflow import process_lock
from nanometa_live.core.workflow.validation_lock import LOCK_NAME, ask_cancel

logger = logging.getLogger(__name__)

#: The background callback's name for the manager (``remote_gate.job_name``).
JOB = ("nanometa_live.app.tabs.on_demand_dialog."
       "run_on_demand_validation")
#: How long a stopping application waits for its validation: the wait the API
#: server gives a cancelled job (Nextflow has 10 s to end on SIGTERM).
STOP_WAIT_S = 15.0
#: How long a Cancel pressed before the process holds the lock is kept asked.
#: The process starts in a few seconds (it imports the application first).
CANCEL_WAIT_S = 60.0
_POLL_S = 0.1


def validation_processes(app) -> List:
    """The live processes of this application's on-demand validation: one,
    or none. It may not hold the validation lock yet."""
    manager = getattr(app, "_background_manager", None)
    if not isinstance(manager, ReapingDiskcacheManager):
        return []
    return manager.running_jobs(JOB)


def _alive(process) -> bool:
    try:
        return process.is_alive()
    except ValueError:      # closed: Dash collected its result
        return False


def cancel_process(process, data_dir: Path, wait_s: float) -> bool:
    """Ask the validation ``process`` runs to stop, as soon as it holds the
    lock, and wait for the process to end. False when it has not ended after
    ``wait_s``."""
    deadline = time.monotonic() + wait_s
    asked = False
    while _alive(process):
        if time.monotonic() >= deadline:
            return False
        if not asked:
            held = process_lock.current(Path(data_dir) / LOCK_NAME)
            if held is not None and held.get("pid") == process.pid:
                asked = ask_cancel(data_dir)
        time.sleep(_POLL_S)
    return True


def cancel_when_started(app, data_dir: Path) -> bool:
    """Cancel a validation whose process does not hold the lock yet, without
    waiting for it. False when this application runs none."""
    processes = validation_processes(app)
    for process in processes:
        threading.Thread(target=cancel_process,
                         args=(process, data_dir, CANCEL_WAIT_S),
                         name="nanometa-validation-cancel", daemon=True).start()
    return bool(processes)


def _end(process, data_dir: Path) -> None:
    if not cancel_process(process, data_dir, STOP_WAIT_S):
        logger.warning("The on-demand validation did not end within %.0f s of "
                       "the cancel; its process is killed", STOP_WAIT_S)
        kill_job_process(process)


@contextlib.contextmanager
def ending_validation(app, data_dir: Union[Path, Callable[[], Path]]
                      ) -> Iterator[None]:
    """Cancel this application's validation, if one runs, on entry, and wait
    for its end on exit: at most ``STOP_WAIT_S`` from the entry, shared with
    what the block does."""
    threads: List[threading.Thread] = []
    try:
        processes = validation_processes(app)
        if processes:
            logger.info("Stopping: cancelling the running on-demand "
                        "validation")
            folder = data_dir() if callable(data_dir) else data_dir
            # Not daemons: an interrupted wait still ends the validation
            # before the interpreter does.
            threads = [threading.Thread(target=_end, args=(process, folder),
                                        name="nanometa-validation-stop")
                       for process in processes]
            for thread in threads:
                thread.start()
    except Exception:
        logger.exception("The on-demand validation could not be cancelled")
    try:
        yield
    finally:
        for thread in threads:
            thread.join()


@contextlib.contextmanager
def sigterm_as_exit() -> Iterator[None]:
    """Turn a SIGTERM during the block into ``SystemExit``, so that what
    follows the block runs. Only where no handler is installed (Werkzeug in
    visualization mode): the full mode has one, and uvicorn its own."""
    previous: Optional[object] = None
    installed = (threading.current_thread() is threading.main_thread()
                 and signal.getsignal(signal.SIGTERM) is signal.SIG_DFL)
    if installed:
        previous = signal.signal(
            signal.SIGTERM, lambda sig, _frame: sys.exit(128 + sig))
    try:
        yield
    finally:
        if installed:
            signal.signal(signal.SIGTERM, previous)
