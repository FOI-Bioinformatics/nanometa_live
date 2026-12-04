"""The Preparation view (plan 4e, Task 7; design decisions 2, 6, 9, 13).

``gather_preparation`` states, for Dash and the ``/v2`` page alike, each
stage's last record and what is on disk for it, the database (named by its
folder only), the genome counts and one page of a genome list (F4, F5),
the tools, offline mode, what preparation runs, what Delete All deletes
(F6) and why a delete is refused during an analysis (D13). It never
raises and names no server path.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.utils.genome_manager import GenomeMetadata
from nanometa_live.core.workflow import preparation_records as records
from nanometa_live.core.workflow.preparation_state import (
    preparation_lock, write_record)
from nanometa_live.viewmodels import preparation as vp
from nanometa_live.viewmodels import preparation_texts as texts

pytestmark = pytest.mark.unit

PSEUDO = 2_057_967_092


class Genomes:
    """A genome cache: ``present`` maps a genome taxid to (name, blast,
    size in bytes)."""

    def __init__(self, present):
        self._metadata = {
            taxid: GenomeMetadata(
                taxid=taxid, species_name=name, accession=f"GCF_{taxid}.1",
                source="gtdb" if taxid > 4_000_000 else "ncbi",
                kingdom="Bacteria", fasta_path=f"/secret/genomes/{taxid}.fasta",
                blast_db_path=(f"/secret/blast/{taxid}.fasta" if blast else None),
                file_size=size)
            for taxid, (name, blast, size) in present.items()}
        self._blast = {t for t, (_n, blast, _s) in present.items() if blast}

    def has_genome(self, taxid):
        return taxid in self._metadata

    def has_blast_db(self, taxid):
        return taxid in self._blast


ENTRIES = [
    # A grafted agent: its own taxid is a pseudo-taxid, its genome is cached
    # under the database taxid (F4).
    {"name": "Bacillus anthracis", "taxid": PSEUDO, "db_taxid": 4_005_020,
     "enabled": True},
    {"name": "Francisella tularensis", "taxid": 263, "db_taxid": None,
     "enabled": True},
    # Switched off: present in the cache, counted nowhere but Delete All (F5).
    {"name": "Yersinia pestis", "taxid": 632, "db_taxid": None,
     "enabled": False},
    {"name": "Lyssavirus rabies", "taxid": 11292, "db_taxid": None,
     "enabled": True},
]

CACHE = Genomes({
    4_005_020: ("Bacillus_A anthracis", False, 5 * 1024 * 1024),
    632: ("Yersinia pestis", True, 4 * 1024 * 1024),
    11292: ("Lyssavirus rabies", True, 1024 * 1024),
})


@pytest.fixture
def config(tmp_path, monkeypatch):
    project, data = tmp_path / "project", tmp_path / "data"
    db = tmp_path / "databases" / "k2_standard_08gb"
    for path in (project, data, db):
        path.mkdir(parents=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"x" * 64)
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    return {"project_dir": str(project), "data_dir": str(data),
            "kraken_db": str(db), "offline_mode": False,
            "genome_cache_dir": str(data)}


def _gather(config, status=None, entries=ENTRIES, genomes=CACHE, **kwargs):
    return vp.gather_preparation(config=config, status=status or {},
                                 entries=entries, genome_manager=genomes,
                                 **kwargs)


def test_the_view_names_no_path(config, tmp_path):
    view = _gather(config, show="present")
    assert view.state == "ok", view.message
    assert view.database.name == "k2_standard_08gb"
    text = json.dumps(asdict(view))
    assert str(tmp_path) not in text
    assert "/secret/" not in text
    assert "/databases/" not in text


def test_a_malformed_query_is_never_an_error(config):
    for page, show in (("abc", "sideways"), ("-4", None), ("1e999", 7),
                       ("9" * 40, "present"), ("9" * 5000, "present"),
                       ("", ""), (None, "MISSING ")):
        view = _gather(config, page=page, show=show)
        assert view.state == "ok", (page, show, view.message)
        assert view.genomes.show in texts.SHOW_CHOICES
        assert 1 <= view.genomes.page <= max(view.genomes.pages, 1)
    assert _gather(config, show=" Present ").genomes.show == "present"
    deep = _gather(config, page="9" * 5000, show="present").genomes
    assert deep.page == deep.pages
    assert _gather(config, show="sideways").genomes.show == "missing"


def test_the_view_counts_switched_on_organisms_by_their_genome_taxid(config):
    """F4: a genome is named by its database taxid first; F5: genomes cover
    the switched-on watchlist only."""
    view = _gather(config)
    counts = view.genomes.counts
    assert (counts.present, counts.missing, counts.with_blast) == (2, 1, 1)
    assert counts.size_text == "6.0 MB"
    assert [(r.name, r.genome_taxid) for r in view.genomes.rows] == [
        ("Francisella tularensis", 263)]
    present = _gather(config, show="present").genomes.rows
    assert [(r.genome_taxid, r.blast) for r in present] == [
        (4_005_020, False), (11292, True)]
    assert present[0].source == "GTDB" and present[0].size_text == "5.0 MB"
    stages = {s.stage: s for s in view.stages}
    assert stages["download_genomes"].fact == (
        "2 of 3 reference genomes of the switched-on watchlist are present.")
    assert stages["build_blast_dbs"].fact == (
        "1 of 2 present reference genomes has a BLAST database.")


def test_delete_all_states_what_it_deletes(config):
    """F6: every genome in the cache (5), and how many belong to no
    switched-on organism (2: one switched off, one on no watchlist)."""
    cache = Genomes({
        4_005_020: ("Bacillus_A anthracis", True, 10),
        263: ("Francisella tularensis", True, 10),
        11292: ("Lyssavirus rabies", False, 10),
        632: ("Yersinia pestis", True, 10),
        562: ("Escherichia coli", False, 10),
    })
    view = _gather(config, genomes=cache)
    assert (view.delete_all.count, view.delete_all.outside_watchlist) == (5, 2)
    assert view.delete_all.sentence == (
        "5 genomes in the cache will be deleted with their BLAST databases; "
        "2 of them belong to no switched-on watchlist organism.")
    assert texts.delete_all_sentence(5, 2) == view.delete_all.sentence
    assert texts.delete_all_sentence(3, 0) == (
        "3 genomes in the cache will be deleted with their BLAST databases.")
    assert texts.delete_all_sentence(1, 1) == (
        "1 genome in the cache will be deleted with its BLAST database; it "
        "belongs to no switched-on watchlist organism.")
    assert texts.delete_all_sentence(4, 1) == (
        "4 genomes in the cache will be deleted with their BLAST databases; "
        "1 of them belongs to no switched-on watchlist organism.")
    assert texts.delete_all_sentence(0, 0) == (
        "The genome cache holds no genome; nothing will be deleted.")


def test_delete_is_refused_during_a_run(config):
    """D13: refused while an analysis runs or starts, or an on-demand
    validation runs; the refusal names what is running."""
    assert texts.delete_refusal({}) is None
    assert texts.delete_refusal(None) is None
    assert texts.delete_refusal({"running": True}) == texts.DELETE_DURING_RUN
    assert texts.delete_refusal({"running": True, "starting": True}) == \
        texts.DELETE_DURING_START
    assert texts.delete_refusal({"pipeline_status": "starting"}) == \
        texts.DELETE_DURING_START
    assert texts.delete_refusal({"running": False, "completed": True}) is None
    with patch.object(texts, "_on_demand_running", return_value=True):
        assert texts.delete_refusal({}) == texts.DELETE_DURING_ON_DEMAND
    assert _gather(config).delete_refused is None
    assert _gather(config, status={"running": True}).delete_refused == \
        texts.DELETE_DURING_RUN


def test_on_demand_validation_is_seen_through_the_jobs_of_this_process():
    """The app's job manager records each job it starts by name; a running
    on-demand validation job is one whose process is alive."""
    from types import SimpleNamespace

    from nanometa_live.app.utils import background_manager as bm

    class Manager:
        def __init__(self, names):
            self.names = names

        def _job_names(self):
            return self.names

    manager = Manager({4242: bm.ON_DEMAND_VALIDATION_JOB, 4343: "x.y"})
    with patch.object(bm, "_started", [manager]), \
            patch.object(bm.multiprocess, "active_children",
                         return_value=[SimpleNamespace(pid=4242)]):
        assert bm.on_demand_validation_running() is True
    with patch.object(bm, "_started", [manager]), \
            patch.object(bm.multiprocess, "active_children",
                         return_value=[SimpleNamespace(pid=4343)]):
        assert bm.on_demand_validation_running() is False


def test_each_stage_states_its_last_record_or_not_run_beside_the_disk(config):
    project_state = Path(config["project_dir"]) / ".nanometa"
    write_record(project_state, records.genomes_with_failures(
        2, 3, ["Francisella tularensis"]))
    view = _gather(config)
    assert [s.stage for s in view.stages] == [s.value for s in records.PrepStage]
    assert [s.label for s in view.stages] == list(records.STAGE_LABELS.values())
    stages = {s.stage: s for s in view.stages}
    genomes = stages["download_genomes"]
    assert genomes.record.level == "warnings"
    assert genomes.status_label == "Completed with warnings"
    assert genomes.record.details == ["Francisella tularensis"]
    verify = stages["verify_db"]
    assert verify.record is None and verify.status_label == "Not run"
    assert verify.fact == texts.DATABASE_COMPLETE
    assert stages["build_index"].fact == texts.INDEX_ABSENT
    assert stages["generate_mappings"].fact == texts.MAPPINGS_ABSENT
    assert stages["cache_taxonomy"].fact == texts.TAXONOMY_ABSENT
    assert stages["readiness_check"].fact == texts.READINESS_FACT


def test_what_runs_and_offline_mode_are_stated(config):
    with preparation_lock(Path(config["data_dir"]), "cli", "deploy"):
        view = _gather(dict(config, offline_mode=True))
    assert view.offline is True
    assert view.running.holder == "cli" and view.running.what == "deploy"
    assert view.running.sentence.startswith(
        "A preparation started from the command line (nanometa-prepare) is "
        "running (deploy).")
    assert _gather(config).running is None


def test_no_database_is_stated(config):
    view = _gather(dict(config, kraken_db=""))
    assert view.state == "ok"
    assert view.database.configured is False and view.database.name is None
    assert {s.stage: s.fact for s in view.stages}["verify_db"] == \
        texts.NO_DATABASE


def test_the_tools_are_named_without_their_paths(config):
    with patch("shutil.which",
               side_effect=lambda t: "/opt/bin/" + t if t == "datasets" else None):
        view = _gather(config)
    tools = {t.tool: t for t in view.tools}
    assert tools["datasets"].found and tools["datasets"].label == "NCBI datasets CLI"
    assert not tools["makeblastdb"].found
    assert "/opt/bin" not in json.dumps(asdict(view))


def test_a_failure_is_the_error_state_naming_its_type_logged_once(config, caplog):
    boom = RuntimeError(f"cannot read {config['data_dir']}/secret")
    with patch.object(vp, "_genomes_section", side_effect=boom), \
            caplog.at_level("ERROR"):
        first = _gather(config)
        _gather(config)
    assert first.state == "error"
    assert first.message == "The preparation state could not be read (RuntimeError)."
    assert config["data_dir"] not in json.dumps(asdict(first))
    assert sum("preparation view could not be built" in r.getMessage()
               for r in caplog.records) == 1


def test_the_cache_is_read_through_the_held_manager_or_a_reader(tmp_path,
                                                                 monkeypatch):
    """The process's genome manager is used when it is the folder's; any
    other folder is read by a reader that changes nothing."""
    from types import SimpleNamespace

    from nanometa_live.core.utils import genome_manager as gm
    from nanometa_live.viewmodels import preparation_genomes as pg

    held = SimpleNamespace(cache_dir=tmp_path.resolve())
    monkeypatch.setattr(gm, "_genome_manager", held)
    assert pg.genome_cache(str(tmp_path)) is held
    other = tmp_path / "other"
    reader = pg.genome_cache(str(other))
    assert isinstance(reader, pg.CacheReader)
    assert not other.exists()
    assert reader.has_genome(263) is False and pg.cached_metadata(reader) == {}
    (other / "genomes").mkdir(parents=True)
    (other / "genomes" / "263.fasta").write_text(">x\nACGT\n")
    assert pg.genome_cache(str(other)).has_genome(263) is True
