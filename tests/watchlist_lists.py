"""Watchlist files shaped like the ones operators load, for the tests of
the Watchlist page (tests/test_api_watchlist.py, tests/e2e/test_v2_watchlist.py).
"""


def bioshield_list(n: int = 129) -> dict:
    """A list shaped like the Bioshield agents list: 129 entries, each with
    alternative names, a common name, a long action text, an organism type
    and a category, a third with a database taxid and notes."""
    pathogens = []
    for i in range(n):
        entry = {
            "name": f"Fillerus organismus{i:03d} subsp. typicus",
            "names_alt": [f"Fillerus_A organismus{i:03d}",
                          f"F. organismus{i:03d}",
                          f"Fillerus_organismus{i:03d}_subsp._typicus"],
            "taxid_ncbi": 91000 + i,
            "common_name": f"Filler fever {i}",
            "threat_level": ("critical", "high", "moderate", "low")[i % 4],
            "organism_type": ("bacteria", "virus", "fungi")[i % 3],
            "category": "bioagent",
            "alert_threshold": 10,
            "bsl_level": 1 + i % 4,
            "action_required": (
                "STOP and notify the biosafety officer. A Kraken2 assignment "
                "is presumptive identification from sequence similarity, not "
                "a confirmed diagnosis: confirm on the Validation tab before "
                "reporting. " * 2),
        }
        if i % 3 == 0:
            entry["db_taxid"] = 4_000_000 + i
            entry["notes"] = (
                "LIMITED DATABASE COVERAGE: few distinguishing k-mers in this "
                "build, so reads from this organism may be assigned to the "
                "parent node instead and this entry may rarely fire. An ALL "
                "CLEAR for it means not resolvable here, not absent.")
            entry["annotation"] = "toxin producer"
        pathogens.append(entry)
    return {"version": "2.0", "taxonomy_support": ["gtdb", "ncbi"],
            "metadata": {"name": "Bioshield-shaped agents",
                         "description": "129 entries for the payload test"},
            "pathogens": pathogens}
