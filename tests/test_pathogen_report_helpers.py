"""Tests for the Pathogen Report modal's pure builders.

These cover the dead-link / wrong-link guards and the derived fields added in
the 2026-06-03 report audit:

- ``build_reference_links`` must never emit a link that resolves to a wrong or
  nonexistent record: NCBI only for real NCBI taxids (or a resolved link),
  GTDB only when a resolved link exists, and the Federal Select Agent Program
  link always (the live successor to CDC's retired bioterrorism page).
- ``compute_detection_confidence`` reflects read support, not a placeholder.

The detection-details rows were built by ``build_detection_meta``, removed
when the dialog came to render the report view (plan 3b, Task 11); their
words are tested on the view: ``tests/test_viewmodels_pathogen_report.py``
(``test_taxid_validation_is_labelled_taxonomy_id``,
``test_generated_at_is_labelled_as_such``,
``test_more_than_five_samples_are_summarised_as_dash_does``,
``test_a_gtdb_taxonomy_is_the_lineage_without_one``) and
``tests/test_dashboard_dual_rendering.py`` (the 17 outputs, row for row).
"""

import json

import pytest

from nanometa_live.app.tabs.dashboard_helpers import (
    build_reference_links,
    compute_detection_confidence,
    SELECT_AGENTS_URL,
)
from nanometa_live.core.utils.genome_manager import _PSEUDO_TAXID_MIN

pytestmark = pytest.mark.unit


def _render(component) -> str:
    return json.dumps(component, default=str)


class TestReferenceLinks:
    def test_select_agents_always_present_and_live_url(self):
        rendered = _render(build_reference_links())
        assert "Select Agents (FSAP)" in rendered
        assert SELECT_AGENTS_URL in rendered
        # The retired CDC NIOSH chemical-agent URL must never reappear.
        assert "niosh/topics/emres/chemagent" not in rendered

    def test_real_ncbi_taxid_gets_ncbi_link(self):
        rendered = _render(build_reference_links(ncbi_taxid=1392))
        assert "NCBI Taxonomy" in rendered
        assert "wwwtax.cgi?id=1392" in rendered

    def test_pseudo_taxid_omits_ncbi_link(self):
        # A name-only / GTDB-custom pseudo-taxid would point at a wrong NCBI
        # taxon -- the link must be omitted rather than mislead the operator.
        pseudo = _PSEUDO_TAXID_MIN + 42
        rendered = _render(build_reference_links(ncbi_taxid=pseudo))
        assert "NCBI Taxonomy" not in rendered
        assert "Select Agents (FSAP)" in rendered

    def test_resolved_ncbi_link_used_verbatim(self):
        rendered = _render(build_reference_links(
            ncbi_taxid=_PSEUDO_TAXID_MIN + 7,  # not real, but link is resolved
            ncbi_link="https://example.org/ncbi/123",
        ))
        assert "https://example.org/ncbi/123" in rendered
        assert "NCBI Taxonomy" in rendered

    def test_gtdb_link_only_when_resolved(self):
        without = _render(build_reference_links(ncbi_taxid=1392))
        assert "GTDB" not in without
        with_link = _render(build_reference_links(
            ncbi_taxid=1392,
            gtdb_link="https://gtdb.ecogenomic.org/species?id=s__Bacillus",
        ))
        assert "GTDB" in with_link
        assert "gtdb.ecogenomic.org" in with_link


class TestConfidence:
    @pytest.mark.parametrize("reads,expected", [
        (1000, "High"),
        (100, "High"),
        (99, "Moderate"),
        (20, "Moderate"),
        (19, "Low"),
        (1, "Low"),
        (0, "N/A"),
        (None, "N/A"),
        ("not-a-number", "N/A"),
    ])
    def test_bands(self, reads, expected):
        assert compute_detection_confidence(reads) == expected


class TestReportCallback:
    """Wiring-level tests for handle_view_report and the Validation jump.

    The report callback is not reachable via the viz-only smoke test (no
    active watchlist => no "View Report" buttons), so its 16-output wiring and
    its use of the dynamic builders are pinned here instead.
    """

    def _register(self):
        from dash import Dash
        from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
        app = Dash(__name__, suppress_callback_exceptions=True)
        register_dashboard_callbacks(app)
        return app

    def test_view_report_builds_dynamic_links_and_meta(self, tmp_path,
                                                       monkeypatch):
        """Opened from an Organisms row of 1392 on an NCBI database. (An
        alert click on a taxid no card or entry shows opens no report since
        the dialog renders the report view, whose alert gate refuses it.)"""
        from unittest.mock import MagicMock, patch
        from dash_test_utils import get_callback_fn
        from nanometa_live.core.utils.loader_utils import (
            clear_all_loader_caches)
        from tests.organism_trees import WatchedTaxon, write_results_tree

        monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.database_profile."
            "loaded_database_taxids_are_ncbi", lambda: True)
        results = write_results_tree(
            tmp_path, ["barcode01"], 20, 5, 2,
            watched=[WatchedTaxon(1392, "Bacillus anthracis", 50)])
        clear_all_loader_caches()
        app = self._register()
        fn = get_callback_fn(app, "pathogen-modal-references")

        with patch(
            "nanometa_live.app.tabs.dashboard_tab.ctx",
            MagicMock(triggered_id={"type": "organism-view-report",
                                    "taxid": 1392},
                      triggered=[{"value": 1}]),
        ):
            out = fn([], [1], None, None, False, {},
                     {"results_output_directory": str(results)}, "barcode01")
        clear_all_loader_caches()

        assert len(out) == 17
        assert out[0] is True  # modal opens
        rendered = _render(out)
        # Dynamic references rendered: real NCBI taxid -> NCBI link present,
        # Select Agents always, dead CDC URL never.
        assert "Select Agents (FSAP)" in rendered
        assert "wwwtax.cgi?id=1392" in rendered
        assert "niosh/topics/emres/chemagent" not in rendered

    def test_goto_validation_switches_tab_and_closes(self):
        from dash_test_utils import get_callback_fn

        app = self._register()
        fn = get_callback_fn(
            app, "tabs", input_contains="pathogen-modal-goto-validation"
        )
        assert fn(1) == ("validation-tab", False)
