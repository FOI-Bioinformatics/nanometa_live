"""The Dashboard at the scale of the working budgets: 96 barcodes, and a
129-entry watchlist with every entry above its threshold in every barcode.

The results tree and the watchlist are real (``dataset_96x129``); the
verdict, the alert panel and the attribution are computed by the
application, and the responses, the page and the browser are real.
"""

import time

import pytest

from .conftest import SCALE_HITS, SCALE_SAMPLES

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 30_000
BANNER = ".nm-dashboard section.nm-verdict"
DOM_BUDGET = 3_000
ALERTS_BUDGET = 64_000
SAMPLES_BUDGET = 16_000
FIRST_LOAD_BUDGET = 6
SELECT_BUDGET_MS = 100

# Counts the page's own API requests (the event stream is an EventSource,
# not a fetch) and notes how many had been sent when the banner first
# appeared in the document; installed before any script of the page.
COUNT_REQUESTS = """
(() => {
  const sent = []
  window.__nmRequests = sent
  const fetch = window.fetch
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || String(input)
    sent.push(new URL(url, location.href).pathname)
    return fetch.apply(this, arguments)
  }
  const mark = () => {
    if (window.__nmAtBanner === undefined
        && document.querySelector('.nm-dashboard section.nm-verdict h2') !== null) {
      window.__nmAtBanner = sent.slice()
    }
  }
  new MutationObserver(mark).observe(document, {childList: true, subtree: true})
})()
"""


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _open(page, server):
    page.goto(server + "/v2/")
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    _expect()(page.locator(f"{BANNER} h2")).to_have_text(verdict["title"])
    return verdict


@pytest.fixture
def scale_server(live_server, dataset_96x129):
    server = live_server(dataset_96x129)
    panel = server.get_json("/api/v1/alerts")["panel"]
    samples = server.get_json("/api/v1/samples")["samples"]
    # The scale this file is about, as the application computed it.
    assert panel["total"] == SCALE_HITS, panel["total"]
    assert len(samples) == SCALE_SAMPLES
    return server


def test_dashboard_dom_budget_at_scale(scale_server, page):
    _open(page, scale_server)
    _expect()(page.locator(".nm-dashboard li.nm-card").first).to_be_visible()
    count = page.evaluate("document.querySelectorAll('*').length")
    print(f"\nDOM elements on the Dashboard at scale: {count}")
    assert count <= DOM_BUDGET


def test_payload_budgets_at_scale(scale_server):
    alerts = len(scale_server.get_bytes("/api/v1/alerts"))
    samples = len(scale_server.get_bytes("/api/v1/samples"))
    print(f"\n/alerts {alerts} bytes, /samples {samples} bytes")
    assert alerts <= ALERTS_BUDGET
    assert samples <= SAMPLES_BUDGET


def _api_paths(paths):
    return [p for p in paths if p.startswith("/api/v1/")
            and p not in ("/api/v1/health", "/api/v1/events")]


def _settled_requests(page, quiet_s: float = 1.0, limit_s: float = 10.0):
    """The page's API requests once none has been sent for ``quiet_s``."""
    deadline = time.monotonic() + limit_s
    seen, since = -1, time.monotonic()
    while time.monotonic() < deadline:
        sent = page.evaluate("window.__nmRequests.slice()")
        if len(sent) != seen:
            seen, since = len(sent), time.monotonic()
        elif time.monotonic() - since >= quiet_s:
            return sent
        page.wait_for_timeout(100)
    raise AssertionError("the page kept sending requests")


@pytest.mark.xfail(strict=True, reason=(
    "finding, 2026-11-27: the stream's first event, hello, refetches every "
    "query (frontend/src/api/connection.ts, INVALIDATES.hello = 'all'), so "
    "a first load whose answers arrive before hello sends each of the five "
    "API requests twice: 10 requests against the budget of 6"))
def test_first_load_requests_at_scale(scale_server, page):
    # The event stream is let through once the first five answers are in,
    # the order seen in most loads on a local server, so the count does not
    # depend on which of the two arrives first.
    held = []
    page.route("**/api/v1/events", lambda route: held.append(route))
    finished = []
    page.on("requestfinished", lambda r: finished.append(r.url) if "/api/v1/" in r.url else None)
    probes = []
    page.on("request", lambda r: probes.append(r.url)
            if r.url.endswith("/api/v1/health") else None)
    page.add_init_script(COUNT_REQUESTS)
    _open(page, scale_server)
    at_banner = _api_paths(page.evaluate("window.__nmAtBanner"))
    page.wait_for_function("window.__nmRequests.length >= 5")
    deadline = time.monotonic() + 30
    while len(finished) < 5 or not held:
        assert time.monotonic() < deadline, (finished, held)
        page.wait_for_timeout(50)
    held[0].continue_()
    first_load = _api_paths(_settled_requests(page))
    streams = scale_server.hub.subscriber_count()
    print(f"\nAPI requests before the banner: {len(at_banner)}; in the first "
          f"load: {len(first_load)} {sorted(first_load)}; event streams "
          f"{streams}, health probes {len(probes)}")
    assert len(at_banner) <= FIRST_LOAD_BUDGET, at_banner
    assert len(first_load) <= FIRST_LOAD_BUDGET, sorted(first_load)


def test_sample_select_stays_responsive_at_96(scale_server, page):
    _open(page, scale_server)
    target = scale_server.get_json("/api/v1/samples")["samples"][41]
    select = page.locator('input[aria-label="Sample"]')
    select.click()
    # The selector's own option (the sample list on the page has one too).
    option = page.locator(f'[data-combobox-option][value="{target["name"]}"]')
    _expect()(option).to_be_visible()
    # Timed in the page: from the click on the option to the new URL.
    elapsed_ms = option.evaluate("""async (el, name) => {
        const wanted = new URLSearchParams({sample: name}).toString()
        const started = performance.now()
        el.click()
        while (!location.search.includes(wanted)) {
            if (performance.now() - started > 5000) return null
            await new Promise((resolve) => setTimeout(resolve, 0))
        }
        return performance.now() - started
    }""", target["name"])
    print(f"\noption click to URL: {elapsed_ms} ms")
    assert elapsed_ms is not None, "the URL never changed"
    assert elapsed_ms <= SELECT_BUDGET_MS
    _expect()(select).to_have_value(target["display_name"])
