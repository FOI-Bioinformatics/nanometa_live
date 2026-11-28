"""Process-wide "already done" memos must not withhold a change from a tab.

A Dash process serves every open tab. A closure or module value that a
callback reads to decide PreventUpdate / no_update and writes after acting
is one value for all of them: whichever tab acts first consumes it, and
every other tab's invocation for the same change is skipped. The sweep of
2026-11-28 (follow-up C, fix round 2) found these besides the selector
(``tests/test_sample_selector_per_tab.py``):

- ``main_tab._od_results_fp``: the on-demand validation results of a
  second tab stayed empty while the directory was unchanged. It is now a
  cache of the parsed results; each tab compares with its own Store.
- ``progress._last_analyze_error``: the "Analysis error" toast appeared in
  the first tab only. The text toasted now sits in the tab's own Store.
- ``startup._taxid_mapping_db_path``: the taxid-mapping Stores of a second
  tab are never filled (the Watchlist and Preparation tabs' database
  status). Detection is not affected (it reads the process singleton).
  Left as a known limit; pinned below as a strict xfail.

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
        for name in ("_od_results_cache", "_od_results_fp"):
            getattr(main_tab, name, {}).clear()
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
    "tab's taxmap-collection / taxmap-database-info Stores are never filled. "
    "Detection reads the process singleton and is not affected. Left for a "
    "change that gives those Stores a per-tab source (follow-up C, fix "
    "round 2)."))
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
    assert tab_a[1] is not no_update
    assert tab_b[1] is not no_update
