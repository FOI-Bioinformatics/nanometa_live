"""The exports of this process, by export id (plan 4c, decision 10).

``GET /exports/{export_id}/report.html`` serves the ``report.html`` an
export wrote. The job manager drops a job's record 10 minutes after it ends,
so the download is looked up here instead: one record per export, at most
``EXPORTS_MAX``, the oldest dropped first. A server restart forgets every
export: a finished report stays in its folder, and the outcome of an export
that was running at the restart is unknown (``UNKNOWN_EXPORT``).

Each record holds the job that writes the export, the folder the operator
chose and, once the job has written it, the export's own subfolder
(``nanometa_report_<stamp>``). The subfolder is made by the job, so it is
recorded after the record is added (``attach``). When the job ends it
records its state and the full sentence (``end``): the folder and the
reason, which ``GET /exports/{id}`` serves to this machine only, while the
job's outcome, readable by any page, names neither (ruling 7).

A run boundary does not clear the registry: the download lives as long as
the process (decision 10, ruling 6). Only the perf harness's cold reset does.

Standard library only: the perf harness's reset imports it, and the Dash
app must start where fastapi and pydantic are absent. ``clear_all_loader_caches``
does not reset it (ruling 6). ``api/exports.py`` re-exports the names.
"""

from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

#: The most exports remembered; the oldest is dropped first.
EXPORTS_MAX = 20


@dataclass
class _Export:
    job_id: str
    base: Path
    #: The subfolder holding ``report.html``, once the job has written it.
    report_folder: Optional[Path] = None
    #: The job's final state and full sentence, once it has ended.
    state: Optional[str] = None
    sentence: Optional[str] = None


@dataclass(frozen=True)
class ExportRecord:
    """One export as ``GET /exports/{id}`` reads it."""
    job_id: str
    report_folder: Optional[Path]
    #: None while the job has not ended (its state is the job manager's).
    state: Optional[str]
    sentence: Optional[str]


class ExportRegistry:
    """Export id to the export's job and folders, at most ``max_entries``."""

    def __init__(self, max_entries: int = EXPORTS_MAX) -> None:
        self._max = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._exports: "OrderedDict[str, _Export]" = OrderedDict()

    def add(self, folder: Path, job_id: str) -> str:
        """Record an export to the chosen ``folder`` written by ``job_id``;
        returns its new export id (``secrets.token_urlsafe(16)``)."""
        export_id = secrets.token_urlsafe(16)
        with self._lock:
            self._exports[export_id] = _Export(job_id=str(job_id),
                                               base=Path(folder))
            while len(self._exports) > self._max:
                self._exports.popitem(last=False)
        return export_id

    def attach(self, export_id: str, report_folder: Path) -> None:
        """Record the subfolder the export's job wrote. An id no longer held
        (dropped, or the registry was reset meanwhile) is ignored."""
        with self._lock:
            record = self._exports.get(export_id)
            if record is not None:
                record.report_folder = Path(report_folder)

    def end(self, export_id: str, state: str, sentence: str) -> None:
        """Record how the export's job ended and its full sentence."""
        with self._lock:
            record = self._exports.get(export_id)
            if record is not None:
                record.state, record.sentence = state, sentence

    def record(self, export_id: str) -> Optional[ExportRecord]:
        """The export ``export_id``, or None for an id not held."""
        with self._lock:
            r = self._exports.get(export_id)
            if r is None:
                return None
            return ExportRecord(job_id=r.job_id, report_folder=r.report_folder,
                                state=r.state, sentence=r.sentence)

    def known(self, export_id: str) -> bool:
        with self._lock:
            return export_id in self._exports

    def folder(self, export_id: str) -> Optional[Path]:
        """The subfolder holding the export's ``report.html``, or None while
        the job has not written it (or for an id not held)."""
        with self._lock:
            record = self._exports.get(export_id)
            return None if record is None else record.report_folder

    def __len__(self) -> int:
        with self._lock:
            return len(self._exports)

    def clear(self) -> None:
        with self._lock:
            self._exports.clear()


_registry = ExportRegistry()


def get_export_registry() -> ExportRegistry:
    """The registry of this process."""
    return _registry


def reset_export_registry() -> None:
    """Forget every export: the perf harness's cold reset
    (``scripts/perf/instrument.reset_caches``) and tests. Not a run
    boundary: ``clear_all_loader_caches`` keeps the registry (ruling 6)."""
    _registry.clear()
