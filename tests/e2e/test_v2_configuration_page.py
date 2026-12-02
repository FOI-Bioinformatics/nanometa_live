"""The Configuration page at /v2/configuration, in a browser (plan 4b Task 7).

The page loads in both colour schemes with nothing serious for axe, makes
no request outside the server's origin, and stays within its DOM budget
with the advanced groups closed; the folder dialog passes axe while open;
and an Apply goes through the write guard's cookie to the configuration
service, whose refusal is shown beside the field it names. The page is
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
        page.wait_for_timeout(600)      # the path checks after their pause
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
