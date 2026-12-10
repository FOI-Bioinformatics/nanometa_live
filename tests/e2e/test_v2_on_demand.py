"""On-demand validation in a browser, from ``/v2`` and from Dash (plan 4g
Task 14): the exit of its second half.

Every server is the one of ``tests/e2e/on_demand_rig.py``: the validation
engine, its lock, the ``/v2`` job, Dash's background worker (a process of its
own) and the parsers that read the result are the application's; only
Nextflow is replaced, by a child process that publishes a result as nanometanf
does, or keeps a child of its own and waits until it is ended. After each test
the rig fails it when such a process is left.

Expected sentences come from Python (``viewmodels/on_demand.py``,
``app/tabs/on_demand_dialog.py``) or from the server's answers; the page's
fixed words are Dash's (``frontend/src/organisms/words.ts``).
"""

import json
import re
import time

import pytest

from nanometa_live.core.workflow.validation_lock import VALIDATION_RUNNING
from nanometa_live.viewmodels import on_demand as words

from .conftest import dialog_opened, new_context, serious_violations, wait_until
from .fake_workflow import end_run
from .on_demand_rig import TULARENSIS
from .test_v2_deployment import (
    API, DASH_FOLLOW_S, DASH_WORKER_S, _expect, _job, _load, _open_dash,
    _token)
from .test_v2_run_control import RUNNING, STARTING, _button, _collision

pytestmark = pytest.mark.e2e

TITLE = "On-Demand BLAST Validation"
START = "Start Validation"
CANCEL = "Cancel validation"
CLOSE = "Close"
NOTICES = "On-demand validation"
SHOW_RESULT = "Show the result on the Validation page"
CANCELLED = words.CANCELLED.format(name=TULARENSIS)
RUNS = (f"An on-demand validation of {TULARENSIS} is running. One validation "
        f"runs at a time.")
#: What the fake publishes by default: 180 of barcode01's 200 reads.
OUTCOME = (f"{TULARENSIS} in barcode01: 180 of 200 reads confirmed, mean "
           f"identity 97.5% (confirmed).")
CHECKED = re.compile(r"Checked on demand \d{4}-\d\d-\d\d \d\d:\d\d")
#: From Cancel to the end of every process: the validator looks for the
#: request twice a second and a process that heeds SIGTERM ends at once.
CANCEL_BOUND_S = 10

# Dash (app/layouts/main_layout.py).
DASH_CARDS = "#watched-organisms-cards"
DASH_MODAL = "#on-demand-validation-modal"
DASH_START = "#start-on-demand-validation"
DASH_CANCEL = "#cancel-on-demand-validation"
DASH_STATUS = "#validation-status-text"


# --------------------------------------------------------------------------- #
# The two interfaces
# --------------------------------------------------------------------------- #

def _card(page, name: str = TULARENSIS):
    """The watched card of an organism on the Organisms page."""
    return page.locator("li.nm-org-card").filter(has_text=name).first


def _open_organisms(page, server):
    page.goto(server + "/v2/organisms")
    _expect()(_card(page)).to_be_visible()


def _dialog(page):
    return page.get_by_role("dialog", name=TITLE)


def _open_dialog(page):
    _card(page).get_by_role("button", name="Validate", exact=True).click()
    _expect()(_dialog(page)).to_be_visible()
    return _dialog(page)


def _start(page, method: str = "BLAST") -> str:
    """Start a validation from the card's dialog; the job's id."""
    dialog = _open_dialog(page)
    dialog.get_by_role("radio", name=method, exact=True).check()
    with page.expect_response(
            lambda r: r.url.endswith("/validate")) as answer:
        dialog.get_by_role("button", name=START).click()
    assert answer.value.status == 202, answer.value.text()
    return answer.value.json()["job"]["id"]


def _open_dash_organisms(page, server):
    _open_dash(page, server, ".tab-organisms", DASH_CARDS)
    _expect()(page.locator(DASH_CARDS)).to_contain_text(
        TULARENSIS, timeout=DASH_WORKER_S * 1000)


def _open_dash_dialog(page):
    page.locator(f"{DASH_CARDS} button[id*='\"on-demand-validate\"']").first.click()
    _expect()(page.locator(DASH_MODAL)).to_be_visible()


def _start_in_dash(page):
    _open_dash_dialog(page)
    _expect()(page.locator(DASH_START)).to_be_enabled()
    page.locator(DASH_START).click()


def _running_processes(rig, timeout_s: float = DASH_WORKER_S) -> list:
    """Wait for the fake Nextflow; the processes of the launch."""
    wait_until(rig.engine.launch, timeout_s, "the validation's Nextflow")
    pids = rig.engine.left()
    assert len(pids) == 2, pids         # Nextflow and the child it started
    return pids


def _all_gone(rig, since: float) -> None:
    """Every process of the launch ends after a Cancel, and the lock is free."""
    wait_until(lambda: not rig.engine.left(), CANCEL_BOUND_S,
               "the processes of the validation to end")
    ended = round(time.monotonic() - since, 2)
    print(f"\nTIMING Cancel to no process left {ended} s, load {_load()}")
    wait_until(lambda: rig.running() is None, CANCEL_BOUND_S,
               "the validation's lock to be free")


# --------------------------------------------------------------------------- #
# It runs, and its result is on the card
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("interface", ["v2", "dash"])
def test_a_validation_runs_and_its_result_is_on_the_card(on_demand, context,
                                                         interface):
    """Started in one interface, its outcome is stated there and its result is
    on the organism's card in both."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open_organisms(page, server)
    _open_dash_organisms(dash, server)
    expect(_card(page)).not_to_contain_text("Checked on demand")
    if interface == "v2":
        job = _start(page)
        expect(_dialog(page).get_by_role("status", name=TITLE)).to_contain_text(
            OUTCOME, timeout=30_000)
        assert _job(server, job)["state"] == "done"
        _dialog(page).get_by_role("button", name=CLOSE).click()
        expect(_dialog(page)).to_be_hidden()
    else:
        _start_in_dash(dash)
        expect(dash.locator(DASH_STATUS)).to_contain_text(
            OUTCOME, timeout=DASH_WORKER_S * 1000)
        expect(dash.locator("#validation-results-section")).to_contain_text("90.0%")
        dash.locator("#close-on-demand-validation").click()
    argv = on_demand.engine.launch()["argv"]
    assert argv[argv.index("--taxids_to_validate") + 1] == "263"

    def badge():
        view = server.get_json(f"{API}/organisms")["view"]
        [card] = [c for c in view["watched"] if c["name"] == TULARENSIS]
        return next((b for b in card["validation"]
                     if CHECKED.search(b["detail"])), None)
    stated = wait_until(badge, 30, "the result in the Organisms view")
    for where in (_card(page), dash.locator(DASH_CARDS)):
        expect(where).to_contain_text(stated["label"], timeout=DASH_FOLLOW_S * 1000)
        expect(where).to_contain_text(stated["detail"], timeout=DASH_FOLLOW_S * 1000)
    assert on_demand.running() is None and on_demand.engine.left() == []


@pytest.mark.parametrize("method, tab, section", [
    ("BLAST", "Sequence Matching", "reads"),
    ("minimap2", "Genome Coverage", "coverage-detail")])
def test_the_outcomes_link_lands_on_the_result(on_demand, context, method, tab,
                                               section):
    """The link beside the outcome opens the Validation page on the sub-tab
    and the section that show this result, for the sample it is of."""
    server = on_demand.serve()
    page = context.new_page()
    expect = _expect()
    _open_organisms(page, server)
    _start(page, method)
    expect(_dialog(page)).to_contain_text("180 of 200 reads confirmed",
                                          timeout=30_000)
    _dialog(page).get_by_role("link", name=SHOW_RESULT).click()
    expect(page.get_by_role("heading", level=1, name="Validation")).to_be_visible()
    expect(_dialog(page)).to_be_hidden()
    assert "sample=barcode01" in page.url, page.url
    expect(page.locator(".nm-val-subtab-current")).to_have_text(tab)
    shown = page.locator(f"[data-val-part='{section}']")
    if section == "reads":
        for text in (TULARENSIS, "barcode01"):
            expect(shown.locator("[data-detail-heading]")).to_contain_text(text)
    else:
        expect(shown).to_have_attribute("aria-label", re.compile(TULARENSIS))
        expect(shown).to_have_attribute("data-coverage-key", "barcode01|263|minimap2")
    expect(shown).to_be_in_viewport()


# --------------------------------------------------------------------------- #
# Cancel
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("interface", ["v2", "dash"])
def test_cancel_leaves_no_nextflow_process(on_demand, context, interface):
    """Cancel ends the validation's Nextflow and the process it had started,
    also from a page that was loaded again meanwhile. The organism can be
    validated again."""
    on_demand.engine.mode("hang")
    server = on_demand.serve(full_dash=interface == "dash")
    page = context.new_page()
    expect = _expect()
    if interface == "v2":
        _open_organisms(page, server)
        job = _start(page)
        expect(_dialog(page).get_by_role("status", name=TITLE)).to_contain_text(RUNS)
        _running_processes(on_demand)
        _dialog(page).get_by_role("button", name=CLOSE).click()
        expect(page.get_by_role("status", name=NOTICES)).to_contain_text(
            f"The validation of {TULARENSIS} continues.")
        page.reload()
        # Taken up again: the page says so, and the dialog has its Cancel.
        expect(page.get_by_role("status", name=NOTICES)).to_contain_text(
            f"The validation of {TULARENSIS} continues.")
        dialog = _open_dialog(page)
        expect(dialog).to_contain_text(RUNS)
        cancelled = time.monotonic()
        dialog.get_by_role("button", name=CANCEL).click()
        expect(dialog.get_by_role("status", name=TITLE)).to_contain_text(CANCELLED)
        assert _job(server, job)["state"] == "cancelled"
        _all_gone(on_demand, cancelled)
        expect(dialog.get_by_role("button", name=START)).to_be_enabled()
    else:
        _open_dash_organisms(page, server)
        _start_in_dash(page)
        _running_processes(on_demand)
        expect(page.locator(DASH_MODAL)).to_contain_text(RUNS)
        expect(page.locator(DASH_CANCEL)).to_be_visible()
        cancelled = time.monotonic()
        page.locator(DASH_CANCEL).click()
        expect(page.locator(DASH_STATUS)).to_contain_text(CANCELLED)
        _all_gone(on_demand, cancelled)
        expect(page.locator(DASH_START)).to_be_enabled()
        expect(page.locator(DASH_CANCEL)).to_be_hidden()
    assert on_demand.engine.failure_logs() == []


def test_dash_cancels_after_a_reload(on_demand, context):
    """A page loaded again receives nothing from the worker; it knows the
    validation from its lock, names it and can cancel it."""
    from nanometa_live.app.tabs.on_demand_dialog import ENDED
    on_demand.engine.mode("hang")
    server = on_demand.serve(full_dash=True)
    dash = context.new_page()
    expect = _expect()
    _open_dash_organisms(dash, server)
    _start_in_dash(dash)
    _running_processes(on_demand)
    dash.reload()
    expect(dash.locator(DASH_CARDS)).to_contain_text(
        TULARENSIS, timeout=DASH_WORKER_S * 1000)
    expect(dash.locator(".modal.show")).to_have_count(0)
    _open_dash_dialog(dash)
    expect(dash.locator(DASH_MODAL)).to_contain_text(RUNS)
    expect(dash.locator(DASH_START)).to_be_hidden()
    assert len(on_demand.engine.left()) == 2
    cancelled = time.monotonic()
    dash.locator(DASH_CANCEL).click()
    _all_gone(on_demand, cancelled)
    expect(dash.locator(DASH_STATUS)).to_contain_text(ENDED)
    expect(dash.locator(DASH_START)).to_be_enabled()
    expect(dash.locator(DASH_CANCEL)).to_be_hidden()


def test_a_dash_page_starts_no_validation_by_being_opened(on_demand, context):
    """The worker starts for a press of Start only: while it starts, the page
    takes a validation for its own and hides Start."""
    server = on_demand.serve(full_dash=True)
    dash = context.new_page()
    fired = []
    dash.on("request", lambda r: fired.append(r.post_data) if (
        "_dash-update-component" in r.url
        and "on-demand-validation-request.data" in (
            json.loads(r.post_data or "{}").get("changedPropIds") or ()))
        else None)
    _open_dash_organisms(dash, server)
    _open_dash_dialog(dash)
    _expect()(dash.locator(DASH_START)).to_be_enabled()
    assert fired == []


# --------------------------------------------------------------------------- #
# An analysis and a validation
# --------------------------------------------------------------------------- #

def test_start_and_validation_refuse_each_other(on_demand, context):
    """Both run Nextflow in the same folders. While a validation runs, Start
    is refused in both interfaces with the sentence that names it; while an
    analysis runs, Validate is. Each can start when the other has ended."""
    on_demand.engine.mode("hang")
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open_organisms(page, server)
    headers = _token(context, server)
    start_label = STARTING["controls"]["start"]["label"]
    expect(_button(page)).to_have_text(start_label)
    expect(_button(page)).to_be_enabled()
    _open_dash_organisms(dash, server)
    dash_start = dash.locator("#start-stop-button")
    expect(dash_start).to_be_enabled(timeout=DASH_FOLLOW_S * 1000)

    _start(page)
    _running_processes(on_demand)
    busy = VALIDATION_RUNNING.format(organism=TULARENSIS)
    _dialog(page).get_by_role("button", name=CLOSE).click()
    expect(_button(page)).to_be_disabled()
    described = _button(page).get_attribute("aria-describedby")
    expect(page.locator(f"[id='{described}']")).to_have_text(busy)
    refused = context.request.post(f"{server}{API}/run/start", headers=headers,
                                   data={})
    assert refused.status == 409, refused.text()
    refusal = refused.json()["refusal"]
    assert (refusal["code"], refusal["message"]) == ("validation_running", busy)
    expect(dash_start).to_be_disabled(timeout=DASH_FOLLOW_S * 1000)
    assert on_demand.workflow.starts == []
    _open_dash_dialog(dash)
    expect(dash.locator(DASH_MODAL)).to_contain_text("(/v2)")
    expect(dash.locator(DASH_START)).to_be_hidden()
    dash.locator("#close-on-demand-validation").click()

    _open_dialog(page).get_by_role("button", name=CANCEL).click()
    expect(_dialog(page)).to_contain_text(CANCELLED)
    _dialog(page).get_by_role("button", name=CLOSE).click()
    expect(_button(page)).to_be_enabled(timeout=30_000)
    _button(page).click()
    _collision(page).get_by_role("button", name="Continue (resume)").click()
    expect(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    assert len(on_demand.workflow.starts) == 1

    launched = on_demand.engine.launch()["pid"]
    dialog = _open_dialog(page)
    expect(dialog).to_contain_text(words.SENTENCES["running"])
    expect(dialog.get_by_role("button", name=START)).to_be_disabled()
    refused = context.request.post(
        f"{server}{API}/organisms/263/validate", headers=headers,
        data={"sample": None, "method": "blast"})
    assert refused.status == 409, refused.text()
    assert (refused.json()["code"], refused.json()["detail"]) == (
        "running", words.SENTENCES["running"])
    # Dash goes to its Dashboard when an analysis starts.
    expect(dash.locator(DASH_CARDS)).to_be_hidden(timeout=DASH_FOLLOW_S * 1000)
    dash.locator(".tab-organisms").click()
    _open_dash_dialog(dash)
    expect(dash.locator(DASH_STATUS)).to_contain_text(words.SENTENCES["running"])
    expect(dash.locator(DASH_START)).to_be_hidden()
    assert on_demand.engine.launch()["pid"] == launched

    end_run(on_demand.backend, on_demand.workflow)
    expect(dialog.get_by_role("button", name=START)).to_be_enabled(timeout=30_000)


# --------------------------------------------------------------------------- #
# Accessibility
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_dialogs_axe_in_both_schemes(on_demand, browser, run_axe, scheme):
    """axe finds nothing serious: the validation dialog before, during and
    after a validation, the page that says it goes on, and the Pathogen Report
    with Acknowledge and with the answer to it."""
    on_demand.engine.mode("hang")
    server = on_demand.serve()
    context = new_context(browser, scheme)
    found = {}
    expect = _expect()
    try:
        page = context.new_page()
        _open_organisms(page, server)
        dialog = _open_dialog(page)
        expect(dialog.get_by_role("button", name=START)).to_be_enabled()
        dialog_opened(page)
        found["ready"] = run_axe(page)
        dialog.get_by_role("button", name=START).click()
        _running_processes(on_demand)
        expect(dialog.get_by_role("button", name=CANCEL)).to_be_enabled()
        found["running"] = run_axe(page)
        dialog.get_by_role("button", name=CLOSE).click()
        expect(dialog).to_be_hidden()
        expect(page.get_by_role("status", name=NOTICES)).to_contain_text("continues")
        found["left running"] = run_axe(page)
        dialog = _open_dialog(page)
        dialog.get_by_role("button", name=CANCEL).click()
        expect(dialog).to_contain_text(CANCELLED)
        on_demand.engine.mode("ok")
        dialog.get_by_role("button", name=START).click()
        expect(dialog).to_contain_text(OUTCOME, timeout=30_000)
        dialog_opened(page)
        found["outcome"] = run_axe(page)
        dialog.get_by_role("button", name=CLOSE).click()

        page.goto(server + "/v2/")
        card = page.locator(".nm-dashboard li.nm-card")
        card.locator("button.nm-card-report").click()
        report = page.get_by_role("dialog")
        acknowledge = report.get_by_role("button", name="Acknowledge", exact=True)
        expect(acknowledge).to_be_enabled()
        dialog_opened(page)
        found["report"] = run_axe(page)
        acknowledge.click()
        expect(report).to_contain_text("Acknowledged ")
        expect(acknowledge).to_have_count(0)
        found["report acknowledged"] = run_axe(page)
        page.keyboard.press("Escape")
        expect(report).to_be_hidden()
        found["card acknowledged"] = run_axe(page)
    finally:
        context.close()
    assert {name: serious_violations(v) for name, v in found.items()} == {
        name: [] for name in found}
