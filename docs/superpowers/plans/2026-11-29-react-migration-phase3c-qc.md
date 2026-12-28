# React Migration Phase 3c (Quality Control) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a read-only Quality Control page at `/v2/qc` that reaches parity with the read-only parts of the Dash QC tab (stage strip, guidance banner, Base Quality and Read Statistics cards, Sample Breakdown table, the four processing charts, the technical statistics, the help card and dialog), with every number, band and word decided once in Python and rendered by both interfaces.

**Architecture:** As plans 3a and 3b. The decisions now spread over six callbacks, two card builders in `organism_components.py` and the summary loader move into view models under `nanometa_live/viewmodels/` (`qc_cards.py`, `qc.py`, `qc_table.py`, `qc_charts.py`). Each Dash callback loads through one input function (`load_qc_inputs`) and renders one part of the view; the API serialises the same objects from the request thread. The run-wide table and charts are memoised per (results folder, freshness epoch); the per-sample view is not. Charts are drawn in React as plain SVG from numbers the API sends, in the lazily loaded QC route.

**Tech Stack:** As plan 3a. No new runtime dependency on either side. Dash keeps plotly for its own figures, built from the view's series.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md` ("Goals and working targets", "Target architecture", "Technology choices", "API and event contract" Phase 3 row, "Phases and gates", "Invariants"). Decision records 0011 to 0013. Survey: `docs/parity/inventory-2026-11-28-other-tabs.md`, section B (cited as INV-B; research, not requirement: where it and the code differ the code is right, e.g. the table shows no Pass rate or N50 column). Pattern and lessons: plans 3a and 3b, their notes `docs/audit/react-organisms-phase3a-2026-11-28.md` and `docs/audit/react-dashboard-reports-phase3b-2026-11-28.md`, and CLAUDE.md "API and state hub". The developer guide's "Adding a data page" section is binding.

**Preconditions:**

- Runs on a new local branch `feat/react-migration-phase3c` created from `feat/react-migration-phase1` once plan 3b and its residual fixes are merged into it. Nothing is pushed, no pull request; never commit to `dev`.
- Python tests: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-tmp` (`-o addopts=""` for named files). Frontend: `npm --prefix frontend run <script>`. Browser tests: `NANOMETA_E2E=1` on `tests/e2e/`.
- Binding lessons of 3a and 3b on every dispatch: a test is written and shown failing before its code; a test of behaviour that already holds is shown failing by a deliberate break, then reverted; a file listing or manifest never gates a load; parallel implementers in one tree are told which files the other edits and stage only their own; every task that changes a `/v2` page re-runs the browser tests for it.

## Rulings on the spec

1. **Charts are SVG, not plotly.js, in this plan.** The spec's technology list names "a plotly.js partial bundle behind an in-house wrapper, with figures built in Python at first", and plan 3a's series table gave 3c the first plotly.js charts. The QC page has two cumulative line charts (one point per sample), two bar charts (one bar per sample, at most 96) and a sparkline of at most 150 values (fastp runs only). These need no layout engine. plotly.js's smallest partial bundle is of the order of 1 MB minified (several hundred kB gzip; from its published package size, not measured here), which would be the QC route's whole chunk for lines and bars. 3b's read trend (`frontend/src/reports/ReadTrend.tsx`) showed the approach. Cost: no zoom, pan or PNG download on the React charts (each chart gets an accessible table of its numbers instead); plotly.js is expected in plan 3d, where the Sankey layout is computed in Python. The QC chunk budget is 20 kB gzip JavaScript.
2. **No AG Grid.** The spec lists AG Grid; the table is a plain table with the pagination of 3b's Dashboard sample table (25 a page, 10/25/50/100), sorted in the browser by numbers the API sends. AG Grid's generic per-column filter is not ported (a browser filter needs a stated grammar and a case file; at 96 rows sort and pagination serve the comparison).
3. **The technical statistics are computed in the request thread, not in the hub** (INV-B section 9 suggested the hub). Plan 3a's rule holds: nothing is added to a hub tick.

## Global Constraints

Server side:

- The API is read-only, under `/api/v1`, changed only by addition. New routes: `GET /qc`, `GET /samples/{sample}/qc`, `GET /qc/samples`, `GET /qc/charts`, `GET /qc/export`, `GET /samples/{sample}/qc/export` (CSV, `text/csv`). No new event type, no new field on an existing model.
- Page data is computed in the request thread from the loader caches. Nothing is added to `StateHub.tick`; a quiet tick stays one `check_data_freshness` call and no report parse (`tests/test_state_hub.py`).
- A sample name from a URL is used only after it is found in the hub's current sample list; otherwise HTTP 404 with a sentence and no loader call. "All Samples" is served by the routes without `{sample}`.
- No endpoint answers HTTP 500 for a state its view can describe: a missing results folder, a sample without output, a sample not measured and a loader failure are view states (`ok | no_results | no_output | not_measured | error`, as `OrganismsView`), each with words from Python. The state follows plan 3a's rule: always load; `no_output` only when nothing loaded, `has_output` is false and `sample_has_report_file` finds no report.
- Two memos are added, both keyed on (results folder realpath, loader freshness epoch), epoch 0 bypassing, at most 4 folders, each wired into `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches` and named in `tests/test_cache_inventory.py`: `qc_table._table_memo` and `qc_charts._charts_memo`. The per-sample view has no memo (chopper's counts and NanoPlot output sit outside the epoch's watched folders; their own loaders' memos keep a request cheap).
- No per-tick loader work is added to a Dash callback: every QC callback keeps its `interval_tick_is_redundant` / `interval_tick_is_redundant_store` gate and its tab gating (`tests/test_tab_gating.py` passes unedited; the stage strip and guidance stay ungated, as now).
- `update_qc_stats` stays a background callback and takes its inputs only from Stores: `qc-stats-due` (chopper's `(reads_in, reads_kept)` pair, computed by the main-process gate `gate_qc_stats`, as now), `backend-status` (`files_waiting`, the inbox count), `app-config` (the amplicon flags), `results-fingerprint`, `selected-sample`, `qc-stats-rendered-fp`. QC reads no watchlist and no database profile; a test proves the worker's lines need no process singleton. `export_qc_plots` (background, takes the four figure States and `app-config`) is left out: Phase 4, unchanged.
- `viewmodels/` imports neither pydantic nor fastapi; response models in `api/models/qc.py`; the Dash app still starts without fastapi, uvicorn, a2wsgi and pydantic (`tests/test_server_composition.py`).
- Reads totals are `get_classification_stats` (root plus unclassified); chopper's counts are always its own in/kept pair (`load_chopper_counts`), never mixed with SeqKit's or Kraken2's count; a pass rate and a removal breakdown are stated only when a pre-filter count was measured (CLAUDE.md "One read filter, three QC tools"); the latest-batch load builds no unreadable-reports list.
- A decimal quantity is sent as a number and as its text; integers as numbers only; `None` means not measured and is never sent or shown as 0.
- Every existing test passes without edits unless a task names the edit. Coverage floor, code-size gate (functions over 80 lines, files over 800 lines) and the per-poll gate with the CI arguments (`python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`) are not relaxed. No back-compatibility aliases: a moved name's importers and tests change in the same commit.

Corrections to the current interface (each is a statement Dash makes today that is not what it measures; each is a checklist row marked as a correction, and Dash takes it too):

- C1. Base pairs when only Kraken2 reports exist are `reads * 1500`, shown as "Base Pairs". They become not measured; the base-pair charts state why.
- C2. "Raw reads (before filtering)" can show `realtime_batch_stats`' `estimated_total_reads` when no fastp or chopper count exists (Barcelona follow-up). The raw count is fastp's or chopper's only; otherwise "not recorded".
- C3. The technical lines and the table show `0` and `0%` for what was not measured (no Kraken2 report, no QC output, no batch). They show the not-measured mark.
- C4. "Files awaiting processing" lists only the inbox's top level, so a `by_barcode` run reads 0. It becomes the inbox count the header uses (`files_waiting`, which counts sample folders) minus files processed, clamped at 0. One function decides when that count exists: `inbox_files_from_status(status)` returns `files_waiting` when the status records a run in this process (`running`, `completed` or `stopped_run`), else None (not measured).
- C5. The Kraken2 fallback of the charts reads report files with `pd.read_csv`, bypassing the loaders' stability window and caches. It goes through `load_kraken_data` per sample, timed by the sample's newest output (`freshness_map_for_fingerprint`).
- C6. The charts follow no sample but sit under the selected barcode, and the "over time" charts have one point per sample at its file's last write. A caption from Python says both, and names the source (fastp, SeqKit, Kraken2).
- C7. The N50 word ("Good / Fair / Short") uses the whole-genome bands in amplicon mode while its colour uses the amplicon bands. Word and level follow the same band.
- C8. The stage strip's "Last updated HH:MM:SS" is the render time. It states when the results last changed (`data_changed_at`, as 3b's Dashboard), aged in React by the shared age rule.
- C9. The help dialog says the charts use "pre-filtered, raw" data "per batch" and lists fastp's default filter parameters. It states what the charts and lines measure and that the filter is the configured one.
- C10. The CSV export computes its own pass rate and quality rows. It is built from the view, so it states the page's numbers.

Carried over unchanged and recorded for the owner (Open questions): the table's status thresholds (70/50) against the rate cells' and stage strip's (80/50, amplicon 50/25 on the strip only), the word "Complete" for a classification rate, and the guidance banner's thresholds.

Frontend:

- New code under `frontend/src/qc/` (the page, a lazily loaded route `/qc` with a navigation link) and `frontend/src/charts/` (`LineChart`, `BarChart`, `Sparkline`, plain SVG, each with an accessible table of the same numbers). The initial bundle stays within 250 kB JavaScript and 60 kB CSS gzip (182.5 / 40.3 kB at the end of 3b); the QC chunk within 20 kB gzip JavaScript.
- Components contain no decision logic; the state-literal fence holds (QC levels are `good | fair | poor | not_measured`, statuses `complete | review | issue | no_data` are sent with labels; neither may equal a verdict or run-state literal in component code). Fixed vocabulary in `frontend/src/qc/words.ts`, each entry under a `// dash: <file>` citation, added to `WORDS_FILES` in `tests/test_frontend_words_match_dash.py`.
- The browser computes only: sorting the table by numbers the API sent (`position` restores Dash's order; `status_rank` orders statuses, Issue first), and the shared age rule. No new browser rule, so no new case file.
- Design rules as 3a/3b: red only for ACTION REQUIRED and watched organisms; amber for caution and not measured; green only for an earned ALL CLEAR. A band, status or guidance tone is shown by its word and icon, never by green or red: Dash's green/amber/red cells, Q20/Q30 colours, stage-strip delta and guidance boxes become neutral or amber in React (rows marked "ported with correction", as REP-06). Every component has loading, empty, stale and error states. The DOM holds roughly the visible set: the charts section and the technical statistics render, and `/qc/charts` is requested, only when opened.
- Zero external requests; the `/v2` content security policy is unchanged.
- Working budgets on `dataset_96x129_qc` (Task 11) and the small tree: `GET /qc/samples` at most 64 kB at 96 samples; `GET /qc/charts` at most 32 kB; `GET /samples/{sample}/qc` at most 16 kB; at most 3,000 DOM elements on the QC page at 96 samples with charts and technical statistics closed, 3,500 with both open; a report change reaches the stage strip within 3 s on the small tree; a sort redraws within 100 ms with no request; a warm `GET /samples/{sample}/qc` under 5 ms at 96 samples (it is invalidated by `run.status`). Every timing is recorded with the 1-minute load average.
- Documentation and code comments use modest scientific language.

## Review Focus

1. A chopper run on a nanometanf that publishes no counts files, or whose counts file is incomplete: raw reads, pass rate and removal breakdown must read "not recorded", never 100% passed and never the batch-stats estimate (C2). Pinned in Task 3, `test_no_pre_filter_count_is_not_recorded_never_estimated`.
2. A barcode with SeqKit output and no Kraken2 report yet (the first minute of a real-time run), or the reverse: classified and unclassified are not measured, not "0 (0%)", the read-set note states no mismatch against an absent count, and the guidance judges only what was measured. Pinned in Task 3, `test_qc_without_classification_is_not_a_zero_rate`.
3. The technical lines computed in Dash's background worker, a fresh process with empty caches and singletons, must equal the API's view for the same inputs. Pinned in Task 10, `test_the_worker_lines_equal_the_api_view`.
4. An amplicon configuration (`chopper_minlength: 200`): Q20, Q30, N50 and the stage strip's classification bands relax, every word matches its band in both interfaces, and an Apply that changes it refetches the React page (`config.changed`). Pinned in Task 2, `test_amplicon_bands_and_words_agree`, and Task 8, "config.changed refetches the QC view".
5. New chopper counts land while no watched folder changes (the counts sit outside the epoch's folders): the per-sample view reads them on the next request, and a running run's `run.status` refetches it. Pinned in Task 3, `test_new_chopper_counts_are_read_without_an_epoch_move`, and Task 8, "run.status refetches the QC view".

## File Structure

```
docs/parity/qc.md                     checklist
nanometa_live/
  viewmodels/qc_cards.py      bands and words; Banded, BaseQualityView, ReadStatisticsView, ReadSetNote
  viewmodels/qc.py            QcInputs, load_qc_inputs, StageStrip, Guidance, TechnicalStats, QcView,
                              gather_qc, qc_csv
  viewmodels/qc_table.py      QcTableRow, QcTable, gather_qc_table (memo)
  viewmodels/qc_charts.py     QcPoint, QcBar, QcCharts, gather_qc_charts (memo)
  api/qc.py, api/models/qc.py, api/app.py (wiring)
  app/tabs/qc_tab.py, app/tabs/qc_render.py (new), app/tabs/qc_tab_helpers.py,
  app/components/organism_components.py (the two cards render from the views), app/layouts/qc_layout.py (help text)
  core/utils/qc_loaders.py    get_sample_statistics_summary's decisions move to qc_table
scripts/dump_api_fixtures.py  + qc, qc_samples, qc_charts fixtures
frontend/src/charts/          LineChart, BarChart, Sparkline (+tests)
frontend/src/qc/              QcPage, StageStrip, Guidance, QualityCards, QcSampleTable, QcCharts,
                              TechnicalStats, QcHelp (+tests), words.ts
frontend/src/components/Pager.tsx   moved from dashboard/SampleTable.tsx
tests/e2e/test_v2_qc.py
```

---

### Task 1: The QC checklist

**Files:** Create `docs/parity/qc.md`.

- [ ] **Step 1:** write the checklist in the format of `docs/parity/README.md` (`page: Quality Control`, `dash_tab: qc-tab`, `state: in progress`, prefix `QC-`): one row per visible element and per truthfulness rule of INV-B sections 2, 3, 4, 6 and 7, checked against the code (`qc_layout.py`, `qc_tab.py`, `qc_tab_helpers.py`, the two cards, `get_sample_statistics_summary`). One row per correction C1 to C10; one per React colour correction; `left out: Phase 4` for the plot export and its dialog; `not ported:` for the column filter and plotly's zoom and download, each with its reason.
- [ ] **Step 2:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): the Quality Control checklist`.

---

### Task 2: Bands, words and the two cards

**Files:** Create `nanometa_live/viewmodels/qc_cards.py`, `nanometa_live/viewmodels/qc.py` (`QcInputs` only), `tests/test_viewmodels_qc_cards.py`.

**Interfaces:**
- Consumes: the thresholds and words now in `BaseQualityCard` and `ReadStatisticsCard` (`app/components/organism_components.py`), `fastp_quality_rates`, `aggregate_fastp_read_stats`, `read_set_note` (`qc_tab_helpers.py`), `summarize_seqkit_rows`. The amplicon flag stays `_is_amplicon_mode(config)` in `qc_tab_helpers.py` (also read by the Validation tab); callers pass its result as `amplicon`.
- Produces (frozen dataclasses, JSON-safe):

```python
@dataclass(frozen=True)
class Banded:
    value: Optional[float]; text: str        # "87.3%", "1.2K bp"; NO_VALUE_TEXT when None
    level: str                               # good | fair | poor | not_measured
    label: str                               # "Good", "Not recorded", "Normal", ...
@dataclass(frozen=True)
class ReadSetNote:
    caption: str; mismatch: Optional[str]
@dataclass(frozen=True)
class BaseQualityView:
    source: str                              # fastp | seqkit
    q20: Banded; q30: Banded; accent: str    # level of the card's accent
    total_bases: int; total_bases_text: str; total_bases_detail: str
    curve: Tuple[float, ...]                 # at most 150 values; empty unless fastp
    curve_note: Optional[str]                # the SeqKit "not available" sentence
    read_set: Optional[ReadSetNote]
@dataclass(frozen=True)
class ReadStatisticsView:
    source: str
    mean_length: float; mean_length_text: str; mean_length_detail: str
    length_change_pct: Optional[float]; length_change_text: Optional[str]
    n50: Banded; gc: Banded
    read_set: Optional[ReadSetNote]
def base_quality_view(inputs: "QcInputs", *, amplicon: bool) -> Optional[BaseQualityView]: ...
def read_statistics_view(inputs: "QcInputs", *, amplicon: bool) -> Optional[ReadStatisticsView]: ...
```

This task creates `QcInputs` in `qc.py` with the fields the two builders read (`fastp_payloads`, `seqkit`, `classified`, `unclassified`; Task 3's block lists them) and Task 3 adds the rest. `None` from a builder is the card's empty state (Dash's "No Quality Data" / "No Read Statistics"). Each builder keeps its own callback's fallback condition (base card: SeqKit when fastp gives no bases; read card: SeqKit when fastp gives no mean length).

- [ ] **Step 1: Write the failing tests**: an oracle against today's `BaseQualityCard` and `ReadStatisticsCard` output (visible texts and the colour each band maps to) over fastp payloads with and without q20/q30 fields, SeqKit pooled rows, a curve of 10 and of 200 values, amplicon on and off; `test_amplicon_bands_and_words_agree` (Review Focus 4: for Q20, Q30 and N50 at each threshold and both sides, `level` and `label` change at the same value in both modes; this is C7 and fails today for N50); `test_not_recorded_is_not_poor` (finding Q2); `test_read_set_note_needs_both_counts`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; the card builders in `organism_components.py` are not changed yet (Task 10).
- [ ] **Step 4:** run the tests and `pytest tests/test_amplicon_polish.py tests/test_amplicon_settings.py tests/test_fastp_quality_rates.py tests/test_seqkit_pooled_summary.py -o addopts=""`; expected PASS.
- [ ] **Step 5:** commit `feat(viewmodels): QC bands, words and the two quality cards`.

---

### Task 3: The per-sample QC view

**Files:** Modify `nanometa_live/viewmodels/qc.py`; create `tests/test_viewmodels_qc.py`.

**Interfaces:**
- Consumes: Task 2; `load_fastp_data`, `load_fastp_card_payloads`, `load_seqkit_stats`, `load_chopper_counts`, `load_kraken_data`, `get_classification_stats`, `sample_has_report_file`; `compute_qc_stat_lines`, `_build_stage_strip`'s rules, `qc_guidance_issues` (their decisions move here; the Dash builders become renderers in Task 10).
- Produces:

```python
_UNSET = object()
@dataclass(frozen=True)
class QcInputs:
    fastp_stats: Mapping[str, Any]; fastp_payloads: Tuple[Mapping[str, Any], ...]
    seqkit: Optional[Mapping[str, Any]]      # summarize_seqkit_rows result plus total_reads
    chopper: Optional[Tuple[int, int]]       # (reads_in, reads_kept)
    classified: Optional[int]; unclassified: Optional[int]   # None: no Kraken2 report read
    processed_files: Optional[int]           # realtime_batch_stats file_count; None: none
    inbox_files: Optional[int]               # backend-status files_waiting; None: no backend
def load_qc_inputs(*, config, main_dir, sample, chopper=_UNSET,
                   inbox_files: Optional[int] = None) -> QcInputs: ...
def inbox_files_from_status(status: Optional[Mapping[str, Any]]) -> Optional[int]: ...   # C4
@dataclass(frozen=True)
class StageSlot:
    heading: str; count: Optional[int]; count_text: str; note: Optional[str]; subtitle: str
@dataclass(frozen=True)
class StageStrip:
    raw: StageSlot; filtered: StageSlot; classified: StageSlot
    filter_delta_text: str; classification_rate: Banded
    data_changed_at: Optional[float]
@dataclass(frozen=True)
class Guidance:
    tone: str                                # none | good | review | action
    lead: Optional[str]; items: Tuple[str, ...]; body: Optional[str]
@dataclass(frozen=True)
class StatLine:
    key: str                                 # the Dash output id, e.g. "qc-reads-passed"
    text: str; value: Optional[int]
@dataclass(frozen=True)
class QcView:
    sample: str; state: str; title: str; message: str
    amplicon_mode: bool
    stage: Optional[StageStrip]; guidance: Guidance
    base_quality: Optional[BaseQualityView]; read_statistics: Optional[ReadStatisticsView]
    technical: Tuple[StatLine, ...]          # the ten lines, in Dash's order
def gather_qc(*, config, main_dir, sample, has_output: bool = True,
              data_changed_at: Optional[float] = None, inbox_files: Optional[int] = None,
              chopper=_UNSET) -> QcView: ...
def error_qc_view(sample: Optional[str], message: str) -> QcView: ...
def qc_csv(view: QcView) -> str: ...          # C10: one row per measured line and card value
```

Decisions: every text equals what Dash shows today for the same inputs except C2, C3, C4, C8, C10; each part keeps its callback's fallback chain (stage strip: fastp's before-count, else chopper; filtered from Kraken2, else SeqKit); `chopper=_UNSET` loads the counts, a passed value (the gate's pair or None) is used as given.

- [ ] **Step 1: Write the failing tests**: an oracle against `update_stage_strip`, `update_qc_action_guidance` and the body of `update_qc_stats` (texts), extracted with `tests/dash_test_utils.get_callback_fn`, over generated trees (fastp; chopper with counts; SeqKit only; NanoPlot only; aggregate and one sample; amplicon), apart from the corrections; `test_no_pre_filter_count_is_not_recorded_never_estimated` (Review Focus 1, C2: a `realtime_batch_stats` estimate and no counts file; an incomplete counts file); `test_qc_without_classification_is_not_a_zero_rate` (Review Focus 2, C3); `test_new_chopper_counts_are_read_without_an_epoch_move` (Review Focus 5: write a counts file, leave the epoch, call again); `test_files_awaiting_counts_sample_folders` (C4: `inbox_files` 12, processed 5 gives 7; a `by_barcode` inbox, which reads 0 today, is counted; `inbox_files_from_status` of an idle status that never ran is None and the line shows the mark); `test_the_strip_dates_the_data_not_the_render` (C8); `test_states_follow_the_report` (a manifest-failed sample with a report is `ok`; nothing on disk and `has_output` false is `no_output`; else `not_measured`); `test_csv_states_the_page_numbers` (C10).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. No module-level cache. Functions under 80 lines; split `qc.py` if it nears 800 lines.
- [ ] **Step 4:** run the tests and `pytest tests/test_qc_tab_callbacks.py tests/test_qc_tab_helpers.py tests/test_qc_guidance_issues.py tests/test_chopper_counts.py tests/test_qc_base_quality_sample_scope.py -o addopts=""`; expected PASS.
- [ ] **Step 5:** commit `feat(viewmodels): the per-sample QC view; raw counts, zeros and waiting files stated as measured`.

---

### Task 4: The Sample Breakdown table

**Files:** Create `nanometa_live/viewmodels/qc_table.py`, `tests/test_viewmodels_qc_table.py`; modify `nanometa_live/core/utils/qc_loaders.py` (`get_sample_statistics_summary` returns measures; its status words and glyphs move to the view), `nanometa_live/core/utils/loader_utils.py` and `scripts/perf/instrument.py` (reset paths), `tests/test_cache_inventory.py`.

**Interfaces:**

```python
@dataclass(frozen=True)
class QcTableRow:
    sample: str; display_name: str; position: int     # Dash's row order
    reads_cumul: Optional[int]; rate_cumul: Banded    # 80/50 bands of the rate cells
    reads_latest: Optional[int]; rate_latest: Banded
    mean_q: Banded                                    # 15/10 bands; None for fastp (blank)
    status: str; status_label: str; status_rank: int  # complete|review|issue|no_data; 70/50
    negative_control: bool
@dataclass(frozen=True)
class QcTable:
    state: str; message: str; rows: Tuple[QcTableRow, ...]
def gather_qc_table(*, config, main_dir) -> QcTable: ...    # memo (realpath, epoch)
def clear_qc_table_memo() -> None: ...
```

`status_rank`: issue 0, review 1, complete 2, no_data 3 (Dash sorts the glyph-prefixed words by code point; recorded as a correction in React only). A rate with no Kraken2 reads is not measured (C3). The row set and order are `get_available_samples`', as today, so Dash and the API share one memo key.

- [ ] **Step 1: Write the failing tests**: an oracle against `update_per_sample_table`'s row dicts (every visible field) over fastp, NanoPlot, SeqKit, batch and real-time-incremental trees and 96 samples, apart from C3; `test_status_and_cells_keep_their_own_thresholds` (rate 75: status complete, cell fair; pins today's two rules for the owner); `test_status_rank_orders_issue_first`; `test_one_build_per_epoch` and `test_memo_is_reset_by_both_paths`; `test_latest_batch_builds_no_unreadable_list`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; measure the build at 96 samples (median of 10, load average) for the note.
- [ ] **Step 4:** run the tests and `pytest tests/test_qc_loaders*.py tests/test_qc_summary_quality_cells.py tests/test_nanoplot_read_once.py tests/test_cache_inventory.py -o addopts=""`; tests that pin the old status strings get only those strings changed, listed in the report.
- [ ] **Step 5:** commit `feat(viewmodels): the QC Sample Breakdown table, built once per epoch`.

---

### Task 5: The processing charts

**Files:** Create `nanometa_live/viewmodels/qc_charts.py`, `tests/test_viewmodels_qc_charts.py`; modify the reset paths and `tests/test_cache_inventory.py`.

**Interfaces:**

```python
@dataclass(frozen=True)
class QcPoint:
    sample: str; at: float; at_text: str              # the sample's file time
    cumul_reads: int; cumul_bases: Optional[int]
@dataclass(frozen=True)
class QcBar:
    sample: str; display_name: str; reads: int; bases: Optional[int]
@dataclass(frozen=True)
class QcCharts:
    state: str; message: str
    source: str                                       # fastp | seqkit | kraken2 | none
    caption: str                                      # C6
    bases_note: Optional[str]                         # C1, when bases are not measured
    points: Tuple[QcPoint, ...]; bars: Tuple[QcBar, ...]
def gather_qc_charts(*, config, main_dir) -> QcCharts: ...   # memo (realpath, epoch)
def clear_qc_charts_memo() -> None: ...
```

Source chain as `update_qc_plots`: fastp (`load_fastp_per_sample`), else SeqKit (`seqkit_plot_rows`), else Kraken2 through `load_kraken_data` per sample of `get_available_samples` (C5), with times from `freshness_map_for_fingerprint`.

- [ ] **Step 1: Write the failing tests**: an oracle against `update_qc_plots`' four figures (x, y and titles) for fastp and SeqKit trees; `test_kraken_only_base_pairs_are_not_measured` (C1); `test_kraken_fallback_goes_through_the_loader` (C5: a report inside its stability window is not read; a patched `pd.read_csv` is never called); `test_caption_names_the_source_and_says_all_samples` (C6); `test_the_selected_sample_does_not_change_the_charts`; `test_one_build_per_epoch`, `test_memo_is_reset_by_both_paths`.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** run with `pytest tests/test_qc_plot_seqkit_rows.py tests/test_cache_inventory.py -o addopts=""`. **Step 5:** commit `feat(viewmodels): the QC charts' series; estimated base pairs removed`.

---

### Task 6: QC routes, export and fixtures

**Files:** Create `nanometa_live/api/qc.py`, `nanometa_live/api/models/qc.py`, `tests/test_api_qc.py`; modify `nanometa_live/api/app.py`, `nanometa_live/api/models/__init__.py`, `scripts/dump_api_fixtures.py`, the generated schema (`docs/api/openapi-v1.json`), types (`frontend/src/api/schema.d.ts`) and fixtures.

**Interfaces:** `QcResponse(epoch, results_dir, view: QcViewModel)`, `QcTableResponse(epoch, results_dir, table)`, `QcChartsResponse(epoch, results_dir, charts)`, each with a `from_view` classmethod; the routes of Global Constraints, one snapshot per response (the folder handed to the view), `data_changed_at` from `snap.data_changed_at`, `inbox_files` from `inbox_files_from_status(snap.status)`, the sample gate before any loader, a guard that answers an unexpected exception as the view's error state. The export routes answer `text/csv` with `Content-Disposition: attachment; filename="qc_report_<sample or all_samples>.csv"` from `qc_csv`.

- [ ] **Step 1: Write the failing tests**: one per route for each view state; `test_unknown_sample_is_404_and_calls_no_loader` (`..`, an encoded slash, "All Samples", an old barcode); `test_one_snapshot_per_response` (folder switched without a tick); `test_payload_budgets_at_96` (`/qc/samples` at most 64,000 bytes, `/qc/charts` at most 32,000, `/samples/{s}/qc` at most 16,000); `test_routes_add_nothing_to_the_tick` (recording mocks on a real tick); `test_warm_sample_view_under_5_ms_at_96` (median of 20, asserts under 5 ms; a failure is reported for a ruling, never relaxed in the test); `test_export_is_the_views_csv`; fixtures `qc.*` (all samples, fastp, chopper, SeqKit only, amplicon, read-set mismatch, not measured, no output, error), `qc_samples.*` (every status, 96, empty), `qc_charts.*` (fastp, SeqKit, Kraken2 only, empty).
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement; regenerate schema, types and fixtures. **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py tests/test_server_composition.py`, `npm --prefix frontend run check:api`. **Step 5:** commit `feat(api): the Quality Control routes and CSV export`.

---

### Task 7: SVG charts

**Files:** Create `frontend/src/charts/LineChart.tsx`, `BarChart.tsx`, `Sparkline.tsx`, `charts.css` with tests.

**Interfaces:** `LineChart({ title, points: { x: number; xText: string; y: number | null }[], yLabel, caption?, filled?: boolean })`, `BarChart({ title, bars: { key: string; label: string; value: number | null }[], yLabel, caption? })`, `Sparkline({ values: readonly number[], refs: readonly { y: number; label: string }[], max: number })`. A `null` value is a gap (line) or an absent bar with its label, never a zero. Each chart has an accessible table of the same numbers (visually hidden, as ReadTrend) and a `<title>` per point and bar with its formatted number (`formatCount`). Colours from the theme's neutral and accent tokens only.

- [ ] **Step 1: Write the failing tests** (plain `it(` titles): "draws one bar per value and a gap for null"; "a lone point between gaps is drawn"; "the numbers are in an accessible table"; "labels 96 bars without overlap by thinning the axis labels, all in the table"; "uses no red or green"; "the sparkline draws its reference lines with their labels".
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** `typecheck`, `lint`, `test`, `build`, `size` (initial bundle unchanged: the components are imported only by the QC route). **Step 5:** commit `feat(frontend): SVG line, bar and sparkline charts`.

---

### Task 8: The QC page: stage strip, guidance, cards, technical statistics, help

**Files:** Create in `frontend/src/qc/`: `QcPage.tsx`, `StageStrip.tsx`, `Guidance.tsx`, `QualityCards.tsx`, `TechnicalStats.tsx`, `QcHelp.tsx`, `words.ts`, `qc.css` with tests; modify `frontend/src/router.tsx` (lazy `/qc`), the shell navigation, `frontend/src/api/keys.ts`, `queries.ts`, `events.ts`, `tests/test_frontend_words_match_dash.py`; `nanometa_live/app/layouts/qc_layout.py` (C9, test first in `tests/test_qc_help_text.py::test_help_states_what_the_charts_measure`); create `tests/e2e/test_v2_qc.py` (first tests).

**Interfaces:** `INVALIDATES`: `results.changed` and `config.changed` invalidate `keys.qcAll` (view, table, charts); `run.status` invalidates the per-sample view only; `samples.changed` invalidates the view. The sample is the root `sample` URL parameter; no `keepPreviousData` across samples.

- [ ] **Step 1: Write the failing tests**: Dash help text test (C9, Python); React: "the stage strip shows the three slots and the deltas as sent, never a zero for a missing count"; "the stage strip ages its data time with the shared age rule"; "the guidance shows its lead and items verbatim, caution never red, good never green"; "the cards show their words and icons, not recorded is a caution, never green or red"; "the read-set note and its mismatch are shown under the card"; "the sparkline is shown only when the API sends a curve"; "the technical statistics render only when opened, ten lines verbatim"; "each state shows its title and message"; "a new sample starts from loading, not from the previous sample's view"; "config.changed refetches the QC view" (Review Focus 4); "run.status refetches the QC view" (Review Focus 5); "the help card and dialog are the cited Dash words"; the words fence fails on a planted uncited entry in `qc/words.ts`. Browser: `test_qc_page_loads_with_no_external_request` and axe in both schemes.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** correct the Dash help text first (C9), then implement in the Dash tab's order (INV-B section 2). **Step 4:** `typecheck`, `lint`, `test`, `build`, `size`; `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`. **Step 5:** fill the checklist rows; commit `feat(frontend): the QC page's strip, guidance, cards, statistics and help`.

---

### Task 9: The QC page: Sample Breakdown and charts

**Files:** Create `frontend/src/qc/QcSampleTable.tsx`, `QcCharts.tsx` with tests; move the pager of `frontend/src/dashboard/SampleTable.tsx` to `frontend/src/components/Pager.tsx` (the Dashboard table's tests pass unedited); modify `QcPage.tsx`, `words.ts`, `tests/e2e/test_v2_qc.py`.

- [ ] **Step 1: Write the failing tests**: "the table groups Cumulative and Latest batch under their headings"; "sorts by filtered reads and by rate as numbers, not measured last"; "sorting by Sample restores the server's order"; "sorts statuses by the rank the API sends"; "pages at 25 with 10, 25, 50 and 100 offered"; "a not-measured rate shows the mark, never 0%"; "marks negative controls"; "the charts are requested only when the section opens"; "the base-pair charts state why bases are not measured and draw no bars" (C1); "each chart shows the caption the API sends" (C6). Browser: `test_charts_section_requests_once_when_opened`.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** frontend gates; `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`. **Step 5:** fill the checklist rows; commit `feat(frontend): the QC Sample Breakdown and charts`.

---

### Task 10: Dash renders from the QC view models

**Files:** Create `nanometa_live/app/tabs/qc_render.py`, `tests/test_qc_dual_rendering.py`; modify `qc_tab.py`, `qc_tab_helpers.py` (builders that only decided move out; `build_qc_figures` takes `QcCharts`), `organism_components.py` (`BaseQualityCard(view: BaseQualityView)`, `ReadStatisticsCard(view: ReadStatisticsView)`), `qc_layout.py` only if a renderer needs an id it lacks (none expected).

- [ ] **Step 1: Write the failing tests**: dual rendering in the form of `tests/test_organisms_dual_rendering.py`: for each fixture tree, Dash's rendered texts of the stage strip, guidance, both cards, the ten lines, the table rows and the four figures equal the API's JSON; `test_the_worker_lines_equal_the_api_view` (Review Focus 3: call `update_qc_stats`' function with Store values only, `get_watchlist_manager` and the database-profile reader patched to raise and the loader caches cleared; the lines equal `/samples/{s}/qc`'s); `test_callbacks_call_the_view_models_and_no_loader` (patch the loaders in `qc_tab`'s namespace to raise); `test_csv_download_is_the_views_csv` (C10); `test_figures_are_built_from_the_series` (C1, C6 reach Dash).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; the stage strip passes the time its `results-fingerprint` Store carries as `data_changed_at` (as Dash's caller of `gather_dashboard` does) and every caller takes `inbox_files_from_status(backend-status)`; every component id, Store, Output, gate and the background `export_qc_plots` stay as they are; Dash keeps its own colours for each level (the React colour corrections do not reach Dash); remove the code the views replace (`compute_qc_stat_lines`, the status words in the loader, the Kraken2 `pd.read_csv` branch); existing tests unedited except patch targets of moved names and tests of removed code, each listed in the report.
- [ ] **Step 4:** the full suite, code-size and per-poll gates, frontend gates, `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`; the smoke-test skill's tab check of the QC tab (no callback exception, clean console).
- [ ] **Step 5:** commit `feat(qc): the Dash QC tab renders from the view models`.

---

### Task 11: Catalogue entries and browser tests at scale

**Files:** Modify `frontend/src/catalogue/entries.tsx` and its test, `tests/e2e/conftest.py` (a new fixture `dataset_96x129_qc`: `dataset_96x129` plus per-sample SeqKit TSVs and chopper counts files, so the existing budgets are not moved), `tests/e2e/test_v2_qc.py`.

- [ ] **Step 1: Write the failing tests**: catalogue entries for every QC fixture and each QC component in its four states, marked as example data; browser: `test_qc_dom_budget_at_96` (at most 3,000 elements closed, 3,500 with both sections open; no skeleton left, count unchanged over 1 s); `test_a_report_change_reaches_the_stage_strip_within_3_s` (small tree, run active, MutationObserver); `test_sort_redraws_within_100_ms_without_a_request`; `test_payload_budgets_in_the_browser`; `test_requests_per_run_status_on_the_qc_page`; `test_export_link_downloads_csv`; axe and no external requests in both schemes for `/v2/qc` with both sections open.
- [ ] **Step 2:** run; expected FAIL. **Step 3:** implement. **Step 4:** the e2e suite twice; frontend gates; `scripts/capture_catalogue.py` (image count). **Step 5:** commit `test(e2e): the Quality Control page at 96 barcodes; catalogue entries`.

---

### Task 12: Documentation, the finished checklist, measurements

**Files:** Modify `docs/parity/qc.md` (`state: complete`), `docs/api-reference.md`, `docs/developer-guide.md` (the SVG chart components and when plotly.js is used instead), `frontend/README.md`, `CLAUDE.md`, `CHANGELOG.md`; create `docs/audit/react-qc-phase3c-2026-11-29.md`.

- [ ] **Step 1:** settle every open row, with tests (the smallest missing test, shown failing first); `tests/test_parity_checklists.py` passes.
- [ ] **Step 2:** the note, in the sections of plan 3b's note: every budget with its bound, figure, method, date, load average, repetitions and source; the corrections; the defects found in the Dash tab; the rulings on the spec; the open questions below.
- [ ] **Step 3:** CLAUDE.md "API and state hub": the rules this plan established (QC decided in `viewmodels/qc*.py`; the two memos; the worker's Stores; SVG charts and the chunk budget; C1 to C10), each with its test; known limits (chopper and NanoPlot outside the epoch, the table memo not keyed on NanoPlot, no column filter, no chart zoom or download).
- [ ] **Step 4:** every gate (full suite, code-size, per-poll, fixtures check, frontend gates, e2e, wheel with `NANOMETA_REQUIRE_FRONTEND=1`); record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Quality Control checklist complete`, `docs: the Quality Control page`.

---

## Open questions for the project owner

Recorded here and in the note; none is answered by this plan.

1. **Classification-rate thresholds and words.** The table's Status says Complete at 70% classified, Review at 50%, else Issue; the rate cells and the stage strip use 80/50 (the strip relaxes to 50/25 in amplicon mode, the table does not); the help card says 80/50. The Dashboard table's "Sample Quality" grade (Good below 30% unclassified, Fair below 50%) is the same measure at the same 70/50 split under other words. Which thresholds and words should hold, and should "Complete", which reads as "processing finished", name a classification rate?
2. **The "over time" charts.** Each point is one sample at its QC file's last write, so in a real-time run they show no history. Keep them with the new caption, replace them with a per-batch series from `seqkit/<sample>/batch_stats/`, or drop them?
3. **Base pairs with only Kraken2 reports.** The plan stops showing `reads * 1500` (C1). Is a labelled estimate wanted instead?
4. **Charts without plotly.js.** The React QC charts lose zoom, pan and image download (ruling 1). Acceptable for this page, with plotly.js reserved for the Taxonomy page?
5. **The guidance banner.** Its thresholds (pass rate 60/75%, 40% classified, 1,000 sequences) and its lead "Action needed:" are carried over; React draws it as a caution, not red, beside the verdict's ACTION REQUIRED. Should the wording change so that it cannot be read as the verdict?
