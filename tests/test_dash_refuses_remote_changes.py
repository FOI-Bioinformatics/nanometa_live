"""Every Dash action that changes something refuses a page from another
machine (Correction C14 of plan 4b, extended by the owner's answer of
2026-12-03).

C14 covered Start, Stop, the collision decisions and the Configuration
tab's service operations (``test_configuration_dual_rendering.py::
test_dash_controls_refuse_a_page_from_another_machine``). The owner's answer
extends the same refusal (title ``REMOTE_REFUSAL_TITLE``, sentence
``LOOPBACK_SENTENCE``, level warning, nothing changed) to the Kraken2
database download, the bundle import, on-demand validation, Export Results
and watchlist edits.

A ``background=True`` callback runs in a worker process without a Flask
request, where ``request_from_another_machine()`` answers False, so the
refusal sits in the main-process callback the click reaches first (a gate
that writes the worker's request Store only for a page on this machine) and
in every main-process finalize that applies a side effect.
"""

import ast
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_configuration_dual_rendering import (  # noqa: F401  (fixture)
    LAN_PEER, _config, _kraken_db, _label_text, _request_from, hold)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "nanometa_live" / "app"
LOOPBACK = "127.0.0.1"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _sentence():
    from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE
    return LOOPBACK_SENTENCE


def _texts(result):
    """Every text an answer shows: toast messages and component text."""
    items = result if isinstance(result, (list, tuple)) else [result]
    out = []
    for item in items:
        if isinstance(item, dict) and "message" in item:
            out.append(str(item["message"]))
        elif isinstance(item, str):
            out.append(item)
        elif item is not None and item is not no_update and not isinstance(item, dict):
            out.append(_label_text(item))
    return out


def _assert_refused(name, result):
    sentence = _sentence()
    texts = _texts(result)
    assert any(sentence in t for t in texts), (name, texts)
    items = result if isinstance(result, (list, tuple)) else [result]
    toasts = [i for i in items if isinstance(i, dict) and "message" in i]
    assert all(t["message"] == sentence for t in toasts), (name, toasts)
    for toast in toasts:
        assert toast.get("title") == "Change refused", (name, toast)
        assert (toast.get("color") or toast.get("type")) == "warning", (name, toast)


def _assert_not_refused(name, call):
    try:
        result = call()
    except PreventUpdate:
        return None
    assert not any(_sentence() in t for t in _texts(result)), name
    return result


class _ctx:
    """The triggering id (and value) for a callback called directly, patched
    on ``dash.ctx`` and on the module-local ``ctx`` the tab imported."""

    def __init__(self, module, triggered_id, value=1):
        self.module, self.triggered_id, self.value = module, triggered_id, value
        self._patches = []

    def __enter__(self):
        import dash
        fake = MagicMock(triggered_id=self.triggered_id,
                         triggered=[{"prop_id": "x.n_clicks", "value": self.value}])
        self._patches = [patch.object(dash, "ctx", fake),
                         patch.object(self.module, "ctx", fake)]
        for p in self._patches:
            p.start()
        return fake

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


def _prep_app():
    from nanometa_live.app.tabs.preparation_tab import register_preparation_callbacks
    return make_callback_app(register_preparation_callbacks)


def _inputs_of(app, output, input_contains):
    for key, spec in app.callback_map.items():
        if output in key and any(input_contains in str(i.get("id"))
                                 for i in spec["inputs"]):
            return [f'{i["id"]}.{i["property"]}' for i in spec["inputs"]]
    raise AssertionError(f"no callback for {output} from {input_contains}")


# --------------------------------------------------------------------------- #
# 1. The Kraken2 database download
# --------------------------------------------------------------------------- #

def test_the_kraken2_download_refuses_a_page_from_another_machine(tmp_path, hold):
    service = hold(_config(tmp_path))
    app = _prep_app()
    # The worker starts only from the request Store the gate writes.
    assert _inputs_of(app, "kraken-download-result.data", "kraken-download-request") == [
        "kraken-download-request.data"]
    gate = get_callback_fn(app, "kraken-download-request.data",
                           input_contains="download-kraken-db-btn")
    finalize = get_callback_fn(app, "app-config", input_contains="kraken-download-result")
    new_db = _kraken_db(tmp_path / "downloaded" / "k2")
    before = (service.config(), service.version)

    with _request_from(LAN_PEER):
        status, request, disabled = gate(1)
    _assert_refused("download", (status, request))
    assert request is no_update and disabled is no_update
    with _request_from(LAN_PEER):
        out = finalize({"path": new_db, "message": "Downloaded"}, service.config())
    _assert_refused("download finalize", out)
    assert out[1] is no_update and out[2] is no_update
    assert (service.config(), service.version) == before

    with _request_from(LOOPBACK):
        status, request, disabled = gate(1)
    assert request == 1 and status is no_update and disabled is True
    with _request_from(LOOPBACK):
        _assert_not_refused("download finalize", lambda: finalize(
            {"path": new_db, "message": "Downloaded"}, service.config()))
    assert service.config()["kraken_db"] == new_db


# --------------------------------------------------------------------------- #
# 2. The bundle import
# --------------------------------------------------------------------------- #

def test_the_bundle_import_refuses_a_page_from_another_machine(tmp_path, hold):
    from nanometa_live.app.tabs import preparation_tab as prep

    service = hold(_config(tmp_path))
    app = _prep_app()
    assert _inputs_of(app, "import-bundle-result-store.data", "import-bundle-request") == [
        "import-bundle-request.data"]
    gate = get_callback_fn(app, "import-bundle-request.data",
                           input_contains="import-bundle-btn")
    finalize = get_callback_fn(app, "import-result.children",
                               input_contains="import-bundle-result-store")
    imported = _config(tmp_path, kraken_db="/field/db", analysis_name="Field")
    payload = {"_click": 1, "result": {
        "success": True, "imported_config": imported,
        "config_path": str(tmp_path / "config.yaml")}}
    before = (service.config(), service.version)

    with patch("nanometa_live.app.app._init_offline_mode") as init_off, \
            patch.object(prep, "_reload_watchlists_from_config") as reload_wm:
        with _request_from(LAN_PEER):
            out, request, _disabled = gate(1)
            _assert_refused("import", (out, request))
            assert request is no_update
            out = finalize(payload)
        _assert_refused("import finalize", out)
        assert out[1] is no_update and out[2] is no_update
        assert not init_off.called and not reload_wm.called
        assert (service.config(), service.version) == before

        with _request_from(LOOPBACK):
            out, request, disabled = gate(1)
            assert request == 1 and out is no_update and disabled is True
            _assert_not_refused("import finalize", lambda: finalize(payload))
        assert init_off.called and reload_wm.called
    assert service.config()["kraken_db"] == "/field/db"


# --------------------------------------------------------------------------- #
# 3. On-demand validation
# --------------------------------------------------------------------------- #

def test_on_demand_validation_refuses_a_page_from_another_machine():
    from nanometa_live.app.tabs.main_tab import register_main_callbacks

    app = make_callback_app(register_main_callbacks)
    assert _inputs_of(app, "on-demand-validation-results.data",
                      "on-demand-validation-request") == ["on-demand-validation-request.data"]
    gate = get_callback_fn(app, "on-demand-validation-request.data",
                           input_contains="start-on-demand-validation")
    with patch("nanometa_live.core.workflow.on_demand_validator.OnDemandValidator") as validator:
        with _request_from(LAN_PEER):
            status, request, _disabled = gate(1)
        _assert_refused("on-demand", (status, request))
        assert request is no_update
        with _request_from(LOOPBACK):
            status, request, disabled = gate(1)
        assert request == 1 and status is no_update and disabled is True
    assert not validator.called


# --------------------------------------------------------------------------- #
# 4. Export Results
# --------------------------------------------------------------------------- #

def test_export_results_refuses_a_page_from_another_machine(tmp_path):
    from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks

    app = make_callback_app(register_dashboard_callbacks)
    assert _inputs_of(app, "export-status-message", "export-request") == [
        "export-request.data"]
    gate = get_callback_fn(app, "export-request.data",
                           input_contains="export-generate-btn")
    with patch("nanometa_live.core.export.report_generator.ReportGenerator") as generator:
        with _request_from(LAN_PEER):
            out = gate(1)
        _assert_refused("export", out)
        assert out[2] is no_update and out[3] is no_update
        with _request_from(LOOPBACK):
            out = gate(1)
        # The request carries the click and the live manager's watchlist
        # (plan 4c Task 2 review, I1).
        assert out[:2] == (no_update, no_update) and out[3] is True
        assert out[2]["clicks"] == 1
        assert "entries" in out[2] or out[2].get("load_error")
    assert not generator.called
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# 5. Watchlist edits
# --------------------------------------------------------------------------- #

#: The watchlist service's operations (plan 4d), and the manager and
#: loader methods that change the watchlist (the manager's are called only
#: by the service and by the sites plan 4d Task 6 moves onto it).
SERVICE_OPERATIONS = ("set_list_enabled", "set_entries_enabled", "set_all_enabled",
                      "update_entry", "add_custom", "remove_custom", "delete_list",
                      "adopt_imported_list", "apply_verification",
                      "adopt_state_file", "dismiss_startup_note")
MUTATORS = SERVICE_OPERATIONS + (
    "toggle_entry", "add_custom_entry", "enable_watchlist", "disable_watchlist",
    "apply_validation_results", "reload_custom_yaml_file", "import_watchlist")


def _entry(**extra):
    fields = dict(name="Bacillus anthracis", common_name="", threat_level=None,
                  bsl_level=None, alert_threshold=10, enabled=True, notes="",
                  organism_type=None, annotation="", taxid=1392)
    fields.update(extra)
    return SimpleNamespace(**fields)


def _watchlist_actions(tmp_path):
    """Each watchlist edit as (name, module, output, input, trigger, args,
    loopback check). The check reads the recorders after a loopback call."""
    from nanometa_live.app.tabs import main_tab, watchlist_tab as wt

    pending = tmp_path / "user_watchlists" / ".pending" / "staged.yaml"
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "mine.yaml").write_text("x")
    contents = "data:application/x-yaml;base64,eA=="
    return [
        ("quick start", wt, "quick-start-feedback.children", "quick-start-clinical",
         "quick-start-clinical", (1,) + (None,) * 8 + (True,) * 9 + (0,),
         lambda m, r: r["service"].set_list_enabled.called),
        ("file toggle", wt, "watchlist-table-refresh.data", "watchlist-file-toggle",
         {"type": "watchlist-file-toggle", "index": "mine"},
         ([True], [{"index": "mine"}], 0),
         lambda m, r: r["service"].set_list_enabled.called),
        ("nested toggle", wt, "watchlist-tab-state.data",
         "watchlist-nested-pathogen-toggle",
         {"type": "watchlist-nested-pathogen-toggle", "index": 1392, "watchlist": "w"},
         ([False], [{"index": 1392, "watchlist": "w"}]),
         lambda m, r: r["service"].set_entries_enabled.called),
        ("enable all", wt, "watchlist-table-refresh.data", "watchlist-enable-all-btn",
         "watchlist-enable-all-btn", (1, None, 0),
         lambda m, r: r["service"].set_all_enabled.called),
        ("row toggle", wt, "watchlist-table-refresh.data", "watchlist-row-toggle",
         {"type": "watchlist-row-toggle", "index": 1392},
         ([1], [{"index": 1392}], ["off"], 0),
         lambda m, r: r["service"].set_entries_enabled.called),
        ("edit save", wt, "watchlist-edit-modal.is_open", "watchlist-edit-save-btn",
         "watchlist-edit-save-btn",
         ([], 1, None, [], True, {"entry_id": "id-1392", "key": 1392, "values": {}},
          "anthrax", "high", "", 5, True, "", None, "", {}),
         lambda m, r: r["service"].update_entry.called),
        ("remove species", wt, "watchlist-remove-modal.is_open", "watchlist-row-remove",
         "watchlist-remove-confirm-btn",
         ([0], 1, None, {"entry_id": "id-1392", "name": "Bacillus anthracis"}, 0),
         lambda m, r: r["service"].remove_custom.called),
        ("verify", wt, "watchlist-validate-request.data", "watchlist-validate-all-btn",
         "watchlist-validate-all-btn", (1, []),
         lambda m, r: isinstance(r["result"][0], dict)),
        ("verify finalize", wt, "toast-message.data", "watchlist-validation-results",
         None, ({"results": [], "validated": 0, "total": 0}, 0, {}),
         lambda m, r: m.apply_validation_results.called),
        ("add species", wt, "watchlist-add-feedback.children", "watchlist-add-btn",
         None, (1, "Bacillus anthracis", 1392, None, "high", 10, None, "", None),
         lambda m, r: r["service"].add_custom.called),
        ("upload", wt, "watchlist-upload-feedback.children", "watchlist-upload",
         None, (contents, "mine.yaml"),
         lambda m, r: r["written"]()),
        ("import finalize", wt, "watchlist-tab-state.data", "watchlist-import-result",
         None, ({"success": True, "path": str(pending), "dest_dir": str(dest),
                 "dest_name": "mine.yaml", "filename": "mine.yaml"},),
         lambda m, r: m.reload_custom_yaml_file.called and r["discarded"]()),
        ("replace", wt, "watchlist-import-request.data", "watchlist-upload-replace-btn",
         None, (1, {"path": str(pending), "filename": "mine.yaml"}),
         lambda m, r: isinstance(r["result"][2], dict)),
        ("delete", wt, "watchlist-upload-feedback.children", "watchlist-file-delete",
         {"type": "watchlist-file-delete", "index": "mine"}, ([1],),
         lambda m, r: m.disable_watchlist.called and r["target"].file_path.unlink.called),
        ("organism star", main_tab, "main-watchlist-store.data", "toggle-watch",
         {"type": "toggle-watch", "taxid": 1392},
         ([1], [{"type": "toggle-watch", "taxid": 1392}], ["off"], {}, {}, None),
         lambda m, r: r["service"].set_entries_enabled.called),
        ("watched star", main_tab, "main-watchlist-store.data", "toggle-watch-entry",
         {"type": "toggle-watch-entry", "key": 1392},
         ([1], [{"type": "toggle-watch-entry", "key": 1392}], ["off"], {}, {}, None),
         lambda m, r: r["service"].set_entries_enabled.called),
    ]


def _watchlist_app():
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    from nanometa_live.app.tabs.watchlist_tab import register_watchlist_callbacks

    def register(app):
        register_watchlist_callbacks(app)
        register_main_callbacks(app)
    return make_callback_app(register)


def _run_watchlist_action(tmp_path, app, module, output, inp, trigger, args, peer):
    """Call one watchlist action with every changing collaborator recorded."""
    import shutil
    from nanometa_live.app.tabs import main_tab, watchlist_tab as wt

    user_dir = tmp_path / "user_watchlists"
    shutil.rmtree(user_dir, ignore_errors=True)
    pending = user_dir / ".pending" / "staged.yaml"
    pending.parent.mkdir(parents=True)
    pending.write_text("x")

    entry = _entry()
    manager = MagicMock()
    manager._loaded = True
    manager._entries = {1392: entry}
    manager.get_available_watchlists.return_value = []
    manager.get_enabled_watchlists.return_value = []
    manager.get_entry_by_taxid.return_value = entry
    manager.get_entries_with_toggle_state.return_value = [{"taxid": 1392}]
    manager.get_all_entries.return_value = {1392: entry}
    manager.get_watchlist_pathogens_preview.return_value = []
    manager.toggle_entry.return_value = True
    manager.apply_validation_results.return_value = 0
    # The watchlist service every change goes through (plan 4d): each
    # operation answers ok.
    service = MagicMock()
    for name in SERVICE_OPERATIONS:
        getattr(service, name).return_value = SimpleNamespace(
            ok=True, code="ok", sentence=f"{name} done.", version="v-1")
    service.entry_id_of.return_value = "id-1392"
    service.key_of.return_value = 1392
    service.custom_keys.return_value = set()
    target = SimpleNamespace(id="mine", source="user", name="Mine", file_path=MagicMock())
    loader = MagicMock()
    loader.sanitize_upload_name.return_value = "mine.yaml"
    loader.classify_upload_collision.return_value = None
    loader.discover_watchlists.return_value = [target]
    loader.user_watchlist_dir = str(user_dir)
    rec = {"entry": entry, "target": target, "service": service,
           "written": lambda: (user_dir / ".pending" / "mine.yaml").exists(),
           "discarded": lambda: not pending.exists()}
    fn = get_callback_fn(app, output, input_contains=inp)
    patches = [
        patch.object(wt, "get_watchlist_manager", return_value=manager),
        patch.object(main_tab, "get_watchlist_manager", return_value=manager),
        patch.object(wt, "get_watchlist_service", return_value=service),
        patch.object(main_tab, "get_watchlist_service", return_value=service),
        patch.object(main_tab, "_entry_key_of_row", return_value=1392),
        patch.object(main_tab, "_watchlist_store_data", return_value={}),
        patch("nanometa_live.core.watchlist.watchlist_loader.get_watchlist_loader",
              return_value=loader),
        # The manager module caches the loader the first call returns; a
        # first call during this patch kept the mock for the rest of the
        # worker's tests (tests/test_watchlist_live_readers.py failed after
        # this one). The cache is patched too, so it is restored.
        patch("nanometa_live.core.watchlist.watchlist_manager._watchlist_loader",
              loader),
    ]
    for p in patches:
        p.start()
    try:
        with _request_from(peer):
            if trigger is None:
                rec["result"] = fn(*args)
            else:
                with _ctx(module, trigger):
                    rec["result"] = fn(*args)
    finally:
        for p in patches:
            p.stop()
    return manager, loader, rec


def _changed(manager, loader, rec, before_entry):
    calls = [c[0] for c in (manager.method_calls + loader.method_calls
                            + rec["service"].method_calls)]
    return ([c for c in calls if c in MUTATORS]
            + [n for n in ("written", "discarded") if rec[n]()]
            + (["entry"] if vars(rec["entry"]) != before_entry else [])
            + (["file"] if rec["target"].file_path.unlink.called else []))


def test_every_watchlist_edit_refuses_a_page_from_another_machine(tmp_path):
    app = _watchlist_app()
    for name, module, output, inp, trigger, args, changed_at_loopback in \
            _watchlist_actions(tmp_path):
        manager, loader, rec = _run_watchlist_action(
            tmp_path, app, module, output, inp, trigger, args, LAN_PEER)
        _assert_refused(name, rec["result"])
        assert _changed(manager, loader, rec, vars(_entry())) == [], name

        manager, loader, rec = _run_watchlist_action(
            tmp_path, app, module, output, inp, trigger, args, LOOPBACK)
        assert not any(_sentence() in t for t in _texts(rec["result"])), name
        assert changed_at_loopback(manager, rec), name


def test_a_refused_switch_is_drawn_again_at_its_held_state(tmp_path):
    """A refused file toggle bumps the tab state, so the file list is drawn
    again with the switch at the state the watchlist holds."""
    app = _watchlist_app()
    _name, module, output, inp, trigger, args, _check = _watchlist_actions(tmp_path)[1]
    _m, _l, rec = _run_watchlist_action(tmp_path, app, module, output, inp, trigger,
                                        args, LAN_PEER)
    state = rec["result"][0]
    assert isinstance(state, dict) and state.get("last_update")


def test_cancelling_a_replacement_is_not_refused_and_removes_only_a_staged_file(
        tmp_path):
    """Cancel-replace is allowed for any page (fence allow-list): it removes
    only a file staged under ``.pending/``; a path elsewhere, which a crafted
    Store could carry, is left alone."""
    app = _watchlist_app()
    from nanometa_live.app.tabs import watchlist_tab as wt
    outside = tmp_path / "keep.yaml"
    outside.write_text("x")
    for path, removed in ((None, True), (str(outside), False)):
        user_dir = tmp_path / "user_watchlists"
        _m, _l, rec = _run_watchlist_action(
            tmp_path, app, wt, "watchlist-upload-pending.data",
            "watchlist-upload-cancel-btn", None,
            (1, {"path": path or str(user_dir / ".pending" / "staged.yaml")}),
            LAN_PEER)
        assert not any(_sentence() in t for t in _texts(rec["result"]))
        assert rec["discarded"]() is removed
    assert outside.exists()


# --------------------------------------------------------------------------- #
# Round 2: every other changing action of the Preparation and Deployment
# tabs, and the QC plot export (a page from another computer can look but
# not change anything)
# --------------------------------------------------------------------------- #

#: (button, request Store) of every gate registered by
#: ``register_request_gate`` on the Preparation tab.
PREPARATION_GATES = [
    ("download-kraken-db-btn", "kraken-download-request"),
    ("import-bundle-btn", "import-bundle-request"),
    ("start-prep-btn", "prep-request"),
    ("export-bundle-btn", "export-bundle-request"),
    ("export-force-btn", "export-force-request"),
    ("regenerate-mappings-btn", "regenerate-mappings-request"),
    ("genome-import-dir-btn", "genome-import-dir-request"),
    ("genome-import-archive-btn", "genome-import-archive-request"),
    ("genome-import-mapped-btn", "genome-import-mapped-request"),
    ("taxmap-rescan-btn", "taxmap-rescan-request"),
    ("genome-download-all-btn", "genome-download-all-request"),
    ("genome-build-blast-btn", "blast-build-request"),
    ("test-genome-download-btn", "test-genome-download-request"),
    ("wizard-run-all-btn", "wizard-run-all-request"),
    # M1 of the round-3 review: the native pickers put a dialog on this
    # machine's screen and send the chosen path to the page.
    ("bundle-export-browse-btn", "bundle-export-browse-request"),
    ("import-bundle-browse-btn", "import-bundle-browse-request"),
    ("import-kraken-db-browse-btn", "import-kraken-db-browse-request"),
]


def _background_job_from(app, request):
    """The background callback whose only Input is the request Store."""
    for spec in app.callback_map.values():
        ids = [f'{i["id"]}.{i["property"]}' for i in spec["inputs"]]
        if ids == [f"{request}.data"] and spec.get("background"):
            return spec
    raise AssertionError(f"no background job starts from {request}")


def _assert_gate(name, gate):
    with _request_from(LAN_PEER):
        out = gate(1)
    _assert_refused(name, out)
    assert out[-2:] == (no_update, no_update), name
    with _request_from(LOOPBACK):
        out = gate(1)
    assert not any(_sentence() in t for t in _texts(out)), name
    assert out[-2:] == (1, True), name
    assert all(v is no_update for v in out[:-2]), name


@pytest.mark.parametrize("button,store", PREPARATION_GATES)
def test_each_preparation_job_starts_only_from_a_gate_that_refuses(button, store):
    app = _prep_app()
    _background_job_from(app, store)
    gate = get_callback_fn(app, f"{store}.data", input_contains=button)
    _assert_gate(button, gate)


def test_the_qc_plot_export_starts_only_from_a_gate_that_refuses():
    from nanometa_live.app.tabs.qc_tab import register_qc_callbacks

    app = make_callback_app(register_qc_callbacks)
    _background_job_from(app, "qc-export-request")
    _assert_gate("qc export", get_callback_fn(app, "qc-export-request.data",
                                              input_contains="confirm-qc-export"))


@pytest.mark.parametrize("app_of,button,store", [
    (_prep_app, "download-kraken-db-btn", "kraken-download-request"),
    ("export", "export-generate-btn", "export-request"),
])
def test_a_second_click_while_the_request_is_answered_asks_for_no_second_job(
        app_of, button, store):
    """The gate disables the button together with the request (the worker's
    running clause enables it again when the job ends), and a click that
    arrives from a disabled button writes no request: one job per click
    sequence, not one per click."""
    if app_of == "export":
        from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
        app = make_callback_app(register_dashboard_callbacks)
    else:
        app = app_of()
    gate = get_callback_fn(app, f"{store}.data", input_contains=button)
    _background_job_from(app, store)
    with _request_from(LOOPBACK):
        first = gate(1, False)
        request = first[-2]
        # The export request carries the click with the live watchlist.
        clicks = request["clicks"] if isinstance(request, dict) else request
        assert (clicks, first[-1]) == (1, True)
        with pytest.raises(PreventUpdate):
            gate(2, True)
    # The worker's running clause is what enables the button again.
    running = next(c.get("running") for c in app._callback_list
                   if [i["id"] for i in c["inputs"]] == [store])
    assert running["runningOff"] == {f"{button}.disabled": False}


def test_a_single_genome_download_is_refused_and_not_asked_twice():
    from nanometa_live.app.tabs import preparation_tab as prep

    app = _prep_app()
    _background_job_from(app, "genome-download-single-request")
    gate = get_callback_fn(app, "genome-download-single-request.data",
                           input_contains="genome-download-single-btn")
    click = {"type": "genome-download-single-btn", "index": 562}
    with _ctx(prep, click):
        with _request_from(LAN_PEER):
            out = gate([1], None)
        _assert_refused("single download", out)
        assert out[-1] is no_update
        with _request_from(LOOPBACK):
            assert gate([1], None)[-1] == {"taxid": 562, "n": 1}
            # While a download runs (its note is shown) a click asks for none.
            with pytest.raises(PreventUpdate):
                gate([1], "Downloading the selected genome...")
    # A row added to the list fires the ALL input with no click: no request.
    with _ctx(prep, click, value=None), _request_from(LOOPBACK):
        with pytest.raises(PreventUpdate):
            gate([None], None)


def test_genome_deletes_and_the_profile_override_refuse_a_page_from_another_machine(
        tmp_path):
    from nanometa_live.app.tabs import preparation_tab as prep

    app = _prep_app()
    delete = get_callback_fn(app, "genome-download-complete.data",
                             input_contains="genome-delete-btn")
    remove_all = get_callback_fn(app, "genome-remove-all-modal.is_open",
                                 input_contains="genome-remove-all-confirm-btn")
    override = get_callback_fn(app, "taxmap-override-status.children",
                               input_contains="taxmap-override-save")
    manager = MagicMock()
    calls = [
        ("delete", {"type": "genome-delete-btn", "index": 562},
         lambda: delete([1], [{"index": 562}]), lambda: manager.delete_genome.called),
        ("remove all", "genome-remove-all-confirm-btn",
         lambda: remove_all(1, None), lambda: manager.delete_all_genomes.called),
        ("override", "taxmap-override-save",
         lambda: override(1, None, "true", "ncbi", {"kraken_db": "/db"}, {}),
         lambda: saved.called),
    ]
    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
               return_value=manager), \
            patch("nanometa_live.core.taxonomy.database_profile.save_override") as saved, \
            patch("nanometa_live.core.taxonomy.taxid_mapping.get_database_hash",
                  return_value="abc"), \
            patch.object(prep, "_refresh_live_profile",
                         return_value=SimpleNamespace(display_label="NCBI")), \
            patch("nanometa_live.app.utils.db_info.build_db_info", return_value={}):
        for name, trigger, call, changed in calls:
            with _ctx(prep, trigger), _request_from(LAN_PEER):
                _assert_refused(name, call())
            assert not changed(), name
            with _ctx(prep, trigger), _request_from(LOOPBACK):
                _assert_not_refused(name, call)
            assert changed(), name


def test_every_wizard_step_is_refused_for_a_page_from_another_machine():
    """Round 4, N1: the check steps (0, 1, 6) as well: their job would be
    refused at its start (run_wizard_step is not read-only), so the gate
    states the refusal instead of the step doing nothing in silence. A page
    on this machine runs every step, and a second click is not asked."""
    from nanometa_live.app.tabs import preparation_tab as prep

    app = _prep_app()
    gate = get_callback_fn(app, "wizard-step-request", input_contains="wizard-step-run")
    for step in range(8):
        trigger = {"type": "wizard-step-run", "index": step}
        with _ctx(prep, trigger), _request_from(LAN_PEER):
            out = gate(1, False)
        _assert_refused(f"step {step}", out)
        assert out[1:] == (no_update, no_update), step
        with _ctx(prep, trigger), _request_from(LOOPBACK):
            assert gate(1, False) == (no_update, 1, True)
            with pytest.raises(PreventUpdate):
                gate(2, True)


def test_a_remote_check_everything_is_refused_and_starts_no_readiness_job(tmp_path):
    """Round 4, N2: the readiness worker builds a genome manager for the
    page's genome folder (creating folders, possibly running makeblastdb),
    so it is not read-only: "Check Everything" from another computer writes
    no recompute request and states the refusal, a crafted POST to the
    worker starts no job, and the periodic path, which never starts the
    worker, is unchanged."""
    from dash import DiskcacheManager, html
    from nanometa_live.app.callbacks import readiness as rd
    from nanometa_live.app.callbacks.readiness import register_readiness
    from nanometa_live.app.utils.remote_gate import READ_ONLY_BACKGROUND_JOBS

    assert ("nanometa_live.app.callbacks.readiness.update_readiness_state"
            not in READ_ONLY_BACKGROUND_JOBS)
    app = make_callback_app(lambda a: register_readiness(a, MagicMock()))
    gate = get_callback_fn(app, "readiness-recompute-due.data",
                           input_contains="check-readiness-btn")
    refusal = get_callback_fn(app, "toast-message.data",
                              input_contains="check-readiness-btn")
    service = MagicMock()
    with patch.object(rd, "get_readiness_service", return_value=service), \
            patch.object(rd, "config_service") as cs, \
            patch.object(rd, "_reap_spawn_children"):
        cs.return_value.effective_config.return_value = {}
        with _ctx(rd.dash, "check-readiness-btn"), _request_from(LAN_PEER):
            with pytest.raises(PreventUpdate):
                gate(1, None, 1, None, None, None, None)
            _assert_refused("check everything", refusal(1))
        with _ctx(rd.dash, "check-readiness-btn"), _request_from(LOOPBACK):
            assert gate(1, None, 1, None, None, None, None)["forced"] is True
            with pytest.raises(PreventUpdate):
                refusal(1)
        # The periodic tick submits to the service for any page; no job.
        with _ctx(rd.dash, "update-interval"), _request_from(LAN_PEER):
            with pytest.raises(PreventUpdate):
                gate(2, None, None, None, None, None, None)
        assert service.submit.called

    app.layout = html.Div()
    app._background_manager = _manager(tmp_path)
    key = _key_from(app, "readiness-recompute-due")
    with patch.object(DiskcacheManager, "call_job_fn", return_value=1) as started:
        assert _post(app, key, LAN_PEER, {"n": 1, "forced": True}).status_code == 204
        assert not started.called
        assert _post(app, key, LOOPBACK, {"n": 1, "forced": True}).status_code == 200
        assert started.called


# --------------------------------------------------------------------------- #
# Round 3 (independent review): the refusal is enforced where Dash starts a
# background job, not only by the gates a rendered page goes through
# --------------------------------------------------------------------------- #

def _manager(tmp_path):
    """The app's background manager class over a throwaway cache; it
    registers every background function of the process."""
    import diskcache
    from nanometa_live.app.utils.background_manager import ReapingDiskcacheManager
    return ReapingDiskcacheManager(diskcache.Cache(str(tmp_path / "cache")))


def _post(app, key, peer, request_value=7):
    """A crafted /_dash-update-component POST for the callback ``key``: its
    first Input carries ``request_value`` and every State is None, as a
    page could send it from the browser's developer tools."""
    spec = app.callback_map[key]
    if key.startswith(".."):
        outputs = []
        for part in key[2:-2].split("..."):
            ident, prop = part.rsplit(".", 1)
            outputs.append({"id": ident, "property": prop})
    else:
        ident, prop = key.rsplit(".", 1)
        outputs = {"id": ident, "property": prop}
    first = spec["inputs"][0]
    body = {
        "output": key, "outputs": outputs,
        "inputs": [dict(i, value=request_value if i is first else None)
                   for i in spec["inputs"]],
        "state": [dict(st, value=None) for st in spec["state"]],
        "changedPropIds": [f'{first["id"]}.{first["property"]}'],
    }
    return app.server.test_client().post(
        "/_dash-update-component", json=body, environ_base={"REMOTE_ADDR": peer})


def _key_from(app, store):
    return next(k for k, spec in app.callback_map.items()
                if [i["id"] for i in spec["inputs"]] == [store]
                and spec.get("background"))


@pytest.mark.parametrize("register,store", [
    ("prep", "kraken-download-request"),
    ("prep", "import-bundle-request"),
    ("watchlist", "watchlist-import-request"),
])
def test_a_crafted_post_to_a_changing_worker_from_another_machine_starts_no_job(
        register, store, tmp_path):
    """C1: a POST straight to the worker, the request Store's value supplied
    by the page itself, starts no job for a peer on another machine; the
    same POST from this machine does."""
    from dash import DiskcacheManager
    from nanometa_live.app.tabs.watchlist_tab import register_watchlist_callbacks

    from dash import html
    app = (_prep_app() if register == "prep"
           else make_callback_app(register_watchlist_callbacks))
    app.layout = html.Div()
    app._background_manager = _manager(tmp_path)
    key = _key_from(app, store)
    with patch.object(DiskcacheManager, "call_job_fn", return_value=12345) as started:
        lan = _post(app, key, LAN_PEER, {"path": "/x.yaml", "overwrite": True})
        assert lan.status_code in (204, 403), lan.data
        assert not started.called
        local = _post(app, key, LOOPBACK, {"path": "/x.yaml", "overwrite": True})
        assert local.status_code == 200 and started.called


def _all_callbacks_app():
    """An app with every tab's callbacks, so every background job is
    registered with the manager."""
    from nanometa_live.app.callbacks.readiness import register_readiness
    from nanometa_live.app.callbacks.startup import register_startup
    from nanometa_live.app.tabs.config_tab import register_config_callbacks
    from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    from nanometa_live.app.tabs.preparation_tab import register_preparation_callbacks
    from nanometa_live.app.tabs.qc_tab import register_qc_callbacks
    from nanometa_live.app.tabs.watchlist_tab import register_watchlist_callbacks

    backend = MagicMock()

    def register(app):
        register_preparation_callbacks(app)
        register_watchlist_callbacks(app)
        register_main_callbacks(app)
        register_dashboard_callbacks(app)
        register_qc_callbacks(app)
        register_config_callbacks(app, backend)
        register_startup(app, backend)
        register_readiness(app, backend)
    return make_callback_app(register)


def test_every_changing_background_job_is_refused_at_its_start(tmp_path):
    """C1: every job the manager holds is refused at ``call_job_fn`` for a
    peer on another machine unless it is a read-only job; a read-only job
    and any job from this machine start."""
    from dash import DiskcacheManager
    from nanometa_live.app.utils.remote_gate import READ_ONLY_BACKGROUND_JOBS

    _all_callbacks_app()
    manager = _manager(tmp_path)
    names = {getattr(job, "__nanometa_job__", None): job
             for job in manager.func_registry.values()}
    assert None not in names
    from nanometa_live.app.utils.remote_gate import changing_job_names
    assert set(READ_ONLY_BACKGROUND_JOBS) <= set(names)
    with patch.object(DiskcacheManager, "call_job_fn", return_value=1) as started:
        for name, job in names.items():
            started.reset_mock()
            with _request_from(LAN_PEER):
                if name in READ_ONLY_BACKGROUND_JOBS:
                    manager.call_job_fn("k", job, [], {})
                    assert started.called, name
                else:
                    with pytest.raises(PreventUpdate):
                        manager.call_job_fn("k", job, [], {})
                    assert not started.called, name
            with _request_from(LOOPBACK):
                manager.call_job_fn("k", job, [], {})
            assert started.called, name
    assert "nanometa_live.app.tabs.preparation_tab.download_kraken_database" in \
        changing_job_names(names)


def test_the_read_only_jobs_are_read_only_and_no_picker_is_among_them():
    """M1 and C1: the allow-list holds only jobs that change nothing, each
    with its reason; the native pickers are not on it."""
    from nanometa_live.app.utils.remote_gate import READ_ONLY_BACKGROUND_JOBS

    assert all(reason for reason in READ_ONLY_BACKGROUND_JOBS.values())
    assert not any("browse" in name for name in READ_ONLY_BACKGROUND_JOBS)


def test_adopting_a_checked_readiness_refuses_a_page_from_another_machine():
    """I1: a remote page's readiness state never reaches the shared
    readiness service (it can open the Start gate)."""
    from nanometa_live.app.callbacks import readiness as rd
    from nanometa_live.app.callbacks.readiness import register_readiness

    app = make_callback_app(lambda a: register_readiness(a, MagicMock()))
    adopt = get_callback_fn(app, "readiness-adopted.data", input_contains="readiness-state")
    service = MagicMock()
    service.adopt.return_value = True
    state = {"computed_at": "t", "checks": []}
    with patch.object(rd, "get_readiness_service", return_value=service):
        with _request_from(LAN_PEER), pytest.raises(PreventUpdate):
            adopt(state, {"fingerprint": "f"})
        assert not service.adopt.called
        with _request_from(LOOPBACK):
            assert adopt(state, {"fingerprint": "f"}) == "t"
        assert service.adopt.called


def test_opening_a_storage_location_refuses_another_machine_and_any_unlisted_path(
        tmp_path, hold):
    """I2: Open refuses a page from another computer, and opens only the
    storage folders the table lists, computed on the server."""
    from nanometa_live.app.callbacks import navigation as nav
    from nanometa_live.app.callbacks.navigation import register_navigation

    data_dir = tmp_path / "data"
    (data_dir / "configs").mkdir(parents=True)
    backend = MagicMock()
    backend.data_dir = str(data_dir)
    hold(_config(tmp_path, data_dir=str(data_dir)))
    app = make_callback_app(lambda a: register_navigation(a, backend))
    open_fn = get_callback_fn(app, "toast-message.data", input_contains="storage-open-btn")
    listed = str(data_dir / "configs")
    with patch("nanometa_live.app.utils.file_manager_open.open_in_file_manager",
               return_value=None) as opener:
        with _ctx(nav.dash, {"type": "storage-open-btn", "path": listed}), \
                _request_from(LAN_PEER):
            _assert_refused("open", open_fn([1]))
        assert not opener.called
        for path in ("/Applications/Safari.app", str(tmp_path)):
            with _ctx(nav.dash, {"type": "storage-open-btn", "path": path}), \
                    _request_from(LOOPBACK):
                toast = open_fn([1])
            assert toast["type"] in ("warning", "error") and not opener.called, path
        with _ctx(nav.dash, {"type": "storage-open-btn", "path": listed}), \
                _request_from(LOOPBACK):
            assert open_fn([1])["title"] == "Opened in file manager"
        opener.assert_called_once_with(listed)


def test_a_directory_in_the_staging_folder_does_not_break_cancel(tmp_path):
    """M4: a path naming a directory inside .pending/ is not removed and
    the callback answers normally (it raised IsADirectoryError, a 500)."""
    app = _watchlist_app()
    cancel = get_callback_fn(app, "watchlist-upload-pending.data",
                             input_contains="watchlist-upload-cancel-btn")
    user_dir = tmp_path / "user_watchlists"
    sub = user_dir / ".pending" / "sub"
    sub.mkdir(parents=True)
    loader = MagicMock()
    loader.user_watchlist_dir = str(user_dir)
    with patch("nanometa_live.core.watchlist.watchlist_loader.get_watchlist_loader",
               return_value=loader), _request_from(LOOPBACK):
        _alert, pending = cancel(1, {"path": str(sub)})
    assert pending is None and sub.is_dir()


def test_a_remote_tab_does_not_take_the_operators_start_stop_outcome():
    """M5: the once-per-process outcome of a start or stop is left for a
    page on this machine."""
    from nanometa_live.app.callbacks.start_stop import register_start_stop

    backend = MagicMock()
    backend.consume_transition_result.return_value = {
        "kind": "stop", "success": True, "message": "Stopped"}
    app = make_callback_app(lambda a: register_start_stop(a, backend))
    surface = get_callback_fn(app, "notification-trigger.data",
                              input_contains="backend-status")
    with _request_from(LAN_PEER), pytest.raises(PreventUpdate):
        surface({"running": False}, {})
    assert not backend.consume_transition_result.called
    with _request_from(LOOPBACK):
        assert surface({"running": False}, {})[0]["title"] == "Analysis Stopped"


def test_the_taxid_mappings_follow_the_services_database(tmp_path, hold):
    """M2: the process-wide mapping collection is loaded for the database
    the configuration service holds, not the one a tab's copy names."""
    from nanometa_live.app.callbacks import startup
    from nanometa_live.app.callbacks.startup import register_startup

    held_db = _kraken_db(tmp_path / "held_db")
    other_db = _kraken_db(tmp_path / "other_db")
    hold(_config(tmp_path, kraken_db=held_db))
    app = make_callback_app(lambda a: register_startup(a, MagicMock()))
    init = get_callback_fn(app, "taxmap-collection.data", input_contains="update-interval")
    asked = []
    with patch("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_cache_path",
               side_effect=lambda db: asked.append(db) or (tmp_path / "none.json")), \
            patch.object(startup, "_taxid_mapping_db_path", None):
        init(1, {"kraken_db": other_db})
    assert asked == [held_db]


# --------------------------------------------------------------------------- #
# The fence
# --------------------------------------------------------------------------- #

#: A call that changes the configuration, a run, the watchlist, the genome
#: cache or the database profile from a main-process callback.
WRITE_CALLS = re.compile(
    r"\b(?:service|config_service\(\))\.(?:apply|reset|load_preset|save_preset|"
    r"delete_preset|set_offline|view_folder|use_database|adopt_import)\("
    r"|\bbackend_manager\.(?:start_async|stop_async)\("
    r"|\.(?:" + "|".join(MUTATORS) + r")\("
    r"|\.(?:delete_genome|delete_all_genomes)\(|\b(?:save_override|clear_override)\("
    r"|\b_write_pending_upload\(|\b_discard_pending_upload\("
    r"|\.adopt\(|\bopen_in_file_manager\(|\.consume_transition_result\("
    r"|\bpio\.write_html\(|\bpio\.write_image\(|\.write_html\(|\.write_image\("
    r"|\bentry\.(?:common_name|threat_level|bsl_level|alert_threshold|enabled|notes|"
    r"organism_type|annotation)\s*=(?!=)")

#: Main-process callbacks that call one of WRITE_CALLS and are not refused,
#: with the reason.
UNREFUSED_CHANGES = {
    ("tabs/watchlist_tab.py", "handle_cancel_replace"):
        "removes only a file staged under .pending/ by an upload (any other "
        "path is refused by _discard_pending_upload); no watchlist, entry or "
        "setting the operator owns is touched",
}

def _read_only_jobs():
    """The read-only background jobs, as (file under app/, function), from
    the one list the background manager enforces
    (``remote_gate.READ_ONLY_BACKGROUND_JOBS``)."""
    from nanometa_live.app.utils.remote_gate import READ_ONLY_BACKGROUND_JOBS
    out = {}
    for name, reason in READ_ONLY_BACKGROUND_JOBS.items():
        module, function = name.rsplit(".", 1)
        rel = module.split("nanometa_live.app.", 1)[1].replace(".", "/") + ".py"
        out[(rel, function)] = reason
    return out


READ_ONLY_JOBS = _read_only_jobs()

#: Keyword arguments of ``app.callback`` that name dependencies (``cancel``,
#: ``running`` and ``progress`` do not ask for a job).
_DEPENDENCY_KEYWORDS = ("output", "inputs", "state")


def _gate_writers(tree):
    """The request Stores a ``register_request_gate(...)`` call writes."""
    found = []
    for call in ast.walk(tree):
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "register_request_gate"):
            for kw in call.keywords:
                if kw.arg == "request":
                    found.append(ast.unparse(kw.value))
    return found


def _callbacks():
    """(file, name, text of the function and the helpers it calls by name,
    background, input ids, output ids) of every ``app.callback`` under app/,
    and a gate entry for every ``register_request_gate`` call."""
    found = []
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text())
        rel = str(path.relative_to(APP))
        defs = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.setdefault(node.name, []).append(node)

        def closure(node):
            seen, todo, texts = set(), [node], []
            while todo:
                current = todo.pop()
                if id(current) in seen:
                    continue
                seen.add(id(current))
                texts.append(ast.unparse(current))
                for call in ast.walk(current):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
                        todo.extend(defs.get(call.func.id, []))
            return "\n".join(texts)

        for store in _gate_writers(tree):
            found.append((rel, "register_request_gate", "remote_refusal(", False,
                          [], [store]))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for deco in node.decorator_list:
                if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)
                        and deco.func.attr == "callback"):
                    continue
                background = any(k.arg == "background" and ast.unparse(k.value) == "True"
                                 for k in deco.keywords)
                args = list(deco.args) + [k.value for k in deco.keywords
                                          if k.arg in _DEPENDENCY_KEYWORDS]
                inputs, outputs = [], []
                for arg in args:
                    for call in ast.walk(arg):
                        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                                and call.args):
                            ident = ast.unparse(call.args[0])
                            if call.func.id == "Input":
                                inputs.append(ident)
                            elif call.func.id == "Output":
                                outputs.append(ident)
                found.append((rel, node.name, closure(node), background, inputs, outputs))
    return found


def test_the_gate_factory_refuses():
    text = (APP / "utils" / "remote_gate.py").read_text()
    assert "refused = remote_refusal()" in text


def test_every_changing_dash_callback_refuses_a_page_from_another_machine():
    """A page from another computer can look but not change anything.

    (a) A main-process callback that calls a configuration, run, watchlist,
    genome-cache or profile change calls ``remote_refusal`` (itself or
    through a helper of its module), unless ``UNREFUSED_CHANGES`` says why
    not. (b) Every background callback is either listed in
    ``READ_ONLY_JOBS`` or starts only from Stores whose every writer is a
    main-process callback (or ``register_request_gate``) that calls
    ``remote_refusal``. (c) is pinned at run time by
    ``test_every_changing_background_job_is_refused_at_its_start``: the
    background manager refuses at a job's start every job not in
    ``READ_ONLY_JOBS``, which is the list (b) exempts."""
    callbacks = _callbacks()
    missing = sorted((f, n) for f, n, text, bg, _i, _o in callbacks
                     if not bg and WRITE_CALLS.search(text)
                     and "remote_refusal(" not in text
                     and (f, n) not in UNREFUSED_CHANGES)
    assert missing == []
    for key in UNREFUSED_CHANGES:
        assert any((f, n) == key for f, n, *_r in callbacks), key

    writers = {}
    for f, n, text, bg, _i, outputs in callbacks:
        for out in outputs:
            writers.setdefault(out, []).append((f, n, bg, "remote_refusal(" in text))
    background = [(f, n, inputs) for f, n, _t, bg, inputs, _o in callbacks if bg]
    listed = {(f, n) for f, n, _i in background}
    assert set(READ_ONLY_JOBS) <= listed
    gated = set()
    for f, n, inputs in background:
        if (f, n) in READ_ONLY_JOBS:
            continue
        assert inputs, (f, n)
        for ident in inputs:
            store_writers = writers.get(ident, [])
            assert store_writers, (f, n, ident)
            for wf, wn, wbg, refuses in store_writers:
                assert not wbg and refuses, (f, n, ident, wf, wn)
        gated.add(n)
    assert {"download_kraken_database", "import_bundle_worker",
            "run_on_demand_validation", "generate_export",
            "import_watchlist_worker", "validate_entries", "run_preparation",
            "export_bundle", "force_export_bundle", "regenerate_mappings",
            "import_genomes_from_dir_worker", "import_genomes_from_archive_worker",
            "import_mapped_genomes_worker", "run_rescan", "download_missing_genomes",
            "download_single_genome", "build_missing_blast_dbs",
            "test_genome_download", "run_wizard_step", "run_all_wizard_steps",
            "export_qc_plots"} <= gated


# --------------------------------------------------------------------------- #
# E2: Dash's Taxonomy export (plan 4c, Task 4)
# --------------------------------------------------------------------------- #

def _export_taxonomy(tmp_path, export_dir, *, peer):
    from nanometa_live.app.tabs import classification_tab
    from tests.dash_test_utils import get_callback_fn
    app = make_callback_app(classification_tab.register_classification_callbacks)
    fn = get_callback_fn(app, "notification-trigger.data",
                         input_contains="confirm-classification-export")
    results = tmp_path / "results"
    results.mkdir(exist_ok=True)
    config = {"results_output_directory": str(results)}
    import plotly.graph_objects as go
    with _request_from(peer):
        return fn(1, "chart", export_dir, go.Figure().to_dict(), config), results


def test_the_taxonomy_export_refuses_a_page_from_another_machine(tmp_path):
    result, results = _export_taxonomy(tmp_path, "", peer=LAN_PEER)
    assert result["color"] == "warning"
    assert not (results / "reports").exists()


def test_the_taxonomy_export_writes_only_inside_the_results_folder(tmp_path):
    outside = tmp_path / "elsewhere"
    result, _results = _export_taxonomy(tmp_path, str(outside), peer=LOOPBACK)
    assert result["color"] == "danger"
    assert "within the results" in result["message"]
    assert not outside.exists()
    result, results = _export_taxonomy(tmp_path, "", peer=LOOPBACK)
    assert result["color"] == "success"
    assert (results / "reports" / "chart.html").is_file()
