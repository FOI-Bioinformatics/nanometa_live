"""Files processed in a batch run come from the chunk plan, never a 0.

The pipeline's files-processed figure is summed from its real-time
snapshots, which a batch run never writes, so every batch run read
"Files processed: 0 / 11", and after a Stop the report stated "the watched
folder held 11 more input files than were processed" although all eleven
had been classified (Phase 5 rehearsal, 2026-12-13). The figure is now the
files of the chunks whose per-batch report is on disk, with the planner's
chunk sizes; without a plan it is not measured (None), and no count is
stated.
"""

import json
from unittest.mock import MagicMock

import pytest

from nanometa_live.app.utils.batch_progress import (
    batch_progress, chunk_sizes, clear_batch_progress_memo)
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.viewmodels.run import header_status

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_memo():
    clear_batch_progress_memo()
    yield
    clear_batch_progress_memo()


def _tree(root, files, done, final_status=None):
    (root / "pipeline_info").mkdir(parents=True)
    plan = {s: {"files": n, "chunks": len(chunk_sizes(n))} for s, n in files.items()}
    (root / "pipeline_info" / "batch_chunk_plan.json").write_text(json.dumps(plan))
    for sample, ids in done.items():
        d = root / "kraken2" / sample / "batch_reports"
        d.mkdir(parents=True)
        for k in ids:
            (d / f"batch_{k}.kraken2.report.txt").write_text("x")
            (d / f"{sample}_batch{k}.kraken2.report.txt").write_text("x")
    if final_status:
        (root / ".nanometa.run.json").write_text(json.dumps({"final_status": final_status}))
    return str(root)


@pytest.mark.parametrize("n, first, growth, sizes", [
    (1, 1, 2.0, [1]),
    (20, 1, 2.0, [1, 2, 4, 8, 5]),
    (10, 2, 1.5, [2, 3, 5]),          # 4.5 rounds half up, as Java does
    (7, 3, 1.0, [3, 3, 1]),           # growth 1: equal chunks
    (0, 1, 2.0, []),
])
def test_chunk_sizes_follow_the_planner(n, first, growth, sizes):
    assert chunk_sizes(n, first, growth) == sizes
    assert sum(chunk_sizes(n, first, growth)) == n


def test_files_of_the_classified_chunks_are_counted(tmp_path):
    root = _tree(tmp_path, {"barcode01": 20, "barcode02": 1, "barcode03": 5},
                 {"barcode01": [0, 1, 3], "barcode02": [0]})
    # barcode01 chunks 1+2+8, barcode02 its one file, barcode03 none.
    assert batch_progress(root).files_processed() == 12


def test_a_completed_run_counts_every_planned_file(tmp_path):
    # A chunk QC emptied writes no report; a completed run consumed it.
    root = _tree(tmp_path, {"barcode01": 20}, {"barcode01": [0, 1]},
                 final_status="completed")
    assert batch_progress(root).files_processed() == 20


def test_without_a_plan_nothing_is_measured(tmp_path):
    assert batch_progress(str(tmp_path)).files_processed() is None


def _backend(tmp_path, mode="batch"):
    bm = BackendManager.__new__(BackendManager)
    bm.config = {"processing_mode": mode,
                 "results_output_directory": str(tmp_path),
                 "batch_first_chunk_files": 1, "batch_chunk_growth": 2.0}
    return bm


def test_the_backend_measures_a_batch_run_from_the_plan(tmp_path):
    _tree(tmp_path, {f"barcode{i:02d}": 1 for i in range(11, 22)},
          {f"barcode{i:02d}": [0] for i in range(11, 22)})
    assert _backend(tmp_path)._files_processed(0) == 11


def test_the_backend_states_no_count_for_a_batch_run_without_a_plan(tmp_path):
    assert _backend(tmp_path)._files_processed(0) is None


def test_a_real_time_run_keeps_the_pipelines_figure(tmp_path):
    _tree(tmp_path, {"barcode01": 4}, {"barcode01": [0]})
    assert _backend(tmp_path, "realtime")._files_processed(7) == 7


def test_the_header_states_no_count_that_was_not_measured():
    status = {"running": True, "files_waiting": 11, "files_processed": None}
    header = header_status(status, {"processing_mode": "batch"},
                           include_last_update=False)
    assert "Files processed" not in header.details
    status["files_processed"] = 11
    header = header_status(status, {"processing_mode": "batch"},
                           include_last_update=False)
    assert "Files processed: 11 / 11" in header.details


def test_a_stopped_batch_run_records_its_measured_count(tmp_path):
    from nanometa_live.core.export.run_status import read_final_run_status
    _tree(tmp_path, {"barcode11": 1, "barcode12": 1},
          {"barcode11": [0], "barcode12": [0]})
    meta = {"final_status": "stopped", "stop_reason": "operator",
            "files_processed": _backend(tmp_path)._files_processed(0),
            "input_files_at_end": 2}
    (tmp_path / ".nanometa.run.json").write_text(json.dumps(meta))
    status = read_final_run_status(str(tmp_path))
    assert status["files_processed"] == 2
    assert status["unprocessed_input_files"] == 0
