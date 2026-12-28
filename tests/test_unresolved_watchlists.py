"""A watchlist switched on must exist, or the operator hears it.

Round-4 audit, H24 (observed live 2026-09-01 22:46): a config with
``watchlist: {enabled: true, builtin: [bioshield_agents]}`` under a new
config filename got a new project directory whose watchlist folder was
empty; ``bioshield_agents`` is not a package built-in. The manager loaded
zero entries, the Watchlist tab showed 0 total, and readiness said "No
watchlist enabled" as if the operator had chosen none.

Since plan 4d (decision 8, closing plan 4b ruling 17) the lists asked about
are the live watchlist's (the watchlist service's, or the project's state
file), not a ``watchlist`` block of the configuration, which no longer holds
one.
"""

import pytest

from nanometa_live.core.watchlist import watchlist_manager as wm
from nanometa_live.core.watchlist.state_file import WatchlistState
from nanometa_live.core.workflow.readiness_checker import ReadinessChecker, Severity

pytestmark = pytest.mark.unit


@pytest.fixture
def isolated_loader(tmp_path, monkeypatch):
    """A loader whose user and project dirs are empty temp dirs, and a
    fresh manager."""
    from nanometa_live.core.watchlist.watchlist_loader import WatchlistLoader
    project = tmp_path / "project"
    project.mkdir()
    user = tmp_path / "user_watchlists"
    user.mkdir()
    loader = WatchlistLoader(project_dir=project, user_dir=user)
    monkeypatch.setattr(wm, "_watchlist_loader", loader)
    wm.reset_watchlist_manager()
    yield loader
    wm.reset_watchlist_manager()


def _live(*lists):
    """The live watchlist with ``lists`` switched on."""
    wm.get_watchlist_manager().apply_state(
        WatchlistState(enabled_lists=list(lists), disabled=[], custom=[],
                       overrides=[], verification=[]),
        list_dirs_config={})


class TestUnresolvedWatchlistIds:
    def test_missing_list_is_reported_with_search_dirs(self, isolated_loader):
        _live("bioshield_agents")
        missing = wm.unresolved_watchlist_ids({})
        assert list(missing) == ["bioshield_agents"]
        assert any("user_watchlists" in d for d in missing["bioshield_agents"])

    def test_package_builtin_resolves(self, isolated_loader):
        _live("clinical_pathogens")
        assert wm.unresolved_watchlist_ids({}) == {}

    def test_a_configuration_block_is_not_read(self, isolated_loader):
        """A block in an older configuration names lists the live watchlist
        does not hold: neither its missing list is reported nor does it hide
        a missing list of the live watchlist."""
        _live("clinical_pathogens")
        assert wm.unresolved_watchlist_ids(
            {"watchlist": {"enabled": True, "builtin": ["bioshield_agents"]}}) == {}
        _live("bioshield_agents")
        assert list(wm.unresolved_watchlist_ids(
            {"watchlist": {"enabled": True, "builtin": ["clinical_pathogens"]}})) == [
                "bioshield_agents"]

    def test_readiness_sees_it_too(self, isolated_loader):
        _live("bioshield_agents")
        result = ReadinessChecker()._check_watchlist_names_resolve({})
        assert result.passed is False
        assert result.severity == Severity.CRITICAL

    def test_no_list_switched_on(self, isolated_loader):
        _live()
        assert wm.unresolved_watchlist_ids({}) == {}
        assert wm.unresolved_watchlist_ids(None) == {}


class TestReadinessNamesTheMissingList:
    def test_missing_list_is_critical(self, isolated_loader):
        _live("bioshield_agents")
        result = ReadinessChecker()._check_watchlist_names_resolve({})
        assert result.passed is False
        assert result.severity == Severity.CRITICAL
        assert "bioshield_agents" in result.message
        assert result.details and "Searched" in result.details
        # Ruling E: the row describes the live watchlist, not the
        # configuration, which holds no watchlist since plan 4d.
        assert result.message == (
            "Switched-on watchlist(s) were not found: bioshield_agents")

    def test_resolved_lists_pass(self, isolated_loader):
        _live("clinical_pathogens")
        result = ReadinessChecker()._check_watchlist_names_resolve({})
        assert result.passed is True
        assert result.message == "Every switched-on watchlist was found"
