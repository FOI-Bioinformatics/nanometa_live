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
FRESH_LATENCY_BOUND_S = 5.0
STABILITY_WINDOW_S = 1.0          # the loaders' file stability window
LEAD_BEFORE_TICK_S = 0.3          # how long before a due tick the slow-phase write lands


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
    assert phrases, verdict["attribution"]
    expect(page.locator(f"{BANNER} .nm-verdict-attribution li")).to_have_text(phrases)
    # The alert panel shows the cards the API holds, in its order.
    cards = server.get_json("/api/v1/alerts")["panel"]["cards"]
    assert cards
    expect(page.locator(".nm-dashboard li.nm-card .nm-card-organism")).to_have_text(
        [" or ".join([c["name"], *c["ambiguous_with"]]) for c in cards])


def _write_report(results_dir, sample: str, text: str,
                  age_s: float = 0.0) -> float:
    """Put a report in place; the time of the write.

    With ``age_s`` the file's mtime is set that far in the past; with 0 it
    keeps the mtime of the moment it was written.
    """
    staging = results_dir.parent / f".{sample}.staging"
    staging.write_text(text)
    if age_s:
        then = time.time() - age_s
        os.utime(staging, (then, then))
    os.replace(staging, results_dir / "kraken2" / f"{sample}.kraken2.report.txt")
    return time.time()


# Records each banner title the page shows, with the time (ms since the
# epoch) it appeared, so a test can find when an expected title first showed
# and cannot be ended early by a transient render.
WATCH_TITLES = """() => {
    const seen = []
    window.__nmTitles = seen
    const note = () => {
        const el = document.querySelector('.nm-dashboard section.nm-verdict h2.nm-verdict-title')
        const text = el === null ? null : el.textContent
        if (seen.length === 0 || seen[seen.length - 1][1] !== text) seen.push([Date.now(), text])
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""

DETECTION_REPORT = kraken_report([(1392, "Bacillus anthracis", 500),
                                  (562, "Escherichia coli", 20_000)],
                                 unclassified=4_000)


def _latency_of_new_detection(page, server, dataset, age_s: float,
                              timeout_s: float) -> float:
    """Seconds from writing a report with a detection to its title on the screen."""
    before = open_dashboard(page, server)
    assert before["state"] != "ACTION_REQUIRED", before
    page.evaluate(WATCH_TITLES)
    shown = page.evaluate("window.__nmTitles.map((t) => t[1])")
    assert shown == [before["title"]], shown
    written = _write_report(dataset.results_dir, "barcode04", DETECTION_REPORT,
                            age_s)
    after = wait_until(
        lambda: (lambda v: v if v["state"] == "ACTION_REQUIRED" else None)(
            server.get_json("/api/v1/verdict")["verdict"]),
        timeout_s, "the API to report the detection")
    page.wait_for_function(
        "title => window.__nmTitles.some((t) => t[1] === title)",
        arg=after["title"], timeout=timeout_s * 1000)
    titles = page.evaluate("window.__nmTitles")
    shown_at_ms = next(t for t, text in titles if text == after["title"])
    return shown_at_ms / 1000.0 - written


def test_a_changed_report_reaches_the_screen_within_3_s(live_server, page,
                                                        dataset_clear):
    """A settled report reaches the screen within 3 s during a run.

    What it measures: the path from a report that is already past the
    loaders' 1 s stability window (its mtime is set 2 s in the past) to the
    banner, which the hub's tick during a run bounds (1 s on this small
    tree, ``StateHub.ACTIVE_TICK_S``). A report read while it is still
    inside the window takes longer; see
    test_a_freshly_written_report_reaches_the_screen.
    """
    server = live_server(dataset_clear, running=True)
    elapsed = _latency_of_new_detection(page, server, dataset_clear,
                                        age_s=2.0, timeout_s=15)
    print(f"\nreport-to-screen latency (settled report): {elapsed:.3f} s")
    assert elapsed <= LATENCY_BOUND_S, (
        f"the banner showed the detection {elapsed:.3f} s after the report was written")


def test_a_freshly_written_report_reaches_the_screen(live_server, page,
                                                     dataset_clear):
    """A report written now reaches the screen within 5 s during a run.

    Its mtime is the moment of writing. The test does not control where the
    write lands relative to the hub's tick. With the tick no longer than the
    loaders' 1 s stability window (``StateHub.ACTIVE_TICK_S`` on this small
    tree), the first tick after the write finds the report inside the window
    whatever the phase and the next tick reads it, so the latency is between
    about 1 s and 2 s plus the work. That sequence is pinned, with its phase
    controlled, by test_a_report_written_just_before_a_tick_is_read_by_the_next.
    """
    server = live_server(dataset_clear, running=True)
    elapsed = _latency_of_new_detection(page, server, dataset_clear,
                                        age_s=0.0, timeout_s=20)
    print(f"\nreport-to-screen latency (fresh report): {elapsed:.3f} s")
    assert elapsed <= FRESH_LATENCY_BOUND_S, (
        f"the banner showed the detection {elapsed:.3f} s after the report was written")


def _tick_end(hub) -> float:
    """The time (time.monotonic) at which the hub's last tick finished."""
    return time.monotonic() - hub.last_tick_age()


# _tick_end reads two clocks a few microseconds apart, so one tick's end can
# read as slightly later on a second call; ticks are at least
# ``StateHub.ACTIVE_TICK_S`` (1 s) apart, so a tick that ended more than this
# after ``after`` is a new one.
TICK_JITTER_S = 0.1


def _next_tick_end(hub, after: float, timeout_s: float) -> float:
    """Wait for a tick that finishes after ``after``; the time it finished."""
    return wait_until(
        lambda: (lambda t: t if t > after + TICK_JITTER_S else None)(_tick_end(hub)),
        timeout_s, "the hub's next tick")


def test_a_report_written_just_before_a_tick_is_read_by_the_next(
        live_server, page, dataset_clear):
    """The slow phase: the tick after the write skips the report, the next reads it.

    The report is written with its own mtime about 0.3 s before the next hub
    tick is due, so that tick finds it inside the loaders' 1 s stability
    window. The page must keep the old title through that tick and show the
    detection after the following one, within 5 s of the write, with no
    further write. A tick starts ``StateHub.ACTIVE_TICK_S`` after the
    previous one finished (its cost here is a few milliseconds, well under
    the 1/20 duty factor); the end of the last tick is read from
    ``hub.last_tick_age()``.
    """
    from nanometa_live.api.hub import StateHub

    server = live_server(dataset_clear, running=True)
    hub = server.hub
    before = open_dashboard(page, server)
    assert before["state"] != "ACTION_REQUIRED", before
    page.evaluate(WATCH_TITLES)
    assert page.evaluate("window.__nmTitles.map((t) => t[1])") == [before["title"]]

    # Find a tick boundary, then write 0.3 s before the next tick is due.
    last = _next_tick_end(hub, _tick_end(hub), timeout_s=10)
    due = last + StateHub.ACTIVE_TICK_S
    time.sleep(max(0.0, due - LEAD_BEFORE_TICK_S - time.monotonic()))
    written_mono = time.monotonic()
    written = _write_report(dataset_clear.results_dir, "barcode04",
                            DETECTION_REPORT, age_s=0.0)
    wall_minus_mono = written - written_mono

    # The tick that ran while the report was unsettled.
    first = _next_tick_end(hub, written_mono, timeout_s=10)
    assert first - written_mono < STABILITY_WINDOW_S, (
        f"the first tick after the write finished {first - written_mono:.3f} s "
        "after it, so it may have read the report as settled; the phase was "
        "not controlled")
    held = server.get_json("/api/v1/verdict")["verdict"]
    assert held["title"] == before["title"], held

    # The next tick reads it; the page shows the title the API then reports.
    second = _next_tick_end(hub, first, timeout_s=10)
    after = server.get_json("/api/v1/verdict")["verdict"]
    assert after["state"] == "ACTION_REQUIRED", after
    page.wait_for_function(
        "title => window.__nmTitles.some((t) => t[1] === title)",
        arg=after["title"], timeout=FRESH_LATENCY_BOUND_S * 1000)
    titles = page.evaluate("window.__nmTitles")
    shown_at = next(t for t, text in titles if text == after["title"]) / 1000.0
    first_wall = first + wall_minus_mono
    # Through the first tick, and until the event of the second, the page
    # showed only the old title.
    assert [text for t, text in titles if t / 1000.0 <= first_wall] == [before["title"]]
    assert shown_at > first_wall
    elapsed = shown_at - written
    print(f"\nreport-to-screen latency (written {LEAD_BEFORE_TICK_S} s before a "
          f"tick): {elapsed:.3f} s; ticks finished {first - written_mono:.3f} s "
          f"and {second - written_mono:.3f} s after the write")
    assert elapsed <= FRESH_LATENCY_BOUND_S, (
        f"the banner showed the detection {elapsed:.3f} s after the report was written")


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
            && new RegExp(%s).test(mark.textContent.trim())
            && Boolean(mark.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING)
    }""" % repr(f"^{STALE_WORD}, received \\d\\d:\\d\\d:\\d\\d$"))


def test_stopped_server_is_announced(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    verdict = open_dashboard(page, server)
    stopped = time.monotonic()
    server.stop()
    # The process's readiness service no longer wakes the stopped hub.
    from nanometa_live.viewmodels.readiness import get_readiness_service
    assert get_readiness_service().on_change is None
    notice = page.locator("header.nm-banner .nm-notice-lost")
    _expect()(notice).to_have_text(re.compile(
        r"^Connection to the server lost\. Last contact at "
        r"\d\d:\d\d:\d\d\.$"), timeout=LOST_TIMEOUT_MS)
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
    assert cards
    expect(page.locator(".nm-dashboard li.nm-card .nm-card-organism")).to_have_text(
        [" or ".join([c["name"], *c["ambiguous_with"]]) for c in cards])
    names = [s["display_name"] for s in server.get_json("/api/v1/samples")["samples"]]
    assert names
    expect(page.locator(".nm-dashboard .nm-samples .nm-sample-name")).to_have_text(
        ["All Samples", *names])
