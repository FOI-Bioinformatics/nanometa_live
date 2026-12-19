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
import dump_api_fixtures  # noqa: E402
from dump_api_fixtures import (  # noqa: E402
    EPOCH, GROUPS, RESULTS_DIR, build_fixtures, expected_files)

from nanometa_live.api.models import (  # noqa: E402
    AckChanged, AckRefusal, AckRefusalCode, AlertsResponse,
    DashboardResponse, DashboardState, NoticeLevel,
    NoticesResponse, OrganismsResponse, OrganismsState,
    PathogenReportResponse, QcChartsResponse, QcResponse, QcTableResponse,
    QualityLevel, ReadinessResponse, ReportState, ReportsResponse,
    RunStatusResponse, SampleGrade, SampleStatus, SampleTableResponse,
    SamplesResponse, TaxonomyResponse, ValidationConsensusResponse,
    ValidationCoverageDetailResponse, ValidationCoverageResponse,
    ValidationReadsResponse, ValidationResponse, VerdictResponse)
from nanometa_live.api.models.configuration import (  # noqa: E402
    ConfigPresetsResponse, ConfigurationResponse)
from nanometa_live.api.models.deployment import (  # noqa: E402
    DeploymentDefaultsResponse, DeploymentDetail, DeploymentEstimateResponse,
    DeploymentJobStarted, DeploymentRefusal, DeploymentResponse)
from nanometa_live.api.models.preparation import (  # noqa: E402
    PreparationResponse)
from nanometa_live.api.models.watchlist import (  # noqa: E402
    WatchlistChanged, WatchlistJobRefusal, WatchlistJobRefusalCode,
    WatchlistJobStarted, WatchlistListEntriesResponse, WatchlistLookupResponse,
    WatchlistRefusal, WatchlistRefusalCode, WatchlistResponse)
from nanometa_live.viewmodels.pathogen_report_opening import (  # noqa: E402
    OPENED_FROM)
from nanometa_live.viewmodels.alerts import Tier  # noqa: E402
from nanometa_live.viewmodels.run import RunState  # noqa: E402
from nanometa_live.viewmodels.verdict import Tone, VerdictState  # noqa: E402

MODELS = {"verdict": VerdictResponse, "alerts": AlertsResponse,
          "acknowledge_changed": AckChanged,
          "acknowledge_refusal": AckRefusal,
          "run_status": RunStatusResponse, "samples": SamplesResponse,
          "readiness": ReadinessResponse, "organisms": OrganismsResponse,
          "dashboard": DashboardResponse,
          "dashboard_samples": SampleTableResponse,
          "notices": NoticesResponse,
          "pathogen_report": PathogenReportResponse,
          "reports": ReportsResponse, "qc": QcResponse,
          "qc_samples": QcTableResponse, "qc_charts": QcChartsResponse,
          "taxonomy": TaxonomyResponse, "validation": ValidationResponse,
          "validation_reads": ValidationReadsResponse,
          "validation_coverage": ValidationCoverageResponse,
          "validation_coverage_detail": ValidationCoverageDetailResponse,
          "validation_consensus": ValidationConsensusResponse,
          "configuration": ConfigurationResponse,
          "config_presets": ConfigPresetsResponse,
          "watchlist": WatchlistResponse,
          "watchlist_entries": WatchlistListEntriesResponse,
          "watchlist_changed": WatchlistChanged,
          "watchlist_refusal": WatchlistRefusal,
          "watchlist_job_started": WatchlistJobStarted,
          "watchlist_job_refusal": WatchlistJobRefusal,
          "watchlist_lookup": WatchlistLookupResponse,
          "preparation": PreparationResponse,
          "deployment": DeploymentResponse,
          "deployment_defaults": DeploymentDefaultsResponse,
          "deployment_estimate": DeploymentEstimateResponse,
          "deployment_refusal": DeploymentRefusal,
          "deployment_job_started": DeploymentJobStarted,
          "deployment_detail": DeploymentDetail}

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
                                 "capped_129", "panel_error",
                                 "acknowledged", "more_reads_since",
                                 "acknowledgements_unreadable")} | {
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


def test_every_acknowledge_answer_has_a_fixture():
    assert set(_on_disk("acknowledge_changed")) == {
        "acknowledge_changed.recorded", "acknowledge_changed.already"}
    assert {b["code"] for b in _on_disk("acknowledge_refusal").values()} == \
        set(get_args(AckRefusalCode))


def test_the_alert_fixtures_hold_each_thing_a_card_states_of_an_acknowledgement():
    def states(name):
        cards = _on_disk("alerts")[f"alerts.{name}"]["panel"]["cards"]
        return {c["tier"]: c["acknowledgement"] for c in cards}

    none_yet = {"can": True, "text": None, "button": "Acknowledge"}
    assert states("mixed_tiers") == {
        "critical": none_yet, "high": none_yet, "watched": None}
    done = states("acknowledged")
    assert done["critical"] == {
        "can": False, "text": "Acknowledged 14:32 at 5,400 reads",
        "button": None}
    assert states("more_reads_since")["high"] == {
        "can": True, "text": "Acknowledged 14:32 at 640 reads; now 800",
        "button": "Acknowledge again"}
    unreadable = states("acknowledgements_unreadable")
    assert unreadable["critical"]["can"] is False
    assert unreadable["critical"]["text"]


def test_every_watchlist_refusal_code_has_a_fixture():
    bodies = _on_disk("watchlist_refusal")
    assert {b["code"] for b in bodies.values()} == set(
        get_args(WatchlistRefusalCode))
    with_current = [b for b in bodies.values() if b["current"] is not None]
    assert [b["code"] for b in with_current] == ["changed_since_opened"]


def test_every_watchlist_job_refusal_code_has_a_fixture():
    bodies = _on_disk("watchlist_job_refusal")
    assert {b["code"] for b in bodies.values()} == set(
        get_args(WatchlistJobRefusalCode))
    started = _on_disk("watchlist_job_started")
    assert {b["job"]["kind"] for b in started.values()} == {
        "watchlist_import", "watchlist_verify", "watchlist_lookup"}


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
_WITH_RESULTS_DIR = {"verdict", "alerts", "organisms", "dashboard",
                     "dashboard_samples", "notices", "pathogen_report",
                     "reports", "qc", "qc_samples", "qc_charts",
                     "taxonomy", "validation", "validation_reads",
                     "validation_coverage", "validation_coverage_detail",
                     "validation_consensus"}

#: Case files of the shared rules: not responses, so no epoch.
_RULE_GROUP = "rules"
#: Job records (``GET /jobs``, ``GET /jobs/{id}``): read from the job
#: manager, not from a hub snapshot, so no epoch.
_JOB_GROUP = "jobs"
#: The saved configurations (``GET /config/presets``): read from the
#: configurations folder, not from a hub snapshot, so no epoch.
_PRESETS_GROUP = "config_presets"
#: The export answers (``POST /exports``, ``GET /exports/defaults``): decided
#: from the request and the folders, not served from a hub snapshot.
_EXPORTS_GROUP = "exports"
#: The answers of ``POST /alerts/acknowledge``: no epoch.
_ACKNOWLEDGE_GROUPS = ("acknowledge_changed", "acknowledge_refusal")
#: The Watchlist page, one list (``GET /watchlist``,
#: ``GET /watchlist/lists/{id}/entries``) and the write routes' answers: read
#: from or made by the watchlist service, not from a hub snapshot, so no
#: epoch; likewise the job routes' answers (Task 9).
_WATCHLIST_GROUPS = ("watchlist", "watchlist_entries", "watchlist_changed",
                     "watchlist_refusal", "watchlist_job_started",
                     "watchlist_job_refusal", "watchlist_lookup")
#: The Preparation page (``GET /preparation``): read from the installation's
#: files and the hub's held status, not a results epoch, so no epoch.
_PREPARATION_GROUP = "preparation"
#: The Preparation write routes' answers (plan 4e, Task 8): no epoch.
_PREPARATION_WRITE_GROUPS = ("preparation_refusal", "preparation_job_started",
                             "preparation_changed", "preparation_unrecognised")
#: The Deployment page (``GET /deployment``, ``/deployment/defaults``,
#: ``/deployment/estimate``; plan 4f, Task 6): read from the installation
#: and the hub's held status, not a results epoch, so no epoch.
_DEPLOYMENT_GROUPS = ("deployment", "deployment_defaults",
                      "deployment_estimate")
#: The Deployment write routes' answers and a job's details (plan 4f,
#: Task 7): no epoch.
_DEPLOYMENT_WRITE_GROUPS = ("deployment_refusal", "deployment_job_started",
                            "deployment_detail")
#: The on-demand validation (plan 4g, Task 9): read from the installation
#: and the hub's held status, or a job's answer, so no epoch.
_ON_DEMAND_GROUPS = ("on_demand", "on_demand_refusal",
                     "on_demand_job_started", "on_demand_result")


def test_bodies_carry_the_fixed_epoch_and_results_dir():
    bodies = _on_disk()
    assert {name.split(".")[0] for name in bodies} == set(GROUPS)
    for name, body in bodies.items():
        if name.split(".")[0] in (_RULE_GROUP, _JOB_GROUP, _PRESETS_GROUP,
                                  _EXPORTS_GROUP, *_WATCHLIST_GROUPS,
                                  *_ACKNOWLEDGE_GROUPS,
                                  _PREPARATION_GROUP,
                                  *_PREPARATION_WRITE_GROUPS,
                                  *_DEPLOYMENT_GROUPS,
                                  *_DEPLOYMENT_WRITE_GROUPS,
                                  *_ON_DEMAND_GROUPS):
            assert "epoch" not in body, name
            continue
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


# --------------------------------------------------------------------------- #
# Organisms responses and the shared-rule case files
# --------------------------------------------------------------------------- #

def test_every_organisms_state_has_a_fixture():
    states = {b["view"]["state"] for b in _on_disk("organisms").values()}
    assert states == set(get_args(OrganismsState))
    names = {n.split(".", 1)[1] for n in _on_disk("organisms")}
    assert names >= {
        "all_samples", "one_sample", "watched_detected_and_not",
        "shallow_with_caveat", "subspecies", "many", "no_results",
        "no_output", "not_measured", "error",
        "negative_control_and_unreadable"}


def test_organisms_fixtures_hold_what_the_brief_names():
    bodies = _on_disk("organisms")
    many = bodies["organisms.many"]["view"]
    assert len(many["rows"]) == 400
    assert (many["watched_total"], many["watched_detected"]) == (129, 25)
    mixed = bodies["organisms.watched_detected_and_not"]["view"]
    assert (mixed["watched_detected"], mixed["watched_total"]) == (3, 9)
    badges = [b for w in mixed["watched"] for b in w["validation"]]
    assert {b["level"] for b in badges} == {
        "validated", "partial", "failed", "no_data"}
    assert any({b["method"] for b in w["validation"]} == {"BLAST", "minimap2"}
               for w in mixed["watched"])
    for rank in ("S", "S1", "G", "F"):
        assert sum(r["rank"] == rank for r in many["rows"]) == 100, rank
    from nanometa_live.core.taxonomy.ranks import rank_plain_label
    labels = bodies["organisms.subspecies"]["view"]["rank_labels"]
    assert labels["S1"] == rank_plain_label("S1") == "Subspecies"
    from nanometa_live.app.tabs.main_tab_helpers import not_detected_caveat
    shallow = bodies["organisms.shallow_with_caveat"]["view"]
    assert shallow["not_detected_caveat"] == not_detected_caveat(
        shallow["total_reads"], shallow["watched_total"]
        - shallow["watched_detected"], 10)
    sub = bodies["organisms.subspecies"]["view"]["rows"]
    assert {r["watched"] for r in sub if r["rank"] == "S1"} == {True, False}
    assert bodies["organisms.shallow_with_caveat"]["view"][
        "not_detected_caveat"]
    assert bodies["organisms.one_sample"]["view"]["sample"] != "All Samples"
    both = bodies["organisms.negative_control_and_unreadable"]["view"]
    assert len(both["notes"]) == 2


def _rules(name):
    return json.loads((FIXTURES / f"rules.{name}.json").read_text())


def _rows_of(case_file):
    from nanometa_live.viewmodels.organisms import OrganismRow
    return [OrganismRow(**r) for r in case_file["rows"]]


def test_rule_case_files_are_what_python_computes_now():
    from nanometa_live.app.components.freshness_pill import (
        _band_for_age, _format_age_label)
    from nanometa_live.viewmodels.organisms import (
        normalise_organism_filters, select_organism_rows)
    filt = _rules("organism_filter")
    rows = _rows_of(filt)
    assert set(filt) == {"rows", "cases", "normalise"}
    for case in filt["cases"]:
        got = select_organism_rows(rows, case["ranks"],
                                   case["min_abundance"], case["top"])
        assert [r.taxid for r in got] == case["taxids"], case
    for case in filt["normalise"]:
        ranks, low, top = normalise_organism_filters(
            case["ranks"], case["min"], case["top"])
        assert case["result"] == {"ranks": list(ranks), "min_abundance": low,
                                  "top": top}, case
    bands = {"success": "fresh", "warning": "ageing", "danger": "old",
             "secondary": "unknown"}
    for case in _rules("age_label")["cases"]:
        assert case["label"] == _format_age_label(case["age_s"]), case
        assert case["band"] == bands[_band_for_age(case["age_s"])[0]], case


def _is_text(v):
    return isinstance(v, str)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _reads_as_number(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


#: The six characters the filter rule strips (``FILTER_STRIP_CHARS``).
_SIX = " \t\n\r\f\v"


def _non_ascii_digit(v):
    return _is_text(v) and any(ch.isdigit() and not ch.isascii() for ch in v)


def _underscore(v):
    return _is_text(v) and "_" in v


def _foreign_end(code):
    """A text whose end, past the six characters, is another space-like
    character (U+001C-001F, U+0085, U+00A0, U+3000, a byte-order mark)."""
    core = code.strip(_SIX)
    return bool(core) and any(ch.isspace() or ch == "\ufeff"
                              for ch in (core[0], core[-1]))


def _overflows(v):
    import math
    import re
    core = v.strip(_SIX) if _is_text(v) else ""
    return bool(re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", core)) \
        and math.isinf(float(core))


#: Input classes of the normalisation, each a predicate on the raw value.
RANK_CLASSES = {
    "null": lambda v: v is None,
    "empty": lambda v: v == [] or v == "",
    "unknown": lambda v: isinstance(v, list) and any(
        isinstance(c, str) and c.strip() not in ("S", "S1", "G", "F")
        for c in v),
    "repeated": lambda v: isinstance(v, list) and len(v) != len(set(
        map(str, v))),
    "padded": lambda v: isinstance(v, list) and any(
        isinstance(c, str) and c != c.strip() for c in v),
    "non-ASCII surrounding whitespace": lambda v: any(
        _is_text(c) and _foreign_end(c)
        for c in ([v] if _is_text(v) else v if isinstance(v, list) else [])),
}
MIN_CLASSES = {
    "null": lambda v: v is None,
    "empty text": lambda v: v == "",
    "zero": lambda v: v == 0 and not isinstance(v, bool),
    "negative": lambda v: (_number(v) and v < 0) or (
        _is_text(v) and _reads_as_number(v) and float(v) < 0
        and float(v) != float("-inf")),
    "non-numeric": lambda v: _is_text(v) and not _reads_as_number(v),
    "above 100": lambda v: (_number(v) and v > 100) or (
        _is_text(v) and _reads_as_number(v) and 100 < float(v)
        < float("inf")),
    "non-ASCII digit": _non_ascii_digit,
    "underscore": _underscore,
    "non-ASCII surrounding whitespace": lambda v: _is_text(v) and _foreign_end(v),
    "overflows to infinity": _overflows,
}
TOP_CLASSES = {
    "null": lambda v: v is None,
    "empty text": lambda v: v == "",
    "zero": lambda v: v == 0 and not isinstance(v, bool),
    "below lower limit": lambda v: _number(v) and 0 < v < 5 or (
        _number(v) and v < 0),
    "above upper limit": lambda v: _number(v) and v > 100,
    "decimal text reading as integer": lambda v: _is_text(v) and v.strip(
        ) in ("10.0", "1e3"),
    "decimal text not an integer": lambda v: _is_text(v) and v.strip(
        ) == "10.5",
    "bool": lambda v: isinstance(v, bool),
    "non-ASCII digit": _non_ascii_digit,
    "underscore": _underscore,
    "non-ASCII surrounding whitespace": lambda v: _is_text(v) and _foreign_end(v),
    "overflows to infinity": _overflows,
}


def missing_input_classes(filt):
    """Names of the input classes no case of ``filt`` has."""
    missing = set()
    norm = filt["normalise"]
    for field, classes in (("ranks", RANK_CLASSES), ("min", MIN_CLASSES),
                           ("top", TOP_CLASSES)):
        for name, test in classes.items():
            if not any(test(c[field]) for c in norm):
                missing.add(f"{field}: {name}")
    rows = _rows_of(filt)
    cases = filt["cases"]
    sizes = {len(c["ranks"]) for c in cases}
    missing |= {f"subset of size {n}" for n in (1, 2, 3, 4)
                if n not in sizes}
    if not any(_cut_inside_tie(rows, c) for c in cases):
        missing.add("cut inside a tie")
    tops = {c["top"] for c in cases}
    missing |= {f"top {t}" for t in (5, 100) if t not in tops}
    return missing


def _chosen(rows, case):
    chosen = [r for r in rows if r.rank in case["ranks"]
              and r.abundance >= case["min_abundance"]]
    chosen.sort(key=lambda r: -r.reads)
    return chosen


def _cut_inside_tie(rows, case):
    chosen = _chosen(rows, case)
    return len(chosen) > case["top"] and \
        chosen[case["top"] - 1].reads == chosen[case["top"]].reads


def test_filter_cases_cover_ties_and_limits():
    filt = _rules("organism_filter")
    rows = _rows_of(filt)
    cases = filt["cases"]
    assert len(cases) >= 40 and len(filt["normalise"]) >= 30
    assert len(rows) >= 50
    assert {r.rank for r in rows} == {"S", "S1", "G", "F"}
    assert any(r.watched for r in rows)
    reads = [r.reads for r in rows]
    assert len(set(reads)) < len(reads)                    # ties in reads
    pcts = [r.abundance for r in rows]
    assert len(set(pcts)) < len(pcts)                      # ties in abundance
    assert any(c["min_abundance"] == 0 for c in cases)
    assert any(c["ranks"] == [] and c["taxids"] == [] for c in cases)
    assert missing_input_classes(filt) == set()


def test_raw_filter_values_round_trip_through_the_case_file():
    """Each raw value in the case file is exactly the value Python was given:
    a control or non-ASCII character survives the JSON escapes."""
    norm = _rules("organism_filter")["normalise"]
    given = {"ranks": dump_api_fixtures._RAW_RANKS,
             "min": dump_api_fixtures._RAW_MIN,
             "top": dump_api_fixtures._RAW_TOP}
    base = {"ranks": ["S"], "min": 1, "top": 20}
    on_file = {field: [c[field] for c in norm
                       if all(c[f] == base[f] for f in base if f != field)
                       and c[field] != base[field]] for field in base}
    for field, raws in given.items():
        expected = [r for r in raws if r != base[field]]
        assert on_file[field] == expected, field
        for got, raw in zip(on_file[field], expected):
            assert type(got) is type(raw) and got == raw


def test_every_input_class_is_needed_by_the_cover_test():
    """Removing the cases of any one class makes the cover test fail."""
    filt = _rules("organism_filter")
    rows = _rows_of(filt)
    for field, classes in (("ranks", RANK_CLASSES), ("min", MIN_CLASSES),
                           ("top", TOP_CLASSES)):
        for name, test in classes.items():
            cut = {**filt, "normalise": [c for c in filt["normalise"]
                                         if not test(c[field])]}
            assert f"{field}: {name}" in missing_input_classes(cut)
    for n in (1, 2, 3, 4):
        cut = {**filt, "cases": [c for c in filt["cases"]
                                 if len(c["ranks"]) != n]}
        assert f"subset of size {n}" in missing_input_classes(cut)
    cut = {**filt, "cases": [c for c in filt["cases"]
                             if not _cut_inside_tie(rows, c)]}
    assert "cut inside a tie" in missing_input_classes(cut)
    for top in (5, 100):
        cut = {**filt, "cases": [c for c in filt["cases"]
                                 if c["top"] != top]}
        assert f"top {top}" in missing_input_classes(cut)


def test_three_rank_subsets_have_a_cutting_and_a_whole_case():
    import itertools
    filt = _rules("organism_filter")
    rows = _rows_of(filt)
    for subset in itertools.combinations(("S", "S1", "G", "F"), 3):
        mine = [c for c in filt["cases"] if c["ranks"] == list(subset)]
        assert any(len(_chosen(rows, c)) > c["top"] for c in mine), subset
        assert any(len(_chosen(rows, c)) <= c["top"] for c in mine), subset


def test_age_cases_cover_both_sides_of_every_boundary():
    cases = _rules("age_label")["cases"]
    ages = {c["age_s"] for c in cases}
    assert {None, 0, 59.9, 60, 299.9, 300, 3599, 3600} <= ages
    assert any(a is not None and a < 0 for a in ages)
    assert any(a is not None and 0 < a < 1 for a in ages)
    assert {c["band"] for c in cases} == {"fresh", "ageing", "old",
                                          "unknown"}
    by_age = {c["age_s"]: c for c in cases}
    assert by_age[59.9]["label"] == "59s" and by_age[60]["label"] == "1m"
    assert by_age[3600]["label"] == "1h+"
    assert all(set(c) == {"age_s", "label", "band"} for c in cases)


# --------------------------------------------------------------------------- #
# The Dashboard, the sample table, the general alerts, the pathogen report
# --------------------------------------------------------------------------- #

def test_every_dashboard_state_and_quality_level_has_a_fixture():
    views = [b["view"] for b in _on_disk("dashboard").values()]
    assert {v["state"] for v in views} == set(get_args(DashboardState))
    assert {v["quality"]["level"] for v in views} == set(
        get_args(QualityLevel))
    from nanometa_live.viewmodels.dashboard import WAITING_SENTENCE
    waiting = _on_disk("dashboard")["dashboard.waiting_for_first_batch"]
    assert waiting["view"]["waiting"] == WAITING_SENTENCE
    for v in views:
        if v["state"] != "ok":
            assert v["sequences_analysed"] is None, v
            assert v["organisms_found"] is None, v


def test_every_sample_status_and_grade_has_a_row():
    bodies = _on_disk("dashboard_samples")
    rows = bodies["dashboard_samples.every_status"]["rows"]
    assert {r["status"] for r in rows} == set(get_args(SampleStatus))
    assert {r["grade"] for r in rows} == set(get_args(SampleGrade))
    assert [r["sample"] for r in rows if r["negative_control"]] == [
        "barcode16"]
    assert [r["sample"] for r in rows if not r["has_output"]] == [
        "barcode07"]
    many = bodies["dashboard_samples.ninety_six"]["rows"]
    assert len(many) == 96 and sum(r["negative_control"] for r in many) == 1
    assert bodies["dashboard_samples.error"]["error"]
    assert bodies["dashboard_samples.error"]["rows"] == []
    for r in rows:  # a number beside its text; None where not measured
        assert (r["bases"] is None) == (r["bases_text"] == "--"), r
        assert (r["reads"] is None) == (r["status"] in ("processing",
                                                        "error")), r


def test_every_notice_level_and_the_estimate_correction():
    bodies = _on_disk("notices")
    levels = {n["level"] for b in bodies.values() for g in b["groups"]
              for n in g["notices"]}
    assert levels == set(get_args(NoticeLevel))
    complete = bodies["notices.run_complete"]
    assert [g["heading"] for g in complete["groups"]][:2] == [
        "Pathogen Alerts", "Quality Alerts"]
    assert complete["count"] == sum(len(g["notices"])
                                    for g in complete["groups"])
    quality = [n["message"] for g in complete["groups"]
               if g["kind"] == "quality" for n in g["notices"]]
    assert quality and all("estimated" in m for m in quality)
    # The pathogen group lists the alert panel's cap and states the rest.
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    capped = next(g for g in bodies["notices.pathogens_capped"]["groups"]
                  if g["kind"] == "pathogen")
    assert (len(capped["notices"]), capped["hidden_count"]) == (
        ALERT_PANEL_CARD_CAP, 4)
    assert capped["hidden_text"].startswith(
        "...and 4 more watched organisms above threshold (")
    assert bodies["notices.pathogens_capped"]["count"] >= 34
    for name, body in bodies.items():
        if name != "notices.pathogens_capped":
            assert all(g["hidden_count"] == 0 and g["hidden_text"] is None
                       for g in body["groups"]), name
    none = bodies["notices.none_computed"]
    assert (none["groups"], none["count"], none["computed_at"]) == (
        [], 0, None)
    failed = bodies["notices.computation_failed"]["groups"]
    assert [(g["kind"], len(g["notices"])) for g in failed] == [
        ("pipeline", 1)]


def test_every_report_state_and_opening_has_a_fixture():
    bodies = _on_disk("pathogen_report")
    reports = {n.split(".", 1)[1]: b for n, b in bodies.items()}
    assert {b["report"]["state"] for b in reports.values()} == set(
        get_args(ReportState))
    assert {b["opened_from"] for b in reports.values()} == set(OPENED_FROM)
    # A grafted organism on a GTDB database, opened three ways, is one
    # report: the entry's, with the grafted row's reads.
    grafted = [reports[f"grafted_from_{w}"]["report"]
               for w in ("alert", "watched", "row")]
    assert {(r["name"], r["reads"], r["state"]) for r in grafted} == {
        ("Bacillus anthracis", 600, "pathogen")}
    colliding = reports["colliding_row_not_watched"]["report"]
    assert (colliding["state"], colliding["name"]) == ("not_watched",
                                                       "Gtdbus otherus")
    assert [link["label"] for link in colliding["references"]] == [
        "Select Agents (FSAP)"]
    forks = {w: reports[f"fork_{w}"]["report"]
             for w in ("e_coli", "e_coli_e", "e_coli_f")}
    assert {w: (r["name"], r["reads"]) for w, r in forks.items()} == {
        "e_coli": ("Escherichia coli", 100),
        "e_coli_e": ("Escherichia coli_E", None),
        "e_coli_f": ("Escherichia coli_F", 11)}
    control = reports["alert_with_negative_control"]["report"]["samples"]
    assert [s["name"] for s in control if s["negative_control"]] == [
        "barcode04"]
    assert reports["alert_one_sample"]["sample"] == "barcode02"
    for body in reports.values():
        assert body["report"]["generated_at_text"], body
        # A watched card's number is an entry key, never stated as a taxid.
        report = body["report"]
        if body["opened_from"] == "watched":
            assert report["taxid"] is None and report["entry_key"], body
        else:
            assert report["entry_key"] is None and report["taxid"], body
    failed = reports["error_from_watched"]["report"]
    assert (failed["state"], failed["shown_taxid"]) == ("error", None)


def test_watchlist_fixtures_hold_every_state_and_note():
    bodies = _on_disk("watchlist")
    assert {b["state"] for b in bodies.values()} == {"ok", "error"}
    assert bodies["watchlist.default"]["pages"] == 2
    assert bodies["watchlist.second_page"]["page"] == 2
    assert bodies["watchlist.no_match"]["empty_sentence"] == \
        "No watchlist entry matches this search."
    assert bodies["watchlist.empty"]["empty_sentence"] == \
        "No pathogens in watchlist."
    notes = bodies["watchlist.notes"]
    for key in ("startup_note", "shared_note", "index_missing_sentence",
                "genome_note", "invalid_files_sentence"):
        assert notes[key], key
    states = {e["mapping_state"] for b in bodies.values() for e in b["entries"]}
    assert {"exact", "fuzzy", "unmapped", "unknown", "operator_set"} <= states
    entries = _on_disk("watchlist_entries")
    assert {e["on_watchlist"] for b in entries.values()
            for e in b["entries"]} == {True, False}


def test_preparation_fixtures_hold_every_case():
    bodies = _on_disk("preparation")
    assert set(bodies) == {f"preparation.{n}" for n in (
        "default", "running", "offline", "empty", "error")}
    assert bodies["preparation.error"]["state"] == "error"
    running = bodies["preparation.running"]
    assert running["running"]["holder"] == "v2"
    assert running["delete_refused"]
    assert bodies["preparation.offline"]["offline"] is True
    assert bodies["preparation.empty"]["database"]["configured"] is False
    default = bodies["preparation.default"]
    assert default["delete_all"]["outside_watchlist"] == 2
    assert {s["record"]["level"] for s in default["stages"] if s["record"]} == {
        "done", "warnings"}


def test_the_deployment_fixtures_cover_the_page_states():
    bodies = _on_disk("deployment")
    assert set(bodies) == {f"deployment.{n}" for n in (
        "default", "running", "interrupted", "refused", "error")}
    assert bodies["deployment.running"]["running"]["what"] == "Export bundle"
    assert bodies["deployment.interrupted"]["interrupted"]["bundle"] == \
        "mobile_lab_bundle.tar.gz"
    refused = bodies["deployment.refused"]
    assert refused["import_refused"] and refused["export_during_run"]
    assert refused["offline"] is True
    assert bodies["deployment.error"]["state"] == "error"
    default = bodies["deployment.default"]
    assert default["running"] is None and default["interrupted"] is None
    assert default["import_refused"] is None
