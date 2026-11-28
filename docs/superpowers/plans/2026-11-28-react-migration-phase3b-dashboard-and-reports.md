# React Migration Phase 3b (Dashboard Remainder, Pathogen Report, Reports) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the read-only Dashboard at `/v2` (tiles, Sample Quality card, sample table, general alerts list, waiting banner, data-freshness badge, header throughput tile), add the pathogen report dialog that the Dashboard's alert cards and the Organisms page's "Details" action open, port the help texts left over from plan 3a, and add a read-only Reports page at `/v2/reports` with the pipeline's HTML reports served through the API.

**Architecture:** As in plan 3a. Each Dash surface's decisions move into a view model under `nanometa_live/viewmodels/`; Dash renders from it and the API serialises it. Page data is computed in the request thread from the loader caches. Two pieces of state that today live in a Dash process or a browser Store move to one server-side owner: the general alert engine's history (one computation per results directory and freshness epoch, shared by Dash and the API) and the throughput buffer (advanced in the hub's run step, which already reads the backend status every tick, with no file access). The pipeline's report files are served by a FastAPI route that resolves the results directory from the active session per request, not from a process global set by the last Dash render.

**Tech Stack:** As plan 3a. No new runtime dependency. No chart library: the Reports page's one chart (reads per batch) is drawn as an SVG polyline from numbers; plotly.js arrives with plan 3c.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md` (sections "Goals and working targets", "Target architecture", "API and event contract", "Phases and gates", "Packaging and offline", "Invariants"). Decision records 0011 to 0013. Gate B conditions: `docs/audit/react-shell-dashboard-phase2-2026-11-27.md`, section "Gate B decision, 2026-11-28". Inventory: `docs/parity/inventory-2026-11-28-other-tabs.md`, sections D and E (cited below as INV-D and INV-E). The pattern this plan follows: plan 3a, `docs/superpowers/plans/2026-11-28-react-migration-phase3a-organisms.md`, its note `docs/audit/react-organisms-phase3a-2026-11-28.md` and the rules it added to CLAUDE.md ("API and state hub"). The developer guide's "Adding a data page" section is binding.

**Preconditions:**

- All earlier work is on the local branch `feat/react-migration-phase1` (head `b27466f`). This plan runs on a new local branch `feat/react-migration-phase3b` created from it. Nothing is pushed, no pull request; never commit to `dev`.
- From Gate B onward no new interface work is done in Dash. Dash changes only by rendering from the view models with the same output, plus the corrections listed in Global Constraints.
- Plan 3a's lessons are binding on every dispatch: a test is written and shown failing before its code; a browser-side rule is stated as a grammar and compared with Python outside its case file; a file listing or manifest never gates a load; parallel implementers in one working tree are told which files the other edits and stage only their own.

## Global Constraints

Server side:

- The API is read-only, lives under `/api/v1` and changes only by addition. New routes: `GET /dashboard`, `GET /samples/{sample}/dashboard`, `GET /dashboard/samples`, `GET /run/notices`, `GET /alerts/{taxid}/report` (query `sample`, optional), `GET /reports`, `GET /reports/files/{key}`. New fields: `RunStatusResponse.throughput`. No new event type.
- Page data is computed in the request thread. The hub gains exactly one thing: the throughput buffer is advanced in its run step from the status it already holds, with no file access and no parse; a quiet tick stays one `check_data_freshness` call and no report parse (`tests/test_state_hub.py` call-count test), and the per-poll cost gate is unchanged.
- A sample name from a URL is used only after it has been found in the hub's current sample list; a taxid from a URL only after it has been found in the current alert panel or the watched entries of the view it belongs to. Otherwise HTTP 404 with a sentence, before any loader.
- One computation of the general alerts per (results directory, freshness epoch), held in one module-level memo wired into both reset paths and `tests/test_cache_inventory.py`; Dash and the API both read it. The engine's history is updated once per epoch, never once per reader.
- Report files are served only from the results directory the active session resolves for the request (`ActiveSession.results_dir`), through the existing path guard `resolve_report_path` generalised to take the directory as an argument. The process global `set_reports_dir` is removed; Dash's `/reports/<key>` route resolves the directory the same way.
- Every response that serves a pipeline report file carries `Content-Security-Policy: sandbox allow-scripts; default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:` and `X-Content-Type-Options: nosniff`: the report's own inline scripts run, the page is in a unique origin (it cannot call the API with the user's session), and it can make no external request.
- No endpoint answers HTTP 500 for a state its view can describe; states are data with words decided in Python.
- `viewmodels/` imports neither pydantic nor fastapi; pydantic models only in `api/models.py`; the Dash app still starts without fastapi, uvicorn, a2wsgi and pydantic (`tests/test_server_composition.py`).
- The verdict stays reached only through `gather_verdict` (`tests/test_verdict_entry_fence.py`). Sequences analysed is `get_classification_stats` (root plus unclassified); per-taxon reads are `cumul_reads`; attribution through `samples_for_detection`; read support through `read_support_level`; the depth floor is `min_reads_for_validation`.
- A quantity Python formats is sent as a number and as its text. Integers are sent as numbers only.
- Every existing test passes without edits unless a task names the edit. The coverage floor, the code-size gate (functions over 80 lines) and the per-poll cost gate with the CI arguments (`python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`) are not relaxed.
- No back-compatibility aliases.

Corrections to the current interface (each is a statement Dash makes today that is not what it measures; each is listed in the checklist as a correction):

- The general alerts' quality message states a percentage that is mapped from a word ("Overall quality is 80% (target >55%)" from "Good"). It is worded as an estimate: the message carries "estimated" and the number keeps its source ("estimated from the sample's classification grade").
- The pathogen report's "Reported" time is the moment the dialog was opened. It is labelled "Report generated", with that time.
- Everything else is carried over as it is, including the three different quality notions on the Dashboard (the Sample Quality card's mean Q level, the sample table's grade from the unclassified share, the alerts' estimate): they are recorded in the checklist and in the note as an open question for the project owner, not changed in a port.

Frontend:

- New code under `frontend/src/dashboard/` (the Dashboard remainder), `frontend/src/report/` (the pathogen report dialog), `frontend/src/reports/` (the Reports page, a lazily loaded route), `frontend/src/shell/` (the throughput tile). The initial bundle stays within 250 kB JavaScript and 60 kB CSS gzip.
- Components contain no decision logic; the state-literal fence holds. Fixed vocabulary in a words file per page with a `// dash:` citation per entry, checked by `tests/test_frontend_words_match_dash.py` (extend it to the new words files); the page's own words in `OWN_WORDS` with a reason.
- The browser computes only what plan 3a allowed: which loaded rows pass a filter (the sample table has no filter in Dash and gets none), how old a timestamp is (the shared age rule), and sorting a table by a number the API sent. Nothing else.
- Design rules as plan 3a: red only for ACTION REQUIRED and watched organisms; amber for caution and not measured; green only for an earned ALL CLEAR; a status, quality grade, alert level or depth is shown by its word and icon, never by green or red. Every component has loading, empty, stale and error states. The DOM holds roughly the visible set.
- A pipeline report is opened in a new tab through its served URL; the MultiQC report is also embedded in a same-origin `iframe` whose `sandbox` attribute allows scripts and nothing else. The `/v2` content security policy gains exactly `frame-src 'self'`.
- Zero external requests.
- Working budgets, measured on the 96-barcode tree with 129 watched hits (`tests/e2e/conftest.py::dataset_96x129`) and on the 3,100-taxa tree of plan 3a: `GET /dashboard/samples` at most 64 kB at 96 samples; `GET /alerts/{taxid}/report` at most 32 kB; `GET /run/notices` at most 16 kB; at most 3,000 DOM elements on the Dashboard at 96 samples with the dialog closed; a report change reaches the Dashboard's tiles within 3 s on the small tree.
- Documentation and code comments use modest scientific language.

## Review Focus

1. A detection exists for a barcode whose report the operator opens from the Organisms page while the Dashboard's panel shows the same organism: the dialog's reads, attribution, read support and validation must equal the alert card's, by one path. Pinned in Task 5, `test_report_and_alert_card_agree`.
2. Two browser tabs and the Dash tab poll at different moments: the general alerts' history (new, resolved) must not depend on which reader came first. Pinned in Task 4, `test_one_computation_per_epoch_whatever_the_readers`.
3. A pipeline report file is opened while another tab has applied a different results folder, or a crafted key or a symbolic link points outside the results folder. The served file must come from the session's folder and the path guard must refuse the rest. Pinned in Task 8, `test_report_file_comes_from_the_sessions_folder` and `test_report_key_cannot_escape_the_folder`.
4. A pipeline report's HTML tries to load a script from the internet, or to call `/api/v1/` with the page's cookies. The served page must make no external request and run in a unique origin. Pinned in Task 8 (headers) and Task 12, `test_report_page_makes_no_external_request`.
5. At 96 barcodes the sample table must sort by sequences analysed and by size as numbers, select a sample through the URL, and stay within the DOM budget. Pinned in Task 9, "sorts by sequences as numbers", and Task 12, `test_dashboard_dom_budget_at_96`.

## File Structure

```
docs/parity/dashboard.md, reports.md          checklists (Organisms' 3b rows settled in organisms.md)
nanometa_live/
  viewmodels/dashboard.py       DashboardView, SampleTableRow, gather_dashboard, build_sample_table
  viewmodels/notices.py         Notice, NoticeList, gather_notices (memo per dir and epoch)
  viewmodels/throughput.py      ThroughputView, ThroughputBuffer (server side)
  viewmodels/pathogen_report.py PathogenReport and parts, gather_pathogen_report
  viewmodels/reports.py         ReportsView and parts, gather_reports
  core/utils/reports_loader.py  resolve_report_path(results_dir, key); set_reports_dir removed
  api/dashboard.py, api/reports.py, api/models.py, api/hub.py (throughput), api/frontend.py (frame-src)
  app/tabs/dashboard_tab.py, dashboard_render.py (new), reports_tab.py, app/app.py (/reports route)
scripts/dump_api_fixtures.py    + dashboard, notices, report, reports fixtures
frontend/src/dashboard/  Tiles, QualityCard, SampleTable, NoticeList, WaitingBanner, FreshnessBadge (+tests)
frontend/src/report/     PathogenReportDialog, ReferenceLinks, DetectionMeta (+tests), words.ts
frontend/src/reports/    ReportsPage, PerformancePanel, ReadTrend (SVG), TaxpastaTable, AssemblyPanel,
                         PipelineReports, MultiqcEmbed (+tests), words.ts
frontend/src/shell/      ThroughputTile (+test)
tests/e2e/test_v2_dashboard_remainder.py, test_v2_reports.py
```

---

### Task 1: Checklists for the Dashboard remainder and Reports

**Files:** Create `docs/parity/dashboard.md`, `docs/parity/reports.md`; modify `docs/parity/organisms.md` (its `left out: plan 3b` rows become `open`, to be settled in Tasks 10 and 11); `tests/test_parity_checklists.py` only if a new page needs nothing new (it should need nothing).

- [ ] **Step 1:** write both checklists in the format of `docs/parity/README.md`, front matter `state: in progress`, one row per visible element and per truthfulness rule of INV-E (sections 2, 6, 7) and INV-D (sections 2, 6, 7). Rows for state-changing controls are `left out: Phase 4` (Export Results, acknowledge, dismiss, refresh, the Validation-tab jump); the three quality notions get one row each and one row for the open question; the two corrections get rows.
- [ ] **Step 2:** run `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): checklists for the Dashboard remainder and Reports`.

---

### Task 2: The Dashboard view model

**Files:** Create `nanometa_live/viewmodels/dashboard.py`, `tests/test_viewmodels_dashboard.py`.

**Interfaces:**
- Consumes: `_calculate_overall_status`, `_collect_samples_data`, `_estimate_quality_score` (`app/tabs/dashboard_helpers.py`); `get_classification_stats`; `count_organisms_found`; the Sample Quality thresholds and words in `dashboard_tab.py:371-386` (move them to the view model as constants and make `dashboard_tab.py` and `modern_components.py`'s `QualityScoreBadge` import them, in this commit: one definition); `first_batch_seen` (`app/utils/first_batch.py`); the waiting banner's 10 minute cut-off (`dashboard_tab.py:1130`).
- Produces (frozen dataclasses, JSON-safe):

```python
@dataclass(frozen=True)
class QualityCard:
    level: str            # excellent | good | fair | poor | pending | no_reads | error
    label: str            # the word Dash shows
    mean_q: Optional[float]; mean_q_text: str       # "Q17.3"
@dataclass(frozen=True)
class DashboardView:
    sample: str           # "All Samples" or the name
    state: str            # ok | no_results | no_output | not_measured | error (as OrganismsView)
    title: str; message: str
    sequences_analysed: Optional[int]
    organisms_found: Optional[int]
    quality: QualityCard
    waiting: Optional[str]          # the waiting banner's sentence, or None
    data_changed_at: Optional[float]
@dataclass(frozen=True)
class SampleTableRow:
    sample: str; display_name: str
    status: str; status_label: str            # processing | no_reads | complete | needs_review | issue | error
    grade: str; grade_label: str              # today's "Sample Quality" column
    reads: Optional[int]; bases: Optional[int]; bases_text: str
    n50: Optional[int]; n50_text: str
    species: Optional[int]
    match_rate: Optional[float]; match_rate_text: str
    negative_control: bool; has_output: bool
def gather_dashboard(*, config, sample, main_dir, running: bool, run_started_at: Optional[float],
                     has_output: bool = True) -> DashboardView: ...
def build_sample_table(*, config, main_dir, samples: Sequence[SampleInfo]) -> Tuple[SampleTableRow, ...]: ...
```

Decisions: every value equals what Dash shows today for the same inputs (Step 1's oracle); the states follow plan 3a's rule (always load; `no_output` only when nothing loaded and `has_output` is false and no report file exists, through `sample_has_report_file`); the waiting sentence appears only while a run is active, before the first batch, and for at most 10 minutes; the table row's numbers are the values Dash formats today, its texts are Dash's texts.

- [ ] **Step 1: Write the failing tests**: an oracle against today's callbacks (`update_dashboard_metrics`, `update_quality_card`, `update_dashboard_sample_table`, `toggle_waiting_banner`), extracted with `tests/dash_test_utils.get_callback_fn`, over generated trees (aggregate, one sample, a sample without output, a sample not measured, 96 samples, seqkit and NanoPlot QC, a negative control): the visible texts equal; `test_sequences_analysed_is_root_plus_unclassified`; `test_quality_card_levels_at_each_threshold` (20, 15, 10 and both sides); `test_waiting_sentence_window` (before the first batch, after it, after 10 minutes, not running); `test_table_numbers_and_texts_agree` (each `_text` is today's string; each number is the value it was formatted from); `test_a_sample_with_a_report_is_never_no_output` (manifest lists it as failed).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. No module-level cache. Functions under 80 lines.
- [ ] **Step 4:** run the tests and `pytest tests/test_dashboard_tab_callbacks.py tests/test_payload_budgets.py tests/test_verdict_entry_fence.py tests/test_cache_inventory.py -o addopts=""`; expected PASS.
- [ ] **Step 5:** commit `feat(viewmodels): the Dashboard view and the sample table`.

---

### Task 3: The throughput tile on the server

**Files:** Create `nanometa_live/viewmodels/throughput.py`; modify `nanometa_live/api/hub.py`, `nanometa_live/api/models.py` (`RunStatusResponse.throughput: ThroughputViewModel`), `tests/test_state_hub.py`.

**Interfaces:** `ThroughputBuffer.advance(status: Mapping, now: float, results_dir: str) -> None` (wraps `advance_throughput` and `compute_rates` from `app/utils/throughput.py`; the buffer is reset when the results directory changes, as Dash's client buffer is, audit C9); `ThroughputView(state: str  # idle | normal | stalled, text: str, rates: ...)` with Dash's words from `_render_throughput_tile` (`dashboard_tab.py:1252`).

- [ ] **Step 1: Write the failing tests**: the view equals Dash's tile for a sequence of statuses (idle; files arriving; no progress for longer than the stall limit; a results-directory switch resets); `test_quiet_tick_cost_unchanged_with_throughput` (call counts: one `check_data_freshness`, no parse, no file access from the throughput step: patch `os.stat`/`os.scandir` to count inside the step); `test_throughput_in_run_status`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; advance the buffer in the hub's run step (`_observe_run`) under the existing lock; `/run/status` serialises it; a `run.status` event is already published when the status changes, so no new event.
- [ ] **Step 4:** run the tests, the per-poll gate; expected PASS.
- [ ] **Step 5:** commit `feat(api): the throughput tile computed on the server`.

---

### Task 4: One general-alerts computation per epoch

**Files:** Create `nanometa_live/viewmodels/notices.py`, `tests/test_viewmodels_notices.py`; modify `nanometa_live/core/utils/loader_utils.py` and `scripts/perf/instrument.py` (reset paths), `tests/test_cache_inventory.py`.

**Interfaces:** `Notice(kind: str  # pathogen | quality | pipeline, level: str, icon: str, message: str, at: float, at_text: str)`, `NoticeList(notices: Tuple[Notice, ...], counts: Mapping[str, int])`; `gather_notices(*, config, main_dir, status, available_samples) -> NoticeList`: calls `_generate_alerts` and the engine once per (results directory, freshness epoch), memoised (at most 4 directories; epoch 0 bypasses the memo as the loaders do); `clear_notices_memo()`.

- [ ] **Step 1: Write the failing tests**: `test_one_computation_per_epoch_whatever_the_readers` (three readers in one epoch: one engine call; history identical whichever reads first); `test_a_new_epoch_computes_again`; `test_quality_message_says_estimated` (the correction: the message for a sample graded "Good" carries "estimated" and its source); `test_notices_equal_todays_list_otherwise` (oracle against `update_dashboard_alerts`'s output texts, apart from the correction); `test_memo_is_reset_by_both_paths`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; the correction changes the engine's message template in `core/utils/alert_engine.py` (the one place it is written), so Dash and the API carry it alike.
- [ ] **Step 4:** run the tests and `pytest tests/test_alert_engine*.py tests/test_dashboard_tab_callbacks.py tests/test_cache_inventory.py -o addopts=""` (name the alert-engine tests that exist; any that pin the old message text get only that string changed, listed in the report).
- [ ] **Step 5:** commit `feat(viewmodels): one general-alerts computation per epoch; the estimated quality is worded as an estimate`.

---

### Task 5: The pathogen report view model

**Files:** Create `nanometa_live/viewmodels/pathogen_report.py`, `tests/test_viewmodels_pathogen_report.py`.

**Interfaces:**
- Consumes: `_build_report_payload_inner`, `_pathogen_payload`, `_unwatched_payload`, `_lookup_sample_breakdown`, `build_reference_links`, `compute_detection_confidence`, `build_detection_meta` (`app/tabs/dashboard_helpers.py`; the last returns Dash HTML today: its data parts move into the view model and the HTML part into Dash's renderer in Task 11); the alert panel's cards (`viewmodels/alerts.py`); attribution through `samples_for_detection`; validation through `validation_badge_text`.
- Produces: `PathogenReport(taxid, ncbi_taxid, name, common_name, annotation, category, bsl, threat_level, threat_label, threat_meaning, reads, abundance, abundance_text, read_support, read_support_label, taxid_validation_label, action: Optional[str], action_level: str, notes: Tuple[str, ...], references: Tuple[ReferenceLink, ...], samples: Tuple[ReportSample, ...], validation: Tuple[ValidationBadgeText, ...], generated_at: float, generated_at_text: str)`, `ReferenceLink(label, url)`, `ReportSample(name, display_name, reads, negative_control)`; `gather_pathogen_report(*, config, main_dir, taxid, sample: Optional[str], snapshot_alerts) -> Optional[PathogenReport]` (None when the taxid is neither a card of the current panel nor a watched entry of the view: the route's 404).

- [ ] **Step 1: Write the failing tests**: an oracle against `handle_view_report`'s 17 outputs (texts) for a watched detection, an unwatched organism opened from the Organisms page, a grafted organism, an organism shared by two entries, a negative control in the breakdown; `test_report_and_alert_card_agree` (Review Focus 1: reads, attribution, read support and validation equal the alert card's for the same taxid); `test_references_never_link_a_wrong_record` (CLAUDE.md "Pathogen Report modal references": NCBI only for a real taxid or a resolved link; GTDB only when resolved; Select Agents always; no CDC bioterrorism URL); `test_generated_at_is_labelled_as_such` (the correction); `test_taxid_validation_is_labelled_taxonomy_id`; `test_unknown_taxid_is_none`.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** run with `pytest tests/test_report_modal_taxid_resolution.py tests/test_dashboard_helpers*.py -o addopts=""`. **Step 5:** commit `feat(viewmodels): the pathogen report`.

---

### Task 6: Dashboard, notices and report routes; fixtures

**Files:** Create `nanometa_live/api/dashboard.py`, `tests/test_api_dashboard.py`; modify `nanometa_live/api/models.py`, `nanometa_live/api/app.py`, `scripts/dump_api_fixtures.py`, generated schema, types and fixtures.

**Interfaces:** `GET /dashboard`, `GET /samples/{sample}/dashboard`, `GET /dashboard/samples`, `GET /run/notices`, `GET /alerts/{taxid}/report?sample=` with response models carrying `epoch` and `results_dir` from one snapshot, the folder handed to the view (plan 3a's rule), the sample gate and the taxid gate before any loader, a guard that answers an unexpected exception as the view's error state.

- [ ] **Step 1: Write the failing tests**: one per route for each state; `test_unknown_sample_is_404_and_calls_no_loader`, `test_unknown_taxid_is_404_and_calls_no_loader`; `test_one_snapshot_per_response` (folder switched without a tick); `test_payload_budgets_at_96` (`/dashboard/samples` at most 64,000 bytes, `/alerts/{taxid}/report` at most 32,000, `/run/notices` at most 16,000); `test_routes_add_nothing_to_the_tick` (recording mocks on a real tick); fixtures `dashboard.*`, `dashboard_samples.*`, `notices.*`, `pathogen_report.*` (every state, the corrections, a grafted organism, a negative control).
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement; regenerate the schema, the types and the fixtures. **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py`, `npm --prefix frontend run check:api`. **Step 5:** commit `feat(api): the Dashboard, notices and pathogen report routes`.

---

### Task 7: The Reports view model

**Files:** Create `nanometa_live/viewmodels/reports.py`, `tests/test_viewmodels_reports.py`.

**Interfaces:** `ReportsView(performance: Optional[PerformanceView], taxpasta: Optional[TaxpastaView], assembly: AssemblyView, pipeline_reports: Tuple[PipelineReport, ...], multiqc_key: Optional[str])`; `PerformanceView(kpis: Tuple[Kpi, ...], estimate_note: str, batch_reads: Tuple[int, ...], alerts: Tuple[PerfAlert, ...])` (batch reads capped to the last 2,000 batches, the count of dropped batches stated); `AssemblyView(state: str  # off | failed | declined | produced | awaiting, title, message, assemblies: Tuple[AssemblyBlock, ...], declined: Tuple[DeclinedTarget, ...])`; `PipelineReport(key, label, produced: bool, label_not_produced: str)`; `gather_reports(*, config, main_dir) -> ReportsView`. The words, constants and decisions come from `app/tabs/reports_helpers.py` and `reports_tab.py` (`USABLE_ASSEMBLY_DEPTH`, `LOW_COVERAGE_ASSEMBLY`, `ESTIMATE_NOTE`, `_assembly_coverage`, `_declined_rows`, `_assembly_failed_tasks`, `_name_by_taxid`), moved so that Dash imports them.

- [ ] **Step 1: Write the failing tests**: an oracle against `render_reports_content`'s visible texts for: batch mode, real-time mode with stats, assembly off, failed, declined (every closed `reason`), produced at low and usable depth, a `low_depth_override` artifact (its text carries "fragments"), taxpasta present and absent, each report produced and not; `test_assembly_panel_is_never_empty` (CLAUDE.md "build_assembly_panel never returns """); `test_estimated_reads_are_labelled`; `test_batch_reads_are_capped_and_the_cap_is_stated`.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** run with `pytest tests/test_reports*.py tests/test_assembly*.py -o addopts=""`. **Step 5:** commit `feat(viewmodels): the Reports view`.

---

### Task 8: Serving report files through the API

**Files:** Create `nanometa_live/api/reports.py`, `tests/test_api_reports.py`; modify `nanometa_live/core/utils/reports_loader.py` (`resolve_report_path(results_dir, key)`; `set_reports_dir` and its global removed), `nanometa_live/app/app.py` (the Dash `/reports/<key>` route resolves the folder from the active session or, without one, from the request's configuration the same way), `nanometa_live/api/frontend.py` (`frame-src 'self'`), `tests/test_frontend_serving.py`.

- [ ] **Step 1: Write the failing tests**: `test_report_file_comes_from_the_sessions_folder` (two folders; the session switched; the served file is the session's); `test_report_key_cannot_escape_the_folder` (an unknown key, `..`, an encoded slash, a symbolic link inside the folder pointing outside it, a file replaced by a directory: each 404 with no file read outside); `test_report_response_headers` (the sandbox policy and `nosniff` exactly as in Global Constraints, and the media type by extension; a trace text file as `text/plain`); `test_large_trace_is_capped` (a trace over 5 MB is served truncated with a stated last line, not loaded whole into memory: stream it); `test_v2_csp_allows_same_origin_frames_only`; `test_dash_route_has_no_process_global` (two tabs on two folders do not overwrite each other).
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement; `GET /reports` serves the view, `GET /reports/files/{key}` the file. **Step 4:** run with `tests/test_frontend_serving.py tests/test_server_composition.py`, regenerate schema and types. **Step 5:** commit `feat(api): report files served from the session's folder, sandboxed`.

---

### Task 9: Dashboard remainder in React; the throughput tile

**Files:** Create in `frontend/src/dashboard/`: `Tiles.tsx`, `QualityCard.tsx`, `SampleTable.tsx`, `NoticeList.tsx`, `WaitingBanner.tsx`, `FreshnessBadge.tsx` with tests; `frontend/src/shell/ThroughputTile.tsx` with test; modify `DashboardPage.tsx`, `dashboard/words.ts` (bring its comments to the parseable citation form, so the words fence covers it), `api/keys.ts`, `queries.ts`, `events.ts` (`results.changed` and `config.changed` invalidate the new keys), `tests/test_frontend_words_match_dash.py`.

- [ ] **Step 1: Write the failing tests** (plain `it(` titles): "the tiles show the API's numbers and each state's title and message"; "a sample not measured shows no zero"; "the quality card shows its word and icon, never green or red"; "sorts by sequences as numbers" and "sorts by size as numbers"; "a row click selects the sample through the URL"; "the table marks negative controls and samples without output"; "the notice list groups by kind and shows each message verbatim"; "the waiting banner shows the sentence only when the API sends one"; "the freshness badge dates the data with the shared age rule"; "the throughput tile shows the API's state and text"; the words-fence extension fails on a planted uncited entry in `dashboard/words.ts`.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement in the Dashboard's order (INV-E section 2). **Step 4:** `typecheck`, `lint`, `test`, `build`, `size`. **Step 5:** fill the checklist rows; commit `feat(frontend): the Dashboard remainder and the throughput tile`.

---

### Task 10: The pathogen report dialog; help texts

**Files:** Create `frontend/src/report/PathogenReportDialog.tsx`, `ReferenceLinks.tsx`, `DetectionMeta.tsx`, `words.ts` with tests; modify `frontend/src/dashboard/AlertCard.tsx` (a "View Report" control), `frontend/src/organisms/OrganismCard.tsx` (the "Details" control), the Dashboard and Organisms help texts (Dash's dashboard help modal, the Organisms help card and operator guide) as words with citations.

- [ ] **Step 1: Write the failing tests**: "opens from an alert card and from an organism card with the same report"; "shows every field the API sends, verbatim"; "links only the references the API sends, in a new tab, with no external request on open"; "labels the time as Report generated"; "Print prints the dialog only" (a print stylesheet; assert the rule exists); "a 404 for a taxid shows the server's sentence"; "the help texts are the cited Dash words"; the dialog traps focus and closes on Escape (axe).
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement; the dialog's state (open, taxid, sample) is in the URL (`report`, keeping `sample`), so a reload keeps it. **Step 4:** frontend gates. **Step 5:** settle the Organisms checklist's plan-3b rows; commit `feat(frontend): the pathogen report dialog and the help texts`.

---

### Task 11: The Reports page in React; Dash renders from the new view models

**Files:** Create `frontend/src/reports/` (page, panels, `ReadTrend.tsx` as an SVG polyline with an accessible table of the same numbers, `words.ts`) with tests; the route `/reports` (lazy) and its navigation link; create `nanometa_live/app/tabs/dashboard_render.py`; modify `dashboard_tab.py`, `reports_tab.py`, `reports_helpers.py`; create `tests/test_dashboard_dual_rendering.py`, `tests/test_reports_dual_rendering.py`.

- [ ] **Step 1: Write the failing tests**: React: "each assembly state shows its title and message, never an empty card"; "a decline shows its depth and shortfall"; "the read trend has its numbers in an accessible table"; "a report not produced says so and offers no link"; "MultiQC is embedded sandboxed and opens in a new tab". Python: dual-rendering tests comparing Dash's rendered output with the API's JSON for the Dashboard tiles, the table, the notices, the report dialog's 17 outputs and the Reports tab, in the form of `tests/test_organisms_dual_rendering.py`; `update_quality_card`, `update_dashboard_metrics`, `update_dashboard_sample_table`, `update_dashboard_alerts`, `handle_view_report`, `update_throughput_tile`, `toggle_waiting_banner`, `render_reports_content` call the view models and no loader directly.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement; every component id, Store, Output and the background `generate_export` stay as they are; existing tests unedited except patch targets of moved names (list each). **Step 4:** the full suite, code-size and per-poll gates, frontend gates. **Step 5:** commit `feat: the Reports page; the Dashboard and Reports tabs render from the view models`.

---

### Task 12: Catalogue entries and browser tests

**Files:** Modify `frontend/src/catalogue/entries.tsx` and its test; create `tests/e2e/test_v2_dashboard_remainder.py`, `tests/e2e/test_v2_reports.py`.

- [ ] **Step 1: Write the failing tests**: catalogue entries for every new fixture and each new component in its four states, marked as example data; browser: `test_dashboard_dom_budget_at_96` (at most 3,000 elements, dialog closed); `test_sample_table_selection_sets_the_url`; `test_report_dialog_from_both_surfaces_agrees`; `test_a_report_change_reaches_the_tiles_within_3_s`; `test_report_page_makes_no_external_request` (serve a report file that references an external script and an `/api/v1/` fetch: no external request is made; the fetch is refused or carries no session); `test_multiqc_embed_loads_sandboxed`; `test_payload_budgets_in_the_browser`; axe and no external requests in both schemes for `/v2/`, `/v2/reports` and the open dialog.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** the e2e suite twice, frontend gates, `scripts/capture_catalogue.py` (image count). **Step 5:** commit `test(e2e): the Dashboard remainder, the report dialog and Reports; catalogue entries`.

---

### Task 13: Documentation, the finished checklists, measurements

**Files:** Modify `docs/parity/dashboard.md`, `reports.md`, `organisms.md` (all `state: complete`), `docs/api-reference.md`, `docs/developer-guide.md`, `frontend/README.md`, `CLAUDE.md`, `CHANGELOG.md`; create `docs/audit/react-dashboard-reports-phase3b-2026-11-28.md`.

- [ ] **Step 1:** settle every open row, with tests (write the smallest missing test, shown failing first); `tests/test_parity_checklists.py` passes with all three complete.
- [ ] **Step 2:** the note, in the sections of plan 3a's note, every number with its source; the three quality notions as an open question for the project owner, stated with what each measures; the corrections; the defects found in today's Dash tabs.
- [ ] **Step 3:** references and CLAUDE.md: the rules this plan established (one general-alerts computation per epoch; the throughput buffer on the server; report files from the session's folder, sandboxed; the `frame-src` addition), each with its test; known limits.
- [ ] **Step 4:** run every gate (full suite, code-size, per-poll, fixtures check, frontend gates, e2e, wheel); record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Dashboard and Reports checklists complete`, `docs: the Dashboard remainder, the pathogen report and Reports`.
