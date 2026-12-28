# React Migration Phase 4g (On-demand validation and Acknowledge) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An operator can acknowledge an ACTION REQUIRED alert and see that during the
run, in the run's log and in the report; and can start, follow and cancel an on-demand
validation from `/v2` and Dash, with its result on the organism's card. Phase 4 then has
no control left out.

**Architecture:** As plans 4a to 4f.
- **Acknowledgements** are lines of one file in the results folder
  (`core/workflow/acknowledgements.py`), read through a stamp-keyed memo. One view model
  decides every sentence; Dash, the API and the report use it. Nothing is added to the
  hub's tick: the texts are joined to the held alert panel when a page asks.
- **Validation** runs through the existing `OnDemandValidator`, which gains a cancel
  check, a lock (`core/workflow/validation_lock.py`) and the preparation's genome rule,
  and whose results are the pipeline's own files. `/v2` runs it as a `JobManager` job,
  Dash in its worker.
- **React:** additions to `frontend/src/dashboard/`, `report/`, `shell/` and
  `organisms/`; no new page.

**Tech Stack:** As plan 4f. No new Python or npm dependency.

**Spec:** `docs/superpowers/specs/2026-12-10-react-migration-phase4g-validation-acknowledge-design.md`
(approved by the project owner on 2026-12-10). Decision numbers (1 to 25) and defect
names (A1 to A4, V1 to V14) below are the design's.

Other sources: CLAUDE.md "Validation System", "Preparation" (the lock), "API and state
hub" (write guard, jobs, C14, data-page rules, one renderer per toast channel);
`docs/audit/react-deployment-phase4f-2026-12-09.md`.

**Planning ruling P1 (decision 15).** An organism is added to the cumulative genome list
only after its validation succeeded. The launch reads a list of its own
(`pathogen_genomes.launch.json`: the cumulative list plus the new organism). A failed,
cancelled or killed validation then has nothing to take out again. Cost if wrong: one
more small file in `on_demand_validation/`.

**Planning ruling P2 (decision 21).** The star of a report row goes through one new
route, `PUT /organisms/{taxid}/watched`, that calls the service operations of plan 4d,
because which entry a row is, and which taxid a new entry carries on a database whose
taxids are not NCBI's, is decided in Python from the row. The star of a watched card
uses plan 4d's `PUT /watchlist/entries/enabled`. Cost if wrong: one route to remove.

**Planning ruling P3 (decision 7).** A new event type `alerts.acknowledged` announces an
acknowledgement made in this process. Dash also compares the file's stamp at each
polling tick (one `os.stat`), which covers the old server and another instance. An
acknowledgement by another instance reaches an open `/v2` page with its next read of the
alerts: a stated limit. Cost if wrong: one event type.

## Global Constraints

- File: `<results>/logs/alert_acknowledgements.tsv`, UTF-8, tab-separated, header `time	organism	ncbi_taxid	db_taxid	threat_level	reads	made_in`; `time` ISO 8601 with the zone, `made_in` `v2` or `dash`; a synthetic or missing taxid is an empty column; tabs and line breaks in a name become spaces. Appended under `fcntl.flock`, fsynced.
- An acknowledgement never changes a verdict, tone, colour, count, card order or a card's presence. `select_verdict` and `gather_verdict` are not edited.
- Only a hit in `AlertPanel.action_required` can be acknowledged. There is no Dismiss in either interface.
- A recorded line belongs to an entry when both taxids are equal; when one side lacks one, when the taxids both have are equal and the names agree (case-folded). One function decides it.
- Validation lock: `<data_dir>/validation.lock`, non-blocking. Job kind `on_demand_validation`, cancellable. Start's refusal code `validation_running`.
- Cancel: SIGTERM to Nextflow's process group, SIGKILL after `CHILD_GRACE_S = 10` s, in both interfaces.
- A taxid that exists only in the database is never sent to NCBI.
- Validation results are read from `<results>/validation/` only; nothing under `on_demand_validation/` supplies or replaces a figure.
- Validate is offered when `blast_validation` is on and the reads are at least `min_reads_for_validation`: for an unwatched row at rank `S`, and for a detected watched entry at any rank.
- Write routes take `require_write`, answer within 200 ms, never 422 or 500; job outcomes and refusals name no path. C14: a page from another computer changes nothing (API guard; Dash `remote_refusal` and the background-job refusal).
- Nothing is added to a quiet hub tick (`tests/test_state_hub.py`, `test_routes_add_nothing_to_the_tick` pattern).
- Words decided in Python and sent as data; React's fixed words under `// dash: <file>`; modest scientific language; green stays reserved for an earned ALL CLEAR.
- The Dashboard holds at most 3,000 DOM elements at 96 samples with 30 cards (152 free today): at most two added elements per card.
- `core/` modules import no pydantic and no `api/` module.
- OpenAPI snapshot, `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` are regenerated, never hand-edited. The code-size gate passes at every task's end.
- Run tests with `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest` (written `PY -m pytest` below), never `conda run`. Scratch on the APFS volume (`TMPDIR=/Volumes/nanotmp/tmp`) when the internal disk is short, except `tests/test_readiness_db_location.py`. Never `git stash`, never commit `node_modules/`, never push.

## Review Focus

1. Two clicks on Acknowledge, or the same alert acknowledged in Dash and `/v2` at the same reads: one line is written and both say it was acknowledged. (Task 2 test `test_the_same_reads_are_recorded_once`.)
2. The results folder cannot be written (a read-only or full drive, or a finished run on one): the alert stays unacknowledged and the page says it was not recorded. (Task 2 test `test_a_line_that_cannot_be_written_is_not_claimed`.)
3. The application was killed during a validation and the machine restarted, so the recorded process id now belongs to another program: Start and Validate are not blocked. (Task 6 test `test_a_reused_process_id_does_not_block`.)
4. Cancel pressed before Nextflow started, during a genome download: no Nextflow is started and the organism is not in the cumulative list. (Task 7 test `test_a_cancel_during_the_fetch_starts_nothing`.)
5. An organism validated once and again after a Continue added reads: the second result is shown, not the first. (Task 8 test `test_a_second_check_shows_its_own_figures`.)

---

## File Structure

- `nanometa_live/core/workflow/acknowledgements.py` (create): the file, its reader and memo, the belonging rule.
- `nanometa_live/viewmodels/acknowledgements.py` (create): sentences, the summary line, the `acknowledge` operation.
- `nanometa_live/viewmodels/alerts.py` (modify): `AlertPanel.action_hits`; the validation lookup by two taxids.
- `nanometa_live/api/acknowledgements.py`, `api/models/acknowledgements.py` (create); `api/models/alerts.py`, `api/models/verdict.py`, `api/models/dashboard.py`, `api/app.py`, `api/hub.py`, `api/server.py` (modify).
- `nanometa_live/core/workflow/process_lock.py` (create): the mechanism of the preparation lock, shared; `preparation_state.py` uses it.
- `nanometa_live/core/workflow/validation_lock.py` (create): the validation lock, the running record, the cancel request.
- `nanometa_live/core/workflow/on_demand_genomes.py` (create): which genome a target uses and its fetch.
- `nanometa_live/core/workflow/on_demand_validator.py`, `on_demand_helpers.py`, `pathogen_genomes_store.py`, `bundle_children.py` (modify).
- `nanometa_live/core/parsers/blast_validation_parser.py` (modify): the on-demand override removed.
- `nanometa_live/viewmodels/on_demand.py` (create): refusals, offer, outcome words.
- `nanometa_live/viewmodels/organisms.py` (modify): `can_validate`, badges of unwatched rows, `entry_id`.
- `nanometa_live/api/on_demand.py`, `api/on_demand_jobs.py`, `api/models/on_demand.py` (create).
- `nanometa_live/app/tabs/main_tab.py`, `dashboard_tab.py`, `dashboard_render.py`, `organisms_render.py`, `app/components/pathogen_alert.py`, `organism_components.py`, `app/layouts/main_layout.py`, `app/app.py`, `app/assets/sse_client.js` (modify); `app/utils/on_demand_results.py` (delete).
- `nanometa_live/core/export/report_generator.py`, `core/export/templates/report.html` (modify); `core/export/acknowledgement_section.py` (create).
- `frontend/src/dashboard/Acknowledgement.tsx`, `frontend/src/organisms/ValidateDialog.tsx`, `ValidationTasksProvider.tsx`, `WatchStar.tsx` (create), and the files each task names.
- `docs/parity/*.md`, `docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md` (create), CLAUDE.md, the operator documents.

---

### Task 1: The corrections carried over, and the checklist rows already covered

**Files:** Modify `CLAUDE.md`, `docs/audit/react-deployment-phase4f-2026-12-09.md`, `docs/parity/dashboard.md`, `qc.md`, `taxonomy.md`, `reports.md`, `preparation.md`.

- [ ] **Step 1:** CLAUDE.md, the paragraph on `JobManager.shutdown` ("Cancel ends the child process"): an export ends its child and removes its partial file and staging folder; a verify removes its temporary folder. CLAUDE.md, "Known limits of Phase 4f", space checks: "(up to about 30 s after the click with a slow Docker daemon)". The audit note, line 107: `core/utils/paths.CALLBACK_CACHE_RE`.
- [ ] **Step 2:** Commit `docs: three corrections to the plan 4f notes`.
- [ ] **Step 3:** Give rows DASH-36, QC-66, TAX-47, TAX-56, REP-30 and PREP-41 the status and evidence that plans 4c and 4f earned (tests named in `docs/parity/export.md` and `docs/parity/deployment.md`); DASH-35 and DASH-64 read `not ported: the page reads again when the server announces a change` with that sentence as evidence.
- [ ] **Step 4:** Run `PY -m pytest -q tests/test_parity_checklists.py`; expected PASS.
- [ ] **Step 5:** Commit `docs(parity): rows that plans 4c and 4f covered`.

### Task 2: The acknowledgement record and its words

**Files:** Create `core/workflow/acknowledgements.py`, `viewmodels/acknowledgements.py`; modify `viewmodels/alerts.py`, `core/utils/loader_utils.py` (reset), `scripts/perf/instrument.py`. Test: `tests/test_acknowledgements.py`.

**Interfaces — Produces:**
- `core/workflow/acknowledgements.py`:
  - `ACK_FILE = os.path.join("logs", "alert_acknowledgements.tsv")`
  - `@dataclass(frozen=True) Acknowledgement: time: datetime; name: str; taxid: Optional[int]; db_taxid: Optional[int]; threat_level: str; reads: int; made_in: str`
  - `@dataclass(frozen=True) AckLog: records: Tuple[Acknowledgement, ...]; skipped: int; error: Optional[str]` (`error`: the exception's type when the file exists and cannot be read)
  - `read_log(results_dir: str) -> AckLog` (memo per folder on (mtime_ns, size, inode), at most 8; no file: empty log)
  - `log_stamp(results_dir: str) -> Optional[Tuple[int, int, int]]` (one `os.stat`)
  - `append(results_dir: str, ack: Acknowledgement) -> None` (raises `OSError`)
  - `belongs(ack: Acknowledgement, *, name: str, taxid: Optional[int], db_taxid: Optional[int]) -> bool`
  - `latest(log: AckLog, *, name, taxid, db_taxid) -> Optional[Acknowledgement]`
- `viewmodels/alerts.py`: `@dataclass(frozen=True) ActionHit: name: str; identity: EntryIdentity; threat_level: str; reads: int` and `AlertPanel.action_hits: Tuple[ActionHit, ...] = ()`, one per identity in `action_required`, in threat order, capped hits included; set by `build_alert_panel` and `failed_alert_panel`.
- `viewmodels/acknowledgements.py`:
  - `@dataclass(frozen=True) AckState: can: bool; text: Optional[str]; button: Optional[str]`
  - `ack_state(hit: Optional[ActionHit], log: AckLog, *, now: datetime) -> AckState`
  - `summary_line(panel: AlertPanel, log: AckLog) -> Optional[str]`
  - `@dataclass(frozen=True) AckOutcome: ok: bool; code: str; sentence: str` (codes `recorded`, `already`, `folder_changed`, `not_an_alert`, `not_recorded`, `invalid`)
  - `acknowledge(*, results_dir: str, shown_dir: Any, identity: Any, reads: Any, panel: AlertPanel, made_in: str) -> AckOutcome` (never raises; calls `on_change` listeners after `recorded`)
  - `add_listener(callback: Callable[[], None]) -> Callable[[], None]` (returns the remover)
- Words (exact): `"Acknowledged {HH:MM} at {reads:,} reads"`, with `{YYYY-MM-DD HH:MM}` when not today; `"; now {reads:,}"` appended when the current reads are higher; buttons `"Acknowledge"` and `"Acknowledge again"`; `"No alerts acknowledged yet"`, `"{n} of {m} alerts acknowledged"`, `"; {k} has more reads since"` / `"; {k} have more reads since"`; `"The acknowledgements could not be read"`; `"Not recorded: the acknowledgement could not be written ({Type}). Nothing was changed."`; outcomes `"Acknowledged {name} at {reads:,} reads."`, `"{name} was already acknowledged at {reads:,} reads."`, `"Not recorded: this page showed another results folder. Reload it and look at the alert again."`, `"Not recorded: {name} no longer needs action in the current results."`, `"Not recorded: the request could not be read."`

- [ ] **Step 1: Write the failing tests** in `tests/test_acknowledgements.py`
  - `test_a_line_survives_a_restart_and_is_readable_text` (append, clear the memo, read; the file's first two lines equal the header and the expected columns).
  - `test_the_same_reads_are_recorded_once` (Review Focus 1: two `acknowledge` calls, and two threads: one line; the second answers `already` with ok True).
  - `test_more_reads_can_be_acknowledged_again` (state after 1,240 then 3,910: `text == "Acknowledged 14:32 at 1,240 reads; now 3,910"`, `button == "Acknowledge again"`; a second acknowledge gives two lines).
  - `test_acknowledged_at_the_current_reads_offers_no_button` (`button is None`).
  - `test_a_line_that_cannot_be_written_is_not_claimed` (Review Focus 2: `append` raises `OSError(EROFS)`: ok False, `not_recorded`, the log unchanged, no listener called, no path in the sentence).
  - `test_fork_entries_sharing_an_ncbi_taxid_keep_their_own` (taxid 562 with db_taxid 11, 12, None: an acknowledgement of 11 belongs only to 11).
  - `test_a_taxid_filled_in_later_keeps_the_acknowledgement` (recorded with db_taxid None, entry now has one, same name: belongs; another name: not).
  - `test_a_synthetic_taxid_is_written_empty_and_still_matches_by_name`.
  - `test_another_folder_is_refused`, `test_an_organism_no_longer_an_alert_is_refused`, `test_a_malformed_request_is_invalid` (None, text, negative and over-large reads).
  - `test_the_recorded_reads_are_the_ones_shown` (shown 1,240, held 1,300: 1,240 is written; shown 1,300, held 1,240, because the held panel lags the page: 1,300 is written and the card offers no second Acknowledge).
  - `test_a_damaged_line_is_skipped_and_counted` and `test_an_unreadable_file_is_stated_never_unacknowledged` (`summary_line` gives the sentence; `ack_state.can` is False).
  - `test_the_summary_counts_hits_the_cap_hides` (31 hits: "0 of 31" is worded "No alerts acknowledged yet"; one acknowledged: "1 of 31 alerts acknowledged").
  - `test_archive_moves_the_log` (`BackendManager.archive_existing_results`: the new run reads an empty log).
  - `test_an_acknowledgement_changes_no_verdict` (`gather_verdict` and the panel equal before and after).
- [ ] **Step 2:** Run `PY -m pytest -q tests/test_acknowledgements.py`; expected FAIL.
- [ ] **Step 3:** Implement. `already` is decided under the file lock, after reading the file again.
- [ ] **Step 4:** Run the file and `tests/test_cache_inventory.py tests/test_alert_panel_dual_rendering.py tests/test_alert_panel_failed_build.py tests/test_dashboard_dual_rendering.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(alerts): an acknowledgement is a line of the run's log`.

### Task 3: Acknowledgements on the API

**Files:** Create `api/acknowledgements.py`, `api/models/acknowledgements.py`; modify `api/models/alerts.py`, `api/models/verdict.py`, `api/models/dashboard.py`, `api/dashboard.py`, `api/app.py`, `api/hub.py`, `api/server.py`. Test: `tests/test_api_acknowledgements.py`.

**Interfaces — Consumes:** Task 2. **Produces:**
- `AlertCardView.entry: EntryRef {taxid: int | null, db_taxid: int | null} | null` and `AlertCardView.acknowledgement: AckStateView {can, text, button} | null` (null below ACTION REQUIRED); the same two fields on the Pathogen Report response; `VerdictResponse.acknowledgements: str | null` (`summary_line`, only under ACTION REQUIRED). `VerdictView` is unchanged.
- `POST /alerts/acknowledge` body `{results_dir, entry: {taxid, db_taxid}, reads}`: 200 `{sentence}` for `recorded` and `already`; 409 `AckRefusal {code, title, detail}` otherwise.
- Event `alerts.acknowledged` (data `{}`), published through the hub from a listener `api/server.py` adds and removes in the lifespan.

- [ ] **Step 1: Write the failing tests**
  - `test_an_acknowledged_card_states_it_and_keeps_its_tone` (tier, reads, order and `report_key` unchanged).
  - `test_the_verdict_response_carries_the_line_only_under_action_required`.
  - `test_a_capped_hit_can_be_acknowledged_from_its_report`.
  - `test_the_route_takes_the_guard_and_a_lan_peer_changes_nothing` and `test_a_lan_peer_reads_the_acknowledgement`.
  - `test_a_malformed_body_is_a_refusal_never_422`, `test_the_route_answers_within_200_ms`.
  - `test_an_acknowledgement_is_announced_once` and `test_dash_and_the_api_announce_the_same_way` (a direct `acknowledge(made_in="dash")` publishes it).
  - `test_the_route_adds_nothing_to_the_tick` and `test_the_alerts_payload_at_30_cards` (measure, then set the budget in the test).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the schema and fixtures (`scripts/dump_openapi.py`, `scripts/dump_api_fixtures.py`) with cases not acknowledged, acknowledged, more reads since, log unreadable.
- [ ] **Step 4:** Run the file and `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_write_guard.py tests/test_state_hub.py tests/test_api_events.py tests/test_frontend_contract.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): acknowledge an alert`.

### Task 4: Acknowledgements in Dash

**Files:** Modify `app/components/pathogen_alert.py`, `app/tabs/dashboard_tab.py`, `app/tabs/dashboard_render.py`, `app/tabs/dashboard_helpers.py`, `app/layouts/dashboard_layout.py`, `app/app.py`, `app/assets/sse_client.js`. Test: `tests/test_acknowledge_dash.py`; update `tests/test_pathogen_alert_rendering.py`, `tests/test_dashboard_dual_rendering.py`, `tests/test_dash_refuses_remote_changes.py`, `tests/test_sse_dash_bridge.py`.

- [ ] **Step 1: Write the failing tests**
  - `test_critical_and_high_risk_cards_offer_acknowledge` and `test_no_card_offers_dismiss` (no component with type `pathogen-dismiss` in the layout or `callback_map`).
  - `test_a_newly_rendered_button_acknowledges_nothing`.
  - `test_fork_cards_acknowledge_their_own_entry` (three entries with NCBI taxid 562).
  - `test_the_toast_says_recorded_only_when_it_was` (a write failure gives a danger toast with Task 2's sentence).
  - `test_the_dialogs_button_is_shown_only_for_an_action_required_hit`.
  - `test_a_page_from_another_machine_cannot_acknowledge` (cards and dialog; A4).
  - `test_the_line_under_the_banner_matches_the_api` and `test_the_card_text_matches_the_api` (dual rendering).
  - `test_an_acknowledgement_made_elsewhere_reaches_an_open_tab` (the follow: the tab's Store `acknowledgements-seen` holds `log_stamp`; a moved stamp renders the panel; a quiet tick is one `os.stat` and `PreventUpdate`).
  - `test_a_second_tab_renders_it_too` (no module-level memory).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. One callback handles the card and dialog buttons; it calls `acknowledge` with the panel of `_dash_alert_panel`. A button's id carries the entry's two taxids and the reads shown, not the `report_key`, and the folder shown comes from `results-dir-path`; a fire without a click (buttons added by a render) is ignored. `sse_client.js` relays `alerts.acknowledged` and writes the Store `acknowledgements-announced` without a bump of `sse-tick`; the follow takes it and `update-interval` as Inputs and writes `acknowledgements-seen`, which the alert panel callback takes as an Input. The line sits in its own element below the banner.
- [ ] **Step 4:** Run the files and `tests/test_debounce_keeps_tab_news.py tests/test_tab_gating.py tests/test_component_budgets.py tests/test_readiness_spawn_gate.py tests/test_indicators_callbacks.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(dash): acknowledge critical and high-risk alerts; no Dismiss`.

### Task 5: Acknowledgements in the exported report

**Files:** Create `core/export/acknowledgement_section.py`; modify `core/export/report_generator.py`, `core/export/templates/report.html`. Test: `tests/test_report_acknowledgements.py`.

**Interfaces — Produces:** `acknowledgement_section(results_dir: str, watched_results: Sequence[Mapping[str, Any]], *, now: datetime) -> Optional[AckSection]`, `@dataclass(frozen=True) AckSection: rows: Tuple[AckRow, ...]; missing: Tuple[str, ...]; note: Optional[str]; read_at: str`, `AckRow: name, time, reads_then, reads_now: Optional[int], made_in`. Report rows of `_screen_watchlist_entry` gain `db_taxid`. `summary.json` gains `alert_acknowledgements` (`rows`, `missing`, `note`).

- [ ] **Step 1: Write the failing tests**
  - `test_the_report_lists_every_acknowledgement_with_both_read_counts`.
  - `test_unacknowledged_high_priority_organisms_are_named` (the template's critical and high detections above threshold, the set its banner counts).
  - `test_the_section_is_absent_without_a_detection_or_a_record`.
  - `test_a_record_of_an_organism_no_longer_detected_is_still_listed`.
  - `test_an_unreadable_log_is_stated`.
  - `test_the_decision_banner_is_unchanged` (the banner's HTML equal with and without records).
  - `test_summary_json_carries_the_list`, `test_names_are_escaped`, `test_the_cli_and_run_end_report_carry_the_section`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; the section follows "Pathogen Screening".
- [ ] **Step 4:** Run the file and `tests/test_report_generator.py tests/test_report_read_depth_gate.py tests/test_report_cli.py tests/test_api_exports.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(report): the report lists the alert acknowledgements`.

### Task 6: One validation at a time, and Start knows about it

**Files:** Create `core/workflow/process_lock.py`, `core/workflow/validation_lock.py`; modify `core/workflow/preparation_state.py`, `core/workflow/transition_outcomes.py`, `viewmodels/run_control.py`, `viewmodels/preparation_texts.py`, `viewmodels/deployment_texts.py` and their callers, `app/utils/background_manager.py`. Test: `tests/test_validation_lock.py`.

**Interfaces — Produces:**
- `process_lock.py`: `take(fd, path) -> None` raising `LockHeld(holder, what)`, `holding(path, record: Mapping) -> Iterator[LockRecord]` with `LockRecord.update(**fields)`, `current(path) -> Optional[dict]`. `preparation_lock` and `current_holder` keep their signatures and behaviour on top of it.
- `validation_lock.py`:
  - `validation_lock(data_dir, *, holder: Literal["v2", "dash"], organism: str) -> Iterator[HeldValidation]`, raising `ValidationBusy` (`.sentence`); `HeldValidation.started_child(pid: int) -> None` (records the pid and the process's creation time), `HeldValidation.cancel_asked() -> bool`
  - `@dataclass(frozen=True) RunningValidation: organism: str; holder: str; pid: Optional[int]; orphaned: bool`
  - `running_validation(data_dir) -> Optional[RunningValidation]` (the lock is held, or the recorded child is alive with the recorded creation time; never blocks)
  - `ask_cancel(data_dir) -> bool` (a request file `<data_dir>/validation.cancel` naming the held lock's token; removed when a lock is taken and released)
- Words: `VALIDATION_RUNNING = "An on-demand validation of {organism} is running; wait for it to end, or cancel it on the Organisms page it was started from."`, `VALIDATION_ORPHANED = "An on-demand validation of {organism} from an earlier session is still running (Nextflow PID {pid}). Wait for it to finish, or stop it with: kill {pid}"`.
- `delete_refusal(status, data_dir)` and `import_refusal(status, data_dir)` read `running_validation`; `on_demand_validation_running` and `ON_DEMAND_VALIDATION_JOB` are removed.

- [ ] **Step 1: Write the failing tests**
  - `test_a_second_validation_is_refused_naming_the_first` (another process, spawn).
  - `test_a_killed_holder_does_not_block` and `test_a_live_child_of_a_killed_holder_still_counts` (`orphaned` True).
  - `test_a_reused_process_id_does_not_block` (Review Focus 3: a live pid with another creation time).
  - `test_start_is_refused_while_a_validation_runs` (`plan_start` code `validation_running`, level `warning`, both sentences; `run_controls` disables Start with it; Dash and the API agree).
  - `test_a_validation_that_began_after_the_plan_stops_the_launch` (the transition ends failed with the sentence; nothing archived, nothing launched).
  - `test_a_cancel_request_reaches_only_the_held_validation` (a request left over from an earlier one is ignored).
  - `test_deletes_and_imports_are_refused_for_either_interfaces_validation`.
  - `test_the_preparation_lock_behaves_as_before` (the existing `tests/test_preparation_state.py` unedited and passing).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. `_validation_refusal(config)` stands beside `_import_refusal` in `plan_start` and `_start_unavailable_reason`; the second check stands beside `_folder_in_use`, before the archive.
- [ ] **Step 4:** Run the file and `tests/test_preparation_state.py tests/test_viewmodels_run_control.py tests/test_run_control_dual_rendering.py tests/test_backend_start_transition_status.py tests/test_api_run_control.py tests/test_viewmodels_preparation.py tests/test_api_preparation_writes.py tests/test_deployment_dash.py tests/test_api_deployment_writes.py tests/test_preparation_dash_genomes.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(validation): one validation at a time, and Start is refused while it runs`.

### Task 7: A validation that can be cancelled and uses the right genome

**Files:** Create `core/workflow/on_demand_genomes.py`; modify `core/workflow/on_demand_validator.py`, `on_demand_helpers.py`, `pathogen_genomes_store.py`, `bundle_children.py`. Test: `tests/test_on_demand_run.py`; update the `tests/test_on_demand_*.py` files.

**Interfaces — Consumes:** Task 6. **Produces:**
- `@dataclass(frozen=True) ValidationTarget: taxid: int; name: str; method: Literal["blast", "minimap2", "both"]; sample: Optional[str] = None; entry: Optional[Mapping[str, Any]] = None` (`taxid` is the taxid the reads are counted under; `entry` the watchlist entry's snapshot, None for an unwatched row).
- `on_demand_genomes.genome_of(target, genomes_dir: Path, *, taxids_are_ncbi: bool) -> Optional[Path]` (a valid `<taxid>.fasta`, else for an entry `genome_cache_taxid`'s file, else its NCBI-named file; `_genome_file_looks_valid` each) and `fetch_genome(target, manager, *, taxids_are_ncbi, data_dir, holder) -> Path` (through `download_entry` and `download_genomes_batch` with one entry; an unwatched row on a database whose taxids are not NCBI's carries `db_taxid` and no NCBI taxid; under `preparation_lock(..., what="Download genome for validation")`).
- `run_child(..., on_start: Optional[Callable[[int], None]] = None)`.
- `OnDemandValidator.validate(target, config, *, held: HeldValidation, cancelled: Callable[[], bool], say: Callable[[str], None]) -> ValidationOutcome`; raises `ValidationCancelled` and `ValidationFailed(.sentence)`; `validate_organism` and `validate_via_nanometanf` are replaced by it.
- `@dataclass(frozen=True) ValidationOutcome: taxid: int; name: str; method: str; results: Tuple[ResultLine, ...]`, `ResultLine: sample, method, status, validated, total: Optional[int], identity: Optional[float]` (from the parser, every sample).
- Progress words: `"Preparing the validation..."`, `"Fetching the reference genome of {name}..."`, `"Running the pipeline..."`, `"Reading the results..."`.

- [ ] **Step 1: Write the failing tests** (Nextflow replaced by a script on `PATH`, as `tests/e2e/fake_workflow.py` does)
  - `test_a_cancel_ends_nextflow_and_its_child` (terminate reaches the group; a script that ignores it is killed after the grace, patched short).
  - `test_a_cancel_during_the_fetch_starts_nothing` (Review Focus 4).
  - `test_a_cancel_writes_no_failure_log`, `test_a_failure_writes_one_and_names_no_path`.
  - `test_only_a_success_joins_the_cumulative_list` (P1: failed, cancelled, killed; the launch list holds the cumulative list plus the organism).
  - `test_the_child_is_recorded_in_the_lock`.
  - `test_a_watched_entrys_prepared_genome_is_found_under_either_number` (V13) and `test_the_genome_list_names_the_reads_taxid`.
  - `test_a_database_only_taxid_is_never_sent_to_ncbi` (the fetch records what it asked: the name only).
  - `test_a_busy_preparation_lock_ends_the_validation_with_its_sentence`.
  - `test_the_input_folder_is_not_needed_when_classified_reads_exist` (V14: `--reads_dir` names the Kraken2 folder).
  - `test_the_command_resumes_the_main_run` (launch folder, work folder, ceilings, offline environment as today).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Keep the facts pinned by the existing files (resume context, ceilings, offline environment, seeding, home isolation); list every rewritten test with the assertion that replaced it in the task report.
- [ ] **Step 4:** Run the file, `tests/test_on_demand_*.py tests/test_home_isolation.py tests/test_bundle_export_atomic.py tests/test_validation_robustness_ux.py tests/test_validation_audit_followups.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(validation): a cancel ends Nextflow, and the genome is the organism's own`.

### Task 8: The newest result is shown, where the organism is

**Files:** Modify `core/parsers/blast_validation_parser.py`, `core/workflow/on_demand_validator.py`, `viewmodels/alerts.py`, `viewmodels/pathogen_report.py`, `viewmodels/organisms.py`, `core/utils/validation_loaders.py`, `app/tabs/dashboard_helpers.py`, `app/tabs/organisms_render.py`, `app/components/organism_components.py`, `app/tabs/main_tab.py`, `app/layouts/main_layout.py`, `core/utils/loader_utils.py`; delete `app/utils/on_demand_results.py`. Test: `tests/test_on_demand_results_shown.py`.

**Interfaces — Produces:**
- The parser reads no file of `on_demand_validation/` (the `_supersede` block removed); `_ondemand.paf` stays a fallback of the coverage detail.
- A check record `<results>/on_demand_validation/checks.tsv` (`time	organism	taxid	method`), appended after a success; `on_demand_checks(results_dir) -> Mapping[int, CheckRecord]` in `on_demand_helpers.py`.
- `_summarise_validation_for_taxid(samples, taxids: Sequence[int], lookup)`: the first taxid that has results. `alerts.validation_taxids(detection, *, taxids_are_ncbi) -> Tuple[int, ...]` (`detected_taxid`, then the entry's NCBI taxid only on an NCBI database); used by the panel and the report.
- `OrganismRow.validation: Tuple[ValidationBadge, ...]` and `OrganismRow.can_validate: bool`; `WatchedRow.can_validate: bool`. A badge's detail ends `"Checked on demand {YYYY-MM-DD HH:MM}."` when a check record exists.

- [ ] **Step 1: Write the failing tests**
  - `test_a_second_check_shows_its_own_figures` (Review Focus 5).
  - `test_an_old_record_replaces_nothing_and_adds_no_sample_all` (V4, V11, with a record as earlier versions wrote it).
  - `test_a_both_check_keeps_two_results_with_depth_and_breadth` (V10).
  - `test_a_grafted_agents_alert_shows_its_validation` (V12: result at 4005020, entry NCBI 1392, profile not NCBI) and `test_a_result_at_a_colliding_number_is_not_shown` (a result at node 1392 on that database).
  - `test_an_unwatched_row_shows_its_result_in_both_interfaces` (V5) for one sample and for All Samples.
  - `test_where_validate_is_offered` (unwatched species yes; unwatched genus or too few reads no; watched subspecies yes; confirmation testing off no).
  - `test_the_pending_advice_names_a_control_that_exists` (a pending card's entry has `can_validate` True).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; remove the Store `on-demand-validation-results`, `reload_on_demand_results` and its cache wiring. Map each test that pinned the override (`tests/test_blast_validation_parser.py`, `tests/test_validation_robustness_ux.py`, `tests/test_validation_audit_followups.py`, `tests/test_process_memos_per_tab.py`, `tests/test_multirun_cache_isolation.py`, `tests/test_cache_inventory.py`) to its replacement in the task report.
- [ ] **Step 4:** Run the file, those files and `tests/test_viewmodels_validation*.py tests/test_viewmodels_organisms.py tests/test_organisms_dual_rendering.py tests/test_api_organisms.py tests/test_alert_panel_dual_rendering.py tests/test_viewmodels_pathogen_report.py tests/test_validation_loaders.py`; expected PASS. The Organisms payload stays within its budget.
- [ ] **Step 5:** Commit `fix(validation): the newest result is shown on the organism, its alert and its report`.

### Task 9: The validation job and its routes

**Files:** Create `viewmodels/on_demand.py`, `api/on_demand.py`, `api/on_demand_jobs.py`, `api/models/on_demand.py`; modify `api/app.py`, `api/jobs.py` (the kind's failure words). Test: `tests/test_viewmodels_on_demand.py`, `tests/test_api_on_demand.py`.

**Interfaces — Consumes:** Tasks 6 to 8. **Produces:**
- `on_demand.refusal(config, status, *, target: Optional[ValidationTarget]) -> Optional[RunRefusal {code, title, sentence}]`, codes `visualization_only`, `starting`, `running`, `orphan`, `import_running`, `busy`, `no_pipeline`, `no_reads`, `offline_genome`, `invalid`; without a target the per-organism code is not checked.
- `on_demand.outcome_words(outcome, sample) -> OutcomeWords {sentence, level, sample, method}`: `"{name} in {sample}: {validated:,} of {total:,} reads confirmed, mean identity {identity:.1f}% ({status})."`; without a result `"The validation finished and gave no result for {name}."`, level `warning`.
- `GET /validation/on-demand` → `OnDemandView {available, reason, methods: [{value, label, detail}], running: {organism} | null}` (readable from another computer, no path).
- `POST /organisms/{taxid}/validate` body `{sample, method}` (`require_write`): 202 `{job}` or 409 `OnDemandRefusal {code, title, detail}`; an organism that is not offered in that sample's view is `invalid`.
- `GET /validation/on-demand/jobs/{job_id}` → `OnDemandResult {sentence, level, taxid, sample, method}`; 404 with a sentence; at most 50 kept.

- [ ] **Step 1: Write the failing tests**
  - `test_each_refusal_has_its_own_sentence_and_names_no_path` (every code).
  - `test_a_run_that_kept_no_classified_reads_is_refused` (a `.output.txt` alone is not enough, V14).
  - `test_a_run_started_after_the_route_check_stops_the_validation`.
  - `test_the_watched_organism_carries_its_entry` (the target's `entry` is the live manager's).
  - `test_the_job_reports_cancels_and_ends_cancelled` and `test_a_server_shutdown_cancels_it`.
  - `test_the_outcome_names_the_sample_in_view_else_the_deepest`, `test_no_result_is_a_caution`.
  - `test_a_second_request_is_refused_busy_for_dashs_validation_too`.
  - guard, LAN, malformed body, 200 ms, unknown sample and taxid before any file, nothing added to the tick (the names used in `tests/test_api_deployment_writes.py`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the schema and fixtures (available, refused, running).
- [ ] **Step 4:** Run the files and `tests/test_jobs.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_write_guard.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): on-demand validation as a job`.

### Task 10: Dash's validation dialog

**Files:** Modify `app/tabs/main_tab.py`, `app/layouts/main_layout.py`, `app/tabs/organisms_render.py`, `app/components/organism_components.py`, the module that ends the servers (`api/server.py` lifespan and the Werkzeug path in `app/app.py` / `__main__.py`). Test: `tests/test_on_demand_dash.py`; update `tests/test_on_demand_validation_background.py`, `tests/test_dash_refuses_remote_changes.py`.

- [ ] **Step 1: Write the failing tests**
  - `test_cancel_asks_the_running_validation_to_stop` (the gate calls `ask_cancel`; the worker's `cancelled` sees it; the Store of the page shows "Validation cancelled.").
  - `test_close_leaves_it_running_and_says_so`.
  - `test_cancel_from_another_machine_is_refused`.
  - `test_the_dialog_states_each_refusal` (the sentences of Task 9).
  - `test_the_worker_holds_the_lock_as_dash` and `test_the_worker_takes_the_profile_and_entry_from_the_main_process` (its own singletons are empty).
  - `test_the_worker_streams_the_progress_words`.
  - `test_the_cards_button_is_offered_where_the_view_says`.
  - `test_a_server_that_stops_asks_dashs_validation_to_cancel` (both servers).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. The gate puts the target, the entry and `taxids_are_ncbi` into `on-demand-validation-request`. First check how the server's exit treats a running background worker (Dash starts it as a non-daemon process) and record the answer in the report.
- [ ] **Step 4:** Run the files and `tests/test_background_callback_contract.py tests/test_background_job_reaping.py tests/test_organisms_dual_rendering.py tests/test_server_composition.py`; expected PASS. Run the smoke-test-app skill's check on the Organisms and Dashboard tabs: no callback 500, clean console.
- [ ] **Step 5:** Commit `fix(dash): Cancel ends an on-demand validation`.

### Task 11: Acknowledge on the React pages

**Files:** Create `frontend/src/dashboard/Acknowledgement.tsx`; modify `dashboard/AlertCard.tsx`, `VerdictBanner.tsx`, `words.ts`, `shell/VerdictStrip.tsx`, `report/PathogenReportDialog.tsx`, `api/events.ts`, `queries.ts`, `client.ts`, `catalogue/`. Tests: beside each.

- [ ] **Step 1: Write the failing tests**
  - `"a critical and a high-risk card offer Acknowledge; a watched card does not"`.
  - `"an acknowledged card keeps its tone and states the time and reads"`.
  - `"the button waits for the answer and the text comes from the server"` (no optimistic text).
  - `"a refusal is announced and the card stays unacknowledged"` (409, 403, no answer within 30 s).
  - `"the line stands under the banner and in the strip, and the verdict's words are unchanged"`.
  - `"the report dialog offers it only for an action-required organism"`.
  - `"alerts.acknowledged reads the alerts, the verdict and an open report again"`.
  - `"the catalogue shows no working Acknowledge"`.
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run`; expected FAIL.
- [ ] **Step 3:** Implement. At most one text element and one button per card.
- [ ] **Step 4:** Run the frontend gates (`npm --prefix frontend run lint`, `typecheck`, `test -- --run`, `build`, `size`) and `PY -m pytest -q tests/test_frontend_contract.py tests/test_frontend_words_match_dash.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): acknowledge an alert`.

### Task 12: Validate on the React Organisms page

**Files:** Create `frontend/src/organisms/ValidateDialog.tsx`, `ValidationTasksProvider.tsx`; modify `organisms/OrganismCard.tsx`, `OrganismsPage.tsx`, `words.ts`, `shell/AppShell.tsx`, `api/jobKinds.ts`, `jobEnds.ts`, `keys.ts`, `queries.ts`, `events.ts`, `client.ts`, `catalogue/`. Tests: beside each.

- [ ] **Step 1: Write the failing tests**
  - `"Validate is drawn where the row says it can be"` (unwatched and watched rows).
  - `"an unavailable validation keeps the button and states the reason in the dialog"`.
  - `"the dialog sends the method and the sample in view"`.
  - `"Close leaves the validation running and says so; Cancel validation asks for a cancel"`.
  - `"a running validation is taken up after a reload and survives a navigation"`.
  - `"the outcome links to the result on the Validation page"` (sample and result key in the URL).
  - `"a validation without a result is a caution"`.
  - `"the offer is read again on run.status and job.done"`, `"the end reads the Organisms, Validation and alert queries again"`.
  - `"focus returns to the card's button"`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement on the pattern of `DeploymentTasksProvider`.
- [ ] **Step 4:** The frontend gates as in Task 11 and the words fence; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): on-demand validation on the Organisms page`.

### Task 13: The Watch star and the two links

**Files:** Create `frontend/src/organisms/WatchStar.tsx`; modify `viewmodels/organisms.py`, `api/models/organisms.py`, `api/organisms.py`, `app/tabs/main_tab.py`, `organisms/OrganismCard.tsx`, `preparation/PreparationPage.tsx`, `report/PathogenReportDialog.tsx`. Test: `tests/test_api_organisms_watch.py` and beside each component.

**Interfaces — Produces:**
- `viewmodels/organisms.set_row_watched(*, taxid: int, name: str, watched: bool) -> WatchlistOutcome` (moved from `toggle_watch_species` and `_add_row_as_custom`: the row's entry by `_entry_key_of_row`, else a custom species, threat level `moderate`, threshold 10, `taxid` on an NCBI database and `db_taxid` elsewhere); Dash's star calls it.
- `WatchedRow.entry_id: Optional[str]` (the stable id of plan 4d).
- `PUT /organisms/{taxid}/watched` body `{sample, watched}` (`require_write`): 200 `WatchlistChanged`, 409 `WatchlistRefusal`; the name comes from the sample's report row.

- [ ] **Step 1: Write the failing tests**
  - `test_the_star_adds_a_custom_species_once`, `test_asking_for_the_held_state_changes_nothing`.
  - `test_a_colliding_number_does_not_switch_another_organism_off` (GTDB row 1392 against *B. anthracis*).
  - `test_dash_and_the_route_add_the_same_entry`.
  - guard, LAN, malformed body, unknown sample and taxid.
  - Frontend: `"the star sends the state it asks for"`, `"a watched card's star switches its entry"`, `"Open Deployment leads to the Deployment page"`, `"Go to Validation keeps the sample and closes the dialog"`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate schema and fixtures.
- [ ] **Step 4:** Run the file, `tests/test_watchlist_dash_service.py tests/test_watchlist_dash_final_review.py tests/test_api_watchlist.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py` and the frontend gates; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): the Watch star, Open Deployment and Go to Validation`.

### Task 14: Browser tests at the exit

**Files:** Create `tests/e2e/test_v2_acknowledge.py`, `tests/e2e/test_v2_on_demand.py`, `tests/e2e/on_demand_rig.py`; modify `tests/e2e/fake_workflow.py`.

- [ ] **Step 1:** Write:
  - `test_an_acknowledgement_is_seen_in_both_interfaces_and_the_report` (`/v2` then an open Dash tab, a reload, an exported `report.html`, the log file).
  - `test_an_open_v2_page_follows_dashs_acknowledgement_within_3_s`.
  - `test_more_reads_after_an_acknowledgement_are_stated`.
  - `test_the_dashboard_stays_within_its_dom_budget_with_30_acknowledged_cards`.
  - `test_a_validation_runs_and_its_result_is_on_the_card` and `test_cancel_leaves_no_nextflow_process` in `/v2` and in Dash.
  - `test_start_and_validation_refuse_each_other`.
  - `test_a_lan_peer_can_look_but_not_acknowledge_or_validate`.
  - `test_the_dialogs_axe_in_both_schemes`.
- [ ] **Step 2:** Run `NANOMETA_E2E=1 PY -m pytest -q -n 0 tests/e2e/test_v2_acknowledge.py tests/e2e/test_v2_on_demand.py`; expected PASS three times in a row. Then run the rest of `tests/e2e/`; report any failure with its rate at the branch's base.
- [ ] **Step 3:** Commit `test(e2e): acknowledge and on-demand validation in both interfaces`.

### Task 15: Documentation, the checklists, measurements

**Files:** Create `docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md`; modify `CLAUDE.md`, `docs/parity/*.md`, `docs/api-reference.md`, `docs/developer-guide.md`, `docs/user-guide.md`, `docs/OPERATOR_GUIDE.md`, `docs/known-untested-surface.md`, `docs/superpowers/specs/2026-11-26-react-migration.md` (Phase 4 state).

- [ ] **Step 1:** Finish the rows ORG-27, ORG-37, ORG-38, ORG-57, ORG-63, ORG-64, DASH-31 to DASH-33, PREP-36, WL-36, WL-37. DASH-33 reads `not ported: replaced by Acknowledge (owner, 2026-12-10)`. `grep -rn "left out: Phase 4" docs/parity/` finds only the README's list of statuses.
- [ ] **Step 2:** CLAUDE.md: the acknowledgement file and its rules; "On-demand validation" rewritten (results are the pipeline's files, the lock, the genome rule, the offer; the paragraph on superseding removed); the key Stores; routes and the event; "Known limits of Phase 4g" (another instance's analysis and acknowledgements, no names, the run-end report's moment, what was not measured with a real Nextflow).
- [ ] **Step 3:** The operator documents state what Acknowledge does and does not do, where the log is, and how a validation is started and cancelled.
- [ ] **Step 4:** Measure and record: `POST /alerts/acknowledge`, `GET /alerts` at 30 cards, `GET /validation/on-demand`, acknowledgement to the other interface's screen, Cancel to the last process's end.
- [ ] **Step 5:** Run the full gates: `PY -m pytest -q`, `tests/test_readiness_db_location.py` with the default `TMPDIR`, the frontend gates, `PY scripts/check_code_size.py`. Update the test count.
- [ ] **Step 6:** Commit `docs: plan 4g (on-demand validation and acknowledgements)`.
