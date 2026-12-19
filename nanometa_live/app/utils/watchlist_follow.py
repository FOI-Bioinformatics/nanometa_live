"""The value a change writes to a tab's ``watchlist-tab-state`` Store
(plan 4d, Task 12 fix round 1).

Every render of the Watchlist tab, the entries snapshot of the background
workers and the verdict banner fire on ``watchlist-tab-state``. A change
made in the tab writes it with the watchlist service's version that change
produced, and ``follow_watchlist_service`` (``app/tabs/watchlist_tab.py``)
compares the service's version with it: a change made in this tab is then
rendered once, by its own answer, and not a second time by the follow that
its ``config.changed`` fires. Every writer of the Store uses
``tab_state``; ``tests/test_watchlist_dash_service.py`` fences that.
"""

from typing import Any, Dict, Optional

#: How long after the follow notices a change made elsewhere the tab checks
#: again and renders it. A change made in the tab itself sends its event
#: while its own answer is on the way (measured 0.1 to 0.3 s on a loaded
#: machine); by the check that answer has arrived and nothing is rendered
#: twice. A change made elsewhere reaches an open tab this much later.
FOLLOW_SETTLE_MS = 600


def current_version() -> Optional[str]:
    """The process's watchlist service version, or None without a service."""
    from nanometa_live.core.watchlist.service import get_watchlist_service
    service = get_watchlist_service()
    return service.version if service is not None else None


def tab_state(tag: Any) -> Dict[str, Any]:
    """``{"last_update": tag, "version": <service version now>}``: written
    after the change, so the version is the one the change produced (or the
    unchanged one, for a refusal)."""
    return {"last_update": tag, "version": current_version()}


def rendered_version(state: Any) -> Optional[str]:
    """The version a ``watchlist-tab-state`` value says the tab rendered."""
    return state.get("version") if isinstance(state, dict) else None
