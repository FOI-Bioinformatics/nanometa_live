"""The validation badges of the Organisms page.

Which result an organism's card shows, and its words: a badge per method
with the status word or the share, the reads it rests on and, for a result
made on demand, when that was. Dash and the HTTP API render these badges;
``organisms.py`` puts them on the rows.
"""
from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.parsers.pair_files import PUBLISH_DELAY_S, written_at
from nanometa_live.core.utils.validation_levels import (
    BLAST_LEVEL_LABELS, subsample_clause)
from nanometa_live.core.workflow.on_demand_helpers import CheckRecord

_BADGE_LEVELS = ("validated", "partial", "failed", "no_data")
_BLAST_LABELS = BLAST_LEVEL_LABELS


@dataclass(frozen=True)
class ValidationBadge:
    """One method's validation badge: its level and today's texts.

    For a BLAST-only result ``label`` is the badge word ("BLAST Verified");
    beside a minimap2 result each method shows its rate as ``label`` ("64%"
    or "N/A") and ``method`` names it. The detail of a result made on demand
    ends with when that was.
    """
    method: str
    level: str
    label: str
    detail: str


def _number(value: Any) -> float:
    """A badge figure as a number; a missing figure is 0, as the badge's
    ``.get(..., 0)`` default makes it."""
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _share(rate: Any, total: Any) -> Tuple[str, str]:
    """The share verified and the reads it is of; "--" for both where the
    files did not say how many reads were checked."""
    total = int(_number(total))
    return (f"{_number(rate):.0f}%", f"{total:,}") if total else ("--", "--")


def _blast_only_badge(data: Mapping[str, Any]) -> ValidationBadge:
    status = data.get("status", "no_data")
    level = status if status in _BADGE_LEVELS else "no_data"
    if status == "no_data":
        detail = "BLAST validation not available"
    else:
        share, total = _share(data.get("validation_rate"),
                              data.get("total_reads"))
        clause = subsample_clause(data.get("reads_available"),
                                  data.get("total_reads"))
        detail = (f"{share} verified "
                  f"({int(_number(data.get('validated_reads'))):,} of "
                  f"{total} reads{clause})")
    return ValidationBadge(method="BLAST", level=level,
                           label=_BLAST_LABELS[level], detail=detail)


def _method_badge(method: str, status: Any, rate: Any, validated: Any,
                  total: Any, avg_mapq: Any = 0,
                  available: Any = None) -> ValidationBadge:
    """One method's badge beside another's (``ValidationBadge`` today)."""
    level = status if status in _BADGE_LEVELS else "no_data"
    if status == "no_data":
        return ValidationBadge(method=method, level=level, label="N/A",
                               detail=f"{method} validation not available")
    clause = subsample_clause(available, total)
    label, total = _share(rate, total)
    detail = f"{label} ({int(_number(validated)):,}/{total}{clause})"
    if method == "minimap2" and _number(avg_mapq) > 0:
        detail += f" MapQ:{_number(avg_mapq):.0f}"
    return ValidationBadge(method=method, level=level, label=label,
                           detail=detail)


def validation_badges(data: Optional[Mapping[str, Any]]
                     ) -> Tuple[ValidationBadge, ...]:
    """The badges of one organism's validation result.

    None or an empty result gives no badge. A result with minimap2 figures
    gives a BLAST and a minimap2 badge; otherwise one BLAST badge.
    """
    if not data:
        return ()
    if data.get("minimap2_validated_reads") is None:
        return (_blast_only_badge(data),)
    return (
        _method_badge("BLAST", data.get("status", "no_data"),
                      data.get("validation_rate", 0),
                      data.get("validated_reads", 0),
                      data.get("total_reads", 0),
                      available=data.get("reads_available")),
        _method_badge("minimap2", data.get("minimap2_status", "no_data"),
                      data.get("minimap2_validation_rate", 0),
                      data.get("minimap2_validated_reads", 0),
                      data.get("minimap2_total_reads",
                               data.get("total_reads", 0)),
                      data.get("minimap2_avg_mapq", 0)),
    )


@dataclass(frozen=True)
class OrganismValidation:
    """The validation results of one view, by report taxid
    (``load_blast_validation_data``; empty when confirmation testing is
    off), and the checks made on demand (``on_demand_checks``) in
    ``main_dir``."""
    results: Mapping[int, Mapping[str, Any]]
    checks: Mapping[int, CheckRecord]
    main_dir: str = ""

    def of(self, taxids: Sequence[int]) -> Tuple[ValidationBadge, ...]:
        """The badges of the first of ``taxids`` with a result."""
        taxid = next((t for t in taxids if t in self.results), None)
        badges = validation_badges(self.results.get(taxid))
        check = self.checks.get(taxid)
        if check is None or not badges:
            return badges
        made = f"{check.time.astimezone():%Y-%m-%d %H:%M}"
        # A run continued after the check rewrites its result files; the
        # figures are then the run's. The check is recorded last, so its own
        # files are older than the record.
        until = check.time.timestamp() + PUBLISH_DELAY_S
        return tuple(
            replace(b, detail=f"{b.detail}. Checked on demand {made}.")
            if b.method.lower() in check.methods and b.level != "no_data"
            and written_at(self.main_dir, self.results[taxid].get("sample", ""),
                           taxid, b.method.lower()) <= until
            else b for b in badges)

    def measured(self, taxid: int) -> Tuple[ValidationBadge, ...]:
        """``of`` one taxid, and none for a "no_data" placeholder."""
        badges = self.of((taxid,))
        return badges if any(b.level != "no_data" for b in badges) else ()
