"""The Watch star of the Organisms page in a browser (plan 4g Task 14).

The server is the one of ``tests/e2e/on_demand_rig.py``: *Francisella
tularensis* is the one watched organism (critical, above its threshold), the
results also hold its genus, *Escherichia coli* and a database node that two
watched organisms can share. No taxid mapping of the database is loaded. The
watchlist is the watchlist service's, which Dash, the verdict and the API
read.
"""

import pytest

from tests.test_api_on_demand import MALLEI, NODE, PSEUDOMALLEI

from .on_demand_rig import COLI, TULARENSIS
from .test_v2_deployment import API, DASH_FOLLOW_S, _expect
from .test_v2_on_demand import DASH_CARDS, _open_dash_organisms, _open_organisms
from .test_v2_watchlist import DashCalls

pytestmark = pytest.mark.e2e

STAR = "button.nm-org-star"
STRIP_TITLE = "header.nm-banner .nm-strip-link .nm-strip-title"
NOTICES = "[data-watch-notices]"


def _service():
    from nanometa_live.core.watchlist.service import get_watchlist_service
    return get_watchlist_service()


def _entries() -> dict:
    """{name: (stable id, switched on, threat level)} of the watchlist."""
    return {entry.name: (entry_id, entry.enabled, entry.threat_level.value)
            for entry_id, (_key, entry)
            in _service().manager.entries_by_id().items()}


def _star(page, name: str):
    return page.locator(f"{STAR}[aria-label='Watch {name}']")


def _press(page, name: str) -> str:
    """Press the star of ``name``; what the page says of it."""
    with page.expect_response(lambda r: r.request.method == "PUT"
                              and API in r.url) as answer:
        _star(page, name).click()
    assert answer.value.status == 200, answer.value.text()
    sentence = answer.value.json()["sentence"]
    _expect()(page.locator(NOTICES)).to_contain_text(sentence)
    return sentence


def _ask(page, star):
    """Press a star whose organism has a present alert: the dialog that asks
    first, with the focus on "Keep watching" in /v2."""
    star.click()
    dialog = page.get_by_role("dialog")
    _expect()(dialog).to_contain_text(f"{TULARENSIS} has a present alert with ")
    _expect()(dialog).to_contain_text("its alert is no longer raised")
    return dialog


def _dash_follows(dash, calls, mark, *, holds):
    """The Dash watched cards follow a star change; when they do not, the
    tab's callback traffic since ``mark`` is printed.

    The assertion failed on two CI runs (2026-12-24 and 2026-12-28), before
    the trace was printed. A loop of star changes failed the same way on a
    laptop: an interval tick asked for ``main-results-due`` while the answer
    to the change was on its way, the renderer dropped that answer, and the
    gate took the tick for an idle one. Fixed in ``app/utils/debounce.py``
    (``tests/e2e/test_dash_superseded_request.py``). In a new failure, look
    first for a ``main-results-due`` request by ``update-interval`` alone
    that ended with 204, and whether the worker was asked for at all.
    """
    cards = dash.locator(DASH_CARDS)
    expect = _expect()(cards)
    check = expect.to_contain_text if holds else expect.not_to_contain_text
    try:
        check(TULARENSIS, timeout=DASH_FOLLOW_S * 1000)
    except AssertionError:
        print("\nThe Dash tab's callbacks since the change:")
        for call in calls.since(mark, ""):
            print(f"  {call['changed']} -> {call['output'][:140]} "
                  f"[{call['status']}]")
        raise


def _verdict(server) -> str:
    return server.get_json(f"{API}/verdict")["verdict"]["state"]


def test_the_star_off_and_on_restores_the_entry_and_the_verdict(on_demand, context):
    """The star of the critical organism asks first, and nothing changes
    while it asks nor after "Keep watching". Switched off it leaves the
    watched section, and the next press brings back the same entry, with its
    threat level; the verdict alarms as before. An open Dash tab shows both
    changes."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open_organisms(page, server)
    _open_dash_organisms(dash, server)
    calls = DashCalls(dash)
    before, custom = _entries(), _service().state().custom
    title = page.locator(STRIP_TITLE)
    expect(title).to_have_text("ACTION REQUIRED")
    expect(_star(page, TULARENSIS)).to_have_attribute("aria-pressed", "true")

    for leave in (lambda d: d.get_by_role("button", name="Keep watching").click(),
                  lambda _d: page.keyboard.press("Escape")):
        dialog = _ask(page, _star(page, TULARENSIS))
        expect(dialog.get_by_role("button", name="Keep watching")).to_be_focused()
        assert _entries() == before
        assert _verdict(server) == "ACTION_REQUIRED"
        leave(dialog)
        expect(dialog).to_have_count(0)
        expect(_star(page, TULARENSIS)).to_be_focused()
    assert _entries() == before
    expect(title).to_have_text("ACTION REQUIRED")

    follow_mark = calls.mark()
    _ask(page, _star(page, TULARENSIS)).get_by_role(
        "button", name="Switch off").click()
    expect(page.locator(NOTICES)).to_contain_text(
        f"{TULARENSIS} is off. Its alert is no longer raised.")
    expect(_star(page, TULARENSIS)).to_have_attribute("aria-pressed", "false")
    expect(_star(page, TULARENSIS)).to_be_focused()
    expect(title).not_to_have_text("ACTION REQUIRED")
    assert _verdict(server) != "ACTION_REQUIRED"
    entry_id, enabled, level = before[TULARENSIS]
    assert _entries() == {**before, TULARENSIS: (entry_id, False, level)}
    _dash_follows(dash, calls, follow_mark, holds=False)

    follow_mark = calls.mark()
    _press(page, TULARENSIS)
    expect(_star(page, TULARENSIS)).to_have_attribute("aria-pressed", "true")
    expect(title).to_have_text("ACTION REQUIRED")
    assert _entries() == before
    assert _service().state().custom == custom       # none was added
    _dash_follows(dash, calls, follow_mark, holds=True)


def test_the_star_of_dash_asks_the_same(on_demand, context):
    server = on_demand.serve(full_dash=True)
    dash = context.new_page()
    expect = _expect()
    _open_dash_organisms(dash, server)
    calls = DashCalls(dash)
    before = _entries()
    star = dash.locator(f"{DASH_CARDS} button[id*='toggle-watch-entry']").first
    dialog = _ask(dash, star)
    dialog.get_by_role("button", name="Keep watching").click()
    expect(dialog).to_have_count(0)
    assert _entries() == before and _verdict(server) == "ACTION_REQUIRED"

    # Closed without an answer, it asks again.
    dialog = _ask(dash, star)
    dash.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert _entries() == before

    mark = calls.mark()
    _ask(dash, star).get_by_role("button", name="Switch off").click()
    expect(dialog).to_have_count(0)
    expect(dash.locator("body")).to_contain_text(
        f"{TULARENSIS} is off. Its alert is no longer raised.")
    _dash_follows(dash, calls, mark, holds=False)
    assert not _entries()[TULARENSIS][1]


def test_a_species_is_added_by_its_star_and_a_genus_has_none(on_demand, context):
    """The star adds species, so a genus row that no entry counts offers none."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    _open_dash_organisms(dash, server)
    page.goto(server + "/v2/organisms?ranks=G&ranks=S")
    genus = page.get_by_role("listitem", name="Francisella", exact=True)
    expect(genus).to_be_visible()
    expect(genus.locator(STAR)).to_have_count(0)
    expect(page.locator(f"{STAR}[aria-label='Watch Francisella']")).to_have_count(0)
    expect(_star(page, COLI)).to_have_attribute("aria-pressed", "false")
    _press(page, COLI)
    expect(_star(page, COLI)).to_have_attribute("aria-pressed", "true")
    assert _entries()[COLI][1:] == (True, "moderate")
    expect(dash.locator(DASH_CARDS)).to_contain_text(
        COLI, timeout=DASH_FOLLOW_S * 1000)


def test_a_star_of_a_shared_node_switches_only_its_own_entry(on_demand, context):
    """Two watched organisms counted under one database node: each card's
    star is its own entry's."""
    server = on_demand.serve(full_dash=True)
    page, dash = context.new_page(), context.new_page()
    expect = _expect()
    for name, taxid in ((MALLEI, 13373), (PSEUDOMALLEI, 28450)):
        added = _service().add_custom(
            {"name": name, "taxid": taxid, "db_taxid": NODE})
        assert added.ok, added
    _open_organisms(page, server)
    _open_dash_organisms(dash, server)
    for name in (MALLEI, PSEUDOMALLEI):
        expect(_star(page, name)).to_have_attribute("aria-pressed", "true")
        expect(dash.locator(DASH_CARDS)).to_contain_text(name)

    _press(page, MALLEI)
    expect(_star(page, MALLEI)).to_have_count(0)
    expect(_star(page, PSEUDOMALLEI)).to_have_attribute("aria-pressed", "true")
    held = _entries()
    assert (held[MALLEI][1], held[PSEUDOMALLEI][1]) == (False, True)
    expect(dash.locator(DASH_CARDS)).not_to_contain_text(
        MALLEI, timeout=DASH_FOLLOW_S * 1000)
    expect(dash.locator(DASH_CARDS)).to_contain_text(PSEUDOMALLEI)
