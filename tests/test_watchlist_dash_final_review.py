"""Dash's Watchlist tab: findings of plan 4d's final review.

A row switch drawn without the state it asks for changes nothing (no
operation is a flip), a custom list switched off whose file could not be
removed is stated under its own title and drawn again, and the first
``app-config`` a page receives carries no watchlist block.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dash.exceptions import PreventUpdate

from nanometa_live.core.watchlist.service import get_watchlist_service
from tests.dash_test_utils import get_callback_fn
from tests.test_watchlist_dash_service import (  # noqa: F401  (fixtures)
    FICTIVA,
    GAMMA,
    TULARENSIS,
    _call,
    _component_text,
    _delete,
    _entry,
    _key,
    _user_dir,
    _write_list,
    _wt,
    project,
    wl_app,
)

pytestmark = pytest.mark.callback


@pytest.mark.parametrize("values", [[None], [], None, ["maybe"]])
def test_a_row_switch_without_its_wanted_state_changes_nothing(project, wl_app, values):
    fn = get_callback_fn(wl_app, "watchlist-table-refresh.data",
                         input_contains="watchlist-row-toggle")
    key = _key(TULARENSIS)
    ids = [{"type": "watchlist-row-toggle", "index": key}]
    service = get_watchlist_service()
    version = service.version
    with patch.object(service, "set_entries_enabled",
                      wraps=service.set_entries_enabled) as op:
        with pytest.raises(PreventUpdate):
            _call(_wt(), fn, ids[0], [1], ids, values, 0)
    op.assert_not_called()
    assert service.version == version
    assert _entry(TULARENSIS).enabled


def test_a_list_whose_file_cannot_be_removed_is_stated_and_drawn_again(
        project, wl_app, monkeypatch):
    from nanometa_live.core.watchlist import service as ws
    path = _write_list(_user_dir(project), "gamma", GAMMA)
    service = get_watchlist_service()
    assert service.adopt_imported_list(path).ok
    real_unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self.name == "gamma.yaml":
            raise PermissionError(13, "Permission denied")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)
    state, alert = _delete(wl_app, "gamma")
    assert state["last_update"] == "delete-gamma"
    text = _component_text(alert)
    assert ws.FILE_NOT_REMOVED_TITLE in text
    assert ws.FILE_NOT_REMOVED_SENTENCE.format(
        name="Gamma list", kind="PermissionError") in text
    assert alert.color == "warning"
    assert path.exists()
    assert _key(FICTIVA) is None


def _store(layout, store_id):
    stack = [layout]
    while stack:
        node = stack.pop()
        if getattr(node, "id", None) == store_id:
            return node
        children = getattr(node, "children", None)
        if isinstance(children, (list, tuple)):
            stack.extend(children)
        elif children is not None:
            stack.append(children)
    raise AssertionError(store_id)


def test_the_first_app_config_carries_no_watchlist(tmp_path):
    """The watchlist service owns the watchlist: the page's first copy of
    the configuration is the follow's copy, without the boot
    configuration's ``watchlist`` block."""
    from nanometa_live.app import app as app_module
    config = {"data_dir": str(tmp_path), "project_dir": str(tmp_path),
              "watchlist": {"enabled": True, "builtin": ["alpha"],
                            "custom": [{"name": "Examplea", "taxid": 5}]},
              "update_interval_seconds": 30}
    app = app_module.create_app(config, str(tmp_path), MagicMock())
    for store_id in ("app-config", "saved-config-snapshot"):
        data = _store(app.layout, store_id).data
        assert "watchlist" not in data, store_id
        assert data["update_interval_seconds"] == 30
    assert "watchlist" in config   # the caller's configuration is not changed
