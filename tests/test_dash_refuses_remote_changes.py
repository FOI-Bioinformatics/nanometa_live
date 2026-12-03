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
        assert out == (no_update, no_update, 1, True)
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

    pending = tmp_path / "user_watchlists" / ".pending" / "staged.yaml"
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
           "written": lambda: (user_dir / ".pending" / "mine.yaml").exists(),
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
        assert first[-2:] == (1, True)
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


def test_a_wizard_step_that_changes_something_is_refused_and_a_check_is_not():
    from nanometa_live.app.tabs import preparation_tab as prep

    app = _prep_app()
    gate = get_callback_fn(app, "wizard-step-request", input_contains="wizard-step-run")
    for step, changes in ((1, False), (3, True), (6, False), (7, True)):
        trigger = {"type": "wizard-step-run", "index": step}
        with _ctx(prep, trigger), _request_from(LAN_PEER):
            out = gate(1, False)
        if changes:
            _assert_refused(f"step {step}", out)
            assert out[1:] == (no_update, no_update)
        else:
            assert out == (no_update, 1, True), step
        with _ctx(prep, trigger), _request_from(LOOPBACK):
            assert gate(1, False) == (no_update, 1, True)
            with pytest.raises(PreventUpdate):
                gate(2, True)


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
    r"|\b_save_last_session\(|\b_write_pending_upload\(|\b_discard_pending_upload\("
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

#: Background callbacks that change nothing, with the reason. Every other
#: background callback must start only from Stores whose every writer
#: refuses a page from another computer.
READ_ONLY_JOBS = {
    ("tabs/watchlist_tab.py", "lookup_species"):
        "looks a name up at NCBI/GTDB and fills the add form",
    ("tabs/main_tab.py", "update_main_results"): "renders the Organisms page",
    ("tabs/config_tab.py", "populate_pipeline_branch_options"):
        "lists the pipeline repository's branches",
    ("tabs/preparation_tab.py", "browse_export_directory"):
        "opens the folder picker and fills a field",
    ("tabs/preparation_tab.py", "browse_import_bundle"):
        "opens the file picker and fills a field",
    ("tabs/preparation_tab.py", "browse_import_kraken_db"):
        "opens the folder picker and fills a field",
    ("tabs/preparation_tab.py", "verify_bundle_worker"):
        "the non-mutating dry run of an import",
    ("tabs/qc_tab.py", "update_qc_stats"): "renders the QC lines",
    ("callbacks/startup.py", "check_internet_on_startup"): "probes connectivity",
    ("callbacks/readiness.py", "update_readiness_state"):
        "computes the readiness checklist",
}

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
    ``remote_refusal``."""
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
