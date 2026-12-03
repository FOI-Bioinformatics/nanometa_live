"""The Configuration page at /v2/configuration, in a browser (plan 4b Task 7).

The page loads in both colour schemes with nothing serious for axe, makes
no request outside the server's origin, and stays within its DOM budget
with the advanced groups closed; the folder dialog passes axe while open;
and an Apply goes through the write guard's cookie to the configuration
service, whose refusal is shown beside the field it names. Save, Load,
Reset and the header's offline switch go through the guard as well, and
each of their dialogs passes axe while open (Task 8). The page is
opened at a loopback name: the configuration is read only from this
machine, and the read guard checks the Host.
"""

import re

import pytest

from .conftest import new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
SERIOUS = ("serious", "critical")
#: The plan's budget for /v2/configuration with the advanced groups closed.
DOM_BUDGET = 1_500
APPLY = "Apply Settings"
NOTICES = "Configuration notices"


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _serious(violations):
    return [f"{v['id']} ({v['impact']}): "
            + "; ".join(str(n.get("target")) for n in v["nodes"])
            for v in violations if v["impact"] in SERIOUS]


def _opened(page):
    """Wait for the open dialog's transition to end: axe measures contrast
    against what is painted, and a dialog still fading in reads as faint."""
    page.wait_for_function(
        "() => [...document.querySelectorAll('.mantine-Modal-content')]"
        ".some((el) => getComputedStyle(el).opacity === '1')")
    page.wait_for_timeout(300)


def _field(view, key):
    return next(f for g in view["groups"] for f in g["fields"] if f["key"] == key)


def _path_checks_shown(page, server, view):
    """Wait until every path field shown with a value carries the sentence
    its path check earns (a condition, not a fixed pause): the DOM is then
    counted with the feedback in place."""
    from urllib.parse import urlencode
    expect = _expect()
    for group in view["groups"]:
        if group["advanced"]:
            continue
        for field in group["fields"]:
            if field["kind"] != "path" or not field["shown"] or not field["value_text"]:
                continue
            query = urlencode({"field": field["key"], "text": field["value_text"]})
            feedback = server.get_json(f"/api/v1/config/path-check?{query}")["feedback"]
            if feedback:
                expect(page.get_by_label(field["label"], exact=True)).to_have_accessible_description(
                    re.compile(re.escape(feedback["sentence"])))


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_configuration_page_loads_in_both_schemes(live_server, browser, run_axe, scheme,
                                                      dataset_with_detection):
    server = live_server(dataset_with_detection)
    assert server.startswith("http://127.0.0.1:")
    view = server.get_json("/api/v1/config")["view"]
    context = new_context(browser, scheme)
    outside: list = []
    try:
        page = context.new_page()
        page.on("request", lambda r: None if r.url.startswith(server.origin)
                or r.url.startswith(("data:", "blob:")) else outside.append(r.url))
        page.goto(server + "/v2/configuration")
        expect = _expect()
        expect(page.get_by_role("button", name=APPLY)).to_be_visible()
        expect(page.get_by_role("heading", name="Configuration", level=1)).to_be_visible()
        # Python's words: a field's label, and the advanced groups closed.
        folder = _field(view, "nanopore_output_directory")
        expect(page.get_by_label(folder["label"], exact=True)).to_be_visible()
        for group in view["groups"]:
            if group["advanced"]:
                toggle = page.get_by_role("button", name=group["title"], exact=True)
                expect(toggle).to_have_attribute("aria-expanded", "false")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        _path_checks_shown(page, server, view)
        count = page.evaluate("document.querySelectorAll('*').length")
        violations = run_axe(page)

        # The folder dialog, opened on the dataset's folder typed into the field.
        page.get_by_label(folder["label"], exact=True).fill(str(dataset_with_detection.results_dir))
        page.get_by_role("button", name=f"Browse {folder['label']}").click()
        dialog = page.get_by_role("dialog", name="Select Directory")
        expect(dialog.get_by_role("list", name="Folders")).to_be_visible()
        expect(dialog.get_by_role("button", name="kraken2", exact=True)).to_be_visible()
        _opened(page)
        dialog_violations = run_axe(page)
    finally:
        context.close()
    print(f"/v2/configuration ({scheme}): {count} elements (budget {DOM_BUDGET})")
    assert count <= DOM_BUDGET
    assert _serious(violations) == []
    assert _serious(dialog_violations) == []
    assert outside == []


def test_a_refused_apply_names_the_field_beside_it(live_server, page, external_requests,
                                                  dataset_with_detection):
    # The server's configuration names no input folder or database, so the
    # parser refuses any Apply and says which field is missing.
    server = live_server(dataset_with_detection)
    view = server.get_json("/api/v1/config")["view"]
    page.goto(server + "/v2/configuration")
    expect = _expect()
    apply = page.get_by_role("button", name=APPLY)
    expect(apply).to_be_enabled()
    name = _field(view, "analysis_name")
    page.get_by_label(name["label"], exact=True).fill("browser run")
    with page.expect_response(lambda r: r.url.endswith("/api/v1/config")
                              and r.request.method == "PUT") as answer:
        apply.click()
    response = answer.value
    # 409 from the parser: the write guard let it through (the page's cookie,
    # its Origin and the server's Host).
    assert response.status == 409, response.text()
    refusal = response.json()["refusal"]
    assert refusal["fields"], refusal
    key, sentence = next(iter(refusal["fields"].items()))
    alert = page.get_by_role("alert", name=NOTICES)
    expect(alert).to_contain_text(refusal["title"])
    field = page.get_by_label(_field(view, key)["label"], exact=True)
    expect(field).to_have_accessible_description(re.compile(re.escape(sentence)))
    # Nothing was applied: the edit is kept, and the server's version did not move.
    expect(page.get_by_label(name["label"], exact=True)).to_have_value("browser run")
    assert server.get_json("/api/v1/config")["view"]["version"] == view["version"]
    expect(apply).to_be_enabled()
    assert external_requests == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_reset_presets_and_the_offline_switch_in_both_schemes(live_server, browser, run_axe, scheme,
                                                              dataset_with_detection, monkeypatch):
    """Save, Load, Reset and the header's offline switch go through the write
    guard to the configuration service, and each dialog passes axe while
    open (plan 4b Task 8). Offline mode's initialisation of the network
    clients is replaced, so the switch changes nothing outside the service."""
    import nanometa_live.app.app as app_module

    switched: list = []
    monkeypatch.setattr(app_module, "_init_offline_mode",
                        lambda offline, cache_dir=None: switched.append(offline))
    server = live_server(dataset_with_detection)
    folder = str(server.get_json("/api/v1/config")["view"]["derived_results_folder"])
    context = new_context(browser, scheme)
    outside: list = []
    violations = {}
    try:
        page = context.new_page()
        page.on("request", lambda r: None if r.url.startswith(server.origin)
                or r.url.startswith(("data:", "blob:")) else outside.append(r.url))
        page.goto(server + "/v2/configuration")
        expect = _expect()
        notices = page.get_by_role("status", name=NOTICES)

        # Save for Later: Python's name and notice.
        page.get_by_role("button", name="Save for Later").click()
        save = page.get_by_role("dialog", name="Save Configuration")
        save.get_by_label("Configuration Name", exact=True).fill("browser kit")
        _opened(page)
        violations["save"] = run_axe(page)
        with page.expect_response(lambda r: r.url.endswith("/api/v1/config/presets")
                                  and r.request.method == "POST") as answer:
            save.get_by_role("button", name="Save", exact=True).click()
        assert answer.value.status == 200, answer.value.text()
        expect(notices).to_contain_text("Successfully saved configuration as: browser kit")
        expect(save).to_have_count(0)

        # Load lists it by name and date, never by path.
        page.get_by_role("button", name="Load", exact=True).click()
        load = page.get_by_role("dialog", name="Load Configuration")
        listing = load.get_by_role("list", name="Saved configurations")
        expect(listing).to_contain_text("browser kit")
        expect(listing).to_contain_text("Created: ")
        assert "/" not in listing.inner_text().replace("Created: ", "")
        assert folder not in load.inner_text()
        _opened(page)
        violations["load"] = run_axe(page)
        load.get_by_role("button", name="Close", exact=True).click()
        expect(load).to_have_count(0)

        # Reset asks first, then resets through the service.
        page.get_by_role("button", name="Reset", exact=True).click()
        reset = page.get_by_role("dialog", name="Reset All Settings?")
        expect(reset).to_contain_text("Saved presets will not be affected.")
        _opened(page)
        violations["reset"] = run_axe(page)
        with page.expect_response(lambda r: r.url.endswith("/api/v1/config/reset")) as answer:
            reset.get_by_role("button", name="Reset to Defaults").click()
        assert answer.value.status == 200, answer.value.text()
        expect(notices).to_contain_text("Configuration Reset")
        expect(reset).to_have_count(0)

        # The header's offline switch: the mode is the run status's, the notice Python's.
        switch = page.get_by_role("switch", name="Offline")
        expect(switch).not_to_be_checked()
        switch.click()
        expect(page.get_by_role("status", name="Offline mode notices")).to_contain_text(
            "Network calls are now disabled; using local caches only.")
        expect(switch).to_be_checked()
        expect(page.get_by_text("OFFLINE", exact=True)).to_be_visible()
        assert server.get_json("/api/v1/run/status")["offline"] is True
        violations["offline"] = run_axe(page)
        switch.click()
        expect(switch).not_to_be_checked()
        assert server.get_json("/api/v1/run/status")["offline"] is False
    finally:
        context.close()
    assert switched == [True, False]
    for name, found in violations.items():
        assert _serious(found) == [], name
    assert outside == []


def _overlap(a, b) -> bool:
    return (a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"]
            and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"])


def test_the_offline_notice_never_covers_the_verdict_strip_at_390_px(live_server, browser,
                                                                     dataset_with_detection,
                                                                     monkeypatch):
    """The offline switch's notice sits in the banner's flow, below the run
    details: at phone width, where the top bar wraps, it covers neither the
    verdict strip nor its text (Task 8, fix round 1)."""
    import nanometa_live.app.app as app_module

    monkeypatch.setattr(app_module, "_init_offline_mode", lambda offline, cache_dir=None: None)
    server = live_server(dataset_with_detection)
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.goto(server + "/v2/configuration")
        expect = _expect()
        strip = page.locator(".nm-strip")
        expect(strip).to_be_visible()
        page.get_by_role("switch", name="Offline").click()
        notice = page.get_by_role("status", name="Offline mode notices")
        expect(notice).to_contain_text("Network calls are now disabled; using local caches only.")
        box = notice.bounding_box()
        texts = [strip.bounding_box()] + [el.bounding_box() for el in strip.locator("*").all()
                                           if el.is_visible()]
        covered = [t for t in texts if t and _overlap(box, t)]
        print(f"390 px: notice {box}, strip {texts[0]}")
        assert covered == []
        assert box["y"] >= texts[0]["y"] + texts[0]["height"]
        page.get_by_role("switch", name="Offline").click()
        expect(page.get_by_role("switch", name="Offline")).not_to_be_checked()
    finally:
        context.close()


def test_the_configuration_page_has_no_horizontal_scroll_at_390_px(live_server, browser,
                                                                   dataset_with_detection):
    """At phone width, with every group open, the page is no wider than the
    window: nothing scrolls sideways (final fix wave, F-m5)."""
    server = live_server(dataset_with_detection)
    view = server.get_json("/api/v1/config")["view"]
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.goto(server + "/v2/configuration")
        expect = _expect()
        expect(page.get_by_role("button", name=APPLY)).to_be_visible()
        for group in view["groups"]:
            if group["advanced"]:
                toggle = page.get_by_role("button", name=group["title"], exact=True)
                toggle.click()
                expect(toggle).to_have_attribute("aria-expanded", "true")
        last = next(g for g in reversed(view["groups"]) if g["advanced"])
        expect(page.get_by_label(next(f for f in last["fields"] if f["shown"])["label"],
                                 exact=True)).to_be_visible()
        widths = page.evaluate(
            "() => ({scroll: document.documentElement.scrollWidth,"
            " client: document.documentElement.clientWidth,"
            " body: document.body.scrollWidth,"
            " wide: [...document.querySelectorAll('body *')]"
            "   .filter((el) => el.getBoundingClientRect().right > "
            "     document.documentElement.clientWidth + 1"
            "     && getComputedStyle(el).position !== 'fixed')"
            "   .slice(0, 5).map((el) => el.tagName + '.' + el.className)})")
    finally:
        context.close()
    print(f"390 px, groups open: {widths}")
    assert widths["scroll"] <= widths["client"], widths
    assert widths["body"] <= widths["client"], widths
