"""
Unit tests for app/tabs/preparation_helpers.py.

These pure helpers back the Deployment and Preparation tabs. Tests cover the
deterministic branches that do not invoke the heavy MobileLabPreparer / network
stages: the unrecognised-file mapping table and the export directory guard.
"""

from unittest.mock import MagicMock, patch

import dash_bootstrap_components as dbc

from nanometa_live.app.tabs.preparation_helpers import (
    _build_mapping_table,
    _regenerate_mappings,
    _run_export,
)


class TestBuildMappingTable:
    def test_one_row_per_entry(self):
        rows = _build_mapping_table([
            {"filename": "genome_a.fasta"},
            {"filename": "genome_b.fasta"},
        ])
        assert len(rows) == 2
        assert all(isinstance(r, dbc.Row) for r in rows)

    def test_empty_input_yields_no_rows(self):
        assert _build_mapping_table([]) == []


class TestRunExport:
    def test_missing_directory_returns_danger_alert(self, tmp_path):
        alert = _run_export({}, directory=str(tmp_path / "does_not_exist"))
        assert isinstance(alert, dbc.Alert)
        assert alert.color == "danger"
        assert "does not exist" in alert.children


class TestRegenerateMappings:
    """Recover from a bundle imported against a different Kraken2 DB by
    rebuilding the taxonomy index + taxid mappings for the local DB, so they
    land under {local_db_hash}_* where readiness and the run look.
    """

    def test_no_db_returns_danger(self):
        alert = _regenerate_mappings({"kraken_db": ""})
        assert isinstance(alert, dbc.Alert)
        assert alert.color == "danger"
        assert "database" in str(alert.children).lower()

    def test_missing_inspect_and_binary_fails_with_guidance(self, tmp_path):
        db = tmp_path / "kdb"
        db.mkdir()  # no inspect.txt
        with patch("shutil.which", return_value=None):
            alert = _regenerate_mappings({"kraken_db": str(db)})
        assert alert.color == "danger"
        s = str(alert.children).lower()
        assert "inspect" in s and "kraken2-inspect" in s

    def test_success_runs_prep_stages_and_forwards_entries(self, tmp_path):
        """The three stages run through the stage entry point, each redoing
        its work (plan 4e, Task 6)."""
        from nanometa_live.core.workflow.preparation_records import make_record

        db = tmp_path / "kdb"
        db.mkdir()
        (db / "inspect.txt").write_text("# inspect\n")  # prerequisite satisfied
        snapshot = [{"name": "Francisella tularensis", "taxid": 263}]

        prep = MagicMock()
        prep.run_stage.side_effect = lambda stage, **kw: make_record(
            stage, "done", "done.")
        prep_ctor = MagicMock(return_value=prep)
        with patch(
            "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer",
            prep_ctor,
        ):
            alert = _regenerate_mappings(
                {"kraken_db": str(db), "data_dir": str(tmp_path)},
                watchlist_entries=snapshot,
            )

        assert alert.color == "success"
        # Watchlist snapshot forwarded to the preparer (background-worker path).
        _, kwargs = prep_ctor.call_args
        assert kwargs.get("watchlist_entries") == snapshot
        # Verify, index and mappings ran, each redoing its work.
        stages = [c.args[0].value for c in prep.run_stage.call_args_list]
        assert stages == ["verify_db", "build_index", "generate_mappings"]
        assert all(c.kwargs["skip_existing"] is False
                   for c in prep.run_stage.call_args_list)

    def test_stage_failure_returns_danger(self, tmp_path):
        from nanometa_live.core.workflow import preparation_records as records
        from nanometa_live.core.workflow.preparation_records import (
            PrepStage, make_record)

        db = tmp_path / "kdb"
        db.mkdir()
        (db / "inspect.txt").write_text("# inspect\n")
        prep = MagicMock()
        prep.run_stage.side_effect = lambda stage, **kw: (
            records.failed(stage, "boom") if stage is PrepStage.BUILD_INDEX
            else make_record(stage, "done", "done."))
        with patch(
            "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer",
            return_value=prep,
        ):
            alert = _regenerate_mappings(
                {"kraken_db": str(db), "data_dir": str(tmp_path)})
        assert alert.color == "danger"
        assert "boom" in str(alert.children)
        # A failed index stops the run before the mappings.
        assert prep.run_stage.call_count == 2
