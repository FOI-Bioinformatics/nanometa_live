"""The Organisms page at /v2/organisms against a live server, in headless Chromium.

What the page shows is compared with what the API answered for the same
state. The working budgets (response size, DOM elements, filter redraw time,
report-to-screen time) are measured on a generated tree of 4 samples with
about 3,100 species per report and a 129-entry watchlist, 25 of which are
present (``dataset_3100_taxa``); every timing is printed with ``uptime``,
because this machine is often loaded by other work.

The DOM budget is for the page with its lists closed: each open not-detected
card costs about 23 elements, so the open list would pass 3,500 elements at
about 134 not-detected entries (a known limit, recorded by Task 12).
"""

import csv
import io
import json
import statistics
import subprocess
from urllib.request import urlopen

import pytest

from tests.test_api_organisms import PAYLOAD_BUDGET_BYTES

from .conftest import _same_origin, kraken_report, new_context
from .test_v2_dashboard import _write_report, wait_until
from .budgets import check_budget

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
PAGE = ".nm-org-page"
SUMMARY = "Organism Analysis Summary"
LATENCY_BOUND_S = 3.0
FILTER_BUDGET_MS = 100
DOM_BUDGET = 3_500


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _uptime() -> str:
    return subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip()


def _open_organisms(page, server, query: str = ""):
    page.goto(server + "/v2/organisms" + query)
    _expect()(page.get_by_role("heading", name=SUMMARY)).to_be_visible()


def _tile(page, label: str):
    """The text of one summary tile."""
    return page.locator(f"{PAGE} .nm-org-tile", has=page.locator("dt", has_text=label)).locator("dd")


def test_page_shows_the_selected_sample(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    expect = _expect()
    _open_organisms(page, server)
    everything = server.get_json("/api/v1/organisms")["view"]
    assert everything["state"] == "ok", everything["state"]
    expect(_tile(page, "Organisms Found")).to_have_text(f"{everything['organisms_found']:,}")
    expect(_tile(page, "DNA Sequences Analyzed")).to_have_text(f"{everything['total_reads']:,}")
    # A barcode through the selector: the URL carries it and the page follows.
    names = server.get_json("/api/v1/samples")["samples"]
    target = names[2]
    select = page.locator('input[aria-label="Sample"]')
    select.click()
    option = page.locator(f'[data-combobox-option][value="{target["name"]}"]')
    expect(option).to_be_visible()
    option.click()
    expect(select).to_have_value(target["display_name"])
    assert f"sample={target['name']}" in page.url, page.url
    one = server.get_json(f"/api/v1/samples/{target['name']}/organisms")["view"]
    assert one["sample"] == target["name"], one["sample"]
    expect(_tile(page, "Organisms Found")).to_have_text(f"{one['organisms_found']:,}")
    expect(_tile(page, "DNA Sequences Analyzed")).to_have_text(f"{one['total_reads']:,}")
    # A reload keeps the sample: the URL is the state.
    page.reload()
    expect(page.get_by_role("heading", name=SUMMARY)).to_be_visible()
    expect(_tile(page, "DNA Sequences Analyzed")).to_have_text(f"{one['total_reads']:,}")
    assert f"sample={target['name']}" in page.url


# The page's text shows this organism once a report that holds it is read.
WATCH_NAME = """(name) => {
    const seen = []
    window.__nmSeen = seen
    const note = () => {
        const el = document.querySelector('.nm-org-page')
        const has = el !== null && el.textContent.includes(name)
        if (has && seen.length === 0) seen.push(Date.now())
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""

DETECTION_REPORT = kraken_report([(1392, "Bacillus anthracis", 500),
                                  (562, "Escherichia coli", 20_000)],
                                 unclassified=4_000)


def test_a_report_change_reaches_the_page_within_3_s(live_server, page, dataset_clear):
    """A settled report reaches the Organisms page within 3 s during a run.

    The method of test_v2_dashboard.test_a_changed_report_reaches_the_screen_within_3_s:
    the report's mtime is set 2 s in the past (past the loaders' stability
    window), so what is measured is the path hub tick, event, refetch, redraw.
    """
    server = live_server(dataset_clear, running=True)
    _open_organisms(page, server)
    assert "Bacillus anthracis" not in page.locator(PAGE).inner_text()
    page.evaluate(WATCH_NAME, "Bacillus anthracis")
    assert page.evaluate("window.__nmSeen") == []
    written = _write_report(dataset_clear.results_dir, "barcode04", DETECTION_REPORT, age_s=2.0)
    wait_until(lambda: any(o["name"] == "Bacillus anthracis" and o["detected"]
                           for o in server.get_json("/api/v1/organisms")["view"]["watched"]),
               15, "the API to report the organism")
    # Polled with evaluate, which the page's content security policy does not govern
    # (wait_for_function evaluates a string in the page and was refused in one run of three).
    wait_until(lambda: page.evaluate("window.__nmSeen.length") > 0, 15, "the page to show the organism")
    shown_at = page.evaluate("window.__nmSeen[0]") / 1000.0
    elapsed = shown_at - written
    print(f"\nreport-to-page latency (settled report, Organisms page): {elapsed:.3f} s; {_uptime()}")
    check_budget(elapsed <= LATENCY_BOUND_S, (
        f"the page showed the organism {elapsed:.3f} s after the report was written"))


# Everything the results of the page draw: the count, the first and last
# table rows, the number of cards and rows. Not the controls' own values, so
# that the echo of a typed number is not mistaken for the redraw.
SIGNATURE = """window.__nmSignature = () => {
    const text = (el) => (el === null ? '' : el.textContent)
    const rows = [...document.querySelectorAll('.nm-org-table tbody tr')]
    return JSON.stringify([
        text(document.querySelector('.nm-org-results .nm-org-count-badge')),
        rows.length, text(rows[0] || null), text(rows[rows.length - 1] || null),
        document.querySelectorAll('.nm-org-top li.nm-org-card').length,
        text(document.querySelector('.nm-org-pager')),
    ])
}"""

# One change of one control, in the page, from the event to the task after the frame that paints it
# after the DOM shows a different result.
CHANGE = """async ({kind, label, value}) => {
    const signature = window.__nmSignature
    const before = signature()
    let control
    if (kind === 'checkbox') {
        control = [...document.querySelectorAll('.nm-org-ranks label')]
            .find((l) => l.textContent.trim() === label).querySelector('input')
    } else if (kind === 'number') {
        control = [...document.querySelectorAll('.nm-org-field')]
            .find((f) => f.querySelector('label') && f.querySelector('label').textContent.includes(label))
            .querySelector('input')
    } else {
        control = [...document.querySelectorAll('.nm-org-filters button')]
            .find((b) => b.textContent.trim() === label)
    }
    // The clock stops after the frame that paints the change: a frame callback
    // runs before layout and paint, and a task queued inside it runs after them.
    const painted = () => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)))
    const changed = new Promise((resolve) => {
        const check = () => { if (signature() !== before) { observer.disconnect(); resolve(true) } }
        const observer = new MutationObserver(check)
        observer.observe(document.body, {childList: true, subtree: true, characterData: true})
        setTimeout(() => { observer.disconnect(); resolve(false) }, 3000)
    })
    const started = performance.now()
    if (kind === 'number') {
        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
        set.call(control, String(value))
        control.dispatchEvent(new Event('input', {bubbles: true}))
    } else {
        control.click()
    }
    if (!(await changed)) return null
    await painted()
    return performance.now() - started
}"""

CHANGES = [
    ("number", "Show Top", 20), ("number", "Show Top", 50),
    ("checkbox", "Genus", None), ("checkbox", "Genus", None),
    ("checkbox", "Family", None), ("checkbox", "Family", None),
    ("number", "Minimum", 5), ("number", "Minimum", 0),
    ("number", "Show Top", 100), ("button", "Reset", None),
]


def test_filter_change_is_local_and_fast(live_server, page, dataset_3100_taxa):
    server = live_server(dataset_3100_taxa)
    _open_organisms(page, server, "?sample=barcode01&min=0&top=10")
    page.wait_for_timeout(1500)   # the first events' refetches are over (the event stream never idles)
    page.evaluate(SIGNATURE)
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url else None)
    samples_ms, failed = [], []
    for kind, label, value in CHANGES:
        ms = page.evaluate(CHANGE, {"kind": kind, "label": label, "value": value})
        if ms is None:
            failed.append((kind, label, value))
        else:
            samples_ms.append(ms)
        page.wait_for_timeout(200)
    print(f"\nten filter changes, input event to the end of the frame that paints the redraw (ms): "
          f"{[round(m, 1) for m in samples_ms]}; min {min(samples_ms):.1f}, "
          f"median {statistics.median(samples_ms):.1f}, max {max(samples_ms):.1f}; {_uptime()}")
    assert failed == [], f"no redraw within 3 s for {failed}"
    assert requests == [], f"requests during the filter changes: {requests}"
    assert len(samples_ms) == 10
    check_budget(max(samples_ms) <= FILTER_BUDGET_MS, samples_ms)


def test_dom_budget_with_lists_closed(live_server, page, dataset_3100_taxa):
    server = live_server(dataset_3100_taxa)
    _open_organisms(page, server, "?sample=barcode01")
    expect = _expect()
    toggle = page.get_by_role("button", name="Not Detected (104)")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    page.wait_for_timeout(1500)
    count = page.evaluate("document.querySelectorAll('*').length")
    print(f"\nDOM elements on /v2/organisms, 3,100 taxa, lists closed: {count}; {_uptime()}")
    assert count <= DOM_BUDGET
    assert page.locator(f"{PAGE} li.nm-org-card[data-undetected]").count() == 0
    toggle.click()
    expect(page.locator(f"{PAGE} li.nm-org-card[data-undetected]")).to_have_count(104)
    opened = page.evaluate("document.querySelectorAll('*').length")
    print(f"DOM elements with the not-detected list open: {opened}")


def test_payload_budget(live_server, dataset_3100_taxa):
    server = live_server(dataset_3100_taxa)
    sizes = {}
    for sample in dataset_3100_taxa.samples:
        with urlopen(f"{server}/api/v1/samples/{sample}/organisms", timeout=30) as response:
            body = response.read()
            encoding = response.headers.get("Content-Encoding")
        sizes[sample] = len(body)
        view = json.loads(body)["view"]
        assert view["state"] == "ok"
        assert len(view["watched"]) == 129 and view["watched_total"] == 129, len(view["watched"])
        assert view["watched_detected"] == 25 and sum(w["detected"] for w in view["watched"]) == 25
    print(f"\nGET /samples/<sample>/organisms body bytes as sent: {sizes}; "
          f"Content-Encoding: {encoding}; {_uptime()}")
    assert max(sizes.values()) <= PAYLOAD_BUDGET_BYTES, sizes


def test_unknown_sample_in_the_url_says_so(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/organisms?sample=nope")
    expect = _expect()
    expect(page.locator(".nm-org-unknown p")).to_have_text('No sample named "nope" in the current results.')
    link = page.get_by_role("link", name="Show All Samples")
    expect(link).to_be_visible()
    link.click()
    expect(page.get_by_role("heading", name=SUMMARY)).to_be_visible()
    assert "sample=" not in page.url, page.url


def test_export_downloads_what_the_page_shows(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    sample = dataset_with_detection.samples[0]
    _open_organisms(page, server, f"?sample={sample}")
    expect = _expect()
    rows = page.locator(f"{PAGE} .nm-org-table tbody tr")
    expect(rows.first).to_be_visible()
    table = [(r.locator("td").nth(0).inner_text(), r.locator("td").nth(2).inner_text().replace(",", ""))
             for r in rows.all()]
    shown = int(page.locator(".nm-org-results .nm-org-count-badge").first.inner_text())
    assert 0 < len(table) <= 25 and len(table) == min(shown, 25), (len(table), shown)
    page.get_by_role("button", name="Export").click()
    with page.expect_download() as download:
        page.get_by_role("link", name="Export Data (CSV)").click()
    path = download.value.path()
    assert download.value.suggested_filename.endswith(".csv"), download.value.suggested_filename
    text = open(path, encoding="utf-8-sig").read()
    records = list(csv.DictReader(io.StringIO(text)))
    assert records, text[:200]
    columns = list(records[0])
    print(f"\nCSV columns: {columns}; {len(records)} rows; table rows on page {len(table)} of {shown}")
    name_col = next(c for c in columns if "name" in c.lower() or "organism" in c.lower())
    reads_col = next(c for c in columns if "read" in c.lower() or "sequences" in c.lower())
    exported = [(r[name_col].strip(), r[reads_col].replace(",", "").strip()) for r in records]
    assert len(records) == shown, (len(records), shown)
    assert exported[:len(table)] == table, (exported[:len(table)], table)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_no_external_requests_and_no_axe_violations(live_server, browser, run_axe, scheme,
                                                    dataset_3100_taxa):
    server = live_server(dataset_3100_taxa)
    context = new_context(browser, scheme)
    external = []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, {server.origin})
                else external.append(r.url))
        _open_organisms(page, server, "?sample=barcode01")
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        closed = run_axe(page)
        # The watched cards and the not-detected list, opened, are part of the page too.
        page.get_by_role("button", name="Not Detected (104)").click()
        opened = run_axe(page)
        page.get_by_role("button", name="Export").click()
        menu = run_axe(page)
    finally:
        context.close()
    for name, found in (("closed", closed), ("lists open", opened), ("export menu", menu)):
        print(f"\naxe Organisms {scheme} {name}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in found)
            or "no violations"))
    assert external == []
    assert closed == [] and opened == [] and menu == [], json.dumps(
        [[v["id"], v["impact"], [n["target"] for n in v["nodes"][:3]]]
         for v in closed + opened + menu])
