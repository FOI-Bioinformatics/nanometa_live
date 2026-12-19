# React Migration Phase 1 (Typed API and Push Stream) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a read-only typed API and a server-sent event stream from the same process as the Dash app, and let Dash's status and results refresh from that stream, with no other visible change for operators.

**Architecture:** A FastAPI app becomes the outer server and mounts the existing Dash (Flask) app through a WSGI adapter. One server thread, the state hub, watches the results directory and the backend status once for all browsers, builds the verdict through the same function the Dash banner uses, and publishes change events. The verdict's data gathering moves out of the Dash callback into a view-model module that both the callback and the API call, so the two cannot disagree.

**Tech Stack:** Python 3.11/3.12, FastAPI (>= 0.135.0), Pydantic 2, uvicorn, a2wsgi, Dash 4, pytest with the FastAPI test client (httpx).

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md` (saved by the Phase 0 plan), sections "Target architecture", "API and event contract" and "Reactivity". Working forms and version floors come from the Phase 0 spike report, `docs/audit/react-migration-spikes-2026-11-26.md`.

**Precondition:** Gate A is passed and the spike report says "Phase 1 proceeds on FastAPI". If it says "Flask fallback", Tasks 4, 7 and 8 are re-planned; Tasks 1 to 3, 5, 9 and 11 stand as written.

**Scope note:** The programme plan lists alerts and readiness endpoints under Phase 1. They are moved to Phase 2, where the page that consumes them is built; Phase 1 serves run status, the verdict, the sample list and the event stream.

## Global Constraints

- Version floors are the versions the spike ran on, except `fastapi`, whose floor is the release that added built-in server-sent events: `fastapi >= 0.135.0` (spike: 0.165.0), `uvicorn >= 0.54.0`, `a2wsgi >= 1.10.10`, `pydantic >= 2.12.5`, and `httpx >= 0.28.1` for tests. The uvicorn floor matters: stopping the pipeline on Ctrl-C relies on uvicorn re-raising the signal after its own shutdown, which was observed on 0.54.0. Every new runtime requirement goes into `requirements.txt` and `nanometa_live_env.yml` at the same floor (`tests/test_env_yml_covers_requirements.py` is the fence).
- The API is read-only in this phase, lives under `/api/v1`, and changes only by addition.
- Operators see no change except faster status updates. Every existing test passes without edits unless a task names the edit.
- The verdict is produced only by `select_verdict`, reached only through `gather_verdict`. No endpoint, hub method or script re-implements any part of it.
- A hub tick on an unchanged results tree costs one `check_data_freshness` call and zero report parses.
- No `background=True` callback takes `sse-tick` or `update-interval` as an Input. Exactly two callbacks take `sse-tick`: `update_backend_status` and `compute_results_fingerprint`.
- The detection chain is never gated on what is displayed.
- No endpoint returns HTTP 500 for a state the verdict can describe: no configuration, a missing or unreadable results directory, a half-written report.
- `--debug` and `NANOMETA_SERVER=werkzeug` keep today's server, without the API. The app must work fully in that mode.
- uvicorn is always started with `timeout_graceful_shutdown=5`. With its default, an open event stream keeps the process alive after Ctrl-C and the app's SIGINT handler, which stops the pipeline, never runs (spike check C6).
- The coverage floor in `pytest.ini` is not lowered.
- Documentation uses modest scientific language.

## Review Focus

Conditions the spec implies that a reasonable operator will meet. Each is pinned by the named test or check.

1. The results directory changes while a stream is open (Open Results, Apply Settings, a new Start). The next tick must publish the new directory's verdict and samples, not the old ones. Pinned in Task 5, `test_switching_results_dir_republishes`.
2. The results volume is unplugged or the directory deleted mid-run. The verdict endpoint must answer RESULTS_UNAVAILABLE with HTTP 200 and the hub must keep ticking. Pinned in Task 5, `test_lost_directory_is_reported_not_raised`, and Task 6, `test_verdict_never_500`.
3. A report is half-written or unparseable when the hub reads it. The verdict must be RESULTS_UNREADABLE, never an exception. Pinned in Task 2, `test_load_failure_is_results_unreadable`.
4. More browser tabs are open than HTTP/1.1 allows connections to one origin. Only one tab may hold the stream. Pinned in Task 9, Step 7 (manual, seven tabs).
5. A subscriber stops reading (a sleeping laptop, a frozen tab), or the hub thread dies. The hub must not block or grow without bound, and a client must be able to tell that the hub has stopped. Pinned in Task 5, `test_slow_subscriber_gets_resync`, and Task 7, `test_heartbeat_reports_hub_age`.

## File Structure

```
nanometa_live/
  viewmodels/
    __init__.py
    run.py         run-state resolution, status signature, RunStatus model
    verdict.py     gather_verdict (moved from the Dash callback), VerdictView, server-side inputs
    samples.py     SampleView, build_sample_views
  api/
    __init__.py
    session.py     ActiveSession: the server-held copy of the active configuration
    hub.py         StateHub, Event, Subscription, HubSnapshot
    events.py      event_stream async generator
    app.py         create_api: health, run status, verdict, samples, events
    server.py      build_asgi_app, serve, use_legacy_server
  app/assets/sse_client.js    one shared stream per browser, bumps the sse-tick Store
docs/api/openapi-v1.json      committed schema
scripts/dump_openapi.py
```

`viewmodels/` imports from `app/tabs/` helpers during the transition, so it imports Dash transitively. That is accepted until Phase 6.

---

### Task 1: Run-state view model

**Files:**
- Create: `nanometa_live/viewmodels/__init__.py`, `nanometa_live/viewmodels/run.py`
- Modify: `nanometa_live/app/callbacks/status.py` (`_VOLATILE_STATUS_KEYS`, `_status_signature`, lines 136-148)
- Modify: `nanometa_live/app/tabs/dashboard_tab.py` (`compute_overall_status_cache` and `update_verdict_banner`: the two five-way run-state expressions and the badge branch that follows)
- Test: `tests/test_viewmodels_run.py`

**Interfaces:**
- Consumes: `previous_run_status(results_dir) -> Optional[PreviousRun]` (`app/utils/previous_run.py`, attributes `run_state` in `{"completed", "stopped", "error"}` and `duration_s`); `resolve_outdir_for_fingerprint(config) -> str`.
- Produces:

```python
VOLATILE_STATUS_KEYS: tuple[str, ...] = ("last_update",)
RunState = Literal["ACTIVE", "ERROR", "COMPLETE", "STOPPED", "STANDBY"]

def status_signature(status: Mapping[str, Any] | None) -> str
def live_run_state(status: Mapping[str, Any] | None) -> RunState

class RunStateView(BaseModel):
    run_state: RunState
    color: Literal["success", "danger", "info", "warning", "secondary"]
    from_previous_run: bool = False
    previous_duration_s: float | None = None

def resolve_run_state(config: Mapping[str, Any] | None,
                      status: Mapping[str, Any] | None) -> RunStateView
```

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from types import SimpleNamespace

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("status,expected", [
    ({"running": True, "pipeline_status": "error"}, "ACTIVE"),
    ({"pipeline_status": "error"}, "ERROR"),
    ({"completed": True}, "COMPLETE"),
    ({"stopped_run": True}, "STOPPED"),
    ({}, "STANDBY"),
    (None, "STANDBY"),
])
def test_live_run_state(status, expected):
    from nanometa_live.viewmodels.run import live_run_state
    assert live_run_state(status) == expected


@pytest.mark.parametrize("state,color", [
    ("ACTIVE", "success"), ("ERROR", "danger"), ("COMPLETE", "info"),
    ("STOPPED", "warning"), ("STANDBY", "secondary"),
])
def test_colors(state, color, monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(run, "live_run_state", lambda s: state)
    monkeypatch.setattr(run, "previous_run_status", lambda d: None)
    assert run.resolve_run_state({}, {}).color == color


def test_standby_adopts_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    monkeypatch.setattr(
        run, "previous_run_status",
        lambda d: SimpleNamespace(run_state="stopped", duration_s=91.0))
    view = run.resolve_run_state({"main_dir": "/x"}, {})
    assert (view.run_state, view.color) == ("STOPPED", "warning")
    assert view.from_previous_run is True
    assert view.previous_duration_s == 91.0


def test_a_live_run_never_reads_the_previous_run(monkeypatch):
    from nanometa_live.viewmodels import run
    def boom(_):
        raise AssertionError("previous_run_status read during a live run")
    monkeypatch.setattr(run, "previous_run_status", boom)
    assert run.resolve_run_state({"main_dir": "/x"}, {"running": True}).run_state == "ACTIVE"


def test_signature_ignores_last_update():
    from nanometa_live.viewmodels.run import status_signature
    assert status_signature({"running": True, "last_update": 1}) == \
        status_signature({"running": True, "last_update": 2})
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_viewmodels_run.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.viewmodels`.

- [ ] **Step 3: Implement `viewmodels/run.py`**

`live_run_state` is the existing expression, in its existing order: running, then `pipeline_status == "error"`, then `completed`, then `stopped_run`, else STANDBY. `resolve_run_state` calls it and, only for STANDBY, looks up `previous_run_status(resolve_outdir_for_fingerprint(config))` and maps `completed`/`stopped`/`error` to COMPLETE/STOPPED/ERROR. `status_signature` is the body of `_status_signature` moved unchanged.

- [ ] **Step 4: Point the existing code at it**

In `callbacks/status.py` replace the two definitions with `from nanometa_live.viewmodels.run import VOLATILE_STATUS_KEYS as _VOLATILE_STATUS_KEYS, status_signature as _status_signature`. In `dashboard_tab.py` both callbacks compute `run_state_now = live_run_state(status)`, and `update_verdict_banner` replaces its badge branch with:

```python
run_view = resolve_run_state(config, status)
run_state, run_state_color = run_view.run_state, run_view.color
if run_view.from_previous_run:
    time_elapsed = format_duration(run_view.previous_duration_s)
```

If any test patches `previous_run_status` on `dashboard_tab`, repoint that patch to `nanometa_live.viewmodels.run` (find with `grep -rn "previous_run_status" tests/`).

- [ ] **Step 5: Run the new tests and the ones that cover the moved code**

Run: `pytest tests/test_viewmodels_run.py tests/test_banner_completion_lag.py tests/test_stopped_run_state.py tests/test_previous_run.py tests/test_backend_status_store_churn.py tests/test_dashboard_tab_callbacks.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add nanometa_live/viewmodels nanometa_live/app/callbacks/status.py nanometa_live/app/tabs/dashboard_tab.py tests/test_viewmodels_run.py
git commit -m "refactor(dashboard): run-state resolution moves to a view model"
```

---

### Task 2: Verdict gathering moves out of the callback

**Files:**
- Create: `nanometa_live/viewmodels/verdict.py`
- Modify: `nanometa_live/app/tabs/dashboard_tab.py` (`_batch_progress_verdict_clause` at line 111; the `_resolve_samples` closure at line 162; `update_verdict_banner` from the comment "Run health, from the same backend-status" down to the line before its `return (`)
- Test: `tests/test_viewmodels_verdict.py`

**Interfaces:**
- Consumes: `select_verdict(...)`, `_check_pathogens_both`, `_classify_dangerous`, `_species_discovery_df`, `_species_df_to_organisms`, `_get_active_watchlist_entries`, `augment_attribution_for_unresolved`, `unmeasured_samples` (all `app/tabs/dashboard_helpers.py`); `build_pathogen_attribution`, `PathogenAttribution` (`core/utils/attribution.py`); `get_per_sample_organisms_cached` (`app/utils/organisms_memo.py`); `load_kraken_data`; `get_classification_stats`; `stale_sample_count`; `VerdictDescriptor`.
- Produces:

```python
def batch_progress_verdict_clause(results_dir: str | None) -> str | None
def resolve_samples(main_dir: str | None,
                    available_samples: list[str] | None) -> list[str] | None

@dataclass(frozen=True)
class VerdictResult:
    descriptor: VerdictDescriptor
    main_dir: str
    total_sample_count: int | None = None
    triggering_pathogens: list[str] | None = None
    triggering_attribution: list[PathogenAttribution] | None = None
    attribution_failed: bool = False
    attribution_note: str | None = None

def gather_verdict(*, config: Mapping[str, Any] | None,
                   status: Mapping[str, Any] | None,
                   dir_seen: bool,
                   validation_has_results: bool,
                   overall_status_starting: bool,
                   available_samples: list[str] | None) -> VerdictResult
```

`gather_verdict` never raises: a loader failure becomes `load_failed`/`load_error` as today, and an attribution failure sets `attribution_failed`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_viewmodels_verdict.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.viewmodels.verdict`.

- [ ] **Step 3: Move the code**

Into `viewmodels/verdict.py`, unchanged in logic:

1. `_batch_progress_verdict_clause` as `batch_progress_verdict_clause`.
2. The body of the `_resolve_samples` closure as `resolve_samples`.
3. As `gather_verdict`: the derivation of `pipeline_error`, `pipeline_error_detail`, `run_stopped`, `stop_reason` and `failed_tasks`; the block from "Gather the decision inputs" through the `select_verdict(...)` call; and the attribution block that follows it. `results_dir_lost` uses the `dir_seen` argument in place of `_fingerprint_marks_dir_seen(_fingerprint)`. The function returns a `VerdictResult`.

The module imports its helpers by name at module level (`from nanometa_live.core.utils.classification_loaders import load_kraken_data`, and so on), which is what the tests patch.

- [ ] **Step 4: Make the callback a caller**

In `dashboard_tab.py`: import `batch_progress_verdict_clause as _batch_progress_verdict_clause`; make the `_resolve_samples` closure return `resolve_samples(main_dir, available_samples)`; and replace the moved block in `update_verdict_banner` with:

```python
result = gather_verdict(
    config=config, status=status,
    dir_seen=_fingerprint_marks_dir_seen(_fingerprint),
    validation_has_results=validation_has_results,
    overall_status_starting=bool(
        overall_status and overall_status.get("status") == "starting"),
    available_samples=available_samples,
)
descriptor = result.descriptor
```

The `_make_banner_content(...)` call keeps its arguments, read from `result` (`total_sample_count=result.total_sample_count`, and so on). Everything above the gather (the render gate, run state, time strings, `last_updated_str`, `auto_stop_remaining_s`, `validation_has_results`) stays in the callback.

- [ ] **Step 5: Run the new tests and every test file that renders the banner**

Run: `pytest tests/test_viewmodels_verdict.py tests/test_verdict_banner_callback.py tests/test_verdict_selector.py tests/test_banner_completion_lag.py tests/test_batch_progress.py tests/test_low_read_floor_consistency.py tests/test_dashboard_tab_callbacks.py tests/test_realtime_attribution.py tests/test_tab_gating.py tests/test_dark_mode_alarm_surfaces.py tests/test_tick_call_counts.py -o addopts="" -q`
Expected: PASS. A failure whose message is a patch that no longer takes effect means the test patched a name on `dashboard_tab` that now lives in `viewmodels.verdict`; repoint the patch and note the file in the commit message.

- [ ] **Step 6: Commit**

```bash
git add nanometa_live/viewmodels/verdict.py nanometa_live/app/tabs/dashboard_tab.py tests/test_viewmodels_verdict.py
git commit -m "refactor(dashboard): verdict gathering moves to gather_verdict"
```

---

### Task 3: Views for the API and the two server-side verdict inputs

**Files:**
- Modify: `nanometa_live/viewmodels/verdict.py`
- Create: `nanometa_live/viewmodels/samples.py`
- Test: `tests/test_viewmodels_verdict.py` (extended), `tests/test_viewmodels_samples.py`

**Interfaces:**
- Consumes: `VerdictResult`, `gather_verdict` (Task 2); `get_validation_parser(results_dir)` (`core/parsers/blast_validation_parser.py`) and its `get_validation_results()`; `safe_load_kraken_data`, `get_classification_stats` (`app/utils/callback_helpers.py`); `_calculate_overall_status` (for the parity test only); `_attribution_phrase` (`core/utils/attribution.py`); `get_available_samples`, `get_sample_file_mapping` (`core/utils/sample_detector.py`); `slim_file_mapping`, `_dataless_samples` (`app/callbacks/samples.py`); `display_sample_name` (`core/utils/sample_labels.py`); `is_negative_control(sample, config)`.
- Produces:

```python
VerdictState = Literal[
    "ACTION_REQUIRED", "MONITORING", "ALL_CLEAR", "INSUFFICIENT_READS",
    "NOT_SCREENED", "SCREENING", "STANDBY", "PIPELINE_ERROR",
    "RESULTS_UNAVAILABLE", "RESULTS_UNREADABLE"]

class PathogenAttributionView(BaseModel):
    pathogen: str
    samples: list[str]
    below_threshold_samples: list[str]
    top_reads: int
    negative_control_samples: list[str]
    negative_control_reads: int
    negative_control_fraction: float | None
    resolved: bool
    phrase: str | None

class VerdictView(BaseModel):
    state: VerdictState
    title: str
    subtitle: str
    total_sample_count: int | None
    triggering_pathogens: list[str]
    attribution: list[PathogenAttributionView]
    attribution_failed: bool
    attribution_note: str | None

    @classmethod
    def from_result(cls, result: VerdictResult) -> "VerdictView"

def validation_has_results(main_dir: str | None) -> bool
def overall_status_starting(main_dir: str | None,
                            status: Mapping[str, Any] | None) -> bool
def server_verdict(config, status, *, dir_seen: bool) -> VerdictResult

# samples.py
class SampleView(BaseModel):
    name: str
    display_name: str
    has_output: bool
    negative_control: bool

def build_sample_views(main_dir: str | None,
                       config: Mapping[str, Any] | None) -> list[SampleView]
```

The view carries no colour or icon fields. Appearance is the frontend's concern and is decided in Phase 2; the state and the two sentences are Python's.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_viewmodels_verdict.py`:

```python
def test_every_state_serialises(test_datasets):
    from nanometa_live.viewmodels.verdict import VerdictView
    cfg = {"main_dir": str(test_datasets["pathogen_detected"])}
    view = VerdictView.from_result(_gather(config=cfg, status={}))
    again = VerdictView.model_validate_json(view.model_dump_json())
    assert again == view
    assert view.title and view.subtitle is not None


def test_attribution_views_carry_pythons_sentence():
    from nanometa_live.core.utils.attribution import PathogenAttribution
    from nanometa_live.viewmodels.verdict import VerdictResult, VerdictView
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
```

`tests/test_viewmodels_samples.py`:

```python
import pytest

pytestmark = pytest.mark.unit


def test_lists_real_samples_only(test_datasets):
    from nanometa_live.core.utils.sample_detector import get_available_samples
    from nanometa_live.viewmodels.samples import build_sample_views
    main_dir = str(test_datasets["medium_diversity"])
    views = build_sample_views(main_dir, {})
    expected = [s for s in get_available_samples(main_dir) if s != "All Samples"]
    assert [v.name for v in views] == expected
    assert all(v.has_output for v in views)


def test_declared_negative_control_is_flagged(test_datasets):
    from nanometa_live.viewmodels.samples import build_sample_views
    main_dir = str(test_datasets["medium_diversity"])
    first = build_sample_views(main_dir, {})[0].name
    views = build_sample_views(main_dir, {"negative_control_samples": [first]})
    assert [v.name for v in views if v.negative_control] == [first]


def test_missing_directory_is_an_empty_list(tmp_path):
    from nanometa_live.viewmodels.samples import build_sample_views
    assert build_sample_views(str(tmp_path / "gone"), {}) == []
    assert build_sample_views(None, None) == []
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_viewmodels_verdict.py tests/test_viewmodels_samples.py -o addopts="" -q`
Expected: FAIL on the missing names.

- [ ] **Step 3: Implement the views and the two inputs**

- `VerdictView.from_result` copies `state`, `title` and `subtitle` from the descriptor; `triggering_pathogens` and `attribution` default to `[]`; each `PathogenAttributionView.phrase` is `_attribution_phrase(attribution)`.
- `overall_status_starting` is `bool(status and status.get("running"))` and the All Samples total (`classified + unclassified` from `get_classification_stats(safe_load_kraken_data(main_dir, "All Samples"))`) equal to zero. It returns False without a directory.
- `validation_has_results` returns `bool(get_validation_parser(main_dir).get_validation_results())`, and False for a missing directory or any exception (logged at debug level).
- `server_verdict` calls `gather_verdict` with those two values and `available_samples=None`.
- `build_sample_views` returns `[]` for a missing directory; otherwise one view per sample other than "All Samples", with `has_output` false for members of `_dataless_samples(samples, slim_file_mapping(get_sample_file_mapping(main_dir)), config)`.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_viewmodels_verdict.py tests/test_viewmodels_samples.py tests/test_samples_callbacks.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nanometa_live/viewmodels tests/test_viewmodels_verdict.py tests/test_viewmodels_samples.py
git commit -m "feat(viewmodels): verdict and sample views, and server-side verdict inputs"
```

---

### Task 4: Dependencies, the active session and the API skeleton

**Files:**
- Modify: `requirements.txt`, `nanometa_live_env.yml`, `pyproject.toml` (`[project.optional-dependencies].dev`)
- Create: `nanometa_live/api/__init__.py`, `nanometa_live/api/session.py`, `nanometa_live/api/app.py`
- Modify: `nanometa_live/app/callbacks/status.py` (`derive_results_dir`)
- Test: `tests/test_api_session.py`, `tests/test_api_endpoints.py`

**Interfaces:**
- Consumes: `BackendManager.get_status() -> dict`, `BackendManager.config`; `resolve_outdir_for_fingerprint`.
- Produces:

```python
# session.py
class ActiveSession:
    def __init__(self, backend_manager, boot_config: Mapping[str, Any] | None = None)
    def set_config(self, config: Mapping[str, Any] | None) -> None
    @property
    def version(self) -> int
    def effective_config(self, status: Mapping[str, Any] | None = None) -> dict
    def results_dir(self, status: Mapping[str, Any] | None = None) -> str

def set_active_session(session: ActiveSession | None) -> None
def get_active_session() -> ActiveSession | None

# app.py
class Health(BaseModel):
    status: Literal["ok"]
    version: str
    api: Literal["v1"]

def create_api(backend_manager, session: ActiveSession, hub=None) -> FastAPI
```

Rules for `ActiveSession`: `set_config` ignores `None` and an empty mapping, stores a `dict` copy, and increases `version` only when the stored content changes. `effective_config` returns `backend_manager.config` while the status says `running` and that config is non-empty (the launched run is the authority on where results are); otherwise the stored config; otherwise `{}`. When `status` is `None` it asks the backend. All methods are safe to call from two threads.

Two browser tabs holding different configurations is a known limit of this phase: the last one to write wins. The config service in Phase 4 removes it.

- [ ] **Step 1: Add the dependencies**

Append to `requirements.txt` and `nanometa_live_env.yml`, with the floors from the spike report:

```
fastapi>=0.135.0   # typed API; server-sent events are built in from 0.135
uvicorn>=0.54.0    # re-raises SIGINT after shutdown, so the app's handler stops the pipeline
a2wsgi>=1.10.10    # serves the Dash app inside the ASGI app until Phase 6
pydantic>=2.12.5
```

Add `"httpx>=0.28.1"` to the `dev` extra in `pyproject.toml` (the FastAPI test client needs it). Install the four packages and httpx into both the `nanometa` and the `nf-core` conda environments.

Run: `pytest tests/test_env_yml_covers_requirements.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 2: Write the failing tests**

`tests/test_api_session.py`:

```python
import pytest
from unittest.mock import MagicMock

pytestmark = pytest.mark.unit


def _backend(running=False, config=None):
    b = MagicMock()
    b.get_status.return_value = {"running": running}
    b.config = config
    return b


def test_version_moves_only_on_change():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend())
    s.set_config({"main_dir": "/a"})
    v = s.version
    s.set_config({"main_dir": "/a"})
    s.set_config(None)
    s.set_config({})
    assert s.version == v
    s.set_config({"main_dir": "/b"})
    assert s.version == v + 1


def test_a_running_run_is_the_authority():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend(running=True, config={"main_dir": "/launched"}))
    s.set_config({"main_dir": "/edited-in-a-tab"})
    assert s.results_dir() == "/launched"


def test_the_stored_config_applies_when_idle():
    from nanometa_live.api.session import ActiveSession
    s = ActiveSession(_backend(running=False, config={"main_dir": "/launched"}),
                      boot_config={"main_dir": "/boot"})
    assert s.results_dir() == "/boot"
    s.set_config({"results_dir_override": "/picked"})
    assert s.results_dir() == "/picked"


def test_nothing_configured_is_an_empty_string():
    from nanometa_live.api.session import ActiveSession
    assert ActiveSession(_backend()).results_dir() == ""
```

`tests/test_api_endpoints.py`:

```python
import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


def test_health():
    import nanometa_live
    from nanometa_live.api.app import create_api
    from nanometa_live.api.session import ActiveSession
    backend = MagicMock()
    client = TestClient(create_api(backend, ActiveSession(backend)))
    body = client.get("/api/v1/health").json()
    assert body == {"status": "ok", "version": nanometa_live.__version__, "api": "v1"}
```

- [ ] **Step 3: Run them to see them fail**

Run: `pytest tests/test_api_session.py tests/test_api_endpoints.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.api`.

- [ ] **Step 4: Implement `session.py` and `app.py`**

`create_api` builds `FastAPI(title="Nanometa Live", version=nanometa_live.__version__)` and registers an `APIRouter(prefix="/api/v1")` with the health route. It stores `backend_manager`, `session` and `hub` on `app.state`.

- [ ] **Step 5: Feed the session from Dash**

At the top of `derive_results_dir` in `callbacks/status.py`, before its `PreventUpdate` checks:

```python
session = get_active_session()
if session is not None and config:
    session.set_config(config)
```

Run: `pytest tests/test_api_session.py tests/test_api_endpoints.py tests/test_fingerprint_dir_gate.py -o addopts="" -q`
Expected: PASS (no session is registered in the existing tests, so the new lines are inert there).

- [ ] **Step 6: Commit**

```bash
git add requirements.txt nanometa_live_env.yml pyproject.toml nanometa_live/api nanometa_live/app/callbacks/status.py tests/test_api_session.py tests/test_api_endpoints.py
git commit -m "feat(api): dependencies, active session and the API skeleton"
```

---

### Task 5: The state hub

**Files:**
- Create: `nanometa_live/api/hub.py`
- Test: `tests/test_state_hub.py`

**Interfaces:**
- Consumes: `ActiveSession` (Task 4); `status_signature`, `resolve_run_state`, `RunStateView` (Task 1); `server_verdict`, `VerdictView` (Task 3); `build_sample_views`, `SampleView` (Task 3); `check_data_freshness(main_dir) -> str` (`core/utils/loader_utils.py`); `get_watchlist_manager().watchlist_signature()`.
- Produces:

```python
@dataclass(frozen=True)
class Event:
    id: int
    type: str   # hello | run.status | results.changed | samples.changed |
                # verdict.changed | heartbeat | resync
    data: dict

@dataclass(frozen=True)
class HubSnapshot:
    epoch: int
    results_dir: str
    dir_seen: bool
    status: dict
    run: RunStateView
    verdict: VerdictView
    samples: list[SampleView]

class Subscription:
    async def get(self, timeout: float) -> Event | None   # None on timeout

class StateHub:
    ACTIVE_TICK_S = 2.0
    IDLE_TICK_S = 10.0
    QUEUE_MAX = 256

    def __init__(self, backend_manager, session, *, clock=time.monotonic)
    def tick(self) -> list[Event]
    def snapshot(self) -> HubSnapshot
    def subscribe(self, loop: asyncio.AbstractEventLoop) -> Subscription
    def unsubscribe(self, sub: Subscription) -> None
    def subscriber_count(self) -> int
    def last_tick_age(self) -> float
    def start(self) -> None
    def stop(self) -> None
```

What one `tick()` does, in order. Each numbered part is wrapped so that an exception is logged and the rest of the tick still runs:

1. Read `status = backend_manager.get_status()`. If `status_signature(status)` differs from the last one, publish `run.status` with `{"status": status, "run": <RunStateView as dict>}`.
2. Read `results_dir = session.results_dir(status)`. If it is non-empty, compute `fingerprint = check_data_freshness(results_dir)`; set the sticky `dir_seen` for that directory once `os.path.isdir` has been true. If `(results_dir, fingerprint)` differs from the last pair, increase `epoch` and publish `results.changed` with `{"epoch": epoch, "results_dir": results_dir}`. A change of directory resets `dir_seen`.
3. If the epoch moved, rebuild `build_sample_views(...)`; publish `samples.changed` when the list differs.
4. Form the key `(results_dir, fingerprint, status_signature, watchlist_signature, session.version)`. If it differs from the last key, compute `VerdictView.from_result(server_verdict(config, status, dir_seen=dir_seen))`; publish `verdict.changed` when the view differs from the last one.

`snapshot()` runs one `tick()` first if none has run. `start()` runs a daemon thread that calls `tick()` and sleeps `ACTIVE_TICK_S` while the last status said `running`, else `IDLE_TICK_S`; `stop()` ends it. Event ids increase by one per published event.

Publishing never blocks: each subscription has an `asyncio.Queue(maxsize=QUEUE_MAX)` and events are handed over with `loop.call_soon_threadsafe`. A subscription whose queue is full is emptied and receives a single `resync` event, which tells the client to refetch everything.

The hub and Dash's `compute_results_fingerprint` both call `check_data_freshness`. That is safe: the function is idempotent on an unchanged tree and advances the loader epoch only when the fingerprint changes.

- [ ] **Step 1: Write the failing tests**

```python
import asyncio
import os
import time
import pytest
from unittest.mock import MagicMock, patch

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self, status=None, config=None):
        self.status, self.config, self.fail = status or {}, config, False

    def get_status(self):
        if self.fail:
            raise RuntimeError("backend unavailable")
        return dict(self.status)


def _hub(main_dir, status=None):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend(status)
    session = ActiveSession(backend, {"main_dir": str(main_dir)})
    return StateHub(backend, session), backend, session


def _types(events):
    return [e.type for e in events]


def test_first_tick_publishes_everything(test_datasets):
    hub, _, _ = _hub(test_datasets["single_species"])
    assert set(_types(hub.tick())) == {
        "run.status", "results.changed", "samples.changed", "verdict.changed"}
    assert hub.snapshot().epoch == 1


def test_quiet_tick_publishes_nothing_and_parses_nothing(test_datasets):
    from nanometa_live.api import hub as hub_mod
    from nanometa_live.viewmodels import verdict
    hub, _, _ = _hub(test_datasets["single_species"])
    hub.tick()
    with patch.object(hub_mod, "check_data_freshness",
                      wraps=hub_mod.check_data_freshness) as fresh, \
         patch.object(verdict, "load_kraken_data") as load:
        assert hub.tick() == []
    assert fresh.call_count == 1
    load.assert_not_called()


def test_status_change_publishes_run_status(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    hub.tick()
    backend.status = {"running": True}
    types = _types(hub.tick())
    assert "run.status" in types
    assert set(types) <= {"run.status", "verdict.changed"}
    assert hub.snapshot().run.run_state == "ACTIVE"


def test_new_file_advances_the_epoch(test_datasets, tmp_path):
    import shutil
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    hub, _, _ = _hub(main_dir)
    hub.tick()
    report = next((main_dir / "kraken2").glob("*.txt"))
    old = time.time() - 30
    os.utime(report, (old, old))
    assert "results.changed" in _types(hub.tick())
    assert hub.snapshot().epoch == 2


def test_switching_results_dir_republishes(test_datasets):
    hub, _, session = _hub(test_datasets["single_species"])
    hub.tick()
    session.set_config({"main_dir": str(test_datasets["pathogen_detected"])})
    events = hub.tick()
    changed = next(e for e in events if e.type == "results.changed")
    assert changed.data["results_dir"] == str(test_datasets["pathogen_detected"])
    assert "samples.changed" in _types(events)
    assert hub.snapshot().results_dir == str(test_datasets["pathogen_detected"])


def test_lost_directory_is_reported_not_raised(test_datasets, tmp_path):
    import shutil
    main_dir = tmp_path / "run"
    shutil.copytree(test_datasets["single_species"], main_dir)
    hub, backend, _ = _hub(main_dir, {"running": True})
    hub.tick()
    shutil.rmtree(main_dir)
    hub.tick()
    assert hub.snapshot().verdict.state == "RESULTS_UNAVAILABLE"


def test_a_failing_backend_does_not_stop_the_hub(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    backend.fail = True
    hub.tick()
    backend.fail = False
    assert "run.status" in _types(hub.tick())


def test_event_ids_increase(test_datasets):
    hub, backend, _ = _hub(test_datasets["single_species"])
    ids = [e.id for e in hub.tick()]
    backend.status = {"running": True}
    ids += [e.id for e in hub.tick()]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_slow_subscriber_gets_resync(test_datasets, monkeypatch):
    from nanometa_live.api.hub import StateHub
    monkeypatch.setattr(StateHub, "QUEUE_MAX", 4)

    async def scenario():
        hub, backend, _ = _hub(test_datasets["single_species"])
        hub.tick()
        sub = hub.subscribe(asyncio.get_running_loop())
        for i in range(StateHub.QUEUE_MAX + 5):
            backend.status = {"files_processed": i}
            hub.tick()
        await asyncio.sleep(0)
        first = await sub.get(timeout=1)
        hub.unsubscribe(sub)
        return first, hub.subscriber_count()

    first, remaining = asyncio.run(scenario())
    assert first.type == "resync"
    assert remaining == 0
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_state_hub.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.api.hub`.

- [ ] **Step 3: Implement `hub.py`**

Follow the tick order above. Guard all hub state with one lock; do not hold it while calling `server_verdict` or `build_sample_views`.

- [ ] **Step 4: Run the tests, then the cache fences**

Run: `pytest tests/test_state_hub.py tests/test_tick_call_counts.py tests/test_loader_cache_transparency.py tests/test_cache_inventory.py -o addopts="" -q`
Expected: PASS. If `test_cache_inventory.py` reports an unwired cache, the hub introduced a module-level cache; hold that state on the `StateHub` instance instead.

- [ ] **Step 5: Commit**

```bash
git add nanometa_live/api/hub.py tests/test_state_hub.py
git commit -m "feat(api): state hub watches results and status once for all browsers"
```

---

### Task 6: Read endpoints

**Files:**
- Modify: `nanometa_live/viewmodels/run.py` (add `RunStatus`), `nanometa_live/api/app.py`
- Test: `tests/test_api_endpoints.py` (extended)

**Interfaces:**
- Consumes: `StateHub.snapshot() -> HubSnapshot` (Task 5).
- Produces:

```python
class RunStatus(BaseModel):            # viewmodels/run.py
    model_config = ConfigDict(extra="allow")
    running: bool = False
    pipeline_status: str = "stopped"
    completed: bool = False
    stopped_run: bool = False
    stop_reason: str | None = None
    errors: list[str] = []

class RunStatusResponse(BaseModel):    # api/app.py
    epoch: int
    run: RunStateView
    status: RunStatus

class VerdictResponse(BaseModel):
    epoch: int
    results_dir: str
    verdict: VerdictView

class SamplesResponse(BaseModel):
    epoch: int
    samples: list[SampleView]
```

Routes: `GET /api/v1/run/status`, `GET /api/v1/verdict`, `GET /api/v1/samples`. Each returns from `hub.snapshot()` and calls no loader itself. `create_api` now requires `hub`.

`RunStatus` types the six fields this phase's consumers read. The remaining backend status keys pass through as extras and are typed when a consumer needs them.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_api_endpoints.py`:

```python
class Backend:
    def __init__(self, status=None):
        self.status, self.config = status or {}, None

    def get_status(self):
        return dict(self.status)


def _client(main_dir=None, status=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend(status)
    boot = {"main_dir": str(main_dir)} if main_dir else None
    session = ActiveSession(backend, boot)
    return TestClient(create_api(backend, session, StateHub(backend, session)))


def test_run_status(test_datasets):
    body = _client(test_datasets["single_species"], {"running": True}).get(
        "/api/v1/run/status").json()
    assert body["run"]["run_state"] == "ACTIVE"
    assert body["status"]["running"] is True
    assert body["epoch"] == 1


def test_samples(test_datasets):
    body = _client(test_datasets["medium_diversity"]).get("/api/v1/samples").json()
    assert body["samples"] and "All Samples" not in [s["name"] for s in body["samples"]]


def test_verdict_has_the_three_core_fields(test_datasets):
    body = _client(test_datasets["pathogen_detected"]).get("/api/v1/verdict").json()
    assert body["results_dir"] == str(test_datasets["pathogen_detected"])
    assert {"state", "title", "subtitle"} <= set(body["verdict"])


@pytest.mark.parametrize("make_dir", ["none", "missing"])
def test_verdict_never_500(tmp_path, make_dir):
    main_dir = None if make_dir == "none" else tmp_path / "gone"
    response = _client(main_dir).get("/api/v1/verdict")
    assert response.status_code == 200
    assert response.json()["verdict"]["state"] == "STANDBY"
```

Update `test_health` to build its client with `_client()`.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_api_endpoints.py -o addopts="" -q`
Expected: FAIL with 404 on the three new routes.

- [ ] **Step 3: Implement the model and the three routes**

Declare each route with its `response_model`. Build `RunStatus` with `RunStatus.model_validate(snapshot.status)`.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_api_endpoints.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nanometa_live/viewmodels/run.py nanometa_live/api/app.py tests/test_api_endpoints.py
git commit -m "feat(api): run status, verdict and sample endpoints"
```

---

### Task 7: The event stream

**Files:**
- Create: `nanometa_live/api/events.py`
- Modify: `nanometa_live/api/app.py`
- Test: `tests/test_api_events.py`

**Interfaces:**
- Consumes: `StateHub.subscribe`, `unsubscribe`, `snapshot`, `last_tick_age`, `Event` (Task 5); the server-sent-events route form in the spike report, section "working forms".
- Produces:

```python
async def event_stream(
    hub: StateHub,
    is_disconnected: Callable[[], Awaitable[bool]],
    *, heartbeat_s: float = 15.0,
) -> AsyncIterator[Event]
```

The generator yields `Event(type="hello", data={"epoch": <snapshot epoch>, "api": "v1"})` first, then every event from its subscription. When `heartbeat_s` passes with no event it checks `is_disconnected()`; if the client is still there it yields `Event(type="heartbeat", data={"hub_age_s": hub.last_tick_age()})`. It unsubscribes in a `finally` block. A reconnecting client is not replayed missed events; it receives `hello` and refetches what it shows.

Route: `GET /api/v1/events`, which wraps each `Event` as `ServerSentEvent(data=event.data, event=event.type, id=str(event.id))`.

- [ ] **Step 1: Write the failing tests**

```python
import asyncio
import pytest

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _hub(main_dir):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend()
    return StateHub(backend, ActiveSession(backend, {"main_dir": str(main_dir)})), backend


async def _never():
    return False


def test_hello_comes_first(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never)
        first = await stream.__anext__()
        await stream.aclose()
        return first, hub.subscriber_count()

    first, remaining = asyncio.run(scenario())
    assert first.type == "hello" and first.data["epoch"] == 1
    assert remaining == 0


def test_a_change_reaches_the_stream(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, backend = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never)
        await stream.__anext__()
        backend.status = {"running": True}
        hub.tick()
        event = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return event

    assert asyncio.run(scenario()).type == "run.status"


def test_heartbeat_reports_hub_age(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never, heartbeat_s=0.05)
        await stream.__anext__()
        beat = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return beat

    beat = asyncio.run(scenario())
    assert beat.type == "heartbeat" and beat.data["hub_age_s"] >= 0


def test_a_gone_client_ends_the_stream(test_datasets):
    from nanometa_live.api.events import event_stream

    async def gone():
        return True

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        events = [e async for e in event_stream(hub, gone, heartbeat_s=0.05)]
        return events, hub.subscriber_count()

    events, remaining = asyncio.run(scenario())
    assert [e.type for e in events] == ["hello"]
    assert remaining == 0
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_api_events.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.api.events`.

- [ ] **Step 3: Implement the generator and the route**

The route passes `request.is_disconnected` as `is_disconnected`.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/test_api_events.py tests/test_api_endpoints.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add nanometa_live/api/events.py nanometa_live/api/app.py tests/test_api_events.py
git commit -m "feat(api): server-sent event stream with heartbeat"
```

---

### Task 8: Server composition and the entry points

**Files:**
- Create: `nanometa_live/api/server.py`
- Modify: `nanometa_live/app/__main__.py` (`_run_server` at line 187 and its caller at line 184), `nanometa_live/nanometa_live.py` (the call at line 271)
- Test: `tests/test_server_composition.py`

**Interfaces:**
- Consumes: `create_app(config, data_dir, backend_manager) -> Dash`; `create_api`, `ActiveSession`, `set_active_session`, `StateHub`; `exposure_warning(host)`; the adapter `workers` value from the spike report (32).
- Produces:

```python
def use_legacy_server(debug: bool, environ: Mapping[str, str] = os.environ) -> bool
def build_asgi_app(dash_app, backend_manager,
                   config: Mapping[str, Any] | None,
                   *, wsgi_workers: int = 32) -> FastAPI
def serve(dash_app, *, host: str, port: int, backend_manager,
          config: Mapping[str, Any] | None) -> None

# app/__main__.py
def _run_server(app, *, host: str, port: int, debug: bool,
                backend_manager=None, config=None) -> None
```

`use_legacy_server` is true when `debug` is true or `NANOMETA_SERVER` equals `werkzeug`. `build_asgi_app` creates the session (registered with `set_active_session`) and the hub, builds the API with a lifespan that starts the hub on startup and stops it on shutdown, and mounts `WSGIMiddleware(dash_app.server, workers=wsgi_workers)` at `/` after the API routes. `serve` runs it with `uvicorn.run(..., log_level="warning", timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S)`, where `GRACEFUL_SHUTDOWN_S = 5` is a module constant, and passes `wsgi_workers` from the environment variable `NANOMETA_WSGI_WORKERS` when it is set (default 32). The module imports `uvicorn` at module level.

`_run_server` keeps the exposure warning and the port-in-use message. It takes the existing `app.run(...)` path when `use_legacy_server(debug)` is true or `backend_manager` is `None`, logging once that the API is not served in that mode. Otherwise it first binds and closes a socket on `(host, port)`, so that a busy port raises the same `OSError` the existing handler turns into its message, and then calls `serve`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def _dash(tmp_path, sample_config):
    from nanometa_live.app.app import create_app
    backend = MagicMock()
    backend.get_status.return_value = {}
    backend.config = None
    return create_app(sample_config, str(tmp_path), backend), backend


def test_api_and_dash_answer_from_one_app(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    dash_app, backend = _dash(tmp_path, sample_config)
    with TestClient(build_asgi_app(dash_app, backend, sample_config)) as client:
        assert client.get("/api/v1/health").status_code == 200
        page = client.get("/")
        assert page.status_code == 200 and "_dash-config" in page.text
        assert client.get("/_dash-layout").status_code == 200
        assert client.get("/api/v1/verdict").status_code == 200


def test_session_is_registered(tmp_path, sample_config, test_datasets):
    from nanometa_live.api.server import build_asgi_app
    from nanometa_live.api.session import get_active_session, set_active_session
    dash_app, backend = _dash(tmp_path, sample_config)
    try:
        build_asgi_app(dash_app, backend, sample_config)
        assert get_active_session().results_dir() == sample_config["main_dir"]
    finally:
        set_active_session(None)


@pytest.mark.parametrize("debug,env,expected", [
    (True, {}, True),
    (False, {"NANOMETA_SERVER": "werkzeug"}, True),
    (False, {"NANOMETA_SERVER": "uvicorn"}, False),
    (False, {}, False),
])
def test_use_legacy_server(debug, env, expected):
    from nanometa_live.api.server import use_legacy_server
    assert use_legacy_server(debug, env) is expected


def test_serve_sets_a_shutdown_grace_period(tmp_path, sample_config, test_datasets):
    # Spike check C6: without it an open event stream keeps the process
    # alive after Ctrl-C and the pipeline is never stopped.
    from nanometa_live.api import server
    from nanometa_live.api.session import set_active_session
    dash_app, backend = _dash(tmp_path, sample_config)
    try:
        with patch.object(server.uvicorn, "run") as run:
            server.serve(dash_app, host="127.0.0.1", port=8050,
                         backend_manager=backend, config=sample_config)
    finally:
        set_active_session(None)
    assert run.call_args.kwargs["timeout_graceful_shutdown"] == 5


def test_fallback_runs_the_old_server(monkeypatch):
    from nanometa_live.app import __main__ as entry
    monkeypatch.setenv("NANOMETA_SERVER", "werkzeug")
    app = MagicMock()
    with patch("nanometa_live.api.server.serve") as serve:
        entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    app.run.assert_called_once()
    serve.assert_not_called()


def test_default_runs_the_new_server(monkeypatch):
    from nanometa_live.app import __main__ as entry
    monkeypatch.delenv("NANOMETA_SERVER", raising=False)
    app = MagicMock()
    with patch("nanometa_live.api.server.serve") as serve, \
         patch.object(entry, "_port_is_free", return_value=None):
        entry._run_server(app, host="127.0.0.1", port=8050, debug=False,
                          backend_manager=MagicMock(), config={})
    serve.assert_called_once()
    app.run.assert_not_called()
```

`_port_is_free(host, port) -> None` is the bind-and-close check in `app/__main__.py`; it raises `OSError` when the port is taken.

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_server_composition.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: nanometa_live.api.server`.

- [ ] **Step 3: Implement `server.py` and change `_run_server`**

- [ ] **Step 4: Pass the backend and the config from both callers**

`app/__main__.py:184` and `nanometa_live.py:271` call `_run_server(app, host=..., port=..., debug=args.debug, backend_manager=backend_manager, config=config)`.

- [ ] **Step 5: Run the new tests and the two files that exercise `_run_server`**

Run: `pytest tests/test_server_composition.py tests/test_network_posture.py tests/test_operational_resilience.py -o addopts="" -q`
Expected: PASS. The two existing files call `_run_server` without a backend, which takes the unchanged path.

- [ ] **Step 6: Start the app and check both halves by hand**

```bash
python -m nanometa_live.app --main_dir /tmp/nanometa_test_datasets/06_pathogen_detected --port 8050
curl -s localhost:8050/api/v1/verdict | python -m json.tool
curl -N localhost:8050/api/v1/events
```

Expected: a verdict object with `state`, `title` and `subtitle`; a `hello` event, then a `heartbeat` every 15 s. The dashboard at `http://localhost:8050` renders as before.

- [ ] **Step 7: Commit**

```bash
git add nanometa_live/api/server.py nanometa_live/app/__main__.py nanometa_live/nanometa_live.py tests/test_server_composition.py
git commit -m "feat(server): FastAPI serves the API and mounts the Dash app"
```

---

### Task 9: Dash refreshes from the stream

**Files:**
- Create: `nanometa_live/app/assets/sse_client.js`
- Modify: `nanometa_live/app/app.py` (add a Store beside `results-fingerprint`, line 434)
- Modify: `nanometa_live/app/callbacks/status.py` (`update_backend_status`, `compute_results_fingerprint`)
- Modify: `tests/test_readiness_spawn_gate.py` (`test_no_update_interval_input_on_background_callbacks`)
- Test: `tests/test_sse_dash_bridge.py`

**Interfaces:**
- Consumes: `GET /api/v1/events` (Task 7); the shared-connection pattern in the spike report (`sse_probe.js`); `dash_clientside.set_props(id, props)`.
- Produces: `dcc.Store(id="sse-tick", data=0)`; the callback signatures `update_backend_status(_n, _sse, previous)` and `compute_results_fingerprint(_n_intervals, main_dir, _sse, prev)`.

`sse_client.js` behaviour: exactly one browser tab holds the `EventSource`, chosen with `navigator.locks.request("nanometa-sse", ...)`; the holder forwards each event's type on `new BroadcastChannel("nanometa-sse")`; every tab listens on the channel. A `BroadcastChannel` does not deliver to the tab that posts, so the holder also handles each event itself (as `sse_probe.js` on the spike branch does). On `hello`, `run.status`, `results.changed`, `samples.changed`, `verdict.changed` or `resync`, a tab schedules one `dash_clientside.set_props("sse-tick", {data: Date.now()})` at most once per 250 ms. `heartbeat` causes no update. If the Locks or BroadcastChannel API is missing, the tab opens its own `EventSource`. If the stream answers 404 (the legacy server), the browser does not retry and the interval keeps driving the app.

- [ ] **Step 1: Write the failing tests**

```python
from pathlib import Path
import pytest
from unittest.mock import MagicMock
from dash import Dash

pytestmark = pytest.mark.unit

ASSET = (Path(__file__).resolve().parents[1]
         / "nanometa_live" / "app" / "assets" / "sse_client.js")


def _inputs_by_output(app):
    found = {}
    for key, spec in app.callback_map.items():
        ids = [i["id"] for i in spec["inputs"]]
        found[key] = ids
    return found


def test_only_the_two_status_callbacks_take_sse_tick():
    from nanometa_live.app.callbacks.status import register_status
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_status(app, MagicMock())
    takers = sorted(k for k, ids in _inputs_by_output(app).items()
                    if "sse-tick" in ids)
    assert takers == ["backend-status.data", "results-fingerprint.data"]


def test_the_interval_is_still_an_input_of_both():
    from nanometa_live.app.callbacks.status import register_status
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_status(app, MagicMock())
    inputs = _inputs_by_output(app)
    assert "update-interval" in inputs["backend-status.data"]
    assert "update-interval" in inputs["results-fingerprint.data"]


def test_the_layout_holds_the_store(tmp_path, sample_config, test_datasets):
    from nanometa_live.app.app import create_app
    app = create_app(sample_config, str(tmp_path), MagicMock())
    assert "sse-tick" in str(app.layout)


def test_no_other_callback_in_the_whole_app_takes_sse_tick(
        tmp_path, sample_config, test_datasets):
    from nanometa_live.app.app import create_app
    app = create_app(sample_config, str(tmp_path), MagicMock())
    takers = sorted(k for k, ids in _inputs_by_output(app).items()
                    if "sse-tick" in ids)
    assert takers == ["backend-status.data", "results-fingerprint.data"]


def test_the_client_shares_one_stream():
    text = ASSET.read_text()
    for needle in ("/api/v1/events", "navigator.locks", "BroadcastChannel",
                   "dash_clientside.set_props", "sse-tick"):
        assert needle in text
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/test_sse_dash_bridge.py -o addopts="" -q`
Expected: FAIL (no Store, no Input, no asset).

- [ ] **Step 3: Add the Store, the two Inputs and the asset**

In `app.py`, next to `results-fingerprint`: `dcc.Store(id="sse-tick", data=0)`. In `status.py`, add `Input("sse-tick", "data")` as the last Input of each of the two callbacks and the matching parameter; neither function reads the value. Write `sse_client.js` from the spike's `sse_probe.js`, which is reproduced at the end of `docs/audit/react-migration-spikes-2026-11-26.md`.

- [ ] **Step 4: Extend the spawn-gate fence**

In `tests/test_readiness_spawn_gate.py::test_no_update_interval_input_on_background_callbacks`, reject `sse-tick` in the same loop that rejects `update-interval`, with the same failure message naming the Input found.

- [ ] **Step 5: Fix positional call sites in existing tests**

Run: `pytest tests/test_fingerprint_dir_gate.py tests/test_backend_status_store_churn.py tests/test_data_freshness.py tests/test_multirun_cache_isolation.py tests/test_start_stop_async.py tests/test_dash_audit_fixes.py -o addopts="" -q`

A `TypeError` about a missing or extra positional argument marks a test that calls one of the two callbacks directly. Insert `None` at the new parameter's position (`fn(n, None, previous)`, `fn(n, main_dir, None, prev)`). Change nothing else in those tests.

- [ ] **Step 6: Run the bridge tests and the gating fences**

Run: `pytest tests/test_sse_dash_bridge.py tests/test_readiness_spawn_gate.py tests/test_tab_gating.py tests/test_background_callback_contract.py tests/test_fingerprint_dir_gate.py tests/test_backend_status_store_churn.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 7: Check in a browser**

Use the `smoke-test-app` skill to start the app with the demo kit's batch configuration.

1. Press Start. The header reaches Running within 3 s. Record the measured time.
2. Open seven tabs on the app. All seven keep updating, and the server log shows one open stream.
3. Close the tab that holds the stream. Another tab takes it over within 5 s.
4. With a tab open, press Ctrl-C in the terminal during a run. The server exits within about 6 s and no Nextflow process remains (`pgrep -f nextflow`).
5. Restart with `NANOMETA_SERVER=werkzeug`. The app updates on the interval; the console shows one failed request for `/api/v1/events` and no retries.

- [ ] **Step 8: Commit**

```bash
git add nanometa_live/app/assets/sse_client.js nanometa_live/app/app.py nanometa_live/app/callbacks/status.py tests/
git commit -m "feat(dash): status and fingerprint refresh from the event stream"
```

---

### Task 10: The committed schema, documentation and records

**Files:**
- Create: `scripts/dump_openapi.py`, `docs/api/openapi-v1.json`
- Test: `tests/test_api_openapi_snapshot.py`
- Modify: `docs/api-reference.md`, `docs/OPERATOR_GUIDE.md`, `CLAUDE.md`, `docs/decisions/0011-react-frontend-on-a-typed-api.md`, `docs/decisions/0012-state-lives-on-the-server.md`

**Interfaces:**
- Consumes: `create_api(backend_manager, session, hub)`.
- Produces: `build_schema() -> dict` in `scripts/dump_openapi.py`, and `docs/api/openapi-v1.json`, which Phase 2 generates its TypeScript types from.

- [ ] **Step 1: Write the failing test**

```python
import json
import sys
from pathlib import Path
import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_committed_schema_matches_the_code():
    sys.path.insert(0, str(ROOT / "scripts"))
    from dump_openapi import build_schema
    committed = json.loads((ROOT / "docs" / "api" / "openapi-v1.json").read_text())
    assert build_schema() == committed, (
        "The API changed. Run: python scripts/dump_openapi.py, review the "
        "difference, and commit docs/api/openapi-v1.json with the change.")


def test_every_path_is_under_v1():
    sys.path.insert(0, str(ROOT / "scripts"))
    from dump_openapi import build_schema
    assert all(p.startswith("/api/v1/") for p in build_schema()["paths"])
```

- [ ] **Step 2: Run it to see it fail**

Run: `pytest tests/test_api_openapi_snapshot.py -o addopts="" -q`
Expected: FAIL, `ModuleNotFoundError: dump_openapi`.

- [ ] **Step 3: Write the script and generate the file**

`build_schema()` builds the API on mock backend objects and returns `app.openapi()`. Run as a script it writes `docs/api/openapi-v1.json` with sorted keys, two-space indentation and a trailing newline.

Run: `python scripts/dump_openapi.py && pytest tests/test_api_openapi_snapshot.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 4: Document**

- `docs/api-reference.md`: a section "HTTP API (v1)" listing the five routes, the seven event types with their payloads, and the statement that the API is read-only and additive within v1.
- `docs/OPERATOR_GUIDE.md`: one paragraph on `NANOMETA_SERVER=werkzeug` as the way back to the previous server, and what is lost in that mode (status follows the interval only).
- `CLAUDE.md`: a section "API and state hub" recording, as invariants: the verdict is reached only through `gather_verdict`; a quiet hub tick is one `check_data_freshness` and no parse; exactly two callbacks take `sse-tick` and no background callback may; the session is last-writer-wins across browser tabs until Phase 4; `viewmodels/` imports Dash transitively until Phase 6. Update the architecture sketch at the top to show the API beside the Dash callbacks.
- Records 0011 and 0012: add `tests/test_viewmodels_verdict.py`, `tests/test_state_hub.py` and `tests/test_api_openapi_snapshot.py` to Evidence.

- [ ] **Step 5: Run the documentation fences**

Run: `pytest tests/test_decision_records.py tests/test_compatibility_matrix.py tests/test_api_openapi_snapshot.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add scripts/dump_openapi.py docs/api docs/api-reference.md docs/OPERATOR_GUIDE.md CLAUDE.md docs/decisions tests/test_api_openapi_snapshot.py
git commit -m "docs(api): committed OpenAPI schema, API reference and invariants"
```

---

### Task 11: Verification before release

**Files:**
- Create: `docs/audit/api-push-phase1-<date>.md`

**Interfaces:**
- Consumes: everything above.
- Produces: the measured numbers the Phase 2 gate compares against.

- [ ] **Step 1: Full suite in both environments**

Run: `pytest -o addopts=""` in the `nanometa` environment, then `pytest --cov=nanometa_live --cov-report=term-missing` in the `nf-core` environment.
Expected: PASS in both; coverage at or above the `fail_under` value in `pytest.ini`. Record the test count and the coverage figure.

- [ ] **Step 2: Batch run on the demo kit**

Run a batch analysis from the demo kit. Record, from the browser and the server log: seconds from Start to the header reading Running; seconds from a report landing on disk (its mtime) to the banner changing; and the same two numbers under `NANOMETA_SERVER=werkzeug` for comparison. Also record mean, median, p90 and p95 of `/_dash-update-component` during the run under both servers, over at least 5,000 requests each. In visualization mode the spike measured, over three passes of about 400 requests: mean 5.2-6.7 ms under the adapter against 5.1-5.9, median 1.4-1.5 against 1.6-1.9, p90 6.3-6.7 against 6.1-6.9, and p95 35-47 against 21-37, too few requests to resolve the 20% criterion it was set. Apply the same criterion here: if the p95 under the adapter exceeds the other server's by more than 20%, repeat with `NANOMETA_WSGI_WORKERS` at 16 and at 64 and record all three; 32 is the only value the spike ran.

- [ ] **Step 3: Real-time run with a Stop and a Continue**

Run the demo kit's real-time configuration with nanorunner, press Stop mid-run, then Start and choose Continue. Expected: the banner, the header and `GET /api/v1/verdict` agree at each step (compare the banner's title with the `title` field). Record any moment where they differ.

- [ ] **Step 4: Two-hour soak**

Leave a real-time run and one browser tab open for two hours. Record at start and end: `lsof -p <pid> | wc -l` and the thread count (`ps -M <pid> | wc -l` on macOS). Expected: both end within 20 of where they started.

- [ ] **Step 5: Offline install**

On the air-gapped rig, create the environment from `nanometa_live_env.yml` out of a local channel copy and start the app. Expected: the app boots, `GET /api/v1/health` answers, and the browser makes no external request.

- [ ] **Step 6: Write the audit note, push, and confirm CI**

`docs/audit/api-push-phase1-<date>.md` holds the numbers from Steps 1 to 5 with the machine they were measured on, and a list of what was not shown. Push the branch and confirm the `tests`, `per-poll-cost` and `bundle-deploy` workflows pass on Python 3.11 and 3.12.

```bash
git add docs/audit
git commit -m "docs(audit): Phase 1 API and push stream verification"
```

Releasing 0.21.0 is a separate, operator-triggered step and is not part of this plan.
