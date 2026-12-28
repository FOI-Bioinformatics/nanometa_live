# React Migration Phase 4a (Write Guard, Jobs and Run Control) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The first state-changing endpoints of the API, and Start, Stop, Continue and Archive from `/v2`.
- Every write route is guarded by a per-launch token and an origin check.
- Long actions run as jobs that report progress through events.
- One function decides what a Start does, for Dash and the API alike.
- React gains a Start/Stop control, the Stop confirmation, the collision dialog and a notice region.

**Architecture:** As plans 3a to 3f, with these additions.
- **Write guard.** `api/write_guard.py` holds a per-process token, sets it as a cookie on the `/v2` page, and provides one FastAPI dependency that every non-GET `/api/v1` route takes. The dependency checks the token, the `Origin` header and the `Host` header.
- **Transition outcomes.** `BackendManager` keeps each start or stop outcome under an id, so the API reads its own outcome and Dash keeps its once-per-process toast.
- **Jobs.** `api/jobs.py` has a job manager: a small thread pool and job records (id, kind, state, progress text, outcome sentence). The events `job.progress` and `job.done` are published through the hub's ordered publish path.
- **Start plan.** `viewmodels/run_control.py` holds `plan_start`, a pure function over the configuration, the status, the readiness snapshot and the results folder on disk. It answers refuse (with Python's sentences), collision (with the collision description and its sentences) or launch (with the folder). Dash's `start_or_prompt_stop` and `handle_collision_choice` and the API's `POST /run/start` call it.
- **Routes.** `POST /run/start` (optional `decision`: `archive` or `continue`, with the folder the dialog showed) and `POST /run/stop` each return a job. `GET /jobs/{id}` reads one job. `/run/status` gains a `controls` field saying whether Start and Stop are available, and why not.
- **React.** The shell header gains the control, two dialogs and a notice region (an `aria-live` region; no new dependency).

**Phase 4 is split** (this plan is 4a; the others are written after it):
- 4a: write guard, jobs, run control.
- 4b: Configuration page and the configuration service as the authority. Apply, Reset, load and save move to the server; the last-writer-wins session ends.
- 4c: Export (Export Results and Export Plots).
- 4d: Watchlist page.
- 4e: Preparation (readiness "Check Everything", database scan, mappings, genomes) and Deployment (bundles).
- 4f: on-demand validation, Acknowledge and Dismiss.

The order was proposed on 2026-12-01 and adopted pending the owner's confirmation (Export moved before Watchlist). Phase 4's exit, "a run can be configured, started, stopped, continued and exported from `/v2` alone", is met at 4c. 4a delivers "started, stopped, continued".

**Tech Stack:** As plan 3f. No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, with decision records 0011 to 0013. The spec's rule: "the server binds to localhost by default, and endpoints that change state require a per-launch token and an origin check."

Other sources:
- **Fact digest** of the current run control, configuration state, background callbacks, API security and React shell, written for this plan: `/private/tmp/claude-501/-Users-andreassjodin-Code-nanometa-live/ba4c50d1-25fc-4de6-ac61-7c1d50bed29a/scratchpad/phase4a-digest.md`. Its section 7 lists 27 risks; this plan answers each (see "Rulings" and "Corrections"). Its facts are restated where a task needs them.
- **Project rules:** CLAUDE.md "API and state hub", "Start is gated on the server", "How a real-time run ends is part of the verdict", "Backend hardening", "Run metadata on disk". The developer guide's "Adding a data page" section is binding for the React parts.

**Preconditions:**
- **Branch.** Create `feat/react-migration-phase4a` from `feat/react-migration-phase1` at edd1010 or later. Nothing is pushed. Never commit to `dev`.
- **Commands.** As plan 3f:
  - Python: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t<N>`, `-o addopts=""` for named files;
  - frontend: `npm --prefix frontend run <script>`, never vitest from the repository root;
  - browser: `NANOMETA_E2E=1`.
- **Never run Nextflow in a test**, and never set `NANOMETA_ALLOW_NOT_READY` or `start_without_readiness` in a test or a run. Tests use a real `BackendManager` with a fake workflow manager (Task 9 builds one for the browser), or the existing fakes.
- **Binding lessons of 3a to 3f**, carried on every dispatch:
  - TDD, with a deliberate break where the behaviour already holds;
  - the code-size gate every task;
  - an oracle recorded before the code it compares against changes;
  - data words from Python, proved by sentinel tests;
  - browser tests re-run by every task that changes `/v2`;
  - no dead code left behind a moved function.

## Rulings on the spec

1. **The token is an HttpOnly cookie set with the `/v2` page.**
   - `GET /v2` and `GET /v2/{path}` (the HTML answers only, not assets) set `nanometa_write=<token>; Path=/api/v1; HttpOnly; SameSite=Strict`. The token is `secrets.token_urlsafe(32)`, made once per process.
   - Every non-GET `/api/v1` route requires the cookie (compared with `hmac.compare_digest`), an `Origin` header naming the page's own origin, and a `Host` header in the allow-list. Otherwise it answers 403 with a sentence and changes nothing.
   - The allow-list is `127.0.0.1`, `localhost` and `[::1]` with the server's port. Writes through the API are loopback-only whatever the bind address (ruling of 2026-12-01, pending the owner's confirmation). With `--host` set to a network address, a page loaded from that address can read but not change state; its write answers 403 with "Changes can be made only on the machine running Nanometa Live." 
   - A server restart invalidates open tabs. Their writes answer 403 with "The server was restarted since this page was loaded. Reload the page to continue." The client shows it and offers a reload; nothing retries silently.
   - Why a cookie: the CSP refuses inline scripts, `index.html` is static, and `fetch` sends same-origin cookies by default. `SameSite=Strict` plus the Origin and Host checks cover cross-site requests and DNS rebinding.
   - Dash's own POST routes take a same-origin check now (ruling of 2026-12-01, pending the owner's confirmation; Correction R11): a Flask `before_request` refuses a POST whose `Origin` does not name the request's own `Host`, or whose `Host` is neither a loopback name nor the `--host` value, with 403. Dash gets no token (every Dash interaction is a POST and Dash is removed in Phase 6), and a Dash page served to a network address keeps working, as today.
2. **`POST /run/start` launches the session's configuration**, the one the hub and every page describe (`session.effective_config`). The request carries no configuration.
   - It wins over a body configuration because 4b makes the configuration service the authority. Until then the last-writer-wins limit of Phase 1 stands, and the start response names the folder it will write to.
   - After a launch from the API, the session holds the launched configuration with its derived folder. The pages then follow the run after it ends (Correction R8).
3. **A collision is a two-step exchange, and the server re-decides every step.**
   - The first `POST /run/start` answers `409` with the collision description.
   - The second carries `decision` and the `outdir` the dialog showed. The server recomputes everything (readiness, existing results, run record, input and watchlist match, settings difference, transition guard).
   - If the folder or the description changed, it answers `409` again with the new description. It never acts on the browser's copy.
   - Archive and start run inside one backend transition, so two decisions in flight cannot both archive (Correction R7).
4. **The Start gate reads the readiness service, for Dash and the API alike.**
   - It passes only when the service's latest result describes the configuration about to launch: the snapshot's fingerprint equals `readiness_fingerprint` of that configuration and the enabled watchlist, taken before the run folder is derived.
   - Otherwise the answer is a refusal, with a sentence saying readiness is being checked for this configuration, and the service is asked to check it.
   - This ends the Phase 2 limit that Dash's Start read a tab's copy up to one poll old (Correction R6).
5. **Jobs report progress through events, and the page reads the job.**
   - `job.progress` and `job.done` join `HUB_EVENT_TYPES` and both clients' lists. As every event is, they are invalidation signals only: the client refetches `GET /jobs/{id}` (no payload path through the tab relay).
   - A job's outcome is kept for 10 minutes after it ends, at most 50 jobs.
6. **Run control appears in the shell header**, beside the run state, as in Dash.
   - Whether Start or Stop is available, and the reason when not, comes from `/run/status` `controls`, decided in Python (the state-literal fence holds).
   - The Stop confirmation and the collision dialog are Mantine modals.
   - Outcomes are shown in a notice region below the header, which announces through `aria-live="polite"`, plus `assertive` for a refusal or a failure.
   - There is no toast library and no new dependency.
7. **Continue over a different input is refused** (ruling of 2026-12-01, pending the owner's confirmation; Correction R10). When the run record's input fingerprint differs from the configuration's (input folder, sample handling, processing mode, Kraken2 database), the collision offers Archive and Cancel only, and a `continue` decision is refused with code `input_differs` and the sentence "Continuing would mix results from two different inputs. Move the existing results to a subfolder, or choose another results folder." Dash takes it.
8. **Dash keeps its controls, ids and toasts**; only the decisions move.
   - Dash calls `plan_start` and reads the service's readiness.
   - Its completion toast follows the run's recorded stop reason, not a per-tab flag (Correction R4).
   - Under "From Gate B onward no new interface work is done in Dash", Dash's changes in this plan are corrections of shared behaviour only.

## Global Constraints

### Server side
- **Routes.** New routes, under `/api/v1`, by addition only:
  - `POST /run/start`, with JSON body `{"decision": null | "archive" | "continue", "outdir": null | str}`;
  - `POST /run/stop`, with an empty body;
  - `GET /jobs/{job_id}`;
  - `GET /jobs`, the jobs of this process, newest first, at most 50.

  Every write route takes the write guard (ruling 1).
- **New fields.**
  - `RunStatusResponse.controls`: `{start: {available: bool, label: str, reason: str | null}, stop: {available: bool, label: str}}`.
  - New response models `RunStartResponse` and `JobView`.
- **New event types:** `job.progress`, `job.done`.
- **Status codes.**
  - `POST /run/start`: `202` with `{job: JobView}` when a launch began. `409` with `{collision: CollisionView}` for a collision. `409` with `{refusal: RefusalView}` for a refusal (readiness, visualization only, no configuration, a transition in progress, an orphan pipeline, no folder). `403` from the guard.
  - `POST /run/stop`: `202` with a job, `409` with a refusal when nothing is running or a transition is in progress, or `403`.
  - Never 500. An unexpected exception is a refusal naming the exception's type only, logged once per message.
- **Malformed input is refused with a sentence, never 422.**
  - An unknown `decision` or an `outdir` that is not a string gives `409` with the refusal "The decision was not understood; open the dialog again."
  - A missing body counts as `decision: null`.
- **Write routes are registered before the Dash mount.** `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS` on `/v2` and `/v2/{path}` answer `405` with the CSP and nosniff (Correction R9).
- **Request thread.** A write route returns within 200 ms; the launch runs in a job. Nothing is added to `StateHub.tick` except the publishing of job events through the ordered publish path.
- **Error text** in a response carries the exception's type only; the text goes to the log, once per message.
- **Imports and words.** `viewmodels/` imports neither pydantic nor fastapi. Every sentence about the data is decided in Python, including the collision sentences and the settings-difference rows (the browser never draws the arrow character itself).
- **Tests.** Every existing test passes without edits unless a task names the edit. The coverage floor, the code-size gate and the per-poll gate are not relaxed. No aliases. No Nextflow in tests.

### Corrections to the current behaviour

Each is a checklist row marked as a correction, and Dash takes it too unless it is marked API only.
- **R1.** Archive and Continue in the collision dialog do not ask the readiness gate again, although `start_gate.py` says every launch path does. The decision step asks it.
- **R2.** The Continue refusal trusts `has_metadata` from the browser-held pending Store. It is read from disk at the decision.
- **R3.** `visualization_only` is enforced only by the disabled button. `plan_start` refuses it with Dash's tooltip sentence, "Not available in visualization mode - displaying existing results only".
- **R4.** A Stop made elsewhere, or by the inactivity backstop, is announced in a Dash tab as "has finished. Results are up to date.", because the stop flag is per tab. The completion toast reads the run's `stopped_run` / `stop_reason`.
- **R5.** `start(resume=True)` falls back to a fresh run, with a log line only, when no work directory exists. The outcome sentence states it: "No earlier work directory was found, so the run started fresh."
- **R6.** Dash's Start gate read the tab's readiness copy. Both interfaces read the service and require it to describe the configuration being launched (ruling 4).
- **R7.** Two collision decisions in flight could each archive before one start was refused. Archive and start run in one transition (ruling 3).
- **R8, API only.** After an API-started run ends, the session would fall back to the last Dash-written or boot configuration, and every page would leave the run's folder. The launch writes the launched configuration into the session.
- **R9, API only.** `POST`, `PUT` and `OPTIONS` on `/v2` reached the Dash mount without the CSP (Phase 2 limit). They answer 405 with the CSP.
- **R10.** Continue was offered over a different input, mixing two datasets in one cumulative report. It is refused (ruling 7).
- **R11, Dash.** Dash's POST routes accepted a request from any origin, so a web page in the same browser could start or stop a run. They take the same-origin and host check (ruling 1).

### Frontend
- **Files.** New code goes under `frontend/src/run/`: `RunControl.tsx`, `StopDialog.tsx`, `CollisionDialog.tsx`, `NoticeRegion.tsx`, `words.ts` (with `// dash:` citations: `app/callbacks/status.py`, `app/components/header.py`, `app/components/collision_modal.py`, `app/callbacks/start_stop.py`), and tests. Also `api/client.ts` (a `post` helper with `credentials: 'same-origin'`, reading the 403 sentence), `api/keys.ts`, `queries.ts` and `events.ts`.
- **No decision logic in components.**
  - Availability, the reasons, the collision sentences and rows, every refusal, the outcomes, and job progress and its text come from Python.
  - The words fence holds, and the state-literal fence holds.
- **The browser computes** only which dialog is open and which job it follows (in component state, not in the URL).
- **Design rules as 3a to 3f.**
  - Every component has loading, error and stale states.
  - A button that sent a request is disabled until the answer.
  - A job's progress text is shown under the control while it runs (the spec's "every long action shows progress").
  - A 403 sentence offers "Reload".
- **The shell's first-load budget** in `npm run size` is unchanged unless measured growth requires it; then it rises by the growth plus 5 kB, rounded up to the next 5 kB, and the figure is stated.
- **Zero external requests.** The CSP is unchanged.

### Working budgets

| What | Budget |
|---|---|
| `POST /run/start`, `POST /run/stop` answer | within 200 ms (the work is in the job), checked in the suite with a fake backend |
| Click Start to the header reading starting (e2e, fake workflow) | within 1.5 s |
| Click Stop confirm to the header reading stopped (e2e, fake workflow that stops at once) | within 3 s |
| Per-poll gate (CI arguments) | unchanged |
| Hub tick with no job running | unchanged (`tests/test_state_hub.py::test_quiet_tick_cost_unchanged_with_throughput` form) |

Every timing is recorded with the 1-minute load average.

## Review Focus

1. **A cross-site page, or one at a different port, posting to `/api/v1/run/stop` on a running server.** It is refused with 403 and the run continues. This holds with the cookie present (SameSite would drop it, but the Origin check must stand alone), with `Origin: null`, and with a `Host` of an unknown name.
   - Pinned in Task 2: `test_a_cross_origin_write_is_refused_and_changes_nothing`, `test_an_unknown_host_is_refused`, `test_a_null_origin_is_refused`.
2. **A Start from `/v2` and a Start from a Dash tab within the same second.** One launches and the other is refused with "A start or stop is already in progress.". Neither archives twice, and both interfaces show the one run.
   - Pinned in Task 6: `test_two_starts_at_once_launch_one_run`.
3. **The results folder changes between the collision dialog and the decision**: another tab applied a new name, or files arrived. The decision answers 409 with the new description and does not archive.
   - Pinned in Task 6: `test_a_decision_for_a_folder_that_changed_is_described_again`.
4. **The server restarted while a `/v2` tab was open.** Its Stop answers 403 with the restart sentence, the page offers Reload, and after the reload the Stop works.
   - Pinned in Task 2: `test_a_token_from_an_earlier_process_is_refused_with_the_restart_sentence`. Also Task 9: `test_a_write_after_a_restart_offers_reload`.
5. **Readiness checked for one configuration, Start for another.** Start is refused with Python's sentence, and readiness is submitted for the configuration being launched.
   - Pinned in Task 5: `test_readiness_for_another_configuration_does_not_open_the_gate`.

## File Structure

```
docs/parity/run-control.md                    new checklist (page: Run control; dash_tab: header)
docs/decisions/0014-writes-need-a-launch-token.md   the write guard, as a decision record
nanometa_live/
  api/write_guard.py                          token, cookie, require_write dependency, Origin/Host allow-list
  api/jobs.py                                 JobManager, JobRecord, job events
  api/run_control.py, api/models/run_control.py     POST /run/start, /run/stop, GET /jobs
  api/frontend.py                             cookie on the HTML answers; 405 for other methods on /v2
  api/hub.py                                  publish entry point for job events; HUB_EVENT_TYPES
  api/app.py, api/server.py                   wiring; controls on /run/status
  core/workflow/backend_manager.py            transition outcomes by id; archive inside the start transition; R5 note
  viewmodels/run_control.py                   plan_start, StartPlan, CollisionView, RefusalView, run_controls
  app/callbacks/start_stop.py, progress.py    Dash renders from plan_start; completion follows stop_reason (R4)
  app/components/collision_modal.py           body rendered from CollisionView
  app/assets/sse_client.js                    event list
frontend/src/run/                             RunControl, StopDialog, CollisionDialog, NoticeRegion, words.ts (+tests)
frontend/src/api/                             client post helper, keys, queries, events
tests/test_write_guard.py, tests/test_jobs.py, tests/test_viewmodels_run_control.py,
tests/test_api_run_control.py, tests/test_run_control_dual_rendering.py,
tests/fixtures/run_control_oracle/, tests/e2e/test_v2_run_control.py
```

---

### Task 1: The run-control checklist

**Files:** Create `docs/parity/run-control.md`.

- [ ] **Step 1:** write the checklist in the README's format (`page: Run control`, `dash_tab: header`, `state: in progress`). Check `tests/test_parity_checklists.py` for any rule on `dash_tab`, and follow it. Every row is `open`, checked against the code the digest cites (`start_stop.py`, `status.py`, `header.py`, `collision_modal.py`, `progress.py`, `start_gate.py`). Add:
  - one row per element the operator sees or relies on: the button's label, state and tooltip; the Stop confirmation; the collision dialog's title, buttons and every body section; each toast; the readiness refusal; the completion announcement; the Preparation tab's proxy Start;
  - one row per correction R1 to R11;
  - `not ported:` rows for the Preparation tab's proxy Start button (its page is 4d) and the auto-navigation to the Dashboard (`/v2` has no tab to leave), each with a reason sentence.
- [ ] **Step 2:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): the run-control checklist`.

---

### Task 2: The write guard

**Files:**
- Create `nanometa_live/api/write_guard.py`, `tests/test_write_guard.py` and `docs/decisions/0014-writes-need-a-launch-token.md`.
- Modify `api/frontend.py` (the cookie on HTML answers; 405 for other methods on `/v2`), `api/app.py` and `api/server.py` (the allow-list from the bind host and port), `app/app.py` (the Flask `before_request` same-origin check, R11), and `tests/test_decision_records.py` if it needs a registration.

**Interfaces:**

```python
COOKIE = "nanometa_write"
RESTART_SENTENCE = "The server was restarted since this page was loaded. Reload the page to continue."
class WriteGuard:
    def __init__(self, host: str, port: int) -> None: ...           # token made here, once per process
    def cookie_header(self) -> str: ...                              # the Set-Cookie value
    def allowed_hosts(self) -> FrozenSet[str]: ...
    def check(self, request: Request) -> Optional[str]: ...          # None when allowed, else the refusal sentence
def require_write(request: Request) -> None: ...                     # FastAPI dependency: 403 + sentence, nosniff
```

- [ ] **Step 1: Write the failing tests:**
  - `test_the_page_sets_the_write_cookie` (`HttpOnly`, `SameSite=Strict`, `Path=/api/v1`; on the HTML answers only, not on assets);
  - `test_a_write_without_the_cookie_is_refused`;
  - `test_a_token_from_an_earlier_process_is_refused_with_the_restart_sentence`;
  - `test_a_cross_origin_write_is_refused_and_changes_nothing`;
  - `test_a_null_origin_is_refused`;
  - `test_an_unknown_host_is_refused`;
  - `test_localhost_127_and_ipv6_loopback_are_allowed`;
  - `test_a_write_from_a_network_address_is_refused` (a `--host` LAN bind: reads answer, writes are 403 with the loopback sentence);
  - `test_a_cross_origin_dash_post_is_refused` and `test_a_same_origin_dash_post_still_works`, also for a page served to the `--host` address (R11);
  - `test_get_routes_need_no_token` (every existing GET route unchanged);
  - `test_other_methods_on_v2_are_405_with_the_csp` (R9; POST, PUT, PATCH, DELETE, OPTIONS);
  - `test_the_comparison_is_constant_time` (`hmac.compare_digest` patched to record a call).

  The guard is exercised through a test route registered with `require_write`, until Task 6 adds the real routes.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Write the decision record (status, context, decision, consequences: Dash's POST takes a same-origin check but no token until Phase 6; a restart invalidates open tabs; API writes are loopback-only whatever the bind address).
- [ ] **Step 4:** run with `tests/test_frontend_serving.py tests/test_server_composition.py tests/test_decision_records.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commit `feat(api): the write guard: a per-launch token, an origin check and a host allow-list`.

---

### Task 3: Transition outcomes by id

**Files:** Modify `core/workflow/backend_manager.py`, and add tests to `tests/test_backend_start_transition_status.py` (a new class).

**Interfaces:**

```python
def start_async(self, profile=None, resume=False, archive_outdir: Optional[str] = None) -> Tuple[bool, str, Optional[int]]: ...
def stop_async(self) -> Tuple[bool, str, Optional[int]]: ...         # third element: the transition id, None when refused
def transition_outcome(self, transition_id: int) -> Optional[Dict[str, Any]]: ...   # {"kind","done","success","message"}
# consume_transition_result() keeps its once-per-process semantics for Dash's toast.
```

- `archive_outdir` archives the existing results inside the transition thread, before `start`. An `OSError` is a failed outcome with "Archive failed: {type}".
- R5: when `resume=True` and `can_resume()` is false, the outcome message ends with the sentence "No earlier work directory was found, so the run started fresh."
- Outcomes are kept for the last 50 transitions.
- The existing callers of the two-element return are updated: Dash's start/stop callbacks and their tests. This edit is named here; no alias.

- [ ] **Step 1: Write the failing tests:**
  - `test_each_transition_has_an_id_and_its_outcome`;
  - `test_the_api_reads_its_outcome_after_dash_consumed_it`;
  - `test_archive_runs_inside_the_start_transition` (a second start during the archive is refused and nothing is archived twice);
  - `test_a_failed_archive_is_a_failed_outcome_naming_the_type`;
  - `test_a_resume_without_a_work_dir_says_it_started_fresh` (R5);
  - `test_outcomes_are_kept_for_50_transitions`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_start_stop_async.py tests/test_start_stop_callbacks.py tests/test_backend_state_races.py tests/test_stopped_run_state.py tests/test_backend_manager_collision.py tests/test_result_subdirs_archive.py -o addopts=""`, then the code-size gate (`backend_manager.py` is large: check its file entry in the baseline and do not grow past it; move code into a sibling module if needed).
- [ ] **Step 5:** commit `feat(backend): transition outcomes by id; archive inside the start transition`.

---

### Task 4: The job manager and the job events

**Files:**
- Create `nanometa_live/api/jobs.py` and `tests/test_jobs.py`.
- Modify `api/hub.py` (`HUB_EVENT_TYPES`; a thread-safe `publish_job_event(type, job_id)` that publishes under the same lock as the tick, so events keep their order), `frontend/src/api/events.ts`, `app/assets/sse_client.js`, `api/server.py` (wiring) and `api/app.py` (`GET /jobs`, `GET /jobs/{id}`).

**Interfaces:**

```python
@dataclass(frozen=True)
class JobView:
    id: str; kind: str; state: str                 # queued | running | done | failed
    progress_text: Optional[str]; outcome_text: Optional[str]
    started_at: str; ended_at: Optional[str]
class JobManager:
    def __init__(self, hub, workers: int = 4, keep_s: float = 600.0, keep_max: int = 50) -> None: ...
    def submit(self, kind: str, fn: Callable[[Callable[[str], None]], str]) -> JobView: ...  # fn(report) -> outcome text
    def get(self, job_id: str) -> Optional[JobView]: ...
    def list(self) -> Tuple[JobView, ...]: ...
    def shutdown(self) -> None: ...                # in the server's lifespan
```

- A job that raises is `failed`, with the outcome "The {kind} could not be completed: {ExceptionType}.", logged once per message.
- Progress reports are throttled to one `job.progress` event per job per 250 ms.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_job_reports_progress_and_its_outcome`;
  - `test_job_events_reach_clients_in_order_with_hub_events`;
  - `test_progress_events_are_throttled`;
  - `test_a_failing_job_names_the_exception_type_only`;
  - `test_old_jobs_are_dropped_after_10_minutes_or_50_jobs`;
  - `test_shutdown_waits_for_no_job_longer_than_5_s`;
  - `test_event_type_lists_agree` (extended by its existing form in `tests/test_frontend_contract.py`; the edit is named here);
  - `test_the_quiet_tick_is_unchanged`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_state_hub.py tests/test_api_events.py tests/test_frontend_contract.py tests/test_server_composition.py -o addopts=""`, then `npm --prefix frontend run typecheck` and `test`, then the code-size gate.
- [ ] **Step 5:** commit `feat(api): a job manager; job.progress and job.done`.

---

### Task 5: The start plan

**Files:**
- Create `nanometa_live/viewmodels/run_control.py`, `tests/test_viewmodels_run_control.py` and `tests/fixtures/run_control_oracle/` (recorded first).
- Modify `app/components/collision_modal.py`, only to read its sentences from the view model (Dash's rendering moves in Task 7; here the sentences gain one definition).

**Interfaces:**

```python
@dataclass(frozen=True)
class RefusalView:
    title: str; message: str; code: str           # no_config | not_ready | readiness_other_config | visualization_only
                                                  # | in_progress | orphan | no_folder | resume_without_record | input_differs
                                                  # | not_running | not_understood
@dataclass(frozen=True)
class CollisionView:
    outdir: str; found: Tuple[str, ...]; has_metadata: bool
    input_match: Optional[bool]; watchlist_match: Optional[bool]
    settings_rows: Tuple[str, ...]                # "<label>: <prior> → <current>" as Dash, first 6, then "...and N more"
    sections: Tuple[Tuple[str, str, str], ...]    # (level, heading, sentence) in Dash's order
    resume_text: Optional[str]; archive_text: str; cancel_text: str
    can_continue: bool
@dataclass(frozen=True)
class StartPlan:
    kind: str                                     # refuse | collision | launch
    refusal: Optional[RefusalView]; collision: Optional[CollisionView]
    config: Optional[Mapping[str, Any]]           # the configuration to launch, results_output_directory derived
    outdir: Optional[str]; resume: bool; archive: bool
def plan_start(*, config, status, readiness, entries, decision: Optional[str] = None,
               decided_outdir: Optional[str] = None, backend) -> StartPlan: ...
def run_controls(*, config, status, readiness, entries) -> Dict[str, Any]: ...   # /run/status controls
```

- `plan_start` runs these checks in order, each with Dash's words:
  1. no configuration;
  2. `visualization_only` (R3);
  3. readiness, from the service snapshot passed in, with its fingerprint compared to the configuration's (R6);
  4. the folder (`resolve_run_outdir`);
  5. a transition in progress;
  6. an orphan pipeline (`read_orphan_run`);
  7. existing results: collision, or, with a decision, Continue only when a run record is on disk (R2). Readiness is checked again at the decision (R1). A decided folder that differs from the derived one, or a description that changed, gives a new collision.
- `entries` is the enabled watchlist, for the fingerprint.
- The function reads the filesystem through the backend's static helpers. It starts and archives nothing.

- [ ] **Step 1: Record the oracle, then write the failing tests.**
  - **Oracle first.** Record Dash's collision body texts (`render_collision_body`, as text) for each section combination. Also record the refusal toasts and the start toasts that `start_or_prompt_stop` and `handle_collision_choice` return, over fakes. Commit it on its own.
  - **Tests:**
    - `test_the_plan_states_what_dash_shows` (the oracle, except the corrections);
    - `test_each_refusal_is_its_own_code_and_sentence`;
    - `test_visualization_only_is_refused` (R3);
    - `test_readiness_for_another_configuration_does_not_open_the_gate` (R6, Review Focus 5);
    - `test_the_decision_asks_readiness_again` (R1);
    - `test_continue_needs_a_run_record_on_disk` (R2);
    - `test_continue_over_a_different_input_is_refused` (R10: the collision offers no Continue and a `continue` decision is refused);
    - `test_a_changed_folder_is_a_new_collision`;
    - `test_the_settings_rows_are_pythons` (the arrow is in the row text from Python);
    - `test_run_controls_say_why_start_is_not_available`;
    - `test_the_module_imports_no_web_framework`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_collision_modal.py tests/test_start_gate.py tests/test_readiness_service.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commits `test(run-control): Dash's start decisions recorded as an oracle` and `feat(viewmodels): the start plan; the gate reads the readiness service`.

---

### Task 6: The run-control routes

**Files:**
- Create `nanometa_live/api/run_control.py`, `nanometa_live/api/models/run_control.py` and `tests/test_api_run_control.py`.
- Modify `api/app.py` (wiring; `controls` on `/run/status`), `api/session.py` (R8: a launch writes the launched configuration), `scripts/dump_api_fixtures.py`, the schema, the types and the fixtures.

Each route:
1. reads one `hub.snapshot()`, `session.effective_config`, the readiness service's `latest()` and the watchlist entries;
2. calls `plan_start`;
3. on `launch`, sets `backend.config` and calls `start_async(resume=..., archive_outdir=...)` inside a job whose function waits for `transition_outcome(id)` and reports "Starting the pipeline..." / "Stopping the pipeline; this can take up to 30 seconds.".

`POST /run/stop` refuses with `not_running` when no run is active.

- [ ] **Step 1: Write the failing tests:**
  - one per status code and refusal code;
  - `test_two_starts_at_once_launch_one_run` (Review Focus 2: an API start and a Dash-path start on threads);
  - `test_a_decision_for_a_folder_that_changed_is_described_again` (Review Focus 3);
  - `test_archive_then_start_is_one_job`;
  - `test_continue_launches_with_resume`;
  - `test_a_malformed_body_is_a_refusal_never_422`;
  - `test_the_write_routes_answer_within_200_ms` (fake backend whose start blocks);
  - `test_a_launch_moves_the_session_to_the_run` (R8);
  - `test_status_controls_follow_the_state` (idle and ready, not ready, running, transition, visualization only);
  - `test_routes_add_nothing_to_the_tick`;
  - `test_an_unexpected_failure_is_a_refusal_naming_the_type`;
  - `test_every_write_route_takes_the_guard` (the app's routes enumerated: every non-GET route depends on `require_write`);
  - fixtures `run_control.*` (each answer, each refusal) and `jobs.*`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; regenerate the schema, types and fixtures.
- [ ] **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_api_session.py tests/test_state_hub.py tests/test_server_composition.py tests/test_write_guard.py -o addopts=""`, `npm --prefix frontend run check:api`, then the code-size gate.
- [ ] **Step 5:** commit `feat(api): start and stop routes; jobs; controls on the run status`.

---

### Task 7: Dash's run control decides through the start plan

**Files:**
- Create `tests/test_run_control_dual_rendering.py`.
- Modify `app/callbacks/start_stop.py`, `app/callbacks/progress.py` (R4), `app/components/collision_modal.py` (the body rendered from `CollisionView`; Dash keeps its components and colours) and `app/callbacks/status.py` (the button reads `run_controls` for its availability; ids, Outputs, Inputs and gates unchanged).

- [ ] **Step 1: Write the failing tests:**
  - `test_dash_states_what_the_api_states` (for each refusal and collision case, Dash's toast and body text equal the API's refusal and collision texts, over the oracle's fakes);
  - `test_the_corrections_reach_dash` (R1 to R7, R10);
  - `test_the_callbacks_decide_through_the_plan` (`plan_start` patched to record and the old inline checks gone);
  - `test_a_stop_made_elsewhere_is_announced_as_stopped` (R4: no per-tab flag; `stopped_run` present);
  - `test_dash_start_reads_the_readiness_service` (R6: the tab's `readiness-state` copy is no longer the gate's input).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Existing tests are unedited except patch targets of moved names and tests of removed code, each listed in the report. Remove the inline checks the plan replaces (no dead code).
- [ ] **Step 4:** run the full suite, the code-size and per-poll gates, and the smoke-test skill's check of the header Start and Stop on the synthetic data, with a stub that refuses, never a real launch: no callback exception, clean console.
- [ ] **Step 5:** commit `feat(run-control): Dash decides Start through the start plan; a Stop is announced as stopped`.

---

### Task 8: The React control, dialogs and notices

**Files:**
- Create `frontend/src/run/` (`RunControl.tsx`, `StopDialog.tsx`, `CollisionDialog.tsx`, `NoticeRegion.tsx`, `words.ts`, `run.css`, and tests).
- Modify `frontend/src/shell/AppShell.tsx`, `api/client.ts`, `keys.ts`, `queries.ts`, `events.ts` and `frontend/scripts/check-bundle-size.mjs` (only if the measured first load requires it).

- [ ] **Step 1: Write the failing tests:**
  - "the control shows Python's label and is disabled with Python's reason";
  - "Start posts and follows the job; its progress text is shown";
  - "a refusal is shown in the notice region with Python's title and sentence, assertively";
  - "a collision opens the dialog with Python's sections, rows and button texts" (sentinel);
  - "Continue is offered only when Python says it can be";
  - "a decision posts the folder the dialog showed";
  - "a second collision answer replaces the dialog's description";
  - "Stop asks for confirmation with Dash's words, then posts";
  - "job.done refetches the job and the run status; the outcome sentence is shown";
  - "a 403 shows the restart sentence and a Reload button";
  - "a button that sent a request is disabled until the answer";
  - "no run-state literal is compared in the components" (the existing fence covers it; add `frontend/src/run/` to its scope if it is not already in it).
  - Browser: the control loads in both schemes, passes axe with the dialogs open, and makes no external request.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the frontend gates, `tests/test_frontend_words_match_dash.py`, `tests/test_frontend_contract.py`, the e2e suite and the code-size gate.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): Start, Stop and the collision dialog in the shell`.

---

### Task 9: A fake workflow for the browser, and run control end to end

**Files:**
- Modify `tests/e2e/conftest.py`: a real `BackendManager` with a fake workflow manager that walks starting, running, then stopped or completed on command, writes a run record and creates result folders. Existing fixtures are unchanged.
- Create `tests/e2e/test_v2_run_control.py`.

- [ ] **Step 1: Write the failing tests:**
  - `test_start_from_v2_reaches_starting_within_1_5_s`;
  - `test_stop_from_v2_reaches_stopped_within_3_s_and_dash_says_stopped` (R4, a Dash tab open beside it);
  - `test_continue_at_a_populated_folder` (resume);
  - `test_archive_at_a_populated_folder` (the `_archive_<time>/` folder created once);
  - `test_start_is_refused_when_not_ready_with_pythons_sentence`;
  - `test_a_write_after_a_restart_offers_reload` (Review Focus 4: a second server process);
  - `test_a_cross_origin_page_cannot_stop_the_run` (a second origin on another port);
  - axe and no external requests with each dialog open, in both schemes.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the e2e suite twice and the frontend gates.
- [ ] **Step 5:** commit `test(e2e): run control from /v2 with a fake workflow`.

---

### Task 10: Documentation, the completed checklist, measurements

**Files:**
- Modify `docs/parity/run-control.md` (`state: complete`), `docs/api-reference.md` (write routes, the guard, jobs, events), `docs/developer-guide.md` (adding a write route: the guard, a job, a plan function), `frontend/README.md`, `CLAUDE.md` and `CHANGELOG.md`.
- Create `docs/audit/react-run-control-phase4a-2026-12-01.md`.
- Correct the two CLAUDE.md drifts the digest found: `announce_completion` is `auto_navigate_on_completion`, and `last-session.yaml` has five writers.

- [ ] **Step 1:** settle every open row, with tests. `tests/test_parity_checklists.py` passes with the page complete.
- [ ] **Step 2:** write the note in the sections of plan 3f's note:
  - every budget, with its bound, figure, method, date, load average, repetitions and source;
  - the corrections;
  - the defects found;
  - the rulings;
  - the open questions below;
  - the known limits: Dash's POST is open until Phase 6, last-writer-wins until 4b, and a restart needs a reload.
- [ ] **Step 3:** update CLAUDE.md, section "API and state hub", with the rules this plan established, each with its test, and the known limits. Update the test count.
- [ ] **Step 4:** run every gate: the full suite, code-size, per-poll, the fixtures check, the frontend gates, e2e, the wheel with `NANOMETA_REQUIRE_FRONTEND=1`, and the serial scripts. Record the results in the note.
- [ ] **Step 5:** commits `test(parity): the run-control checklist complete` and `docs: run control from /v2; the write guard and jobs`.

---

## Open questions for the project owner

These are recorded here and in the note. The plan answers none of them.

Questions 1 to 4 of the first draft were answered on 2026-12-01 by recommendation, adopted pending the project owner's confirmation: Continue over a different input is refused (ruling 7); Dash's POST takes a same-origin check, no token (ruling 1); API writes are loopback-only (ruling 1); Export is plan 4c. Open:

1. **Dash viewers on a network address.** A Dash page served to a `--host` address can still start and stop runs (only the new API is loopback-only). Should Dash's control callbacks refuse a non-loopback client as well, before Phase 6?
