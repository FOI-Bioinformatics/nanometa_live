"""One definition of when a result counts as verified, and of its words.

That the badge and the Validation page judge alike is
``test_badge_level_is_the_pages_status.py``.
"""

from types import SimpleNamespace

import pytest

from nanometa_live.app.layouts import main_layout
from nanometa_live.app.tabs.main_tab_helpers import render_validation_results_card
from nanometa_live.core.utils import validation_levels
from nanometa_live.core.utils.validation_levels import (
    PARTIAL_RATE,
    VALIDATED_RATE,
)

pytestmark = pytest.mark.unit

LABEL = {"validated": "BLAST Verified", "partial": "Partial Match", "failed": "Low Match"}
COLOR = {"validated": "success", "partial": "warning", "failed": "danger"}


def test_constants():
    assert VALIDATED_RATE == 80.0
    assert PARTIAL_RATE == 50.0


@pytest.mark.parametrize("level", LABEL)
def test_results_card_follows_the_level(level):
    result = SimpleNamespace(
        level=level, validation_rate=72.0, validated_reads=10,
        avg_identity=95.0, extracted_reads=10, total_classified_reads=20,
    )
    text = repr(render_validation_results_card(result))
    assert LABEL[level] in text
    assert f"color='{COLOR[level]}'" in text


#: Why a share of 80% and more can be amber (ruling R19): 5 of 5 reads are.
AT_MOST = "; under 10 verified reads or 90% identity, "


def test_tooltip_and_help_line():
    text = repr(main_layout.create_main_layout())
    assert ("against reference genomes. Green = 80%+ verified, "
            "Amber = 50-80%, Red = <50%" + AT_MOST + "amber at most") in text
    assert ("Green = 80%+ verified, amber = 50-80%, red = <50%"
            + AT_MOST + "amber at most") in text


def test_tooltip_and_help_line_are_built_from_the_constants(monkeypatch):
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 75.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 40.0)
    after = repr(main_layout.create_main_layout())
    assert "Green = 75%+ verified, Amber = 40-75%, Red = <40%" in after
    assert "Green = 75%+ verified, amber = 40-75%, red = <40%" in after
    assert "80%+" not in after


def test_label_legend_is_worded_by_badge_label_from_the_constants(monkeypatch):
    legend = validation_levels.validation_label_legend()
    assert legend == ("BLAST Verified = 80%+ of reads verified, "
                      "Partial Match = 50-80%, Low Match = below 50%"
                      + AT_MOST + "Partial Match at most")
    # The words are the badges' own, and no colour is named.
    assert all(label in legend for label in LABEL.values())
    assert not any(c in legend for c in ("Green", "Amber", "Red"))
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 90.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 60.0)
    monkeypatch.setattr(validation_levels, "MIN_READS_FOR_CONFIRMED", 12)
    monkeypatch.setattr(validation_levels, "MIN_IDENTITY_FOR_CONFIRMED", 95.0)
    changed = validation_levels.validation_label_legend()
    assert "90%+" in changed and "60-90%" in changed and "below 60%" in changed
    assert "under 12 verified reads or 95% identity" in changed


def test_the_view_model_badges_use_the_legend_labels():
    from nanometa_live.viewmodels.organism_validation import _BLAST_LABELS
    assert {k: _BLAST_LABELS[k] for k in LABEL} == LABEL
    assert validation_levels.BLAST_LEVEL_LABELS["no_data"] == _BLAST_LABELS["no_data"]


def test_results_card_labels_come_from_the_one_definition(monkeypatch):
    """The on-demand results card takes its badge words from
    ``BLAST_LEVEL_LABELS``, not a copy of its own."""
    monkeypatch.setitem(validation_levels.BLAST_LEVEL_LABELS, "partial",
                        "Planted Partial")
    result = SimpleNamespace(level="partial", validation_rate=60.0, validated_reads=6,
                             avg_identity=97.0, extracted_reads=10,
                             total_classified_reads=10)
    assert "Planted Partial" in repr(render_validation_results_card(result))
