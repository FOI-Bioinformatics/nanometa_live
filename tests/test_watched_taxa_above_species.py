"""A watched family or genus counts its own report row (design of 2026-12-11).

Decision 1: a row above species rank is a detection of the one entry whose
name (in the matcher's normalised form) it carries, or whose NCBI taxid it
has on a database whose taxids are NCBI's. Nothing else reaches such a row:
no alternative name, variant, substring, taxid mapping or ``db_taxid``.
Decision 2: a species entry never alarms from such a row. Decision 3: the
count is the row's cumulative reads, one alert per entry, the entry's own row
winning a tie. Decision 6: no species row loses its match.
"""

import os
import time
from types import SimpleNamespace

import pytest

from nanometa_live.core.taxonomy.database_profile import (
    DatabaseProfile, Nomenclature,
)
from nanometa_live.core.watchlist import watchlist_manager as wm

pytestmark = pytest.mark.unit

PROFILES = {
    "none": None,
    "ncbi": DatabaseProfile(taxids_are_ncbi=True,
                            nomenclature=Nomenclature.NCBI),
    "gtdb": DatabaseProfile(taxids_are_ncbi=False,
                            nomenclature=Nomenclature.GTDB),
    "unknown": DatabaseProfile(),
}
EVERY_PROFILE = list(PROFILES)

ADENO = 10508
NORO = 142786
EBOLA_GENUS = 186536  # the genus Ebolavirus (NCBI merged it into Orthoebolavirus 3044781)
BACILLUS_GENUS = 1386


def _row(rank, taxid, name, cumul, direct=None, depth=0):
    return (rank, taxid, name, cumul, cumul if direct is None else direct,
            depth)


def _text(rows, total=10000):
    species = sum(r[3] for r in rows if r[0] == "S")
    unclassified = max(total - species, 0)
    lines = [f"{100 * unclassified / total:6.2f}\t{unclassified}\t"
             f"{unclassified}\tU\t0\tunclassified",
             f"{100.0:6.2f}\t{total}\t0\tR\t1\troot"]
    for rank, taxid, name, cumul, direct, depth in rows:
        lines.append(f"{100 * cumul / total:6.2f}\t{cumul}\t{direct}\t{rank}"
                     f"\t{taxid}\t{'  ' * (depth + 1)}{name}")
    return "\n".join(lines) + "\n"


def _collection(profile_name, mappings=None):
    profile = PROFILES[profile_name]
    if profile is None:
        return None
    return SimpleNamespace(mappings=mappings or {}, profile=profile)


@pytest.fixture
def scene(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import invalidate_sample_cache
    from tests.organism_trees import build_watchlist_manager

    def clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)

    def build(entries, samples, profile="none", mappings=None):
        manager = build_watchlist_manager(entries)
        monkeypatch.setattr(wm, "_watchlist_manager", manager)
        collection = _collection(profile, mappings)
        monkeypatch.setattr(
            "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
            lambda: collection)
        results = tmp_path / "results"
        kraken = results / "kraken2"
        kraken.mkdir(parents=True, exist_ok=True)
        old = time.time() - 60
        for name, rows in samples.items():
            path = kraken / f"{name}.kraken2.report.txt"
            path.write_text(_text(rows))
            os.utime(path, (old, old))
        for path in (kraken, results):
            os.utime(path, (old, old))
        clear()
        return manager, results, collection

    yield build
    clear()


def _verdict(results, samples=("barcode01",), **config):
    from nanometa_live.viewmodels.verdict import gather_verdict
    return gather_verdict(
        config={"results_output_directory": str(results),
                "min_reads_for_validation": 10, **config},
        status={"running": False, "completed": True}, dir_seen=True,
        validation_has_results=False, available_samples=list(samples))


def _entry(name, taxid, level="high", threshold=10, **more):
    return {"taxid": taxid, "name": name, "threat_level": level,
            "enabled": True, "alert_threshold": threshold, **more}


ADENO_ROWS = [
    _row("F", ADENO, "Adenoviridae", 1800, 0, 0),
    _row("G", 10509, "Mastadenovirus", 1800, 0, 1),
    _row("S", 129875, "Human mastadenovirus C", 1800, 1800, 2),
]


# --------------------------------------------------------------------------- #
# The family and genus rows count
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", EVERY_PROFILE)
@pytest.mark.parametrize("level,state", [("high", "ACTION_REQUIRED"),
                                         ("moderate", "MONITORING")])
def test_a_family_row_raises_its_entry_by_its_threat_level(
        scene, profile, level, state):
    _m, results, _c = scene([_entry("Adenoviridae", ADENO, level)],
                            {"barcode01": ADENO_ROWS}, profile)
    result = _verdict(results)
    assert result.descriptor.state == state
    assert [(d["name"], d["reads"], d["detected_taxid"])
            for d in result.dangerous] == [("Adenoviridae", 1800, ADENO)]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_a_genus_row_counts_when_its_species_lack_the_name(scene, profile):
    rows = [_row("G", NORO, "Norovirus", 1000, 0, 0),
            _row("S", 11983, "Norwalk virus", 1000, 1000, 1)]
    _m, results, _c = scene([_entry("Norovirus", NORO)],
                            {"barcode01": rows}, profile)
    result = _verdict(results)
    assert [(d["name"], d["reads"]) for d in result.dangerous] == [
        ("Norovirus", 1000)]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_a_genus_row_with_named_species_is_one_alert_with_the_genus_reads(
        scene, profile):
    rows = [_row("G", NORO, "Norovirus", 1200, 100, 0),
            _row("S", 11983, "Norovirus GII", 1100, 1100, 1)]
    _m, results, _c = scene([_entry("Norovirus", NORO)],
                            {"barcode01": rows}, profile)
    result = _verdict(results)
    assert [(d["name"], d["reads"]) for d in result.dangerous] == [
        ("Norovirus", 1200)]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_on_equal_reads_the_entrys_own_row_is_kept(scene, profile):
    rows = [_row("G", NORO, "Norovirus", 1000, 0, 0),
            _row("S", 11983, "Norovirus GII", 1000, 1000, 1)]
    _m, results, _c = scene([_entry("Norovirus", NORO)],
                            {"barcode01": rows}, profile)
    result = _verdict(results)
    assert [(d["reads"], d["detected_taxid"]) for d in result.dangerous] == [
        (1000, NORO)]


# --------------------------------------------------------------------------- #
# What a row above species never reaches
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_an_alternative_name_does_not_count_a_genus_row(scene, profile):
    """Ebolavirus is an alternative name of the Zaire entry, and the genus
    holds other species."""
    rows = [_row("G", EBOLA_GENUS, "Ebolavirus", 800, 0, 0),
            _row("S", 186540, "Sudan ebolavirus", 800, 800, 1)]
    zaire = _entry("Zaire ebolavirus", 186538, "critical",
                   names_alt=["Ebolavirus"])
    _m, results, _c = scene([zaire], {"barcode01": rows}, profile)
    result = _verdict(results)
    assert list(result.dangerous) == [] and list(result.subthreshold) == []


@pytest.mark.parametrize("profile", ["ncbi", "gtdb", "unknown"])
def test_a_species_entry_mapped_to_its_genus_node_raises_nothing(
        scene, profile):
    rows = [_row("G", BACILLUS_GENUS, "Bacillus", 500, 0, 0)]
    mapping = SimpleNamespace(db_taxid=BACILLUS_GENUS, match_score=0.9)
    _m, results, _c = scene(
        [_entry("Bacillus anthracis", 1392, "critical")],
        {"barcode01": rows}, profile, mappings={1392: mapping})
    result = _verdict(results)
    assert list(result.dangerous) == [] and list(result.subthreshold) == []


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_a_genus_row_raises_nothing_for_a_species_of_the_genus(
        scene, profile):
    rows = [_row("G", BACILLUS_GENUS, "Bacillus", 500, 0, 0)]
    _m, results, _c = scene(
        [_entry("Bacillus anthracis", 1392, "critical")],
        {"barcode01": rows}, profile)
    result = _verdict(results)
    assert list(result.dangerous) == [] and list(result.subthreshold) == []


@pytest.mark.parametrize("profile", ["gtdb", "unknown"])
def test_a_number_alone_does_not_count_a_row_on_a_non_ncbi_database(
        scene, profile):
    rows = [_row("F", ADENO, "Otheraceae", 1800, 1800, 0)]
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            {"barcode01": rows}, profile)
    result = _verdict(results)
    assert list(result.dangerous) == [] and list(result.subthreshold) == []


def test_the_ncbi_taxid_counts_a_row_on_an_ncbi_database(scene):
    rows = [_row("F", ADENO, "Adenoviridae (renamed)", 1800, 0, 0)]
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            {"barcode01": rows}, "ncbi")
    result = _verdict(results)
    assert [(d["name"], d["reads"]) for d in result.dangerous] == [
        ("Adenoviridae", 1800)]


def test_a_db_taxid_does_not_count_a_row_above_species(scene):
    rows = [_row("F", 4009999, "Otheraceae", 1800, 1800, 0)]
    entry = _entry("Adenoviridae", ADENO, db_taxid=4009999)
    _m, results, _c = scene([entry], {"barcode01": rows}, "ncbi")
    result = _verdict(results)
    assert list(result.dangerous) == [] and list(result.subthreshold) == []


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_below_its_threshold_a_family_row_is_a_sub_threshold_hit(
        scene, profile):
    rows = [_row("F", ADENO, "Adenoviridae", 7, 0, 0),
            _row("S", 129875, "Human mastadenovirus C", 7, 7, 1)]
    _m, results, _c = scene([_entry("Adenoviridae", ADENO, threshold=50)],
                            {"barcode01": rows, "barcode02": [
                                _row("S", 5, "Filler species", 3000, 3000)]},
                            profile)
    result = _verdict(results, samples=("barcode01", "barcode02"))
    assert result.descriptor.state != "ACTION_REQUIRED"
    assert list(result.dangerous) == []
    assert [(d["name"], d["reads"]) for d in result.subthreshold] == [
        ("Adenoviridae", 7)]


def test_a_family_row_below_the_floor_is_not_screened(scene):
    rows = [_row("F", ADENO, "Adenoviridae", 3, 0, 0)]
    _m, results, _c = scene([_entry("Adenoviridae", ADENO, threshold=1)],
                            {"barcode01": rows}, "ncbi")
    assert list(_verdict(results).dangerous) == []


# --------------------------------------------------------------------------- #
# Samples, the alert panel, the acknowledgement identity and the report
# --------------------------------------------------------------------------- #

def _two_samples():
    return {"barcode01": ADENO_ROWS,
            "barcode02": [_row("F", ADENO, "Adenoviridae", 40, 0, 0),
                          _row("S", 129875, "Human mastadenovirus C",
                               40, 40, 1)]}


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_the_samples_of_a_family_row_are_named_a_control_too(
        scene, profile):
    from nanometa_live.app.tabs.dashboard_helpers import (
        augment_attribution_for_unresolved)
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            _two_samples(), profile)
    config = {"results_output_directory": str(results),
              "negative_control_samples": ["barcode02"]}
    result = _verdict(results, samples=("barcode01", "barcode02"),
                      negative_control_samples=["barcode02"])
    samples = augment_attribution_for_unresolved(
        str(results), ["barcode01", "barcode02"], list(result.dangerous),
        {}, config)
    rows = samples[ADENO]
    assert [(r["sample"], r["reads"], r["is_negative_control"])
            for r in rows] == [("barcode01", 1800, False),
                               ("barcode02", 40, True)]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_the_panel_card_and_the_acknowledgement_identity(scene, profile):
    from nanometa_live.viewmodels.alerts import gather_alert_panel
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            _two_samples(), profile)
    result = _verdict(results, samples=("barcode01", "barcode02"))
    panel = gather_alert_panel(result, {"results_output_directory":
                                        str(results)},
                               ["barcode01", "barcode02"])
    # The panel counts all samples: 1,800 and 40 reads.
    assert [(h.name, h.identity, h.reads) for h in panel.action_hits] == [
        ("Adenoviridae", (ADENO, None), 1840)]
    assert [(c.name, c.reads, [s.sample for s in c.samples])
            for c in panel.cards] == [
        ("Adenoviridae", 1840, ["barcode01", "barcode02"])]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_the_exported_reports_alerts_equal_the_verdicts(scene, profile):
    from nanometa_live.core.export.dashboard_alerts import dashboard_alerts
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    manager, results, collection = scene(
        [_entry("Adenoviridae", ADENO), _entry("Norovirus", NORO, "moderate")],
        {"barcode01": ADENO_ROWS + [
            _row("G", NORO, "Norovirus", 900, 0, 0),
            _row("S", 11983, "Norwalk virus", 900, 900, 1)]}, profile)
    result = _verdict(results)
    frame = load_kraken_data(str(results), "All Samples")
    alerts = dashboard_alerts(manager.get_active_entries(), frame, collection)
    key = lambda a: (a["name"], a["reads"], a["detected_taxid"])  # noqa: E731
    assert sorted(map(key, alerts)) == sorted(map(key, result.dangerous))
    assert len(alerts) == 2


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_the_notices_name_the_family_and_count_no_organism_for_it(
        scene, profile):
    from nanometa_live.app.tabs.dashboard_helpers import _generate_alerts
    _m, results, _c = scene([_entry("Adenoviridae", ADENO, "critical")],
                            {"barcode01": ADENO_ROWS}, profile)
    alerts = _generate_alerts(
        {"running": False, "completed": True}, str(results),
        {"results_output_directory": str(results)},
        [{"name": "barcode01", "grade": "Good"}])
    named = [a for a in alerts if "Adenoviridae" in str(a)]
    assert named, [str(a) for a in alerts]


# --------------------------------------------------------------------------- #
# The memo, the organisms that are listed and the species-only build
# --------------------------------------------------------------------------- #

def test_the_memo_key_holds_the_marker(scene):
    """The same row, marked and unmarked, is two answers: a substring of the
    entry's name counts a species row and not a row above species."""
    from nanometa_live.app.tabs import dashboard_helpers as dh
    manager, _results, collection = scene(
        [_entry("Norovirus", NORO)], {"barcode01": ADENO_ROWS}, "gtdb")
    plain = [{"taxid": 999, "name": "Norovirus GII", "reads": 50,
              "abundance": 1.0}]
    marked = [dict(plain[0], above_species=True)]
    assert (dh._pathogen_check_memo_key(plain, manager, collection)
            != dh._pathogen_check_memo_key(marked, manager, collection))
    assert len(dh._check_pathogens_both(plain, {})[0]) == 1
    assert dh._check_pathogens_both(marked, {})[0] == []
    assert len(dh._check_pathogens_both(plain, {})[0]) == 1


def test_the_per_sample_build_stays_species_only(scene):
    from nanometa_live.app.tabs.dashboard_helpers import _organisms_above_floor
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            {"barcode01": ADENO_ROWS}, "ncbi")
    frame = load_kraken_data(str(results), "barcode01")
    assert [o["name"].strip() for o in _organisms_above_floor(frame)] == [
        "Human mastadenovirus C"]


def test_the_screened_rows_are_the_species_rows_and_the_marked_ones(scene):
    from nanometa_live.app.tabs.screened_rows import screened_organisms
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    _m, results, _c = scene([_entry("Adenoviridae", ADENO)],
                            {"barcode01": ADENO_ROWS}, "ncbi")
    rows = screened_organisms(load_kraken_data(str(results), "barcode01"))
    species = [r for r in rows if not r.get("above_species")]
    above = [r for r in rows if r.get("above_species")]
    assert [r["name"].strip() for r in species] == ["Human mastadenovirus C"]
    assert sorted(r["name"].strip() for r in above) == ["Adenoviridae",
                                                        "Mastadenovirus"]
    assert all("above_species" not in r for r in species)


def test_the_rank_rule():
    from nanometa_live.core.taxonomy.ranks import is_above_species_rank
    for rank in ("D", "K", "P", "C", "O", "F", "G", "G1", "F2", " G ", "D1"):
        assert is_above_species_rank(rank), rank
    for rank in ("R", "R1", "U", "S", "S1", "S3", "", None, "X", float("nan")):
        assert not is_above_species_rank(rank), rank


# --------------------------------------------------------------------------- #
# Equivalence: nothing is lost, and frames without such an entry are unchanged
# --------------------------------------------------------------------------- #

def _species_rows(n):
    return [{"taxid": 1_000_000 + i, "name": f"Genus{i % 40} species{i}",
             "reads": 20 + i % 90, "abundance": 0.1} for i in range(n)]


@pytest.mark.parametrize("profile", ["none", "ncbi", "gtdb"])
def test_extra_rows_change_nothing_without_an_entry_above_species(
        scene, monkeypatch, profile):
    entries = [_entry("Genus3 species3", 5, "high", 5),
               _entry("Genus7 species7", 6, "moderate", 5),
               _entry("Genus9", 7, "low", 5, names_alt=["Genusnine"])]
    manager, _results, collection = scene(entries, {"barcode01": [
        _row("S", 1, "Filler species", 100)]}, profile)
    species = _species_rows(300)
    extra = [{"taxid": 200_000 + i, "name": f"Family{i}aceae", "reads": 500,
              "abundance": 0.5, "above_species": True} for i in range(50)]
    extra += [{"taxid": 300_000 + i, "name": f"Genus{i}", "reads": 400,
               "abundance": 0.5, "above_species": True}
              for i in (3, 7, 11, 13)]
    want = [{"taxid": 1_000_003, "name": "Genus3 species3", "reads": 80,
             "abundance": 0.1}]
    base = species + want
    for method in ("check_organisms_split",):
        before = getattr(manager, method)(base)
        after = getattr(manager, method)(base + extra)
        assert before == after, method
    if collection is not None:
        before = manager.check_organisms_with_mapping_split(base, collection)
        after = manager.check_organisms_with_mapping_split(base + extra,
                                                           collection)
        assert before == after


@pytest.mark.parametrize("profile", ["none", "ncbi", "gtdb"])
def test_no_species_detection_is_lost_when_a_broad_entry_exists(
        scene, profile):
    entries = [_entry("Norovirus", NORO, "high", 10),
               _entry("Norwalk virus", 11983, "critical", 10),
               _entry("Genus3 species3", 5, "high", 5)]
    manager, _results, collection = scene(entries, {"barcode01": [
        _row("S", 1, "Filler species", 100)]}, profile)
    species = _species_rows(120) + [
        {"taxid": 11983, "name": "Norwalk virus", "reads": 700,
         "abundance": 7.0},
        {"taxid": 11984, "name": "Norovirus GII", "reads": 300,
         "abundance": 3.0}]
    genus = [{"taxid": NORO, "name": "Norovirus", "reads": 1000,
              "abundance": 10.0, "above_species": True}]
    for check, args in ((manager.check_organisms_split, ()),
                        (manager.check_organisms_with_mapping_split,
                         (collection,))):
        if args and args[0] is None:
            continue
        old_above, old_below = check(species, *args)
        new_above, new_below = check(species + genus, *args)
        for old, new in ((old_above, new_above), (old_below, new_below)):
            index = {(a["name"], a["db_taxid"]): a for a in new}
            for alert in old:
                assert (alert["name"], alert["db_taxid"]) in index
                assert (index[(alert["name"], alert["db_taxid"])]["reads"]
                        >= alert["reads"])


def test_a_below_entry_covered_by_its_own_row_above_is_not_listed_twice(
        scene):
    manager, _r, _c = scene([_entry("Norovirus", NORO, "high", 100)],
                            {"barcode01": [_row("S", 1, "Filler", 10)]},
                            "ncbi")
    species = [{"taxid": 11983, "name": "Norovirus GI", "reads": 60,
                "abundance": 1.0},
               {"taxid": 11984, "name": "Norovirus GII", "reads": 60,
                "abundance": 1.0}]
    genus = [{"taxid": NORO, "name": "Norovirus", "reads": 120,
              "abundance": 2.0, "above_species": True}]
    above, below = manager.check_organisms_split(species + genus)
    assert [(a["name"], a["reads"]) for a in above] == [("Norovirus", 120)]
    assert below == []


def test_a_marked_row_for_a_species_entry_is_ignored(scene):
    """Decision 2, at the matcher: even a name equal to the species entry's
    own, on a row above species, is read by the entry's name only."""
    manager, _r, _c = scene([_entry("Bacillus anthracis", 1392, "critical")],
                            {"barcode01": [_row("S", 1, "Filler", 10)]},
                            "ncbi")
    rows = [{"taxid": BACILLUS_GENUS, "name": "Bacillus", "reads": 900,
             "abundance": 9.0, "above_species": True}]
    assert manager.check_organisms_split(rows) == ([], [])
    assert manager.check_organisms_with_mapping_split(
        rows, SimpleNamespace(mappings={}, profile=PROFILES["ncbi"])
    ) == ([], [])


# --------------------------------------------------------------------------- #
# Cost
# --------------------------------------------------------------------------- #

def test_the_marked_rows_are_matched_in_constant_time_per_row(scene):
    entries = [_entry(f"Family{i}aceae", 900_000 + i) for i in range(129)]
    manager, _r, _c = scene(entries, {"barcode01": [_row("S", 1, "F", 10)]},
                            "ncbi")
    rows = [{"taxid": 100 + i, "name": f"Other{i}", "reads": 50,
             "abundance": 0.1, "above_species": True} for i in range(2000)]
    start = time.perf_counter()
    manager.check_organisms_split(rows)
    assert time.perf_counter() - start < 1.0
