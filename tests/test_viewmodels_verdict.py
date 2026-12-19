import pytest
from unittest.mock import patch

pytestmark = pytest.mark.unit

KW = dict(dir_seen=False, validation_has_results=False,
          available_samples=None)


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
    result = _gather(config=cfg, status={"running": True})
    assert result.descriptor.state == "SCREENING"


def test_a_run_into_a_folder_not_yet_created_is_screening(tmp_path):
    # F6: the folder is created during the launch, after the click. The run
    # is active and nothing has been read, which is "starting"; it used
    # to depend on a flag the caller passed, and the banner's was stale.
    cfg = {"main_dir": str(tmp_path / "not-yet")}
    result = _gather(config=cfg, status={"running": True}, dir_seen=False)
    assert result.descriptor.state == "SCREENING"


def test_starting_is_not_an_argument():
    # One definition, decided from the read the verdict itself makes, so
    # the banner and the API cannot be handed different answers.
    import inspect
    from nanometa_live.viewmodels import verdict
    assert "overall_status_starting" not in inspect.signature(
        verdict.gather_verdict).parameters
    assert not hasattr(verdict, "overall_status_starting")


def test_a_running_run_with_results_on_disk_is_not_screening(test_datasets):
    cfg = {"main_dir": str(test_datasets["single_species"])}
    result = _gather(config=cfg, status={"running": True})
    assert result.descriptor.state != "SCREENING"


@pytest.mark.parametrize("labels, said", [
    (["BLASTN_VALIDATION (barcode01)"], None),
    (["CHOPPER (a.fastq.gz)", "BLASTN_VALIDATION (barcode01)"],
     "1 pipeline task failed and were skipped"),
    (["CHOPPER (a.fastq.gz)", "CHOPPER (b.fastq.gz)"],
     "2 pipeline tasks failed and were skipped"),
    ([], "2 pipeline tasks failed and were skipped")])
def test_a_failed_confirmation_check_loses_no_reads(test_datasets, labels, said):
    """Its reads are counted: confirmation testing reads what was
    classified already."""
    from nanometa_live.viewmodels import verdict
    cfg = {"main_dir": str(test_datasets["pathogen_detected"])}
    hit = {"name": "Bacillus anthracis", "taxid": 1392, "detected_taxid": 1392,
           "reads": 900, "threat_level": "critical", "alert_threshold": 10}
    with patch.object(verdict, "_get_active_watchlist_entries",
                      return_value=[hit]), \
         patch.object(verdict, "_check_pathogens_both",
                      return_value=([hit], [])):
        descriptor = _gather(config=cfg, status={
            "running": True, "processes_failed": 2, "failed_tasks": labels,
        }).descriptor
    assert descriptor.state == "ACTION_REQUIRED"
    subtitle = descriptor.subtitle
    if said is None:
        assert "not in these counts" not in subtitle
    else:
        assert said in subtitle and "not in these counts" in subtitle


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
    for main_dir in [str(test_datasets["single_species"]), str(tmp_path)]:
        dash = _calculate_overall_status(main_dir, {}, ["All Samples"], running)
        state = _gather(config={"main_dir": main_dir},
                        status={"running": running}).descriptor.state
        assert (state == "SCREENING") == (dash["status"] == "starting")


def test_validation_has_results_is_false_without_a_directory(tmp_path):
    from nanometa_live.viewmodels.verdict import validation_has_results
    assert validation_has_results(None) is False
    assert validation_has_results(str(tmp_path / "gone")) is False


class TestTone:
    def test_every_state_has_a_tone(self):
        from typing import get_args
        from nanometa_live.viewmodels.verdict import VERDICT_TONE, VerdictState
        assert set(VERDICT_TONE) == set(get_args(VerdictState))

    def test_only_all_clear_is_ok(self):
        from nanometa_live.viewmodels.verdict import VERDICT_TONE
        assert [s for s, t in VERDICT_TONE.items() if t == "ok"] == ["ALL_CLEAR"]

    def test_only_action_required_is_danger(self):
        from nanometa_live.viewmodels.verdict import VERDICT_TONE
        assert [s for s, t in VERDICT_TONE.items() if t == "danger"] == ["ACTION_REQUIRED"]

    def test_the_full_state_to_tone_mapping(self):
        # Every state that did not measure, or measured too little, is
        # amber; only an earned ALL CLEAR is green and only ACTION REQUIRED
        # red. A wrong tone for any state fails here.
        from nanometa_live.viewmodels.verdict import VERDICT_TONE
        assert VERDICT_TONE == {
            "ACTION_REQUIRED": "danger",
            "MONITORING": "caution",
            "NOT_SCREENED": "caution",
            "INSUFFICIENT_READS": "caution",
            "PIPELINE_ERROR": "caution",
            "RESULTS_UNAVAILABLE": "caution",
            "RESULTS_UNREADABLE": "caution",
            "ALL_CLEAR": "ok",
            "SCREENING": "info",
            "STANDBY": "neutral",
        }

    def test_an_action_required_result_is_sent_as_danger(self):
        from nanometa_live.api.models import VerdictView
        from nanometa_live.app.tabs.dashboard_helpers import (
            _detection_descriptor)
        from nanometa_live.viewmodels.verdict import VerdictResult
        descriptor = _detection_descriptor(
            [{"name": "Bacillus anthracis", "threat_level": "critical",
              "reads": 40}],
            n_watched=3, validation_has_results=False, total_reads=5000,
            low_read_floor=10)
        assert descriptor.state == "ACTION_REQUIRED"
        view = VerdictView.from_result(VerdictResult(
            descriptor=descriptor, main_dir="/x"))
        assert view.state == "ACTION_REQUIRED"
        assert view.tone == "danger"


_FAILED = ("Sample attribution unavailable — see the Organisms tab for "
           "per-sample counts.")


@pytest.mark.parametrize("failed", [True, False])
def test_the_failed_attribution_sentence_is_sent_exactly_when_it_failed(failed):
    from nanometa_live.api.models import VerdictView
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.viewmodels.verdict import VerdictResult
    view = VerdictView.from_result(VerdictResult(
        descriptor=_standby_descriptor(), main_dir="/x",
        attribution_failed=failed))
    assert view.attribution_failed_note == (_FAILED if failed else None)


def test_the_dash_banner_writes_the_same_failed_attribution_sentence():
    from nanometa_live.app.tabs.dashboard_helpers import _attribution_children
    from nanometa_live.viewmodels.verdict import ATTRIBUTION_FAILED_NOTE
    assert ATTRIBUTION_FAILED_NOTE == _FAILED
    lines = _attribution_children("inherit", attribution_failed=True,
                                  attribution_note="1 sample not readable.")
    assert [line.children for line in lines] == [
        _FAILED, "1 sample not readable."]
    assert lines[0].style["fontStyle"] == "italic"


def test_the_attribution_label_is_sent_with_phrases_and_matches_dash():
    from nanometa_live.api.models import VerdictView
    from nanometa_live.app.tabs.dashboard_helpers import _standby_descriptor
    from nanometa_live.core.utils.attribution import (
        PathogenAttribution, format_attribution_text)
    from nanometa_live.viewmodels.verdict import VerdictResult
    resolved = PathogenAttribution(pathogen="Francisella tularensis",
                                   samples=["barcode11"],
                                   below_threshold_samples=[], top_reads=900)
    unresolved = PathogenAttribution(pathogen="Bacillus anthracis",
                                      samples=[], below_threshold_samples=[],
                                      top_reads=240)

    def view(atts):
        return VerdictView.from_result(VerdictResult(
            descriptor=_standby_descriptor(), main_dir="/x",
            triggering_attribution=atts))

    with_phrase = view([resolved])
    assert with_phrase.attribution_label == "Triggered by:"
    # The Dash line is the label, a space and the phrases.
    assert format_attribution_text([resolved]) == (
        f"{with_phrase.attribution_label} {with_phrase.attribution[0].phrase}")
    assert view([unresolved]).attribution_label is None
    assert view([]).attribution_label is None
