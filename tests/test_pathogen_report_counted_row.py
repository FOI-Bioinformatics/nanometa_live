"""The pathogen report reads the row the watched card counts.

``get_all_watchlist_with_detection`` decides which report row a watched
entry counts (``counted_taxid``). The report opened from that card
(``opened_from="watched"``, by the entry's NCBI taxid as the card carries
it), from that row (``"organism"``) or from an alert with no card reads
that decision rather than a second one. Before, on a GTDB database with
no taxid mapping:

- the watched B. anthracis card (DETECTED, 600 reads) opened "Gtdbus
  otherus, not on any watchlist", the colliding row at its NCBI taxid;
- a sub-threshold grafted detection's card dialog read N/A with no
  samples, and its row's dialog said "not watched";
- an alert opening by 1392 read the colliding row's 40 reads where the
  verdict found nothing.
"""

import pytest

from tests.test_organisms_watched_matches_verdict import (  # noqa: F401
    _config, _verdict_found, more_trees, world,
)

pytestmark = pytest.mark.unit


def _panel(results):
    from nanometa_live.viewmodels.alerts import gather_alert_panel
    from nanometa_live.viewmodels.verdict import gather_verdict
    config = _config(results)
    result = gather_verdict(
        config=config, status={"running": False, "completed": True},
        dir_seen=True, validation_has_results=False,
        available_samples=["barcode01"])
    return gather_alert_panel(result, config, ["barcode01"])


def _report(results, taxid, opened_from, sample="barcode01"):
    from nanometa_live.viewmodels.pathogen_report import gather_pathogen_report
    return gather_pathogen_report(
        config=_config(results), main_dir=str(results), taxid=taxid,
        sample=sample, snapshot_alerts=_panel(results),
        opened_from=opened_from)


def _facts(report):
    return (report.state, report.name, report.reads,
            [(s.name, s.reads) for s in report.samples])


ANTHRACIS_600 = ("pathogen", "Bacillus anthracis", 600, [("barcode01", 600)])
ANTHRACIS_8 = ("pathogen", "Bacillus anthracis", 8, [("barcode01", 8)])


@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_the_watched_card_and_its_row_open_the_entry_it_counts(
        world, more_trees, profile):
    results = world("graft_coll", profile)
    assert _facts(_report(results, 1392, "watched")) == ANTHRACIS_600
    assert _facts(_report(results, 4005020, "organism")) == ANTHRACIS_600
    # The colliding row is its own organism.
    assert _facts(_report(results, 1392, "organism")) == (
        "not_watched", "Gtdbus otherus", 40, [("barcode01", 40)])


@pytest.mark.parametrize("tree", ["graft_sub", "graft_sub_coll"])
@pytest.mark.parametrize("profile", ["gtdb", "none"])
def test_a_sub_threshold_grafted_detection_reads_its_counted_row(
        world, more_trees, profile, tree):
    results = world(tree, profile)
    assert _verdict_found(results) == {"Bacillus anthracis": 8}
    assert _facts(_report(results, 1392, "watched")) == ANTHRACIS_8
    assert _facts(_report(results, 4005020, "organism")) == ANTHRACIS_8
    # From an alert with no card (the verdict is MONITORING): on a database
    # whose taxids are not NCBI's a number no card carries opens nothing
    # (11b fix round 2); the watched card above is the opening.
    assert _report(results, 1392, "alert") is None


@pytest.mark.parametrize("profile,expected", [
    ("gtdb", ("pathogen", "Bacillus anthracis", None, [])),
    ("none", ("pathogen", "Bacillus anthracis", None, [])),
    ("ncbi", ("pathogen", "Bacillus anthracis", 40, [("barcode01", 40)]))])
def test_an_alert_without_a_card_reads_no_stand_in_row(
        world, profile, expected):
    """On the collision tree the verdict finds nothing on a non-NCBI
    database; the report of B. anthracis reads no row there. On an NCBI
    database 1392 is B. anthracis and its row is counted."""
    results = world("collision", profile)
    alert = _report(results, 1392, "alert")
    # No card carries 1392: only on an NCBI database is it the entry's
    # taxid (11b fix round 2).
    assert (_facts(alert) if profile == "ncbi" else alert) == (
        expected if profile == "ncbi" else None)
    assert _facts(_report(results, 1392, "watched")) == expected


def test_a_watched_opening_needs_a_watched_card(world):
    results = world("grafted", "gtdb")
    assert _report(results, 4005020, "watched") is None
    assert _report(results, 999999, "watched") is None


FORKS = [(4000549, "Escherichia coli", 100), (4000553, "Escherichia coli_F", 11)]
FORK_ENTRIES = [
    {"taxid": 562, "db_taxid": db, "name": name, "threat_level": "high",
     "alert_threshold": 10, "enabled": True}
    for name, db in (("Escherichia coli", 4000549),
                     ("Escherichia coli_E", 4000558),
                     ("Escherichia coli_F", 4000553))]


@pytest.mark.parametrize("profile", ["gtdb", "ncbi"])
def test_each_fork_entrys_watched_dialog_is_its_own(world, monkeypatch,
                                                    profile):
    """E. coli, E. coli_E and E. coli_F share NCBI 562. Opened by the NCBI
    taxid, every watched dialog was the first fork's ("Escherichia coli,
    100"), the undetected E. coli_E's included. Each watched card carries
    its entry's key, and the dialog it opens is that entry's."""
    import tests.test_organisms_watched_matches_verdict as W
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from nanometa_live.viewmodels.organisms import gather_organisms
    from tests.organism_trees import build_watchlist_manager
    monkeypatch.setitem(W.__dict__, "TREES", {**W.TREES, "forks": FORKS})
    results = world("forks", profile)
    manager = build_watchlist_manager(FORK_ENTRIES)
    monkeypatch.setattr(wm, "_watchlist_manager", manager)
    view = gather_organisms(config=_config(results), sample="barcode01",
                            main_dir=str(results))
    seen = {}
    for card in view.watched:
        assert card.entry_key in manager._entries
        report = _report(results, card.entry_key, "watched")
        seen[card.name] = (report.name, report.reads)
    assert seen == {
        "Escherichia coli": ("Escherichia coli", 100),
        "Escherichia coli_E": ("Escherichia coli_E", None),
        "Escherichia coli_F": ("Escherichia coli_F", 11)}
