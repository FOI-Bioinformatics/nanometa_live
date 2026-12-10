"""Which genome the lookup of an on-demand validation accepts (plan 4g
Task 7, ruling R15).

A validation against another organism's genome is worse than none, so what
NCBI or GTDB answers is used only when it carries the organism's name. The
genome manager, the NCBI client and their parsing are the real ones; the HTTP
answers come from ``Rig.web`` and the assemblies from ``stored`` below.
"""

import json
import sys

import pytest

from nanometa_live.core.utils.genome_manager import GenomeDownloadManager
from nanometa_live.core.workflow.on_demand_genomes import fetch_genome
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
    assert list((rig.data / "genomes").iterdir()) == []


def test_an_unwatched_virus_is_found_through_ncbi_by_its_name(rig, stored):
    rig.web.ncbi = {VIRUS.name: (186538, "Zaire ebolavirus", "Viruses")}
    path = _fetch(rig, VIRUS)
    assert path == rig.data / "genomes" / "4009001.fasta"
    # Fetched by the number the name led to, stored under the row's own.
    assert stored == {4009001: 186538}
    assert _metadata(rig)["4009001"]["species_name"] == "Zaire ebolavirus"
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
    """Its number and name are the entry's; an answer for another species is
    neither used nor left under the entry's number."""
    entry = {"name": "Francisella tularensis", "db_taxid": 4007169}
    target = ValidationTarget(4007169, "Francisella tularensis", "blast",
                              entry=entry)
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida")]
    with pytest.raises(ValidationFailed, match="could be fetched"):
        _fetch(rig, target)
    _nothing_is_stored(rig, stored)
    # A watched entry's name is not looked up at NCBI: it carries its number.
    assert rig.web.names("ncbi") == []

    rig.web.gtdb = [("GCF_2.1", "Francisella tularensis")]
    _fetch(rig, target)
    assert stored == {4007169: "GCF_2.1"}


def test_the_preparations_search_takes_the_first_row_as_before(rig, stored):
    rig.web.gtdb = [("GCF_1.1", "Francisella novicida")]
    manager = GenomeDownloadManager(cache_dir=str(rig.data), scan=False)
    accession, _row = manager.fetch_gtdb_accession("Francisella tularensis")
    assert accession == "GCF_1.1"
    assert manager.fetch_gtdb_accession("Francisella tularensis",
                                        same_species=True) is None
    manager.download_genomes_batch([{"db_taxid": 4007169,
                                     "name": "Francisella tularensis"}])
    assert stored == {4007169: "GCF_1.1"}
