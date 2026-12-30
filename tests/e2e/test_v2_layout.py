"""Layout checks of the /v2 interface that only a browser can make (operator
walkthrough review): long sample names, the offline switch's track, the shell
at phone width and notices that must not move the page."""

import pytest

from .conftest import (
    WATCHED, WATCHED_ENTRY, Dataset, backdate, kraken_report, write_watchlist)

pytestmark = pytest.mark.e2e

# Names that differ only at their end.
LONG_NAMES = [f"2026_field_exercise_LVS_dilution_series_replicate{n}" for n in (1, 2, 3)]

# Elements that hold more than they show on one line.
CUT = """(els) => els.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent || e.value)"""


@pytest.fixture
def long_names(tmp_path) -> Dataset:
    results = tmp_path / "results"
    (results / "kraken2").mkdir(parents=True)
    for i, name in enumerate(LONG_NAMES):
        (results / "kraken2" / f"{name}.kraken2.report.txt").write_text(
            kraken_report([(1392, WATCHED, 300 + i), (562, "Escherichia coli", 900)], 100))
    backdate(results)
    watchlist = write_watchlist(tmp_path / "watchlist.yaml", [WATCHED_ENTRY])
    return Dataset(results, watchlist, list(LONG_NAMES))


def test_long_sample_names_keep_their_end(live_server, page, long_names):
    server = live_server(long_names)
    page.goto(f"{server}/v2/?sample={LONG_NAMES[1]}")
    field = page.get_by_role("combobox", name="Sample")
    page.wait_for_function("() => document.querySelector('.nm-sample-input input')?.value.endsWith('replicate2')")
    assert field.evaluate_all(CUT) == []
    field.click()
    options = page.locator(".nm-sample-option")
    options.first.wait_for()
    assert options.evaluate_all(CUT) == []
    for name in LONG_NAMES:
        assert options.filter(has_text=name).is_visible()


def test_long_sample_names_under_the_bars_are_not_cut(live_server, page, long_names):
    server = live_server(long_names)
    page.goto(server + "/v2/qc")
    page.get_by_role("button", name="Detailed Processing Charts (Advanced)").click()
    labels = page.locator(".nm-chart-axis-labels span")
    labels.first.wait_for()
    assert sorted(set(labels.all_inner_texts())) == LONG_NAMES
    assert labels.evaluate_all(CUT) == []


# The contrast of a switch's border against the header it stands on (WCAG 1.4.11).
TRACK_CONTRAST = """(el) => {
  const lum = (css) => css.match(/\\d+/g).slice(0, 3).map((v) => v / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)
  const track = lum(getComputedStyle(el).borderTopColor)
  const under = lum(getComputedStyle(el.closest('header')).backgroundColor)
  return (Math.max(track, under) + 0.05) / (Math.min(track, under) + 0.05)
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_offline_switch_track_stands_out_on_the_header(live_server, browser, dataset_clear, scheme):
    server = live_server(dataset_clear)
    context = browser.new_context(color_scheme=scheme)
    try:
        page = context.new_page()
        page.goto(server + "/v2/")
        switch = page.get_by_role("switch", name="Offline")
        switch.wait_for()
        assert not switch.is_checked()
        assert switch.evaluate(TRACK_CONTRAST) >= 3
    finally:
        context.close()


def test_at_phone_width_the_navigation_is_behind_a_button(live_server, browser, dataset_with_detection):
    server = live_server(dataset_with_detection)
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.goto(server + "/v2/?sample=barcode02")
        button = page.get_by_role("button", name="Pages menu")
        nav = page.get_by_role("navigation", name="Pages")
        main = page.get_by_role("main")
        button.wait_for()
        assert button.get_attribute("aria-expanded") == "false"
        assert nav.count() == 0                                  # hidden, also from AT
        assert main.bounding_box()["width"] == 390

        button.focus()
        page.keyboard.press("Enter")
        assert button.get_attribute("aria-expanded") == "true"
        assert page.evaluate("document.activeElement.textContent") == "Dashboard"
        assert main.count() == 0                                 # out of reach under the menu
        page.keyboard.press("Escape")
        assert nav.count() == 0
        assert button.evaluate("(el) => el === document.activeElement")

        button.click()
        link = nav.get_by_role("link", name="Reports")
        assert link.get_attribute("href") == "/v2/reports?sample=barcode02"
        link.click()
        page.wait_for_url("**/v2/reports?sample=barcode02")
        assert button.get_attribute("aria-expanded") == "false"
        assert nav.count() == 0
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
    finally:
        context.close()


def test_a_wide_window_shows_the_navigation_and_no_button(live_server, page, dataset_clear):
    server = live_server(dataset_clear)
    page.goto(server + "/v2/")
    nav = page.get_by_role("navigation", name="Pages")
    nav.wait_for()
    assert nav.bounding_box()["width"] == 200
    assert page.get_by_role("button", name="Pages menu").count() == 0


def test_an_acknowledgement_notice_moves_nothing_on_the_page(live_server, page, dataset_with_detection):
    server = live_server(dataset_with_detection)
    page.goto(server + "/v2/")
    button = page.get_by_role("button", name="Acknowledge", exact=True)
    button.wait_for()
    report = page.get_by_role("button", name="View Report")
    where = report.bounding_box()
    button.click()
    notice = page.locator(".nm-ack-notices [role=status] .nm-run-notice")
    notice.wait_for()
    assert report.bounding_box() == where
    # Over the foot of the window, clear of the verdict strip.
    box = notice.bounding_box()
    assert box["y"] + box["height"] <= page.viewport_size["height"]
    assert box["y"] > page.locator(".nm-strip").bounding_box()["y"] + 48
    # The end of the page can be scrolled clear of it.
    page.get_by_role("main").evaluate("(el) => el.scrollTo(0, el.scrollHeight)")
    last = page.locator("main .nm-sample-row").last.bounding_box()
    assert last["y"] + last["height"] <= notice.bounding_box()["y"]
    notice.get_by_role("button", name="Close notice").click()
    notice.wait_for(state="detached")
