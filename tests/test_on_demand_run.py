"""The on-demand validation engine (plan 4g Task 7).

A cancel ends Nextflow and what it started, the genome is the organism's own,
and only a validation that succeeded joins the list later validations run
(defects V1, V4, V6, V7, V8, V10, V11, V13 and V14 of the plan's design).
Nextflow is a script on PATH (``tests/on_demand_rig.py``), so the launch, the
signals and the read-back are the validator's own.
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from nanometa_live.core.config import parameter_mapping as pm
from nanometa_live.core.utils.genome_manager import GenomeDownloadManager
from nanometa_live.core.workflow import bundle_children
from nanometa_live.core.workflow import on_demand_genomes
from nanometa_live.core.workflow import on_demand_validator as odv
from nanometa_live.core.workflow import validation_lock as vl
from nanometa_live.core.workflow.bundle_children import run_child
from nanometa_live.core.workflow.on_demand_genomes import (
    fetch_genome, genome_of, on_demand_file)
from nanometa_live.core.workflow.on_demand_validator import (
    ResultLine, ValidationCancelled, ValidationFailed, ValidationTarget)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, current_holder, preparation_lock)
from tests.on_demand_rig import Rig

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="POSIX only"),
]

NAME = "Francisella tularensis"
#: A select agent as the in-house databases hold it: the reads are counted
#: under a node of the database, and the preparation knows both numbers.
ANTHRAX = {"name": "Bacillus anthracis", "taxid": 1392, "taxid_ncbi": 1392,
           "db_taxid": 4005020}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


def _alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _gone(pid: int, within: float = 5.0) -> bool:
    deadline = time.monotonic() + within
    while _alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


class Manager:
    """A genome manager that records what it was asked and, while it
    "downloads", who held the preparation lock."""

    offline_mode = False

    def __init__(self, rig, *, during=None, writes=True):
        self.rig, self.during, self.writes = rig, during, writes
        self.asked, self.holders = [], []
        self.genomes_dir = rig.data / "genomes"

    def in_folder(self, folder):
        self.genomes_dir = folder / "genomes"
        self.genomes_dir.mkdir(parents=True)
        return self

    def download_genomes_batch(self, entries, **_kwargs):
        from nanometa_live.core.utils.genome_manager import genome_cache_taxid
        self.asked.extend(dict(e) for e in entries)
        self.holders.append(current_holder(self.rig.data))
        if self.during:
            self.during()
        if not self.writes:
            return {genome_cache_taxid(e): None for e in entries}
        fetched = {}
        for entry in entries:
            number = genome_cache_taxid(entry)
            fetched[number] = self.genomes_dir / f"{number}.fasta"
            fetched[number].parent.mkdir(parents=True, exist_ok=True)
            fetched[number].write_text(">g\nACGT\n")
        return fetched


# -- Cancel (V1) ---------------------------------------------------------------

def test_a_cancel_ends_nextflow_and_its_child(rig):
    rig.genome(263)
    rig.mode("hang")
    began = time.monotonic()
    with pytest.raises(ValidationCancelled):
        rig.validate(cancelled=lambda: rig.launch() is not None)
    launch = rig.launch()
    assert _gone(launch["pid"]) and _gone(launch["child"])
    # SIGTERM was enough: the grace period was not waited out.
    assert time.monotonic() - began < bundle_children.CHILD_GRACE_S


def test_a_nextflow_that_ignores_the_signal_is_killed_after_the_grace(
        rig, monkeypatch):
    monkeypatch.setattr(bundle_children, "CHILD_GRACE_S", 0.5)
    rig.genome(263)
    rig.mode("stubborn")
    with pytest.raises(ValidationCancelled):
        rig.validate(cancelled=lambda: rig.launch() is not None)
    launch = rig.launch()
    assert _gone(launch["pid"]) and _gone(launch["child"])


def test_a_cancel_asked_in_another_process_reaches_the_validation(rig):
    """The request is the file ``ask_cancel`` writes; the engine asks the
    held lock for it, as Dash's worker does."""
    rig.genome(263)
    rig.mode("hang")

    def ask():
        while rig.launch() is None:
            time.sleep(0.02)
        assert vl.ask_cancel(rig.data)

    asking = threading.Thread(target=ask)
    asking.start()
    target = ValidationTarget(263, NAME, "blast")
    with vl.validation_lock(rig.data, holder="dash", organism=NAME) as held:
        with pytest.raises(ValidationCancelled):
            rig.validator().validate(target, rig.config, held=held,
                                     cancelled=held.cancel_asked,
                                     say=rig.said.append)
    asking.join()
    assert _gone(rig.launch()["pid"])


def test_a_cancel_during_the_fetch_starts_nothing(rig):
    asked = threading.Event()
    manager = Manager(rig, during=asked.set)
    with pytest.raises(ValidationCancelled):
        rig.validate(manager=manager, cancelled=asked.is_set)
    # The fetch in progress finished; nothing was launched or listed.
    assert len(manager.asked) == 1
    assert rig.launch() is None
    assert rig.said[-1] == f"Fetching the reference genome of {NAME}..."
    assert list((rig.results / "on_demand_validation").iterdir()) == []
    assert rig.failure_logs() == []


def test_a_cancel_before_anything_fetches_nothing(rig):
    manager = Manager(rig)
    with pytest.raises(ValidationCancelled):
        rig.validate(manager=manager, cancelled=lambda: True)
    assert manager.asked == [] and rig.launch() is None


def test_a_fetch_that_fails_while_a_cancel_is_asked_is_a_cancel(rig):
    asked = []
    manager = Manager(rig, during=lambda: asked.append(1), writes=False)
    with pytest.raises(ValidationCancelled):
        rig.validate(manager=manager, cancelled=lambda: bool(asked))


def test_a_cancel_writes_no_failure_log(rig):
    rig.genome(263)
    rig.mode("hang")
    with pytest.raises(ValidationCancelled):
        rig.validate(cancelled=lambda: rig.launch() is not None)
    assert rig.failure_logs() == []


# -- Failures (V6) -------------------------------------------------------------

def _names_no_path(sentence, rig):
    assert str(rig.results.parent) not in sentence and "/" not in sentence


def test_a_failure_writes_one_and_names_no_path(rig):
    rig.genome(263)
    rig.mode("fail")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    _names_no_path(failed.value.sentence, rig)
    assert NAME in failed.value.sentence
    (log,) = rig.failure_logs()
    text = log.read_text()
    assert "--validation_only" in text and str(rig.data) in text
    assert "stdout of the run" in text and "the pipeline broke" in text


def test_a_missing_nextflow_is_its_own_failure(rig, monkeypatch):
    rig.genome(263)
    monkeypatch.setenv("PATH", "/nonexistent")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    assert "Nextflow was not found" in failed.value.sentence
    _names_no_path(failed.value.sentence, rig)
    assert len(rig.failure_logs()) == 1


@pytest.mark.parametrize("change, words", [
    ({"pipeline_source": ""}, "pipeline source"),
    ({"offline_mode": True}, "offline mode"),
])
def test_what_is_missing_is_named_before_anything_starts(rig, change, words):
    manager = Manager(rig)
    with pytest.raises(ValidationFailed) as failed:
        rig.validate(manager=manager, config={**rig.config, **change})
    assert words in failed.value.sentence
    _names_no_path(failed.value.sentence, rig)
    assert manager.asked == [] and rig.launch() is None


def test_a_stored_genome_without_a_sequence_is_named(rig):
    """The batch download answers a file that is there without asking anyone,
    so nothing was looked up and the sentence must not say so."""
    entry = {"name": NAME, "taxid": 263, "taxid_ncbi": 263}
    rig.genome(263).write_text("")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate(ValidationTarget(263, NAME, "blast", entry=entry),
                     manager=GenomeDownloadManager(cache_dir=str(rig.data),
                                                   scan=False))
    assert rig.web.asked == []
    assert "holds no sequence" in failed.value.sentence
    _names_no_path(failed.value.sentence, rig)
    assert rig.launch() is None


def test_a_log_that_was_not_written_is_not_promised(rig):
    rig.genome(263)
    rig.mode("fail")
    (rig.results / "logs").write_text("a file where the folder belongs")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    assert NAME in failed.value.sentence and "log" not in failed.value.sentence


def test_an_environment_that_cannot_be_read_is_a_failure(rig, monkeypatch):
    rig.genome(263)

    def denied(config):
        raise PermissionError(13, "Permission denied", "/secret/cache")

    monkeypatch.setattr(odv.NextflowManager, "_build_nextflow_env",
                        staticmethod(denied))
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    _names_no_path(failed.value.sentence, rig)
    assert "/secret/cache" in rig.failure_logs()[0].read_text()


def test_a_data_folder_that_cannot_be_written_is_a_failure(rig, monkeypatch):
    def denied(*_args):
        raise PermissionError(13, "Permission denied", "/secret/lock")

    monkeypatch.setattr(on_demand_genomes, "preparation_lock", denied)
    with pytest.raises(ValidationFailed) as failed:
        rig.validate(manager=Manager(rig))
    assert "could not be stored" in failed.value.sentence
    _names_no_path(failed.value.sentence, rig)


def test_a_validation_past_its_time_is_stopped(rig, monkeypatch):
    """The configured limit still ends the whole process group: SIGTERM
    first, SIGKILL after the grace."""
    monkeypatch.setattr(odv, "_validation_timeout_seconds", lambda config: 1.5)
    rig.genome(263)
    rig.mode("hang")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate()
    launch = rig.launch()
    assert _gone(launch["pid"]) and _gone(launch["child"])
    assert "did not finish" in failed.value.sentence
    assert "time" in rig.failure_logs()[0].read_text()
    assert rig.checks() == []


# -- What a launch is handed (2026-12-13) ---------------------------------------

def _run_aggregate(rig):
    """The run's aggregate: B. melitensis (29459) in two samples, and 263
    from the main run."""
    return rig.aggregate({
        "barcode01": {"29459": {"taxid": 29459, "validation_method": "blast",
                                "blast_hits": 40, "validation_status": "confirmed"},
                      "263": {"taxid": 263, "validation_method": "blast",
                              "blast_hits": 2, "validation_status": "rejected"}},
        "barcode03": {"29459": {"taxid": 29459, "validation_method": "minimap2",
                                "mapped_reads": 12, "validation_status": "partial"}},
    })


def test_a_launch_names_only_the_organism_asked_for(rig):
    """The main run's organisms are not checked again: in a batch run their
    tasks carry a chunk number and the cache never served them, so every
    check ran all of them (64 on the Phase 5 rehearsal) and passed 30 min."""
    main_run = rig.results / "pipeline_input" / "pathogen_genomes.json"
    main_run.parent.mkdir(parents=True)
    main_run.write_text(json.dumps({"29459": str(rig.genome(29459))}))
    mine = str(rig.genome(263))
    rig.validate()
    assert rig.flag("--taxids_to_validate") == "263"
    assert rig.launch()["genomes"] == {"263": mine}


def test_the_other_organisms_stay_in_the_aggregate(rig):
    """nanometanf rebuilds the aggregate over the organism it checks and
    carries the others over from the copy it is handed; the checked
    organism's earlier entry is replaced."""
    before = _run_aggregate(rig)
    rig.genome(263)
    rig.validate()
    handed = Path(rig.flag("--validation_previous_aggregate"))
    assert handed.parent == rig.results / "on_demand_validation"
    assert json.loads(handed.read_text())["results"] == before
    after = rig.aggregate()
    assert after["barcode01"]["29459"] == before["barcode01"]["29459"]
    assert after["barcode03"] == before["barcode03"]
    assert after["barcode01"]["263"]["blast_hits"] == 180
    assert after["barcode02"]["263"]["blast_hits"] == 10


def test_a_run_without_an_aggregate_hands_none(rig):
    """And a copy left by an earlier launch is not handed in its place."""
    stale = rig.results / "on_demand_validation" / "previous_validation_results.json"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text(json.dumps({"results": {"barcode09": {}}}))
    rig.genome(263)
    rig.validate()
    assert "--validation_previous_aggregate" not in rig.launch()["argv"]
    assert not stale.exists()


def test_an_unreadable_aggregate_is_not_handed(rig):
    """nanometanf stops on a file it cannot read; the other organisms are
    still shown from their own result files."""
    path = rig.results / "validation" / "validation_results.json"
    path.parent.mkdir(parents=True)
    path.write_text("{ not json")
    rig.genome(263)
    rig.validate()
    assert "--validation_previous_aggregate" not in rig.launch()["argv"]


def test_a_failed_or_cancelled_check_records_nothing(rig):
    rig.genome(263)
    rig.mode("fail")
    with pytest.raises(ValidationFailed):
        rig.validate()
    assert rig.checks() == []

    (rig.fake / "launch.json").unlink()
    rig.mode("hang")
    with pytest.raises(ValidationCancelled):
        rig.validate(cancelled=lambda: rig.launch() is not None)
    assert rig.checks() == []

    rig.mode("ok")
    rig.validate()
    assert rig.checks() == ["263"]


# -- The lock ------------------------------------------------------------------

def test_the_child_is_recorded_in_the_lock(rig):
    rig.genome(263)
    rig.mode("hang")
    seen = []

    def look():
        if rig.launch() is None:
            return False
        seen.append(vl.running_validation(rig.data))
        return True

    with pytest.raises(ValidationCancelled):
        rig.validate(cancelled=look, holder="dash")
    assert seen[0] == vl.RunningValidation(NAME, "dash", rig.launch()["pid"],
                                           False)
    assert vl.running_validation(rig.data) is None


def test_run_child_names_the_child_once_it_runs():
    started = []
    done = run_child(["sh", "-c", "echo $$"], timeout=10, capture_output=True,
                     text=True, on_start=started.append)
    assert started == [int(done.stdout)]


def test_a_child_that_cannot_be_recorded_does_not_run_on():
    started = []

    def record(pid):
        started.append(pid)
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        run_child(["sleep", "60"], timeout=60, on_start=record)
    assert _gone(started[0])


# -- The genome (V13, V8) ------------------------------------------------------

@pytest.mark.parametrize("number", [4005020, 1392])
def test_a_watched_entrys_prepared_genome_is_found_under_either_number(
        rig, number):
    genome = rig.genome(number, "B. anthracis")
    target = ValidationTarget(4005020, "Bacillus_A anthracis", "blast",
                              entry=ANTHRAX)
    assert genome_of(target, rig.data / "genomes",
                     taxids_are_ncbi=True) == genome
    manager = Manager(rig)
    rig.validate(target, manager=manager)
    assert manager.asked == []


def test_a_genome_prepared_under_the_entrys_own_number_is_found(rig):
    """An entry without an NCBI number is prepared under the number the
    preparation gave it, which is not the reads' taxid."""
    entry = {"name": "Novel agent", "taxid": 2_000_000_123}
    genome = rig.genome(2_000_000_123, "Novel agent")
    target = ValidationTarget(4009999, "Novel agent", "blast", entry=entry)
    assert genome_of(target, rig.data / "genomes",
                     taxids_are_ncbi=False) == genome


def test_an_invalid_file_is_passed_over_for_the_next(rig):
    rig.genome(4005020).write_text("<html>not found</html>")
    good = rig.genome(1392)
    target = ValidationTarget(4005020, "Bacillus_A anthracis", "blast",
                              entry=ANTHRAX)
    assert genome_of(target, rig.data / "genomes",
                     taxids_are_ncbi=True) == good


def test_the_genome_list_names_the_reads_taxid(rig):
    genome = rig.genome(1392)
    rig.validate(ValidationTarget(4005020, "Bacillus_A anthracis", "blast",
                                  entry=ANTHRAX))
    assert rig.launch()["genomes"] == {"4005020": str(genome)}
    assert rig.flag("--taxids_to_validate") == "4005020"


@pytest.mark.parametrize("ncbi", [False, True])
def test_another_organisms_genome_under_the_same_number_is_not_used(
        rig, asked, ncbi):
    """Node 1392 of a database can be *B. subtilis* while ``1392.fasta`` is
    the *B. anthracis* genome the preparation stored under its NCBI number.
    A grafted node carries such a number in an NCBI-numbered database too."""
    anthracis = rig.genome(1392, "Bacillus anthracis")
    row = ValidationTarget(1392, "Bacillus subtilis", "blast")
    genomes = rig.data / "genomes"
    assert genome_of(row, genomes, taxids_are_ncbi=ncbi) is None
    own = ValidationTarget(1392, "Bacillus_A anthracis", "blast")
    assert genome_of(own, genomes, taxids_are_ncbi=ncbi) is not None

    before = anthracis.read_bytes()
    rig.validate(row, taxids_are_ncbi=ncbi, manager=(
        GenomeDownloadManager(cache_dir=str(rig.data), scan=False)))
    assert rig.launch()["genomes"] == {
        "1392": str(on_demand_file(row, genomes))}
    assert anthracis.read_bytes() == before


def test_the_shared_genome_of_an_unwatched_row_needs_its_name(rig):
    """Without a recorded name nothing says whose genome the file is."""
    genome = rig.genome(263, None)
    row = ValidationTarget(263, "Francisella tularensis", "blast")
    genomes = rig.data / "genomes"
    assert genome_of(row, genomes, taxids_are_ncbi=True) is None
    rig.genome(263, "Francisella tularensis")
    assert genome_of(row, genomes, taxids_are_ncbi=True) == genome


def test_a_renamed_watched_entry_keeps_its_genome_on_an_ncbi_database(rig):
    """The entry's number is NCBI's there, so a genome stored under the
    organism's earlier name is still its genome."""
    genome = rig.genome(5207, "Filobasidiella neoformans")
    entry = {"taxid": 5207, "taxid_ncbi": 5207, "db_taxid": 4005100,
             "name": "Cryptococcus neoformans"}
    target = ValidationTarget(4005100, "Cryptococcus neoformans", "blast",
                              entry=entry)
    assert genome_of(target, rig.data / "genomes",
                     taxids_are_ncbi=True) == genome


@pytest.fixture
def asked(monkeypatch):
    """The real genome manager with every network call recorded."""
    calls = []

    def record(name, answer):
        def call(self, *args, **kwargs):
            calls.append((name, args))
            return answer(self, *args, **kwargs) if callable(answer) else answer
        monkeypatch.setattr(GenomeDownloadManager, name, call)

    def write(self, accession, taxid):
        path = self.genomes_dir / f"{taxid}.fasta"
        path.write_text(">g\nACGT\n")
        return path

    record("get_kingdoms_batch", lambda self, taxids: {})
    record("fetch_ncbi_accessions_batch", lambda self, taxids: {})
    record("fetch_ncbi_accession", None)
    record("fetch_gtdb_accession", ("GCF_000000001.1", {}))
    record("_download_ncbi_genome", write)
    record("_download_ncbi_genome_by_taxid", (None, None))
    record("_download_virus_genome", (None, None))
    return calls


def _ncbi_numbers(calls):
    """Every taxid an NCBI call was given."""
    numbers = []
    for name, args in calls:
        if name in ("get_kingdoms_batch", "fetch_ncbi_accessions_batch"):
            numbers.extend(args[0])
        elif name in ("fetch_ncbi_accession", "_download_ncbi_genome_by_taxid"):
            numbers.append(args[0])
    return numbers


@pytest.mark.parametrize("target, ncbi", [
    # A row of a database with numbers of its own.
    (ValidationTarget(1392, "Bacillus subtilis", "blast"), False),
    # A grafted node of an NCBI-numbered database: only GTDB writes the
    # genus so, and NCBI knows no such name or number.
    (ValidationTarget(4005020, "Bacillus_A anthracis", "blast"), True),
    # A grafted node whose name does not show it: nothing tells its number
    # from a backbone one, so no unwatched row's number is asked about.
    (ValidationTarget(4007169, "Francisella tularensis", "blast"), True),
    (ValidationTarget(263, "Francisella tularensis", "blast"), True),
])
def test_a_database_only_taxid_is_never_sent_to_ncbi(rig, asked, target, ncbi):
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    (rig.data / "genomes").mkdir()
    path = fetch_genome(target, manager, taxids_are_ncbi=ncbi,
                        data_dir=rig.data, holder="v2")
    assert path == on_demand_file(target, rig.data / "genomes")
    assert _ncbi_numbers(asked) == []
    assert ("fetch_gtdb_accession", (target.name,)) in asked


def test_an_unwatched_organism_not_found_by_name_starts_nothing(
        rig, asked, monkeypatch):
    def no_hit(self, name, **_kwargs):
        asked.append(("fetch_gtdb_accession", (name,)))
    monkeypatch.setattr(GenomeDownloadManager, "fetch_gtdb_accession", no_hit)
    (rig.data / "genomes").mkdir()
    row = ValidationTarget(4007169, "Francisella tularensis", "blast")
    with pytest.raises(ValidationFailed) as failed:
        rig.validate(row, taxids_are_ncbi=True, manager=(
            GenomeDownloadManager(cache_dir=str(rig.data), scan=False)))
    sentence = failed.value.sentence
    assert "by the name Francisella tularensis" in sentence
    assert "Watchlist & Preparation page" in sentence
    _names_no_path(sentence, rig)
    assert _ncbi_numbers(asked) == []
    assert ("fetch_gtdb_accession", (row.name,)) in asked
    assert rig.launch() is None
    # The folder the fetch used is gone again.
    assert list((rig.data / "genomes" / "on_demand").iterdir()) == []


def test_a_watched_entry_is_asked_for_by_its_ncbi_number(rig, asked):
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    (rig.data / "genomes").mkdir()
    monkey = ValidationTarget(4005020, "Bacillus_A anthracis", "blast",
                              entry=ANTHRAX)
    with pytest.raises(ValidationFailed):
        # No kingdom came back, so the fetch asks NCBI by number, finds
        # nothing, and says so.
        fetch_genome(monkey, manager, taxids_are_ncbi=True, data_dir=rig.data,
                     holder="v2")
    assert set(_ncbi_numbers(asked)) == {1392}


def test_the_fetch_holds_the_preparation_lock_for_the_fetch_only(rig):
    manager = Manager(rig)
    rig.validate(manager=manager, holder="dash")
    assert manager.holders == [("dash", "Download genome for validation")]
    assert current_holder(rig.data) is None
    assert rig.said == [
        "Preparing the validation...",
        f"Fetching the reference genome of {NAME}...",
        "Running the pipeline...",
        "Reading the results...",
    ]


def test_a_busy_preparation_lock_ends_the_validation_with_its_sentence(rig):
    manager = Manager(rig)
    with preparation_lock(rig.data, "dash", "Run all"):
        with pytest.raises(ValidationFailed) as failed:
            rig.validate(manager=manager)
    assert failed.value.sentence == busy_sentence("dash", "Run all")
    assert manager.asked == [] and rig.launch() is None


def test_a_present_genome_needs_no_preparation_lock(rig):
    rig.genome(263)
    with preparation_lock(rig.data, "dash", "Run all"):
        rig.validate()
    assert "Fetching" not in " ".join(rig.said)


# -- The command (V14 and what earlier audits pinned) --------------------------

def test_the_input_folder_is_not_needed_when_classified_reads_exist(rig):
    rig.genome(263)
    rig.classified()
    rig.validate(input_dir=str(rig.input.parent / "unplugged"))
    assert rig.flag("--reads_dir") == str(rig.results / "kraken2")


def test_without_classified_reads_the_input_folder_is_used(rig):
    rig.genome(263)
    rig.validate()
    assert rig.flag("--reads_dir") == str(rig.input)


@pytest.mark.parametrize("folder", [None, "unplugged"])
def test_without_any_reads_nothing_is_launched(rig, folder):
    rig.genome(263)
    with pytest.raises(ValidationFailed) as failed:
        rig.validate(input_dir=folder and str(rig.input.parent / folder))
    assert "reads" in failed.value.sentence
    _names_no_path(failed.value.sentence, rig)
    assert rig.launch() is None


def test_the_command_resumes_the_main_run(rig, tmp_path):
    rig.genome(263)
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    rig.config.update(offline_mode=True, nxf_plugins_dir=str(plugins))
    rig.validate()
    launch = rig.launch()
    argv = launch["argv"]
    assert argv[:2] == ["run", rig.config["pipeline_source"]]
    assert "-resume" in argv and "--validation_only" in argv
    assert "--run_validation" in argv and "-r" not in argv
    assert os.path.realpath(launch["cwd"]) == os.path.realpath(rig.data)
    assert rig.flag("-work-dir") == str(rig.data / "work")
    assert rig.flag("--kraken2_output_dir") == str(rig.results / "kraken2")
    assert rig.flag("--outdir") == str(rig.results)
    assert rig.flag("--validation_method") == "blast"
    assert rig.flag("-profile") == "conda"
    ceilings = pm.resource_ceiling_params(rig.config)
    assert rig.flag("--max_cpus") == "6"
    assert rig.flag("--max_memory") == ceilings["max_memory"]
    assert launch["env"]["NXF_OFFLINE"] == "true"
    assert launch["env"]["NXF_PLUGINS_PATH"] == str(plugins)
    # A process group of its own, which a cancel can end.
    assert launch["pgid"] == launch["pid"] == launch["sid"]


# -- The outcome (V4, V10, V11) ------------------------------------------------

def test_the_outcome_holds_every_samples_published_result(rig):
    rig.genome(263)
    outcome = rig.validate()
    assert (outcome.taxid, outcome.name, outcome.method) == (263, NAME, "blast")
    assert outcome.results == (
        ResultLine("barcode01", "blast", "confirmed", 180, 200, 97.5),
        ResultLine("barcode02", "blast", "low", 10, 40, 97.5),
    )


def test_an_earlier_record_supplies_no_figure(rig):
    """A record an earlier version wrote replaced the pipeline's result of
    the pair, whatever its age."""
    rig.genome(263)
    folder = rig.results / "on_demand_validation"
    folder.mkdir()
    (folder / "barcode01_263_validation.json").write_text(json.dumps({
        "sample_id": "barcode01", "taxid": 263, "species": NAME,
        "total_reads": 5, "validated_reads": 1, "percent_validated": 20.0,
        "percent_identity_mean": 80.0, "validation_method": "blast",
        "validation_status": "low"}))
    outcome = rig.validate()
    assert [(r.sample, r.validated, r.total) for r in outcome.results] == [
        ("barcode01", 180, 200), ("barcode02", 10, 40)]


def test_a_validation_writes_no_record_of_its_figures(rig):
    rig.genome(263)
    rig.validate()
    assert list((rig.results / "on_demand_validation").glob(
        "*_validation.json")) == []


def test_files_published_a_moment_ago_are_read(rig, monkeypatch):
    """The pipeline's files are as old as its exit; the readers skip a file
    inside its stability window, and the outcome must not."""
    rig.genome(263)
    rig.mode("empty")
    real = run_child

    def run_and_publish(cmd, **kwargs):
        done = real(cmd, **kwargs)
        rig.blast_result("barcode01", 263)
        return done

    monkeypatch.setattr(odv, "run_child", run_and_publish)
    (line,) = rig.validate().results
    assert (line.sample, line.validated, line.identity) == ("barcode01", 1, 98.0)
    # No file recorded how many reads were checked.
    assert line.total is None


def test_no_result_is_an_outcome_without_lines(rig):
    rig.genome(263)
    rig.mode("empty")
    assert rig.validate().results == ()


def test_only_the_methods_asked_for_are_in_the_outcome(rig):
    rig.genome(263)
    rig.mode("empty")
    rig.minimap2_result("barcode01", 263, identity=0.0)
    assert rig.validate().results == ()
    for method in ("minimap2", "both"):
        (line,) = rig.validate(ValidationTarget(263, NAME, method)).results
        assert (line.method, line.validated, line.total) == ("minimap2", 45, 50)
        # 0 is the reader's word for "not carried".
        assert line.identity is None


def test_the_database_profile_is_read_from_disk_when_not_handed_in(
        rig, monkeypatch):
    """Dash's worker is a process of its own: it holds no mappings."""
    from nanometa_live.core.taxonomy.database_profile import DatabaseProfile
    asked = []

    def profile(database):
        asked.append(database)
        return DatabaseProfile(taxids_are_ncbi=False)

    monkeypatch.setattr(odv, "load_profile_for_db", profile)
    rig.config["kraken_db"] = "/db"
    manager = Manager(rig)
    rig.validate(ValidationTarget(1392, "Bacillus subtilis", "blast"),
                 manager=manager, taxids_are_ncbi=None)
    assert asked == ["/db"]
    assert manager.asked == [{"taxid": None, "db_taxid": 1392,
                              "taxid_ncbi": None, "name": "Bacillus subtilis",
                              "gtdb_taxonomy": None}]


@pytest.mark.parametrize("offline", [False, True])
def test_the_fetch_goes_through_the_shared_manager(rig, monkeypatch, offline):
    """It carries the application's offline mode; a manager made for the
    validation would fetch whatever the switch says."""
    from nanometa_live.core.utils import genome_manager
    given = []
    shared = Manager(rig)
    shared.offline_mode = offline
    monkeypatch.setattr(genome_manager, "get_genome_manager",
                        lambda **kwargs: given.append(kwargs) or shared)
    if offline:
        with pytest.raises(ValidationFailed, match="offline mode"):
            rig.validate()
    else:
        rig.validate()
    assert given == [{"cache_dir": str(rig.data)}]
    assert len(shared.asked) == (0 if offline else 1)
