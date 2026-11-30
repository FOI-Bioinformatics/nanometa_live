"""Figures built in Python and drawn by the partial plotly.js bundle at /v2,
in headless Chromium.

The catalogue entry ``plotly-figures/recorded`` draws a recorded Sankey and
a recorded Sunburst (frontend/src/catalogue/taxonomy_figures.json). They are
drawn under the page's content security policy, which is not relaxed for
plotly.js: no violation is reported, the console shows no error and no
request leaves the server's origin. The Sankey labels are placed by the rule
of the Dash interface (``repositionSankeyLabels`` in
nanometa_live/app/assets/custom.js).
"""

import json
from pathlib import Path

import pytest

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

    xs = [x_of(n["transform"]) for n in nodes if n["text"]]
    left, right = min(xs) + 5, max(xs) - 5
    out = []
    for n in nodes:
        if not n["text"]:
            continue
        x = x_of(n["transform"])
        if x <= left or x >= right:
            w = w_of(n["width"])
            out.append((n["text"], f"{w + 4:g}", "start"))
        else:
            out.append((n["text"], "-4", "end"))
    return out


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
        "(sel) => [...document.querySelectorAll(sel)].map((s) => s.style.background)",
        f"{ENTRY} .svg-container > svg.main-svg:first-child")
    assert backgrounds == ["rgba(0, 0, 0, 0)"] * 2, backgrounds

    # The labels sit as Dash places them, in both kinds of column.
    page.wait_for_function(LABELS_PLACED, arg=SANKEY, timeout=EXPECT_TIMEOUT_MS)
    nodes = page.evaluate(READ_NODES, SANKEY)
    drawn = [(n["text"], n["x"], n["anchor"]) for n in nodes if n["text"]]
    assert drawn == _expected_placement(nodes)
    assert {a for _t, _x, a in drawn} == {"start", "end"}, drawn

    page.wait_for_timeout(500)          # anything late would be reported by now
    violations = page.evaluate("window.__csp")
    print(f"\nCSP violations: {violations}; console errors: {console}; "
          f"requests outside the origin: {external_requests}")
    assert violations == []
    assert console == []
    assert external_requests == []
