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

#: Further disagreements the cross-check found, left unchanged pending a
#: ruling: built-in name, built-in taxid, the shipped watchlists' taxid.
PENDING_RULING = {
    "Ebolavirus": (11266, 3052462),
    "Marburgvirus": (11269, 3052505),
    "Lassa mammarenavirus": (12637, 3052310),
    "Brucella melitensis": (782, 29459),
    "Brucella abortus": (780, 235),
    "Salmonella enterica": (590, 28901),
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
        marks = ()
        if entry["name"] in PENDING_RULING:
            marks = pytest.mark.xfail(
                strict=True,
                reason=(f"{entry['name']}: built-in taxid "
                        f"{PENDING_RULING[entry['name']][0]}, the watchlists "
                        f"{PENDING_RULING[entry['name']][1]}; pending a ruling"))
        cases.append(pytest.param(entry["name"], entry["taxid"],
                                  sorted(found), marks=marks,
                                  id=entry["name"]))
    return cases


@pytest.mark.parametrize("name,taxid,watchlist_taxids", _cross_check_cases())
def test_a_builtin_taxid_equals_the_shipped_watchlists(name, taxid,
                                                       watchlist_taxids):
    assert {t for t, _f in watchlist_taxids} == {taxid}, (
        f"{name} is {taxid} in pathogens.yaml and "
        f"{watchlist_taxids} in the shipped watchlists")


def test_the_cross_check_checks_something():
    assert len(_cross_check_cases()) >= 20


@pytest.mark.parametrize("name,taxid", [
    ("Burkholderia mallei", 13373),
    ("Burkholderia pseudomallei", 28450),
    ("Escherichia coli O157:H7", 83334),
])
def test_the_three_corrected_entries(name, taxid):
    entry = pdb.get_pathogen_by_taxid(taxid)
    assert entry is not None and entry.name == name


@pytest.mark.parametrize("taxid", [615, 562])
def test_no_builtin_record_on_serratia_or_the_e_coli_species(taxid):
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
