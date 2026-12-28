# React Migration Phase 2 (Shell and Dashboard) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a first React interface at `/v2` beside the Dash app: an application shell (run state, verdict strip, readiness, sample selector, navigation) and a read-only Dashboard page (full verdict banner with attribution, alert panel, sample list), fed by the Phase 1 API plus two new endpoints, alerts and readiness.

**Architecture:** The alert panel and the header status line move out of Dash components into view models that Dash renders from and the API serialises, as the verdict did in Phase 1. Readiness moves from module globals into one server-held service that Dash and the API both read. The React app is a static Vite build inside the Python package, served by the FastAPI app with a content security policy; it holds no state of its own, refetches on server events, and renders text and tones that Python decided.

**Tech Stack:** Python 3.11/3.12, FastAPI, Pydantic 2, pytest, Playwright (Python) for end-to-end tests; TypeScript (strict), React 19, Vite, Mantine, TanStack Router, TanStack Query, Vitest and Testing Library, openapi-typescript; npm with a committed lock file.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, sections "Goals and working targets", "API and event contract", "Reactivity", "Packaging and offline" and "Invariants". The programme document it was condensed from (https://claude.ai/artifact/VN9SXtJSxgZRh7HFweNN2H) is authoritative where the two differ; its "Design system" table is copied into Global Constraints below. Decision records 0011, 0012 and 0013. Spike results: `docs/audit/react-migration-spikes-2026-11-26.md` (checks B1 to B5 and the section "B: findings").

**Preconditions:**

- Phase 1 is on the local branch `feat/react-migration-phase1` (head `1803e0b` when this plan was written). This plan runs on a new local branch `feat/react-migration-phase2` created from it. Nothing is pushed and no pull request is opened until the project owner says so; never commit to `dev`.
- Phase 1's own exit (the 0.21.0 release and the air-gapped rig check) is still open and is not part of this plan. Task 16 lists what Gate B additionally owes to a machine this plan cannot reach.
- The programme asks for mock-ups of the Dashboard to be reviewed by an operator from the Barcelona exercise team before the page is built. No mock-up exists. Ruling for this plan: the component catalogue of Task 12, which shows every component in every state from fixtures, is the review artefact; page assembly does not wait for the review, and review comments are applied before Gate B. Cost if wrong: rework of visual details in Tasks 10 and 11.

**Scope note.** The programme's Phase 2 row names four things for the Dashboard page: verdict banner, alert panel, sample selector and header status. This plan builds those. The rest of today's Dashboard tab is not in this plan: the sequence and organism tiles, the sample table, the quality card, the throughput tile, the general alerts list of the alert engine, the pathogen report modal ("View Report"), the waiting banner and the help modal are read-only and are planned after Gate B with the re-based estimate; acknowledge and dismiss of an alert and Export Results change state and belong to Phase 4. The React Dashboard says so in one line ("More of the dashboard is in the current interface") with a link to `/`. The export of the Python chart palette (`LINEAGE_PALETTE`, `WATCHED_COLOR`) to the theme waits for the first chart, in Phase 3; the token file defines the watched-organism red itself until then.

## Global Constraints

Server side:

- The API is read-only, lives under `/api/v1` and changes only by addition. New routes: `GET /alerts`, `GET /alerts/{taxid}/samples`, `GET /run/readiness`. New fields: `RunStatusResponse.header`, `VerdictView.tone`. New event type: `readiness.changed`.
- The verdict is produced only by `select_verdict`, reached only through `gather_verdict`. The alert panel is built from what that same call found (`VerdictResult.dangerous`); nothing in this phase loads the "All Samples" aggregate a second time in a hub tick, and nothing re-runs watchlist matching outside `_check_pathogens_both`.
- A quiet hub tick stays one `check_data_freshness` call and no report parse. The hub never runs a readiness check; it reads the service's latest result.
- No endpoint answers HTTP 500 for a state the verdict can describe. A failure to build the alert panel is returned as data (`AlertPanel.error`), not raised.
- `viewmodels/` holds plain functions and dataclasses and imports neither pydantic nor fastapi; pydantic models live only in `api/models.py`. The Dash app must still start on the Werkzeug server with fastapi, uvicorn, a2wsgi and pydantic absent (`tests/test_server_composition.py`).
- Every existing test passes without edits unless a task names the edit. The coverage floor in `pytest.ini` and the code-size gate (`scripts/check_code_size.py`, functions over 80 lines) are not relaxed. The per-poll cost gate is run with the CI arguments: `python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`.
- Dash behaviour does not change, except: the header gains one link to `/v2`, and the alert panel and readiness are computed through the new view model and service with identical output.
- No back-compatibility aliases: when a helper moves, its importers and tests are updated in the same commit.

Frontend:

- Source in `frontend/`; build output in `nanometa_live/web/dist/`, never committed (`dist/` is already ignored). Vite `base` is `/v2/`; all built files land in one flat `assets/` directory.
- npm only, with `package-lock.json` committed; CI installs with `npm ci --ignore-scripts`. Version floors are the versions the spike resolved: react 19.3.1, @mantine/core 9.8.2, @tanstack/react-router 1.170.46, vite 8.4.0, typescript 7.0.2. New packages take the version npm resolves on the day of Task 7 and are listed in that task's report.
- TypeScript `strict`; no `any` in `src/` outside test files; `npm run typecheck`, `npm run lint` and `npm test` pass before every commit that touches `frontend/`.
- Components contain no decision logic. No file under `frontend/src/` outside `*.test.tsx`, `catalogue/` and `test/` may contain a verdict-state literal (`ACTION_REQUIRED`, `ALL_CLEAR`, ...) or a run-state literal: colour and icon follow the `tone` and `color` fields Python sends. Fence: `tests/test_frontend_contract.py`.
- Every title, subtitle, attribution phrase, note, header detail and readiness message is rendered verbatim and completely: no truncation, no line clamp. The one-line verdict strip may ellipsise, and then carries the full text in `title`.
- The browser holds no authoritative state. Server data lives in the TanStack Query cache; events are invalidation signals only and no event payload is applied as state. View state (the selected sample) lives in the URL search parameter `sample`.
- One event stream per browser profile, shared with Dash tabs: lock name `nanometa-sse`, `BroadcastChannel` name `nanometa-sse`, message = the event type as a string, exactly as `nanometa_live/app/assets/sse_client.js` does today. Without Web Locks or `BroadcastChannel` the app opens no stream and refetches every 10 s.
- Zero external requests. Every `/v2` response carries `Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:`. Fonts and icons are bundled.
- Design rules (from the programme's design system table): red only for ACTION REQUIRED and watched organisms; amber for not measured or caution; green only for an earned ALL CLEAR; everything else neutral. Every state also has an icon and a word. One token file feeds both themes. One bundled sans-serif family, tabular numerals for counts, numbers right-aligned with thousands separators, three text sizes. An 8 px spacing grid, a 13 to 14 px base size, laid out for 1366 by 768 first. Every component has four designed states: loading (a skeleton, never a spinner over old data), empty, stale and error; "no data yet" and "measured, nothing found" never share wording. A changed value is highlighted briefly and nothing else animates; reduced-motion settings are respected. Light theme by default, dark available, both at WCAG 2.1 AA contrast. Every control reachable by keyboard with a visible focus ring.
- Working budgets, set by this plan because the programme leaves the numbers to Gate B: initial JavaScript for `/v2/` at most 250 kB gzip and CSS at most 60 kB gzip (the spike's two-route shell was 119 kB and 37 kB); `GET /alerts` at most 64 kB and `GET /samples` at most 16 kB at 96 barcodes with 129 watchlist hits; at most 3,000 DOM elements on the Dashboard at that scale; at most 6 API requests for a first load.
- Documentation and code comments use modest scientific language.

## Review Focus

Conditions the spec implies and an operator will meet. Each is pinned by the named test.

1. A Dash tab and a React tab are open in one browser, and the Dash tab holds the stream. An event type the Dash script does not forward never reaches the React tab. Pinned in Task 9, `tests/test_frontend_contract.py::test_event_type_lists_agree`.
2. The server stops or the laptop sleeps while the page is open. The page must say the connection is lost, mark what it shows as possibly out of date, and refetch everything when events resume. Pinned in Task 9, `connection.test.ts` "reports lost after 35 s of silence" and "refetches everything on the next event", and Task 13, `test_stopped_server_is_announced`.
3. The frontend build is absent (a Python-only checkout, or the Werkzeug server). `/v2` must say which command builds it, Dash must be unaffected and must not link to it. Pinned in Task 8, `test_missing_build_names_the_command` and `test_header_link_only_with_a_build`.
4. 129 watched organisms are above threshold across 96 barcodes. The panel must state the hidden count, the response and the DOM must stay within budget, and the per-sample list must be fetched on demand. Pinned in Task 3, `test_cap_hides_cards_never_state`; Task 4, `test_alerts_payload_budget`; Task 13, `test_dashboard_dom_budget_at_scale`.
5. A request for the verdict fails while an earlier verdict is on screen. The earlier verdict must stay visible and be marked as not current; it must never be replaced by an empty or green frame. Pinned in Task 11, `VerdictBanner.test.tsx` "keeps the last verdict and marks it when a refetch fails".

## File Structure

```
nanometa_live/
  viewmodels/
    run.py          + HeaderStatus, header_status (moved from callbacks/status.py)
    verdict.py      + Tone, VERDICT_TONE, VerdictResult.dangerous
    alerts.py       AlertSample, AlertCard, AlertPanel, build_alert_panel, gather_alert_panel
    readiness.py    ReadinessService, ReadinessSnapshot, serialisation and fingerprint helpers
  core/watchlist/snapshot.py   watchlist_entries_snapshot (moved out of a Dash callback)
  api/
    models.py       + HeaderStatusView, AlertPanelView and its parts, ReadinessResponse
    app.py          + /alerts, /alerts/{taxid}/samples, /run/readiness; no /docs, /redoc
    hub.py          ordered delivery; holds the alert panel and readiness
    frontend.py     /v2 routes: built files, single-page fallback, CSP, missing-build page
  web/__init__.py   dist_dir(), frontend_built()
  web/dist/         build output (ignored)
scripts/dump_api_fixtures.py
tests/fixtures/api/*.json      response bodies written by Python, read by the frontend tests
tests/e2e/                     Playwright tests, off by default
frontend/
  .nvmrc  package.json  package-lock.json  vite.config.ts  tsconfig*.json  index.html
  scripts/check-bundle-size.mjs
  src/
    main.tsx  router.tsx
    theme/tokens.ts  theme/theme.ts  theme/tone.ts
    api/schema.d.ts (generated, committed)  api/client.ts  api/queries.ts  api/events.ts  api/connection.ts
    components/StateFrame.tsx  components/Count.tsx  components/useFlashOnChange.ts
    shell/AppShell.tsx  TopBar.tsx  NavBar.tsx  RunStateBadge.tsx  HeaderStatus.tsx
          ReadinessBadge.tsx  SampleSelect.tsx  VerdictStrip.tsx  ConnectionNotice.tsx
    dashboard/DashboardPage.tsx  VerdictBanner.tsx  AlertPanel.tsx  AlertCard.tsx
              SampleAttribution.tsx  SampleList.tsx
    catalogue/CataloguePage.tsx  catalogue/entries.tsx
    test/setup.ts  test/fixtures.ts
```

---

### Task 1: The hub delivers events in the order it made them

Phase 1 deferred this with the note "fix before a client applies event payloads as state". The React client only invalidates on events, but ordered delivery is cheap and removes a class of surprises.

**Files:**
- Modify: `nanometa_live/api/hub.py` (`tick`, `snapshot`)
- Test: `tests/test_state_hub.py`

**Interfaces:**
- Produces: `StateHub.tick()` publishes while it still holds the tick lock; `StateHub.snapshot()` runs at most one first tick however many threads call it at once. Signatures unchanged.

- [ ] **Step 1: Write the failing tests** in a new class `TestEventsArriveInOrder`:

```python
def test_overlapping_ticks_deliver_in_id_order(self, hub_with_changing_tree):
    # Two threads tick; the first tick's _publish is held for 0.2 s by a
    # patched call. Collect every delivered event id from one subscription.
    assert delivered_ids == sorted(delivered_ids)

def test_concurrent_first_snapshots_tick_once(self, hub):
    # Eight threads call hub.snapshot() together on a hub that has not ticked.
    assert tick_calls == 1
```

- [ ] **Step 2: Run** `pytest tests/test_state_hub.py -k "InOrder" -o addopts=""`. Expected: both FAIL (ids out of order; `tick_calls` greater than 1).
- [ ] **Step 3: Implement.** `tick()` calls `_publish(events)` inside `with self._tick_lock`. `snapshot()` takes the tick lock, re-reads `_last_tick_at` and ticks only if it is still `None`. `_publish` stays non-blocking (`call_soon_threadsafe`), so holding the tick lock across it costs nothing measurable.
- [ ] **Step 4: Run** `pytest tests/test_state_hub.py tests/test_api_events.py -o addopts=""`. Expected: PASS.
- [ ] **Step 5: Commit** `fix(api): the hub delivers events in the order it made them`.

### Task 2: Header status and verdict tone are decided in Python

**Files:**
- Modify: `nanometa_live/viewmodels/run.py`, `nanometa_live/viewmodels/verdict.py`, `nanometa_live/api/models.py`, `nanometa_live/api/app.py`
- Modify: `nanometa_live/app/callbacks/status.py` (`update_status_display` and the six note helpers above `register_status`, lines 31 to 140, move to `viewmodels/run.py`)
- Test: `tests/test_viewmodels_run.py`, `tests/test_viewmodels_verdict.py`, `tests/test_api_endpoints.py`

**Interfaces:**
- Produces:

```python
# viewmodels/run.py
HeaderColor = Literal["green", "red", "blue", "orange", "gray"]

@dataclass(frozen=True)
class HeaderStatus:
    color: HeaderColor
    text: str          # "RUNNING", "ERROR", "Complete", "Stopped", "VIEWING", "STANDBY"
    details: str

def header_status(status: Optional[Mapping[str, Any]],
                  config: Optional[Mapping[str, Any]],
                  *, include_last_update: bool = True) -> HeaderStatus: ...

# viewmodels/verdict.py
Tone = Literal["danger", "caution", "ok", "info", "neutral"]
VERDICT_TONE: Dict[str, Tone] = {
    "ACTION_REQUIRED": "danger",
    "MONITORING": "caution", "NOT_SCREENED": "caution",
    "INSUFFICIENT_READS": "caution", "PIPELINE_ERROR": "caution",
    "RESULTS_UNAVAILABLE": "caution", "RESULTS_UNREADABLE": "caution",
    "ALL_CLEAR": "ok", "SCREENING": "info", "STANDBY": "neutral",
}

# api/models.py
class HeaderStatusView(BaseModel): color: HeaderColor; text: str; details: str
# RunStatusResponse gains: header: HeaderStatusView
# VerdictView gains:       tone: Tone
```

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_viewmodels_run.py, class TestHeaderStatus
@pytest.mark.parametrize("status,config", HEADER_CASES)  # running batch, running realtime,
# error, completed with skipped tasks, stopped with reason, visualization with a
# previous run, idle with a previous run, idle with none, status None
def test_dash_header_equals_the_view_model(self, status, config):
    color, text, details = update_status_display(status, config)   # via get_callback_fn
    assert (color, text, details) == astuple(header_status(status, config))

def test_api_form_omits_the_clock_reading(self):
    hs = header_status({"running": True, "last_update": 1.0}, {}, include_last_update=False)
    assert "Last update" not in hs.details

# tests/test_viewmodels_verdict.py, class TestTone
def test_every_state_has_a_tone(self):
    assert set(VERDICT_TONE) == set(get_args(VerdictState))
def test_only_all_clear_is_ok(self):
    assert [s for s, t in VERDICT_TONE.items() if t == "ok"] == ["ALL_CLEAR"]
def test_only_action_required_is_danger(self):
    assert [s for s, t in VERDICT_TONE.items() if t == "danger"] == ["ACTION_REQUIRED"]

# endpoint tests
def test_run_status_carries_the_header(client): ...   # body["header"]["text"] == "STANDBY" on an idle mock backend
def test_verdict_carries_its_tone(client): ...        # body["verdict"]["tone"] == "neutral" for STANDBY
```

- [ ] **Step 2: Run** the three files with `-o addopts=""`. Expected: FAIL (`header_status`, `VERDICT_TONE` not defined; keys missing).
- [ ] **Step 3: Implement.** Move the body of `update_status_display` and its note helpers into `viewmodels/run.py` unchanged; the callback returns `astuple(header_status(status, config))`. With `include_last_update=False` the "Last update: HH:MM:SS" element is left out: the hub publishes `run.status` on the status signature, which excludes `last_update`, so a clock reading inside `details` would be stale between events. The API passes `False`; the raw `last_update` already travels in `status`. `VerdictView.from_result` sets `tone=VERDICT_TONE[d.state]`.
- [ ] **Step 4: Regenerate the schema** with `python scripts/dump_openapi.py` and run `pytest tests/test_viewmodels_run.py tests/test_viewmodels_verdict.py tests/test_api_openapi_snapshot.py tests/test_server_composition.py -o addopts=""` plus the Dash status tests (`pytest -k "status" -o addopts=""`). Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): header status and verdict tone are sent as data`.

### Task 3: The alert panel becomes a view model that Dash renders from

**Files:**
- Create: `nanometa_live/viewmodels/alerts.py`
- Modify: `nanometa_live/viewmodels/verdict.py` (`VerdictResult`, `gather_verdict`)
- Modify: `nanometa_live/app/tabs/dashboard_helpers.py` (`_create_pathogen_alert_panel`, lines 1985 to 2201), `nanometa_live/app/tabs/dashboard_tab.py` (`update_pathogen_alert_panel`)
- Test: `tests/test_viewmodels_alerts.py`, `tests/test_alert_panel_dual_rendering.py`

**Interfaces:**
- Consumes: `_check_pathogens_both(detected_organisms, config) -> (dangerous, subthreshold)`; `samples_for_detection(detection, taxid_to_samples)`; `get_per_sample_organisms_cached(main_dir, samples, config)`; `augment_attribution_for_unresolved(main_dir, samples, detections, taxid_to_samples, config)`; `_load_validation_lookup(main_dir)`; `_summarise_validation_for_taxid(samples, taxid, lookup)`; `_card_confidence(reads)`; `ALERT_PANEL_CARD_CAP` (30); `resolve_samples(main_dir, available_samples)`.
- Produces:

```python
# viewmodels/verdict.py: VerdictResult gains
dangerous: Tuple[Dict[str, Any], ...] = ()   # the above-threshold hits gather_verdict found, threat-sorted

# viewmodels/alerts.py
Tier = Literal["critical", "high", "watched"]

@dataclass(frozen=True)
class AlertSample:
    sample: str
    reads: int
    abundance: float
    is_negative_control: bool

@dataclass(frozen=True)
class AlertCard:
    tier: Tier
    name: str
    common_name: str
    taxid: Optional[int]
    reads: int
    abundance_pct: float
    confidence: Optional[str]          # critical tier only, from _card_confidence
    recommendation: Optional[str]      # critical and high tiers
    samples: Tuple[AlertSample, ...]   # all of them, sorted by reads, as Dash shows today
    attribution_taxid: Optional[int]   # the key the per-sample list is fetched by; None if another card used it
    validation: Optional[Dict[str, Any]]   # exactly what _summarise_validation_for_taxid returns, or the "pending" dict
    ambiguous_with: Tuple[str, ...]

@dataclass(frozen=True)
class AlertPanel:
    cards: Tuple[AlertCard, ...]       # at most ALERT_PANEL_CARD_CAP, in threat order
    critical_count: int                # counts cover every hit, shown or not
    high_count: int
    watched_count: int
    overflow_count: int
    overflow_names: Tuple[str, ...]    # the first three hidden names
    error: Optional[str] = None
    @property
    def total(self) -> int: ...

EMPTY_ALERT_PANEL: AlertPanel

def build_alert_panel(dangerous: Sequence[Mapping[str, Any]],
                      taxid_to_samples: Mapping[int, List[Dict[str, Any]]],
                      main_dir: Optional[str]) -> AlertPanel: ...

def gather_alert_panel(result: VerdictResult,
                       config: Optional[Mapping[str, Any]],
                       available_samples: Optional[List[str]] = None) -> AlertPanel: ...

# app/tabs/dashboard_helpers.py
def render_alert_panel(panel: AlertPanel) -> Tuple[html.Div, Dict[str, str]]: ...
```

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_viewmodels_alerts.py
def test_cap_hides_cards_never_state():
    panel = build_alert_panel(_hits(129, tier="critical"), {}, None)
    assert len(panel.cards) == 30 and panel.overflow_count == 99
    assert panel.critical_count == 129 and panel.total == 129
    assert panel.overflow_names == tuple(h["name"] for h in _hits(129)[30:33])

def test_cards_keep_the_threat_order_they_arrived_in(): ...
def test_tiers_follow_threat_level():        # "critical"; "high" and "high_risk"; anything else is "watched"
def test_confidence_only_on_critical_and_recommendation_not_on_watched(): ...
def test_two_entries_on_one_database_node_share_one_attribution_key():
    # B. mallei and B. pseudomallei resolve to one node: the second card's attribution_taxid is None
def test_validation_is_pending_when_validation_ran_for_other_taxids(tmp_path): ...
def test_no_validation_key_when_validation_never_ran(): ...
def test_samples_carry_the_negative_control_flag(): ...
def test_nothing_above_threshold_is_the_empty_panel():
    assert build_alert_panel([], {}, None) == EMPTY_ALERT_PANEL

def test_gather_never_loads_the_aggregate(monkeypatch, results_tree):
    result = gather_verdict(config=cfg, status={}, dir_seen=True,
                            validation_has_results=False, available_samples=None)
    calls = _count(monkeypatch, "nanometa_live.core.utils.classification_loaders.load_kraken_data",
                   only_sample="All Samples")
    gather_alert_panel(result, cfg)
    assert calls == []

def test_gather_returns_an_error_panel_when_attribution_raises(monkeypatch):
    # get_per_sample_organisms_cached raises: cards are still built, without samples, and panel.error is set

def test_verdict_result_carries_the_hits_it_decided_on(results_tree_with_detection):
    assert [d["name"] for d in result.dangerous] == ["Francisella tularensis"]

# tests/test_alert_panel_dual_rendering.py
@pytest.mark.parametrize("hits", [1, 3, 31, 129])
def test_dash_panel_text_comes_from_the_view_model(hits):
    panel = build_alert_panel(_hits(hits), _samples_for(_hits(hits)), None)
    text = _all_text(render_alert_panel(panel)[0])
    for card in panel.cards:
        assert card.name in text and f"{card.reads:,}" in text
    if panel.overflow_count:
        assert f"...and {panel.overflow_count} more watched organisms above threshold" in text
    assert (f"{panel.total} WATCHED ORGANISMS DETECTED" in text) == (panel.total > 1)

def test_legacy_entry_point_is_a_thin_wrapper(): ...   # _create_pathogen_alert_panel(...) == render_alert_panel(build_alert_panel(...)) by text
```

- [ ] **Step 2: Run** both files with `-o addopts=""`. Expected: FAIL at import.
- [ ] **Step 3: Implement.** `build_alert_panel` is the loop of `_create_pathogen_alert_panel` with the component calls replaced by `AlertCard(...)`; `render_alert_panel` is the remainder (cards to `CriticalPathogenAlert` / `HighRiskPathogenAlert` / `WatchedSpeciesAlert`, the overflow row, the header, the "Watched Species (N)" heading). `_create_pathogen_alert_panel` keeps its signature and body-in-two-calls so its existing tests stand. `gather_verdict` passes `dangerous=tuple(dangerous)` into `VerdictResult`. `gather_alert_panel` takes `result.dangerous`; with none it returns `EMPTY_ALERT_PANEL` without touching the disk; otherwise it resolves samples, reads the per-tick organisms memo, applies `augment_attribution_for_unresolved` (the second look the banner applies) and calls `build_alert_panel`; an exception in that part is caught, logged once at WARNING and reported in `error`. `update_pathogen_alert_panel` keeps its own load and gates and ends in `render_alert_panel(build_alert_panel(dangerous, taxid_to_samples, main_dir))`.
- [ ] **Step 4: Run** `pytest tests/test_viewmodels_alerts.py tests/test_alert_panel_dual_rendering.py tests/test_component_budgets.py tests/test_tick_call_counts.py tests/test_dashboard_tab_callbacks.py tests/test_verdict_entry_fence.py -o addopts=""` and `python scripts/check_code_size.py`. Expected: PASS.
- [ ] **Step 5: Commit** `refactor(dashboard): the alert panel is built as data, then rendered`.

### Task 4: Alerts endpoints

**Files:**
- Modify: `nanometa_live/api/models.py`, `nanometa_live/api/hub.py` (`_observe_verdict`, `HubSnapshot`, `_tick_serialised`), `nanometa_live/api/app.py`
- Test: `tests/test_state_hub.py`, `tests/test_api_alerts.py`

**Interfaces:**
- Consumes: `gather_alert_panel`, `AlertPanel`, `VerdictResult.dangerous` (Task 3).
- Produces:

```python
# api/models.py
ALERT_CARD_SAMPLES_INLINE = 5
class AlertSampleView(BaseModel): sample: str; reads: int; abundance: float; is_negative_control: bool
class AlertValidationView(BaseModel):       # extra="allow"; typed keys:
    status: str; identity: float; method: str; n_validated: int; n_samples: int
class AlertCardView(BaseModel):
    tier: Tier; name: str; common_name: str; taxid: Optional[int]
    reads: int; abundance_pct: float
    confidence: Optional[str]; recommendation: Optional[str]
    samples: List[AlertSampleView]          # the first ALERT_CARD_SAMPLES_INLINE
    sample_count: int                       # all of them
    attribution_taxid: Optional[int]
    validation: Optional[AlertValidationView]
    ambiguous_with: List[str]
class AlertPanelView(BaseModel):
    cards: List[AlertCardView]; total: int
    critical_count: int; high_count: int; watched_count: int
    overflow_count: int; overflow_names: List[str]; error: Optional[str]
    @classmethod
    def from_panel(cls, panel: AlertPanel) -> "AlertPanelView": ...
class AlertsResponse(BaseModel): epoch: int; results_dir: str; panel: AlertPanelView
class AlertSamplesResponse(BaseModel): epoch: int; taxid: int; samples: List[AlertSampleView]

# api/hub.py: HubSnapshot gains  alerts: AlertPanel
# routes: GET /api/v1/alerts -> AlertsResponse
#         GET /api/v1/alerts/{taxid}/samples -> AlertSamplesResponse, 404 when no shown card has that attribution_taxid
```

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_api_alerts.py
def test_alerts_lists_the_detection_the_verdict_reports(client_with_detection):
    v = client.get("/api/v1/verdict").json(); a = client.get("/api/v1/alerts").json()
    assert v["verdict"]["state"] == "ACTION_REQUIRED" and a["epoch"] == v["epoch"]
    assert [c["name"] for c in a["panel"]["cards"]] == ["Francisella tularensis"]
def test_alerts_is_empty_not_an_error_without_results(client): ...      # 200, total 0, error None
def test_card_carries_five_samples_and_the_full_count(client_96_barcodes):
    card = ...; assert len(card["samples"]) == 5 and card["sample_count"] == 96
def test_sample_list_endpoint_returns_every_sample(client_96_barcodes): ...   # 96 rows, sorted by reads
def test_sample_list_is_404_for_an_unknown_taxid(client): ...
def test_alerts_payload_budget(client_129_hits_96_barcodes):
    assert len(client.get("/api/v1/alerts").content) <= 64_000
def test_panel_error_is_data_not_a_500(client, monkeypatch): ...         # gather_alert_panel raises -> 200 with panel.error set

# tests/test_state_hub.py, class TestTheAlertPanelFollowsTheVerdict
def test_one_aggregate_load_per_tick_with_alerts(hub, counted_loads): ...   # the tick after a change: same count as before this task
def test_a_quiet_tick_builds_no_panel(hub, monkeypatch): ...
def test_alert_change_alone_publishes_verdict_changed(hub): ...
    # the verdict view is equal, a card's read count moved: one verdict.changed event
```

- [ ] **Step 2: Run** both files with `-o addopts=""`. Expected: FAIL (404 on `/alerts`; `HubSnapshot` has no `alerts`).
- [ ] **Step 3: Implement.** `_observe_verdict` builds the panel from the `VerdictResult` it already holds, under the same recompute key as the verdict, and returns it; when the verdict computation failed it holds `EMPTY_ALERT_PANEL` with `error` set to the same message. The hub publishes `verdict.changed` when the verdict view or the panel differs from the held one. `from_panel` truncates `samples` to `ALERT_CARD_SAMPLES_INLINE` and sets `sample_count`.
- [ ] **Step 4: Regenerate the schema** (`python scripts/dump_openapi.py`), then run `pytest tests/test_api_alerts.py tests/test_state_hub.py tests/test_api_openapi_snapshot.py -o addopts=""` and the per-poll cost gate with the CI arguments. Expected: PASS; gate OK.
- [ ] **Step 5: Measure** the hub tick after a change with `python -m scripts.perf.hub_cadence` at 2, 24 and 96 samples, before and after this task's commit, and put the six numbers in the task report. A rise above 15% at 96 samples is a finding to report, not to tune away silently.
- [ ] **Step 6: Commit** `feat(api): alert panel and its per-sample list`.

### Task 5: Readiness is held by one server-side service

**Files:**
- Create: `nanometa_live/viewmodels/readiness.py`, `nanometa_live/core/watchlist/snapshot.py`
- Modify: `nanometa_live/app/callbacks/readiness.py` (module globals and helpers at lines 38 to 235; `gate_readiness_recompute`, `publish_probe_result`, `update_readiness_state`), `nanometa_live/app/tabs/preparation_tab.py` (`hydrate_watchlist_entries_snapshot`, line 1428)
- Modify: `nanometa_live/api/hub.py`, `nanometa_live/api/server.py`, `nanometa_live/api/app.py`, `nanometa_live/api/models.py`, `nanometa_live/app/assets/sse_client.js` (`TYPES`)
- Test: `tests/test_readiness_service.py`, `tests/test_api_readiness.py`, `tests/test_state_hub.py`; named edit: tests that import `_serialize_report`, `_empty_readiness_state`, `_readiness_fingerprint`, `_readiness_unchanged`, `_probe_window_is_fresh` from `callbacks/readiness.py` import the public names below instead

**Interfaces:**
- Consumes: `ReadinessChecker().check_readiness(config, watchlist_entries=..., reload_genomes=...)`; `Severity`; `readiness_blocks_start(readiness, config) -> List[str]` and `NOT_CHECKED_MESSAGE` (`app/utils/start_gate.py`).
- Produces:

```python
# core/watchlist/snapshot.py
def watchlist_entries_snapshot(config: Optional[Mapping[str, Any]]) -> List[Dict[str, Any]]: ...
    # the list hydrate_watchlist_entries_snapshot builds today, from the live WatchlistManager

# viewmodels/readiness.py
READINESS_TTL_S = 60.0
def serialize_report(report) -> Dict[str, Any]: ...
def empty_readiness_state(message: str) -> Dict[str, Any]: ...
def readiness_fingerprint(config, watchlist_entries) -> str: ...
def readiness_unchanged(prev, new) -> bool: ...
def probe_window_is_fresh(stamp, fingerprint: str, now: float) -> bool: ...

@dataclass(frozen=True)
class ReadinessSnapshot:
    state: Dict[str, Any]     # the readiness-state Store schema
    ts: float                 # 0.0 when never computed
    fingerprint: str
    checked: bool

class ReadinessService:
    on_change: Optional[Callable[[], None]] = None
    def __init__(self, *, ttl_s: float = READINESS_TTL_S, checker_factory=None, clock=time.time): ...
    def ensure_started(self) -> None: ...                        # idempotent; daemon thread "readiness-probes"
    def submit(self, config, watchlist_entries=None, *,
               genome_changed: bool = False, force: bool = False) -> None: ...
    def adopt(self, state: Mapping[str, Any], fingerprint: str) -> bool: ...
    def latest(self) -> ReadinessSnapshot: ...

def get_readiness_service() -> ReadinessService: ...            # one per process

# api/models.py
class ReadinessCheckView(BaseModel): name: str; passed: bool; severity: SeverityName; message: str
class ReadinessSummary(BaseModel): total: int; passed: int; failed: int; critical_failures: int; warnings: int
class ReadinessResponse(BaseModel):
    epoch: int; checked: bool; ready: bool
    summary: ReadinessSummary; checks: List[ReadinessCheckView]
    computed_at: Optional[float]; error: Optional[str]
    blocks_start: List[str]            # readiness_blocks_start(state, config): what the Start gate would say
# SeverityName = Literal[...] with exactly the values of readiness_checker.Severity

# api/hub.py: StateHub(backend_manager, session, *, readiness=None, clock=...)
#             HubSnapshot gains  readiness: ReadinessSnapshot ; event type "readiness.changed" with data {}
```

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_readiness_service.py
def test_submit_computes_once_and_latest_returns_it(fake_checker): ...
def test_same_inputs_within_the_ttl_do_not_recompute(fake_checker, clock): ...
def test_a_changed_fingerprint_recomputes(fake_checker): ...
def test_force_and_genome_change_recompute_inside_the_ttl(fake_checker): ...
def test_none_entries_are_read_from_the_live_watchlist(monkeypatch): ...
    # submit(config) with no entries calls watchlist_entries_snapshot(config), and the
    # fingerprint equals the one for submit(config, that_list)
def test_checker_exception_becomes_an_error_state(fake_checker): ...
def test_on_change_fires_only_when_the_result_differs(fake_checker): ...   # computed_at alone does not count
def test_adopt_takes_a_newer_state_and_refuses_an_older_one(): ...
def test_never_submitted_reads_not_checked():
    snap = ReadinessService().latest()
    assert snap.checked is False and snap.state["ready"] is False

# tests/test_api_readiness.py
def test_not_checked_blocks_start_with_the_gate_message(client):
    body = client.get("/api/v1/run/readiness").json()
    assert body["checked"] is False and body["blocks_start"] == [NOT_CHECKED_MESSAGE]
def test_critical_failure_is_named_as_the_gate_names_it(client, service): ...
def test_ready_state(client, service): ...        # ready True, blocks_start []
def test_severity_literal_matches_the_checker():
    assert set(get_args(SeverityName)) == {s.value for s in Severity}

# tests/test_state_hub.py, class TestReadinessIsReadNotComputed
def test_a_tick_never_calls_the_checker(hub, service, fake_checker): ...
def test_a_changed_result_publishes_readiness_changed_once(hub, service): ...
def test_hub_without_a_service_reports_not_checked(hub): ...

# existing Dash tests keep passing: tests/test_readiness_spawn_gate.py and the readiness callback tests
```

- [ ] **Step 2: Run** the three files with `-o addopts=""`. Expected: FAIL at import.
- [ ] **Step 3: Implement the service.** The thread, its inputs and its result are today's `_probe_loop`, `_probe_input` and `_probe_result`, moved into the class; the five helpers move with their bodies unchanged and lose the underscore. `submit` stores the inputs, resolves `None` entries through `watchlist_entries_snapshot`, and wakes the thread when the fingerprint is not fresh, on `genome_changed`, or on `force`. `adopt` stores a state computed elsewhere (the "Check Everything" worker) when its `computed_at` is newer and returns whether it did.
- [ ] **Step 4: Rewire Dash.** `gate_readiness_recompute` calls `get_readiness_service().ensure_started()` and `.submit(config, watchlist_entries, genome_changed=...)`; `publish_probe_result` reads `.latest()`. Add one main-process callback `adopt_checked_readiness` with `Input("readiness-state", "data")`, `State("app-config", "data")`, `State("watchlist-entries-snapshot", "data")` and its own Output, a new `dcc.Store(id="readiness-adopted")` placed beside `readiness-probe-stamp` in `app/app.py` (line 421), which calls `service.adopt(state, readiness_fingerprint(config, entries))`, so the background worker's result reaches the service without a second run of the probes. `update_readiness_state` keeps `background=True` and its Inputs. `hydrate_watchlist_entries_snapshot` returns `watchlist_entries_snapshot(config)`.
- [ ] **Step 5: Wire the server.** `build_asgi_app` takes the process service, sets `service.on_change = hub.wake`, passes it to `StateHub(..., readiness=service)`, and replaces `session.on_change = hub.wake` with a function that calls `hub.wake()` and `service.submit(session.effective_config())`; the lifespan calls `service.ensure_started()` and submits the boot configuration once. The hub's tick reads `service.latest()` and publishes `readiness.changed` when `checked` or the state without `computed_at` differs. Add `'readiness.changed'` to `TYPES` in `sse_client.js`; it is not a refresh trigger for Dash.
- [ ] **Step 6: Regenerate the schema**, then run `pytest tests/test_readiness_service.py tests/test_api_readiness.py tests/test_state_hub.py tests/test_readiness_spawn_gate.py tests/test_sse_dash_bridge.py tests/test_server_composition.py tests/test_api_openapi_snapshot.py tests/test_cache_inventory.py -o addopts=""` and `pytest -k "readiness" -o addopts=""`. Expected: PASS.
- [ ] **Step 7: Commit** `feat(api): readiness is held by one service; /run/readiness reads it`.

### Task 6: Response fixtures written by Python

The frontend is tested against what Python produces. Each fixture is the exact JSON body of one endpoint, built through the real view models.

**Files:**
- Create: `scripts/dump_api_fixtures.py`, `tests/fixtures/api/*.json`, `tests/fixtures/api/index.json`
- Test: `tests/test_api_fixtures.py`

**Interfaces:**
- Produces: `build_fixtures() -> Dict[str, dict]` (name to body) in the script; `index.json` is `{"verdict": [...names], "alerts": [...], "run_status": [...], "samples": [...], "readiness": [...]}`. File name is `<group>.<name>.json`.

Required names:

| Group | Names |
|-------|-------|
| `verdict` | `standby`, `screening`, `all_clear`, `all_clear_stopped_run`, `monitoring`, `not_screened`, `insufficient_reads`, `action_required`, `action_required_shallow`, `action_required_negative_control`, `action_required_ambiguous`, `action_required_attribution_failed`, `action_required_unreadable_reports`, `action_required_many` (12 pathogens), `pipeline_error`, `results_unavailable`, `results_unreadable` |
| `alerts` | `empty`, `one_critical`, `mixed_tiers`, `validated`, `validation_pending`, `capped_129` (96 samples each), `panel_error` |
| `run_status` | `standby`, `starting`, `running_batch`, `running_realtime`, `error`, `complete_with_skipped_tasks`, `stopped_operator`, `viewing_previous_run` |
| `samples` | `two`, `ninety_six` (with one sample without output, one negative control, one with unreadable reports) |
| `readiness` | `not_checked`, `ready`, `critical_failure`, `warnings_only`, `check_error` |

- [ ] **Step 1: Write the failing tests.**

```python
def test_committed_fixtures_equal_what_python_builds_now():
    built = build_fixtures()
    on_disk = {p.stem: json.loads(p.read_text()) for p in FIXTURES.glob("*.json") if p.name != "index.json"}
    assert built == on_disk
def test_every_verdict_state_has_a_fixture():
    states = {json.loads(p.read_text())["verdict"]["state"] for p in FIXTURES.glob("verdict.*.json")}
    assert states == set(get_args(VerdictState))
def test_every_run_state_has_a_fixture(): ...        # RunState literals
def test_every_tier_and_every_tone_appears(): ...
def test_fixtures_validate_against_their_response_models(): ...   # VerdictResponse.model_validate(body) etc.
def test_index_lists_exactly_the_files(): ...
```

- [ ] **Step 2: Run** `pytest tests/test_api_fixtures.py -o addopts=""`. Expected: FAIL (no script).
- [ ] **Step 3: Implement** `build_fixtures`. Verdict bodies come from `select_verdict(...)` with constructed inputs, wrapped in `VerdictResult` and `VerdictView.from_result`; alert bodies from `build_alert_panel` with constructed hits; run-status bodies from `header_status` and `resolve_run_state` on constructed status dicts; no hand-written verdict text. The epoch is fixed at 7 and `results_dir` at `/results/demo`; no wall-clock value is written. `python scripts/dump_api_fixtures.py` writes the files; `--check` exits 1 on a difference.
- [ ] **Step 4: Run** the test file. Expected: PASS.
- [ ] **Step 5: Commit** `test(api): response fixtures for every verdict, alert, run and readiness state`.

### Task 7: Frontend scaffold, tokens and generated types

**Files:**
- Create: everything under `frontend/` except the feature directories filled by Tasks 9 to 12 (`api/client.ts`, `api/queries.ts`, `api/events.ts`, `api/connection.ts`, `shell/`, `dashboard/`, `catalogue/`)
- Create: `tests/test_frontend_contract.py`
- Modify: `.gitignore` (add `frontend/node_modules/`)

**Interfaces:**
- Produces: npm scripts `dev`, `build` (`tsc -b && vite build`), `typecheck`, `lint`, `test` (`vitest run`), `gen:api` (`openapi-typescript ../docs/api/openapi-v1.json -o src/api/schema.d.ts`), `check:api` (generate to a temporary file and fail on a difference), `size`. Path alias `@fixtures` to `../tests/fixtures/api`. Exports:

```ts
// theme/tokens.ts
export const tokens: { color: {...}; space: [...8 px grid]; radius: {...}; fontSize: { sm: 12, md: 14, lg: 18 }; fontFamily: string }
// theme/tone.ts
export type Tone = components['schemas']['VerdictView']['tone']
export function toneStyle(tone: Tone): { bg: string; border: string; fg: string; Icon: Icon; word: string }
export function headerColor(c: components['schemas']['HeaderStatusView']['color']): string
// components/StateFrame.tsx
export function StateFrame(props: { state: 'loading' | 'empty' | 'stale' | 'error' | 'ready';
  emptyText?: string; errorText?: string; staleText?: string; onRetry?: () => void; children: ReactNode }): JSX.Element
// components/Count.tsx
export function Count({ value }: { value: number }): JSX.Element     // tabular numerals, thousands separators
// test/fixtures.ts
export function fixture<G extends keyof Index>(group: G, name: string): BodyOf<G>
export const index: Index
```

- [ ] **Step 1: Bring in the spike's scaffold** with `git restore --source spike/react-migration -- frontend` (there is no `frontend/` on this branch, so nothing is overwritten), then delete `src/main.tsx`'s demo routes. Do not merge the spike branch.
- [ ] **Step 2: Pin Node.** Write `frontend/.nvmrc` with the Active LTS line that `nvm ls-remote --lts` (or https://nodejs.org) names on the day; record it in the task report. The spike ran on v25.7.0, which is not an LTS line.
- [ ] **Step 3: Add packages** with npm: `@tanstack/react-query`, `@tabler/icons-react`, `@fontsource-variable/inter`; dev: `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`, `openapi-typescript`, `axe-core`. Zustand, TanStack Virtual, plotly.js and AG Grid are not added in this phase: nothing here needs them. Commit `package-lock.json`.
- [ ] **Step 4: Write the failing tests.**

```ts
// theme/tone.test.ts
it('gives every tone an icon and a word')            // five tones, no empty word
it('uses the ok colours for ok only')                // toneStyle('ok').bg differs from the other four
it('meets 4.5:1 contrast for text on every tone background, light and dark')   // computed from tokens
// components/StateFrame.test.tsx
it('shows a skeleton while loading and no spinner')
it('keeps children visible and adds the stale text when stale')
it('shows the error text and a retry button')
it('shows the empty text given, never a default')    // emptyText is required for state "empty"
// components/Count.test.tsx
it('formats 34096 as 34,096 with tabular numerals')
// test/fixtures.test.ts
it('loads every fixture the index names')
```

```python
# tests/test_frontend_contract.py
def test_generated_types_cover_every_api_path():
    paths = json.loads(OPENAPI.read_text())["paths"]
    text = (FRONTEND / "src/api/schema.d.ts").read_text()
    assert all(f'"{p}"' in text for p in paths)
def test_no_state_literal_in_component_code():
    literals = set(get_args(VerdictState)) | set(get_args(RunState))
    offenders = [(f, lit) for f in _source_files(exclude=("test", "catalogue", ".test.", "schema.d.ts"))
                 for lit in literals if re.search(rf"\b{lit}\b", f.read_text())]
    assert offenders == []
def test_lock_file_is_committed_and_install_scripts_are_not_needed(): ...   # package-lock.json tracked; no "postinstall" in package.json
def test_vite_writes_into_the_package():
    cfg = (FRONTEND / "vite.config.ts").read_text()
    assert "base: '/v2/'" in cfg and "../nanometa_live/web/dist" in cfg and "assetsDir: 'assets'" in cfg
```

- [ ] **Step 5: Run** `npm --prefix frontend test` and `pytest tests/test_frontend_contract.py -o addopts=""`. Expected: FAIL (modules missing; `schema.d.ts` missing).
- [ ] **Step 6: Implement** the token file, the Mantine theme built from it (Inter variable font imported from the package, system stack as fallback; light default; `primaryColor` neutral), `tone.ts`, `StateFrame`, `Count`, `test/setup.ts`, `test/fixtures.ts`, and run `npm run gen:api`. `main.tsx` mounts `MantineProvider`, `QueryClientProvider` and the router with one placeholder route. In `vite.config.ts` add the Vitest block (`environment: 'jsdom'`, `setupFiles`), the alias, and a dev proxy from `/api` to `http://127.0.0.1:8050`.
- [ ] **Step 7: Run** `npm --prefix frontend run typecheck && npm --prefix frontend run lint && npm --prefix frontend test && npm --prefix frontend run build` and the pytest file. Expected: PASS; `nanometa_live/web/dist/index.html` exists and `dist/assets/` has no subdirectory.
- [ ] **Step 8: Commit** `feat(frontend): Vite app, design tokens, generated API types`.

### Task 8: The server serves `/v2`, and the wheel carries it

**Files:**
- Create: `nanometa_live/web/__init__.py`, `nanometa_live/api/frontend.py`
- Modify: `nanometa_live/api/app.py` (`create_api`), `nanometa_live/api/server.py` (`build_asgi_app`), `scripts/dump_openapi.py` if it reads `/openapi.json`
- Modify: `pyproject.toml` (package-data), `MANIFEST.in`, `nanometa_live/cli/doctor.py`, `nanometa_live/app/components/header.py`, `nanometa_live/app/app.py` (the `create_header` call at line 509)
- Test: `tests/test_frontend_serving.py`, `tests/test_wheel_ships_assets.py`, `tests/test_cli_prepare.py` (the doctor tests)

**Interfaces:**
- Produces:

```python
# web/__init__.py  (imports nothing outside the standard library)
BUILD_COMMAND = "npm --prefix frontend ci --ignore-scripts && npm --prefix frontend run build"
def dist_dir() -> Path: ...                 # <package>/web/dist
def frontend_built(dist: Optional[Path] = None) -> bool: ...   # index.html exists

# api/frontend.py
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
def add_frontend_routes(app: FastAPI, dist: Optional[Path] = None) -> None: ...
# create_api(..., *, lifespan=None, frontend_dist: Optional[Path] = None); docs_url=None, redoc_url=None,
# openapi_url="/api/v1/openapi.json"
# create_header(title="Nanometa Live", *, new_interface_link: bool = False)
```

- [ ] **Step 1: Write the failing tests.**

```python
# tests/test_frontend_serving.py  (a tmp dist with index.html, assets/app-abc.js, assets/inter-xyz.woff2)
@pytest.mark.parametrize("path", ["/v2", "/v2/", "/v2/dashboard", "/v2/a/b/c"])
def test_any_page_path_gets_the_app(client, path):
    r = client.get(path)
    assert r.status_code == 200 and "<div id=\"root\">" in r.text
    assert r.headers["content-security-policy"] == CSP and r.headers["cache-control"] == "no-cache"
def test_a_built_file_is_served_as_itself(client):
    r = client.get("/v2/assets/app-abc.js")
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["content-security-policy"] == CSP
@pytest.mark.parametrize("path", ["/v2/../pyproject.toml", "/v2/%2e%2e/%2e%2e/etc/passwd", "/v2/assets/../../secret"])
def test_no_path_reaches_a_file_outside_the_build(client, path): ...     # body is index.html or 404; never the outside file
def test_a_missing_asset_is_404_not_the_app(client):                      # /v2/assets/nope.js -> 404
def test_missing_build_names_the_command(client_without_build):
    r = client.get("/v2"); assert r.status_code == 404 and BUILD_COMMAND in r.text
def test_api_and_dash_are_unaffected(client): ...                         # /api/v1/health 200; "/" reaches the mounted app
def test_no_swagger_page_is_served(client):
    assert "swagger" not in client.get("/docs").text.lower()
    assert client.get("/api/v1/openapi.json").status_code == 200
def test_v2_routes_are_not_in_the_schema(): ...
def test_header_link_only_with_a_build():
    assert _has_href(create_header(new_interface_link=True), "/v2/")
    assert not _has_href(create_header(), "/v2/")

# tests/test_wheel_ships_assets.py, new class TestFrontendBuild
def test_both_globs_are_listed():
    data = tomllib.loads(PYPROJECT.read_text())["tool"]["setuptools"]["package-data"]["nanometa_live"]
    assert "web/dist/*" in data and "web/dist/assets/*" in data
def test_every_built_file_is_in_the_wheel(wheel_contents):
    if not frontend_built():
        if os.environ.get("NANOMETA_REQUIRE_FRONTEND") == "1":
            pytest.fail("the frontend build is required here and is absent")
        pytest.skip("no frontend build in this checkout")
    for f in dist_dir().rglob("*"):
        if f.is_file():
            assert f"nanometa_live/web/dist/{f.relative_to(dist_dir()).as_posix()}" in wheel_contents

# doctor
def test_doctor_reports_a_missing_frontend_build_with_the_command(...): ...   # an INFO row, not a problem: Dash works without it
```

- [ ] **Step 2: Run** the three files with `-o addopts=""`. Expected: FAIL.
- [ ] **Step 3: Implement.** `add_frontend_routes` registers `/v2` and `/v2/{path:path}` with `include_in_schema=False`, before the Dash mount: a path that resolves to a file inside `dist` is served with the long cache header; a path under `assets/` that does not exist is 404; any other path gets `index.html` with `no-cache`; every response carries `CSP`. Containment is checked on the resolved path (`dist.resolve() in target.resolve().parents`). Without a build both routes answer 404 with a short HTML page naming `BUILD_COMMAND`. `build_asgi_app` passes `dist_dir()`. The header shows "New interface (preview)" linking to `/v2/` only when `frontend_built()` and the new server is in use; `app/app.py` passes the flag. Add the two package-data globs with a comment on why both, `recursive-include nanometa_live/web/dist *` to `MANIFEST.in`, and the doctor row "Frontend build".
- [ ] **Step 4: Run** the three files, `pytest tests/test_server_composition.py tests/test_api_openapi_snapshot.py tests/test_no_external_assets.py -o addopts=""`, and `NANOMETA_REQUIRE_FRONTEND=1 pytest tests/test_wheel_ships_assets.py -o addopts=""` with the build of Task 7 present. Expected: PASS.
- [ ] **Step 5: Check by hand** that a wheel installed into a fresh virtual environment serves `/v2/` with `PATH` holding no `node` (spike check B5): `pip wheel . --no-deps -w /tmp/nm-wheel`, install, start with `--main_dir` on a synthetic dataset, `curl -sI http://127.0.0.1:<port>/v2/`. Record the output in the task report.
- [ ] **Step 6: Commit** `feat(api): serve the built interface at /v2 and ship it in the wheel`.

### Task 9: API client, queries and the shared event stream

**Files:**
- Create: `frontend/src/api/client.ts`, `queries.ts`, `events.ts`, `connection.ts` and their `*.test.ts`
- Modify: `tests/test_frontend_contract.py`, `nanometa_live/api/hub.py` (the constant `HUB_EVENT_TYPES`)

**Interfaces:**
- Consumes: `schema.d.ts`; the protocol of `sse_client.js` (Task 5 added `readiness.changed`).
- Produces:

```ts
// api/client.ts
export class ApiError extends Error { status: number }
export const api: {
  runStatus(): Promise<RunStatusResponse>; verdict(): Promise<VerdictResponse>
  samples(): Promise<SamplesResponse>; alerts(): Promise<AlertsResponse>
  alertSamples(taxid: number): Promise<AlertSamplesResponse>; readiness(): Promise<ReadinessResponse>
}
// api/queries.ts
export const keys = { runStatus: ['run', 'status'], verdict: ['verdict'], samples: ['samples'],
  alerts: ['alerts'], alertSamples: (t: number) => ['alerts', t, 'samples'], readiness: ['run', 'readiness'] } as const
export function useRunStatus(), useVerdict(), useSamples(), useAlerts(), useReadiness()
export function useAlertSamples(taxid: number | null, enabled: boolean)
// api/events.ts
export const STREAM_NAME = 'nanometa-sse'
export const STREAM_URL = '/api/v1/events'
export const EVENT_TYPES = ['hello', 'run.status', 'results.changed', 'samples.changed',
  'verdict.changed', 'readiness.changed', 'resync', 'heartbeat'] as const
export type StreamEventType = (typeof EVENT_TYPES)[number]
export const INVALIDATES: Record<StreamEventType, 'all' | readonly (readonly unknown[])[]>
export function openStream(onEvent: (t: StreamEventType) => void): { mode: 'shared' | 'polling'; close(): void }
// api/connection.ts
export const HEARTBEAT_TIMEOUT_MS = 35_000
export const POLL_INTERVAL_MS = 10_000
export type Connection = 'live' | 'lost' | 'polling'
export function ConnectionProvider(props: { children: ReactNode }): JSX.Element   // opens the stream once, invalidates, tracks silence
export function useConnection(): Connection
```

`INVALIDATES`: `hello` and `resync` are `'all'`; `run.status` is `[keys.runStatus]`; `results.changed` is `[keys.verdict, keys.alerts, keys.samples]`; `samples.changed` is `[keys.samples]`; `verdict.changed` is `[keys.verdict, keys.alerts]`; `readiness.changed` is `[keys.readiness]`; `heartbeat` is `[]`.

- [ ] **Step 1: Write the failing tests.**

```ts
// events.test.ts (navigator.locks, BroadcastChannel and EventSource replaced by fakes)
it('the lock holder opens one EventSource and posts each type string on the channel')
it('the holder delivers to its own handler, since the channel does not echo')
it('a second tab opens no EventSource and receives from the channel')
it('ignores a channel message that is not a known type')
it('falls back to polling when Web Locks or BroadcastChannel is missing, and opens no stream')
// connection.test.ts (fake timers, a QueryClient spy)
it('invalidates exactly the keys mapped to each event type')
it('invalidates everything on hello and on resync')
it('reports lost after 35 s of silence')
it('refetches everything on the next event after being lost, and reports live')
it('refetches everything when the tab becomes visible again')
it('polls every 10 s in polling mode and never reports lost')
// client.test.ts
it('throws ApiError with the status on a non-2xx answer')
it('requests with cache: no-store')
```

```python
# tests/test_frontend_contract.py
def test_event_type_lists_agree():
    ts = _ts_string_array(FRONTEND / "src/api/events.ts", "EVENT_TYPES")
    js = _js_string_array(ASSETS / "sse_client.js", "TYPES")
    assert set(ts) == set(js) == HUB_EVENT_TYPES     # a constant added to api/hub.py listing every type it publishes or a stream makes
def test_stream_name_and_url_agree(): ...            # 'nanometa-sse' and '/api/v1/events' in both files
```

- [ ] **Step 2: Run** `npm --prefix frontend test` and the pytest file. Expected: FAIL.
- [ ] **Step 3: Implement.** Queries use `staleTime: Infinity`, `retry: 2`, `refetchOnWindowFocus: false`, and `refetchInterval: POLL_INTERVAL_MS` only in polling mode; previous data is kept while refetching. The stream follows `sse_client.js` line for line in behaviour: the holder's promise never resolves, a message is the bare type string. Add `HUB_EVENT_TYPES` to `api/hub.py` and use it in the `Event` comment.
- [ ] **Step 4: Run** typecheck, lint, tests and the pytest file. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): typed client, queries and the shared event stream`.

### Task 10: Application shell

**Files:**
- Create: `frontend/src/router.tsx`, `frontend/src/shell/*.tsx` and their tests; modify `frontend/src/main.tsx`

**Interfaces:**
- Consumes: hooks of Task 9; `toneStyle`, `headerColor`, `StateFrame`, `Count` (Task 7); fixtures (Task 6).
- Produces: routes `/` (Dashboard) and `/catalogue` under base path `/v2`; search parameter `sample?: string` validated on the root route, absent meaning "All Samples"; `useSelectedSample(): [string | null, (s: string | null) => void]`. Layout: top bar (title, run-state badge, header status, readiness badge, sample select, theme toggle, link "Current interface" to `/`), then the verdict strip, then left navigation and the page. Navigation groups "Monitoring" (Dashboard enabled; Organisms, Taxonomy, Quality Control, Validation, Reports shown disabled with the hint "in the current interface") and "Set-up" (Configuration, Watchlist, Preparation, Deployment, the same).

- [ ] **Step 1: Write the failing tests** (each renders the component with a fixture through a test QueryClient):

```ts
// RunStateBadge.test.tsx
it.each(index.run_status)('shows the run state word and header text for %s')        // run.run_state and header.text both in the document
// HeaderStatus.test.tsx
it.each(index.run_status)('renders header.details verbatim for %s')
it('wraps long details and never clamps them')                                      // complete_with_skipped_tasks: full string present
// ReadinessBadge.test.tsx
it('says "Not checked" with the gate message for not_checked')
it('shows passed/total and lists every failed check with its message for critical_failure')
it('lists blocks_start verbatim')
it('opens its panel from the keyboard')
// SampleSelect.test.tsx
it('lists All Samples first, then every sample by display_name')
it('marks a sample without output, a negative control and one with unreadable reports, and hides none')
it('writes the choice to the sample search parameter and clears it for All Samples')
it('keeps a selected sample that has left the list, marked "not in this results folder"')
// VerdictStrip.test.tsx
it.each(index.verdict)('shows the title and the tone word for %s')
it('names the first pathogen and "+11 more" for action_required_many, with the full subtitle in title')
it('does not change when the selected sample changes')                              // aggregate-scoped
it('links to the Dashboard')
// ConnectionNotice.test.tsx
it('is absent when live, says "Connection to the server lost" when lost, and "Refreshing every 10 s" when polling')
// AppShell.test.tsx
it('renders the strip on every route')
it('marks server data stale while the connection is lost')
```

- [ ] **Step 2: Run** `npm --prefix frontend test`. Expected: FAIL.
- [ ] **Step 3: Implement** the shell. The run-state badge colour comes from `run.color`, the header dot from `headerColor(header.color)`, the strip from `toneStyle(verdict.tone)`; no component reads `state` or `run_state` to decide anything. The theme toggle uses Mantine's colour-scheme manager with the storage key `nanometa-color-scheme`. Each data component goes through `StateFrame`: skeleton on first load, last data plus the stale text when `useConnection()` is `lost` or the query is in error with data, the error text plus Retry with no data.
- [ ] **Step 4: Run** typecheck, lint, tests, build, and `pytest tests/test_frontend_contract.py -o addopts=""`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): application shell with run state, verdict strip, readiness and sample selector`.

### Task 11: Dashboard page

**Files:**
- Create: `frontend/src/dashboard/*.tsx`, `frontend/src/components/useFlashOnChange.ts` and their tests; modify `frontend/src/router.tsx`

**Interfaces:**
- Consumes: hooks of Task 9; shell pieces of Task 10.
- Produces: `DashboardPage` at `/`; `VerdictBanner({ verdict, stale })`; `AlertPanel({ panel })`; `AlertCard({ card })`; `SampleAttribution({ card })`; `SampleList({ samples, selected, onSelect })`; `useFlashOnChange(value: unknown): boolean` (true for 1.5 s after a change, never when `prefers-reduced-motion` is set).

- [ ] **Step 1: Write the failing tests.**

```ts
// VerdictBanner.test.tsx
it.each(index.verdict)('renders title and subtitle verbatim for %s')
it.each(index.verdict)('uses the tone Python sent for %s')                         // data-tone attribute equals verdict.tone
it('renders every attribution phrase verbatim for action_required')
it('shows the negative-control clause for action_required_negative_control')       // it is part of the phrase; assert the fixture's text
it('shows attribution_note when attribution_failed')
it('renders all 12 pathogens of action_required_many without truncation')
it('has an icon and a word for every tone, so it does not rely on colour')
it('keeps the last verdict and marks it when a refetch fails')                     // Review Focus 5
it('shows a skeleton before the first answer, never a default verdict')
it('flashes once when the state changes and not when only the epoch changes')
// AlertPanel.test.tsx
it('renders nothing but "No watched organism is above its alert threshold" for empty')   // distinct from the loading and error texts
it('shows the total heading only when more than one organism is detected')
it('renders 30 cards and the row "...and 99 more watched organisms above threshold" for capped_129')
it('groups watched-tier cards under "Watched Species (N)"')
it('shows panel.error verbatim and says the verdict above is unaffected for panel_error')
// AlertCard.test.tsx
it('shows name, common name, reads with separators, abundance, and the recommendation on critical and high')
it('shows confidence on critical only')
it('shows "or <name>" for ambiguous_with')
it('shows the validation badge text for validated and for validation_pending, and none without validation')
// SampleAttribution.test.tsx
it('lists the inline samples and "+91 more" when sample_count is 96')
it('fetches the full list only when "+91 more" is opened')                         // no alertSamples request before the click
it('marks negative-control samples')
it('offers no "+N more" when attribution_taxid is null')
// SampleList.test.tsx
it('renders 96 rows with their marks')
it('selects a row from the keyboard and writes the search parameter')
// DashboardPage.test.tsx
it('makes at most 6 API requests on first load')
it('does not change the banner or the alert panel when a sample is selected')              // aggregate-scoped
it('says more of the dashboard is in the current interface, with a link to /')
```

- [ ] **Step 2: Run** `npm --prefix frontend test`. Expected: FAIL.
- [ ] **Step 3: Implement.** The banner prints `title`, `subtitle`, each `attribution[i].phrase`, and `attribution_note`; it composes no sentence of its own. Card wording that Dash composes in components today (the overflow row, "Watched Species (N)", "N WATCHED ORGANISMS DETECTED") is reproduced with the same words, taken from the dual-rendering test of Task 3. The panel and the sample list never follow each other's selection; the banner and the panel ignore the selected sample.
- [ ] **Step 4: Run** typecheck, lint, tests, build, `npm --prefix frontend run size`, and `pytest tests/test_frontend_contract.py -o addopts=""`. Expected: PASS; the size script prints both gzip totals and they are within budget.
- [ ] **Step 5: Commit** `feat(frontend): dashboard with verdict banner, alert panel and sample list`.

### Task 12: Component catalogue

**Files:**
- Create: `frontend/src/catalogue/CataloguePage.tsx`, `entries.tsx`, `catalogue.test.tsx`

**Interfaces:**
- Produces: `entries: { id: string; group: string; title: string; render: () => ReactNode }[]`; route `/catalogue` shows them grouped, each in a frame with its id as an anchor, with a theme toggle. Entry ids are `<component>/<fixture>` plus `<component>/loading`, `/stale` and `/error`.

- [ ] **Step 1: Write the failing tests.**

```ts
it('has a banner and a strip entry for every verdict fixture')
it('has an alert panel entry for every alerts fixture')
it('has a header entry for every run_status fixture, a readiness entry for every readiness fixture, a sample list entry for both samples fixtures')
it('has loading, stale and error entries for every data component')
it('renders every entry without throwing, in light and in dark')
```

- [ ] **Step 2: Run** the test. Expected: FAIL.
- [ ] **Step 3: Implement** the entries from `index` (so a new fixture appears without an edit) and the page. The catalogue is lazy-loaded so it adds nothing to the Dashboard's initial JavaScript; `npm run size` must still pass.
- [ ] **Step 4: Run** typecheck, lint, tests, build, size. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): catalogue of every component in every state`.

### Task 13: End-to-end tests in a real browser

**Files:**
- Create: `tests/e2e/__init__.py`, `tests/e2e/conftest.py`, `tests/e2e/test_v2_dashboard.py`, `tests/e2e/test_v2_offline_and_access.py`, `tests/e2e/test_v2_scale.py`
- Modify: `pytest.ini` (marker `e2e`), `pyproject.toml` (optional dependency group `e2e = ["playwright>=1.58.0"]`, the version in the `nf-core` environment), `tests/conftest.py` (skip rule, beside the `slow` one)

**Interfaces:**
- Produces: marker `e2e`; a test so marked is skipped unless `NANOMETA_E2E=1`, `playwright` imports and `frontend_built()`. Fixtures: `live_server(results_dir, *, running: bool = False) -> str` (base URL; `build_asgi_app` on a bare `dash.Dash` app with a mock backend whose `get_status()` reports `running`, run by `uvicorn.Server` in a thread on a free port, stopped through `should_exit`), `page` (Chromium, 1366 by 768), `external_requests(page) -> list` (every request whose origin is not the server's), `run_axe(page) -> list` (reads `frontend/node_modules/axe-core/axe.min.js` and runs it with `page.evaluate`, which the content security policy does not block; `add_script_tag` would be refused).

- [ ] **Step 1: Write the tests** (they fail until the fixtures exist):

```python
# test_v2_dashboard.py
def test_dashboard_shows_the_verdict_the_api_reports(live_server, page, dataset_with_detection): ...
    # banner title == GET /api/v1/verdict title; strip shows the same title
def test_a_changed_report_reaches_the_screen_within_3_s(live_server_running, page, dataset): ...
    # write a report that adds a watched organism above threshold, mtime 2 s in the past;
    # assert the banner title changes within 3.0 s of the write (hub cadence of an active run)
def test_two_tabs_share_one_stream(live_server, context): ...          # hub.subscriber_count() == 1 with two pages open
def test_stopped_server_is_announced(live_server, page): ...           # stop the server: "Connection to the server lost" within 40 s; data marked stale
def test_selected_sample_survives_a_reload_through_the_url(live_server, page): ...
def test_deep_link_loads(live_server, page): ...                       # /v2/catalogue opened directly
# test_v2_offline_and_access.py
def test_no_request_leaves_the_origin(live_server, page, external_requests): ...   # Dashboard and catalogue, both themes: []
def test_no_csp_violation(live_server, page): ...                      # no securitypolicyviolation event, console clean at warning level
def test_fonts_load_from_the_package(live_server, page): ...           # document.fonts has Inter loaded; its URL is under /v2/assets/
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_axe_finds_no_serious_violation(live_server, page, run_axe, scheme): ...   # Dashboard and catalogue; impact serious or critical: []
def test_every_control_is_reachable_by_keyboard(live_server, page): ...            # Tab reaches sample select, readiness, theme toggle, nav, first card
# test_v2_scale.py  (96 samples, 129-entry watchlist with every entry above threshold)
def test_dashboard_dom_budget_at_scale(live_server, page, dataset_96x129):
    assert page.evaluate("document.querySelectorAll('*').length") <= 3000
def test_payload_budgets_at_scale(live_server, dataset_96x129): ...     # /alerts <= 64 kB, /samples <= 16 kB
def test_first_load_requests_at_scale(live_server, page, dataset_96x129): ...   # at most 6 /api/ requests before the banner shows
def test_sample_select_stays_responsive_at_96(live_server, page, dataset_96x129): ...   # choosing a sample updates the URL within 100 ms
```

- [ ] **Step 2: Implement** the fixtures and the skip rule; build the datasets with `generate_test_dataset` (back-date files so the stability window has passed) and a generated watchlist YAML.
- [ ] **Step 3: Run** `python -m playwright install chromium` once, then `NANOMETA_E2E=1 pytest tests/e2e -o addopts="" -p no:cacheprovider`. Expected: PASS. Then run plain `pytest tests/e2e -o addopts=""`. Expected: all skipped.
- [ ] **Step 4: Save screenshots** of every catalogue entry in both themes to `/tmp/nm-catalogue-<date>/` with a small script under `scripts/` (`scripts/capture_catalogue.py <base-url> <outdir>`); they are the operator-review material of Task 16 and are not compared in CI in this phase (font rendering differs between macOS and the Linux runner).
- [ ] **Step 5: Commit** `test(e2e): the React dashboard in a real browser: latency, offline, access, scale`.

### Task 14: CI and the release build

**Files:**
- Modify: `.github/workflows/tests.yml`, `.github/workflows/publish.yml`, `.github/workflows/dependency-health.yml`
- Test: `tests/test_ci_workflows.py` (create)

**Interfaces:**
- Produces: job `frontend` (checkout, the GitHub-owned `actions/setup-node` at its current major with `node-version-file: frontend/.nvmrc`, `npm ci --ignore-scripts`, `typecheck`, `lint`, `test`, `build`, `size`, `check:api`); job `e2e` (Python 3.12, the same Node build, `pip install -e ".[dev,e2e]"`, `python -m playwright install --with-deps chromium`, `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`); in `publish.yml` the frontend is built before `python -m build`, then `NANOMETA_REQUIRE_FRONTEND=1 pytest tests/test_wheel_ships_assets.py -o addopts=""`; in `dependency-health.yml` a step `npm audit --omit=dev` in `frontend/`. Only GitHub-owned actions are used (the repository refuses third-party actions).

- [ ] **Step 1: Write the failing tests.**

```python
def test_only_github_owned_actions():                 # every "uses:" in the three files starts with "actions/"
def test_frontend_job_runs_the_six_commands_in_order(): ...
def test_release_builds_the_frontend_before_the_wheel():
    steps = _run_steps("publish.yml", job="build")
    assert _index(steps, "npm --prefix frontend run build") < _index(steps, "python -m build")
def test_release_requires_the_frontend_in_the_wheel(): ...   # NANOMETA_REQUIRE_FRONTEND=1 appears after the build
def test_installs_never_run_package_scripts(): ...           # every "npm ci" has --ignore-scripts
```

- [ ] **Step 2: Run** the test file. Expected: FAIL.
- [ ] **Step 3: Edit** the three workflows.
- [ ] **Step 4: Run** the test file and each job's commands locally in order, as written in the workflow. Expected: PASS. The workflows themselves cannot run while the work is local only; say so in the task report and list "first CI run of the frontend and e2e jobs" as owed.
- [ ] **Step 5: Commit** `ci: build, test and size-check the frontend; browser tests; release builds it first`.

### Task 15: Documentation and records

**Files:**
- Modify: `CLAUDE.md` ("API and state hub": the three routes, the two fields, `readiness.changed`, ordered delivery, the alert panel view model and the no-second-load rule, the readiness service, `/v2` serving and the missing-build behaviour, the shared-stream rule now binding two clients, the state-literal fence; move the two closed items out of "Known limits")
- Modify: `docs/api-reference.md` ("HTTP API (v1)"), `docs/developer-guide.md` (new section "Frontend": layout, commands, how a field reaches the screen, how to add a fixture), `docs/decisions/0013-frontend-is-built-at-release.md` (Evidence: the tests that now exist), `docs/decisions/0011-react-frontend-on-a-typed-api.md` (Evidence: fixtures, contract fence), `README.md` (one paragraph: the preview at `/v2`)
- Create: `frontend/README.md` (replace the spike's)

- [ ] **Step 1: Write** the changes. State what was measured and on which machine; do not describe the interface as finished or production-ready.
- [ ] **Step 2: Run** `pytest tests/test_decision_records.py tests/test_compatibility_matrix.py -o addopts=""` and the link check the repository uses for docs, if it runs offline. Expected: PASS.
- [ ] **Step 3: Commit** `docs: the React shell and dashboard, its endpoints and how to build it`.

### Task 16: Gate B verification

**Files:**
- Create: `docs/audit/react-shell-dashboard-phase2-<date>.md`
- Modify: `docs/superpowers/specs/2026-11-26-react-migration.md` only if a measured value replaces a working target, with the date

- [ ] **Step 1: Full suite** in the `nf-core` environment (`pytest`), the code-size gate, the per-poll cost gate with the CI arguments, `npm --prefix frontend` typecheck, lint, test, build, size, check:api, and `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`. Record counts and any failure by name.
- [ ] **Step 2: Live real-time run** with nanorunner on the Bioshield demonstration data (two barcodes, results on the internal disk), one Dash tab and one `/v2` tab open in the Playwright browser. Readiness is met through the interface; no override variable is set. Record: seconds from Start to the React strip leaving STANDBY; seconds from a report landing on disk to the React banner changing, for at least five arrivals (target 3 s); that the Dash banner and the React banner show the same title and subtitle at each reading; open streams on the server (target 1); open pipes after the run; Ctrl-C with both tabs attached.
- [ ] **Step 3: Scale.** Hub tick cost and `/alerts` build cost at 24 and 96 generated samples with 129 hits (`python -m scripts.perf.hub_cadence`); the DOM, payload and request counts from `tests/e2e/test_v2_scale.py`; the two gzip totals from `npm run size`.
- [ ] **Step 4: Write the audit note** with one table of target, measured value, machine and verdict per Gate B criterion: latency, bundle size, the 96-barcode drill, "every verdict state renders from fixtures" (the fence and test names), operator review, estimates. Add a "Not shown" section.
- [ ] **Step 5: Operator review package.** Run `scripts/capture_catalogue.py` and list the folder in the note. Sending it to the Barcelona operator is the project owner's step; record it as owed, with the date sent and the comments when they exist.
- [ ] **Step 6: Re-base the estimate.** From the execution ledger and `git log`, give the working time this phase took against the programme's estimate for it, and scale the estimates of Phases 3 to 5 by that ratio, with the caveat that one phase is one data point.
- [ ] **Step 7: Owed to machines not reachable here**, listed in the note and not claimed: the targets re-measured on a field laptop; the air-gapped rig (install without Node, `/v2` served, fonts resolve); Linux and Python 3.11/3.12 through CI; Firefox and Safari.
- [ ] **Step 8: Commit** `docs(audit): Gate B measurements for the React shell and dashboard`. Gate B is the project owner's decision; the note states what was and was not shown and does not declare the gate passed.
