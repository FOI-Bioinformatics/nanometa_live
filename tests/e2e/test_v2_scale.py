"""The Dashboard at the scale of the working budgets: 96 barcodes, and a
129-entry watchlist with every entry above its threshold in every barcode.

The results tree and the watchlist are real (``dataset_96x129``); the
verdict, the alert panel and the attribution are computed by the
application, and the responses, the page and the browser are real.

A first load reads each API route up to twice, by design: the event
stream's first event, ``hello``, refetches every query, which covers a
change that lands between a first response and the stream's subscription
(a run-status or readiness change included). The request budget therefore
counts at most two reads per route and forbids per-card and per-sample
requests; do not meet it by removing that refetch.
"""

import json
import re
from collections import Counter

import pytest

from .conftest import SCALE_HITS, SCALE_SAMPLES
from .budgets import check_budget

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 30_000
BANNER = ".nm-dashboard section.nm-verdict"
DOM_BUDGET = 3_000
ALERTS_BUDGET = 64_000
# 16,000 until 2026-12-24; each sample's alert count and tone added 3.7 kB
# at 96 samples that all raise alerts.
SAMPLES_BUDGET = 20_000
# Before the banner shows: each route at most twice, at most 8 distinct
# routes, and no request per card or per sample. The Dashboard reads eight
# routes since plan 3b: run status, readiness, verdict, samples, alerts, and
# the figures (/dashboard), the sample table (/dashboard/samples) and the
# general alerts (/run/notices).
MAX_READS_PER_ROUTE = 2
MAX_ROUTES = 8
PER_CARD = re.compile(r"^/api/v1/alerts/[^/]+/samples$")
SELECT_BUDGET_MS = 100

# Counts the page's own API requests (the event stream is an EventSource,
# not a fetch) and notes which had been sent when the banner first held the
# title the API reports (window.__nmExpectedTitle, set by the caller; a
# loading placeholder does not count); installed before any script of the
# page.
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
    const title = document.querySelector('.nm-dashboard section.nm-verdict h2.nm-verdict-title')
    if (window.__nmAtBanner === undefined && title !== null
        && title.textContent === window.__nmExpectedTitle) {
      window.__nmAtBanner = sent.slice()
    }
  }
  new MutationObserver(mark).observe(document,
    {childList: true, subtree: true, characterData: true})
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


def test_first_load_requests_at_scale(scale_server, page):
    streams, probes = [], []
    page.on("request", lambda r: streams.append(r.url) if r.url.endswith(
        "/api/v1/events") else probes.append(r.url) if r.url.endswith(
        "/api/v1/health") else None)
    expected = scale_server.get_json("/api/v1/verdict")["verdict"]["title"]
    page.add_init_script(
        f"window.__nmExpectedTitle = {json.dumps(expected)};\n" + COUNT_REQUESTS)
    _open(page, scale_server)
    at_banner = page.evaluate("window.__nmAtBanner")
    assert at_banner is not None, "the banner never held the API's title"
    at_banner = _api_paths(at_banner)
    per_route = Counter(at_banner)
    message = (f"API requests before the banner: {len(at_banner)} "
               f"{dict(sorted(per_route.items()))}; event streams "
               f"{len(streams)}, health probes {len(probes)}")
    print("\n" + message)
    assert max(per_route.values()) <= MAX_READS_PER_ROUTE, message
    assert len(per_route) <= MAX_ROUTES, message
    assert not [p for p in per_route if PER_CARD.match(p)], message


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
    check_budget(elapsed_ms <= SELECT_BUDGET_MS, elapsed_ms)
    _expect()(select).to_have_value(target["display_name"])
