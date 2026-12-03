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
        status, request = gate(1)
    _assert_refused("download", (status, request))
    assert request is no_update
    with _request_from(LAN_PEER):
        out = finalize({"path": new_db, "message": "Downloaded"}, service.config())
    _assert_refused("download finalize", out)
    assert out[1] is no_update and out[2] is no_update
    assert (service.config(), service.version) == before

    with _request_from(LOOPBACK):
        status, request = gate(1)
    assert request == 1 and status is no_update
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
            out, request = gate(1)
            _assert_refused("import", (out, request))
            assert request is no_update
            out = finalize(payload)
        _assert_refused("import finalize", out)
        assert out[1] is no_update and out[2] is no_update
        assert not init_off.called and not reload_wm.called
        assert (service.config(), service.version) == before

        with _request_from(LOOPBACK):
            out, request = gate(1)
            assert request == 1 and out is no_update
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
            status, request = gate(1)
        _assert_refused("on-demand", (status, request))
        assert request is no_update
        with _request_from(LOOPBACK):
            status, request = gate(1)
        assert request == 1 and status is no_update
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
        assert out[-1] is no_update
        with _request_from(LOOPBACK):
            out = gate(1)
        assert out == (no_update, no_update, 1)
    assert not generator.called
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# 5. Watchlist edits
# --------------------------------------------------------------------------- #

#: The manager and loader methods that change the watchlist.
MUTATORS = ("toggle_entry", "add_custom_entry", "enable_watchlist",
            "disable_watchlist", "set_entries_enabled", "apply_validation_results",
            "reload_custom_yaml_file", "import_watchlist")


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

    pending = tmp_path / "pending.yaml"
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "mine.yaml").write_text("x")
    contents = "data:application/x-yaml;base64,eA=="
    return [
        ("quick start", wt, "quick-start-feedback.children", "quick-start-clinical",
         "quick-start-clinical", (1,) + (None,) * 8 + (0, {}),
         lambda m, r: m.enable_watchlist.called and r["save"]),
        ("file toggle", wt, "watchlist-table-refresh.data", "watchlist-file-toggle",
         {"type": "watchlist-file-toggle", "index": "mine"},
         ([True], [{"index": "mine"}], 0, {}),
         lambda m, r: m.enable_watchlist.called and r["save"]),
        ("nested toggle", wt, "watchlist-tab-state.data",
         "watchlist-nested-pathogen-toggle",
         {"type": "watchlist-nested-pathogen-toggle", "index": 1392, "watchlist": "w"},
         ([False], [{"index": 1392, "watchlist": "w"}], {}),
         lambda m, r: m.toggle_entry.called and r["save"]),
        ("enable all", wt, "watchlist-table-refresh.data", "watchlist-enable-all-btn",
         "watchlist-enable-all-btn", (1, None, 0),
         lambda m, r: m.set_entries_enabled.called),
        ("row toggle", wt, "watchlist-table-refresh.data", "watchlist-row-toggle",
         {"type": "watchlist-row-toggle", "index": 1392}, ([1], [{"index": 1392}], 0),
         lambda m, r: m.toggle_entry.called),
        ("edit save", wt, "watchlist-edit-modal.is_open", "watchlist-edit-save-btn",
         "watchlist-edit-save-btn",
         ([], 1, None, [], True, 1392, "anthrax", "high", "", 5, True, "", None, "",
          {}),
         lambda m, r: r["entry"].common_name == "anthrax"),
        ("verify", wt, "watchlist-validate-request.data", "watchlist-validate-all-btn",
         "watchlist-validate-all-btn", (1, []),
         lambda m, r: isinstance(r["result"][0], dict)),
        ("verify finalize", wt, "toast-message.data", "watchlist-validation-results",
         None, ({"results": [], "validated": 0, "total": 0}, 0, {}),
         lambda m, r: m.apply_validation_results.called),
        ("add species", wt, "watchlist-add-feedback.children", "watchlist-add-btn",
         None, (1, "Bacillus anthracis", 1392, None, "high", 10, None, "", None),
         lambda m, r: m.add_custom_entry.called),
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
        ("cancel replace", wt, "watchlist-upload-pending.data",
         "watchlist-upload-cancel-btn", None, (1, {"path": str(pending)}),
         lambda m, r: r["discarded"]()),
        ("delete", wt, "watchlist-upload-feedback.children", "watchlist-file-delete",
         {"type": "watchlist-file-delete", "index": "mine"}, ([1],),
         lambda m, r: m.disable_watchlist.called and r["target"].file_path.unlink.called),
        ("organism star", main_tab, "main-watchlist-store.data", "toggle-watch",
         {"type": "toggle-watch", "taxid": 1392}, ([1], [], {}, {}, None),
         lambda m, r: m.toggle_entry.called),
        ("watched star", main_tab, "main-watchlist-store.data", "toggle-watch-entry",
         {"type": "toggle-watch-entry", "key": 1392}, ([1], [], {}, {}, None),
         lambda m, r: m.toggle_entry.called),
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

    pending = tmp_path / "pending.yaml"
    pending.write_text("x")
    user_dir = tmp_path / "user_watchlists"
    shutil.rmtree(user_dir, ignore_errors=True)
    user_dir.mkdir()

    entry = _entry()
    manager = MagicMock()
    manager._loaded = True
    manager._entries = {1392: entry}
    manager.get_available_watchlists.return_value = []
    manager.get_enabled_watchlists.return_value = []
    manager.get_entry_by_taxid.return_value = entry
    manager.get_entries_with_toggle_state.return_value = [{"taxid": 1392}]
    manager.get_all_entries.return_value = {}
    manager.get_watchlist_pathogens_preview.return_value = []
    manager.toggle_entry.return_value = True
    manager.apply_validation_results.return_value = 0
    target = SimpleNamespace(id="mine", source="user", name="Mine", file_path=MagicMock())
    loader = MagicMock()
    loader.sanitize_upload_name.return_value = "mine.yaml"
    loader.classify_upload_collision.return_value = None
    loader.discover_watchlists.return_value = [target]
    loader.user_watchlist_dir = str(user_dir)
    rec = {"entry": entry, "target": target, "save": MagicMock(),
           "written": lambda: (user_dir / ".pending").exists(),
           "discarded": lambda: not pending.exists()}
    fn = get_callback_fn(app, output, input_contains=inp)
    patches = [
        patch.object(wt, "get_watchlist_manager", return_value=manager),
        patch.object(main_tab, "get_watchlist_manager", return_value=manager),
        patch.object(main_tab, "_entry_key_of_row", return_value=1392),
        patch.object(main_tab, "_watchlist_store_data", return_value={}),
        patch.object(wt, "_save_last_session", rec["save"]),
        patch("nanometa_live.core.watchlist.watchlist_loader.get_watchlist_loader",
              return_value=loader),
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
    calls = [c[0] for c in manager.method_calls + loader.method_calls]
    return ([c for c in calls if c in MUTATORS]
            + (["save"] if rec["save"].called else [])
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


# --------------------------------------------------------------------------- #
# The fence
# --------------------------------------------------------------------------- #

#: A call that changes the configuration, a run or the watchlist from a
#: main-process callback.
WRITE_CALLS = re.compile(
    r"\b(?:service|config_service\(\))\.(?:apply|reset|load_preset|save_preset|"
    r"delete_preset|set_offline|view_folder|use_database|adopt_import)\("
    r"|\bbackend_manager\.(?:start_async|stop_async)\("
    r"|\.(?:" + "|".join(MUTATORS) + r")\("
    r"|\b_save_last_session\(|\b_write_pending_upload\(|\b_discard_pending_upload\("
    r"|\bentry\.(?:common_name|threat_level|bsl_level|alert_threshold|enabled|notes|"
    r"organism_type|annotation)\s*=(?!=)")

#: A background job that changes something: a download, an import, an
#: on-demand validation, a report export, a watchlist file import or a
#: verification.
JOB_CALLS = re.compile(
    r"download_kraken_database as|\.import_bundle\(|\.validate_organism\("
    r"|ReportGenerator\(|\.import_watchlist\(|\.bulk_validate_entries\(")


def _callbacks():
    """(file, name, text of the function and the helpers it calls by name,
    background, input ids, output ids) of every ``app.callback`` under app/."""
    found = []
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text())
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

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for deco in node.decorator_list:
                if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)
                        and deco.func.attr == "callback"):
                    continue
                background = any(k.arg == "background" and ast.unparse(k.value) == "True"
                                 for k in deco.keywords)
                inputs, outputs = [], []
                for arg in deco.args:
                    for call in ast.walk(arg):
                        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                                and call.args):
                            ident = ast.unparse(call.args[0])
                            if call.func.id == "Input":
                                inputs.append(ident)
                            elif call.func.id == "Output":
                                outputs.append(ident)
                found.append((str(path.relative_to(APP)), node.name, closure(node),
                              background, inputs, outputs))
    return found


def test_every_changing_dash_callback_refuses_a_page_from_another_machine():
    """A main-process callback that calls a configuration, run or watchlist
    change calls ``remote_refusal`` (itself or through a helper of its
    module); a background callback that runs a changing job starts only
    from Stores whose every writer calls it."""
    callbacks = _callbacks()
    missing = sorted((f, n) for f, n, text, bg, _i, _o in callbacks
                     if not bg and WRITE_CALLS.search(text)
                     and "remote_refusal(" not in text)
    assert missing == []

    writers = {}
    for f, n, text, bg, _i, outputs in callbacks:
        for out in outputs:
            writers.setdefault(out, []).append((f, n, bg, "remote_refusal(" in text))
    jobs = [(f, n, inputs) for f, n, text, bg, inputs, _o in callbacks
            if bg and (JOB_CALLS.search(text) or WRITE_CALLS.search(text))]
    names = {n for _f, n, _i in jobs}
    assert {"download_kraken_database", "import_bundle_worker",
            "run_on_demand_validation", "generate_export",
            "import_watchlist_worker", "validate_entries"} <= names
    for f, n, inputs in jobs:
        for ident in inputs:
            assert ident.startswith(("'", '"')), (f, n, ident)
            store_writers = writers.get(ident, [])
            assert store_writers, (f, n, ident)
            for wf, wn, wbg, refuses in store_writers:
                assert not wbg and refuses, (f, n, ident, wf, wn)
