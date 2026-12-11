"""Process-wide "already done" memos must not withhold a change from a tab.

A Dash process serves every open tab. A closure or module value that a
callback reads to decide PreventUpdate / no_update and writes after acting
is one value for all of them: whichever tab acts first consumes it, and
every other tab's invocation for the same change is skipped. The sweep of
2026-11-28 (follow-up C, fix round 2) found these besides the selector
(``tests/test_sample_selector_per_tab.py``):

- ``progress._last_analyze_error``: the "Analysis error" toast appeared in
  the first tab only. The text toasted now sits in the tab's own Store.
- ``live_mappings._loaded_mappings_key``: the taxid-mapping Stores of a second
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
    "live_mappings._loaded_mappings_key is one value for the process: a second "
    "tab's taxmap-collection / taxmap-database-info / taxmap-rescan-complete "
    "Stores are filled only when the mapping file changes. Affected in that "
    "tab: the Kraken2 fields of the watchlist edit modal (State "
    "taxmap-collection) and the Preparation tab's database cards "
    "(taxmap-database-info, taxmap-rescan-complete). Not affected: detection "
    "(the process singleton) and the Watchlist pathogens table, which falls "
    "back to that singleton when the Store is empty (watchlist_tab.py). Left "
    "for a change that gives those Stores a per-tab source (follow-up C, fix "
    "rounds 2 and 3)."))
def test_a_second_tab_gets_the_taxid_mapping_stores(tmp_path, monkeypatch):
    from nanometa_live.app.callbacks import startup
    from nanometa_live.core.taxonomy import live_mappings, taxid_mapping

    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k" * 64)
    taxid_mapping.TaxidMappingCollection(database_path=str(db)).save(
        str(taxid_mapping.get_mapping_cache_path(str(db))))
    previous = taxid_mapping.get_mapping_collection()
    live_mappings.forget_loaded_mappings()
    app = make_callback_app(lambda a: startup.register_startup(a, MagicMock()))
    fn = get_callback_fn(app, "taxmap-collection")
    try:
        tab_a = fn(1, {"kraken_db": str(db)})
        tab_b = fn(1, {"kraken_db": str(db)})
    finally:
        live_mappings.forget_loaded_mappings()
        taxid_mapping.set_mapping_collection(previous)
    # (taxmap-collection, taxmap-database-info, taxmap-rescan-complete):
    # the callback no longer writes app-config (plan 4b, Task 6).
    assert tab_a[0] is not no_update
    assert tab_b[0] is not no_update
