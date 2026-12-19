"""Which genome the lookup of an on-demand validation accepts, and where it is
kept (plan 4g Task 7, rulings R15 and R16).

A validation against another organism's genome is worse than none, so what
NCBI or GTDB answers is used only when it carries the organism's name. The
genome manager, the NCBI client and their parsing are the real ones; the HTTP
answers come from ``Rig.web`` and the assemblies from ``stored`` below.
"""

import json
import sys

import pytest

from nanometa_live.core.utils.genome_manager import GenomeDownloadManager
from nanometa_live.core.workflow.bundle_manager import BundleManager
from nanometa_live.core.workflow.on_demand_genomes import (
    fetch_genome, genome_of, on_demand_file)
from nanometa_live.core.workflow.on_demand_validator import (
    ValidationFailed, ValidationTarget)
from tests.on_demand_rig import Rig

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="POSIX only"),
]

VIRUS = ValidationTarget(4009001, "Zaire ebolavirus", "blast")
ROW = ValidationTarget(4007169, "Francisella tularensis", "blast")


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


@pytest.fixture
def stored(rig, monkeypatch):
    """What the NCBI command line tool was told to fetch, per genome file."""
    (rig.data / "genomes").mkdir()
    calls = {}

    def write(manager, number, what):
        calls[number] = what
        path = manager.genomes_dir / f"{number}.fasta"
        path.write_text(">g\nACGT\n")
        return path

    monkeypatch.setattr(
        GenomeDownloadManager, "_download_ncbi_genome",
        lambda self, accession, taxid: write(self, taxid, accession))
    monkeypatch.setattr(
        GenomeDownloadManager, "_download_virus_genome",
        lambda self, taxid, name, query_taxid=None: (
            write(self, taxid, query_taxid), "NC_1"))
    monkeypatch.setattr(
        GenomeDownloadManager, "_download_ncbi_genome_by_taxid",
        lambda self, taxid, name, cache_taxid=None: (None, None))
    return calls


def _fetch(rig, target, ncbi=True):
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    return fetch_genome(target, manager, taxids_are_ncbi=ncbi,
                        data_dir=rig.data, holder="v2")


def _metadata(rig):
    path = rig.data / "genome_metadata.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _nothing_is_stored(rig, stored):
    assert stored == {} and _metadata(rig) == {}
    assert [p for p in (rig.data / "genomes").rglob("*") if p.is_file()] == []


def test_an_unwatched_virus_is_found_through_ncbi_by_its_name(rig, stored):
    rig.web.ncbi = {VIRUS.name: (186538, "Zaire ebolavirus", "Viruses")}
    path = _fetch(rig, VIRUS)
    assert path == on_demand_file(VIRUS, rig.data / "genomes")
    assert path.read_text() == ">g\nACGT\n"
    # Fetched by the number the name led to.
    assert stored == {4009001: 186538}
    assert rig.web.numbers() == {186538}


def test_ncbis_answer_of_another_name_is_not_used(rig, stored):
    """The second, wider search of the client matches any word."""
    rig.web.ncbi = {VIRUS.name: (186540, "Sudan ebolavirus", "Viruses")}
    with pytest.raises(ValidationFailed, match="by the name Zaire ebolavirus"):
        _fetch(rig, VIRUS)
    _nothing_is_stored(rig, stored)


@pytest.mark.parametrize("ncbi", [False, True])
def test_ncbi_is_asked_first_and_then_gtdb(rig, stored, ncbi):
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    _fetch(rig, ROW, ncbi)
    assert stored == {4007169: "GCF_2.1"}
    hosts = [one["host"] for one in rig.web.asked]
    assert "eutils" in hosts[0] and "gtdb" in hosts[-1]
    assert rig.web.numbers() == set()


def test_gtdbs_row_of_another_species_is_not_used(rig, stored):
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida"),
                    ("GCF_2.1", "Francisella tularensis_A subspecies")]
    with pytest.raises(ValidationFailed, match="by the name"):
        _fetch(rig, ROW)
    _nothing_is_stored(rig, stored)


def test_a_later_row_of_the_species_is_used(rig, stored):
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida"),
                    ("GCF_2.1", "Francisella tularensis")]
    _fetch(rig, ROW)
    assert stored == {4007169: "GCF_2.1"}


@pytest.mark.parametrize("asked, answered", [
    ("Bacillus anthracis", "Bacillus_A anthracis"),
    ("Bacillus_A anthracis", "Bacillus anthracis"),
    ("Escherichia coli", "Escherichia coli_E"),
])
def test_gtdbs_letter_suffixes_are_disregarded(rig, stored, asked, answered):
    rig.web.gtdb = [("GCF_3.1", answered)]
    _fetch(rig, ValidationTarget(4005020, asked, "blast"))
    assert stored == {4005020: "GCF_3.1"}


def test_the_row_with_the_very_name_goes_before_a_suffixed_one(rig, stored):
    rig.web.gtdb = [("GCF_4.1", "Escherichia coli_F"),
                    ("GCF_5.1", "Escherichia coli"),
                    ("GCF_6.1", "Escherichia coli_E")]
    _fetch(rig, ValidationTarget(4000562, "Escherichia coli_E", "blast"))
    _fetch(rig, ValidationTarget(4000563, "Escherichia coli", "blast"))
    assert stored == {4000562: "GCF_6.1", 4000563: "GCF_5.1"}


def test_a_watched_entrys_gtdb_row_is_compared_too(rig, stored):
    """An answer for another species is neither used nor left under the
    entry's number."""
    entry = {"name": "Francisella tularensis", "db_taxid": 4007169}
    target = ValidationTarget(4007169, "Francisella tularensis", "blast",
                              entry=entry)
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida")]
    with pytest.raises(ValidationFailed, match="could be fetched"):
        _fetch(rig, target)
    _nothing_is_stored(rig, stored)
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    _fetch(rig, target)
    assert stored == {4007169: "GCF_2.1"}


def test_the_preparations_search_compares_the_species(rig, stored):
    """The preparation's own search refuses another species too (owner
    question 3 of plan 4g, answered 2026-12-19). It used to take the first
    row GTDB returned, so a genome of another species was stored as the
    watched organism's and confirmation testing aligned against it."""
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida")]
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    assert manager.fetch_gtdb_accession("Francisella tularensis") is None
    manager.download_genomes_batch([{"db_taxid": 4007169,
                                     "name": "Francisella tularensis"}])
    assert stored == {}
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    manager.download_genomes_batch([{"db_taxid": 4007169,
                                     "name": "Francisella tularensis"}])
    assert stored == {4007169: "GCF_2.1"}


def test_a_subspecies_is_not_given_the_species_representative(rig, stored):
    """GTDB holds no subspecies, so the comparison refuses the species' row;
    the fetch then asks NCBI for the subspecies' own number, which is the
    closer reference."""
    rig.web.gtdb = [("GCF_3.1", "Francisella tularensis")]
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    assert manager.fetch_gtdb_accession(
        "Francisella tularensis subsp. holarctica") is None


def test_ncbi_is_asked_without_gtdbs_letters(rig, stored):
    """No NCBI record has the name "Bacillus_A anthracis"."""
    rig.web.ncbi = {"Bacillus anthracis": (1392, "Bacillus anthracis",
                                           "Viruses")}   # fetched by number
    _fetch(rig, ValidationTarget(4005020, "Bacillus_A anthracis", "blast"))
    assert stored == {4005020: 1392}
    assert rig.web.names("ncbi") == ['"Bacillus anthracis"[Scientific Name]']


def test_a_watched_entry_without_an_ncbi_number_is_found_by_its_name(
        rig, stored):
    rig.web.ncbi = {VIRUS.name: (186538, "Zaire ebolavirus", "Viruses")}
    for number, entry in (
            (4009001, {"name": VIRUS.name, "db_taxid": 4009001}),
            (2_000_000_123, {"name": VIRUS.name, "taxid": 2_000_000_123})):
        path = _fetch(rig, ValidationTarget(4009001, VIRUS.name, "blast",
                                            entry=entry))
        assert path == rig.data / "genomes" / f"{number}.fasta"
        assert stored.pop(number) == 186538
        path.unlink()


def test_a_watched_entrys_own_ncbi_number_is_not_looked_up(rig, stored):
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    entry = {"name": ROW.name, "taxid": 263, "taxid_ncbi": 263}
    with pytest.raises(ValidationFailed):
        _fetch(rig, ValidationTarget(263, ROW.name, "blast", entry=entry))
    assert rig.web.names("ncbi") == [] and rig.web.numbers() == {263}


# -- Where the genome is kept (R16) --------------------------------------------

SUBTILIS = ValidationTarget(1392, "Bacillus subtilis", "blast")
#: As a shipped list holds it: without the database's number.
ANTHRAX = {"name": "Bacillus anthracis", "taxid": 1392, "taxid_ncbi": 1392}
WATCHED = ValidationTarget(20345, "Bacillus anthracis", "blast", entry=ANTHRAX)


@pytest.mark.parametrize("ncbi", [False, True])
@pytest.mark.parametrize("order", [(SUBTILIS, WATCHED), (WATCHED, SUBTILIS)])
def test_two_organisms_of_one_number_keep_a_genome_each(
        rig, stored, monkeypatch, ncbi, order):
    """Node 1392 of a database with its own numbers is *B. subtilis*; the
    watched *B. anthracis* is prepared under its NCBI number 1392 and its
    reads are counted at node 20345."""
    monkeypatch.setattr(GenomeDownloadManager, "get_kingdoms_batch",
                        lambda self, taxids: dict.fromkeys(taxids, "Bacteria"))
    rig.web.gtdb = [("GCF_SUBTILIS", "Bacillus subtilis"),
                    ("GCF_ANTHRACIS", "Bacillus_A anthracis")]
    genomes = rig.data / "genomes"
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    launched = {}
    for target in order:
        rig.validate(target, manager=manager, taxids_are_ncbi=ncbi)
        path = rig.launch()["genomes"][str(target.taxid)]
        launched[target.name] = (path, stored.pop(1392))
    assert launched == {
        "Bacillus subtilis": (
            str(on_demand_file(SUBTILIS, genomes)), "GCF_SUBTILIS"),
        "Bacillus anthracis": (str(genomes / "1392.fasta"), "GCF_ANTHRACIS")}
    assert _metadata(rig)["1392"]["species_name"] == "Bacillus anthracis"


def test_the_preparation_does_not_take_an_unwatched_rows_genome(
        rig, stored, monkeypatch):
    monkeypatch.setattr(GenomeDownloadManager, "get_kingdoms_batch",
                        lambda self, taxids: dict.fromkeys(taxids, "Bacteria"))
    rig.web.gtdb = [("GCF_SUBTILIS", "Bacillus subtilis")]
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    rig.validate(SUBTILIS, manager=manager, taxids_are_ncbi=False)
    assert not manager.has_genome(1392)
    assert manager.get_missing_genomes([ANTHRAX]) == [ANTHRAX]
    rig.web.gtdb = [("GCF_ANTHRACIS", "Bacillus_A anthracis")]
    fetched = manager.download_genomes_batch([ANTHRAX])
    assert fetched == {1392: manager.genomes_dir / "1392.fasta"}
    assert stored == {1392: "GCF_ANTHRACIS"}


def test_a_kept_genome_is_used_again_and_belongs_to_its_name(rig, stored):
    rig.web.gtdb = [("GCF_5.1", "Escherichia coli"),
                    ("GCF_6.1", "Escherichia coli_E")]
    genomes = rig.data / "genomes"
    files = []
    for name in ("Escherichia coli", "Escherichia coli_E"):
        target = ValidationTarget(4000562, name, "blast")
        files.append(_fetch(rig, target))
        assert files[-1].name.startswith("4000562_escherichia-coli")
        assert genome_of(target, genomes, taxids_are_ncbi=True) == files[-1]
    assert files[0] != files[1]
    assert genome_of(ValidationTarget(4000562, "Shigella sonnei", "blast"),
                     genomes, taxids_are_ncbi=True) is None
    assert genome_of(ValidationTarget(4000563, "Escherichia coli", "blast"),
                     genomes, taxids_are_ncbi=True) is None


def test_a_name_of_any_script_or_length_gives_a_file_name(rig):
    genomes = rig.data / "genomes"
    names = ["../../x", "\u5927\u80a0\u83cc", "a" * 300, "A/B (x)", "a b x"]
    files = {on_demand_file(ValidationTarget(7, n, "blast"), genomes)
             for n in names}
    assert len(files) == len(names)
    assert all(f.parent == genomes / "on_demand" and len(f.name) < 100
               for f in files)


def test_a_watched_number_holding_another_organism_is_refused(rig, stored):
    """A file an earlier version, or another database's preparation, left
    under the number this entry is prepared under."""
    rig.genome(1392, "Bacillus subtilis")
    with pytest.raises(ValidationFailed, match="belongs to another organism"):
        rig.validate(WATCHED, taxids_are_ncbi=False, manager=(
            GenomeDownloadManager(cache_dir=str(rig.data), scan=False)))
    assert rig.launch() is None


@pytest.mark.parametrize("recorded", ["Unknown (taxid 1392)", "Asellus"])
def test_an_imported_genome_of_a_watched_entry_is_used(rig, recorded):
    """The name recorded for an import is looked up from its number, which on
    a database with its own numbers is another organism's or nobody's."""
    genome = rig.genome(1392, recorded, source="manual",
                        is_representative=False)
    assert genome_of(WATCHED, rig.data / "genomes",
                     taxids_are_ncbi=False) == genome


def test_the_shared_caches_readers_pass_the_folder_over(
        rig, stored, tmp_path, monkeypatch):
    """The scan, the count, Delete All, an import from a genomes folder and
    the leftover sweep take files only; a bundle carries the folder."""
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    kept = _fetch(rig, ROW)
    monkeypatch.setattr(GenomeDownloadManager, "build_blast_db",
                        lambda self, taxid: pytest.fail("a BLAST build"))
    manager = GenomeDownloadManager(cache_dir=str(rig.data))     # scans
    assert manager.get_all_genomes() == []
    assert manager.delete_all_genomes() == 0
    other = GenomeDownloadManager(cache_dir=str(tmp_path / "other"))
    assert other.import_genomes_from_directory(
        str(rig.data / "genomes")) == (0, [])
    assert kept.is_file()

    bundle, home = tmp_path / "b.tar.gz", tmp_path / "field"
    BundleManager().export_bundle(str(bundle), config={"kraken_db": ""},
                                  nanometa_home=str(rig.data))
    assert BundleManager().import_bundle(
        str(bundle), kraken_db_path="",
        nanometa_home=str(home))["success"]
    assert genome_of(ROW, home / "genomes", taxids_are_ncbi=True).name == kept.name


def test_a_fetch_folder_left_by_a_killed_process_is_removed(rig, stored):
    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    left = rig.data / "genomes" / "on_demand" / ".fetch-dead" / "genomes"
    left.mkdir(parents=True)
    kept = _fetch(rig, ROW)
    assert list(kept.parent.iterdir()) == [kept]
