"""The Quality Control page at /v2/qc against a live server, in headless
Chromium: it loads with no request outside the server's origin, axe finds
nothing on it in either colour scheme, with the technical statistics and the
charts open and with the help dialog open, and the processing charts are
requested once, when their section is first opened.

The working budgets are measured on the 96-barcode tree with the QC output
of a chopper run (``dataset_96x129_qc``) and the latency on the small tree;
every timing is printed with the 1-minute load average and ``uptime``,
because this machine is often loaded by other work.
"""

import json
import os
import re
import statistics
import subprocess
from collections import Counter

import pytest

from .conftest import SCALE_SAMPLES, _same_origin, kraken_report, new_context
from .test_v2_dashboard import _write_report, wait_until
from .budgets import check_budget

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
    page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
    expect(page.locator("[data-qc-chart]")).to_have_count(4)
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
        page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
        _expect()(page.locator("[data-qc-chart]")).to_have_count(4)
        _expect()(page.locator("[data-qc-chart] rect[data-bar]").first).to_be_visible()
        found["both_open"] = run_axe(page)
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
    assert found == {"page": [], "statistics": [], "both_open": [], "dialog": []}, "\n".join(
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


# --------------------------------------------------------------------------- #
# The working budgets at 96 barcodes, the latency on the small tree
# --------------------------------------------------------------------------- #

DOM_CLOSED_BUDGET = 3_000
DOM_OPEN_BUDGET = 3_500
LATENCY_BOUND_S = 3.0
SORT_BUDGET_MS = 100
TABLE_BUDGET = 64_000
CHARTS_BUDGET = 32_000
SAMPLE_VIEW_BUDGET = 16_000
PER_SAMPLE = "barcode48"
# A run.status marks stale the run status and the QC view of the selection
# (frontend/src/api/events.ts); the Sample Breakdown and the charts are not.
RUN_STATUS_REFETCH = {"/api/v1/run/status", "/api/v1/qc"}
NOT_ON_RUN_STATUS = {"/api/v1/qc/samples", "/api/v1/qc/charts"}

# The element count once it has been the same over one second (sampled every
# 100 ms); null while it still changes.
STABLE_COUNT = """async () => {
    const count = () => document.querySelectorAll('*').length
    const first = count()
    for (let i = 0; i < 10; i++) {
        await new Promise((resolve) => setTimeout(resolve, 100))
        if (count() !== first) return null
    }
    return first
}"""

# The decoded body size of every API response the page has received, by
# path (the largest when a path was read more than once), from the browser's
# resource timing.
BODY_SIZES = """() => {
    const sizes = {}
    for (const e of performance.getEntriesByType('resource')) {
        const path = new URL(e.name).pathname
        if (!path.startsWith('/api/v1/')) continue
        sizes[path] = Math.max(sizes[path] || 0, e.decodedBodySize)
    }
    return sizes
}"""


def _uptime() -> str:
    return subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip()


def _load1() -> str:
    return f"1-minute load average {os.getloadavg()[0]:.2f}"


def _spread(values) -> str:
    return (f"min {min(values):.1f} / median {statistics.median(values):.1f} / "
            f"max {max(values):.1f} (n={len(values)})")


@pytest.fixture
def qc_scale_server(live_server, dataset_96x129_qc):
    server = live_server(dataset_96x129_qc)
    table = server.get_json("/api/v1/qc/samples")["table"]
    view = server.get_json("/api/v1/qc")["view"]
    # The scale this part is about, as the application computed it.
    assert table["state"] == "ok", table
    assert len(table["rows"]) == SCALE_SAMPLES
    assert view["state"] == "ok", view
    return server


def _open_both(page):
    expect = _expect()
    page.get_by_role("button", name="Technical Statistics (Advanced)").click()
    expect(page.locator("[data-qc-line]")).to_have_count(10)
    page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
    expect(page.locator("[data-qc-chart]")).to_have_count(4)
    expect(page.locator("[data-qc-chart] rect[data-bar]").first).to_be_visible()


def test_qc_dom_budget_at_96(qc_scale_server, page):
    page.goto(qc_scale_server + "/v2/qc")
    _qc_ready(page, qc_scale_server)
    expect = _expect()
    # Settled: every part drawn from its answer (no skeleton left), the
    # table's first page full; then the count must hold still for one second.
    expect(page.locator(f"{PAGE} .nm-qc-st-table tbody tr")).to_have_count(25)
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    assert page.locator("[data-qc-line]").count() == 0
    assert page.locator("[data-qc-chart]").count() == 0
    closed = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    _open_both(page)
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    opened = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    bars = page.locator("[data-qc-chart] rect[data-bar]").count()
    print(f"\nDOM elements on /v2/qc at 96 samples: {closed} with the charts and technical "
          f"statistics closed, {opened} with both open ({bars} bars); {_load1()}; {_uptime()}")
    assert closed <= DOM_CLOSED_BUDGET
    assert opened <= DOM_OPEN_BUDGET


# Records each text of the stage strip's classified count with the time (ms
# since the epoch) it appeared.
WATCH_STRIP = """() => {
    const seen = []
    window.__nmStrip = seen
    const note = () => {
        const el = document.querySelector('.nm-qc-page [data-qc-slot=classified] .nm-qc-count')
        const text = el === null ? null : el.textContent
        if (seen.length === 0 || seen[seen.length - 1][1] !== text) seen.push([Date.now(), text])
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""

LATENCY_ROUNDS = 5


def test_a_report_change_reaches_the_stage_strip_within_3_s(live_server, page, dataset_clear):
    """A settled report reaches the stage strip within 3 s during a run.

    The method of test_v2_dashboard_remainder.test_a_report_change_reaches_the_tiles_within_3_s:
    the report's mtime is set 2 s in the past, past the loaders' stability
    window, so what is measured is hub tick, results.changed, refetch of
    /qc, redraw; from the write to the new classified count of the strip
    on screen (a MutationObserver records when each text appeared). Five
    rounds, each a different count.
    """
    server = live_server(dataset_clear, running=True)
    page.goto(server + "/v2/qc")
    view = _qc_ready(page, server)
    page.evaluate(WATCH_STRIP)
    sample = dataset_clear.samples[0]
    before = view["stage"]["classified"]["count_text"]
    elapsed = []
    for i in range(LATENCY_ROUNDS):
        report = kraken_report([(562, "Escherichia coli", 31_000 + 1_000 * i),
                                (1280, "Staphylococcus aureus", 9_000)], unclassified=7_000)
        written = _write_report(dataset_clear.results_dir, sample, report, age_s=2.0)
        after = wait_until(lambda: (lambda t: t if t != before else None)(
            server.get_json("/api/v1/qc")["view"]["stage"]["classified"]["count_text"]), 15,
            "the API to count the new report")
        wait_until(lambda: any(t == after for _at, t in page.evaluate("window.__nmStrip")), 15,
                   "the strip to show the new count")
        shown_at = next(at for at, t in page.evaluate("window.__nmStrip") if t == after) / 1000.0
        elapsed.append(shown_at - written)
        before = after
    print(f"\nreport-to-stage-strip latency (settled report, small tree, run active), s: "
          f"{_spread(elapsed)}; {_load1()}; {_uptime()}")
    check_budget(max(elapsed) <= LATENCY_BOUND_S, elapsed)


# From the click on a sort control to the first row of the table naming
# `expected`; null after 5 s.
TIMED_SORT = """async ([el, expected]) => {
    const first = () => {
        const cell = document.querySelector('.nm-qc-page .nm-qc-st-table tbody tr .nm-qc-st-name')
        return cell === null ? null : cell.textContent
    }
    const started = performance.now()
    el.click()
    while (first() !== expected) {
        if (performance.now() - started > 5000) return null
        await new Promise((resolve) => setTimeout(resolve, 0))
    }
    return performance.now() - started
}"""


def _sorted_first(rows, key, direction):
    if direction is None:
        return rows[0]["display_name"]
    measured = [r for r in rows if key(r) is not None]
    return sorted(measured, key=key, reverse=direction == "descending")[0]["display_name"]


def test_sort_redraws_within_100_ms_without_a_request(qc_scale_server, page):
    page.goto(qc_scale_server + "/v2/qc")
    _qc_ready(page, qc_scale_server)
    rows = qc_scale_server.get_json("/api/v1/qc/samples")["table"]["rows"]
    _expect()(page.locator(f"{PAGE} .nm-qc-st-table tbody tr")).to_have_count(25)
    page.wait_for_timeout(1000)            # the first events' refetches are over
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/api/v1/" in r.url and not r.url.endswith(
        ("/api/v1/events", "/api/v1/health")) else None)
    # The cumulative classification rate: ascending, descending, the order sent; twice.
    control = page.locator(f"{PAGE} .nm-qc-st-table thead tr").nth(1).locator("th").nth(1).locator("button")
    rate = lambda r: r["rate_cumul"]["value"]  # noqa: E731
    timings = []
    first_cell = page.locator(f"{PAGE} .nm-qc-st-table tbody tr .nm-qc-st-name").first
    previous = first_cell.text_content()
    for direction in ("ascending", "descending", None) * 2:
        expected = _sorted_first(rows, rate, direction)
        # A step whose first row does not change would be timed as done at once.
        assert expected != previous, f"the first row stays {expected} ({direction})"
        ms = page.evaluate(TIMED_SORT, [control.element_handle(), expected])
        assert ms is not None, f"the first row never became {expected} ({direction})"
        timings.append(ms)
        previous = expected
    page.wait_for_timeout(500)             # a request made by a sort would be sent by now
    print(f"\nsort click to redraw at 96 samples, ms: {_spread(timings)}; requests meanwhile: "
          f"{sent}; {_load1()}; {_uptime()}")
    assert sent == [], sent
    check_budget(max(timings) <= SORT_BUDGET_MS, timings)


def test_payload_budgets_in_the_browser(qc_scale_server, page):
    page.goto(qc_scale_server + f"/v2/qc?sample={PER_SAMPLE}")
    expect = _expect()
    one = qc_scale_server.get_json(f"/api/v1/samples/{PER_SAMPLE}/qc")["view"]
    assert one["state"] == "ok", one
    expect(page.locator(f"{PAGE} [data-qc-slot=raw] .nm-qc-count")).to_have_text(
        one["stage"]["raw"]["count_text"])
    page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
    expect(page.locator("[data-qc-chart]")).to_have_count(4)
    wanted = ("/api/v1/qc/samples", "/api/v1/qc/charts", f"/api/v1/samples/{PER_SAMPLE}/qc")
    sizes = wait_until(lambda: (lambda s: s if all(s.get(p) for p in wanted) else None)(
        page.evaluate(BODY_SIZES)), 15, "the three responses in the resource timing")
    print(f"\nbody bytes in the browser at 96 samples (decoded, resource timing): "
          f"/qc/samples {sizes[wanted[0]]}, /qc/charts {sizes[wanted[1]]}, "
          f"/samples/{PER_SAMPLE}/qc {sizes[wanted[2]]}; {_load1()}")
    assert sizes[wanted[0]] <= TABLE_BUDGET
    assert sizes[wanted[1]] <= CHARTS_BUDGET
    assert sizes[wanted[2]] <= SAMPLE_VIEW_BUDGET


# Twenty warm requests of one sample's view from the page, each timed from
# the browser's resource timing (requestStart to responseEnd, the server's
# answer without connection set-up) and as fetch() wall time.
TIMED_FETCHES = """async (url) => {
    await (await fetch(url)).text()          // warm-up
    const wall = []
    for (let i = 0; i < 20; i++) {
        const started = performance.now()
        await (await fetch(url, {cache: 'no-store'})).text()
        wall.push(performance.now() - started)
    }
    const timed = performance.getEntriesByType('resource')
        .filter((e) => new URL(e.name).pathname === new URL(url, location.href).pathname)
        .slice(-20).map((e) => e.responseEnd - e.requestStart)
    return {wall, timed}
}"""


def test_warm_per_sample_request_time_in_the_browser(qc_scale_server, page):
    """The wall time of a warm GET /samples/{sample}/qc at 96 samples, as the
    browser sees it. Recorded with the load average, not asserted: under
    pytest-xdist the time measures the other workers too. The budget (5 ms)
    is checked serially by scripts/perf/qc_request_time.py --check."""
    page.goto(qc_scale_server + f"/v2/qc?sample={PER_SAMPLE}")
    _expect()(page.get_by_role("region", name="Base Quality")).to_be_visible()
    out = page.evaluate(TIMED_FETCHES, f"/api/v1/samples/{PER_SAMPLE}/qc")
    print(f"\nwarm GET /samples/{PER_SAMPLE}/qc at 96 samples, in the browser, ms: "
          f"fetch wall {_spread(out['wall'])}; resource timing request-to-end "
          f"{_spread(out['timed'])}; {_load1()}; {_uptime()}")
    assert len(out["wall"]) == 20


def test_requests_per_run_status_on_the_qc_page(live_server, page, dataset_with_detection):
    """What one run.status event costs the QC page: one read of each query it
    marks stale (the run status and the selected view), none of the Sample
    Breakdown or the charts. Requests are counted for 2 s after each of three
    status changes the hub is woken for, with the charts open."""
    server = live_server(dataset_with_detection, running=True)
    page.goto(server + "/v2/qc")
    _qc_ready(page, server)
    page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
    _expect()(page.locator("[data-qc-chart]")).to_have_count(4)
    page.wait_for_timeout(2000)        # the first events' refetches are over
    sent = []
    page.on("request", lambda r: sent.append(re.sub(r"^https?://[^/]+", "", r.url).split("?")[0])
            if "/api/v1/" in r.url and not r.url.endswith(("/api/v1/events", "/api/v1/health")) else None)
    rounds = []
    for i in range(3):
        sent.clear()
        with page.expect_request(lambda r: r.url.endswith("/api/v1/run/status")):
            server.backend.status = {"running": True, "files_processed": 10 + i}
            server.hub.wake()
        page.wait_for_timeout(2000)
        rounds.append(Counter(sent))
    print(f"\nAPI requests per run.status on /v2/qc (3 rounds): "
          f"{[dict(sorted(r.items())) for r in rounds]}; {_load1()}")
    for r in rounds:
        assert set(r) >= RUN_STATUS_REFETCH, r
        assert all(n <= 2 for n in r.values()), r
        assert not set(r) & NOT_ON_RUN_STATUS, r


def test_export_link_downloads_csv(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/qc")
    _qc_ready(page, server)
    link = page.get_by_role("link", name="Export QC Report")
    assert link.get_attribute("href") == "/api/v1/qc/export"
    with page.expect_download() as info:
        link.click()
    download = info.value
    text = open(download.path(), encoding="utf-8").read()
    expected = server.get_bytes("/api/v1/qc/export").decode("utf-8")
    print(f"\nExport QC Report: {download.suggested_filename}, {len(text.splitlines())} lines")
    assert download.suggested_filename == "qc_report_all_samples.csv"
    assert text.startswith("sample,metric,value,text\n"), text[:80]
    assert text == expected
