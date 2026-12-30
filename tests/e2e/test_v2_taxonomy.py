"""Figures built in Python and drawn by the partial plotly.js bundle at /v2,
in headless Chromium.

The catalogue entry ``plotly-figures/recorded`` draws a recorded Sankey and
a recorded Sunburst (frontend/src/catalogue/taxonomy_figures.json). They are
drawn under the page's content security policy, which is not relaxed for
plotly.js: no violation is reported, the console shows no error and no
request leaves the server's origin. The Sankey labels are placed by the rule
of the Dash interface (``repositionSankeyLabels`` in
nanometa_live/app/assets/custom.js).

The Taxonomy page at /v2/taxonomy is tested on a small tree (requests per
settings change, the Sunburst zoom, a report change reaching the caption)
and on 96 barcodes of 3,100 species with 129 watched (``dataset_96x3100``:
the DOM, payload and redraw budgets, the labels, the uncapped charts). Every
timing is printed with the 1-minute load average, because this machine is
often loaded by other work.
"""

import json
import os
import statistics
from pathlib import Path

import pytest

from .conftest import kraken_report
from .test_v2_dashboard import _write_report, wait_until
from .budgets import check_budget
from .test_v2_qc import (
    BODY_SIZES,
    LATENCY_BOUND_S,
    LATENCY_ROUNDS,
    STABLE_COUNT,
    _load1,
    _spread,
    _uptime,
)

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
REPO = Path(__file__).resolve().parents[2]
RECORDED = REPO / "frontend" / "src" / "catalogue" / "taxonomy_figures.json"
ENTRY = 'article[id="plotly-figures/recorded"]'
SANKEY = f"{ENTRY} figure.nm-cat-plotly-sankey"
SUNBURST = f"{ENTRY} figure.nm-cat-plotly-sunburst"

# Records what the browser reports while the page runs; installed before
# any script of the page.
WATCH_PAGE = """
window.__csp = [];
document.addEventListener('securitypolicyviolation', (e) => {
  window.__csp.push(`${e.violatedDirective} ${e.blockedURI} ${e.sourceFile}:${e.lineNumber}`)
});
"""

# Every Sankey node with its column position, its rectangle's width and how
# its label is placed.
READ_NODES = """(sel) => [...document.querySelectorAll(sel + ' .sankey .sankey-node')].map((n) => {
  const label = n.querySelector('.node-label')
  const rect = n.querySelector('.node-rect')
  return {
    transform: n.getAttribute('transform') || '',
    width: rect ? rect.getAttribute('width') : null,
    text: label ? label.textContent : '',
    x: label ? label.getAttribute('x') : null,
    moved: label ? label.getAttribute('transform') || '' : '',
    anchor: label ? label.getAttribute('text-anchor') : null,
  }
})"""

LABELS_PLACED = """(sel) => {
  const labels = [...document.querySelectorAll(sel + ' .sankey .node-label')].filter((t) => t.textContent)
  return labels.length > 0 && labels.every((t) => t.hasAttribute('x'))
}"""


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _expected_placement(nodes):
    """The rule of repositionSankeyLabels, applied to what the page drew."""
    def x_of(transform):
        try:
            return float(transform.replace("translate(", "").replace(")", "")
                         .split(",")[0])
        except ValueError:
            return 0.0

    def w_of(width):
        try:
            return float(width) or 18.0
        except (TypeError, ValueError):
            return 18.0

    def shift_of(n):
        # plotly's own translate of the label, which adds to its x.
        return x_of(n["moved"]) if n["moved"] else 0.0

    xs = [x_of(n["transform"]) for n in nodes if n["text"]]
    left = min(xs) + 5
    out = []
    for n in nodes:
        if not n["text"]:
            continue
        x = x_of(n["transform"])
        if x <= left:
            w = w_of(n["width"])
            out.append((n["text"], pytest.approx(w + 4 - shift_of(n)), "start"))
        else:
            out.append((n["text"], pytest.approx(-4 - shift_of(n)), "end"))
    return out


# Labels that lie over their own node's rectangle.
COVERING = """(sel) => [...document.querySelectorAll(sel + ' .sankey .sankey-node')].filter((n) => {
  const label = n.querySelector('.node-label')
  if (!label || !label.textContent) return false
  const a = label.getBoundingClientRect()
  const b = n.querySelector('.node-rect').getBoundingClientRect()
  return Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
    && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1
}).map((n) => n.querySelector('.node-label').textContent)"""


def test_plotly_figure_draws_under_the_csp(live_server, page, external_requests,
                                           dataset_clear):
    from nanometa_live.api.frontend import CSP
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    server = live_server(dataset_clear)
    console = []
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}")
            if m.type == "error" else None)
    page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
    page.add_init_script(WATCH_PAGE)
    response = page.goto(server + "/v2/catalogue#plotly-figures/recorded")
    assert response is not None
    assert response.headers.get("content-security-policy") == CSP
    expect = _expect()

    # Both figures are drawn: every Sankey node and the Sunburst's sectors.
    labels = recorded["sankey"]["data"][0]["node"]["label"]
    expect(page.locator(f"{SANKEY} svg.main-svg .sankey-node")).to_have_count(len(labels))
    expect(page.locator(f"{SUNBURST} svg.main-svg g.slice path.surface").first).to_be_visible()
    assert page.locator(f"{SUNBURST} svg.main-svg g.slice").count() > 1

    # The paper is transparent, as the wrapper sets it: plotly paints the
    # paper colour on the first of its layered SVGs.
    backgrounds = page.evaluate(
        "(sel) => [...document.querySelectorAll(sel)].map((s) => s.style.backgroundColor)",
        f"{ENTRY} .svg-container > svg.main-svg:first-child")
    assert backgrounds == ["rgba(0, 0, 0, 0)"] * 2, backgrounds

    # The labels sit as Dash places them, in both kinds of column.
    page.wait_for_function(LABELS_PLACED, arg=SANKEY, timeout=EXPECT_TIMEOUT_MS)
    nodes = page.evaluate(READ_NODES, SANKEY)
    drawn = [(n["text"], float(n["x"]), n["anchor"]) for n in nodes if n["text"]]
    assert drawn == _expected_placement(nodes)
    assert page.evaluate(COVERING, SANKEY) == []
    assert {a for _t, _x, a in drawn} == {"start", "end"}, drawn

    page.wait_for_timeout(500)          # anything late would be reported by now
    violations = page.evaluate("window.__csp")
    print(f"\nCSP violations: {violations}; console errors: {console}; "
          f"requests outside the origin: {external_requests}")
    assert violations == []
    assert console == []
    assert external_requests == []


# --------------------------------------------------------------------------- #
# The Taxonomy page at /v2/taxonomy
# --------------------------------------------------------------------------- #

PAGE = ".nm-tax-page"
FIGURE = f"{PAGE} figure.nm-tax-figure"


def _taxonomy_ready(page, server, query: str = "") -> dict:
    """Wait until the page draws the chart the API describes; return the view."""
    view = server.get_json("/api/v1/taxonomy" + query)["view"]
    assert view["state"] == "ok" and view["figure"] is not None, view
    expect = _expect()
    expect(page.locator(f"{PAGE} .nm-tax-caption")).to_have_text(view["caption"])
    expect(page.locator(f"{FIGURE} svg.main-svg").first).to_be_visible()
    if view["settings"]["view"] == "sankey":
        page.wait_for_function(LABELS_PLACED, arg=FIGURE, timeout=EXPECT_TIMEOUT_MS)
    return view


def test_taxonomy_page_loads_with_no_external_request(live_server, page, external_requests,
                                                      dataset_with_detection):
    from nanometa_live.api.frontend import CSP
    server = live_server(dataset_with_detection)
    console = []
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}")
            if m.type == "error" else None)
    page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
    page.add_init_script(WATCH_PAGE)
    response = page.goto(server + "/v2/taxonomy")
    assert response is not None
    assert response.headers.get("content-security-policy") == CSP
    view = _taxonomy_ready(page, server)
    expect = _expect()
    legend = page.locator(f"{PAGE} .nm-tax-legend li")
    assert legend.all_inner_texts() == [item["label"] for item in view["legend"]]
    # The advanced settings and the help are in the document only once opened.
    assert page.locator(f"{PAGE} .nm-tax-disclosure-body").count() == 0
    page.get_by_role("button", name="Advanced Settings (Domain filters, taxonomy levels)").click()
    expect(page.get_by_role("group", name="Show Life Domains:")).to_be_visible()
    page.get_by_role("button", name="How to Read This Visualization").click()
    expect(page.get_by_role("heading", name="Reading the Sankey Diagram")).to_be_visible()
    page.wait_for_timeout(500)          # anything late would be requested by now
    violations = page.evaluate("window.__csp")
    print(f"\n/v2/taxonomy CSP violations: {violations}; console errors: {console}; "
          f"requests outside the origin: {external_requests}")
    assert violations == []
    assert console == []
    assert external_requests == []


def _describe(violations) -> str:
    return json.dumps([[v["id"], v["impact"], [n["target"] for n in v["nodes"][:3]]]
                       for v in violations])


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_taxonomy_axe_in_both_schemes(live_server, browser, run_axe, scheme,
                                      dataset_with_detection):
    from .conftest import _same_origin, new_context
    server = live_server(dataset_with_detection)
    context = new_context(browser, scheme)
    found, outside = {}, []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if _same_origin(r.url, live_server.origins())
                else outside.append(r.url))
        page.goto(server + "/v2/taxonomy")
        view = _taxonomy_ready(page, server)
        assert any(item["watched"] for item in view["legend"]), view["legend"]
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["sankey"] = run_axe(page)
        page.get_by_role("button", name="Advanced Settings (Domain filters, taxonomy levels)").click()
        page.get_by_role("button", name="How to Read This Visualization").click()
        _expect()(page.get_by_role("heading", name="Reading the Sankey Diagram")).to_be_visible()
        found["open"] = run_axe(page)
        page.get_by_role("radio", name="Ring View (Sunburst)").click()
        _taxonomy_ready(page, server, "?view=sunburst")
        _expect()(page.get_by_role("heading", name="Reading the Sunburst Chart")).to_be_visible()
        found["sunburst"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe taxonomy {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    assert outside == [], outside
    assert found == {"sankey": [], "open": [], "sunburst": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


# Each scheme's text colour (frontend/src/theme/tokens.ts, ``text``) as the
# browser reports a computed colour.
THEME_TEXT = {"light": "rgb(26, 29, 33)", "dark": "rgb(233, 236, 239)"}

# The computed fill of every labelled Sankey node, and the page's own text
# colour (the --nm-text variable the theme sets) as the browser computes it.
READ_LABEL_FILLS = """(sel) => {
  const probe = document.createElement('span')
  probe.style.color = 'var(--nm-text)'
  document.body.appendChild(probe)
  const text = getComputedStyle(probe).color
  probe.remove()
  const fills = [...document.querySelectorAll(sel + ' .sankey .node-label')]
    .filter((t) => t.textContent).map((t) => getComputedStyle(t).fill)
  return { text, fills }
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_sankey_labels_take_the_themes_text_colour(live_server, browser, scheme,
                                                   dataset_with_detection):
    """Review Focus 5 in the browser: the Sankey's node labels are drawn in
    the theme's text colour, so they are readable on the dark scheme as on
    the light one (the figure sets no label colour of its own)."""
    from .conftest import new_context
    server = live_server(dataset_with_detection)
    context = new_context(browser, scheme)
    try:
        page = context.new_page()
        page.goto(server + "/v2/taxonomy")
        view = _taxonomy_ready(page, server)
        assert "color" not in (view["figure"]["data"][0].get("textfont") or {})
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        read = page.evaluate(READ_LABEL_FILLS, FIGURE)
    finally:
        context.close()
    print(f"\nSankey label fill ({scheme}): {sorted(set(read['fills']))}; "
          f"theme text {read['text']}")
    assert read["fills"], read
    assert read["text"] == THEME_TEXT[scheme]
    assert set(read["fills"]) == {THEME_TEXT[scheme]}, read


def test_sankey_labels_are_placed_again_after_a_setting_changes(live_server, page,
                                                                dataset_with_detection):
    """plotly moves the nodes to their new positions by a transition after it
    reports the draw; once a setting has changed and the new chart is drawn,
    the labels sit by the rule for the positions the nodes end at."""
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/taxonomy")
    _taxonomy_ready(page, server)
    before = page.evaluate(READ_NODES, FIGURE)
    page.get_by_role("button", name="Advanced Settings (Domain filters, taxonomy levels)").click()
    page.get_by_role("combobox", name="Preset Views:").select_option("full")
    _taxonomy_ready(page, server, "?preset=full")
    page.wait_for_timeout(1_000)        # the transition (500 ms) and the late placement have ended
    nodes = page.evaluate(READ_NODES, FIGURE)
    assert [n["transform"] for n in nodes] != [n["transform"] for n in before]
    drawn = [(n["text"], float(n["x"]), n["anchor"]) for n in nodes if n["text"]]
    assert drawn == _expected_placement(nodes)
    assert page.evaluate(COVERING, FIGURE) == []
    assert {a for _t, _x, a in drawn} == {"start", "end"}, drawn


# --------------------------------------------------------------------------- #
# Sunburst zoom (TAX-24)
# --------------------------------------------------------------------------- #

# The sunburst's trace as plotly holds it: the root of the zoom (``level``,
# the id of the sector at the centre, '' or undefined at the top) and the
# sectors drawn now.
READ_SUNBURST = """(sel) => {
  const gd = document.querySelector(sel + ' [data-plotly-root]')
  const trace = gd.data[0]
  return {
    level: trace.level === undefined ? '' : trace.level,
    ids: trace.ids, parents: trace.parents, labels: trace.labels,
    slices: gd.querySelectorAll('g.slice').length,
  }
}"""


def test_clicking_a_sunburst_sector_zooms_to_its_sub_categories(live_server, page,
                                                               dataset_with_detection):
    """TAX-24: a click on a sector makes it the centre of the sunburst and
    draws only it and the sectors below it, as plotly's sunburst does in the
    current interface."""
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/taxonomy?view=sunburst")
    _taxonomy_ready(page, server, "?view=sunburst")
    page.wait_for_timeout(500)
    before = page.evaluate(READ_SUNBURST, FIGURE)
    assert before["level"] == "", before["level"]
    ids, parents = before["ids"], before["parents"]
    below = lambda node: {i for i, p in zip(ids, parents) if p == node}  # noqa: E731
    # A sector one ring out from the centre that has sectors of its own.
    target = next(i for i, p in zip(ids, parents) if p == ids[0] and below(i))
    label = before["labels"][ids.index(target)]
    sector = page.locator(f"{FIGURE} g.slice").filter(
        has=page.locator("text.slicetext", has_text=label)).first
    # The sector's own shape: the point under the middle of its label is
    # not the sector in every engine (Firefox).
    sector.locator("path.surface").click()
    page.wait_for_function(f"(sel) => document.querySelector(sel + ' [data-plotly-root]')"
                           f".data[0].level === {json.dumps(target)}", arg=FIGURE,
                           timeout=EXPECT_TIMEOUT_MS)
    page.wait_for_timeout(1_000)        # the zoom's transition (750 ms) has ended
    after = page.evaluate(READ_SUNBURST, FIGURE)
    subtree, frontier = {target}, {target}
    while frontier:
        frontier = set().union(*(below(n) for n in frontier)) - subtree
        subtree |= frontier
    print(f"\nsunburst zoom: clicked {label!r} ({target}); slices drawn {before['slices']} -> "
          f"{after['slices']}; sectors under it {len(subtree)}")
    assert after["level"] == target
    assert after["slices"] < before["slices"]
    assert after["slices"] <= len(subtree) + 1      # the sector, its sub-categories and the way back


# --------------------------------------------------------------------------- #
# Requests and latency
# --------------------------------------------------------------------------- #

def _taxonomy_requests(page) -> list:
    sent: list = []
    page.on("request", lambda r: sent.append(r.url.split("/api/v1", 1)[1])
            if "/api/v1/taxonomy" in r.url else None)
    return sent


def test_requests_per_settings_change(live_server, page, dataset_with_detection):
    """A setting not shown before is one request; going back to a setting
    shown within the cache's time is none (the answer is held)."""
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/taxonomy")
    _taxonomy_ready(page, server)
    page.wait_for_timeout(1_500)        # the first events' refetches are over
    sent = _taxonomy_requests(page)
    per_tax = page.get_by_role("combobox", name="Organisms Per Level:")
    colour = page.get_by_role("combobox", name="Color by:")
    rounds = []
    for control, value, query in ((per_tax, "5", "?max_taxa=5"),
                                  (colour, "viridis", "?max_taxa=5&color=viridis"),
                                  (per_tax, "10", "?max_taxa=10&color=viridis")):
        sent.clear()
        control.select_option(value)
        _taxonomy_ready(page, server, query)
        page.wait_for_timeout(500)
        rounds.append(list(sent))
    revisits = []
    for control, value, query in ((per_tax, "5", "?max_taxa=5&color=viridis"),
                                  (per_tax, "10", "?max_taxa=10&color=viridis")):
        sent.clear()
        control.select_option(value)
        _taxonomy_ready(page, server, query)
        page.wait_for_timeout(500)
        revisits.append(list(sent))
    print(f"\n/api/v1/taxonomy requests per new setting: {rounds}; per revisited setting: {revisits}")
    assert rounds == [["/taxonomy?max_taxa=5"], ["/taxonomy?max_taxa=5&color=viridis"],
                      ["/taxonomy?max_taxa=10&color=viridis"]], rounds
    assert revisits == [[], []], revisits


# Records each text of the chart's caption with the time (ms since the
# epoch) it appeared.
WATCH_CAPTION = """() => {
    const seen = []
    window.__nmCaption = seen
    const note = () => {
        const el = document.querySelector('.nm-tax-page .nm-tax-caption')
        const text = el === null ? null : el.textContent
        if (seen.length === 0 || seen[seen.length - 1][1] !== text) seen.push([Date.now(), text])
    }
    note()
    new MutationObserver(note).observe(document.body,
        {childList: true, subtree: true, characterData: true})
}"""


def test_a_report_change_reaches_the_caption_within_3_s(live_server, page, dataset_clear):
    """A settled report reaches the caption's read count within 3 s during a
    run: the method of test_v2_qc.test_a_report_change_reaches_the_stage_strip_within_3_s
    (mtime 2 s in the past; hub tick, results.changed, refetch of /taxonomy,
    redraw; from the write to the new caption on screen). Five rounds, each
    a different read count."""
    server = live_server(dataset_clear, running=True)
    page.goto(server + "/v2/taxonomy")
    view = _taxonomy_ready(page, server)
    page.evaluate(WATCH_CAPTION)
    sample = dataset_clear.samples[0]
    before = view["caption"]
    elapsed = []
    for i in range(LATENCY_ROUNDS):
        report = kraken_report([(562, "Escherichia coli", 31_000 + 1_000 * i),
                                (1280, "Staphylococcus aureus", 9_000)], unclassified=7_000)
        written = _write_report(dataset_clear.results_dir, sample, report, age_s=2.0)
        after = wait_until(lambda: (lambda c: c if c != before else None)(
            server.get_json("/api/v1/taxonomy")["view"]["caption"]), 15,
            "the API to count the new report")
        wait_until(lambda: any(t == after for _at, t in page.evaluate("window.__nmCaption")), 15,
                   "the caption to show the new count")
        shown_at = next(at for at, t in page.evaluate("window.__nmCaption") if t == after) / 1000.0
        elapsed.append(shown_at - written)
        before = after
    print(f"\nreport-to-caption latency (settled report, small tree, run active), s: "
          f"{_spread(elapsed)}; {_load1()}; {_uptime()}")
    check_budget(max(elapsed) <= LATENCY_BOUND_S, elapsed)


# --------------------------------------------------------------------------- #
# At 96 barcodes of 3,100 species, 129 of them watched (dataset_96x3100)
# --------------------------------------------------------------------------- #

DOM_BUDGET = 3_000
DEFAULT_BUDGET = 128_000            # ruling T5-a: every watched species keeps its lineage
MAX_TAXA_50_BUDGET = 256_000
REDRAW_BUDGET_MS = 300.0
SCALE_SPECIES = 3_100

# Notes the time of every change event (capture phase, before React) and of
# every plotly_afterplot of the figure, with the figure's data at that draw;
# installed once the first chart is drawn.
WATCH_DRAWS = """(sel) => {
    const gd = document.querySelector(sel + ' [data-plotly-root]')
    window.__nmGd = gd
    window.__nmDraws = []
    window.__nmChanges = []
    document.addEventListener('change', () => window.__nmChanges.push(performance.now()), true)
    gd.on('plotly_afterplot', () => window.__nmDraws.push({t: performance.now(), data: gd.data}))
}"""

# The figure drawn now, so that a later draw of new data can be told apart.
MARK_BEFORE = """() => { window.__nmBefore = window.__nmGd.data; window.__nmChanges.length = 0 }"""

# Milliseconds from the change event to the first plotly_afterplot of new
# data after it; null until that draw has happened.
REDRAW_MS = """() => {
    const at = window.__nmChanges[0]
    if (at === undefined) return null
    const d = window.__nmDraws.find((x) => x.t >= at && x.data !== window.__nmBefore)
    return d === undefined ? null : d.t - at
}"""


@pytest.fixture
def taxonomy_scale_server(live_server, dataset_96x3100):
    server = live_server(dataset_96x3100)
    view = server.get_json("/api/v1/taxonomy")["view"]
    # The scale this part is about, as the application computed it.
    assert view["state"] == "ok", view
    assert len(server.get_json("/api/v1/samples")["samples"]) == 96
    assert any(item["watched"] for item in view["legend"]), view["legend"]
    return server


def test_taxonomy_dom_budget_at_96(taxonomy_scale_server, page):
    server = taxonomy_scale_server
    page.goto(server + "/v2/taxonomy")
    view = _taxonomy_ready(page, server)
    expect = _expect()
    expect(page.locator("[data-skeleton]")).to_have_count(0)
    assert page.locator(f"{PAGE} .nm-tax-disclosure-body").count() == 0
    count = wait_until(lambda: page.evaluate(STABLE_COUNT), 15, "the element count to hold still")
    svg = page.evaluate(f"document.querySelectorAll('{FIGURE} svg *').length")
    print(f"\nDOM elements on /v2/taxonomy at 96 samples, defaults, help closed: {count} "
          f"({svg} inside the figure's SVG, {view['node_count']} Sankey nodes); {_load1()}; {_uptime()}")
    assert count <= DOM_BUDGET


def test_sankey_labels_are_placed_as_in_dash(taxonomy_scale_server, page):
    """At 96 samples at the defaults (558 nodes), every label sits where
    repositionSankeyLabels (custom.js) puts it: the leftmost column to the
    right of the node, every other column to the left; none is cut by the
    edge of the drawing."""
    server = taxonomy_scale_server
    page.goto(server + "/v2/taxonomy")
    _taxonomy_ready(page, server)
    page.wait_for_timeout(1_000)        # the late placement (550 ms) has run
    nodes = page.evaluate(READ_NODES, FIGURE)
    drawn = [(n["text"], float(n["x"]), n["anchor"]) for n in nodes if n["text"]]
    print(f"\nSankey labels at 96 samples: {len(drawn)} of {len(nodes)} nodes labelled")
    assert drawn and drawn == _expected_placement(nodes)
    assert page.evaluate(COVERING, FIGURE) == []
    assert {a for _t, _x, a in drawn} == {"start", "end"}, drawn[:5]
    cut = page.evaluate("""(figure) => {
        const edge = document.querySelector(`${figure} svg.main-svg`).getBoundingClientRect()
        return [...document.querySelectorAll(`${figure} .node-label`)].filter((t) => {
            const box = t.getBoundingClientRect()
            return box.width > 0 && (box.right > edge.right + 1 || box.left < edge.left - 1)
        }).map((t) => t.textContent)
    }""", FIGURE)
    assert cut == []


# Changes that each ask for a chart not drawn before (a new request and a new
# figure): (control, value), from the defaults (10 per level, by lineage).
NEW_SETTINGS = [("max", "5"), ("color", "viridis"), ("max", "15"), ("color", "tableau"),
                ("max", "20"), ("color", "dark"), ("max", "30"), ("color", "lineage"),
                ("max", "15"), ("color", "dark")]


def test_a_control_change_redraws_within_300_ms_at_96(taxonomy_scale_server, page):
    """From the change of a control to plotly's report of the new chart drawn
    (plotly_afterplot of new data), with the page warm (the first chart drawn)
    and each change a setting not requested before: request, server build,
    response and draw. Median of ten."""
    server = taxonomy_scale_server
    page.goto(server + "/v2/taxonomy")
    _taxonomy_ready(page, server)
    page.wait_for_timeout(1_500)        # the first events' refetches are over
    page.evaluate(WATCH_DRAWS, FIGURE)
    sent = _taxonomy_requests(page)
    controls = {"max": page.get_by_role("combobox", name="Organisms Per Level:"),
                "color": page.get_by_role("combobox", name="Color by:")}
    seen = {(10, "lineage")}
    state = {"max": 10, "color": "lineage"}
    timings, loads = [], []
    for control, value in NEW_SETTINGS:
        state[control] = int(value) if control == "max" else value
        key = (state["max"], state["color"])
        assert key not in seen, key          # each change is a real request
        seen.add(key)
        page.evaluate(MARK_BEFORE)
        controls[control].select_option(value)
        ms = wait_until(lambda: page.evaluate(REDRAW_MS), 30, f"the chart of {key} to be drawn")
        timings.append(ms)
        loads.append(os.getloadavg()[0])
        page.wait_for_timeout(700)          # the Sankey's transition and late placement are over
    print(f"\ncontrol change to plotly_afterplot at 96 samples, ms: "
          f"{[round(t, 1) for t in timings]}; {_spread(timings)}; requests {len(sent)}; "
          f"1-minute load average per change {[round(x, 2) for x in loads]}; {_uptime()}")
    assert len(sent) == len(NEW_SETTINGS), sent
    check_budget(statistics.median(timings) <= REDRAW_BUDGET_MS, timings)


@pytest.mark.parametrize("chart", ["sankey", "sunburst"])
def test_uncapped_chart_draws_at_96(taxonomy_scale_server, page, chart):
    """Review Focus 4: "All" (no cap) at 3,100 species is drawn, and the
    page answers while and after it is drawn. The time from navigation to
    the chart drawn, and the main thread's longest stall meanwhile, are
    recorded."""
    server = taxonomy_scale_server
    query = f"?view={chart}&max_taxa=0"
    view = server.get_json("/api/v1/taxonomy" + query)["view"]
    assert view["state"] == "ok" and view["node_count"] >= SCALE_SPECIES, view["node_count"]
    page.add_init_script("""
        window.__nmStalls = []
        let last = performance.now()
        setInterval(() => { const now = performance.now(); window.__nmStalls.push(now - last); last = now }, 50)
    """)
    page.goto(server + "/v2/taxonomy" + query)
    _taxonomy_ready(page, server, query)
    drawn_ms = page.evaluate("performance.now()")
    if chart == "sankey":
        # Every node the figure holds is drawn, not part of them.
        _expect()(page.locator(f"{FIGURE} .sankey-node")).to_have_count(
            len(view["figure"]["data"][0]["node"]["label"]))
    sectors = page.locator(f"{FIGURE} .sankey-node" if chart == "sankey" else f"{FIGURE} g.slice").count()
    # Responsive: the help opens at a click.
    started = page.evaluate("performance.now()")
    page.get_by_role("button", name="How to Read This Visualization").click()
    heading = "Reading the Sankey Diagram" if chart == "sankey" else "Reading the Sunburst Chart"
    _expect()(page.get_by_role("heading", name=heading)).to_be_visible()
    help_ms = page.evaluate("performance.now()") - started
    stall = max(page.evaluate("window.__nmStalls")) - 50
    alerts = page.locator(f"{PAGE} [role=alert]").count()
    print(f"\nuncapped {chart} at 96 samples: {view['node_count']} nodes, {sectors} drawn; "
          f"page load to drawn {drawn_ms:.0f} ms; longest main-thread stall {stall:.0f} ms; "
          f"help opened {help_ms:.0f} ms after the click; {_load1()}; {_uptime()}")
    assert alerts == 0
    assert sectors > 0


def test_payload_budgets_in_the_browser(taxonomy_scale_server, page):
    """The body sizes the page receives at 96 samples: the defaults within
    128 kB (ruling T5-a), 50 per level within 256 kB, no cap recorded."""
    server = taxonomy_scale_server
    sizes = {}
    for query in ("", "?max_taxa=50", "?max_taxa=0", "?view=sunburst&max_taxa=0"):
        page.goto(server + "/v2/taxonomy" + query)
        _taxonomy_ready(page, server, query)
        sizes[query or "defaults"] = wait_until(lambda: (lambda s: s.get("/api/v1/taxonomy"))(
            page.evaluate(BODY_SIZES)), 15, "the response in the resource timing")
    print(f"\nGET /taxonomy body bytes in the browser at 96 samples (decoded, resource timing): "
          f"{sizes}; {_load1()}")
    assert sizes["defaults"] <= DEFAULT_BUDGET, sizes
    assert sizes["?max_taxa=50"] <= MAX_TAXA_50_BUDGET, sizes
