"""The Quality Control page at /v2/qc against a live server, in headless
Chromium: it loads with no request outside the server's origin, axe finds
nothing on it in either colour scheme, with the technical statistics and the
help dialog open, and the processing charts are requested once, when their
section is first opened.
"""

import json

import pytest

from .conftest import _same_origin, new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
PAGE = ".nm-qc-page"


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _qc_ready(page, server) -> dict:
    """Wait for the strip and the cards the API describes; return the view."""
    view = server.get_json("/api/v1/qc")["view"]
    assert view["state"] == "ok", view
    expect = _expect()
    expect(page.get_by_role("group", name="Processing stages")).to_be_visible()
    expect(page.locator(f"{PAGE} [data-qc-slot=raw] .nm-qc-count")).to_have_text(
        view["stage"]["raw"]["count_text"])
    expect(page.get_by_role("region", name="Base Quality")).to_be_visible()
    expect(page.get_by_role("region", name="Read Statistics")).to_be_visible()
    return view


def test_qc_page_loads_with_no_external_request(live_server, page, external_requests,
                                                dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/qc")
    view = _qc_ready(page, server)
    expect = _expect()
    # The ten lines are in the document only once the section is opened.
    assert page.locator("[data-qc-line]").count() == 0
    page.get_by_role("button", name="Technical Statistics (Advanced)").click()
    lines = page.locator("[data-qc-line]")
    expect(lines).to_have_count(10)
    assert lines.all_inner_texts() == [line["text"] for line in view["technical"]]
    page.get_by_role("button", name="View Full Technical Details").click()
    expect(page.get_by_role("dialog", name="QC Help")).to_be_visible()
    page.wait_for_timeout(500)          # anything late would be requested by now
    print(f"\n/v2/qc requests outside the origin: {external_requests}")
    assert external_requests == []


def _describe(violations) -> str:
    return json.dumps([[v["id"], v["impact"], [n["target"] for n in v["nodes"][:3]]]
                       for v in violations])


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_qc_page_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                     dataset_with_detection):
    server = live_server(dataset_with_detection)
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/qc")
        _qc_ready(page, server)
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["page"] = run_axe(page)
        page.get_by_role("button", name="Technical Statistics (Advanced)").click()
        _expect()(page.locator("[data-qc-line]")).to_have_count(10)
        found["statistics"] = run_axe(page)
        page.get_by_role("button", name="View Full Technical Details").click()
        _expect()(page.get_by_role("dialog", name="QC Help")).to_be_visible()
        page.wait_for_timeout(300)          # the dialog's opening transition
        found["dialog"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe qc {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    assert outside == [], outside
    assert found == {"page": [], "statistics": [], "dialog": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


def test_charts_section_requests_once_when_opened(live_server, page, dataset_with_detection):
    """GET /qc/charts is made when the section is first opened, and not again
    when it is closed and opened a second time; the Sample Breakdown lists the
    rows the API sends meanwhile."""
    server = live_server(dataset_with_detection)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/api/v1/qc/charts" in r.url else None)
    page.goto(server + "/v2/qc")
    _qc_ready(page, server)
    expect = _expect()
    table = server.get_json("/api/v1/qc/samples")["table"]
    assert table["state"] == "ok", table
    expect(page.locator(f"{PAGE} .nm-qc-st-table tbody tr")).to_have_count(
        min(25, len(table["rows"])))
    page.wait_for_timeout(500)          # a request made at load would be sent by now
    assert sent == [], sent
    assert page.locator("[data-qc-chart]").count() == 0
    toggle = page.get_by_role("button", name="Detailed Processing Charts (Advanced)")
    toggle.click()
    charts = server.get_json("/api/v1/qc/charts")["charts"]
    assert charts["state"] == "ok", charts
    expect(page.locator("[data-qc-chart]")).to_have_count(4)
    expect(page.locator("[data-qc-chart] rect[data-bar]").first).to_be_visible()
    page.wait_for_timeout(500)
    assert len(sent) == 1, sent
    toggle.click()
    expect(page.locator("[data-qc-chart]")).to_have_count(0)
    toggle.click()
    expect(page.locator("[data-qc-chart]")).to_have_count(4)
    page.wait_for_timeout(500)
    print(f"\n/qc/charts requests after opening twice: {len(sent)}")
    assert len(sent) == 1, sent
