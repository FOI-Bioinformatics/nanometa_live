"""The shipped watchlists name organisms as NCBI names them today.

``tests/fixtures/watchlist_ncbi_names.json`` holds NCBI's scientific name and
rank for every taxid the shipped watchlists name (rebuilt by hand with
``scripts/refresh_watchlist_ncbi_names.py``; the suite makes no request).
Taxonomy is renamed from time to time (*Enterovirus C* became *Enterovirus
coxsackiepol*, *Norwalk virus* became part of *Norovirus*), and a database
built later carries the new name, which an entry that knows only the old one
does not match.
"""

import glob
import json
import os
from types import SimpleNamespace

import pytest
import yaml

from nanometa_live.core.utils import pathogen_database as pdb
from nanometa_live.core.watchlist.taxonomy_matcher import TaxonomyMatcher

pytestmark = pytest.mark.unit

HERE = os.path.dirname(__file__)
TABLE = json.load(open(os.path.join(HERE, "fixtures",
                                    "watchlist_ncbi_names.json")))["taxa"]
DATA = os.path.join(os.path.dirname(pdb.__file__), os.pardir, "config", "data")
WATCHLISTS = os.path.join(DATA, "watchlists")

#: Ranks above species. An entry at one of them is the design's decision 1.
ABOVE_SPECIES = {"genus", "family", "subfamily", "order", "class", "phylum",
                 "kingdom", "domain", "superkingdom", "tribe", "subgenus"}

#: The taxa of the design whose entries name a rank above species.
EXPECTED_ABOVE_SPECIES = {
    "Adenoviridae", "Astroviridae", "Norovirus", "Sapovirus", "Parechovirus",
    "Enterovirus", "Rotavirus", "Acanthamoeba",
    # Genus cover for the select agent entry "Ebolavirus", under both names.
    "Orthoebolavirus", "Ebolavirus",
}

#: The merged taxids a shipped entry may still carry, with the reason.
MERGED_ALLOWED = {
    # The former name of the genus, kept as an entry of its own because a
    # database built before the rename has a row of that name and an entry
    # above species rank is reached by its own name or taxid only.
    "186536": "Ebolavirus, merged into Orthoebolavirus 3044781",
}


def _entries():
    """(file, entry dict) for every entry of the shipped lists, examples too."""
    found = []
    for path in sorted(glob.glob(os.path.join(WATCHLISTS, "**", "*.yaml"),
                                 recursive=True)):
        data = yaml.safe_load(open(path)) or {}
        for entry in data.get("pathogens") or []:
            found.append((os.path.relpath(path, WATCHLISTS), entry))
    return found


ENTRIES = _entries()
IDS = [f"{f[:-5]}:{e['name']}" for f, e in ENTRIES]


def _norm(text):
    return " ".join(str(text).replace("_", " ").casefold().split())


def _ncbi_names(row):
    """NCBI's name, its species and the synonyms it lists, normalised."""
    names = [row["name"], row.get("species")] + list(row.get("synonyms") or [])
    return {_norm(n) for n in names if n}


def _row(entry):
    return TABLE.get(str(entry.get("taxid_ncbi")))


def _matches(entry, row_name):
    """Is ``row_name`` matched at 0.7 or more by this entry on its own?"""
    matcher = TaxonomyMatcher()
    holder = SimpleNamespace(name=entry["name"],
                             names_alt=list(entry.get("names_alt") or []))
    index = matcher.build_entry_index([holder])
    hit, score = matcher.match_row_indexed(row_name, index)
    return hit is holder and score >= 0.7


def test_the_table_is_not_empty_and_dated():
    doc = json.load(open(os.path.join(HERE, "fixtures",
                                      "watchlist_ncbi_names.json")))
    assert doc["retrieved"] and doc["source"]
    assert len(TABLE) >= 100
    assert len(ENTRIES) >= 240


@pytest.mark.parametrize("filename,entry", ENTRIES, ids=IDS)
def test_every_entrys_taxid_is_in_the_table(filename, entry):
    assert _row(entry) is not None, entry["name"]


@pytest.mark.parametrize("filename,entry", ENTRIES, ids=IDS)
def test_an_entry_names_its_own_present_taxid(filename, entry):
    row = _row(entry)
    taxid = str(entry["taxid_ncbi"])
    assert "merged_into" not in row or taxid in MERGED_ALLOWED, (
        f"{entry['name']}: NCBI merged {taxid} into {row['merged_into']}")


@pytest.mark.parametrize("filename,entry", ENTRIES, ids=IDS)
def test_an_entry_matches_its_present_names(filename, entry):
    row = _row(entry)
    if row["rank"] in ABOVE_SPECIES:
        pytest.skip("above species rank: the design's decision 1")
    assert _matches(entry, row["name"]), (
        f"{entry['name']} does not match NCBI's name {row['name']!r}")
    species = row["name"] if row["rank"] == "species" else row.get("species")
    assert species, f"{entry['name']}: no species in the table"
    assert _matches(entry, species), (
        f"{entry['name']} does not match its species {species!r}")


@pytest.mark.parametrize("filename,entry", ENTRIES, ids=IDS)
def test_an_entry_is_named_as_its_taxid_is_at_ncbi(filename, entry):
    """A number that belongs to another organism names none of the entry's."""
    own = {_norm(entry["name"]),
           *(_norm(n) for n in entry.get("names_alt") or [])}
    assert own & _ncbi_names(_row(entry)), (
        f"{entry['name']} ({entry['taxid_ncbi']}) is "
        f"{_row(entry)['name']!r} at NCBI")


def test_the_entries_above_species_are_those_of_the_design():
    above = {e["name"] for _f, e in ENTRIES
             if _row(e)["rank"] in ABOVE_SPECIES}
    assert above == EXPECTED_ABOVE_SPECIES


def test_the_builtin_list_agrees_with_the_table():
    data = yaml.safe_load(open(os.path.join(DATA, "pathogens.yaml")))
    checked = 0
    for group in data["pathogens"].values():
        for item in group:
            row = TABLE.get(str(item["taxid"]))
            if row is None:
                continue
            checked += 1
            names = {item["name"], *(item.get("names_alt") or [])}
            expected = {row["name"], row.get("species")} - {None}
            assert names & expected, (
                f"{item['name']} ({item['taxid']}) is "
                f"{row['name']!r} at NCBI")
    assert checked >= 5
