"""The Federal Select Agent list names "Ebolavirus" as one entry (Tier 1)
with no species breakdown, so the ebolaviruses other than Zaire (Sudan,
Bundibugyo, Tai Forest, Reston) need cover at genus level.

NCBI renamed the genus: *Ebolavirus* (taxid 186536) was merged into
*Orthoebolavirus* (3044781). A database built before the rename carries the
old row, a later one the new, and an entry above species rank is reached by
its own name or taxid only, so each name has an entry of its own.
"""

import os
from types import SimpleNamespace

import pytest
import yaml

from nanometa_live.core.utils import pathogen_database as pdb
from tests.test_watched_taxa_above_species import (  # noqa: F401
    EVERY_PROFILE, _row, _verdict, scene,
)

pytestmark = pytest.mark.unit

LIST = os.path.join(os.path.dirname(pdb.__file__), os.pardir, "config", "data",
                    "watchlists", "cdc_bioterrorism.yaml")
SUDAN = _row("S", 186540, "Sudan ebolavirus", 800, 800, 1)


def _cdc_entries():
    """The shipped list's entries as the scene builds them."""
    data = yaml.safe_load(open(LIST))
    return [{"taxid": p["taxid_ncbi"], "name": p["name"],
             "names_alt": p.get("names_alt") or [],
             "threat_level": p["threat_level"], "enabled": True,
             "alert_threshold": p["alert_threshold"]}
            for p in data["pathogens"]]


def _names(result):
    return sorted(d["name"] for d in result.dangerous)


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_sudan_reads_under_the_old_genus_row_raise_the_genus_entry(
        scene, profile):
    rows = [_row("G", 186536, "Ebolavirus", 800, 0, 0), SUDAN]
    _m, results, _c = scene(_cdc_entries(), {"barcode01": rows}, profile)
    result = _verdict(results)
    assert result.descriptor.state == "ACTION_REQUIRED"
    assert _names(result) == ["Ebolavirus"]
    assert [d["reads"] for d in result.dangerous] == [800]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_sudan_reads_under_the_present_genus_row_raise_the_genus_entry(
        scene, profile):
    rows = [_row("G", 3044781, "Orthoebolavirus", 800, 0, 0),
            _row("S", 3052460, "Orthoebolavirus sudanense", 800, 800, 1)]
    _m, results, _c = scene(_cdc_entries(), {"barcode01": rows}, profile)
    result = _verdict(results)
    assert result.descriptor.state == "ACTION_REQUIRED"
    assert _names(result) == ["Orthoebolavirus"]


@pytest.mark.parametrize("profile", EVERY_PROFILE)
def test_zaire_reads_still_raise_the_zaire_entry(scene, profile):
    rows = [_row("G", 3044781, "Orthoebolavirus", 500, 0, 0),
            _row("S", 3052462, "Orthoebolavirus zairense", 500, 500, 1)]
    _m, results, _c = scene(_cdc_entries(), {"barcode01": rows}, profile)
    result = _verdict(results)
    assert "Orthoebolavirus zairense" in _names(result)


def test_the_zaire_entry_does_not_name_the_genus():
    entry = next(p for p in yaml.safe_load(open(LIST))["pathogens"]
                 if p["name"] == "Orthoebolavirus zairense")
    assert "Ebolavirus" not in entry["names_alt"]
