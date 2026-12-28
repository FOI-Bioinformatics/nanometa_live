"""Entries that share one name, and the identity of an own-row alert
(probe of 2026-12-11).

A report row above species rank raises every switched-on entry that owns it,
each with its own threshold and threat level, and one alert per entry stays.
The notices path and the verdict path name an entry by the same pair.
"""

import pytest

from nanometa_live.core.utils.pathogen_database import (
    check_for_dangerous_pathogens,
)
from tests.test_watched_taxa_above_species import (
    EVERY_PROFILE, _entry, _row, _verdict, scene,  # noqa: F401
)

pytestmark = pytest.mark.unit

ROWS = [_row("G", 561, "Escherichia", 127, 7, 0)]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_each_entry_of_one_name_keeps_its_own_threshold(scene, profile):
    entries = [_entry("Escherichia", 569, "critical", 300),
               _entry("Escherichia", 561, "high", 1)]
    _m, results, _c = scene(entries, {"barcode01": ROWS}, profile)
    result = _verdict(results)
    above = {(a["taxid"], a["threat_level"], a["reads"])
             for a in result.dangerous}
    below = {(a["taxid"], a["threat_level"], a["reads"])
             for a in result.subthreshold}
    assert above == {(561, "high", 127)}
    assert below == {(569, "critical", 127)}


def test_both_above_their_thresholds_raise_two_alerts(scene):
    entries = [_entry("Escherichia", 569, "critical", 50),
               _entry("Escherichia", 561, "high", 1)]
    _m, results, _c = scene(entries, {"barcode01": ROWS}, "none")
    got = sorted((a["taxid"], a["threat_level"])
                 for a in _verdict(results).dangerous)
    assert got == [(561, "high"), (569, "critical")]


def test_the_notices_raise_every_entry_that_owns_the_row():
    watch = [_entry("Escherichia", 569, "critical", 300),
             _entry("Escherichia", 561, "high", 1)]
    rows = [{"taxid": 561, "name": "Escherichia", "reads": 127,
             "abundance": 1.0, "above_species": True}]
    got = sorted((a["taxid"], a["threat_level"])
                 for a in check_for_dangerous_pathogens(rows, watch))
    assert got == [(561, "high")]
    watch[0]["alert_threshold"] = 50
    got = sorted((a["taxid"], a["threat_level"])
                 for a in check_for_dangerous_pathogens(rows, watch))
    assert got == [(561, "high"), (569, "critical")]


def test_a_detection_carries_the_db_taxid_of_its_entry():
    pseudo = 2147483000
    watch = [_entry("Enterovirus", pseudo, "high", 5, db_taxid=5039,
                    names_alt=["Chromobacterium violaceum"])]
    rows = [{"taxid": 12059, "name": "enterovirus", "reads": 1100,
             "abundance": 5.0, "above_species": True},
            {"taxid": 5039, "name": "g__Enterovirus dermatitidis",
             "reads": 800, "abundance": 4.0}]
    got = check_for_dangerous_pathogens(rows, watch)
    assert [(a["name"], a["reads"], a.get("db_taxid")) for a in got] == [
        ("Enterovirus", 1100, 5039)]
