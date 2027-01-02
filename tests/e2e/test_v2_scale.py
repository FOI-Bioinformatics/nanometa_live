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
import os
import re
import time
from collections import Counter

import pytest

from .conftest import SCALE_HITS, SCALE_SAMPLES, kraken_report, wait_until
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


# Notes every stream event and every request of the page with its time, in
# order. Installed before any script of the page.
RECORD_EVENTS = """
(() => {
  const log = []
  window.__nmLog = log
  const fetch = window.fetch
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || String(input)
    log.push({request: new URL(url, location.href).pathname, at: performance.now()})
    return fetch.apply(this, arguments)
  }
  const Source = window.EventSource
  window.EventSource = class extends Source {
    addEventListener(type, fn) {
      super.addEventListener(type, (e) => {
        log.push({event: type, at: performance.now()})
        fn(e)
      })
    }
  }
})()
"""
# As COALESCE_MS in frontend/src/api/refresh.ts.
COALESCE_MS = 30
# The routes the Dashboard reads again when the results change.
RESULTS_ROUTES = {"/api/v1/verdict", "/api/v1/alerts", "/api/v1/samples", "/api/v1/dashboard",
                  "/api/v1/dashboard/samples", "/api/v1/run/notices"}


def _add_reads(report, reads):
    """Give every species of a flat report ``reads`` more reads, as a settled file."""
    rows = [line.split("\t") for line in report.read_text().splitlines()]
    species = [(int(r[4]), r[5].strip(), int(r[1]) + reads) for r in rows[2:]]
    report.write_text(kraken_report(species, unclassified=int(rows[0][1])))
    then = time.time() - 5
    os.utime(report, (then, then))


def _windows(log):
    """How many windows the page collects the noted events in: 1 for the
    events of one tick, more when the machine delivered them far apart."""
    count, opened = 0, None
    for at in (e["at"] for e in log if "event" in e and e["event"] != "heartbeat"):
        if opened is None or at - opened > COALESCE_MS:
            count, opened = count + 1, at
    return count


def test_one_results_change_reads_each_route_once(scale_server, dataset_96x129, page):
    """The hub announces one change of the results as two or more events
    (results.changed, then samples.changed and verdict.changed), which make
    overlapping queries stale; the page reads each route once for them. Until
    2026-12-30 it read /verdict, /alerts, /samples and /dashboard/samples
    twice: 10 requests for 6 routes."""
    page.add_init_script(RECORD_EVENTS)
    _open(page, scale_server)
    report = dataset_96x129.results_dir / "kraken2" / "barcode05.kraken2.report.txt"
    rounds = []
    for reads in (1_000, 2_000, 3_000):
        page.wait_for_timeout(2_000)        # the refetches of earlier events are over
        page.evaluate("window.__nmLog.length = 0")
        _add_reads(report, reads)
        scale_server.hub.wake()
        wait_until(lambda: page.evaluate("window.__nmLog.some((e) => e.event === 'verdict.changed')"),
                   30, "the verdict's change to be announced")
        page.wait_for_timeout(2_000)        # a second read of a route would follow its first
        log = page.evaluate("window.__nmLog")
        started = log[0]["at"]
        print("\n" + ", ".join(f"{e.get('event') or e['request']} +{e['at'] - started:.1f}" for e in log))
        rounds.append((_windows(log), Counter(_api_paths([e["request"] for e in log if "request" in e]))))
    print(f"windows and requests per route for one results change: "
          f"{[(w, dict(sorted(r.items()))) for w, r in rounds]}")
    for windows, per_route in rounds:
        assert set(per_route) == RESULTS_ROUTES, per_route
        assert max(per_route.values()) <= windows, (windows, per_route)
    assert min(windows for windows, _ in rounds) == 1, "no change arrived within one window"
