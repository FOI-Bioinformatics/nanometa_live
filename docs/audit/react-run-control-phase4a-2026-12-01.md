# Run control from /v2 (Phase 4a): write guard, jobs and run control, checklist and measurements, 2026-12-01 to 2026-12-02

Verification of the work planned in
`docs/superpowers/plans/2026-12-01-react-migration-phase4a-run-control.md`
(Task 10), on the local branch `feat/react-migration-phase4a`, created from
`feat/react-migration-phase1` at `225caa1`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each task
with its own review; the execution ledger and the task reports and reviews
are kept with the plan workspace
(`.superpowers/sdd/2026-12-01-react-migration-phase4a-run-control/`,
outside the repository's tracked files). "Ledger" below refers to
`progress.md` there; "Task N report" to `task-N-report.md`. The work ran
from 2026-12-01 06:39 (`a9f59e4`) to 2026-12-02; it was interrupted on
2026-12-01 during Task 9, when the disk filled (ENOSPC), and resumed on
2026-12-02 after the owner freed space. The file name keeps the plan's
date.

This note states what was built and measured and what was not; it does not
declare any gate passed. Nothing here has been reviewed by the project
owner, and the whole-branch review of this plan follows this note.

## Outcome

A run can be started, stopped and continued from `/v2`. The shell header
carries one control (Start or Stop), the Stop confirmation, the dialog for a
results folder that already holds results (Continue, "Move existing & start
fresh", Cancel) and a notice region below the header that shows a start's or
stop's progress and outcome. Whether Start is available and why not, every
refusal with its title, sentence and level, every sentence of the dialog and
every job text are decided in Python, in `viewmodels/run_control.py`
(`plan_start`, `plan_stop`, `run_controls`), which Dash's Start, collision
decisions, Stop and button now call too. The API gained its first write
routes, `POST /run/start` and `POST /run/stop`, behind a per-launch token, an
origin check, a host allow-list and a loopback-peer check (`api/write_guard.py`,
decision record 0014), and jobs that follow the long part of a write
(`api/jobs.py`, `GET /jobs`, `GET /jobs/{job_id}`, events `job.progress` and
`job.done`). Dash's POST routes gained a same-origin check. Eleven
corrections of the current behaviour (R1 to R11) reached both interfaces
unless marked API only, and the plan found and fixed two defects of Dash's
toasts that predate it. The parity checklist `docs/parity/run-control.md`
holds 49 rows, none open, and its state is `complete`.

## What was built

| Commit | What |
|---|---|
| `a9f59e4`, `d56d202` | The checklist (Task 1) |
| `b9a8eec`, `7b02dc0` | The write guard; the Dash same-origin check; 405 on `/v2` for other methods (Task 2) |
| `3f228d1`, `6957d07` | Transition outcomes by id; the archive inside the start transition, after the lock and orphan checks; R5 (Task 3) |
| `5efe992`, `ce18e87` | The job manager and the job events (Task 4) |
| `9187a8b`, `21af7f1`, `9a80fb8` | The oracle of Dash's start decisions; the start plan; the gate reads the readiness service (Task 5) |
| `50c8e48`, `19c2881`, `6d309a9` | The run-control routes, jobs, `controls` on the run status; outcome sentences without exception text (Task 6) |
| `216accb`, `1ae3298`, `913ee97` | Dash decides through the start plan; R4; the button follows the service; the bounded fast cadence (Task 7) |
| `3d8bb53` | React: Start, Stop, the dialogs and the notice region; the hub publishes `readiness.changed` on a fingerprint change (Task 8) |
| `46de766`, `030d45f`, `947f472`, `ea5668a` | A job the server no longer keeps; one renderer per toast channel; the browser tests with a fake workflow; an error end announced once (Task 9) |
| `853278d` | The checklist complete, two tests (this task) |

New modules: `nanometa_live/api/write_guard.py`, `api/jobs.py`,
`api/run_control.py`, `api/subscription.py` (moved from `hub.py` for the
code-size gate), `api/models/run_control.py`, `api/models/jobs.py`,
`app/utils/same_origin.py`, `core/workflow/transition_outcomes.py`,
`viewmodels/run_control.py`, `frontend/src/run/` (`RunControl.tsx`,
`StopDialog.tsx`, `CollisionDialog.tsx`, `NoticeRegion.tsx`,
`RunControlProvider.tsx`, `context.ts`, `words.ts`), `tests/e2e/fake_workflow.py`,
and the tests named below. The API reference
(`docs/api-reference.md`, sections "The write guard", "Run control",
"Jobs"), the developer guide ("Adding a write route"), `frontend/README.md`,
`CHANGELOG.md` and `CLAUDE.md` describe them.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment, Python 3.13.0; Playwright with headless Chromium.
  The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script, or
  `uptime`. The machine was shared with an unrelated workload throughout:
  Tasks 2 to 9 measured at loads of 2.9 to 19, this task at 8.9 to 21.
  Figures are given with their source; none is a guarantee.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `POST /run/start`, `POST /run/stop` answer | within 200 ms (the work is in the job) | start median 2.2 ms (max 4.1), stop median 2.7 ms (max 3.3) | Task 6's scratch script (a backend whose start and stop block); in the suite `tests/test_api_run_control.py::test_the_write_routes_answer_within_200_ms` | 2026-12-01, 3.24 | 10 starts, 10 stops; every suite run | Task 6 report |
| Click Start to the header reading starting (e2e, fake workflow) | within 1.5 s | 84.1 and 51.2 ms (Task 9), 45.0 ms (Task 9 fix round); 52.6 and 42.7 ms (this task) | `tests/e2e/test_v2_run_control.py::test_start_from_v2_reaches_starting_within_1_5_s` (click event to the DOM mutation, in the page) | 2026-12-02; 7.45, 11.78, and 6.37 (the fix round's separate run of the two run-control e2e files, Task 9 report, "Gates (fix round)"); this task 5.28, 5.37 | one per run, 5 runs | Task 9 report, this task |
| Click Stop confirm to the header reading stopped (fake workflow that stops at once) | within 3 s | 30.7 and 61.2 ms (Task 9), 22.1 ms (fix round); 30.9 and 22.3 ms (this task) | `::test_stop_from_v2_reaches_stopped_within_3_s_and_dash_says_stopped` | 2026-12-02; 7.24, 11.72, and 6.37 (the same fix-round run, Task 9 report); this task 5.34, 5.58 | one per run, 5 runs | Task 9 report, this task |
| Per-poll gate (CI arguments) | unchanged | OK; wall times at n=24 (batch quiet, batch incremental, real-time quiet, real-time incremental) 48.1, 54.9, 68.5, 122.0 ms (informational) | `python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check` | 2026-12-02 18:14, 14.06 at the start, 12.90 at the end; Task 7: OK at 10.6 | one per run | Task 7 report, this task |
| Hub tick with no job running | unchanged | a quiet tick with a running job beside the hub makes one `check_data_freshness` call, no load, no event and no call into the job manager | `tests/test_jobs.py::test_the_quiet_tick_is_unchanged` (call counts) | not applicable | every suite run | Task 4 report |
| The shell's first load | unchanged unless growth requires it | initial JavaScript 188.1 kB gzip (185.3 kB at the base, +2.8 kB), CSS 40.5 kB (40.3, +0.2); budgets 250 and 60 kB unchanged | `npm --prefix frontend run size`, the base built in a temporary worktree | Task 8; this task | one build each | Task 8 report, this task |
| Apply to the Start button following the new readiness result (Dash) | recorded, no budget | 11.8 and 11.7 s (final rule), 12.1 s (fix round 1), 40.5 s (the reviewer's first rule alone), 40.8 s (no fast cadence) | live, full mode, port 8052, a configuration whose readiness fails (Start can never launch), the Apply simulated by writing the tab's `app-config` Store | 2026-12-01, 4 to 7.7 (15.6 for the 40.5 s run) | one or two per rule | Task 7 report |

The per-poll gate's `os.stat`, `os.scandir` and `glob.glob` counts are gated
and were unchanged against the base; the wall times are not gated. The plan
changed no loader code.

## Open questions for the project owner

Answered by the project owner on 2026-12-03; none is open.

The plan's questions 1 to 4 of its first draft were answered on 2026-12-01
by recommendation and adopted: Continue over a different input is refused
(ruling 7, R10); Dash's POST takes a same-origin check, no token (ruling 1,
R11); API writes are loopback-only (ruling 1); Export is plan 4c, and Phase
4's order is 4b Configuration, 4c Export, 4d Watchlist, 4e Preparation and
Deployment, 4f on-demand validation with Acknowledge and Dismiss. **The
owner confirmed the four answers and the order on 2026-12-03.** The two
further questions:

1. **Dash viewers on a network address.** A Dash page served to a `--host`
   address could still start and stop runs (only the new API is
   loopback-only). Answered through plan 4b's C14, which the owner confirmed
   and extended on 2026-12-03: every Dash action that changes something
   refuses a page from another machine ("Change refused", the API's
   `LOOPBACK_SENTENCE`), Start, Stop and the collision decisions among
   them. The extension added the Kraken2 database download, the bundle
   import, on-demand validation, Export Results and watchlist edits
   (`tests/test_dash_refuses_remote_changes.py`). Dash's POST routes keep
   the same-origin check; a page from the network still reads every page.
2. **Dash under a wildcard bind with machine names.** Under `--host
   0.0.0.0` (or `::`) Dash accepted any IP literal in `Host` but refused a
   host name such as `machine.local` (a DNS-rebinding defence; Task 2
   concern 1), and the page then drew its layout and updated nothing. The
   final fix wave (S-I1) accepts `socket.gethostname()`, its `.local` form
   and `socket.getfqdn()` under a wildcard bind. **Confirmed by the owner on
   2026-12-03**: those are names an attacker's DNS cannot make a browser
   send as the page's own `Host`, so the rebinding defence is unchanged.

## The checklist

`docs/parity/run-control.md` holds 49 rows: 30 ported, 14 ported with
correction and 5 not ported with their reasons (the control before the first
run status, RUN-02; a run's end shown in the header, not as a toast, RUN-31;
the Preparation tab's proxy Start, a page of plan 4e, RUN-33; no tab to
leave, RUN-34; the orphan pipeline stated at Start, not on opening, RUN-46).
`tests/test_parity_checklists.py` resolves every cited test and refuses an
`open` row under `state: complete`.

Rows settled in this task (open at Task 9's end: RUN-16, RUN-31, RUN-42,
RUN-43, RUN-45, RUN-46, RUN-47, verified with `grep "| open"`):

| Row | Status | Evidence |
|---|---|---|
| RUN-16 (the derived results folder) | ported | new `tests/test_api_run_control.py::test_without_an_override_the_folder_is_named_after_the_analysis`; shown failing when `_run_outdir` preferred `results_output_directory` (the outdir was the earlier folder) |
| RUN-31 (the completion toast) | not ported | React shows a run's end in the header; Dash's toast stays pinned by `tests/test_progress_callbacks.py` |
| RUN-42 (R8, API only) | ported with correction | `test_a_launch_moves_the_session_to_the_run`, `test_the_session_adopts_only_a_configuration_the_backend_took` |
| RUN-43 (R9, API only) | ported with correction | `tests/test_write_guard.py::test_other_methods_on_v2_are_405_with_the_csp` (five methods, four paths) |
| RUN-45 (R11, Dash) | ported with correction | `test_a_cross_origin_dash_post_is_refused`, `test_a_same_origin_dash_post_still_works`, `test_the_dash_app_registers_the_check`, `test_the_bind_host_reaches_the_dash_check_on_both_servers` |
| RUN-46 (the orphan warning on opening) | not ported | the orphan is the refusal `orphan` at Start (`test_each_start_refusal_is_its_own_code`, `test_an_orphan_pipeline_refuses_before_the_collision`) |
| RUN-47 (a lock held by a live pipeline) | ported | new `tests/test_api_run_control.py::test_a_folder_another_instance_holds_is_a_failed_job_with_the_lock_sentence` (a second `BackendManager` holds the lock; the job's outcome is the lock's sentence with the holder's record); shown failing when the lock sentence was added to `EXCEPTION_TEXT_PREFIXES` (the outcome became "...: see the log."); plus the orphan refusal and `tests/test_backend_manager_orphan_lock.py` |

The new RUN-47 test uses a real `BackendManager._acquire_lock` as the start
the rig calls (the rig replaces `start` so that no Nextflow setup runs);
`BackendManager.start` returns that function's answer unchanged, as the
backend code shows. The "Differences from the Dash tab" section was
completed with five entries (a job's notice colour from its state, the
orphan at Start, the outcome sentences that say "see the log", a Start from
a network address, the restart).

## Corrections

Each is a checklist row; Dash takes it unless marked API only.

| | Correction | Row | Pinned by |
|---|---|---|---|
| R1 | Archive and Continue ask the readiness gate again at the decision | RUN-35 | `tests/test_viewmodels_run_control.py::test_the_decision_asks_readiness_again` |
| R2 | Continue reads the run record from disk at the decision, not from the browser-held Store | RUN-36 | `::test_continue_needs_a_run_record_on_disk` |
| R3 | Visualization-only mode is refused by the plan, not only by the disabled button | RUN-37 | `::test_visualization_only_is_refused` |
| R4 | The completion toast follows the run's recorded stop reason; a Stop made elsewhere reads "was stopped before it finished" | RUN-38 | `tests/test_run_control_dual_rendering.py::test_a_stop_made_elsewhere_is_announced_as_stopped`; e2e `test_stop_from_v2_reaches_stopped_within_3_s_and_dash_says_stopped` |
| R5 | A Continue without a work directory states that the run started fresh | RUN-39 | `tests/test_backend_start_transition_status.py::TestTransitionOutcomesById::test_a_resume_without_a_work_dir_says_it_started_fresh` |
| R6 | The Start gate reads the readiness service and requires its result to describe the configuration launched | RUN-40 | `tests/test_viewmodels_run_control.py::test_readiness_for_another_configuration_does_not_open_the_gate`, `tests/test_run_control_dual_rendering.py::test_dash_start_reads_the_readiness_service` |
| R7 | Archive and start run in one backend transition | RUN-41 | `::TestTransitionOutcomesById::test_archive_runs_inside_the_start_transition`, `tests/test_api_run_control.py::test_two_starts_at_once_launch_one_run` |
| R8 (API only) | The session holds the launched configuration after an API launch | RUN-42 | `tests/test_api_run_control.py::test_a_launch_moves_the_session_to_the_run` |
| R9 (API only) | Other methods on `/v2` answer 405 with the CSP | RUN-43 | `tests/test_write_guard.py::test_other_methods_on_v2_are_405_with_the_csp` |
| R10 | Continue over a different input is refused and not offered | RUN-44 | `tests/test_viewmodels_run_control.py::test_continue_over_a_different_input_is_refused` |
| R11 (Dash) | Dash's POST routes refuse another origin or an unknown host | RUN-45 | `tests/test_write_guard.py::test_a_cross_origin_dash_post_is_refused` |

Deliberate changes besides the corrections, each recorded in its row: a
refused Stop in Dash shows the plan's "Nothing to stop" or "Please wait"
instead of "Error" with the backend's sentence (RUN-09); a start the
backend's guard refuses after the plan allowed it shows "Please wait"
(RUN-14); Dash's Start title states why Start is not available (RUN-06); the
archive failure names the exception type only and arrives as the terminal
"Start failed" toast (RUN-29); a press during a transition into a populated
folder answers "Please wait" instead of opening the dialog (the plan's check
order, Task 5 report concern 1).

## Defects in the existing code, found by the plan

- **A run's end lost one of its two Dash toasts** (RUN-49; Task 9).
  `display_toast` rendered both `toast-message` and `notification-trigger`,
  and dash-renderer keeps only the newest execution of a callback, so two
  writes that arrive within one request's round trip lose the first. A
  browser probe of 6 Stops before any change lost the R4 sentence once and
  the stop's outcome five times; with whole-list answers patched to appends
  it lost the outcome in 7 of 8; with one renderer per channel 8 of 8
  showed both. The coalescing of identical toasts kept "what was last
  shown" in a module variable, so a second tab lost the same toast for 5 s;
  it now reads the tab's own container.
- **A run that ended in error was announced twice or as finished** (Task 9
  review). The backend reports `pipeline_status: "error"` while `running`
  stays true for 1.3 to 4.7 s (three trials, polled every 50 ms), so a tab
  saw either both writers of `toast-message` on one poll (one dropped) or
  "Analysis error" and on the next poll "has finished. Results are up to
  date.". The error toast is now the only announcement of an error end.
- The Dash defects that the corrections R1 to R4, R10 and R11 describe
  (above).

## Defects introduced or found during the plan, and fixed

- **The write guard read `Host` and not the peer address** (Task 2
  review): a LAN client under a wildcard bind could forge `Host:
  127.0.0.1:8050`, receive the cookie from `/v2` and write. Writes and the
  cookie now need a loopback peer
  (`tests/test_write_guard.py::test_a_lan_peer_with_a_forged_loopback_host_is_refused`).
- **The cookie name was shared across ports** (Task 2 review): two
  instances on one machine overwrote each other's token. It is
  `nanometa_write_<port>` (`::test_two_instances_on_one_host_keep_their_own_cookies`).
- **The archive ran before the orphan and held-lock checks** (Task 3
  review): an Archive over a live run in the same folder would have split
  its results, and a failed start no longer named the archive path. The
  archive now waits for `_folder_in_use`, and a failed start after an
  archive names it (`TestTransitionOutcomesById::test_an_archive_waits_while_another_instance_holds_the_lock`,
  `::test_an_archive_waits_while_an_orphan_pipeline_writes_the_folder`,
  `::test_a_failed_start_after_an_archive_names_the_archive`).
- **A job whose function raised a `BaseException` stayed running for ever
  and killed its worker** (Task 4 review, ruling). It now ends failed and
  the worker is replaced (`tests/test_jobs.py::test_a_job_ends_on_any_exception_and_its_worker_keeps_working`,
  `::test_a_worker_that_dies_is_replaced`).
- **A decision could act on a folder or a description the dialog did not
  show** (Task 5 review): a decision for a different, now empty folder
  launched there, and a changed description in the same folder went
  undetected. `CollisionView.key` and `decided_key`; a decision never
  launches on a folder the dialog did not show
  (`tests/test_viewmodels_run_control.py::test_a_decision_for_another_folder_never_launches`,
  `::test_a_description_changed_in_the_same_folder_is_a_new_collision`).
  Readiness was checked before the transition and the running state; those
  come first now.
- **Exception text and paths reached job outcomes** (Task 6 review, fix
  rounds 1 and 2): backend sentences such as "Setup error: <exception>"
  passed into `GET /jobs/{id}`, readable from a network page; the first fix
  replaced only the first line of a multi-line text (a YAML parse error).
  `outcome_sentence` keeps the prefix, "see the log", and only a trailing
  archive note (`tests/test_api_run_control.py::test_a_job_outcome_never_shows_exception_text`,
  `::test_a_stop_outcome_never_shows_exception_text`).
- **The session adopted a launch the backend had refused** (Task 6 review,
  minor 1): `_adopt_if_taken` adopts only when the transition took the
  configuration (`::test_the_session_adopts_only_a_configuration_the_backend_took`).
- **Dash's Start could stay disabled after an Apply** (Task 7 review): the
  button re-fired on the tab's readiness copy, which is not rewritten for an
  equal-content result. It takes the service's probe stamp
  (`tests/test_run_control_dual_rendering.py::test_after_an_apply_the_button_follows_the_service`).
- **The fast-poll regression** (Task 7 fix round 1, found by its re-review):
  the active cadence while readiness was pending kept two tabs with
  different configurations at 10 s for ever, and the service probing every
  5 to 10 s. The rule now requires the tab's own configuration to be the
  service's input (or never submitted) and stops 120 s after that
  configuration's first submit
  (`::test_two_tabs_with_different_configurations_poll_at_the_idle_cadence`,
  `::test_a_hung_check_stops_the_fast_cadence`,
  `::test_tabs_replacing_each_other_are_fast_for_a_bounded_time`).
- **The hub sent no `readiness.changed` for an equal-content result of
  another configuration** (Task 7 note), so React's controls could keep
  "being checked". The hub compares the fingerprint too (Task 8;
  `tests/test_state_hub.py::TestReadinessIsReadNotComputed::test_a_result_for_another_configuration_publishes_readiness_changed`).
- **A job the server no longer kept left its last text under "Not
  current"** (Task 8 minor 1, fixed in Task 9): the page shows the server's
  sentence (`frontend/src/run/RunControl.test.tsx` > "a job the server no
  longer keeps shows the server's sentence, not its last text").
- **The e2e refused start passed on the `unexpected` refusal** of a mock
  without `transition_in_progress` (Task 8 minor 2, fixed in Task 9): the
  mock has the method and the test asserts a real refusal code.
- **Seven existing tests pass a stand-in app without `.server` to
  `_run_server`** (`tests/test_network_posture.py`,
  `tests/test_app_entry_config.py`), and the first version of the bind-host
  wiring raised `AttributeError` there (Task 2, first full suite). It now
  sets the bind host only when the app has a Flask server; the tests are
  unedited.

Process notes (ledger): in Task 7 two race tests were written after the
code; the second was shown red under a deliberate break, and the review
accepted it. In Task 7's fix round 2, two tests were added after the first
implementation and each shown failing by a deliberate break. Task 9 was
interrupted by a full disk during its first browser run.

## Rulings on the spec

The plan's rulings 1 to 8 (`global-constraints.md`): the token is an
HttpOnly cookie set with `/v2`, writes need it, an `Origin` naming the page
and an allowed `Host`, loopback-only, and Dash takes a same-origin check;
`POST /run/start` launches the session's configuration; a collision is a
two-step exchange re-decided at every step; the Start gate reads the
readiness service for Dash and the API; jobs report through events and the
page reads the job; run control is in the shell header, with Mantine modals
and an `aria-live` notice region; Continue over a different input is
refused; Dash keeps its controls, ids and toasts, and only the decisions
move.

Rulings made during the execution (ledger, each with its cost if wrong):

1. Task 4: a `BaseException` from a job's function enters fix round 1 (a
   stuck running job is never pruned and never announced).
2. Task 5: `RefusalView.level` (`danger`, `warning`, `info`, Dash's
   per-case colours) enters fix round 1, so the browser maps no colour from
   a code.
3. Task 6: the API keeps the prefix of the known backend error families and
   replaces the exception text with "see the log"; Dash keeps the full text
   (its toast is local). Cost: an operator on `/v2` reads the log for the
   detail. "Configuration file not found: <path>" stays (actionable, the
   operator's own path).
4. Task 6: minors 1 to 3 (adopt a launch only when the backend took the
   configuration; exceptions after acceptance still answer 202; `_entries`
   logs once per message) enter the same fix round.
5. Task 7: minors enter the same round, including a Python-decided notice
   on a collision answered to a decision whose description changed
   (`COLLISION_CHANGED`), for Dash and the API.
6. Task 8: minors 1 (a job no longer kept) and 2 (the e2e refusal) are
   carried into Task 9.
7. Task 9: minors 2 (stale "single renderer" comments) and 3 (two e2e
   expected words typed as literals) enter the same round.

## Deferred findings

From the ledger's `minor (deferred)` lines, none fixed in this plan:

- Methods outside the five (TRACE, PROPFIND) on `/v2` fall through to Dash
  without the CSP; two refusal sentences of the guard are near duplicates
  (Task 2).
- `cookie_header` has an 89-character line (Task 2).
- The R5 sentence can follow " Note: <warnings>"; a non-`OSError` archive
  exception reaches the generic handler with its text (the API applies the
  type-only rule to outcomes; Dash shows it) (Task 3).
- `_folder_in_use` should catch `FileNotFoundError` when the lock is
  released between the existence check and the open; the flock probe could
  be skipped when this process holds the same lock (Task 3).
- An immediate progress publish does not cancel a pending trailing timer
  (two `job.progress` within 250 ms are possible); `jobs.shutdown()` is not
  guarded before `hub.stop()` in the lifespan (Task 4).
- A worker dying outside a job's function leaves its dequeued job queued or
  running; it should be marked failed with `job.done` (Task 4).
- The `name/` chips of `found` are formatted by each client; Stop stays
  available during a stop in progress, which `plan_stop` refuses (Task 5).
- `interval_offline.py` "never submitted" branch is unbounded when the
  tab's live watchlist fingerprint differs from its Store's (Task 7).
- React: the job notice's tone follows `job.state` (no level on JobView);
  no polite line on a 202 whose job is null; Start shown disabled during a
  start where Dash shows a spinning Stop (Task 8; the first and last are in
  the checklist's Differences). The notice region's maximum height was
  added in the final fix wave (F-M4).
- The archive-once check in the browser test waits with `sleep(1.0)`; the
  per-tab coalescing cannot see an identical toast still in flight (Task 9).
- The readiness view and the run controls may disagree for one hub tick
  after a readiness result changes; they agree on the next tick (final
  review S-M6, left).
- A completed run with a `completion_note` still reads "has finished.
  Results are up to date." (Task 9; predates the plan).

## Known limits

- **Dash's POST is open to its own origin until Phase 6.** A Dash page
  served to a network address can start and stop runs; the API's writes
  are loopback-only (open question 1).
- **Last writer wins until 4b.** `POST /run/start` launches the session's
  configuration, the last one a Dash tab sent; two tabs with different
  configurations overwrite each other, and their readiness inputs
  alternate (each alternation publishes `readiness.changed`; not
  measured). The start response names the folder it writes to.
- **A restart needs a reload.** An open `/v2` page's writes are refused
  with the restart sentence, the page offers Reload, and the earlier
  process's jobs are gone.
- The decision reads the hub's held status (Dash: the tab's copy), up to
  one tick or poll old; a press just after a start elsewhere passes the
  plan and ends as a failed job "Backend is already running", without
  replacing the running configuration (Task 6 concern 2, Task 7 concern 1).
- The held-lock refusal reaches `GET /jobs/{id}` with the lock file's
  path, and the orphan refusal with the results folder and the Nextflow
  PID; a network page can read both. The lock's record (user, host name,
  PIDs) is cut since the final fix wave (S-M5).
- A probe and the start's own lock are two steps: another instance that
  takes the lock between them makes the start refuse after the archive; the
  message then names the archive (Task 3 concern 1).
- `update_control_button` calls `run_controls` on every status change in
  every tab (a watchlist read and an md5 over the entries); not timed
  (Task 7 concern 3). `/run/status` reads the watchlist entries per request
  (Task 6 concern 5).
- A request's notice persists until the next action, "Close notice", a
  change of the run controls or a resync (final fix wave, F-I2); Dash's
  toasts close by themselves (Task 8 concern 4).
- **Dash under a wildcard bind** accepts the machine's own names and any IP
  address (final fix wave S-I1, confirmed by the owner on 2026-12-03); a
  page opened by another name, or through a reverse
  proxy that rewrites `Host` or `Origin`, is refused, and only the server
  log says why.
- Nothing was measured with Nextflow running, in a live run, on a field
  laptop, on Linux, or in Firefox or Safari; the browser tests use
  `tests/e2e/fake_workflow.py` in place of Nextflow and a real
  `BackendManager`.

## Gates

Run in this task, 2026-12-02 18:12 to 18:29, this machine, serially except
where stated. `/tmp/nanometa_test_datasets` had been emptied by another
process (16 files, kraken2 folders without reports) and was regenerated
with `scripts/generate_test_datasets.py` before the first run. The first
full suite ran on `853278d` (the checklist complete, before any
documentation change); the gates after it ran during the documentation
changes, which touched no code; the full suite ran again after every
documentation change but CLAUDE.md's test-count line and this section.
The machine was shared with an unrelated workload: the 1-minute load
average was 5.3 to 21.

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-4a10full` | 8167 passed, 233 skipped, 5 xfailed in 87.54 s (18:12; load 10.20 at the start, 20.96 at the end) |
| `scripts/check_code_size.py` | OK, no new code-size violations (169 baselined) (load 15.78) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference (the unreadable-report fixture logs its expected warning) |
| `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` | 29 passed in 5.55 s (load 15.08) |
| Per-poll cost gate, CI arguments | "Per-poll cost gate: OK" (18:14:55 to 18:15:07; load 14.06 to 12.90); wall times in "Budgets" |
| `python -m scripts.perf.validation_coverage_time --check`, serially | memo hit 1.80 ms median of 20 (budget 10 ms), first request 285 ms (5 Mbp) and 325 ms (200 contigs), 77,445 bytes, load 12.15; again 2.15 ms, load 10.06, exit 0 |
| `python -m scripts.perf.validation_request_time --check`, serially | memo hit 1.68 ms (budget 10 ms), first build 1,882 ms, 2,176,139 bytes, load 11.50; again 1.67 ms, load 9.65, exit 0 |
| `python -m scripts.perf.taxonomy_request_time --check`, serially | memo hit 2.73 ms (budget 5 ms), load 10.98; again 3.10 ms, load 9.52, exit 0 |
| `python -m scripts.perf.qc_request_time --check`, serially | 2.41 ms (budget 5 ms), load 10.98; again 2.57 ms, load 9.72, exit 0 |
| `npm --prefix frontend run typecheck`, `lint`, `check:api` | exit 0 each, no warning; `src/api/schema.d.ts matches docs/api/openapi-v1.json` (18:16, load 9.3) |
| `npm --prefix frontend run test` | 86 files, 738 passed in 59.90 s (18:16; load 8.88 at the start, 13.86 at the end) |
| `npm --prefix frontend run build`, `size` | built; initial JavaScript 188.1 kB gzip (budget 250), CSS 40.5 kB (budget 60); Quality Control route 10.7 kB (20); Validation route 15.9 kB (20); Taxonomy route 408.5 kB (425) (18:17, load 13.3) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-4a10e2e -s`, serially | 111 passed in 475.99 s (18:17:30 to 18:25:28; load 12.50 at the start, 5.31 at the end); basetemp 1.0 GB, deleted |
| The two run-control timing tests alone (`-k "within_1_5_s or within_3_s"`), twice | start to starting 52.6 and 42.7 ms (budget 1,500 ms), stop to stopped 30.9 and 22.3 ms (budget 3,000 ms), load 5.28 to 5.58; 2 passed each |
| `python -m build -o /tmp/nm-pytest-4a10wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`; wheel 2,977,116 bytes, sdist 4,048,583; at the end of plan 3f 2,937,358 and 3,965,270); 18 passed (18:26, load 5.32 to 5.35) |
| After the documentation changes | full suite again (`--basetemp=/tmp/nm-pytest-4a10full2`): 8167 passed, 233 skipped, 5 xfailed in 83.46 s (18:26:53; load 5.40 at the start, 10.95 at the end); the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 106 passed (18:28) |

No budget was missed, so no run was repeated for that reason; the serial
scripts and the timing tests were run twice to record their spread. The
browser timings of this task were not taken from the full browser run
(its `-s` output was cut by the tail filter) but from the two separate runs
above. Every basetemp and the wheel directory were deleted; the disk had
about 7 GB free throughout.

## What 4a delivered toward Phase 4's exit, and what comes next

Phase 4's exit is "a run can be configured, started, stopped, continued and
exported from `/v2` alone". Plan 4a delivers "started, stopped, continued":
from `/v2` an operator can start the configured run, answer the dialog for a
populated folder with Continue or "Move existing & start fresh", stop a run,
and read each outcome, with every decision made by the same function as in
Dash and every write behind the guard. It also delivers the two mechanisms
the remaining plans build on: the write guard (every later write route takes
it) and jobs (every later long action reports through them).

Not yet from `/v2` alone: configuring the run (the configuration still comes
from a Dash tab; last writer wins), and exporting it. The order the owner
confirmed on 2026-12-03: 4b, the Configuration page and the
configuration service as the authority (Apply, Reset, load and save on the
server; the last-writer-wins session ends); 4c, Export (Export Results and
Export Plots), which meets Phase 4's exit; 4d, the Watchlist page; 4e,
Preparation (readiness "Check Everything", database scan, mappings,
genomes) and Deployment (bundles), which also takes the Preparation tab's
proxy Start (RUN-33); 4f, on-demand validation, Acknowledge and Dismiss.

## Final fix wave (2026-12-02)

Two whole-branch reviews (a server seat and a frontend seat) found three
Important findings and nine minors; the controller chose the fixes
(`.superpowers/sdd/2026-12-01-react-migration-phase4a-run-control/final-findings.md`).
Each fix has a test shown failing first, on the code before the fix or
under a deliberate break; the evidence is in the fix report
(`final-fix-report.md` beside the findings).

| Finding | Change | Test (shown failing first) | Commit |
|---|---|---|---|
| S-I1 (Important) Dash refused every POST from a page opened by the machine's name under `--host 0.0.0.0`; the layout appeared and nothing updated | Under a wildcard bind the machine's own names (`gethostname`, its `.local` form, `getfqdn`; `same_origin.machine_names`) are accepted; any other name is refused as before. The first refusal per `Host` is logged with its reason and the accepted names; the exposure warning says a reverse proxy must pass `Host` and `Origin` unchanged. Confirmed by the owner on 2026-12-03 (open question 2) | `tests/test_write_guard.py::test_the_machines_own_names_reach_dash_under_a_wildcard_bind`, `::test_other_names_stay_refused`, `::test_an_api_write_by_the_machines_name_reads_the_loopback_sentence`, `::test_a_refused_dash_post_is_logged_once_per_host_with_the_reason`; `tests/test_network_posture.py::test_the_reverse_proxy_advice_says_host_and_origin_must_pass_through` | 97872cc |
| S-M1 The crash toast (`"type": "error"`) was drawn as info | `_append_toast` draws `error` as `danger` | `tests/test_indicators_callbacks.py::test_an_error_toast_is_drawn_as_danger` | 592af25 |
| S-M2 A transition that raised a `BaseException` refused every later start and stop | `_run` catches `BaseException` and ends the transition in a `finally` | `tests/test_backend_start_transition_status.py::test_a_transition_that_raises_a_base_exception_ends_and_frees_the_backend` (`SystemExit`, `KeyboardInterrupt`) | 76e20f9 |
| S-M3 A start from `/v2` with no Dash tab open was toasted hours later in a Dash tab opened then | `consume_transition_result` announces only an outcome that ended within `ANNOUNCE_WINDOW_S` (120 s, two idle polls); `transition_outcome(id)` still reads it | `::test_dashs_toast_announces_only_an_outcome_that_ended_recently` | 525fa8e |
| S-M4 The disabled Stop during a start read "Stop the running analysis pipeline" | The title is the in-progress sentence while starting | `tests/test_run_control_dual_rendering.py::test_while_a_start_is_in_flight_the_title_says_so` | 727f30a |
| S-M5 The held-lock refusal reached `GET /jobs/{id}` with the lock's record (user, host name, PIDs) | `outcome_sentence` ends the API's outcome before `\nLock info:` and keeps a trailing archive note; Dash's toast and the log keep the record | RUN-47 test edited (named by the finding): `tests/test_api_run_control.py::test_a_folder_another_instance_holds_is_a_failed_job_with_the_lock_sentence`; new `::test_a_held_lock_outcome_ends_before_the_lock_record` (under a deliberate break) | 14ead9e |
| F-I1 (Important) A job whose events arrived before its 202 was handled showed nothing | The followed job's record is read again after the 202 | `frontend/src/run/RunControl.test.tsx` "F-I1: a job that ends before the start answer arrives still shows its outcome" | 04a42de |
| F-I2 (Important) Refusal, denial, failed and cancelled notices outlived their state | A request's notice is removed when `/run/status` `controls` differ from those it was shown under, or after a resync (`useResyncCount`: hello, resync, events after a gap) | "F-I2: a refusal is removed when the run controls change from those it was shown under", "F-I2: hello and resync remove a request notice" | 04a42de |
| F-M1 Reload was offered under every 403 | The guard's 403 is `{detail, code, reload}` (`WriteRefusalView`, in the schema); React offers Reload only when `reload` is not false | `tests/test_write_guard.py::test_a_refusal_names_its_cause_and_whether_a_reload_can_help`, `::test_the_refusal_body_is_in_the_schema`; "F-M1: Reload is offered only where the server says a reload can help" | 793c355, 04a42de |
| F-M2 The "described again" notice was not announced | `role="alert"` | "F-M2: a collision described again is announced" | 04a42de |
| F-M3 A write had no timeout | A page timer aborts a write after 30 s; the failed notice follows. `AbortSignal.timeout` was tried first and is not driven by the test's fake clock, so the page's own `setTimeout` is used | "F-M3: a write unanswered for 30 s ends in the failed notice" | 04a42de |
| F-M4 The notice region had no maximum height | `max-height: 30vh; overflow: auto` | "F-M4: the notice region scrolls beyond 30% of the viewport height" | 04a42de |
| F-M5 The Stop dialog stayed open after the run ended | It closes when `controls.stop.available` turns false (unless this page's stop is in flight) | "F-M5: the Stop confirmation closes when the server no longer offers Stop" | 04a42de |
| F-M6 (DOC) Writes under `npm run dev` answer 403 | `frontend/README.md`, "Commands" | not applicable | docs commit |
| D-1 (DOC) RUN-47 named the wrong function | The RUN-47 row says the test drives the real `_acquire_lock` in place of `start` | parity fence | docs commit |
| D-2 (DOC) The Task 9 fix-round timing rows' load had no source | Labelled as the fix round's separate run of the two run-control e2e files (Task 9 report) | not applicable | docs commit |

Left, as ruled: S-M6 (the readiness view and the run controls may disagree
for one hub tick) and the ledger's deferred minors the server seat triaged
as "leave" (in "Deferred findings").

Gates after the fixes, 2026-12-02, this machine (11 CPUs), shared with an
unrelated workload:

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-4afw` | 8189 passed, 233 skipped, 5 xfailed in 87.34 s (18:54:32; load 4.39 at the start, 18.63 at the end) |
| `scripts/check_code_size.py` | OK, no new code-size violations (169 baselined) (load 14.86) |
| `scripts/dump_api_fixtures.py --check` | exit 0 (the unreadable-report fixture logs its expected warning) |
| `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` | 29 passed in 5.53 s (load 13.04) |
| Per-poll cost gate, CI arguments | "Per-poll cost gate: OK" (18:56:35 to 18:56:46; load 12.24 to 11.19) |
| `npm --prefix frontend run typecheck`, `lint`, `check:api` | exit 0 each, no warning; `src/api/schema.d.ts matches docs/api/openapi-v1.json` (load 10.94) |
| `npm --prefix frontend run test` | 86 files, 746 passed in 52.00 s (18:56:57 to 18:57:50; load 10.62 to 14.83) |
| `npm --prefix frontend run build`, `size` | built; initial JavaScript 188.5 kB gzip (188.1 at Task 10, +0.4; budget 250 unchanged), CSS 40.5 kB (60); Quality Control route 10.7 kB (20), Validation 15.9 kB (20), Taxonomy 408.5 kB (425) (load 14.04) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-4afwe2e -s`, once, after the build | 111 passed in 478.84 s (18:58:04 to 19:06:05; load 12.51 at the start, 6.03 at the end); start to starting 41.1 ms (load 6.52), stop to stopped 24.2 ms (load 6.8); basetemp 1.0 GB, deleted |
| Parity, decision-record, words, frontend-contract and compatibility-matrix fences, after the documentation changes | 106 passed (19:06; load 5.99) |

No gate failed.

### After the merge

The scoped re-review of the fix wave found that `machine_names()` caught
only `OSError`: `socket.getfqdn()` (through `gethostbyaddr`) raises
`UnicodeError` for a host name with a label longer than 63 characters or an
empty label, so under a wildcard bind such a machine failed at start-up in
`set_bind_host`. Fixed on 2026-12-02 after the merge: both calls catch
`(OSError, UnicodeError)` and leave that name out
(`tests/test_write_guard.py::test_a_name_the_resolver_cannot_encode_is_left_out`,
seen failing with the uncaught `UnicodeError` first; full suite 8191
passed). Still recorded as known limits: the resolver call has no start-up
timeout of its own, and `ANNOUNCE_WINDOW_S` is a fixed 120 s, so an idle
interval of about 110 s or more can drop a Dash start-failure toast.

## Checks of this note

The commit hashes were checked against `git log --oneline 225caa1..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which resolves them); the rulings and
deferred findings were read from the ledger's `Ruling:` (7) and
`minor (deferred` (12) lines. The numbers were copied from the task reports
named beside them, except those labelled "this task", which come from the
runs in "Gates".
