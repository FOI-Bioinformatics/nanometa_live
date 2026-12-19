"""The preparation engine's stage entry points and the records they return.

Plan 4e, Task 2 (design decisions D1, D2, D4, D7; corrections F4, F5). Each
stage is run through ``MobileLabPreparer.run_stage`` or ``run_all`` and
returns a ``StageRecord`` whose level says what happened: a genome stage
with failed fetches reads ``warnings`` and names them, never ``done``.

Network, subprocesses and the watchlist singleton are replaced by fakes; the
cancel test drives the real ``download_genomes_batch`` with its network
methods replaced, so the three-wide fetch and its cancel are exercised.
"""

import threading
from pathlib import Path

import pytest

from nanometa_live.core.utils.genome_manager import (
    GenomeDownloadManager,
    normalise_download_entry,
)
from nanometa_live.core.workflow.mobile_lab_preparer import (
    MobileLabPreparer,
    PrepStage,
    genome_taxid_for_entry,
)
from nanometa_live.core.workflow.preparation_records import (
    LEVELS,
    StageRecord,
)

pytestmark = pytest.mark.unit


# -- fakes --------------------------------------------------------------


class FakeGenomes:
    """A genome manager that records what it was asked to check and fetch."""

    def __init__(self, present=(), fail=(), blast=()):
        self.present = set(present)
        self.fail = set(fail)
        self.blast = set(blast)
        self.checked = []
        self.fetched = []
        self.batches = []
        self.blast_asked = None

    def has_genome(self, taxid):
        self.checked.append(taxid)
        return taxid in self.present

    def download_genome(self, taxid, name, **kwargs):
        self.fetched.append(taxid)
        if taxid in self.fail:
            return None
        self.present.add(taxid)
        return Path(f"/genomes/{taxid}.fasta")

    def download_genomes_batch(self, entries, max_workers=None,
                               progress_callback=None, kingdom_hint=None,
                               cancelled=lambda: False):
        self.batches.append(([dict(e) for e in entries], max_workers))
        out = {}
        for entry in entries:
            if cancelled():
                break
            norm = normalise_download_entry(entry)
            out[norm["taxid"]] = self.download_genome(
                norm["taxid"], norm.get("name", ""))
        return out

    def build_missing_blast_dbs_detailed(self, retry=True, taxids=None,
                                         cancelled=lambda: False):
        self.blast_asked = list(taxids) if taxids is not None else None
        return {"built": 0, "already_present": len(self.blast), "failed": []}


class FakeMapper:
    instances = []

    def __init__(self):
        self.loaded = []
        self.mapped = None
        FakeMapper.instances.append(self)

    def load_database(self, path):
        self.loaded.append(path)

    def generate_mappings(self, entries, **kwargs):
        self.mapped = list(entries)


class FakeCache:
    exported = []

    def export_snapshot(self, path):
        FakeCache.exported.append(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("{}")
        return 3


class FakeReport:
    ready = True
    critical_failures = []


class FakeChecker:
    def check_readiness(self, config, home=None, watchlist_entries=None):
        return FakeReport()


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """Every stage's outside world replaced; returns a builder."""
    FakeMapper.instances = []
    FakeCache.exported = []
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "proj"))
    monkeypatch.setattr(
        "nanometa_live.core.utils.kraken_utils.verify_kraken_db",
        lambda p: True)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_database_hash",
        lambda p: "abc")
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_cache_path",
        lambda p: tmp_path / "mappings.json")
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.TaxidMapper", FakeMapper)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda *a, **k: None)
    monkeypatch.setattr(
        "nanometa_live.core.utils.offline_cache.OfflineTaxonomyCache",
        FakeCache)
    monkeypatch.setattr(
        "nanometa_live.core.workflow.readiness_checker.ReadinessChecker",
        FakeChecker)
    monkeypatch.setattr("shutil.which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile."
        "kingdom_hint_for_database", lambda config: None)

    def build(genomes, entries, config=None):
        monkeypatch.setattr(
            "nanometa_live.core.utils.genome_manager.get_genome_manager",
            lambda *a, **k: genomes)
        prep = MobileLabPreparer(
            dict(config or {"kraken_db": str(tmp_path / "db")}),
            nanometa_home=str(tmp_path / "home"),
            watchlist_entries=entries,
        )
        monkeypatch.setattr(prep, "_ensure_inspect_file", lambda db: None)
        return prep

    return build


def _index_file(tmp_path):
    return tmp_path / "proj" / ".nanometa" / "mappings" / "abc_index.json"


ENTRIES = [
    {"name": "Escherichia coli", "taxid": 562, "enabled": True},
    {"name": "Staphylococcus aureus", "taxid": 1280, "enabled": True},
    {"name": "Francisella tularensis", "taxid": 263, "enabled": True},
]


# -- tests --------------------------------------------------------------


def test_every_stage_returns_a_record_with_a_known_level(engine):
    prep = engine(FakeGenomes(present={562, 1280, 263}), ENTRIES)
    for stage in PrepStage:
        record = prep.run_stage(stage)
        assert isinstance(record, StageRecord)
        assert record.stage == stage.value
        assert record.level in LEVELS
        assert record.sentence
        assert StageRecord.from_dict(record.to_dict()) == record
    with pytest.raises(ValueError):
        StageRecord.from_dict({**record.to_dict(), "stage": "brew_coffee"})
    with pytest.raises(ValueError):
        StageRecord.from_dict({**record.to_dict(), "level": "green"})


@pytest.mark.parametrize("skip_existing", [True, False])
def test_the_genome_stage_never_fetches_a_present_genome(engine, skip_existing):
    genomes = FakeGenomes(present={1280})
    prep = engine(genomes, ENTRIES)
    prep.run_stage(PrepStage.DOWNLOAD_GENOMES, skip_existing=skip_existing)
    assert 1280 not in genomes.fetched
    assert sorted(genomes.fetched) == [263, 562]

    genomes = FakeGenomes(present={1280})
    prep = engine(genomes, ENTRIES)
    records = prep.run_all(skip_existing=skip_existing)
    assert [r.stage for r in records] == [s.value for s in PrepStage]
    assert 1280 not in genomes.fetched
    # Every genome was fetched with at most three at a time.
    assert all(workers == 3 for _, workers in genomes.batches)


def test_a_genome_stage_with_failures_reads_warnings_and_names_them(engine):
    entries = ENTRIES + [
        {"name": "Yersinia pestis", "taxid": 632, "enabled": True}]
    genomes = FakeGenomes(present={632}, fail={263})
    prep = engine(genomes, entries)
    record = prep.run_stage(PrepStage.DOWNLOAD_GENOMES)
    assert record.level == "warnings"
    assert "Francisella tularensis" in record.details
    assert "Escherichia coli" not in record.details
    assert dict(record.counts) == {"fetched": 2, "failed": 1, "present": 1}
    assert "could not be downloaded" in record.sentence


def test_switched_off_organisms_get_mappings_but_no_genome(engine):
    entries = ENTRIES + [
        {"name": "Bacillus anthracis", "taxid": 1392, "enabled": False}]
    genomes = FakeGenomes()
    prep = engine(genomes, entries)
    prep.run_stage(PrepStage.GENERATE_MAPPINGS)
    mapped = FakeMapper.instances[-1].mapped
    assert sorted(e["taxid"] for e in mapped) == [263, 562, 1280, 1392]

    prep.run_stage(PrepStage.DOWNLOAD_GENOMES)
    assert 1392 not in genomes.fetched
    assert 1392 not in genomes.checked

    prep.run_stage(PrepStage.BUILD_BLAST_DBS)
    assert sorted(genomes.blast_asked) == [263, 562, 1280]


def test_genomes_are_named_by_the_database_taxid_first(engine):
    entries = [{"name": "Bacillus anthracis", "taxid": 1392,
                "db_taxid": 4005020, "enabled": True}]
    assert genome_taxid_for_entry(entries[0]) == 4005020
    assert genome_taxid_for_entry({"taxid": 11292}) == 11292
    assert genome_taxid_for_entry({"name": "x"}) is None

    genomes = FakeGenomes()
    prep = engine(genomes, entries)
    record = prep.run_stage(PrepStage.DOWNLOAD_GENOMES)
    assert genomes.checked == [4005020]
    assert genomes.fetched == [4005020]
    assert record.counts["fetched"] == 1
    # The batch still receives the NCBI taxid to ask a public database.
    handed = genomes.batches[0][0][0]
    assert normalise_download_entry(handed)["_fetch_taxid"] == 1392

    genomes = FakeGenomes(present={4005020})
    prep = engine(genomes, entries)
    prep.run_stage(PrepStage.BUILD_BLAST_DBS)
    assert genomes.blast_asked == [4005020]


def test_the_blast_stage_never_rebuilds_a_complete_database(
        engine, tmp_path, monkeypatch):
    built = []

    def fake_build(self, taxid):
        built.append(taxid)
        Path(f"{self.blast_dir / f'{taxid}.fasta'}.nhr").write_text("x")
        return True, None

    monkeypatch.setattr(
        GenomeDownloadManager, "_build_blast_db_with_reason", fake_build)
    # The constructor's scan names discovered files through NCBI and
    # builds missing databases itself; neither belongs in this test.
    monkeypatch.setattr(
        GenomeDownloadManager, "_resolve_species_name",
        lambda self, taxid: (f"taxid {taxid}", "Bacteria"))
    monkeypatch.setattr(
        GenomeDownloadManager, "_build_missing_blast_dbs", lambda self: None)
    cache = tmp_path / "cache"
    (cache / "genomes").mkdir(parents=True)
    (cache / "blast").mkdir(parents=True)
    for taxid in (562, 1280, 263):
        (cache / "genomes" / f"{taxid}.fasta").write_text(">s\nACGT\n")
    (cache / "blast" / "562.fasta.nhr").write_text("x")
    manager = GenomeDownloadManager(cache_dir=str(cache))

    entries = [dict(ENTRIES[0]), dict(ENTRIES[1]),
               {**ENTRIES[2], "enabled": False}]
    prep = engine(manager, entries)
    record = prep.run_stage(PrepStage.BUILD_BLAST_DBS)
    assert built == [1280]
    assert record.level == "done"
    assert record.counts["built"] == 1
    assert record.counts["present"] == 1

    built.clear()
    prep.run_all(skip_existing=False)
    assert built == []


def test_run_alone_redoes_the_index_and_run_all_skips_it_when_asked(
        engine, tmp_path):
    index = _index_file(tmp_path)
    index.parent.mkdir(parents=True)
    index.write_text("{}")
    (tmp_path / "mappings.json").write_text("{}")
    snapshot = tmp_path / "home" / "cache" / "taxonomy_snapshot.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("{}")
    prep = engine(FakeGenomes(present={562, 1280, 263}), ENTRIES)

    record = prep.run_stage(PrepStage.BUILD_INDEX)
    assert record.level == "done"
    assert FakeMapper.instances[-1].loaded
    record = prep.run_stage(PrepStage.GENERATE_MAPPINGS)
    assert record.level == "done"
    record = prep.run_stage(PrepStage.CACHE_TAXONOMY)
    assert record.level == "done"
    assert FakeCache.exported

    FakeMapper.instances = []
    FakeCache.exported = []
    records = {r.stage: r for r in prep.run_all(skip_existing=True)}
    assert records["build_index"].level == "skipped"
    assert records["generate_mappings"].level == "skipped"
    assert records["cache_taxonomy"].level == "skipped"
    assert FakeMapper.instances == []
    assert FakeCache.exported == []

    records = {r.stage: r for r in prep.run_all(skip_existing=False)}
    assert records["build_index"].level == "done"
    assert records["cache_taxonomy"].level == "done"


def test_a_failed_verify_or_index_stops_run_all(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.utils.kraken_utils.verify_kraken_db",
        lambda p: False)
    prep = engine(FakeGenomes(), ENTRIES,
                  config={"kraken_db": "/srv/secret/db"})
    records = prep.run_all()
    assert [(r.stage, r.level) for r in records] == [("verify_db", "failed")]
    # A record is read from another computer: it names no server path.
    assert "/srv/secret" not in records[0].sentence
    assert not any("/srv/secret" in d for d in records[0].details)

    monkeypatch.setattr(
        "nanometa_live.core.utils.kraken_utils.verify_kraken_db",
        lambda p: True)

    class BrokenMapper(FakeMapper):
        def load_database(self, path):
            raise OSError(f"cannot read {path}")

    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.TaxidMapper", BrokenMapper)
    genomes = FakeGenomes()
    prep = engine(genomes, ENTRIES, config={"kraken_db": "/srv/secret/db"})
    records = prep.run_all(skip_existing=False)
    assert [(r.stage, r.level) for r in records] == [
        ("verify_db", "done"), ("build_index", "failed")]
    assert "/srv/secret" not in records[1].sentence
    assert "OSError" in records[1].sentence
    assert genomes.fetched == []


def test_cancel_is_checked_between_stages_and_between_genomes(
        engine, tmp_path, monkeypatch):
    # Between stages: a cancel raised while the index is built stops the
    # run before the mappings; no record is written for a stage not run.
    flag = threading.Event()

    class CancellingMapper(FakeMapper):
        def load_database(self, path):
            flag.set()

    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.TaxidMapper",
        CancellingMapper)
    prep = engine(FakeGenomes(), ENTRIES)
    records = prep.run_all(skip_existing=False, cancelled=flag.is_set)
    assert [r.stage for r in records] == ["verify_db", "build_index"]

    # Between genomes: the real three-wide batch; the first fetches to
    # finish raise the cancel, and no fetch starts after it.
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.TaxidMapper", FakeMapper)
    manager = GenomeDownloadManager(cache_dir=str(tmp_path / "cache"))
    monkeypatch.setattr(manager, "get_kingdoms_batch",
                        lambda taxids: {t: "Viruses" for t in taxids})
    cancel = threading.Event()
    barrier = threading.Barrier(3, timeout=5)
    started, completed = [], []
    lock = threading.Lock()

    def fetch(taxid, name, query_taxid=None):
        with lock:
            started.append((taxid, cancel.is_set()))
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        cancel.set()
        path = manager.genomes_dir / f"{taxid}.fasta"
        path.write_text(">s\nACGT\n")
        with lock:
            completed.append(taxid)
        return path, f"acc{taxid}"

    monkeypatch.setattr(manager, "_download_virus_genome", fetch)
    entries = [{"name": f"Virus {i}", "taxid": 10000 + i, "enabled": True}
               for i in range(6)]
    prep = engine(manager, entries)
    record = prep.run_stage(PrepStage.DOWNLOAD_GENOMES,
                            cancelled=cancel.is_set)
    assert record.level == "cancelled"
    assert not any(flag_at_start for _, flag_at_start in started)
    assert 1 <= len(started) <= 3
    assert record.counts["fetched"] == len(completed)
    assert record.counts["not_attempted"] == 6 - len(started)


def test_prepare_still_returns_the_cli_summary(engine):
    genomes = FakeGenomes(fail={263})
    prep = engine(genomes, ENTRIES)
    result = prep.prepare(skip_existing=True)
    assert result.success is True
    assert result.stages_completed == [s.value for s in PrepStage]
    assert result.stages_failed == []
    assert result.genomes_downloaded == 2
    assert result.genomes_failed == 1
    assert any("could not be downloaded" in w for w in result.warnings)
    assert "Francisella tularensis" in result.warnings


def test_offline_the_genome_stage_fetches_nothing_and_says_what_is_missing(
        engine):
    genomes = FakeGenomes(present={562})
    prep = engine(genomes, ENTRIES,
                  config={"kraken_db": "/db", "offline_mode": True})
    record = prep.run_stage(PrepStage.DOWNLOAD_GENOMES)
    assert genomes.fetched == []
    assert genomes.batches == []
    assert record.level == "warnings"
    assert sorted(record.details) == [
        "Francisella tularensis", "Staphylococcus aureus"]
    assert "bundle" in record.sentence
    assert record.counts["missing"] == 2
    assert record.counts["present"] == 1
