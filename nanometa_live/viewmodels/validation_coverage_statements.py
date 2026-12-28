"""The statistics and the interpretation of one parsed coverage (plan 3f).

Plain functions with no web-framework imports, because the Dash app imports
this module. One definition for the coverage detail
(``validation_coverage_detail``), which the API serialises and Dash's
Genome Coverage sub-tab renders (``app/components/coverage_plots.py``).
Moved here from ``coverage_plots`` (Task 8, C1); the words are Dash's.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from nanometa_live.core.parsers.validation_guards import conserved_region_caveat

#: The interpretation's levels (Dash colours them success, warning, danger
#: and secondary; React per ruling 3).
LEVEL_GOOD = "good"
LEVEL_PARTIAL = "partial"
LEVEL_LOW = "low"
LEVEL_NONE = "none"
#: The name of the share of the reference covered, on the statistics and on
#: a Genome Coverage card (V14).
GENOME_COVERED = "Genome Covered"


def coverage_stat_items(coverage, concentrated: bool) -> List[Tuple[str, str, str]]:
    """The (label, value, tooltip) statistics of ``coverage`` (a
    ``CoverageData``).

    For amplicon-like coverage (reads concentrated on a short locus, e.g. a
    full-length 16S in a multi-Mb genome) the covered-region statistics lead
    and the genome-wide mean and median are dropped: "Genome Covered 0.0% /
    Avg. Depth 0.1x" as the first statistics read against a CONFIRMED status,
    and the genome-wide depths are the local depth diluted by the uncovered
    genome.
    """
    if concentrated:
        return [
            ("Covered Region", f"{coverage.covered_bp:,} bp",
             "Total reference length the reads actually cover (an amplicon / 16S "
             "locus rather than the whole genome; sums multi-copy rRNA loci)"),
            ("Depth in Region", f"{coverage.local_mean_depth:.0f}x",
             "Average depth across the covered region (ignoring the uncovered genome)"),
            ("Peak Depth", f"{coverage.max_depth:,}x",
             "Maximum depth at any single position"),
            (GENOME_COVERED, f"{coverage.breadth * 100:.2f}%",
             "Percentage of the reference genome with at least one matching "
             "sequence - expectedly low for amplicon data, which targets one locus"),
            ("Genome Size", f"{coverage.ref_length:,} bp",
             "Total length of the reference genome"),
        ]
    return [
        (GENOME_COVERED, f"{coverage.breadth * 100:.1f}%",
         "Percentage of the reference genome with at least one matching sequence"),
        ("Avg. Depth", f"{coverage.mean_depth:.1f}x",
         "Average number of sequences covering each position"),
        ("Typical Depth", f"{coverage.median_depth:.1f}x",
         "Median depth - less affected by outlier regions"),
        ("Peak Depth", f"{coverage.max_depth:,}x",
         "Maximum depth at any single position"),
        ("Genome Size", f"{coverage.ref_length:,} bp",
         "Total length of the reference genome"),
    ]


def coverage_interpretation(coverage, concentrated: bool) -> Tuple[str, str]:
    """(level, text) of the interpretation of ``coverage``.

    For concentrated coverage it judges the local region (its mean depth),
    not the genome-wide breadth, which is small by construction for an
    amplicon.
    """
    breadth_pct = coverage.breadth * 100
    if concentrated:
        local_depth = coverage.local_mean_depth
        if local_depth >= 20:
            return LEVEL_GOOD, (
                f"Focused coverage - reads concentrate on a {coverage.covered_bp:,} bp "
                f"region (consistent with an amplicon / 16S locus) at {local_depth:.0f}x "
                "depth. Whole-genome breadth is expectedly low for amplicon data."
            )
        if local_depth >= 10:
            return LEVEL_PARTIAL, (
                f"Focused coverage of a {coverage.covered_bp:,} bp region at "
                f"{local_depth:.0f}x - some support; more sequencing would strengthen it."
            )
        return LEVEL_LOW, (
            "Sparse coverage of a short region - insufficient data to confirm "
            "this species. Continue sequencing or verify with another method."
        )
    if breadth_pct >= 80 and coverage.mean_depth >= 10:
        return LEVEL_GOOD, ("Good coverage - species identification is well-supported "
                            "by the data.")
    if breadth_pct >= 50 or coverage.mean_depth >= 5:
        return LEVEL_PARTIAL, ("Partial coverage - some evidence supports this "
                               "identification, but more sequencing data would "
                               "strengthen confidence.")
    if breadth_pct > 0:
        return LEVEL_LOW, ("Low coverage - insufficient data to confirm this species. "
                           "Continue sequencing or verify with an alternative method.")
    return LEVEL_NONE, "No coverage detected for this reference genome."


def coverage_statements(coverage) -> Dict[str, Any]:
    """The statistics (label, value, tooltip), the interpretation's level and
    text, and the conserved-region caveat of ``coverage``."""
    concentrated = bool(getattr(coverage, "is_concentrated", False))
    level, text = coverage_interpretation(coverage, concentrated)
    return {
        "stats": tuple(coverage_stat_items(coverage, concentrated)),
        "interpretation_level": level,
        "interpretation_text": text,
        "caveat": conserved_region_caveat(coverage),
    }
