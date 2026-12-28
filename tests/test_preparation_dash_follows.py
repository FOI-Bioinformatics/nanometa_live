"""An open Dash tab shows the last stage records and follows a preparation
change made elsewhere (plan 4e, Task 11b; ruling R14).

The records file ``<project state>/preparation_results.json`` holds each
stage's last record whichever process wrote it (design decision D2). Dash's
Run Preparation card lists the eight stages with their last level and
sentence, "Not run" for a stage without a record, in the colours of the
Run Preparation banner (Task 6). A main-process gate on the polling tick
(and on a job's end announced by the event stream) compares the records
file's and the genome metadata file's stamps with the ones this tab last
saw, held in the tab's ``preparation-seen`` Store; when one moved, the main
process follows (``after_preparation``) and the Store that the genome
statistics, the readiness gate and the records area follow is bumped. A
quiet tick is two ``os.stat`` calls.
"""

import ast
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import preparation_records as records
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, make_record)
from nanometa_live.core.workflow.preparation_state import (
    busy_sentence, preparation_lock, write_record)
from tests.dash_test_utils import ctx_with, get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FOLLOW_MODULE = ROOT / "nanometa_live" / "app" / "tabs" / "preparation_follow.py"
AFTER = "nanometa_live.core.taxonomy.live_mappings.after_preparation"


def _config(tmp_path):
    return {"data_dir": str(tmp_path / "data"),
            "project_dir": str(tmp_path / "proj"),
            "kraken_db": str(tmp_path / "db")}


def _paths(config):
    return NanometaPaths.from_config(config)


def _metadata(config):
    path = _paths(config).data_dir / "genome_metadata.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _text(component):
    out = []

    def walk(node):
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
        elif node is not None:
            children = getattr(node, "children", None)
            if children is not None:
                walk(children)

    walk(component)
    return " ".join(out)


def _find(component, predicate):
    found = []

    def walk(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
            return
        if node is None or isinstance(node, str):
            return
        if predicate(node):
            found.append(node)
        walk(getattr(node, "children", None))

    walk(component)
    return found


def _app():
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)
    return make_callback_app(register_preparation_callbacks)


def _render(app):
    return get_callback_fn(app, "prep-last-records.children")


def _gate(app):
    return get_callback_fn(app, "preparation-seen.data",
                           input_contains="update-interval")


def _stage_items(area):
    """The list item of each stage, by the stage's label."""
    items = _find(area, lambda n: getattr(n, "id", None) is not None
                  and isinstance(n.id, dict)
                  and n.id.get("type") == "prep-last-record")
    return {item.id["stage"]: item for item in items}


# --------------------------------------------------------------------------- #
# The records area
# --------------------------------------------------------------------------- #

def test_the_run_preparation_card_shows_the_last_records_from_the_file(tmp_path):
    """Records written by another process (a /v2 job, the command line): a
    freshly rendered Dash tab states each stage's last level and sentence in
    the Run Preparation card, in the banner's colours; a stage without a
    record says "Not run"."""
    from nanometa_live.app.tabs.preparation_stage_runs import LEVEL_COLOURS
    from nanometa_live.viewmodels.preparation_texts import LEVEL_LABELS, NOT_RUN

    config = _config(tmp_path)
    state = _paths(config).project_state
    written = {
        PrepStage.VERIFY_DB: make_record(PrepStage.VERIFY_DB, "done",
                                         "The database holds every file."),
        PrepStage.DOWNLOAD_GENOMES: records.genomes_with_failures(
            1, 2, ["Yersinia pestis"]),
        PrepStage.CACHE_TAXONOMY: records.failed(PrepStage.CACHE_TAXONOMY,
                                                 "disk full"),
    }
    for record in written.values():
        write_record(state, record)

    area, button, title, seen = _render(_app())(None, "watchlist-tab", config)

    items = _stage_items(area)
    assert set(items) == {s.value for s in PrepStage}
    for stage in PrepStage:
        item = items[stage.value]
        text = _text(item)
        assert STAGE_LABELS[stage] in text
        badges = _find(item, lambda n: type(n).__name__ == "Badge")
        assert len(badges) == 1, stage
        record = written.get(stage)
        if record is None:
            assert NOT_RUN in _text(badges[0]), stage
            assert badges[0].color == "secondary"
        else:
            assert LEVEL_LABELS[record.level] in _text(badges[0])
            assert badges[0].color == LEVEL_COLOURS[record.level]
            assert record.sentence in text
            for detail in record.details:
                assert detail in text
    # Nothing runs: the button reads Start Preparation. A first render
    # keeps no stamps: the gate's first tick follows what is on disk.
    assert "Start Preparation" in _text(button)
    assert title is None
    assert seen == {"busy": None}


def test_a_hidden_tab_switch_renders_nothing_and_a_follow_renders(tmp_path):
    config = _config(tmp_path)
    render = _render(_app())
    with ctx_with("tabs"), pytest.raises(PreventUpdate):
        render(None, "dashboard-tab", config)
    with ctx_with("genome-download-complete"):
        area, *_rest = render("2026-12-04T10:00:00", "dashboard-tab", config)
    assert set(_stage_items(area)) == {s.value for s in PrepStage}


# --------------------------------------------------------------------------- #
# The follow gate
# --------------------------------------------------------------------------- #

def test_an_open_dash_tab_follows_a_change_made_elsewhere(tmp_path):
    """The records file or the genome metadata changes with no Dash action:
    the next tick makes the main process follow and bumps the Store the
    genome statistics, the readiness gate and the records area follow; a
    tick with nothing changed bumps nothing."""
    config = _config(tmp_path)
    app = _app()
    render, gate = _render(app), _gate(app)
    *_r, seen = render(None, "watchlist-tab", config)

    with patch(AFTER) as after:
        with pytest.raises(PreventUpdate):
            gate(1, None, seen, config)
        after.assert_not_called()

        # A /v2 job writes a record.
        write_record(_paths(config).project_state,
                     make_record(PrepStage.VERIFY_DB, "done", "Database checked."))
        new_seen, bumped, *_maps = gate(2, None, seen, config)
        assert bumped
        assert new_seen["records"] != seen.get("records")
        after.assert_called_once()
        assert after.call_args.args[0]["data_dir"] == config["data_dir"]

        # The Store that genome stats, readiness and the records area follow
        # is the one bumped.
        outputs = [k for k in app.callback_map if "preparation-seen.data" in k
                   and "update-interval" in str(app.callback_map[k]["inputs"])]
        assert len(outputs) == 1 and "genome-download-complete.data" in outputs[0]

        # The records area renders the new record from the bump.
        with ctx_with("genome-download-complete"):
            area, *_r, seen = render(bumped, "watchlist-tab", config, new_seen)
        assert "Database checked." in _text(area)

        after.reset_mock()
        with pytest.raises(PreventUpdate):
            gate(3, None, seen, config)
        after.assert_not_called()

        # A genome downloaded elsewhere moves the metadata file.
        _metadata(config).write_text('{"1392": {}}')
        new_seen, bumped, *_maps = gate(4, None, seen, config)
        assert bumped and new_seen["genomes"] != seen["genomes"]
        after.assert_called_once()

        # A job's end announced by the event stream asks at once.
        after.reset_mock()
        seen = new_seen
        write_record(_paths(config).project_state,
                     make_record(PrepStage.BUILD_INDEX, "done", "Index built."))
        new_seen, bumped, *_maps = gate(4, {"announced": 1}, seen, config)
        assert bumped
        after.assert_called_once()


def test_a_tab_switch_does_not_swallow_a_change_made_elsewhere(tmp_path):
    """A record written elsewhere, then a switch to the Watchlist tab before
    the next tick: the switch renders the new record but keeps the stamps
    the gate compares, so the next tick still follows (after_preparation,
    the Store bumped). Only a render brought by a follow advances them."""
    config = _config(tmp_path)
    app = _app()
    render, gate = _render(app), _gate(app)
    *_r, seen = render(None, "watchlist-tab", config)
    write_record(_paths(config).project_state,
                 make_record(PrepStage.GENERATE_MAPPINGS, "done",
                             "Mapped elsewhere."))
    with ctx_with("tabs"):
        area, *_r, seen = render(None, "watchlist-tab", config, seen)
    assert "Mapped elsewhere." in _text(area)
    with patch(AFTER) as after:
        new_seen, bumped, *_maps = gate(2, None, seen, config)
    assert bumped
    after.assert_called_once()
    # The follow's render advances them; the next tick is quiet.
    with ctx_with("genome-download-complete"):
        *_r, seen = render(bumped, "watchlist-tab", config, new_seen)
    with patch(AFTER) as after, pytest.raises(PreventUpdate):
        gate(3, None, seen, config)
    after.assert_not_called()


def test_a_page_load_with_records_on_disk_follows_once(tmp_path):
    """The first render of a page keeps no stamps: the first tick follows
    what is on disk once, and the next is quiet."""
    config = _config(tmp_path)
    write_record(_paths(config).project_state,
                 make_record(PrepStage.VERIFY_DB, "done", "Database checked."))
    app = _app()
    render, gate = _render(app), _gate(app)
    *_r, seen = render(None, "watchlist-tab", config, None)
    assert "records" not in seen
    with patch(AFTER) as after:
        new_seen, bumped, *_maps = gate(1, None, seen, config)
    assert bumped
    after.assert_called_once()
    with ctx_with("genome-download-complete"):
        *_r, seen = render(bumped, "watchlist-tab", config, new_seen)
    with patch(AFTER) as after, pytest.raises(PreventUpdate):
        gate(2, None, seen, config)
    after.assert_not_called()


def test_a_follow_gives_this_tab_the_mappings_in_use(tmp_path, monkeypatch):
    """A stage run elsewhere built the mappings, and the load that made them
    live answered that caller (the /v2 job's ``after_preparation``): this
    tab's polling tick finds nothing changed, so the follow gate gives the
    tab's three mapping Stores the collection in use. A move of the genome
    metadata alone leaves them as they are."""
    from dash import no_update
    from nanometa_live.app.callbacks import startup
    from nanometa_live.core.taxonomy import live_mappings, taxid_mapping
    from unittest.mock import MagicMock

    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(tmp_path / "project"))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k" * 1024)
    live_mappings.forget_loaded_mappings()
    previous = taxid_mapping.get_mapping_collection()
    try:
        collection = taxid_mapping.TaxidMappingCollection(
            database_path=str(db),
            database_hash=taxid_mapping.get_database_hash(str(db)))
        collection.total_entries = 3
        collection.save(str(taxid_mapping.get_mapping_cache_path(str(db))))
        config = _config(tmp_path)
        app = _app()
        *_r, seen = _render(app)(None, "watchlist-tab", config)

        # Elsewhere: the stage writes its record and the job's follower
        # loads the mappings in this process.
        write_record(_paths(config).project_state,
                     make_record(PrepStage.GENERATE_MAPPINGS, "done", "Mapped."))
        loaded = live_mappings.load_live_mappings(str(db))
        assert loaded is not None
        tick_app = make_callback_app(
            lambda a: startup.register_startup(a, MagicMock()))
        tick = get_callback_fn(tick_app, "taxmap-collection",
                               input_contains="update-interval")
        assert tick(1, config, None) == (no_update,) * 3

        new_seen, bumped, *maps = _gate(app)(1, None, seen, config)
        assert maps == list(loaded)

        # Only the genome metadata moved: the mapping Stores stay.
        _metadata(config).write_text("{}")
        _s, _b, *maps = _gate(app)(2, None, new_seen, config)
        assert maps == [no_update] * 3
    finally:
        live_mappings.forget_loaded_mappings()
        taxid_mapping.set_mapping_collection(previous)


def test_the_follow_gate_is_main_process_and_cheap(tmp_path, monkeypatch):
    """Not a background callback; a quiet tick is two os.stat calls (the
    records file and the genome metadata file), reads no record and asks
    nobody for the lock."""
    tree = ast.parse(FOLLOW_MODULE.read_text())
    gates = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
             and n.name == "follow_preparation_elsewhere"]
    assert len(gates) == 1
    for deco in gates[0].decorator_list:
        assert "background" not in ast.unparse(deco)

    config = _config(tmp_path)
    write_record(_paths(config).project_state,
                 make_record(PrepStage.VERIFY_DB, "done", "Database checked."))
    _metadata(config).write_text("{}")
    app = _app()
    render, gate = _render(app), _gate(app)
    *_r, seen = render(None, "watchlist-tab", config)
    # The page's first tick follows what is on disk; its render settles.
    with patch(AFTER):
        seen, bumped, *_maps = gate(4, None, seen, config)
    with ctx_with("genome-download-complete"):
        *_r, seen = render(bumped, "watchlist-tab", config, seen)

    from nanometa_live.core.workflow import preparation_state
    calls = []
    real_stat = os.stat

    def counting(path, *a, **kw):
        calls.append(str(path))
        return real_stat(path, *a, **kw)

    monkeypatch.setattr(os, "stat", counting)
    with patch.object(preparation_state, "read_records",
                      side_effect=AssertionError("read on a quiet tick")), \
            patch.object(preparation_state, "current_holder",
                         side_effect=AssertionError("lock read on a quiet tick")), \
            patch(AFTER, side_effect=AssertionError("followed a quiet tick")):
        with pytest.raises(PreventUpdate):
            gate(5, None, seen, config)
    assert len(calls) <= 2, calls
    assert sorted(Path(c).name for c in calls) == [
        "genome_metadata.json", "preparation_results.json"]


def test_a_running_preparation_elsewhere_is_stated(tmp_path):
    """While another holder holds the preparation lock, Dash's card states
    it with the busy sentence and the Start Preparation button reads that a
    preparation is running; when the holder is gone, the next tick brings
    the card back. The server-side refusal is unchanged."""
    from nanometa_live.app.tabs import preparation_stage_runs as stage_runs

    config = _config(tmp_path)
    app = _app()
    render, gate = _render(app), _gate(app)
    data_dir = _paths(config).data_dir
    sentence = busy_sentence("v2", "Run All")
    with preparation_lock(data_dir, "v2", "Run All"):
        area, button, title, seen = render(None, "watchlist-tab", config)
        assert sentence in _text(area)
        assert "Preparation running" in _text(button)
        assert title == sentence
        assert seen["busy"] == sentence
        # Still held: a tick changes nothing.
        with pytest.raises(PreventUpdate):
            gate(1, None, seen, config)
        # The refusal is the lock's, as before.
        run = stage_runs.run_stages(config, [PrepStage.VERIFY_DB],
                                    what="Run Preparation")
        assert run.busy == sentence and run.records == []
    # The holder is gone and nothing else moved: the tick still re-renders.
    with patch(AFTER) as after:
        new_seen, bumped, *_maps = gate(2, None, seen, config)
    assert bumped
    after.assert_not_called()
    with ctx_with("genome-download-complete"):
        area, button, title, seen = render(bumped, "watchlist-tab", config)
    assert sentence not in _text(area)
    assert "Start Preparation" in _text(button) and title is None
    assert seen["busy"] is None


def test_the_records_area_replaces_the_static_stage_list():
    """The card's stage list is the records area: its first paint names the
    eight stages (F13) and the renderer replaces it."""
    from nanometa_live.app.layouts.preparation_layout import (
        build_run_preparation_card)
    card = build_run_preparation_card()
    areas = _find(card, lambda n: getattr(n, "id", None) == "prep-last-records")
    assert len(areas) == 1
    text = _text(areas[0])
    for label in STAGE_LABELS.values():
        assert label in text


# --------------------------------------------------------------------------- #
# The event stream announces a job's end
# --------------------------------------------------------------------------- #

def test_a_job_end_writes_the_job_announced_store(tmp_path):
    """job.done (a /v2 preparation, genome download or import that ended)
    writes the tab's job-announced Store, which the follow gate takes; it
    bumps no sse-tick, and job.progress writes nothing."""
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    asset = ROOT / "nanometa_live" / "app" / "assets" / "sse_client.js"
    harness = tmp_path / "relay.js"
    harness.write_text(_HARNESS)
    for event_type, written in (("job.done", ["job-announced"]),
                                ("job.progress", [])):
        out = subprocess.run([node, str(harness), str(asset), event_type],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        assert json.loads(out.stdout) == written, event_type


_HARNESS = r'''
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[2], "utf8");
const type = process.argv[3];
const listeners = {}, written = [];
const ctx = {
    setTimeout: setTimeout, Date: Date,
    EventSource: function () {
        this.addEventListener = function (t, fn) { listeners[t] = fn; };
    },
    navigator: {locks: {request: function (name, cb) { cb(); }}},
    BroadcastChannel: function () { this.postMessage = function () {}; },
    dash_clientside: {set_props: function (id) { written.push(id); }},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
listeners[type]();
setTimeout(function () { console.log(JSON.stringify(written)); }, 600);
'''


def test_a_render_from_a_dash_action_does_not_advance_the_stamps(tmp_path):
    """A Dash action that bumps ``genome-download-complete`` without a follow
    (the one-row download's worker) changed the metadata file: the render it
    brings keeps the stamps, so the gate follows the change on its next tick
    (final review of plan 4e, A-m2). Only the gate writes the stamps."""
    config = _config(tmp_path)
    app = _app()
    render, gate = _render(app), _gate(app)
    *_r, seen = render(None, "watchlist-tab", config)
    with pytest.raises(PreventUpdate):
        gate(1, None, seen, config)
    _metadata(config).write_text('{"4005020": {}}')
    with ctx_with("genome-download-complete"):
        *_r, after_render = render("t", "watchlist-tab", config, seen)
    assert after_render.get("genomes") == seen.get("genomes") is None
    with patch(AFTER) as after:
        new_seen, bumped, *_m = gate(2, None, after_render, config)
    assert bumped
    after.assert_called_once()
    assert new_seen["genomes"] is not None


def test_the_one_row_download_announces_its_end(tmp_path):
    """The one-row download's worker announces its end, so the main
    process follows the genome it fetched at once (A-m2); a refused start
    announces nothing."""
    from nanometa_live.app.tabs import preparation_tab as prep

    app = _app()
    spec = next(s for s in app.callback_map.values()
                if [f'{i["id"]}.{i["property"]}' for i in s["inputs"]]
                == ["genome-download-single-request.data"] and s.get("background"))
    worker = spec["callback"].__wrapped__
    manager = MagicMock()
    manager.download_genomes_batch.return_value = {562: "/g/562.fasta"}
    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
               return_value=manager), \
            patch.object(prep, "announce_finished") as announced, \
            patch.object(prep.stage_runs, "locked",
                         side_effect=lambda _c, _w, work, _r: work()):
        worker({"taxid": 562, "n": 1}, [{"taxid": 562, "name": "E. coli"}], {})
    announced.assert_called_once_with("Download one genome")

    def refuse(_c, _w, _work, refused):
        return refused("busy")

    with patch.object(prep, "announce_finished") as announced, \
            patch.object(prep, "_set_busy_toast", create=True), \
            patch.object(prep.stage_runs, "locked", side_effect=refuse), \
            pytest.raises(PreventUpdate):
        worker({"taxid": 562, "n": 1}, [], {})
    announced.assert_not_called()
