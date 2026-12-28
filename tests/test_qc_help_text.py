"""The QC Help dialog states what the charts and the statistic lines measure.

Correction C9 of plan 3c (docs/parity/qc.md, QC-79): the dialog said the
charts use "pre-filtered, raw" data "per batch" and listed fastp's default
filter parameters (15 bp, 40% unqualified bases, 30% complexity). The charts
draw one point and one bar per sample from fastp's reports, else SeqKit's
statistics, else the Kraken2 reports, and the read filter is the one the run
was configured with, whatever its defaults.
"""

from nanometa_live.app.layouts.qc_layout import _qc_help_modal


def _text(component) -> str:
    """Every string under ``component``, joined by spaces."""
    if component is None:
        return ""
    if isinstance(component, str):
        return component
    if isinstance(component, (list, tuple)):
        return " ".join(_text(c) for c in component)
    return _text(getattr(component, "children", None))


def test_help_states_what_the_charts_measure():
    text = " ".join(_text(_qc_help_modal()).split())
    # What the earlier text claimed and the charts do not show.
    for claim in ("pre-filtered", "raw data", "unfiltered", "in each batch",
                  "shorter than 15 bp", "more than 40%", "30% complexity",
                  "automatically removes adapters"):
        assert claim not in text, claim
    # What the charts and the lines measure.
    for statement in (
        "each point is one sample",
        "the reads and base pairs of each sample",
        "fastp's reports when they exist, else SeqKit's statistics, else the Kraken2 reports",
        "cover all samples, whatever sample is selected",
        "the read filter configured for the run",
        "not recorded",
        "recorded by fastp only",
    ):
        assert statement in text, statement
