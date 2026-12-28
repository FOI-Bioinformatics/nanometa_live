# React Migration Phase 4c (Export) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Export Results, QC Export Plots and Taxonomy Export from `/v2`, so a run can be
configured, started, stopped, continued and exported from `/v2` alone.

**Architecture:** As plans 4a and 4b.
- **The report** is built by `ReportGenerator`, which now receives the watchlist from its
  caller (never self-loads behind a swallowed exception), writes into a new timestamped
  subfolder, and can be cancelled cooperatively through its progress callback.
- **The route** `POST /exports` checks the folder, then starts a job on the existing
  `JobManager`, which gains a cooperative cancel. An in-process `ExportRegistry` keeps each
  export's subfolder for `GET /exports/{export_id}/report.html`.
- **The charts:** Taxonomy's standalone HTML comes from a read-only GET route; QC's PNGs
  are made in the browser from the drawn SVG.
- **React:** an Export Results dialog on the Dashboard page (reusing 4b's `FolderDialog`),
  an Export Plots control on the QC page, an Export link on the Taxonomy page.

**Tech Stack:** As plan 4b. No new Python or npm dependency.

**Spec:** `docs/superpowers/specs/2026-12-03-react-migration-phase4c-export-design.md`
(approved by the project owner on 2026-12-03), under the programme spec
`docs/superpowers/specs/2026-11-26-react-migration.md`. Decision numbers below (D1 to D12)
and corrections (E1 to E3) are the design's.

Other sources: plan 4a and 4b notes (`docs/audit/react-run-control-phase4a-2026-12-01.md`,
`docs/audit/react-configuration-phase4b-2026-12-02.md`); CLAUDE.md "Export Results report
generator", "A verdict must never claim a result it did not earn", "Background callback
isolation", "API and state hub" (write guard, jobs, C14, one renderer per toast channel).

## Global Constraints

- Every write route takes `require_write`; the report download takes `require_local_read`.
- Every route answers within 200 ms; no route answers 422 or 500; nothing is added to a hub tick.
- Long work is a job on the process's `JobManager`; never call `report()` holding a lock the tick reads.
- Subfolder name: `nanometa_report_<YYYY-MM-DD_HH-MM-SS>`, with `_2`, `_3`, ... appended when it exists (D1, D12).
- Default destination: `<results>/reports` (the results folder of the hub's snapshot).
- "Include raw result files" defaults to on; the raw cap stays `export_max_raw_bytes` (5 GiB default).
- Export registry: at most 20 exports, oldest dropped, wired into both reset paths (D10).
- QC PNG names: `<base>_{cumul_reads,cumul_bp,batch_reads,batch_bp}_<stamp>.png`, base default `qc_plots`, white background, light scheme, 2x pixel density (D7).
- Taxonomy file name: `taxonomy_<view>_<sample>_<stamp>.html` (`all_samples` for All Samples); plotly inlined from `find_local_plotly_js`, never a CDN; no local bundle is a 404 with a sentence (D6).
- A failed watchlist load gives NOT SCREENED with the reason stated, in every caller; the CLI then exits with status 1 after writing (D9).
- C14: a page from another computer changes nothing (Dash and API).
- Words decided in Python and sent as data; React's fixed words reproduce Dash under `// dash: <file>`; modest scientific language; no Unicode in Nextflow files (none touched).
- The OpenAPI snapshot, `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` are regenerated, never hand-edited.

## Review Focus

1. A destination on a volume that fills or turns read-only during the raw copy: the job ends failed with a sentence naming the folder, the partial subfolder is removed. (Task 3 test.)
2. A destination typed as `~/exports`, with spaces, or as a relative path: `~` is expanded, a relative path is refused with a sentence (the server's working directory is not the operator's). (Task 3 test.)
3. An export while a run is active: it is allowed and the report states an interim snapshot; the folder pin of a running run does not move the default destination. (Task 3 test.)
4. A results folder that was never created or has no Kraken2 report: refused before a job starts, with a sentence. (Task 3 test.)
5. The page in the dark scheme: the PNGs are still legible (light colours on white). (Task 6 test.)

---

## File Structure

- `nanometa_live/core/export/report_generator.py` (modify): `WatchlistInput`, cancel, subfolder.
- `nanometa_live/core/export/report_folder.py` (create): `new_report_folder(base) -> Path`.
- `nanometa_live/api/jobs.py`, `api/models/jobs.py` (modify): cancel, state `cancelled`.
- `nanometa_live/api/exports.py`, `api/models/exports.py` (create): registry, routes.
- `nanometa_live/viewmodels/taxonomy_export.py` (create): standalone HTML.
- `nanometa_live/api/taxonomy.py` (modify): the two export routes.
- `nanometa_live/app/tabs/dashboard_tab.py`, `app/tabs/classification_tab.py`, `core/workflow/backend_manager.py`, `cli/report.py` (modify): callers.
- `frontend/src/dashboard/ExportDialog.tsx`, `frontend/src/components/FolderDialog.tsx` (moved from `configuration/`), `frontend/src/charts/savePng.ts`, `frontend/src/qc/ExportPlots.tsx`, `frontend/src/taxonomy/` (modify).
- `docs/parity/export.md` (create), `docs/audit/react-export-phase4c-2026-12-03.md` (create).

---

### Task 1: The Export checklist

**Files:** Create `docs/parity/export.md`; modify `docs/parity/README.md`.

- [ ] **Step 1:** List every Dash export and download control (Export Results modal and its options, Cancel, watchdog, progress stages; QC Export Plots modal; Taxonomy export modal; the Organisms, QC, Validation, consensus downloads already ported; the automatic run-end report; the CLI) as rows `EXP-NN` with the Dash source (file:function), and a status column left `open` except the already-ported downloads, which are `ported` with their React file.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_parity_checklists.py`; expected PASS.
- [ ] **Step 3:** Commit `docs(parity): the Export checklist`.

### Task 2: The report generator takes its watchlist, writes a new subfolder and can be cancelled

**Files:** Modify `core/export/report_generator.py`; create `core/export/report_folder.py`; modify `app/tabs/dashboard_tab.py` (`generate_export`), `core/workflow/backend_manager.py:1015-1043`, `cli/report.py:105-120`. Test: `tests/test_report_generator.py`, `tests/test_report_folder.py`, `tests/test_report_cli.py`.

**Interfaces — Produces:**
- `@dataclass(frozen=True) class WatchlistInput: entries: Optional[Mapping[Any, WatchlistEntry]]; load_error: Optional[str]` in `report_generator.py`, with `WatchlistInput.from_manager(manager, config) -> WatchlistInput` (uses the manager when loaded, else `load_config(config)`; any exception becomes `load_error` with the type and message) and `WatchlistInput.from_snapshot(snapshot: list) -> WatchlistInput` (the `watchlist-entries-snapshot` Store's entries, `enabled` honoured).
- `ReportGenerator.generate(output_dir, *, watchlist: WatchlistInput, samples=None, include_raw=True, progress_cb=None) -> Path` returns the path of `report.html` inside the new subfolder. `watchlist` is required (keyword-only).
- `class ExportCancelled(Exception)`: raised by `progress_cb` to cancel; `generate` then removes the subfolder it created and re-raises.
- `new_report_folder(base: Path, now: datetime) -> Path` creates and returns `base/nanometa_report_<YYYY-MM-DD_HH-MM-SS>` or the first free `_2`, `_3`, ... name (atomic `mkdir`, no overwrite).

- [ ] **Step 1: Write the failing tests**
  - `test_a_watchlist_that_failed_to_load_reads_not_screened_with_its_reason`: `generate(..., watchlist=WatchlistInput(None, "OSError: no such file"))` writes a report whose decision banner is NOT SCREENED and whose HTML and `summary.json` carry the reason text.
  - `test_the_report_screens_the_entries_it_is_handed`: entries with one detected organism give a detected row; no `get_watchlist_manager()` call is made (patch it to raise).
  - `test_each_export_writes_a_new_subfolder`: two `generate` calls into one base within the same second give `nanometa_report_<stamp>` and `nanometa_report_<stamp>_2`; neither overwrites the other.
  - `test_cancelling_removes_the_partial_subfolder`: a `progress_cb` raising `ExportCancelled` at the raw-copy stage leaves no subfolder and re-raises; the raw copy calls `progress_cb` at least once per copied subdirectory.
  - `test_the_run_end_report_and_the_cli_state_a_failed_load`: with a watchlist load that raises, the backend's run-end report is still written with NOT SCREENED and the reason; `nanometa-report` writes it and exits 1.
  - `test_dash_export_screens_the_snapshot_store`: Dash's `generate_export` takes `State("watchlist-entries-snapshot", "data")` and passes `WatchlistInput.from_snapshot`; its success message names the subfolder.
- [ ] **Step 2:** Run them; expected FAIL (no `WatchlistInput`, no subfolder).
- [ ] **Step 3:** Implement. `_screen_watchlist` reads `self._watchlist`; a `load_error` makes it return no rows and sets `data["watchlist_load_error"]`, which the template states beside NOT SCREENED (one sentence: "The watchlist could not be loaded (<reason>); this report is not screened."). The raw copy goes subdirectory by subdirectory calling `progress_cb`. Update every caller; existing tests that called `generate(output_dir=...)` without `watchlist` are edited to pass one (list each in the task report).
- [ ] **Step 4:** Run `conda run -n nf-core python -m pytest -q tests/test_report_generator.py tests/test_report_folder.py tests/test_background_callback_contract.py tests/test_report_read_depth_gate.py` `tests/test_report_cli.py`; expected PASS.
- [ ] **Step 5:** Commit `fix(export): the report screens the watchlist it is handed, writes a new subfolder, and can be cancelled`.

### Task 3: Jobs can be cancelled; the export routes

**Files:** Modify `api/jobs.py`, `api/models/jobs.py`, `api/app.py`; create `api/exports.py`, `api/models/exports.py`. Test: `tests/test_jobs.py`, `tests/test_api_exports.py`.

**Interfaces — Consumes:** Task 2's `WatchlistInput`, `generate`, `ExportCancelled`.
**Produces:**
- `JobState` gains `"cancelled"`; `JobView` gains `cancellable: bool`. `JobManager.submit(kind, fn, *, cancellable: bool = False)`. `JobManager.cancel(job_id) -> bool` (True when the job is cancellable and queued or running). After a cancel request, the job's `report(text)` raises `JobCancelled` (a `BaseException`-free `Exception` subclass in `api/jobs.py`); a job ending by `JobCancelled` is `cancelled` with outcome `CANCELLED_TEXT` = "Cancelled; nothing was kept." A queued cancelled job never runs.
- `POST /jobs/{job_id}/cancel` (guarded): 202 with the `JobView`; 409 `{code: "not_cancellable" | "ended", detail}`; 404 `UNKNOWN_JOB`.
- `ExportRegistry` (`api/exports.py`): `add(folder: Path, job_id: str) -> str` (export id, `secrets.token_urlsafe(16)`), `folder(export_id) -> Optional[Path]`, max 20; `reset_export_registry()` wired into both reset paths and the cache inventory.
- `POST /exports` body `ExportRequest {folder: str, include_raw: bool = True}` → 202 `ExportStarted {export_id, job: JobView, folder: str}` (the subfolder is created by the job; `folder` is the chosen base); 409 `ExportRefusal {code, title, detail}` with codes `no_results`, `folder_relative`, `folder_not_folder`, `folder_not_writable`, `busy`, `not_understood`, `unexpected`; 403 from the guard.
- `GET /exports/{export_id}/report.html` (`require_local_read`): the file through `open_file_beneath(subfolder, ["report.html"], ...)` with `REPORT_FILE_HEADERS` and `Content-Disposition: attachment; filename="report.html"`; unknown export or no file yet is 404 with a sentence.
- `GET /exports/defaults` (`require_local_read`): `{folder: "<results>/reports", results_dir}` for the dialog.
- The job's outcome sentence names the subfolder and, when the watchlist failed to load, says the report is not screened and why; a cancelled export says `CANCELLED_TEXT`.

- [ ] **Step 1: Write the failing tests**
  - `tests/test_jobs.py::test_a_cancel_request_ends_a_cooperative_job_as_cancelled`, `::test_a_queued_job_cancelled_never_runs`, `::test_a_job_that_is_not_cancellable_refuses_a_cancel`, `::test_cancel_is_a_guarded_route`.
  - `tests/test_api_exports.py`:
    - `test_an_export_writes_the_report_and_offers_its_download` (fake results tree with one Kraken2 report; the job ends `done`; the download answers 200 with the CSP and attachment headers and the file's bytes).
    - `test_a_second_export_while_one_runs_is_refused_busy`.
    - `test_the_folder_is_checked_before_a_job_starts` (relative path → `folder_relative`; a file → `folder_not_folder`; an unwritable folder → `folder_not_writable`; `~/x` expands).
    - `test_a_results_folder_without_reports_is_refused` (Review Focus 4).
    - `test_a_full_or_read_only_destination_ends_failed_and_leaves_nothing` (patch `shutil.copytree` to raise `OSError(ENOSPC)`; Review Focus 1).
    - `test_an_export_during_a_run_states_an_interim_snapshot` (results tree with `.nanometa.run.json` without `final_status` and `.nanometa.lock`; Review Focus 3).
    - `test_the_report_screens_the_managers_entries_like_the_verdict` (one detected watched organism appears in `summary.json` and in `/verdict` hits).
    - `test_dash_and_the_api_write_the_same_summary` (goal 4: Dash's `generate_export` with the snapshot Store built from the same manager state, and the `/v2` job, give equal `summary.json` apart from timestamps and paths).
    - `test_the_download_is_refused_from_another_machine_and_the_post_is_guarded`.
    - `test_an_unknown_export_is_404_with_a_sentence`; `test_routes_answer_within_200_ms`; `test_routes_add_nothing_to_the_tick`; `test_a_malformed_body_is_a_refusal_never_422`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. The route takes one `hub.snapshot()` for `results_dir`, the configuration service's `effective_config()`, and `WatchlistInput.from_manager(get_watchlist_manager(), config)` built inside the job (not in the request thread). The job's `progress_cb` calls `report(f"{label} ({percent}%)")` and translates `JobCancelled` into `ExportCancelled`. Register `add_export_job_routes(router, hub, config_service, jobs)` in `api/app.py` before the Dash mount; extend the write-guard route test's list. Regenerate `docs/api/openapi-v1.json` (`scripts/dump_openapi.py`), `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` (`npm --prefix frontend run gen:api`, then `npm --prefix frontend run check:api`).
- [ ] **Step 4:** Run `tests/test_jobs.py tests/test_api_exports.py tests/test_write_guard.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_cache_inventory.py tests/test_state_hub.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): export jobs, cancel, and the report download`.

### Task 4: Taxonomy standalone HTML; Dash's Taxonomy export refuses remote pages

**Files:** Create `viewmodels/taxonomy_export.py`; modify `api/taxonomy.py`, `app/tabs/classification_tab.py:290-355`, `tests/test_dash_refuses_remote_changes.py` (`WRITE_CALLS`). Test: `tests/test_taxonomy_export.py`.

**Interfaces — Produces:** `standalone_taxonomy_html(view: TaxonomyView, *, plotly_js: str) -> str` (the figure decorated with `taxonomy_render.decorate_figure`, `pio.to_html(full_html=True, include_plotlyjs=False)` with `plotly_js` inlined in one `<script>`); `taxonomy_export_name(view, sample, now) -> str`. Routes `GET /taxonomy/export.html`, `GET /samples/{sample}/taxonomy/export.html`: same query normalisation, snapshot and sample lookup as `/taxonomy`; attachment with `X-Content-Type-Options: nosniff`; a view that is not `ok` or no local plotly bundle is 404 with a sentence (`NO_LOCAL_PLOTLY` = "No local copy of plotly.js was found, so a chart file that opens offline cannot be made.").

- [ ] **Step 1: Write the failing tests**
  - `test_the_html_inlines_plotly_and_references_no_cdn` (no `cdn.plot.ly`, no `<script src=`).
  - `test_the_html_draws_the_applied_settings` (a hand-edited query normalises as `/taxonomy`; the file's figure equals the decorated view's).
  - `test_no_local_plotly_is_a_404_sentence`; `test_unknown_sample_is_404_and_calls_no_loader`; `test_the_file_name_names_view_and_sample`.
  - `tests/test_dash_refuses_remote_changes.py::test_the_taxonomy_export_refuses_a_page_from_another_machine` and `::test_the_taxonomy_export_writes_only_inside_the_results_folder` (E2).
  - The fence's `WRITE_CALLS` gains `pio\.write_html\(|pio\.write_image\(|\.write_html\(|\.write_image\(`; `test_every_changing_dash_callback_refuses_a_page_from_another_machine` then fails until E2 is done.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; Dash's `export_classification_plot` calls `remote_refusal()` first and applies the QC export's realpath containment (`qc_tab._write_plot_images`), refusing a folder outside the results folder with a toast.
- [ ] **Step 4:** Run `tests/test_taxonomy_export.py tests/test_api_taxonomy.py tests/test_dash_refuses_remote_changes.py tests/test_api_openapi_snapshot.py`; expected PASS (regenerate the OpenAPI snapshot and schema).
- [ ] **Step 5:** Commit `feat(taxonomy): a standalone chart file; Dash's taxonomy export refuses remote pages (E2)`.

### Task 5: The Export Results dialog on the Dashboard page

**Files:** Move `frontend/src/configuration/FolderDialog.tsx` to `frontend/src/components/FolderDialog.tsx` (update imports; no alias); create `frontend/src/dashboard/ExportDialog.tsx`, `ExportDialog.test.tsx`; modify `DashboardPage.tsx`, `dashboard/words.ts`, `api/queries.ts`.

**Interfaces — Consumes:** Task 3's routes and `JobView.cancellable`, `useJob(id)`.

- [ ] **Step 1: Write the failing tests** (vitest, the repo's fetch mock):
  - "Export Results opens a dialog with the default folder and raw files on" (`GET /exports/defaults`).
  - "Generate posts the folder and follows the job's progress text" (`POST /exports`, then `GET /jobs/{id}` on `job.progress`).
  - "a done export states the folder and offers report.html" (link `href` = `/api/v1/exports/{id}/report.html`, the D11 sentence present).
  - "Cancel posts the cancel and the dialog states the cancelled outcome".
  - "a 409 refusal is stated in the dialog with its title; a 403 offers Reload only when `reload` is true".
  - "Browse opens the folder dialog and its choice fills the folder".
  - "Generate is disabled while a request or a job is pending".
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run src/dashboard/ExportDialog.test.tsx`; expected FAIL.
- [ ] **Step 3:** Implement. Words cited to `nanometa_live/app/layouts/dashboard_layout.py` ("Export Results", "Output Directory", "Include raw data files (kraken2, fastp, validation)", "Generate Report"); every sentence about the outcome comes from the API. Mantine modal as run control's; the notice uses the job's state colour.
- [ ] **Step 4:** Run the file, then `npm --prefix frontend test -- --run --testTimeout=60000`, `npm --prefix frontend run lint`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, `npm --prefix frontend run size`, `conda run -n nf-core python -m pytest -q tests/test_frontend_words_match_dash.py tests/test_frontend_contract.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): Export Results on the Dashboard page`.

### Task 6: QC Export Plots and the Taxonomy Export link

**Files:** Create `frontend/src/charts/savePng.ts`, `savePng.test.ts`, `frontend/src/qc/ExportPlots.tsx`, `ExportPlots.test.tsx`; modify `qc/QcPage.tsx` or `QcCharts.tsx`, `qc/words.ts`, `taxonomy/TaxonomyPage.tsx`, `taxonomy/TaxonomyHelp.tsx`, `taxonomy/words.ts`.

**Interfaces — Produces:** `svgToPng(svg: SVGSVGElement, opts: { scale: number; background: string }): Promise<Blob>` (clones the SVG, inlines computed styles resolved in the light scheme, draws on a canvas); `qcPlotFileNames(base: string, stamp: string): Record<'cumul_reads'|'cumul_bp'|'batch_reads'|'batch_bp', string>`.

- [ ] **Step 1: Write the failing tests**
  - "qcPlotFileNames reproduces Dash's names" (base `qc_plots` default; Dash's `_write_plot_images` order).
  - "svgToPng draws on white with light-scheme colours even when the page is dark" (Review Focus 5: render a chart under the dark theme; the cloned SVG's computed fills are the light tokens; background `#FFFFFF`).
  - "Export Plots saves four files and opens the charts section first if it is closed" (the charts are drawn only when opened).
  - "a chart not measured is saved as drawn with its own text".
  - "the Taxonomy Export link carries the applied settings, not the URL's" and "the help lists the Export tip".
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Words cited to `qc_layout.py` ("Export Plots") and `classification_layout.py`.
- [ ] **Step 4:** Same gates as Task 5 Step 4.
- [ ] **Step 5:** Commit `feat(frontend): QC plots as PNG files and the Taxonomy chart file`.

### Task 7: Browser tests at the exit criterion

**Files:** Create `tests/e2e/test_v2_export.py`.

- [ ] **Step 1: Write the tests** (`NANOMETA_E2E=1`, the fake results tree and fake workflow of `tests/e2e/`):
  - `test_a_run_is_exported_from_v2_alone`: start a run with the fake workflow, stop it, export with raw files, the dialog states the folder, the downloaded `report.html` equals the folder's file.
  - `test_cancel_during_the_raw_copy_leaves_nothing` (raw copy slowed through a large fake tree).
  - `test_an_offline_export_references_no_cdn` (`offline_mode` on: no network request from the opened report or taxonomy file, no CDN URL in either file).
  - `test_qc_plots_and_the_taxonomy_file_download` (four PNG downloads with Dash's names; one HTML download).
  - `test_a_lan_peer_cannot_export_or_download` (the POST and the download refused, nothing written).
  - `test_the_export_dialog_has_no_axe_violations_in_both_schemes`.
- [ ] **Step 2:** Run `NANOMETA_E2E=1 conda run -n nf-core python -m pytest -q tests/e2e/test_v2_export.py`; expected PASS (each test must fail on the parent commit of Task 5, checked once and recorded in the report).
- [ ] **Step 3:** Commit `test(e2e): export from /v2 alone`.

### Task 8: Documentation, the completed checklist, measurements

**Files:** `docs/parity/export.md` (every row ported, ported with correction, or not ported with its reason), create `docs/audit/react-export-phase4c-2026-12-03.md`, modify CLAUDE.md ("API and state hub": the routes, the job cancel, the registry, E1-E3; "Known limits of Phase 4c": Dash's Cancel leaves a partial subfolder; the download is gone after a restart; the downloaded file's relative links), `docs/api-reference.md`, `docs/developer-guide.md`, the test count.

- [ ] **Step 1:** Write the docs; measure and record: a `/v2` export of the synthetic 24-sample tree with and without raw files (wall time, job events per second), the QC PNG export time in Chromium.
- [ ] **Step 2:** Run the full suite `conda run -n nf-core python -m pytest -q -p no:cacheprovider`, `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, lint, typecheck, build, size, and `NANOMETA_E2E=1` for `tests/e2e/test_v2_export.py tests/e2e/test_v2_run_control.py tests/e2e/test_v2_configuration.py`; record each result in the note.
- [ ] **Step 3:** Commit `docs: plan 4c (export)`.
