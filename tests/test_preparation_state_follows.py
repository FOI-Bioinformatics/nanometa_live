"""The process follows a finished preparation (plan 4e, Task 5)."""

import json
import subprocess
import sys

import pytest

from nanometa_live.core.taxonomy import live_mappings, taxid_mapping


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k" * 1024)
    live_mappings.forget_loaded_mappings()
    previous = taxid_mapping.get_mapping_collection()
    yield db
    live_mappings.forget_loaded_mappings()
    taxid_mapping.set_mapping_collection(previous)


def _write_collection(db, entries):
    collection = taxid_mapping.TaxidMappingCollection(
        database_path=str(db),
        database_hash=taxid_mapping.get_database_hash(str(db)))
    collection.total_entries = entries
    collection.save(str(taxid_mapping.get_mapping_cache_path(str(db))))


def test_after_preparation_makes_a_new_mapping_file_live(machine, tmp_path):
    taxid_mapping.set_mapping_collection(None)
    _write_collection(machine, 5)
    live_mappings.after_preparation(
        {"kraken_db": str(machine), "genome_cache_dir": str(tmp_path / "g")})
    assert taxid_mapping.get_mapping_collection().total_entries == 5


def test_after_preparation_reloads_the_genome_list(machine, tmp_path):
    from nanometa_live.core.utils.genome_manager import get_genome_manager

    from nanometa_live.core.utils.genome_manager import GenomeMetadata

    cache = tmp_path / "genomes"
    manager = get_genome_manager(str(cache), offline_mode=True)
    assert 1392 not in manager._metadata
    # Another process records a genome in the metadata file.
    meta = GenomeMetadata(taxid=1392, species_name="Bacillus anthracis",
                          accession="GCF_X", source="ncbi", kingdom="Bacteria",
                          fasta_path=str(cache / "1392.fasta"))
    manager.metadata_file.parent.mkdir(parents=True, exist_ok=True)
    manager.metadata_file.write_text(json.dumps({"1392": meta.to_dict()}))
    live_mappings.after_preparation(
        {"kraken_db": "/nonexistent", "genome_cache_dir": str(cache),
         "offline_mode": True})
    assert 1392 in manager._metadata


def test_after_preparation_never_builds_a_manager_for_another_folder(
        machine, tmp_path, monkeypatch):
    """The follow re-reads the held manager's metadata only when it serves
    the configured folder; it never builds (scan, makeblastdb) a manager in
    the caller's thread (final review of plan 4e, A-m6)."""
    from nanometa_live.core.utils import genome_manager as gm

    held = gm.GenomeDownloadManager(cache_dir=str(tmp_path / "a"),
                                    offline_mode=True)
    monkeypatch.setattr(gm, "_genome_manager", held)
    built = []
    monkeypatch.setattr(gm, "GenomeDownloadManager",
                        lambda *a, **k: built.append(a or k))
    live_mappings.after_preparation(
        {"kraken_db": "/nonexistent", "genome_cache_dir": str(tmp_path / "b")})
    assert built == []
    assert gm._genome_manager is held
    monkeypatch.setattr(gm, "_genome_manager", None)
    live_mappings.after_preparation(
        {"kraken_db": "/nonexistent", "genome_cache_dir": str(tmp_path / "b")})
    assert built == [] and gm._genome_manager is None


def test_after_preparation_never_raises(machine):
    assert live_mappings.after_preparation({}) is None
    assert live_mappings.after_preparation({"kraken_db": 5}) is None


def test_the_loader_imports_no_dash():
    code = ("import sys; import nanometa_live.core.taxonomy.live_mappings; "
            "sys.exit(1 if any(m == 'dash' or m.startswith('dash.') "
            "for m in sys.modules) else 0)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
