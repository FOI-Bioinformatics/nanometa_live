"""The Organisms page's watched list finds an entry when the verdict does.

The verdict matches species rows to watchlist entries with the manager's
matcher; its name step reaches a grafted GTDB name ("Bacillus_A
anthracis") through the GTDB genus-suffix forms of the entry's name. The
Organisms watched list matched exact names only, so on a GTDB database (or
with no profile loaded) a watched B. anthracis read NOT DETECTED beside 600
reads of its GTDB node under an ACTION REQUIRED verdict. It now takes that
one bridge, from the same variant definition; its own matching is
otherwise unchanged (a genus entry still matches its own genus row, which
the verdict, reading species rows, does not).

Each tree has one barcode, so its report is also the aggregate the verdict
reads. Every detection is at or above the verdict's discovery floor (5
reads); ``test_below_the_discovery_floor_only_the_watched_list_lists_it``
pins a difference that remains.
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
    "ncbi": DatabaseProfile(taxids_are_ncbi=True,
                            nomenclature=Nomenclature.NCBI),
    "gtdb": DatabaseProfile(taxids_are_ncbi=False,
                            nomenclature=Nomenclature.GTDB),
    "none": None,
}

ENTRIES = [
    {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
     "alert_threshold": 10},
    {"taxid": 2697049,
     "name": "Severe acute respiratory syndrome coronavirus 2",
     "threat_level": "high", "alert_threshold": 10},
    {"taxid": 13373, "name": "Burkholderia mallei", "threat_level": "critical",
     "alert_threshold": 5, "db_taxid": 4006000},
    {"taxid": 28450, "name": "Burkholderia pseudomallei",
     "threat_level": "critical", "alert_threshold": 5, "db_taxid": 4006000},
    {"taxid": 263, "name": "Francisella tularensis", "threat_level": "critical",
     "alert_threshold": 1000},
    {"taxid": 632, "name": "Yersinia pestis", "threat_level": "critical",
     "alert_threshold": 10},
]

#: (taxid, name, reads): a grafted GTDB name, a renamed organism on its
#: NCBI taxid, a row that collides with B. anthracis's NCBI taxid, a node two
#: entries share, a detection below its alert threshold.
TREES = {
    "grafted": [(4005020, "Bacillus_A anthracis", 600)],
    "renamed": [(2697049, "Betacoronavirus pandemicum", 60)],
    "collision": [(1392, "Gtdbus otherus", 40)],
    "shared_node": [(4006000, "Burkholderia pseudomallei", 55)],
    "sub_threshold": [(263, "Francisella tularensis", 20)],
}


def _report_text(rows):
    total = sum(r for _t, _n, r in rows) + 1000
    lines = [f"{100 * 1000 / total:6.2f}\t1000\t1000\tU\t0\tunclassified",
             f"{100 * (total - 1000) / total:6.2f}\t{total - 1000}\t0\tR\t1"
             f"\troot"]
    lines += [f"{100 * r / total:6.2f}\t{r}\t{r}\tS\t{t}\t  {n}"
              for t, n, r in rows]
    return "\n".join(lines) + "\n"


def _load_profile(monkeypatch, name):
    profile = PROFILES[name]
    collection = (None if profile is None
                  else SimpleNamespace(mappings={}, profile=profile))
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)


@pytest.fixture
def world(monkeypatch, tmp_path):
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache)
    from tests.organism_trees import build_watchlist_manager

    def clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    manager = build_watchlist_manager(
        [dict(e, enabled=True) for e in ENTRIES])
    monkeypatch.setattr(wm, "_watchlist_manager", manager)

    def make(tree, profile):
        _load_profile(monkeypatch, profile)
        results = tmp_path / f"{tree}-{profile}"
        kraken = results / "kraken2"
        kraken.mkdir(parents=True)
        report = kraken / "barcode01.kraken2.report.txt"
        report.write_text(_report_text(TREES[tree]))
        old = time.time() - 60
        for path in (report, kraken, results):
            os.utime(path, (old, old))
        clear()
        return results

    yield make
    clear()


def _config(results):
    return {"results_output_directory": str(results),
            "min_reads_for_validation": 10}


def _verdict_found(results):
    """{entry name: reads} the verdict found, above and below threshold;
    an entry the verdict names as sharing the node (``ambiguous_with``)
    is found with the node's reads."""
    from nanometa_live.viewmodels.verdict import gather_verdict
    result = gather_verdict(
        config=_config(results), status={"running": False, "completed": True},
        dir_seen=True, validation_has_results=False,
        available_samples=["barcode01"])
    found = {}
    for alert in list(result.dangerous) + list(result.subthreshold):
        found[alert["name"]] = alert["reads"]
        for other in alert.get("ambiguous_with") or ():
            found[other] = alert["reads"]
    return found


def _watched_found(results, **kwargs):
    from nanometa_live.viewmodels.organisms import gather_organisms
    view = gather_organisms(config=_config(results), sample="barcode01",
                            main_dir=str(results), **kwargs)
    return {w.name: w.reads for w in view.watched if w.detected}


#: What each tree must show, per profile: {entry name: reads}.
EXPECTED = {
    ("grafted", "ncbi"): {},
    ("grafted", "gtdb"): {"Bacillus anthracis": 600},
    ("grafted", "none"): {"Bacillus anthracis": 600},
    ("renamed", "ncbi"): {
        "Severe acute respiratory syndrome coronavirus 2": 60},
    ("renamed", "gtdb"): {},
    ("renamed", "none"): {},
    ("collision", "ncbi"): {"Bacillus anthracis": 40},
    ("collision", "gtdb"): {},
    ("collision", "none"): {},
    ("shared_node", "ncbi"): {"Burkholderia pseudomallei": 55,
                              "Burkholderia mallei": 55},
    ("shared_node", "gtdb"): {"Burkholderia pseudomallei": 55,
                              "Burkholderia mallei": 55},
    ("shared_node", "none"): {"Burkholderia pseudomallei": 55,
                              "Burkholderia mallei": 55},
    ("sub_threshold", "ncbi"): {"Francisella tularensis": 20},
    ("sub_threshold", "gtdb"): {"Francisella tularensis": 20},
    ("sub_threshold", "none"): {"Francisella tularensis": 20},
}


@pytest.mark.parametrize("tree,profile", sorted(EXPECTED))
def test_the_watched_list_finds_what_the_verdict_finds(world, tree, profile):
    results = world(tree, profile)
    verdict = _verdict_found(results)
    assert verdict == EXPECTED[(tree, profile)]
    assert _watched_found(results) == verdict


def _snapshot():
    from nanometa_live.core.watchlist.snapshot import (
        watchlist_entries_snapshot)
    return watchlist_entries_snapshot(None)


@pytest.mark.parametrize("tree,profile", [
    ("grafted", "gtdb"), ("collision", "gtdb"), ("collision", "ncbi"),
    ("shared_node", "none"), ("renamed", "ncbi")])
def test_a_background_worker_finds_the_same_from_the_snapshot(
        world, monkeypatch, tree, profile):
    """A background worker's manager is empty; the snapshot Store carries
    the entries."""
    results = world(tree, profile)
    snapshot = _snapshot()
    monkeypatch.setattr(wm, "_watchlist_manager", wm.WatchlistManager())
    assert _watched_found(results, entries_snapshot=snapshot) == \
        EXPECTED[(tree, profile)]


@pytest.mark.parametrize("tree,profile,expected", [
    ("grafted", "gtdb", {"Bacillus anthracis": 600}),
    ("collision", "gtdb", {}),
    ("collision", "ncbi", {"Bacillus anthracis": 40})])
def test_the_legacy_watchlist_loop_matches_the_same_way(
        world, monkeypatch, tree, profile, expected):
    """The Store's watchlist with neither the manager nor a snapshot."""
    from nanometa_live.app.tabs.main_tab_helpers import (
        get_all_watchlist_with_detection)
    from nanometa_live.core.utils.classification_loaders import (
        load_kraken_data)
    results = world(tree, profile)
    monkeypatch.setattr(wm, "_watchlist_manager", wm.WatchlistManager())
    frame = load_kraken_data(str(results), "barcode01")
    out = get_all_watchlist_with_detection(
        frame, [{"taxid": 1392, "name": "Bacillus anthracis"}])
    assert {e["name"]: e["reads"] for e in out if e["detected"]} == expected


def test_the_watched_banner_counts_the_same_entries(world):
    from nanometa_live.viewmodels.organisms import gather_organisms
    results = world("grafted", "gtdb")
    view = gather_organisms(config=_config(results), sample="barcode01",
                            main_dir=str(results))
    assert view.watched_banner is not None
    assert view.watched_banner.names == ("Bacillus_A anthracis",)


def test_below_the_discovery_floor_only_the_watched_list_lists_it(world):
    """The verdict reads species rows from 5 reads up
    (``PER_SAMPLE_DISCOVERY_FLOOR``); a watched card states any read. The
    matcher is the same; the rows it is given differ."""
    TREES["three_reads"] = [(632, "Yersinia pestis", 3)]
    try:
        results = world("three_reads", "ncbi")
        assert _verdict_found(results) == {}
        assert _watched_found(results) == {"Yersinia pestis": 3}
    finally:
        del TREES["three_reads"]


@pytest.mark.xfail(strict=True, reason=(
    "Finding of plan 3b Task 5, fix round 1: the verdict's name matcher "
    "(TaxonomyMatcher genus+species tier, score 0.85) assigns the species "
    "row 'Francisella tularensis' to the subspecies entry 'Francisella "
    "tularensis holarctica', so check_organisms_split reports holarctica "
    "with the species' 90 reads where its own row holds 45. Recorded for "
    "the project owner; the matcher is unchanged."))
def test_a_subspecies_entry_is_matched_by_its_own_row_only(world):
    """A subspecies entry is matched by its own row, never by its
    species' row (the species' reads contain every subspecies')."""
    from tests.organism_trees import build_watchlist_manager
    manager = build_watchlist_manager([
        {"taxid": 119856, "name": "Francisella tularensis holarctica",
         "threat_level": "high", "enabled": True, "alert_threshold": 10},
        {"taxid": 119857, "name": "Francisella tularensis tularensis",
         "threat_level": "high", "enabled": True, "alert_threshold": 10}])
    organisms = [
        {"taxid": 263, "name": "Francisella tularensis", "reads": 90,
         "abundance": 90.0},
        {"taxid": 119856, "name": "Francisella tularensis holarctica",
         "reads": 45, "abundance": 45.0},
        {"taxid": 119857, "name": "Francisella tularensis tularensis",
         "reads": 27, "abundance": 27.0},
    ]
    above, below = manager.check_organisms_split(organisms)
    assert {(a["name"], a["reads"], a["detected_taxid"])
            for a in above + below} == {
        ("Francisella tularensis holarctica", 45, 119856),
        ("Francisella tularensis tularensis", 27, 119857)}
