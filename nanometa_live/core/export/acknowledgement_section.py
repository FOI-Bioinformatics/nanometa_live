"""The report's section "Alert acknowledgements" (plan 4g, decisions 8, 9).

Lists every line of the run's acknowledgement log, the record the Dashboard
reads (``core/workflow/acknowledgements.py``), beside the reads of this
report, and names the high-priority organisms without one. It decides nothing
else: the report's banner, its counts and its table of watched organisms are
the same with and without acknowledgements.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.workflow.acknowledgements import (
    LOG_UNREADABLE, Acknowledgement, belongs, latest, read_log,
)

#: The levels the template's decision banner counts for ACTION REQUIRED.
_HIGH_PRIORITY = ("critical", "high")


@dataclass(frozen=True)
class AckRow:
    """One acknowledgement. ``time`` is in this machine's zone.

    ``reads_now`` is what this report counted for the organism: 0 when it
    looked for the organism and found no read, None when it did not look (the
    report is not screened, or the organism is no longer watched).
    """
    name: str
    time: datetime
    reads_then: int
    reads_now: Optional[int]
    made_in: str


@dataclass(frozen=True)
class AckSection:
    """The acknowledgements in the order they were made.

    ``missing`` names the organisms the decision banner counts that have no
    acknowledgement. ``note`` says what of the log could not be read;
    ``read_at`` is when it was read, in local time.
    """
    rows: Tuple[AckRow, ...]
    missing: Tuple[str, ...]
    note: Optional[str]
    read_at: str


def _identity(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {"name": row.get("name") or "", "taxid": row.get("taxid"),
            "db_taxid": row.get("db_taxid")}


def _reads_now(ack: Acknowledgement,
               watched_results: Sequence[Mapping[str, Any]]) -> Optional[int]:
    return next((row.get("reads") for row in watched_results
                 if belongs(ack, **_identity(row))), None)


def _high_priority(watched_results: Sequence[Mapping[str, Any]]
                   ) -> List[Mapping[str, Any]]:
    """The detections the template's ACTION REQUIRED banner counts; as there,
    a row without ``above_threshold`` counts."""
    return [row for row in watched_results
            if row.get("detected") and row.get("above_threshold") is not False
            and row.get("threat_level") in _HIGH_PRIORITY]


def _skipped_note(skipped: int) -> Optional[str]:
    if not skipped:
        return None
    lines = "1 line" if skipped == 1 else f"{skipped} lines"
    return f"{lines} of the acknowledgement log could not be read."


def acknowledgement_section(results_dir: str,
                            watched_results: Sequence[Mapping[str, Any]], *,
                            now: datetime) -> Optional[AckSection]:
    """The section, or None when there is nothing to state: no high-priority
    detection and nothing in the log.

    ``watched_results`` are the report's rows, one per screened organism, and
    empty when the report is not screened: nobody is then named as not
    acknowledged. With a log that cannot be read nobody is named either.
    """
    log = read_log(results_dir)
    read_at = f"{now.astimezone():%Y-%m-%d %H:%M}"
    if log.error:
        return AckSection(rows=(), missing=(), note=LOG_UNREADABLE,
                          read_at=read_at)
    expected = _high_priority(watched_results)
    if not (expected or log.records or log.skipped):
        return None
    return AckSection(
        rows=tuple(AckRow(
            name=ack.name, time=ack.time.astimezone(), reads_then=ack.reads,
            reads_now=_reads_now(ack, watched_results), made_in=ack.made_in)
            for ack in log.records),
        missing=tuple(row["name"] for row in expected
                      if latest(log, **_identity(row)) is None),
        note=_skipped_note(log.skipped), read_at=read_at)


def summary_of(section: Optional[AckSection]) -> Dict[str, Any]:
    """The section as ``summary.json`` holds it, times as ISO 8601 with their
    zone; empty lists when the report has no such section."""
    if section is None:
        return {"rows": [], "missing": [], "note": None}
    return {"rows": [{**asdict(row), "time": row.time.isoformat()}
                     for row in section.rows],
            "missing": list(section.missing), "note": section.note}
