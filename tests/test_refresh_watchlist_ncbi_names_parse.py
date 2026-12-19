"""The table builder reads NCBI's merged numbers, species and lineage.

The XML below follows the shape of an efetch answer for db=taxonomy: a
merged number is listed as ``<AkaTaxIds><TaxId>old</TaxId></AkaTaxIds>`` of
the taxon that took it over. The suite makes no request.
"""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = (Path(__file__).resolve().parent.parent / "scripts"
          / "refresh_watchlist_ncbi_names.py")
spec = importlib.util.spec_from_file_location("refresh_names", SCRIPT)
refresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh)

XML = b"""<?xml version="1.0" ?>
<TaxaSet>
<Taxon><TaxId>746128</TaxId><ScientificName>Aspergillus fumigatus</ScientificName>
 <Rank>species</Rank>
 <AkaTaxIds><TaxId>5085</TaxId><TaxId>99999</TaxId></AkaTaxIds>
 <LineageEx><Taxon><TaxId>5052</TaxId><ScientificName>Aspergillus</ScientificName><Rank>genus</Rank></Taxon></LineageEx>
</Taxon>
<Taxon><TaxId>1392</TaxId><ScientificName>Bacillus anthracis</ScientificName>
 <Rank>species</Rank></Taxon>
<Taxon><TaxId>1491</TaxId><ScientificName>Clostridium botulinum A str. X</ScientificName>
 <Rank>strain</Rank>
 <LineageEx>
  <Taxon><TaxId>1</TaxId><ScientificName>Clostridium</ScientificName><Rank>genus</Rank></Taxon>
  <Taxon><TaxId>2</TaxId><ScientificName>Clostridium botulinum</ScientificName><Rank>species</Rank></Taxon>
 </LineageEx></Taxon>
</TaxaSet>"""


def test_a_merged_number_is_recorded_with_the_taxon_that_took_it():
    rows = refresh.parse(XML, [5085, 99999])
    assert rows[5085] == {"name": "Aspergillus fumigatus", "rank": "species",
                          "merged_into": 746128}
    assert rows[99999]["merged_into"] == 746128


def test_a_species_and_a_taxon_below_species():
    rows = refresh.parse(XML, [1392, 1491, 746128])
    assert rows[1392] == {"name": "Bacillus anthracis", "rank": "species"}
    assert rows[746128] == {"name": "Aspergillus fumigatus",
                            "rank": "species"}
    assert rows[1491]["species"] == "Clostridium botulinum"
    assert "merged_into" not in rows[1491]


def test_a_number_nobody_answered_for_is_absent():
    assert 7 not in refresh.parse(XML, [7])
