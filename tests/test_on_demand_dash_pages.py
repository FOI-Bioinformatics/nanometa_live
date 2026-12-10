"""What the on-demand validation dialog shows on a page that did not start
the validation, was loaded again or lost the server (plan 4g, Task 10, fix
round 1). The rig, and the page of ``tests/test_on_demand_dash.py``.
"""

import os
import subprocess
import time
from unittest.mock import patch

import pytest

from nanometa_live.app.tabs import on_demand_dialog as od
from nanometa_live.core.workflow import on_demand_validator as engine
from nanometa_live.core.workflow.validation_lock import (
    CANCEL_NAME, validation_lock)
from nanometa_live.viewmodels import on_demand as words
from tests.test_api_on_demand import CANCELLED, NAME, rig  # noqa: F401 (a fixture)
from tests.test_api_preparation_writes import rig_factory  # noqa: F401
from tests.test_on_demand_dash import (
    CANCEL, CANCEL_STATUS, CLOSE, CONTROLS, FINISHED, FOLLOW, MINE, MODAL,
    REQUEST, SHOWN, START, STATUS, TARGET, Dialog, _outputs, _text, dialog)  # noqa: F401

pytestmark = [pytest.mark.callback,
              pytest.mark.skipif(os.name == "nt", reason="POSIX only")]

COLI = "Escherichia coli"
METHOD = "on-demand-method-select"


def _follow(dialog):  # noqa: F811
    return dialog.call(f"{FOLLOW}.disabled", FOLLOW)


def _settle(dialog):  # noqa: F811
    """The page's ``mine`` turned false: its worker's request was answered."""
    dialog.held[f"{MINE}.data"] = False
    return dialog.call(f"{FOLLOW}.disabled", MINE, value=False)


def _tick(dialog):  # noqa: F811
    """One look of the follow, and what its answer fires."""
    given = _follow(dialog)
    return [] if given is None else [given, *dialog.fire(given)]


def _worker_starts(dialog):  # noqa: F811
    """What Dash sets on the page when it has started the worker."""
    dialog.held[f"{MINE}.data"] = True


def _worker_is_lost(dialog):  # noqa: F811
    """What Dash sets on the page when a poll is answered with an error: the
    ``running=`` "off" values, and no outcome."""
    dialog.held.update({f"{CONTROLS}.style": {"display": "none"},
                        f"{START}.style": {"display": "inline-block"},
                        f"{MINE}.data": False})
    return dialog.fire({f"{MINE}.data": False})


@pytest.fixture
def starting():
    """This application's worker process lives and holds no lock."""
    with patch.object(od, "validation_processes", lambda _app: [object()]):
        yield


# -- one request, one outcome (I1) ---------------------------------------------

def test_requests_of_freshly_loaded_pages_name_different_jobs(dialog, rig):  # noqa: F811
    """The click count starts at 1 on each; Dash names a job by its
    arguments, and answered the second with the first one's outcome."""
    from dash import DiskcacheManager
    from diskcache import Cache
    manager = DiskcacheManager(Cache(str(rig.data / "cache")))
    ids, keys = set(), set()
    for page in (dialog, Dialog(rig)):
        page.open()
        page.start()
        request = page.held[f"{REQUEST}.data"]
        ids.add(request["id"])
        keys.add(manager.build_cache_key(od.run_request, [request], [], None))
    assert len(ids) == len(keys) == 2


def test_the_worker_takes_the_requests_id_as_its_locks_token(dialog):  # noqa: F811
    dialog.open()
    dialog.start()
    request = dialog.held[f"{REQUEST}.data"]
    assert dialog.held[f"{SHOWN}.data"]["token"] == request["id"]
    seen = []

    def validate(*_args, held, **_kwargs):
        seen.append(od.running_validation(dialog.rig.data).token)
        raise engine.ValidationFailed("stopped here")
    with patch.object(engine.OnDemandValidator, "validate", side_effect=validate):
        given = dialog.work()
    assert seen == [request["id"]] == [given[f"{FINISHED}.data"]["id"]]


# -- the dialog names what runs, and Cancel ends that one (I2) -------------------

def test_the_follow_shows_the_validation_that_runs_now(dialog, rig):  # noqa: F811
    with validation_lock(rig.data, holder="dash", organism="Organism A"):
        dialog.open()
        assert "Organism A" in dialog.info()
        assert _follow(dialog) is None              # nothing changed
    with validation_lock(rig.data, holder="dash", organism="Organism B"):
        _follow(dialog)
        assert "Organism B" in dialog.info() and dialog.offers(CONTROLS)
        assert dialog.held[f"{FOLLOW}.disabled"] is False
    with validation_lock(rig.data, holder="v2", organism="Organism C"):
        _follow(dialog)
        assert "Organism C" in dialog.info() and "(/v2)" in dialog.info()
        assert not dialog.offers(CONTROLS)
    _follow(dialog)
    assert od.ENDED in dialog.status() and dialog.offers(START)


def test_cancel_ends_only_the_validation_the_dialog_names(dialog, rig):  # noqa: F811
    with validation_lock(rig.data, holder="dash", organism="Organism A"):
        dialog.open()
    # The same organism again is another validation too.
    for organism in ("Organism B", "Organism A"):
        with validation_lock(rig.data, holder="dash", organism=organism) as held:
            given = dialog.cancel()
            assert not held.cancel_asked()
            assert organism in dialog.info()
            assert given[f"{CANCEL_STATUS}.children"] == ""
            if organism == "Organism B":
                continue
            assert dialog.cancel()[f"{CANCEL_STATUS}.children"] == "Cancelling..."
            assert held.cancel_asked()
    dialog.cancel()
    assert od.ENDED in dialog.status() and dialog.offers(START)


def test_a_validation_that_changes_while_cancel_is_pressed_is_not_ended(
        dialog, rig):  # noqa: F811
    """The check and the request are one step."""
    with validation_lock(rig.data, holder="dash", organism="Organism B") as held:
        dialog.open()
        shown = dict(dialog.held[f"{SHOWN}.data"], organism="Organism A",
                     token="the one before")
        dialog.held[f"{SHOWN}.data"] = shown
        before = od.RunningValidation(**shown, pid=None)
        with patch.object(od, "running_validation", side_effect=[
                before, od.running_validation(rig.data)]):
            dialog.cancel()
        assert not held.cancel_asked()
    assert "Organism B" in dialog.info()


def test_a_cancel_that_cannot_be_written_is_said(dialog, rig):  # noqa: F811
    with validation_lock(rig.data, holder="dash", organism=NAME):
        dialog.open()
        with patch.object(od, "ask_cancel", return_value=False):
            given = dialog.cancel()
    assert given == {f"{CANCEL_STATUS}.children": od.CANCEL_NOT_WRITTEN}


def test_another_page_names_a_validation_once_it_holds_the_lock(
        dialog, rig, starting):  # noqa: F811
    # An earlier request of this page, which has its outcome, is not it.
    dialog.held[f"{REQUEST}.data"] = {
        "id": "earlier", "asked_at": time.time(), "target": {"name": COLI}}
    dialog.held[f"{FINISHED}.data"] = {"id": "earlier"}
    dialog.open()
    assert dialog.info() == od.RUNNING_UNNAMED
    assert not dialog.offers(CONTROLS) and not dialog.offers(START)
    assert dialog.held[f"{FOLLOW}.disabled"] is False
    with validation_lock(rig.data, holder="dash", organism=NAME):
        _follow(dialog)
        assert NAME in dialog.info() and dialog.offers(CONTROLS)


def test_a_worker_that_died_leaves_the_orphan_sentence(dialog, rig):  # noqa: F811
    """Not "Cancelling..." for as long as its Nextflow lives."""
    child = subprocess.Popen(["sleep", "60"])
    try:
        with validation_lock(rig.data, holder="dash", organism=NAME) as held:
            dialog.open()
            dialog.cancel()
            held.started_child(child.pid)
        _follow(dialog)
        assert f"kill {child.pid}" in dialog.info()
        assert not dialog.offers(CONTROLS)
        assert dialog.held[f"{CANCEL_STATUS}.children"] == ""
    finally:
        child.kill()
        child.wait()


def test_an_orphan_that_ended_leaves_the_page_that_started_it(dialog, rig):  # noqa: F811
    """That page has been told that the outcome did not come."""
    dialog.open()
    dialog.start()
    token = dialog.held[f"{REQUEST}.data"]["id"]
    child = subprocess.Popen(["sleep", "60"])
    try:
        with validation_lock(rig.data, holder="dash", organism=NAME,
                             token=token) as held:
            held.started_child(child.pid)
        _settle(dialog)
        _follow(dialog)
        assert f"kill {child.pid}" in dialog.info()
        assert od.LOST.format(organism=NAME) in dialog.status()
    finally:
        child.kill()
        child.wait()
    _follow(dialog)
    assert "kill" not in dialog.info() and od.ENDED in dialog.status()
    assert dialog.offers(START)


# -- a page that lost the server (I3, M2) ----------------------------------------

def test_opening_gives_start_back_after_the_server_was_lost(dialog):  # noqa: F811
    """dash-renderer drops a request that got no answer without applying the
    ``running=`` "off" values."""
    dialog.open()
    dialog.start()
    dialog.held.update({
        f"{MINE}.data": True, f"{START}.disabled": True,
        f"{METHOD}.disabled": True, f"{CANCEL}.disabled": True})
    dialog.held[f"{REQUEST}.data"]["asked_at"] -= 60
    dialog.open(562, name=COLI)
    assert COLI in dialog.info() and dialog.offers(START)
    for component in (START, METHOD, CANCEL):
        assert dialog.held[f"{component}.disabled"] is False
    assert dialog.held[f"{MINE}.data"] is False
    assert dialog.start(value=2)[f"{REQUEST}.data"]["target"]["name"] == COLI


def test_a_lost_page_does_not_take_anothers_validation_for_its_own(dialog, rig):  # noqa: F811
    dialog.open()
    dialog.start()
    dialog.held[f"{MINE}.data"] = True
    with validation_lock(rig.data, holder="dash", organism=COLI):
        dialog.open()
        assert COLI in dialog.info() and NAME not in dialog.info()
        assert dialog.held[f"{MINE}.data"] is False
        assert dialog.held[f"{FOLLOW}.disabled"] is False


def test_an_outcome_that_never_came_is_said(dialog):  # noqa: F811
    """A worker that was killed answers nothing."""
    dialog.open()
    dialog.start()
    dialog.held[f"{STATUS}.children"] = "Running the pipeline..."
    dialog.held[f"{FOLLOW}.disabled"] = True
    assert _settle(dialog)[f"{FOLLOW}.disabled"] is False
    _follow(dialog)
    lost = od.LOST.format(organism=NAME)
    assert lost in dialog.status() and dialog.offers(START)
    assert dialog.held[f"{FOLLOW}.disabled"] is True
    # Said once.
    assert dialog.held[f"{FINISHED}.data"]["sentence"] == lost
    assert _settle(dialog) is None


def test_an_outcome_that_never_came_is_a_toast_when_the_dialog_is_closed(dialog):  # noqa: F811
    dialog.open()
    dialog.start()
    dialog.call(f"{MODAL}.is_open", CLOSE)
    _settle(dialog)
    given = _follow(dialog)
    assert set(given) == {f"{FOLLOW}.disabled", f"{FINISHED}.data"}
    toast = dialog.call("toast-message.data", FINISHED,
                        value=given[f"{FINISHED}.data"])["toast-message.data"]
    assert toast["message"] == od.LOST.format(organism=NAME)


def test_an_outcome_that_came_stays_in_the_dialog(dialog):  # noqa: F811
    dialog.open()
    dialog.start()
    # ``mine`` turns false just before the outcome is written.
    assert _settle(dialog)[f"{FOLLOW}.disabled"] is False
    dialog.work()
    said = dialog.status()
    assert _follow(dialog) == {f"{FOLLOW}.disabled": True}
    assert dialog.status() == said and "confirmed" in said


def test_a_validation_whose_page_lost_it_is_followed_to_its_end(dialog, rig):  # noqa: F811
    """One poll failed; the worker goes on."""
    dialog.open()
    dialog.start()
    token = dialog.held[f"{REQUEST}.data"]["id"]
    with validation_lock(rig.data, holder="dash", organism=NAME, token=token):
        # As the worker's ``running=`` "off" leaves the dialog.
        dialog.held.update({f"{CONTROLS}.style": {"display": "none"},
                            f"{START}.style": {"display": "inline-block"}})
        _settle(dialog)
        _follow(dialog)
        assert dialog.offers(CONTROLS) and not dialog.offers(START)
        assert _follow(dialog) is None
        dialog.held[f"{MODAL}.is_open"] = False
        assert _follow(dialog) is None
    assert od.LOST.format(organism=NAME) == _follow(dialog)[
        f"{FINISHED}.data"]["sentence"]


def test_cancel_works_after_one_poll_failed(dialog, rig):  # noqa: F811
    """Fix round 2, N1: the follow's answer fired the look for a lost
    outcome, which forgot what the dialog names, at every look."""
    dialog.open()
    dialog.start()
    token = dialog.held[f"{REQUEST}.data"]["id"]
    with validation_lock(rig.data, holder="dash", organism=NAME,
                         token=token) as held:
        _worker_starts(dialog)
        _worker_is_lost(dialog)
        assert _tick(dialog)
        assert dialog.offers(CONTROLS) and not dialog.offers(START)
        before = dict(dialog.held)
        assert _tick(dialog) == _tick(dialog) == []
        assert dialog.held == before
        given = dialog.cancel()
        assert given[f"{CANCEL_STATUS}.children"] == "Cancelling..."
        assert held.cancel_asked()
        assert dialog.fire(given) == [] == _tick(dialog)
    _tick(dialog)
    assert od.LOST.format(organism=NAME) in dialog.status()
    assert dialog.offers(START) and dialog.held[f"{FOLLOW}.disabled"] is True


def test_a_poll_lost_while_the_worker_starts_is_followed_too(
        dialog, rig):  # noqa: F811
    """Task 10, N3: the worker lives and does not hold the lock yet, so what
    runs had no name and the page took its own validation for ended."""
    dialog.open()
    dialog.start()
    token = dialog.held[f"{REQUEST}.data"]["id"]
    dialog.held[f"{REQUEST}.data"]["asked_at"] -= 60
    with patch.object(od, "validation_processes", lambda _app: [object()]):
        _worker_starts(dialog)
        _worker_is_lost(dialog)
        _tick(dialog)
        lost = od.LOST.format(organism=NAME)
        assert lost not in dialog.status() and NAME in dialog.info()
        assert dialog.offers(CONTROLS) and not dialog.offers(START)
        with validation_lock(rig.data, holder="dash", organism=NAME, token=token):
            assert _tick(dialog) == _tick(dialog) == []
            assert dialog.held[f"{FOLLOW}.disabled"] is False
    _tick(dialog)
    assert lost in dialog.status() and dialog.offers(START)


def test_a_lost_outcome_is_looked_for_once(dialog, rig):  # noqa: F811
    """When the page stops receiving it, and not when ``mine`` is written
    again with the value it has."""
    dialog.open()
    dialog.start()
    token = dialog.held[f"{REQUEST}.data"]["id"]
    with validation_lock(rig.data, holder="dash", organism=NAME, token=token):
        _worker_starts(dialog)
        assert _worker_is_lost(dialog)
        assert _worker_is_lost(dialog) == []
        assert _tick(dialog)
        assert _settle(dialog) is None
        assert dialog.held[f"{SHOWN}.data"]["token"] == token


def test_cancelling_ends_when_the_page_hears_nothing_more(dialog, rig):  # noqa: F811
    """Fix round 2, N2: a poll that got no answer leaves ``mine`` true, and
    the worker's outcome never comes."""
    dialog.open()
    dialog.start()
    request = dialog.held[f"{REQUEST}.data"]
    _worker_starts(dialog)
    with validation_lock(rig.data, holder="dash", organism=NAME,
                         token=request["id"]) as held:
        assert _tick(dialog) == []
        dialog.cancel()
        assert held.cancel_asked() and dialog.held[f"{CANCEL}.disabled"]
        assert _tick(dialog) == []
    request["asked_at"] -= 60
    # The first look leaves an answer on its way the time to come.
    _tick(dialog)
    assert od.LOST.format(organism=NAME) not in dialog.status()
    _tick(dialog)
    assert od.LOST.format(organism=NAME) in dialog.status()
    assert dialog.held[f"{CANCEL_STATUS}.children"] == ""
    assert dialog.held[f"{CANCEL}.disabled"] is False
    assert dialog.offers(START) and dialog.held[f"{FOLLOW}.disabled"] is True


def test_a_look_before_dash_has_started_the_worker_changes_nothing(dialog):  # noqa: F811
    dialog.open()
    dialog.start()
    assert dialog.held[f"{FOLLOW}.disabled"] is False
    before = dict(dialog.held)
    assert _tick(dialog) == [] and dialog.held == before


@pytest.mark.parametrize("outcome_first", [True, False])
def test_a_look_leaves_the_outcome_while_the_worker_exits(
        dialog, outcome_first):  # noqa: F811
    """Its process still lives when the outcome is shown."""
    dialog.open()
    dialog.start()
    _worker_starts(dialog)
    if outcome_first:
        dialog.work()
        _worker_is_lost(dialog)
    else:
        _worker_is_lost(dialog)
        dialog.work()
    said = dialog.status()
    with patch.object(od, "validation_processes", lambda _app: [object()]):
        assert _tick(dialog) == [{f"{FOLLOW}.disabled": True}]
    assert dialog.status() == said and "confirmed" in said


# -- before the worker holds the lock (M1, M7) -----------------------------------

def test_a_cancel_while_the_worker_starts_ends_it_before_any_work(dialog, rig):  # noqa: F811
    dialog.open()
    dialog.start()
    dialog.held[f"{MINE}.data"] = True
    assert dialog.cancel()[f"{CANCEL_STATUS}.children"] == "Cancelling..."
    assert dialog.held[f"{CANCEL}.disabled"] is True
    with patch.object(engine, "OnDemandValidator") as validator:
        dialog.work()
    assert dialog.status() == CANCELLED
    assert not validator.called and rig.engine.launch() is None
    assert not (rig.data / CANCEL_NAME).exists()


def test_closing_while_the_worker_starts_says_that_it_goes_on(dialog):  # noqa: F811
    dialog.open()
    dialog.start()
    dialog.held[f"{MINE}.data"] = True
    toast = dialog.call("toast-message.data", MODAL, value=False)
    assert NAME in toast["toast-message.data"]["message"]
    # Opened again at once, it is this page's.
    dialog.open(562, name=COLI)
    assert NAME in dialog.info() and dialog.offers(CONTROLS)
    assert dialog.held[f"{TARGET}.data"]["taxid"] == 263


# -- the callback's running= and the method choices (M5, M6) ---------------------

def test_what_a_running_worker_sets_on_its_page(dialog):  # noqa: F811
    (running,) = [spec["running"] for spec in dialog.app._callback_list
                  if f"{FINISHED}.data" in _outputs(spec["output"])
                  and spec.get("running")]
    hidden = {"display": "none"}
    assert {k: (on, running["runningOff"][k])
            for k, on in running["running"].items()} == {
        f"{MINE}.data": (True, False),
        f"{START}.disabled": (True, False),
        f"{START}.style": (hidden, {"display": "inline-block"}),
        f"{METHOD}.disabled": (True, False),
        f"{CONTROLS}.style": ({"display": "block"}, hidden),
        f"{CANCEL}.disabled": (False, False),
        f"{CANCEL_STATUS}.children": ("", ""),
    }


def test_the_method_choices_are_the_offers():
    from nanometa_live.app.layouts.main_layout import _on_demand_method_select

    def find(node):
        if getattr(node, "id", None) == METHOD:
            return node
        for child in (node if isinstance(node, (list, tuple))
                      else [getattr(node, "children", None)]):
            found = find(child) if child is not None and not isinstance(
                child, str) else None
            if found is not None:
                return found
        return None
    row = _on_demand_method_select()
    assert [(o["value"], o["label"]) for o in find(row).options] == [
        (m.value, m.label) for m in words.METHODS]
    assert all(m.detail in _text(row) for m in words.METHODS)
