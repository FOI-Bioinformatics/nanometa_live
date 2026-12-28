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

from nanometa_live.app.tabs.dashboard_helpers import _classify_dangerous
from nanometa_live.core.utils.attribution import PER_SAMPLE_DISCOVERY_FLOOR
from nanometa_live.core.workflow.acknowledgements import (
    LOG_UNREADABLE, Acknowledgement, AckLog, belongs, latest, read_log,
)

#: The levels the template's decision banner counts for ACTION REQUIRED.
_HIGH_PRIORITY = ("critical", "high")

NOT_DETERMINED = ("Which alerts the Dashboard showed could not be determined, "
                  "so no organism is named as not acknowledged.")
NOTHING_SCREENED = ("This report screened no organisms, so it cannot say "
                    "which alerts were not acknowledged.")
#: Why a record has no reads of this report.
NO_LONGER_WATCHED = ("No longer on the watchlist when this report was made: "
                     "{names}.")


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

    ``missing`` names the Dashboard's ACTION REQUIRED alerts without an
    acknowledgement, "X or Y" where the database cannot tell two organisms
    apart. ``note`` says what could not be read or determined, and which
    organisms of the decision banner had no alert to acknowledge;
    ``read_at`` is when the log was read, in local time.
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


def _alert_name(alert: Mapping[str, Any]) -> str:
    """The alert's organism, with the others its database node may be."""
    return " or ".join([alert["name"], *(alert.get("ambiguous_with") or ())])


def _no_alert_notes(watched_results: Sequence[Mapping[str, Any]],
                    alerts: Sequence[Mapping[str, Any]],
                    hits: Sequence[Mapping[str, Any]], log: AckLog
                    ) -> List[str]:
    """Sentences on the organisms the banner counts that had no alert to
    acknowledge. The reason is given only where it is certain; an organism
    with a record had an alert when it was made, and is not mentioned."""
    few: List[str] = []
    other: List[str] = []
    notes: List[str] = []
    for row in filter(_high_priority, watched_results):
        name = row["name"]
        if (any(_is_alert_of(hit, row) for hit in hits)
                or latest(log, **_identity(row))):
            continue
        leading = next((a for a in alerts if _is_alert_of(a, row)), None)
        if leading is not None:
            notes.append(
                f"The Dashboard showed {name} under {leading['name']} "
                f"({leading['threat_level']}), which cannot be acknowledged "
                f"there.")
        elif (row.get("reads") or 0) < PER_SAMPLE_DISCOVERY_FLOOR:
            few.append(name)
        else:
            other.append(name)
    reason = f" (fewer than {PER_SAMPLE_DISCOVERY_FLOOR} reads)"
    for names, why in ((few, reason), (other, "")):
        if names:
            notes.append(
                f"The Dashboard showed no alert for {', '.join(names)}{why}, "
                f"so {'it' if len(names) == 1 else 'they'} could not be "
                f"acknowledged there.")
    return notes


def _is_alert_of(alert: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Whether the alert is of the row's entry, or names it as one of the
    organisms its database node may be."""
    return ((alert.get("taxid"), alert.get("db_taxid"))
            == (row.get("taxid"), row.get("db_taxid"))
            or row["name"] in (alert.get("ambiguous_with") or ()))


def _unwatched_notes(rows: Sequence[AckRow]) -> List[str]:
    names = dict.fromkeys(row.name for row in rows if row.reads_now is None)
    return [NO_LONGER_WATCHED.format(names=", ".join(names))] if names else []


def _skipped_notes(skipped: int) -> List[str]:
    if not skipped:
        return []
    lines = "1 line" if skipped == 1 else f"{skipped} lines"
    return [f"{lines} of the acknowledgement log could not be read."]


def acknowledgement_section(results_dir: str,
                            watched_results: Sequence[Mapping[str, Any]], *,
                            alerts: Optional[Sequence[Mapping[str, Any]]],
                            now: datetime) -> Optional[AckSection]:
    """The section, or None when there is nothing to state: no high-priority
    detection and nothing in the log.

    ``alerts`` are the Dashboard's on the report's data
    (``dashboard_alerts``), None when they could not be determined.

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
    hits = sum(_classify_dangerous(list(alerts or ())), [])
    if not (hits or alerts is None or log.records or log.skipped
            or any(map(_high_priority, watched_results))):
        return None
    rows = tuple(AckRow(
        name=ack.name, time=ack.time.astimezone(), reads_then=ack.reads,
        reads_now=_reads_now(ack, watched_results), made_in=ack.made_in)
        for ack in log.records)
    notes = _skipped_notes(log.skipped)
    if not watched_results:
        notes.append(NOTHING_SCREENED)
    else:
        notes += _unwatched_notes(rows)
        notes += ([NOT_DETERMINED] if alerts is None else
                  _no_alert_notes(watched_results, alerts, hits, log))
    return AckSection(
        rows=rows,
        missing=tuple(_alert_name(hit) for hit in hits
                      if latest(log, **_identity(hit)) is None),
        note=" ".join(notes) or None, read_at=read_at)


def summary_of(section: Optional[AckSection]) -> Dict[str, Any]:
    """The section as ``summary.json`` holds it, times as ISO 8601 with their
    zone; empty lists when the report has no such section."""
    if section is None:
        return {"rows": [], "missing": [], "note": None}
    return {"rows": [{**asdict(row), "time": row.time.isoformat()}
                     for row in section.rows],
            "missing": list(section.missing), "note": section.note}
