"""At which rates a BLAST validation counts as validated, partial or failed.

One definition for the Organisms tab: the badge status read from disk, the
on-demand results card, the button colour and the sentences that explain the
colours all take their numbers from here. The Validation tab's
``ValidationResult.determine_status`` is a different rule (it also requires
a mean identity) and is not built on these.
"""

from __future__ import annotations

from typing import Optional

#: A rate at or above this many percent of reads validated is "validated".
VALIDATED_RATE = 80.0

#: A rate at or above this (and below ``VALIDATED_RATE``) is "partial".
PARTIAL_RATE = 50.0


def validation_level(rate: Optional[float], has_data: bool) -> str:
    """Return ``validated``, ``partial``, ``failed`` or ``no_data``.

    ``has_data`` is False when nothing was validated and no result file
    exists; the rate is then not a measurement. A missing rate counts as 0.
    """
    if not has_data:
        return "no_data"
    value = 0.0 if rate is None else float(rate)
    if value >= VALIDATED_RATE:
        return "validated"
    if value >= PARTIAL_RATE:
        return "partial"
    return "failed"


def _pct(value: float) -> str:
    return f"{value:g}"


def validation_legend(capitalised: bool = True) -> str:
    """The colour legend shown beside the BLAST badge.

    ``"Green = 80%+ verified, Amber = 50-80%, Red = <50%"`` (capitalised
    colour names) in the tooltip, lower case in the help line.
    """
    v, p = _pct(VALIDATED_RATE), _pct(PARTIAL_RATE)
    names = ("Green", "Amber", "Red") if capitalised else ("green", "amber", "red")
    return f"{names[0]} = {v}%+ verified, {names[1]} = {p}-{v}%, {names[2]} = <{p}%"
