"""The launch's genome map keeps every watched entry (Phase 5 rehearsal).

On the real Bioshield run of 2026-12-13 ``pathogen_genomes.json`` held 120 of
129 entries. Entries that share an NCBI taxid (the E. coli forks 562, the
B. mallei and Brucella subspecies) collapsed to one, because the map was
built as NCBI taxid -> database taxid; and the genome file was looked up by
the NCBI taxid first, so E. coli_F was validated against ``562.fasta``
instead of the genome Preparation fetched for its own node (rule F4:
database taxid first). E. coli (1,528 reads) was never confirmation-tested.
"""

import json
from unittest.mock import patch

import pytest

import nanometa_live.core.config.parameter_mapping as pm
from nanometa_live.core.utils.genome_manager import get_genome_manager


def _write(genomes, name, text=">x\nACGT\n"):
    (genomes / f"{name}.fasta").write_text(text)


@pytest.fixture
def cache(tmp_path):
    genomes = tmp_path / "genomes"
    genomes.mkdir()
    return tmp_path, genomes


def _launch_map(tmp_path, species):
    manager = get_genome_manager(cache_dir=str(tmp_path), offline_mode=True)
    with patch.object(pm, "get_validation_species_from_watchlist",
                      return_value=(species, [])), \
            patch.object(pm, "get_genome_manager", return_value=manager), \
            patch.object(pm, "_ensure_blast_dbs_for_validation"), \
            patch.object(pm, "_warn_on_reference_mismatch"):
        path = pm._generate_pathogen_genomes_json(
            {"genome_cache_dir": str(tmp_path)}, str(tmp_path))
    assert path is not None
    return json.loads(open(path).read())


def _species(name, ncbi, db=None, mapped=None):
    """A validation species as get_validation_species_from_watchlist gives it."""
    kraken = db or mapped or ncbi
    return {"taxid": ncbi, "kraken_taxid": kraken, "name": name,
            "genome_taxid": db or ncbi}


def test_entries_sharing_an_ncbi_taxid_each_keep_their_own_genome(cache):
    tmp_path, genomes = cache
    _write(genomes, "562", ">ncbi\nAAAA\n")
    _write(genomes, "4000549", ">coli\nCCCC\n")
    _write(genomes, "4000553", ">coli_F\nGGGG\n")
    _write(genomes, "4000558", ">coli_E\nTTTT\n")
    species = [
        _species("Escherichia coli", 562, db=4000549),
        _species("Escherichia coli_F", 562, db=4000553),
        _species("Escherichia coli_E", 562, db=4000558),
    ]
    mapping = _launch_map(tmp_path, species)
    assert set(mapping) == {"4000549", "4000553", "4000558"}
    for node in ("4000549", "4000553", "4000558"):
        assert mapping[node].endswith(f"{node}.fasta"), (
            f"node {node} must be checked against its own genome, "
            f"not {mapping[node]}")


def test_an_entry_without_a_database_taxid_uses_its_ncbi_genome(cache):
    tmp_path, genomes = cache
    _write(genomes, "263")
    species = [_species("Francisella tularensis", 263, mapped=4007169)]
    mapping = _launch_map(tmp_path, species)
    assert mapping == {"4007169": str(genomes / "263.fasta")}


def test_a_shared_node_is_checked_against_its_own_entrys_genome(cache):
    """Two species mapped to their genus node share it with the genus entry:
    the reads extracted are the node's, so the node's own genome is used."""
    tmp_path, genomes = cache
    _write(genomes, "5052")
    _write(genomes, "986946")
    _write(genomes, "1034304")
    species = [
        _species("Aspergillus novoparasiticus", 986946, mapped=5052),
        _species("Aspergillus", 5052),
        _species("Aspergillus transmontanensis", 1034304, mapped=5052),
    ]
    mapping = _launch_map(tmp_path, species)
    assert mapping == {"5052": str(genomes / "5052.fasta")}


def test_a_genome_cached_only_under_the_node_is_still_found(cache):
    """The 2026-08-18 case: an entry whose genome sits under the node."""
    tmp_path, genomes = cache
    _write(genomes, "4007169")
    species = [{"taxid": 2992764709, "kraken_taxid": 4007169,
                "name": "F. tularensis", "genome_taxid": 2992764709}]
    mapping = _launch_map(tmp_path, species)
    assert mapping == {"4007169": str(genomes / "4007169.fasta")}


def test_validation_species_carry_the_taxid_their_genome_is_cached_under():
    from types import SimpleNamespace

    entries = {
        "a": SimpleNamespace(taxid=562, db_taxid=4000549, name="Escherichia coli"),
        "b": SimpleNamespace(taxid=263, db_taxid=None, name="Francisella tularensis"),
    }

    class _Manager:
        def get_active_entries(self):
            return entries

    class _Genomes:
        def get_genome_path(self, taxid):
            return None

    with patch.object(pm, "ensure_manager_loaded"), \
            patch.object(pm, "get_watchlist_manager", return_value=_Manager()), \
            patch.object(pm, "get_genome_manager", return_value=_Genomes()):
        species, _ = pm.get_validation_species_from_watchlist({})
    by_name = {s["name"]: s for s in species}
    assert by_name["Escherichia coli"]["genome_taxid"] == 4000549
    assert by_name["Francisella tularensis"]["genome_taxid"] == 263
