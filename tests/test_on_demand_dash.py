"""Dash's on-demand validation dialog (plan 4g, Task 10; design decisions 10
to 14, 17 and 20).

Opening it and Start ask the question the ``/v2`` route asks, in the
application's process, and state its refusals. The background worker holds
the validation lock as ``dash`` and gets the organism, its watched entry and
the database profile from the request. Cancel is a request the validation
answers by ending its Nextflow; Close leaves it running and says so; an
application that stops asks its validation to cancel.

The engine is the real one; its ``nextflow`` is a child process that runs
nothing (``tests/on_demand_rig.py``).
"""

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from unittest.mock import MagicMock, patch

import dash
import psutil
import pytest
import requests
from dash import no_update
from dash.exceptions import PreventUpdate

from nanometa_live.app.tabs.on_demand_dialog import READY
from nanometa_live.core.workflow import on_demand_validator as engine
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.run_lock import open_locked
from nanometa_live.core.workflow.validation_lock import (
    ask_cancel, running_validation, validation_lock)
from nanometa_live.viewmodels import on_demand as words
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_api_on_demand import (
    CANCELLED, MALLEI, NAME, NODE, PSEUDOMALLEI, _until, rig)  # noqa: F401 (a fixture)
from tests.test_api_preparation_writes import (
    LAN_PEER, rig_factory)  # noqa: F401 (the fixture ``rig`` needs)
from tests.test_configuration_dual_rendering import _request_from

pytestmark = [pytest.mark.callback,
              pytest.mark.skipif(os.name == "nt", reason="POSIX only")]

LOOPBACK = "127.0.0.1"
MODAL, TARGET = "on-demand-validation-modal", "on-demand-validation-target"
REQUEST, MINE = "on-demand-validation-request", "on-demand-validation-mine"
FINISHED, FOLLOW = "on-demand-validation-finished", "on-demand-validation-follow"
START, CANCEL = "start-on-demand-validation", "cancel-on-demand-validation"
CLOSE, CONTROLS = "close-on-demand-validation", "on-demand-validation-controls"
STATUS, INFO = "validation-status-text", "validation-target-info"
CANCEL_STATUS = "validation-cancel-status"
SHOWN = "on-demand-validation-shown"


def _outputs(spec_key):
    """The ``component.property`` names of a callback's outputs, in order."""
    return [part.split("@")[0] for part in
            spec_key.strip(".").split("...")]


def _text(node):
    """Every text below a component."""
    if node is None or isinstance(node, (str, int, float)):
        return str(node or "")
    if isinstance(node, (list, tuple)):
        return " ".join(_text(n) for n in node)
    return _text(getattr(node, "children", None))


class Dialog:
    """A page with the dialog: what its components hold, and its callbacks,
    called as the page calls them."""

    def __init__(self, rig):
        from nanometa_live.api.config_service import set_config_service
        from nanometa_live.app.tabs.main_tab import register_main_callbacks
        set_config_service(rig.config_service)
        self.rig = rig
        self.app = make_callback_app(register_main_callbacks)
        self.held = {
            "app-config.data": {"results_output_directory": str(rig.results)},
            "backend-status.data": {}, "selected-sample.data": "barcode01",
            "on-demand-method-select.value": "blast",
            f"{MODAL}.is_open": False, f"{MINE}.data": False}

    def call(self, output, trigger, *, value=1, peer=LOOPBACK, first=(),
             triggered_id=None):
        """Run the callback for ``output`` that ``trigger`` fires, and keep
        what it answers. None when it answers nothing."""
        for key, spec in self.app.callback_map.items():
            if output in _outputs(key) and any(
                    trigger in str(i["id"]) for i in spec["inputs"]):
                break
        else:
            raise AssertionError(f"no callback for {output} from {trigger}")
        return self._run(key, spec, value, peer, first, triggered_id or trigger)

    def _run(self, key, spec, value, peer=LOOPBACK, first=(), trigger=None):
        fn = getattr(spec["callback"], "__wrapped__", spec["callback"])
        args = list(first) + [value] + [
            self.held.get(f"{s['id']}.{s['property']}") for s in spec["state"]]
        ctx = MagicMock(triggered_id=trigger,
                        triggered=[{"prop_id": "x", "value": value}])
        with patch.object(dash, "ctx", ctx), _request_from(peer):
            try:
                answered = fn(*args)
            except PreventUpdate:
                return None
        names = _outputs(key)
        values = (list(answered) if isinstance(answered, (list, tuple))
                  and len(names) > 1 else [answered])
        assert len(values) == len(names), (names, values)
        given = {n: v for n, v in zip(names, values) if v is not no_update}
        # The page runs the callbacks of every Store an answer names, changed
        # or not.
        for store, at_first in ((f"{MINE}.data", False), (f"{SHOWN}.data", None)):
            assert store not in given or given[store] != self.held.get(
                store, at_first), f"{store} is written with the value it has"
        self.held.update(given)
        return given

    def fire(self, given):
        """Run the callbacks ``given`` fires, and those their answers fire,
        as the page does; the worker's is left out. What they answered."""
        answers, waiting = [], [given]
        while waiting:
            assert len(answers) < 10, "the callbacks fire each other for ever"
            named = waiting.pop(0) or {}
            for key, spec in list(self.app.callback_map.items()):
                inputs = [f"{i['id']}.{i['property']}" for i in spec["inputs"]]
                if (len(inputs) == 1 and inputs[0] in named
                        and not spec.get("background")):
                    answer = self._run(key, spec, named[inputs[0]],
                                       trigger=spec["inputs"][0]["id"])
                    if answer is not None:
                        answers.append(answer)
                        waiting.append(answer)
        return answers

    def open(self, taxid=263, entry_id="", name=NAME, value=1):
        return self.call(f"{MODAL}.is_open", "on-demand-validate",
                         value=value, triggered_id={
                             "type": "on-demand-validate", "taxid": taxid,
                             "name": name, "entry_id": entry_id})

    def start(self, **kwargs):
        return self.call(f"{REQUEST}.data", START, **kwargs)

    def cancel(self, **kwargs):
        return self.call(f"{CANCEL_STATUS}.children", CANCEL, **kwargs)

    def work(self, progress=None):
        """The worker's callback, with the request the gate wrote."""
        return self.call(f"{FINISHED}.data", REQUEST,
                         value=self.held[f"{REQUEST}.data"],
                         first=(progress or (lambda _values: None),))

    def status(self):
        return _text(self.held[f"{STATUS}.children"])

    def info(self):
        return _text(self.held[f"{INFO}.children"])

    def offers(self, component):
        return self.held[f"{component}.style"] != {"display": "none"}


@pytest.fixture
def dialog(rig):  # noqa: F811
    rig.engine.genome(263)
    return Dialog(rig)


class Working:
    """The worker in a thread of its own, as Dash runs it beside the page."""

    def __init__(self, dialog, progress=None):
        self.answer = None

        def run():
            self.answer = dialog.work(progress)
        self._thread = threading.Thread(target=run)
        # The page's state while its worker runs (the callback's running=).
        dialog.held[f"{MINE}.data"] = True
        self._dialog = dialog

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        ask_cancel(self._dialog.rig.data)
        self.end()

    def end(self):
        self._thread.join(20)
        assert not self._thread.is_alive()
        self._dialog.held[f"{MINE}.data"] = False


def _launched(rig):  # noqa: F811
    assert _until(lambda: rig.engine.launch() is not None)
    return rig.engine.launch()


def _gone(*pids):
    return _until(lambda: not any(
        psutil.pid_exists(p)
        and psutil.Process(p).status() != psutil.STATUS_ZOMBIE
        for p in pids), 5)


# -- Cancel and Close ----------------------------------------------------------

def test_cancel_asks_the_running_validation_to_stop(dialog, rig):  # noqa: F811
    rig.engine.mode("hang")
    dialog.open()
    dialog.start()
    with Working(dialog) as worker:
        launch = _launched(rig)
        given = dialog.cancel()
        assert given[f"{CANCEL_STATUS}.children"] == "Cancelling..."
        assert given[f"{CANCEL}.disabled"] is True
        worker.end()
    assert _text(worker.answer[f"{STATUS}.children"]) == CANCELLED
    assert worker.answer[f"{FINISHED}.data"]["sentence"] == CANCELLED
    assert _gone(launch["pid"], launch["child"])
    assert running_validation(rig.data) is None


def test_cancel_is_no_dash_cancel(dialog):
    """Dash's ``cancel=`` kills the worker and leaves its Nextflow."""
    for key, spec in dialog.app.callback_map.items():
        background = spec.get("background")
        if f"{FINISHED}.data" in _outputs(key) and background:
            assert not background.get("cancel")
            assert background.get("progress")
            return
    raise AssertionError("the worker is not registered")


def test_close_leaves_it_running_and_says_so(dialog, rig):  # noqa: F811
    rig.engine.mode("hang")
    dialog.open()
    dialog.start()
    with Working(dialog) as worker:
        launch = _launched(rig)
        assert dialog.call(f"{MODAL}.is_open", CLOSE) == {
            f"{MODAL}.is_open": False}
        toast = dialog.call("toast-message.data", MODAL,
                            value=False)["toast-message.data"]
        assert NAME in toast["message"] and "continues" in toast["message"]
        assert psutil.pid_exists(launch["pid"])
        assert not running_validation(rig.data).orphaned
        # Opened again, for another organism: the one that runs, its state
        # as this page received it, and Cancel.
        dialog.held[f"{STATUS}.children"] = "Running the pipeline..."
        dialog.open(562, name="Escherichia coli")
        assert dialog.held[f"{MODAL}.is_open"] is True
        assert NAME in dialog.info() and "coli" not in dialog.info()
        assert NAME in dialog.held["on-demand-validation-running.children"]
        assert dialog.status() == "Running the pipeline..."
        # Its outcome comes to this dialog, so Start is then its as well.
        assert dialog.held[f"{TARGET}.data"]["taxid"] == 263
        assert dialog.offers(CONTROLS) and not dialog.offers(START)
        dialog.held[f"{MODAL}.is_open"] = False
        dialog.cancel()
        worker.end()
        # The outcome reaches a page whose dialog is closed as a toast.
        toast = dialog.call("toast-message.data", FINISHED, value=dialog.held[
            f"{FINISHED}.data"])["toast-message.data"]
        assert toast["message"] == CANCELLED
    dialog.held[f"{MODAL}.is_open"] = True
    assert dialog.call("toast-message.data", FINISHED, value={
        "sentence": "x", "level": "info"}) is None
    # Closing with nothing running says nothing.
    assert dialog.call("toast-message.data", MODAL, value=False) is None


def test_another_page_shows_the_running_one_and_sees_it_end(dialog, rig):  # noqa: F811
    """A page that was loaded again receives nothing from the worker: it
    knows the validation from the lock."""
    with validation_lock(rig.data, holder="dash", organism=NAME) as held:
        dialog.open(562, name="Escherichia coli")
        assert NAME in dialog.info() and dialog.offers(CONTROLS)
        assert not dialog.offers(START)
        assert dialog.held[f"{FOLLOW}.disabled"] is False
        assert dialog.call(f"{FOLLOW}.disabled", FOLLOW) is None
        dialog.cancel()
        assert held.cancel_asked()
    dialog.call(f"{FOLLOW}.disabled", FOLLOW)
    assert dialog.held[f"{FOLLOW}.disabled"] is True
    assert "has ended" in dialog.status()
    assert "Escherichia coli" in dialog.info() and dialog.offers(START)
    assert not dialog.offers(CONTROLS)
    # Closed meanwhile: the page stops looking.
    dialog.held[f"{MODAL}.is_open"] = False
    assert dialog.call(f"{FOLLOW}.disabled", FOLLOW) == {
        f"{FOLLOW}.disabled": True}


def test_one_started_from_v2_is_shown_with_where_it_was_started(dialog, rig):  # noqa: F811
    with validation_lock(rig.data, holder="v2", organism=NAME) as held:
        dialog.open()
        assert NAME in dialog.info() and "(/v2)" in dialog.info()
        assert not dialog.offers(CONTROLS) and not dialog.offers(START)
        dialog.cancel()                 # its button is not shown
        assert "(/v2)" in dialog.info() and not held.cancel_asked()
        assert dialog.call("toast-message.data", MODAL, value=False) is None


def test_cancel_from_another_machine_is_refused(dialog, rig):  # noqa: F811
    from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE
    with validation_lock(rig.data, holder="dash", organism=NAME) as held:
        given = dialog.cancel(peer=LAN_PEER[0])
        assert LOOPBACK_SENTENCE in _text(given[f"{CANCEL_STATUS}.children"])
        assert f"{CANCEL}.disabled" not in given
        assert not held.cancel_asked()
    dialog.open()
    given = dialog.start(peer=LAN_PEER[0])
    assert LOOPBACK_SENTENCE in dialog.status()
    assert f"{REQUEST}.data" not in given


# -- what may run --------------------------------------------------------------

@pytest.mark.parametrize("case", [
    "running", "starting", "locked", "busy", "import_running", "testing_off",
    "no_pipeline",
    "visualization_only", "no_reads", "offline_genome", "not_offered"])
def test_the_dialog_states_each_refusal(dialog, rig, tmp_path, case):  # noqa: F811
    """When the dialog opens, and again at Start for what changed since."""
    dialog.open()
    assert dialog.offers(START), dialog.status()
    release = lambda: None  # noqa: E731
    taxid = 263
    if case == "running":
        dialog.held["backend-status.data"] = {"running": True}
        said = words.SENTENCES["running"]
    elif case == "starting":
        dialog.held["backend-status.data"] = {"running": True, "starting": True}
        said = words.SENTENCES["starting"]
    elif case == "locked":      # another application's analysis
        held = open_locked(str(rig.results))
        release, said = held.close, words.SENTENCES["running"]
    elif case == "busy":
        lock = validation_lock(rig.data, holder="v2", organism="Yersinia")
        lock.__enter__()
        release = lambda: lock.__exit__(None, None, None)  # noqa: E731
        said = "An on-demand validation of Yersinia"
    elif case == "import_running":
        lock = preparation_lock(rig.data, "cli", IMPORT_WHAT)
        lock.__enter__()
        release = lambda: lock.__exit__(None, None, None)  # noqa: E731
        said = words.SENTENCES[case]
    elif case == "testing_off":
        rig.configure(blast_validation=False)
        said = words.TESTING_OFF
    elif case == "no_reads":
        for path in (rig.results / "kraken2").glob("*.fastq.gz"):
            path.unlink()
        said = words.SENTENCES["no_reads"]
    elif case == "offline_genome":
        rig.configure(offline_mode=True)
        (rig.data / "genomes" / "263.fasta").unlink()
        said = NAME
    elif case == "not_offered":
        taxid, said = 1423, "Validation is not offered for this organism"
        dialog.held[f"{TARGET}.data"]["taxid"] = taxid
    else:
        rig.configure(**({"pipeline_source": ""} if case == "no_pipeline"
                         else {"visualization_only": True}))
        said = words.SENTENCES[case]
    try:
        given = dialog.start()
        assert said in dialog.status(), dialog.status()
        assert f"{REQUEST}.data" not in given
        assert f"{START}.disabled" not in given
        dialog.open(taxid)
        shown = dialog.info() + dialog.status()
        assert said in shown and not dialog.offers(START)
        assert str(tmp_path) not in shown
    finally:
        release()
    assert rig.engine.launch() is None


def test_the_dialog_says_when_the_settings_have_changed_since_the_run(
        dialog, rig):  # noqa: F811
    """Beside Start, in the words of the API's offer; not beside a reason
    why none can start."""
    rig.configure(minimap2_min_mapq=20)
    BackendManager.write_run_metadata(
        str(rig.results), rig.config_service.config())
    dialog.open()
    assert words.SETTINGS_OF_THE_RUN[:20] not in dialog.status()
    rig.configure(minimap2_min_mapq=30)
    dialog.open()
    note = words.settings_note(dict(rig.config_service.config(),
                                    results_output_directory=str(rig.results)))
    assert "(MAPQ) 20 (now 30)" in note
    assert f"{note} {READY}" in dialog.status()
    assert dialog.offers(START)
    rig.configure(pipeline_source="")
    dialog.open()
    assert note not in dialog.status() and not dialog.offers(START)


def test_a_question_that_fails_names_its_type_only(dialog):
    with patch("nanometa_live.app.tabs.on_demand_dialog.gather_organisms",
               side_effect=RuntimeError("/secret/path")):
        dialog.open()
    assert words.UNEXPECTED.format(kind="RuntimeError") in dialog.status()
    assert not dialog.offers(START)


def test_added_cards_open_nothing(dialog):
    """Dash fires a pattern-matching input when cards are added."""
    for value in (None, 0):
        assert dialog.open(value=value) is None


def test_a_second_press_of_start_asks_once(dialog):
    dialog.open()
    assert dialog.start()[f"{START}.disabled"] is True
    assert dialog.start(value=2) is None


# -- the worker ----------------------------------------------------------------

def test_the_worker_holds_the_lock_as_dash(dialog, rig):  # noqa: F811
    """And asks again, once it holds it, what runs."""
    rig.engine.mode("hang")
    dialog.open()
    dialog.start()
    with Working(dialog):
        _launched(rig)
        running = running_validation(rig.data)
        assert (running.holder, running.organism) == ("dash", NAME)
        assert running.pid == rig.engine.launch()["pid"]
    assert running_validation(rig.data) is None
    (rig.engine.fake / "launch.json").unlink()
    held = open_locked(str(rig.results))
    try:
        dialog.work()
    finally:
        held.close()
    assert dialog.status() == words.SENTENCES["running"]
    with validation_lock(rig.data, holder="v2", organism="Yersinia"):
        dialog.work()
    assert "Yersinia" in dialog.status()
    assert rig.engine.launch() is None


def test_the_worker_takes_the_profile_and_entry_from_the_main_process(
        dialog, rig):  # noqa: F811
    """Its own watchlist, database profile and configuration are empty. Two
    watched organisms count the node asked for; the card pressed decides."""
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.core.watchlist import watchlist_manager as wm
    from nanometa_live.core.watchlist.service import reset_watchlist_service
    ids = rig.watch_a_shared_node()
    dialog.open(NODE, name=PSEUDOMALLEI)
    assert MALLEI in dialog.status() and not dialog.offers(START)
    dialog.open(NODE, entry_id=ids[MALLEI], name=MALLEI)
    assert dialog.offers(START) and MALLEI in dialog.info()
    with patch("nanometa_live.app.tabs.on_demand_dialog."
               "loaded_database_taxids_are_ncbi", return_value=True):
        dialog.start()
    # What the Store carries is JSON.
    dialog.held[f"{REQUEST}.data"] = json.loads(
        json.dumps(dialog.held[f"{REQUEST}.data"]))
    reset_watchlist_service()
    set_config_service(None)
    seen = {}

    class Spy(engine.OnDemandValidator):
        def __init__(self, *args, **kwargs):
            seen.update(kwargs)
            super().__init__(*args, **kwargs)

        def validate(self, target, config, **kwargs):
            seen.update(target=target, **kwargs)
            raise engine.ValidationFailed("stopped here")
    with patch.object(wm, "_watchlist_manager", None), \
            patch.object(engine, "OnDemandValidator", Spy):
        dialog.work()
    assert dialog.status() == "Validation failed: stopped here"
    assert seen["taxids_are_ncbi"] is True
    assert seen["cache_dir"] == str(rig.data)
    target = seen["target"]
    assert (target.taxid, target.name, target.sample, target.method) == (
        NODE, MALLEI, "barcode01", "blast")
    assert target.entry["taxid"] == 13373


def test_the_worker_streams_the_progress_words(dialog):
    said = []
    dialog.open()
    dialog.start()
    dialog.work(progress=lambda values: said.append(*values))
    assert said == [engine.PREPARING, engine.RUNNING, engine.READING]
    assert not any("%" in text for text in said)

    def broken(_values):
        raise OSError("disk full")
    dialog.work(progress=broken)            # a line not shown ends nothing
    assert dialog.status().startswith(f"{NAME} in barcode01: ")


def test_the_worker_states_the_outcome_in_the_jobs_words(dialog, rig):  # noqa: F811
    dialog.open()
    dialog.start()
    given = dialog.work()
    assert dialog.status() == (
        f"{NAME} in barcode01: 180 of 200 reads confirmed, mean identity "
        "97.5% (confirmed). The result is on the Validation tab.")
    assert "90.0%" in _text(given["validation-results-section.children"])
    assert given["validation-results-section.style"] == {"display": "block"}
    # A check that failed is named beside another sample's result.
    rig.engine.publishes(barcode02=(40, 10))
    rig.engine.ignores(("BLASTN_VALIDATION", "barcode01", 263))
    dialog.work()
    assert "barcode01 (BLAST)" in dialog.status()


def test_a_failure_names_no_path(dialog, rig, tmp_path):  # noqa: F811
    dialog.open()
    dialog.start()
    with patch.object(engine.OnDemandValidator, "validate",
                      side_effect=RuntimeError(str(tmp_path))):
        dialog.work()
    assert "RuntimeError" in dialog.status()
    assert str(tmp_path) not in dialog.status()
    rig.engine.mode("fail")
    dialog.work()
    assert dialog.status().startswith("Validation failed: ")
    assert str(tmp_path) not in dialog.status()


def test_a_fetched_genome_is_followed_in_the_main_process(dialog, rig):  # noqa: F811
    """As a preparation worker's: the worker says it ended, and the follower
    of the Preparation tab reads the genome cache again."""
    (rig.data / "genomes" / "263.fasta").unlink()
    dialog.open()
    dialog.start()
    with patch.object(engine, "fetch_genome",
                      lambda *_a, **_k: rig.engine.genome(263)), \
            patch("nanometa_live.app.tabs.on_demand_dialog."
                  "announce_finished") as announced:
        dialog.work()
        announced.assert_called_once()
        dialog.work()                       # it is stored now
        announced.assert_called_once()


# -- the cards -----------------------------------------------------------------

def test_the_cards_button_is_offered_where_the_view_says(rig):  # noqa: F811
    from nanometa_live.app.tabs.organisms_render import render_organisms
    from nanometa_live.viewmodels.organisms import gather_organisms
    ids = rig.watch_a_shared_node()

    def buttons():
        view = gather_organisms(config=rig.config_service.config(),
                                sample="barcode01", main_dir=str(rig.results))
        found = set()

        def walk(node):
            if isinstance(node, (list, tuple)):
                for child in node:
                    walk(child)
                return
            ident = getattr(node, "id", None)
            if isinstance(ident, dict) and ident["type"] == "on-demand-validate":
                found.add((ident["taxid"], ident["entry_id"], ident["name"]))
            if hasattr(node, "children"):
                walk(node.children)
        walk(render_organisms(view, ranks=["S"], min_abundance=0, top=100))
        offered = {(w.counted_taxid, w.entry_id, w.name)
                   for w in view.watched if w.can_validate}
        offered |= {(r.taxid, "", r.name) for r in view.rows
                    if r.can_validate and not r.watched}
        return found, offered
    found, offered = buttons()
    assert found == offered
    assert {(NODE, ids[MALLEI], MALLEI),
            (NODE, ids[PSEUDOMALLEI], PSEUDOMALLEI),
            (562, "", "Escherichia coli")} <= found
    rig.configure(blast_validation=False)
    assert buttons() == (set(), set())


# -- the end of the application --------------------------------------------------

def _free_port():
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        return sock.getsockname()[1]


def _ask_the_worker(url, request):
    """Post the worker's callback, as the page does when the Store it starts
    from is written."""
    session = requests.Session()
    (callback,) = [c for c in session.get(f"{url}/_dash-dependencies").json()
                   if [i["id"] for i in c["inputs"]] == [REQUEST]]
    outputs = [dict(zip(("id", "property"), name.rsplit(".", 1))) for name in
               callback["output"].strip(".").split("...")]
    answer = session.post(f"{url}/_dash-update-component", json={
        "output": callback["output"], "outputs": outputs, "state": [],
        "inputs": [{"id": REQUEST, "property": "data", "value": request}],
        "changedPropIds": [f"{REQUEST}.data"]}, headers={"Origin": url})
    assert answer.status_code == 200, answer.text
    return int(answer.json()["job"])


def _served(url, process, log):
    def answers():
        assert process.poll() is None, log.read_text()
        try:
            return requests.get(f"{url}/_dash-dependencies",
                                timeout=2).status_code == 200
        except requests.ConnectionError:
            return False
    assert _until(answers, 60), log.read_text()


@pytest.mark.parametrize("server, mode", [
    ("uvicorn", "full"), ("uvicorn", "visualization"),
    ("werkzeug", "full"), ("werkzeug", "visualization")])
def test_a_server_that_stops_asks_dashs_validation_to_cancel(
        rig, tmp_path, monkeypatch, server, mode):  # noqa: F811
    """On both servers. Without it a SIGTERM left the exit waiting for the
    validation (full mode) or the validation running without the application
    (visualization mode)."""
    rig.engine.genome(263)
    config = rig.config_service.config()
    monkeypatch.undo()      # the rig answers this process's HTTP requests
    (tmp_path / "config.json").write_text(json.dumps(config))
    log, port = tmp_path / "server.log", _free_port()
    url = f"http://{LOOPBACK}:{port}"
    env = dict(os.environ, HOME=str(tmp_path),
               PATH=f"{rig.engine.fake.parent / 'bin'}:/usr/bin:/bin",
               FAKE_NEXTFLOW_DIR=str(rig.engine.fake),
               FAKE_NEXTFLOW_MODE="hang",
               PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    with log.open("w") as out:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("on_demand_server.py")),
             str(tmp_path / "config.json"), str(port), server, mode],
            stdout=out, stderr=out, env=env, start_new_session=True)
    worker = launch = None
    try:
        _served(url, process, log)
        target = engine.ValidationTarget(263, NAME, "blast", "barcode01")
        worker = _ask_the_worker(url, {
            "id": "a request", "target": asdict(target), "config": config,
            "taxids_are_ncbi": True})
        assert _until(lambda: rig.engine.launch() is not None, 60), (
            log.read_text())
        launch = rig.engine.launch()
        asked = time.monotonic()
        process.send_signal(signal.SIGTERM)
        process.wait(20)
        assert time.monotonic() - asked < 15
        assert _gone(worker, launch["pid"], launch["child"])
        assert running_validation(rig.data) is None
    finally:
        for pid in filter(None, (launch and launch["pid"],
                                 launch and launch["child"], worker,
                                 process.pid)):
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        process.wait(10)


def test_a_validation_that_does_not_end_is_killed_after_the_wait():
    """So the application's exit does not wait for it."""
    from nanometa_live.app.utils import validation_worker as vw
    child = subprocess.Popen(["sleep", "300"])

    class Process:
        pid = child.pid

        def is_alive(self):
            return child.poll() is None

        def kill(self):
            child.kill()

        def join(self, timeout):
            child.wait(timeout)
    with patch.object(vw, "validation_processes", lambda _app: [Process()]), \
            patch.object(vw, "STOP_WAIT_S", 0.3):
        started = time.monotonic()
        with vw.ending_validation(object(), Path("/nonexistent")):
            pass
        assert 0.3 <= time.monotonic() - started < 5
    assert child.poll() is not None
    assert vw.STOP_WAIT_S == 15.0


def test_only_this_applications_validation_is_ended(rig):  # noqa: F811
    """Another instance on the data folder keeps its own."""
    from nanometa_live.app.utils.validation_worker import ending_validation
    from nanometa_live.app.utils.background_manager import (
        ReapingDiskcacheManager)
    app = MagicMock(_background_manager=MagicMock(spec=ReapingDiskcacheManager))
    app._background_manager.running_jobs.return_value = []
    with validation_lock(rig.data, holder="dash", organism=NAME) as held:
        with ending_validation(app, rig.data):
            pass
        assert not held.cancel_asked()
