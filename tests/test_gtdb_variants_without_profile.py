"""No database profile generates the GTDB genus-suffix variants.

``DatabaseProfile.generates_gtdb_variants`` counts an UNKNOWN nomenclature
as "generate": a misdetected GTDB database must still match its organisms,
and a false positive costs only CPU. The two readers of the loaded profile
(``WatchlistManager._database_generates_gtdb_variants`` and
``pathogen_database._database_generates_gtdb_variants``) returned
``bool(collection and ...)``, False when no mapping collection is loaded,
so before the database was indexed a watched B. anthracis read ALL CLEAR
over 600 reads of "Bacillus_A anthracis".
"""

import os
import time
from types import SimpleNamespace

import pytest

from nanometa_live.core.taxonomy.database_profile import (
    DatabaseProfile, Nomenclature,
)
from nanometa_live.core.utils import pathogen_database
from nanometa_live.core.watchlist import watchlist_manager as wm

pytestmark = pytest.mark.unit

GRAFTED = (" 40.00\t400\t400\tU\t0\tunclassified\n"
           " 60.00\t600\t0\tR\t1\troot\n"
           " 60.00\t600\t600\tS\t4005020\t  Bacillus_A anthracis\n")

PROFILES = {
    "none": None,
    "ncbi": DatabaseProfile(taxids_are_ncbi=True,
                            nomenclature=Nomenclature.NCBI),
    "gtdb": DatabaseProfile(taxids_are_ncbi=False,
                            nomenclature=Nomenclature.GTDB),
    "unknown": DatabaseProfile(),
}


def _load(monkeypatch, profile_name):
    profile = PROFILES[profile_name]
    collection = (None if profile is None
                  else SimpleNamespace(mappings={}, profile=profile))
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)


@pytest.mark.parametrize("profile,expected", [
    ("none", True), ("unknown", True), ("gtdb", True), ("ncbi", False)])
def test_both_readers_follow_the_profile_and_generate_without_one(
        monkeypatch, profile, expected):
    _load(monkeypatch, profile)
    assert wm.WatchlistManager._database_generates_gtdb_variants() is expected
    assert pathogen_database._database_generates_gtdb_variants() is expected


@pytest.fixture
def anthracis(monkeypatch, tmp_path):
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.app.tabs import dashboard_helpers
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
    manager = build_watchlist_manager([
        {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
         "enabled": True, "alert_threshold": 10}])
    monkeypatch.setattr(wm, "_watchlist_manager", manager)
    results = tmp_path / "results"
    kraken = results / "kraken2"
    kraken.mkdir(parents=True)
    report = kraken / "barcode01.kraken2.report.txt"
    report.write_text(GRAFTED)
    old = time.time() - 60
    for path in (report, kraken, results):
        os.utime(path, (old, old))
    clear()
    yield manager, results
    clear()


def _verdict(results):
    from nanometa_live.viewmodels.verdict import gather_verdict
    return gather_verdict(
        config={"results_output_directory": str(results),
                "min_reads_for_validation": 10},
        status={"running": False, "completed": True}, dir_seen=True,
        validation_has_results=False, available_samples=["barcode01"])


def test_with_no_profile_the_grafted_select_agent_is_detected(
        anthracis, monkeypatch):
    _manager, results = anthracis
    _load(monkeypatch, "none")
    result = _verdict(results)
    assert result.descriptor.state == "ACTION_REQUIRED"
    assert [(d["name"], d["reads"], d["detected_taxid"])
            for d in result.dangerous] == [("Bacillus anthracis", 600,
                                            4005020)]


def test_on_an_ncbi_database_the_variants_are_not_generated(
        anthracis, monkeypatch):
    """The GTDB suffix forms are provably absent from an NCBI database:
    "Bacillus_A anthracis" is not matched to "Bacillus anthracis" there."""
    _manager, results = anthracis
    _load(monkeypatch, "ncbi")
    assert list(_verdict(results).dangerous) == []


def test_the_match_index_follows_a_profile_loaded_later(anthracis,
                                                        monkeypatch):
    manager, _results = anthracis
    row = [{"taxid": 4005020, "name": "Bacillus_A anthracis", "reads": 600,
            "abundance": 60.0}]
    _load(monkeypatch, "none")
    above, _below = manager.check_organisms_split(row)
    assert [a["name"] for a in above] == ["Bacillus anthracis"]
    _load(monkeypatch, "ncbi")
    above, _below = manager.check_organisms_split(row)
    assert above == []


# --------------------------------------------------------------------------- #
# Fix round 2: one reader of the profile's taxid trust; the memo keys on it
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("profile,expected", [
    ("none", False), ("unknown", False), ("gtdb", False), ("ncbi", True)])
def test_one_reader_of_the_taxid_trust(monkeypatch, profile, expected):
    """``database_profile.loaded_database_taxids_are_ncbi`` is the one
    reading; the manager's and the alert path's readers follow it."""
    from nanometa_live.core.taxonomy import database_profile
    _load(monkeypatch, profile)
    assert database_profile.loaded_database_taxids_are_ncbi() is expected
    assert wm.WatchlistManager._database_taxids_are_ncbi() is expected
    assert pathogen_database._database_taxids_are_ncbi() is expected
    monkeypatch.setattr(database_profile, "loaded_database_taxids_are_ncbi",
                        lambda: not expected)
    assert wm.WatchlistManager._database_taxids_are_ncbi() is (not expected)
    assert pathogen_database._database_taxids_are_ncbi() is (not expected)


def test_the_alert_path_memo_follows_a_profile_loaded_later(monkeypatch):
    """``pathogen_database._dangerous_check_memo`` was keyed on the rows and
    the watchlist only, so the answer given before a profile loaded was
    served after it: the GTDB variant match of "Bacillus_A anthracis"
    survived the load of an NCBI profile."""
    pathogen_database._dangerous_check_memo.clear()
    rows = [{"taxid": 4005020, "name": "Bacillus_A anthracis", "reads": 600,
             "abundance": 60.0}]
    watchlist = [{"taxid": 1392, "name": "Bacillus anthracis",
                  "threat_level": "high", "alert_threshold": 10,
                  "enabled": True}]
    _load(monkeypatch, "none")
    first = pathogen_database.check_for_dangerous_pathogens(rows, watchlist)
    assert [a["detected_taxid"] for a in first] == [4005020]
    _load(monkeypatch, "ncbi")
    assert pathogen_database.check_for_dangerous_pathogens(rows, watchlist) \
        == []
    pathogen_database._dangerous_check_memo.clear()


def test_the_verdict_memo_follows_a_profile_changed_in_place(anthracis,
                                                            monkeypatch):
    """``dashboard_helpers._pathogen_check_memo`` (the verdict's matching)
    was keyed on the mapping collection's identity and size only; a profile
    override applied in place (the Preparation tab, startup) was served
    the answer computed under the previous profile."""
    from nanometa_live.app.tabs import dashboard_helpers
    rows = [{"taxid": 4005020, "name": "Bacillus_A anthracis", "reads": 600,
             "abundance": 60.0},
            {"taxid": 1392, "name": "Gtdbus otherus", "reads": 40,
             "abundance": 4.0}]
    collection = SimpleNamespace(mappings={}, profile=PROFILES["gtdb"])
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: collection)
    dashboard_helpers._pathogen_check_memo.clear()
    for name in ("gtdb", "ncbi", "unknown", "gtdb"):
        collection.profile = PROFILES[name]          # the same object
        served, _ = dashboard_helpers._check_pathogens_both(rows)
        dashboard_helpers._pathogen_check_memo.clear()
        fresh, _ = dashboard_helpers._check_pathogens_both(rows)
        assert [(d["detected_taxid"], d["reads"]) for d in served] == [
            (d["detected_taxid"], d["reads"]) for d in fresh], name
    dashboard_helpers._pathogen_check_memo.clear()
