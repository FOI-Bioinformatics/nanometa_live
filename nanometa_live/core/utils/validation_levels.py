"""At which rates a BLAST validation counts as validated, partial or failed.

One definition for the Organisms tab: the badge status read from disk, the
on-demand results card, the button colour and the sentences that explain the
colours all take their numbers from here. The Validation tab's
``ValidationResult.determine_status`` is a different rule (it also requires
a mean identity) and is not built on these.
"""

from __future__ import annotations

from numbers import Real
from typing import Optional

#: A rate at or above this many percent of reads validated is "validated".
VALIDATED_RATE = 80.0

#: A rate at or above this (and below ``VALIDATED_RATE``) is "partial".
PARTIAL_RATE = 50.0


def validation_level(rate: Optional[float], has_data: bool) -> str:
    """Return ``validated``, ``partial``, ``failed`` or ``no_data``.

    ``has_data`` is False when nothing was validated and no result file
    exists; the rate is then not a measurement. A rate that is None, not a
    real number (a string included: no caller passes one), a ``bool`` or NaN
    is also ``no_data``: an unknown rate is not a failed validation. Any
    ``numbers.Real`` counts, numpy scalars included (numpy registers its
    integer and floating types, so a rate read from a frame classifies).
    A negative rate is ``failed`` and a rate above 100 is ``validated``.
    """
    if not has_data:
        return "no_data"
    if isinstance(rate, bool) or not isinstance(rate, Real) or rate != rate:
        return "no_data"
    if rate >= VALIDATED_RATE:
        return "validated"
    if rate >= PARTIAL_RATE:
        return "partial"
    return "failed"


def _pct(value: float) -> str:
    return f"{value:g}"


def validation_legend(all_capitalised: bool = True) -> str:
    """The colour legend shown beside the BLAST badge.

    The tooltip capitalises every colour name ("Green = 80%+ verified,
    Amber = 50-80%, Red = <50%"); the help line capitalises only the first
    ("Green = 80%+ verified, amber = 50-80%, red = <50%").
    """
    v, p = _pct(VALIDATED_RATE), _pct(PARTIAL_RATE)
    amber, red = ("Amber", "Red") if all_capitalised else ("amber", "red")
    return f"Green = {v}%+ verified, {amber} = {p}-{v}%, {red} = <{p}%"
