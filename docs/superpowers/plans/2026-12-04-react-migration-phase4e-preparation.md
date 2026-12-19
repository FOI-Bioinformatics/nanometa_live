# React Migration Phase 4e (Preparation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Preparation page at `/v2/preparation` that prepares a machine for analysis
(one Prepare sequence of eight stages, the database profile, the reference genomes,
genome import, the readiness checklist), run as server jobs in the app's process, with
stage results that are true in both interfaces.

**Architecture:** As plans 4a to 4d.
- **The engine** (`core/workflow/mobile_lab_preparer.py`) gets one public entry point per
  stage that returns a `StageRecord` and checks a cancel callable between items. Dash's
  workers, `/v2` jobs and `nanometa-prepare` call it.
- **Preparation state** (`core/workflow/preparation_state.py`): an installation-wide
  `fcntl` lock so one preparation runs at a time across processes, and the last record
  of each stage in a project file read by both interfaces.
- **Routes** under `/api/v1/preparation`; jobs on the existing `JobManager`; **React**
  page `frontend/src/preparation/`.

**Tech Stack:** As plan 4d. No new Python or npm dependency.

**Spec:** `docs/superpowers/specs/2026-12-04-react-migration-phase4e-preparation-design.md`
(approved by the project owner on 2026-12-04). Decision numbers below (D1 to D13) and
correction names (F4 to F14) are the design's. Inventory of the Dash controls:
`/private/tmp/claude-501/-Users-andreassjodin-Code-nanometa-live/ba4c50d1-25fc-4de6-ac61-7c1d50bed29a/scratchpad/prep-deploy-inventory-keep.md`
(copy it into the plan workspace at setup; it may be cleared). Its sections 1 to 3 list
the 53 controls; section 8 the defects (F1, F3 and F9 are already fixed).

Other sources: CLAUDE.md "The application downloads no Kraken2 database" (the live
mappings follow the file, `load_live_mappings`), "Background callback isolation", "API and
state hub" (write guard, jobs, C14, one renderer per toast channel), the plan 4d note
`docs/audit/react-watchlist-phase4d-2026-12-03.md`.

**Planning ruling P1.** `PreparationResult` and `prepare()` stay as the command line's
summary, built from the stage records, so `nanometa-prepare deploy` prints what it does
today plus the records' sentences. Cost if wrong: a second summary type to keep in step.

## Global Constraints

- Stages, in order, by their `PrepStage` values: `verify_db`, `build_index`, `generate_mappings`, `download_genomes`, `build_blast_dbs`, `cache_taxonomy`, `check_tools`, `readiness_check`; labels `STAGE_LABELS`.
- A stage record: `{stage, level, sentence, details, counts, finished_at}`; `level` is one of `done`, `warnings`, `failed`, `skipped`, `cancelled` (D2).
- Records file `<project state>/preparation_results.json` (`NanometaPaths.project_state`), written atomically (temporary file in the same folder, fsync, `os.replace`) while the lock is held.
- Lock file `<data_dir>/preparation.lock`; exclusive non-blocking `fcntl.flock`; it records who holds it (`v2`, `dash`, `cli`) and what runs; a second start is refused at once with a sentence naming them, never queued. Read routes never take it (D3).
- Run alone: `verify_db`, `build_index`, `generate_mappings`, `cache_taxonomy`, `check_tools`, `readiness_check` redo their work. Run All with "Skip what is already done" (default on) skips `build_index`, `generate_mappings` and `cache_taxonomy` when their output exists. `download_genomes` never fetches a present genome; `build_blast_dbs` builds only missing databases and retries failed ones, never rebuilds a complete one (D1).
- A failure of `verify_db` or `build_index` stops Run All.
- Genomes and BLAST databases cover the switched-on watchlist only; taxid mappings cover every watchlist entry (F5). An organism's genome is named by `genome_taxid_for_entry` (database taxid first) everywhere (F4).
- Cancel is checked between stages, between genomes, between BLAST builds and between imported files; genomes are fetched at most three at a time, and a cancel starts no new fetch (D4). Every genome FASTA, BLAST database set, index and mapping file is written under a temporary name and renamed when complete.
- Job kinds `preparation`, `genome_download`, `genome_import`, all cancellable; a job outcome names no path (D5).
- Genome downloads are refused in offline mode before any job starts (D7).
- Delete one and Delete all are refused while a run is active or starting or an on-demand validation runs; Delete all carries the count the confirmation showed and is refused with the new count when it differs (D6, D13).
- Every write route takes `require_write`, answers within 200 ms, never 422 or 500; the Preparation read routes are readable from another computer and name no server path; path-bearing reads are loopback-only (as `/config/folders`). Nothing is added to a hub tick.
- Archive import accepts `.tar.gz`, `.tgz`, `.tar` and `.zip`. Genome list page size 25.
- C14: a page from another computer changes nothing (Dash `remote_refusal` and the background-job refusal, Cancel controls included; API `require_write`).
- Words decided in Python and sent as data; React's fixed words reproduce Dash under `// dash: <file>`; modest scientific language.
- Dash imports the engine, the state module and the live-mappings loader: none of them imports pydantic or an `api/` module.
- The OpenAPI snapshot, `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` are regenerated, never hand-edited. The code-size gate (`conda run -n nf-core python scripts/check_code_size.py`) passes at every task's end: split a module rather than raise the baseline.

## Review Focus

1. A genome stage over a mix of present, fetched and failed genomes, with one switched-off organism: level `warnings`, the failed names listed, no present genome fetched again, nothing fetched for the switched-off one, while its mapping is generated. (Task 2 tests.)
2. Dash's Scan Database running while `/v2` asks to run a stage (and the reverse, and `nanometa-prepare deploy`): the second is refused at once naming who runs; no wait. (Task 3 and Task 8 tests.)
3. Cancel while three genomes are being fetched: no fourth fetch starts, the job ends `cancelled` stating how many were fetched, and no partial FASTA is counted as present. (Task 4 test.)
4. Delete all after the cache changed between the confirmation and the request: refused with the new count, nothing deleted. (Task 8 test.)
5. A Preparation page opened from another computer: it reads, but Run, Cancel, delete, import and the override are refused, in `/v2` and in Dash. (Task 6 and Task 8 tests.)

---

## File Structure

- `nanometa_live/core/workflow/preparation_records.py` (create): `StageRecord`, levels, record sentences.
- `nanometa_live/core/workflow/preparation_state.py` (create): the installation lock and the records file.
- `nanometa_live/core/workflow/mobile_lab_preparer.py` (modify): stage entry points, cancel, F4, F5, D1.
- `nanometa_live/core/utils/genome_manager.py` (modify): written-then-renamed outputs where missing; cancel between batch items.
- `nanometa_live/core/taxonomy/live_mappings.py` (create): `load_live_mappings` moved from `app/callbacks/startup.py`.
- `nanometa_live/app/tabs/preparation_tab.py`, `preparation_helpers.py`, `app/layouts/preparation_layout.py`, `app/callbacks/startup.py` (modify): Dash on the stage entry points, the lock and the records; F6, F7, F11, F13, F14, D13.
- `nanometa_live/cli/prepare.py` (modify): `deploy` takes the lock and prints the records.
- `nanometa_live/viewmodels/preparation.py`, `preparation_texts.py` (create): the page view and its words.
- `nanometa_live/api/preparation.py`, `api/preparation_jobs.py`, `api/models/preparation.py` (create); `api/configuration.py` (modify: the folder browser's archive mode); `api/app.py`, `api/server.py` (modify: routes).
- `frontend/src/preparation/` (create); `router.tsx`, `shell/Navigation.tsx`, `api/queries.ts`, `api/keys.ts`, `api/events.ts`, `components/FolderDialog.tsx` (modify).
- `docs/parity/preparation.md`, `docs/audit/react-preparation-phase4e-2026-12-04.md` (create).

---

### Task 1: The Preparation checklist

**Files:** Create `docs/parity/preparation.md`; modify `docs/parity/README.md`.

- [ ] **Step 1:** List every Dash Preparation control and display from the inventory (sections 2a to 2c and 3; the Deployment wizard rows 34 to 37 and row 53 Regenerate mappings as well, marked for this plan only where D12 changes them; the export and import rows 38 to 52 belong to plan 4f and are not listed) as rows `PREP-NN` with the Dash source (file:function) and status `open`.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_parity_checklists.py`; expected PASS.
- [ ] **Step 3:** Commit `docs(parity): the Preparation checklist`.

### Task 2: Stage entry points and stage records

**Files:** Create `core/workflow/preparation_records.py`; modify `core/workflow/mobile_lab_preparer.py`. Test: `tests/test_preparation_stages.py`.

**Interfaces — Produces:**
- `StageLevel = Literal["done", "warnings", "failed", "skipped", "cancelled"]`.
- `@dataclass(frozen=True) class StageRecord: stage: str; level: StageLevel; sentence: str; details: Tuple[str, ...]; counts: Mapping[str, int]; finished_at: str` (ISO 8601) with `to_dict()` / `from_dict(data) -> StageRecord` (raises `ValueError` on an unknown stage or level).
- `genome_taxid_for_entry(entry: Mapping[str, Any]) -> Optional[int]` in `mobile_lab_preparer.py` (moved from `preparation_tab._genome_taxid_for_entry`; database taxid first, then NCBI taxid; Dash imports it from here).
- `MobileLabPreparer.run_stage(stage: PrepStage, *, skip_existing: bool = False, cancelled: Callable[[], bool] = lambda: False) -> StageRecord`.
- `MobileLabPreparer.run_all(*, skip_existing: bool = True, cancelled: Callable[[], bool] = lambda: False, on_record: Callable[[StageRecord], None] = lambda r: None) -> List[StageRecord]`.
- `prepare(skip_existing)` keeps its signature and builds `PreparationResult` from `run_all` (P1).

- [ ] **Step 1: Write the failing tests**
  - `test_every_stage_returns_a_record_with_a_known_level`.
  - `test_the_genome_stage_never_fetches_a_present_genome` (alone and in Run All, skip on and off; the fake manager's `download_genome` is not called for a present one).
  - `test_a_genome_stage_with_failures_reads_warnings_and_names_them` (2 fetched, 1 failed: level `warnings`, the failed name in `details`, `counts == {"fetched": 2, "failed": 1, "present": ...}`).
  - `test_switched_off_organisms_get_mappings_but_no_genome` (F5: `generate_mappings` receives every entry; `download_genome` never for the switched-off one).
  - `test_genomes_are_named_by_the_database_taxid_first` (F4: entry `taxid=1392, db_taxid=4005020`: fetched and checked as 4005020).
  - `test_the_blast_stage_never_rebuilds_a_complete_database`.
  - `test_run_alone_redoes_the_index_and_run_all_skips_it_when_asked`.
  - `test_a_failed_verify_or_index_stops_run_all` (later stages not run; their records absent).
  - `test_cancel_is_checked_between_stages_and_between_genomes` (cancel after the first genome: level `cancelled`, `counts["fetched"] == 1`).
  - `test_prepare_still_returns_the_cli_summary`.
  - `test_offline_the_genome_stage_fetches_nothing_and_says_what_is_missing`.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_preparation_stages.py`; expected FAIL.
- [ ] **Step 3:** Implement. Sentences in `preparation_records.py` (one function per stage outcome); the existing warning texts of `_run_download_genomes` become the `warnings` sentence. The private `_run_*` methods become the bodies of `run_stage`; nothing outside the class calls them after Task 6.
- [ ] **Step 4:** Run the file and `tests/test_mobile_lab_preparer.py tests/test_cli_prepare.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(prep): stage entry points that return true stage records`.

### Task 3: One preparation at a time, and the records file

**Files:** Create `core/workflow/preparation_state.py`. Test: `tests/test_preparation_state.py`.

**Interfaces — Produces:**
- `class PreparationBusy(Exception)`: `.holder: str` (`"v2"`, `"dash"`, `"cli"`), `.what: str`, `.sentence: str` (Python's words, e.g. "A preparation started from Dash is running (Download reference genomes). Wait for it to finish or cancel it there.").
- `preparation_lock(data_dir: Path, holder: str, what: str) -> ContextManager[None]`: non-blocking exclusive `flock` on `<data_dir>/preparation.lock`; writes `{holder, what, pid, started_at}` into the file while held; raises `PreparationBusy` (reading the holder's record) when held elsewhere.
- `current_holder(data_dir: Path) -> Optional[Tuple[str, str]]` (non-blocking probe, for the view's "what is running").
- `read_records(project_state: Path) -> Dict[str, StageRecord]` (an unreadable file reads as no records and is logged once).
- `write_record(project_state: Path, record: StageRecord) -> None` (atomic; keeps the other stages' records).

- [ ] **Step 1: Write the failing tests**
  - `test_a_second_holder_is_refused_at_once_with_who_holds_it` (a `multiprocessing` child holds it as `dash`; the parent's `preparation_lock(..., "v2", ...)` raises within 0.5 s with `holder == "dash"`).
  - `test_the_lock_is_released_when_the_block_raises`.
  - `test_the_lock_is_installation_wide` (two different `project_state` folders, one `data_dir`: the second is refused).
  - `test_records_survive_a_reread_and_keep_other_stages`.
  - `test_an_unreadable_records_file_reads_as_none`.
  - `test_a_failed_records_write_leaves_the_file_as_it_was` (patch `os.replace` to raise).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; `core/` only, no pydantic, no `api/` import.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5:** Commit `feat(prep): one preparation at a time per installation, and the last stage records`.

### Task 4: Outputs that are complete or absent, and cancel inside genome batches

**Files:** Modify `core/utils/genome_manager.py` (and `core/taxonomy/taxid_mapping.py` if a writer there is not atomic). Test: `tests/test_preparation_outputs_atomic.py`.

**Interfaces — Produces:** `GenomeDownloadManager.download_genomes_batch(..., cancelled: Callable[[], bool] = lambda: False)` and `build_blast_dbs_batch(..., cancelled=...)`: no new item starts once `cancelled()` is true; items in progress finish or time out.

- [ ] **Step 1:** Audit every writer of a genome FASTA, a BLAST database set, `{db_hash}_index.json`, `{db_hash}_mappings.json` and the genome metadata; record in the task report which already write-then-rename. Write the failing tests for the others:
  - `test_an_interrupted_genome_write_leaves_no_genome` (raise inside the copy from the temporary folder: `has_genome` is False, no file at the final path).
  - `test_an_interrupted_blast_build_leaves_no_database` (makeblastdb stub that writes one file and fails: `has_blast_db` False, no partial set in `blast/`; build into a temporary folder in `blast/`, rename the folder or each file only when all are present).
  - `test_an_interrupted_mapping_write_leaves_the_previous_file`.
  - `test_a_cancel_starts_no_new_fetch` (three workers, a slow fake fetch, cancel after the first completes: at most three fetches ever started; Review Focus 3).
- [ ] **Step 2:** Run; expected FAIL for the writers that are not atomic.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the file and `tests/test_genome_manager_*.py tests/test_blast_db_prep_*.py tests/test_genome_fasta_validation.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(genomes): outputs are complete or absent; a cancel starts no new fetch`.

### Task 5: The live-mappings loader in core; the app's state follows a job

**Files:** Create `core/taxonomy/live_mappings.py`; modify `app/callbacks/startup.py` (import from it), `core/utils/genome_manager.py` (a `reload_after_change()` if `reload_metadata` is not enough). Test: `tests/test_live_mappings_follow_the_file.py` (moved imports), `tests/test_preparation_state_follows.py`.

**Interfaces — Produces:** `live_mappings.load_live_mappings(kraken_db: str, prior_info: Optional[dict] = None)`, `NO_MAPPINGS`, `forget_loaded_mappings()` (same behaviour as today's in `startup.py`; `startup` re-exports nothing, its callers import from core); `after_preparation(config: Mapping[str, Any]) -> None` in the same module: loads the mappings (`load_live_mappings`) and reloads the genome manager's metadata, called in the main process at the end of every `/v2` job and every Dash finalize of a preparation action.

- [ ] **Step 1: Write the failing tests**: `test_after_preparation_makes_a_new_mapping_file_live`, `test_after_preparation_reloads_the_genome_list`, `test_the_loader_imports_no_dash` (importing `core.taxonomy.live_mappings` in a fresh interpreter does not import `dash`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; move the module globals and the lock with the function.
- [ ] **Step 4:** Run the two files and `tests/test_process_memos_per_tab.py tests/test_import_adopts_mappings.py tests/test_dash_refuses_remote_changes.py`; expected PASS.
- [ ] **Step 5:** Commit `refactor(prep): the live-mappings loader in core; the app's state follows a preparation`.

### Task 6: Dash's Run Preparation, wizard and Regenerate on the stage entry points

**Files:** Modify `app/tabs/preparation_tab.py`, `preparation_helpers.py`, `app/layouts/preparation_layout.py`, `cli/prepare.py`. Test: `tests/test_preparation_dash_records.py`.

- [ ] **Step 1: Write the failing tests**
  - `test_run_preparation_takes_the_lock_and_writes_records` (the worker, unwrapped, with a fake preparer).
  - `test_a_busy_lock_is_stated_not_waited_for` (holder `v2`: the worker returns the sentence of `PreparationBusy`).
  - `test_the_result_banner_renders_the_records` (F7: a `warnings` record is amber with its sentence, never green).
  - `test_the_wizard_steps_use_the_records` (steps 2 to 6 call `run_stage`; a failed download step is not green; Run All's summary is not "All 8 steps completed" after a `warnings` record).
  - `test_regenerate_mappings_uses_the_stage_entry_points`.
  - `test_the_run_preparation_card_names_all_eight_stages` (F13).
  - `test_every_preparation_cancel_refuses_a_page_from_another_machine` (F11: the cancel inputs of `run_preparation`, `run_rescan`, `download_missing_genomes`, `build_missing_blast_dbs`, `run_all_wizard_steps`, `run_wizard_step`: a gate in the main process refuses before the cancel reaches the worker; Review Focus 5 for Dash).
  - `test_the_cli_deploy_takes_the_lock_and_prints_the_records`.
  - `test_no_module_calls_a_private_stage_method` (AST scan: `_run_` + a `PrepStage` value called outside `mobile_lab_preparer.py`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Dash keeps its layout and words except the card sentence of F13 and the record sentences. Each finalize (or the main-process callback following a worker's Store) calls `after_preparation`.
- [ ] **Step 4:** Run the file and `tests/test_preparation_tab_helpers.py tests/test_preparation_helpers.py tests/test_wizard_run_all.py tests/test_wizard_ready_claim.py tests/test_background_callback_contract.py tests/test_dash_refuses_remote_changes.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(dash): preparation through the stage entry points, the lock and true results`.

### Task 7: Dash's genome cards: F6, F14, D13; the page view and the read route

**Files:** Modify `app/tabs/preparation_tab.py`; create `viewmodels/preparation.py`, `viewmodels/preparation_texts.py`, `api/models/preparation.py`, `api/preparation.py`; modify `api/app.py`. Test: `tests/test_viewmodels_preparation.py`, `tests/test_api_preparation.py`, `tests/test_preparation_dash_genomes.py`.

**Interfaces — Produces:**
- `gather_preparation(*, config: Mapping[str, Any], status: Mapping[str, Any], page: int = 1, show: str = "missing") -> PreparationView` (never raises; `error` state naming the exception type): `stages` (each: stage, label, last record or None, on-disk fact sentence), `database` (path's folder name only, profile, override, coverage warnings, mapping counts), `genomes` (counts present/missing/blast/size, one page of 25 of the chosen list with each row's name, genome taxid, source, BLAST present, size), `tools`, `offline`, `running` (`current_holder`), `delete_all` (`{count, outside_watchlist}`, F6), `delete_refused` (sentence or None, D13).
- `GET /api/v1/preparation?page=&show=` (readable from another computer; no path).
- `delete_all_sentence(count, outside) -> str` and `delete_refusal(status) -> Optional[str]` in `preparation_texts.py`, used by Dash's dialog and the view.

- [ ] **Step 1: Write the failing tests**
  - `test_the_view_names_no_path` and `test_a_malformed_query_is_never_an_error`.
  - `test_the_view_counts_switched_on_organisms_by_their_genome_taxid` (F4, F5).
  - `test_delete_all_states_what_it_deletes` (F6: 5 in the cache, 2 outside the switched-on watchlist).
  - `test_delete_is_refused_during_a_run` (D13; also Dash's delete and Remove All: the callbacks return the refusal and delete nothing).
  - `test_genome_counts_follow_a_scan_and_a_database_switch` (F14: Dash's `update_genome_stats` takes `taxmap-rescan-complete` and the database path as Inputs).
  - `test_the_route_adds_nothing_to_the_tick`, `test_one_snapshot_per_response`, `test_the_route_answers_within_200_ms_at_129_entries`, `test_the_payload_at_129_entries_is_within_64_kb`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate `docs/api/openapi-v1.json` (`scripts/dump_openapi.py`) and fixtures (`scripts/dump_api_fixtures.py`) with cases default, running, offline, empty, error.
- [ ] **Step 4:** Run the files and `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): the Preparation view; Dash's genome cards state what they delete`.

### Task 8: The write routes and the jobs

**Files:** Create `api/preparation_jobs.py`; modify `api/preparation.py`, `api/models/preparation.py`, `api/configuration.py` (archive mode of the folder browser), `api/app.py`. Test: `tests/test_api_preparation_writes.py`.

**Interfaces — Produces** (all `require_write`; 202 with a job, 200, or 409 `PreparationRefusal {code, title, detail}`; codes `busy`, `offline`, `running`, `count_changed`, `invalid`, `unknown_genome`, `not_saved`):
- `POST /preparation/run` `{stage: <PrepStage value> | "all", skip_existing: bool}` → job `preparation`.
- `POST /preparation/genomes/download` `{genome_taxid}` → job `genome_download`.
- `DELETE /preparation/genomes/{genome_taxid}`; `DELETE /preparation/genomes?count=N`.
- `POST /preparation/genomes/import` `{kind: "folder" | "archive", path}` and `POST /preparation/genomes/import-mapped` `{files: [{name, taxid}]}` → job `genome_import`.
- `PUT /preparation/profile-override` `{taxids_are_ncbi, nomenclature}`; `DELETE /preparation/profile-override`.
- `POST /preparation/readiness-check` (submits the readiness service with the configuration service's configuration and the live watchlist).
- `GET /config/folders?mode=archive` lists folders and the archive files of D6 (loopback-only, as today).

- [ ] **Step 1: Write the failing tests**
  - `test_every_write_route_takes_the_guard` and `test_a_lan_peer_changes_nothing` (Review Focus 5).
  - `test_a_malformed_body_is_a_refusal_never_422`; `test_write_routes_answer_within_200_ms`.
  - `test_a_run_while_dash_holds_the_lock_is_refused_naming_dash` (Review Focus 2).
  - `test_a_job_takes_the_lock_and_writes_records`; `test_the_job_calls_after_preparation`.
  - `test_cancel_ends_the_job_cancelled_and_releases_the_lock`.
  - `test_download_is_refused_offline_before_a_job`.
  - `test_delete_all_with_a_stale_count_is_refused_with_the_new_count` (Review Focus 4).
  - `test_a_job_outcome_names_no_path`.
  - `test_an_import_path_outside_the_folders_listed_is_refused` (`invalid`; the path must exist and be a folder, or a file with an accepted extension).
  - `test_the_override_saves_and_clears_and_reaches_the_live_profile`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the OpenAPI snapshot and fixtures (refusals, job started, outcomes).
- [ ] **Step 4:** Run the file, `tests/test_write_guard.py tests/test_jobs.py tests/test_api_configuration.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): preparation runs, genome downloads, deletes, imports and the override`.

### Task 9: The Preparation page: readiness, the Prepare sequence and the database

**Files:** Create `frontend/src/preparation/PreparationPage.tsx`, `StageList.tsx`, `DatabaseSection.tsx`, `ReadinessList.tsx`, `words.ts`, tests beside them; modify `router.tsx` (route `/preparation`), `shell/Navigation.tsx`, `api/queries.ts`, `api/keys.ts`, `api/events.ts` (`job.done` and `config.changed` invalidate the Preparation view and the Watchlist view), `frontend/scripts/check-bundle-size.mjs` (route budget 20 kB gzip).

- [ ] **Step 1: Write the failing tests** (vitest, the repo's fetch mock):
  - "the Preparation link opens the page and keeps the selected sample".
  - "each stage shows its last record's level and sentence; a warnings record is never drawn as done".
  - "Run sends the stage; Run All sends skip_existing from the checkbox, on by default".
  - "a running job shows progress and Cancel; a busy refusal names who runs and offers no Cancel".
  - "the database section shows the profile, the coverage warnings, and saves or clears the override".
  - "the readiness rows' Fix links go to their stage; the database row links to the Configuration page".
  - "Check Everything submits and the rows refetch".
  - "the page refetches every 10 s while visible, and on job.done" (Dash-made changes reach `/v2`, D10).
  - "a 403 offers Reload only when reload is true".
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run src/preparation`; expected FAIL.
- [ ] **Step 3:** Implement. Words cited to `app/layouts/preparation_layout.py` and `app/tabs/preparation_tab.py`; every sentence about the data from the API; the job follow held in the shell (as `WatchlistTasksProvider`), taken up from `GET /jobs` when the page opens.
- [ ] **Step 4:** Run the files, then `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, `lint`, `typecheck`, `build`, `size`, `check:api`, and `conda run -n nf-core python -m pytest -q tests/test_frontend_words_match_dash.py tests/test_frontend_contract.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): the Preparation page`.

### Task 10: The Preparation page: genomes and genome import

**Files:** Create `frontend/src/preparation/GenomeSection.tsx`, `ImportGenomes.tsx`, tests beside them; modify `PreparationPage.tsx`, `words.ts`, `components/FolderDialog.tsx` (archive mode).

- [ ] **Step 1: Write the failing tests**
  - "counts and one page of the missing or present list come from the response; paging is sent to the server".
  - "a row's Download starts a job; offline states why and starts none".
  - "Delete one asks for confirmation; Delete all states what it deletes and sends the count it showed; a count_changed refusal shows the new count".
  - "delete controls state the refusal while a run is active".
  - "Import from a folder and from an archive use the folder browser; unrecognised files are listed with a taxid field and Import Mapped sends them".
  - "the Watchlist page's Genome/BLAST column refetches after a genome job" (F14 in `/v2`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same gates as Task 9 Step 4.
- [ ] **Step 5:** Commit `feat(frontend): reference genomes and genome import`.

### Task 11: Browser tests at the exit

**Files:** Create `tests/e2e/test_v2_preparation.py` (fakes for the genome fetch, makeblastdb and the database index; no network).

- [ ] **Step 1: Write the tests** (`NANOMETA_E2E=1`):
  - `test_run_all_from_v2_reaches_the_watchlist_and_dash` (records shown in `/v2` and in Dash's banner; the Watchlist page's In Database and Genome/BLAST columns follow).
  - `test_cancel_during_the_genome_stage` (Review Focus 3 end to end).
  - `test_v2_and_dash_refuse_each_other_while_one_runs` (Review Focus 2).
  - `test_delete_all_with_a_changed_cache` (Review Focus 4).
  - `test_a_lan_peer_changes_nothing` (every write route and Dash's Run and Cancel; the records file and the genome cache unchanged).
  - `test_the_129_entry_page_is_within_budgets` (DOM at most 3,000 elements; `GET /preparation` at most 64 kB).
  - `test_the_preparation_page_has_no_axe_violations_in_both_schemes`.
- [ ] **Step 2:** Run `NANOMETA_E2E=1 conda run -n nf-core python -m pytest -q tests/e2e/test_v2_preparation.py`; expected PASS (each test fails on the parent commit of Task 9, checked once and recorded in the report).
- [ ] **Step 3:** Commit `test(e2e): preparation from /v2`.

### Task 12: Documentation, the completed checklist, measurements

**Files:** `docs/parity/preparation.md` (every row ported, ported with correction, or not ported with its reason; the Test Download row not ported, D8), create `docs/audit/react-preparation-phase4e-2026-12-04.md`, modify CLAUDE.md (a "Preparation" section: stage records, the installation lock, the records file, outputs complete or absent, the live state following a job; "API and state hub": the routes and job kinds; "Known limits of Phase 4e"; the plan 4d limit on the Watchlist page's In Database and Genome/BLAST columns closed), `docs/api-reference.md`, `docs/developer-guide.md`, `docs/user-guide.md`, `docs/OPERATOR_GUIDE.md` (`nanometa-prepare deploy` and the lock), the test count.

- [ ] **Step 1:** Write the docs; measure and record: `GET /preparation` time and size at 129 entries; a write route's answer time; the time from Cancel to the job's end during the genome stage with the fake fetch.
- [ ] **Step 2:** Run the full suite `conda run -n nf-core python -m pytest -q -p no:cacheprovider`, `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, lint, typecheck, build, size, the code-size gate, and `NANOMETA_E2E=1` for `tests/e2e/test_v2_preparation.py tests/e2e/test_v2_watchlist.py tests/e2e/test_v2_configuration.py`; record each result in the note.
- [ ] **Step 3:** Commit `docs: plan 4e (preparation)`.
