# React Migration Phase 4f (Deployment) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Deployment page at `/v2/deployment` that exports, verifies and imports an
offline bundle as server jobs in the app's process, with bundles that are complete or
absent, an import the running app takes on at once, and Dash's Deploy Offline wizard
removed.

**Architecture:** As plans 4a to 4e.
- **The engine** (`core/workflow/bundle_manager.py`) writes the archive under a
  temporary name, refuses an existing file unless asked, checks a cancel callable
  between steps and ends a running child process on cancel; the import reports
  progress, accepts a cancel until its first write, and leaves a marker while it writes.
- **The adoption** of an imported bundle (offline mode, watchlist, mappings,
  configuration, stage records, the app's state) moves into one core module that the
  `/v2` job and Dash's finalize both call.
- **Routes** under `/api/v1/deployment`; jobs on the existing `JobManager` under the
  installation's preparation lock; **React** page `frontend/src/deployment/`.

**Tech Stack:** As plan 4e. No new Python or npm dependency.

**Spec:** `docs/superpowers/specs/2026-12-09-react-migration-phase4f-deployment-design.md`
(approved by the project owner on 2026-12-09). Decision numbers below (decision 1 to 16)
and defect names (D1 to D6) are the design's.

Other sources: CLAUDE.md "Offline Deployment" (bundle invariants that stay unchanged),
"Preparation" (the lock, records, `after_preparation`), "API and state hub" (write
guard, jobs, C14, the 4c path rule); the plan 4e note
`docs/audit/react-preparation-phase4e-2026-12-04.md`.

**Planning ruling P1.** The `needs_confirmation` step of decision 2 is the export job's
first phase, not a separate request: the readiness check can take seconds
(`nextflow -version`, `docker info`), and a write route must answer within 200 ms. A
job whose warnings were not all accepted ends `done` without writing anything; its
detail (loopback) lists the warnings, and "Export anyway" submits a new job with
`accept_warnings`. Cost if wrong: one extra job per confirmed export.

**Planning ruling P2.** The command line's `import` refuses during an analysis only
when it can see one: with `--config`, it reads `BackendManager.read_orphan_run` for the
configuration's results folder (a live run of a GUI or of an earlier session). Without
`--config` it checks nothing and its help says so. Cost if wrong: a scripted import
beside a GUI run on another project's results folder is not refused.

## Global Constraints

- Job kinds `bundle_export` (cancellable), `bundle_verify` (cancellable), `bundle_import` (cancellable until its first write into the installation); one deployment job at a time (`busy`).
- Export and import take the preparation lock (`preparation_lock(data_dir, holder, what)`; holders `v2`, `dash`, `cli`; `what` `"Export bundle"` / `"Import bundle"`); verify takes none; a busy lock refuses at once with `busy_sentence`. The lock is not held during the export's readiness check (decision 3).
- The archive is written as `.<name>.<random>.partial` in the destination folder, fsynced, renamed over `<name>` only after `tarfile` closed it without error; any failure or cancel removes the partial file (decision 5).
- An existing destination file is refused (`exists`) unless `replace` is true (decision 6). A file name is a plain name ending `.tar.gz`, with no separator and no leading dot; folders must be absolute.
- Import marker `<data_dir>/.bundle-import-in-progress.json` `{bundle, started_at, holder}` written atomically before the import's first write, removed after its last (decision 15).
- Import is refused while a run is active or starting or an on-demand validation runs (the reading of `delete_refusal`), checked by the route and again when the job holds the lock (decision 14).
- Cancel ends a running child process with SIGTERM, then SIGKILL after `CHILD_GRACE_S = 10` seconds.
- Import preflight: free space at the installation at least three times the bundle size (Dash's rule).
- Job outcomes name no path; `GET /deployment/jobs/{job_id}` (`require_local_read`) returns the detail (decision 8).
- Bundle picker lists `.tar.gz` and `.tgz` only (`mode=bundle` of `/config/folders`).
- Defaults: export folder `~/Downloads` when it exists, else the home folder; file name `mobile_lab_bundle.tar.gz`; Kraken2 database the configuration's `kraken_db`.
- C14: a page from another computer changes nothing (API `require_write`; Dash `remote_refusal` and the background-job refusal).
- Words decided in Python and sent as data; React's fixed words reproduce Dash under `// dash: <file>`; modest scientific language.
- `core/` modules this plan creates or changes import no pydantic and no `api/` module (Dash and the command line import them).
- The OpenAPI snapshot, `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` are regenerated, never hand-edited. The code-size gate (`conda run -n nf-core python scripts/check_code_size.py`) passes at every task's end: split a module rather than raise the baseline.

## Review Focus

1. Cancel during a container pull or the conda pre-warm: the child process is ended (no `docker`/`nextflow` process left), no `.partial` file and no file under the bundle's name remain, the staging folder is gone. (Task 2 test `test_cancel_ends_the_running_child_and_leaves_nothing`.)
2. A destination that fills up while the archive is written, with `replace` set over an existing bundle: the partial file is removed and the existing bundle is unchanged. (Task 2 test `test_a_full_disk_keeps_the_existing_bundle`.)
3. An import whose copy fails partway (raise inside the copy loop, or a process killed): the marker stays, readiness has a CRITICAL "Bundle Import" row, the Deployment view states it; the next complete import removes it. (Task 3 tests.)
4. An analysis started between the import route's check and the job taking the lock: the job refuses with the `running` sentence and writes nothing. (Task 7 test `test_an_analysis_started_after_the_route_check_stops_the_import`.)
5. Readiness warnings that change between the confirmation and "Export anyway": nothing is written and the job's detail lists the new warning. (Task 7 test `test_a_new_warning_after_the_confirmation_exports_nothing`.)

---

## File Structure

- `nanometa_live/core/workflow/bundle_manager.py` (modify): atomic archive, `replace`, cancel, child processes, import progress, cancel and marker.
- `nanometa_live/core/workflow/bundle_children.py` (create): `run_child` (a cancellable `subprocess.run` replacement) and `BundleCancelled`; split out so `bundle_manager.py` does not grow.
- `nanometa_live/core/workflow/bundle_import_marker.py` (create): the marker file.
- `nanometa_live/core/workflow/bundle_adoption.py` (create): the adoption of an imported bundle (moved from `app/tabs/preparation_tab.py`) and the import records.
- `nanometa_live/core/workflow/readiness_checker.py` (modify): the "Bundle Import" row.
- `nanometa_live/viewmodels/deployment.py`, `deployment_texts.py` (create): the page view and its words, the import refusal.
- `nanometa_live/viewmodels/configuration_folders.py` (modify): `mode=bundle`.
- `nanometa_live/api/deployment.py`, `api/deployment_jobs.py`, `api/models/deployment.py` (create); `api/app.py`, `api/configuration.py` (modify).
- `nanometa_live/app/tabs/preparation_tab.py`, `preparation_helpers.py`, `app/layouts/preparation_layout.py`, `app/layouts/deployment_layout.py` (modify): the lock, the refusal, Replace, the shared adoption, the wizard removed.
- `nanometa_live/cli/prepare.py` (modify): `export` and `import` take the lock; `import` refuses during a visible run (P2).
- `frontend/src/deployment/` (create); `router.tsx`, `shell/Navigation.tsx`, `api/queries.ts`, `api/keys.ts`, `api/jobKinds.ts`, `components/FolderDialog.tsx` (modify).
- `docs/parity/deployment.md`, `docs/audit/react-deployment-phase4f-2026-12-09.md` (create).

---

### Task 1: The Deployment checklist

**Files:** Create `docs/parity/deployment.md`; modify `docs/parity/README.md`.

- [ ] **Step 1:** List every Dash Deployment control and display (`app/layouts/preparation_layout.py`: `build_export_bundle_card`, `build_import_bundle_card`, `_build_platform_banner`, `_build_containerization_radio`, `_build_prewarm_toggle`, `_build_target_platform_select`, `_build_export_force_area`, `_build_import_path_inputs`, `_create_deploy_wizard_card`; callbacks in `app/tabs/preparation_tab.py` and renderers in `preparation_helpers.py`) as rows `DEP-NN` with the Dash source (file:function) and status `open`; the wizard's rows read `removed (owner, 2026-12-09)`.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_parity_checklists.py`; expected PASS.
- [ ] **Step 3:** Commit `docs(parity): the Deployment checklist`.

### Task 2: An export that is complete or absent, and cancellable

**Files:** Create `core/workflow/bundle_children.py`; modify `core/workflow/bundle_manager.py`. Test: `tests/test_bundle_export_atomic.py`.

**Interfaces — Produces:**
- `class BundleCancelled(Exception)` and `class BundleExists(Exception)` (`.path: Path`) in `bundle_children.py`; `bundle_manager` re-exports both.
- `run_child(cmd: Sequence[str], *, timeout: float, cancelled: Callable[[], bool] = lambda: False, **popen_kwargs) -> subprocess.CompletedProcess`: same result and `TimeoutExpired`/`CalledProcessError` behaviour as `subprocess.run(..., check=popen_kwargs.pop("check", False))`; polls `cancelled()` every 0.5 s; on cancel sends SIGTERM, waits `CHILD_GRACE_S = 10`, then SIGKILL, and raises `BundleCancelled`.
- `BundleManager.export_bundle(..., progress_cb=None, cancelled: Callable[[], bool] = lambda: False, replace: bool = False) -> ExportResult`: raises `BundleExists` before any work when the output exists and `replace` is false; raises `BundleCancelled` on cancel; writes the archive per the Global Constraints.

- [ ] **Step 1: Write the failing tests**
  - `test_the_archive_appears_only_when_complete` (patch `tarfile.TarFile.add` to raise after the first entry: no file at the output path, no `.partial` left).
  - `test_an_existing_bundle_is_refused_unless_replace` (`BundleExists` with no staging done; with `replace=True` the file is replaced).
  - `test_a_full_disk_keeps_the_existing_bundle` (Review Focus 2: `replace=True`, raise `OSError(ENOSPC)` while writing: the old file's bytes unchanged, no `.partial`).
  - `test_cancel_between_steps_raises_and_leaves_nothing` (cancel after the staging message: `BundleCancelled`, no output, no `.partial`).
  - `test_cancel_is_checked_while_the_archive_is_written` (cancel after the third tar member: same).
  - `test_cancel_ends_the_running_child_and_leaves_nothing` (Review Focus 1: `run_child` on `sleep 60` with cancel after 1 s: returns within 2 s by SIGTERM; a child that ignores SIGTERM (`trap '' TERM; sleep 60`) is killed after the grace, patched to 0.5 s).
  - `test_run_child_behaves_like_subprocess_run` (exit code, captured output, `TimeoutExpired`).
  - `test_every_child_process_of_the_export_goes_through_run_child` (AST scan of `bundle_manager.py`: no `subprocess.run` / `Popen` call at the container pull, save, apptainer pull and pre-warm sites; the version probes may stay).
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_bundle_export_atomic.py`; expected FAIL.
- [ ] **Step 3:** Implement. Cancel is checked between staging steps, per container image, per pre-warm scenario, in the tar `filter` (called once per member), and before the rename. The child-process sites use `run_child` with `cancelled`.
- [ ] **Step 4:** Run the file and `tests/test_bundle_manager.py tests/test_prewarm_scenarios.py tests/test_deployment_gui_fixes.py tests/test_cli_prepare.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(bundle): an export is complete or absent, refuses an existing file and can be cancelled`.

### Task 3: An import that reports, cancels before it writes, and leaves a marker

**Files:** Create `core/workflow/bundle_import_marker.py`; modify `core/workflow/bundle_manager.py`, `core/workflow/readiness_checker.py`. Test: `tests/test_bundle_import_marker.py`.

**Interfaces — Produces:**
- `MARKER_NAME = ".bundle-import-in-progress.json"`; `write_marker(data_dir: Path, bundle_name: str, holder: str) -> None` (atomic); `clear_marker(data_dir: Path) -> None`; `read_marker(data_dir: Path) -> Optional[ImportMarker]`, `@dataclass(frozen=True) ImportMarker: bundle: str; started_at: str; holder: str` (an unreadable marker reads as `ImportMarker(bundle="unknown", ...)`, never None: its presence is the fact).
- `interrupted_import(data_dir: Path) -> Optional[ImportMarker]`: the marker when present and the preparation lock is not held with `what == "Import bundle"` (`current_holder`).
- `BundleManager.import_bundle(..., progress_cb=None, cancelled: Callable[[], bool] = lambda: False, holder: str = "cli") -> Dict[str, Any]`: progress messages for extraction, checks, copy, re-verify; cancel checked per extracted member (wrapping `tarfile.data_filter`) and before the first write, raising `BundleCancelled`; from the first write (`_restore_mappings`) cancel is ignored and the progress reads `COPY_NOT_CANCELLABLE = "Copying into this installation; this step cannot be cancelled."`; the marker is written before the first write and cleared only when the copy finished and the post-copy checksum pass found no mismatch; a copy that raised or a re-verify that found a mismatch leaves it.
- Readiness check "Bundle Import" (`ReadinessChecker._check_bundle_import`): CRITICAL, failed, message `"An import of <bundle> started at <time> stopped partway; import the bundle again."` when `interrupted_import` answers; not listed otherwise.

- [ ] **Step 1: Write the failing tests**
  - `test_a_copy_that_fails_leaves_the_marker` (raise inside the copy loop: marker present; Review Focus 3).
  - `test_a_complete_import_removes_the_marker` (also one that found a marker from an earlier interrupted import).
  - `test_a_cancel_before_the_first_write_writes_nothing` (no marker, nothing under the home folder but what was there).
  - `test_a_cancel_after_the_first_write_is_ignored_and_the_import_completes`.
  - `test_the_import_reports_its_steps` (progress texts in order, the copy text equal to `COPY_NOT_CANCELLABLE`).
  - `test_readiness_states_an_interrupted_import` and `test_an_import_in_progress_is_not_interrupted` (lock held with `what="Import bundle"`: no row).
  - `test_an_unreadable_marker_is_still_stated`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Add the check name to the readiness Fix-link list the frontend reads (`tests/test_preparation_fix_links.py` names it; its Fix link opens `/deployment`).
- [ ] **Step 4:** Run the file and `tests/test_bundle_manager.py tests/test_readiness_checker*.py tests/test_preparation_fix_links.py tests/test_import_adopts_mappings.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(bundle): an import reports, cancels only before it writes, and an interrupted one is stated`.

### Task 4: One adoption of an imported bundle; Dash and the command line take the lock and the refusal

**Files:** Create `core/workflow/bundle_adoption.py`, `viewmodels/deployment_texts.py`; modify `app/tabs/preparation_tab.py`, `app/tabs/preparation_helpers.py`, `app/layouts/preparation_layout.py`, `cli/prepare.py`, `viewmodels/preparation_texts.py`. Test: `tests/test_bundle_adoption.py`, `tests/test_deployment_dash.py`.

**Interfaces — Produces:**
- `@dataclass(frozen=True) AdoptionNote: sentence: str; level: Literal["info", "warning", "danger"]`.
- `adopt_imported_bundle(result: Mapping[str, Any], config_service, *, holder: str) -> List[AdoptionNote]` in `bundle_adoption.py` (never raises; a failure is a `danger` note naming the exception type): in this order `_init_offline_mode(True)` (imported lazily from `app.app`, as `config_service` does), the watchlist (`_adopt_bundle_watchlist`, moved), the mappings (`_adopt_bundle_mappings`, moved), `config_service.adopt_import(imported_config, source_name)` (a refusal is a note), the import records (below), `live_mappings.after_preparation(config_service.effective_config({}))`. Returns `[]` when `result["success"]` is false.
- `record_imported_index(project_state: Path, manifest: Mapping[str, Any]) -> None`: writes `build_index` and `generate_mappings` records, level `done`, sentence `IMPORTED_RECORD = "Imported from a bundle built on {date}."` (`manifest["creation_date"]`, else "an unknown date"), only when the result has no `db_hash_mismatch` and the mappings folder holds the configured database's `<db_hash>_mappings.json` (decision 16).
- `import_refusal(status: Optional[Mapping[str, Any]]) -> Optional[str]` in `deployment_texts.py`: the reading of `delete_refusal` with the import's sentences (`IMPORT_DURING_RUN`, `IMPORT_DURING_START`, `IMPORT_DURING_ON_DEMAND`); `delete_refusal` and it share one private helper `activity_refusal(status, sentences)` in `preparation_texts.py`.

- [ ] **Step 1: Write the failing tests**
  - `test_adoption_runs_in_order_and_states_each_step` (fakes for the service, watchlist service and offline init; a refused `adopt_import` is a note and the later steps still run).
  - `test_adoption_writes_the_import_records_only_without_a_mismatch`.
  - `test_the_import_records_move_the_records_file` (the Dash follow gate's stamp changes; decision 16).
  - `test_dash_finalize_uses_the_shared_adoption` (the callback unwrapped; it renders the notes).
  - `test_dash_export_force_export_and_import_take_the_lock` (holder `v2` busy: the worker returns `busy_sentence`, `BundleManager` not called).
  - `test_dash_import_is_refused_during_a_run` (backend status running: refusal rendered, `import_bundle` not called).
  - `test_dash_export_states_an_existing_file_and_replaces_when_ticked` (new checkbox `bundle-export-replace`).
  - `test_the_cli_export_and_import_take_the_lock` and `test_the_cli_import_refuses_a_visible_run` (P2).
  - `test_no_dash_module_defines_the_adoption` (`_adopt_bundle_watchlist`, `_adopt_bundle_mappings` absent from `app/`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Dash's finalize keeps its outputs (`import-result`, `app-config`, `config-version`) and renders each note as an Alert below the result.
- [ ] **Step 4:** Run the files and `tests/test_import_adopts_mappings.py tests/test_deployment_gui_fixes.py tests/test_bundle_manager.py tests/test_cli_prepare.py tests/test_dash_refuses_remote_changes.py tests/test_background_callback_contract.py tests/test_preparation_texts*.py`; expected PASS.
- [ ] **Step 5:** Commit `refactor(bundle): one adoption of an imported bundle; Dash and the command line take the lock`.

### Task 5: Dash's Deploy Offline wizard removed

**Files:** Modify `app/layouts/deployment_layout.py`, `app/layouts/preparation_layout.py`, `app/tabs/preparation_tab.py`, `app/tabs/preparation_helpers.py`, `app/utils/remote_gate.py` (if it lists the wizard), `core/workflow/preparation_runs.py`, the tests that name the wizard; delete `tests/test_wizard_run_all.py`, `tests/test_wizard_ready_claim.py`.

- [ ] **Step 1:** Remove the wizard (decision 13 lists the parts). In `preparation_runs.py` keep re-entrancy only if another caller nests the lock (search `preparation_lock` and `run_stages` callers); otherwise drop it and its R7 note. The Deployment tab's description no longer mentions the wizard and says: "Prepare this machine on the Watchlist & Preparation tab (Run Preparation), then export a bundle here."
- [ ] **Step 2:** In each remaining test file that names the wizard (`tests/test_dash_refuses_remote_changes.py`, `tests/test_navigation_callbacks.py` only if it concerns this wizard, `tests/test_deployment_gui_fixes.py`, `tests/test_genome_download_unknown_status.py`, `tests/test_preparation_dash_records.py`, `tests/test_preparation_helpers.py`), remove the wizard cases and keep every other case; list each removed test name in the task report with the reason, and map any non-wizard assertion it held to a surviving test.
- [ ] **Step 3:** Add `test_the_wizard_is_gone` to `tests/test_deployment_dash.py` (no component id starting `wizard-` in `create_deployment_layout()`; no callback in `app.callback_map` with a `wizard-` output; `_execute_wizard_step` not importable).
- [ ] **Step 4:** Run `conda run -n nf-core python -m pytest -q tests/test_deployment_dash.py tests/test_dash_refuses_remote_changes.py tests/test_background_callback_contract.py tests/test_preparation_dash_records.py tests/test_preparation_helpers.py tests/test_deployment_gui_fixes.py tests/test_navigation_callbacks.py`; expected PASS. Run the smoke-test-app skill's tab check on the Deployment and Watchlist & Preparation tabs: no callback 500, clean console.
- [ ] **Step 5:** Commit `feat(dash): remove the Deploy Offline wizard (owner, 2026-12-09)`.

### Task 6: The Deployment view and its read routes

**Files:** Create `viewmodels/deployment.py`, `api/models/deployment.py`, `api/deployment.py`; modify `viewmodels/deployment_texts.py`, `viewmodels/configuration_folders.py`, `api/configuration.py`, `api/app.py`. Test: `tests/test_viewmodels_deployment.py`, `tests/test_api_deployment.py`.

**Interfaces — Produces:**
- `gather_deployment(*, config: Mapping[str, Any], status: Mapping[str, Any]) -> DeploymentView` (never raises; `error` state naming the exception type): `engines` (for `conda`, `docker`, `singularity`: available (`_detect_engine_availability`), the platform sentence for this machine (from `adapt_platform_banner`, moved to `deployment_texts.platform_sentence(engine, system, machine)`), whether pre-warm and target platform apply), `target_platforms` (the select's choices), `running` (`current_holder` when its `what` is an export or import), `interrupted` (`ImportMarker` fields, bundle name only), `import_refused` (`import_refusal(status)`), `export_during_run` (`EXPORT_DURING_RUN = "An analysis is running: a conda pre-warm or a container pull will compete with it for processor time and network."` while a run is active or starting, else None; decision 14), `offline`. No path.
- `deployment_defaults(config) -> DeploymentDefaults`: `folder`, `filename`, `kraken_db` (paths; loopback only).
- `estimate(config, engine: str, pre_warm: bool) -> EstimateView` `{bytes, text}`: `estimate_bundle_size` memoised on `(data_dir realpath, engine, pre_warm, the stamps (mtime_ns, size) of the genome, BLAST, mappings and conda cache folders)`, at most 8 entries, wired into both reset paths and the cache inventory.
- Routes: `GET /deployment` (readable from another computer), `GET /deployment/defaults` and `GET /deployment/estimate?engine=&pre_warm=` (`require_local_read`); `GET /config/folders?mode=bundle` (folders and `.tar.gz`/`.tgz` files).

- [ ] **Step 1: Write the failing tests**
  - `test_the_view_names_no_path` and `test_a_malformed_query_is_never_an_error`.
  - `test_the_view_states_an_interrupted_import` and `test_the_view_states_the_import_refusal_during_a_run`.
  - `test_the_platform_sentence_matches_dash` (Dash's banner renders `platform_sentence`).
  - `test_the_estimate_is_memoised_and_follows_a_new_genome` and `test_the_estimate_memo_is_reset_by_both_paths`.
  - `test_defaults_and_estimate_are_loopback_only`.
  - `test_bundle_mode_lists_only_tar_gz_and_tgz`.
  - `test_the_route_adds_nothing_to_the_tick`, `test_one_snapshot_per_response`, `test_the_routes_answer_within_200_ms` (estimate warm; measure the cold estimate at 129 genomes and record it in the report).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate `docs/api/openapi-v1.json` (`scripts/dump_openapi.py`) and fixtures (`scripts/dump_api_fixtures.py`) with cases default, running, interrupted, refused, error.
- [ ] **Step 4:** Run the files and `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_cache_inventory.py tests/test_api_configuration.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): the Deployment view, defaults and size estimate`.

### Task 7: The export, verify and import jobs

**Files:** Create `api/deployment_jobs.py`; modify `api/deployment.py`, `api/models/deployment.py`, `viewmodels/deployment_texts.py`, `api/app.py`. Test: `tests/test_api_deployment_writes.py`.

**Interfaces — Produces** (all `require_write`; 202 `{job}` or 409 `DeploymentRefusal {code, title, detail}`; codes `busy`, `running`, `invalid`, `exists`, `space`, `prerequisite`, `not_saved`):
- `POST /deployment/export` `{folder, filename, engine, pre_warm, target_platform, replace, accept_warnings: list[str] | null}` → job `bundle_export`. The route checks the body, folder (absolute, a writable folder), name, `exists`, free space at the folder and in `tempfile.gettempdir()` (`space`), container prerequisites (`prerequisite`, `_container_export_preflight`'s rules moved to `deployment_texts`), busy. The job runs the readiness check for the selected engine (P1); critical rows end it `done` with "Export not started: N critical problems."; warnings whose names are not all in `accept_warnings` end it `done` with "Export not started: N readiness warnings to confirm."; otherwise it takes the lock and exports.
- `POST /deployment/verify` `{bundle, kraken_db}` → job `bundle_verify` (no lock).
- `POST /deployment/import` `{bundle, kraken_db, force}` → job `bundle_import`: route checks (bundle a regular `.tar.gz`/`.tgz` file, Kraken2 path a folder, `space`, `running`, busy); the job takes the lock, checks `import_refusal` again, runs `import_bundle(holder="v2")`, then `adopt_imported_bundle(..., holder="v2")` and a readiness resubmit (`genome_changed=True`).
- `GET /deployment/jobs/{job_id}` (`require_local_read`): `DeploymentDetail {kind, state, path, size_text, warnings, blockers, action_items, needs_confirmation: [{name, message}], notes: [AdoptionNote], restart_note}`; 404 with a sentence for an unknown job.
- Short outcomes (no path, decision 8) are constants in `deployment_texts`.

- [ ] **Step 1: Write the failing tests**
  - `test_every_write_route_takes_the_guard` and `test_a_lan_peer_changes_nothing`.
  - `test_a_malformed_body_is_a_refusal_never_422`; `test_write_routes_answer_within_200_ms`.
  - `test_an_export_with_warnings_waits_for_confirmation_and_writes_nothing`.
  - `test_a_confirmed_export_writes_the_bundle_and_states_its_warnings`.
  - `test_a_new_warning_after_the_confirmation_exports_nothing` (Review Focus 5).
  - `test_an_existing_file_is_refused_and_replace_is_taken`.
  - `test_cancel_ends_the_export_cancelled_and_leaves_nothing` (with a slow fake child).
  - `test_verify_states_safe_importable_or_not`.
  - `test_import_is_refused_during_a_run` and `test_an_analysis_started_after_the_route_check_stops_the_import` (Review Focus 4).
  - `test_an_import_adopts_the_bundle_in_this_process` (after the job: `ConfigService` holds the imported configuration, offline mode is on, the watchlist service adopted the state file, the mapping collection reloaded).
  - `test_a_job_outcome_names_no_path` and `test_the_detail_is_loopback_only`.
  - `test_a_second_deployment_job_is_refused_busy` and `test_a_preparation_holding_the_lock_refuses_an_export`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement on the `PreparationWrites` pattern (`_Cancel`, `_submit`, `_ensure_free`); regenerate the OpenAPI snapshot and fixtures (refusals, job started, details).
- [ ] **Step 4:** Run the file and `tests/test_write_guard.py tests/test_jobs.py tests/test_api_preparation_writes.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): bundle export, verify and import as jobs`.

### Task 8: The Deployment page: export

**Files:** Create `frontend/src/deployment/DeploymentPage.tsx`, `ExportSection.tsx`, `DeploymentTasksProvider.tsx`, `words.ts`, tests beside them; modify `router.tsx` (route `/deployment`), `shell/Navigation.tsx` (after Preparation), `api/queries.ts`, `api/keys.ts`, `api/jobKinds.ts` (`bundle_export`, `bundle_verify`, `bundle_import` in `PAGE_JOB_KINDS`; `bundle_import` in `PAGE_CHANGING_KINDS`; the Configuration page marked stale on its end), `components/FolderDialog.tsx` (mode `bundle`), `frontend/scripts/check-bundle-size.mjs` (route budget 20 kB gzip).

- [ ] **Step 1: Write the failing tests** (vitest, the repo's fetch mock):
  - "the Deployment link opens the page and keeps the selected sample".
  - "engine choice shows its platform sentence; pre-warm only for conda, target platform only for docker and singularity".
  - "the folder comes from the defaults and the folder browser; the estimate follows the options".
  - "Export starts a job with progress and Cancel; a cancelled job says nothing was written".
  - "readiness warnings open a confirmation listing them; Export anyway sends their names".
  - "an exists refusal offers Replace; a busy refusal names who runs".
  - "during a run the export section states export_during_run before Export is pressed".
  - "on another computer the page shows the short outcome and no path".
  - "a running export is taken up from GET /jobs when the page opens".
  - "a 403 offers Reload only when reload is true".
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run src/deployment`; expected FAIL.
- [ ] **Step 3:** Implement. Words cited to `app/layouts/preparation_layout.py` and `app/tabs/preparation_tab.py`; every sentence about the data from the API.
- [ ] **Step 4:** Run the files, then `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, `lint`, `typecheck`, `build`, `size`, `check:api`, and `conda run -n nf-core python -m pytest -q tests/test_frontend_words_match_dash.py tests/test_frontend_contract.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): the Deployment page and bundle export`.

### Task 9: The Deployment page: verify and import

**Files:** Create `frontend/src/deployment/VerifySection.tsx`, `ImportSection.tsx`, tests beside them; modify `DeploymentPage.tsx`, `words.ts`.

- [ ] **Step 1: Write the failing tests**
  - "Verify and Import take the bundle from the bundle browser and the Kraken2 folder from the folder browser".
  - "verify states safe, importable with warnings, or not importable, with the detail's lists".
  - "Import shows progress; Cancel is offered until the copy and then the not-cancellable sentence".
  - "an import's action items are listed; a database mismatch links to the Preparation page's index and mapping stages".
  - "import is refused during a run with the server's sentence".
  - "an interrupted import is stated at the top of the page".
  - "after an import the Preparation, Watchlist and Configuration pages are read again".
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same gates as Task 8 Step 4.
- [ ] **Step 5:** Commit `feat(frontend): bundle verify and import`.

### Task 10: Browser tests at the exit

**Files:** Create `tests/e2e/test_v2_deployment.py` (a real `BundleManager` on a small generated installation: conda engine, no pre-warm, two genomes, mappings, a watchlist state file; a fake child process for the cancel test; no network).

- [ ] **Step 1: Write the tests** (`NANOMETA_E2E=1`):
  - `test_export_verify_import_round_trip_from_v2` (export into a temporary folder, verify reads safe, import into a second installation's server: its Dash tab and `/v2` Configuration page show the imported configuration, offline mode on, the Preparation page shows "Imported from a bundle built on ...").
  - `test_cancel_during_export_leaves_nothing` (Review Focus 1 end to end).
  - `test_an_import_is_refused_while_a_run_is_active` (with `tests/e2e/fake_workflow.py`).
  - `test_v2_and_dash_refuse_each_other_while_one_exports`.
  - `test_a_lan_peer_changes_nothing`.
  - `test_the_deployment_page_has_no_axe_violations_in_both_schemes`.
- [ ] **Step 2:** Run `NANOMETA_E2E=1 conda run -n nf-core python -m pytest -q tests/e2e/test_v2_deployment.py`; expected PASS (each test fails on the parent commit of Task 8, checked once and recorded in the report).
- [ ] **Step 3:** Commit `test(e2e): deployment from /v2`.

### Task 11: Documentation, the completed checklist, measurements

**Files:** `docs/parity/deployment.md` (every row ported, ported with correction, removed, or not ported with its reason), create `docs/audit/react-deployment-phase4f-2026-12-09.md`, modify CLAUDE.md ("Offline Deployment": the atomic archive, `replace`, the lock, the marker and its readiness row, the refusal during an analysis, the shared adoption, the import records; "API and state hub": the routes and job kinds; "Known limits of Phase 4f", including D4 in Dash; the Preparation section's mentions of the wizard and R7), `docs/api-reference.md`, `docs/developer-guide.md`, `docs/user-guide.md`, `docs/OPERATOR_GUIDE.md` and `docs/known-untested-surface.md` (the wizard gone; export, verify, import on `/v2`), the test count.

- [ ] **Step 1:** Write the docs; measure and record: `GET /deployment` time and size; the cold and warm estimate at 129 genomes; a write route's answer time; the time from Cancel to the job's end during a fake child process; the round trip's export, verify and import times on the generated installation.
- [ ] **Step 2:** Run the full suite `conda run -n nf-core python -m pytest -q -p no:cacheprovider`, `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, lint, typecheck, build, size, the code-size gate, and `NANOMETA_E2E=1` for `tests/e2e/test_v2_deployment.py tests/e2e/test_v2_preparation.py tests/e2e/test_v2_configuration.py`; record each result in the note.
- [ ] **Step 3:** Commit `docs: plan 4f (deployment)`.
