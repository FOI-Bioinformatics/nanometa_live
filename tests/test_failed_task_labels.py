"""A failed task is named by its process and its whole tag.

The tag of every per-organism process of nanometanf holds a colon
(``tag "${meta.id}:taxid${meta.taxid}"``), so cutting a task's name at its
last colon recorded ``taxid263)``: the failed check was not recognised as
one, the report and the banner said that its reads were in no count, and the
checks of several samples fell together (re-review of plan 4g, R-I1). These
tests go from the trace line to the two statements.
"""

import json
import os
import shutil
import time
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.core.export.run_status import (
    _is_confirmation, split_failed_tasks)
from nanometa_live.core.workflow.backend_manager import (
    BackendManager, _failed_process_names)
from nanometa_live.core.workflow.nextflow_manager import NextflowManager
from nanometa_live.core.utils.task_names import process_name, task_label

pytestmark = pytest.mark.unit

RUN = "FOIBIOINFORMATICS_NANOMETANF:NANOMETANF:"
#: The names of a trace, with the tags of nanometanf's modules: chopper
#: ``$meta.id``, the two validations ``${meta.id}:taxid${meta.taxid}`` and
#: the cumulative aggregator ``${meta.id}:taxid${taxid}:${method}``.
CHOPPER = RUN + "QC_ANALYSIS:CHOPPER (barcode01)"
BLAST = RUN + "VALIDATION:BLASTN_VALIDATION (barcode01:taxid263)"
BLAST_2 = RUN + "VALIDATION:BLASTN_VALIDATION (barcode02:taxid263)"
MINIMAP2 = RUN + "VALIDATION:MINIMAP2_VALIDATION (barcode01:taxid263)"
CUMULATIVE = (RUN + "VALIDATION:BLAST_CUMULATIVE_AGGREGATOR "
              "(barcode01:taxid263:blast)")
CHECKS = ["BLASTN_VALIDATION (barcode01:taxid263)",
          "BLASTN_VALIDATION (barcode02:taxid263)",
          "MINIMAP2_VALIDATION (barcode01:taxid263)"]
HEADER = ("task_id\thash\tnative_id\tname\tstatus\texit\tsubmit\tduration\t"
          "realtime\t%cpu\tpeak_rss\tpeak_vmem\trchar\twchar")


def _parsed(tmp_path, names):
    """What the status poller reads of a trace in which ``names`` failed."""
    manager = NextflowManager(str(tmp_path / "data"))
    rows = [f"{i}\tab/{i:06x}\t{4000 + i}\t{name}\tFAILED\t1\t"
            "2026-12-10 12:00:00.000\t3.1s\t2s\t98.0%\t10 MB\t20 MB\t1 KB\t1 KB"
            for i, name in enumerate(names, start=1)]
    path = os.path.join(manager.log_dir, "trace.txt")
    with open(path, "w") as handle:
        handle.write("\n".join([HEADER, *rows]) + "\n")
    then = time.time() - 5
    os.utime(path, (then, then))
    return manager._parse_trace_file()


@pytest.mark.parametrize("name, process, label, check", [
    (CHOPPER, "CHOPPER", "CHOPPER (barcode01)", False),
    (BLAST, "BLASTN_VALIDATION", CHECKS[0], True),
    (MINIMAP2, "MINIMAP2_VALIDATION", CHECKS[2], True),
    (CUMULATIVE, "BLAST_CUMULATIVE_AGGREGATOR",
     "BLAST_CUMULATIVE_AGGREGATOR (barcode01:taxid263:blast)", True),
    (RUN + "VALIDATION:AGGREGATE_VALIDATION_LIVE",
     "AGGREGATE_VALIDATION_LIVE", "AGGREGATE_VALIDATION_LIVE", True),
    (RUN + "ASSEMBLY:FLYE (a (b):c)", "FLYE", "FLYE (a (b):c)", False),
    ("", "", "", False)])
def test_only_the_workflow_path_is_cut(name, process, label, check):
    assert (process_name(name), task_label(name)) == (process, label)
    assert _is_confirmation(name) is _is_confirmation(label) is check


def test_the_trace_names_each_failed_task_once_and_whole(tmp_path):
    parsed = _parsed(tmp_path, [BLAST, BLAST, BLAST_2, MINIMAP2, CHOPPER])
    assert parsed["failed_tasks"] == [*CHECKS, "CHOPPER (barcode01)"]
    assert {stage["name"] for stage in parsed["stages"]} == {
        "BLASTN_VALIDATION", "MINIMAP2_VALIDATION", "CHOPPER"}
    split = split_failed_tasks(parsed)
    assert (split.losing_reads, split.losing, split.checks) == (
        1, ["CHOPPER (barcode01)"], CHECKS)


def test_nextflows_error_names_the_task_as_the_trace_does():
    said = f"Error executing process > '{BLAST}'\n\nCaused by: exit 137"
    assert _failed_process_names(said) == [CHECKS[0]]


@pytest.mark.parametrize("failed, lost", [
    ([BLAST, BLAST_2, MINIMAP2], False),
    ([BLAST, BLAST_2, MINIMAP2, CHOPPER], True)])
def test_the_report_and_the_verdict_tell_a_check_from_a_lost_input(
        tmp_path, test_datasets, batch_output_dir, failed, lost):
    from nanometa_live.core.export.report_generator import ReportGenerator
    from nanometa_live.core.export.report_inputs import WatchlistInput
    from nanometa_live.viewmodels import verdict

    results = str(shutil.copytree(batch_output_dir, tmp_path / "results"))
    with open(os.path.join(results, ".nanometa.run.json"), "w") as handle:
        json.dump({"fingerprint": "x", "written_at": "2026-12-10T12:00:00"},
                  handle)
    parsed = _parsed(tmp_path, failed)
    backend = BackendManager(str(tmp_path / "backend"))
    backend.workflow_manager = MagicMock()
    backend.config = {"results_output_directory": results}
    assert backend._apply_terminal_workflow_status({
        "running": False, "errors": [], "exit_code": 0,
        "processes_complete": 46, **{key: parsed[key] for key in (
            "processes_failed", "failed_tasks")}})
    with open(os.path.join(results, ".nanometa.run.json")) as handle:
        assert json.load(handle)["failed_tasks"] == parsed["failed_tasks"]

    report = ReportGenerator(results, {"analysis_name": "Test"}).generate(
        str(tmp_path / "export"), include_raw=False,
        watchlist=WatchlistInput({}, None)).read_text()
    assert ("3 confirmation testing tasks failed: " + ", ".join(CHECKS)
            + " - the counts in this report are not affected") in report
    assert ("1 pipeline task failed and was skipped: CHOPPER (barcode01) - "
            "reads from it are absent from every count" in report) is lost
    assert ("absent from every count" in report) is lost

    hit = {"name": "Francisella tularensis", "taxid": 263,
           "detected_taxid": 263, "reads": 900, "threat_level": "critical",
           "alert_threshold": 10}
    with patch.object(verdict, "_get_active_watchlist_entries",
                      return_value=[hit]), \
         patch.object(verdict, "_check_pathogens_both",
                      return_value=([hit], [])):
        subtitle = verdict.gather_verdict(
            config={"main_dir": str(test_datasets["pathogen_detected"])},
            status=dict(backend.status), dir_seen=False,
            validation_has_results=False,
            available_samples=None).descriptor.subtitle
    assert ("1 pipeline task failed" in subtitle) is lost
    assert ("not in these counts" in subtitle) is lost
