"""A watched subspecies is counted at its own report row.

Owner question 2 of plan 4g, answered 2026-12-19. One alert per entry keeps
the row with the most reads, and a species row contains its subspecies, so
with *F. tularensis* subsp. *holarctica* watched the alert named the
subspecies and counted the species: 1,200 reads where its Organisms card
read 700. The clinical distinction is the point of watching a subspecies --
holarctica is Type B, the LVS lineage, and tularensis Type A, markedly more
virulent -- and an acknowledgement records the alert's number.

The entry's own row now wins whatever the reads, and the alert states the
row it was counted within, so the species' larger count is not lost. The
alarm decision is unchanged: any matched row above the entry's threshold
still raises it, and where the own row is below the threshold the alert is
still the species' row, which the same clause then names.
"""

import pytest

from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager, reset_watchlist_manager)

pytestmark = pytest.mark.unit

SPECIES = "Francisella tularensis"
SUBSPECIES = "Francisella tularensis subsp. holarctica"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path))
    reset_watchlist_manager()
    yield
    reset_watchlist_manager()


def _manager(*entries):
    manager = WatchlistManager()
    manager._entries.clear()
    manager._name_index.clear()
    for entry in entries:
        manager.add_custom_entry({"threat_level": "high", "enabled": True,
                                  "alert_threshold": 10, **entry})
    return manager


def _rows(species_reads, subspecies_reads):
    return [{"taxid": 263, "name": SPECIES, "reads": species_reads,
             "abundance": 1.0, "rank": "S"},
            {"taxid": 119857, "name": SUBSPECIES, "reads": subspecies_reads,
             "abundance": 0.5, "rank": "S1"}]


def test_the_alert_counts_the_subspecies_row(_isolate):
    manager = _manager({"taxid": 119857, "name": SUBSPECIES})
    above, _below = manager.check_organisms_split(_rows(1200, 700))
    [alert] = above
    assert (alert["name"], alert["reads"]) == (SUBSPECIES, 700)
    assert alert["detected_name"] == SUBSPECIES
    assert alert["detected_taxid"] == 119857


def test_the_alert_states_the_row_it_was_counted_within(_isolate):
    manager = _manager({"taxid": 119857, "name": SUBSPECIES})
    [alert], _below = manager.check_organisms_split(_rows(1200, 700))
    assert (alert["within_name"], alert["within_reads"]) == (SPECIES, 1200)


def test_a_watched_species_still_counts_its_own_row(_isolate):
    manager = _manager({"taxid": 263, "name": SPECIES})
    [alert], _below = manager.check_organisms_split(_rows(1200, 700))
    assert (alert["name"], alert["reads"]) == (SPECIES, 1200)
    assert not alert.get("within_name")


def test_both_watched_each_count_their_own_row(_isolate):
    manager = _manager({"taxid": 263, "name": SPECIES},
                       {"taxid": 119857, "name": SUBSPECIES})
    above, _below = manager.check_organisms_split(_rows(1200, 700))
    assert {a["name"]: a["reads"] for a in above} == {SPECIES: 1200,
                                                     SUBSPECIES: 700}


def test_equal_reads_are_still_counted_at_the_own_row(_isolate):
    """Every read of the species is the subspecies': the entry is counted at
    its own row, so the attribution key is that row, and there is no larger
    count to state."""
    manager = _manager({"taxid": 119857, "name": SUBSPECIES})
    [alert], _below = manager.check_organisms_split(_rows(700, 700))
    assert (alert["reads"], alert["detected_taxid"]) == (700, 119857)
    assert not alert.get("within_name")


def test_an_own_row_below_the_threshold_still_alarms_at_the_species_row(
        _isolate):
    """The alarm decision is not changed by this answer: 5 reads of the
    subspecies are not a reason to say nothing while 1,200 reads sit on the
    species. The alert then names the row it counted."""
    manager = _manager({"taxid": 119857, "name": SUBSPECIES})
    above, below = manager.check_organisms_split(_rows(1200, 5))
    [alert] = above
    assert (alert["name"], alert["reads"]) == (SUBSPECIES, 1200)
    assert alert["detected_name"] == SPECIES
    # Nothing contains the row that was counted, so there is no second
    # count to state; ``detected_name`` says which row it was.
    assert not alert.get("within_name")
    # The entry is listed under both headings here as it was before this
    # answer: its own row is a sub-threshold hit of the same entry.
    assert [(a["detected_name"], a["reads"]) for a in below] == [(SUBSPECIES, 5)]
