"""Review fixes for watched taxa above species rank (design of 2026-12-11).

1. ``merge_detections`` keeps every species detection of an entry that no
   broad detection covers, several detections of one NCBI taxid included.
2. The notices name the entry the watchlist matcher resolved a row to, not
   the first built-in record whose name the row contains.
3. The exported report's table counts a row above species rank only for the
   entry it is (``broad_taxa.entry_owns_row``).
"""

import glob
import json
import os
import random

import pytest
import yaml

from nanometa_live.core.utils import pathogen_database as pdb
from nanometa_live.core.watchlist import broad_taxa
from nanometa_live.core.watchlist import watchlist_manager as wm
from tests.test_watched_taxa_above_species import (  # noqa: F401
    ADENO, _entry, _row, scene, SimpleNamespace,
)

pytestmark = pytest.mark.unit

HERE = os.path.dirname(__file__)
DATA = os.path.join(os.path.dirname(pdb.__file__), os.pardir, "config", "data")


def _det(taxid, name, reads, level="high", db_taxid=None):
    d = {"taxid": taxid, "name": name, "reads": reads, "threat_level": level}
    if db_taxid:
        d["db_taxid"] = db_taxid
    return d


def _org(name, taxid, reads, above=False):
    o = {"taxid": taxid, "name": name, "reads": reads, "abundance": 1.0}
    if above:
        o["above_species"] = True
    return o


# --------------------------------------------------------------------------- #
# 1. merge_detections
# --------------------------------------------------------------------------- #

def test_forks_of_one_taxid_all_stay_beside_a_family():
    wl = [_entry("Adenoviridae", ADENO), _entry("Escherichia coli", 562),
          _entry("Escherichia coli_E", 562, db_taxid=777),
          _entry("Escherichia coli_F", 562, db_taxid=778)]
    rows = [_org("Adenoviridae", ADENO, 100, above=True),
            _org("Escherichia coli", 562, 90),
            _org("Escherichia coli_E", 777, 80),
            _org("Escherichia coli_F", 778, 70)]
    found = pdb.check_for_dangerous_pathogens(rows, wl)
    assert sorted(d["reads"] for d in found) == [70, 80, 90, 100]
    assert sorted(d["reads"] for d in found) == sorted(
        d["reads"] for d in pdb.check_for_dangerous_pathogens(
            [r for r in rows if not r.get("above_species")], wl)
    ) + [100]


def test_a_species_list_is_unchanged_by_a_broad_detection_of_another_entry():
    rng = random.Random(7)
    levels = ["critical", "high", "moderate", "low"]
    for _ in range(200):
        species = []
        for i in range(rng.randint(0, 8)):
            taxid = rng.choice([562, 562, 1, 2, 3, 4])
            species.append(_det(taxid, f"s{i}", rng.randint(1, 500),
                                rng.choice(levels),
                                rng.choice([None, 777, 778])))
        species.sort(key=lambda d: levels.index(d["threat_level"]))
        broad = [_det(10508, "Adenoviridae", rng.randint(1, 500),
                      rng.choice(levels))]
        merged = broad_taxa.merge_detections(list(species), broad)
        assert [d for d in merged if d["taxid"] != 10508] == species
        assert sum(1 for d in merged if d["taxid"] == 10508) == 1


def test_a_broad_detection_replaces_only_its_own_entrys_species_detections():
    species = [_det(562, "a", 90), _det(562, "b", 80, db_taxid=777),
               _det(562, "c", 70, db_taxid=778)]
    broad = [_det(562, "Escherichia coli_E", 85, db_taxid=777)]
    merged = broad_taxa.merge_detections(list(species), broad)
    assert [(d["name"], d["reads"]) for d in merged] == [
        ("a", 90), ("Escherichia coli_E", 85), ("c", 70)]


def test_a_smaller_broad_detection_is_dropped_and_a_tie_goes_to_the_row():
    species = [_det(1, "species", 50)]
    assert broad_taxa.merge_detections(
        list(species), [_det(1, "family", 40)]) == species
    tie = broad_taxa.merge_detections(
        list(species), [_det(1, "family", 50)])
    assert [d["name"] for d in tie] == ["family"]


# --------------------------------------------------------------------------- #
# 2. The notices name the entry the verdict names
# --------------------------------------------------------------------------- #

def _wl(*entries):
    return [dict(e) for e in entries]


def test_enterovirus_species_row_is_poliovirus_when_both_are_watched():
    wl = _wl(_entry("Enterovirus", 12059, "high", 10),
             _entry("Poliovirus", 12080, "critical", 5,
                    names_alt=["Enterovirus C", "Enterovirus coxsackiepol"]))
    rows = [_org("Enterovirus", 12059, 500, above=True),
            _org("Enterovirus coxsackiepol", 3428509, 450)]
    got = {(d["taxid"], d["reads"], d["threat_level"])
           for d in pdb.check_for_dangerous_pathogens(rows, wl)}
    assert got == {(12059, 500, "high"), (12080, 450, "critical")}


def test_rotavirus_a_row_is_its_own_entry_beside_rotavirus():
    wl = _wl(_entry("Rotavirus", 10912, "high", 10),
             _entry("Rotavirus A", 28875, "high", 10))
    rows = [_org("Rotavirus", 10912, 500, above=True),
            _org("Rotavirus A", 28875, 450)]
    got = {(d["taxid"], d["reads"])
           for d in pdb.check_for_dangerous_pathogens(rows, wl)}
    assert got == {(10912, 500), (28875, 450)}


def _shipped_entries():
    seen = {}
    for path in sorted(glob.glob(os.path.join(
            DATA, "watchlists", "**", "*.yaml"), recursive=True)):
        for e in (yaml.safe_load(open(path)) or {}).get("pathogens") or []:
            d = {"taxid": e.get("taxid_ncbi"), "name": e["name"],
                 "enabled": True,
                 "threat_level": e.get("threat_level", "moderate"),
                 "alert_threshold": e.get("alert_threshold"),
                 "names_alt": list(e.get("names_alt") or [])}
            if e.get("db_taxid"):
                d["db_taxid"] = e["db_taxid"]
            seen.setdefault((d["taxid"], d["name"]), d)
    return list(seen.values())


#: Names the verdict and the notices still read differently, as before this
#: change: the notices find a built-in record, the verdict another entry or none.
KNOWN_DIFFERENT = {"Escherichia coli O157:H7", "Influenzavirus A"}


def test_over_the_shipped_lists_the_notices_name_the_verdicts_entry(
        monkeypatch):
    from tests.organism_trees import build_watchlist_manager
    entries = _shipped_entries()
    manager = build_watchlist_manager(entries)
    monkeypatch.setattr(wm, "_watchlist_manager", manager)
    table = json.load(open(os.path.join(
        HERE, "fixtures", "watchlist_ncbi_names.json")))["taxa"]
    names = set()
    for row in table.values():
        names.update(n for n in [row["name"], row.get("species")]
                     + list(row.get("synonyms") or []) if n)
    for e in entries:
        names.add(e["name"])
        names.update(e["names_alt"])
    differing, lost = [], []
    for name in sorted(names):
        row = _org(name, 99999999, 100000)
        notices = {str(d["taxid"]) for d in
                   pdb.check_for_dangerous_pathogens([row], entries)}
        above, below = manager.check_organisms_split([dict(row)])
        verdict = {str(a["taxid"]) for a in above + below}
        if verdict and not notices:
            lost.append(name)
        if notices != verdict and name not in KNOWN_DIFFERENT:
            differing.append((name, notices, verdict))
    assert not lost
    assert not differing, differing[:10]


# --------------------------------------------------------------------------- #
# 3. The report's table
# --------------------------------------------------------------------------- #

def _frame(rows):
    import pandas as pd
    return pd.DataFrame(
        [{"rank": r[0], "taxid": r[1], "name": "  " * (r[5] + 1) + r[2],
          "cumul_reads": r[3], "reads": r[4]} for r in rows])


def _resolver(entries, frame, profile="ncbi", mappings=None):
    from nanometa_live.core.export.watchlist_screen import EntryRowResolver
    from tests.organism_trees import build_watchlist_manager
    manager = build_watchlist_manager(entries)
    collection = SimpleNamespace(mappings=mappings or {}, profile=(
        __import__("tests.test_watched_taxa_above_species",
                   fromlist=["PROFILES"]).PROFILES[profile]))
    active = list(manager.get_active_entries().values())
    return EntryRowResolver(active, [frame], collection), active


def _reads(resolver, frame, entry):
    rows = resolver.rows_for(frame, entry)
    return None if rows.empty else int(rows["cumul_reads"].sum())


@pytest.mark.parametrize("profile", ["ncbi", "gtdb", "none"])
def test_the_report_does_not_count_a_genus_for_an_alternative_name(profile):
    entry = _entry("Orthoebolavirus zairense", 3052462, "critical", 1,
                   names_alt=["Ebolavirus"])
    frame = _frame([_row("G", 3044781, "Ebolavirus", 400, 0),
                    _row("S", 186540, "Sudan ebolavirus", 400, 400, 1)])
    resolver, (watched,) = _resolver([entry], frame, profile)
    assert _reads(resolver, frame, watched) is None


@pytest.mark.parametrize("profile", ["ncbi", "gtdb", "none"])
def test_the_report_does_not_count_a_genus_reached_by_mapping_or_db_taxid(
        profile):
    frame = _frame([_row("G", 1386, "Bacillus", 5000, 0),
                    _row("S", 1423, "Bacillus subtilis", 5000, 5000, 1)])
    mapped = _entry("Bacillus anthracis", 1392, "critical", 1)
    resolver, (watched,) = _resolver(
        [mapped], frame, profile, {1392: SimpleNamespace(db_taxid=1386)})
    assert _reads(resolver, frame, watched) is None
    declared = _entry("Bacillus anthracis", 1392, "critical", 1, db_taxid=1386)
    resolver, (watched,) = _resolver([declared], frame, profile)
    assert _reads(resolver, frame, watched) is None


@pytest.mark.parametrize("profile", ["ncbi", "gtdb", "none"])
def test_the_report_counts_a_watched_family_by_its_own_row(profile):
    frame = _frame([_row("F", ADENO, "Adenoviridae", 1800, 0),
                    _row("S", 129875, "Human mastadenovirus C", 1800, 1800, 2)])
    resolver, (watched,) = _resolver(
        [_entry("Adenoviridae", ADENO)], frame, profile)
    assert _reads(resolver, frame, watched) == 1800


def test_the_report_keeps_species_matching_and_a_genus_entry_keeps_its_row():
    frame = _frame([_row("G", 142786, "Norovirus", 1000, 0),
                    _row("S", 11983, "Norwalk virus", 1200, 1200, 1)])
    resolver, (watched,) = _resolver(
        [_entry("Norovirus", 142786)], frame, "ncbi")
    assert _reads(resolver, frame, watched) == 1000
    species = _entry("Norwalk virus", 11983)
    resolver, (watched,) = _resolver([species], frame, "none")
    assert _reads(resolver, frame, watched) == 1200


def test_a_frame_without_a_rank_column_is_screened_as_before():
    import pandas as pd
    frame = pd.DataFrame([{"taxid": 1392, "name": "Bacillus anthracis",
                           "cumul_reads": 30, "reads": 30}])
    resolver, (watched,) = _resolver(
        [_entry("Bacillus anthracis", 1392, "critical", 1)], frame, "ncbi")
    assert _reads(resolver, frame, watched) == 30


def test_one_predicate_decides_for_every_caller():
    e = _entry("Adenoviridae", ADENO, names_alt=["Adenoviruses"])
    assert broad_taxa.entry_owns_row(e, "  Adenoviridae", 1, False)
    assert broad_taxa.entry_owns_row(e, "x", ADENO, True)
    assert not broad_taxa.entry_owns_row(e, "x", ADENO, False)
    assert not broad_taxa.entry_owns_row(e, "Adenoviruses", 5, True)


# --------------------------------------------------------------------------- #
# The per-frame lookup
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("db_is_ncbi", [True, False])
def test_the_lookup_agrees_with_the_predicate(db_is_ncbi):
    rows = [("Adenoviridae", 10508, 5, "a"), ("  Norovirus", 142786, 9, "n"),
            ("Foaceae", 10508, 7, "f"), ("Bacillus", 1386, 3, "b"),
            ("Pseudo", 4000001, 4, "p")]
    lookup = broad_taxa.own_row_lookup(rows, db_is_ncbi)
    entries = [_entry(n, t) for n, t in [
        ("Adenoviridae", 10508), ("norovirus", 142786), ("Bacillus", 5),
        ("Bacillus anthracis", 1386), ("Other", 4000001), ("Other", 7),
        ("Foaceae", 99)]]
    for entry in entries:
        owned = [r for r in rows if broad_taxa.entry_owns_row(
            entry, r[0], r[1], db_is_ncbi)]
        expected = max(owned, key=lambda r: r[2])[3] if owned else None
        assert lookup(entry) == expected, entry["name"]


def test_the_report_normalises_each_row_once_per_frame(monkeypatch):
    from nanometa_live.core.watchlist.taxonomy_matcher import TaxonomyMatcher
    entries = [_entry(f"Watch{i} org", 900 + i) for i in range(40)]
    rows = [_row("F", 100000 + i, f"Family{i}aceae", 9, 0) for i in range(50)]
    frame = _frame(rows)
    resolver, active = _resolver(entries, frame, "ncbi")
    calls = []
    original = TaxonomyMatcher.normalize_name
    monkeypatch.setattr(TaxonomyMatcher, "normalize_name",
                        lambda self, n: calls.append(n) or original(self, n))
    for entry in active:
        resolver.rows_for(frame, entry)
    assert len(calls) <= len(rows) + len(active) + 2


def test_the_frame_state_follows_the_live_frame_only():
    one = _frame([_row("F", ADENO, "Adenoviridae", 100, 0)])
    two = _frame([_row("F", ADENO, "Adenoviridae", 300, 0)])
    resolver, (watched,) = _resolver([_entry("Adenoviridae", ADENO)], one)
    assert _reads(resolver, one, watched) == 100
    assert _reads(resolver, two, watched) == 300
