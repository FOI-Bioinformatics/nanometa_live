"""The committed API response fixtures equal what Python builds now.

The React client is tested against ``tests/fixtures/api/*.json``. Each file is
the body of one endpoint, built by ``scripts/dump_api_fixtures.py`` through
the real view models and response models. These tests keep the files in step
with the code and check that together they cover every state the clients
must draw.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import get_args

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "api"

sys.path.insert(0, str(ROOT / "scripts"))
from dump_api_fixtures import (  # noqa: E402
    EPOCH, GROUPS, RESULTS_DIR, build_fixtures, expected_files)

from nanometa_live.api.models import (  # noqa: E402
    AlertsResponse, ReadinessResponse, RunStatusResponse, SamplesResponse,
    VerdictResponse)
from nanometa_live.viewmodels.alerts import Tier  # noqa: E402
from nanometa_live.viewmodels.run import RunState  # noqa: E402
from nanometa_live.viewmodels.verdict import Tone, VerdictState  # noqa: E402

MODELS = {"verdict": VerdictResponse, "alerts": AlertsResponse,
          "run_status": RunStatusResponse, "samples": SamplesResponse,
          "readiness": ReadinessResponse}

VERDICT_NAMES = {
    "standby", "screening", "all_clear", "all_clear_stopped_run",
    "monitoring", "not_screened", "insufficient_reads", "action_required",
    "action_required_shallow", "action_required_negative_control",
    "action_required_ambiguous", "action_required_attribution_failed",
    "action_required_unreadable_reports", "action_required_many",
    "pipeline_error", "results_unavailable", "results_unreadable"}


@pytest.fixture(scope="module")
def built():
    return build_fixtures()


def _on_disk(group=None):
    prefix = f"{group}." if group else ""
    return {p.stem: json.loads(p.read_text())
            for p in FIXTURES.glob(f"{prefix}*.json")
            if p.name != "index.json"}


def test_committed_fixtures_equal_what_python_builds_now(built):
    assert built == _on_disk(), (
        "The API output changed. Run: python scripts/dump_api_fixtures.py, "
        "review the difference, and commit tests/fixtures/api with it.")


def test_files_are_byte_identical_to_what_the_script_writes(built):
    files = expected_files(built)
    assert {p.name: p.read_text() for p in FIXTURES.glob("*.json")} == files


def test_the_required_fixture_names_exist(built):
    names = {n.split(".", 1)[1] for n in built if n.startswith("verdict.")}
    assert VERDICT_NAMES <= names
    assert {n for n in built if not n.startswith("verdict.")} >= {
        f"alerts.{n}" for n in ("empty", "one_critical", "mixed_tiers",
                                 "validated", "validation_pending",
                                 "capped_129", "panel_error")} | {
        f"run_status.{n}" for n in (
            "standby", "starting", "running_batch", "running_realtime",
            "error", "complete_with_skipped_tasks", "stopped_operator",
            "viewing_previous_run")} | {
        "samples.two", "samples.ninety_six"} | {
        f"readiness.{n}" for n in ("not_checked", "ready", "critical_failure",
                                   "warnings_only", "check_error")}


def test_every_verdict_state_has_a_fixture():
    states = {b["verdict"]["state"] for b in _on_disk("verdict").values()}
    assert states == set(get_args(VerdictState))


def test_every_run_state_has_a_fixture():
    states = {b["run"]["run_state"] for b in _on_disk("run_status").values()}
    assert states == set(get_args(RunState))


def test_every_tier_and_every_tone_appears():
    tiers = {c["tier"] for b in _on_disk("alerts").values()
             for c in b["panel"]["cards"]}
    assert tiers == set(get_args(Tier))
    tones = {b["verdict"]["tone"] for b in _on_disk("verdict").values()}
    assert tones == set(get_args(Tone))


def test_fixtures_validate_against_their_response_models():
    for group, model in MODELS.items():
        bodies = _on_disk(group)
        assert bodies, group
        for name, body in bodies.items():
            assert model.model_validate(body).model_dump(mode="json") == body, name


def test_index_lists_exactly_the_files():
    index = json.loads((FIXTURES / "index.json").read_text())
    assert set(index) == set(GROUPS)
    listed = {f"{g}.{n}" for g, names in index.items() for n in names}
    assert listed == set(_on_disk())


#: Response groups whose body carries ``results_dir``. Every group carries
#: ``epoch``; the run status, samples and readiness bodies have no
#: ``results_dir`` field.
_WITH_RESULTS_DIR = {"verdict", "alerts"}


def test_bodies_carry_the_fixed_epoch_and_results_dir():
    bodies = _on_disk()
    assert {name.split(".")[0] for name in bodies} == set(GROUPS)
    for name, body in bodies.items():
        assert body["epoch"] == EPOCH, name
        if name.split(".")[0] in _WITH_RESULTS_DIR:
            assert body["results_dir"] == RESULTS_DIR, name
        else:
            assert "results_dir" not in body, name


def test_no_body_names_a_path_of_this_machine(tmp_path):
    for p in FIXTURES.glob("*.json"):
        text = p.read_text()
        for needle in ("/Users/", "/private/", "/var/folders", "/tmp/",
                       "nm-fixtures-"):
            assert needle not in text, (p.name, needle)


def test_a_fixture_states_what_the_view_model_says():
    bodies = _on_disk("verdict")
    assert bodies["verdict.action_required"]["verdict"]["title"] == \
        "ACTION REQUIRED"
    assert bodies["verdict.all_clear"]["verdict"]["tone"] == "ok"
    many = bodies["verdict.action_required_many"]["verdict"]
    assert len(many["triggering_pathogens"]) == 12
    failed = bodies["verdict.action_required_attribution_failed"]["verdict"]
    assert failed["attribution_failed"] is True
    capped = _on_disk("alerts")["alerts.capped_129"]["panel"]
    assert (len(capped["cards"]), capped["total"], capped["overflow_count"]) \
        == (30, 129, 99)
    assert all(len(c["samples"]) == 5 and c["sample_count"] == 96
               for c in capped["cards"])
    assert _on_disk("alerts")["alerts.panel_error"]["panel"]["error"]


def test_ninety_six_samples_cover_the_three_sample_conditions():
    samples = _on_disk("samples")["samples.ninety_six"]["samples"]
    assert len(samples) == 96
    assert sum(not s["has_output"] for s in samples) == 1
    assert sum(s["negative_control"] for s in samples) == 1
    assert sum(s["unreadable_reports"] > 0 for s in samples) == 1


def test_readiness_timestamp_is_fixed_and_unchecked_has_none():
    bodies = _on_disk("readiness")
    assert bodies["readiness.not_checked"]["computed_at"] is None
    assert bodies["readiness.not_checked"]["checked"] is False
    others = [b for n, b in bodies.items() if n != "readiness.not_checked"]
    assert {b["computed_at"] for b in others} == {1790000000.0}
    assert bodies["readiness.critical_failure"]["blocks_start"]
    assert bodies["readiness.ready"]["blocks_start"] == []


def test_the_output_does_not_depend_on_the_working_directory(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "dump_api_fixtures.py"),
         "--check"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _parser_reason(tmp_path, content: bytes):
    """The reason the report parser gives for a settled report."""
    from nanometa_live.core.utils.classification_loaders import (
        _parse_kraken2_report_uncached)
    import os
    import time
    report = tmp_path / "barcode03.kraken2.report.txt"
    report.write_bytes(content)
    old = time.time() - 60
    os.utime(report, (old, old))
    reasons = []
    assert _parse_kraken2_report_uncached(str(report),
                                          failure=reasons) is None
    return reasons


def test_the_unreadable_reasons_are_what_the_parser_writes(tmp_path):
    # The catalogue shows these subtitles to the operator: the reason must
    # be one the report parser really gives, here for an empty report.
    reason = _parser_reason(tmp_path, b"")
    assert reason == ["is empty"]
    verdicts = _on_disk("verdict")
    subtitle = verdicts["verdict.results_unreadable"]["verdict"]["subtitle"]
    assert subtitle.endswith(f"(the report of barcode03 {reason[0]})"), \
        subtitle
