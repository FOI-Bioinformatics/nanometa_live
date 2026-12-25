"""The Watchlist from /v2 in a browser (plan 4d Task 12): the exit of plan 4d.

Every server here is the end-to-end server of ``conftest.py``: the API and
the /v2 page over the watchlist service that ``build_asgi_app`` installs,
and with ``full_dash`` the application's Dash interface beside them, both
reaching the one service in one process. The watchlist state file is the
project's (``<project>/.nanometa/watchlist_state.yaml``).

No request leaves the machine. The NCBI and GTDB clients are replaced in
the server's process by ``FakeTaxonomy`` (tests/e2e/watchlist_rig.py),
which answers from the name or taxid it is asked about; Verify and the
lookup reach it through ``taxonomy_api.get_ncbi_client`` and
``get_gtdb_client``, which the manager looks up at each call. A held fake
keeps a verification running until the test releases it, so Cancel is
pressed while the job is known to run, not after a guessed delay.

Expected sentences come from Python (the modules that write them), the
list names from ``GET /api/v1/watchlist``.
"""

import os
import re
import time
from pathlib import Path

import pytest

from .conftest import (
    dialog_opened, new_context, outside_requests, serious_violations, wait_until)
from .test_v2_dashboard import banner_title, strip_title
from .watchlist_rig import FakeTaxonomy, small_list, watchlist_config, write_list
from .budgets import check_budget

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
API = "/api/v1"
ANTHRACIS = "Bacillus anthracis"
#: The built-in list the tests switch on (Dash's "Food Safety" button).
FOODBORNE = "foodborne"
#: The budgets of the 129-entry list (design: large-watchlist invariants).
DOM_BUDGET = 3_000
PAYLOAD_BUDGET = 64 * 1024
#: The verdict on both pages after a switch in /v2. The hub ticks every
#: 10 s when idle, so a bound of 3 s holds only through the change's wake
#: and its event (measured 0.07 to 0.08 s at a load of 3 to 5; the rest is
#: margin for a loaded machine), not through a tick.
VERDICT_BOUND_S = 3.0
#: Dash's polling interval while warming up and during a run (10 s).
ACTIVE_POLL_S = 10.0

# The page's fixed words (frontend/src/watchlist/words.ts, Dash's).
TABLE_TITLE = "Monitored Pathogens"
FILES_TITLE = "Watchlist Files"
ADD_TITLE = "Add Custom Species"
VERIFY_ALL = "Verify Taxonomy IDs"
REPLACE = "Replace existing"
SAVE = "Save"
CANCEL = "Cancel"
DISABLE_ALL = "Disable All"
# Accessible names of the page's regions (OWN_WORDS).
NOTICES = "Watchlist notices"
VERIFY_NOTICES = "Verification notices"
IMPORT_NOTICES = "Import notices"
ADD_NOTICES = "Add notices"


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _load() -> float:
    return round(os.getloadavg()[0], 2)


# --------------------------------------------------------------------------- #
# What the server holds
# --------------------------------------------------------------------------- #

def _view(server, **params) -> dict:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return server.get_json(f"{API}/watchlist" + (f"?{query}" if query else ""))


def _list(server, list_id: str) -> dict:
    return next(wl for wl in _view(server)["lists"] if wl["list_id"] == list_id)


def _entry(server, name: str) -> dict:
    found = [e for e in _view(server, q=name.replace(" ", "+"))["entries"]
             if e["name"] == name]
    assert len(found) == 1, (name, found)
    return found[0]


def _service():
    from nanometa_live.core.watchlist.service import get_watchlist_service
    return get_watchlist_service()


def _state_file() -> Path:
    return Path(_service().path)


# --------------------------------------------------------------------------- #
# The /v2 page
# --------------------------------------------------------------------------- #

def _open(page, server, q: str = ""):
    page.goto(server + "/v2/watchlist" + (f"?q={q.replace(' ', '+')}" if q else ""))
    _expect()(page.get_by_role("heading", name=TABLE_TITLE)).to_be_visible()


def _row(page, name: str):
    """The table row of ``name`` (a nested list's row has no data-entry-id)."""
    return page.locator("tr[data-entry-id]").filter(
        has=page.get_by_text(name, exact=True))


def _switch(page, name: str):
    return _row(page, name).get_by_role("switch", name=f"Screen {name}")


def _answer(page, method: str, part: str):
    """``page.expect_response`` for ``method`` on a URL holding ``part``."""
    return page.expect_response(lambda r: r.request.method == method
                                and f"{API}/watchlist{part}" in r.url)


def _quick_start(page, name: str):
    section = page.locator("section.nm-wl-quick")
    return section.get_by_role("button", name=name, exact=True)


def _polite(page, label: str):
    return page.get_by_role("status", name=label)


def _assertive(page, label: str):
    return page.get_by_role("alert", name=label)


def _open_files(page):
    page.get_by_role("button", name=FILES_TITLE).click()
    _expect()(page.get_by_role("list", name="Built-in")).to_be_visible()


def _open_list(page, list_id: str, name: str):
    """Open one list of Watchlist Files and wait for its first entry."""
    page.locator(f"li[data-list-id='{list_id}']").get_by_role("button", name=name).click()
    region = page.get_by_role("region", name=f"Organisms of {name}")
    _expect()(region.locator("tbody tr").first).to_be_visible()
    return region


# --------------------------------------------------------------------------- #
# Dash's Watchlist tab
# --------------------------------------------------------------------------- #

def _open_dash_watchlist(page, server):
    page.goto(server + "/")
    page.locator("#close-welcome-modal").click()
    _expect()(page.locator("#welcome-modal")).to_have_count(0)
    page.locator(".tab-watchlist").click()
    _expect()(page.locator("#quick-start-foodborne")).to_be_visible()


class DashCalls:
    """Every Dash callback request of a page, as (outputs, changed inputs),
    with the status of its answer once it arrives (200: outputs written;
    204: PreventUpdate)."""

    def __init__(self, page):
        import json
        self.calls = []
        self._json = json
        page.on("request", self._request)
        page.on("response", self._response)

    def _request(self, request):
        if request.method != "POST" or not request.url.endswith("/_dash-update-component"):
            return
        try:
            body = self._json.loads(request.post_data or "{}")
        except ValueError:
            return
        self.calls.append({"request": request, "output": body.get("output", ""),
                           "changed": body.get("changedPropIds") or [], "status": None,
                           "body": None})

    def _response(self, response):
        for call in self.calls:
            if call["request"] is response.request:
                try:
                    call["body"] = response.text() if response.status == 200 else ""
                except Exception:          # a body gone from the browser's cache
                    call["body"] = None
                call["status"] = response.status

    def mark(self) -> int:
        return len(self.calls)

    def since(self, mark: int, output: str):
        return [c for c in self.calls[mark:] if output in c["output"]]

    def settle(self, page, quiet_ms: int = 1_500, timeout_s: float = 30):
        """Wait until every request has its answer and none came for ``quiet_ms``."""
        deadline = time.monotonic() + timeout_s
        last, quiet_since = len(self.calls), time.monotonic()
        while time.monotonic() < deadline:
            page.wait_for_timeout(100)
            if len(self.calls) != last or any(c["status"] is None for c in self.calls):
                last, quiet_since = len(self.calls), time.monotonic()
            elif time.monotonic() - quiet_since >= quiet_ms / 1000:
                return
        raise AssertionError("Dash's callbacks did not settle")


#: The outputs of Dash's watchlist follow (the notice armed by config.changed
#: or a tick, then the check that renders), and of the tab's stats render.
NOTICE_OUTPUT = "watchlist-follow-check.max_intervals"
RENDER_OUTPUT = "watchlist-follow-check.disabled@"
STATS_OUTPUT = "watchlist-stat-total.children"
FOLLOWED = '"followed-'


def _notices_by_event(calls, mark):
    """The follow's notices since ``mark`` that config.changed fired."""
    return [c for c in calls.since(mark, NOTICE_OUTPUT)
            if "config-announced.data" in c["changed"]]


def _followed_renders(calls, mark):
    """The follow's checks since ``mark`` that rendered a change."""
    return [c for c in calls.since(mark, RENDER_OUTPUT) if FOLLOWED in (c["body"] or "")]


def _dash_quick_start_on(page):
    """Dash draws a switched-on list's button filled (``btn-warning`` for
    Food Safety), a switched-off one outlined."""
    return page.locator("#quick-start-foodborne.btn-warning")


def _toggles_added(response) -> bool:
    """The answer to the callback Dash fires when row toggles are added."""
    import json
    request = response.request
    if request.method != "POST" or "_dash-update-component" not in request.url:
        return False
    try:
        body = json.loads(request.post_data or "{}")
    except ValueError:
        return False
    items = [i for g in body.get("inputs") or [] for i in (g if isinstance(g, list) else [g])]
    toggles = [i for i in items if isinstance(i.get("id"), dict)
               and i["id"].get("type") == "watchlist-row-toggle"]
    return bool(toggles) and not any(i.get("value") for i in toggles)


def _dash_search(page, text: str):
    """Search Dash's table and wait for its answer: until then the earlier
    table stays drawn (the box has ``debounce``), and a click on one of its
    rows can land on a button the answer replaces (seen in WebKit)."""
    box = page.locator("#watchlist-search-input")
    # Dash fires the row toggles' callback once when the answer adds them, with
    # no click count; a click while that request is unanswered was not sent
    # in WebKit (two of three runs), so its answer is awaited too.
    with page.expect_response(_toggles_added, timeout=20_000):
        box.fill(text)
        box.press("Enter")
    page.wait_for_function(
        """(text) => {
            const rows = [...document.querySelectorAll('button[id*="watchlist-row-toggle"]')]
            return rows.length > 0 && rows.every((b) => (b.title || '').endsWith(text))
        }""", arg=text, timeout=20_000)


def _dash_toggle(page, name: str, *, wanted_on: bool):
    """The row toggle of ``name``: titled by the state a click asks for."""
    title = f"{'Enable' if wanted_on else 'Disable'} {name}"
    return page.locator(f"button[title='{title}']")


# --------------------------------------------------------------------------- #
# 1. A change in /v2 is seen in Dash, and one in Dash is seen in /v2
# --------------------------------------------------------------------------- #

def test_a_switch_keeps_the_keyboard_focus(live_server, page, dataset_clear):
    """Every switch waits for a change's answer; the one pressed keeps the
    focus, and a user who has moved on is not brought back."""
    from .conftest import WATCHED_ENTRY
    server = live_server(dataset_clear)
    expect = _expect()
    _open(page, server)
    name = WATCHED_ENTRY["name"]
    switch = _switch(page, name)
    switch.focus()
    for state in (False, True):
        with _answer(page, "PUT", "/entries/enabled"):
            page.keyboard.press("Space")
        expect(switch).to_be_checked(checked=state)
        expect(switch).to_be_enabled()
        expect(switch).to_be_focused()
    search = page.get_by_role("searchbox").first
    with _answer(page, "PUT", "/entries/enabled"):
        page.keyboard.press("Space")
        search.focus()
    expect(switch).to_be_enabled()
    page.wait_for_timeout(300)
    expect(search).to_be_focused()


def test_a_change_in_v2_is_seen_in_dash_and_back(live_server, context, dataset_clear):
    """A list switched on in /v2 is on in an open Dash tab, noticed through
    config.changed and within one polling interval of the click; an entry
    switched off in Dash is off in the open /v2 page without a reload. The
    second direction is not timed against the polling interval: the /v2
    page refetches on config.changed and, without a stream, every 10 s."""
    server = live_server(dataset_clear, full_dash=True)
    outside: list = []
    dash, v2 = context.new_page(), context.new_page()
    for p in (dash, v2):
        p.on("request", outside_requests(server.origin, outside))
    calls = DashCalls(dash)
    _open_dash_watchlist(dash, server)                # opened first: it holds the stream
    _expect()(_dash_quick_start_on(dash)).to_have_count(0)
    _open(v2, server, q=ANTHRACIS)
    calls.settle(dash)
    mark = calls.mark()
    foodborne = _list(server, FOODBORNE)
    assert foodborne["enabled"] is False, foodborne

    # /v2 switches a list on; Dash's quick start shows it on.
    button = _quick_start(v2, foodborne["name"])
    _expect()(button).to_have_attribute("aria-pressed", "false")
    clicked = time.monotonic()
    with _answer(v2, "PUT", f"/lists/{FOODBORNE}") as answer:
        button.click()
    assert answer.value.status == 200, answer.value.text()
    _expect()(_polite(v2, NOTICES)).to_contain_text(answer.value.json()["sentence"])
    _expect()(button).to_have_attribute("aria-pressed", "true")
    assert _list(server, FOODBORNE)["enabled"] is True
    # The open Dash tab follows: noticed through config.changed (it marks
    # config-announced), within one polling interval of the click.
    _expect()(_dash_quick_start_on(dash)).to_have_count(1)
    took = time.monotonic() - clicked
    print(f"\n/v2 -> Dash quick start: {took:.2f} s (load {_load()})")
    assert _notices_by_event(calls, mark), [c["changed"] for c in calls.since(mark, NOTICE_OUTPUT)]
    assert took < ACTIVE_POLL_S, took

    # Dash switches the watched entry off; /v2 shows it off without a reload.
    _expect()(_switch(v2, ANTHRACIS)).to_be_checked()
    _dash_search(dash, ANTHRACIS)
    toggle = _dash_toggle(dash, ANTHRACIS, wanted_on=False)
    _expect()(toggle).to_be_visible()
    loads = []
    v2.on("request", lambda r: loads.append(r.url) if r.url.startswith(
        server + "/v2/watchlist") and r.resource_type == "document" else None)
    started = time.monotonic()
    toggle.click()
    _expect()(_dash_toggle(dash, ANTHRACIS, wanted_on=True)).to_be_visible()
    assert _entry(server, ANTHRACIS)["enabled"] is False
    _expect()(_switch(v2, ANTHRACIS)).not_to_be_checked()
    print(f"Dash -> /v2 entry switch: {time.monotonic() - started:.2f} s (load {_load()})")
    assert loads == [], "the /v2 page was reloaded"
    assert outside == []


def test_an_open_dash_watchlist_tab_follows_a_change_from_v2(live_server, context,
                                                             dataset_clear):
    """The quick start, the stats and the table of an open Dash tab follow a
    change made in /v2 (Task 12b; it did not until a reload), through the
    event: the follow that writes the change is the one config.changed
    fired, and it lands within one polling interval of the click."""
    server = live_server(dataset_clear, full_dash=True)
    dash = context.new_page()                  # opened first: it holds the stream
    calls = DashCalls(dash)
    _open_dash_watchlist(dash, server)
    v2 = context.new_page()
    _open(v2, server)
    name = _list(server, FOODBORNE)["name"]
    calls.settle(dash)
    mark = calls.mark()
    clicked = time.monotonic()
    with _answer(v2, "PUT", f"/lists/{FOODBORNE}") as answer:
        _quick_start(v2, name).click()
    assert answer.value.status == 200, answer.value.text()
    _expect()(_dash_quick_start_on(dash)).to_have_count(1, timeout=20_000)
    took = time.monotonic() - clicked
    calls.settle(dash)
    # The change was noticed through config.changed (the notice's changed
    # input is config-announced, armed: 200) and rendered once by the check
    # it armed. A polling tick is the follow's other Input and may notice the
    # same change first on a loaded machine, which is the documented fallback
    # and not a second render; whether the event or the tick wins that race
    # is not asserted (a tick's notice read 200 on a CI runner of
    # 2026-12-25). What must hold is the event path and the single render.
    notices = [(c["changed"], c["status"]) for c in calls.since(mark, NOTICE_OUTPUT)]
    assert [c["status"] for c in _notices_by_event(calls, mark)][:1] == [200], notices
    assert len(_followed_renders(calls, mark)) == 1, notices
    print(f"\n/v2 -> an open Dash tab: {took:.2f} s, noticed through "
          f"config-announced (load {_load()})")
    assert took < ACTIVE_POLL_S, took
    total = str(_view(server)["stats"]["total"])
    _expect()(dash.locator("#watchlist-stat-total")).to_have_text(total)
    _expect()(dash.locator("#watchlist-pathogen-count")).to_have_text(total)


def test_a_change_made_in_the_dash_tab_is_rendered_once(live_server, context,
                                                        dataset_clear):
    """A change made in the Dash tab moves the service's version, whose
    config.changed usually reaches the page before the change's own answer.
    The follow then must not render the change a second time: the stats
    render runs once (fix round 1 of Task 12)."""
    server = live_server(dataset_clear, full_dash=True)
    dash = context.new_page()                  # the only page: it holds the stream
    calls = DashCalls(dash)
    _open_dash_watchlist(dash, server)
    calls.settle(dash)
    mark = calls.mark()
    dash.locator("#quick-start-foodborne").click()
    _expect()(_dash_quick_start_on(dash)).to_have_count(1)
    # The event of this change reached the page and the follow answered it.
    deadline = time.monotonic() + 30
    while not any(c["status"] for c in _notices_by_event(calls, mark)):
        assert time.monotonic() < deadline, "no notice fired by this change's event"
        dash.wait_for_timeout(100)
    calls.settle(dash)
    stats = calls.since(mark, STATS_OUTPUT)
    notices = [(c["changed"], c["status"]) for c in calls.since(mark, NOTICE_OUTPUT)]
    renders = [(c["status"], c["body"]) for c in calls.since(mark, RENDER_OUTPUT)]
    print(f"\nafter one quick-start click: {len(stats)} stats render(s); "
          f"notices {notices}; checks {renders}")
    assert len(stats) == 1, (len(stats), notices, renders)
    assert _followed_renders(calls, mark) == [], renders


# --------------------------------------------------------------------------- #
# 2. A restart keeps lists, custom species, edits and verification
# --------------------------------------------------------------------------- #

CUSTOM = "Testus customus"
CUSTOM_TAXID = "424242"
EDITED_COMMON = "Anthrax, edited in /v2"
EDITED_THRESHOLD = "9"


def _add_custom(page, name: str, taxid: str, threshold: str) -> dict:
    page.get_by_role("button", name=ADD_TITLE).click()
    section = page.locator("section.nm-wl-card").filter(
        has=page.get_by_role("button", name=ADD_TITLE))
    section.get_by_label("Species Name").fill(name)
    section.get_by_label("Taxonomy ID").fill(taxid)
    section.get_by_label("Threat Level").select_option("high")
    section.get_by_label("Threshold").fill(threshold)
    with _answer(page, "POST", "/custom") as answer:
        section.get_by_role("button", name="Add", exact=True).click()
    assert answer.value.status == 200, answer.value.text()
    _expect()(_polite(page, ADD_NOTICES)).to_contain_text(answer.value.json()["sentence"])
    return answer.value.json()


def _edit(page, name: str, common: str, threshold: str) -> dict:
    _row(page, name).get_by_role("button", name=f"Edit {name}").click()
    dialog = page.get_by_role("dialog", name="Edit Pathogen Entry")
    _expect()(dialog).to_be_visible()
    dialog.get_by_label("Common Name").fill(common)
    dialog.get_by_label("Alert Threshold").fill(threshold)
    with _answer(page, "PUT", "/entries/") as answer:
        dialog.get_by_role("button", name=SAVE).click()
    assert answer.value.status == 200, answer.value.text()
    _expect()(dialog).to_be_hidden()
    return answer.value.json()


def _verify_one(page, name: str) -> dict:
    """Press the row's Verify and wait for the job to end; its job record."""
    with _answer(page, "POST", "/verify") as answer:
        _row(page, name).get_by_role("button", name=f"Verify {name}").click()
    assert answer.value.status == 202, answer.value.text()
    return answer.value.json()["job"]


def _job_ended(server, job_id: str, timeout_s: float = 60) -> dict:
    return wait_until(lambda: (lambda j: j if j["state"] in ("done", "failed", "cancelled")
                               else None)(server.get_json(f"{API}/jobs/{job_id}")),
                      timeout_s, f"job {job_id} to end")


def test_a_restart_keeps_lists_custom_species_edits_and_verification(
        live_server, context, dataset_clear, monkeypatch):
    fake = FakeTaxonomy().install(monkeypatch)
    server = live_server(dataset_clear)
    page = context.new_page()
    _open(page, server)

    # A list switched on, a custom species added, an entry edited and verified.
    name = _list(server, FOODBORNE)["name"]
    with _answer(page, "PUT", f"/lists/{FOODBORNE}") as answer:
        _quick_start(page, name).click()
    assert answer.value.status == 200, answer.value.text()
    _add_custom(page, CUSTOM, CUSTOM_TAXID, "7")
    _open(page, server, q=ANTHRACIS)
    _edit(page, ANTHRACIS, EDITED_COMMON, EDITED_THRESHOLD)
    job = _verify_one(page, ANTHRACIS)
    ended = _job_ended(server, job["id"])
    assert ended["state"] == "done", ended
    _expect()(_polite(page, VERIFY_NOTICES)).to_contain_text(ended["outcome_text"])
    assert fake.calls, "the verification did not reach the fake clients"

    before = {"lists": {wl["list_id"]: wl["enabled"] for wl in _view(server)["lists"]},
              "custom": _entry(server, CUSTOM), "edited": _entry(server, ANTHRACIS)}
    assert before["lists"][FOODBORNE] is True
    assert before["custom"]["custom"] is True
    assert before["custom"]["taxid"] == int(CUSTOM_TAXID)
    assert before["custom"]["alert_threshold"] == 7
    assert before["edited"]["common_name"] == EDITED_COMMON
    assert before["edited"]["alert_threshold"] == int(EDITED_THRESHOLD)
    assert before["edited"]["verification"] is not None, before["edited"]
    state_text = _state_file().read_text()

    # The program stops and starts again on the same project.
    again = live_server.restart(server)
    assert again != server
    after = {"lists": {wl["list_id"]: wl["enabled"] for wl in _view(again)["lists"]},
             "custom": _entry(again, CUSTOM), "edited": _entry(again, ANTHRACIS)}
    assert after == before
    assert _view(again)["startup_note"] is None
    assert _state_file().read_text() == state_text, "boot rewrote the state file"

    # And the page shows them.
    _open(page, again, q=ANTHRACIS)
    _expect()(_quick_start(page, name)).to_have_attribute("aria-pressed", "true")
    row = _row(page, ANTHRACIS)
    _expect()(row).to_contain_text(EDITED_COMMON)
    _expect()(row.get_by_role("button", name=f"details of {ANTHRACIS}")).to_be_visible()
    _expect()(_switch(page, ANTHRACIS)).to_be_checked()
    _open(page, again, q="Testus")
    _expect()(_switch(page, CUSTOM)).to_be_checked()
    _expect()(_row(page, CUSTOM)).to_contain_text(f"ID: {CUSTOM_TAXID}")


# --------------------------------------------------------------------------- #
# 3. An import with a replace
# --------------------------------------------------------------------------- #

IMPORT_NAME = "field_agents.yaml"
IMPORT_ID = "field_agents"


def _import(page, path: Path):
    """Choose ``path`` in Import YAML Watchlist; the answer to its POST
    (status and URL: its body may be gone from the browser's cache by the
    time it is read, so what the page states is checked instead)."""
    with _answer(page, "POST", "/imports") as answer:
        page.locator("input.nm-wl-file-input").set_input_files(str(path))
    return answer.value


def test_an_import_with_a_replace(live_server, context, dataset_clear, tmp_path):
    from nanometa_live.api.watchlist_jobs import IMPORTED, TITLES
    from nanometa_live.viewmodels.watchlist import IMPORT_EXISTS
    server = live_server(dataset_clear)
    first = write_list(tmp_path / "first" / IMPORT_NAME, small_list("Field agents", [
        {"name": "Importus primus", "taxid_ncbi": 777001, "threat_level": "high",
         "alert_threshold": 5},
        {"name": "Importus secundus", "taxid_ncbi": 777002, "threat_level": "moderate",
         "alert_threshold": 5}]))
    second = write_list(tmp_path / "second" / IMPORT_NAME, small_list("Field agents", [
        {"name": "Importus primus", "taxid_ncbi": 777001, "threat_level": "critical",
         "alert_threshold": 3},
        {"name": "Importus tertius", "taxid_ncbi": 777003, "threat_level": "high",
         "alert_threshold": 5},
        {"name": "Importus quartus", "taxid_ncbi": 777004, "threat_level": "low",
         "alert_threshold": 5}]))
    page = context.new_page()
    _open(page, server)
    _open_files(page)

    answer = _import(page, first)
    assert answer.status == 202, answer.status
    imported = IMPORTED.format(verb="Imported", name=IMPORT_NAME, count=2)
    _expect()(_polite(page, IMPORT_NOTICES)).to_contain_text(imported, timeout=30_000)
    listed = _list(server, IMPORT_ID)
    assert (listed["kind"], listed["enabled"], listed["entry_count"]) == ("custom", True, 2)
    custom = page.get_by_role("list", name="Custom")
    _expect()(custom.locator(f"li[data-list-id='{IMPORT_ID}']")).to_contain_text("2 pathogens")

    # The same name again: the replace offer, then the file is replaced.
    answer = _import(page, second)
    assert answer.status == 409, answer.status
    offer = _assertive(page, IMPORT_NOTICES)
    _expect()(offer).to_contain_text(TITLES["exists"])
    _expect()(offer).to_contain_text(IMPORT_EXISTS.format(name=IMPORT_NAME))
    assert _list(server, IMPORT_ID)["entry_count"] == 2      # nothing changed yet
    with _answer(page, "POST", "/imports") as replaced:
        offer.get_by_role("button", name=REPLACE).click()
    assert replaced.value.status == 202, replaced.value.status
    assert "replace=true" in replaced.value.url
    done = IMPORTED.format(verb="Replaced", name=IMPORT_NAME, count=3)
    _expect()(_polite(page, IMPORT_NOTICES)).to_contain_text(done, timeout=30_000)
    _expect()(custom.locator(f"li[data-list-id='{IMPORT_ID}']")).to_contain_text("3 pathogens")
    entries = server.get_json(f"{API}/watchlist/lists/{IMPORT_ID}/entries")["entries"]
    assert [(e["name"], e["threat_level"]) for e in entries] == [
        ("Importus primus", "critical"), ("Importus tertius", "high"),
        ("Importus quartus", "low")]
    assert _list(server, IMPORT_ID)["enabled"] is True
    names = {e["name"] for e in _view(server, q="Importus")["entries"]}
    assert names == {"Importus primus", "Importus tertius", "Importus quartus"}


# --------------------------------------------------------------------------- #
# 4. Verify, cancelled while it runs
# --------------------------------------------------------------------------- #

def test_verify_with_cancel(live_server, context, dataset_clear, monkeypatch):
    from nanometa_live.api.jobs import CANCELLED_TEXT
    from nanometa_live.api.watchlist_jobs import VERIFYING
    # The job's progress text up to its list of services, as Python writes it.
    validating = VERIFYING.split(" (")[0].format(current=1, total=1)
    fake = FakeTaxonomy(hold=True).install(monkeypatch)
    server = live_server(dataset_clear)
    page = context.new_page()
    _open(page, server, q=ANTHRACIS)
    version = _view(server)["version"]
    state_text = _state_file().read_text()
    assert _entry(server, ANTHRACIS)["verification"] is None

    try:
        with _answer(page, "POST", "/verify") as answer:
            page.get_by_role("button", name=VERIFY_ALL).click()
        assert answer.value.status == 202, answer.value.text()
        job_id = answer.value.json()["job"]["id"]
        assert fake.asked.wait(60), "the verification never reached the client"
        running = server.get_json(f"{API}/jobs/{job_id}")
        assert running["state"] == "running" and running["cancellable"] is True, running
        progress = _polite(page, VERIFY_NOTICES)
        _expect()(progress).to_contain_text(validating)
        with page.expect_response(lambda r: r.url.endswith(f"{API}/jobs/{job_id}/cancel")) as cancel:
            progress.get_by_role("button", name=CANCEL).click()
        assert cancel.value.status == 202, cancel.value.text()
    finally:
        fake.release.set()
    ended = _job_ended(server, job_id)
    assert ended["state"] == "cancelled", ended
    _expect()(_polite(page, VERIFY_NOTICES)).to_contain_text(CANCELLED_TEXT)
    # Nothing was recorded.
    assert _entry(server, ANTHRACIS)["verification"] is None
    assert _view(server)["version"] == version
    assert _state_file().read_text() == state_text

    # The same verification, not cancelled, is recorded: the cancel is what
    # kept the results out.
    fake.hold = False
    with _answer(page, "POST", "/verify") as answer:
        page.get_by_role("button", name=VERIFY_ALL).click()
    assert answer.value.status == 202, answer.value.text()
    done = _job_ended(server, answer.value.json()["job"]["id"])
    assert done["state"] == "done", done
    assert _entry(server, ANTHRACIS)["verification"] is not None
    assert _state_file().read_text() != state_text


# --------------------------------------------------------------------------- #
# 5. A page from another computer changes nothing
# --------------------------------------------------------------------------- #

LAN_PEER = ("192.168.1.9", 5555)


def _clicked(body: dict, component: str) -> bool:
    """A Dash callback request fired by a click on ``component`` (an id, or
    the ``type`` of a pattern-matching id): its changed input carries a
    click count. A pattern-matching component added to the page fires its
    callbacks too, with no click count; that request is not the click."""
    for group in body.get("inputs") or []:
        for item in group if isinstance(group, list) else [group]:
            ident = item.get("id")
            name = ident.get("type") if isinstance(ident, dict) else ident
            if name == component and item.get("property") == "n_clicks" and item.get("value"):
                return True
    return False


def _capture_click(page, component: str, act) -> str:
    """The body of the Dash callback request that ``act``'s click on
    ``component`` sends; the request is aborted, so it changes nothing."""
    import json
    held: list = []

    def handle(route):
        request = route.request
        try:
            body = json.loads(request.post_data or "{}")
        except ValueError:
            body = {}
        if request.method == "POST" and not held and _clicked(body, component):
            held.append(request.post_data)
            route.abort()
        else:
            route.fallback()
    page.route("**/_dash-update-component", handle)
    try:
        act()
        # Wait through Playwright, which runs the route handler only while
        # one of its calls is in progress (time.sleep would hold every
        # request of the page, the click's among them).
        deadline = time.monotonic() + 60
        while not held:
            if time.monotonic() > deadline:
                raise AssertionError(f"no Dash request of a click on {component}")
            page.wait_for_timeout(100)
    finally:
        page.unroute("**/_dash-update-component", handle)
    return held[0]


def test_a_lan_peer_changes_nothing(live_server, context, dataset_clear, tmp_path,
                                   monkeypatch):
    from fastapi.testclient import TestClient

    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE, cookie_name
    from nanometa_live.app.utils.config_follow import REMOTE_REFUSAL_TITLE
    fake = FakeTaxonomy().install(monkeypatch)
    server = live_server(dataset_clear, full_dash=True)
    v2, dash = context.new_page(), context.new_page()
    _open(v2, server)                                   # the write cookie
    port = int(server.rsplit(":", 1)[1])
    token = {c["name"]: c["value"] for c in context.cookies()}[cookie_name(port)]
    anthracis = _entry(server, ANTHRACIS)["entry_id"]
    custom_list = write_list(tmp_path / "lan.yaml", small_list("LAN", [
        {"name": "Lanus peerus", "taxid_ncbi": 888001, "threat_level": "high",
         "alert_threshold": 5}])).read_bytes()

    writes = [
        ("PUT", f"/watchlist/lists/{FOODBORNE}", {"json": {"enabled": True}}),
        ("DELETE", f"/watchlist/lists/{FOODBORNE}", {}),
        ("PUT", "/watchlist/entries/enabled", {"json": {"all": True, "enabled": False}}),
        ("PUT", f"/watchlist/entries/{anthracis}",
         {"json": {"fields": {"alert_threshold": 2}, "opened": {"alert_threshold": 5}}}),
        ("POST", "/watchlist/custom", {"json": {"name": "Lanus peerus",
                                                "threat_level": "high",
                                                "alert_threshold": 5}}),
        ("DELETE", f"/watchlist/custom/{anthracis}", {}),
        ("POST", "/watchlist/startup-note/dismiss", {}),
        ("POST", "/watchlist/imports?name=lan.yaml", {"content": custom_list}),
        ("POST", "/watchlist/verify", {"json": {"scope": "all", "databases": ["ncbi"]}}),
        ("POST", "/watchlist/lookup", {"json": {"name": "Lanus peerus",
                                                "databases": ["ncbi", "gtdb"]}}),
    ]
    # Every watchlist write route the application registers is in the list.
    paths = server.get_json(f"{API}/openapi.json")["paths"]
    registered = {(m.upper(), path) for path, item in paths.items()
                  if path.startswith(f"{API}/watchlist")
                  for m in item if m not in ("get", "head")}
    templates = {
        (m, f"{API}{re.sub(r'/(?:foodborne|' + anthracis + r')$', '/{x}', p.split('?')[0])}")
        for m, p, _ in writes}
    assert {(m, re.sub(r"\{[a-z_]+\}", "{x}", p)) for m, p in registered} == templates

    # Dash's quick start and row toggle as this machine's page sends them.
    _open_dash_watchlist(dash, server)
    quick = _capture_click(dash, "quick-start-foodborne",
                           lambda: dash.locator("#quick-start-foodborne").click())
    _dash_search(dash, ANTHRACIS)
    toggle = _dash_toggle(dash, ANTHRACIS, wanted_on=False)
    _expect()(toggle).to_be_visible()
    row = _capture_click(dash, "watchlist-row-toggle", toggle.click)

    state_text = _state_file().read_text()
    version = _view(server)["version"]
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    headers = {"Origin": server.origin, "Cookie": f"{cookie_name(port)}={token}"}
    lan = TestClient(server.app, base_url=server.origin, client=LAN_PEER)
    for method, path, body in writes:
        refused = lan.request(method, API + path, headers=headers, **body)
        assert refused.status_code == 403, (method, path, refused.text)
        assert (refused.json()["code"], refused.json()["detail"]) == (
            "loopback", LOOPBACK_SENTENCE), (method, path)
    for body in (quick, row):
        refused = lan.post("/_dash-update-component", content=body,
                           headers={"Origin": server.origin,
                                    "Content-Type": "application/json"})
        assert refused.status_code == 200, refused.text
        assert REMOTE_REFUSAL_TITLE in refused.text, refused.text
        assert LOOPBACK_SENTENCE in refused.text, refused.text

    # Nothing changed: the state file, the version, the jobs, the clients.
    assert _state_file().read_text() == state_text
    assert _view(server)["version"] == version
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before
    assert fake.calls == []
    assert _list(server, FOODBORNE)["enabled"] is False
    assert _entry(server, ANTHRACIS)["enabled"] is True

    # The same Dash requests from this machine do change the watchlist: the
    # refusal above was the peer's, not a malformed request's.
    local = TestClient(server.app, base_url=server.origin, client=("127.0.0.1", 50000))
    for body in (quick, row):
        assert local.post("/_dash-update-component", content=body,
                          headers={"Origin": server.origin,
                                   "Content-Type": "application/json"}).status_code == 200
    assert _list(server, FOODBORNE)["enabled"] is True
    assert _entry(server, ANTHRACIS)["enabled"] is False


# --------------------------------------------------------------------------- #
# 6. The 129-entry list within the budgets
# --------------------------------------------------------------------------- #

def test_the_129_entry_list_is_within_budgets(live_server, context, dataset_clear,
                                              tmp_path):
    from tests.watchlist_lists import bioshield_list
    data = bioshield_list()
    server = live_server.with_config(watchlist_config(
        tmp_path / "bioshield_project", dataset_clear.results_dir, "bioshield", data))
    listed = _list(server, "bioshield")
    assert (listed["enabled"], listed["entry_count"]) == (True, 129), listed
    payload = len(server.get_bytes(f"{API}/watchlist"))
    one_list = len(server.get_bytes(f"{API}/watchlist/lists/bioshield/entries"))

    page = context.new_page()
    _open(page, server)
    _expect()(page.locator("tr[data-entry-id]")).to_have_count(25)
    _open_files(page)
    region = _open_list(page, "bioshield", listed["name"])
    _expect()(region.locator("tbody tr")).to_have_count(25)
    elements = page.evaluate("document.getElementsByTagName('*').length")
    print(f"\n129 entries: {elements} elements with the table and one list open; "
          f"GET /watchlist {payload} bytes, the list's entries {one_list} bytes "
          f"(load {_load()})")
    assert elements <= DOM_BUDGET, elements
    assert payload <= PAYLOAD_BUDGET, payload


# --------------------------------------------------------------------------- #
# 7. Accessibility in both schemes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_watchlist_page_has_no_axe_violations_in_both_schemes(
        live_server, browser, run_axe, dataset_clear, scheme):
    server = live_server(dataset_clear)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", outside_requests(server.origin, outside))
        _open(page, server)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["page"] = run_axe(page)

        # A list opened: Food Safety, switched off, whose entries' switches
        # are disabled (the region itself is the tab stop).
        name = _list(server, FOODBORNE)["name"]
        _open_files(page)
        _open_list(page, FOODBORNE, name)
        page.get_by_role("button", name=ADD_TITLE).click()
        found["files and add"] = run_axe(page)

        _row(page, ANTHRACIS).get_by_role("button", name=f"Edit {ANTHRACIS}").click()
        _expect()(page.get_by_role("dialog", name="Edit Pathogen Entry")).to_be_visible()
        dialog_opened(page)
        found["edit dialog"] = run_axe(page)
        page.keyboard.press("Escape")

        page.get_by_role("button", name=DISABLE_ALL).click()
        dialog_opened(page)
        found["disable all"] = run_axe(page)
    finally:
        context.close()
    assert {k: serious_violations(v) for k, v in found.items()} == {
        "page": [], "files and add": [], "edit dialog": [], "disable all": []}
    assert outside == []


def test_an_opened_switched_off_list_has_no_axe_violations(live_server, context,
                                                           run_axe, dataset_clear):
    """Its entries' switches are disabled, so the scrolling region is the
    keyboard's way in (Task 12b; axe scrollable-region-focusable)."""
    server = live_server(dataset_clear)
    page = context.new_page()
    _open(page, server)
    name = _list(server, FOODBORNE)["name"]
    assert _list(server, FOODBORNE)["enabled"] is False
    _open_files(page)
    _open_list(page, FOODBORNE, name)
    assert serious_violations(run_axe(page)) == []


# --------------------------------------------------------------------------- #
# 8. The verdict follows a watchlist change made in /v2
# --------------------------------------------------------------------------- #

def test_the_verdict_follows_a_watchlist_change_from_v2(live_server, context,
                                                       dataset_with_detection):
    server = live_server(dataset_with_detection)
    before = server.get_json(f"{API}/verdict")["verdict"]
    assert before["state"] == "ACTION_REQUIRED", before
    board, page = context.new_page(), context.new_page()
    board.goto(server + "/v2/")
    _expect()(banner_title(board)).to_have_text(before["title"])
    _open(page, server, q=ANTHRACIS)
    _expect()(strip_title(page)).to_have_text(before["title"])

    clicked = time.monotonic()
    with _answer(page, "PUT", "/entries/enabled") as answer:
        _switch(page, ANTHRACIS).click()
    assert answer.value.status == 200, answer.value.text()
    wait_until(lambda: strip_title(page).text_content() != before["title"]
               and banner_title(board).text_content() != before["title"],
               VERDICT_BOUND_S + 30, "the verdict to leave ACTION REQUIRED")
    took = time.monotonic() - clicked
    after = server.get_json(f"{API}/verdict")["verdict"]
    print(f"\nverdict after the switch: {after['state']}, {took:.2f} s from the click "
          f"to both pages (load {_load()})")
    assert after["state"] != "ACTION_REQUIRED", after
    _expect()(strip_title(page)).to_have_text(after["title"])
    _expect()(banner_title(board)).to_have_text(after["title"])
    check_budget(took <= VERDICT_BOUND_S, took)
