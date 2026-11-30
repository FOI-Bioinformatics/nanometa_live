"""
Unit tests for app/tabs/validation_tab_helpers.py (extracted from validation_tab).

The scope and criteria lines, the status rank, the card-list paginator and the
empty identity plot. All deterministic, no Dash app.
"""

import plotly.graph_objects as go
import pytest
from dash import html

from nanometa_live.app.tabs.validation_tab_helpers import (
    _CARD_LIST_INITIAL_LIMIT,
    _build_paginated_card_list,
    _create_empty_identity_plot,
    _format_criteria_text,
    _format_scope_text,
    status_rank,
)

pytestmark = pytest.mark.unit


class TestFormatText:
    def test_scope_specific_and_all(self):
        assert "bc01" in _format_scope_text("bc01")
        assert "all samples" in _format_scope_text("All Samples")

    def test_criteria_states_true_hardcoded_thresholds(self):
        # Hit-rate (80% confirmed / 50% partial) and identity (90%) are
        # hardcoded in ValidationResult.determine_status, NOT config-driven.
        text = _format_criteria_text({
            "validation_identity_threshold": 95,   # ignored
            "validation_hit_rate_threshold": 0.6,  # ignored
            "minimap2_min_mapq": 20,
        })
        assert "80%" in text   # Confirmed hit-rate floor
        assert "90%" in text   # Confirmed identity floor
        assert "50%" in text   # Partial hit-rate floor
        assert "20" in text    # mapq IS config-driven
        # The ignored config values must not appear.
        assert "95%" not in text
        assert "60%" not in text

    def test_criteria_mapq_config_driven(self):
        text = _format_criteria_text({"minimap2_min_mapq": "20"})
        assert "20" in text

    def test_criteria_mapq_defaults_on_garbage(self):
        text = _format_criteria_text({"minimap2_min_mapq": "x"})
        assert "10" in text  # mapq default
        assert "80%" in text
        assert "90%" in text
        assert "50%" in text


class TestPaginatedCardList:
    def test_empty(self):
        div = _build_paginated_card_list([], False, "btn")
        assert isinstance(div, html.Div)
        assert div.children == []

    def test_truncates_with_button(self):
        cards = [html.Div(f"c{i}") for i in range(_CARD_LIST_INITIAL_LIMIT + 5)]
        div = _build_paginated_card_list(cards, show_all=False, show_all_button_id="btn")
        text = str(div.children)
        assert f"of {_CARD_LIST_INITIAL_LIMIT + 5}" in text
        assert "Show all" in text

    def test_show_all_renders_everything(self):
        cards = [html.Div(f"c{i}") for i in range(_CARD_LIST_INITIAL_LIMIT + 5)]
        div = _build_paginated_card_list(cards, show_all=True, show_all_button_id="btn")
        # All cards present (plus a count footer); no "Show all" button.
        assert "Show all" not in str(div.children)


class TestEmptyIdentityPlot:
    def test_returns_figure(self):
        fig = _create_empty_identity_plot()
        assert isinstance(fig, go.Figure)
        assert "No identity data" in str(fig.layout.annotations[0].text)

    def test_custom_message(self):
        # C5: the caller distinguishes "no results" from "examined-and-negative".
        fig = _create_empty_identity_plot("Reads were examined but no match")
        assert "examined" in str(fig.layout.annotations[0].text)


class TestBlastTsvPath:
    """B9: the per-read detail must find both the canonical
    <sample>_taxid<tid>.blast.tsv and the no-prefix legacy <sample>_<tid> name.
    Since plan 3e Task 8 the detail resolves the file through the per-read
    view, with the parser module's ``blast_tsv_path``."""

    def _path(self, root):
        from nanometa_live.core.parsers.blast_validation_parser import blast_tsv_path
        return blast_tsv_path(str(root), "barcode01", "562")

    def test_canonical_name(self, tmp_path):
        d = tmp_path / "validation" / "blast"
        d.mkdir(parents=True)
        (d / "barcode01_taxid562.blast.tsv").write_text("x")
        path = self._path(tmp_path)
        assert path.name == "barcode01_taxid562.blast.tsv"
        assert path.exists()

    def test_legacy_no_prefix_name(self, tmp_path):
        d = tmp_path / "validation" / "blast"
        d.mkdir(parents=True)
        (d / "barcode01_562.blast.tsv").write_text("x")  # legacy: no 'taxid'
        path = self._path(tmp_path)
        assert path.name == "barcode01_562.blast.tsv"
        assert path.exists()

    def test_prefers_canonical_when_both_exist(self, tmp_path):
        d = tmp_path / "validation" / "blast"
        d.mkdir(parents=True)
        (d / "barcode01_taxid562.blast.tsv").write_text("x")
        (d / "barcode01_562.blast.tsv").write_text("x")
        assert self._path(tmp_path).name == "barcode01_taxid562.blast.tsv"

    def test_missing_falls_back_to_canonical_name(self, tmp_path):
        # Neither file exists -> return the canonical path so the "not found"
        # message references the expected name.
        path = self._path(tmp_path)
        assert path.name == "barcode01_taxid562.blast.tsv"
        assert not path.exists()


class TestStatusRank:
    def test_status_rank_unknown_sorts_with_no_data(self):
        assert status_rank("confirmed") < status_rank("partial")
        assert status_rank("garbage") == status_rank("no_data")
