"""The rig of the Watchlist browser tests (plan 4d Task 12).

``FakeTaxonomy`` stands in for the NCBI and GTDB clients in the server's
own process: ``install`` replaces ``get_ncbi_client`` and
``get_gtdb_client`` of ``core/taxonomy/taxonomy_api.py``, which the
manager's ``validate_entry_via_api`` (Verify) and ``lookup_species`` (the
lookup) look up when they are called, so no request leaves the machine.
With ``hold=True`` the first call waits until ``release`` is set and sets
``asked`` when it starts, so a test can act while a verification is
running without timing it.

``watchlist_config`` builds the configuration of a server whose watchlist
is seeded from a list in the project's ``watchlists`` folder, switched on
by the configuration's ``watchlist`` block, as a first start of a project
seeds its state file.
"""

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

#: What the fake clients answer for a scientific name.
FAKE_RANK = "species"
FAKE_GTDB_LINK = "https://gtdb.ecogenomic.org/searches?s=al&q="


class FakeTaxonomy:
    """NCBI and GTDB clients that answer from the name they are given."""

    def __init__(self, *, hold: bool = False):
        self.hold = hold
        self.asked = threading.Event()
        self.release = threading.Event()
        self.calls: List[str] = []
        self._lock = threading.Lock()

    def install(self, monkeypatch) -> "FakeTaxonomy":
        from nanometa_live.core.taxonomy import taxonomy_api
        monkeypatch.setattr(taxonomy_api, "get_ncbi_client",
                            lambda offline_mode=None, **_kw: _Ncbi(self))
        monkeypatch.setattr(taxonomy_api, "get_gtdb_client",
                            lambda offline_mode=None, **_kw: _Gtdb(self))
        return self

    def called(self, what: str) -> None:
        with self._lock:
            self.calls.append(what)
        if self.hold:
            self.asked.set()
            if not self.release.wait(120):
                raise TimeoutError("the held taxonomy client was never released")


class _Ncbi:
    def __init__(self, fake: FakeTaxonomy):
        self._fake = fake

    def get_by_taxid(self, taxid: int):
        from nanometa_live.core.taxonomy.taxonomy_api import NCBIResult
        self._fake.called(f"ncbi taxid {taxid}")
        return NCBIResult(taxid=int(taxid), sciname=f"Verified taxon {taxid}",
                          commonname="", rank=FAKE_RANK,
                          lineage=["cellular organisms", "Bacteria"])

    def search_by_name(self, name: str):
        from nanometa_live.core.taxonomy.taxonomy_api import NCBIResult
        self._fake.called(f"ncbi name {name}")
        return NCBIResult(taxid=990_001, sciname=name, commonname="",
                          rank=FAKE_RANK, lineage=["cellular organisms", "Bacteria"])


class _Gtdb:
    def __init__(self, fake: FakeTaxonomy):
        self._fake = fake

    def search_by_name(self, name: str):
        from nanometa_live.core.taxonomy.taxonomy_api import GTDBResult
        self._fake.called(f"gtdb name {name}")
        return GTDBResult(gtdb_taxonomy=f"d__Bacteria;s__{name}", species=name,
                          gtdb_link=FAKE_GTDB_LINK + name.replace(" ", "+"))


def write_list(path: Path, data: Dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def small_list(name: str, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """A v2.0 watchlist file's content: ``name`` and ``entries``."""
    return {"version": "2.0",
            "metadata": {"name": name, "description": "Written by the e2e rig"},
            "pathogens": entries}


def watchlist_config(root: Path, results: Path, list_id: str,
                     data: Dict[str, Any],
                     extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A configuration of a server reading ``results`` whose project holds
    ``<project>/watchlists/<list_id>.yaml`` (``data``), switched on."""
    project = root / "project"
    write_list(project / "watchlists" / f"{list_id}.yaml", data)
    config = {"main_dir": str(results), "data_dir": str(root / "data"),
              "project_dir": str(project),
              "watchlist": {"enabled": True, "builtin": [list_id]}}
    config.update(extra or {})
    return config
