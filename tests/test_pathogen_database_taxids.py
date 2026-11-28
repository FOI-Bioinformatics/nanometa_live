"""The built-in pathogen list names the organism its NCBI taxid denotes.

``core/config/data/pathogens.yaml`` feeds ``check_for_dangerous_pathogens``
(the alert engine) and the Pathogen Report's record, which wins over the
watchlist entry. On an NCBI database a report row is matched to it by raw
taxid, so a wrong taxid names the wrong organism: the list had
*Burkholderia mallei* at 615 (NCBI: *Serratia marcescens*),
*Burkholderia pseudomallei* at 13373 (NCBI: *B. mallei*) and
*Escherichia coli* O157:H7 at 562 (NCBI: the species *E. coli*; O157:H7 is
83334). A Serratia hit was reported as glanders, a *B. mallei* hit as
melioidosis and any *E. coli* as STEC.

The cross-check holds every built-in entry whose name (or a ``names_alt``)
is an entry of a shipped watchlist to that watchlist's ``taxid_ncbi``.
"""

import glob
import os

import pytest
import yaml

from nanometa_live.core.utils import pathogen_database as pdb

pytestmark = pytest.mark.unit

DATA = os.path.join(os.path.dirname(pdb.__file__), os.pardir, "config", "data")
PATHOGENS_YAML = os.path.join(DATA, "pathogens.yaml")
WATCHLISTS = os.path.join(DATA, "watchlists")

#: Built-in entries named in no shipped watchlist, so not cross-checked:
#: their taxids rest on pathogens.yaml alone.
NOT_CROSS_CHECKED = {
    "Variola virus",
    "Human immunodeficiency virus 1",
    "Severe acute respiratory syndrome-related coronavirus",
    "Middle East respiratory syndrome-related coronavirus",
}


def _norm(name):
    return " ".join(str(name).replace("_", " ").split()).lower()


def _builtin_entries():
    data = yaml.safe_load(open(PATHOGENS_YAML))
    return [e for group in data["pathogens"].values() for e in group]


def _watchlist_taxids():
    """Normalised name -> {(taxid_ncbi, watchlist file)} over every shipped
    watchlist, examples included; names_alt count as names."""
    out = {}
    pattern = os.path.join(WATCHLISTS, "**", "*.yaml")
    for path in sorted(glob.glob(pattern, recursive=True)):
        data = yaml.safe_load(open(path)) or {}
        for entry in data.get("pathogens") or []:
            names = [entry.get("name"), *(entry.get("names_alt") or [])]
            for name in names:
                if name:
                    out.setdefault(_norm(name), set()).add(
                        (entry.get("taxid_ncbi"),
                         os.path.relpath(path, WATCHLISTS)))
    return out


def _cross_check_cases():
    watchlists = _watchlist_taxids()
    cases = []
    for entry in _builtin_entries():
        found = watchlists.get(_norm(entry["name"]))
        if not found:
            continue
        cases.append(pytest.param(entry["name"], entry["taxid"],
                                  sorted(found), id=entry["name"]))
    return cases


@pytest.mark.parametrize("name,taxid,watchlist_taxids", _cross_check_cases())
def test_a_builtin_taxid_equals_the_shipped_watchlists(name, taxid,
                                                       watchlist_taxids):
    assert {t for t, _f in watchlist_taxids} == {taxid}, (
        f"{name} is {taxid} in pathogens.yaml and "
        f"{watchlist_taxids} in the shipped watchlists")


def test_the_cross_check_checks_something():
    assert len(_cross_check_cases()) >= 20


def test_the_entries_no_watchlist_names_are_known():
    watchlists = _watchlist_taxids()
    unmatched = {e["name"] for e in _builtin_entries()
                 if _norm(e["name"]) not in watchlists}
    assert unmatched == NOT_CROSS_CHECKED


#: The corrected entries: (name, NCBI taxid). The three viruses carry the
#: watchlists' (current ICTV) species names, as the database does.
CORRECTED = [
    ("Burkholderia mallei", 13373),
    ("Burkholderia pseudomallei", 28450),
    ("Escherichia coli O157:H7", 83334),
    ("Brucella melitensis", 29459),
    ("Brucella abortus", 235),
    ("Salmonella enterica", 28901),
    ("Mammarenavirus lassaense", 3052310),
    ("Orthoebolavirus zairense", 3052462),
    ("Orthomarburgvirus marburgense", 3052505),
]


@pytest.mark.parametrize("name,taxid", CORRECTED)
def test_the_corrected_entries(name, taxid):
    entry = pdb.get_pathogen_by_taxid(taxid)
    assert entry is not None and entry.name == name


@pytest.mark.parametrize("taxid", [615, 562, 782, 780, 590, 12637, 11266,
                                   11269])
def test_no_builtin_record_on_an_old_taxid(taxid):
    assert pdb.get_pathogen_by_taxid(taxid) is None


@pytest.fixture
def ncbi_database(monkeypatch):
    """The alert path as on an NCBI database: raw taxids are compared."""
    monkeypatch.setattr(pdb, "_database_taxids_are_ncbi", lambda: True)
    pdb._dangerous_check_memo.clear()
    yield
    pdb._dangerous_check_memo.clear()


def _alerts(taxid, name, reads=500):
    return pdb.check_for_dangerous_pathogens(
        [{"taxid": taxid, "name": name, "reads": reads, "abundance": 5.0}])


def test_a_serratia_row_raises_no_burkholderia_alert(ncbi_database):
    names = [a["name"] for a in _alerts(615, "Serratia marcescens")]
    assert not any("Burkholderia" in n for n in names), names


def test_a_row_at_13373_is_named_burkholderia_mallei(ncbi_database):
    alerts = _alerts(13373, "Burkholderia mallei")
    assert [(a["taxid"], a["name"]) for a in alerts] == [
        (13373, "Burkholderia mallei")]


def test_an_e_coli_species_row_is_not_reported_as_stec(ncbi_database):
    names = [a["name"] for a in _alerts(562, "Escherichia coli")]
    assert "Escherichia coli O157:H7" not in names, names


#: A report row at a taxid the list used to carry: (taxid, the row's name,
#: the names the built-in entry had before and has now).
OLD_TAXID_ROWS = [
    (782, "Rickettsia prowazekii", {"Brucella melitensis"}),
    (780, "Rickettsia", {"Brucella abortus"}),
    (590, "Salmonella", {"Salmonella enterica"}),
    (12637, "Dengue virus",
     {"Lassa mammarenavirus", "Mammarenavirus lassaense"}),
    (11266, "Filoviridae", {"Ebolavirus", "Orthoebolavirus zairense"}),
]


@pytest.mark.parametrize("taxid,row_name,wrong", OLD_TAXID_ROWS,
                         ids=[r[1] for r in OLD_TAXID_ROWS])
def test_a_row_at_an_old_taxid_is_not_reported_as_the_pathogen(
        ncbi_database, taxid, row_name, wrong):
    names = {a["name"] for a in _alerts(taxid, row_name)}
    assert not names & wrong, names


def test_a_dengue_row_raises_no_lassa_alert(ncbi_database):
    names = [a["name"] for a in _alerts(12637, "Dengue virus")]
    assert not any("Lassa" in n or "lassaense" in n for n in names), names


def test_a_marburg_row_is_marburg_and_raises_no_ebola_alert(ncbi_database):
    alerts = _alerts(3052505, "Orthomarburgvirus marburgense")
    assert [(a["taxid"], a["name"]) for a in alerts] == [
        (3052505, "Orthomarburgvirus marburgense")]
    names = [a["name"] for a in _alerts(11266, "Filoviridae")]
    assert not any("bola" in n for n in names), names


@pytest.mark.parametrize("name,taxid", CORRECTED[3:])
def test_a_row_at_the_corrected_taxid_is_named_for_it(ncbi_database, name,
                                                     taxid):
    alerts = _alerts(taxid, name)
    assert [(a["taxid"], a["name"]) for a in alerts] == [(taxid, name)]
