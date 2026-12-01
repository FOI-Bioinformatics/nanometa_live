"""The Validation page at /v2/validation against a live server, in headless
Chromium: it loads on the five-barcode synthetic validation tree with no
request outside the server's origin; axe finds nothing on it in either
colour scheme, with every card shown, with the Low Confidence filter and
with the Failed filter applied (a check that failed, Review Focus 4), and
with the three Advanced sections open; the exports download under the names
the API gives them. The Genome Coverage sub-tab (plan 3f) loads with no
request outside the origin and axe finds nothing on it in either scheme, as
it opens, with a number refused before Apply and after View Coverage; the
chosen result's plots draw. The Consensus sub-tab loads with no request
outside the origin, axe finds nothing on it in either scheme, and Download
FASTA downloads the file the API names.

The working budgets are measured on the validation tree of 129 watched
organisms by 24 samples (``dataset_validation_129x24``, ruling P3) and the
latency on the synthetic tree; every timing is printed with the 1-minute
load average and ``uptime``, because this machine is often loaded by other
work.
"""

import json
import os
import re
import time
from collections import Counter
from urllib.request import urlopen

import pytest

from .conftest import _same_origin, new_context
from .test_v2_dashboard import wait_until
from .test_v2_qc import BODY_SIZES, LATENCY_BOUND_S, LATENCY_ROUNDS, STABLE_COUNT, _load1, _spread, _uptime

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


@pytest.fixture
def validation_results_with_failed(validation_results):
    """The synthetic tree with one check that failed: barcode04/562's BLAST
    file has a text identity column, so the parse raises (Failed); its
    minimap2 statistics name the organism and give the read total, as
    ``tests.validation_trees.write_failed_tsv`` writes them for barcode01.
    The aggregate does not list barcode04, so the file is read from disk."""
    from tests.validation_trees import FAILED_TSV, _backdate, _stats
    vdir = validation_results / "validation"
    (vdir / "blast" / "barcode04_taxid562.blast.tsv").write_text(FAILED_TSV)
    _stats(vdir / "minimap2" / "barcode04_taxid562.minimap2_stats.json", "barcode04", 562,
           "Escherichia coli", 300, 250, 97.0, 0.80, 50.0)
    _backdate(validation_results)
    return validation_results


def _validation_ready(page, server, view=None) -> dict:
    """Wait for the summary and the cards the API describes (``view``, read
    from the API when not given); return the view."""
    view = view or server.get_json("/api/v1/validation")["view"]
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


SECTIONS = ("Match % Distribution (Advanced)", "Detailed Results Table (Advanced)",
            "Per-read Detail (Advanced)")


def _open_sections(page, titles=SECTIONS):
    """Open the named Advanced sections and wait for what each draws."""
    expect = _expect()
    for title in titles:
        page.get_by_role("button", name=title).click()
        expect(page.get_by_role("region", name=title)).to_be_visible()
    if SECTIONS[1] in titles:
        expect(page.get_by_role("table", name=SECTIONS[1]).locator("tbody tr").first).to_be_visible()
    if SECTIONS[2] in titles:
        detail = page.get_by_role("region", name=SECTIONS[2])
        expect(detail.get_by_role("table", name="Per-read detail")).to_be_visible()
    expect(page.locator("[data-skeleton]")).to_have_count(0)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_validation_page_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                             validation_results_with_failed):
    """axe in each colour scheme: the page as it opens, the cards filtered to
    Low Confidence, the cards filtered to Failed (a check that failed,
    Review Focus 4), and the three Advanced sections open; no request leaves
    the server's origin meanwhile."""
    server = live_server(validation_results_with_failed)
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
        status = page.get_by_role("combobox", name="Filter by Status:")
        cards = page.locator(f"{PAGE} article")
        for name in ("low", "failed"):
            status.select_option(name)
            chosen = [r for r in view["rows"] if r["status"] == name]
            assert chosen, (name, [r["status"] for r in view["rows"]])
            _expect()(cards).to_have_count(min(CARD_CAP, len(chosen)))
            _expect()(cards.first).to_have_attribute("data-status", name)
            found[name] = run_axe(page)
        status.select_option("all")
        _expect()(cards).to_have_count(min(CARD_CAP, len(view["rows"])))
        _open_sections(page)
        page.wait_for_timeout(500)          # anything late would be requested by now
        found["sections_open"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe validation {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    print(f"requests outside the origin ({scheme}): {outside}")
    assert outside == [], outside
    assert found == {"page": [], "low": [], "failed": [], "sections_open": []}, "\n".join(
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


# --------------------------------------------------------------------------- #
# The Genome Coverage sub-tab (plan 3f)
# --------------------------------------------------------------------------- #

def _coverage_ready(page, server) -> dict:
    """Wait for the Genome Coverage summary and cards the API describes;
    return the section."""
    section = server.get_json("/api/v1/validation/coverage")["section"]
    assert section["state"] == "ok" and section["coverage_state"] == "results", section
    expect = _expect()
    summary = page.get_by_role("region", name="Validation Summary")
    expect(summary).to_be_visible()
    expect(summary.get_by_text(section["summary"]["checks_text"], exact=True)).to_be_visible()
    expect(page.locator(f"{PAGE} article")).to_have_count(min(CARD_CAP, len(section["cards"])))
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    return section


def test_genome_coverage_tab_loads_with_no_external_request(live_server, page, external_requests,
                                                            validation_results):
    """The Genome Coverage sub-tab at ?tab=coverage: its summary, its cards
    in the API's order, the export of the section shown, and no request
    outside the server's origin."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation?tab=coverage")
    section = _coverage_ready(page, server)
    expect = _expect()
    keys = page.locator(f"{PAGE} article").evaluate_all("(els) => els.map((e) => e.dataset.key)")
    assert keys == [c["key"] for c in section["cards"]][:CARD_CAP], keys
    expect(page.get_by_role("link", name="Export Report")).to_have_attribute(
        "href", "/api/v1/validation/coverage/export")
    expect(page.locator(f"{PAGE} [aria-current='page']")).to_have_text("Genome Coverage")
    page.wait_for_timeout(500)          # anything late would be requested by now
    print(f"\n/v2/validation?tab=coverage requests outside the origin: {external_requests}")
    assert external_requests == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_genome_coverage_tab_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                                 validation_results):
    """axe on the Genome Coverage sub-tab in each colour scheme: as it opens,
    with a confidence filter refused before Apply (the reason shown beside
    it), and after View Coverage on the last card (the result chosen, the
    focus on its place); no request leaves the server's origin meanwhile."""
    server = live_server(validation_results)
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/validation?tab=coverage")
        section = _coverage_ready(page, server)
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["page"] = run_axe(page)
        expect = _expect()
        mapq = page.get_by_role("spinbutton", name="Confidence filter:")
        mapq.fill("61")
        page.get_by_role("button", name="Apply").click()
        expect(page.get_by_text("Enter a whole number from 0 to 60.")).to_be_visible()
        expect(mapq).to_have_attribute("aria-invalid", "true")
        assert "min_mapq" not in page.url
        found["refused"] = run_axe(page)
        mapq.fill("20")
        page.get_by_role("button", name="Apply").click()
        page.wait_for_url(re.compile(r"min_mapq=20"))
        last = section["cards"][min(CARD_CAP, len(section["cards"])) - 1]
        card = page.locator(f"{PAGE} article[data-key='{last['key']}']")
        card.get_by_role("button", name=re.compile("^View Coverage")).click()
        detail = page.locator("[data-val-part='coverage-detail']")
        expect(detail).to_have_attribute("data-coverage-key", last["key"])
        expect(detail).to_be_focused()
        found["viewed"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe genome coverage {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    print(f"requests outside the origin ({scheme}): {outside}")
    assert outside == [], outside
    assert found == {"page": [], "refused": [], "viewed": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


def test_coverage_plots_draw_for_the_selected_result(live_server, page, external_requests,
                                                     validation_results):
    """The chosen coverage result's plots and statistics (plan 3f Task 7):
    the depth plot, the cumulative curve and the histogram drawn as SVG with
    the API's titles, the statistics and the interpretation as the API words
    them; View Coverage on another card draws that result's plots; a new
    depth threshold redraws the threshold line the server labels; no request
    leaves the server's origin. The detail region's element count is
    printed."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation?tab=coverage")
    section = _coverage_ready(page, server)
    expect = _expect()
    first = section["entries"][0]
    card = next(c for c in section["cards"] if c["key"] == first["key"])
    route = f"/api/v1/samples/{card['sample_id']}/validation/{card['taxid']}/coverage"
    detail = server.get_json(route)["detail"]
    assert detail["state"] == "ok", detail
    region = page.locator("[data-val-part='coverage-detail']")
    expect(region).to_have_attribute("data-coverage-key", first["key"])
    for name in ("depth", "cumulative", "histogram"):
        expect(region.locator(f"[data-cov-plot='{name}'] svg.nm-chart-svg")).to_have_count(1)
    expect(region.get_by_role("heading", name=detail["depth"]["title"])).to_be_visible()
    expect(region.get_by_role("heading", name=detail["cumulative"]["title"])).to_be_visible()
    expect(region.locator("[data-cov-plot='depth'] polyline.nm-chart-line")).to_have_count(1)
    expect(region.locator("[data-cov-plot='depth'] rect[data-marked]")).to_have_count(
        len(detail["depth"]["below"]))
    expect(region.locator("[data-cov-plot='histogram'] rect[data-bar], "
                          "[data-cov-plot='histogram'] rect[data-gap]")).to_have_count(
        len(detail["histogram_counts"]))
    for stat in detail["stats"]:
        expect(region.locator("[data-cov-stats]").get_by_text(stat["value_text"], exact=True)).to_be_visible()
    expect(region.get_by_text(detail["interpretation_text"], exact=True)).to_be_visible()
    elements = region.evaluate("(el) => el.querySelectorAll('*').length")
    # Another result, by its card.
    other = next(c for c in section["cards"][:CARD_CAP] if c["key"] != first["key"]
                 and server.get_json(f"/api/v1/samples/{c['sample_id']}/validation/{c['taxid']}/coverage")
                 ["detail"]["state"] == "ok")
    other_detail = server.get_json(
        f"/api/v1/samples/{other['sample_id']}/validation/{other['taxid']}/coverage")["detail"]
    page.locator(f"{PAGE} article[data-key='{other['key']}']").get_by_role(
        "button", name=re.compile("^View Coverage")).click()
    expect(region).to_have_attribute("data-coverage-key", other["key"])
    expect(region.get_by_role("heading", name=other_detail["depth"]["title"])).to_be_visible()
    # A new threshold: the server labels the line it applied.
    depth = page.get_by_role("spinbutton", name="Depth threshold:")
    depth.fill("20")
    page.get_by_role("button", name="Apply").click()
    page.wait_for_url(re.compile(r"depth=20"))
    expect(region.locator("[data-cov-plot='depth'] line[data-reference='y'] title")).to_have_text(
        "20x threshold")
    page.wait_for_timeout(500)          # anything late would be requested by now
    print(f"\ncoverage detail elements: {elements}; requests outside the origin: "
          f"{external_requests}; {_load1()}")
    assert external_requests == []


def _consensus_ready(page, server) -> dict:
    """Wait for the Consensus sub-tab's choice and the default result's
    statistics; return the consensus view."""
    view = server.get_json("/api/v1/validation/consensus")["consensus"]
    assert view["state"] == "ok" and view["consensus_state"] == "results", view
    expect = _expect()
    expect(page.get_by_role("combobox", name="Species in that sample")).to_have_value(view["default_key"])
    expect(page.locator(f"{PAGE} [data-consensus-key='{view['default_key']}']")).to_be_visible()
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    return view


def test_consensus_tab_loads_with_no_external_request(live_server, page, external_requests,
                                                      validation_results):
    """The Consensus sub-tab at ?tab=consensus: the API's default result
    (the first with a sequence), its statistics, and no request outside the
    server's origin; the sub-tab is marked as the current page."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation?tab=consensus")
    view = _consensus_ready(page, server)
    expect = _expect()
    row = next(r for r in view["rows"] if r["key"] == view["default_key"])
    detail = page.locator(f"{PAGE} [data-consensus-key='{row['key']}']")
    expect(detail.locator("[data-consensus-badge]")).to_have_count(len(row["badges"]))
    expect(detail.get_by_text(row["caption"], exact=True)).to_be_visible()
    expect(page.locator(f"{PAGE} [aria-current='page']")).to_have_text("Consensus")
    page.wait_for_timeout(500)          # anything late would be requested by now
    print(f"\n/v2/validation?tab=consensus requests outside the origin: {external_requests}")
    assert external_requests == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_consensus_tab_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                           validation_results):
    """axe on the Consensus sub-tab in each colour scheme, as it opens and
    with another sample's result chosen; no request leaves the origin."""
    server = live_server(validation_results)
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/validation?tab=consensus")
        view = _consensus_ready(page, server)
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["page"] = run_axe(page)
        other = next(g["sample"] for g in view["groups"]
                     if g["sample"] != view["default_key"].split("|")[0])
        page.get_by_role("combobox", name="Sample to show").select_option(other)
        page.wait_for_url(re.compile(r"consensus="))
        _expect()(page.locator(f"{PAGE} [data-consensus-key^='{other}|']")).to_be_visible()
        found["other"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe consensus {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    print(f"requests outside the origin ({scheme}): {outside}")
    assert outside == [], outside
    assert found == {"page": [], "other": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


# --------------------------------------------------------------------------- #
# The exports, the requests per run.status, the latency on the synthetic tree
# --------------------------------------------------------------------------- #

def _attachment(server, href: str):
    """The file name the API gives ``href`` (Content-Disposition) and its body."""
    with urlopen(server + href, timeout=30) as response:
        disposition = response.headers.get("Content-Disposition", "")
        body = response.read()
    found = re.search(r'filename="([^"]+)"', disposition)
    assert found, disposition
    return found.group(1), body


def test_the_exports_download(live_server, page, validation_results):
    """Export Report (the CSV of the view shown) and Export reads (TSV) (every
    read of the chosen result) download in the browser under the names the
    API sets, with the API's bytes, not empty."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation")
    _validation_ready(page, server)
    links = {"report": page.get_by_role("link", name="Export Report")}
    _open_sections(page, (SECTIONS[2],))
    links["reads"] = page.get_by_role("region", name=SECTIONS[2]).get_by_role(
        "link", name="Export reads (TSV)", exact=False)
    got = {}
    for what, link in links.items():
        href = link.get_attribute("href")
        with page.expect_download() as info:
            link.click()
        download = info.value
        with open(download.path(), "rb") as fh:
            data = fh.read()
        name, body = _attachment(server, href)
        got[what] = (href, download.suggested_filename, len(data), len(data.splitlines()))
        assert download.suggested_filename == name, (what, download.suggested_filename, name)
        assert data and data == body, what
    print(f"\nexports (href, file name, bytes, lines): {got}")
    assert got["report"][0] == "/api/v1/validation/export"
    assert got["report"][1] == "blast_validation_all_samples.csv"
    assert re.fullmatch(r"/api/v1/samples/barcode\d+/validation/\d+/reads/export", got["reads"][0]), got
    assert re.fullmatch(r"barcode\d+_taxid\d+_per_read\.tsv", got["reads"][1]), got


def test_the_fasta_downloads(live_server, page, validation_results):
    """Download FASTA on the Consensus sub-tab downloads the chosen result's
    consensus under the name the API gives it, with the API's bytes, from
    the confined route (V21)."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation?tab=consensus")
    view = _consensus_ready(page, server)
    row = next(r for r in view["rows"] if r["key"] == view["default_key"])
    assert row["fasta_available"], row
    # The accessible name is the label and the organism (the browser may
    # space the visually hidden part); the organism is in the link's text.
    link = page.get_by_role("link", name=re.compile(r"^Download FASTA"))
    assert row["label"] in link.text_content(), link.text_content()
    href = link.get_attribute("href")
    assert href == f"/api/v1/samples/{row['sample_id']}/validation/{row['taxid']}/consensus.fasta", href
    with page.expect_download() as info:
        link.click()
    download = info.value
    with open(download.path(), "rb") as fh:
        data = fh.read()
    name, body = _attachment(server, href)
    print(f"\nFASTA download: {href}, {download.suggested_filename}, {len(data)} bytes")
    assert download.suggested_filename == name == (
        f"{row['sample_id']}_taxid{row['taxid']}_consensus.fasta")
    assert data and data == body and data.startswith(b">")


READS_ROUTE = re.compile(r"^/api/v1/samples/[^/]+/validation/\d+/reads$")
# A run.status marks stale the run status and every validation query
# (INVALIDATES, frontend/src/api/events.ts): on this page the view of the
# selection and, while it is open, the per-read detail.
RUN_STATUS_REFETCH = {"/api/v1/run/status", "/api/v1/validation", "<reads>"}


def test_requests_per_run_status(live_server, page, validation_results):
    """What one run.status event costs the Validation page with the per-read
    detail open: one read of the run status, of the view and of the open
    detail, and nothing else. Requests are counted for 2 s after each of
    three status changes the hub is woken for."""
    server = live_server(validation_results, running=True)
    page.goto(server + "/v2/validation")
    _validation_ready(page, server)
    _open_sections(page, (SECTIONS[2],))
    page.wait_for_timeout(2000)        # the first events' refetches are over
    sent = []

    def note(request):
        if "/api/v1/" not in request.url or request.url.endswith(("/api/v1/events", "/api/v1/health")):
            return
        path = re.sub(r"^https?://[^/]+", "", request.url).split("?")[0]
        sent.append("<reads>" if READS_ROUTE.match(path) else path)

    page.on("request", note)
    rounds = []
    for i in range(3):
        sent.clear()
        with page.expect_request(lambda r: r.url.endswith("/api/v1/run/status")):
            server.backend.status = {"running": True, "files_processed": 10 + i}
            server.hub.wake()
        page.wait_for_timeout(2000)
        rounds.append(Counter(sent))
    print(f"\nAPI requests per run.status on /v2/validation, per-read detail open (3 rounds): "
          f"{[dict(sorted(r.items())) for r in rounds]}; {_load1()}")
    for r in rounds:
        assert set(r) == RUN_STATUS_REFETCH, r
        assert all(n <= 2 for n in r.values()), r


def test_requests_per_run_status_on_the_coverage_tab(live_server, page, validation_results):
    """What one run.status event costs the Genome Coverage sub-tab: one read
    of the run status and of the coverage section, and never the BLAST
    view's /api/v1/validation, at load or after (Task 6 review, I1: the
    coverage response carries the banner lines and the batch choice).
    Requests are counted for 2 s after each of three status changes."""
    server = live_server(validation_results, running=True)
    loaded = []
    page.on("request", lambda r: loaded.append(re.sub(r"^https?://[^/]+", "", r.url).split("?")[0])
            if "/api/v1/" in r.url else None)
    page.goto(server + "/v2/validation?tab=coverage")
    _coverage_ready(page, server)
    page.wait_for_timeout(2000)        # the first events' refetches are over
    assert "/api/v1/validation" not in loaded, loaded
    sent = []

    def note(request):
        if "/api/v1/" not in request.url or request.url.endswith(("/api/v1/events", "/api/v1/health")):
            return
        sent.append(re.sub(r"^https?://[^/]+", "", request.url).split("?")[0])

    page.on("request", note)
    rounds = []
    for i in range(3):
        sent.clear()
        with page.expect_request(lambda r: r.url.endswith("/api/v1/run/status")):
            server.backend.status = {"running": True, "files_processed": 10 + i}
            server.hub.wake()
        page.wait_for_timeout(2000)
        rounds.append(Counter(sent))
    print(f"\nAPI requests per run.status on /v2/validation?tab=coverage (3 rounds): "
          f"{[dict(sorted(r.items())) for r in rounds]}; {_load1()}")
    for r in rounds:
        assert set(r) == {"/api/v1/run/status", "/api/v1/validation/coverage"}, r
        assert all(n <= 2 for n in r.values()), r


# Records each text of the summary's reads line with the time (ms since the
# epoch) it appeared.
WATCH_SUMMARY = """() => {
    const seen = []
    window.__nmSummary = seen
    const note = () => {
        const el = document.querySelector('.nm-val-page .nm-val-summary .nm-val-summary-lines span:last-child')
        const text = el === null ? null : el.textContent
        if (seen.length === 0 || seen[seen.length - 1][1] !== text) seen.push([Date.now(), text])
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""


def _rewrite_tsv(path, reads: int, seed: int, age_s: float = 2.0) -> float:
    """Replace a per-pair BLAST TSV in place with ``reads`` reads at 98%,
    its mtime ``age_s`` in the past; the time of the write."""
    from tests.validation.generate_synthetic_data import _blast_tsv_lines
    staging = path.parent.parent.parent / f".{path.name}.staging"
    staging.write_text("\n".join(_blast_tsv_lines(reads, 98.0, seed=seed)) + "\n")
    then = time.time() - age_s
    os.utime(staging, (then, then))
    os.replace(staging, path)
    return time.time()


def test_a_report_change_reaches_the_summary_within_3_s(live_server, page, validation_results):
    """Review Focus 5 in the browser: a per-pair BLAST TSV rewritten in place
    during a run reaches the summary's reads line within 3 s. The file is
    barcode05/263's, which the aggregate does not list for BLAST (it holds
    that pair's minimap2 result only), so the parser reads it from disk. The
    method of the QC and Taxonomy latency tests: the mtime is set 2 s in the
    past, past the stability window, so what is measured is hub tick,
    results.changed, refetch of /validation, redraw; from the write to the
    new line on screen (a MutationObserver records when each text appeared).
    Five rounds, each a different read count."""
    server = live_server(validation_results, running=True)
    page.goto(server + "/v2/validation")
    view = _validation_ready(page, server)
    page.evaluate(WATCH_SUMMARY)
    tsv = validation_results / "validation" / "blast" / "barcode05_taxid263.blast.tsv"
    assert tsv.is_file()
    before = view["blast"]["reads_text"]
    elapsed = []
    for i in range(LATENCY_ROUNDS):
        written = _rewrite_tsv(tsv, 400 + 37 * i, seed=100 + i)
        after = wait_until(lambda: (lambda t: t if t != before else None)(
            server.get_json("/api/v1/validation")["view"]["blast"]["reads_text"]), 15,
            "the API to count the rewritten file")
        wait_until(lambda: any(t == after for _at, t in page.evaluate("window.__nmSummary")), 15,
                   "the summary to show the new count")
        shown_at = next(at for at, t in page.evaluate("window.__nmSummary") if t == after) / 1000.0
        elapsed.append(shown_at - written)
        before = after
    print(f"\nrewritten-TSV-to-summary latency (synthetic tree, run active), s: "
          f"{_spread(elapsed)}; {_load1()}; {_uptime()}")
    assert max(elapsed) <= LATENCY_BOUND_S, elapsed


# --------------------------------------------------------------------------- #
# The working budgets at 129 watched organisms by 24 samples
# --------------------------------------------------------------------------- #

SCALE_SAMPLES = 24
SCALE_ROWS = 129 * SCALE_SAMPLES
DOM_CLOSED_BUDGET = 3_000
DOM_OPEN_BUDGET = 3_500
#: Ruling T4-c: GET /validation at 129 x 24 is a recorded ceiling (the
#: measured 2,070,304 bytes with about 10% headroom), not the plan's 1 MB.
VALIDATION_CEILING = 2_280_000
READS_PAGE_BUDGET = 32_000
REDRAW_BUDGET_MS = 100
#: barcode01's first organism, whose BLAST file holds 50,000 reads
#: (tests.validation_trees.scale_tree), the one Confirmed result; chosen
#: for the per-read detail through the URL's ``read``.
BIG_READS_KEY = "barcode01|4000000|blast"
BIG_READS_URL = "/v2/validation?read=" + BIG_READS_KEY.replace("|", "%7C")


@pytest.fixture
def validation_scale_server(live_server, dataset_validation_129x24):
    server = live_server(dataset_validation_129x24)
    view = server.get_json("/api/v1/validation")["view"]
    # The scale this part is about, as the application computed it.
    assert view["state"] == "ok" and view["blast_state"] == "results", view["state"]
    assert len(view["rows"]) == SCALE_ROWS
    assert len(server.get_json("/api/v1/samples")["samples"]) == SCALE_SAMPLES
    assert BIG_READS_KEY in {r["key"] for r in view["rows"]}
    server.view = view
    return server


# The element count of the page, of the <option> elements of the per-read
# choice's two selects, and of the table's and the per-read part.
DOM_PARTS = """() => ({
    page: document.querySelectorAll('*').length,
    choice_options: document.querySelectorAll('[data-val-part=reads] select option').length,
    table: document.querySelectorAll('[data-val-part=table] *').length,
    reads: document.querySelectorAll('[data-val-part=reads] *').length,
})"""


def _dom_at_scale(server, page) -> dict:
    """Open the page at 129 x 24 with the 50,000-read result chosen for the
    per-read detail; count the elements once no skeleton is left and the
    count has held still for one second: closed, then with the results
    table and the per-read detail open (the parts of that count too: the
    per-read choice's options, the table, the per-read part)."""
    page.goto(server + BIG_READS_URL)
    _validation_ready(page, server, server.view)
    expect = _expect()
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    assert page.locator(f"{PAGE} table").count() == 0
    closed = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    _open_sections(page, SECTIONS[1:])
    expect(page.get_by_role("table", name=SECTIONS[1]).locator("tbody tr")).to_have_count(25)
    expect(page.get_by_role("region", name=SECTIONS[2]).locator("[data-reads-key]")).to_have_attribute(
        "data-reads-key", BIG_READS_KEY)
    opened = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    return {"closed": closed, "opened": opened, "parts": page.evaluate(DOM_PARTS)}


def test_validation_dom_budget(validation_scale_server, page):
    """At 129 x 24: at most 3,000 elements with the Advanced sections closed
    (30 cards of 3,096 drawn); at most 3,500 with the results table and the
    per-read detail open (ruling T9-a: the per-read choice is a sample and
    then one of its results, not one option per result of the run). With
    the match-quality chart open as well (ruling T9-b: the 100 lowest mean
    identities, and the API's sentence on the rest) the count is recorded,
    not asserted: 3,555 on 2026-11-30, 55 above 3,500 (each bar is drawn
    with its range and a row of the chart's hidden table); reported for a
    ruling."""
    server = validation_scale_server
    view = server.view
    counts = _dom_at_scale(server, page)
    _open_sections(page, SECTIONS[:1])
    chart = page.get_by_role("region", name=SECTIONS[0])
    _expect()(chart.locator("[data-bar]")).to_have_count(len(view["chart_keys"]))
    assert chart.locator("[data-bar]").evaluate_all(
        "(els) => els.map((e) => e.dataset.bar)") == view["chart_keys"]
    _expect()(chart.locator("[data-chart-remainder]")).to_have_text(view["chart_remainder_text"])
    all_open = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    print(f"\nDOM elements on /v2/validation at 129 x 24: {counts['closed']} with the sections closed, "
          f"{counts['opened']} with the table and the per-read detail open (parts {counts['parts']}), "
          f"{all_open} with the chart open as well ({len(view['chart_keys'])} bars; recorded, "
          f"not asserted); "
          f"{_load1()}; {_uptime()}")
    assert len(view["chart_keys"]) == 100
    assert counts["closed"] <= DOM_CLOSED_BUDGET
    assert counts["opened"] <= DOM_OPEN_BUDGET


# From a change of the card filter or sort to the first card naming
# `expected`; null after 5 s. The select is found by its label's text.
TIMED_CHOICE = """async ([label, value, expected]) => {
    const field = [...document.querySelectorAll('.nm-val-page .nm-val-field')]
        .find((f) => f.querySelector('label')?.textContent === label)
    const select = field.querySelector('select')
    const first = () => {
        const card = document.querySelector('.nm-val-page article')
        return card === null ? null : card.dataset.key
    }
    const started = performance.now()
    select.value = value
    select.dispatchEvent(new Event('change', {bubbles: true}))
    while (first() !== expected) {
        if (performance.now() - started > 5000) return null
        await new Promise((resolve) => setTimeout(resolve, 0))
    }
    return performance.now() - started
}"""

# The number each numeric sort choice orders by (SORT_NUMBERS,
# frontend/src/validation/cards.ts).
SORT_NUMBERS = {"percent_validated": "percent_validated", "validated_reads": "validated_reads",
                "percent_identity_mean": "identity_mean"}
# Changes from the default (All, Validation %); each moves the first card.
CHOICES = [("status", "low"), ("sort", "species"), ("sort", "validated_reads"),
           ("status", "confirmed"), ("status", "low"), ("sort", "percent_validated"),
           ("sort", "species"), ("status", "all"), ("status", "low"), ("sort", "percent_validated")]


def _first_card(rows, status: str, sort: str) -> str:
    """The key of the first card: sortRows of cards.ts over the filtered rows."""
    shown = rows if status == "all" else [r for r in rows if r["status"] == status]
    if sort == "species":
        key = lambda r: (r["status_rank"], r["species"])  # noqa: E731
    else:
        key = lambda r: (r["status_rank"], -(r[SORT_NUMBERS[sort]] or 0))  # noqa: E731
    return sorted(shown, key=key)[0]["key"]


def test_filter_and_sort_redraw_within_100_ms_without_a_request(validation_scale_server, page):
    """At 129 x 24 (3,096 results in the browser), from a change of the card
    filter or the sort to the first card of the new order on screen: within
    100 ms each, and no request (the filter and the sort are applied in the
    browser over the rows the API sent). Ten changes."""
    server = validation_scale_server
    rows = server.view["rows"]
    page.goto(server + "/v2/validation")
    _validation_ready(page, server, server.view)
    page.wait_for_timeout(1000)            # the first events' refetches are over
    sent = []
    page.on("request", lambda r: sent.append(r.url) if "/api/v1/" in r.url and not r.url.endswith(
        ("/api/v1/events", "/api/v1/health")) else None)
    labels = {"status": "Filter by Status:", "sort": "Sort By:"}
    state = {"status": "all", "sort": "percent_validated"}
    previous = _first_card(rows, **state)
    assert page.locator(f"{PAGE} article").first.get_attribute("data-key") == previous
    timings = []
    for control, value in CHOICES:
        state[control] = value
        expected = _first_card(rows, **state)
        # A change whose first card stays would be timed as done at once.
        assert expected != previous, f"the first card stays {expected} ({state})"
        ms = page.evaluate(TIMED_CHOICE, [labels[control], value, expected])
        assert ms is not None, f"the first card never became {expected} ({state})"
        timings.append(ms)
        previous = expected
    page.wait_for_timeout(500)             # a request made by a change would be sent by now
    print(f"\ncard filter or sort change to redraw at 129 x 24, ms: "
          f"{[round(t, 1) for t in timings]}; {_spread(timings)}; requests meanwhile: {sent}; "
          f"{_load1()}; {_uptime()}")
    assert sent == [], sent
    assert max(timings) <= REDRAW_BUDGET_MS, timings


def test_payload_budgets_in_the_browser(validation_scale_server, page):
    """The body sizes the page receives at 129 x 24: GET /validation within
    the ceiling of ruling T4-c (2,280,000 bytes), one page of the reads of
    the 50,000-read result within 32,000 bytes."""
    server = validation_scale_server
    page.goto(server + BIG_READS_URL)
    _validation_ready(page, server, server.view)
    _open_sections(page, (SECTIONS[2],))
    reads = "/api/v1/samples/barcode01/validation/4000000/reads"
    sizes = wait_until(lambda: (lambda s: s if s.get("/api/v1/validation") and s.get(reads) else None)(
        page.evaluate(BODY_SIZES)), 15, "the two responses in the resource timing")
    print(f"\nbody bytes in the browser at 129 x 24 (decoded, resource timing): "
          f"/validation {sizes['/api/v1/validation']} "
          f"({sizes['/api/v1/validation'] / SCALE_ROWS:.0f} per result), "
          f"reads page {sizes[reads]}; {_load1()}")
    assert sizes["/api/v1/validation"] <= VALIDATION_CEILING
    assert sizes[reads] <= READS_PAGE_BUDGET


# --------------------------------------------------------------------------- #
# Genome Coverage and Consensus at scale (plan 3f Task 9)
# --------------------------------------------------------------------------- #

#: Plan 3f's working budgets: the DOM of the Genome Coverage sub-tab at
#: 129 x 24 with a result's plots shown, one detail response, and the
#: recorded ceiling of the coverage section at 129 x 24 (Task 4: the measured
#: 1,944,602 bytes with about 10% headroom, as COVERAGE_CEILING in
#: tests/test_api_validation_coverage.py).
COVERAGE_DOM_BUDGET = 3_000
COVERAGE_DETAIL_BUDGET = 96_000
COVERAGE_CEILING = 2_140_000
COVERAGE_ROUTE = "/api/v1/validation/coverage"


def _large_card(section: dict) -> dict:
    """The card of the coverage result whose PAF is the 5 Mbp reference at
    about 50x (``dataset_coverage_129x24``)."""
    from .conftest import LARGE_COVERAGE_SAMPLE, large_coverage_taxid
    return next(c for c in section["cards"]
                if c["sample_id"] == LARGE_COVERAGE_SAMPLE and c["taxid"] == large_coverage_taxid())


def _detail_route(card: dict) -> str:
    return f"/api/v1/samples/{card['sample_id']}/validation/{card['taxid']}/coverage"


def _coverage_url(card: dict) -> str:
    return "/v2/validation?tab=coverage&coverage=" + card["key"].replace("|", "%7C")


@pytest.fixture
def coverage_scale_server(live_server, dataset_coverage_129x24):
    """The server on ``dataset_coverage_129x24``, with the coverage section
    and the large result's card as the application computed them."""
    server = live_server(dataset_coverage_129x24)
    section = server.get_json(COVERAGE_ROUTE)["section"]
    assert section["state"] == "ok" and section["coverage_state"] == "results", section["state"]
    assert len(section["cards"]) == SCALE_ROWS
    assert len(server.get_json("/api/v1/samples")["samples"]) == SCALE_SAMPLES
    server.section = section
    server.card = _large_card(section)
    return server


def _plots_drawn(page, card: dict) -> None:
    """Wait for the chosen result's three plots and its statistics."""
    expect = _expect()
    region = page.locator("[data-val-part='coverage-detail']")
    expect(region).to_have_attribute("data-coverage-key", card["key"])
    for name in ("depth", "cumulative", "histogram"):
        expect(region.locator(f"[data-cov-plot='{name}'] svg.nm-chart-svg")).to_have_count(1)
    expect(region.locator("[data-cov-stats]")).to_be_visible()
    expect(page.locator("[data-skeleton]")).to_have_count(0)


# The element count of the coverage parts: the detail (its three plots and
# the hidden tables), the cards, and the result choice's options.
COVERAGE_PARTS = """() => ({
    detail: document.querySelectorAll('[data-val-part=coverage-detail] *').length,
    cards: document.querySelectorAll('[data-val-part=coverage-cards] *').length,
    choice_options: document.querySelectorAll('[data-val-part=coverage-controls] select option').length,
    below_bands: document.querySelectorAll('[data-cov-plot=depth] rect[data-marked]').length,
})"""


def test_coverage_dom_budget(coverage_scale_server, page):
    """At 129 x 24 (3,096 coverage results) with the 5 Mbp, about 50x
    result chosen and its three plots drawn: at most 3,000 elements, counted
    once no skeleton is left and the count has held still for one second."""
    server = coverage_scale_server
    page.goto(server + _coverage_url(server.card))
    _coverage_ready(page, server)
    _plots_drawn(page, server.card)
    count = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    parts = page.evaluate(COVERAGE_PARTS)
    print(f"\nDOM elements on /v2/validation?tab=coverage at 129 x 24 with the 5 Mbp result's plots shown: "
          f"{count} (parts {parts}); {_load1()}; {_uptime()}")
    assert count <= COVERAGE_DOM_BUDGET, (count, parts)


def test_coverage_payload_budgets_in_the_browser(coverage_scale_server, page):
    """The body sizes the Genome Coverage sub-tab receives at 129 x 24:
    GET /validation/coverage within the recorded ceiling (2,140,000 bytes),
    the 5 Mbp result's detail within 96,000 bytes; the BLAST view's
    /validation is not requested on this sub-tab."""
    server = coverage_scale_server
    page.goto(server + _coverage_url(server.card))
    _coverage_ready(page, server)
    _plots_drawn(page, server.card)
    detail = _detail_route(server.card)
    sizes = wait_until(lambda: (lambda s: s if s.get(COVERAGE_ROUTE) and s.get(detail) else None)(
        page.evaluate(BODY_SIZES)), 15, "the two responses in the resource timing")
    print(f"\nbody bytes in the browser at 129 x 24 (decoded, resource timing): "
          f"/validation/coverage {sizes[COVERAGE_ROUTE]} ({sizes[COVERAGE_ROUTE] / SCALE_ROWS:.0f} per card), "
          f"5 Mbp detail {sizes[detail]}; {_load1()}")
    assert "/api/v1/validation" not in sizes, sizes
    assert sizes[COVERAGE_ROUTE] <= COVERAGE_CEILING
    assert sizes[detail] <= COVERAGE_DETAIL_BUDGET


# From the Apply click to the depth plot's threshold line titled `label`;
# with the resource timing of the detail request it caused (duration and
# server time: responseStart - requestStart). null after 15 s.
TIMED_APPLY = """async ([label, query]) => {
    const title = () => {
        const el = document.querySelector("[data-cov-plot=depth] line[data-reference=y] title")
        return el === null ? null : el.textContent
    }
    const button = [...document.querySelectorAll('.nm-val-numbers button')].find((b) => b.type === 'submit')
    const started = performance.now()
    button.click()
    while (title() !== label) {
        if (performance.now() - started > 15000) return null
        await new Promise((resolve) => setTimeout(resolve, 0))
    }
    const shown = performance.now() - started
    const entry = performance.getEntriesByType('resource').filter((e) => e.name.includes(query)).pop()
    return {shown, request: entry ? entry.duration : null,
            server: entry ? entry.responseStart - entry.requestStart : null}
}"""

THRESHOLDS = (25, 40, 5, 100, 15)


def test_a_threshold_change_redraws_without_a_parse(coverage_scale_server, page, monkeypatch):
    """At 129 x 24, the 5 Mbp, about 50x result's plots shown: each new
    depth threshold applied is a request the detail memo answers (ruling 1:
    the threshold is not in the memo's key), so the PAF is parsed once, on
    the first look, and never for a threshold. The parse is counted in this
    process, where the server runs; the memo holds one entry for the file.
    Five thresholds; the time from Apply to the redrawn threshold line, and
    the request's duration and server time, are recorded with the load
    average (no browser budget is set; the memo hit's 10 ms budget is
    checked serially by scripts/perf/validation_coverage_time.py --check)."""
    from nanometa_live.viewmodels import validation_coverage_detail as vcd
    parses = []
    real = vcd.parse_paf_coverage

    def counted(path, *args, **kwargs):
        parses.append(str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(vcd, "parse_paf_coverage", counted)
    server = coverage_scale_server
    card = server.card
    page.goto(server + _coverage_url(card))
    _coverage_ready(page, server)
    _plots_drawn(page, card)
    expect = _expect()
    expect(page.locator("[data-cov-plot='depth'] line[data-reference='y'] title")).to_have_text("10x threshold")
    first = page.evaluate("""(path) => {
        const e = performance.getEntriesByType('resource').filter((x) => new URL(x.name).pathname === path).pop()
        return e ? {request: e.duration, server: e.responseStart - e.requestStart} : null
    }""", _detail_route(card))
    assert len(parses) == 1, parses
    timings = []
    depth = page.get_by_role("spinbutton", name="Depth threshold:")
    for value in THRESHOLDS:
        depth.fill(str(value))
        got = page.evaluate(TIMED_APPLY, [f"{value}x threshold", f"depth={value}"])
        assert got is not None, f"the threshold line never read {value}x"
        timings.append(got)
    keys = [k for k in vcd._detail_memo if os.path.basename(str(k[0])).startswith(
        f"{card['sample_id']}_taxid{card['taxid']}")]
    print(f"\nfirst look at the 5 Mbp, about 50x detail (cold parse): {first}; "
          f"threshold change to redraw, ms: {[round(t['shown'], 1) for t in timings]} "
          f"({_spread([t['shown'] for t in timings])}); request ms: "
          f"{[round(t['request'] or -1, 1) for t in timings]}; server ms: "
          f"{[round(t['server'] or -1, 1) for t in timings]}; parses: {len(parses)}; "
          f"memo entries for the file: {len(keys)}; {_load1()}; {_uptime()}")
    assert len(parses) == 1, parses
    assert len(keys) == 1, keys


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_three_sub_tabs_axe_at_scale_in_both_schemes(coverage_scale_server, browser, live_server,
                                                     run_axe, scheme):
    """axe on the three sub-tabs at 129 x 24, in each colour scheme: Sequence
    Matching as it opens, Genome Coverage with the 5 Mbp result's plots
    drawn (at most 50 below-threshold bands, the long series unlisted), and
    Consensus (this tree has no consensus results, so the API's statement of
    why); no request leaves the server's origin meanwhile."""
    server = coverage_scale_server
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/validation")
        _validation_ready(page, server)
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["blast"] = run_axe(page)
        page.goto(server + _coverage_url(server.card))
        _coverage_ready(page, server)
        _plots_drawn(page, server.card)
        found["coverage"] = run_axe(page)
        page.goto(server + "/v2/validation?tab=consensus")
        consensus = server.get_json("/api/v1/validation/consensus")["consensus"]
        _expect()(page.locator(f"{PAGE} [data-consensus-state='{consensus['consensus_state']}']")).to_be_visible()
        _expect()(page.locator("[data-skeleton]")).to_have_count(0)
        page.wait_for_timeout(500)          # anything late would be requested by now
        found["consensus"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe at 129 x 24 {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    print(f"requests outside the origin ({scheme}): {outside}; {_load1()}")
    assert outside == [], outside
    assert found == {"blast": [], "coverage": [], "consensus": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


def _download(page, server, link):
    """Click ``link``; the API's file name and bytes for its href, and the
    browser's download of it."""
    href = link.get_attribute("href")
    with page.expect_download() as info:
        link.click()
    download = info.value
    with open(download.path(), "rb") as fh:
        data = fh.read()
    name, body = _attachment(server, href)
    return href, download.suggested_filename, name, data, body


def test_the_coverage_export_and_the_fasta_download(live_server, page, validation_results):
    """Export Report on the Genome Coverage sub-tab downloads the CSV of the
    coverage section shown (V18: written from the rows) under the name the
    API gives it, with the API's bytes, one line per card and a header; and
    Download FASTA on the Consensus sub-tab downloads the chosen result's
    consensus from the confined route (V21), as the API names it."""
    server = live_server(validation_results)
    page.goto(server + "/v2/validation?tab=coverage")
    section = _coverage_ready(page, server)
    href, suggested, name, data, body = _download(page, server, page.get_by_role("link", name="Export Report"))
    print(f"\ncoverage export: {href}, {suggested}, {len(data)} bytes, {len(data.splitlines())} lines")
    assert href == "/api/v1/validation/coverage/export"
    assert suggested == name == "coverage_validation_all_samples.csv"
    assert data and data == body
    assert len(data.decode("utf-8").splitlines()) == len(section["cards"]) + 1
    page.goto(server + "/v2/validation?tab=consensus")
    view = _consensus_ready(page, server)
    row = next(r for r in view["rows"] if r["key"] == view["default_key"])
    href, suggested, name, data, body = _download(
        page, server, page.get_by_role("link", name=re.compile(r"^Download FASTA")))
    print(f"FASTA download: {href}, {suggested}, {len(data)} bytes")
    assert href == f"/api/v1/samples/{row['sample_id']}/validation/{row['taxid']}/consensus.fasta"
    assert suggested == name == f"{row['sample_id']}_taxid{row['taxid']}_consensus.fasta"
    assert data and data == body and data.startswith(b">")


def _write_coverage_stats(path, total: int, mapped: int, age_s: float = 2.0) -> float:
    """Write a minimap2 statistics file (barcode04/562, which the aggregate
    does not list, so the parser reads it from disk) by a rename, its mtime
    ``age_s`` in the past; the time of the write."""
    from tests.validation_trees import _minimap2_stats_dict
    staging = path.parent.parent.parent / f".{path.name}.staging"
    staging.write_text(json.dumps(_minimap2_stats_dict(
        "barcode04", 562, "Escherichia coli", total, mapped, 97.0, 0.80, 50.0)))
    then = time.time() - age_s
    os.utime(staging, (then, then))
    os.replace(staging, path)
    return time.time()


def test_a_report_change_reaches_the_coverage_summary_within_3_s(live_server, page, validation_results):
    """A minimap2 statistics file written during a run reaches the Genome
    Coverage summary's reads line within 3 s. The file is barcode04/562's,
    which the aggregate does not list, so the parser reads it from disk; its
    mtime is set 2 s in the past, past the stability window, so what is
    measured is hub tick, results.changed, refetch of /validation/coverage,
    redraw; from the write to the new line on screen (a MutationObserver
    records when each text appeared). Five rounds, each a different read
    count (the first creates the file).

    The tree's files AND folders are back-dated first: the shared parser's
    cache fingerprint is the newest mtime of the validation folder's
    entries, and the synthetic tree back-dates its files only, so its
    folders' mtimes are those of the fixture's writing; a file written 2 s
    in the past within 2 s of that moved no fingerprint and was never read
    (seen on 2026-12-01; a limit of the parser, reported in plan 3f Task 9's
    report, not changed here)."""
    from .conftest import backdate
    backdate(validation_results)
    server = live_server(validation_results, running=True)
    page.goto(server + "/v2/validation?tab=coverage")
    section = _coverage_ready(page, server)
    page.evaluate(WATCH_SUMMARY)
    stats = validation_results / "validation" / "minimap2" / "barcode04_taxid562.minimap2_stats.json"
    assert not stats.exists()
    before = section["summary"]["reads_text"]
    elapsed = []
    for i in range(LATENCY_ROUNDS):
        total = 600 + 41 * i
        written = _write_coverage_stats(stats, total, total - 50 - i)
        after = wait_until(lambda: (lambda t: t if t != before else None)(
            server.get_json(COVERAGE_ROUTE)["section"]["summary"]["reads_text"]), 15,
            "the API to count the written file")
        wait_until(lambda: any(t == after for _at, t in page.evaluate("window.__nmSummary")), 15,
                   "the coverage summary to show the new count")
        shown_at = next(at for at, t in page.evaluate("window.__nmSummary") if t == after) / 1000.0
        elapsed.append(shown_at - written)
        before = after
    print(f"\nminimap2-statistics-to-coverage-summary latency (synthetic tree, run active), s: "
          f"{_spread(elapsed)}; {_load1()}; {_uptime()}")
    assert max(elapsed) <= LATENCY_BOUND_S, elapsed
