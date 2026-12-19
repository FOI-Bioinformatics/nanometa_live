"""The exit criterion of plan 4b in a browser: a run is configured and started
from /v2 alone, and Dash and /v2 stay consistent (plan 4b Task 9).

Every server here is the configuration server of ``conftest.py``
(``configuration_server``): 4a's run-control harness, a real
``BackendManager`` whose workflow manager records the configuration of each
Start (``RecordingWorkflow``, tests/e2e/configuration_rig.py), the real
readiness gate over a fixed checklist and the configuration service that
``build_asgi_app`` installs. With ``full_dash`` the application's Dash
interface is served at "/" beside /v2, both reaching the one service.

Expected words come from Python: the field labels from ``GET /config``, the
notices from the service's answers and the module constants that build
them. Pages are opened at 127.0.0.1, a loopback name: the configuration is
read only on this machine and the read guard checks the Host.

The two latency budgets of the plan (a Dash Apply reaching an open /v2
page within 3 s; a /v2 Apply reaching a Dash tab within one Dash poll
interval plus 1 s) are measured from just before the click to the first
check that sees the value, polled every 25 ms, over five Applies each, and
printed with the 1-minute load average.
"""

import json
import os
import statistics
import time
from pathlib import Path

import pytest

from nanometa_live.app.utils.config_follow import DRAFT_STALE_NOTE as STALE_DRAFT
from nanometa_live.viewmodels.configuration import FOLDER_PINNED_NOTE

from .conftest import new_context
from .configuration_rig import input_folder, kraken_database
from .test_v2_dashboard import wait_until
from .test_v2_run_control import (
    COMPLETE, RUNNING, _badge, _button, _start_available)
from .test_v2_run_control_shell import _opened, _outside, _serious

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
APPLY = "Apply Settings"
NOTICES = "Configuration notices"
DOM_BUDGET = 1_500
#: A Dash Apply to an open /v2 Configuration page showing the new value.
DASH_TO_V2_BUDGET_S = 3.0
#: Added to one Dash poll interval for a /v2 Apply to reach a Dash tab.
V2_TO_DASH_MARGIN_S = 1.0
LATENCY_RUNS = 5
POLL_S = 0.025

_RECORD_TOASTS = """() => {
  window.__nmToasts = [];
  const box = document.getElementById('toast-container');
  new MutationObserver((records) => {
    for (const record of records) for (const node of record.addedNodes) {
      if (node.classList && node.classList.contains('toast-notification'))
        window.__nmToasts.push(node.textContent);
    }
  }).observe(box, {childList: true});
}"""


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _load() -> float:
    return round(os.getloadavg()[0], 2)


def _view(server) -> dict:
    return server.get_json("/api/v1/config")["view"]


def _label(view, key) -> str:
    return next(f["label"] for g in view["groups"] for f in g["fields"] if f["key"] == key)


def _real(path) -> str:
    return os.path.realpath(str(path))


def _field(page, view, key):
    return page.get_by_label(_label(view, key), exact=True)


def _apply_v2(page):
    """Click Apply on the /v2 page and return the answer to its PUT."""
    with page.expect_response(lambda r: r.url.endswith("/api/v1/config")
                              and r.request.method == "PUT") as answer:
        page.get_by_role("button", name=APPLY).click()
    return answer.value


def _summary(times) -> str:
    return (f"min {min(times):.3f} s, median {statistics.median(times):.3f} s, "
            f"max {max(times):.3f} s over {len(times)}")


# --------------------------------------------------------------------------- #
# The Dash tab
# --------------------------------------------------------------------------- #

def _is_follow(response) -> bool:
    """An answered Dash callback whose outputs include the tab's config-version."""
    request = response.request
    return (request.method == "POST" and response.url.endswith("/_dash-update-component")
            and response.status == 200 and "config-version" in (request.post_data or ""))


def _open_dash_configuration(page, server) -> None:
    """Dash's Configuration tab, after the tab has followed the service (an
    edit made before the first follow is refused once as stale, a known
    limit of Task 6) and its form holds the service's run name."""
    followed = []
    page.on("response", lambda r: followed.append(r.url) if _is_follow(r) else None)
    page.goto(server + "/")
    page.locator("#close-welcome-modal").click()
    _expect()(page.locator("#welcome-modal")).to_have_count(0)
    deadline = time.monotonic() + 30
    while not followed:
        if time.monotonic() > deadline:
            raise AssertionError("the Dash tab did not follow the configuration service")
        page.wait_for_timeout(50)
    page.locator(".tab-config").click()
    _expect()(page.locator("#analysis-name-input")).to_have_value(_run_name(server))
    page.evaluate(_RECORD_TOASTS)


def _run_name(server) -> str:
    view = _view(server)
    return next(f["value_text"] for g in view["groups"] for f in g["fields"]
                if f["key"] == "analysis_name")


def _dash_toasts(page) -> list:
    return page.evaluate("window.__nmToasts")


#: In the /v2 page: record Date.now() at the first check, every 10 ms, at
#: which the field labelled args[0] shows args[1].
_WATCH_FIELD = """([label, text]) => {
  window.__nmSeen = null;
  const field = [...document.querySelectorAll('input')].find((el) =>
    el.labels && [...el.labels].some((l) => l.textContent.replace('*', '').trim() === label));
  const timer = setInterval(() => {
    if (field.value === text) { window.__nmSeen = Date.now(); clearInterval(timer); }
  }, 10);
}"""


def _dash_settled(page, applied: str) -> None:
    """Wait until the tab announced its Apply of ``applied`` and its form
    takes edits again (the form's fields are disabled while an Apply is
    answered)."""
    wait_until(lambda: any(f"Analysis name: {applied}" in t for t in _dash_toasts(page)),
               20, f"Dash's Apply of {applied!r} to be announced")
    _expect()(page.locator("#config-form-fields[disabled]")).to_have_count(0)


def _is_dash_call(request) -> bool:
    return request.method == "POST" and request.url.endswith("/_dash-update-component")


def _outputs(request) -> str:
    try:
        return str(json.loads(request.post_data or "{}").get("output", ""))
    except ValueError:
        return ""


def _changed(request) -> list:
    try:
        return list(json.loads(request.post_data or "{}").get("changedPropIds") or [])
    except ValueError:
        return []


def _is_apply_call(request) -> bool:
    """Dash's Apply (fired by the apply-config-request Store)."""
    return _is_dash_call(request) and "apply-config-request.data" in _changed(request)


def _is_follow_call(request) -> bool:
    """The tab's follow of the configuration service, brought by the
    event-stream bridge (config-announced)."""
    return _is_dash_call(request) and "config-announced.data" in _changed(request)


def _is_draft_call(request, value: str) -> bool:
    """Dash's form-change check (it writes the draft and the form's
    initialised flag, never the copy) for a form holding ``value``."""
    outputs = _outputs(request)
    return (_is_dash_call(request) and "config-form-draft.data" in outputs
            and "config-form-initialized.data" in outputs and "app-config.data" not in outputs
            and json.dumps(value) in (request.post_data or ""))


def _dash_edit(page, locator, value: str, *, select: bool = False) -> None:
    """Edit a Dash form control and wait for the form-change check of the
    new value to be answered (the draft and the Modified flag written), so
    an Apply that follows carries the edit and its version."""
    with page.expect_response(lambda r: _is_draft_call(r.request, value)):
        if select:
            locator.select_option(value)
        else:
            locator.fill(value)


class DashCalls:
    """The page's Dash callback requests, with a hold on chosen ones.

    ``hold(name, predicate, response=True)``: every matching request is
    sent and its answer withheld (``response=True``), or the request itself
    is withheld (``response=False``), until ``release(name)``, which lets
    them through in the order they came and ends the hold. ``idle()`` waits
    until no callback request is in flight apart from the held ones, over
    four checks 50 ms apart (the renderer dispatches a callback brought by
    an answer within the same task, so a gap shorter than that does not
    occur between them)."""

    # The Stores of the form's modified state, which ``dump`` reports.
    FORM_STORES = ("config-modified", "config-form-draft", "config-draft-refused",
                   "config-form-initialized", "config-version",
                   "saved-config-snapshot", "refresh-form-trigger")

    def __init__(self, page):
        self.page = page
        self.inflight = set()
        self.rules = {}
        self.held = {}
        self.answers = []
        self.started = time.monotonic()
        page.on("request", lambda r: self.inflight.add(id(r)) if _is_dash_call(r) else None)
        page.on("response", lambda r: self.answers.append((time.monotonic(), r))
                if _is_dash_call(r.request) else None)
        page.on("requestfinished", lambda r: self.inflight.discard(id(r)))
        page.on("requestfailed", lambda r: self.inflight.discard(id(r)))
        page.route("**/_dash-update-component", self._route)

    def _route(self, route):
        for name, (predicate, response) in self.rules.items():
            if predicate(route.request):
                self.held[name].append((route, route.fetch() if response else None))
                return
        route.continue_()

    def hold(self, name, predicate, *, response: bool = True) -> None:
        self.rules[name] = (predicate, response)
        self.held[name] = []

    def wait_held(self, name, what: str) -> None:
        _wait_in(self.page, lambda: bool(self.held[name]), 20, what)

    def release(self, name) -> None:
        del self.rules[name]
        for route, answer in self.held.pop(name):
            if answer is None:
                route.continue_()
            else:
                route.fulfill(response=answer)

    def dump(self) -> str:
        """The answers that wrote a Store of the form's modified state, in
        the order they came, with what triggered them and what they wrote:
        the order of events when an assertion about the badge fails (it
        failed only on CI runners, PR #104)."""
        lines = []
        for at, response in self.answers:
            request = response.request
            outputs = _outputs(request)
            if not any(store in outputs for store in self.FORM_STORES):
                continue
            try:
                body = response.text()
            except Exception as exc:  # noqa: BLE001 - a diagnostic
                body = f"<{type(exc).__name__}>"
            try:
                states = {item.get("id"): item.get("value") for item in
                          json.loads(request.post_data or "{}").get("state") or []
                          if item.get("id") in self.FORM_STORES
                          and item.get("id") != "saved-config-snapshot"}
            except ValueError:
                states = {}
            lines.append(f"{at - self.started:7.3f} s {_changed(request)} "
                         f"-> {outputs[:160]}\n    states {str(states)[:500]}"
                         f"\n    answer {body[:700]}")
        return "\n".join(lines)

    def idle(self) -> None:
        quiet = 0
        deadline = time.monotonic() + 30
        while quiet < 4:
            if time.monotonic() > deadline:
                raise AssertionError("Dash callbacks did not settle")
            self.page.wait_for_timeout(50)
            withheld = sum(len(v) for v in self.held.values())
            quiet = quiet + 1 if len(self.inflight) <= withheld else 0


def _edit_kept_and_marked(page, field, calls) -> tuple:
    """(the field's value, whether the Modified badge is shown, the form's
    Store writes when either is not as expected) once the callbacks have
    settled. The badge is drawn by a callback that the check's answer sets
    off, and on a slow runner its request started about 380 ms after that
    answer, after ``idle`` had already found nothing in flight (PR #104,
    2026-12-15): it is waited for, then read again after the page settled,
    so a badge shown and then hidden still fails."""
    badge = page.locator("#config-modified-badge")
    try:
        _expect()(badge).to_be_visible(timeout=10_000)
    except AssertionError:
        pass
    calls.idle()
    shown, modified = field.input_value(), badge.is_visible()
    return shown, modified, (calls.dump() if (shown, modified) != ("Typed after", True)
                             else "")


def _wait_in(page, predicate, timeout_s: float, what: str) -> None:
    """``wait_until`` that lets Playwright deliver the page's events between
    checks (the sync API dispatches them only inside its own calls)."""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout_s} s waiting for {what}")
        page.wait_for_timeout(25)


def _wait_value(page, selector_or_locator, expected: str, timeout_s: float) -> float:
    """Seconds until the control shows ``expected``, polled every 25 ms."""
    locator = (page.locator(selector_or_locator) if isinstance(selector_or_locator, str)
               else selector_or_locator)
    start = time.monotonic()
    while True:
        if locator.input_value() == expected:
            return time.monotonic() - start
        if time.monotonic() - start > timeout_s:
            raise AssertionError(f"the control did not show {expected!r} "
                                 f"within {timeout_s} s (shows {locator.input_value()!r})")
        time.sleep(POLL_S)


# --------------------------------------------------------------------------- #
# The exit criterion
# --------------------------------------------------------------------------- #

def test_configure_and_start_from_v2_alone(configuration_server, page, external_requests):
    """A configuration that names no input folder and no database is made
    launchable on /v2/configuration (the input folder chosen in the folder
    dialog, the database and the run name typed), and Start in the header
    launches it: the fake workflow's configuration carries all three and
    the folder the page said the run writes to."""
    server = configuration_server(configured=False)
    inbox = input_folder(server.root, "chosen_inbox")
    database = kraken_database(server.root, "chosen_db")
    view = _view(server)
    expect = _expect()

    page.goto(server + "/v2/configuration")
    expect(page.get_by_role("button", name=APPLY)).to_be_enabled()
    # The input folder, from the folder dialog: the root typed, then the
    # dialog lists it and the folder is chosen from its list.
    folder = _field(page, view, "nanopore_output_directory")
    folder.fill(str(server.root))
    page.get_by_role("button",
                     name=f"Browse {_label(view, 'nanopore_output_directory')}").click()
    dialog = page.get_by_role("dialog", name="Select Directory")
    dialog.get_by_role("button", name="chosen_inbox", exact=True).click()
    expect(dialog.get_by_role("button", name="barcode01", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Select", exact=True).click()
    expect(dialog).to_have_count(0)
    assert _real(folder.input_value()) == _real(inbox)
    _field(page, view, "kraken_db").fill(str(database))
    _field(page, view, "analysis_name").fill("Configured on v2")

    answer = _apply_v2(page)
    assert answer.status == 200, answer.text()
    body = answer.json()
    expect(page.get_by_role("status", name=NOTICES)).to_contain_text(body["notice"]["title"])
    applied = body["view"]["derived_results_folder"]
    expect(page.get_by_text(applied, exact=False)).to_be_visible()

    # Start, from the header of the same page, once readiness has checked
    # the applied configuration.
    _start_available(server)
    expect(_button(page)).to_be_enabled()
    _button(page).click()
    expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    launched = server.workflow.launched
    assert len(launched) == 1
    assert _real(launched[0]["nanopore_output_directory"]) == _real(inbox)
    assert _real(launched[0]["kraken_db"]) == _real(database)
    assert launched[0]["analysis_name"] == "Configured on v2"
    assert _real(launched[0]["results_output_directory"]) == _real(applied)
    assert server.backend.get_status()["running"] is True
    assert external_requests == []


@pytest.mark.parametrize("order", ["dash_first", "v2_first", "together"])
def test_concurrent_applies_from_dash_and_v2(configuration_server, context, order):
    """Review Focus 1. A Dash tab and a /v2 page edit two fields each from
    the same configuration version and Apply; exactly one Apply is taken
    whole, the other is refused as stale and its interface shows the
    winner's values with the stale sentence; neither interface goes on
    showing a value the other overwrote."""
    from nanometa_live.api.config_service import STALE_MESSAGE, STALE_TITLE
    server = configuration_server(full_dash=True)
    view = _view(server)
    start_version = view["version"]
    v2, dash = context.new_page(), context.new_page()
    expect = _expect()
    try:
        v2.goto(server + "/v2/configuration")
        expect(v2.get_by_role("button", name=APPLY)).to_be_enabled()
        _open_dash_configuration(dash, server)
        assert _view(server)["version"] == start_version

        mine = {"v2": ("From v2", "docker"), "dash": ("From Dash", "singularity")}
        _field(v2, view, "analysis_name").fill(mine["v2"][0])
        _field(v2, view, "pipeline_profile").select_option(mine["v2"][1])
        _dash_edit(dash, dash.locator("#analysis-name-input"), mine["dash"][0])
        _dash_edit(dash, dash.locator("#pipeline-profile-input"), mine["dash"][1],
                   select=True)

        v2_answers = []
        v2.on("response", lambda r: v2_answers.append(r) if r.url.endswith("/api/v1/config")
              and r.request.method == "PUT" else None)
        dash_apply = dash.locator("#apply-config-button")
        v2_apply = v2.get_by_role("button", name=APPLY)

        def dash_answered():
            return any(t.startswith(("Changes Applied", STALE_TITLE))
                       for t in _dash_toasts(dash))

        if order == "dash_first":
            dash_apply.click()
            wait_until(dash_answered, 20, "Dash's Apply to be answered")
            v2_apply.click()
        elif order == "v2_first":
            v2_apply.click()
            wait_until(lambda: (v2.wait_for_timeout(25), v2_answers)[1], 20,
                       "the /v2 Apply to be answered")
            # The Dash tab follows the change and marks its edits stale (an
            # Apply sent before that follow is
            # test_a_dash_apply_refused_as_stale_shows_the_current_values).
            expect(dash.locator("#config-stale-note")).to_contain_text(STALE_DRAFT)
            dash_apply.click()
        else:
            dash_apply.click()
            v2_apply.click()
        wait_until(lambda: (v2.wait_for_timeout(25), v2_answers)[1], 20,
                   "the /v2 Apply to be answered")
        wait_until(dash_answered, 20, "Dash's Apply to be answered")

        v2_won = v2_answers[0].status == 200
        dash_won = any(t.startswith("Changes Applied") for t in _dash_toasts(dash))
        assert v2_won != dash_won, (v2_answers[0].status, _dash_toasts(dash))
        if order == "dash_first":
            assert dash_won
        if order == "v2_first":
            assert v2_won
        winner, loser = ("v2", "dash") if v2_won else ("dash", "v2")

        # Taken whole, and only once.
        final = _view(server)
        values = {f["key"]: f["value_text"] for g in final["groups"] for f in g["fields"]}
        assert (values["analysis_name"], values["pipeline_profile"]) == mine[winner]
        assert final["version"] != start_version
        assert final["version"].rsplit("-", 1)[0] == start_version.rsplit("-", 1)[0]
        assert int(final["version"].rsplit("-", 1)[1]) == int(start_version.rsplit("-", 1)[1]) + 1

        # The loser states the stale answer and shows the winner's values;
        # the winner shows its own; both interfaces agree with the service.
        if loser == "v2":
            assert v2_answers[0].status == 409
            assert v2_answers[0].json()["stale"]["message"] == STALE_MESSAGE
            expect(v2.get_by_role("alert", name=NOTICES)).to_contain_text(STALE_MESSAGE)
        else:
            stale = [t for t in _dash_toasts(dash) if t.startswith(STALE_TITLE)]
            assert stale and STALE_MESSAGE in stale[0], _dash_toasts(dash)
        expect(_field(v2, view, "analysis_name")).to_have_value(mine[winner][0])
        expect(_field(v2, view, "pipeline_profile")).to_have_value(mine[winner][1])
        expect(dash.locator("#analysis-name-input")).to_have_value(mine[winner][0])
        expect(dash.locator("#pipeline-profile-input")).to_have_value(mine[winner][1])
        expect(dash.locator("#config-stale-note")).to_have_text("")
        expect(dash.locator("#config-modified-badge")).to_be_hidden()
        final = _view(server)
        values = {f["key"]: f["value_text"] for g in final["groups"] for f in g["fields"]}
        assert (values["analysis_name"], values["pipeline_profile"]) == mine[winner]
        if loser == "dash":
            # The next Apply carries the current version: it is taken.
            dash.locator("#apply-config-button").click()
            wait_until(lambda: sum(t.startswith("Changes Applied")
                                   for t in _dash_toasts(dash)) == 1,
                       20, "Dash's next Apply to be taken")
            assert _run_name(server) == mine[winner][0]
    finally:
        v2.close()
        dash.close()


def test_a_dash_apply_reaches_an_open_v2_page_within_3_s(configuration_server, context):
    """Measured in the browser, on the clock both pages share (Date.now):
    from the click on Dash's Apply to the first check, every 10 ms in the
    /v2 page, at which its field shows the applied run name."""
    server = configuration_server(full_dash=True)
    view = _view(server)
    v2, dash = context.new_page(), context.new_page()
    times, loads = [], []
    try:
        v2.goto(server + "/v2/configuration")
        name = _field(v2, view, "analysis_name")
        _expect()(name).to_have_value(_run_name(server))
        label = _label(view, "analysis_name")
        _open_dash_configuration(dash, server)
        dash.evaluate("""() => document.getElementById('apply-config-button')
          .addEventListener('click', () => { window.__nmClick = Date.now(); },
                            {capture: true})""")
        for run in range(LATENCY_RUNS):
            text = f"Applied in Dash {run}"
            _dash_edit(dash, dash.locator("#analysis-name-input"), text)
            assert name.input_value() != text
            v2.evaluate(_WATCH_FIELD, [label, text])
            loads.append(_load())
            dash.locator("#apply-config-button").click()
            wait_until(lambda: v2.evaluate("window.__nmSeen") is not None, 15,
                       f"the /v2 page to show {text!r}")
            seen, clicked = v2.evaluate("window.__nmSeen"), dash.evaluate("window.__nmClick")
            times.append(round((seen - clicked) / 1000, 3))
            assert _run_name(server) == text
            _dash_settled(dash, text)
    finally:
        v2.close()
        dash.close()
    print(f"\nTIMING Dash Apply to /v2: {_summary(times)}; {times}; load {loads}")
    assert max(times) < DASH_TO_V2_BUDGET_S, f"{times} at load {loads}"


def test_a_v2_apply_reaches_a_dash_tab(configuration_server, context):
    from nanometa_live.core.config.config_loader import default_config
    server = configuration_server(full_dash=True)
    view = _view(server)
    # The Dash tab polls at the active cadence for its first ticks and at
    # the idle one after; the bound takes the shorter.
    interval = min(default_config()["update_interval_seconds"],
                   default_config()["idle_update_interval_seconds"])
    budget = interval + V2_TO_DASH_MARGIN_S
    v2, dash = context.new_page(), context.new_page()
    times, loads = [], []
    try:
        v2.goto(server + "/v2/configuration")
        _expect()(v2.get_by_role("button", name=APPLY)).to_be_enabled()
        _open_dash_configuration(dash, server)
        for run in range(LATENCY_RUNS):
            text = f"Applied on v2 {run}"
            _field(v2, view, "analysis_name").fill(text)
            loads.append(_load())
            start = time.monotonic()
            answer = _apply_v2(v2)
            assert answer.status == 200, answer.text()
            elapsed = time.monotonic() - start
            elapsed += _wait_value(dash, "#analysis-name-input", text, budget + 15)
            times.append(round(elapsed, 3))
    finally:
        v2.close()
        dash.close()
    print(f"\nTIMING /v2 Apply to Dash: {_summary(times)}; {times}; "
          f"budget {budget} s; load {loads}")
    assert max(times) < budget, f"{times} at load {loads}"


def test_a_mid_run_apply_from_v2(configuration_server, page, external_requests):
    """Review Focus 2, as ruled: an Apply during a run that edits the input
    folder, the results folder and the run name keeps the run's folders
    (read from the launched configuration), says that the folder edits were
    not applied and names the folder the next Start writes to; the run goes
    on; after it ends, Start launches the run's input folder into the folder
    the notice named, under the new run name."""
    from nanometa_live.viewmodels.configuration_apply import (
        FOLDERS_NOT_APPLIED, NEXT_RUN_FOLDER)
    server = configuration_server()
    expect = _expect()
    _start_available(server)
    page.goto(server + "/v2/configuration")
    expect(_button(page)).to_be_enabled()
    _button(page).click()
    expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    first = server.workflow.launched[0]
    run_folder = first["results_output_directory"]

    view = _view(server)
    assert view["run_pinned"] is True
    expect(page.get_by_text(view["pinned_note"], exact=False).first).to_be_visible()
    expect(page.get_by_text(FOLDER_PINNED_NOTE).first).to_be_visible()
    other_inbox = input_folder(server.root, "other_inbox")
    elsewhere = server.root / "elsewhere"
    _field(page, view, "nanopore_output_directory").fill(str(other_inbox))
    _field(page, view, "results_dir_override").fill(str(elsewhere))
    _field(page, view, "analysis_name").fill("Next run")
    answer = _apply_v2(page)
    assert answer.status == 200, answer.text()
    notice = answer.json()["notice"]
    from nanometa_live.api.config_service import get_config_service
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    stored = get_config_service().config()
    next_folder = resolve_run_outdir(stored)
    assert notice["title"] == "Changes Applied (run in progress)"
    assert FOLDERS_NOT_APPLIED in notice["message"]
    assert NEXT_RUN_FOLDER.format(folder=next_folder) in notice["message"]
    assert _real(next_folder) != _real(run_folder)
    notices = page.get_by_role("status", name=NOTICES)
    expect(notices).to_contain_text(FOLDERS_NOT_APPLIED)
    expect(notices).to_contain_text(NEXT_RUN_FOLDER.format(folder=next_folder))
    # The page shows the folders the run keeps.
    expect(_field(page, view, "nanopore_output_directory")).to_have_value(
        first["nanopore_output_directory"])
    expect(_field(page, view, "results_dir_override")).to_have_value("")
    assert stored["nanopore_output_directory"] == first["nanopore_output_directory"]
    assert stored["results_dir_override"] == ""
    assert stored["results_output_directory"] == run_folder
    assert stored["analysis_name"] == "Next run"
    # The run goes on, untouched.
    assert server.backend.get_status()["running"] is True
    assert len(server.workflow.launched) == 1
    assert not elsewhere.exists()

    # After the run, Start writes the run's input into the folder named.
    server.workflow.complete()
    expect(_badge(page)).to_have_text(COMPLETE["run"]["run_state"], timeout=20_000)
    _start_available(server)
    expect(_button(page)).to_be_enabled()
    _button(page).click()
    expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    second = server.workflow.launched[-1]
    assert len(server.workflow.launched) == 2
    assert _real(second["results_output_directory"]) == _real(next_folder)
    assert second["nanopore_output_directory"] == first["nanopore_output_directory"]
    assert second["analysis_name"] == "Next run"
    assert Path(next_folder, "pipeline_info").is_dir()
    assert external_requests == []


def test_configuration_dom_budget(configuration_server, page):
    """With the advanced groups closed, /v2/configuration holds at most
    1,500 elements, also during a run (the pinned notes) and with a notice
    shown; with every group open the count is recorded."""
    server = configuration_server()
    view = _view(server)
    expect = _expect()
    _start_available(server)
    page.goto(server + "/v2/configuration")
    expect(page.get_by_role("button", name=APPLY)).to_be_enabled()
    # The path checks, answered after their pause.
    expect(page.get_by_text("Directory found.").first).to_be_visible()
    closed = page.evaluate("document.querySelectorAll('*').length")
    # Closed means not rendered: no field of an advanced group is in the page.
    advanced = [f["label"] for g in view["groups"] if g["advanced"] for f in g["fields"]]
    assert advanced
    for label in advanced:
        expect(page.get_by_label(label, exact=True)).to_have_count(0)
    _button(page).click()
    expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    expect(page.get_by_text(FOLDER_PINNED_NOTE).first).to_be_visible()
    _field(page, view, "analysis_name").fill("Counted")
    assert _apply_v2(page).status == 200
    expect(page.get_by_role("status", name=NOTICES)).to_contain_text("Changes Applied")
    expect(page.get_by_text("Directory found.").first).to_be_visible()
    running = page.evaluate("document.querySelectorAll('*').length")
    for group in view["groups"]:
        if group["advanced"]:
            toggle = page.get_by_role("button", name=group["title"], exact=True)
            toggle.click()
            expect(toggle).to_have_attribute("aria-expanded", "true")
    opened = page.evaluate("document.querySelectorAll('*').length")
    print(f"\n/v2/configuration: {closed} elements closed, {running} during a run "
          f"with a notice, {opened} with every group open (budget {DOM_BUDGET} closed)")
    assert closed <= DOM_BUDGET
    assert running <= DOM_BUDGET


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_each_dialog_and_notice_passes_axe_without_external_requests(
        configuration_server, browser, run_axe, scheme):
    """On a configuration a run can launch, every dialog the Configuration
    page opens (folder, Save, Load with a saved configuration listed,
    Reset, and the header's Stop confirmation during a run) and the page
    with a refusal, a stale answer and the run's pinned notes pass axe in
    both schemes, and nothing is requested outside the server's origin."""
    server = configuration_server()
    view = _view(server)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    expect = _expect()
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        _start_available(server)
        page.goto(server + "/v2/configuration")
        expect(page.get_by_role("button", name=APPLY)).to_be_enabled()

        page.get_by_role("button",
                         name=f"Browse {_label(view, 'nanopore_output_directory')}").click()
        dialog = page.get_by_role("dialog", name="Select Directory")
        expect(dialog.get_by_role("button", name="barcode01", exact=True)).to_be_visible()
        _opened(page)
        found["folder"] = run_axe(page)
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(dialog).to_have_count(0)

        page.get_by_role("button", name="Save for Later").click()
        save = page.get_by_role("dialog", name="Save Configuration")
        save.get_by_label("Configuration Name", exact=True).fill("axe kit")
        _opened(page)
        found["save"] = run_axe(page)
        save.get_by_role("button", name="Save", exact=True).click()
        expect(save).to_have_count(0)

        page.get_by_role("button", name="Load", exact=True).click()
        load = page.get_by_role("dialog", name="Load Configuration")
        expect(load.get_by_role("list", name="Saved configurations")).to_contain_text("axe kit")
        _opened(page)
        found["load"] = run_axe(page)
        load.get_by_role("button", name="Close", exact=True).click()
        expect(load).to_have_count(0)

        page.get_by_role("button", name="Reset", exact=True).click()
        reset = page.get_by_role("dialog", name="Reset All Settings?")
        _opened(page)
        found["reset"] = run_axe(page)
        reset.get_by_role("button", name="Cancel", exact=True).click()
        expect(reset).to_have_count(0)

        # A refusal beside its field (a number out of its range).
        number = next(f for g in view["groups"] if not g["advanced"] for f in g["fields"]
                      if f["kind"] in ("integer", "integer_or_empty") and f["maximum"])
        _field(page, view, number["key"]).fill(str(int(number["maximum"]) + 1))
        page.get_by_role("button", name=APPLY).click()
        expect(page.get_by_role("alert", name=NOTICES)).to_be_visible()
        found["refusal"] = run_axe(page)
        _field(page, view, number["key"]).fill(number["value_text"])

        # A stale answer: the configuration changes elsewhere under an edit.
        _field(page, view, "analysis_name").fill("Stale edit")
        from nanometa_live.api.config_service import STALE_MESSAGE, get_config_service
        service = get_config_service()
        assert service.apply({"analysis_name": "Changed elsewhere"}, service.version).ok
        expect(page.get_by_text(STALE_DRAFT)).to_be_visible()
        assert _apply_v2(page).status == 409
        expect(page.get_by_role("alert", name=NOTICES)).to_contain_text(STALE_MESSAGE)
        found["stale"] = run_axe(page)

        # A run: the pinned notes, then the Stop confirmation over the page.
        _button(page).click()
        expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
        expect(page.get_by_text(FOLDER_PINNED_NOTE).first).to_be_visible()
        found["running"] = run_axe(page)
        _button(page).click()
        stop = page.get_by_role("dialog", name="Stop Analysis?")
        _opened(page)
        found["stop"] = run_axe(page)
        stop.get_by_role("button", name="Stop Analysis").click()
        expect(stop).to_have_count(0)
    finally:
        context.close()
    assert {name: _serious(v) for name, v in found.items()} == {
        name: [] for name in found}
    assert outside == []


def _reload_with_docker_chosen(server, dash):
    """Dash's How-tools-are-run select on a configuration holding apptainer
    (a profile the select does not list): docker is chosen without Apply,
    the tab is reloaded. Returns (shown, Modified badge shown, stale note)."""
    _open_dash_configuration(dash, server)
    select = dash.locator("#pipeline-profile-input")
    _expect()(select).to_have_value("apptainer")
    # The selected option's label (a <select>'s inner text holds every
    # option in Chromium and nothing in Firefox or WebKit).
    assert select.evaluate("(s) => s.options[s.selectedIndex].text") == (
        "apptainer (from the configuration file)")
    _dash_edit(dash, select, "docker", select=True)
    _expect()(dash.locator("#config-modified-badge")).to_be_visible()
    dash.reload()
    _open_dash_configuration_after_reload(dash, server)
    # The reloaded form restores the session draft and compares it with
    # the configuration: shown as Modified.
    _expect()(select).to_have_value("docker")
    _expect()(dash.locator("#config-modified-badge")).to_be_visible()
    return (select.input_value(), dash.locator("#config-modified-badge").is_visible(),
            dash.locator("#config-stale-note").inner_text())


def test_a_held_profile_after_a_reload_shows_what_apply_keeps(configuration_server, context):
    """Task 3's risk 22: after a reload the select shows what an Apply
    keeps, and says that it is not yet applied (Modified) while the
    configuration, which Start launches, still holds apptainer."""
    from nanometa_live.api.config_service import get_config_service
    server = configuration_server(full_dash=True, pipeline_profile="apptainer")
    dash = context.new_page()
    try:
        shown, modified, stale_note = _reload_with_docker_chosen(server, dash)
        held = get_config_service().config()["pipeline_profile"]
        dash.locator("#apply-config-button").click()
        wait_until(lambda: any(t.startswith("Changes Applied") for t in _dash_toasts(dash)),
                   20, "Dash's Apply to be answered")
        kept = get_config_service().config()["pipeline_profile"]
        _expect()(dash.locator("#config-modified-badge")).to_be_hidden()
    finally:
        dash.close()
    print(f"\nPERSISTENCE after a reload: shows {shown!r}, Modified badge shown "
          f"{modified}, stale note {stale_note!r}, the service holds {held!r}, "
          f"Apply keeps {kept!r}")
    assert held == "apptainer"
    assert (shown, modified, stale_note) == ("docker", True, "")
    assert shown == kept


def test_a_tab_switch_keeps_an_unapplied_profile_as_modified(configuration_server, context):
    """The unapplied pick also outlives a switch to another tab and back."""
    server = configuration_server(full_dash=True, pipeline_profile="apptainer")
    dash = context.new_page()
    try:
        _open_dash_configuration(dash, server)
        select = dash.locator("#pipeline-profile-input")
        _dash_edit(dash, select, "docker", select=True)
        dash.locator(".tab-dashboard").click()
        _expect()(dash.locator("#apply-config-button")).to_be_hidden()
        dash.locator(".tab-config").click()
        _expect()(select).to_have_value("docker")
        _expect()(dash.locator("#config-modified-badge")).to_be_visible()
    finally:
        dash.close()


def _open_dash_configuration_after_reload(page, server) -> None:
    """The tab after a reload: the welcome dialog is not shown again, the
    session keeps the Configuration tab."""
    if page.locator("#close-welcome-modal").is_visible():
        page.locator("#close-welcome-modal").click()
    if not page.locator("#apply-config-button").is_visible():
        page.locator(".tab-config").click()
    _expect()(page.locator("#apply-config-button")).to_be_visible()
    page.evaluate(_RECORD_TOASTS)


# --------------------------------------------------------------------------- #
# Dash's form while an Apply is answered (Task 9 findings A and B), each
# arrival order forced with routes
# --------------------------------------------------------------------------- #

def test_an_edit_typed_while_a_dash_apply_is_answered_is_kept(configuration_server, context):
    """Finding A, the order in which the tab's follow is requested before
    its own Apply is answered and answered after an edit typed meanwhile:
    the edit is kept (the follow does not reload a form whose Apply is
    pending, and the fields take no input until the answer)."""
    server = configuration_server(full_dash=True)
    dash = context.new_page()
    try:
        _open_dash_configuration(dash, server)
        field = dash.locator("#analysis-name-input")
        _dash_edit(dash, field, "First")
        calls = DashCalls(dash)
        calls.hold("apply", _is_apply_call)
        calls.hold("follow", _is_follow_call)
        dash.locator("#apply-config-button").click()
        calls.wait_held("apply", "the Apply to be answered by the server")
        # While the answer is withheld the form takes no input.
        _expect()(dash.locator("#config-form-fields[disabled]")).to_have_count(1)
        _expect()(field).to_be_disabled()
        # The service has the change; its announcement brings the follow.
        calls.wait_held("follow", "the tab's follow to be answered by the server")
        calls.release("apply")
        _dash_settled(dash, "First")
        calls.hold("draft", lambda r: _is_draft_call(r, "Typed after"))
        field.fill("Typed after")
        calls.wait_held("draft", "the form-change check of the typed edit")
        calls.release("follow")
        calls.idle()
        calls.release("draft")
        shown, modified, events = _edit_kept_and_marked(dash, field, calls)
    finally:
        dash.close()
    assert _run_name(server) == "First"
    assert (shown, modified) == ("Typed after", True), events


def test_an_edit_typed_after_a_dash_apply_is_kept_when_the_follow_comes_later(
        configuration_server, context):
    """Finding A, the other order: the tab's follow is requested after its
    own Apply was answered (the event stream is closed here, so the follow
    is brought by hand, as the bridge brings it), with the edit's
    form-change check still unanswered: the edit is kept."""
    server = configuration_server(full_dash=True)
    dash = context.new_page()
    dash.route("**/api/v1/events", lambda route: route.abort())
    try:
        _open_dash_configuration(dash, server)
        field = dash.locator("#analysis-name-input")
        _dash_edit(dash, field, "First")
        calls = DashCalls(dash)
        dash.locator("#apply-config-button").click()
        _dash_settled(dash, "First")
        calls.hold("draft", lambda r: _is_draft_call(r, "Typed after"))
        field.fill("Typed after")
        calls.wait_held("draft", "the form-change check of the typed edit")
        with dash.expect_response(lambda r: _is_follow_call(r.request)):
            dash.evaluate("window.dash_clientside.set_props('config-announced', "
                          "{data: {announced: Date.now()}})")
        calls.idle()
        calls.release("draft")
        shown, modified, events = _edit_kept_and_marked(dash, field, calls)
    finally:
        dash.close()
    assert _run_name(server) == "First"
    assert (shown, modified) == ("Typed after", True), events


#: In the Dash page: what the form-change check answering late writes
#: (args[0], the draft it computed from the form it was sent with), then the
#: form reload that follows it (a fresh value of the reload trigger).
_LATE_CHECK = """([draft]) => {
  const set = window.dash_clientside.set_props;
  set('config-form-draft', {data: draft});
  set('config-modified', {data: true});
  set('config-form-initialized', {data: false});
  set('refresh-form-trigger', {data: 'late form-change answer'});
}"""


def test_a_dash_apply_refused_as_stale_shows_the_current_values(configuration_server, context):
    """Finding B, forced: Dash's Apply of edits made before a /v2 Apply is
    refused as stale; then the form-change check of those edits answers
    late, as it did in the race (Task 9), writing them back as the draft,
    and the form reloads. The form shows the current values, unmodified and
    without the stale note, and the next Apply carries the current version
    and is taken."""
    from nanometa_live.api.config_service import STALE_TITLE
    server = configuration_server(full_dash=True)
    view = _view(server)
    v2, dash = context.new_page(), context.new_page()
    try:
        v2.goto(server + "/v2/configuration")
        _expect()(v2.get_by_role("button", name=APPLY)).to_be_enabled()
        _open_dash_configuration(dash, server)
        _field(v2, view, "analysis_name").fill("From v2")
        field = dash.locator("#analysis-name-input")
        with dash.expect_response(lambda r: _is_draft_call(r.request, "From Dash")) as check:
            field.fill("From Dash")
        draft = check.value.json()["response"]["config-form-draft"]["data"]
        assert draft["analysis_name"] == "From Dash"
        calls = DashCalls(dash)
        assert _apply_v2(v2).status == 200
        _expect()(dash.locator("#config-stale-note")).to_contain_text(STALE_DRAFT)
        calls.idle()
        dash.locator("#apply-config-button").click()
        wait_until(lambda: any(t.startswith(STALE_TITLE) for t in _dash_toasts(dash)),
                   20, "Dash's Apply to be refused")
        calls.idle()
        _expect()(field).to_have_value("From v2")
        dash.evaluate(_LATE_CHECK, [draft])
        calls.idle()
        shown = field.input_value()
        note = dash.locator("#config-stale-note").inner_text()
        modified = dash.locator("#config-modified-badge").is_visible()
        assert (shown, note, modified) == ("From v2", "", False)
        # The next Apply is taken (a second refusal would be the same toast,
        # which the tab coalesces, so the taken one is waited for).
        dash.locator("#apply-config-button").click()
        wait_until(lambda: any(t.startswith("Changes Applied") for t in _dash_toasts(dash)),
                   20, "Dash's next Apply to be taken")
    finally:
        v2.close()
        dash.close()
    assert _run_name(server) == "From v2"
