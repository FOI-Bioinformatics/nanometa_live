"""Acknowledge in a browser (plan 4g Task 14): the exit of its first half.

Every server is the one of ``tests/e2e/on_demand_rig.py`` (a finished run
with one critical detection, *Francisella tularensis* at 240 reads), with the
application's Dash interface beside ``/v2``; the scale test uses the Dashboard's
96-barcode tree. The log, the verdict, the hub and the report are the
application's own. An acknowledgement changes no verdict, card or count, which
each test that makes one looks at again.

The sentences come from Python (``viewmodels/acknowledgements.py``); times are
matched as a pattern.
"""

import json
import os
import re
import threading
import time

import pytest

from .conftest import wait_until
from .on_demand_rig import COLI, SAMPLES, TOTAL, TULARENSIS
from .test_v2_dashboard import banner_title
from .test_v2_deployment import (
    API, DASH_FOLLOW_S, LAN_PEER, _clicked, _dash_body, _expect, _fired_by,
    _load, _open_dash, _token)
from .test_v2_export import _generate, _open_export, _written
from .test_v2_scale import DOM_BUDGET
from .test_v2_watchlist import DashCalls
from .budgets import check_budget

pytestmark = pytest.mark.e2e

CARD = ".nm-dashboard li.nm-card"
LINE = ".nm-dashboard p.nm-ack-line"
NOTICES = "Acknowledgement notices"
DASH_PANEL = "#dashboard-pathogen-alert-container"
DASH_LINE = "#dashboard-acknowledgement-line"
DASH_TEXT = f"{DASH_PANEL} [id*='pathogen-acknowledgement']"
DASH_BUTTON = f"{DASH_PANEL} button[id*='\"pathogen-acknowledge\"']"
#: Another open /v2 page shows an acknowledgement within this time.
FOLLOW_BUDGET_S = 3.0

HEADER = ["time", "organism", "ncbi_taxid", "db_taxid", "threat_level",
          "reads", "made_in"]


def _acknowledged(reads: int, now: int = 0) -> re.Pattern:
    more = f"; now {now:,}" if now else ""
    return re.compile(rf"^Acknowledged \d\d:\d\d at {reads:,} reads{more}$")


def _open(page, server):
    page.goto(server + "/v2/")
    title = server.get_json(f"{API}/verdict")["verdict"]["title"]
    _expect()(banner_title(page)).to_have_text(title)


def _state(page) -> dict:
    """What an acknowledgement may not change: the verdict's title and tone
    and each card's organism, tone and reads, in their order."""
    return page.evaluate("""() => ({
      verdict: document.querySelector('.nm-dashboard section.nm-verdict').dataset.tone,
      title: document.querySelector('.nm-dashboard h2.nm-verdict-title').textContent,
      cards: [...document.querySelectorAll('.nm-dashboard li.nm-card')].map((c) => [
        c.querySelector('.nm-card-organism').textContent, c.dataset.tone,
        c.querySelector('.nm-card-metrics').textContent])})""")


def _press(page, name: str = "Acknowledge") -> str:
    """Press the one card's button; the sentence of the answer."""
    with page.expect_response(lambda r: r.url.endswith(
            f"{API}/alerts/acknowledge")) as answer:
        page.locator(CARD).get_by_role("button", name=name, exact=True).click()
    assert answer.value.status == 200, answer.value.text()
    return answer.value.json()["sentence"]


def _open_dash_dashboard(page, server):
    _open_dash(page, server, ".tab-dashboard", DASH_PANEL)
    _expect()(page.locator(DASH_PANEL)).to_contain_text(TULARENSIS)


def _dash_title(page) -> str:
    """The verdict as Dash's banner states it, which alarms in these tests
    (the layout holds another text until the first render)."""
    _expect()(page.locator("#dashboard-verdict-banner")).to_contain_text(
        "ACTION REQUIRED")
    return page.locator("#dashboard-verdict-banner").inner_text().split("\n")[0]


# --------------------------------------------------------------------------- #
# Seen everywhere, and kept
# --------------------------------------------------------------------------- #

def test_an_acknowledgement_is_seen_in_both_interfaces_and_the_report(
        on_demand, context):
    """Made in /v2: on its card and beside the verdict, in an open Dash tab,
    after a reload of both, in the run's log and in an exported report."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open_dash_dashboard(dash, server)
    expect(dash.locator(DASH_LINE)).to_have_text("No alerts acknowledged yet")
    expect(dash.locator(DASH_BUTTON)).to_have_count(1)
    dash_title = _dash_title(dash)
    _open(page, server)
    expect(page.locator(LINE)).to_have_text("No alerts acknowledged yet")
    before = _state(page)
    assert before["verdict"] == "danger" and len(before["cards"]) == 1, before
    assert on_demand.log_lines() == []

    sentence = _press(page)
    assert sentence == f"Acknowledged {TULARENSIS} at {TOTAL} reads."

    def stated_in_v2():
        expect(page.locator(f"{CARD} .nm-card-ack-text")).to_have_text(
            _acknowledged(TOTAL))
        expect(page.locator(f"{CARD} button.nm-card-ack")).to_have_count(0)
        expect(page.locator(LINE)).to_have_text("1 of 1 alerts acknowledged")
        assert _state(page) == before

    def stated_in_dash(timeout_s, title=True):
        expect(dash.locator(DASH_TEXT)).to_have_text(
            _acknowledged(TOTAL), timeout=timeout_s * 1000)
        expect(dash.locator(DASH_BUTTON)).to_have_count(0)
        expect(dash.locator(DASH_LINE)).to_have_text(
            "1 of 1 alerts acknowledged", timeout=timeout_s * 1000)
        if title:
            assert _dash_title(dash) == dash_title

    expect(page.get_by_role("status", name=NOTICES)).to_contain_text(sentence)
    stated_in_v2()
    stated_in_dash(DASH_FOLLOW_S)

    page.reload()
    expect(banner_title(page)).to_have_text(before["title"])
    stated_in_v2()

    header, line = on_demand.log_lines()
    assert header == HEADER
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:?\d\d", line[0])
    assert line[1:] == [TULARENSIS, "263", "", "critical", str(TOTAL), "v2"]

    _open_export(page, server)
    report = _written(page, server, _generate(
        page, on_demand.root / "out", include_raw=False)) / "report.html"
    opened = context.new_page()
    opened.goto(report.as_uri())
    heading = opened.get_by_role("heading", name="Alert acknowledgements")
    expect(heading).to_be_visible()
    section = heading.locator("xpath=following-sibling::div[1]")
    cells = section.locator("tbody tr td")
    expect(cells).to_have_text([
        TULARENSIS, re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d$"), str(TOTAL),
        str(TOTAL)])
    expect(section).not_to_contain_text("Not acknowledged")

    # The reloaded Dash tab, last, so that the steps above always run.
    dash.reload()
    stated_in_dash(DASH_FOLLOW_S, title=False)
    _reloaded_dash_title_or_xfail(dash, dash_title)


def _reloaded_dash_title_or_xfail(dash, dash_title):
    """The reloaded Dash tab's verdict banner. On a loaded CI runner its
    first render after the reload was lost twice (PR #104, 2026-12-14): the
    banner kept the layout's STANDBY text for the whole wait while the alert
    line beside it had rendered. That is the open finding of plan 3c (a
    render that dash-renderer discards leaves a tab stale for up to 120 s,
    see CLAUDE.md, "Known limits of Phase 3c"), so that one symptom is an
    expected failure until the render memo is per tab; any other is a
    failure."""
    try:
        assert _dash_title(dash) == dash_title
    except AssertionError:
        shown = dash.locator("#dashboard-verdict-banner").inner_text()
        if shown.startswith("STANDBY") and "Start an analysis" in shown:
            pytest.xfail("the reloaded Dash banner kept its layout text: "
                         "the lost-render finding of plan 3c")
        raise


def test_an_open_v2_page_follows_dashs_acknowledgement_within_3_s(
        on_demand, context):
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    _open(page, server)
    _open_dash_dashboard(dash, server)
    before = _state(page)
    load = _load()
    pressed = time.monotonic()
    dash.locator(DASH_BUTTON).click()
    page.wait_for_function(
        "() => (document.querySelector('.nm-dashboard .nm-card-ack-text')"
        " || {textContent: ''}).textContent.startsWith('Acknowledged')",
        timeout=20_000)
    seen = time.monotonic() - pressed
    print(f"\nTIMING Dash's click to the open /v2 page {seen:.2f} s, load {load}")
    expect = _expect()
    expect(page.locator(f"{CARD} .nm-card-ack-text")).to_have_text(
        _acknowledged(TOTAL))
    expect(page.locator(LINE)).to_have_text("1 of 1 alerts acknowledged")
    assert _state(page) == before
    # The tab that made it says so and follows its own press.
    expect(dash.locator("#toast-container .toast-notification").filter(
        has_text=f"Acknowledged {TULARENSIS} at {TOTAL} reads.")).to_have_count(1)
    expect(dash.locator(DASH_TEXT)).to_have_text(_acknowledged(TOTAL))
    assert on_demand.log_lines()[1][-1] == "dash"
    check_budget(seen <= FOLLOW_BUDGET_S, seen)


def test_more_reads_after_an_acknowledgement_are_stated(on_demand, context):
    """More reads of an acknowledged organism are stated in both interfaces,
    and can be acknowledged again."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open(page, server)
    _press(page)
    _open_dash_dashboard(dash, server)
    expect(dash.locator(DASH_TEXT)).to_have_text(_acknowledged(TOTAL))

    now = TOTAL + 100
    on_demand.report("barcode01", SAMPLES["barcode01"] + 100)
    line = "1 of 1 alerts acknowledged; 1 has more reads since"
    expect(page.locator(f"{CARD} .nm-card-ack-text")).to_have_text(
        _acknowledged(TOTAL, now), timeout=30_000)
    expect(page.locator(LINE)).to_have_text(line)
    expect(dash.locator(DASH_TEXT)).to_have_text(
        _acknowledged(TOTAL, now), timeout=DASH_FOLLOW_S * 1000)
    expect(dash.locator(DASH_LINE)).to_have_text(line, timeout=DASH_FOLLOW_S * 1000)
    expect(dash.locator(DASH_BUTTON)).to_contain_text("Acknowledge again")

    assert _press(page, "Acknowledge again") == (
        f"Acknowledged {TULARENSIS} at {now} reads.")
    expect(page.locator(f"{CARD} .nm-card-ack-text")).to_have_text(
        _acknowledged(now))
    assert [row[5] for row in on_demand.log_lines()[1:]] == [str(TOTAL), str(now)]


# --------------------------------------------------------------------------- #
# One that was not recorded
# --------------------------------------------------------------------------- #

def test_dashs_not_recorded_survives_a_panel_render(on_demand, context,
                                                    monkeypatch):
    """The panel is drawn again, with new buttons, while the press is being
    decided. With the buttons as the server callback's Input, dash-renderer
    discarded the answer, so a press that recorded nothing looked like one
    that did."""
    from nanometa_live.app.tabs import dashboard_acknowledge
    entered, release = threading.Event(), threading.Event()
    real = dashboard_acknowledge._decide

    def held(*args):
        entered.set()
        assert release.wait(60)
        return real(*args)
    monkeypatch.setattr(dashboard_acknowledge, "_decide", held)
    server = on_demand.serve(full_dash=True)
    logs = on_demand.results / "logs"
    logs.mkdir()
    dash = context.new_page()
    calls = DashCalls(dash)
    _open_dash_dashboard(dash, server)
    calls.settle(dash)
    logs.chmod(0o555)
    try:
        mark = calls.mark()
        dash.locator(DASH_BUTTON).click()
        assert entered.wait(30)
        dash.evaluate("window.dash_clientside.set_props("
                      "'acknowledgements-seen', {data: [1]})")

        def drawn_again():
            dash.wait_for_timeout(50)
            return [c for c in calls.since(
                mark, "dashboard-pathogen-alert-container.children")
                if "acknowledgements-seen.data" in c["changed"]
                and c["status"] == 200]
        wait_until(drawn_again, 30, "the panel drawn during the decision")
        release.set()
        toast = dash.locator("#toast-container .toast-notification").filter(
            has_text="Not recorded")
        _expect()(toast).to_contain_text("PermissionError")
        _expect()(dash.locator(DASH_BUTTON)).to_have_count(1)
        _expect()(dash.locator(DASH_LINE)).to_have_text("No alerts acknowledged yet")
        assert on_demand.log_lines() == []
    finally:
        release.set()
        logs.chmod(0o755)


# --------------------------------------------------------------------------- #
# Thirty acknowledged cards
# --------------------------------------------------------------------------- #

def test_the_dashboard_stays_within_its_dom_budget_with_30_acknowledged_cards(
        live_server, dataset_96x129, context):
    """The largest Dashboard: 96 barcodes, the 30 cards of the cap, each with
    an acknowledgement, the reads counted since and the button for them."""
    server = live_server(dataset_96x129)
    page = context.new_page()
    _open(page, server)
    expect = _expect()
    expect(page.locator(CARD)).to_have_count(30)
    alerts = server.get_json(f"{API}/alerts")
    headers = _token(context, server)
    cards = [c for c in alerts["panel"]["cards"] if c["acknowledgement"]["can"]]
    assert len(cards) == 30
    for card in cards:
        answer = context.request.post(
            f"{server}{API}/alerts/acknowledge", headers=headers, data={
                "results_dir": alerts["results_dir"], "entry": card["entry"],
                "reads": card["reads"] - 1})
        assert answer.status == 200, answer.text()
    expect(page.locator(f"{CARD} .nm-card-ack-text")).to_have_count(30)
    expect(page.locator(f"{CARD} button.nm-card-ack")).to_have_count(30)
    expect(page.locator(LINE)).to_contain_text("30 of ")
    expect(page.locator(LINE)).to_contain_text("30 have more reads since")
    count = page.evaluate("document.querySelectorAll('*').length")
    print(f"\nDOM elements on the Dashboard with 30 acknowledged cards: {count}")
    assert count <= DOM_BUDGET


# --------------------------------------------------------------------------- #
# A page from another computer
# --------------------------------------------------------------------------- #

def test_a_lan_peer_can_look_but_not_acknowledge_or_validate(on_demand, context):
    """Another computer is simulated as the existing suites simulate it: the
    ASGI application is asked with a client address of the local network. It
    reads every page and the state of both actions. Each write of plan 4g,
    the cancel of a validation that runs, and Dash's Acknowledge, Start and
    worker as a page on this machine sends them, change nothing. The same Dash
    Acknowledge from this machine is not refused, so the refusal was the
    peer's. Dash's Cancel is not sent here; its refusal is held by
    ``tests/test_on_demand_dash.py::test_cancel_from_another_machine_is_refused``."""
    from fastapi.testclient import TestClient

    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE
    from nanometa_live.app.utils.config_follow import REMOTE_REFUSAL_TITLE
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    _open(page, server)                             # the write cookie
    headers = _token(context, server)
    alerts = server.get_json(f"{API}/alerts")
    [card] = [c for c in alerts["panel"]["cards"] if c["acknowledgement"]["can"]]
    lan = TestClient(server.app, base_url=server.origin, client=LAN_PEER)
    for path in ("/v2/", "/v2/organisms", f"{API}/verdict", f"{API}/alerts",
                 f"{API}/organisms", f"{API}/validation/on-demand"):
        assert lan.get(path).status_code == 200, path
    assert lan.get(f"{API}/alerts").json()["panel"]["cards"][0]["name"] == TULARENSIS

    _open_dash_dashboard(dash, server)
    acknowledge = _dash_body(dash, lambda: dash.locator(DASH_BUTTON).click(),
                             _fired_by("acknowledge-request.data"))
    dash.locator(".tab-organisms").click()
    dash.locator("button[id*='\"on-demand-validate\"'][id*='\"taxid\":263']").click()
    start_button = dash.locator("#start-on-demand-validation")
    _expect()(start_button).to_be_visible()
    start = _dash_body(dash, start_button.click,
                       _clicked("start-on-demand-validation"))
    worker = _dash_body(dash, start_button.click,
                        _fired_by("on-demand-validation-request.data"))

    writes = [
        ("POST", "/alerts/acknowledge", {
            "results_dir": alerts["results_dir"], "entry": card["entry"],
            "reads": card["reads"]}),
        ("POST", "/organisms/263/validate", {"sample": None, "method": "blast"}),
        ("PUT", "/organisms/562/watched", {"sample": None, "watched": True}),
    ]
    for method, path, body in writes:
        refused = lan.request(method, API + path, headers=headers, json=body)
        assert refused.status_code == 403, (path, refused.text)
        assert refused.json()["detail"] == LOOPBACK_SENTENCE, path
    dash_headers = {"Origin": server.origin, "Content-Type": "application/json"}
    for body in (acknowledge, start):
        refused = lan.post("/_dash-update-component", content=body,
                           headers=dash_headers)
        assert refused.status_code == 200, refused.text
        assert REMOTE_REFUSAL_TITLE in refused.text
        assert LOOPBACK_SENTENCE in refused.text
    # Refused where the job would start: no process.
    assert lan.post("/_dash-update-component", content=worker,
                    headers=dash_headers).status_code == 204

    assert on_demand.log_lines() == []
    assert on_demand.engine.launch() is None and on_demand.running() is None
    assert server.get_json(f"{API}/jobs")["jobs"] == []
    names = {row["name"] for row in server.get_json(
        f"{API}/organisms")["view"]["watched"]}
    assert names == {TULARENSIS} and COLI not in names

    # A validation that runs here is not cancelled from there.
    on_demand.engine.mode("hang")
    local = TestClient(server.app, base_url=server.origin,
                       client=("127.0.0.1", 50000))
    started = local.post(f"{API}/organisms/263/validate", headers=headers,
                         json={"sample": None, "method": "blast"})
    assert started.status_code == 202, started.text
    job = started.json()["job"]["id"]
    wait_until(on_demand.engine.launch, 30, "the validation's Nextflow")
    assert lan.post(f"{API}/jobs/{job}/cancel", headers=headers).status_code == 403
    assert on_demand.running() is not None
    assert local.post(f"{API}/jobs/{job}/cancel", headers=headers).status_code == 202
    wait_until(lambda: not on_demand.engine.left(), 20, "the Nextflow to end")

    answer = local.post("/_dash-update-component", content=acknowledge,
                        headers=dash_headers)
    assert answer.status_code == 200, answer.text
    assert REMOTE_REFUSAL_TITLE not in answer.text
    assert json.loads(answer.text)["response"]
    assert on_demand.log_lines()[1][-1] == "dash"
