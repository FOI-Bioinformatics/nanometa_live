"""Enable/Disable All changes the whole batch under one lock, in memory.

`toggle_entry` used to fsync the toggle-state YAML on every call, so
"Enable All" on a 500-entry watchlist was 500 locks and writes on the click
thread (round-2 audit, 2026-08-22). Since plan 4d the manager writes
nothing: the watchlist service records Enable All and Disable All with one
write of the state file (``WatchlistService.set_all_enabled``, pinned in
``tests/test_watchlist_service.py``). These tests keep the batch method's
in-memory behaviour.
"""

from unittest.mock import patch

import pytest

from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    reset_watchlist_manager,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path))
    reset_watchlist_manager()
    yield
    reset_watchlist_manager()
    assert not list(tmp_path.glob("watchlist_*")), "the manager wrote a file"


@pytest.fixture
def manager():
    mgr = WatchlistManager()
    mgr._entries.clear()
    mgr._name_index.clear()
    for i in range(50):
        mgr.add_custom_entry({
            "taxid": 91000 + i, "name": f"Fillerus organismus{i}",
            "threat_level": "high", "enabled": True, "alert_threshold": 10,
        })
    yield mgr


class TestSetEntriesEnabled:
    def test_the_whole_batch_changes(self, manager):
        changed = manager.set_entries_enabled(
            [91000 + i for i in range(50)], False)
        assert changed == 50
        assert all(not manager._entries[91000 + i].enabled for i in range(50))

    def test_unknown_taxids_are_skipped_not_fatal(self, manager):
        changed = manager.set_entries_enabled([91000, 999999], False)
        assert changed == 1
        assert manager._entries[91000].enabled is False

    def test_empty_batch_changes_nothing(self, manager):
        assert manager.set_entries_enabled([], True) == 0


class TestCallersUseTheBatchMethod:
    def test_toggle_all_pathogens_disables_every_entry(self, manager):
        from tests.dash_test_utils import get_callback_fn, make_callback_app
        from nanometa_live.app.tabs import watchlist_tab
        from nanometa_live.app.tabs.watchlist_tab import (
            register_watchlist_callbacks,
        )
        from nanometa_live.core.watchlist.service import WatchlistService
        from tests.organism_trees import service_for
        app = make_callback_app(register_watchlist_callbacks)
        fn = get_callback_fn(
            app, "watchlist-tab-state", input_contains="watchlist-enable-all-btn")
        # Dash's Disable All is one operation of the watchlist service (one
        # write of the state file; this read-only one writes none).
        service = service_for(manager)

        with patch.object(watchlist_tab, "get_watchlist_manager",
                          return_value=manager), \
             patch.object(watchlist_tab, "get_watchlist_service",
                          return_value=service), \
             patch.object(watchlist_tab, "ctx") as mock_ctx, \
             patch.object(WatchlistService, "set_all_enabled", autospec=True,
                          side_effect=WatchlistService.set_all_enabled) as batch:
            mock_ctx.triggered_id = "watchlist-disable-all-btn"
            fn(None, 1, 0)
        assert batch.call_count == 1
        assert all(not e.enabled for e in manager._entries.values())

    def test_toggle_category_changes_memory_only(self, manager):
        """toggle_category had the same per-entry pattern; it writes nothing."""
        manager.toggle_category("bioterrorism", True)
