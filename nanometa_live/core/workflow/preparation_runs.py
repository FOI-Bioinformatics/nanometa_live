"""Preparation runs under the installation's lock, with their records.

One definition, for every place that runs preparation: Dash's background
workers (holder ``dash``) and the ``/v2`` jobs (holder ``v2``). A run takes
the installation's preparation lock (``preparation_lock``; a second start is
refused at once with the holder's sentence, never queued), calls
``MobileLabPreparer.run_stage`` or ``run_all`` and writes each record to the
project's records file as it is produced. An action that is not a stage (a
one-row download, a delete, an import) takes the lock through ``locked``
and writes no record.

``cancelled`` is asked between stages; a stage that never started because a
cancel came first leaves no record, one that started and was cancelled
leaves its ``cancelled`` record (ruling R3).

Imported by Dash, so it imports no pydantic and nothing from ``api/``.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, List, Optional, Sequence

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.preparation_records import (
    PrepStage, StageRecord)
from nanometa_live.core.workflow.preparation_state import (
    PreparationBusy, preparation_lock, write_record)

logger = logging.getLogger(__name__)


def _never() -> bool:
    return False


@dataclass
class StageRun:
    """The records of one run, or the sentence that refused it."""
    records: List[StageRecord] = field(default_factory=list)
    busy: Optional[str] = None


_held = threading.local()


@contextlib.contextmanager
def holding(config, holder: str, what: str) -> Iterator[None]:
    """Hold the installation's preparation lock as ``holder`` for the block.

    Re-entrant within one thread: Dash's wizard Run All holds it for the
    whole run, and each step it runs asks for it again (a second ``flock`` on
    a new descriptor would refuse this very process). Raises
    ``PreparationBusy`` at once when another holder has it."""
    if getattr(_held, "depth", 0):
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    data_dir = NanometaPaths.from_config(dict(config or {})).data_dir
    with preparation_lock(data_dir, holder, what):
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0


def record_writer(config) -> Callable[[StageRecord], None]:
    """Write a record to the project's records file; a failed write is
    logged and does not end the run."""
    folder = NanometaPaths.from_config(dict(config or {})).project_state

    def write(record: StageRecord) -> None:
        try:
            write_record(folder, record)
        except OSError as exc:
            logger.warning("The %s record was not saved: %s", record.stage,
                           type(exc).__name__)
    return write


def make_preparer(config, watchlist_entries=None, progress_callback=None):
    """The engine for ``config``. Looked up on its module at call time, so a
    stand-in replaces it."""
    from nanometa_live.core.workflow import mobile_lab_preparer
    return mobile_lab_preparer.MobileLabPreparer(
        config=dict(config or {}), progress_callback=progress_callback,
        watchlist_entries=watchlist_entries)


def run_stages(config, stages: Sequence[PrepStage], *, holder: str, what: str,
               watchlist_entries=None, progress_callback=None,
               skip_existing: bool = False,
               cancelled: Callable[[], bool] = _never) -> StageRun:
    """Run ``stages`` in order under the lock; a failed or cancelled stage,
    or a cancel between stages, stops the rest. Each record is written as it
    is produced."""
    write = record_writer(config)
    try:
        with holding(config, holder, what):
            preparer = make_preparer(config, watchlist_entries,
                                     progress_callback)
            done: List[StageRecord] = []
            for stage in stages:
                if cancelled():
                    break
                record = preparer.run_stage(stage, skip_existing=skip_existing,
                                            cancelled=cancelled)
                write(record)
                done.append(record)
                if record.level in ("failed", "cancelled"):
                    break
            return StageRun(done)
    except PreparationBusy as busy:
        return StageRun(busy=busy.sentence)


def run_all_stages(config, *, holder: str, what: str, skip_existing: bool,
                   watchlist_entries=None, progress_callback=None,
                   cancelled: Callable[[], bool] = _never) -> StageRun:
    """``run_all`` under the lock, each record written as it is produced."""
    try:
        with holding(config, holder, what):
            preparer = make_preparer(config, watchlist_entries,
                                     progress_callback)
            return StageRun(preparer.run_all(skip_existing=skip_existing,
                                             cancelled=cancelled,
                                             on_record=record_writer(config)))
    except PreparationBusy as busy:
        return StageRun(busy=busy.sentence)


def locked(config, holder: str, what: str, work: Callable[[], Any],
           on_busy: Callable[[str], Any]) -> Any:
    """``work()`` under the lock (an action that is not a stage), or
    ``on_busy(sentence)`` when another preparation runs."""
    try:
        with holding(config, holder, what):
            return work()
    except PreparationBusy as busy:
        return on_busy(busy.sentence)
