"""An interval tick that supersedes a Dash request in flight loses nothing.

dash-renderer drops a callback request that is in flight when the same
callback is requested again, and does not carry over what had changed: when a
polling tick is the newer request, the server sees the tick alone. The gate of
the results-driven callbacks (``app/utils/debounce.py``) then has to find out
from the values that the tab has not drawn them. Here the first answer is held
in the browser until a tick has asked, which happens by itself when a tick
falls within the request's round trip.
"""

import pytest

from .on_demand_rig import TULARENSIS
from .test_v2_deployment import _expect
from .test_v2_on_demand import DASH_CARDS, DASH_WORKER_S, _open_dash_organisms
from .test_v2_watch_star import _entries
from .test_v2_watchlist import DashCalls

pytestmark = pytest.mark.e2e

TICK = """() => {
    window.__ticks = (window.__ticks || 1000) + 1;
    window.dash_clientside.set_props('update-interval',
                                     {n_intervals: window.__ticks});
}"""


class HeldRequest:
    """Holds the first request of one callback that ``changed`` fired."""

    def __init__(self, page, output: str, changed: str):
        self.output, self.changed, self.route = output, changed, None
        self.page, self.calls = page, DashCalls(page)
        page.route("**/_dash-update-component", self._hold)

    def _hold(self, route):
        body = route.request.post_data_json or {}
        if (self.route is None and self.output in body.get("output", "")
                and self.changed in (body.get("changedPropIds") or [])):
            self.route = route
        else:
            route.continue_()

    def _wait(self, ready, what: str) -> None:
        for _ in range(300):
            if ready():
                return
            self.page.wait_for_timeout(100)
        raise AssertionError(what)

    def superseded_by_a_tick(self) -> None:
        """Wait for the request, let a tick ask the same, release it."""
        self._wait(lambda: self.route is not None, "the request never came")
        mark = self.calls.mark()
        self.page.evaluate(TICK)
        self._wait(lambda: [c for c in self.calls.since(mark, self.output)
                            if c["status"] is not None],
                   "the tick did not ask for the callback")
        self.route.continue_()


@pytest.mark.parametrize("output, changed, shown", [
    ("main-results-due.data", "main-watchlist-store.data", DASH_CARDS),
    ("dashboard-verdict-banner.children", "watchlist-tab-state.data",
     "#dashboard-verdict-banner"),
])
def test_a_tick_during_a_request_loses_no_watchlist_change(
        on_demand, context, output, changed, shown):
    """The watched cards, and the verdict banner: with the change lost, the
    banner kept the verdict of the previous watchlist until the results
    changed."""
    server = on_demand.serve(full_dash=True)
    dash = context.new_page()
    _open_dash_organisms(dash, server)
    DashCalls(dash).settle(dash)
    drawn = dash.locator(shown)
    text = TULARENSIS if shown == DASH_CARDS else "ACTION REQUIRED"
    _expect()(drawn).to_contain_text(text)
    held = HeldRequest(dash, output, changed)
    dash.locator(f"{DASH_CARDS} button[id*='toggle-watch-entry']").first.click()
    dash.locator("#watch-confirm-off").click()
    held.superseded_by_a_tick()
    # The polling interval is 60 s here (no run is active), so the change is
    # drawn by the tick that superseded it and not by a later one.
    _expect()(drawn).not_to_contain_text(text, timeout=DASH_WORKER_S * 500)
    assert not _entries()[TULARENSIS][1]
