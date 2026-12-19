"""The interface at /v2 offline and for every reader: no request leaves the
server's origin, the content security policy is never violated, the font
comes from the package, axe finds nothing serious and every control is
reached by the keyboard with a visible focus ring.
"""

import pytest

from .conftest import browser_name, new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
BANNER = ".nm-dashboard section.nm-verdict"
SERIOUS = ("serious", "critical")

# Records what the browser reports while the page runs; installed before
# any script of the page.
WATCH_PAGE = """
window.__csp = [];
document.addEventListener('securitypolicyviolation', (e) => {
  window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`)
});
"""


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _dashboard_ready(page, server):
    verdict = server.get_json("/api/v1/verdict")["verdict"]
    _expect()(page.locator(f"{BANNER} h2")).to_have_text(verdict["title"])
    page.evaluate("document.fonts.ready.then(() => true)")


def _catalogue_ready(page):
    _expect()(page.locator("h1.nm-cat-h1")).to_be_visible()
    _expect()(page.locator("article.nm-cat-entry").first).to_be_visible()
    page.evaluate("document.fonts.ready.then(() => true)")


def _switch_theme(page):
    """Change the theme with the toggle in the top bar; returns the new scheme."""
    before = page.evaluate(
        "document.documentElement.getAttribute('data-mantine-color-scheme')")
    page.locator("header.nm-banner button[aria-label^='Switch to the']").click()
    after = "dark" if before == "light" else "light"
    _expect()(page.locator("html")).to_have_attribute(
        "data-mantine-color-scheme", after)
    return after


def _visit_both_pages_in_both_themes(page, server):
    page.goto(server + "/v2/")
    _dashboard_ready(page, server)
    _switch_theme(page)
    _dashboard_ready(page, server)
    page.get_by_role("link", name="Component catalogue").click()
    _catalogue_ready(page)
    _switch_theme(page)
    _catalogue_ready(page)


def test_no_request_leaves_the_origin(live_server, page, external_requests,
                                      dataset_with_detection):
    server = live_server(dataset_with_detection)
    _visit_both_pages_in_both_themes(page, server)
    assert external_requests == []


def test_no_csp_violation(live_server, page, dataset_with_detection):
    from nanometa_live.api.frontend import CSP
    server = live_server(dataset_with_detection)
    console = []
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}")
            if m.type in ("warning", "error") else None)
    page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
    page.add_init_script(WATCH_PAGE)
    response = page.goto(server + "/v2/")
    assert response is not None
    assert response.headers.get("content-security-policy") == CSP
    _dashboard_ready(page, server)
    violations = page.evaluate("window.__csp")
    _switch_theme(page)
    page.get_by_role("link", name="Component catalogue").click()
    _catalogue_ready(page)
    _switch_theme(page)
    violations += page.evaluate("window.__csp")
    assert violations == []
    assert console == []


def test_fonts_load_from_the_package(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/")
    _dashboard_ready(page, server)
    fonts = page.evaluate("""async () => {
        await document.fonts.ready
        return {
            loaded: [...document.fonts].filter((f) => f.status === 'loaded')
                .map((f) => f.family.replace(/["']/g, '')),
            files: performance.getEntriesByType('resource')
                .map((e) => e.name).filter((n) => /\\.(woff2?|ttf|otf)(\\?|$)/.test(n)),
            body: getComputedStyle(document.body).fontFamily,
        }
    }""")
    assert any(f.startswith("Inter") for f in fonts["loaded"]), fonts
    assert fonts["files"], fonts
    assert all(f.startswith(server + "/v2/assets/") for f in fonts["files"]), fonts
    assert "Inter" in fonts["body"], fonts


def _describe(violations) -> str:
    lines = []
    for v in violations:
        node = v["nodes"][0] if v["nodes"] else {}
        lines.append(f"{v['id']} ({v['impact']}): {node.get('target')} "
                     f"{node.get('html', '')[:200]}")
    return "\n".join(lines)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_axe_finds_no_serious_violation(live_server, browser, run_axe, scheme,
                                        dataset_with_detection):
    server = live_server(dataset_with_detection)
    context = new_context(browser, scheme)
    try:
        page = context.new_page()
        found = {}
        page.goto(server + "/v2/")
        _dashboard_ready(page, server)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')"
        ) == scheme
        found["dashboard"] = run_axe(page)
        page.goto(server + "/v2/catalogue")
        _catalogue_ready(page)
        found["catalogue"] = run_axe(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)"
                      for v in violations) or "no violations"))
    serious = {name: [v for v in violations if v["impact"] in SERIOUS]
               for name, violations in found.items()}
    assert serious == {"dashboard": [], "catalogue": []}, "\n".join(
        f"{name}:\n{_describe(v)}" for name, v in serious.items() if v)


# What each control is, read from the focused element.
DESCRIBE_FOCUS = """() => {
    const el = document.activeElement
    if (el === null || el === document.body) return null
    const style = getComputedStyle(el)
    const card = el.closest('li.nm-card')
    return {
        tag: el.tagName.toLowerCase(),
        label: el.getAttribute('aria-label'),
        cls: el.className && typeof el.className === 'string' ? el.className : '',
        text: (el.textContent || '').trim().slice(0, 60),
        firstCard: card !== null && card === document.querySelector('.nm-dashboard li.nm-card'),
        ring: style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0,
    }
}"""

TARGETS = {
    "sample select": lambda f: f["tag"] == "input" and f["label"] == "Sample",
    "readiness": lambda f: "nm-badge-button" in f["cls"],
    "theme toggle": lambda f: (f["label"] or "").startswith("Switch to the"),
    "navigation": lambda f: "nm-nav-link" in f["cls"],
    "first card": lambda f: f["firstCard"],
}


def test_every_control_is_reachable_by_keyboard(live_server, page,
                                                dataset_with_detection):
    # Eight samples carry the detection, so the first card shows five and a
    # "+3 more" control, its one control.
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/")
    _dashboard_ready(page, server)
    _expect()(page.locator(".nm-dashboard li.nm-card .nm-chip-more").first).to_be_visible()
    reached, no_ring = {}, []
    # WebKit on macOS, as Safari by default, moves Tab between form fields
    # only; Option+Tab moves through links and buttons as well.
    tab = "Alt+Tab" if browser_name() == "webkit" else "Tab"
    for _ in range(60):
        page.keyboard.press(tab)
        focus = page.evaluate(DESCRIBE_FOCUS)
        if focus is None:
            continue
        if not focus["ring"]:
            no_ring.append(focus)
        for name, matches in TARGETS.items():
            if name not in reached and matches(focus):
                reached[name] = focus
        if len(reached) == len(TARGETS):
            break
    assert sorted(reached) == sorted(TARGETS), (
        f"not reached: {sorted(set(TARGETS) - set(reached))}")
    assert no_ring == [], f"focused without a visible ring: {no_ring}"
