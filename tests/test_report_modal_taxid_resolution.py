"""The Pathogen Report dialog's two opening id types stay distinct.

The rest of this module tested Dash's earlier dialog builder
(``build_report_payload``: its taxid candidates, read lookup and sample
breakdown), removed when the dialog came to render the report view (plan 3b,
Task 11). Those behaviours are the view's now and are tested there:
``tests/test_viewmodels_pathogen_report.py`` (the grafted, shared-node and
unknown-taxid cases, ``test_reads_held_by_subspecies_are_counted``,
``test_a_name_only_entry_reads_through_its_database_taxid``) and
``tests/test_dashboard_dual_rendering.py``
(``test_a_config_with_only_the_override_resolves_the_dialogs_folder``,
``test_a_number_no_longer_shown_states_the_apis_sentence``).
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


class TestViewReportIdTypesAreDistinctPerSurface:
    """The Dashboard alert cards and the Organisms tab cards must not share a
    pattern id type. A shared type means the SAME dict id exists twice in the
    layout whenever an organism appears on both surfaces (every watched
    detection); duplicate ids tear the n_clicks bookkeeping, and the modal
    callback's spurious-reopen guard then swallows genuine clicks -- the
    Dashboard's View Report button did nothing at all (2026-08-19 bug-report
    reproduction)."""

    COMPONENTS = Path(__file__).resolve().parents[1] / "nanometa_live" / "app" / "components"

    def test_organism_cards_use_their_own_type(self):
        src = (self.COMPONENTS / "organism_components.py").read_text()
        assert '"pathogen-view-report"' not in src, (
            "organism cards share the alert cards' id type again -- duplicate "
            "dict ids swallow real clicks on either surface"
        )
        assert '"organism-view-report"' in src

    def test_modal_callback_listens_to_both_types(self):
        src = (
            Path(__file__).resolve().parents[1]
            / "nanometa_live" / "app" / "tabs" / "dashboard_tab.py"
        ).read_text()
        assert '"organism-view-report"' in src, (
            "the Organisms tab's Details button no longer opens the modal"
        )
