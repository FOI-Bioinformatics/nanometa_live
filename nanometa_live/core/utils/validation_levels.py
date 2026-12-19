"""When a validation result counts as verified, and the word of its badge.

The numbers are those of ``ValidationResult.determine_status``, the one rule
that decides a result's status. The Validation page shows that status; the
badges of the Organisms page and the result of an on-demand validation show
the same status in their own words (``badge_level``), and the legends that
explain those words are built from the same numbers.
"""

from __future__ import annotations

#: A result is confirmed from this many percent of reads validated ...
VALIDATED_RATE = 80.0

#: ... with at least this mean identity in percent ...
MIN_IDENTITY_FOR_CONFIRMED = 90.0

#: ... and at least this many validated reads, whatever the percentages say.
#: Mirrors the dashboard's low-read-floor doctrine: a detection resting on a
#: handful of reads is reported, but not as a confirmation.
MIN_READS_FOR_CONFIRMED = 10

#: A rate at or above this is partial; so is a higher one that lacks the
#: identity or the reads.
PARTIAL_RATE = 50.0


def subsample_clause(available, checked) -> str:
    """The words that say a BLAST check was of a random subsample: the
    reads it was given (``available``) beside those it checked. Empty when
    it checked every read, or ``available`` is not recorded.

    nanometanf checks at most ``blast_max_reads`` reads per task (500 by
    default), because BLAST against a large reference costs about a second
    per read; the share and the read counts are then of the subsample.
    """
    try:
        available, checked = int(available or 0), int(checked or 0)
    except (TypeError, ValueError):
        return ""
    if checked <= 0 or available <= checked:
        return ""
    return f", a random subsample of {available:,}"


#: The words of the BLAST badge for each level, as the Organisms page shows
#: them (``no_data`` is the badge's "Not Verified"). The view model's badges
#: and the legend below both take them from here.
BLAST_LEVEL_LABELS = {"validated": "BLAST Verified", "partial": "Partial Match",
                      "failed": "Low Match", "no_data": "Not Verified"}


#: The badge level of each status of the Validation page
#: (``ValidationResult.status_display``). A check that failed measured
#: nothing, so its badge says so and not that the organism was not found.
_LEVEL_OF_STATUS = {"confirmed": "validated", "partial": "partial",
                    "low": "failed", "no_data": "no_data", "failed": "no_data"}


def badge_level(status: str) -> str:
    """The badge level (a key of ``BLAST_LEVEL_LABELS``) of a result whose
    status on the Validation page is ``status``."""
    return _LEVEL_OF_STATUS.get(status, "no_data")


def _pct(value: float) -> str:
    return f"{value:g}"


def _at_most(level: str) -> str:
    """Why a rate of 80% or more can read as no more than ``level``."""
    return (f"under {MIN_READS_FOR_CONFIRMED} verified reads or "
            f"{_pct(MIN_IDENTITY_FOR_CONFIRMED)}% identity, {level} at most")


def validation_legend(all_capitalised: bool = True) -> str:
    """The colour legend shown beside the BLAST badge.

    The tooltip capitalises every colour name ("Green = 80%+ verified,
    Amber = 50-80%, Red = <50%"); the help line capitalises only the first.
    Both end with what keeps a higher rate from being green.
    """
    v, p = _pct(VALIDATED_RATE), _pct(PARTIAL_RATE)
    amber, red = ("Amber", "Red") if all_capitalised else ("amber", "red")
    return (f"Green = {v}%+ verified, {amber} = {p}-{v}%, {red} = <{p}%; "
            f"{_at_most('amber')}")


def validation_label_legend() -> str:
    """The legend of the BLAST badges worded by badge label, with no colour.

    The React page tells the levels apart by word and icon, so its legend
    names the words the badges show; the numbers are the same thresholds as
    ``validation_legend``'s.
    """
    v, p = _pct(VALIDATED_RATE), _pct(PARTIAL_RATE)
    labels = BLAST_LEVEL_LABELS
    return (f"{labels['validated']} = {v}%+ of reads verified, "
            f"{labels['partial']} = {p}-{v}%, {labels['failed']} = below {p}%; "
            f"{_at_most(labels['partial'])}")
