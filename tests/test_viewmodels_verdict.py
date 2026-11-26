import pytest
from unittest.mock import patch

pytestmark = pytest.mark.unit

KW = dict(dir_seen=False, validation_has_results=False,
          overall_status_starting=False, available_samples=None)


def _gather(**over):
    from nanometa_live.viewmodels.verdict import gather_verdict
    return gather_verdict(**{**KW, **over})


def test_no_config_is_standby():
    assert _gather(config=None, status=None).descriptor.state == "STANDBY"


def test_empty_watchlist_is_not_screened(test_datasets):
    # A detection outranks NOT_SCREENED, so the match is emptied as well as
    # the watchlist; both names are patched where gather_verdict reads them.
    from nanometa_live.viewmodels import verdict
    cfg = {"main_dir": str(test_datasets["pathogen_detected"])}
    with patch.object(verdict, "_get_active_watchlist_entries",
                      return_value=[]), \
         patch.object(verdict, "_check_pathogens_both",
                      return_value=([], [])):
        result = _gather(config=cfg, status={})
    assert result.descriptor.state == "NOT_SCREENED"
    assert result.main_dir == cfg["main_dir"]


def test_load_failure_is_results_unreadable(test_datasets):
    from nanometa_live.viewmodels import verdict
    cfg = {"main_dir": str(test_datasets["single_species"])}
    with patch.object(verdict, "load_kraken_data",
                      side_effect=ValueError("truncated report")):
        result = _gather(config=cfg, status={"running": True})
    assert result.descriptor.state == "RESULTS_UNREADABLE"


def test_lost_directory_is_results_unavailable(tmp_path):
    cfg = {"main_dir": str(tmp_path / "gone")}
    result = _gather(config=cfg, status={"running": True}, dir_seen=True)
    assert result.descriptor.state == "RESULTS_UNAVAILABLE"


def test_never_created_directory_is_not_called_lost(tmp_path):
    cfg = {"main_dir": str(tmp_path / "not-yet")}
    result = _gather(config=cfg, status={}, dir_seen=False)
    assert result.descriptor.state == "STANDBY"


def test_starting_run_is_screening(test_datasets):
    cfg = {"main_dir": str(test_datasets["single_species"])}
    result = _gather(config=cfg, status={"running": True},
                     overall_status_starting=True)
    assert result.descriptor.state == "SCREENING"


def test_old_names_still_import_from_the_tab():
    from nanometa_live.app.tabs import dashboard_tab
    from nanometa_live.viewmodels import verdict
    assert dashboard_tab._batch_progress_verdict_clause is \
        verdict.batch_progress_verdict_clause
