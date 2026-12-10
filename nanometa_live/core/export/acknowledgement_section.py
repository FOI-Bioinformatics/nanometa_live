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

from nanometa_live.core.export.watchlist_screen import (
    FEW_READS, NOT_A_SPECIES,
)
from nanometa_live.core.utils.attribution import PER_SAMPLE_DISCOVERY_FLOOR
from nanometa_live.core.workflow.acknowledgements import (
    LOG_UNREADABLE, Acknowledgement, AckLog, belongs, latest, read_log,
)

#: The levels the template's decision banner counts for ACTION REQUIRED.
_HIGH_PRIORITY = ("critical", "high")

#: Why the Dashboard shows no alert for a detection the banner counts, in the
#: words of the note. The floor is the one ``_species_discovery_df`` applies.
_NO_ALERT = {
    FEW_READS: f"fewer than {PER_SAMPLE_DISCOVERY_FLOOR} reads",
    NOT_A_SPECIES: "not a species or subspecies",
}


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

    ``missing`` names the organisms the decision banner counts that the
    Dashboard shows an alert for and that have no acknowledgement; the ones
    on one database node are one alert, named "X or Y". ``note`` says what of
    the log could not be read and which organisms the Dashboard shows no
    alert for; ``read_at`` is when the log was read, in local time.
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


def _high_priority(row: Mapping[str, Any]) -> bool:
    """Whether the template's ACTION REQUIRED banner counts the row; as
    there, a row without ``above_threshold`` counts."""
    return bool(row.get("detected") and row.get("above_threshold") is not False
                and row.get("threat_level") in _HIGH_PRIORITY)


def _unacknowledged(watched_results: Sequence[Mapping[str, Any]], log: AckLog
                    ) -> Tuple[Tuple[str, ...], Dict[str, List[str]]]:
    """The alerts without an acknowledgement, and the detections the
    Dashboard shows no alert for by the reason why.

    Rows with one ``detected_taxid`` are one alert on the Dashboard, under
    one of their names, so a record of any of them is a record of all.
    """
    nodes: Dict[Any, List[Mapping[str, Any]]] = {}
    for index, row in enumerate(watched_results):
        if row.get("detected"):
            node = row.get("detected_taxid")
            nodes.setdefault(("row", index) if node is None else node,
                             []).append(row)
    missing: List[str] = []
    no_alert: Dict[str, List[str]] = {}
    for rows in nodes.values():
        if not any(map(_high_priority, rows)) or any(
                latest(log, **_identity(row)) for row in rows):
            continue
        name = " or ".join(dict.fromkeys(row["name"] for row in rows))
        reason = rows[0].get("no_alert_reason")
        (no_alert.setdefault(reason, []) if reason else missing).append(name)
    return tuple(missing), no_alert


def _note(skipped: int, no_alert: Mapping[str, Sequence[str]]
          ) -> Optional[str]:
    parts = []
    if skipped:
        lines = "1 line" if skipped == 1 else f"{skipped} lines"
        parts.append(f"{lines} of the acknowledgement log could not be read.")
    for reason, names in no_alert.items():
        parts.append(
            f"The Dashboard showed no alert for {', '.join(names)} "
            f"({_NO_ALERT[reason]}), so {'it' if len(names) == 1 else 'they'} "
            f"could not be acknowledged there.")
    return " ".join(parts) or None


def acknowledgement_section(results_dir: str,
                            watched_results: Sequence[Mapping[str, Any]], *,
                            now: datetime) -> Optional[AckSection]:
    """The section, or None when there is nothing to state: no high-priority
    detection and nothing in the log.

    ``results_dir`` is the session's results folder as it is, where the
    Dashboard and ``/v2`` write the log; a newer ``analysis_*`` folder below
    it, which the loaders read the reports from, holds none. A report made of
    such a folder itself does not find the log of the folder above.

    ``watched_results`` are the report's rows, one per screened organism, and
    empty when the report is not screened: nobody is then named as not
    acknowledged. With a log that cannot be read nobody is named either.
    """
    log = read_log(results_dir)
    read_at = f"{now.astimezone():%Y-%m-%d %H:%M}"
    if log.error:
        return AckSection(rows=(), missing=(), note=LOG_UNREADABLE,
                          read_at=read_at)
    if not (any(map(_high_priority, watched_results)) or log.records
            or log.skipped):
        return None
    missing, no_alert = _unacknowledged(watched_results, log)
    return AckSection(
        rows=tuple(AckRow(
            name=ack.name, time=ack.time.astimezone(), reads_then=ack.reads,
            reads_now=_reads_now(ack, watched_results), made_in=ack.made_in)
            for ack in log.records),
        missing=missing, note=_note(log.skipped, no_alert), read_at=read_at)


def summary_of(section: Optional[AckSection]) -> Dict[str, Any]:
    """The section as ``summary.json`` holds it, times as ISO 8601 with their
    zone; empty lists when the report has no such section."""
    if section is None:
        return {"rows": [], "missing": [], "note": None}
    return {"rows": [{**asdict(row), "time": row.time.isoformat()}
                     for row in section.rows],
            "missing": list(section.missing), "note": section.note}
