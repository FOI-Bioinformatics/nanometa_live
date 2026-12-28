"""A batch run stopped after every barcode was classified is not partial.

On the Phase 5 rehearsal (2026-12-13) a batch run was stopped during
confirmation testing, after all eleven barcodes had been classified. The
verdict read "run stopped before its input was exhausted - counts are
partial" and the exported report "coverage is partial", both false: the
counts were complete; only confirmation testing was not. The chunk plan
says which barcodes were classified, so both now say what was left
unfinished. A plan with a barcode short of chunks keeps the old wording.
"""

import json

import pytest

from nanometa_live.app.tabs.verdict_states import VerdictDescriptor, with_failure_clauses
from nanometa_live.app.utils.batch_progress import clear_batch_progress_memo
from nanometa_live.core.export.run_status import read_final_run_status
from nanometa_live.viewmodels.verdict import classified_before_stop

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_memo():
    clear_batch_progress_memo()
    yield
    clear_batch_progress_memo()


def _tree(root, plan, done, final_status="stopped"):
    (root / "pipeline_info").mkdir(parents=True)
    (root / "pipeline_info" / "batch_chunk_plan.json").write_text(json.dumps(
        {s: {"files": n, "chunks": n} for s, n in plan.items()}))
    for sample, ids in done.items():
        d = root / "kraken2" / sample / "batch_reports"
        d.mkdir(parents=True)
        for k in ids:
            (d / f"batch_{k}.kraken2.report.txt").write_text("x")
    (root / ".nanometa.run.json").write_text(json.dumps(
        {"final_status": final_status, "stop_reason": "operator"}))
    return str(root)


def _descriptor():
    return VerdictDescriptor(
        state="ACTION_REQUIRED", icon="", icon_color="", title="ACTION REQUIRED",
        subtitle="13 of 129 watched pathogens above alert threshold",
        sub_color="", bg_color="", border_color="")


def _subtitle(**kw):
    return with_failure_clauses(_descriptor(), run_stopped=True,
                                stop_reason="operator", **kw).subtitle


def test_a_stop_after_classification_names_what_was_left():
    text = _subtitle(stopped_after_classification=True)
    assert "after every barcode was classified (operator)" in text
    assert "confirmation testing and later steps may be incomplete" in text
    assert "partial" not in text


def test_a_stop_during_classification_keeps_counts_are_partial():
    text = _subtitle()
    assert "run stopped before its input was exhausted (operator)" in text
    assert "counts are partial" in text


def test_every_barcode_classified_reads_true(tmp_path):
    root = _tree(tmp_path, {"barcode11": 1, "barcode12": 2},
                 {"barcode11": [0], "barcode12": [0, 1]})
    assert classified_before_stop(root) is True


def test_a_barcode_short_of_a_chunk_reads_false(tmp_path):
    root = _tree(tmp_path, {"barcode11": 1, "barcode12": 2},
                 {"barcode11": [0], "barcode12": [0]})
    assert classified_before_stop(root) is False


def test_no_plan_reads_false(tmp_path):
    assert classified_before_stop(str(tmp_path)) is False
    assert classified_before_stop(None) is False


def test_the_report_status_carries_it_for_a_stopped_run(tmp_path):
    root = _tree(tmp_path / "a", {"barcode11": 1}, {"barcode11": [0]})
    assert read_final_run_status(root)["classified_before_stop"] is True
    short = _tree(tmp_path / "b", {"barcode11": 2}, {"barcode11": [0]})
    assert read_final_run_status(short)["classified_before_stop"] is False
    done = _tree(tmp_path / "c", {"barcode11": 1}, {"barcode11": [0]},
                 final_status="completed")
    assert read_final_run_status(done)["classified_before_stop"] is False


def test_the_report_template_has_both_stop_clauses():
    from pathlib import Path

    import nanometa_live.core.export as export
    template = (Path(export.__file__).parent / "templates" / "report.html").read_text()
    assert "data.classified_before_stop" in template
    assert "after every barcode was classified; confirmation testing" in template
    assert "coverage is partial" in template
