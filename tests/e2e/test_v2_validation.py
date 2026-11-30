"""The Validation page at /v2/validation against a live server, in headless
Chromium: it loads on the five-barcode synthetic validation tree with no
request outside the server's origin, and axe finds nothing on it in either
colour scheme, with every card shown and with the Failed filter applied.

Plan 3e Task 9 adds the browser tests at scale (129 watched organisms by 24
samples) and the latency of a report change.
"""

import json

import pytest

from .conftest import _same_origin, new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
PAGE = ".nm-val-page"
#: Cards drawn before "Show all" (CARD_CAP, frontend/src/validation/cards.ts).
CARD_CAP = 30


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


@pytest.fixture
def validation_results(tmp_path):
    """The five-barcode synthetic tree with its BLAST and minimap2 results."""
    from tests.validation_trees import write_synthetic
    results = tmp_path / "results"
    write_synthetic(results)
    return results


def _validation_ready(page, server) -> dict:
    """Wait for the summary and the cards the API describes; return the view."""
    view = server.get_json("/api/v1/validation")["view"]
    assert view["state"] == "ok" and view["blast_state"] == "results", view
    expect = _expect()
    summary = page.get_by_role("region", name="Validation Summary")
    expect(summary).to_be_visible()
    expect(summary.get_by_text(view["blast"]["checks_text"], exact=True)).to_be_visible()
    expect(page.locator(f"{PAGE} article")).to_have_count(min(CARD_CAP, len(view["rows"])))
    return view


def test_validation_page_loads_with_no_external_request(live_server, page, external_requests,
                                                        validation_results):
    server = live_server(validation_results)
    page.goto(server + "/v2/validation")
    view = _validation_ready(page, server)
    expect = _expect()
    keys = page.locator(f"{PAGE} article").evaluate_all("(els) => els.map((e) => e.dataset.key)")
    assert set(keys) <= {r["key"] for r in view["rows"]}, keys
    link = page.get_by_role("link", name="Export Report")
    expect(link).to_have_attribute("href", "/api/v1/validation/export")
    page.wait_for_timeout(500)          # anything late would be requested by now
    print(f"\n/v2/validation requests outside the origin: {external_requests}")
    assert external_requests == []


def _describe(violations) -> str:
    return json.dumps([[v["id"], v["impact"], [n["target"] for n in v["nodes"][:3]]]
                       for v in violations])


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_validation_page_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                             validation_results):
    server = live_server(validation_results)
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/validation")
        view = _validation_ready(page, server)
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["page"] = run_axe(page)
        page.get_by_role("combobox", name="Filter by Status:").select_option("low")
        low = [r for r in view["rows"] if r["status"] == "low"]
        _expect()(page.locator(f"{PAGE} article")).to_have_count(min(CARD_CAP, len(low)))
        found["filtered"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe validation {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    assert outside == [], outside
    assert found == {"page": [], "filtered": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


def test_sections_request_once_when_opened(live_server, page, run_axe, validation_results):
    """The three Advanced sections are closed when the page opens and draw
    nothing; the chart and the table are drawn from the view already held,
    with no request; the per-read detail is requested when its section is
    first opened, and not again when it is closed and opened a second time.
    axe finds nothing with the three sections open."""
    server = live_server(validation_results)
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/api/v1/" in r.url else None)
    page.goto(server + "/v2/validation")
    view = _validation_ready(page, server)
    expect = _expect()
    page.wait_for_timeout(500)          # a request made at load would be sent by now
    reads = lambda: [u for u in sent if "/reads" in u]  # noqa: E731
    pages = lambda: [u for u in sent if u.split("?")[0].endswith("/api/v1/validation")]  # noqa: E731
    assert reads() == [], sent
    loaded = len(pages())
    assert page.locator(f"{PAGE} [data-bar]").count() == 0
    assert page.locator(f"{PAGE} table").count() == 0
    titles = ("Match % Distribution (Advanced)", "Detailed Results Table (Advanced)",
              "Per-read Detail (Advanced)")
    for title in titles[:2]:
        page.get_by_role("button", name=title).click()
    bars = [r for r in view["rows"] if r["identity_mean"] is not None]
    expect(page.locator(f"{PAGE} [data-bar]")).to_have_count(len(bars))
    table = page.get_by_role("table", name="Detailed Results Table (Advanced)")
    expect(table.locator("tbody tr")).to_have_count(min(25, len(view["rows"])))
    toggle = page.get_by_role("button", name=titles[2])
    toggle.click()
    detail = page.get_by_role("region", name=titles[2])
    expect(detail.get_by_role("table", name="Per-read detail")).to_be_visible()
    expect(detail.get_by_role("link", name="Export reads (TSV)", exact=False)).to_be_visible()
    page.wait_for_timeout(500)
    assert len(reads()) == 1, sent
    assert len(pages()) == loaded, sent
    found = run_axe(page)
    toggle.click()
    expect(page.get_by_role("region", name=titles[2])).to_have_count(0)
    toggle.click()
    expect(detail.get_by_role("table", name="Per-read detail")).to_be_visible()
    page.wait_for_timeout(500)
    print(f"\n/v2/validation reads requests after opening twice: {len(reads())}; "
          f"axe with the sections open: {len(found)} violations")
    assert len(reads()) == 1, sent
    assert found == [], _describe(found)
