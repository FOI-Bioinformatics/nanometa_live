"""Dash components of the QC tab rendered from the QC views (``qc_render``).

Ported from the tests of ``_build_stage_strip`` and its slot builder in
tests/test_qc_tab_helpers.py, which plan 3c Task 10 removed: the strip is
now built by ``viewmodels/qc.build_stage_strip`` and laid out here, and
Dash keeps its own colour for each level.
"""
import pytest
from dash import html

from nanometa_live.app.components import organism_components
from nanometa_live.app.tabs.qc_render import (
    WAITING_FOR_DATA,
    render_guidance,
    render_stage_strip,
    table_row_data,
    time_line,
)
from nanometa_live.viewmodels.qc import NO_GUIDANCE, build_guidance, build_stage_strip
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
)
from nanometa_live.viewmodels.qc_inputs import QcInputs
from nanometa_live.viewmodels.qc_table import QcTable

pytestmark = pytest.mark.unit


def _inputs(**kw):
    base = dict(fastp_payloads=(), seqkit=None, classified=None,
                unclassified=None)
    base.update(kw)
    return QcInputs(**base)


def _strip(inputs, amplicon=False, at=None):
    return render_stage_strip(build_stage_strip(inputs, amplicon=amplicon,
                                                data_changed_at=at))


def test_without_a_pre_filter_count_the_first_box_is_reads_processed():
    """Chopper and SeqKit record no pre-filter count, so the first box
    shows the count that entered classification instead of N/A."""
    strip = _strip(_inputs(seqkit={"total_reads": 900}, classified=800,
                           unclassified=100))
    text = str(strip.children)
    assert "READS PROCESSED" in text
    assert "900" in text
    assert "Pre-filter count not recorded by this QC tool" in text


def test_before_any_output_the_box_awaits_it():
    strip = _strip(_inputs())
    text = str(strip.children)
    assert "READS PROCESSED" in text
    assert "Awaiting QC output" in text
    # A count that was not measured reads the mark and is marked so.
    slot = strip.children[-1].children[0]
    assert slot.children[1].children == "--"
    assert "stage-strip-count--unavailable" in slot.children[1].className


def test_the_removed_share_is_computed():
    strip = _strip(_inputs(fastp_stats={"total_reads_before": 1000,
                                        "total_reads_after": 900},
                           classified=800, unclassified=100))
    assert "10.0% removed" in str(strip.children)
    assert "RAW READS" in str(strip.children)


def test_the_classification_rate_takes_dashs_colour_of_its_level():
    # 900/1000 = 90% >= the long-read good band (80).
    strip = _strip(_inputs(classified=900, unclassified=100))
    assert "stage-strip-delta--green" in str(strip.children)
    assert "90.0%" in str(strip.children)
    # 60%: fair in long-read mode, good in amplicon mode.
    inputs = _inputs(classified=600, unclassified=400)
    assert "stage-strip-delta--amber" in str(_strip(inputs).children)
    assert "stage-strip-delta--green" in str(_strip(inputs, True).children)
    assert "stage-strip-delta--red" in str(
        _strip(_inputs(classified=10, unclassified=90)).children)
    assert "stage-strip-delta--muted" in str(_strip(_inputs()).children)


def test_the_strip_is_dated_by_the_data_not_the_render():
    """C8: the time line is the time the results last changed."""
    stamp = 1_764_400_000.0
    strip = _strip(_inputs(classified=1, unclassified=1), at=stamp)
    assert strip.children[0].children == time_line(stamp)
    assert time_line(stamp).startswith("Last updated ")
    assert "Last updated" not in str(_strip(_inputs()).children)


def test_without_a_strip_it_waits_for_data():
    strip = render_stage_strip(None)
    assert WAITING_FOR_DATA in str(strip.children)


def test_guidance_renders_its_tone():
    assert render_guidance(NO_GUIDANCE) == ""
    good = render_guidance(build_guidance(_inputs(classified=900,
                                                  unclassified=1000)))
    assert isinstance(good.children[2], html.Span)
    assert "check-circle-fill" in good.children[0].className


def test_the_card_colours_cover_every_level():
    """The cards colour exactly the view's four levels."""
    levels = {LEVEL_GOOD, LEVEL_FAIR, LEVEL_POOR, LEVEL_NOT_MEASURED}
    assert set(organism_components._LEVEL_STYLES) == levels
    assert set(organism_components._ACCENTS) == levels


def test_an_empty_table_has_no_rows():
    assert table_row_data(QcTable(state="empty", message="", rows=())) == []
