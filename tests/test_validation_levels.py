"""One definition of the BLAST validation levels (Task 2, Phase 3a)."""

import os
import time
from types import SimpleNamespace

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


def test_missing_rate_with_data_is_failed():
    assert validation_level(None, True) == "failed"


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


def test_legend_is_the_previous_sentence():
    assert validation_levels.validation_legend() == \
        "Green = 80%+ verified, Amber = 50-80%, Red = <50%"
    assert validation_levels.validation_legend(capitalised=False) == \
        "green = 80%+ verified, amber = 50-80%, red = <50%"


def test_tooltip_and_help_line_are_built_from_the_constants(monkeypatch):
    before = repr(main_layout.create_main_layout())
    assert "Green = 80%+ verified, Amber = 50-80%, Red = <50%" in before
    assert "green = 80%+ verified, amber = 50-80%, red = <50%" in before
    monkeypatch.setattr(validation_levels, "VALIDATED_RATE", 75.0)
    monkeypatch.setattr(validation_levels, "PARTIAL_RATE", 40.0)
    after = repr(main_layout.create_main_layout())
    assert "Green = 75%+ verified, Amber = 40-75%, Red = <40%" in after
    assert "green = 75%+ verified, amber = 40-75%, red = <40%" in after
    assert "80%+" not in after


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
