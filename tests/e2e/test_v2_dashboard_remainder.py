"""The rest of the Dashboard at /v2 (figures, sample table, general alerts)
and the Pathogen Report dialog, against a live server, in headless Chromium.

What the page shows is compared with what the API answered for the same
state. The working budgets are measured on the 96-barcode tree with 129
watched hits (``dataset_96x129``) and the latency on the small tree; every
timing is printed with ``uptime``, because this machine is often loaded by
other work.
"""

import json
import re
import subprocess
from collections import Counter

import pytest

from .conftest import SCALE_HITS, SCALE_SAMPLES, WATCHED, browser_name, kraken_report
from .test_v2_dashboard import _write_report, wait_until
from .budgets import check_budget

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 30_000
BANNER = ".nm-dashboard section.nm-verdict"
DIALOG = "[role=dialog].nm-report-print"
DOM_BUDGET = 3_000
SAMPLE_TABLE_BUDGET = 64_000
REPORT_BUDGET = 32_000
NOTICES_BUDGET = 16_000
LATENCY_BOUND_S = 3.0
# A run.status event refetches the run status and, of the queries the
# Dashboard holds, the figures and the general alerts (frontend/src/api/events.ts).
RUN_STATUS_REFETCH = {"/api/v1/run/status", "/api/v1/dashboard", "/api/v1/run/notices"}


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _uptime() -> str:
    return subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _tile_value(page, label: str):
    return page.locator(".nm-dashboard .nm-tile", has=page.locator(
        ".nm-tile-label", has_text=re.compile(f"^{re.escape(label)}$"))).locator(".nm-tile-value")


def open_dashboard(page, server, path: str = "/v2/"):
    """Open the Dashboard and wait until its figures, table and alerts are drawn."""
    page.goto(server + path)
    expect = _expect()
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    expect(page.locator(f"{BANNER} h2.nm-verdict-title")).to_have_text(verdict["title"])
    expect(page.locator(".nm-dashboard .nm-st-table tbody tr").first).to_be_visible()
    expect(_tile_value(page, "Sequences Analyzed")).to_be_visible()
    expect(page.locator(".nm-dashboard .nm-notice-heading, .nm-dashboard .nm-notice-empty").first).to_be_visible()
    return verdict


def _card(page, name: str):
    return page.locator(".nm-dashboard li.nm-card", has=page.locator(
        ".nm-card-organism", has_text=re.compile(f"^{re.escape(name)}")))


# --------------------------------------------------------------------------- #
# Scale
# --------------------------------------------------------------------------- #

@pytest.fixture
def scale_server(live_server, dataset_96x129):
    server = live_server(dataset_96x129)
    assert server.get_json("/api/v1/alerts")["panel"]["total"] == SCALE_HITS
    assert len(server.get_json("/api/v1/dashboard/samples")["rows"]) == SCALE_SAMPLES
    return server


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


def test_dashboard_dom_budget_at_96(scale_server, page):
    open_dashboard(page, scale_server)
    expect = _expect()
    # Settled: every part drawn from its answer (no skeleton left), the alert
    # panel at its cap, the sample table's first page full and counting all
    # 96 samples; then the count must hold still for one second.
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    expect(page.locator(".nm-dashboard li.nm-card")).to_have_count(
        len(scale_server.get_json("/api/v1/alerts")["panel"]["cards"]))
    expect(page.locator(".nm-dashboard .nm-st-table tbody tr")).to_have_count(25)
    expect(page.locator(".nm-dashboard .nm-st-count")).to_have_text(f"{SCALE_SAMPLES} samples")
    assert page.locator("[role=dialog]").count() == 0
    count = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    rows = page.locator(".nm-dashboard .nm-st-table tbody tr").count()
    cards = page.locator(".nm-dashboard li.nm-card").count()
    print(f"\nDOM elements on the Dashboard, 96 samples, 129 hits, dialog closed: {count} "
          f"({cards} alert cards, {rows} sample table rows); {_uptime()}")
    assert count <= DOM_BUDGET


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


def test_payload_budgets_in_the_browser(scale_server, page):
    report_route = re.compile(r"^/api/v1/alerts/\d+/report$")
    open_dashboard(page, scale_server)
    page.locator(".nm-dashboard li.nm-card .nm-card-report").first.click()
    _expect()(page.locator(f"{DIALOG} .nm-report-name")).to_be_visible()
    sizes = wait_until(lambda: (lambda s: s if any(report_route.match(p) for p in s) else None)(
        page.evaluate(BODY_SIZES)), 15, "the report's response in the resource timing")
    report = max(v for p, v in sizes.items() if report_route.match(p))
    print(f"\nbody bytes in the browser at 96 samples (decoded, resource timing): "
          f"/dashboard/samples {sizes.get('/api/v1/dashboard/samples')}, "
          f"/run/notices {sizes.get('/api/v1/run/notices')}, report {report}; {_uptime()}")
    assert 0 < sizes["/api/v1/dashboard/samples"] <= SAMPLE_TABLE_BUDGET
    assert 0 < sizes["/api/v1/run/notices"] <= NOTICES_BUDGET
    assert 0 < report <= REPORT_BUDGET


# --------------------------------------------------------------------------- #
# The sample table and the figures
# --------------------------------------------------------------------------- #

def test_sample_table_selection_sets_the_url(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    open_dashboard(page, server)
    expect = _expect()
    rows = server.get_json("/api/v1/dashboard/samples")["rows"]
    target = rows[3]
    table = page.locator(".nm-dashboard .nm-st-table")
    table.locator("tbody tr", has=page.locator(".nm-st-name", has_text=re.compile(
        f"^{re.escape(target['display_name'])}$"))).locator(".nm-st-select").click()
    expect(page).to_have_url(re.compile(r"[?&]sample=" + re.escape(target["sample"]) + r"(&|$)"))
    expect(table.locator("tbody tr[aria-current=true] .nm-st-name")).to_have_text(target["display_name"])
    # The figures follow the selection; the top bar's selector shows it.
    one = server.get_json(f"/api/v1/samples/{target['sample']}/dashboard")["view"]
    assert one["state"] == "ok", one
    expect(_tile_value(page, "Sequences Analyzed")).to_have_text(f"{one['sequences_analysed']:,}")
    expect(_tile_value(page, "Organisms Found")).to_have_text(f"{one['organisms_found']:,}")
    expect(page.locator('input[aria-label="Sample"]')).to_have_value(target["display_name"])
    # The selection is the URL: a reload keeps it.
    page.reload()
    expect(table.locator("tbody tr[aria-current=true] .nm-st-name")).to_have_text(target["display_name"])
    expect(_tile_value(page, "Sequences Analyzed")).to_have_text(f"{one['sequences_analysed']:,}")


# Records each text of the Sequences Analyzed figure with the time (ms since
# the epoch) it appeared.
WATCH_TILE = """() => {
    const seen = []
    window.__nmTile = seen
    const note = () => {
        const tile = [...document.querySelectorAll('.nm-dashboard .nm-tile')]
            .find((t) => (t.querySelector('.nm-tile-label') || {}).textContent === 'Sequences Analyzed')
        const value = tile === undefined ? null : tile.querySelector('.nm-tile-value').textContent
        if (seen.length === 0 || seen[seen.length - 1][1] !== value) seen.push([Date.now(), value])
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""

NEW_REPORT = kraken_report([(562, "Escherichia coli", 31_000), (1280, "Staphylococcus aureus", 9_000)],
                           unclassified=7_000)


def test_a_report_change_reaches_the_tiles_within_3_s(live_server, page, dataset_clear):
    """A settled report reaches the figures within 3 s during a run.

    The method of test_v2_dashboard.test_a_changed_report_reaches_the_screen_within_3_s:
    the report's mtime is set 2 s in the past, past the loaders' stability
    window, so what is measured is hub tick, event, refetch of /dashboard,
    redraw; from the write to the new number of Sequences Analyzed on screen.
    """
    server = live_server(dataset_clear, running=True)
    open_dashboard(page, server)
    before = server.get_json("/api/v1/dashboard")["view"]["sequences_analysed"]
    page.evaluate(WATCH_TILE)
    seen = page.evaluate("window.__nmTile.map((t) => t[1])")
    assert [_digits(t or "") for t in seen] == [str(before)], seen
    written = _write_report(dataset_clear.results_dir, "barcode04", NEW_REPORT, age_s=2.0)
    after = wait_until(lambda: (lambda n: n if n != before else None)(
        server.get_json("/api/v1/dashboard")["view"]["sequences_analysed"]), 15,
        "the API to count the new report")
    wait_until(lambda: any(_digits(t or "") == str(after)
                           for _at, t in page.evaluate("window.__nmTile")), 15,
               "the figure to show the new count")
    shown_at = next(at for at, t in page.evaluate("window.__nmTile") if _digits(t or "") == str(after)) / 1000.0
    elapsed = shown_at - written
    print(f"\nreport-to-figures latency (settled report): {elapsed:.3f} s "
          f"({before:,} -> {after:,} sequences); {_uptime()}")
    check_budget(elapsed <= LATENCY_BOUND_S, (
        f"the figure showed the new count {elapsed:.3f} s after the report was written"))


def test_requests_per_run_status_event(live_server, page, dataset_with_detection):
    """What one run.status event costs the Dashboard: one read of each query it marks stale.

    During a run the hub publishes run.status about every tick; this is the
    measurement of what each costs. Requests are counted for 2 s after one
    status change the hub is woken for.
    """
    server = live_server(dataset_with_detection, running=True)
    open_dashboard(page, server)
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
    print(f"\nAPI requests per run.status on the Dashboard (3 rounds): "
          f"{[dict(sorted(r.items())) for r in rounds]}; {_uptime()}")
    for r in rounds:
        assert set(r) >= RUN_STATUS_REFETCH, r
        # A results change in the same window may add its own reads; none is per card or per sample.
        assert all(n <= 2 for n in r.values()), r
        assert not [p for p in r if re.match(r"^/api/v1/(alerts|samples)/[^/]+/", p)], r


# --------------------------------------------------------------------------- #
# The Pathogen Report dialog
# --------------------------------------------------------------------------- #

REPORT_FIELDS = ("name", "common_name", "threat_label", "category", "bsl", "reads", "abundance_text",
                 "read_support", "read_support_label", "shown_taxid", "action", "references")


def _dialog_text(page) -> dict:
    """What the open dialog shows, by part, without the time it was generated."""
    d = page.locator(DIALOG)
    _expect()(d.locator(".nm-report-name")).to_be_visible()
    return page.evaluate("""(sel) => {
        const d = document.querySelector(sel)
        const text = (q) => { const el = d.querySelector(q); return el === null ? null : el.textContent.trim() }
        return {
            name: text('.nm-report-name'),
            threat: text('.nm-report-threat strong'),
            reads: text('.nm-report-count'),
            details: [...d.querySelectorAll('.nm-report-details > div')].map((x) => x.textContent.trim()),
            action: text('.nm-report-action p'),
            references: [...d.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')),
        }
    }""", DIALOG)


def test_report_dialog_from_both_surfaces_agrees(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    expect = _expect()
    open_dashboard(page, server)
    card = next(c for c in server.get_json("/api/v1/alerts")["panel"]["cards"] if c["name"] == WATCHED)
    _card(page, WATCHED).locator(".nm-card-report").click()
    expect(page).to_have_url(re.compile(r"[?&]report=alert(:|%3A)" + str(card["report_key"]) + r"(&|$)"))
    from_alert = _dialog_text(page)
    api_alert = server.get_json(f"/api/v1/alerts/{card['report_key']}/report")["report"]
    page.get_by_role("button", name="Close").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    assert "report=" not in page.url, page.url

    page.goto(server + "/v2/organisms")
    watched = next(w for w in server.get_json("/api/v1/organisms")["view"]["watched"]
                   if w["name"] == WATCHED and w["detected"])
    org_card = page.locator(".nm-org-page li.nm-org-card", has=page.locator(
        ".nm-org-card-name", has_text=re.compile(f"^{re.escape(WATCHED)}$"))).first
    org_card.locator(".nm-org-report").click()
    expect(page).to_have_url(re.compile(r"[?&]report=watched(:|%3A)" + str(watched["entry_key"]) + r"(&|$)"))
    from_watched = _dialog_text(page)
    api_watched = server.get_json(f"/api/v1/watched/{watched['entry_key']}/report")["report"]

    print(f"\nreport from the alert card: {json.dumps(from_alert)}\nfrom the watched card: "
          f"{json.dumps(from_watched)}")
    # The two surfaces open the same organism and say the same about it.
    assert {k: api_alert[k] for k in REPORT_FIELDS} == {k: api_watched[k] for k in REPORT_FIELDS}
    assert from_alert == from_watched
    assert from_alert["name"] == api_alert["name"] == WATCHED
    assert _digits(from_alert["reads"]) == str(api_alert["reads"])
    # A reload keeps the dialog open: the URL is the state.
    page.reload()
    assert _dialog_text(page) == from_watched


def test_report_dialog_prints_its_content(live_server, page, dataset_with_detection):
    """With the dialog open, print media show the report alone; the rest of the page is not printed."""
    server = live_server(dataset_with_detection)
    open_dashboard(page, server)
    _card(page, WATCHED).locator(".nm-card-report").click()
    shown = _dialog_text(page)
    page.emulate_media(media="print")
    printed = page.evaluate("""(sel) => {
        const visible = (el) => {
            if (el === null) return null
            for (let e = el; e !== null; e = e.parentElement) {
                if (getComputedStyle(e).display === 'none') return false
            }
            return getComputedStyle(el).visibility === 'visible'
        }
        const d = document.querySelector(sel)
        return {
            name: visible(d.querySelector('.nm-report-name')),
            details: visible(d.querySelector('.nm-report-details')),
            action: visible(d.querySelector('.nm-report-action')),
            controls: visible(d.querySelector('.nm-report-actions')),
            banner: visible(document.querySelector('.nm-dashboard section.nm-verdict h2')),
            topbar: visible(document.querySelector('header.nm-banner .nm-title')),
            cards: visible(document.querySelector('.nm-dashboard li.nm-card')),
        }
    }""", DIALOG)
    # Playwright makes a PDF in headless Chromium only; the print media
    # checks above hold in every engine.
    pdf = page.pdf(format="A4") if browser_name() == "chromium" else b""
    page.emulate_media(media="screen")
    print(f"\nprint media with the dialog open: {printed}; PDF {len(pdf)} bytes")
    assert printed == {"name": True, "details": True, "action": shown["action"] is not None,
                       "controls": False, "banner": False, "topbar": False, "cards": False}
    if browser_name() == "chromium":
        assert pdf.startswith(b"%PDF")


def test_catalogue_prints_its_example_marks(live_server, page, dataset_with_detection):
    """The catalogue's report examples, in print media, print the example-data marks."""
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/catalogue")
    expect = _expect()
    expect(page.locator("article.nm-cat-entry").first).to_be_visible()
    page.emulate_media(media="print")
    printed = page.evaluate("""() => {
        const shown = (el) => {
            if (el === null) return false
            for (let e = el; e !== null; e = e.parentElement) {
                if (getComputedStyle(e).display === 'none' || getComputedStyle(e).visibility === 'hidden') return false
            }
            return true
        }
        const report = [...document.querySelectorAll('article.nm-cat-entry')]
            .filter((a) => a.id.startsWith('pathogen-report/'))
        return {
            reports: report.length,
            tagged: report.filter((a) => { const t = a.querySelector('.nm-cat-tag'); return t !== null && shown(t) }).length,
            names: report.filter((a) => { const n = a.querySelector('.nm-report-name'); return n !== null && shown(n) }).length,
            group_notice: shown(document.querySelector('[id="pathogen-report"] [data-catalogue-notice=print]')),
            dialog_rule: document.querySelector('.nm-report-print') !== null,
        }
    }""")
    page.emulate_media(media="screen")
    print(f"\ncatalogue in print media: {printed}")
    assert printed["reports"] > 0
    assert printed["tagged"] == printed["reports"]
    assert printed["names"] > 0
    assert printed["group_notice"] is True
    assert printed["dialog_rule"] is False
