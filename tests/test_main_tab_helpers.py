"""
Unit tests for app/tabs/main_tab_helpers.py (extracted from main_tab.py).

The watchlist add/remove/contains helpers and the alert banner are pure; the
detection filters use the WatchlistManager + taxid mapping singletons, which are
patched so the legacy-watchlist matching path is exercised deterministically.
"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import dash_bootstrap_components as dbc

from nanometa_live.app.tabs import main_tab_helpers as mh
from nanometa_live.app.tabs.main_tab_helpers import (
    add_species_to_watchlist,
    build_organism_export,
    create_species_alert_banner,
    filter_detected_species,
    get_all_watchlist_with_detection,
    remove_species_from_watchlist,
    species_in_watchlist,
)

pytestmark = pytest.mark.unit


ORGANISM_ROWS = [
    {"rank": "S", "name": "Escherichia coli", "reads": 1500, "abundance": 60.0},
    {"rank": "G", "name": "Staphylococcus", "reads": 500, "abundance": 20.0},
]


class TestBuildOrganismExport:
    def test_csv(self):
        out = build_organism_export(ORGANISM_ROWS, "csv", "myrun")
        assert out["filename"] == "myrun.csv"
        assert out["type"] == "text/csv"
        assert "Escherichia coli" in out["content"]
        assert out["content"].splitlines()[0].startswith("rank,name,reads,abundance")

    def test_default_filename(self):
        assert build_organism_export(ORGANISM_ROWS, "csv", "")["filename"] == "organism_results.csv"

    def test_txt_report_structure(self):
        out = build_organism_export(ORGANISM_ROWS, "txt", "run",
                                    total_reads=1800, sample="barcode01")
        assert out["filename"] == "run_report.txt"
        content = out["content"]
        assert "ORGANISM ANALYSIS REPORT" in content
        assert "Sample: barcode01" in content
        assert "Rows listed: 2" in content
        # The sample's read total, not the table's reads summed across ranks
        # (a genus row already contains its species: 1,500 + 500 counted
        # the same reads twice; live test 2026-11-24).
        assert "Total DNA Sequences: 1,800" in content
        assert "2,000" not in content
        assert "% = share of all reads" in content
        assert "Sp." in content and "Gen." in content  # rank abbreviations

    def test_txt_report_without_a_total_says_so(self):
        content = build_organism_export(ORGANISM_ROWS, "txt", "run")["content"]
        assert "Total DNA Sequences: not available" in content

    def test_unknown_format_falls_back_to_csv(self):
        out = build_organism_export(ORGANISM_ROWS, "weird", "x")
        assert out["filename"] == "x.csv"
        assert out["type"] == "text/csv"

    def test_xlsx_or_csv_fallback(self):
        # openpyxl may or may not be installed; either a base64 xlsx or a CSV
        # fallback is acceptable -- both are valid download payloads.
        out = build_organism_export(ORGANISM_ROWS, "xlsx", "x")
        assert out["filename"] in ("x.xlsx", "x.csv")
        assert "content" in out


class TestWatchlistListOps:
    def test_species_in_watchlist(self):
        wl = [{"taxid": 562}]
        assert species_in_watchlist(562, wl) is True
        assert species_in_watchlist(99, wl) is False
        assert species_in_watchlist(562, []) is False

    def test_add_dedups_by_taxid(self):
        wl = [{"taxid": 562}]
        assert add_species_to_watchlist({"taxid": 562}, wl) == wl  # no dup
        added = add_species_to_watchlist({"taxid": 1280}, wl)
        assert {s["taxid"] for s in added} == {562, 1280}

    def test_add_to_empty(self):
        assert add_species_to_watchlist({"taxid": 1}, None) == [{"taxid": 1}]

    def test_remove(self):
        wl = [{"taxid": 562}, {"taxid": 1280}]
        assert remove_species_from_watchlist(562, wl) == [{"taxid": 1280}]
        assert remove_species_from_watchlist(1, []) == []


class TestAlertBanner:
    def test_empty_returns_none(self):
        assert create_species_alert_banner([]) is None

    def test_singular(self):
        banner = create_species_alert_banner([{"name": "E. coli"}])
        assert isinstance(banner, dbc.Alert)
        assert banner.color == "warning"
        assert "1 watched organism with reads" in str(banner.children)

    def test_more_than_five_summarised(self):
        species = [{"name": f"sp{i}"} for i in range(7)]
        banner = create_species_alert_banner(species)
        assert "+2 more" in str(banner.children)


@pytest.fixture
def _no_managers():
    """Empty WatchlistManager + no taxid mapping -> legacy-watchlist matching."""
    mgr = MagicMock()
    mgr.get_active_entries.return_value = {}
    with patch.object(mh, "get_watchlist_manager", return_value=mgr), \
         patch("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
               return_value=None):
        yield


def _kraken_df(rows):
    return pd.DataFrame(rows)


class TestFilterDetectedSpecies:
    def test_returns_detected_watched_species(self, _no_managers):
        df = _kraken_df([
            {"taxid": 562, "name": "Escherichia coli", "rank": "S",
             "cumul_reads": 100, "reads": 100, "%": 50.0},
            {"taxid": 1280, "name": "Staphylococcus aureus", "rank": "S",
             "cumul_reads": 0, "reads": 0, "%": 0.0},
        ])
        watchlist = [{"taxid": 562, "name": "Escherichia coli"}]
        out = filter_detected_species(df, watchlist)
        assert [e["taxid"] for e in out] == [562]
        assert out[0]["reads"] == 100

    def test_empty_inputs(self, _no_managers):
        assert filter_detected_species(None, [{"taxid": 1}]) == []
        assert filter_detected_species(_kraken_df([]), [{"taxid": 1}]) == []
        assert filter_detected_species(_kraken_df([{"taxid": 1}]), []) == []

    def test_higher_ranks_excluded(self, _no_managers):
        df = _kraken_df([
            {"taxid": 561, "name": "Escherichia", "rank": "G",
             "cumul_reads": 100, "reads": 100, "%": 50.0},
        ])
        # A row above species rank counts only as the own row of an entry
        # that names it (design of 2026-12-11): a watched genus is listed,
        # a species entry the genus merely contains is not.
        assert filter_detected_species(
            df, [{"taxid": 562, "name": "Escherichia coli"}]) == []
        (own,) = filter_detected_species(
            df, [{"taxid": 561, "name": "Escherichia"}])
        assert (own["name"], own["reads"], own["rank"]) == (
            "Escherichia", 100, "G")


class TestGetAllWatchlistWithDetection:
    def test_detected_and_undetected(self, _no_managers):
        df = _kraken_df([
            {"taxid": 562, "name": "Escherichia coli", "rank": "S",
             "cumul_reads": 100, "reads": 100, "%": 50.0},
        ])
        watchlist = [
            {"taxid": 562, "name": "Escherichia coli"},
            {"taxid": 99999, "name": "Absent species"},
        ]
        out = get_all_watchlist_with_detection(df, watchlist)
        by_taxid = {e["ncbi_taxid"]: e for e in out}
        assert by_taxid[562]["detected"] is True
        assert by_taxid[562]["reads"] == 100
        assert by_taxid[99999]["detected"] is False
        assert by_taxid[99999]["reads"] == 0
        # Detected entries sort first.
        assert out[0]["ncbi_taxid"] == 562


# --------------------------------------------------------------------------- #
# A raw report taxid is an NCBI taxid only on an NCBI database
# --------------------------------------------------------------------------- #

#: A GTDB-numbered row at 1392, an organism unrelated to B. anthracis (GTDB
#: Kraken2 builds number their taxa from 1, so small NCBI taxids collide).
COLLISION_ROW = {"taxid": 1392, "name": "Gtdbus otherus", "rank": "S",
                 "cumul_reads": 40, "reads": 40, "%": 4.0}
GRAFTED_ROW = {"taxid": 4005020, "name": "Bacillus_A anthracis", "rank": "S",
               "cumul_reads": 600, "reads": 600, "%": 60.0}


def _profile_collection(taxids_are_ncbi):
    """A loaded mapping collection with no mappings and this profile;
    None (no database indexed) for ``taxids_are_ncbi=None``."""
    from types import SimpleNamespace
    from nanometa_live.core.taxonomy.database_profile import DatabaseProfile
    if taxids_are_ncbi is None:
        return None
    return SimpleNamespace(
        mappings={}, profile=DatabaseProfile(taxids_are_ncbi=taxids_are_ncbi))


@pytest.fixture
def anthracis_manager(monkeypatch):
    """A loaded manager holding B. anthracis (NCBI 1392) with no database
    taxid, the way an entry looks before its database node is resolved."""
    from nanometa_live.core.watchlist import watchlist_manager
    from tests.organism_trees import build_watchlist_manager
    manager = build_watchlist_manager([
        {"taxid": 1392, "name": "Bacillus anthracis", "threat_level": "high",
         "enabled": True, "alert_threshold": 10}])
    monkeypatch.setattr(watchlist_manager, "_watchlist_manager", manager)
    return manager


def _with_profile(monkeypatch, taxids_are_ncbi):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: _profile_collection(taxids_are_ncbi))


def _anthracis_card(rows, watchlist=()):
    out = get_all_watchlist_with_detection(_kraken_df(rows), list(watchlist))
    [card] = [e for e in out if e["ncbi_taxid"] == 1392]
    return card


class TestARawTaxidIsTrustedOnlyOnAnNcbiDatabase:
    """``get_all_watchlist_with_detection`` matched an entry's NCBI taxid
    against the report's taxid column whatever the database: on a GTDB
    database row 1392 ("Gtdbus otherus") made the B. anthracis card read
    DETECTED with that row's 40 reads, in Dash and on the React page."""

    @pytest.mark.parametrize("profile", [False, None])
    def test_not_detected_on_a_non_ncbi_or_unknown_database(
            self, anthracis_manager, monkeypatch, profile):
        _with_profile(monkeypatch, profile)
        card = _anthracis_card([COLLISION_ROW])
        assert (card["detected"], card["reads"]) == (False, 0)
        assert filter_detected_species(_kraken_df([COLLISION_ROW]), []) == []

    def test_detected_by_taxid_on_an_ncbi_database(
            self, anthracis_manager, monkeypatch):
        _with_profile(monkeypatch, True)
        card = _anthracis_card([COLLISION_ROW])
        assert (card["detected"], card["reads"]) == (True, 40)
        assert [e["taxid"] for e in filter_detected_species(
            _kraken_df([COLLISION_ROW]), [])] == [1392]

    @pytest.mark.parametrize("profile", [True, False, None])
    def test_an_entry_with_its_own_db_taxid_matches_on_every_database(
            self, monkeypatch, profile):
        from nanometa_live.core.watchlist import watchlist_manager
        from tests.organism_trees import build_watchlist_manager
        manager = build_watchlist_manager([
            {"taxid": 1392, "name": "Bacillus anthracis", "enabled": True,
             "threat_level": "high", "db_taxid": 4005020}])
        monkeypatch.setattr(watchlist_manager, "_watchlist_manager", manager)
        _with_profile(monkeypatch, profile)
        card = _anthracis_card([COLLISION_ROW, GRAFTED_ROW])
        assert (card["detected"], card["reads"]) == (True, 600)

    @pytest.mark.parametrize("profile,expected", [
        (False, (False, 0)), (None, (False, 0)), (True, (True, 40))])
    def test_the_legacy_watchlist_loop_follows_the_profile(
            self, monkeypatch, profile, expected):
        """The snapshot-less path a background worker takes: an empty
        manager and the Store's watchlist."""
        empty = MagicMock()
        empty.get_active_entries.return_value = {}
        monkeypatch.setattr(mh, "get_watchlist_manager", lambda: empty)
        _with_profile(monkeypatch, profile)
        card = _anthracis_card([COLLISION_ROW],
                               [{"taxid": 1392, "name": "Bacillus anthracis"}])
        assert (card["detected"], card["reads"]) == expected
        detected = filter_detected_species(
            _kraken_df([COLLISION_ROW]),
            [{"taxid": 1392, "name": "Bacillus anthracis"}])
        assert bool(detected) == expected[0]


@pytest.mark.parametrize("profile,expected", [
    (False, (False, 0)), (True, (True, 40))])
def test_the_organisms_view_follows_the_profile(
        anthracis_manager, monkeypatch, tmp_path, profile, expected):
    """Through ``gather_organisms``, which the Dash tab and the API both
    render: the watched card and the watched banner."""
    import os
    import time
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.viewmodels.organisms import gather_organisms
    kraken = tmp_path / "kraken2"
    kraken.mkdir()
    report = kraken / "barcode01.kraken2.report.txt"
    report.write_text(" 90.00\t360\t360\tU\t0\tunclassified\n"
                      " 10.00\t40\t0\tR\t1\troot\n"
                      " 10.00\t40\t40\tS\t1392\t  Gtdbus otherus\n")
    old = time.time() - 60
    for path in (report, kraken, tmp_path):
        os.utime(path, (old, old))
    _with_profile(monkeypatch, profile)
    clear_all_loader_caches()
    view = gather_organisms(config={"results_output_directory":
                                    str(tmp_path)},
                            sample="barcode01", main_dir=str(tmp_path))
    clear_all_loader_caches()
    [card] = [w for w in view.watched if w.ncbi_taxid == 1392]
    assert (card.detected, card.reads) == expected
    assert (view.watched_banner is not None) == expected[0]
