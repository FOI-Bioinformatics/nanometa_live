#!/usr/bin/env python
"""Rebuild tests/fixtures/watchlist_ncbi_names.json from NCBI Taxonomy.

The fixture holds, for each NCBI taxid named by a shipped watchlist, the
scientific name and rank NCBI gives it, its synonyms and common names, the
species it belongs to when it is below species rank, and the taxid it was
merged into when NCBI has merged it. The example lists are included. It is read by tests/test_shipped_watchlist_names.py.

Run by hand; the test suite never calls it. The request is a public
E-utilities request that carries a generic tool name and no contact data.

    python scripts/refresh_watchlist_ncbi_names.py           # rewrite
    python scripts/refresh_watchlist_ncbi_names.py --check   # compare only
"""

import argparse
import datetime
import json
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WATCHLISTS = ROOT / "nanometa_live" / "core" / "config" / "data" / "watchlists"
FIXTURE = ROOT / "tests" / "fixtures" / "watchlist_ncbi_names.json"
EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
SOURCE = "NCBI Taxonomy, E-utilities efetch (db=taxonomy)"
BATCH = 100


def shipped_taxids():
    """The NCBI taxids of the shipped watchlists, examples included."""
    found = set()
    for path in sorted(WATCHLISTS.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        for entry in data.get("pathogens") or []:
            if entry.get("taxid_ncbi") is not None:
                found.add(int(entry["taxid_ncbi"]))
    return sorted(found)


def fetch_xml(taxids):
    query = urllib.parse.urlencode({
        "db": "taxonomy", "id": ",".join(str(t) for t in taxids),
        "retmode": "xml", "tool": "watchlist_name_check"})
    with urllib.request.urlopen(f"{EFETCH}?{query}", timeout=60) as reply:
        return reply.read()


def parse(xml_bytes, wanted):
    """Table rows keyed by the requested taxid, from one efetch answer."""
    rows = {}
    for taxon in ET.fromstring(xml_bytes).findall("Taxon"):
        new_id = int(taxon.findtext("TaxId"))
        rank = taxon.findtext("Rank")
        row = {"name": taxon.findtext("ScientificName"), "rank": rank}
        if rank != "species":
            for node in taxon.findall("LineageEx/Taxon"):
                if node.findtext("Rank") == "species":
                    row["species"] = node.findtext("ScientificName")
        names = []
        for tag in ("Synonym", "GenbankSynonym", "EquivalentName",
                    "CommonName", "GenbankCommonName"):
            names += [n.text.strip() for n in
                      taxon.findall(f"OtherNames/{tag}") if n.text]
        if names:
            row["synonyms"] = sorted(set(names))
        old_ids = [int(t.text) for t in taxon.findall("AkaTaxIds/TaxId")
                   if t.text and t.text.strip()]
        for requested in wanted:
            if requested == new_id:
                rows[requested] = dict(row)
            elif requested in old_ids:
                rows[requested] = dict(row, merged_into=new_id)
    return rows


def build():
    taxids = shipped_taxids()
    rows = {}
    for start in range(0, len(taxids), BATCH):
        part = taxids[start:start + BATCH]
        rows.update(parse(fetch_xml(part), part))
        time.sleep(0.4)
    missing = [t for t in taxids if t not in rows]
    if missing:
        raise SystemExit(f"NCBI did not answer for: {missing}")
    return {
        "source": SOURCE,
        "retrieved": datetime.date.today().isoformat(),
        "taxa": {str(t): rows[t] for t in sorted(rows)},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="compare with the committed table, write nothing")
    args = parser.parse_args(argv)
    table = build()
    if args.check:
        held = json.loads(FIXTURE.read_text())
        if held["taxa"] == table["taxa"]:
            print("The table matches NCBI.")
            return 0
        for key in sorted(set(held["taxa"]) | set(table["taxa"]), key=int):
            if held["taxa"].get(key) != table["taxa"].get(key):
                print(f"{key}: held {held['taxa'].get(key)} "
                      f"NCBI {table['taxa'].get(key)}")
        return 1
    FIXTURE.write_text(json.dumps(table, indent=1, sort_keys=False) + "\n")
    print(f"Wrote {len(table['taxa'])} taxa to {FIXTURE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
