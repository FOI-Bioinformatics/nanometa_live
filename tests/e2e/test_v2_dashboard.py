"""The Dashboard at /v2 against a live server, in headless Chromium.

What the page shows is compared with what the API answered for the same
state, never with strings written into the test. The words the page
composes itself (the connection notice, the stale mark) are the exception.
"""

import os
import re
import time

import pytest

from .conftest import kraken_report

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
# The stream's heartbeat comes every 15 s, a page probes the server after
# 35 s without an event and every 10 s after that (frontend/src/api/connection.ts).
LOST_TIMEOUT_MS = 60_000
STALE_WORD = "Not current"        # frontend/src/components/StateFrame.tsx
LATENCY_BOUND_S = 3.0


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


# The live shell and the Dashboard; the catalogue draws examples of both.
BANNER = ".nm-dashboard section.nm-verdict"
STRIP = "header.nm-banner .nm-strip-link"


def banner_title(page):
    return page.locator(f"{BANNER} h2.nm-verdict-title")


def strip_title(page):
    return page.locator(f"{STRIP} .nm-strip-title")


def wait_until(predicate, timeout_s: float, what: str):
    deadline = time.monotonic() + timeout_s
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout_s} s waiting for {what}")
        time.sleep(0.05)


def open_dashboard(page, server, path: str = "/v2/"):
    page.goto(server + path)
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    _expect()(banner_title(page)).to_have_text(verdict["title"])
    return verdict


def test_dashboard_shows_the_verdict_the_api_reports(live_server, page,
                                                    dataset_with_detection):
    server = live_server(dataset_with_detection)
    verdict = open_dashboard(page, server)
    expect = _expect()
    expect(strip_title(page)).to_have_text(verdict["title"])
    expect(page.locator(f"{BANNER} .nm-verdict-subtitle")).to_have_text(
        verdict["subtitle"])
    assert verdict["state"] == "ACTION_REQUIRED", verdict
    expect(page.locator(f"{BANNER} [data-testid=verdict-pathogens]")).to_contain_text(
        ", ".join(verdict["triggering_pathogens"]))
    phrases = [a["phrase"] for a in verdict["attribution"] if a["phrase"]]
    expect(page.locator(f"{BANNER} .nm-verdict-attribution li")).to_have_text(phrases)
    # The alert panel shows the cards the API holds, in its order.
    cards = server.get_json("/api/v1/alerts")["panel"]["cards"]
    assert cards
    expect(page.locator(".nm-dashboard li.nm-card .nm-card-organism")).to_have_text(
        [" or ".join([c["name"], *c["ambiguous_with"]]) for c in cards])


def _write_report(results_dir, sample: str, text: str, age_s: float) -> float:
    """Put a report in place with its mtime ``age_s`` in the past; the time of the write."""
    staging = results_dir.parent / f".{sample}.staging"
    staging.write_text(text)
    then = time.time() - age_s
    os.utime(staging, (then, then))
    os.replace(staging, results_dir / "kraken2" / f"{sample}.kraken2.report.txt")
    return time.time()


def test_a_changed_report_reaches_the_screen_within_3_s(live_server, page,
                                                        dataset_clear):
    # An active run: the hub ticks every 2 s. The report is written with its
    # mtime 2 s in the past, so the loaders' 1 s stability window has
    # already passed and the next tick reads it.
    server = live_server(dataset_clear, running=True)
    before = open_dashboard(page, server)
    assert before["state"] != "ACTION_REQUIRED", before
    report = kraken_report([(1392, "Bacillus anthracis", 500),
                            (562, "Escherichia coli", 20_000)],
                           unclassified=4_000)
    written = _write_report(dataset_clear.results_dir, "barcode04", report, 2.0)
    changed_at_ms = page.wait_for_function(
        """prev => {
            const el = document.querySelector('.nm-dashboard section.nm-verdict h2.nm-verdict-title')
            return el !== null && el.textContent !== prev ? Date.now() : false
        }""", arg=before["title"], polling="raf", timeout=15_000).json_value()
    elapsed = changed_at_ms / 1000.0 - written
    after = server.get_json("/api/v1/verdict")["verdict"]
    print(f"\nreport-to-screen latency: {elapsed:.3f} s")
    assert after["state"] == "ACTION_REQUIRED", after
    _expect()(banner_title(page)).to_have_text(after["title"])
    assert elapsed <= LATENCY_BOUND_S, (
        f"the banner changed {elapsed:.3f} s after the report was written")


def test_two_tabs_share_one_stream(live_server, context, dataset_with_detection):
    server = live_server(dataset_with_detection)
    first, second = context.new_page(), context.new_page()
    try:
        for p in (first, second):
            open_dashboard(p, server)
        wait_until(lambda: server.hub.subscriber_count() == 1, 10,
                   "one event stream")
        # A change reaches both tabs: one through its own stream, the other
        # through the channel the holder posts on.
        def is_status(request):
            return request.url.endswith("/api/v1/run/status")
        with first.expect_request(is_status), second.expect_request(is_status):
            server.backend.status = {"running": True}
            server.hub.wake()
        streams = server.hub.subscriber_count()
        print(f"\nevent streams with two tabs: {streams}")
        assert streams == 1
    finally:
        first.close()
        second.close()


def _strip_leads_with_stale_mark(page) -> bool:
    return page.evaluate("""() => {
        const mark = document.querySelector('header.nm-banner .nm-strip-link [data-stale-mark]')
        const title = document.querySelector('header.nm-banner .nm-strip-link .nm-strip-title')
        return mark !== null && title !== null
            && mark.textContent.trim() === %s
            && Boolean(mark.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING)
    }""" % repr(STALE_WORD))


def test_stopped_server_is_announced(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    verdict = open_dashboard(page, server)
    stopped = time.monotonic()
    server.stop()
    notice = page.locator("header.nm-banner .nm-notice-lost")
    _expect()(notice).to_have_text(re.compile(
        r"^Connection to the server lost\. Everything shown is as last "
        r"received at \d\d:\d\d:\d\d\.$"), timeout=LOST_TIMEOUT_MS)
    print(f"\ntime to the lost notice: {time.monotonic() - stopped:.1f} s")
    # What is shown is kept, and the strip is led by the mark that it is not current.
    _expect()(strip_title(page)).to_have_text(verdict["title"])
    assert _strip_leads_with_stale_mark(page)


def test_dead_stream_with_a_living_server_keeps_refreshing(
        live_server, page, dataset_with_detection):
    # The stream never opens (the page's requests for it are aborted) while
    # every other request is answered: after the silence the page probes the
    # server, finds it, and refreshes on its own every 10 s.
    server = live_server(dataset_with_detection)
    page.route("**/api/v1/events", lambda route: route.abort())
    started = time.monotonic()
    verdict = open_dashboard(page, server)
    _expect()(page.locator("header.nm-banner .nm-notice")).to_have_text(
        "Refreshing every 10 s", timeout=LOST_TIMEOUT_MS)
    print(f"\ntime to the polling notice: {time.monotonic() - started:.1f} s")
    assert page.locator("header.nm-banner .nm-notice-lost").count() == 0
    with page.expect_request(lambda r: r.url.endswith("/api/v1/verdict"),
                             timeout=EXPECT_TIMEOUT_MS):
        pass
    _expect()(strip_title(page)).to_have_text(verdict["title"])
    assert page.locator(f"{STRIP} [data-stale-mark]").count() == 0


def test_selected_sample_survives_a_reload_through_the_url(
        live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    open_dashboard(page, server)
    sample = server.get_json("/api/v1/samples")["samples"][2]
    expect = _expect()
    listbox = page.get_by_role("listbox", name=re.compile("Samples"))
    listbox.locator(".nm-sample-row", has_text=sample["display_name"]).click()
    expect(page).to_have_url(re.compile(
        r"[?&]sample=" + re.escape(sample["name"]) + r"(&|$)"))
    page.reload()
    selected = listbox.locator(".nm-sample-row[aria-selected=true]")
    expect(selected).to_have_count(1)
    expect(selected.locator(".nm-sample-name")).to_have_text(sample["display_name"])
    expect(page.locator('input[aria-label="Sample"]')).to_have_value(
        sample["display_name"])


def test_deep_link_loads(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    response = page.goto(server + "/v2/catalogue")
    assert response is not None and response.status == 200
    expect = _expect()
    expect(page.locator("h1.nm-cat-h1")).to_be_visible()
    expect(page.locator("[data-catalogue-notice=top]")).to_be_visible()
    assert page.locator("article.nm-cat-entry").count() > 0
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    expect(strip_title(page)).to_have_text(verdict["title"])


def test_examples_never_reach_the_dashboard(live_server, page,
                                            dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/catalogue")
    expect = _expect()
    expect(page.locator("[data-catalogue-notice=top]")).to_contain_text(
        "Examples only.")
    # Navigate inside the app, not by a page load, so a query cache the
    # catalogue might have filled would still be there.
    page.evaluate("window.__sameDocument = true")
    page.get_by_role("navigation", name="Pages").get_by_role(
        "link", name="Dashboard").click()
    expect(page).to_have_url(re.compile(r"/v2/?(\?|$)"))
    assert page.evaluate("window.__sameDocument === true")
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    expect(banner_title(page)).to_have_text(verdict["title"])
    expect(page.locator(f"{BANNER} .nm-verdict-subtitle")).to_have_text(
        verdict["subtitle"])
    cards = server.get_json("/api/v1/alerts")["panel"]["cards"]
    expect(page.locator(".nm-dashboard li.nm-card .nm-card-organism")).to_have_text(
        [" or ".join([c["name"], *c["ambiguous_with"]]) for c in cards])
    names = [s["display_name"] for s in server.get_json("/api/v1/samples")["samples"]]
    expect(page.locator(".nm-dashboard .nm-samples .nm-sample-name")).to_have_text(
        ["All Samples", *names])
