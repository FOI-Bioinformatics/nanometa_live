"""What an on-demand validation may be refused for, and how its result is
worded (plan 4g, Task 9; design decisions 12, 17 and 20). Dash's dialog and
the ``/v2`` page state these sentences.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.core.workflow.validation_models import (
    FailedPart, ResultLine, ValidationOutcome, ValidationTarget)
from nanometa_live.viewmodels import on_demand

pytestmark = pytest.mark.unit

NAME = "Francisella tularensis"


@pytest.fixture
def run(tmp_path):
    """The configuration of a finished run that kept its classified reads."""
    data, results = tmp_path / "data", tmp_path / "results"
    (data / "genomes").mkdir(parents=True)
    (results / "kraken2").mkdir(parents=True)
    for sample in ("barcode01", "barcode02"):
        _classified(results, sample).write_bytes(b"\x1f\x8b")
    return {"data_dir": str(data), "genome_cache_dir": str(data),
            "results_output_directory": str(results),
            "pipeline_source": "remote:dev", "blast_validation": True}


def _classified(results, sample) -> Path:
    return Path(results) / "kraken2" / f"{sample}.kraken2.classified.fastq.gz"


def _target(**changes) -> ValidationTarget:
    return ValidationTarget(**{"taxid": 263, "name": NAME, "method": "blast",
                               **changes})


def _refusal(config, status=None, target=None):
    return on_demand.refusal(config, status or {}, target=target)


# -- refusals ------------------------------------------------------------------

def _orphan(config) -> int:
    """The run lock of an application that is gone, with its Nextflow (this
    test's process stands in for it) alive."""
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    import os
    lock = Path(config["results_output_directory"]) / ".nanometa.lock"
    lock.write_text(json.dumps({"pid": gone.pid, "nextflow_pid": os.getpid()}))
    return os.getpid()


def _every_refusal(config):
    """code -> refusal, each from the state it is about."""
    data = Path(config["data_dir"])
    found = {
        "visualization_only": _refusal(dict(config, visualization_only=True)),
        "starting": _refusal(config, {"running": True, "starting": True}),
        "running": _refusal(config, {"running": True}),
        "no_pipeline": _refusal(dict(config, pipeline_source="")),
        "invalid": _refusal(config, target=_target(method="bowtie")),
        "offline_genome": _refusal(dict(config, offline_mode=True),
                                   target=_target()),
    }
    with preparation_lock(data, "dash", IMPORT_WHAT):
        found["import_running"] = _refusal(config)
    with validation_lock(data, holder="dash", organism="Yersinia pestis"):
        found["busy"] = _refusal(config)
    _orphan(config)
    found["orphan"] = _refusal(config)
    (Path(config["results_output_directory"]) / ".nanometa.lock").unlink()
    for sample in ("barcode01", "barcode02"):
        _classified(config["results_output_directory"], sample).unlink()
    found["no_reads"] = _refusal(config)
    return found


def test_a_finished_run_is_not_refused(run):
    assert _refusal(run) is None
    (Path(run["data_dir"]) / "genomes" / "263.fasta").write_text(">g\nAC\n")
    entry = {"taxid": 263, "name": NAME}
    assert _refusal(dict(run, offline_mode=True),
                    target=_target(entry=entry)) is None
    # A missing genome is fetched when the machine is online.
    assert _refusal(run, target=_target(taxid=632)) is None


def test_each_refusal_has_its_own_sentence_and_names_no_path(run, tmp_path):
    found = _every_refusal(run)
    assert set(found) == set(on_demand.REFUSAL_CODES)
    for code, refusal in found.items():
        assert refusal is not None, code
        assert refusal.code == code, (code, refusal)
        assert refusal.title and refusal.sentence, code
        assert str(tmp_path) not in refusal.title + refusal.sentence, code
        assert "/" not in refusal.sentence, (code, refusal.sentence)
    assert len({r.sentence for r in found.values()}) == len(found)
    assert "Yersinia pestis" in found["busy"].sentence
    assert NAME in found["offline_genome"].sentence


def test_an_analysis_of_another_application_refuses_too(run):
    """Its lock on the results folder is read: this process's status says
    nothing about it."""
    from nanometa_live.core.workflow.run_lock import open_locked
    with open_locked(run["results_output_directory"]):
        assert _refusal(run).code == "running"
    assert _refusal(run) is None


def test_what_runs_is_stated_before_what_is_missing(run):
    """The order: what runs now, then the mode, the pipeline, the reads, and
    the organism last."""
    bad = dict(run, visualization_only=True, pipeline_source="",
               offline_mode=True, results_output_directory="")
    with validation_lock(Path(run["data_dir"]), holder="v2", organism="X"):
        assert _refusal(bad, {"running": True}, _target()).code == "running"
        assert _refusal(bad, {}, _target()).code == "busy"
    for key, value, code in (
            (None, None, "visualization_only"),
            ("visualization_only", False, "no_pipeline"),
            ("pipeline_source", "remote:dev", "no_reads"),
            ("results_output_directory", run["results_output_directory"],
             "offline_genome"),
            ("offline_mode", False, None)):
        if key:
            bad[key] = value
        refusal = _refusal(bad, {}, _target())
        assert (refusal and refusal.code) == code


def test_a_run_that_kept_no_classified_reads_is_refused(run):
    """V14: the pipeline takes the reads from
    ``kraken2/<sample>.kraken2.classified.fastq.gz``; the per-read output of
    the classifier is not enough."""
    results = run["results_output_directory"]
    _classified(results, "barcode02").unlink()
    (Path(results) / "kraken2" / "barcode02.kraken2.output.txt").write_text(
        "C\tr1\t263\t500\t263:1\n")
    # The other sample has its reads: a validation of all samples is possible,
    # one asked for in this sample is not, and the sentence names it.
    assert _refusal(run) is None
    assert _refusal(run, target=_target(sample="barcode01")) is None
    named = _refusal(run, target=_target(sample="barcode02"))
    assert named.code == "no_reads" and "barcode02" in named.sentence
    _classified(results, "barcode01").unlink()
    assert _refusal(run).code == "no_reads"
    # A sidecar file macOS writes beside a file is not a file of reads.
    (Path(results) / "kraken2" / "._barcode01.kraken2.classified.fastq.gz"
     ).write_bytes(b"x")
    assert _refusal(run).code == "no_reads"


def test_an_offline_genome_is_the_organisms_not_the_numbers(run):
    """A watched organism's genome is looked for under its entry; an
    unwatched one's never under its number alone."""
    offline = dict(run, offline_mode=True)
    (Path(run["data_dir"]) / "genomes" / "4005020.fasta").write_text(
        ">g\nACGT\n")
    entry = {"taxid": 1392, "db_taxid": 4005020, "name": "Bacillus anthracis"}
    target = _target(taxid=4005020, name="Bacillus_A anthracis", entry=entry)
    assert _refusal(offline, target=target) is None
    unwatched = _target(taxid=4005020, name="Bacillus_A anthracis")
    assert _refusal(offline, target=unwatched).code == "offline_genome"


# -- the offer -----------------------------------------------------------------

def test_the_offer_states_the_first_reason_and_who_runs(run):
    view = on_demand.gather_on_demand(run, {})
    assert (view.available, view.reason, view.running) == (True, None, None)
    assert [(m.value, m.label) for m in view.methods] == [
        ("blast", "BLAST"), ("minimap2", "minimap2"),
        ("both", "Both (BLAST + minimap2)")]
    assert all(m.detail.endswith(".") for m in view.methods)
    with validation_lock(Path(run["data_dir"]), holder="dash", organism=NAME):
        view = on_demand.gather_on_demand(run, {})
    assert not view.available and view.running == NAME
    assert view.reason == _busy_sentence(NAME)


def _busy_sentence(name):
    from nanometa_live.core.workflow.validation_lock import VALIDATION_RUNNING
    return VALIDATION_RUNNING.format(organism=name)


# -- the outcome ---------------------------------------------------------------

def _line(sample, method="blast", status="confirmed", validated=180, total=200,
          identity=97.5):
    return ResultLine(sample, method, status, validated, total, identity)


def _outcome(*lines, method="blast", failed=()):
    return ValidationOutcome(263, NAME, method, tuple(lines), tuple(failed))


def test_the_outcome_names_the_sample_in_view_else_the_deepest():
    outcome = _outcome(_line("barcode01", validated=1180, total=1200),
                       _line("barcode02", status="partial", validated=25,
                             total=40, identity=91.04))
    words = on_demand.outcome_words(outcome, None)
    assert words.sentence == (
        "Francisella tularensis in barcode01: 1,180 of 1,200 reads confirmed, "
        "mean identity 97.5% (confirmed).")
    assert (words.level, words.sample, words.method) == (
        "info", "barcode01", "blast")
    words = on_demand.outcome_words(outcome, "barcode02")
    assert words.sentence == (
        "Francisella tularensis in barcode02: 25 of 40 reads confirmed, "
        "mean identity 91.0% (partial).")
    assert (words.level, words.sample) == ("warning", "barcode02")


def test_a_sample_in_view_without_a_result_is_said_to_have_none():
    """The result of another sample never stands in for it unsaid."""
    words = on_demand.outcome_words(_outcome(_line("barcode01")), "barcode03")
    assert words.sentence == (
        "The validation gave no result for Francisella tularensis in "
        "barcode03. Francisella tularensis in barcode01: 180 of 200 reads "
        "confirmed, mean identity 97.5% (confirmed).")
    assert (words.level, words.sample) == ("warning", "barcode01")


def test_both_methods_are_stated_for_one_sample():
    outcome = _outcome(
        _line("barcode01"),
        _line("barcode01", "minimap2", "low", 60, 200, 88.0),
        _line("barcode02", total=50, validated=50), method="both")
    words = on_demand.outcome_words(outcome, None)
    assert words.sentence == (
        "Francisella tularensis in barcode01, BLAST: 180 of 200 reads "
        "confirmed, mean identity 97.5% (confirmed). minimap2: 60 of 200 "
        "reads confirmed, mean identity 88.0% (low confidence).")
    assert (words.level, words.sample, words.method) == (
        "warning", "barcode01", "both")


def test_a_failed_check_is_stated_beside_what_succeeded():
    outcome = _outcome(_line("barcode01"), method="both", failed=[
        FailedPart("barcode01", "minimap2"), FailedPart("barcode02", "blast")])
    words = on_demand.outcome_words(outcome, "barcode01")
    assert words.sentence == (
        "Francisella tularensis in barcode01, BLAST: 180 of 200 reads "
        "confirmed, mean identity 97.5% (confirmed). The check itself failed, "
        "so there is no new result, for barcode01 (minimap2), barcode02 "
        "(BLAST).")
    assert (words.level, words.method) == ("warning", "blast")
    # The sample in view is the one whose check failed: said once.
    words = on_demand.outcome_words(outcome, "barcode02")
    assert words.sentence.count("barcode02") == 1
    assert "gave no result" not in words.sentence


def test_many_failed_checks_are_counted():
    failed = [FailedPart(f"barcode{i:02d}", "blast") for i in range(2, 25)]
    sentence = on_demand.outcome_words(
        _outcome(_line("barcode01"), failed=failed), None).sentence
    assert "barcode07 (BLAST) and 17 more." in sentence
    assert "barcode08" not in sentence


def test_figures_that_were_not_recorded_are_not_zero():
    words = on_demand.outcome_words(
        _outcome(_line("barcode01", total=None, identity=None)), None)
    assert words.sentence == (
        "Francisella tularensis in barcode01: 180 of -- reads confirmed, "
        "mean identity not recorded (confirmed).")


def test_no_result_is_a_caution():
    words = on_demand.outcome_words(_outcome(), "barcode01")
    assert words.sentence == (
        "The validation finished and gave no result for Francisella "
        "tularensis.")
    assert (words.level, words.sample, words.method) == (
        "warning", None, "blast")


def test_the_module_imports_no_pydantic_and_no_api():
    """Dash imports it, and Dash must start without those packages."""
    code = ("import sys\n"
            "import nanometa_live.viewmodels.on_demand\n"
            "print([m for m in sys.modules if m.split('.')[0] in "
            "('pydantic', 'fastapi') or m.startswith('nanometa_live.api')])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, check=True)
    assert done.stdout.strip() == "[]"
