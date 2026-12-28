"""last-session.yaml carries no watchlist (plan 4d, decision 7).

``autosave_session_config`` used to write the live manager's watchlist block
into last-session.yaml, and to preserve the file's block where the manager
was empty (a background worker). The watchlist service keeps the watchlist
in the project's state file now, and the configuration holds none: the
autosave writes no ``watchlist`` key, whatever the manager or the
configuration holds.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from nanometa_live.app.tabs.config_tab_helpers import autosave_session_config
from nanometa_live.core.utils.paths import NanometaPaths


def _configs_dir(tmp_path):
    d = Path(NanometaPaths.from_config({"data_dir": str(tmp_path)}).configs)
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_the_session_file_carries_no_watchlist(tmp_path):
    configs = _configs_dir(tmp_path)
    (configs / "last-session.yaml").write_text(yaml.safe_dump({
        "kraken_db": "/old/db",
        "watchlist": {"pathogens": [{"taxid_ncbi": 263}]},
    }))
    mgr = MagicMock(_loaded=True)
    mgr.export_config.return_value = {"pathogens": [{"taxid_ncbi": 999}]}
    with patch(
        "nanometa_live.core.watchlist.watchlist_manager.get_watchlist_manager",
        return_value=mgr,
    ):
        autosave_session_config({"data_dir": str(tmp_path), "kraken_db": "/new/db",
                                 "watchlist": {"enabled": True}})
    saved = yaml.safe_load((configs / "last-session.yaml").read_text())
    assert saved["kraken_db"] == "/new/db"
    assert "watchlist" not in saved
    mgr.export_config.assert_not_called()
