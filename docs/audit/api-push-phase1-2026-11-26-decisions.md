# API and push stream (Phase 1): decisions and deferred findings, 2026-11-26

Companion to `api-push-phase1-2026-11-26.md`. The plan
`docs/superpowers/plans/2026-11-26-react-migration-phase1-api-and-push.md` was
executed task by task, each task with its own review. Where the plan, the
code and a reviewer disagreed, the executor decided and went on. This file
lists every such decision with what it costs if it is wrong, and every
finding a reviewer graded as minor and that was not acted on. The lines are
taken from the execution ledger as written, in order. Nothing here has been
reviewed by the project owner.

A label such as "Task 5" refers to the plan's task; "Final" refers to the
whole-branch review and its fix wave. A few deferred findings were closed
later by the fix wave; they are kept and marked.

## Decisions (28)

- Setup: Ruling: no worktree; branch feat/api-and-push in the existing checkout — the worktree tool is reserved for an explicit request and Phase 0 ran the same way — cost if wrong: the checkout sits on the feature branch while Phase 1 runs.
- Setup: Ruling: implementers use the nanometa-spike environment by path and install nothing; Task 4's "install into nanometa and nf-core" is deferred to Task 11 — avoids subagents changing the user's working environments — cost if wrong: runs in the nanometa/nf-core environments wait until Task 11.
- Pre-flight, tasks 2 -> 3,5 | gather_verdict, VerdictResult, resolve_samples | consistent. Task 3 adds a module function named overall_status_starting, the same name as gather_verdict's keyword. Ruling: keep both names as planned; server_verdict passes the function's result by keyword — cost if wrong: mild confusion only. |
- Pre-flight, tasks 4 -> 5,6,8 | ActiveSession, create_api(backend_manager, session, hub=None) | Task 6 makes hub required (stated in the plan). Task 8 builds the API "with a lifespan" but create_api has no such parameter. Ruling: Task 8 adds a keyword-only lifespan=None to create_api — the smallest change that satisfies Task 8 — cost if wrong: one signature line reviewed in Task 8. |
- Pre-flight, tasks 5 self | test_new_file_advances_the_epoch sets one report's mtime to now-30 s | Defect: on freshly generated datasets (mtime now-5 s) that makes the file OLDER than the directory maximum, so the fingerprint does not move. Ruling: the test first backdates every file in its copy by 120 s, then sets the one report to now-30 s — keeps the assertion and makes it independent of dataset age — cost if wrong: none. |
- Task 2: Ruling: keep the Opus 5.5 trailer on 6d47e06 — it names the model that wrote the commit, which is what an attribution line is for — cost if wrong: one commit to amend before any push.
- Task 5: dispatched. Carried rulings: (1) backdate all fixture files by 120 s before the epoch test; (2) Ruling: if the verdict computation raises, the hub holds a RESULTS_UNREADABLE view built from results_unreadable_descriptor — a verdict must never be absent and the existing rule is that a loader exception is RESULTS UNREADABLE — cost if wrong: a configuration error is shown as unreadable results rather than as a configuration error; (3) no module-level caches.
- Task 5: Ruling: Task 5 changes no verdict behaviour; the lost-directory test uses an idle run, and a second test pins today's SCREENING for the running case, labelled as present behaviour — the plan's constraint is that operators see no change and that Dash and the API agree; a change to verdict precedence deserves its own decision by the project owner — cost if wrong: a run whose results folder vanishes keeps reading SCREENING until someone fixes the precedence. REPORT TO USER as a finding.
- Task 5: Ruling: samples.changed is also published on a results-directory switch; directory existence and dir_seen join the verdict recompute key — both needed for the directory-switch requirement (Review Focus 1) — cost if wrong: one extra event per switch.
- Task 5: Ruling: StateHub.make_event(type, data) stamps the next id without publishing, for Task 7's hello and heartbeat — Event requires an id and Task 7's brief omitted it — cost if wrong: gaps in ids seen by other subscribers (ids stay increasing). CARRIED to Task 7.
- Task 5: Cannot-verify 1 (one global freshness fingerprint shared by the hub and Dash): resolved by controller as a known limit, not a gap in Task 5. Ruling: when the hub and a Dash tab resolve DIFFERENT results directories (a run is active and a tab has opened other results), each check_data_freshness call bumps the loader epoch by design, so the epoch shortcut is lost and polls cost more; results stay correct. Changing loader_utils' epoch rule is out of scope for Phase 1 — cost if wrong: slower polls in that mixed-directory case. CARRIED to Task 9 (confirm same directory in normal use) and Task 11 (measure). REPORT TO USER.
- Task 8: Ruling: those two test files are named edits — patch nanometa_live.api.server.serve in their fixtures, assert on the serve mock where they asserted fake_app.run, and add one test that pins the old path under NANOMETA_SERVER=werkzeug; no blanket werkzeug setting — keeps the tests' intent on the default path — cost if wrong: two test files changed beyond the plan's list.
- Task 8: Ruling: the server choice moves to nanometa_live/api/server_choice.py (no heavy imports) and _run_server imports the new stack only on the new path, with a test — the fallback must work when fastapi/uvicorn/a2wsgi cannot be imported, which is the case it exists for — cost if wrong: one extra small module.
- Task 8: Ruling: on ImportError of the new stack the default start falls back to the old server with one warning that names the missing module and the remedy — an operator's analysis must start; a field machine updated without its environment must not be left with a stack trace — cost if wrong: a degraded mode that an operator may not notice beyond the warning.
- Task 8b: DONE (61fa5d1, merge commit with parents 3eb218a and fbe2d88): 5358 passed, 126 skipped. Ruling: no separate reviewer for this step — the only hand edit is the renamed hub test and its expected state, which the controller read line by line in `git diff 3eb218a 61fa5d1 -- tests/test_state_hub.py`; the final whole-branch review covers the merge — cost if wrong: a merge-level problem is found one review later.
- Ruling: F1 is fixed on this branch before the final review, in BackendManager.get_status (the backend reports a start in flight) rather than in the Dash callback — record 0012 puts run state on the server, get_status has three consumers (status.py poll, api/session.py, api/hub.py), and a callback-only guard would leave /api/v1/run/status saying STANDBY while the header says RUNNING — cost if wrong: a consumer that treats running=True during a launch as "Nextflow is up" misbehaves for the launch seconds; the implementer checks all three.
- Ruling: the overlay also resets the keys that describe how the previous run ended, mirroring what start() resets — the brief said "every other key keeps its real value", but the truthfulness rules outrank that sentence — cost if wrong: an error or stop record is hidden for the launch seconds (it returns if the launch fails, since self.status is untouched).
- Ruling: the 16- and 64-worker runs were not made — the plan asks for them only when p95 exceeds the old server's by more than 20%, and the only comparison available (page loads, no run) gave 11% — cost if wrong: under a real run the tail may differ and the worker count stays unexamined; listed under "Not shown".
- Ruling: Step 6's push and CI confirmation is not done — the user's instruction is to work locally only — cost: no run on Python 3.11/3.12 or on Linux exists for this branch.
- Final: Ruling: the fix wave takes I1, I2, I3, I4, I6, the F3 hub wake, and the two before-merge triage items (a fence for the gather_verdict-only rule; a test that derive_results_dir feeds the session) — these are small, testable without a pipeline, and two of them are reproduced disagreements between the API and the banner — cost if wrong: a larger fix diff to re-review.
- Final: Ruling: I5 (shutdown wait and traceback with a tab open) is NOT in the fix wave — it replaces uvicorn.run with an explicit server and touches the signal path that stops the pipeline, which needs live Ctrl-C checks during a run that the laptop on battery cannot give tonight — cost: an operator pressing Ctrl-C with a tab open waits about 5 s longer than in 0.20 and sees a traceback; listed as a release gate for 0.21.0.
- Final: Ruling: I7 (scale measurement at 24 and 96 barcodes) is NOT in the fix wave — it is a measurement, then a design choice among three options — cost: at the top of the scale envelope per-poll cost may rise several-fold during a run; release gate for 0.21.0.
- Final: Ruling: F2 and F4 stay out of this branch (they predate it); recommended as one fix on dev before 0.21.0, as the reviewer proposes (a run-state Store written only on change).
- Final: Ruling: gather_verdict is accepted in the code-size baseline by replacing the key of update_verdict_banner (whose body it is, moved) by hand — it is moved code, not new code, and splitting the safety-critical verdict gathering tonight risks more than it buys — cost if wrong: a 256-line function stays until a later task splits it.
- Final: Ruling: select_verdict (82 lines, over the cap through my own fix on dev, fbe2d88) is brought to 80 or fewer on this branch without behaviour change — cost: dev alone still fails the code-size gate until this branch is merged into it.
- Final: Ruling: the intermittent test test_quiet_tick_publishes_nothing_and_parses_nothing is diagnosed and its cause fixed in this wave (if the hub parses on a quiet tick under some timing, that is a product defect to report, not a test to relax) — cost: more work in the fix wave.
- Final: Ruling: the hub logs a repeated load error once (and the recovery once) instead of every tick — cost: none expected.
- Ruling: the plan workspace is kept, not deleted — Task 11's drive-dependent steps are still owed and the ledger is their recovery map — cost: a git-ignored folder stays in the checkout.

## Deferred findings (55)

- Task 1: minor (deferred): pipeline_error_now in update_verdict_banner still duplicates the error rule outside live_run_state.
- Task 1: minor (deferred): the re-import in callbacks/status.py sits mid-module with noqa E402.
- Task 1: minor (deferred): resolve_run_state tests cover only the "stopped" previous-run mapping; completed/error and "no previous run" are untested through it.
- Task 2: minor (deferred): gather_verdict's docstring says "Never raises", but int(config min_reads_for_validation), stale_sample_count and select_verdict sit outside any try (unchanged from the callback). CARRIED to Tasks 5 and 6: the hub and the verdict endpoint must not turn such a raise into a missing verdict or an HTTP 500.
- Task 2: minor (deferred): test_species_discovery_floor.py counts call sites across the two files together; a per-file assertion would keep the old guarantee.
- Task 2: minor (deferred): VerdictResult.triggering_attribution is a list in a frozen dataclass (shallow freeze).
- Task 3: minor (deferred): overall_status_starting has no isdir guard (harmless: safe_load_kraken_data tolerates a missing directory) and the parity test has no nonexistent-path case.
- Task 3: minor (deferred): no parametrised check that every VerdictState literal round-trips through VerdictView.
- Task 3: minor (deferred): import order in verdict.py.
- Task 4: minor (deferred): ActiveSession copies are shallow; nested config values are shared with callers.
- Task 4: minor (deferred): no test pins that derive_results_dir feeds a registered session; no two-thread test of ActiveSession.
- Task 4: minor (deferred): import grouping in callbacks/status.py.
- Task 5: minor (deferred): tick() publishes after releasing the tick lock, so overlapping ticks can deliver events out of order; concurrent first snapshot() calls each run a tick. Fix before a client applies event payloads as state (Phase 2).
- Task 5: minor (deferred): resync and make_event ids can be lower/higher than events still in flight.
- Task 5: minor (deferred): while server_verdict keeps raising, every tick recomputes it (cost bounded only by warm loader caches).
- Task 5: minor (deferred): the part-1 fallback resolve_run_state(None, status) and the RESULTS_UNREADABLE construction are not themselves wrapped.
- Task 5: minor (deferred): stop() then start() can leave two hub threads if a tick outlives the 10 s join.
- Task 5: minor (deferred): the run.status event shares its status dict with hub state.
- Task 5: minor (deferred): unused MagicMock import and variable in tests/test_state_hub.py.
- Task 6: minor (deferred): response models live in api/app.py; test_verdict_never_500 has only the no-config and missing-directory cases.
- Task 6: minor (deferred): a malformed typed status field is answered with its default and only logged once per process; the payload does not say which fields were dropped (suggested: status.malformed_fields). REPORT TO USER (truthfulness).
- Task 6: minor (deferred): _json_safe has no depth bound and keys that stringify identically overwrite each other (not reachable from a real backend status).
- Task 7: minor (deferred): document that hello.epoch is "state at or before subscription" (a client comparing it with a REST epoch should expect <=).
- Task 7: minor (deferred): no test cancels the stream task while events are flowing.
- Task 7: minor (deferred): ragged docstring wrap in api/events.py.
- Task 8: minor (deferred): uvicorn prints an ~88-line CancelledError traceback on Ctrl-C when an event stream is open (exit itself is correct). REPORT TO USER.
- Task 8: minor (deferred): _wsgi_workers_from_env has no test.
- Task 8: minor (deferred): test_main_starts_server_with_resolved_config does not delenv NANOMETA_SERVER.
- Task 8: minor (deferred): losing the check-then-bind race gives uvicorn's message, not the port-in-use text.
- Task 8: minor (deferred): a2wsgi worker threads are not daemon threads; a Dash request still running at Ctrl-C can delay interpreter exit (after the pipeline stop).
- Task 8: minor (deferred): the "new stack cannot be imported" test blocks one module, not the three packages.
- Task 8: minor (deferred): the fallback warning appears twice on a terminal with no logging configured (same as the existing exposure warning).
- Task 9: minor (deferred): the lock holder keeps the lock when its stream ends for good (old server, or a wrong content type), so no other tab can take over; harmless on the old server. Suggested: release the lock when the source is CLOSED.
- Task 9: minor (deferred): sse_client.js is covered by substring checks only (debounce, heartbeat ignored and holder self-handling are not exercised by a test).
- Task 10: minor (deferred): CLAUDE.md says the gather_verdict-only rule is "pinned" in test_viewmodels_verdict.py, but no test fails if a new endpoint called select_verdict directly.
- Task 10: minor (deferred): the /events payloads are not in the OpenAPI schema, so the event table in docs/api-reference.md has no drift fence.
- Task 10: minor (deferred): test_api_openapi_snapshot.py builds the schema twice and inserts into sys.path on each call.
- Task 12: minor (deferred -> included in fix round 1 as test additions): no test for a start while already running; loose substring assertion in the hub test.
- Final: minor (deferred): /docs, /redoc and /openapi.json are served at the root and /docs loads Swagger UI from a CDN (blank and an external request on an air-gapped machine).
- Final: minor (deferred): REST responses carry no hub age; only stream clients can tell a stopped hub.
- Final: minor (deferred): in visualization mode /run/status does not follow a .nanometa.run.json written by a run elsewhere.
- Final: minor (deferred): the run.status event carries the raw status (not the JSON-safe form) and shares nested objects with the backend's live status; a deep copy in get_status() would fix all consumers.
- Final: minor (deferred): the verdict key holds the whole status signature, so the verdict is recomputed on every progress-counter change.
- Final: minor (deferred): the taxid mapping collection is not in the verdict key.
- Final: minor (deferred): test gaps — no API test that a detection reaches /verdict as ACTION_REQUIRED; the directory-switch test does not assert the verdict; the heartbeat-age test would pass if the age never grew; no fence that the VerdictState literal equals select_verdict's states.
- Final: minor (deferred): no CHANGELOG entry (four new required packages, new default server, the switch back, the start-in-flight fix); no `nanometa-prepare doctor` row for the API packages.
- Final: minor (deferred): the epoch moves only with the results tree; say so in the API reference.
- Final: minor (deferred): the idle hub walks the tree every 10 s with no client connected (a single idle tab did it every 60 s).
- Final: minor (deferred): `pydantic>=2.12.5` is stricter than the code needs and forces an upgrade in environments that share pydantic with nf-core/tools.
- Final: minor (deferred): requirements.txt installs plain uvicorn (h11, asyncio loop) while every live check ran with uvloop and httptools; one pip-installed start and Ctrl-C is owed before release.
- Final: minor (deferred): a failed configuration read in the hub still publishes a verdict computed from {} (STANDBY), and a test pins it.
- Final: minor (deferred): test_a_start_transition_calls_the_hook_at_begin_and_end would hang, not fail, if the notification moved inside _transition_lock (no pytest timeout configured).
- Final: minor (deferred): the verdict-entry fence misses relative imports.
- Final: minor (deferred): CLAUDE.md says no module the Dash app imports uses pydantic; the test imports two modules (true for the whole app today, checked by the re-reviewer).
- Final: minor (deferred): the sentence added to OPERATOR_GUIDE makes the following "If it misbehaves" ambiguous.
