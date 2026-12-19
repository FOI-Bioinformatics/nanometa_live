"""Acknowledging an alert in the Dash interface (plan 4g, Task 4).

The reports, the watchlist, the run's log and the configuration service are
real. A ``Tab`` holds the Stores one browser tab holds and calls the
registered callbacks as dash-renderer does, the browser's part of a click
(``assets/acknowledge_client.js``) included, which runs in node.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from dash import no_update
from dash.exceptions import PreventUpdate

from nanometa_live.app.components.acknowledge import (
    ack_button_id, identity_from_text, identity_text)
from nanometa_live.app.tabs import dashboard_acknowledge as ack_mod
from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE
from nanometa_live.core.workflow.acknowledgements import (
    ACK_FILE, EMPTY_LOG, log_stamp, read_log)
from nanometa_live.viewmodels import acknowledgements as va
from tests.dash_test_utils import (
    get_callback_fn, hold_config, make_callback_app)
from tests.test_api_acknowledgements import (  # noqa: F401
    COLI, MALLEI, ROWS, TULARENSIS, Backend, Rig, _isolated, _watch,
    _write_reports)
from tests.test_configuration_dual_rendering import _request_from
from tests.test_reports_helpers import _all_text, _walk

pytestmark = pytest.mark.callback

LAN_PEER = "192.168.1.23"
LOOPBACK = "127.0.0.1"
CARD = "pathogen-acknowledge"
DIALOG = "pathogen-modal-acknowledge"
FINGERPRINT = "results-fingerprint"


def _ctx(*fired):
    """The callback context of ``fired``, (id, value) pairs."""
    props = {}
    triggered = []
    for ident, value in fired:
        text = (json.dumps(ident, sort_keys=True, separators=(",", ":"))
                if isinstance(ident, dict) else ident)
        prop = f"{text}.prop"
        props[prop] = ident
        triggered.append({"prop_id": prop, "value": value})
    return SimpleNamespace(
        triggered_id=fired[0][0] if fired else None, triggered=triggered,
        triggered_prop_ids=props)


ASSET = (Path(ack_mod.__file__).parents[1] / "assets"
         / "acknowledge_client.js")
_NODE = r"""
const fs = require("fs"), vm = require("vm");
const [src, args, now] = [fs.readFileSync(process.argv[1], "utf8"),
    ...JSON.parse(process.argv[2])];
const none = {no_update: true};
const ctx = {Date: {now: () => now === null ? Date.now() : now}, JSON, Math,
    dash_clientside: {no_update: none,
        callback_context: {triggered: args.triggered}}};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const out = ctx.dash_clientside.acknowledge.request(...args.values);
console.log(JSON.stringify(out === none ? "no update" : out));
"""


def browser_request(triggered, states, now=None):
    """What the page writes to ``acknowledge-request`` with these States;
    None for no update."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    args = {"triggered": triggered, "values": [[], None, *states]}
    out = subprocess.run([node, "-e", _NODE, str(ASSET),
                          json.dumps([args, now])],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    request = json.loads(out.stdout)
    return None if request == "no update" else request


@pytest.fixture(scope="module")
def backend():
    return Backend()


@pytest.fixture(scope="module")
def app(backend):
    def register(app):
        dash_mod.register_dashboard_callbacks(app)
        ack_mod.register_acknowledge_callbacks(app, backend)
    return make_callback_app(register)


@pytest.fixture
def results(_isolated, tmp_path, backend):  # noqa: F811
    folder = tmp_path / "results"
    _write_reports(folder, ROWS)
    _watch(TULARENSIS, MALLEI, COLI)
    backend.status, backend.transition = {}, None
    hold_config(_config(folder), backend=backend)
    return folder


def _config(folder):
    return {"main_dir": str(folder), "visualization_only": True,
            "min_reads_for_validation": 10}


def _answer_fn(app):
    return get_callback_fn(app, "notification-trigger",
                           input_contains="acknowledge-request")


class Tab:
    """One browser tab on ``folder``."""

    def __init__(self, app, folder, peer=LOOPBACK):
        self.app, self.peer = app, peer
        self.config = _config(folder)
        self.shown_dir = str(folder)
        self.fingerprint = {"fp": "1", "dir_seen": True}
        self.seen = None
        self.report_data = {}
        self.panel_dir = self.request = self.answered = None

    def _call(self, module, fn, context, *args):
        with patch.object(module, "ctx", context), _request_from(self.peer):
            return fn(*args)

    def render(self, *fired):
        """The alert panel and the line, as the panel's callback gives
        them."""
        fn = get_callback_fn(self.app, "dashboard-pathogen-alert-container",
                             input_contains=FINGERPRINT)
        children, style, line, self.panel_dir, _shown = self._call(
            dash_mod, fn, _ctx(*(fired or ((FINGERPRINT, self.fingerprint),))),
            self.fingerprint, None, 1, self.seen, self.config, {}, None)
        self.panel, self.line = children, line
        return children

    def buttons(self):
        return {n.id["entry"]: n for n in _walk(self.render())
                if isinstance(getattr(n, "id", None), dict)
                and n.id.get("type") == CARD}

    def send(self, *fired):
        """The browser's part of a click: the request the tab then holds."""
        stores = {"alert-panel-dir": self.panel_dir,
                  "results-dir-path": self.shown_dir,
                  "pathogen-report-data": self.report_data,
                  "acknowledge-request": self.request,
                  "acknowledge-answered": self.answered}
        # The States the app registers, in their order.
        states = self.app.callback_map["acknowledge-request.data"]["state"]
        request = browser_request(_ctx(*fired).triggered,
                                  [stores[state["id"]] for state in states])
        if request is None:
            raise PreventUpdate
        self.request = request
        return request

    def answer(self, request):
        """The server's answer, (toast, stamp, answered), not applied."""
        with _request_from(self.peer):
            return _answer_fn(self.app)(request, self.config, self.fingerprint)

    def apply(self, answer):
        toast, seen, self.answered = answer
        if seen is not no_update:
            self.seen = seen
        return toast

    def click(self, *fired):
        return self.apply(self.answer(self.send(*fired)))

    def press(self, button, value=1):
        ident = getattr(button, "id", button)
        return self.click((ident, value))

    def open_report(self, number, sample=None, source="pathogen-view-report"):
        fn = get_callback_fn(self.app, "pathogen-report-modal",
                             input_contains="pathogen-view-report")
        out = self._call(
            dash_mod, fn, _ctx(({"type": source, "taxid": number}, 1)),
            [1], [], None, self.config, sample or "All Samples")
        self.report_data = out[16]
        return out

    def dialog(self):
        """(text, button label, whether the button is shown)."""
        fn = get_callback_fn(self.app, "pathogen-modal-acknowledgement",
                             input_contains="pathogen-report-data")
        text, label, style = fn(self.report_data, self.seen)
        return text, label, style.get("display") != "none"

    def follow(self, *fired):
        fn = get_callback_fn(self.app, "acknowledgements-seen",
                             input_contains="acknowledgements-announced")
        self.seen = fn(None, 1, self.seen, self.shown_dir)
        return self.seen


@pytest.fixture
def tab(app, results):
    return Tab(app, results)


def _records(folder):
    return read_log(str(folder)).records


def _button(tab, taxid):
    return tab.buttons()[f"{taxid}:none"]


# --------------------------------------------------------------------------- #
# The buttons
# --------------------------------------------------------------------------- #

def test_critical_and_high_risk_cards_offer_acknowledge(tab):
    buttons = tab.buttons()
    assert set(buttons) == {"263:none", "13373:none"}   # not E. coli
    assert {n.id["reads"] for n in buttons.values()} == {1000, 120}
    assert {_all_text(n).strip() for n in buttons.values()} == {"Acknowledge"}


def test_no_card_offers_dismiss(app, tab, tmp_path):
    from nanometa_live.app.app import create_app
    assert "dismiss" not in str(tab.render()).lower()
    assert not [k for k, spec in app.callback_map.items()
                if "pathogen-dismiss" in str(spec["inputs"])]
    full = create_app(dict(tab.config), str(tmp_path), MagicMock())
    assert "pathogen-dismiss" not in str(full.layout)
    assert not [k for k, spec in full.callback_map.items()
                if "pathogen-dismiss" in str(spec["inputs"])]


def test_the_app_registers_the_buttons_the_follow_and_their_stores(tab, tmp_path):
    from nanometa_live.app.app import create_app
    full = create_app(dict(tab.config), str(tmp_path), MagicMock())
    ids = {getattr(n, "id", None) for n in _walk(full.layout)
           if isinstance(getattr(n, "id", None), str)}
    assert {"acknowledgements-seen", "acknowledgements-announced",
            "dashboard-acknowledgement-line", DIALOG,
            "pathogen-modal-acknowledgement", "alert-panel-dir",
            "acknowledge-request", "acknowledge-answered"} <= ids
    _answer_fn(full)
    assert [key for key, spec in full.callback_map.items()
            if CARD in str(spec["inputs"])] == ["acknowledge-request.data"]
    get_callback_fn(full, "acknowledgements-seen",
                    input_contains="acknowledgements-announced")


@pytest.mark.parametrize("identity", [
    (263, None), (None, 4005020), (562, 4000553), (9_000_000_123, 4005020)])
def test_a_buttons_id_names_the_entry_exactly(identity):
    ident = ack_button_id(identity, 1234)
    assert identity_from_text(ident["entry"]) == identity
    assert ident["reads"] == 1234
    # Dash matches an id on strings, numbers and booleans.
    assert all(isinstance(v, (str, int)) for v in ident.values())


@pytest.mark.parametrize("text", [
    None, "", "263", "263:", "a:b", "263:none:1", 263, "none:none", "1.5:none"])
def test_a_text_that_names_no_entry_is_none(text):
    assert identity_from_text(text) is None


def test_a_newly_rendered_button_acknowledges_nothing(tab, results):
    button = _button(tab, 263)
    for value in (None, 0):
        with pytest.raises(PreventUpdate):
            tab.press(button, value)
    with pytest.raises(PreventUpdate):
        tab.click()
    # Every card's button is added by one render.
    with pytest.raises(PreventUpdate):
        tab.click(*[(b.id, None) for b in tab.buttons().values()])
    assert not (results / ACK_FILE).exists()


def test_the_clicked_button_counts_not_the_first_listed(tab, results):
    buttons = tab.buttons()
    tab.click((buttons["13373:none"].id, None), (buttons["263:none"].id, 1))
    assert [r.name for r in _records(results)] == ["Francisella tularensis"]


FORKS = [(4000549, "Escherichia coli", 100), (4000558, "Escherichia coli_E", 40),
         (4000553, "Escherichia coli_F", 11)]


def test_fork_cards_acknowledge_their_own_entry(tab, results):
    """Three entries on the one NCBI taxid 562."""
    _write_reports(results, FORKS)
    _watch(*({"taxid": 562, "db_taxid": node, "name": name,
              "threat_level": "critical", "alert_threshold": 10}
             for node, name, _ in FORKS))
    buttons = tab.buttons()
    assert set(buttons) == {f"562:{node}" for node, _, _ in FORKS}
    toast = tab.press(buttons["562:4000553"])
    assert toast["message"] == "Acknowledged Escherichia coli_F at 22 reads."
    (record,) = _records(results)
    assert (record.name, record.taxid, record.db_taxid) == (
        "Escherichia coli_F", 562, 4000553)
    assert set(tab.buttons()) == {"562:4000549", "562:4000558"}


def test_a_synthetic_taxid_is_carried_as_the_hit_holds_it(tab, results):
    _write_reports(results, [(4005020, "Bacillus_A anthracis", 500)])
    _watch({"db_taxid": 4005020, "name": "Bacillus_A anthracis",
            "threat_level": "critical", "alert_threshold": 10})
    (button,) = tab.buttons().values()
    assert tab.press(button)["message"].startswith("Acknowledged ")
    assert _records(results)[0].taxid is None
    assert tab.buttons() == {}


def test_a_card_without_a_report_key_still_offers_acknowledge():
    """Two cards that list each other's numbers have no View Report; their
    entries are still told apart by the pair."""
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from nanometa_live.viewmodels.alerts import build_alert_panel
    hits = [{"name": name, "taxid": a, "db_taxid": b, "detected_taxid": b,
             "threat_level": level, "reads": 50}
            for name, a, b, level in (("A", 632, 263, "critical"),
                                      ("B", 263, 632, "high"))]
    panel = build_alert_panel(hits, {}, None)
    assert [c.report_key for c in panel.cards] == [None, None]
    rendered, _ = render_alert_panel(panel, EMPTY_LOG)
    assert {n.id["entry"] for n in _walk(rendered)
            if isinstance(getattr(n, "id", None), dict)
            and n.id["type"] == CARD} == {"632:263", "263:632"}


# --------------------------------------------------------------------------- #
# The answer
# --------------------------------------------------------------------------- #

def test_the_toast_says_recorded_only_when_it_was(tab, results):
    button = _button(tab, 263)
    with patch("nanometa_live.core.workflow.acknowledgements.os.fsync",
               side_effect=OSError(28, "No space left on device")):
        toast = tab.press(button)
    assert toast == {
        "title": "Not recorded", "color": "danger",
        "message": "Not recorded: the acknowledgement could not be written "
                   "(OSError). Nothing was changed."}
    assert _records(results) == () and tab.seen is None
    assert "263:none" in tab.buttons()

    toast = tab.press(button)
    assert toast["message"] == "Acknowledged Francisella tularensis at 1,000 reads."
    assert toast["color"] == "info"
    (record,) = _records(results)
    assert (record.reads, record.made_in, record.threat_level) == (
        1000, "dash", "critical")


def test_a_double_click_and_the_dialog_give_one_line(tab, results):
    button = _button(tab, 263)
    tab.open_report(263)
    assert tab.dialog()[2] is True
    tab.press(button)
    again = tab.press(button, 2)
    dialog = tab.press(DIALOG)
    assert len(_records(results)) == 1
    for toast in (again, dialog):
        assert toast["message"] == ("Francisella tularensis was already "
                                    "acknowledged at 1,000 reads.")
        assert toast["color"] == "info"


def test_the_reads_recorded_are_the_ones_the_card_showed(tab, results):
    button = _button(tab, 263)
    _write_reports(results, [(263, "Francisella tularensis", 900)], age=60)
    tab.press(button)
    assert _records(results)[0].reads == 1000
    assert _all_text(_button(tab, 263)).strip() == "Acknowledge again"


def test_a_tab_on_another_folder_is_refused(tab, results, tmp_path):
    """The session moved to another folder; this tab still shows the old."""
    button = _button(tab, 263)
    other = tmp_path / "other"
    _write_reports(other, ROWS)
    hold_config(_config(other))
    toast = tab.press(button)
    assert (toast["message"], toast["color"]) == (va.FOLDER_CHANGED, "warning")
    assert not _records(results) and not _records(other)


def test_the_dialog_names_the_folder_its_report_was_read_from(
        tab, results, tmp_path):
    """The dialog stays open while the tab follows the session to another
    folder."""
    tab.open_report(263)
    other = tmp_path / "other"
    _write_reports(other, ROWS)
    hold_config(_config(other))
    tab.shown_dir = tab.panel_dir = str(other)
    assert tab.press(DIALOG)["message"] == va.FOLDER_CHANGED
    assert not _records(results) and not _records(other)


def test_a_card_of_run_a_is_never_recorded_in_run_b(tab, results, tmp_path):
    """The session and the tab's results-dir-path have moved to run B, which
    holds the same organism at fewer reads; the cards of run A still stand."""
    button = _button(tab, 263)
    run_b = tmp_path / "run_b"
    _write_reports(run_b, [(263, "Francisella tularensis", 60)])
    hold_config(_config(run_b))
    tab.shown_dir, tab.config = str(run_b), _config(run_b)
    toast = tab.press(button)
    assert (toast["message"], toast["color"]) == (va.FOLDER_CHANGED, "warning")
    assert not _records(results) and not _records(run_b)
    # Once the panel is drawn from run B, its own card is.
    tab.press(_button(tab, 263))
    assert [r.reads for r in _records(run_b)] == [120]
    assert not _records(results)


def test_a_panel_without_cards_names_no_folder(tab, results):
    tab.render()
    assert tab.panel_dir == str(results)
    tab.config = {}
    tab.render()
    assert tab.panel_dir is None


def test_an_organism_that_left_the_alerts_is_refused(tab, results):
    button = _button(tab, 263)
    _watch(MALLEI)
    toast = tab.press(button)
    assert "no longer needs action" in toast["message"]
    assert toast["color"] == "warning" and not _records(results)


def test_results_that_are_gone_are_not_called_no_longer_an_alert(tab, results):
    button = _button(tab, 263)
    results.rename(results.with_name("detached"))
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    clear_all_loader_caches()
    assert tab.press(button)["message"] == va.RESULTS_UNREAD


@pytest.mark.parametrize("status, transition", [
    ({}, "start"), ({"running": True, "starting": True}, None)])
def test_a_starting_analysis_refuses(tab, results, backend, status, transition):
    button = _button(tab, 263)
    backend.status, backend.transition = status, transition
    toast = tab.press(button)
    assert (toast["message"], toast["color"]) == (va.STARTING, "warning")
    assert not _records(results)


def test_a_transition_that_cannot_be_read_refuses_nothing(tab, results, backend):
    backend.transition = RuntimeError("no")
    assert tab.press(_button(tab, 263))["message"].startswith("Acknowledged ")


def test_a_crafted_click_is_answered_not_raised(tab, results):
    for ident in ({"type": CARD, "entry": "x", "reads": 5},
                  {"type": CARD, "entry": "263:none", "reads": "many"}, DIALOG):
        toast = tab.press(ident)
        assert toast["message"] == va.NOT_UNDERSTOOD, ident
    assert not _records(results)


def test_a_failure_while_deciding_is_stated_with_its_type_only(tab, results):
    button = _button(tab, 263)
    with patch.object(ack_mod, "gather_verdict",
                      side_effect=RuntimeError("/secret/path")):
        toast = tab.press(button)
    assert toast["color"] == "danger"
    assert "(RuntimeError)" in toast["message"]
    assert "/secret" not in str(toast)


def test_a_click_reads_the_results_once(tab):
    """The verdict and its panel are one computation: the panel is built from
    the verdict's hits, not from a second load."""
    from nanometa_live.viewmodels import verdict as vm
    button = _button(tab, 263)
    loads = []
    real = vm.load_kraken_data

    def counting(main_dir, sample, *a, **k):
        loads.append(sample)
        return real(main_dir, sample, *a, **k)

    with patch.object(vm, "load_kraken_data", counting), \
            patch.object(dash_mod, "load_kraken_data", counting):
        tab.press(button)
    assert loads.count("All Samples") == 1


def _by_hand(results, *clicks):
    return [{"entry": entry, "reads": reads, "results_dir": str(results),
             "at": at} for at, (entry, reads) in enumerate(clicks, 1)]


def test_a_page_from_another_machine_cannot_acknowledge(app, results):
    far = Tab(app, results, peer=LAN_PEER)
    toast = far.apply(far.answer(_by_hand(results, ("263:none", 1000))))
    assert toast == {"title": "Change refused", "color": "warning",
                     "message": LOOPBACK_SENTENCE}
    assert (far.seen, far.answered) == (None, 1)
    assert not (results / ACK_FILE).exists()


# --------------------------------------------------------------------------- #
# The request between the click and the answer
# --------------------------------------------------------------------------- #

def test_the_request_store_is_the_servers_only_input(app):
    """With the buttons as an Input, a render of the panel (it adds buttons)
    requested the callback again and dash-renderer discarded the answer of
    the click in flight."""
    (spec,) = [s for key, s in app.callback_map.items()
               if "notification-trigger" in key
               and "acknowledge-request" in str(s["inputs"])]
    assert [i["id"] for i in spec["inputs"]] == ["acknowledge-request"]
    for key, other in app.callback_map.items():
        if CARD in str(other["inputs"]) or DIALOG in str(other["inputs"]):
            assert key == "acknowledge-request.data"


def test_a_click_carries_what_its_control_showed(tab, results):
    card, = tab.send((_button(tab, 263).id, 1))
    assert {k: card[k] for k in ("entry", "reads", "results_dir")} == {
        "entry": "263:none", "reads": 1000, "results_dir": str(results)}
    tab.open_report(13373)
    tab.panel_dir = "/another"
    dialog = tab.send((DIALOG, 1))[-1]
    assert (dialog["entry"], dialog["reads"], dialog["results_dir"]) == (
        "13373:none", 120, str(results))


def test_two_quick_clicks_are_both_recorded_and_both_stated(tab, results):
    """The second click replaces the callback of the first, whose answer is
    then never applied: the second request carries both."""
    buttons = tab.buttons()
    first = tab.send((buttons["263:none"].id, 1))
    second = tab.send((buttons["13373:none"].id, 1))
    assert [c["entry"] for c in second] == ["263:none", "13373:none"]
    tab.answer(first)                                  # discarded
    toast = tab.apply(tab.answer(second))
    assert toast == {
        "title": "Alert acknowledged", "color": "info",
        "message": "Francisella tularensis was already acknowledged at "
                   "1,000 reads. Acknowledged Burkholderia mallei at 120 "
                   "reads."}
    assert [r.name for r in _records(results)] == [
        "Francisella tularensis", "Burkholderia mallei"]
    assert tab.seen == list(log_stamp(str(results)))


def test_a_discarded_failure_is_stated_by_the_next_answer(tab, results):
    """Neither outcome is lost when one of two quick clicks is refused."""
    buttons = tab.buttons()
    _watch(MALLEI)                         # F. tularensis left the watchlist
    tab.send((buttons["263:none"].id, 1))
    toast = tab.click((buttons["13373:none"].id, 1))
    assert toast["title"] == "Not every alert was recorded"
    assert toast["color"] == "warning"
    assert "this organism no longer needs action" in toast["message"]
    assert "Acknowledged Burkholderia mallei at 120 reads." in toast["message"]


def test_several_failed_writes_name_their_organisms(tab, results):
    buttons = tab.buttons()
    tab.send((buttons["263:none"].id, 1))
    with patch("nanometa_live.core.workflow.acknowledgements.os.fsync",
               side_effect=OSError(28, "full")):
        toast = tab.click((buttons["13373:none"].id, 1))
    assert (toast["title"], toast["color"]) == ("Not recorded", "danger")
    for name in ("Francisella tularensis: Not recorded",
                 "Burkholderia mallei: Not recorded"):
        assert name in toast["message"]
    assert tab.seen is None


def test_an_answered_click_is_not_sent_again(tab):
    buttons = tab.buttons()
    tab.click((buttons["263:none"].id, 1))
    assert [c["entry"] for c in tab.send((buttons["13373:none"].id, 1))] == [
        "13373:none"]


def test_a_click_without_an_answer_is_sent_again_for_a_minute_only():
    old = {"entry": "263:none", "reads": 5, "results_dir": "/r", "at": 1000}
    fired = [{"prop_id": json.dumps(ack_button_id((13373, None), 7))
              + ".n_clicks", "value": 1}]
    for now, entries in ((60_000, ["263:none", "13373:none"]),
                         (61_001, ["13373:none"])):
        request = browser_request(fired, ["/r", {}, [old], None], now)
        assert [c["entry"] for c in request] == entries
    # Two clicks in one millisecond are told apart, and a repeated one is
    # sent once, as the later of the two.
    again = browser_request(fired, ["/r", {}, request, None],
                            request[0]["at"])
    assert len(again) == 1 and again[0]["at"] == request[0]["at"] + 1


def test_a_crafted_request_is_answered_not_raised(tab, results):
    for request in ("x", {"a": 1}, [None], [{"entry": "263:none"}],
                    [{"entry": ["a"], "reads": 5, "results_dir": 3}]):
        toast, seen, _at = tab.answer(request)
        assert toast["message"] == va.NOT_UNDERSTOOD, request
        assert seen is no_update
    for request in (None, []):
        with pytest.raises(PreventUpdate):
            tab.answer(request)


# --------------------------------------------------------------------------- #
# The Pathogen Report dialog
# --------------------------------------------------------------------------- #

def test_the_dialogs_button_is_shown_only_for_an_action_required_hit(tab):
    tab.open_report(263)
    assert tab.dialog() == (
        "The alert counts 1,000 reads in all samples.", "Acknowledge", True)
    tab.open_report(562)                          # moderate
    assert tab.dialog() == (None, None, False)
    tab.open_report(1280, source="organism-view-report")   # not found
    assert tab.dialog() == (None, None, False)
    tab.report_data = {}                          # nothing opened yet
    assert tab.dialog() == (None, None, False)


def test_the_dialog_of_one_sample_states_and_records_the_alerts_reads(
        tab, results):
    """The dialog shows barcode01's 500 reads; the alert counts 1,000."""
    out = tab.open_report(263, sample="barcode01")
    assert out[6] == "500"
    assert "1,000 reads in all samples" in tab.dialog()[0]
    assert tab.press(DIALOG)["message"].endswith("at 1,000 reads.")
    assert _records(results)[0].reads == 1000


def test_the_dialog_follows_an_acknowledgement(tab):
    tab.open_report(263)
    tab.press(DIALOG)
    text, _label, shown = tab.dialog()
    assert shown is False
    assert "Acknowledged " in text and text.endswith(" at 1,000 reads")


def test_opening_a_report_closes_nothing_and_logs_nothing(app):
    """The dialog's Acknowledge is the one callback's, not a close button."""
    for key, spec in app.callback_map.items():
        if "pathogen-report-modal.is_open" in key:
            assert DIALOG not in str(spec["inputs"])


# --------------------------------------------------------------------------- #
# What Dash states is what the API states
# --------------------------------------------------------------------------- #

@pytest.fixture
def rig(results, tmp_path):
    return Rig(tmp_path, results)


def _steps(rig, tab):
    """Nothing acknowledged, one at fewer reads, both, an unreadable log."""
    yield
    assert rig.acknowledge(rig.card("Francisella tularensis"),
                           reads=400).status_code == 200
    yield
    for button in tab.buttons().values():
        tab.press(button)
    yield
    path = Path(tab.shown_dir) / ACK_FILE
    path.unlink()
    path.mkdir()
    yield


def test_the_line_under_the_banner_matches_the_api(rig, tab):
    seen = []
    for _ in _steps(rig, tab):
        tab.render()
        assert (tab.line or None) == rig.line()
        seen.append(tab.line)
    assert seen == ["No alerts acknowledged yet",
                    "1 of 2 alerts acknowledged; 1 has more reads since",
                    "2 of 2 alerts acknowledged", va.LOG_UNREADABLE]
    _watch(COLI)
    rig.hub.tick()
    tab.render()
    assert not tab.line and rig.line() is None


def test_the_line_changes_nothing_of_the_banner(app, tab, results):
    fn = get_callback_fn(app, "dashboard-verdict-banner",
                         input_contains=FINGERPRINT)

    def banner():
        with patch.object(dash_mod, "ctx", _ctx((FINGERPRINT, 1))), \
                patch.object(dash_mod, "datetime") as clock:
            clock.now.return_value.strftime.return_value = "12:00:00"
            return str(fn(tab.fingerprint, None, 1, None, tab.config, {},
                          None))

    before = banner()
    tab.press(_button(tab, 263))
    assert banner() == before and "cknowledged" not in before


def _card_states(tab):
    """{organism: (text, label, reads and entry of the button)} by card."""
    out = {}
    rendered = tab.render()
    texts = {n.id["entry"]: _all_text(n) for n in _walk(rendered)
             if isinstance(getattr(n, "id", None), dict)
             and n.id.get("type") == "pathogen-acknowledgement"}
    labels = {n.id["entry"]: n for n in _walk(rendered)
              if isinstance(getattr(n, "id", None), dict)
              and n.id.get("type") == CARD}
    for entry in set(texts) | set(labels):
        button = labels.get(entry)
        out[entry] = (texts.get(entry) or None,
                      None if button is None else _all_text(button).strip(),
                      None if button is None else button.id["reads"])
    return out


def test_the_card_text_matches_the_api(rig, tab):
    for _ in _steps(rig, tab):
        api = {}
        for card in rig.cards():
            state = card["acknowledgement"]
            if state is not None:
                entry = identity_text((card["entry"]["taxid"],
                                       card["entry"]["db_taxid"]))
                api[entry] = (state["text"], state["button"],
                              card["reads"] if state["can"] else None)
        assert len(api) == 2
        assert _card_states(tab) == api


def _is_ack(node):
    ident = getattr(node, "id", None)
    return (isinstance(ident, dict)
            and ident.get("type") in (CARD, "pathogen-acknowledgement"))


def _outline(component):
    """The component tree without its Acknowledge parts: each element's
    type, class, style and own texts, in order."""
    children = getattr(component, "children", None)
    children = children if isinstance(children, (list, tuple)) else [children]
    out = [(type(component).__name__, getattr(component, "className", None),
            str(getattr(component, "style", None)),
            [c for c in children if isinstance(c, (str, int))])]
    for child in children:
        if hasattr(child, "to_plotly_json") and not _is_ack(child):
            out.extend(_outline(child))
    return out


def test_an_acknowledgement_changes_nothing_else_of_a_card(tab):
    """Tone, order, counts, texts and View Report are what they were."""
    before = tab.render()
    tab.press(_button(tab, 263))
    after = tab.render()
    assert [n.id for n in _walk(after) if _is_ack(n)] != [
        n.id for n in _walk(before) if _is_ack(n)]
    assert _outline(after) == _outline(before)


def test_an_acknowledged_card_has_one_text_and_one_button(tab, results):
    """The Dashboard's element budget: a text beside the button a card had
    before, and no more."""
    button = _button(tab, 263)
    _write_reports(results, [(263, "Francisella tularensis", 900)], age=60)
    tab.press(button)
    parts = [n for n in _walk(tab.render()) if _is_ack(n)]
    assert [len(list(_walk(n))) for n in parts] == [1, 2]   # the icon


# --------------------------------------------------------------------------- #
# Following
# --------------------------------------------------------------------------- #

def test_an_acknowledgement_made_elsewhere_reaches_an_open_tab(rig, tab, results):
    tab.render()
    with pytest.raises(PreventUpdate):
        tab.follow()                                  # nothing recorded yet
    rig.acknowledge(rig.card("Francisella tularensis"))
    seen = tab.follow()
    assert seen == list(log_stamp(str(results)))
    tab.render(("acknowledgements-seen", seen))
    assert tab.line == "1 of 2 alerts acknowledged"
    assert set(tab.buttons()) == {"13373:none"}

    # A quiet tick is one os.stat and no update.
    calls = []
    real = os.stat
    with patch("nanometa_live.core.workflow.acknowledgements.os.stat",
               side_effect=lambda *a, **k: calls.append(a) or real(*a, **k)), \
            patch("builtins.open", side_effect=AssertionError("opened")), \
            pytest.raises(PreventUpdate):
        tab.follow()
    assert len(calls) == 1


def test_the_follow_rewrites_nothing_after_dashs_serialisation(tab, results):
    """The Store holds the stamp as JSON gives it back."""
    import json
    tab.press(_button(tab, 263))
    tab.seen = json.loads(json.dumps(tab.seen))
    with pytest.raises(PreventUpdate):
        tab.follow()


def test_a_folder_change_is_followed(app, tab, results, tmp_path):
    tab.press(_button(tab, 263))
    other = tmp_path / "other"
    _write_reports(other, ROWS)
    tab.shown_dir = str(other)
    assert tab.follow() is None
    assert tab.seen is None


def test_a_second_tab_renders_it_too(app, results):
    """What a tab has rendered is its own Store, never a module variable."""
    first, second = Tab(app, results), Tab(app, results)
    first.render(), second.render()
    first.press(_button(first, 263))
    first.render(("acknowledgements-seen", first.seen))
    assert first.line == "1 of 2 alerts acknowledged"
    assert second.follow() == first.seen
    second.render(("acknowledgements-seen", second.seen))
    assert second.line == "1 of 2 alerts acknowledged"
    with pytest.raises(PreventUpdate):
        second.follow()


def test_the_follow_is_a_main_process_callback_on_two_inputs(app):
    for key, spec in app.callback_map.items():
        inputs = {i["id"] for i in spec["inputs"]}
        if "acknowledgements-announced" in inputs:
            assert inputs == {"acknowledgements-announced", "update-interval"}
            assert not spec.get("background")
            return
    raise AssertionError("no follow")


def test_the_panel_and_the_dialog_follow_the_tabs_stamp(app):
    for output in ("dashboard-pathogen-alert-container",
                   "pathogen-modal-acknowledgement"):
        (spec,) = [s for key, s in app.callback_map.items() if output in key]
        assert "acknowledgements-seen" in {i["id"] for i in spec["inputs"]}
