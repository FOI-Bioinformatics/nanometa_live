"""Preparation outputs are complete or absent; a cancel starts no new work.

Plan 4e, Task 4 (design decision D4). A genome FASTA, a BLAST database set
and a taxid mapping file are written under a temporary name and renamed only
when complete, so an interrupted write (a full disk, a failed makeblastdb, a
killed process) never leaves a file that ``has_genome`` or ``has_blast_db``
reads as present. The genome and BLAST batches ask ``cancelled`` before each
item, so a cancel starts no new fetch or build; items in progress finish.

Network calls and subprocesses are replaced by fakes.
"""

import errno
import io
import json
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import pytest

from nanometa_live.core.taxonomy.taxid_mapping import TaxidMappingCollection
from nanometa_live.core.utils import atomic_write
from nanometa_live.core.utils.genome_manager import GenomeDownloadManager

pytestmark = pytest.mark.unit

FASTA = ">chr1 test genome\n" + "ACGT" * 2000 + "\n"
BLAST_SUFFIXES = (".ndb", ".nhr", ".nin", ".njs", ".not", ".nsq", ".ntf",
                  ".nto")


@pytest.fixture
def manager(tmp_path):
    return GenomeDownloadManager(cache_dir=str(tmp_path / "cache"))


def _disk_full(*args, **kwargs):
    raise OSError(errno.ENOSPC, "No space left on device")


def _partial_copyfileobj(src, dst, *args, **kwargs):
    """Write half of the source, then fail as a full disk does."""
    data = src.read()
    dst.write(data[: len(data) // 2])
    _disk_full()


def _partial_move(src, dst, *args, **kwargs):
    """A cross-device move that fills the disk halfway through the copy."""
    data = Path(src).read_bytes()
    Path(dst).write_bytes(data[: len(data) // 2])
    _disk_full()


def _partial_copy2(src, dst, *args, **kwargs):
    return _partial_move(src, dst)


def _datasets_stub(cmd, *args, **kwargs):
    """``datasets download`` writing an archive that holds one genome."""
    out = Path(cmd[cmd.index("--filename") + 1])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("ncbi_dataset/data/GCF_1/genomic.fna", FASTA)
    out.write_bytes(buf.getvalue())
    return subprocess.CompletedProcess(cmd, 0, "", "")


def _genome_leftovers(manager, taxid):
    return sorted(p.name for p in manager.genomes_dir.iterdir()
                  if str(taxid) in p.name)


# -- genome FASTA ---------------------------------------------------------


def test_an_interrupted_genome_write_leaves_no_genome(manager, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run",
        _datasets_stub)
    monkeypatch.setattr(shutil, "copyfileobj", _partial_copyfileobj)
    monkeypatch.setattr(shutil, "move", _partial_move)

    assert manager._download_ncbi_genome("GCF_1", 1392) is None
    assert not manager.has_genome(1392)
    assert not (manager.genomes_dir / "1392.fasta").exists()
    assert _genome_leftovers(manager, 1392) == []


def test_a_downloaded_genome_arrives_whole(manager, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run",
        _datasets_stub)

    path = manager._download_ncbi_genome("GCF_1", 1392)
    assert path == manager.genomes_dir / "1392.fasta"
    assert path.read_text() == FASTA
    assert _genome_leftovers(manager, 1392) == ["1392.fasta"]


def test_an_invalid_download_never_reaches_the_final_name(manager,
                                                          monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")

    def run(cmd, *args, **kwargs):
        out = Path(cmd[cmd.index("--filename") + 1])
        with zipfile.ZipFile(out, "w") as zf:
            zf.writestr("ncbi_dataset/data/GCF_1/genomic.fna", "<html>error")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run", run)
    assert manager._download_ncbi_genome("GCF_1", 1392) is None
    assert _genome_leftovers(manager, 1392) == []


def test_an_interrupted_genome_import_leaves_no_genome(manager, tmp_path,
                                                       monkeypatch):
    source = tmp_path / "upload.fasta"
    source.write_text(FASTA)
    monkeypatch.setattr(shutil, "copyfileobj", _partial_copyfileobj)
    monkeypatch.setattr(shutil, "copy2", _partial_copy2)
    monkeypatch.setattr(shutil, "copyfile", _partial_copy2)

    with pytest.raises(OSError):
        manager.import_genome_with_taxid(str(source), 1392)
    assert not manager.has_genome(1392)
    assert _genome_leftovers(manager, 1392) == []

    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "1393.fasta").write_text(FASTA)
    with pytest.raises(OSError):
        manager.import_genomes_from_directory(str(folder))
    assert not manager.has_genome(1393)
    assert _genome_leftovers(manager, 1393) == []


# -- BLAST database set ---------------------------------------------------


def _makeblastdb_stub(written, returncode=0, raise_exc=None):
    """A makeblastdb that writes ``written`` suffixes at ``-out``."""
    def run(cmd, *args, **kwargs):
        out = cmd[cmd.index("-out") + 1]
        for suffix in written:
            Path(f"{out}{suffix}").write_bytes(b"x" * 16)
        if raise_exc is not None:
            raise raise_exc
        return subprocess.CompletedProcess(cmd, returncode, "",
                                           "" if returncode == 0 else
                                           "BLAST Database creation error")
    return run


def _with_genome(manager, taxid):
    (manager.genomes_dir / f"{taxid}.fasta").write_text(FASTA)


@pytest.mark.parametrize("stub", [
    _makeblastdb_stub([".nhr"], returncode=1),
    _makeblastdb_stub([".nhr", ".nin"],
                      raise_exc=subprocess.TimeoutExpired("makeblastdb", 300)),
], ids=["fails", "times-out"])
def test_an_interrupted_blast_build_leaves_no_database(manager, monkeypatch,
                                                       stub):
    _with_genome(manager, 1392)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run", stub)

    assert manager.build_blast_db(1392) is False
    assert not manager.has_blast_db(1392)
    assert list(manager.blast_dir.iterdir()) == []


def test_a_built_blast_database_is_placed_with_its_marker_last(manager,
                                                               monkeypatch):
    _with_genome(manager, 1392)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run",
        _makeblastdb_stub(BLAST_SUFFIXES))
    placed = []
    real_replace = atomic_write.os.replace

    def replace(src, dst):
        placed.append(Path(dst).name)
        return real_replace(src, dst)

    monkeypatch.setattr("os.replace", replace)
    assert manager.build_blast_db(1392) is True
    assert manager.has_blast_db(1392)
    assert sorted(p.name for p in manager.blast_dir.iterdir()) == sorted(
        f"1392.fasta{s}" for s in BLAST_SUFFIXES)
    blast_names = [n for n in placed if n.startswith("1392.fasta.n")]
    assert sorted(blast_names) == sorted(f"1392.fasta{s}"
                                         for s in BLAST_SUFFIXES)
    assert blast_names[-1] == "1392.fasta.nhr"


def test_a_makeblastdb_that_writes_no_marker_is_a_failure(manager,
                                                          monkeypatch):
    _with_genome(manager, 1392)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        "nanometa_live.core.utils.genome_manager.subprocess.run",
        _makeblastdb_stub([".nin", ".nsq"]))
    assert manager.build_blast_db(1392) is False
    assert list(manager.blast_dir.iterdir()) == []


# -- taxid mapping file ----------------------------------------------------


def test_an_interrupted_mapping_write_leaves_the_previous_file(tmp_path,
                                                               monkeypatch):
    path = tmp_path / "abc_mappings.json"
    first = TaxidMappingCollection(database_path="/db/one")
    assert first.save(str(path)) is True
    before = path.read_bytes()

    second = TaxidMappingCollection(database_path="/db/two")
    monkeypatch.setattr(atomic_write.os, "fsync", _disk_full)
    assert second.save(str(path)) is False
    assert path.read_bytes() == before
    assert json.loads(before)["database_path"] == "/db/one"
    assert [p.name for p in tmp_path.iterdir()] == ["abc_mappings.json"]


# -- cancel inside the batches ---------------------------------------------


def _slow_virus_fetch(manager, started, lock, cancel):
    def fetch(taxid, name, query_taxid=None):
        with lock:
            started.append((taxid, cancel.is_set()))
        time.sleep(0.2)
        path = manager.genomes_dir / f"{taxid}.fasta"
        path.write_text(FASTA)
        return path, f"acc{taxid}"
    return fetch


def test_a_cancel_starts_no_new_fetch(manager, monkeypatch):
    cancel = threading.Event()
    started, lock = [], threading.Lock()
    monkeypatch.setattr(manager, "get_kingdoms_batch",
                        lambda taxids: {t: "Viruses" for t in taxids})
    monkeypatch.setattr(manager, "_download_virus_genome",
                        _slow_virus_fetch(manager, started, lock, cancel))
    entries = [{"name": f"Virus {i}", "taxid": 10000 + i} for i in range(9)]

    results = manager.download_genomes_batch(
        entries, max_workers=3,
        progress_callback=lambda done, total, name: cancel.set(),
        cancelled=cancel.is_set)

    assert 1 <= len(started) <= 3
    assert not any(flag for _, flag in started)
    assert sorted(results) == sorted(t for t, _ in started)
    for taxid, _ in started:
        assert manager.has_genome(taxid)
    for i in range(9):
        if (10000 + i) not in results:
            assert not manager.has_genome(10000 + i)


def test_a_cancel_starts_no_new_blast_build(manager, monkeypatch):
    taxids = list(range(20000, 20009))
    for taxid in taxids:
        _with_genome(manager, taxid)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    cancel = threading.Event()
    started, lock = [], threading.Lock()

    def build(taxid):
        with lock:
            started.append((taxid, cancel.is_set()))
        time.sleep(0.2)
        # The first builds to finish raise the cancel before their worker
        # is free to take the next item.
        cancel.set()
        return True

    monkeypatch.setattr(manager, "build_blast_db", build)
    progress = []
    built = manager.build_blast_dbs_batch(
        taxids, max_workers=3,
        on_progress=lambda done, total, taxid: progress.append(taxid),
        cancelled=cancel.is_set)

    assert 1 <= len(started) <= 3
    assert not any(flag for _, flag in started)
    assert built == len(started)
    assert sorted(progress) == sorted(t for t, _ in started)


# -- kingdoms are asked by the taxid NCBI can answer ------------------------


def test_kingdoms_are_looked_up_by_the_fetch_taxid(manager, monkeypatch):
    asked = []

    def kingdoms(taxids):
        asked.append(list(taxids))
        return {1392: "Viruses"}

    fetched = []

    def fetch(taxid, name, query_taxid=None):
        fetched.append((taxid, query_taxid))
        path = manager.genomes_dir / f"{taxid}.fasta"
        path.write_text(FASTA)
        return path, "acc"

    gtdb_asked = []
    monkeypatch.setattr(manager, "get_kingdoms_batch", kingdoms)
    monkeypatch.setattr(manager, "_download_virus_genome", fetch)
    monkeypatch.setattr(manager, "fetch_gtdb_accession",
                        lambda name, **_kwargs: gtdb_asked.append(name))
    graft = {"name": "Grafted agent", "taxid": 2_000_000_123,
             "db_taxid": 4005020, "taxid_ncbi": 1392}
    graft_only = {"name": "Bacillus_A anthracis", "taxid": 2_000_000_124,
                  "db_taxid": 4005021}

    results = manager.download_genomes_batch([graft, graft_only],
                                             max_workers=1)

    # The graft ids are never offered to NCBI; the result is keyed by the
    # cache taxid the genome is stored under.
    assert asked == [[1392]]
    # The virus query names the fetch taxid; the genome is kept under the
    # cache taxid.
    assert fetched == [(4005020, 1392)]
    assert results[4005020] == manager.genomes_dir / "4005020.fasta"
    # An entry with no NCBI identity takes the GTDB-by-name path.
    assert gtdb_asked == ["Bacillus_A anthracis"]
    assert results[4005021] is None


# -- leftovers of a killed process ------------------------------------------


def test_a_leftover_of_a_killed_write_is_removed_once_old(tmp_path):
    import os

    cache = tmp_path / "cache"
    (cache / "genomes").mkdir(parents=True)
    (cache / "blast").mkdir()
    old_partial = cache / "genomes" / ".1392.fasta.abc123.partial"
    new_partial = cache / "genomes" / ".1393.fasta.def456.partial"
    old_build = cache / "blast" / ".build-1392-xyz"
    genome = cache / "genomes" / "1394.fasta"
    for path in (old_partial, new_partial, genome):
        path.write_text(FASTA)
    old_build.mkdir()
    (old_build / "1392.fasta.nin").write_bytes(b"x")
    hours_ago = time.time() - 2 * 3600
    for path in (old_partial, old_build):
        os.utime(path, (hours_ago, hours_ago))

    manager = GenomeDownloadManager(cache_dir=str(cache))

    assert not old_partial.exists()
    assert not old_build.exists()
    assert new_partial.exists()  # may belong to a write in progress
    assert genome.exists()
    assert not manager.has_genome(1392)


@pytest.mark.skipif(shutil.which("makeblastdb") is None,
                    reason="makeblastdb not on PATH")
def test_a_database_renamed_from_its_build_folder_can_be_searched(manager):
    _with_genome(manager, 1392)
    assert manager.build_blast_db(1392) is True
    db = manager.get_blast_db_path(1392)
    assert db is not None and db.parent == manager.blast_dir
    info = subprocess.run(["blastdbcmd", "-db", str(db), "-info"],
                          capture_output=True, text=True, timeout=60)
    assert info.returncode == 0, info.stderr
    assert "1 sequences" in info.stdout
    assert [p.name for p in manager.blast_dir.iterdir()
            if p.name.startswith(".")] == []


# -- the virus query asks NCBI by the fetch taxid ----------------------------


def _virus_attempts(manager, monkeypatch):
    tried = []

    def attempt(taxon, flags, output_file):
        tried.append(taxon)
        if taxon == "Graftus agentis":
            output_file.write_text(FASTA)
            return "NC_1.1"
        return None

    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(manager, "_try_virus_download", attempt)
    return tried


def test_a_virus_is_asked_for_by_its_fetch_taxid(manager, monkeypatch):
    """A graft (cache) taxid names another organism at NCBI: the taxid
    attempt asks the fetch taxid, and none is made without one; the genome
    is kept under the cache taxid."""
    tried = _virus_attempts(manager, monkeypatch)
    path, accession = manager._download_virus_genome(
        4005020, "Graftus agentis", query_taxid=11320)
    assert tried == ["11320", "Graftus agentis"]
    assert path == manager.genomes_dir / "4005020.fasta"
    assert accession == "NC_1.1"
    path.unlink()
    tried.clear()
    path, _ = manager._download_virus_genome(4005020, "Graftus agentis",
                                             query_taxid=0)
    assert tried == ["Graftus agentis"]
    assert path == manager.genomes_dir / "4005020.fasta"


# -- a delete removes every file of a BLAST database -------------------------


def test_a_deleted_genome_leaves_no_blast_file(manager):
    _with_genome(manager, 263)
    _with_genome(manager, 2630)
    for taxid in (263, 2630):
        for suffix in BLAST_SUFFIXES + (".nos", ".nog", ".lock"):
            (manager.blast_dir / f"263.fasta{suffix}".replace(
                "263", str(taxid))).write_bytes(b"x")
    assert manager.delete_genome(263) is True
    assert not manager.has_genome(263)
    assert sorted(p.name for p in manager.blast_dir.iterdir()
                  if p.name.startswith("263.")) == []
    # Another genome whose taxid begins with the same digits is untouched.
    assert (manager.blast_dir / "2630.fasta.njs").exists()
    assert manager.has_genome(2630)


def test_a_deleted_genome_leaves_the_metadata_file(manager):
    """The save merges the file's entries with the manager's; a deleted
    genome must leave the file as well, or a reload (and Delete All's
    count) brings it back."""
    from nanometa_live.core.utils.genome_manager import GenomeMetadata
    for taxid in (263, 632):
        path = manager.genomes_dir / f"{taxid}.fasta"
        path.write_text(FASTA)
        manager._metadata[taxid] = GenomeMetadata(
            taxid=taxid, species_name=f"Organism {taxid}", accession="a",
            source="gtdb", kingdom="Bacteria", fasta_path=str(path),
            file_size=path.stat().st_size)
    manager._save_metadata()
    assert manager.delete_genome(263) is True
    on_disk = json.loads(manager.metadata_file.read_text())
    assert set(on_disk) == {"632"}
    manager.reload_metadata()
    assert set(manager._metadata) == {632}
    assert manager.delete_all_genomes() == 1
    assert json.loads(manager.metadata_file.read_text()) == {}


def test_delete_all_saves_the_metadata_once(manager, monkeypatch):
    """Each save is a locked read-merge-write with fsync: Delete All saves
    once, not once per genome."""
    from nanometa_live.core.utils.genome_manager import GenomeMetadata
    for taxid in range(400, 410):
        path = manager.genomes_dir / f"{taxid}.fasta"
        path.write_text(FASTA)
        (manager.blast_dir / f"{taxid}.fasta.njs").write_bytes(b"x")
        manager._metadata[taxid] = GenomeMetadata(
            taxid=taxid, species_name=f"Organism {taxid}", accession="a",
            source="gtdb", kingdom="Bacteria", fasta_path=str(path),
            file_size=path.stat().st_size)
    manager._save_metadata()
    saves = []
    real = manager._save_metadata
    monkeypatch.setattr(manager, "_save_metadata",
                        lambda: saves.append(1) or real())
    assert manager.delete_all_genomes() == 10
    assert saves == [1]
    assert json.loads(manager.metadata_file.read_text()) == {}
    assert list(manager.genomes_dir.glob("*.fasta")) == []
    assert list(manager.blast_dir.iterdir()) == []


def test_a_manager_without_scan_writes_nothing(tmp_path, monkeypatch):
    """``scan=False`` loads the metadata only: no folder made, no leftover
    swept, no orphan discovered, no BLAST database built."""
    cache = tmp_path / "cache"
    (cache / "genomes").mkdir(parents=True)
    (cache / "genomes" / "263.fasta").write_text(FASTA)
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    built = []
    monkeypatch.setattr(GenomeDownloadManager, "_run_makeblastdb",
                        lambda self, *a: built.append(a) or (True, None))
    reader = GenomeDownloadManager(cache_dir=str(cache), scan=False)
    assert reader._metadata == {} and built == []
    assert not (cache / "blast").exists()
    assert not (cache / "genome_metadata.json").exists()
    assert reader.has_genome(263)


def _fetched_in_memory(manager, taxid):
    """What one fetch of a batch leaves: the FASTA placed and the entry in
    memory; the batch saves the metadata file once, at its end."""
    from nanometa_live.core.utils.genome_manager import GenomeMetadata
    path = manager.genomes_dir / f"{taxid}.fasta"
    path.write_text(FASTA)
    manager._metadata[taxid] = GenomeMetadata(
        taxid=taxid, species_name=f"Organism {taxid}", accession="GCF_1",
        source="gtdb", kingdom="Bacteria", fasta_path=str(path),
        file_size=path.stat().st_size, is_representative=True)


def test_a_reload_during_a_batch_keeps_the_genomes_it_fetched(manager, monkeypatch):
    """A Dash tab's follow gate reloads the shared manager while a /v2 job
    fetches through it (final review of plan 4e, A-I1). The reload keeps a
    fetched genome the file does not list yet, so the batch's save holds it
    and the BLAST stage builds both genomes."""
    from nanometa_live.core.taxonomy import live_mappings
    from nanometa_live.core.utils import genome_manager as gm

    monkeypatch.setattr(gm, "_genome_manager", manager, raising=False)
    monkeypatch.setattr(gm, "get_genome_manager", lambda *a, **k: manager)
    _fetched_in_memory(manager, 111)
    live_mappings.after_preparation({"genome_cache_dir": str(manager.cache_dir)})
    _fetched_in_memory(manager, 222)
    manager._save_metadata()

    assert set(json.loads(manager.metadata_file.read_text())) == {"111", "222"}
    built = []
    monkeypatch.setattr(manager, "_build_blast_db_with_reason",
                        lambda taxid: (built.append(taxid) or True, None))
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    report = manager.build_missing_blast_dbs_detailed(taxids=[111, 222])
    assert sorted(built) == [111, 222]
    assert report["built"] == 2 and report["failed"] == []


def test_a_reload_still_drops_a_genome_removed_elsewhere(manager):
    """The reload keeps an unsaved entry only while its FASTA is on disk: a
    genome another process deleted (file and entry) leaves this manager."""
    _fetched_in_memory(manager, 333)
    manager._save_metadata()
    other = GenomeDownloadManager(cache_dir=str(manager.cache_dir))
    assert other.delete_genome(333) is True
    manager.reload_metadata()
    assert 333 not in manager._metadata
