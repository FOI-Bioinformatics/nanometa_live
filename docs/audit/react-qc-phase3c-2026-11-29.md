# The Quality Control page (Phase 3c): checklist and measurements, 2026-11-30

Verification of the work planned in
`docs/superpowers/plans/2026-11-29-react-migration-phase3c-qc.md` (Task 12),
on the local branch `feat/react-migration-phase3c`, created from
`feat/react-migration-phase1` at `d71e931`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each task
with its own review; the execution ledger and the task reports and reviews
are kept with the plan workspace
(`.superpowers/sdd/2026-11-29-react-migration-phase3c-qc/`, outside the
repository's tracked files). "Ledger line N" below refers to `progress.md`
there; "Task N report" to `task-N-report.md`. The file name carries the
plan's date (2026-11-29); the work ran from 19:45 on 2026-11-29 to 02:20 on
2026-11-30.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner, and the whole-branch review of this
plan follows this note.

## Outcome

The read-only React interface at `/v2` now has a Quality Control page at
`/v2/qc` with the read-only parts of the Dash QC tab: the stage strip, the
guidance banner, the Base Quality and Read Statistics cards with the
"After filtering" heading, the Export QC Report link, the Sample Breakdown
table, the four processing charts with their caption, the technical
statistics and the help card and dialog. Every number, band and word is
decided once in `nanometa_live/viewmodels/qc*.py`; the API serialises the
views and the Dash tab renders from them since Task 10. The parity checklist
`docs/parity/qc.md` (100 rows) is complete, with no open row.

All working budgets of the plan were met on the generated 96-barcode tree
(`dataset_96x129_qc`) and the small tree, on this machine, in browser tests:
`/qc/samples` 39,012 bytes (bound 64,000), `/qc/charts` 20,197 bytes (bound
32,000), `/samples/barcode48/qc` 2,620 bytes (bound 16,000), 1,292 DOM
elements with the charts and technical statistics closed (bound 3,000) and
2,950 with both open (bound 3,500), a report change reached the stage strip
in at most 1.0 s on the small tree (bound 3 s), a sort redrew in at most
8.1 ms with no request (bound 100 ms), and a warm per-sample request took
2.41 ms (median of 20, serial script; bound 5 ms). The QC route's chunk is
9.15 kB gzip JavaScript (budget 20 kB) and the initial bundle is unchanged
at 182.9 kB and 40.3 kB gzip. Seventeen statements of the Dash QC tab that were
not what it measured were corrected in both interfaces (C1 to C17, section
"Corrections"; C16 and C17 in the final review's fix wave). Not done: Export Plots (Phase 4), a column filter, chart
zoom, pan and download (ruling 1), any measurement in a live run with this
page open, on a field laptop, on Linux, or in Firefox or Safari, and the
operator review.

Gates on the code state of this note (section "Gates"): full suite 7253
passed, 176 skipped, 5 xfailed; code-size and per-poll cost gates OK; the
fixtures check unchanged; `qc_request_time --check` 2.41 ms; frontend
typecheck, lint, 583 tests, build, size and check:api pass; the browser
suite 54 passed; the wheel and sdist checks 18 passed with
`NANOMETA_REQUIRE_FRONTEND=1`.

## What was built

- **Server, views.** `viewmodels/qc_cards.py` (Task 2, `ea5cc64`,
  `63b692d`, `78ae5a0`): the bands and words of the two cards.
  `viewmodels/qc_inputs.py` and `viewmodels/qc.py` (Task 3, `81df15b`,
  `e93023d`, `9ff652b`): the inputs of one selection, read in one place
  (`load_qc_inputs`), and the stage strip, guidance, technical lines, view
  states and CSV (`gather_qc`, `qc_csv`). `viewmodels/qc_table.py` (Task 4,
  `4437510`, `ba882ea`): the Sample Breakdown, memoised per epoch.
  `viewmodels/qc_charts.py` (Task 5, `aab5f3f`, `2a832a2`, `547298e`): the
  charts' series, memoised per epoch. The snapshot-count memo in
  `qc_inputs` (Task 6, `157c4df`).
- **Server, routes.** `api/qc.py` and `api/models/qc.py` (Task 6, `6a0231e`,
  `ace5644`; `31187c8`): `/qc`, `/samples/{sample}/qc`, `/qc/samples`,
  `/qc/charts`, `/qc/export`, `/samples/{sample}/qc/export`, the fixtures and
  `scripts/perf/qc_request_time.py`.
- **Frontend.** `frontend/src/charts/` (Task 7, `e192b62`, `b1dab9e`,
  `60c34ec`, `ef37ddf`): `LineChart`, `BarChart`, `Sparkline`, plain SVG.
  `frontend/src/qc/` (Task 8, `b2a2480`, `d16f371`; Task 9, `fc8985d`,
  `3453fb6`): the page, lazily loaded at `/v2/qc`. The pager's words moved
  to `components/pagerWords.ts` (Task 11, `63c2dab`). Catalogue entries
  (313, from 259) and the browser tests `tests/e2e/test_v2_qc.py` at 96
  barcodes (Task 11, `f9d5487`).
- **Dash.** The QC Help dialog states what the charts and lines measure
  (Task 8, `6a39038`, C9). The Dash QC tab renders from the views through
  `app/tabs/qc_render.py` (Task 10, `681959b` recorded the old output for
  the oracles, `f89be9f`; `qc_tab.py` 1,177 to 498 lines).
- **This task.** `c7b5c5d` (an import cycle, below), `ae5839b` (timestamp
  comparisons), `2d30086` (a stale comment), `a4ea81d` (the browser tests'
  carried items), `4521bdb` (the checklist complete, seven new tests and a
  strict xfail), and the documentation commit with this note.

The branch holds 30 commits from `e3e5db5` (19:45 on 2026-11-29) to
`f9d5487` (01:38 on 2026-11-30) before this task, and this task's six.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment, Python 3.13.0; Playwright with headless Chromium,
  1366x768; Node v25.7.0. The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script
  (`os.getloadavg()[0]` or `uptime`). This task's runs were between 01:59
  and 02:08 on 2026-11-30 at loads of 3.1 to 7.0. Figures are given with
  their source; none is a guarantee.

The scale tree is `dataset_96x129_qc` (`tests/e2e/conftest.py`): the
Dashboard's `dataset_96x129` (96 barcodes, 129 watched hits) plus one SeqKit
table and one chopper counts file per barcode. The latency test uses a small
tree with a run active.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `GET /qc/samples` at 96 samples | at most 64 kB | 38,568 bytes SeqKit and chopper, 40,095 fastp (test client); 39,012 (browser, Task 11 and this task) | `tests/test_api_qc.py::test_payload_budgets_at_96`; `tests/e2e/test_v2_qc.py::test_payload_budgets_in_the_browser` (resource timing, decoded; no compression) | test client: 2026-11-29, not recorded; Task 11: 2026-11-30, 1.99 and 3.66; this task: 3.50 | one request per run; 2 runs in Task 11, 1 here | Task 6 report, Task 11 report, this task |
| `GET /qc/charts` at 96 samples | at most 32 kB | 19,854 and 19,933 bytes (test client, 9-character names); 20,197 (browser) | as above; about 292 bytes per character of sample name, so over 32 kB from about 51 characters (34,644 at 60, computed by a script) | as above | as above | Task 6 report, Task 11 report, this task |
| `GET /samples/{sample}/qc` | at most 16 kB | 2,612 and 3,131 bytes (test client); 2,620 (browser) | as above | as above | as above | Task 6 report, Task 11 report, this task |
| DOM elements on `/v2/qc` at 96 samples, charts and technical statistics closed | at most 3,000 | 1,292 | `test_qc_dom_budget_at_96`: `document.querySelectorAll('*').length` once unchanged over 1 s, no skeleton, 25 table rows | Task 11: 2.08 and 2.49; this task: 3.95 | 1 per run; 2 runs in Task 11, 1 here | Task 11 report, this task |
| DOM elements, both open (4 charts, 192 bars, 10 lines) | at most 3,500 | 2,950 | as above | as above | as above | Task 11 report, this task |
| Report change to the stage strip, small tree, run active | within 3 s | min 0.8, median 1.0, max 1.0 s in every run | `test_a_report_change_reaches_the_stage_strip_within_3_s`: a settled report written with `os.replace`; a MutationObserver times the new classified count | Task 11: 2.07 and 3.81; this task: 3.72 | 5 per run; 2 runs in Task 11, 1 here | Task 11 report, this task |
| Sort redraw at 96 samples | within 100 ms, no request | max 6.0 and 8.1 ms (Task 11), 7.9 ms (this task); medians 1.9 to 2.1 ms; no request | `test_sort_redraws_within_100_ms_without_a_request`: `performance.now()` from the click to the first row naming the expected sample (the DOM commit, not the paint), six sorts; since this task each step asserts that its first row changes | Task 11: 1.99 and 3.66; this task: 3.50 | 6 per run | Task 11 report, this task |
| Warm `GET /samples/barcode48/qc` at 96 samples | under 5 ms | 2.41 ms (Task 11, and this task); 2.45 ms (Task 6); 9.43 ms at 1,920 batch snapshots (Task 6) | `python -m scripts.perf.qc_request_time --check`: TestClient, one warm-up, median of 20, serial | Task 6: 2026-11-29, 4.43; Task 11: 3.60; this task: 2026-11-30 02:01, 5.02 | 20 per run | Task 6 and 11 reports, this task |
| The same request in the browser (not asserted) | (5 ms) | fetch wall median 1.9 and 2.0 ms (max 2.7, 2.8); server request-to-end median 1.7 ms | `test_warm_per_sample_request_time_in_the_browser`: 20 `fetch` with `cache: 'no-store'` from the page | Task 11: 1.99 and 3.66; this task: 3.50 | 20 per run | Task 11 report, this task |
| Warm request work at 96 samples (in the suite) | no report parse, no snapshot parse, at most 125 `os.stat` | 110 `os.stat` at 96 snapshots (14 at none), no `read_csv`, no `json.load`, no `open` | `tests/test_api_qc.py::test_warm_sample_view_does_bounded_work_at_96` (`scripts/perf/instrument.count_syscalls`) | not applicable (call counts) | every suite run | Task 6 report |
| QC chunk | at most 20 kB gzip JavaScript | 5.49 kB (Task 8), 8.85 to 8.98 kB (Task 9), 9.15 kB (Task 11 and this task); CSS 1.55 kB | Vite's build output; `npm run size` does not check lazy chunks | not applicable (sizes) | one build each | reports, this task |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip | 182.9 kB and 40.3 kB (182.5 and 40.3 at the end of plan 3b) | `npm run size` | not applicable (sizes) | one build each | reports, this task |
| Requests per `run.status` on `/v2/qc`, charts open | `/qc` and `/run/status` only | `{/api/v1/qc: 1, /api/v1/run/status: 1}` in each of 3 rounds | `test_requests_per_run_status_on_the_qc_page` | Task 11: 2.14 and 3.42; this task: 3.35 | 3 rounds per run | Task 11 report, this task |
| Hub tick | nothing added | a quiet tick is one `check_data_freshness` call and no report parse; a real tick calls none of the QC builders | `tests/test_api_qc.py::test_routes_add_nothing_to_the_tick`; `tests/test_state_hub.py` | not applicable (call counts) | every suite run | the tests |

View-model and route costs, outside the budgets:

| Measure | Figure | How | Date, load | Source |
|---|---|---|---|---|
| `build_qc_table` at 96 samples | batch: 249.0 ms cold loaders, 99.8 ms warm, 0.1 ms memo hit; real-time 96 x 20 batches: 4,005.8 ms cold, 135.4 ms warm (after C15's glob and stat check, which added about 7 to 10 ms warm) | median of 10, `scripts.perf.fixtures`, 300 taxa per report | 2026-11-29, 3.26 to 3.62 | Task 4 report |
| `gather_qc_charts` at 96 samples | fastp 3.0 ms cold, 0.3 ms warm, 18 us hit; Kraken2-only batch 172.5 / 49.9 ms / 27 us; Kraken2-only real-time 2,441 ms / 57.7 ms / 28 us | median of 10 | 2026-11-29, 3.09 to 3.20 | Task 5 report |
| `/qc/charts`, Kraken2-only real-time, 96 samples | 2,483 ms fully cold (2,460 to 2,562), 394 ms first request after a hub tick, 59.2 ms warm loaders, 1.83 ms memo hit | median of 7 requests | 2026-11-29, 3.73 to 3.85 | Task 6 report |
| Warm per-sample request against batch snapshots | 0 / 96 / 500 / 1,920 snapshots: 2.36 / 4.19 / 11.89 / 42.53 ms before the snapshot memo, 2.33 / 2.67 / 3.99 / 10.79 ms after (at 1,920 the rest is one `stat` per snapshot, 5.8 ms) | median of 20 | 2026-11-29, 3.16 to 3.31 | Task 6 report |
| Warm `gather_qc` at 96 samples | All Samples 6.9 ms (0 snapshots), 5.8 ms (500); one sample 1.6 ms (0), 5.9 ms (500) | median of 20 | 2026-11-30, about 32 (noisy) | Task 10 report |

The per-poll cost gate (CI arguments) on this task's tree passed. Its gated
quantities were equal to the base (ratio 1.00x in every cell printed). Its
informational wall times at n=24 (batch quiet, batch incremental,
real-time quiet, real-time incremental) were 46.0, 53.2, 65.5 and 106.3 ms
at 02:01 (load 5.6 before, 5.3 after); at the end of plan 3b they were
55.8, 60.7, 90.0 and 125.9 ms (load 5.1). The wall times are not gated.

## Open questions for the project owner

Each is stated with what it measures; none is answered here. The first five
are the plan's.

1. **Classification-rate thresholds and words.** The table's Status says
   Complete at 70% classified, Review at 50%, else Issue; the rate cells
   and the stage strip use 80/50 (the strip relaxes to 50/25 in amplicon
   mode, the table does not); the help card says 80/50. The Dashboard
   table's "Sample Quality" grade (Good below 30% unclassified, Fair below
   50%) is the same measure at the same 70/50 split under other words.
   Which thresholds and words should hold, and should "Complete", which
   reads as "processing finished", name a classification rate? Pinned as
   they are (QC-09, QC-45, QC-46;
   `tests/test_viewmodels_qc_table.py::test_status_and_cells_keep_their_own_thresholds`,
   `::test_the_strip_relaxes_in_amplicon_mode_and_the_table_does_not`).
   The help card's classification-rate line goes on, in Dash, to name the
   cells' colours (green, amber, red); React leaves that sentence out,
   because it tells the bands apart by word (QC-78, ported with correction;
   ruling ledger line 110 routes it to this question).
2. **The "over time" charts.** Each point is one sample at its QC file's
   last write, so in a real-time run they show no history. Keep them with
   the new caption (C6), replace them with a per-batch series from
   `seqkit/<sample>/batch_stats/`, or drop them?
3. **Base pairs with only Kraken2 reports.** The plan stopped showing
   `reads * 1500` (C1). Is a labelled estimate wanted instead?
4. **Charts without plotly.js.** The React QC charts have no zoom, pan or
   image download (ruling 1); each has a table of its numbers. Acceptable
   for this page, with plotly.js reserved for the Taxonomy page?
5. **The guidance banner.** Its thresholds (pass rate 60/75%, 40%
   classified above 100 sequences, 1,000 sequences) and its lead "Action
   needed:" are carried over (QC-16, pinned at their boundaries in
   `tests/test_qc_guidance_issues.py`); React draws it as a caution, not
   red, beside the verdict's ACTION REQUIRED. Should the wording change so
   that it cannot be read as the verdict?
6. **The lost Dash render** (section "Defects found", item 18). The remedy
   that `debounce.py` names, a per-tab Store memo as
   `interval_tick_is_redundant_store`, changes the rule CLAUDE.md states
   for the process-wide render memo, so it is left for the owner.
7. **Watching more folders.** chopper's counts, NanoPlot's output and
   `realtime_batch_stats/` are outside the folders whose change moves the
   freshness epoch, as `multiqc/`, `pipeline_info/` and `realtime_stats/`
   are for the Reports page (plan 3b, question 5). The QC page follows them
   on `run.status` and per request; watching them would change the
   fingerprint walk for every page.

## The checklist

`docs/parity/qc.md` holds 100 rows: 55 ported, 37 ported with correction, 5
added in React, 2 not ported with their reason and 1 left out for Phase 4.
Its state is `complete`. Nine rows were open at this task's start (QC-09,
16, 35, 46, 71, 82, 83, 84, 98). Three cite tests that existed (QC-46,
QC-84 and QC-98's passing evidence). For the others the smallest missing
test was written; each pins behaviour that already held, so each was shown
failing against a deliberate change of the product code, reverted
afterwards (`git status` clean of product files after each):

| Row | Test | Deliberate change and result |
|---|---|---|
| QC-09 | `tests/test_viewmodels_qc_table.py::test_the_strip_relaxes_in_amplicon_mode_and_the_table_does_not` | the strip's amplicon bands set to the long-read ones: `assert 'fair' == 'good'`; `STATUS_BANDS` (50, 60): the status read complete |
| QC-16 | `tests/test_qc_guidance_issues.py::test_the_pass_rate_thresholds_at_their_boundaries`, `::test_the_classification_threshold_at_its_boundaries`, `::test_the_sequence_count_threshold_at_its_boundary` | 75 to 70, 40 to 35 with 100 to 99, 1,000 to 900: 4 of 14 cases failed |
| QC-35 | `frontend/src/qc/QcPage.test.tsx` > "each part shows a loading state until its answer arrives" | `QueryFrame` drawing nothing while loading: `expected false to be true` |
| QC-71 | `tests/test_viewmodels_qc.py::test_a_kept_count_above_the_raw_count_shows_no_impossible_share` | the clamp in `_filter_counts` removed: `assert 900 == 1000` (the final review's fix wave removed the clamp as correction C17; the test is now `::test_a_kept_count_above_the_raw_count_states_no_share`) |
| QC-82 | `tests/test_debounce_keeps_tab_news.py::TestAnIntervalTickWithNothingNewIsStillSkipped::test_the_qc_tab_skips_a_redundant_interval_tick` | the check in `_skip` removed, and separately the one in `gate_qc_stats`: `DID NOT RAISE PreventUpdate` each |
| QC-83 | `tests/test_viewmodels_qc.py::test_read_totals_are_root_plus_unclassified` | the reads column summed in `load_qc_inputs` (strip `600 == 1000`), in `qc_charts._kraken_samples` (bars), in `qc_loaders` (table `(600, 83.3) == (1000, 90.0)`): each failed |
| QC-98 | `tests/test_viewmodels_qc_charts.py::test_a_per_file_sample_is_dated_by_its_own_files` (strict xfail) | records the open defect; with `--runxfail` it fails, S1 dated 200 s late |

The first QC-82 run failed on the test's own argument (the rendered-
fingerprint Store holds the bare hash, not the Store's dict) and was
corrected before the breaks. The first version of the QC-98 test passed:
`pytest.approx` with its default relative tolerance of 1e-6 allows about
1,800 s on an epoch timestamp of 1.8e9 s. With `abs=1e-3` it fails as the
defect predicts. Two existing tests compared chart times the same way
(`test_kraken_fallback_counts_a_real_time_sample`,
`test_a_sample_without_a_file_time_has_no_point`) and were tightened in
`ae5839b`: with the freshness map taking the oldest of a sample's batch
reports, one second older, the old form passed and the tightened one fails.

Rows corrected as documentation in this task: the introduction names C1 to
C15 and the extension of C7 (QC-90); QC-35 states React's skeleton states;
QC-37, QC-54 and QC-58 say that Dash showed the raw sample id before Task 10
(the display name is new in Dash). `docs/parity/dashboard.md` DASH-25 now
states the Pathogen Report's note for a per-sample read that failed
(`SAMPLES_UNREAD_NOTE`; carried from plan 3b).

## Corrections

Each is a statement the Dash QC tab made that was not what it measured. Each
is a checklist row marked "ported with correction", and Dash takes it too,
through the view it renders from since Task 10
(`tests/test_qc_dual_rendering.py::test_the_corrections_reach_dash`).
C1 to C10 are the plan's; C11 to C15 and the extension of C7 were made by
rulings during the plan; C16 and C17 came from the final whole-branch
review (items 3 and 5), which turned QC-72 and QC-71 from `ported` into
`ported with correction` (the counts in "The checklist" include them).

| | Correction | Row | Test |
|---|---|---|---|
| C1 | Base pairs with only Kraken2 reports were reads times 1500, shown as "Base Pairs"; they are not measured, and the base-pair charts say why | QC-58 | `tests/test_viewmodels_qc_charts.py::test_kraken_only_base_pairs_are_not_measured` |
| C2 | "Raw reads (before filtering)" could show the batch statistics' `estimated_total_reads`; the raw count is fastp's or chopper's, else "not recorded" | QC-69 | `tests/test_viewmodels_qc.py::test_no_pre_filter_count_is_not_recorded_never_estimated` |
| C3 | 0 and 0% for what was not measured (no Kraken2 report, QC output or batch); the mark "--" and the status No Data | QC-50, QC-87 | `tests/test_viewmodels_qc_table.py::test_a_rate_without_kraken2_reads_is_not_measured`; `tests/test_viewmodels_qc.py::test_qc_without_classification_is_not_a_zero_rate` |
| C4 | "Files awaiting processing" listed the inbox's top level, so a by_barcode run read 0; it is the backend's inbox count less the files processed, only for a run in this process | QC-74 | `tests/test_viewmodels_qc.py::test_files_awaiting_counts_sample_folders` |
| C5 | The charts' Kraken2 fallback read reports with `pd.read_csv`, bypassing the stability window and caches; it loads each sample through `load_kraken_data`, dated by the sample's newest output | QC-59 | `tests/test_viewmodels_qc_charts.py::test_kraken_fallback_goes_through_the_loader` |
| C6 | The charts follow no sample and the charts over time have one point per sample; a caption says both and names the source | QC-60 | `tests/test_viewmodels_qc_charts.py::test_caption_names_the_source_and_says_all_samples` |
| C7 | The N50 word used the whole-genome bands in amplicon mode while its colour used the amplicon bands; word and level follow one band. Extended by ruling (ledger line 40): the Base Quality accent is the worse of Q20's and Q30's levels, each against its own mode's band (it used fixed 30/45 bands in both modes) | QC-26, QC-90 | `tests/test_viewmodels_qc_cards.py::test_amplicon_bands_and_words_agree`; `::test_the_accent_follows_the_cards_own_bands` |
| C8 | "Last updated HH:MM:SS" was the render time; it is when the results last changed, and no time without one | QC-10 | `tests/test_viewmodels_qc.py::test_the_strip_dates_the_data_not_the_render` |
| C9 | The help dialog said the charts use "pre-filtered, raw" data "per batch" and listed fastp's defaults; it states what the charts and lines measure and that the filter is the configured one | QC-79 | `tests/test_qc_help_text.py::test_help_states_what_the_charts_measure` |
| C10 | The CSV computed its own pass rate and quality rows; it is built from the view | QC-36 | `tests/test_qc_dual_rendering.py::test_csv_download_is_the_views_csv` |
| C11 | The "After filtering" heading named SeqKit whatever fed the cards; it names the cards' source | QC-33 | `tests/test_viewmodels_qc.py::test_the_after_filtering_heading_names_the_cards_source` |
| C12 | For fastp the share removed was stated against the Kraken2 total; the share and the pass rate are against the filter's own kept count (chopper's kept, fastp's after-filtering total) | QC-05 | `tests/test_viewmodels_qc.py::test_the_share_removed_uses_the_filters_own_kept_count` |
| C13 | A card that fell back to SeqKit drew fastp's curve and compared SeqKit's mean length with fastp's raw mean; a card states one source | QC-89 | `tests/test_viewmodels_qc_cards.py::test_a_card_states_one_source` |
| C14 | The strip's first subtitle read "(Chopper)" whatever ran; it names the filter whose count is shown, else the configured QC tool | QC-86 | `tests/test_viewmodels_qc.py::test_the_filter_subtitle_names_the_filter_that_counted` |
| C15 | The latest-batch cells showed the cumulative figures when the newest batch report was present but unreadable or counted no reads; they are not measured then | QC-100 | `tests/test_viewmodels_qc_table.py::test_a_present_but_unreadable_latest_batch_is_not_measured` |
| C16 | The third removal reason was labelled "Too low complexity" while its count is fastp's `too_many_N_reads`; it reads "Too many N bases", in the help dialog too | QC-72 | `tests/test_viewmodels_qc.py::test_the_n_base_line_names_what_it_counts` |
| C17 | A kept count above the input count raised the raw count to the kept one, so the lines read "100.0%" passed and "0 (0.0%)" removed beside the strip's N/A; both counts are stated as read and the pass rate and removal as not recorded | QC-71 | `tests/test_viewmodels_qc.py::test_a_kept_count_above_the_raw_count_states_no_share` |

The React colour corrections (QC-08, 17, 22, 28, 47, 49, 62, 78) show bands,
statuses and guidance tones by word and icon in a neutral or amber tone,
never green or red; they do not reach Dash, which keeps its colour for each
level the view sends.

## Defects found in the Dash tab

Items 1 to 15 are the corrections above, each in Dash as it stood at
`d71e931`. Found besides, and corrected in both interfaces unless marked:

16. **Charts.** The Kraken2 fallback read one report tier for the whole
    folder, so once any sample had a cumulative report a sample still on
    its standard report was left out of every chart (the L1 defect of
    CLAUDE.md; QC-92); it globbed only the top level of `kraken2/`, so a
    real-time sample with only batch deltas drew nothing (QC-93); it dated
    a point by the report file rather than the sample's newest output
    (QC-94); a SeqKit sample without a file was placed at the time of the
    request (QC-95); SeqKit statistics without `sum_len` were drawn as 0
    base pairs (QC-96); the placeholders and the empty and missing-folder
    states were titled unlike the rendered charts (QC-57, QC-61, QC-97).
17. **Not-measured marks.** Dash showed an em dash, "N/A" or a blank for a
    value not measured, in different places; it shows "--" now, the one
    mark the API sends (QC-99).
18. **A discarded Dash render leaves a tab stale (open, not fixed).**
    Pre-existing since `47a7a6d` (2026-06-15); found while writing the Dash
    MultiQC browser test (Task 11). The Reports tab
    (`app/tabs/reports_tab.py:39-41`) and the QC tab's `_skip`
    (`app/tabs/qc_tab.py:112-114`) call `interval_tick_is_redundant` and
    then `mark_rendered` before the result reaches the browser. When
    dash-renderer discards a duplicate executing callback (it keeps only the
    last of duplicate executing callbacks), the next interval-only tick with
    the same fingerprint answers 204, and the tab keeps its previous content
    until the results change or the render memo's 120 s TTL passes
    (`app/utils/debounce.py:110`, `:145`). `debounce.py:97-109` records the
    same failure (the 2026-08-19 Validation freeze) and names
    `interval_tick_is_redundant_store` as the remedy. Reproduction:
    `tests/e2e/test_v2_reports.py::test_dash_multiqc_frame_follows_its_file_not_the_results`
    moves the results again, at most three times, when a render is lost,
    and prints the number of changes each step needed; above 1 is a lost
    render. In Task 11, 3 of 4 runs on a loaded machine lost the first
    render after a tab switch, before the test waited 2 s for the start-up
    callbacks, and 1 of about 16 lost the render after the MultiQC rewrite;
    in this task's run both steps needed one change. Every callback gated
    by `interval_tick_is_redundant` shares the mechanism (question 6).
19. **QC-98 (open, not fixed).** In `per_file` mode a sample whose name is
    contained in another's (S1, S10) takes the other's newer Kraken2 file
    time, because `freshness_map` matches top-level `kraken2/` files by
    substring. The view inherits it, so since Task 10 Dash's charts do too;
    the sample selector's ages use the same map. Recorded by a strict xfail.
20. **Introduced and fixed within the plan: an import cycle.** Since
    `f89be9f` (Task 10) `app/layouts/qc_layout.py` imported `CHART_TITLES`
    from `viewmodels/qc_charts.py` at module level, and `qc_charts` imports
    the app package, whose import reaches the layout. A process that
    imported `qc_charts` first met it half initialised and failed with
    `ImportError` (found here: `tests/test_viewmodels_qc_charts.py` run alone
    failed at collection; the full suite imports other modules first and
    passed). Fixed in `c7b5c5d` as `main_layout` imports the Organisms view,
    inside the function; a fresh-interpreter test imports each QC view
    module first
    (`tests/test_viewmodels_qc.py::test_each_qc_view_module_can_be_imported_first`,
    failing for `qc_charts` before the fix).

## Corrections to statements made during the work

- **Ruling P3's premise was wrong.** It took Dash's grid to show a blank
  for a fastp row's mean Q; the column's formatter shows "--" (Task 4
  concern 1, ruling ledger line 63).
- **The checklist first described planned behaviour as Dash's** (QC-46,
  QC-76) and hid two Dash defects (QC-31, QC-04), which became C11 and C12
  (Task 1 review, ledger lines 30 and 31).
- **The in-suite timing test measured the machine.** Neither the wall
  clock (9.06 and 9.85 ms at loads 6.2 and 5.0, against 2.4 ms alone) nor
  the CPU time (8.27 and 8.44 ms) of a 2.5 ms request was stable under
  pytest-xdist; the test became a work bound and the 5 ms budget a serial
  script (rulings ledger lines 89 and 92).
- **Test fixtures that raised the loader caps** leaked into
  `tests/test_cache_capacity_scaling.py` in one order of the suite; the
  fixture and the fixtures script restore both caps now (ledger lines 91
  and 93).
- **A first per-poll gate failure** in Task 4 (`os.stat` +49 at 24
  samples) moved C15's check into the memoised build (ledger line 67).
- **The ledger's wording "on an open QC tab"** for the 30 ms of the five
  callbacks and the worker (ruling ledger line 127) is narrower than the
  code: the strip, the guidance and the worker are not tab-gated (Task 10
  concern 1), so three of the six run whatever tab is shown.
- **Timestamps compared with `pytest.approx`'s default tolerance** were
  loose by about 1,800 s (this task; section "The checklist").

## Rules established

Each is in CLAUDE.md ("API and state hub") with its tests; in brief:

- QC is decided in `viewmodels/qc*.py`, its inputs read in
  `viewmodels/qc_inputs.py`, and both interfaces render the same views
  (`tests/test_qc_dual_rendering.py::test_dash_states_what_the_api_states`,
  `::test_callbacks_call_the_view_models_and_no_loader`).
- The table and the charts are memoised per (results folder, freshness
  epoch); the per-sample view is not, and `qc_inputs._snapshot_counts`
  keeps each batch snapshot's count; all three are wired into both reset
  paths and the cache inventory
  (`tests/test_viewmodels_qc_table.py::test_memo_is_reset_by_both_paths`,
  `tests/test_viewmodels_qc_charts.py::test_memo_is_reset_by_both_paths`,
  `tests/test_qc_processed_files_memo.py::test_both_reset_paths_empty_the_memo`,
  `tests/test_cache_inventory.py`).
- The background worker takes its inputs from Stores only, its chopper
  pair from the main-process gate, and its lines equal the API's
  (`tests/test_qc_dual_rendering.py::test_the_worker_takes_its_inputs_from_stores_only`,
  `::test_the_worker_lines_equal_the_api_view`).
- The QC routes follow the data-page rules (one snapshot, the sample found
  first, nothing in a tick, never a 500;
  `tests/test_api_qc.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_calls_no_loader`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`).
- Charts are plain SVG with a table of their numbers and no red or green;
  the charts section and the technical statistics are drawn, and
  `/qc/charts` requested, only when opened
  (`frontend/src/charts/charts.test.tsx`,
  `tests/e2e/test_v2_qc.py::test_charts_section_requests_once_when_opened`).
  The QC chunk's 20 kB budget is measured, not enforced.

## Rulings on the spec

From the plan ("Rulings on the spec"):

1. **Charts are SVG, not plotly.js, in this plan.** The spec names a
   plotly.js partial bundle; the QC page has two cumulative line charts, two
   bar charts of at most 96 bars and a sparkline of at most 150 values, and
   plotly.js's smallest partial bundle is of the order of 1 MB minified
   (from its published package size, not measured here). Cost: no zoom, pan
   or PNG download; each chart has an accessible table of its numbers.
   plotly.js is expected in plan 3d (the Sankey).
2. **No AG Grid.** A plain table with the pagination of plan 3b's Dashboard
   table, sorted in the browser by numbers the API sends; AG Grid's
   per-column filter is not ported.
3. **The technical statistics are computed in the request thread, not in
   the hub** (the inventory had suggested the hub).

## Decisions

The controller's rulings of the ledger, in its order, as written (36 ledger
lines). They can be reproduced with `grep -nE "Ruling( \(|:| P[0-9]:)"
progress.md`. "P" marks the rulings made when the tasks were checked against
each other before execution.

- Ruling P1: Task 2 creates QcInputs with its four fields; Task 3 adds the other four with defaults (None / empty mapping) so Task 2's tests stand unedited — why: the plan splits one dataclass over two tasks — cost if wrong: Task 3 edits Task 2's test constructors.  [ledger line 25]
- Ruling P2: the oracles in Tasks 2 to 5 compare against today's Dash output; where Task 10 removes or re-signs the oracle's source, Task 10 turns that oracle into recorded expected values captured before the removal (listed in its report), never deletes it — why: the plan mandates removing the replaced code and keeping existing tests green — cost if wrong: one more edit in Task 10.  [ledger line 26]
- Ruling P3: for a fastp run the table's mean_q is Banded(value=None, level="not_measured") with the text Dash shows today (blank) — why: the plan names the blank; C3 covers the zero cells, not this one — cost if wrong: one blank cell where the mark could stand.  [ledger line 27]
- Task 1: Ruling: the two Dash defects the review found become corrections C11 (the "After filtering" card heading names the source the cards were read from, decided in Python; never a fixed "SeqKit") and C12 (the share removed and the pass rate are stated against the filter's own kept count: chopper's kept, fastp's after-filtering total; never the Kraken2 total) — why: the plan's constraint that a pass rate is stated only from a measured pre-filter count and never mixes counts covers them; a hidden defect would be copied into Task 3's oracle — cost if wrong: two more corrections for Task 3 and Task 10 to implement, and fastp's after-filtering count must be read (fastp's JSON summary.after_filtering.total_reads).  [ledger line 31]
- Ruling: C11 (the "After filtering" heading text) and C12 (share removed / pass rate against the filter's own kept count, fastp's after-filtering total) are implemented in Task 3's view (QcView / StageStrip / technical lines) and rendered by Dash in Task 10; Task 2's BaseQualityView.source already carries the card's source — cost if wrong: none.  [ledger line 36]
- Task 2: Ruling: concern 1 (a card that falls back to SeqKit takes its curve and its "% vs raw" length change from fastp in Dash) becomes correction C13: a card states one source; pinned by test_a_card_states_one_source; a checklist row is added in Task 10 or 12 — why: mixing two tools' values in one card is the counts-mixing the plan's constraints forbid — cost if wrong: a fallback card loses a length change only shown when fastp and SeqKit output coexist.  [ledger line 39]
- Task 2: Ruling: concern 2 (the card accent keeps fixed 30/45 bands in amplicon mode while Q30's word and level relax) is folded into C7: the accent follows the same band as the card's Q30 level in both modes; sent back to the implementer before review — why: C7 is exactly "word and level follow the same band"; an accent reading poor beside "Fair" is that defect — cost if wrong: the accent colour changes on amplicon runs only.  [ledger line 40]
- Task 2: Ruling: concern 3 (not measured reads NO_VALUE_TEXT "--" where Dash shows an em dash or "N/A") stands: the plan fixes one not-measured mark; Task 10 records the changed Dash text in the checklist — cost if wrong: one changed glyph in Dash.  [ledger line 41]
- Task 3: Ruling: qc_cards.py imports QcInputs from qc.py, and Task 3's qc.py must import qc_cards' builders (a cycle). QcInputs, load_qc_inputs and inbox_files_from_status live in a new viewmodels/qc_inputs.py; qc_cards and qc import from it; Task 2's importers and tests change in the same commit (no alias) — why: the plan's file map put QcInputs in qc.py without seeing the import direction — cost if wrong: one module more; later tasks import QcInputs from qc_inputs. Dispatched (opus), BASE 78ae5a0.  [ledger line 47]
- Task 3: Ruling: concern 1 (the strip's filtered slot shows "--" where Dash shows "0" when nothing was measured) stands under the global "None is never 0"; checklist row in Task 10 — cost if wrong: none.  [ledger line 49]
- Task 3: Ruling: concern 2 (the waiting count is stated only when files processed is measured too, so batch mode reads "--" on both lines) stands: inbox minus an unmeasured processed count is not a measurement — cost if wrong: a batch run loses a waiting-files figure Dash showed (as 0 for by_barcode, the C4 defect).  [ledger line 50]
- Task 3: Ruling: concern 3 (_processed_files reads every realtime_batch_stats JSON per request) is measured in Task 6 against the 5 ms warm budget; if over, a per-file (path, mtime_ns, size) memo is added there, wired into both reset paths — cost if wrong: a slow per-sample request on long real-time runs.  [ledger line 51]
- Task 3: Ruling: concern 4: the stage-strip subtitle "(Chopper)" on runs where no filter count was read becomes correction C14: the subtitle names the filter whose count is shown (fastp or chopper from their own files), else the configured qc_tool's label (Chopper, Filtlong, FASTP); checklist row in Task 10/12. Other kept Dash behaviour listed in the report gets checklist rows in Task 10 — why: same class as C11 (a tool named that did not produce the number) — cost if wrong: one subtitle.  [ledger line 52]
- Task 3: Ruling: concern 5: the view logs its error at DEBUG; the routes of Task 6 log once per message, as api/dashboard.py and api/reports.py do (plan 3b rule) — cost if wrong: none.  [ledger line 53]
- Task 3: Ruling: minor 1 (the Review Focus 1 test never exercises the brief's "estimate and no counts file" case) is re-graded as a spec gap, since the brief names both cases; it goes into fix round 1 together with minor 2 (c12=True on fastp_good and fastp_small drops a delta that agrees) — cost if wrong: one short round.  [ledger line 57]
- Task 4: Ruling: concern 1: P3's premise was wrong (Dash's grid shows "--" for a null mean Q, not a blank); the fastp mean Q reads "--" as implemented — cost if wrong: none.  [ledger line 63]
- Task 4: Ruling: concern 2 accepted (Dash's status words come from qc_table.table_status until Task 10; separate threshold and rank tests pin them) — cost if wrong: none.  [ledger line 64]
- Task 4: Ruling: concern 3 becomes correction C15: the latest-batch horizon equals the cumulative only when the sample has no per-batch report; a newest batch report that is present but unreadable, or counts no reads, reads latest not measured (the mark), never the cumulative figures; the check is a glob/stat inside the memoised build, no parse; sent back before review — why: stating cumulative counts as the latest batch's is a figure the run did not produce — cost if wrong: a latest cell reads "--" for one batch.  [ledger line 65]
- Task 4: Ruling: concern 4 (No Data where Dash shows Issue for an unmeasured rate, under C3; a measured 0% latest rate reads poor; states empty and no_results) accepted; checklist rows in Task 10 — cost if wrong: none.  [ledger line 66]
- Task 5: Ruling: a sample with no file time (seqkit_plot_rows falls back to the current time) gets no point in the over-time charts (it keeps its bar); the caption or bases note does not claim a time it lacks; sent back before review — why: a point dated "now" and frozen for the epoch is a time no file has — cost if wrong: one sample missing from a line chart.  [ledger line 73]
- Task 5: Ruling: Task 6 measures the cold Kraken2-only real-time build (2.4 s in the request thread) and reports it for a ruling; bars are labelled by display_name and keyed by sample in Tasks 9 and 10; titles as a module constant stand; a fastp report without total_bases reading 0 is deferred (minor; fastp always writes total_bases) — cost if wrong: none now.  [ledger line 74]
- Task 5: Ruling: minors 1-3 re-graded and sent as fix round 1: (1) the warm half of test_kraken_fallback_goes_through_the_loader is a memo hit when an earlier test moved the epoch (order-dependent, vacuous); (2) a report "inside its window" written at age 0 can settle on a loaded runner (flaky); (3) _seqkit_file_time's stat then row["Time"] can still date a point by the request time (the defect the fix removed) — why: a flaky or vacuous test and a residual race of the fixed defect cost more later than now — cost if wrong: one short round.  [ledger line 77]
- Task 6: Ruling: the cause of the miss is fixed, not the test: _processed_files gets a per-file memo keyed on (realpath, mtime_ns, size, inode) holding each snapshot's parsed count, wired into both reset paths and named in tests/test_cache_inventory.py (a test first: a second request parses no unchanged snapshot); the timing test keeps wall-clock median of 20 under 5 ms; if it still fails in the parallel suite after the memo, report the figures again and stop — why: 42.5 ms at 1,920 snapshots grows with run length, the budget exists to catch exactly that — cost if wrong: one more module-level cache.  [ledger line 85]
- Task 6: Ruling: a failed or empty view's CSV export states the view's state and message in the file (qc_csv writes them when the view is not ok), still 200 and text/csv; a test first — why: a header-only file reads as "no data" with no reason — cost if wrong: one changed CSV shape for error states.  [ledger line 86]
- Task 6: Ruling: CLAUDE.md and docs/api-reference.md are Task 12's; the three new fixture groups in tests/test_api_fixtures.py are the brief's fixtures — cost if wrong: none.  [ledger line 87]
- Task 6: Ruling: test_warm_sample_view_under_5_ms_at_96 measures the request's own cost: median of 20 of time.process_time() deltas (CPU time of this process) under the same 5 ms; the wall-clock median is printed in the assertion message; the wall-clock budget under a recorded load average is measured in the browser in Task 11 and in the note — why: in a pytest-xdist run the wall clock measures the other workers (2.4 ms alone, 9.9 ms in the suite), so the test as written fails on machine load, not on the code, and a test that fails on load is either ignored or relaxed later; CPU time keeps the 5 ms bound on what the request costs — cost if wrong: a request that blocks on I/O without using CPU could pass the test (Task 11's browser measurement is the guard).  [ledger line 89]
- Task 6: Ruling: 10.8 ms at 1,920 snapshots (one stat each, about 2.7 h of one file every 5 s) is accepted and recorded as a known limit in Task 12; no folder-mtime gate (CLAUDE.md: in-place rewrites bump the file, not the folder) — cost if wrong: a slower per-sample request late in very long runs.  [ledger line 90]
- Task 6: Ruling: the in-suite test asserts the request's work, not its time: test_warm_sample_view_does_bounded_work_at_96 (warm request on the 96-sample tree: no report parse, no snapshot parse, at most N os.stat/open calls counted with scripts/perf/instrument.count_syscalls, N = measured value with stated headroom); the 5 ms wall-clock budget becomes a serial check script, scripts/perf/qc_request_time.py --check (median of 20, exit 1 above 5 ms, prints the 1-minute load average), run in Task 12's gate list and recorded in the note, and in Task 11's browser measurement — why: on this machine neither wall nor CPU time of a 2.5 ms request is stable under a parallel suite, and the work count catches the regression class that caused the miss (per-request parsing) deterministically — cost if wrong: the 5 ms bound is enforced only where the script is run, not on every pytest run.  [ledger line 92]
- Task 7: Ruling: a null cell uses the one not-measured mark "--" (dashboard/words.ts noValue), not a new "No value"; the accessible table's first header comes from a new optional prop xLabel (the QC page passes "Sample" in Task 9), default "Sample"; sent back before review — why: one mark for not measured across the app; "Point" names nothing the reader knows — cost if wrong: none.  [ledger line 101]
- Task 7: Ruling: minors 1-3 re-graded into fix round 1: (1) 'uses no red or green' cannot see CSS in jsdom, so it would pass with red in charts.css (a test that asserts nothing about colour); (2) a null bar has no element and no title though the test comment says it does — draw a transparent bar slot carrying the title with '--', per the ruling; (3) empty and all-null inputs unpinned — cost if wrong: one short round. Minors 4-5 (Sparkline key on label, run key on first x) deferred.  [ledger line 104]
- Task 8: Ruling: the Export QC Report link (QC-34, QC-36) belongs to Task 9, which completes the page and before Task 11's test_export_link_downloads_csv; the C9 Dash dialog describing C2/C4 before Task 10 renders them is accepted (same branch, Task 10 closes it); React's help leaves out Dash's colour sentence because React's colours differ by correction (QC-78 a "ported with correction" row, carried to owner question 1); the Read Statistics card without an accent is checked in review against Dash — cost if wrong: none.  [ledger line 110]
- Task 8: Ruling: the card draws the info accent with toneStyle('info'), as Dash's fixed blue (blue is not reserved), and its row is marked ported — cost if wrong: none.  [ledger line 113]
- Task 9: Ruling (sent before review): (1) the C6 caption is shown once, under the charts section heading, not under each of the four charts; the test title becomes "the charts show the caption the API sends" — the four charts share one caption, and repeating 300 characters four times adds nothing; (2) a failed view request states its error once on the page; (3) the export link is disabled while the page is not current, as the Organisms export; (4) the table styles shared with the Dashboard move to a shared stylesheet imported by both, so the QC route does not depend on the Dashboard being in the initial bundle; (5) No Data sorts last in both directions, like a not-measured value — cost if wrong: one changed test title.  [ledger line 118]
- Task 9: pre-review change 3453fb6 (five rulings; vitest 578; QC chunk 8.98 kB; e2e 46/46 on the second run, the first had one Organisms filter timing failure at load average 49, passed alone and on rerun). Ruling: the browser must not read the code no_data to sort: QcTableRow.status_rank becomes Optional[int], None for no_data (the model is new on this unpublished branch, so no published field is retyped); fixtures and schema regenerated; the browser sorts a null rank last as any null — cost if wrong: none.  [ledger line 120]
- Task 10: Ruling: five callbacks and the worker each call gather_qc (no memo), about 30 ms more per results change at 96 samples on an open QC tab (tab-gated, fingerprint-gated); accepted and recorded as a known limit for Task 12; the plan keeps the per-sample view without a memo because chopper and NanoPlot output sit outside the epoch — cost if wrong: 30 ms per results change on an open QC tab at 96 samples.  [ledger line 127]
- Task 11: FINDING (pre-existing, report to user): dash-renderer discards a callback result when the same callback is requested again while it runs, after the server's render memo has marked that fingerprint rendered; the next update-interval tick answers 204 and the tab stays stale until the results change again or 120 s pass. Seen on the Dash Reports tab; the new MultiQC test moves the results again (at most 3 times) when a render is lost and prints the count. Ruling: the retry stays only in that test, whose subject is the frame's mount; the defect is carried to the final review and the note as an open finding with its reproduction — cost if wrong: a stale Dash tab for up to 120 s after a lost render.  [ledger line 134]

## Deferred findings

The ledger's deferred items (10 lines; `grep -nE "minor \(deferred|Deferred
minor|Deferred:" progress.md`), as written, with what became of each below
the list.

- Task 1: minor (deferred): the checklist's intro line says "corrections C1 to C10"; it should say C1 to C12 (Task 12).  [ledger line 34]
- Task 3: minor (deferred, Task 10 checklist): a Kraken2 report counting zero reads gives filtered "0", classified "--" with rate "Not measured", and "Classified reads: 0" (Dash's behaviour, kept); checklist rows needed for C14 and for the strip's "--" filtered slot.  [ledger line 58]
- Task 4: minor (deferred): has_batch_report resolves the analysis folder per sample (96 resolutions per build); no test pins that a hit on key A returns while key B builds; mean_read_quality None now gives 0 where the old code raised and the callback returned [] (benign, unlisted); test_the_view_is_plain_data checks only vars(qt).  [ledger line 69]
- Task 5: minor (deferred): clear_all_loader_caches does not reset _freshness_epoch, so other memo tests may be order-dependent in the same way (final review).  [ledger line 82]
- Task 6: review (opus): Needs fixes. Important: api/qc.py builds the pydantic response outside the error guard (Dashboard and Organisms build inside); a view with an invalid literal answered 500 (reproduced); qc.response_failed.json fixture unreachable. Minors (sent in the same round): the work-bound test has no lower bound (assert os.stat >= 96); a per-sample export with no safe character falls back to qc_report_all_samples.csv (use qc_report_sample.csv). Deferred minor: scripts import tests.qc_trees (layering). Fix round 1 sent.  [ledger line 95]
- Task 6: minor (deferred): the view-failure and serialisation-failure logs share the key "QC"; scripts import tests.qc_trees (layering).  [ledger line 98]
- Task 7: minor (deferred): the named-colour check covers a fixed list after a colon (e.g. 'stroke: blue' would pass); every var() token is allow-listed.  [ledger line 107]
- Task 9: carried to Task 10 (checklist): QC-93 overstates "draws nothing" (only a sample whose Kraken2 reports are batch deltas with no top-level cumulative and no fastp/SeqKit output); QC-97 names three titles, not four. Carried to Task 11: Pager.tsx imports OWN_WORDS from dashboard/words (move the pager words under components/). Note for Task 10: the chart titles are cited to viewmodels/qc_charts.py (CHART_TITLES). Deferred minor: the export link is live during a first load or after a failed first load (no numbers shown, so no disagreement).  [ledger line 123]
- Task 10: carried to Task 12: QC-37 and the chart rows (QC-54, QC-58) must say that before Task 10 Dash showed the raw sample id (display names are new in Dash); stale comment viewmodels/qc.py:73 cites the removed _build_stage_strip; tests/test_qc_tab_callbacks.py:88-91 changed an assertion (0 -> --) under C3/P2, keep it listed. Deferred minor: qc_tab.py:418-419 logs an error table at ERROR on every non-redundant render (as before).  [ledger line 130]
- Task 11: carried to Task 12: full_dash test server should set offline_mode so create_app makes no api.github.com request; the sort test should assert the first row changes before timing a step; catalogue.test.tsx comments say 259 entries (313 now); the Dash MultiQC test prints but does not assert "the same element" in step 2. Deferred: charts/text.ts imports dashboard/words (noValue; needs a shared cited words module and a fence over charts/); the latency test's Python polling warms the view (note in the docstring).  [ledger line 138]

The Task 6 review line (ledger line 95) is copied because it names two
deferred minors; its Important finding, a response built outside the error
guard that answered HTTP 500 for a view with an invalid literal, was fixed in
`ace5644` (Task 6 fix round 1), together with the two minors sent in that
round.

Settled in this task: the checklist's introduction (ledger line 34); the
rows of ledger lines 58, 123 and 130 were settled in Task 10 or here; the
stale comment, the offline test server, the sort test's first-row check,
the catalogue count and the MultiQC assertion (ledger lines 130 and 138,
commits `2d30086`, `a4ea81d`). Still open: `charts/text.ts` importing
`dashboard/words` (known limit), the latency test's Python polling warming
the view, `qc_tab.py` logging an error table at ERROR on every
non-redundant render, `clear_all_loader_caches` not resetting
`_freshness_epoch`, the shared log key "QC", scripts importing
`tests.qc_trees`, the fixed list of the named-colour check,
`has_batch_report` resolving the analysis folder per sample, and the export
link being live during a first load.

## Known limits

- **chopper's counts, NanoPlot's output and the batch snapshots sit
  outside the epoch's watched folders.** The per-sample view has no memo
  and reads them on each request; React refetches it on `run.status`; the
  table memo is not keyed on NanoPlot, so a NanoPlot file rewritten without
  a change of the watched folders shows in the table with the next epoch.
- **About 30 ms more per results change at 96 samples**: five Dash
  callbacks and the worker each call `gather_qc` (no per-sample memo;
  Task 10 concern 1, ruling ledger line 127).
- **10.8 ms per warm per-sample request at 1,920 batch snapshots** (one
  `stat` each; ruling ledger line 90).
- **`/qc/charts` passes 32 kB at sample names of about 51 characters or
  more** at 96 samples.
- **A cold Kraken2-only real-time `/qc/charts` build takes about 2.5 s in
  the request thread** (394 ms after a hub tick; ruling ledger line 74).
- **The in-suite check is a work bound**; the 5 ms wall-clock budget is
  only `scripts/perf/qc_request_time.py --check`, run serially.
- **No column filter; no chart zoom, pan or download**; Export Plots is
  Phase 4.
- **`charts/text.ts` imports `dashboard/words`** for the not-measured mark;
  the words fence covers `components/` only.
- **The QC chunk's budget is not enforced** by a gate.
- **The lost Dash render and QC-98** (defects 18 and 19).
- **A partial chopper sum is shown unqualified.** When one of a sample's
  several counts files lacks its summary line, `_sample_counts`
  (`core/utils/chopper_counts.py`) sums the others and the sum is shown as
  the raw and kept counts without a qualifier (final review, item 6; in
  CLAUDE.md).
- **The worker parses each fastp report a second time.** On fastp runs the
  statistics worker (`update_qc_stats`) loads the cards' fastp payloads
  with the rest of `load_qc_inputs`, and it never uses them: each fastp
  report is parsed twice per results change (final review, item 7;
  recorded, not changed).
- Plan 3b's limit added to CLAUDE.md in this task: a MultiQC report
  rewritten by hand after a run ends reaches React only on the next
  `hello`, `config.changed`, a `results.changed` of the watched folders or a
  navigation (carried from plan 3b, item 2).

## Follow-ups

- **Assembly attempt order after a real-time Continue (REP-39).** Attempt
  numbers restart at 1 in each run, so an earlier run's higher attempt
  outranks the new run's records and its depth is shown (carried from plan
  3b).
- **Older ICTV names in the built-in `pathogens.yaml`.** The plan 3b
  corrections dropped the older virus names, and the built-in list carries
  no `names_alt`, so on a database that uses the older names and whose
  taxids are not NCBI's a built-in notice no longer matches by name (plan
  3b, question 7; carried).
- QC-98: date a `per_file` sample by its own files (an exact sample match
  in `freshness_map`).
- The lost Dash render (question 6).
- A gate for the lazy chunks' budgets (`npm run size` checks the initial
  bundle only), and a words module shared by `components/` and `charts/`.

## What the gate conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note).

1. Operator review: nothing gained. The catalogue holds 313 entries and
   was captured once (628 PNG images and one PDF, Task 11 report); no
   package was prepared or sent.
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and figures at 24 and 96 barcodes in a browser:
   the QC page's DOM, payload, sort and request figures are measured in a
   browser at 96 barcodes; latency on the small tree only, nothing at 24.
4. Estimates in person-weeks: not re-based. For the record of effort: 12
   tasks, each reviewed, with 7 fix rounds and 7 pre-review changes,
   committed between 19:45 on 2026-11-29 (`e3e5db5`) and 01:38 on
   2026-11-30 (`f9d5487`), plus this task.

## Owed

- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`);
  this branch has not been pushed.
- The targets on a field laptop; Linux; Python 3.11 and 3.12 (everything
  here ran on macOS with Python 3.13.0); Firefox and Safari.
- A real-time run with the QC page open; every latency figure here is from
  a browser test.
- The air-gapped rig, owed since Phase 2; the operator review of the
  catalogue.
- The whole-branch review of this plan, which follows this note.

## Gates

Run in this task on the tree of `4521bdb` (every code and test change of this
task), 2026-11-30 01:59 to 02:08, this machine; the documentation files
changed afterwards, and the full suite and the documentation fences ran
again after them (last row).

| Gate | Result |
|---|---|
| Disk before the suite | 12 GiB free on `/` |
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t12full` | 7253 passed, 176 skipped, 5 xfailed in 56.49 s (load 3.2 at the start, 7.0 at the end); the 176 include the browser tests, skipped without `NANOMETA_E2E=1` |
| `scripts/check_code_size.py` | OK, no new violation (180 baselined) |
| Per-poll cost gate, CI arguments | OK at 02:01 (load 5.6 to 5.3) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference |
| `python -m scripts.perf.qc_request_time --check`, serially | 2.41 ms median of 20 (budget 5 ms), load 5.02, exit 0 |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning printed |
| `npm --prefix frontend test` | 73 files, 583 tests passed (102 s) |
| `npm --prefix frontend run build`, `size` | built; QC chunk 31.96 kB raw, 9.15 kB gzip JavaScript, 1.55 kB gzip CSS; initial JavaScript 182.9 kB gzip (budget 250), CSS 40.3 kB (budget 60) |
| `npm --prefix frontend run check:api` | `src/api/schema.d.ts matches docs/api/openapi-v1.json` |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-t12e2e`, serially | 54 passed in 196.82 s (load 5.8 at the start, 3.7 at the end) |
| `python -m build -o /tmp/nm-pytest-t12wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`); 18 passed |
| After the documentation changes, 02:15 | full suite again: 7253 passed, 176 skipped, 5 xfailed in 59.84 s (load 3.0 at the start, 9.8 at the end); the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 94 passed |

`tests/test_decision_records.py` was not needed: `docs/decisions/` is
unchanged.

## Checks of this note

The commit hashes were checked against `git log --oneline d71e931..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which runs them); the rulings and deferred
findings were copied from the ledger by a script that matches the two
`grep` patterns above (36 and 10 lines; the ledger ended at its line 140
when they were copied). The numbers were copied from the task reports named
beside them, except those labelled "this task", which come from the runs
above. Where two sources differ, both are given: the payload sizes differ
by a few bytes between runs because the responses name the temporary
results folder.
