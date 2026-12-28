"""The nanometa-report CLI generates the operator report headless, and the
report's alert collection (previously broken) now surfaces pathogen/QC alerts.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.cli import report as report_cli
from nanometa_live.core.export.report_generator import ReportGenerator

pytestmark = pytest.mark.unit

_KRAKEN = (
    " 0.00\t0\t0\tU\t0\tunclassified\n"
    "100.00\t100\t0\tR\t1\troot\n"
    "100.00\t100\t0\tD\t2\t  Bacteria\n"
    "100.00\t100\t100\tS\t562\t    Escherichia coli\n"
)


def _results(tmp_path):
    base = tmp_path / "results"
    (base / "kraken2").mkdir(parents=True)
    (base / "kraken2" / "barcode01.kraken2.report.txt").write_text(_KRAKEN)
    return base


class TestReportCLI:
    def test_generates_report_headless(self, tmp_path):
        results = _results(tmp_path)
        out = tmp_path / "report"
        argv = ["nanometa-report", "--results", str(results),
                "--output", str(out), "--no-raw"]
        with patch("sys.argv", argv):
            report_cli.main()
        assert (out / "report.html").exists()
        assert (out / "summary.json").exists()
        html = (out / "report.html").read_text()
        assert "Classification Summary" in html

    def test_missing_results_dir_exits(self, tmp_path):
        argv = ["nanometa-report", "--results", str(tmp_path / "nope")]
        with patch("sys.argv", argv), pytest.raises(SystemExit):
            report_cli.main()


class TestAFailedWatchlistLoadIsStated:
    """Decision 9: a failed watchlist load is stated by every caller, and no
    caller skips the report."""

    def _failing_manager(self):
        from unittest.mock import MagicMock
        mgr = MagicMock()
        mgr._loaded = False
        mgr.apply_state.side_effect = OSError("no such file")
        return mgr

    def test_the_run_end_report_and_the_cli_state_a_failed_load(
            self, tmp_path, capsys):
        import os
        import time

        from nanometa_live.core.workflow.backend_manager import BackendManager

        results = _results(tmp_path)
        back = time.time() - 60
        for root, _d, files in os.walk(results):
            for f in files:
                os.utime(os.path.join(root, f), (back, back))
        sentence = ("The watchlist could not be loaded (OSError: no such "
                    "file); this report is not screened.")
        mgr_path = ("nanometa_live.core.watchlist.watchlist_manager"
                    ".get_watchlist_manager")

        # The automatic run-end report, in <outdir>/report as before.
        bm = BackendManager(data_dir=str(tmp_path / "data"))
        bm.config = {"results_output_directory": str(results)}
        with patch(mgr_path, return_value=self._failing_manager()):
            path = bm._auto_generate_report()
        assert path == str(results / "report" / "report.html")
        html = (results / "report" / "report.html").read_text()
        assert "NOT SCREENED" in html and sentence in html

        # The CLI writes the report, says why it is not screened, exits 1.
        out = tmp_path / "cli_report"
        argv = ["nanometa-report", "--results", str(results),
                "--output", str(out), "--no-raw", "--watchlist", "none"]
        with patch("sys.argv", argv), patch(
                mgr_path, return_value=self._failing_manager()), \
                pytest.raises(SystemExit) as exc:
            report_cli.main()
        assert exc.value.code == 1
        html = (out / "report.html").read_text()
        assert "NOT SCREENED" in html and sentence in html
        assert sentence in capsys.readouterr().err


class TestReportAlerts:
    def test_alerts_surface_detected_pathogen(self, tmp_path):
        # Regression: _collect_alerts called a non-existent engine method, so the
        # Alerts section was always empty. It now generates pathogen alerts from
        # the watchlist screen.
        gen = ReportGenerator(str(_results(tmp_path)), {"analysis_name": "t"})
        watched = [
            {"name": "Bacillus anthracis", "taxid": 1392, "threat_level": "critical",
             "reads": 37, "abundance": 0.05, "detected": True},
            {"name": "Yersinia pestis", "taxid": 632, "threat_level": "critical",
             "reads": 0, "abundance": 0.0, "detected": False},
        ]
        alerts = gen._collect_alerts(qc_stats=None, watched_results=watched)
        assert isinstance(alerts, list)
        assert any("Bacillus anthracis" in str(a) for a in alerts)

    def test_alerts_empty_without_watched(self, tmp_path):
        gen = ReportGenerator(str(_results(tmp_path)), {"analysis_name": "t"})
        # No detected pathogens, no qc -> no pathogen/QC alerts (no crash).
        alerts = gen._collect_alerts(qc_stats=None, watched_results=[])
        assert isinstance(alerts, list)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


class TestTheProjectIsTheApps:
    """``--config <home>/config.yaml`` screens with the project's taxid
    mappings, as the app launched with that file does (air-gapped rig,
    2026-12-18: the report read ``<data_dir>/mappings``, found none, and
    Shigella sonnei, mapped by the app to the database's Escherichia coli
    row, read Not Detected beside the Dashboard's alert)."""

    def test_the_report_reads_the_projects_mappings(self, tmp_path,
                                                    monkeypatch):
        import os
        import time

        import yaml

        from nanometa_live.core.taxonomy import taxid_mapping as tm

        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
        results = _results(tmp_path)
        back = time.time() - 60
        for root, _d, files in os.walk(results):
            for f in files:
                os.utime(os.path.join(root, f), (back, back))
        db = tmp_path / "db"
        db.mkdir()
        (db / "hash.k2d").write_bytes(b"k2d")
        home = tmp_path / "home"
        mappings = home / ".nanometa" / "mappings"
        mappings.mkdir(parents=True)
        collection = tm.TaxidMappingCollection(
            database_path=str(db), database_hash=tm.get_database_hash(str(db)))
        collection.mappings[624] = tm.TaxidMapping(
            ncbi_taxid=624, canonical_name="Shigella sonnei", db_taxid=562,
            db_name="Escherichia coli", confidence=tm.MappingConfidence.FUZZY,
            match_score=0.9, match_method="reclassified")
        collection.save(str(
            mappings / f"{collection.database_hash}_mappings.json"))
        config = home / "config.yaml"
        config.write_text(yaml.safe_dump(
            {"project_dir": str(home), "kraken_db": str(db)}))

        out = tmp_path / "report"
        argv = ["nanometa-report", "--results", str(results), "--output",
                str(out), "--no-raw", "--config", str(config),
                "--watchlist", "foodborne"]
        with patch("sys.argv", argv), patch.object(
                tm, "get_mapping_collection", return_value=None):
            report_cli.main()
        import json
        rows = {r["name"]: r for r in json.loads(
            (out / "summary.json").read_text())["watched_species_detected"]}
        assert "Shigella sonnei" in rows, sorted(rows)
        assert rows["Shigella sonnei"]["detected"] is True
        assert rows["Shigella sonnei"]["counted_rows"] == [
            {"taxid": 562, "name": "Escherichia coli"}]
