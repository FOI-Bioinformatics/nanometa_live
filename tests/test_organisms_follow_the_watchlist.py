"""Dash's Organisms tab follows every change of the watchlist.

Its watched cards are built in a background worker from two Stores, the
entries snapshot (``watchlist-entries-snapshot``) and the list of active
entries (``main-watchlist-store``), and the second is what asks for a build.
Since plan 4d a change of the watchlist writes no configuration, and the
list was read again only on ``app-config``: a change made in the Watchlist
tab, in ``/v2`` or in another tab reached the Organisms tab only with the next
results, while the verdict above it had changed at once (found by the browser
tests of plan 4g Task 14).
"""

from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.core.watchlist.service import get_watchlist_service
from tests.dash_test_utils import get_callback_fn
from tests.test_watchlist_dash_service import (  # noqa: F401 (fixtures)
    TULARENSIS, main_app, project)

SNAPSHOT = "watchlist-entries-snapshot"


def _sync(app, held, *fired):
    from nanometa_live.app.tabs import main_tab
    fn = get_callback_fn(app, "main-watchlist-store", input_contains="app-config")
    ctx = MagicMock(triggered_id=fired[0] if fired else None,
                    triggered_prop_ids={f"{f}.data": f for f in fired})
    with patch.object(main_tab, "ctx", ctx):
        return fn({"main_dir": "/x"}, [], held)[0]


def test_the_list_is_read_again_after_the_snapshot_of_a_change(project, main_app):
    """The snapshot is written on every change, wherever it was made, and is
    in the page before the build that reads it is asked for."""
    held = _sync(main_app, [])
    assert "Francisella tularensis" in [e["name"] for e in held]

    assert get_watchlist_service().set_entries_enabled([TULARENSIS], False).ok
    off = _sync(main_app, held, SNAPSHOT)
    assert "Francisella tularensis" not in [e["name"] for e in off]

    assert get_watchlist_service().set_entries_enabled([TULARENSIS], True).ok
    assert _sync(main_app, off, SNAPSHOT) == held


def test_a_threat_level_that_changed_is_a_change_of_the_list(project, main_app):
    """A watched card shows it."""
    held = _sync(main_app, [])
    service = get_watchlist_service()
    _key, entry = service.manager.entries_by_id()[TULARENSIS]
    opened = {"threat_level": entry.threat_level.value}
    wanted = "low" if opened["threat_level"] != "low" else "high"
    assert service.update_entry(
        TULARENSIS, {"threat_level": wanted}, opened).ok
    assert _sync(main_app, held, SNAPSHOT) != held


def test_an_edited_annotation_is_a_change_of_the_list(project, main_app):
    """A watched card shows it too; the build reads it from the snapshot."""
    held = _sync(main_app, [])
    service = get_watchlist_service()
    _key, entry = service.manager.entries_by_id()[TULARENSIS]
    assert service.update_entry(TULARENSIS, {"annotation": "call the lab"},
                                {"annotation": entry.annotation}).ok
    assert _sync(main_app, held, SNAPSHOT) != held


def test_a_snapshot_of_the_same_list_asks_for_no_build(project, main_app):
    """The snapshot is also written when a list is opened in the Watchlist
    tab; each write of the list starts a process."""
    held = _sync(main_app, [])
    with pytest.raises(PreventUpdate):
        _sync(main_app, held, SNAPSHOT)
    # Called with no changed property, or with the configuration among them,
    # it writes the list as it is. (At a page load the browser names the
    # snapshot alone, so a list equal to the session's is not written.)
    assert _sync(main_app, held) == held
    assert _sync(main_app, held, "app-config", SNAPSHOT) == held


def test_a_star_writes_the_list_as_the_snapshot_does(project, main_app):
    """So that a star's own answer is not built a second time."""
    from nanometa_live.app.tabs.main_tab import _watchlist_store_data
    written = _watchlist_store_data(get_watchlist_service().manager)
    with pytest.raises(PreventUpdate):
        _sync(main_app, written, SNAPSHOT)
