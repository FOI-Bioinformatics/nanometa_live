"""The watchlist write routes: findings of plan 4d's final review.

A threshold or taxid that is not a finite number is ``invalid`` (it was
``not_saved`` with a traceback in the log), and a custom list switched off
whose file could not be removed answers ``file_not_removed`` under its own
title (it was ``not_saved``, "the watchlist is unchanged", although the
list was switched off).
"""

from __future__ import annotations

import pytest
import yaml

from nanometa_live.core.watchlist.watchlist_manager import _get_watchlist_loader
from tests.test_api_watchlist import (  # noqa: F401  (fixture)
    FICTIVA,
    TULARENSIS,
    _entry_of,
    _refusal,
    rig,
)
from tests.test_watchlist_service import BETA, _write_list

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", ["inf", "nan", "1e400", "-inf", "Infinity"])
def test_a_threshold_that_is_not_finite_is_invalid(rig, caplog, value):
    from nanometa_live.core.watchlist.service import entry_values
    version, state = rig.service.version, rig.state_text()
    opened = entry_values(_entry_of(rig, TULARENSIS))
    edit = _refusal(rig.write("PUT", f"/watchlist/entries/{TULARENSIS}", {
        "fields": {"alert_threshold": value}, "opened": opened}), "invalid")
    assert "Alert threshold" in edit["detail"]
    added = _refusal(rig.write("POST", "/watchlist/custom", {
        "name": "Examplea fictiva", "threat_level": "high",
        "alert_threshold": value}), "invalid")
    assert "Alert threshold" in added["detail"]
    taxid = _refusal(rig.write("POST", "/watchlist/custom", {
        "name": "Examplea fictiva", "threat_level": "high",
        "alert_threshold": 5, "taxid": value}), "invalid")
    assert "Taxonomy ID" in taxid["detail"]
    assert rig.service.version == version and rig.state_text() == state
    assert _entry_of(rig, FICTIVA) is None
    assert "Traceback" not in caplog.text
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_a_list_whose_file_cannot_be_removed_says_it_is_switched_off(rig, monkeypatch):
    from nanometa_live.core.watchlist import service as ws
    user = rig.project / ".nanometa" / "watchlists"
    path = _write_list(user, "mine", BETA)
    _get_watchlist_loader().invalidate_cache()
    assert rig.write("PUT", "/watchlist/lists/mine", {"enabled": True}).status_code == 200
    version = rig.service.version
    real_unlink = type(path).unlink

    def refuse(self, *args, **kwargs):
        if self.name == "mine.yaml":
            raise PermissionError(13, "Permission denied", str(self))
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "unlink", refuse)
    r = rig.write("DELETE", "/watchlist/lists/mine")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "file_not_removed"
    assert body["title"] == ws.FILE_NOT_REMOVED_TITLE
    assert body["detail"] == ws.FILE_NOT_REMOVED_SENTENCE.format(
        name="Beta list", kind="PermissionError")
    assert str(rig.project) not in r.text
    assert rig.service.version != version
    assert "mine" not in yaml.safe_load(rig.state_text())["enabled_lists"]
    assert path.exists()
