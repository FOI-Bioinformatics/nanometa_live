"""A stopped run must be recorded and rendered as stopped.

Round-4 realtime audit (docs/audit/realtime-round4-2026-09-02.md, H2/H3/H13).
Three live Stop drills ended the same way: the pipeline was gone within two
seconds, ``.nanometa.run.json`` never received a ``final_status``, the
auto-report read like a report over a run that drained its input, and the
dashboard header reverted to "STANDBY -- Click 'Start Analysis'", the badge
of a run that never started.

The pipeline's own real-time timer (wall-clock) and the GUI's inactivity
backstop end runs the same way, so both paths must leave the same record.
"""

import json
import os
from unittest.mock import MagicMock

import pytest

from nanometa_live.core.export.run_status import read_final_run_status
from nanometa_live.core.workflow.backend_manager import BackendManager

pytestmark = pytest.mark.unit


def _meta(out):
    with open(os.path.join(out, ".nanometa.run.json")) as f:
        return json.load(f)


@pytest.fixture
def bm(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    manager = BackendManager(str(tmp_path))
    manager.config = {"results_output_directory": str(out), "auto_report": False}
    manager.workflow_manager = MagicMock()
    manager.workflow_manager.status = {"errors": []}
    # A live pipeline: stop() first asks whether there is anything to stop
    # (a run that already exited is classified, not relabelled), and the
    # workflow manager reports not-running once it has been stopped.
    manager.workflow_manager.get_status.return_value = {"running": True, "errors": []}

    def _stop():
        manager.workflow_manager.get_status.return_value = {"running": False, "errors": []}
        return True, "stopped"
    manager.workflow_manager.stop.side_effect = _stop
    manager._auto_generate_report = MagicMock(return_value=None)
    manager._release_lock = MagicMock()
    manager.status["running"] = True
    manager.status["pipeline_status"] = "running"
    manager.status["files_processed"] = 33
    return manager


class TestOperatorStopIsRecorded:
    def test_stop_writes_final_status_stopped(self, bm):
        ok, _ = bm.stop()
        assert ok
        meta = _meta(bm.config["results_output_directory"])
        assert meta["final_status"] == "stopped"
        assert meta["stop_reason"] == "operator"
        assert meta["files_processed"] == 33
        assert meta["ended_at"]

    def test_stop_leaves_a_reason_in_status(self, bm):
        bm.stop()
        assert bm.status["pipeline_status"] == "stopped"
        assert bm.status["stop_reason"] == "operator"
        assert bm.get_status()["stopped_run"] is True

    def test_idle_backend_is_not_a_stopped_run(self, tmp_path):
        manager = BackendManager(str(tmp_path))
        manager.workflow_manager = MagicMock()
        manager.workflow_manager.get_status.return_value = {"running": False, "errors": []}
        assert manager.get_status()["stopped_run"] is False


class TestMonitorThreadHonoursStopIntent:
    """H3: stop() blocks in workflow_manager.stop() while status is still
    running; the monitor thread sees the dead process first and used to
    record the aborted run as completed (or error)."""

    def test_terminal_classifier_records_stopped_not_completed(self, bm):
        bm._mark_stop_intent("operator")
        completed = bm._apply_terminal_workflow_status({
            "running": False, "errors": [],
            "processes_complete": 46, "processes_failed": 0, "exit_code": 0,
        })
        assert completed is False, "stop() owns the report; the monitor must not write a second one"
        assert bm.status["pipeline_status"] == "stopped"
        assert _meta(bm.config["results_output_directory"])["final_status"] == "stopped"

    def test_nonzero_exit_under_stop_intent_is_not_an_error(self, bm):
        bm._mark_stop_intent("operator")
        bm._apply_terminal_workflow_status({
            "running": False, "errors": ["Nextflow exited with code 143"],
            "processes_complete": 3, "processes_failed": 0, "exit_code": 143,
        })
        assert bm.status["pipeline_status"] == "stopped"
        assert bm.status["errors"] == []


class TestInactivityStopIsRecorded:
    def test_inactivity_stop_records_reason_and_report(self, bm):
        bm._stop_for_inactivity(timeout_seconds=180, idle_s=200.0)
        meta = _meta(bm.config["results_output_directory"])
        assert meta["final_status"] == "stopped"
        assert "inactivity" in meta["stop_reason"]
        assert bm._auto_generate_report.called
        assert bm.status["running"] is False


class TestRunStatusForTheReport:
    def test_stopped_run_is_reported_as_stopped(self, tmp_path):
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({
            "final_status": "stopped", "stop_reason": "operator",
            "ended_at": "2026-09-01T23:23:45", "files_processed": 58,
        }))
        st = read_final_run_status(str(tmp_path))
        assert st["run_state"] == "stopped"
        assert st["stop_reason"] == "operator"
        assert st["pipeline_error"] is False

    def test_completed_run(self, tmp_path):
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({"final_status": "completed"}))
        assert read_final_run_status(str(tmp_path))["run_state"] == "completed"

    def test_run_with_lock_and_no_final_status_is_active(self, tmp_path):
        """A mid-run export: metadata written at Start, lock held, no terminal status."""
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({"written_at": "2026-09-01T23:07:22"}))
        (tmp_path / ".nanometa.lock").write_text("pid 1")
        assert read_final_run_status(str(tmp_path))["run_state"] == "active"

    def test_no_metadata_is_unknown(self, tmp_path):
        assert read_final_run_status(str(tmp_path))["run_state"] == "unknown"


class TestVerdictCarriesTheStop:
    def test_detection_subtitle_names_the_stop(self):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        d = select_verdict(
            has_config=True, pipeline_running=False, overall_status_starting=False,
            main_dir_available=True, kraken_has_data=True,
            dangerous=[{"name": "Francisella tularensis", "reads": 500,
                        "threat_level": "critical", "threshold": 10}],
            n_watched=129, validation_has_results=False, total_reads=9697,
            run_stopped=True, stop_reason="operator",
        )
        assert d.state == "ACTION_REQUIRED"
        assert "stopped" in d.subtitle.lower()
        assert "partial" in d.subtitle.lower()

    def test_all_clear_on_a_stopped_run_is_qualified(self):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        d = select_verdict(
            has_config=True, pipeline_running=False, overall_status_starting=False,
            main_dir_available=True, kraken_has_data=True, dangerous=[],
            n_watched=129, validation_has_results=False, total_reads=9697,
            run_stopped=True, stop_reason="inactivity timeout",
        )
        assert d.state == "ALL_CLEAR"
        assert "stopped" in d.subtitle.lower()

    def test_running_verdict_is_unchanged(self):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        d = select_verdict(
            has_config=True, pipeline_running=True, overall_status_starting=False,
            main_dir_available=True, kraken_has_data=True, dangerous=[],
            n_watched=129, validation_has_results=False, total_reads=9697,
        )
        assert "stopped" not in d.subtitle.lower()


class TestHeaderStatusText:
    def test_status_display_names_a_stopped_run(self):
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from tests.dash_test_utils import get_callback_fn

        app = Dash(__name__)
        register_status(app, MagicMock())
        fn = get_callback_fn(app, "status-indicator", input_contains="backend-status")
        color, text, detail = fn(
            {"running": False, "pipeline_status": "stopped", "stopped_run": True,
             "stop_reason": "operator", "ended_at": "2026-09-01T23:23:45",
             "files_processed": 58},
            {"processing_mode": "realtime"},
        )
        assert text.lower().startswith("stopped")
        assert "58" in detail
        assert "Click 'Start Analysis'" not in detail


class TestFailedTasksAreNamed:
    """H20: an isolated (ignored) task failure drops its reads from every
    count and no surface said so while the run was active."""

    def test_verdict_names_skipped_tasks(self):
        from nanometa_live.app.tabs.dashboard_helpers import select_verdict
        d = select_verdict(
            has_config=True, pipeline_running=True, overall_status_starting=False,
            main_dir_available=True, kraken_has_data=True, dangerous=[],
            n_watched=129, validation_has_results=False, total_reads=9697,
            failed_tasks=1,
        )
        assert d.state == "ALL_CLEAR"
        assert "1 pipeline task failed" in d.subtitle
        assert "not in these counts" in d.subtitle

    def test_header_names_skipped_tasks_while_running(self):
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from tests.dash_test_utils import get_callback_fn

        app = Dash(__name__)
        register_status(app, MagicMock())
        fn = get_callback_fn(app, "status-indicator", input_contains="backend-status")
        _color, text, detail = fn(
            {"running": True, "files_processed": 66, "files_waiting": 63,
             "processes_failed": 2},
            {"processing_mode": "realtime"},
        )
        assert text == "RUNNING"
        assert "2 tasks failed" in detail


class TestAutoStopCountdownMatchesThePipelineTimer:
    def test_countdown_includes_the_grace_period(self, tmp_path):
        from datetime import datetime
        manager = BackendManager(str(tmp_path))
        manager.config = {"processing_mode": "realtime", "realtime_timeout_minutes": 3}
        manager.status["running"] = True
        manager.status["start_time"] = datetime.now().isoformat()
        remaining = manager._compute_auto_stop_remaining()
        assert 7 * 60 < remaining <= 8 * 60, "3 min timeout + 5 min grace"


class TestUnprocessedInputIsNamed:
    """H5: in real-time mode files that land after the timer are never
    classified and the run is reported complete; nothing compared the inbox
    with what the pipeline processed."""

    def _fn(self):
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from tests.dash_test_utils import get_callback_fn
        app = Dash(__name__)
        register_status(app, MagicMock())
        return get_callback_fn(app, "status-indicator", input_contains="backend-status")

    def test_completed_realtime_run_names_the_gap(self):
        _c, text, detail = self._fn()(
            {"running": False, "pipeline_status": "completed", "completed": True,
             "files_waiting": 47, "files_processed": 33},
            {"processing_mode": "realtime"},
        )
        assert text == "Complete"
        # Without the pipeline's ledger the gap is stated without a cause
        # (it also counts files the age filter skipped).
        assert "14 more input files" in detail and "than this run processed" in detail

    def test_batch_mode_is_unchanged(self):
        _c, _t, detail = self._fn()(
            {"running": False, "pipeline_status": "completed", "completed": True,
             "files_waiting": 47, "files_processed": 33},
            {"processing_mode": "batch"},
        )
        assert "not processed" not in detail

    def test_report_status_carries_the_gap(self, tmp_path):
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({
            "final_status": "completed", "files_processed": 33, "input_files_at_end": 47,
        }))
        assert read_final_run_status(str(tmp_path))["unprocessed_input_files"] == 14

    def test_file_counts_refresh_after_the_run(self, tmp_path):
        watch = tmp_path / "watch" / "barcode01"
        watch.mkdir(parents=True)
        (watch / "a.fastq.gz").write_bytes(b"x")
        manager = BackendManager(str(tmp_path))
        manager.config = {"nanopore_output_directory": str(tmp_path / "watch")}
        manager.workflow_manager = MagicMock()
        manager.workflow_manager.get_status.return_value = {"running": False, "errors": []}
        assert manager.get_status()["files_waiting"] == 1


class TestIsolatedFailuresAreRecordedAfterTheRun:
    """H20, after-the-run half: a task lost to error isolation is named.

    A corrupt input chunk failed in CHOPPER with "Error is ignored"; the run
    completed, the manifest listed no failed sample and aggregation_stats.json
    said batches_complete (batch ids are assigned after QC). The trace is the
    one record, and it was read only while the run was active.
    """

    def test_terminal_classifier_persists_the_failed_task_labels(self, bm):
        completed = bm._apply_terminal_workflow_status({
            "running": False, "errors": [],
            "processes_complete": 46, "processes_failed": 1, "exit_code": 0,
            "failed_tasks": ["CHOPPER (barcode06_chunk3.fastq.gz)"],
        })
        assert completed is True
        assert bm.status["pipeline_status"] == "completed"
        meta = _meta(bm.config["results_output_directory"])
        assert meta["final_status"] == "completed"
        assert meta["processes_failed"] == 1
        assert meta["failed_tasks"] == ["CHOPPER (barcode06_chunk3.fastq.gz)"]

    def test_report_status_carries_the_failed_tasks(self, tmp_path):
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({
            "final_status": "completed", "processes_failed": 2,
            "failed_tasks": ["CHOPPER (a.fastq.gz)", "CHOPPER (b.fastq.gz)"],
        }))
        rs = read_final_run_status(str(tmp_path))
        assert rs["processes_failed"] == 2
        assert rs["failed_tasks"] == ["CHOPPER (a.fastq.gz)", "CHOPPER (b.fastq.gz)"]

    def test_run_status_without_the_keys_is_clean(self, tmp_path):
        (tmp_path / ".nanometa.run.json").write_text(json.dumps({"final_status": "completed"}))
        rs = read_final_run_status(str(tmp_path))
        assert rs["processes_failed"] == 0 and rs["failed_tasks"] == []

    def test_header_names_skipped_tasks_after_the_run(self):
        from dash import Dash
        from nanometa_live.app.callbacks.status import register_status
        from tests.dash_test_utils import get_callback_fn

        app = Dash(__name__)
        register_status(app, MagicMock())
        fn = get_callback_fn(app, "status-indicator", input_contains="backend-status")
        _color, text, detail = fn(
            {"running": False, "pipeline_status": "completed", "processes_failed": 4,
             "failed_tasks": ["CHOPPER (a)", "CHOPPER (b)", "CHOPPER (c)", "CHOPPER (d)"]},
            {"processing_mode": "batch"},
        )
        assert text == "Complete"
        assert "4 tasks failed (skipped)" in detail
        assert "CHOPPER (a), CHOPPER (b), CHOPPER (c) +1 more" in detail

        _color, text, detail = fn(
            {"running": False, "pipeline_status": "completed", "processes_failed": 0},
            {"processing_mode": "batch"},
        )
        assert "failed" not in detail


class TestLostInputMarkersAreRead:
    """H20, pipeline side: nanometanf writes pipeline_info/lost_inputs/*.json
    from the ignored task's afterScript; the report names the lost files."""

    def _marker(self, tmp_path, name, **fields):
        d = tmp_path / "pipeline_info" / "lost_inputs"
        d.mkdir(parents=True, exist_ok=True)
        base = {"stage": "CHOPPER", "process": "NANOMETANF:QC:CHOPPER", "sample": "barcode06",
                "batch_id": "", "attempt": 1, "exit_status": 1,
                "input_files": ["/watch/barcode06/chunk3.fastq.gz"]}
        base.update(fields)
        (d / name).write_text(json.dumps(base))

    def test_markers_are_read_with_or_without_run_metadata(self, tmp_path):
        self._marker(tmp_path, "CHOPPER.barcode06.ab12cd.json")
        self._marker(tmp_path, "KRAKEN2_INCREMENTAL_CLASSIFIER.barcode07.ef34.json",
                     stage="KRAKEN2_INCREMENTAL_CLASSIFIER", sample="barcode07",
                     exit_status=2, input_files=["/watch/barcode07/chunk9.fastq.gz"])
        (tmp_path / "pipeline_info" / "lost_inputs" / "broken.json").write_text("{not json")

        rs = read_final_run_status(str(tmp_path))          # no .nanometa.run.json
        assert rs["run_state"] == "unknown"
        assert [m["sample"] for m in rs["lost_inputs"]] == ["barcode06", "barcode07"]
        assert rs["lost_inputs"][0]["input_files"] == ["/watch/barcode06/chunk3.fastq.gz"]
        assert rs["lost_inputs"][1]["exit_status"] == 2

        (tmp_path / ".nanometa.run.json").write_text(json.dumps({"final_status": "completed"}))
        rs = read_final_run_status(str(tmp_path))
        assert rs["run_state"] == "completed"
        assert len(rs["lost_inputs"]) == 2

    def test_a_failed_confirmation_check_lost_no_input(self, tmp_path):
        """BLAST and minimap2 of the validation read what was classified
        already: no read is missing from a count when one fails, and a later
        check can have succeeded."""
        for stage in ("BLASTN_VALIDATION", "MINIMAP2_VALIDATION"):
            self._marker(tmp_path, f"{stage}.barcode06.ab12cd.json",
                         stage=stage,
                         input_files=["barcode06_taxid263.fastq.gz"])
        self._marker(tmp_path, "CHOPPER.barcode06.ab12cd.json")
        lost = read_final_run_status(str(tmp_path))["lost_inputs"]
        assert [m["stage"] for m in lost] == ["CHOPPER"]

    def test_no_marker_dir_is_an_empty_list(self, tmp_path):
        assert read_final_run_status(str(tmp_path))["lost_inputs"] == []

