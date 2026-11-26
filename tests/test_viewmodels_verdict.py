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


def test_starting_run_is_screening(tmp_path):
    (tmp_path / "results").mkdir()
    cfg = {"main_dir": str(tmp_path / "results")}
    result = _gather(config=cfg, status={"running": True},
                     overall_status_starting=True)
    assert result.descriptor.state == "SCREENING"


def test_a_starting_flag_does_not_hide_results_on_disk(test_datasets):
    # The flag comes from a status cache that may be one render behind; the
    # results read for this verdict outrank it.
    cfg = {"main_dir": str(test_datasets["single_species"])}
    flagged = _gather(config=cfg, status={"running": True},
                      overall_status_starting=True)
    plain = _gather(config=cfg, status={"running": True},
                    overall_status_starting=False)
    assert flagged.descriptor.state == plain.descriptor.state != "SCREENING"


def test_old_names_still_import_from_the_tab():
    from nanometa_live.app.tabs import dashboard_tab
    from nanometa_live.viewmodels import verdict
    assert dashboard_tab._batch_progress_verdict_clause is \
        verdict.batch_progress_verdict_clause


def test_every_state_serialises(test_datasets):
    from nanometa_live.api.models import VerdictView
    cfg = {"main_dir": str(test_datasets["pathogen_detected"])}
    view = VerdictView.from_result(_gather(config=cfg, status={}))
    again = VerdictView.model_validate_json(view.model_dump_json())
    assert again == view
    assert view.title and view.subtitle is not None


def test_attribution_views_carry_pythons_sentence():
    from nanometa_live.core.utils.attribution import PathogenAttribution
    from nanometa_live.api.models import VerdictView
    from nanometa_live.viewmodels.verdict import VerdictResult
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    att = PathogenAttribution(pathogen="Francisella tularensis",
                              samples=["barcode11"],
                              below_threshold_samples=[], top_reads=34096)
    view = VerdictView.from_result(VerdictResult(
        descriptor=_standby_descriptor(), main_dir="/x",
        triggering_attribution=[att]))
    assert view.attribution[0].samples == ["barcode11"]
    assert view.attribution[0].resolved is True
    assert view.attribution[0].phrase


@pytest.mark.parametrize("running", [True, False])
def test_starting_matches_the_dash_cache(test_datasets, tmp_path, running):
    from nanometa_live.app.tabs.dashboard_helpers import _calculate_overall_status
    from nanometa_live.viewmodels.verdict import overall_status_starting
    for main_dir in [str(test_datasets["single_species"]), str(tmp_path)]:
        dash = _calculate_overall_status(main_dir, {}, ["All Samples"], running)
        assert overall_status_starting(main_dir, {"running": running}) == \
            (dash["status"] == "starting")


def test_validation_has_results_is_false_without_a_directory(tmp_path):
    from nanometa_live.viewmodels.verdict import validation_has_results
    assert validation_has_results(None) is False
    assert validation_has_results(str(tmp_path / "gone")) is False
