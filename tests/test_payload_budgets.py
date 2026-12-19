"""Wire-payload budgets: the app-config Store carries no watchlist.

Measured in the round-2 audit (2026-08-22): config["watchlist"] was 96-99%
of the app-config Store — 189 kB at 129 validated entries, 721 kB at 500 —
and rode 24 per-tick callbacks as State (4.4-16.9 MB of browser upload per
tick) plus a 17-callback fan-out on every toggle (~3.5 MB per click). The
writers then shipped a slim form; since plan 4d (decision 7) the Store
carries no watchlist block at all, the watchlist service keeping it in the
project's state file.
"""

import json
from unittest.mock import patch

import pytest
import yaml

from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    reset_watchlist_manager,
)

pytestmark = pytest.mark.unit

SLIM_KEYS = {"taxid", "db_taxid", "enabled", "alert_threshold",
             "threat_level", "name"}

FAT_ENTRY = {
    "taxid": 1392, "name": "Bacillus anthracis", "threat_level": "critical",
    "enabled": True, "alert_threshold": 5, "db_taxid": 4005020,
    "notes": "Select agent." * 20,
    "action_required": "Immediately notify the on-call officer. " * 10,
    "names_alt": ["Bacillus_A anthracis", "Anthrax bacillus"],
}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path))
    reset_watchlist_manager()
    yield
    reset_watchlist_manager()


@pytest.fixture
def manager():
    mgr = WatchlistManager()
    mgr._entries.clear()
    mgr._name_index.clear()
    mgr.add_custom_entry(dict(FAT_ENTRY))
    for i in range(128):
        mgr.add_custom_entry({
            "taxid": 91000 + i, "name": f"Fillerus organismus{i}",
            "threat_level": "high", "enabled": True, "alert_threshold": 10,
            "names_alt": [f"Fillerus_A organismus{i}"],
            "notes": "filler notes " * 5,
        })
    mgr._loaded = True
    yield mgr


class TestSlimExport:
    def test_slim_entries_carry_only_the_whitelisted_keys(self, manager):
        exported = manager.export_config(slim=True)
        assert exported["custom"], "custom entries must still be present"
        for entry in exported["custom"]:
            assert set(entry) <= SLIM_KEYS, set(entry) - SLIM_KEYS

    def test_slim_budget_under_200_bytes_per_entry(self, manager):
        exported = manager.export_config(slim=True)
        payload = json.dumps(exported, separators=(",", ":"))
        per_entry = len(payload) / len(exported["custom"])
        assert per_entry < 200, f"{per_entry:.0f} B/entry"

    def test_default_export_is_unchanged_full_form(self, manager):
        exported = manager.export_config()
        anthrax = next(e for e in exported["custom"] if e["taxid"] == 1392)
        assert "action_required" in anthrax and "notes" in anthrax

    def test_slim_roundtrip_preserves_screening(self, manager):
        """load_config on a slim store block screens identically."""
        slim_config = {"watchlist": manager.export_config(slim=True)}
        detected = [{"taxid": 1392, "name": "Bacillus anthracis",
                     "reads": 100, "abundance": 1.0}]
        expected = manager.check_organisms(detected)

        reset_watchlist_manager()
        fresh = WatchlistManager()
        fresh._entries.clear()
        fresh._name_index.clear()
        fresh.load_config(slim_config)
        got = fresh.check_organisms(detected)
        assert [(a["taxid"], a["reads"], a["threat_level"]) for a in got] == \
               [(a["taxid"], a["reads"], a["threat_level"]) for a in expected]


class TestTaxmapStoreSlim:
    """The taxmap-collection Store ships only the fields its consumers
    read (confidence, db_taxid, match_score, db_name, match_method) —
    14 fields incl. alternative_matches and audit timestamps were crossing
    the wire (~111 kB at 129 entries) and re-uploaded per table page turn."""

    STORE_FIELDS = {"ncbi_taxid", "confidence", "db_taxid", "match_score",
                    "db_name", "match_method"}

    def _collection_dict(self):
        return {
            "mappings": [
                {"ncbi_taxid": 1392, "confidence": "exact", "db_taxid": 4005020,
                 "match_score": 1.0, "db_name": "Bacillus_A anthracis",
                 "match_method": "exact_taxid", "canonical_name": "…",
                 "created_at": "2026-01-01", "updated_at": "2026-01-01",
                 "manually_verified": False, "verified_by": None,
                 "verified_at": None, "override_reason": None,
                 "alternative_matches": [{"db_taxid": 1, "score": 0.5}] * 5},
            ],
            "statistics": {"total": 1},
        }

    def test_slim_payload_keeps_only_read_fields(self):
        from nanometa_live.core.taxonomy.taxid_mapping import (
            slim_mapping_store_payload,
        )
        payload = slim_mapping_store_payload(self._collection_dict())
        mapping = payload["mappings"]["1392"]
        assert set(mapping) <= self.STORE_FIELDS, (
            set(mapping) - self.STORE_FIELDS
        )
        assert payload["statistics"] == {"total": 1}

    def test_table_renders_identically_from_slim_data(self, manager):
        from tests.dash_test_utils import get_callback_fn, make_callback_app
        from nanometa_live.app.tabs import watchlist_tab
        from nanometa_live.app.tabs.watchlist_tab import (
            register_watchlist_callbacks,
        )
        from nanometa_live.core.taxonomy.taxid_mapping import (
            slim_mapping_store_payload,
        )
        full = {
            "mappings": {
                str(m["ncbi_taxid"]): m
                for m in self._collection_dict()["mappings"]
            },
            "statistics": {"total": 1},
        }
        slim = slim_mapping_store_payload(self._collection_dict())
        app = make_callback_app(register_watchlist_callbacks)
        fn = get_callback_fn(app, "watchlist-pathogens-table")

        def render(store):
            with patch.object(watchlist_tab, "get_watchlist_manager",
                              return_value=manager), \
                 patch.object(watchlist_tab, "ctx") as mock_ctx:
                mock_ctx.triggered_id = "watchlist-table-refresh"
                return str(fn({"last_update": "x"}, 1, "", None, store, 1, {}))

        assert render(full) == render(slim)


class TestStoreWritersAreSlim:
    def test_no_watchlist_callback_writes_the_app_config(self):
        """Plan 4d, decision 7: the app-config Store carries no watchlist
        block at all (it carried the slim form before), so no watchlist
        callback writes it."""
        from tests.dash_test_utils import make_callback_app
        from nanometa_live.app.tabs.watchlist_tab import (
            register_watchlist_callbacks,
        )
        app = make_callback_app(register_watchlist_callbacks)
        writers = [key for key in app.callback_map
                   if "app-config.data" in key]
        assert writers == []

    def test_a_tabs_copy_carries_no_watchlist(self, manager):
        """What a tab's app-config is given is the service's configuration
        without a watchlist, whatever the live manager holds."""
        from unittest.mock import MagicMock
        from nanometa_live.app.utils.config_follow import held_for_tab
        service = MagicMock()
        service.versions.return_value = ("b-1", "b-1")
        service.backend_status.return_value = {}
        service.effective_config.return_value = {
            "kraken_db": "/db", "watchlist": {"enabled": True}}
        with patch("nanometa_live.core.watchlist.watchlist_manager."
                   "get_watchlist_manager", return_value=manager):
            copy, _held = held_for_tab(service, {"watchlist": {"custom": []}})
        assert copy == {"kraken_db": "/db"}


class TestValidationStoreEntrySlim:
    """Store-bound validation entries ship without empty fields (round 3).

    At the pairs envelope the store carried ~25k dicts x 24 fields; the
    None/empty third of every dict was pure wire cost. Zeros stay: 0.0
    is a measurement."""

    def test_empty_fields_dropped_zeros_kept(self):
        from nanometa_live.app.tabs.validation_tab_helpers import (
            _slim_result_dict,
        )
        slim = _slim_result_dict({
            "sample_id": "bc01", "taxid": 5, "errors": [],
            "reference_accession": None, "species": "",
            "hit_rate": 0.0, "validated_reads": 0,
        })
        assert slim == {"sample_id": "bc01", "taxid": 5,
                        "hit_rate": 0.0, "validated_reads": 0}


class TestValidationStoreHoldsOneCopy:
    """The Validation Store holds each result once (plan 3e Task 8, fix
    round 1): the slim dicts under ``results``, and beside them only the
    view's own fields and the names of nameless results, never a second,
    derived copy of every row. Up to nine callbacks upload the Store per
    change, so a per-row copy was +70% of its bytes at 129 x 24."""

    #: What the view may add to the results: texts, summaries, the batch
    #: choice (at most 100 batches), the read groups and the names map.
    OVERHEAD_BYTES = 16_384

    def test_the_view_adds_a_bounded_amount(self, tmp_path):
        from scripts.perf.fixtures import FixtureSpec, build_fixture
        from nanometa_live.app.tabs.validation_tab_helpers import build_validation_store
        from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
        clear_all_loader_caches()
        root = build_fixture(FixtureSpec(n_samples=24, validation_pairs=24 * 10,
                                         validation_batches=2), tmp_path)
        store = build_validation_store(
            {"blast_validation": True, "results_output_directory": str(root),
             "validation_method": "both"}, None, None, None)
        clear_all_loader_caches()
        assert len(store["results"]) >= 240
        total = len(json.dumps(store))
        results = len(json.dumps(store["results"]))
        assert total <= results + self.OVERHEAD_BYTES, (total, results)


class TestConsensusStoreHoldsOneCopy:
    """The consensus Store holds each row of the consensus view once (plan 3f
    Task 8): the rows under ``results``, and beside them only the view's own
    fields (the states, the sentences, the banner lines, the sample
    sections) and the results folder. The selector, the statistics and the
    download each read the Store."""

    #: What the view may add to its rows: texts, the banner lines and one
    #: sample section per sample.
    OVERHEAD_BYTES = 8_192

    def test_the_view_adds_a_bounded_amount(self, tmp_path, monkeypatch):
        from nanometa_live.app.tabs.consensus_helpers import consensus_store
        from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
        from nanometa_live.core.watchlist import watchlist_manager as wm
        from nanometa_live.viewmodels.validation_consensus import gather_consensus
        from tests.organism_trees import build_watchlist_manager
        from tests.validation_trees import _consensus, config_for, write_consensus_cases
        monkeypatch.setattr("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
                            lambda: None)
        monkeypatch.setattr(wm, "_watchlist_manager", build_watchlist_manager([]))
        results = tmp_path / "results"
        write_consensus_cases(results)
        cdir = results / "validation" / "consensus"
        for sample in range(1, 25):
            for taxid in range(9000, 9010):
                _consensus(cdir, f"barcode{sample:02d}", taxid, f"Species {taxid}",
                           start=100, end=1600, n_count=sample, fasta=False)
        clear_all_loader_caches()
        view = gather_consensus(config=config_for(results), backend_status=None,
                                sample=None, main_dir=str(results))
        store = consensus_store(view, str(results), None)
        clear_all_loader_caches()
        assert len(store["results"]) >= 240
        total = len(json.dumps(store))
        rows = len(json.dumps(store["results"]))
        assert total <= rows + self.OVERHEAD_BYTES, (total, rows)
