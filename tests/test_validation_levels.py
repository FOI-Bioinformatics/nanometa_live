"""One definition of the BLAST validation levels (Task 2, Phase 3a)."""

import os
import time
from types import SimpleNamespace

import numpy as np
import pytest

from nanometa_live.app.components import organism_components
from nanometa_live.app.layouts import main_layout
from nanometa_live.app.tabs.main_tab_helpers import render_validation_results_card
from nanometa_live.core.utils import validation_levels
from nanometa_live.core.utils.validation_levels import (
    PARTIAL_RATE,
    VALIDATED_RATE,
    validation_level,
)
from nanometa_live.core.utils.validation_loaders import load_blast_validation_data

pytestmark = pytest.mark.unit

CASES = [
    (80.0, "validated"), (79.99, "partial"), (50.0, "partial"),
    (49.99, "failed"), (0.0, "failed"), (100.0, "validated"),
]
LABEL = {"validated": "BLAST Verified", "partial": "Partial Match", "failed": "Low Match"}
COLOR = {"validated": "success", "partial": "warning", "failed": "danger"}


def test_constants():
    assert VALIDATED_RATE == 80.0
    assert PARTIAL_RATE == 50.0


@pytest.mark.parametrize("rate,level", CASES)
def test_level_boundaries(rate, level):
    assert validation_level(rate, True) == level


def test_no_data_wins_over_any_rate():
    assert validation_level(95.0, False) == "no_data"
    assert validation_level(None, False) == "no_data"


@pytest.mark.parametrize("rate,level", CASES)
def test_results_card_follows_the_level(rate, level):
    result = SimpleNamespace(
        validation_rate=rate, validated_reads=10, avg_identity=95.0,
        extracted_reads=10, total_classified_reads=20,
    )
    text = repr(render_validation_results_card(result))
    assert LABEL[level] in text
    assert f"color='{COLOR[level]}'" in text


@pytest.mark.parametrize("rate,level", CASES[:5])
def test_on_disk_status_follows_the_level(rate, level, tmp_path):
    """The loader's status for a measured rate (denominator 10,000 reads)."""
    from nanometa_live.core.utils import loader_utils
    loader_utils.clear_all_loader_caches()
    loader_utils._freshness_epoch = 0
    kraken = tmp_path / "kraken2"
    kraken.mkdir()
    report = kraken / "barcode01.kraken2.report.txt"
    report.write_text(
        "100.00\t10000\t0\tR\t1\troot\n"
        " 99.00\t10000\t3000\tS\t263\tFrancisella tularensis\n"
    )
    old = time.time() - 120
    os.utime(report, (old, old))
    blast = tmp_path / "validation" / "blast"
    blast.mkdir(parents=True)
    n_reads = round(rate * 100)
    (blast / "barcode01_taxid263.blast.tsv").write_text(
        "".join(f"read{i}\tref\t98.0\n" for i in range(n_reads)))
    watch = [{"taxid": 263, "name": "Francisella tularensis"}]
    out = load_blast_validation_data(str(tmp_path), watch)
    assert out[263]["status"] == level
    loader_utils.clear_all_loader_caches()


# Literals copied from c547093 (before Task 2): the oracle for the wording.
OLD_TOOLTIP = ("against reference genomes. "
               "Green = 80%+ verified, Amber = 50-80%, Red = <50%")
OLD_HELP_LINE = "Green = 80%+ verified, amber = 50-80%, red = <50%"
OLD_CARD_LABELS = {"validated": "BLAST Verified", "partial": "Partial Match",
                   "failed": "Low Match"}


def test_tooltip_and_help_line_read_as_at_c547093():
    text = repr(main_layout.create_main_layout())
    assert OLD_TOOLTIP in text
    assert OLD_HELP_LINE in text


def test_results_card_labels_read_as_at_c547093():
    for rate, level in [(90.0, "validated"), (60.0, "partial"), (10.0, "failed")]:
        result = SimpleNamespace(
            validation_rate=rate, validated_reads=1, avg_identity=95.0,
            extracted_reads=1, total_classified_reads=2)
        assert OLD_CARD_LABELS[level] in repr(render_validation_results_card(result))


def test_tooltip_and_help_line_are_built_from_the_constants(monkeypatch):
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 75.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 40.0)
    after = repr(main_layout.create_main_layout())
    assert "Green = 75%+ verified, Amber = 40-75%, Red = <40%" in after
    assert "Green = 75%+ verified, amber = 40-75%, red = <40%" in after
    assert "80%+" not in after


@pytest.mark.parametrize("rate", [None, "abc", "85", float("nan"), object()])
def test_an_unknown_rate_is_no_data_not_failed(rate):
    assert validation_level(rate, True) == "no_data"


@pytest.mark.parametrize("rate,expected", [(80.0, "success"), (79.99, "info")])
def test_on_demand_button_colour_follows_the_level(rate, expected):
    card = organism_components.OrganismCard(
        name="X", abundance=1.0, read_count=100, taxid=1, rank="S",
        on_demand_validation={"validation_rate": rate},
        show_validate_button=True,
    )
    text = repr(card)
    idx = text.index("on-demand-validate")
    assert f"color='{expected}'" in text[idx:]


@pytest.mark.parametrize("rate,level", [
    (np.int64(100), "validated"), (np.int32(50), "partial"),
    (np.float32(79.99), "partial"), (np.float64(80.0), "validated"),
    (np.float64(49.99), "failed"), (np.int64(0), "failed"),
])
def test_a_numpy_number_is_a_rate(rate, level):
    assert validation_level(rate, True) == level


@pytest.mark.parametrize("rate,level", [
    (True, "no_data"), (False, "no_data"), (np.bool_(True), "no_data"),
    (-5.0, "failed"), (250.0, "validated"),
])
def test_bool_negative_and_above_100(rate, level):
    assert validation_level(rate, True) == level


def test_label_legend_is_worded_by_badge_label_from_the_constants(monkeypatch):
    legend = validation_levels.validation_label_legend()
    assert legend == ("BLAST Verified = 80%+ of reads verified, "
                      "Partial Match = 50-80%, Low Match = below 50%")
    # The words are the badges' own, and no colour is named.
    assert all(label in legend for label in LABEL.values())
    assert not any(c in legend for c in ("Green", "Amber", "Red"))
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 90.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 60.0)
    changed = validation_levels.validation_label_legend()
    assert "90%+" in changed and "60-90%" in changed and "below 60%" in changed


def test_the_view_model_badges_use_the_legend_labels():
    from nanometa_live.viewmodels import organisms as om
    assert {k: om._BLAST_LABELS[k] for k in LABEL} == LABEL
    assert validation_levels.BLAST_LEVEL_LABELS["no_data"] == om._BLAST_LABELS["no_data"]


def test_results_card_labels_come_from_the_one_definition(monkeypatch):
    """The on-demand results card takes its badge words from
    ``BLAST_LEVEL_LABELS``, not a copy of its own."""
    monkeypatch.setitem(validation_levels.BLAST_LEVEL_LABELS, "partial",
                        "Planted Partial")
    result = SimpleNamespace(validation_rate=60.0, validated_reads=6,
                             avg_identity=97.0, extracted_reads=10,
                             total_classified_reads=10)
    assert "Planted Partial" in repr(render_validation_results_card(result))
