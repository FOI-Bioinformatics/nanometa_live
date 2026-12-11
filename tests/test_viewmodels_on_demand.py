"""What an on-demand validation may be refused for, and how its result is
worded (plan 4g, Task 9; design decisions 12, 17 and 20). Dash's dialog and
the ``/v2`` page state these sentences.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow import run_lock
from nanometa_live.core.workflow.run_lock import open_locked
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
    lock = Path(config["results_output_directory"]) / ".nanometa.lock"
    with patch.object(run_lock, "open", side_effect=PermissionError(13, "x"),
                      create=True):
        found["lock_unread"] = _refusal(config)
    lock.unlink()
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


def test_the_offer_says_when_its_reason_ends_without_an_event(run):
    """Read again by the page then, as ``controls.start.recheck`` is (R13).
    This application's own analysis and validation announce their end."""
    def recheck(status=None, own=None, **changed):
        return on_demand.gather_on_demand(
            dict(run, **changed), status or {}, own=own).recheck
    data, results = Path(run["data_dir"]), run["results_output_directory"]
    assert not recheck() and not recheck({"running": True})
    assert not recheck({"running": True, "starting": True})
    assert not recheck(own=NAME) and not recheck(pipeline_source="")
    with validation_lock(data, holder="dash", organism=NAME):
        assert recheck()
    with preparation_lock(data, "cli", IMPORT_WHAT):
        assert recheck()
    with open_locked(results):
        assert recheck()
        assert not recheck({"running": True})
    assert not recheck()
    with patch.object(on_demand, "read_orphan_run",
                      return_value={"nextflow_pid": 1}):
        assert recheck()
    with patch.object(on_demand, "analysis_lock_held", side_effect=OSError):
        assert recheck()
    assert on_demand.unread_offer(OSError()).recheck


def test_the_offer_reads_the_running_validation_once(run, monkeypatch):
    """Its reason and who runs describe one moment."""
    asked = []
    monkeypatch.setattr(on_demand, "running_validation",
                        lambda folder: asked.append(folder))
    view = on_demand.gather_on_demand(run, {})
    assert len(asked) == 1 and view.available and view.running is None


def test_this_servers_own_validation_comes_before_the_lock(run):
    with validation_lock(Path(run["data_dir"]), holder="dash", organism="X"):
        view = on_demand.gather_on_demand(run, {}, own=NAME)
    assert (view.running, view.reason) == (NAME, _busy_sentence(NAME))
    assert _refusal(run) is None
    assert on_demand.refusal(run, {}, target=None, own=NAME).code == "busy"


# -- the organism asked for ----------------------------------------------------

def _card(name, entry_id, *, taxid=4005050, detected=True, offered=True):
    return SimpleNamespace(name=name, entry_id=entry_id, entry_key=None,
                           counted_taxid=taxid if detected else None,
                           detected=detected, can_validate=offered)


def _row(taxid, name, *, offered=True, watched=False):
    return SimpleNamespace(taxid=taxid, name=name, can_validate=offered,
                           watched=watched)


def _view(watched=(), rows=(), state="ok", message=""):
    return SimpleNamespace(state=state, message=message, watched=tuple(watched),
                           rows=tuple(rows))


def _resolved(view, taxid=4005050, **asked):
    asked = {"sample": "barcode01", "method": "blast", **asked}
    return on_demand.resolve_target(view, {"blast_validation": True}, taxid,
                                    **asked)


def test_the_entry_named_decides_among_cards_of_one_node():
    view = _view([_card("Burkholderia mallei", "m"),
                  _card("Burkholderia pseudomallei", "p")])
    assert _resolved(view, entry_id="p").name == "Burkholderia pseudomallei"
    assert _resolved(view, entry_id="m").name == "Burkholderia mallei"
    refused = _resolved(view)
    assert refused.code == "invalid"
    assert refused.sentence == on_demand.SHARED_NODE.format(
        sample="barcode01",
        names="Burkholderia mallei, Burkholderia pseudomallei")


def test_a_number_of_one_entry_or_of_a_row_needs_no_entry():
    view = _view([_card("Burkholderia mallei", "m"),
                  _card("Burkholderia pseudomallei", "p", detected=False)],
                 [_row(562, "Escherichia coli"),
                  _row(1423, "Bacillus subtilis", offered=False)])
    target = _resolved(view)
    assert (target.taxid, target.name, target.sample, target.method) == (
        4005050, "Burkholderia mallei", "barcode01", "blast")
    assert _resolved(view, 562).name == "Escherichia coli"
    assert _resolved(view, 1423).sentence == on_demand.not_offered_sentence(
        {"blast_validation": True}, "barcode01")


@pytest.mark.parametrize("entry_id, taxid", [
    ("p", 4005050), ("m", 562), ("unknown", 4005050)])
def test_an_entry_that_does_not_count_the_number_is_refused(entry_id, taxid):
    view = _view([_card("Burkholderia mallei", "m"),
                  _card("Burkholderia pseudomallei", "p", detected=False)],
                 [_row(562, "Escherichia coli")])
    refused = _resolved(view, taxid, entry_id=entry_id)
    assert (refused.code, refused.sentence) == (
        "invalid", on_demand.ENTRY_NOT_COUNTED.format(sample="barcode01"))


def test_a_view_without_rows_is_refused_with_its_own_cause():
    refused = _resolved(_view(state="not_measured", message="No report yet."))
    assert (refused.code, refused.sentence) == ("invalid", "No report yet.")
    # An error's message may carry a path.
    refused = _resolved(_view(state="error", message="/secret/path"))
    assert (refused.code, refused.sentence) == (
        "unexpected", on_demand.VIEW_UNREAD)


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
    # The sample in view is the one whose checks failed: said once.
    words = on_demand.outcome_words(
        _outcome(_line("barcode01"), failed=[FailedPart("barcode02", "blast")]),
        "barcode02")
    assert words.sentence.count("barcode02") == 1
    assert "gave no result" not in words.sentence


def test_many_failed_checks_are_counted():
    failed = [FailedPart(f"barcode{i:02d}", "blast") for i in range(2, 25)]
    sentence = on_demand.outcome_words(
        _outcome(_line("barcode01"), failed=failed), None).sentence
    assert "barcode07 (BLAST) and 17 more." in sentence
    assert "barcode08" not in sentence


def test_the_failed_checks_of_the_sample_in_view_are_named_first():
    """The sentence names six at most, and the operator looks at this one."""
    failed = [FailedPart(f"barcode{i:02d}", method) for i in range(1, 10)
              for method in ("blast", "minimap2")]
    outcome = _outcome(_line("barcode10"), _line("barcode10", "minimap2"),
                       method="both", failed=failed)
    words = on_demand.outcome_words(outcome, "barcode09")
    assert ("so there is no new result, for barcode09 (BLAST), barcode09 "
            "(minimap2), barcode01 (BLAST)") in words.sentence
    assert words.sentence.endswith("and 12 more.")
    assert words.level == "warning"
    # All samples together: in the order of the samples.
    assert "for barcode01 (BLAST)" in on_demand.outcome_words(
        outcome, None).sentence


@pytest.mark.parametrize("given, silent", [
    ("blast", "minimap2"), ("minimap2", "BLAST")])
def test_a_method_without_a_result_or_a_failure_is_stated(given, silent):
    words = on_demand.outcome_words(
        _outcome(_line("barcode01", given), method="both"), "barcode01")
    assert words.sentence.endswith(f"(confirmed). {silent} gave no result.")
    assert (words.level, words.method) == ("warning", given)


def test_a_result_of_both_methods_in_one_leaves_none_silent():
    words = on_demand.outcome_words(
        _outcome(_line("barcode01", "both"), method="both"), None)
    assert "gave no result" not in words.sentence and words.level == "info"


def test_a_silent_method_of_the_sample_in_view_is_not_hidden_by_a_failed_one():
    words = on_demand.outcome_words(
        _outcome(_line("barcode01"), _line("barcode01", "minimap2"),
                 method="both", failed=[FailedPart("barcode02", "blast")]),
        "barcode02")
    assert words.sentence.startswith(
        "minimap2 gave no result for Francisella tularensis in barcode02. ")
    assert "for barcode02 (BLAST)" in words.sentence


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
