"""The Taxonomy charts' watched highlight names each node by its own entry.

``classification_tab._watched_taxa`` labels every watched node of the Sankey
and Sunburst "name (threat level)". Entry identity is (NCBI taxid,
db_taxid) (CLAUDE.md, "One alert per watchlist ENTRY"): the Bioshield list
carries *E. coli*, *E. coli_E* and *E. coli_F* with one NCBI taxid 562 and
distinct database nodes, and *B. mallei* subsp. *mallei* beside *B. mallei*
(13373). Resolving the entry by the NCBI taxid alone, first entry wins,
labelled one node with its sibling's name and threat level.
"""

import pandas as pd
import pytest

from nanometa_live.app.tabs import classification_tab
from nanometa_live.core.watchlist import watchlist_manager as wm_module
from tests.organism_trees import build_watchlist_manager

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _no_mapping(monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None)


def _frame(nodes):
    rows = [(0.0, 0, 0, "U", 0, "unclassified"),
            (100.0, 20 * len(nodes), 0, "R", 1, "root")]
    rows += [(20.0, 20, 20, "S", taxid, f"  {name}") for taxid, name in nodes]
    return pd.DataFrame(rows, columns=["%", "cumul_reads", "reads", "rank",
                                       "taxid", "name"])


def _install(monkeypatch, entries):
    monkeypatch.setattr(wm_module, "_watchlist_manager",
                        build_watchlist_manager(entries))


def test_forked_entries_keep_their_own_name_and_level(monkeypatch):
    _install(monkeypatch, [
        {"name": "Escherichia coli", "taxid": 562, "db_taxid": 4000549,
         "threat_level": "low", "enabled": True},
        {"name": "Escherichia coli_E", "taxid": 562, "db_taxid": 4000558,
         "threat_level": "high", "enabled": True},
        {"name": "Burkholderia mallei", "taxid": 13373, "db_taxid": 4003703,
         "threat_level": "high", "enabled": True},
        {"name": "Burkholderia mallei subsp. mallei", "taxid": 13373,
         "db_taxid": 4003795, "threat_level": "critical", "enabled": True},
    ])
    frame = _frame([(4000558, "Escherichia coli_E"),
                    (4000549, "Escherichia coli"),
                    (4003795, "Burkholderia mallei subsp. mallei"),
                    (4003703, "Burkholderia mallei")])
    assert classification_tab._watched_taxa(frame) == {
        4000549: "Escherichia coli (low)",
        4000558: "Escherichia coli_E (high)",
        4003703: "Burkholderia mallei (high)",
        4003795: "Burkholderia mallei subsp. mallei (critical)",
    }


def test_an_ncbi_database_still_resolves_by_taxid(monkeypatch):
    _install(monkeypatch, [{"name": "Francisella tularensis", "taxid": 263,
                            "threat_level": "critical", "enabled": True}])
    frame = _frame([(263, "Francisella tularensis")])
    assert classification_tab._watched_taxa(frame) == {
        263: "Francisella tularensis (critical)"}
