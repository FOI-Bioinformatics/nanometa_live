"""The run control in the /v2 shell, in a browser (plan 4a Task 8).

The control loads in both colour schemes with nothing serious for axe and
no request leaving the server's origin; a start the server refuses is
announced with the server's own words, through the write guard's cookie;
and the two dialogs pass axe while open. These servers have no backend that
can start a run (Task 9 adds a fake workflow), so the dialogs are opened
with the run status and the start answer of the committed API fixtures,
served by the page's request routing; every other request reaches the
server.
"""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from .conftest import new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
SERIOUS = ("serious", "critical")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "api"
GROUP = "[role='group'][aria-label='Run control']"


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _serve(page, path: str, body: dict, status: int = 200, method: str = "GET"):
    """Answer ``method path`` under /api/v1 with ``body``; other requests go on."""
    def handle(route):
        if route.request.method != method:
            route.fallback()
            return
        route.fulfill(status=status, content_type="application/json",
                      body=json.dumps(body))
    page.route(f"**/api/v1{path}", handle)


def _outside(origin: str, found: list):
    def record(request):
        parts = urlsplit(request.url)
        if parts.scheme in ("data", "blob"):
            return
        if f"{parts.scheme}://{parts.netloc}" != origin:
            found.append(request.url)
    return record


def _opened(page):
    """Wait for the open dialog's transition to end: axe measures contrast
    against what is painted, and a dialog still fading in reads as faint."""
    page.wait_for_function(
        "() => [...document.querySelectorAll('.mantine-Modal-content')]"
        ".some((el) => getComputedStyle(el).opacity === '1')")
    page.wait_for_timeout(300)          # the overlay's own transition


def _serious(violations):
    return [f"{v['id']} ({v['impact']}): "
            + "; ".join(str(n.get("target")) for n in v["nodes"])
            for v in violations if v["impact"] in SERIOUS]


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_run_control_loads_in_both_schemes(live_server, browser, run_axe, scheme,
                                               dataset_with_detection):
    server = live_server(dataset_with_detection)
    controls = server.get_json("/api/v1/run/status")["controls"]
    label = (controls["stop"] if controls["stop"]["available"] else controls["start"])["label"]
    context = new_context(browser, scheme)
    outside: list = []
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        page.goto(server + "/v2/")
        button = page.locator(f"{GROUP} button")
        _expect()(button).to_have_text(label)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        violations = run_axe(page)
    finally:
        context.close()
    assert _serious(violations) == []
    assert outside == []


def test_a_refused_start_is_announced_with_the_servers_sentence(live_server, page,
                                                               external_requests,
                                                               dataset_with_detection):
    # The run status says Start is available (the fixture); the start itself
    # goes to the server, through the write guard, which answers.
    server = live_server(dataset_with_detection)
    _serve(page, "/run/status", _fixture("run_status.standby"))
    page.goto(server + "/v2/")
    button = page.locator(f"{GROUP} button")
    _expect()(button).to_be_enabled()
    with page.expect_response(lambda r: r.url.endswith("/api/v1/run/start")) as answer:
        button.click()
    response = answer.value
    # 409: the guard let the write through (the page's cookie, its Origin and
    # the server's own Host); the start planner refused it.
    assert response.status == 409, response.text()
    refusal = response.json()["refusal"]
    # A real refusal of the start planner, not its answer to an exception.
    assert refusal["code"] != "unexpected", refusal
    alert = page.get_by_role("alert", name="Run control notices")
    _expect()(alert).to_contain_text(refusal["title"])
    _expect()(alert).to_contain_text(" ".join(refusal["message"].split()))
    assert external_requests == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_dialogs_pass_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                              dataset_with_detection):
    server = live_server(dataset_with_detection)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        # The collision dialog: Start, answered with a collision.
        _serve(page, "/run/status", _fixture("run_status.standby"))
        _serve(page, "/run/start", _fixture("run_control.start_collision"),
               status=409, method="POST")
        page.goto(server + "/v2/")
        page.locator(f"{GROUP} button").click()
        dialog = page.get_by_role("dialog", name="Results already exist in this folder")
        _expect()(dialog).to_be_visible()
        _expect()(dialog.get_by_role("button", name="Continue (resume)")).to_be_visible()
        _opened(page)
        found["collision"] = run_axe(page)
        dialog.get_by_role("button", name="Cancel").click()
        _expect()(dialog).to_be_hidden()
        _expect()(page.get_by_role("status", name="Run control notices")).to_contain_text(
            "Run cancelled")

        # The Stop confirmation: a run the fixture lets stop.
        page.unroute("**/api/v1/run/status")
        _serve(page, "/run/status", _fixture("run_status.running_batch"))
        page.goto(server + "/v2/")
        page.locator(f"{GROUP} button").click()
        stop = page.get_by_role("dialog", name="Stop Analysis?")
        _expect()(stop).to_be_visible()
        _opened(page)
        found["stop"] = run_axe(page)
        stop.get_by_role("button", name="Cancel").click()
        _expect()(stop).to_be_hidden()
    finally:
        context.close()
    assert {name: _serious(v) for name, v in found.items()} == {"collision": [], "stop": []}
    assert outside == []
