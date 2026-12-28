"""Dash writes and follows the configuration service (plan 4b, Task 6).

The configuration service (``api/config_service.py``) is the one
configuration of the process. Every Dash control that changes it (Apply,
Reset, Load, Save, Delete, the offline switch, Open Results, Start) calls a
service operation in the main process, and a tab's ``app-config`` Store
follows the service through the tab's ``config-version`` Store, which the
polling tick compares with the service and the event-stream bridge marks on
``config.changed``. The two hydration callbacks of the old model
(``reseed_config_after_refresh``, ``hydrate_app_config_from_live_run``) are
gone.
"""

import ast
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update

from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "nanometa_live" / "app"
ORACLE = json.loads(
    (ROOT / "tests" / "fixtures" / "configuration_oracle" / "oracle.json").read_text())
FAKE_ROOT = "/nonexistent-nanometa-root"
LAN_PEER = "192.168.1.20"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _backend(running=False, config=None):
    backend = MagicMock()
    backend.get_status.return_value = {"running": running}
    backend.status = {"running": running}
    backend.config = config
    backend.transition_in_progress.return_value = False
    return backend


def _inputs(tmp_path):
    reads = tmp_path / "reads"
    reads.mkdir(exist_ok=True)
    (reads / "a.fastq").write_text("@r\nACGT\n+\nIIII\n")
    db = tmp_path / "db"
    db.mkdir(exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_bytes(b"x")
    return str(reads), str(db)


def _config(tmp_path, **extra):
    from nanometa_live.core.config.config_loader import default_config
    reads, db = _inputs(tmp_path)
    config = default_config()
    config.update({
        "nanopore_output_directory": reads, "kraken_db": db,
        "sample_handling": "single_sample", "processing_mode": "batch",
        "data_dir": str(tmp_path / "data"), "project_dir": "",
        "analysis_name": "Run A",
    })
    config.update(extra)
    return config


@pytest.fixture
def hold():
    """``hold(config, backend=None, source_name=None)`` registers a service
    holding ``config`` for the test; the conftest resets it afterwards."""
    from nanometa_live.api.config_service import ConfigService, set_config_service

    def make(config, backend=None, source_name=None):
        service = ConfigService(config, backend=backend or _backend(),
                                source_name=source_name)
        set_config_service(service)
        return service
    return make


def _config_app(backend=None):
    from nanometa_live.app.tabs.config_tab import register_config_callbacks
    return make_callback_app(lambda a: register_config_callbacks(a, backend or MagicMock()))


def _startup_app(backend=None):
    from nanometa_live.app.callbacks.startup import register_startup
    return make_callback_app(lambda a: register_startup(a, backend or _backend()))


def _follow(app):
    """``follow_config_service`` as ``call(n, held, tab, source, refresh,
    announced=None, status=None)``: the tick count, the tab's config-version,
    its copy, its source Store, its form trigger, the bridge's mark and the
    tab's backend-status."""
    fn = get_callback_fn(app, "saved-config-snapshot", input_contains="config-announced")

    def call(n, held, tab, source, refresh, announced=None, status=None):
        return fn(n, announced, held, tab, source, refresh,
                  status if status is not None else {"running": False})
    return call


def _form_order(app):
    key = next(k for k, spec in app.callback_map.items()
               if "config-form-initialized.data" in k
               and any(i.get("id") == "refresh-form-trigger" for i in spec["inputs"]))
    return re.findall(r"([a-z0-9-]+)\.(?:value|data)", key)


def _load_form(app, config, draft=None):
    """The widget values Dash's form loader writes for ``config``."""
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    return dict(zip(_form_order(app), load(1, config, draft)))


def _apply(app):
    """Dash's Apply over the registry's widgets: ``invoke(held, draft,
    refresh, **form)`` with the widget values by keyword."""
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    fn = get_callback_fn(app, "app-config", input_contains="apply-config-request")

    def invoke(held, draft=None, refresh=False, **form):
        values = [form.get(kw) for _, kw in CONFIG_FORM_FIELDS]
        return fn({"n": 1}, *values, held, draft, refresh)
    return invoke


def _form_of(config):
    """The widget values (by keyword) a form loaded from ``config`` holds."""
    from nanometa_live.viewmodels.configuration import form_values
    from nanometa_live.viewmodels.configuration_fields import FIELDS
    values = form_values(config)
    return {spec.form_keyword: values[spec.widget] for spec in FIELDS}


def _oracle_config(name):
    return json.loads(json.dumps(ORACLE["loader"][name]["config"]).replace("<root>", FAKE_ROOT))


def _expected_text(spec, value):
    if spec.kind == "switch":
        return bool(value)
    if spec.kind == "multi":
        return tuple(value or ())
    if value is None or value == "":
        return ""
    if spec.kind in ("integer", "integer_or_empty"):
        return str(int(value)) if float(value).is_integer() else repr(float(value))
    if spec.kind == "decimal":
        return repr(float(value))
    return str(value)


class ctx_with:
    """The triggering id for a callback called directly: ``dash.ctx`` and
    the module-local ``ctx`` the Configuration tab imported."""

    def __init__(self, triggered_id):
        self.triggered_id = triggered_id
        self._patches = []

    def __enter__(self):
        import dash
        from nanometa_live.app.tabs import config_tab
        fake = MagicMock(triggered_id=self.triggered_id,
                         triggered=[{"prop_id": "x.n_clicks"}])
        self._patches = [patch.object(dash, "ctx", fake),
                         patch.object(config_tab, "ctx", fake)]
        for p in self._patches:
            p.start()
        return fake

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


def _request_from(address):
    """A Flask request context whose peer is ``address``."""
    from flask import Flask
    return Flask(__name__).test_request_context(
        "/_dash-update-component", method="POST",
        environ_base={"REMOTE_ADDR": address})


# --------------------------------------------------------------------------- #
# The view against Dash's form
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", sorted(ORACLE["loader"]))
def test_dash_states_what_the_api_states(name, hold):
    """A tab that follows the service shows in its form what the API's view
    states for the same configuration, field by field, with the view's
    version and source; for a repository-URL source Dash's location field
    takes the view's label, has no folder browser and states the view's
    sentence (CFG-65)."""
    from nanometa_live.viewmodels.configuration import gather_configuration
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    config = _oracle_config(name)
    service = hold(config, source_name="preset-a" if name == "populated" else None)
    startup = _startup_app()
    tab_config, held, snapshot, source, _refresh, _init = _follow(startup)(
        0, None, {"analysis_name": "boot"}, None, False)
    assert held["version"] == service.version
    assert snapshot == tab_config

    view = gather_configuration(config=service.config(), status={}, samples=[],
                                version=service.version,
                                source_name=service.held()[2])
    assert source["name"] == view.source_name
    fields = {fv.key: fv for _g, group in view.groups for fv in group}

    app = _config_app()
    shown = _load_form(app, tab_config)
    sync = get_callback_fn(app, "kraken2-incremental-input",
                           input_contains="processing-mode-input")
    mode = shown["processing-mode-input"]
    held_incremental = sync(mode, shown["kraken2-incremental-input"])[0]
    for spec in FIELDS:
        value = shown[spec.widget]
        fv = fields[spec.key]
        if spec.widget == "kraken2-incremental-input":
            # Dash shows the value the mode holds; the view sends the stored
            # value with the held one in by_mode (Task 7 review, I1).
            held = {s.mode: s.value for s in fv.by_mode}[mode]
            assert (held if held is not None else fv.value_text) == held_incremental
        assert _expected_text(spec, value) == fv.value_text, spec.widget

    # The pipeline location field: label, folder browser and note.
    kinds = get_callback_fn(app, "pipeline-local-path-label.children")
    out = dict(zip(("branch", "local", "label", "browse", "help"),
                   kinds(shown["pipeline-source-type-input"])))
    location = fields["pipeline_local_path"]
    assert _label_text(out["label"]) == location.label
    assert (out["browse"] != {"display": "none"}) is location.browse
    if location.note:
        assert location.note in _label_text(out["help"])
    else:
        assert _label_text(out["help"]) == (location.help or "")


def _label_text(node):
    if node is None:
        return ""
    if isinstance(node, (str, int, float)):
        return str(node)
    if isinstance(node, (list, tuple)):
        return "".join(_label_text(n) for n in node)
    return _label_text(getattr(node, "children", None))


# --------------------------------------------------------------------------- #
# The corrections reach Dash
# --------------------------------------------------------------------------- #

def test_the_corrections_reach_dash(tmp_path, hold):
    """C1 to C12 (and C13) as Dash shows or does them, through the service."""
    from nanometa_live.app.utils.github_branches import FALLBACK_BRANCHES
    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.core.config.parameter_mapping import create_nextflow_params
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    defaults = default_config()
    # C1: the tooltip states the field's default.
    assert f"Default: {defaults['min_reads_for_validation']}." in \
        FIELD_BY_KEY["min_reads_for_validation"].tooltip
    # C7: no removed "Check Interval".
    assert "Check Interval" not in FIELD_BY_KEY["update_interval_seconds"].tooltip
    # C11: the port help says when the port is read.
    assert "--config" in FIELD_BY_KEY["gui_port"].help
    # C4: the fallback branches.
    assert FALLBACK_BRANCHES == ["master", "dev"]

    config = _config(tmp_path)
    service = hold(config)
    app = _config_app()
    apply = _apply(app)
    held = {"version": service.version}

    # C2: a 0 typed into the re-assembly interval reaches the launch as 0.
    form = _form_of(config) | {"assembly_batch_interval": 0}
    out = apply(held, **form)
    assert out[2]["color"] == "success", out[2]
    assert service.config()["assembly_batch_interval"] == 0
    params = create_nextflow_params(dict(service.config(), enable_assembly=True,
                                         processing_mode="realtime"))
    assert params.get("assembly_batch_interval") == 0
    held = out[6]

    # C8: a value the browser bounds is bounded in Python, named by its label.
    out = apply(held, **(_form_of(service.config()) | {"kraken2_hitgroups": 11}))
    assert out[0] is no_update
    assert "Kraken2 minimum hit groups" in out[2]["message"]
    assert service.config()["kraken2_minimum_hit_groups"] != 11

    # C3: an unchanged Apply keeps a repository-URL source as given.
    url = "https://github.com/FOI-Bioinformatics/nanometanf"
    service.adopt_launch(dict(service.config(), pipeline_source=url))
    held = {"version": service.version}
    out = apply(held, **_form_of(service.config()))
    assert out[2]["color"] == "success", out[2]
    assert service.config()["pipeline_source"] == url
    held = out[6]

    # C6: Save sanitises the name, refuses "last-session" and leaves the
    # live configuration alone.
    save = get_callback_fn(app, "notification-trigger.data",
                           input_contains="confirm-save-config")
    before = (service.config(), service.version)
    from nanometa_live.api.config_service import preset_name
    stem, _sentence = preset_name("../Evil/Name")
    toast = save(1, "../Evil/Name")
    assert toast["color"] == "success"
    assert "/" not in stem and service.preset_file(stem)
    assert (service.config(), service.version) == before
    assert save(1, "Last-Session")["color"] == "danger"

    # C5: Load keeps this session's identity keys.
    from nanometa_live.core.config.config_loader import ConfigLoader
    folder = os.path.dirname(service.preset_file(stem))
    ConfigLoader(folder).save_config(
        dict(service.config(), data_dir="/other/machine", offline_mode=True,
             analysis_name="Elsewhere"), "elsewhere.yaml")
    load = get_callback_fn(app, "load-config-modal.is_open",
                           input_contains="load-config-item")
    with ctx_with({"type": "load-config-item", "index": 0}):
        loaded = load([1], json.dumps(["elsewhere"]), held, service.config())
    assert loaded[2]["color"] == "success", loaded[2]
    assert service.config()["analysis_name"] == "Elsewhere"
    assert service.config()["data_dir"] == config["data_dir"]
    assert service.config()["offline_mode"] is False
    held = loaded[8]

    # C9: Reset keeps a derived results folder.
    reset = get_callback_fn(app, "saved-config-snapshot.data",
                            input_contains="reset-config-confirm")
    reset_out = reset(1, held, service.config())
    assert reset_out[1]["color"] == "info"
    assert service.config()["results_output_directory"]
    assert reset_out[0]["results_output_directory"] == \
        service.config()["results_output_directory"]

    # C12: the readiness gate submits the service's configuration.
    from nanometa_live.app.callbacks.readiness import register_readiness
    ready_app = make_callback_app(lambda a: register_readiness(a, MagicMock()))
    gate = get_callback_fn(ready_app, "readiness-recompute-due")
    submitted = []
    readiness = SimpleNamespace(ensure_started=lambda: None,
                                submit=lambda c, e, **k: submitted.append(c))
    with patch("nanometa_live.app.callbacks.readiness.get_readiness_service",
               return_value=readiness), ctx_with("update-interval"):
        with pytest.raises(Exception):
            gate(1, {"analysis_name": "a stale tab"}, None, None, [], None)
    assert submitted == [service.effective_config()]

    # C13: Open Results during a run is refused with the service's sentence.
    from nanometa_live.api.config_service import RUN_ACTIVE_MESSAGE
    service._backend = _backend(running=True, config=service.config())
    nav = make_callback_app(lambda a: __import__(
        "nanometa_live.app.callbacks.navigation", fromlist=["x"]
    ).register_navigation(a, MagicMock()))
    open_results = get_callback_fn(nav, "app-config",
                                   input_contains="confirm-directory-select")
    target = tmp_path / "other"
    target.mkdir()
    before = service.version
    result = open_results(1, str(target), "open-results", service.config())
    assert result[2]["message"] == RUN_ACTIVE_MESSAGE
    assert result[0] is no_update and service.version == before


# --------------------------------------------------------------------------- #
# One writer
# --------------------------------------------------------------------------- #

#: The callbacks that write a tab's ``app-config``, and why each may: all but
#: the named exceptions write what a service operation or the service holds.
SERVICE_WRITERS = {
    ("tabs/config_tab.py", "apply_config_changes"),
    ("tabs/config_tab.py", "reset_config"),
    ("tabs/config_tab.py", "load_selected_config"),
    ("callbacks/startup.py", "follow_config_service"),
    ("callbacks/interval_offline.py", "set_offline_mode"),
    ("callbacks/navigation.py", "select_run_to_view"),
    ("callbacks/navigation.py", "apply_open_results"),
    ("callbacks/start_stop.py", "start_or_prompt_stop"),
    ("callbacks/start_stop.py", "handle_collision_choice"),
    ("callbacks/start_stop.py", "surface_backend_transition"),
    ("tabs/preparation_tab.py", "finalize_import"),
}


def _app_config_writers():
    """(file, function) of every callback under app/ with an app-config
    Output, from the source."""
    found = set()
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for deco in node.decorator_list:
                if 'Output("app-config"' in ast.unparse(deco).replace("'", '"'):
                    found.add((str(path.relative_to(APP)), node.name))
    return found


def test_no_dash_callback_writes_the_configuration_except_through_the_service(
        tmp_path, hold):
    # The watchlist tab's writers of the copy's watchlist block are gone:
    # the copy holds no watchlist (plan 4d, decision 7).
    assert _app_config_writers() == SERVICE_WRITERS
    # The transitional writer of Task 4 is gone with its last caller.
    from nanometa_live.api.config_service import ConfigService
    assert not hasattr(ConfigService, "adopt_tab_config")
    callers = [p for p in (ROOT / "nanometa_live").rglob("*.py")
               if "adopt_tab_config" in p.read_text()]
    assert callers == []

    # Call recording: each Dash operation is a service operation, and no
    # Dash callback writes last-session.yaml or a preset itself.
    config = _config(tmp_path)
    service = hold(config)
    calls = []
    for op in ("apply", "reset", "load_preset", "save_preset", "delete_preset",
               "set_offline", "view_folder"):
        real = getattr(service, op)
        setattr(service, op, (lambda real, op: lambda *a, **k: (
            calls.append(op), real(*a, **k))[1])(real, op))
    app = _config_app()
    with patch("nanometa_live.app.tabs.config_tab_helpers.autosave_session_config",
               side_effect=AssertionError("Dash wrote last-session.yaml")), \
         patch("nanometa_live.app.callbacks.interval_offline.ConfigLoader",
               side_effect=AssertionError("Dash wrote last-session.yaml"),
               create=True):
        out = _apply(app)({"version": service.version}, **_form_of(config))
        held = out[6]
        get_callback_fn(app, "notification-trigger.data",
                        input_contains="confirm-save-config")(1, "kept")
        with ctx_with({"type": "load-config-item", "index": 0}):
            loaded = get_callback_fn(app, "load-config-modal.is_open",
                                     input_contains="load-config-item")(
                [1], json.dumps(["kept"]), held, service.config())
        held = loaded[8]
        with ctx_with({"type": "delete-config-item", "index": 0}):
            get_callback_fn(app, "load-config-list.children",
                            input_contains="delete-config-item")(
                [1], json.dumps(["kept"]))
        get_callback_fn(app, "saved-config-snapshot.data",
                        input_contains="reset-config-confirm")(1, held, service.config())
        from nanometa_live.app.callbacks.interval_offline import register_interval_offline
        offline_app = make_callback_app(
            lambda a: register_interval_offline(a, MagicMock()))
        with patch("nanometa_live.app.app._init_offline_mode"):
            get_callback_fn(offline_app, "app-config",
                            input_contains="offline-mode-toggle")(True, service.config())
        from nanometa_live.app.callbacks.navigation import register_navigation
        nav = make_callback_app(lambda a: register_navigation(a, MagicMock()))
        get_callback_fn(nav, "app-config", input_contains="confirm-directory-select")(
            1, str(tmp_path), "open-results", service.config())
    assert calls == ["apply", "save_preset", "load_preset", "delete_preset",
                     "reset", "set_offline", "view_folder"]


# --------------------------------------------------------------------------- #
# Following
# --------------------------------------------------------------------------- #

def test_a_dash_tab_follows_a_change_made_elsewhere(tmp_path, hold):
    """A tab holding version v follows a change made elsewhere (the API, or
    another tab) on its next polling tick, and at once when the event-stream
    bridge marks its config-version Store; a tick with nothing new is a
    version comparison and writes nothing."""
    config = _config(tmp_path)
    service = hold(config)
    follow = _follow(_startup_app())
    tab, held, *_ = follow(0, None, {}, None, False)
    assert held["version"] == service.version

    # A tick with nothing new.
    from dash.exceptions import PreventUpdate
    with patch.object(service, "effective_config",
                      side_effect=AssertionError("read on a quiet tick")):
        with pytest.raises(PreventUpdate):
            follow(1, held, tab, None, False)

    # A change made elsewhere: the next tick follows it.
    result = service.apply({"negative_control_samples": ["barcode07"]}, service.version)
    assert result.ok
    tab2, held2, snapshot, source, refresh, initialising = follow(2, held, tab, None, False)
    assert tab2["negative_control_samples"] == ["barcode07"]
    assert held2["version"] == service.version
    assert snapshot == tab2, "the dirty baseline moves with the change"
    assert refresh is True, "the form shows the new values"
    assert initialising == {"reloading_from": tab}, (
        "the form is marked as being reloaded from the copy it showed, so a "
        "form-change check before the reload does not save those values as "
        "a draft")

    # The bridge's mark on config.changed brings the same at once; an
    # announcement the tab already holds writes nothing, and so does one
    # whose only news is the watchlist (another tab's toggle): the copy
    # holds no watchlist (plan 4d, decision 7).
    service.apply({"negative_control_samples": ["barcode08"]}, service.version)
    with ctx_with("config-announced"):
        tab3, held3, _snap, source3, _r, _i = follow(2, held2, tab2, source, False,
                                                 announced={"announced": 1})
        assert tab3["negative_control_samples"] == ["barcode08"]
        with pytest.raises(PreventUpdate):
            follow(2, held3, tab3, source, True, announced={"announced": 2})
        from nanometa_live.core.watchlist import watchlist_manager
        manager = MagicMock(_loaded=True)
        manager.export_config.return_value = {"enabled": True, "custom": ["x"]}
        with patch.object(watchlist_manager, "get_watchlist_manager", return_value=manager), \
                pytest.raises(PreventUpdate):
            follow(2, held3, tab3, source, True, announced={"announced": 3})
    assert "watchlist" not in tab3

    # The bridge writes config-announced on config.changed and does not bump
    # sse-tick for it.
    js = (APP / "assets" / "sse_client.js").read_text()
    assert "'config-announced'" in js and "'config-version'" not in js
    refresh = js[js.index("var REFRESH = {"):]
    assert "config.changed" not in refresh[:refresh.index("};")]


def test_a_new_or_reloaded_tab_reads_the_running_configuration(tmp_path, hold):
    """A tab opened or reloaded during a run starts with the boot
    configuration of the static layout and no version; its first call reads
    the service, which holds the launched configuration, so the tab shows
    the run's folders at once. This replaces the two hydration callbacks of
    the old model (round 3 refresh reseed, round-4 H33/H34)."""
    from nanometa_live.app.callbacks import startup

    launched = _config(tmp_path, results_output_directory=str(tmp_path / "runs" / "r1"),
                       negative_control_samples=["barcode12"])
    service = hold(_config(tmp_path), backend=_backend(running=True, config=launched))
    service.adopt_launch(launched)
    boot = _config(tmp_path)
    tab, held, *_ = _follow(_startup_app())(0, None, boot, None, False)
    assert tab["results_output_directory"] == launched["results_output_directory"]
    assert tab["negative_control_samples"] == ["barcode12"]
    assert held["version"] == service.version
    names = {spec["callback"].__wrapped__.__name__
             for spec in _startup_app().callback_map.values()}
    assert "follow_config_service" in names
    assert not {"reseed_config_after_refresh",
                "hydrate_app_config_from_live_run"} & names
    assert not hasattr(startup, "RUNNING_RUN_PATH_KEYS")


def test_dash_start_plans_from_the_service(tmp_path, hold):
    """C10: Dash's Start launches the service's configuration, not the tab's
    copy, and the service then holds what was launched."""
    from nanometa_live.app.callbacks.start_stop import register_start_stop
    from nanometa_live.viewmodels import run_control as rc

    config = _config(tmp_path, analysis_name="From the service")
    backend = _backend()
    backend.start_async.return_value = (True, "Started", 7)
    backend.transition_outcome.return_value = {"config_taken": True}
    service = hold(config, backend=backend)
    app = make_callback_app(lambda a: register_start_stop(a, backend))
    start = get_callback_fn(app, "collision-modal", input_contains="start-stop-button")
    planned = []
    real_plan = rc.plan_start

    def recording_plan(**kwargs):
        planned.append(kwargs["config"])
        return SimpleNamespace(kind="launch", config=kwargs["config"], resume=False,
                               archive=False, outdir="/o", refusal=None,
                               collision=None)
    with patch.object(rc, "plan_start", side_effect=recording_plan):
        out = start(1, None, {"running": False})
    assert real_plan is not recording_plan
    assert planned == [service.effective_config()]
    assert planned[0]["analysis_name"] == "From the service"
    launched = backend.start_async.call_args.kwargs["config"]
    assert launched["analysis_name"] == "From the service"
    assert out[1]["analysis_name"] == "From the service"
    assert service.version.endswith("-0"), "adopting an equal launch changes nothing"


def test_the_readiness_gate_submits_the_services_configuration(tmp_path, hold):
    """C12: every tab submits the one configuration, so two tabs no longer
    overwrite each other's readiness input."""
    from dash.exceptions import PreventUpdate
    from nanometa_live.app.callbacks.readiness import register_readiness

    service = hold(_config(tmp_path))
    app = make_callback_app(lambda a: register_readiness(a, MagicMock()))
    gate = get_callback_fn(app, "readiness-recompute-due")
    submitted = []
    readiness = SimpleNamespace(ensure_started=lambda: None,
                                submit=lambda c, e, **k: submitted.append(c))
    with patch("nanometa_live.app.callbacks.readiness.get_readiness_service",
               return_value=readiness):
        for tab in ({"analysis_name": "tab A"}, {"analysis_name": "tab B"}):
            with ctx_with("update-interval"), pytest.raises(PreventUpdate):
                gate(1, tab, None, None, [], None)
    assert submitted == [service.effective_config()] * 2


def test_an_open_dash_form_marks_its_draft_stale_on_a_new_version(tmp_path, hold):
    """An edit records the version it was made on. When the configuration
    changes elsewhere, the tab's dirty baseline moves to the new one and the
    draft is kept and marked; its Apply is refused with the service's stale
    sentence, changes nothing, and the form is reloaded from the current
    values."""
    from nanometa_live.api.config_service import STALE_MESSAGE
    from nanometa_live.app.utils.config_follow import DRAFT_STALE_NOTE

    config = _config(tmp_path)
    service = hold(config)
    app = _config_app()
    held = {"version": service.version}

    # An edit in this tab: the draft records its version.
    detect = get_callback_fn(app, "config-form-draft", input_contains="batch-chunking-input")
    spec = next(s for k, s in app.callback_map.items()
                if "config-form-draft.data" in k and any(
                    i.get("id") == "batch-chunking-input" for i in s["inputs"]))
    ids = [i["id"] for i in spec["inputs"]]
    form = _load_form(app, config)
    form["analysis-name-input"] = "Edited here"
    modified, _init, draft = detect(*[form[i] for i in ids], config, False, False,
                                    held, None)
    assert modified is True and draft["analysis_name"] == "Edited here"
    mark = get_callback_fn(app, "config-stale-note.children")
    assert not _label_text(mark(draft, held))

    # The configuration changes elsewhere; the tab follows.
    service.apply({"negative_control_samples": ["barcode02"]}, service.version)
    tab, new_held, snapshot, _source, _refresh, _init = _follow(_startup_app())(
        3, held, config, None, False)
    assert snapshot["negative_control_samples"] == ["barcode02"]
    # The draft is kept and marked.
    assert DRAFT_STALE_NOTE in _label_text(mark(draft, new_held))
    # A further edit keeps the version the draft was made on.
    form["analysis-name-input"] = "Edited again"
    _m, _i, draft2 = detect(*[form[i] for i in ids], snapshot, True, False,
                            new_held, draft)
    assert draft2["_version"] == draft["_version"]

    # Its Apply is refused as stale and changes nothing; the form reloads.
    before = (service.config(), service.version)
    kwargs = {kw: form[w] for w, kw in __import__(
        "nanometa_live.app.tabs.config_field_registry",
        fromlist=["x"]).CONFIG_FORM_FIELDS}
    out = _apply(app)(new_held, draft2, False, **kwargs)
    assert out[2]["message"] == STALE_MESSAGE
    assert (service.config(), service.version) == before
    assert out[0]["negative_control_samples"] == ["barcode02"]
    assert out[7] is None and out[8] is True


# --------------------------------------------------------------------------- #
# C14
# --------------------------------------------------------------------------- #

def _controls(tmp_path, hold):
    """Each Dash control as (name, call), registered over one service."""
    from nanometa_live.app.callbacks.interval_offline import register_interval_offline
    from nanometa_live.app.callbacks.navigation import register_navigation
    from nanometa_live.app.callbacks.start_stop import register_start_stop

    config = _config(tmp_path)
    backend = _backend()
    backend.start_async.return_value = (True, "Started", 1)
    backend.stop_async.return_value = (True, "Stopping", 2)
    service = hold(config, backend=backend)
    held = {"version": service.version}
    target = tmp_path / "viewed"
    target.mkdir()
    cfg = _config_app(backend)
    run = make_callback_app(lambda a: register_start_stop(a, backend))
    off = make_callback_app(lambda a: register_interval_offline(a, backend))
    nav = make_callback_app(lambda a: register_navigation(a, backend))
    from nanometa_live.core.config.config_loader import ConfigLoader
    folder = os.path.join(config["data_dir"], "configs")
    ConfigLoader(folder).save_config(dict(config), "preset.yaml")

    def call(app, out, inp, *args, trigger=None):
        fn = get_callback_fn(app, out, input_contains=inp)
        if trigger is None:
            return fn(*args)
        with ctx_with(trigger):
            return fn(*args)
    return service, backend, [
        ("apply", lambda: _apply(cfg)(held, **_form_of(config))),
        ("reset", lambda: call(cfg, "saved-config-snapshot.data", "reset-config-confirm",
                               1, held, config)),
        ("load", lambda: call(cfg, "load-config-modal.is_open", "load-config-item",
                              [1], json.dumps(["preset"]), held, config,
                              trigger={"type": "load-config-item", "index": 0})),
        ("save", lambda: call(cfg, "notification-trigger.data", "confirm-save-config",
                              1, "another")),
        ("delete", lambda: call(cfg, "load-config-list.children", "delete-config-item",
                                [1], json.dumps(["preset"]),
                                trigger={"type": "delete-config-item", "index": 0})),
        ("offline", lambda: call(off, "app-config", "offline-mode-toggle", True, config)),
        ("open results", lambda: call(nav, "app-config", "confirm-directory-select",
                                      1, str(target), "open-results", config)),
        ("open run", lambda: call(nav, "app-config", "open-results-run",
                                  [1], config,
                                  trigger={"type": "open-results-run",
                                           "path": str(target)})),
        ("start", lambda: call(run, "collision-modal", "start-stop-button",
                               1, None, {"running": False})),
        ("decide", lambda: call(run, "collision-modal.is_open", "collision-archive-btn",
                                1, None, None, {"outdir": "/o", "key": "k"}, None,
                                {"running": False}, trigger="collision-archive-btn")),
        ("stop", lambda: call(run, "stop-confirm-modal", "confirm-stop-analysis",
                              1, None, True, trigger="confirm-stop-analysis")),
    ]


def _toasts(result):
    items = result if isinstance(result, (list, tuple)) else [result]
    return [o for o in items if isinstance(o, dict) and "message" in o]


def test_dash_controls_refuse_a_page_from_another_machine(tmp_path, hold):
    from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE
    service, backend, controls = _controls(tmp_path, hold)
    presets = service.presets()
    for name, call in controls:
        before = (service.config(), service.version, service.presets())
        with _request_from(LAN_PEER):
            result = call()
        toasts = _toasts(result)
        assert [t["message"] for t in toasts] == [LOOPBACK_SENTENCE], name
        assert (service.config(), service.version, service.presets()) == before, name
        assert not backend.start_async.called and not backend.stop_async.called, name
    assert service.presets() == presets

    # A loopback peer is unaffected: the change is made.
    for name, call in controls:
        with _request_from("127.0.0.1"):
            result = call()
        assert LOOPBACK_SENTENCE not in [t["message"] for t in _toasts(result)], name


# --------------------------------------------------------------------------- #
# Carried items
# --------------------------------------------------------------------------- #

def test_resolving_the_results_folder_writes_nothing(tmp_path, hold):
    """``derive_results_dir`` resolves this tab's folder and no longer hands
    the tab's copy to the service (the transitional ``adopt_tab_config``
    of Task 4 is gone)."""
    from nanometa_live.app.callbacks.status import register_status
    service = hold(_config(tmp_path))
    before = (service.config(), service.version)
    app = make_callback_app(lambda a: register_status(a, _backend()))
    derive = get_callback_fn(app, "results-dir-path.data")
    assert derive({"main_dir": "/picked"}, None) == "/picked"
    assert (service.config(), service.version) == before


def test_a_load_equal_to_the_held_configuration_still_moves_the_version(tmp_path, hold):
    """N1: a Load names a new source even when it gives the held values (the
    loader stamps a time, so this needs a loader answering the same dict),
    and every page states the source, so the version moves."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.core.config.config_loader import ConfigLoader
    config = _config(tmp_path)
    service = hold(dict(config, results_output_directory=resolve_run_outdir(config)))
    folder = os.path.join(service.config()["data_dir"], "configs")
    ConfigLoader(folder).save_config(dict(service.config()), "same.yaml")
    held, before = service.version, service.config()
    with patch.object(ConfigLoader, "load_config", return_value=dict(before)):
        result = service.load_preset("same", held)
    assert result.ok and result.config == before
    assert result.version != held and result.source_name == "same"


def test_a_save_leaves_the_source_dash_states(tmp_path, hold):
    """N2 and C6: Save writes a preset and changes neither the live
    configuration nor its source; Dash's banner follows the service, so it
    keeps naming where the configuration came from."""
    service = hold(_config(tmp_path), source_name="boot.yaml")
    follow = _follow(_startup_app())
    _tab, held, _snap, source, _r, _i = follow(0, None, {}, None, False)
    assert source["name"] == "boot.yaml"
    save = get_callback_fn(_config_app(), "notification-trigger.data",
                           input_contains="confirm-save-config")
    assert save(1, "Elsewhere")["color"] == "success"
    assert service.held()[2] == "boot.yaml"
    from dash.exceptions import PreventUpdate
    with pytest.raises(PreventUpdate):
        follow(1, held, _tab, source, False)


def test_held_unlisted_choices_reach_dash_through_the_service(tmp_path, hold):
    """A choice the configuration file holds that the form does not list
    (``HELD_CHOICE_KEYS``) is listed as "<value> (from the configuration
    file)" in a tab that follows the service, and an unchanged Apply keeps
    it."""
    from nanometa_live.viewmodels.configuration_fields import FROM_CONFIGURATION_FILE
    service = hold(_config(tmp_path, pipeline_profile="apptainer"))
    tab, held, *_ = _follow(_startup_app())(0, None, {}, None, False)
    app = _config_app()
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    out = load(1, tab, None)
    options = next(o for o in out if isinstance(o, list) and any(
        isinstance(x, dict) and x.get("value") == "apptainer" for x in o))
    assert {"label": f"apptainer {FROM_CONFIGURATION_FILE}",
            "value": "apptainer"} in options
    result = _apply(app)(held, **_form_of(tab))
    assert result[2]["color"] == "success", result[2]
    assert service.config()["pipeline_profile"] == "apptainer"


def test_the_werkzeug_server_makes_a_config_service(monkeypatch):
    """The Werkzeug fallback serves Dash alone; it makes the configuration
    service from the boot configuration and the boot file's name, so the
    Dash callbacks work there too."""
    from nanometa_live.api.config_service import get_config_service
    from nanometa_live.app import __main__ as entry

    ran = []
    app = SimpleNamespace(server=None, run=lambda **kw: ran.append(kw))
    boot = {"analysis_name": "Boot", "data_dir": "/d"}
    entry._run_server(app, host="127.0.0.1", port=8999, debug=True,
                      backend_manager=_backend(), config=boot, serve=None,
                      source_name="boot.yaml")
    service = get_config_service()
    assert ran and service is not None
    assert service.config() == boot and service.held()[2] == "boot.yaml"
    # Its change hook submits the configuration for the readiness check.
    submitted = []
    monkeypatch.setattr(
        "nanometa_live.viewmodels.readiness.get_readiness_service",
        lambda: SimpleNamespace(submit=lambda c, *a, **k: submitted.append(c)))
    entry._run_server(app, host="127.0.0.1", port=8999, debug=True,
                      backend_manager=_backend(), config=boot, serve=None)
    get_config_service().view_folder("/")
    assert submitted and submitted[-1]["main_dir"] == "/"


_NODE_BRIDGE = r'''
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const listeners = {}, writes = [];
const ctx = {
    setTimeout: setTimeout, Date: Date,
    EventSource: function () {
        this.addEventListener = function (t, fn) { listeners[t] = fn; };
    },
    navigator: {locks: {request: function (name, cb) { cb(); }}},
    BroadcastChannel: function () { this.postMessage = function () {}; },
    dash_clientside: {set_props: function (id, props) { writes.push([id, props]); }},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
listeners[process.argv[3]]();
setTimeout(function () { console.log(JSON.stringify(writes)); }, 600);
'''


@pytest.mark.parametrize("event_type,stores", [
    ("config.changed", ["config-announced"]), ("verdict.changed", ["sse-tick"])])
def test_the_bridge_marks_the_config_version_on_config_changed(
        tmp_path, event_type, stores):
    """config.changed writes the tab's config-announced Store (a mark that
    makes follow_config_service read the service), never the config-version
    Store, so the version the tab's copy holds is kept; and no sse-tick. A
    refresh event writes sse-tick only."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "bridge.js"
    harness.write_text(_NODE_BRIDGE)
    out = subprocess.run([node, str(harness), str(APP / "assets" / "sse_client.js"),
                          event_type], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    writes = json.loads(out.stdout)
    assert [store for store, _props in writes] == stores
    if event_type == "config.changed":
        mark = writes[0][1]["data"]
        assert set(mark) == {"announced"}


# --------------------------------------------------------------------------- #
# Fix round 1 of Task 6: the copy keeps its version, content and run state
# --------------------------------------------------------------------------- #

def test_the_bridge_mark_keeps_the_held_version():
    """M2: the follow is brought by its own mark Store; config-version is
    not one of its Inputs and the bridge never writes it, so an edit made
    while the follow's answer is on its way is dated with the held version."""
    app = _startup_app()
    spec = next(s for k, s in app.callback_map.items()
                if "saved-config-snapshot" in k
                and any(i["id"] == "config-announced" for i in s["inputs"]))
    assert [i["id"] for i in spec["inputs"]] == ["update-interval", "config-announced"]
    assert "config-version" in [s_["id"] for s_ in spec["state"]]
    js = (APP / "assets" / "sse_client.js").read_text()
    assert "'config-version'" not in js
    from nanometa_live.app.utils.config_follow import dated_draft
    held = {"version": "abc-3", "running": False, "digest": "d"}
    assert dated_draft({"analysis_name": "x"}, held, None)["_version"] == "abc-3"


def test_a_stale_copy_under_the_current_version_is_followed(tmp_path, hold):
    """M1: a writer that writes back the copy it read, when that read
    preceded a follow, leaves the tab holding the older configuration under
    the current version. The held digest of the copy finds it on the next
    quiet tick. A copy that still carries a watchlist block (written before
    plan 4d) is replaced by the service's, which holds none."""
    service = hold(_config(tmp_path))
    follow = _follow(_startup_app())
    tab, held, *_ = follow(0, None, {}, None, False)
    service.apply({"negative_control_samples": ["barcode05"]}, service.version)
    tab2, held2, *_ = follow(1, held, tab, None, False)
    assert tab2["negative_control_samples"] == ["barcode05"]
    # The late write: the older copy, the current version.
    stale = dict(tab)
    tab3, *_ = follow(2, held2, stale, None, False)
    assert tab3["negative_control_samples"] == ["barcode05"]
    # A watchlist block in the copy moves the digest; the follow drops it.
    tab4, *_ = follow(3, held2, dict(tab2, watchlist={"enabled": False}), None, False)
    assert "watchlist" not in tab4
    assert tab4["negative_control_samples"] == ["barcode05"]


def test_a_run_that_begins_or_ends_without_a_version_move_is_followed(tmp_path, hold):
    """M3: the effective configuration depends on whether a run is active.
    A tab whose stored configuration differs from the launched one follows
    the run's view when the run begins and the stored one when it ends,
    with no version move."""
    launched = _config(tmp_path, analysis_name="Launched",
                       results_output_directory=str(tmp_path / "runs" / "launched"))
    backend = _backend(config=launched)
    service = hold(_config(tmp_path, analysis_name="Stored",
                           results_output_directory=str(tmp_path / "runs" / "stored")),
                   backend=backend)
    follow = _follow(_startup_app())
    tab, held, *_ = follow(0, None, {}, None, False, status={"running": False})
    assert tab["analysis_name"] == "Stored"
    version = service.version
    tab2, held2, *_ = follow(1, held, tab, None, False, status={"running": True})
    assert tab2["analysis_name"] == "Launched" and service.version == version
    tab3, *_ = follow(2, held2, tab2, None, False, status={"running": False})
    assert tab3["analysis_name"] == "Stored"


def test_after_a_run_a_moved_results_folder_survives_quiet_ticks(tmp_path, hold):
    """The guarantee of the removed TestPostRunReconfigurationSurvives: after
    a run has ended, an Apply that moves the results folder for the next run
    is kept by the follow over several quiet ticks (the launched
    configuration persists in the backend after the run)."""
    from dash.exceptions import PreventUpdate
    launched = _config(tmp_path, results_output_directory=str(tmp_path / "runs" / "r1"))
    service = hold(launched, backend=_backend(running=False, config=launched))
    follow = _follow(_startup_app())
    tab, held, *_ = follow(0, None, {}, None, False)
    app = _config_app()
    moved = str(tmp_path / "next")
    out = _apply(app)(held, **(_form_of(tab) | {"results_dir": moved}))
    assert out[2]["color"] == "success", out[2]
    tab, held = out[0], out[6]
    assert tab["results_output_directory"] == moved
    for n in range(1, 4):
        with pytest.raises(PreventUpdate):
            follow(n, held, tab, None, False, status={"running": False})
    assert service.effective_config({"running": False})["results_output_directory"] == moved


def test_the_readiness_gate_reads_the_tabs_status(tmp_path, hold):
    """M5: the gate passes this tab's backend-status to the service; it asks
    the backend for nothing on a tick."""
    from dash.exceptions import PreventUpdate
    from nanometa_live.app.callbacks.readiness import register_readiness
    backend = _backend()
    backend.get_status.side_effect = AssertionError("status read on a tick")
    service = hold(_config(tmp_path), backend=backend)
    app = make_callback_app(lambda a: register_readiness(a, MagicMock()))
    gate = get_callback_fn(app, "readiness-recompute-due")
    submitted = []
    readiness = SimpleNamespace(ensure_started=lambda: None,
                                submit=lambda c, e, **k: submitted.append(c))
    with patch("nanometa_live.app.callbacks.readiness.get_readiness_service",
               return_value=readiness), ctx_with("update-interval"), \
            pytest.raises(PreventUpdate):
        gate(1, {}, None, None, [], None, {"running": False})
    assert submitted == [service.effective_config({"running": False})]


# --------------------------------------------------------------------------- #
# Fix round 2 of Task 6: the Preparation tab's changes go through the service
# --------------------------------------------------------------------------- #

def _prep_app():
    from nanometa_live.app.tabs.preparation_tab import register_preparation_callbacks
    return make_callback_app(register_preparation_callbacks)


def _kraken_db(path):
    os.makedirs(path, exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        Path(path, name).write_bytes(b"x")
    return str(path)


def test_an_imported_bundle_changes_the_services_configuration(tmp_path, hold):
    """The import finalizer holds the bundle's rebased configuration in the
    service (``ConfigService.adopt_import``), which every tab follows, and
    adopts the bundle's watchlist; a failure of that change is stated."""
    from nanometa_live.app.tabs import preparation_tab as prep

    service = hold(_config(tmp_path))
    imported = _config(tmp_path, offline_mode=True, kraken_db="/field/db",
                       analysis_name="Field", data_dir=str(tmp_path / "field"))
    payload = {"_click": 1, "result": {
        "success": True, "imported_config": imported,
        "config_path": str(tmp_path / "field" / "config.yaml")}}
    finalize = get_callback_fn(_prep_app(), "import-result.children",
                               input_contains="import-bundle-result-store")
    before = service.version
    with patch("nanometa_live.app.app._init_offline_mode") as init_off, \
            patch("nanometa_live.core.workflow.bundle_adoption._adopt_bundle_watchlist", return_value=None) as adopt_wl:
        out, tab, held = finalize(payload)
    init_off.assert_called_once_with(True)
    adopt_wl.assert_called_once_with(payload["result"])
    held_config = service.config()
    assert held_config["kraken_db"] == "/field/db" and held_config["offline_mode"] is True
    assert held_config["data_dir"] == str(tmp_path / "field")
    assert held_config["analysis_name"] == "Field"
    assert service.version != before and held["version"] == service.version
    assert tab["kraken_db"] == "/field/db"
    assert service.held()[2] == "config.yaml"

    # A change that fails is stated beside the import's result.
    with patch("nanometa_live.api.config_service.resolve_run_outdir",
               side_effect=RuntimeError("boom")), \
            patch("nanometa_live.app.app._init_offline_mode"), \
            patch("nanometa_live.core.workflow.bundle_adoption._adopt_bundle_watchlist", return_value=None):
        out, tab, held = finalize(dict(payload, _click=2))
    assert "The configuration could not be changed: RuntimeError." in _label_text(out)
    assert tab is no_update and held is no_update


# --------------------------------------------------------------------------- #
# Task 9 fix round 1: no answer discards input the operator has not sent
# --------------------------------------------------------------------------- #

def _callback_spec(app, output, input_contains):
    return next(spec for key, spec in app.callback_map.items()
                if output in key and any(input_contains in i.get("id", "")
                                         for i in spec["inputs"]))


def test_the_form_takes_no_input_while_its_apply_is_answered():
    """Finding A: Dash disables the form's fields (one fieldset) and Apply
    while the Apply is answered, as React does (Task 7 M4)."""
    app = _config_app()
    running = next(c.get("running") or {} for c in app._callback_list
                   if "app-config.data" in c["output"]
                   and "apply-config-request" in str(c["inputs"]))
    assert running.get("running", {}).get("config-form-fields.disabled") is True
    assert running.get("runningOff", {}).get("config-form-fields.disabled") is False
    assert running.get("running", {}).get("apply-config-button.disabled") is True
    from nanometa_live.app.layouts.config_layout import create_config_layout
    from dash import html

    def find(node, wanted):
        if getattr(node, "id", None) == wanted:
            return node
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, str):
                hit = find(child, wanted)
                if hit is not None:
                    return hit
        return None
    fields = find(create_config_layout(), "config-form-fields")
    assert isinstance(fields, html.Fieldset)
    assert find(fields, "analysis-name-input") is not None
    assert find(fields, "pipeline-profile-input") is not None


def test_the_follow_waits_while_this_tabs_apply_is_answered(tmp_path, hold):
    """Finding A: a follow requested while the tab's own Apply is answered
    reloads nothing; the Apply's answer writes the copy and its version."""
    from dash.exceptions import PreventUpdate
    config = _config(tmp_path)
    service = hold(config)
    held = {"version": service.version}
    service.apply({"analysis_name": "Applied here"}, service.version)
    fn = get_callback_fn(_startup_app(), "saved-config-snapshot",
                         input_contains="config-announced")
    with pytest.raises(PreventUpdate):
        fn(3, {"announced": 1}, held, config, None, False, {"running": False}, True)
    # Once the answer is in, the follow does its work as before.
    out = fn(4, {"announced": 2}, held, config, None, False, {"running": False}, False)
    assert out[0]["analysis_name"] == "Applied here"


def test_a_stale_apply_discards_its_draft_for_every_reader(tmp_path, hold):
    """Finding B: a draft whose Apply was refused as stale is discarded, also
    when the form-change check answers after the refusal and writes it back:
    the reload ignores it, no stale note or Modified badge is shown, a new
    edit is dated with the current version, and the next Apply is taken."""
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    config = _config(tmp_path)
    service = hold(config)
    app = _config_app()
    old = {"version": service.version}
    detect = get_callback_fn(app, "config-form-draft", input_contains="batch-chunking-input")
    spec = _callback_spec(app, "config-form-draft.data", "batch-chunking-input")
    ids = [i["id"] for i in spec["inputs"]]
    form = _load_form(app, config)
    form["analysis-name-input"] = "From Dash"
    _m, _i, draft = detect(*[form[i] for i in ids], config, False, False, old, None, None)
    service.apply({"analysis_name": "From v2"}, service.version)

    kwargs = {kw: form[w] for w, kw in CONFIG_FORM_FIELDS}
    fn = get_callback_fn(app, "app-config", input_contains="apply-config-request")
    out = fn({"n": 1}, *[kwargs[kw] for _, kw in CONFIG_FORM_FIELDS], old, draft, False, None)
    refused, new_held = out[9], out[6]
    assert refused == {"version": draft["_version"]}
    # The late form-change answer writes the refused draft back.
    late = draft
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    loaded = dict(zip(_form_order(app), load(True, out[0], late, refused)))
    assert loaded["analysis-name-input"] == "From v2"
    mark = get_callback_fn(app, "config-stale-note.children")
    assert not _label_text(mark(late, new_held, refused))
    status = get_callback_fn(app, "config-modified-badge.style")
    assert status(None, True, late, refused)[2] == {"display": "none"}
    # A new edit is dated with the current version; its Apply is taken.
    form["analysis-name-input"] = "From Dash again"
    _m, _i, fresh = detect(*[form[i] for i in ids], out[4], False, False, new_held,
                           late, refused)
    assert fresh["_version"] == service.version
    kwargs["analysis_name"] = "From Dash again"
    again = fn({"n": 2}, *[kwargs[kw] for _, kw in CONFIG_FORM_FIELDS],
               new_held, late, False, refused)
    assert again[2]["title"] == "Changes Applied"
    assert service.config()["analysis_name"] == "From Dash again"


def test_the_profile_select_keeps_no_value_of_its_own():
    """Finding C: no form control persists its value in the browser; the
    session draft alone restores unsaved edits, compared with the
    configuration (the Modified badge)."""
    from nanometa_live.app.components.config_form import create_config_form

    def walk(node):
        yield node
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, str):
                yield from walk(child)
    persisted = [getattr(n, "id", None) for n in walk(create_config_form())
                 if getattr(n, "persistence", None)]
    assert persisted == []


# --------------------------------------------------------------------------- #
# Final fix wave of plan 4b (final-findings.md)
# --------------------------------------------------------------------------- #

def test_dash_keeps_its_draft_across_the_offline_switch(tmp_path, hold):
    """F-I1 in Dash. An edit made on version v, then the header's offline
    switch (Dash's own callback): the draft is not marked stale, its Apply
    is taken with the typed values, and offline mode stays as switched."""
    from nanometa_live.app.callbacks.interval_offline import register_interval_offline
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    from nanometa_live.app.utils.config_follow import held_for_tab
    config = _config(tmp_path, offline_mode=False)
    service = hold(config)
    app = _config_app()
    tab, held = held_for_tab(service, config)
    spec = _callback_spec(app, "config-form-draft.data", "batch-chunking-input")
    ids = [i["id"] for i in spec["inputs"]]
    detect = get_callback_fn(app, "config-form-draft", input_contains="batch-chunking-input")
    form = _load_form(app, config)
    form["analysis-name-input"] = "Typed before offline"
    _m, _i, draft = detect(*[form[i] for i in ids], tab, False, False, held, None, None)

    off = make_callback_app(lambda a: register_interval_offline(a, _backend()))
    switch = get_callback_fn(off, "config-version", input_contains="offline-mode-toggle")
    with patch("nanometa_live.app.app._init_offline_mode"):
        tab2, _toast, held2 = switch(True, tab)
    assert held2["version"] != held["version"]
    mark = get_callback_fn(app, "config-stale-note.children")
    assert not _label_text(mark(draft, held2, None))

    kwargs = {kw: form[w] for w, kw in CONFIG_FORM_FIELDS}
    fn = get_callback_fn(app, "app-config", input_contains="apply-config-request")
    out = fn({"n": 1}, *[kwargs[kw] for _, kw in CONFIG_FORM_FIELDS], held2, draft,
             False, None)
    assert out[2]["title"] == "Changes Applied", out[2]
    assert service.config()["analysis_name"] == "Typed before offline"
    assert service.config()["offline_mode"] is True


def test_a_late_form_check_after_ones_own_apply_is_not_a_stale_draft(tmp_path, hold):
    """S-m2. A form-change check that answers after this tab's successful
    Apply writes the applied values back as a draft dated with the version
    before the Apply: it is discarded (no stale note, no Modified badge), and
    the next edit's Apply is taken, not refused "changed elsewhere"."""
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    from nanometa_live.app.utils.config_follow import held_for_tab
    config = _config(tmp_path)
    service = hold(config)
    app = _config_app()
    tab, held = held_for_tab(service, config)
    spec = _callback_spec(app, "config-form-draft.data", "batch-chunking-input")
    ids = [i["id"] for i in spec["inputs"]]
    detect = get_callback_fn(app, "config-form-draft", input_contains="batch-chunking-input")
    form = _load_form(app, config)
    form["analysis-name-input"] = "Applied here"
    _m, _i, draft = detect(*[form[i] for i in ids], tab, False, False, held, None, None)
    kwargs = {kw: form[w] for w, kw in CONFIG_FORM_FIELDS}
    fn = get_callback_fn(app, "app-config", input_contains="apply-config-request")
    out = fn({"n": 1}, *[kwargs[kw] for _, kw in CONFIG_FORM_FIELDS], held, draft,
             False, None)
    assert out[2]["title"] == "Changes Applied"
    new_held, marker = out[6], out[9]
    # The late answer: computed with the pre-Apply States, it lands after
    # the Apply's outputs (as set_props would replay it).
    _m, _i, late = detect(*[form[i] for i in ids], tab, True, False, held, draft, None)
    assert late and late["_version"] == held.get("edit_version", held["version"])
    mark = get_callback_fn(app, "config-stale-note.children")
    assert not _label_text(mark(late, new_held, marker))
    status = get_callback_fn(app, "config-modified-badge.style")
    assert status(None, True, late, marker)[2] == {"display": "none"}
    form["analysis-name-input"] = "Applied again"
    _m, _i, fresh = detect(*[form[i] for i in ids], out[4], False, False, new_held,
                           late, marker)
    assert fresh["_version"] == new_held.get("edit_version", new_held["version"])
    kwargs["analysis_name"] = "Applied again"
    again = fn({"n": 2}, *[kwargs[kw] for _, kw in CONFIG_FORM_FIELDS],
               new_held, late, False, marker)
    assert again[2]["title"] == "Changes Applied", again[2]
    assert service.config()["analysis_name"] == "Applied again"


def test_an_announcement_that_comes_with_a_tick_is_followed(tmp_path, hold):
    """S-m1. The bridge's ``config-announced`` mark and an interval tick fire
    the follow together, with the interval named by ``ctx.triggered_id``:
    the announced change is followed (``debounce.triggered_by``), and the
    copy carries no watchlist (plan 4d, decision 7)."""
    import dash
    from nanometa_live.app.utils.config_follow import held_for_tab
    config = _config(tmp_path)
    service = hold(config)
    tab, held = held_for_tab(service, config)
    source = __import__("nanometa_live.app.utils.config_follow",
                        fromlist=["x"]).source_info(service)
    follow = _follow(_startup_app())
    both = MagicMock(triggered_id="update-interval",
                     triggered_prop_ids={"update-interval.n_intervals": "update-interval",
                                         "config-announced.data": "config-announced"})
    assert service.apply({"negative_control_samples": ["barcode09"]},
                         service.version).ok
    with patch.object(dash, "ctx", both):
        out = follow(5, held, tab, source, False, announced={"announced": 4})
    assert out[0]["negative_control_samples"] == ["barcode09"]
    assert "watchlist" not in out[0]


# --------------------------------------------------------------------------- #
# The owner's answer of 2026-12-03: an empty genome storage stays empty
# (CFG-04)
# --------------------------------------------------------------------------- #

def _visualization_config(tmp_path):
    """The configuration a visualization-mode boot builds without --config
    (``app/__main__._build_visualization_config``): no genome storage."""
    results = str(tmp_path / "results")
    return {"data_dir": str(tmp_path / "data"), "project_dir": str(tmp_path / "project"),
            "main_dir": results, "results_output_directory": results,
            "visualization_only": True}


def test_cfg04_the_form_shows_an_absent_genome_storage_empty(tmp_path):
    """The field shows the configuration's value; with none it is empty and
    the placeholder names the default (no data folder is filled in)."""
    from nanometa_live.viewmodels.configuration import form_values, gather_configuration
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    config = _visualization_config(tmp_path)
    assert form_values(config)["genome-cache-dir-input"] == ""
    view = gather_configuration(config=config, status={}, samples=[], version="v1")
    field = next(fv for _g, fields in view.groups for fv in fields
                 if fv.key == "genome_cache_dir")
    spec = next(s for s in FIELDS if s.key == "genome_cache_dir")
    assert field.value_text == ""
    assert spec.placeholder == "Path to genome cache (default: the data directory)"
    # A configured folder is shown as it is.
    held = dict(config, genome_cache_dir=str(tmp_path / "genomes"))
    assert form_values(held)["genome-cache-dir-input"] == str(tmp_path / "genomes")


def test_cfg04_a_fresh_visualization_page_is_not_modified(tmp_path):
    """Dash's form loaded from a visualization-mode configuration, unedited,
    is not Modified: the dirty check compares the loader's values with the
    snapshot the page holds."""
    app = _config_app()
    config = _visualization_config(tmp_path)
    loaded = _load_form(app, config)
    spec = next(s for k, s in app.callback_map.items()
                if "config-modified.data" in k
                and any(i.get("id") == "genome-cache-dir-input" for i in s["inputs"]))
    detect = spec["callback"].__wrapped__
    args = [loaded.get(i["id"]) for i in spec["inputs"]]
    dirty, _initialized, draft = detect(*args, config, False, False, None, None, None)
    assert dirty is False and draft is None


def test_cfg04_apply_with_the_field_empty_writes_no_path(tmp_path, hold):
    """An Apply with the storage field empty writes no path: the key is
    empty, so the default applies where it is used."""
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    held_config = {k: v for k, v in _config(tmp_path).items() if k != "genome_cache_dir"}
    service = hold(held_config)
    form = _form_of(held_config)
    keyword = next(s.form_keyword for s in FIELDS if s.key == "genome_cache_dir")
    assert form[keyword] == ""
    out = _apply(_config_app())({"version": service.version}, **form)
    assert out[2]["color"] == "success", out[2]
    assert not service.config().get("genome_cache_dir")


def test_cfg04_clearing_a_stored_genome_storage_returns_it_to_the_default(tmp_path, hold):
    """Round-3 review M3: empty means the default, so an Apply with the field
    cleared stores no folder (the old keep rule made a configured folder
    come back)."""
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    config = _config(tmp_path, genome_cache_dir=str(tmp_path / "old_genomes"))
    service = hold(config)
    form = _form_of(config)
    keyword = next(s.form_keyword for s in FIELDS if s.key == "genome_cache_dir")
    assert form[keyword] == str(tmp_path / "old_genomes")
    form[keyword] = ""
    out = _apply(_config_app())({"version": service.version}, **form)
    assert out[2]["color"] == "success", out[2]
    assert not service.config().get("genome_cache_dir")


def test_a_check_between_the_follow_and_the_reload_saves_no_draft(tmp_path, hold):
    """The follow moves the dirty baseline before the form is reloaded. A
    form-change check that runs in between sees the form's previous values
    against the new baseline; it must not save them as a draft, which the
    reload would lay over the new configuration (traced 2026-12-14 in the
    browser test ``test_a_v2_apply_reaches_a_dash_tab``: the Dash tab kept
    the previous Apply's run name). An edit typed meanwhile is still an
    edit: it is marked Modified and saved (CI of PR #104,
    ``test_an_edit_typed_while_a_dash_apply_is_answered_is_kept``)."""
    config = _config(tmp_path)
    service = hold(config)
    follow = _follow(_startup_app())
    tab, held, *_ = follow(0, None, {}, None, False)
    assert service.apply({"analysis_name": "Changed elsewhere"}, service.version).ok
    _tab2, held2, snapshot, _source, _refresh, mark = follow(
        1, held, tab, None, False)
    assert snapshot["analysis_name"] == "Changed elsewhere"
    assert mark == {"reloading_from": tab}

    app = _config_app()
    detect = get_callback_fn(app, "config-form-draft.data",
                             input_contains="batch-chunking-input")
    spec = next(s for k, s in app.callback_map.items()
                if "config-form-draft.data" in k and any(
                    i.get("id") == "batch-chunking-input" for i in s["inputs"]))
    ids = [i["id"] for i in spec["inputs"]]

    def check(form):
        return detect(*[form[i] for i in ids], snapshot, False, mark,
                      held2, None, None)

    # The form still shows the copy before the follow: nothing is saved and
    # the mark stays for the next such check.
    before = _load_form(app, tab)
    assert check(before) == (no_update, no_update, no_update)
    # The reloaded form: compared, not modified, and the mark ends.
    modified, ended, draft = check(_load_form(app, snapshot))
    assert (modified, ended, draft) == (False, False, None)
    # An edit typed before the reload: compared, Modified, saved.
    edited = dict(before, **{"analysis-name-input": "Typed after"})
    modified, ended, draft = check(edited)
    assert modified is True and ended is False
    assert draft["analysis_name"] == "Typed after"


def test_an_edit_typed_before_the_loaders_check_is_marked_modified(tmp_path, hold):
    """After an Apply the form loader reloads the form and marks it as
    loaded, so the check its values set off does not flag them Modified.
    That mark was a bare True, consumed by whichever check came next: an
    edit typed before the loader's own check had been answered was checked
    with the mark still set, kept, and not marked Modified (CI of PR #104,
    ``test_an_edit_typed_while_a_dash_apply_is_answered_is_kept``, failed in
    two of four runs). The mark names the configuration loaded, and only a
    form that shows it is passed over."""
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS

    config = _config(tmp_path)
    hold(config)
    app = _config_app()
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    mark = load(1, config, None)[len(CONFIG_FORM_FIELDS)]
    assert mark  # the loaded form's own check is passed over
    detect = get_callback_fn(app, "config-form-draft.data",
                             input_contains="batch-chunking-input")
    spec = next(s for k, s in app.callback_map.items()
                if "config-form-draft.data" in k and any(
                    i.get("id") == "batch-chunking-input" for i in s["inputs"]))
    ids = [i["id"] for i in spec["inputs"]]

    def check(form):
        return detect(*[form[i] for i in ids], config, False, mark,
                      None, None, None)

    loaded = _load_form(app, config)
    modified, ended, draft = check(loaded)
    assert (modified, ended, draft) == (no_update, False, no_update)
    edited = dict(loaded, **{"analysis-name-input": "Typed after"})
    modified, ended, draft = check(edited)
    assert modified is True and ended is False
    assert draft["analysis_name"] == "Typed after"
