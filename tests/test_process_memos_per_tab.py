"""Process-wide "already done" memos must not withhold a change from a tab.

A Dash process serves every open tab. A closure or module value that a
callback reads to decide PreventUpdate / no_update and writes after acting
is one value for all of them: whichever tab acts first consumes it, and
every other tab's invocation for the same change is skipped. The sweep of
2026-11-28 (follow-up C, fix round 2) found these besides the selector
(``tests/test_sample_selector_per_tab.py``):

- ``main_tab._od_results_fp``: the on-demand validation results of a
  second tab stayed empty while the directory was unchanged. It is now a
  cache of the parsed results (``app/utils/on_demand_results.py``, cleared
  by both reset paths); each tab compares with its own Store.
- ``progress._last_analyze_error``: the "Analysis error" toast appeared in
  the first tab only. The text toasted now sits in the tab's own Store.
- ``startup._taxid_mapping_db_path``: the taxid-mapping Stores of a second
  tab are never filled (the watchlist edit modal's Kraken2 fields and the
  Preparation tab's database cards). Detection and the Watchlist pathogens
  table are not affected (they read the process singleton). Left as a known
  limit; pinned below as a strict xfail.

Each test calls the callback the way a second, fresh tab does and fails by
its own assertion on the commit before the fix.
"""

import inspect
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.callback


def _call(fn, *args):
    try:
        return fn(*args)
    except PreventUpdate:
        return None


# --------------------------------------------------------------------------- #
# On-demand validation results
# --------------------------------------------------------------------------- #

class TestOnDemandResultsReachEveryTab:
    @pytest.fixture
    def reload_fn(self):
        from nanometa_live.app.tabs import main_tab
        from nanometa_live.app.utils import on_demand_results
        on_demand_results.clear_on_demand_results_cache()
        app = make_callback_app(main_tab.register_main_callbacks)
        return get_callback_fn(app, "on-demand-validation-results")

    @pytest.fixture
    def config(self, tmp_path):
        od = tmp_path / "on_demand_validation"
        od.mkdir()
        (od / "666_validation.json").write_text('{"taxid": 666}')
        return {"results_dir_override": str(tmp_path)}

    def test_a_second_tab_gets_the_results(self, reload_fn, config):
        tab_a = _call(reload_fn, 1, config, None)
        assert tab_a is not None and "666" in tab_a[0]
        tab_b = _call(reload_fn, 1, config, None)
        assert tab_b is not None, (
            "the second tab's on-demand results stayed empty because the "
            "first tab had read the directory")
        assert "666" in tab_b[0]

    def test_a_tab_that_holds_them_is_not_rewritten(self, reload_fn, config):
        first = _call(reload_fn, 1, config, None)
        assert _call(reload_fn, 2, config, first[0]) is None

    def test_an_in_place_rewrite_within_one_mtime_is_read(self, reload_fn,
                                                          config, tmp_path):
        # A filesystem with a coarse mtime (HFS+, exFAT on a USB disk) can
        # give a rewritten result file the mtime it had; its size differs.
        path = tmp_path / "on_demand_validation" / "666_validation.json"
        before = path.stat()
        first = _call(reload_fn, 1, config, None)
        path.write_text('{"taxid": 666, "validation_status": "confirmed"}')
        import os
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        second = _call(reload_fn, 2, config, first[0])
        assert second is not None, (
            "a result rewritten within one mtime tick was served from the cache")
        assert second[0]["666"].get("validation_status") == "confirmed"

    def test_a_nan_does_not_rewrite_the_store_on_every_tick(self, reload_fn,
                                                           tmp_path):
        import json
        from plotly.io.json import to_json_plotly
        od = tmp_path / "on_demand_validation"
        od.mkdir()
        (od / "666_validation.json").write_text(
            '{"taxid": 666, "validation_rate": NaN}')
        config = {"results_dir_override": str(tmp_path)}
        first = _call(reload_fn, 1, config, None)
        assert first is not None
        # What the tab's Store holds after Dash's serialisation (NaN -> null).
        held = json.loads(to_json_plotly(first[0]))
        assert _call(reload_fn, 2, config, held) is None, (
            "a NaN in a result made the tab's Store unequal on every tick")

    def test_both_reset_paths_drop_the_parsed_results(self, reload_fn, config):
        import json
        from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
        from scripts.perf import instrument

        real_load = json.load
        for reset in (clear_all_loader_caches, instrument.reset_caches):
            _call(reload_fn, 1, config, None)
            reset()
            calls = {"n": 0}

            def counting(fh, **kw):
                calls["n"] += 1
                return real_load(fh, **kw)

            with patch("json.load", counting):
                _call(reload_fn, 2, config, None)
            assert calls["n"] == 1, (
                f"{reset.__name__} left the parsed on-demand results cached")


# --------------------------------------------------------------------------- #
# The analysis error toast
# --------------------------------------------------------------------------- #

ERROR_STATUS = {"pipeline_status": "error", "errors": ["Process KRAKEN2 failed"]}


class TestTheErrorToastReachesEveryTab:
    @pytest.fixture
    def toast_fn(self):
        from nanometa_live.app.callbacks.progress import register_progress
        app = make_callback_app(lambda a: register_progress(a, MagicMock()))
        return get_callback_fn(app, "toast-message",
                               input_contains="backend-status")

    @staticmethod
    def _toast(result):
        return result[0] if isinstance(result, tuple) else result

    def test_a_second_tab_shows_the_toast(self, toast_fn):
        with patch("nanometa_live.core.utils.classification_loaders."
                   "describe_kraken_scan_locations",
                   return_value={"kraken_dir": "/x", "exists": True,
                                 "patterns": []}):
            tab_a = self._toast(toast_fn(ERROR_STATUS, {}))
            tab_b = self._toast(toast_fn(ERROR_STATUS, {}))
        assert tab_a is not no_update and "KRAKEN2" in tab_a["message"]
        assert tab_b is not no_update, (
            "the second tab never showed the analysis error")

    def test_a_tab_toasts_one_error_once(self, toast_fn):
        if "toasted" not in inspect.signature(toast_fn).parameters:
            pytest.skip("per-tab toast memory not present")
        with patch("nanometa_live.core.utils.classification_loaders."
                   "describe_kraken_scan_locations",
                   return_value={"kraken_dir": "/x", "exists": True,
                                 "patterns": []}):
            toast, toasted = toast_fn(ERROR_STATUS, {}, None)
            again, _ = toast_fn(ERROR_STATUS, {}, toasted)
            # A run without the error clears the tab's memory, so the same
            # error in a later run is shown again.
            _none, cleared = toast_fn({"pipeline_status": "running"}, {}, toasted)
            later, _ = toast_fn(ERROR_STATUS, {}, cleared)
        assert toast is not no_update
        assert again is no_update
        assert cleared is None
        assert later is not no_update


# --------------------------------------------------------------------------- #
# The taxid-mapping Stores (known limit)
# --------------------------------------------------------------------------- #

@pytest.mark.xfail(strict=True, reason=(
    "startup._taxid_mapping_db_path is one value for the process: a second "
    "tab's taxmap-collection / taxmap-database-info / taxmap-rescan-complete "
    "Stores are never filled. Affected in that tab: the Kraken2 fields of the "
    "watchlist edit modal (State taxmap-collection) and the Preparation tab's "
    "database cards (taxmap-database-info, taxmap-rescan-complete). Not "
    "affected: detection (the process singleton) and the Watchlist pathogens "
    "table, which falls back to that singleton when the Store is empty "
    "(watchlist_tab.py). Left for a change that gives those Stores a per-tab "
    "source (follow-up C, fix rounds 2 and 3)."))
def test_a_second_tab_gets_the_taxid_mapping_stores(tmp_path):
    from nanometa_live.app.callbacks import startup
    from nanometa_live.core.taxonomy import taxid_mapping

    startup._taxid_mapping_db_path = None
    app = make_callback_app(lambda a: startup.register_startup(a, MagicMock()))
    fn = get_callback_fn(app, "taxmap-collection")
    db = tmp_path / "db"
    db.mkdir()
    cache = tmp_path / "mappings.json"
    cache.write_text("{}")
    collection = MagicMock(total_entries=1, mapped_exact=1, mapped_fuzzy=0,
                           database_hash="", database_path=str(db))
    collection.updated_at.isoformat.return_value = "2026-11-28T10:00:00"
    with patch.object(taxid_mapping, "get_mapping_cache_path", return_value=cache), \
         patch.object(taxid_mapping.TaxidMappingCollection, "load",
                      return_value=collection), \
         patch.object(taxid_mapping, "get_database_hash", return_value=""), \
         patch.object(taxid_mapping, "set_mapping_collection"), \
         patch.object(taxid_mapping, "slim_mapping_store_payload",
                      return_value={"entries": 1}), \
         patch("nanometa_live.app.utils.db_info.build_db_info",
               return_value={"path": str(db)}):
        try:
            tab_a = fn(1, {"kraken_db": str(db)})
            tab_b = fn(1, {"kraken_db": str(db)})
        finally:
            startup._taxid_mapping_db_path = None
    # (taxmap-collection, taxmap-database-info, taxmap-rescan-complete):
    # the callback no longer writes app-config (plan 4b, Task 6).
    assert tab_a[0] is not no_update
    assert tab_b[0] is not no_update
