# The Validation page, sequence matching (Phase 3e): checklist and measurements, 2026-11-30

Verification of the work planned in
`docs/superpowers/plans/2026-11-30-react-migration-phase3e-validation-blast.md`
(Task 10), on the local branch `feat/react-migration-phase3e`, created from
`feat/react-migration-phase1` at `c45fa20` (the plan commit). The branch has
not been pushed, so no CI run exists for it. The plan was executed task by
task, each task with its own review; the execution ledger and the task
reports and reviews are kept with the plan workspace
(`.superpowers/sdd/2026-11-30-react-migration-phase3e-validation-blast/`,
outside the repository's tracked files). "Ledger line N" below refers to
`progress.md` there; "Task N report" to `task-N-report.md`. The work ran
from 13:10 to about 18:10 on 2026-11-30.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner, and the whole-branch review of this
plan follows this note.

## Outcome

The read-only React interface at `/v2` now has a Validation page at
`/v2/validation` with the shared parts of the Dash Validation tab and its
sequence-matching (BLAST) sub-tab: the heading, introduction, scope and
criteria lines and help card; the cumulative or single-batch view with its
batch list; every diagnosis and empty state; the BLAST summary; the result
cards with their status filter, sort and "Show all"; and, in three sections
that render and request only when opened, the match-quality chart, the
detailed results table and the per-read detail of one result, with the
BLAST CSV and the per-read TSV exports. The Genome Coverage and Consensus
sub-tabs are named on the page as present only in the current interface;
they are plan 3f. Every count, status, sentence and threshold is decided
once in `nanometa_live/viewmodels/validation.py`, `validation_texts.py` and
`validation_reads.py`; the API serialises those views, and the Dash
sequence-matching sub-tab renders from them since Task 8. Results are read
only through the shared parser. The parity checklist
`docs/parity/validation.md` holds 113 rows: none open, 18 left out for plan
3f, so its state stays `in progress`.

Measured on a generated tree of 129 watched organisms by 24 samples (3,096
BLAST results, one with a 50,000-read file; ruling P3) and on the synthetic
tree, on this machine: `GET /validation` 2,176,133 bytes in the browser
(703 bytes per result) against the plan's 1 MB working figure, which was
not met; the measured figure became the ceiling, 2,280,000 bytes (ruling
T4-c), and realistic sizes are 174,389 bytes at 129 organisms by 2 samples
and 324,095 bytes at 20 by 24. A reads page is 14,389 bytes (budget 32 kB);
the DOM holds 1,198 elements with the sections closed (budget 3,000) and
2,821 with the table and the per-read detail open (budget 3,500; 5,783
before ruling T9-a); a card filter or sort redraws in at most 12.9 ms with
no request (budget 100 ms); a rewritten BLAST file reaches the summary in at
most 1.0 s (budget 3 s); a memo hit costs 1.59 to 1.76 ms (budget 10 ms,
serial script); the first build at 129 by 24 takes about 1.8 s and the
first per-read parse of 50,000 reads 116 to 125 ms. The Validation route is
10.7 kB gzip (budget 20 kB); the initial bundle is 184.8 kB and 40.3 kB
gzip. Twelve statements of the Dash tab that were not what it measured or
showed were corrected (V1 to V12; V8 and V12 in React only);
V7 was a real defect. Not done: the Genome Coverage and Consensus sub-tabs
(plan 3f), any measurement in a live run with this page open, on a field
laptop, on Linux, or in Firefox or Safari, and the operator review.

Gates on the code state of this note (section "Gates"): full suite 7726
passed, 202 skipped, 5 xfailed; code-size gate OK after this task's split of
`viewmodels/validation.py` (it had failed at the start of this task);
per-poll cost gate OK; the fixtures check unchanged; the three serial
request-time checks pass; frontend typecheck, lint, 664 tests, build, size
and check:api pass; the browser suite 80 passed; the wheel and sdist checks
18 passed with `NANOMETA_REQUIRE_FRONTEND=1`.

## What was built

- **The checklist** (Task 1, `2df5c57`, `9af2f76`, `88d8343`): the parity
  fence accepts the status `left out: plan 3f`
  (`tests/test_parity_checklists.py::test_left_out_plan_3f_is_a_status_and_other_plans_are_not`),
  and `docs/parity/validation.md`; `.gitignore` gains
  `!docs/parity/validation.md`, because `val*.md` hid it.
- **The view** (Task 2, `ebcfb1c` recorded Dash's tab as an oracle before
  any Dash helper changed, `5128e6b`, `5de75ed`):
  `nanometa_live/viewmodels/validation.py` (`ValidationRow`,
  `MethodSummary`, `Diagnosis`, `BatchState`, `ValidationView`,
  `gather_validation`, `validation_csv`, the batch enumeration moved from
  `validation_tab_helpers.py` with its memo, and the view memo);
  `tests/validation_trees.py` (ruling P2); the oracle in
  `tests/fixtures/validation_oracle/` (13 cases).
- **The per-read view** (Task 3, `3765291`, `1dad1e2`):
  `viewmodels/validation_reads.py` (`Histogram`, `ReadsPage`, `ReadsView`,
  `gather_reads`, `reads_tsv`, the parse memo); `classification_confidence`
  takes `breadth_measured`; `blast_tsv_path` moved to
  `core/parsers/blast_validation_parser.py`.
- **Routes** (Task 4, `22760d9`, `f5ab580`, `bd797fb`): `api/validation.py`,
  `api/models/validation.py`, six routes, 13 `validation.*` and 5
  `validation_reads.*` fixtures, `scripts/perf/validation_request_time.py`;
  `viewmodels/validation_texts.py` (split for the code-size gate).
- **Frontend** (Tasks 5 to 7, `fca9598`, `4fa908b`, `60b9631`, `527b0cb`,
  `1000149`, `c439fef`): `BarChart` gains a range per bar, a labelled
  reference line and a caution tone per bar; `frontend/src/validation/`
  holds the page, lazily loaded at `/v2/validation`, with `words.ts` under
  the words fence.
- **Dash** (Task 8, `8bf80cc`, `b90773c`): the sequence-matching sub-tab
  renders from the view through `app/tabs/validation_render.py`;
  `validation-data-store` holds the view's JSON (each row's slim dict under
  `results`, the view's other fields under `view`); the coverage and
  consensus callbacks are unchanged.
- **Scale and catalogue** (Task 9, `59bb941`, `f3bfeed`, `d22babb`): the
  browser fixture `dataset_validation_129x24`, the browser tests at that
  scale, 55 catalogue entries in 10 groups (401 in all), rulings T9-a to
  T9-c.
- **This task.** `a1acf6b` and `b273d7a` (the open rows settled, with three
  new tests), `1030dd2` (the code-size split) and the documentation commit
  with this note.

The branch holds 22 commits from `c45fa20` (13:10) to `d22babb` (17:40)
before this task, and this task's four.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment, Python 3.13.0; Playwright with headless Chromium;
  Node v25.7.0. The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script
  (`os.getloadavg()[0]` or `uptime`). The machine was shared with other
  work: Task 9 measured at loads of 8.2 to 17.3, this task at 3.7 to 4.1
  during the browser and serial measurements. Figures are given with their
  source; none is a guarantee.

The scale tree is `scale_tree` (`tests/validation_trees.py`), built with
`scripts/perf/fixtures.py` `FixtureSpec(n_samples=24, validation_pairs=3096,
validation_batches=2)`: every one of 129 watched organisms validated in each
of 24 samples, with barcode01's first organism carrying a 50,000-read BLAST
file, and a watchlist of the 129 organisms by database taxid; wrapped as
the browser fixture `dataset_validation_129x24` (`tests/e2e/conftest.py`).
That is far beyond a real run, which holds a few hundred results (ruling
T4-a). The latency, export and axe tests use the synthetic tree
(`tests/validation/generate_synthetic_data.py`).

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `GET /validation` at 129 x 24 | at most 1 MB (plan, a working figure); ceiling 2,280,000 bytes (ruling T4-c) | 4,628,897 bytes with both method classes (Task 4, before T4-a); 1,960,103 (T4-a, BLAST rows only); 2,070,304 (T4-f); 2,172,555 (Task 7); 2,176,097 (test client, Task 9); browser 2,172,591 (Task 9 before its rulings), 2,176,133 (after them, and this task); script 2,176,139 (this task) | `tests/test_api_validation.py::test_the_validation_payload_ceiling_at_129_x_24`; `tests/e2e/test_v2_validation.py::test_payload_budgets_in_the_browser` (resource timing, decoded body); `python -m scripts.perf.validation_request_time` | 2026-11-30; Task 4 3.00 to 3.54; Task 9 browser 13.52, 17.33, 10.63, 8.95; this task 3.71 (browser), 3.94 (script) | one request per run | Task 4, 7, 9 reports, this task |
| `GET /validation`, realistic scales | measured | 129 x 2: 165,191 (T4-a), 174,389 bytes (T4-f); 20 x 24: 305,503, 324,095 bytes; one sample of the scale tree 83,611, 88,219, 95,317 bytes (Task 9) | `tests/test_api_validation.py::test_payload_budgets` and the Task 4 script | 3.54 and 3.29 (Task 4) | one each | Task 4, 9 reports |
| A reads page (50 rows) | at most 32 kB | 8,668 bytes (Task 4); 13,828 (T4-f); browser 15,088 (Task 9 before T9-c), 14,389 (after, and this task); script 14,395 (this task) | `tests/test_api_validation.py::test_payload_budgets`; the browser test above; the script | as above | as above | Task 4, 9 reports, this task |
| Memo hit on `GET /validation` at 129 x 24 | under 10 ms | 41.57 ms before ruling T4-b (exceeded); 1.66 ms (T4-b); 1.76 ms (T4-f); 1.63 and 1.59 ms (this task) | `python -m scripts.perf.validation_request_time --check`: TestClient, median of 20, serial | Task 4: 3.00, 3.54, 3.29; this task 17:57 and 17:58, 3.94 and 3.95 | 20 per run | Task 4 report, this task |
| Memo-hit work (in the suite) | no parse, no file opened, no response model built | as bounded | `tests/test_api_validation.py::test_a_memo_hit_does_bounded_work`, `::test_a_memo_hit_builds_no_response_model` | not applicable (call counts) | every suite run | Task 4 report |
| First build of `GET /validation` at 129 x 24 | measured | 1,888 ms (Task 4); 1,862 (T4-b); 1,982 (T4-f); 1,806 and 1,801 ms (this task) | the script | as the memo hit | one per run | Task 4 report, this task |
| First per-read parse of a 50,000-read TSV | measured | parse alone 88.3 ms, memo hit 0.040 ms (Task 3, median of 5 cold parses); through the request 125, 116, 122 ms (Task 4), 118 and 117 ms (this task); the parse kept, 2.3 to 2.9 ms | `validation_request_time`; Task 3's scratch script | Task 3: 2.5 to 3.6; Task 4 as above; this task 3.94, 3.95 | 5 (Task 3); one per run | Task 3, 4 reports, this task |
| Per-read TSV export, 50,000 reads | measured | 298.5 ms, 2.79 MB (median of 3); 6,000 reads 38.7 ms, 0.33 MB | Task 3's scratch script | 2.5 to 3.6 | 3 | Task 3 report |
| DOM elements on `/v2/validation` at 129 x 24, sections closed | at most 3,000 | 1,198 in every run | `tests/e2e/test_v2_validation.py::test_validation_dom_budget`: `document.querySelectorAll('*').length` unchanged over 1 s, no skeleton | Task 9: 11.70, 16.71, 12.45, 9.82; this task 3.84 | 1 per run, 5 runs | Task 9 report, this task |
| The same, the table and the per-read detail open (the 50,000-read result) | at most 3,500 | 5,783 before ruling T9-a (3,120 native options of the per-read selector; strict xfail); 2,821 after (153 choice options, table 583, reads part 1,052) | the same test | as above | as above | Task 9 report, this task |
| The same, all three sections open (100 bars) | recorded, not budgeted (ruling T9-d) | 27,488 before ruling T9-b (3,096 bars); 3,555 after | the same test | as above | as above | Task 9 report, this task |
| Card filter or sort change to redraw at 129 x 24 | within 100 ms, no request | min / median / max 3.5 / 5.2 / 13.4, 4.1 / 9.6 / 12.8, 4.0 / 8.9 / 14.4, 4.7 / 10.6 / 14.2 ms (Task 9); 4.6 / 6.7 / 12.9 ms (this task); no request in any run | `test_filter_and_sort_redraw_within_100_ms_without_a_request` | Task 9: 12.52, 16.59, 11.21, 8.77; this task 3.85 | 10 per run, 5 runs | Task 9 report, this task |
| Rewritten per-pair BLAST TSV to the summary, synthetic tree, run active | within 3 s | min 0.8, median 1.0, max 1.0 s in every run | `test_a_report_change_reaches_the_summary_within_3_s`: barcode05/263's TSV rewritten while the aggregate holds that pair for minimap2 only | Task 9: 12.37, 16.13, 13.90, 9.66; this task 3.82 | 5 per run, 5 runs | Task 9 report, this task |
| Requests per `run.status` with the per-read detail open | the invalidation set | `/run/status`, `/validation` and the reads route once each, three rounds | `test_requests_per_run_status` | Task 9: 11.71, 16.06; this task 4.07 | 3 rounds per run | Task 9 report, this task |
| Exports | names as the API sets them | `blast_validation_all_samples.csv` (844 bytes, 5 lines); `barcode01_taxid1773_per_read.tsv` (203,406 bytes, 3,201 lines: every read and a header); bytes equal to the API's | `test_the_exports_download` | Task 9 and this task | 1 per run | Task 9 report, this task |
| Validation route chunks | provisional 15 kB (ruling P1, Task 6); final 20 kB (Task 7) | 5.1 kB (Task 6), 5.3 (its fix), 10.5 (Task 7), 10.4 (its fix), 10.7 kB (Task 9 and this task) | `npm run size`: the route's chunk and every chunk it can load outside the first load | not applicable (sizes) | one build each | reports, this task |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip | 184.5 (Task 6) to 184.8 kB (Tasks 7 to 9 and this task); CSS 40.3 kB | `npm run size` | not applicable | one build each | reports, this task |
| Dash `validation-data-store` at 129 x 24 | at most the slim rows plus 16,384 bytes (Task 8 fix round) | 2,837,271 bytes before Task 8 (results only); 4,867,440 with the view beside the rows (Task 8, every row held twice); 2,841,292 after (view part 3,956 bytes) | `tests/test_payload_budgets.py::TestValidationStoreHoldsOneCopy::test_the_view_adds_a_bounded_amount` (a 24 x 10 tree with 2 batches); the scale figures by a scratch script | 2026-11-30, not recorded (byte counts) | every suite run | Task 8 report |
| Hub tick | nothing added | a real tick calls no validation builder or parser | `tests/test_api_validation.py::test_routes_add_nothing_to_the_tick`, `::test_the_hub_module_does_not_import_the_validation_routes` | not applicable (call counts) | every suite run | Task 4 report |

View-model costs, outside the budgets:

| Measure | Figure | How | Date, load | Source |
|---|---|---|---|---|
| View build, synthetic tree (7 results) | cold 5.68 ms (parser cache empty), 0.28 ms (parser warm, memo bypassed), memo hit 0.06 ms | median of 20 | 2026-11-30, 3.4 | Task 2 report |
| Where a 41.6 ms memo hit went before ruling T4-b | `ValidationResponse.from_view` about 30 ms, `model_dump_json` about 9 ms, the transfer about 1 ms | scratch measurement | 3.0 | Task 4 report |
| Per-read memo entry | 2.55 MB at 6,000 reads, 2.56 MB at 50,000 (the table is capped at 5,000 rows); at most 8 entries, about 20.5 MB; the parse peaks at 19.1 MB for 50,000 reads | tracemalloc | 2.5 to 3.6 | Task 3 report |
| Kept response bytes (`_payload_memo`) | at most 16 responses, about 2 MB each at 129 x 24, about 31 MB in the worst case, held only while their views are memoised | computed | not applicable | Task 4 report |
| Dash's seven sequence-matching callbacks | each rebuilds the view from the store: about 32 to 37 ms at 6,192 rows, about 250 ms of server CPU per store change at 129 x 24; the rows rebuild in 41 ms after the Task 8 fix | review measurement | not recorded | ledger line 108, Task 8 report |
| `ValidationPage` chunk | 32.88 kB, 9.19 kB gzip; CSS 1.48 kB gzip | Vite's build output | not applicable | this task |
| The wheel | `nanometa_live-0.20.0-py3-none-any.whl` 2,831,407 bytes (sdist 3,830,920; at the end of plan 3d 2,769,333 and 3,732,948) | `python -m build` (no flag) | not applicable | this task |

The 1 MB working figure (ruling T4-c). The plan named 1 MB as a ceiling to
be measured against. The first measurement was 4.6 MB, because the
response carried both method classes (6,192 results) and every field of a
row. Ruling T4-a sends only the BLAST-class rows the page draws, with the
fields the page shows or sorts by, which halved it; T4-f then added the
texts of every decimal and the per-sample selector counts, and T9-b the
chart's keys. At about 703 bytes per result the response is
proportional to the number of results: 3,096 is every watched organism
confirmed in every sample, while a real run holds a few hundred results
(174,389 bytes at 258 results). The DOM stays bounded by the 30-card cap,
the table's paging and the sections that render only when opened.

The per-poll cost gate (CI arguments) passed in this task at 17:48 (load
8.4 before, 7.4 after). Its informational wall times at n=24 (batch quiet,
batch incremental, real-time quiet, real-time incremental) were 48.3, 53.4,
66.5 and 108.3 ms; at the end of plan 3d they were 46.2, 53.3, 65.6 and
105.5 ms (load 18.8 to 16.5). The wall times are not gated.

## Open questions for the project owner

Each is stated with what it concerns; none is answered here. The first
four are the plan's; the fifth comes from ruling T4-e and the sixth from the
final review.

1. **Three validation vocabularies.** The Validation tab says Confirmed /
   Partial / Low Confidence / No Data / Failed. The Dashboard's alert cards
   say Validated / Partial / Not validated / Validation failed / Pending
   (`validation_badge_text`). The Organisms badge says BLAST Verified /
   Partial Match / Low Match / Not Verified, by a different rule
   (`core/utils/validation_levels.py`). Should one vocabulary and one rule
   hold?
2. **The 90% identity line.** The status rule's identity floor (90%,
   `determine_status`) and the BLAST hit filter
   (`validation_identity_threshold`, also 90 by default, sent to the
   pipeline) are separate settings. The chart's line and the criteria text
   follow the first. Should a changed `validation_identity_threshold` move
   either?
3. **A confirmed select agent's colour.** React draws Confirmed
   neutral-strong, because green is reserved for an earned ALL CLEAR
   (ruling 4); Dash draws it green. Which should hold in the interface that
   becomes the default?
4. **The per-read table.** It pages on the server with no column sort
   (ruling 3). Is sorting 5,000 reads by identity in the browser needed?
5. **The per-read detail in the single-batch view.** The detail always
   describes the run so far: it opens the run-so-far BLAST file that
   `blast_tsv_path` names, and in the single-batch view it says so ("Per-read
   detail: run so far, not this batch."), and a result that exists only in
   one batch answers "The per-read detail reads the run-so-far BLAST file,
   which does not hold this result yet." (ruling T4-e). Should the detail
   read the batch's own file (`validation/blast/batch/<sample>_taxid<tid>_<batch>.blast.tsv`)
   in the batch view?
6. **The confidence call without a measured coverage.** With reference
   coverage not measured, the per-read confidence weighs identity and
   subject agreement only and can read HIGH; the same reads with a measured
   narrow coverage read MODERATE. Should an unmeasured coverage cap the
   level?

## The checklist

`docs/parity/validation.md` holds 113 rows: 53 ported, 37 ported with
correction, 2 added in React (the "Not current" mark, VAL-26; the
sub-tabs named as in the current interface, VAL-86), 18 left out for plan
3f (the Genome Coverage and Consensus elements and the sub-tab choice,
VAL-06 and VAL-69 to VAL-85) and 3 not ported with their reasons (a
skeleton while loading, VAL-14; AG Grid's column filters, VAL-52; the
per-read table's column sort, VAL-60). Its state stays `in progress`
because the plan 3f rows remain; no row is open.

Ten rows were open at this task's start, all of them rules of the shared
parser that this plan does not change (Task 8 report): VAL-09, VAL-10,
VAL-11, VAL-13 and VAL-27 to VAL-32. Seven (VAL-09, VAL-13, VAL-27 to
VAL-29, VAL-31 and VAL-32) are pinned through the view by two new tests;
VAL-10, VAL-11 and VAL-30 cite view tests that already held, each shown
failing in Task 2 (the first two by a deliberate change, VAL-30 as written
first), beside the parser's own tests. VAL-13 and VAL-30 are ported with
correction (ruling T2-a, V10). VAL-17 was "ported" and now states
correction V11, which had no row, with a third new test, through Dash. The
behaviour each new test pins already held, so each was shown failing
against a deliberate change of the product code, reverted afterwards
(`git diff` of the product files empty):

| Row | Test | Deliberate change and result |
|---|---|---|
| VAL-09 | `tests/test_viewmodels_validation.py::test_a_batch_result_reads_its_batch_denominator_and_name` | the batch statistics not applied in `collect_batch_results`: `At index 2 diff: None != 42` (the card read "40 of --") |
| VAL-13 | the same test | the batch results not named from the run-so-far results (`get_validation_results`): `'taxid 263' != 'Francisella tularensis'` |
| VAL-27, VAL-28, VAL-29, VAL-31, VAL-32 | `tests/test_viewmodels_validation.py::test_the_view_states_the_parsers_status_rule` (seven BLAST aggregate entries, three coverage results: no PAF, a PAF covering 0.1% of the reference at depth 2, a PAF covering 1,500 bp at depth 50) | the read floor removed: `{102: ('confirmed', 'Confirmed')} != {102: ('partial', 'Partial')}`; the breadth rule applied without a measurement: `{201: ('partial', 'Partial')} != {201: ('confirmed', 'Confirmed')}` (and 101); the amplicon exemption removed: `{203: ('partial', 'Partial')} != {203: ('confirmed', 'Confirmed')}`; the examined-none rule removed: `{106: ('no_data', 'No Data')} != {106: ('low', 'Low Confidence')}` |
| VAL-17 (V11) | `tests/test_validation_dual_rendering.py::test_visualization_only_reads_the_folder_in_dash` | the visualization-only gate removed from `gather_validation`: `assert 'diagnostic' == 'ok'`; with that assertion bypassed in a scratch copy, the next one (the store holds results) failed |

The first wording of VAL-17's row and test said that Dash read "Validation
is disabled." there; the Dash code at `ebcfb1c` shows that it read "No
validation results in this results folder." (the visualization-only
diagnosis over an empty payload), as ruling T2-d states. Both were
corrected (`b273d7a`) and the test asserts that sentence's absence.

## Corrections

Each is a statement the Dash Validation tab made that was not what it
measured or showed. Each is a checklist row marked "ported with
correction", and Dash takes it too, through the view it renders from since
Task 8 (`tests/test_validation_dual_rendering.py::test_the_corrections_reach_dash`,
`::test_an_unrecorded_total_is_not_measured_in_dash`,
`::test_visualization_only_reads_the_folder_in_dash`), except where marked
React only.

| | Correction | Row | Test |
|---|---|---|---|
| V1 | "Species checked: N" counted results, one per sample, organism and method class; the summary states "Checks: N (sample and organism pairs); species: S" | VAL-87 | `tests/test_viewmodels_validation.py::test_the_summary_counts_checks_and_species` |
| V2 | The card filter's labels carried percentage bands ("Confirmed (>80%)") that omit the identity, read-count and breadth rules, and offered no Failed; the labels are the status words and Failed is offered | VAL-88 | `::test_the_status_filters_are_words_and_offer_failed` |
| V3 | The per-read confidence call weighed per-read query coverage as if it were the share of the reference covered ("Broad reference coverage (N%)"), with an amplicon exemption from the QC read-length heuristic; it weighs the result's PAF-measured genome breadth and concentration, borrowed from the coverage result of the same pair when the BLAST result has none (ruling T3-d, its reason names minimap2), and otherwise leaves the component out with "Reference coverage was not measured for this result."; the help text states what the call weighs | VAL-89, VAL-90 | `tests/test_viewmodels_validation_reads.py::test_the_confidence_never_uses_query_coverage`, `::test_the_coverage_row_of_the_same_pair_lends_its_breadth`, `::test_without_a_measured_coverage_row_breadth_is_not_measured`; `tests/test_validation_dual_rendering.py::test_the_confidence_help_is_in_the_help_card_and_the_detail` |
| V4 | The per-read TSV export was the screen's top 5,000 rows by bitscore and said nothing of the cut; it holds every read's best hit | VAL-91 | `tests/test_viewmodels_validation_reads.py::test_the_export_holds_every_read` |
| V5 | A selected sample without results read as the run-level diagnosis ("Waiting for validation results from the pipeline.") while other samples had results; it reads "No validation results for {sample}." and how many results other samples hold (in a batch view, "in this batch") | VAL-92 | `tests/test_viewmodels_validation.py::test_a_sample_without_results_is_stated_as_such`, `::test_a_sample_without_results_in_a_batch_counts_that_batch` |
| V6 | The store's run-wide summary ignored the sample filter and was read by no callback; it is dropped and the summary is computed from the view's rows | VAL-93 | `::test_the_run_wide_summary_is_not_sent` |
| V7 | A nameless result was labelled through a map that takes the NCBI taxid and the database taxid alike; on a database whose taxids are not NCBI's that named another organism's node. Gated on `taxids_are_ncbi` | VAL-94 | `::test_a_result_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`; `tests/test_validation_dual_rendering.py::test_a_rebuilt_row_keeps_its_name_on_a_non_ncbi_database` |
| V8 (React only) | The per-read detail in Dash does not refresh when the results change (the store is a State of that callback); React refetches it on `results.changed` | VAL-95 | `frontend/src/validation/ValidationPage.test.tsx` > "results.changed refetches the summary and the open per-read detail" |
| V9 | The batch-id memo was never cleared at a run boundary; it is wired into both reset paths and the cache inventory | VAL-96 | `tests/test_viewmodels_validation.py::test_the_batch_memo_is_reset_by_both_paths` |
| V10 | A check whose read total was not recorded (a BLAST file without its statistics) read "40 of 0 (0.0%)", "Weak match - treat with caution", and a summary of "Reads validated: -- (no validation data)" beside validated reads; it reads "40 of --", "(--)", the cause ("The number of reads examined was not recorded, so the share validated is unknown.") and a summary that states the validated reads and the checks without a total (ruling T2-c). The parser's status rule is unchanged | VAL-30, VAL-35 | `tests/test_viewmodels_validation.py::test_an_unrecorded_total_is_not_measured`; `tests/test_validation_dual_rendering.py::test_an_unrecorded_total_is_not_measured_in_dash` |
| V11 | A folder opened in visualization-only mode with `blast_validation` off read "No validation results in this results folder." while results were on disk; in that mode the folder decides (ruling T2-d) | VAL-17 | `tests/test_viewmodels_validation.py::test_visualization_only_reads_the_folder`; `tests/test_validation_dual_rendering.py::test_visualization_only_reads_the_folder_in_dash` |
| V12 (React only) | Per-read E-values were written as the float's full representation (`9.999999999999999e-51`); Python writes two significant digits in scientific notation ("1.0e-50"; "0" for zero; "--" when not measured) (ruling T9-c) | VAL-112 | `tests/test_api_validation.py::test_the_evalue_text_has_two_significant_digits` |

Beside these, the chart cap (ruling T9-b, VAL-113, React only), ruling
T2-a ("taxid N" for a nameless result where Dash showed "Unknown",
VAL-109), the absent `blast_validation` key read with the default of
`default_config` (VAL-110), and the React colour corrections of ruling 4
(VAL-97 to VAL-103) are rows of their own.

V7's outcome. The plan made V7 conditional on a test (Task 2). Written
first against the naming path of the time (the result's species, else the
watchlist map by NCBI taxid and database taxid, as `build_species_by_taxid`
builds it), the test failed:
`AssertionError: assert 'Bacillus anthracis' == 'taxid 1392'`. On a
database whose taxids are not NCBI's, a result at node 1392 (another
organism's node there; *B. anthracis*'s NCBI taxid) was labelled
"Bacillus anthracis". The NCBI-taxid path is now gated on
`profile_flags(flags)[0]` (`taxids_are_ncbi`); the database taxid always
names the row, and with `taxids_are_ncbi` true 1392 is named "Bacillus
anthracis" again; the test pins both. Dash's sequence-matching selector
takes its names from the view's rows since Task 8. The coverage and
consensus selectors used the ungated map until the final fix wave (a
result at database taxid 1392, *F. tularensis*, was listed as "Bacillus
anthracis (taxid 1392)"); `watchlist_species_by_taxid` then read the view's
gated map (`validation.watchlist_names`), and
`tests/test_validation_tab_helpers.py::TestSelectorNamesAreGated` pinned both
selectors. Plan 3f removed the helper and that test (`6bb7ac9`): Dash's
coverage and consensus selectors name results from the plan 3f views, through
`validation.watchlist_names`
(`tests/test_validation_coverage_dual_rendering.py::test_the_dash_selectors_name_results_as_the_views`).

V3's outcome. Most BLAST results carry no genome breadth of their own, so
with the breadth component left out wherever the BLAST row lacked one, most
confidence calls would have read "not measured" although the coverage
result of the same pair had measured it (Task 3 report, concern 5). Ruling
T3-d borrows the coverage result's measured breadth and concentration, and
the reason names that minimap2 measured it.

## Defects found in the Dash tab

Items 1 to 12 are V1 to V12 above, each in Dash as it stood at `c45fa20`
(V8 and V12 remain in Dash). Found besides:

13. **The match-quality chart drew a range from 0 to the mean** for a bar
    whose minimum and maximum were not measured, whenever another bar had a
    range (the "both" result for 1773 in the synthetic tree: mean 97.5, a
    minus arm of 97.5; Task 2 report). The view sends no range for such a
    bar and React draws none; Dash's plotly chart keeps its own rendering.
14. **Dash's chart, grouped per-read dropdown and E-value grid** are
    unchanged: a bar per result (3,096 at 129 x 24), a dropdown of every
    result (rendered only while open, so no DOM cost), and E-values as the
    float writes them. Rulings T9-a to T9-c are React only.

## Defects introduced or found during the plan, and fixed

- **"40 of 0 (0.0%)"** (Task 2 review): the first view kept Dash's
  arithmetic for a total that was not recorded; correction V10 (`5de75ed`).
- **False sentences** (Task 2 review, ruling T2-d): visualization-only
  without `blast_validation`, the V5 sentence in a batch view, and "Reads
  were examined" over checks that all failed (`5de75ed`;
  `tests/test_viewmodels_validation.py::test_the_chart_does_not_say_failed_checks_were_examined`).
- **The per-read log flood and uncapped subjects** (Task 3 review, I1 and
  I2): a garbled TSV logged an ERROR traceback and was parsed again on
  every request (up to about once a second per tab); every reference
  subject was sent, so a reads page passed 32 kB at about 300 subjects. A
  failed parse is remembered per file version (ruling T3-a), and the top 20
  subjects are sent with their count and a remainder sentence (T3-b)
  (`1dad1e2`; `tests/test_viewmodels_validation_reads.py::test_a_failed_parse_is_remembered_per_file_version`,
  `::test_the_subjects_are_capped_with_their_remainder`). A NaN mean
  identity, a server path in a message and a warning per request were
  fixed in the same round (T3-c; `::test_the_subjects_are_json_safe`,
  `::test_an_unexpected_failure_states_its_type_only`,
  `::test_the_warning_names_the_file_once_per_file`).
- **A false sentence in the batch view's per-read detail** (Task 4
  review): a result that exists only in one batch answered "No per-read
  BLAST data on disk for this organism." although a per-batch TSV existed,
  and a result in both views mixed the batch row's identity with the
  run-so-far reads in the confidence call. The detail always describes the
  run so far and says so (ruling T4-e; `bd797fb`;
  `tests/test_api_validation.py::test_in_the_batch_view_the_detail_is_the_run_so_far`).
- **Stale response bytes** (Task 4 review): the kept bytes of a memoised
  view could be served for a view rebuilt under the same key (a change
  inside a stability window moves time, not the key). They are served only
  for the view object they were built from (ruling T4-f;
  `::test_kept_bytes_are_served_only_for_the_view_they_were_built_from`).
- **The view controls unmounted on use** (Task 6 review): a view or batch
  change was a new query key with no placeholder, so the radio and the
  batch select left the DOM (focus lost; arrow keys through the batches
  failed). The previous answer is kept as a placeholder within one
  selection (`60b9631`; `frontend/src/validation/ValidationPage.test.tsx` >
  "the view controls stay mounted and keep focus while the next view
  loads").
- **Tests that could not tell Python's words from the browser's** (Task 7
  review), the reads pager that stranded an operator on an empty page
  when the total shrank, and histogram bin labels formatted in the browser
  (`c439fef`).
- **The Dash store held every row twice** (Task 8 review): 4,867,440 bytes
  at 129 x 24, against "Browser stores are slim"; the rows are rebuilt from
  the slim dicts and the store is 2,841,292 bytes, with a budget (`b90773c`;
  `tests/test_payload_budgets.py::TestValidationStoreHoldsOneCopy::test_the_view_adds_a_bounded_amount`,
  `tests/test_validation_dual_rendering.py::test_the_store_holds_one_copy_of_each_row`).
  A load failure read "Waiting for validation data..." in the same change;
  it states the failure (`::test_a_load_failure_says_so`).
- **3,120 selector options and 3,096 chart bars** (Task 9): the open page
  held 5,783 elements with the table and the per-read detail open, and
  27,488 with the chart as well. Rulings T9-a (a sample select, then that
  sample's results) and T9-b (at most 100 bars) (`f3bfeed`).
- **The code-size gate, missed twice**: `viewmodels/validation.py` was 810
  lines at Task 7's head (trimmed to 799 in Task 8) and 832 at Task 9's
  (ruling T9-b), past the gate's 800; neither task's gate list named the
  check. This task moved `chart_selection`, `CHART_CAP` and the chart's two
  empty sentences unchanged into `validation_texts.py` (`1030dd2`, 792
  lines); one test reads `CHART_CAP` from its new module.

## The final fix wave

The final review (two seats, server and frontend, range
`c45fa20..9ddc974`) found three Important items and a list of minors that
the controller re-graded into one wave. Each was written as a test that
failed first, then fixed; a test that pins existing behaviour (no defect)
was shown failing against a deliberate mutation instead, and is marked so.

Commits: `5b52139` (server), `ae72dd0` (frontend), and this note's.

- **I1, V7 in Dash's Genome Coverage and Consensus selectors.** With
  *F. tularensis* (NCBI 263, database 1392) and *B. anthracis* (NCBI 1392,
  database 4005020) watched on a database whose taxids are not NCBI's, a
  coverage result at node 1392 was listed as "Bacillus anthracis (taxid
  1392)" and one at 263 as "Francisella tularensis (taxid 263)":
  `build_species_by_taxid` mapped NCBI and database taxids into one dict,
  ungated, the last writer winning. `watchlist_species_by_taxid` then read
  the view's gated map, made public as `validation.watchlist_names` (plan 3f
  removed the helper and its test in `6bb7ac9`; the plan 3f views name these
  results since);
  `build_species_by_taxid` and its test are removed, and `view_from_store`
  uses the public `validation.build_rows` (formerly `_rows`).
  `tests/test_validation_tab_helpers.py::TestSelectorNamesAreGated::test_coverage_selector_names_the_database_node`
  and `::test_consensus_selector_names_the_database_node` (VAL-94).
- **I2, the BLAST CSV wrote 0 for values not measured** (both interfaces).
  A check whose total was not recorded read "40 of --" on screen and
  `total_reads=0`, `percent_validated=0.0` in the file; a failed check
  exported an identity, read alignment and share of 0.0; a result the
  screen names had an empty species. The read total, the share validated,
  the identity mean, minimum and maximum and the read alignment now come
  from the view's row (an empty cell when not measured), and the species is
  the name shown; Dash's columns and their order are kept, with a species
  column added where the Store had none. VAL-62 is now "ported with
  correction".
  `tests/test_viewmodels_validation.py::test_the_csv_writes_no_zero_for_a_value_not_measured`;
  `::test_the_csv_is_dashs_export` (edited: Dash's cells for every column
  but those, which are the row's; the third case is the minimap2 aggregate
  beside a BLAST file).
- **F1, the per-read detail switched organism without saying so.** When
  the URL's result left the view (Single batch without it, or a results
  change), the detail showed the first entry while the URL kept the old
  key, and jumped back when the result returned; the body named no
  organism. Now the page states "The result chosen is not in this view.",
  draws no detail, requests no reads and leaves both selects on Dash's
  placeholder ("Select a species to inspect its reads...") until the
  operator chooses; the detail's heading names the result's species and
  sample as Dash's chart labels a bar. VAL-53.
  `frontend/src/validation/ReadDetail.test.tsx` > "a result that leaves the
  view is stated, and no other result is shown in its place" (replaces "a
  result that leaves the view falls back to the first entry and requests
  it") and > "the detail heading names the organism and the sample of the
  result shown".
- **Minors, server.** "1 more read validated" (and "1 read validated")
  are singular (`::test_one_more_read_is_singular`); a result with nothing
  examined and nothing validated reads "0 of 0" with the share "--", not
  "0.0%", and an empty share cell in the CSV
  (`::test_a_total_of_zero_has_no_share_validated`); the main view's error
  message names the exception's type only, the text going to the log
  (`::test_a_parser_failure_is_the_error_state_logged_once`, edited, and
  `tests/test_api_validation.py::test_a_parser_failure_is_the_error_state_on_both_routes`,
  edited; fixture `validation.error.json` regenerated);
  `::test_one_build_per_key` asserts that a change of `running`, of the
  database flags and of the taxid mappings' signature rebuilds (pins
  existing behaviour; each assertion failed against a mutation that
  dropped its part of the memo key); `_build_view`'s docstring names the
  `:settling` marker; the summary's reads sentence moved unchanged in
  substance to `validation_texts.summary_reads_text` to keep
  `viewmodels/validation.py` under the code-size gate; cosmetic lines in
  `api/validation.py` and `ValidationRowView.from_view`; the stale
  "plan 3e for Validation" clause of CLAUDE.md's Phase 3b limits.
- **Minors, frontend.** The chart's bar titles and hidden table write the
  mean identity and its range in Python's `identity_text` and
  `identity_range_text` (`BarChart` takes an optional `text` and
  `rangeText` per bar) (`MatchQualityChart.test.tsx` > "the bar titles and
  the hidden table write identity in the API's texts, never the
  browser's"); tone assertions for VAL-101 (`BlastTable.test.tsx` > "a
  status cell is told by its word and tone: low and failed amber,
  confirmed neutral, never green or red (VAL-101)") and VAL-102
  (`ReadDetail.test.tsx` > "moderate and low confidence are amber, never
  red (VAL-102)"), both pinning existing behaviour and failing against a
  mutation of the tone maps; the sample-switch test asserts the previous
  sample's scope line left the banner (pins existing behaviour; not shown
  failing); `ReadDetail` writes `NO_VALUE`; the unused `OWN_WORDS.bin` is
  removed.

## Corrections to statements made during the work

- **The plan's 1 MB figure was not measured** before it was set; the
  measured response at 129 x 24 is about 2.2 MB (ruling T4-c).
- **The Validation route size.** The controller's figure for the route
  chunk was 10.5 kB (Task 7); after Task 9's rulings it is 10.7 kB (Task 9
  and this task).
- **VAL-17's first wording** in this task (see "The checklist").
- **Task 8's VAL-110 test** was written after the implementation and not
  run against the old code (Task 8 report).

## Rules established

Each is in CLAUDE.md ("API and state hub") with its tests; in brief:

- Validation is decided in `viewmodels/validation.py`, `validation_texts.py`
  and `validation_reads.py`, and both interfaces render it
  (`tests/test_validation_dual_rendering.py::test_dash_states_what_the_api_states`,
  `::test_the_blast_callbacks_call_the_view_and_no_parser`,
  `tests/test_api_validation.py::test_both_routes_are_the_views_of_gather_validation`).
- Results come only through the shared parser
  (`tests/test_viewmodels_validation.py::test_rows_come_from_the_shared_parser`).
- Two memos, keyed and bounded as stated in CLAUDE.md, wired into both
  reset paths and the cache inventory.
- The Dash store holds the view's JSON with one copy of each row until plan
  3f.
- The routes follow the data-page rules of plans 3a to 3d.

## Rulings on the spec

From the plan ("Rulings on the spec"):

1. **Plan 3e covers the shared view and the BLAST sub-tab; plan 3f covers
   Genome Coverage and Consensus**; their rows are `left out: plan 3f`.
2. **Bars from numbers are SVG, not plotly**; the histograms are binned in
   Python (30 bins) and the browser never receives every read.
3. **The per-read table pages on the server** (50 rows, Dash's order),
   with no column sort or filter (question 4).
4. **Status tones follow the React colour rules**: Confirmed
   neutral-strong, Partial, Low Confidence and Failed caution, No Data
   neutral; bars below the reference line caution (question 3). Dash keeps
   its colours.
5. **The Detailed Results table is a plain table**, sorted in the browser
   by numbers the API sends, paged at 25 with 10, 25, 50 and 100.
6. **Exports are GET routes** answering CSV or TSV.

## Decisions

The controller's rulings of the ledger, in its order, as written (27 ledger
lines). They can be reproduced with `grep -nE "^Ruling" progress.md`. "P"
marks the rulings made when the tasks were checked against each other
before execution.

- Ruling P1: Task 6 sets a provisional Validation route budget (measured + 5 kB, rounded up to the next 5 kB); Task 7 re-measures with the chart, table and per-read detail and sets the final budget by the same rule (the only raise allowed); Task 10 records it — the route chunk is incomplete in T6 — cost if wrong: one budget edit.  [ledger line 23]
- Ruling P2: Task 2 creates tests/validation_trees.py with writers for the oracle's extra trees (a failed BLAST TSV, an on-demand result superseding a pipeline result, a minimap2-only aggregate beside a BLAST TSV, a GTDB-shaped db-taxid tree), reusing tests/validation/generate_synthetic_data.py for the base tree — the generator has none of these — cost if wrong: one test module.  [ledger line 24]
- Ruling P3: Task 4 builds the 129 x 24 validation tree in Python tests directly with scripts/perf/fixtures.py FixtureSpec(validation_pairs, validation_batches); Task 9's e2e fixture dataset_validation_129x24 uses the same spec — the budget test cannot wait for T9 — cost if wrong: none.  [ledger line 25]
- Ruling T1-a: the one-line documentation fix of VAL-50 was checked by the controller (the layout has exactly 9 headerTooltip entries; the row now says 9 of 12) instead of a scoped re-review subagent — a single checklist sentence against a grep count — cost if wrong: a doc slip reaching the final review.  [ledger line 30]
- Ruling T2-a: a result without a species reads "taxid N" (view) where Dash showed "Unknown" — more informative, not a false statement either way; Dash takes it in Task 8; checklist row records it — cost if wrong: one word.  [ledger line 34]
- Ruling T2-b: the minimap2 summary's "both" double row (status counts can exceed checks) is plan 3f's (the coverage summary); recorded — cost if wrong: none in 3e (BLAST summary unaffected).  [ledger line 35]
- Ruling T2-c: correction V10 (both interfaces): an unmeasured total is not measured ("N of --", percentage "--"; the summary states the validated reads and how many checks have no recorded total); and the parser's UNCERTAIN case (validated > 0, total unknown; shown as "low") keeps its status but its explanation states the cause ("The number of reads examined was not recorded, so the share validated is unknown.") instead of "Weak match - treat with caution" — the parser's rule is core behaviour (not changed), the words are the view's — cost if wrong: two sentences.  [ledger line 39]
- Ruling T2-d: re-graded into this fix round (false sentences on screen): V11 visualization-only with blast_validation false says "No validation results in this results folder" while results are on disk — the folder decides in visualization-only mode; V5 in the single-batch view says "in this batch"; the identity-chart empty sentence "Reads were examined..." is not used when every BLAST row failed — cost if wrong: small wording changes.  [ledger line 40]
- Ruling T3-a: a parse failure is remembered per file version (same key: realpath, mtime_ns, size, inode) and not retried until the file changes; a refused open (permissions) stays uncached — narrows the plan's "never cached" to the one failure that only a content change can heal — cost if wrong: a failure served until the file changes, which is when it can change.  [ledger line 49]
- Ruling T3-b: top_subjects sends the top 20 by reads plus subjects_total and a remainder sentence from Python ("and N more subjects holding M reads"); subject_agreement stays computed over all subjects — Dash's 200 px grid shows about 5 rows — cost if wrong: an operator cannot scroll past 20 subjects (a parity row records it).  [ledger line 50]
- Ruling T3-c: re-graded into this round: M3 top_subjects values made JSON-safe (a NaN mean_pident would make the response model refuse the whole view); M2 the response message never carries a server path (type name only; the exception stays in the log); M1 the view's warning names the file and dedups per (file, message).  [ledger line 51]
- Ruling T3-d: a BLAST row without its own genome_breadth takes the measured genome_breadth and coverage_concentrated of the coverage-class row of the same (sample, taxid) when one exists (same reads' organism, PAF-measured), and its confidence reason names that it was measured by minimap2; with no sibling, "not measured" stands — otherwise most BLAST rows would read "not measured" while the PAF measurement exists — cost if wrong: a confidence reason cites a coverage measured by the other method (stated as such).  [ledger line 52]
- Ruling T4-a: the API view sends only the rows the page draws: BLAST-class rows (method_class == "blast"); plan 3f adds a coverage route with the minimap2-class rows. The API row model carries only fields the page uses (every text the page shows plus the numbers it sorts/draws by). The summary for the minimap2 class stays (counts only). Dash keeps the full view — Dash's coverage callbacks need it, and the 129 x 24 worst case (every watched organism confirmed in every sample) is far beyond real runs (a few hundred results) — cost if wrong: 3f must add a route rather than read /validation.  [ledger line 60]
- Ruling T4-b: the serialised response bytes are cached per memoised view (keyed by the view object's identity / the memo key; dropped with it), so a memo hit costs about the transfer; the memo-hit budget (10 ms) stands.  [ledger line 61]
- Ruling T4-c: if /validation at 129 x 24 still exceeds 1 MB after T4-a, the measured figure becomes the recorded ceiling (a test asserts it with ~10% headroom and states the realistic size, e.g. at 129 x 2 and at 20 x 24) and the excess is stated in the note and to the owner — the DOM stays bounded by the 30-card cap and table paging; the 1 MB was not measured — cost if wrong: a slower first load at the stress case only.  [ledger line 62]
- Ruling T4-d: the per-read routes accept the same view/batch query as /validation and look the row up in that view (a batch-only result opens from the batch view); `_state_tsv` becomes a public name in validation_reads (no alias) — cost if wrong: none.  [ledger line 63]
- Ruling T4-e: the per-read detail always describes the run so far: in the batch view the route takes the cumulative view's row for the same (sample, taxid) and its coverage sibling; with no cumulative row it answers no_reads with "The per-read detail reads the run-so-far BLAST file, which does not hold this result yet."; in the batch view the detail carries a Python note "Per-read detail: run so far, not this batch." — keeps the plan's "opens exactly the TSV _blast_tsv_path names" constraint — cost if wrong: an operator wanting one batch's reads does not get them (a parity row).  [ledger line 66]
- Ruling T4-f: re-graded into this round: kept response bytes are served only for the view object they were built from (identity check), so a rebuilt view under the same key (time-only change inside a stability window) is never masked; the per-read selector's per-sample counts are sent from Python (no browser count); decimals carry their text (alignment_length_mean_text; per-read rows pident/bitscore/evalue/qcovs texts; top subjects mean_pident_text) — cost if wrong: a few more bytes per row.  [ledger line 67]
- Ruling T6-a: accepted presentation choices: no all-zero summary beside BLAST Not Run / No BLAST Results / a sample without results (Dash draws zeros); the no-match sentence names the filter by its label; those notices use an information icon (the shield-check is Confirmed's icon here); neutral-strong = the neutral tone with a heavier border and badge — each a checklist row — cost if wrong: small visual differences.  [ledger line 79]
- Ruling T7-a: whether a result's mean identity is below the reference line is decided in Python: the view row gains `identity_below_reference: Optional[bool]` (None when identity not measured), added to the API row model and fixtures in Task 7; the chart's caution tone and the words stating it come from that field — the browser compares no numbers (CLAUDE.md: a rule the browser computes needs one Python definition and a case file) — cost if wrong: one more field per row.  [ledger line 90]
- Ruling T7-b: the per-read selector's entry label "{species} (taxid {taxid})" / "taxid {taxid}" is a fixed Dash format cited in words.ts; grouping counts come from Python (read_groups) — sending every entry label from Python pushed /validation at 129 x 24 to 2,398,851 B, over the ceiling — cost if wrong: one label format in the browser.  [ledger line 93]
- Ruling T7-c: confidence_level_text and confidence_score_text on the reads view accepted (number + text rule) — cost if wrong: none.  [ledger line 94]
- Ruling T9-a: the per-read selection becomes two selects: a sample select (from read_groups, with Python's header/count words) and an organism select within the chosen sample (entries as today); URL keeps `read` = row key (the sample select derives from it); at most ~24 + 129 options at once; VAL-53 becomes "ported with correction" (DOM budget) — Dash's grouped list would put 3,120 options in the DOM — cost if wrong: one more click for the operator.  [ledger line 115]
- Ruling T9-b: the match-quality chart shows at most 100 bars, chosen in Python (the 100 lowest mean identities, ties by status rank then key), with a Python remainder sentence ("Showing the 100 results with the lowest mean identity of 3,096; the table lists all."); the view gains the chosen keys (or a per-row flag) and the sentence; the table and cards are unchanged; a correction row — the chart's per-bar elements and accessible table made 27,488 elements — cost if wrong: an operator sees 100 of the bars (the ones nearest or below the line).  [ledger line 116]
- Ruling T9-c: correction V12: per-read E-values are written in Python as scientific notation with two significant digits (e.g. "1.0e-50"; "0" for zero), not the float's full representation (Dash's grid showed 9.999999999999999e-51) — readability — cost if wrong: a rounding of a value that is only compared by order of magnitude.  [ledger line 117]
- Ruling T9-d: the all-three-sections-open count (3,555) is a recorded measurement, not a budget: the plan's 3,500 budget is for the table and the per-read detail open (2,821, met); the chart adds ~734 elements (100 bars + their accessible table); stated in the note — cost if wrong: 55 elements over a figure the plan did not budget.  [ledger line 120]
- Ruling T9-e: the docstring + test + blank-line fix d22babb was checked by the controller (diff read; chart test run: 2 passed) instead of a scoped re-review subagent — cost if wrong: a test slip reaching the final review.  [ledger line 125]

## Deferred findings

The ledger's deferred items (14 lines; `grep -nE "minor \(deferred"
progress.md`), as written, with what became of each below the list.

- Task 1: minor (deferred -> Task 6/7 dispatch): VAL-26 and VAL-86 describe React-only behaviour under Dash sources (VAL-86 marked left out: plan 3f); VAL-66 "within the page's refresh rule" uncheckable; no rows for the Advanced accordions' blurbs, their collapsed default, the sort selector's default; VAL-62 should say the export columns are the union of the slim keys.  [ledger line 28]
- Task 2: minor (deferred): test_one_build_per_key lacks running / profile-flags / mapping-signature / single-entry-toggle rebuild assertions; _build_view docstring should name the :settling marker as the invalidation; the absent-blast_validation default divergence from Dash (view True via default_config, Dash .get False) needs a checklist row (Task 10).  [ledger line 41]
- Task 2: minor (deferred): "1 more reads validated" not singular-aware.  [ledger line 44]
- Task 3: minor (deferred): M4 an export during an in-place rewrite can hold a partial read set (take the key before and after, retry once); M5 no test pins that a file rewritten during its parse is not kept, and the LRU test checks the count not the evicted entry.  [ledger line 53]
- Task 3: minor (deferred): a file with a remembered garbled parse that later becomes unreadable at the same mtime answers the old "could not be parsed" state (cosmetic).  [ledger line 56]
- Task 4: minor (deferred): stray double blank line api/validation.py:350; over-long line in ValidationRowView.from_view; error_reads/_empty_view send total_reads=0 and confidence_score=0.0 for not measured (client keys on state).  [ledger line 68]
- Task 5: minor (deferred): BarChart assumes non-negative values (a negative low draws outside the plot; low > high untested); the range test asserts only '85' in the title.  [ledger line 75]
- Task 6: minor (deferred): a view/batch change starts from loading with no placeholder (the page flashes when switching batches).  [ledger line 80]
- Task 6: minor (deferred): e2e docstring says Failed filter but applies `low`; only the sort reset of show-all is tested; diagnostic with diagnosis None falls to an empty heading (Python never produces it).  [ledger line 85]
- Task 7: minor (deferred, final review): at 390 px the main column is ~140 px wide and the 200 px select overflows (app shell).  [ledger line 95]
- Task 7: minor (deferred): unnamed-result check by string comparison in readOptions; VAL-101 evidence lacks tone assertions; reads export under stale untested; ReadDetail hard-codes '--' (use NO_VALUE); OWN_WORDS.bin unused; the open detail also refetches on every run.status (known limit); a gone read key stays in the URL; readsPage formats only the total, not first/last.  [ledger line 100]
- Task 8: minor (deferred -> Task 10 known limits): seven sequence-matching callbacks each rebuild the view from the store (~32-37 ms each at 6,192 rows, ~250 ms server CPU per store change at the scale envelope); validation.py docstrings compressed to fit the gate (module docstring no longer explains V5/V7).  [ledger line 108]
- Task 8: minor (deferred): view_from_store imports the private validation._rows (make public later).  [ledger line 111]
- Task 9: minor (deferred): chart_remainder_text never covered by axe (synthetic tree < 100 results).  [ledger line 123]

Settled within the plan or by this task: the Advanced sections' blurbs,
collapsed default and sort default (line 28; rows VAL-104 to VAL-108), the
absent `blast_validation` row (line 41; VAL-110, Task 8), the
"Waiting"-placeholder flash between batches (line 80; Task 6's fix keeps
the previous answer within one selection), the open per-read detail's
refetch on every `run.status` and the seven Dash callbacks (lines 100 and
108; under "Known limits"). The final fix wave settled line 44, line 111,
the memo-key assertions and the `:settling` docstring of line 41, the blank
line and the long line of line 68, and the tone assertions, `NO_VALUE`,
`OWN_WORDS.bin` and the gone read key of line 100 (section "The final fix
wave"). Still open: the remainder of lines 28, 41, 53, 56, 68, 75, 85, 95,
100 and 123; those that limit what an operator sees are under "Known
limits".

## Known limits

- **The per-read detail reads the run-so-far file**, also in the
  single-batch view, where it says so (ruling T4-e; question 5).
- **The per-read table pages on the server** (50 rows) with no column sort
  (ruling 3, VAL-60; question 4). The histograms show the distributions.
- **No AG Grid column filters** on the results table (ruling 5, VAL-52).
- **The chart shows at most 100 bars**, the 100 lowest mean identities, and
  says how many it leaves to the table (ruling T9-b).
- **Dash keeps its own chart (a bar per result), grouped per-read dropdown
  and E-value grid**; rulings T9-a to T9-c are React only.
- **Seven Dash callbacks each rebuild the view from the store**: about
  250 ms of server CPU per store change at 129 x 24 (ledger line 108).
- **An open per-read detail also refetches on every `run.status`** (ledger
  line 100); with its parse kept, such a request took about 2.5 ms at
  50,000 reads.
- **`/validation` at 129 x 24 is about 2.2 MB** (ruling T4-c), proportional
  to the results at about 703 bytes each.
- **With every section open the page holds 3,555 elements**, 55 above the
  3,500 budgeted for the table and the per-read detail open (ruling T9-d).
- **The Genome Coverage and Consensus sub-tabs are Dash only** until plan
  3f. `/validation` sends only BLAST-class rows (ruling T4-a), so plan 3f
  must add a coverage route; the minimap2 summary's "both" double row
  (status counts can exceed checks) is plan 3f's (ruling T2-b). The
  coverage and consensus selectors name a nameless result through the
  view's gated map since the final fix wave (V7, section "Corrections").
- **`/validation` is transferred again on every `run.status`** for each
  open Validation tab (React's `INVALIDATES`), about 2.2 MB at 129 x 24;
  the server serves the kept bytes (ruling T4-b), so the cost is the
  transfer and the browser's parse, not a rebuild.
- **At 390 px** the main column is about 140 px wide and the 200 px select
  overflows (ledger line 95, an app-shell question).
- **A file whose remembered garbled parse later becomes unreadable at the
  same mtime** answers the old "could not be parsed" state (line 56).
- **An export taken during an in-place rewrite** can hold a partial read
  set (line 53).

## What the gate conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note).

1. Operator review: nothing gained. The catalogue holds 401 entries and
   was captured once in Task 9 (804 PNG images and one PDF); no package
   was prepared or sent.
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and figures at 24 and 96 barcodes in a browser:
   the Validation page's DOM, payload and filter and sort redraw were
   measured in a browser at 24 samples (129 organisms each); the
   report-to-summary latency on the synthetic tree only; nothing at 96.
4. Estimates in person-weeks: not re-based. For the record of effort: 9
   tasks, each reviewed, with 8 fix rounds, committed between 13:10
   (`c45fa20`) and 17:40 (`d22babb`) on 2026-11-30, plus this task.

## Owed

- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`);
  this branch has not been pushed.
- The targets on a field laptop; Linux; Python 3.11 and 3.12 (everything
  here ran on macOS with Python 3.13.0); Firefox and Safari.
- A real-time run with the Validation page open; every latency figure here
  is from a browser test.
- The air-gapped rig, owed since Phase 2; the operator review of the
  catalogue.
- Plan 3f (Genome Coverage and Consensus) and the coverage route.
- The whole-branch review of this plan, which follows this note.

## The flaky wheel test

Task 9's full suite failed once in
`tests/test_wheel_ships_assets.py::TestLeftoverBuildDirectoryIsIgnored::test_a_stale_file_in_build_lib_is_not_in_the_wheel`:
the sdist build reported "No such file or directory:
'nanometa_live-0.20.0/tests/test_api_events.py'"; the file passed alone. In
this task the full suite passed twice with that test included. The cause
was found by reading setuptools 82.0.1: `sdist.make_distribution` builds the
release tree in the current directory (`<checkout>/nanometa_live-0.20.0/`)
and removes it after archiving, so two sdist builds started in one checkout
at the same time remove each other's tree. Two concurrent `python -m build
--sdist` runs in this checkout reproduced the error in 3 of 3 rounds (one
build of each pair failed with `[Errno 2] No such file or directory:
'nanometa_live-0.20.0/...'`, a different file each time). Within one suite
run the builds cannot overlap: `--dist=loadfile` keeps the test file on one
worker. The failure therefore needs a second build in the same checkout
from another process at the same moment (another test run or a hand-built
wheel; in Task 9's session other work used this checkout). This was not
proven to be what happened in Task 9's run; it is the only mechanism found
that produces that message. Nothing was changed: building from a copy of
the checkout, or a lock around the build, would remove the race.

## Gates

Run in this task, 2026-11-30 17:46 to 18:07, this machine, serially. The
full suite, the code-size gate, the fixtures check and the per-poll gate
ran on the tree of `a1acf6b`; after `1030dd2` (the code-size split) the
code-size gate, the fixtures check and the validation, API and cache
inventory tests (231 passed) ran again, and the frontend, browser, serial
and wheel gates ran on that tree or later. The documentation changed
afterwards, and the full suite and the documentation fences ran again
after it (last row); the per-poll gate was not run again (the split moved
no loader code). The machine was shared with other work: the 1-minute load
average was 10.8 at the start, 3.7 to 4.1 during the browser and serial
measurements.

| Gate | Result |
|---|---|
| Disk before the gates | 10 GiB free on `/` |
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-e10full` | 7726 passed, 202 skipped, 5 xfailed in 66.10 s (17:47, load 10.78 at the start, 10.25 at the end); the wheel test above passed |
| `scripts/check_code_size.py` | at `a1acf6b`: FAIL, `nanometa_live/viewmodels/validation.py (832 lines)`; after `1030dd2`: OK, no new violation (174 baselined) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference (the unreadable-report fixture logs its expected warning) |
| Per-poll cost gate, CI arguments | OK at 17:48 (load 8.43 to 7.44); section "Budgets" |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning printed (17:50, load 3.1 to 3.8) |
| `npm --prefix frontend test` | 81 files, 664 tests passed (39.4 s; load 3.8 at the start, 7.9 at the end) |
| `npm --prefix frontend run build`, `size`, `check:api` | built; initial JavaScript 184.8 kB gzip (budget 250), CSS 40.3 kB (budget 60); Quality Control route 10.2 kB (budget 20); Validation route 10.7 kB (budget 20); Taxonomy route 408.5 kB (budget 425); `src/api/schema.d.ts matches docs/api/openapi-v1.json` (17:52, load 8.5 to 9.0) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-e10e`, serially | 80 passed in 312.75 s (17:52 to 17:57; load 8.08 at the start, 3.71 at the end; the Validation tests at 3.7 to 4.1) |
| `python -m scripts.perf.validation_request_time --check`, serially | memo hit 1.63 ms median of 20 (budget 10 ms), first build 1,806 ms, load 3.94; again at 17:58: 1.59 ms, 1,801 ms, load 3.95; exit 0 both |
| `python -m scripts.perf.taxonomy_request_time --check`, serially | 2.87 ms median of 20 (budget 5 ms), load 3.94; again: 2.81 ms; exit 0 both |
| `python -m scripts.perf.qc_request_time --check`, serially | 2.39 ms median of 20 (budget 5 ms), load 3.94; again: 2.37 ms, load 3.95; exit 0 both |
| `python -m build -o /tmp/nm-pytest-e10wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`; wheel 2,831,407 bytes, sdist 3,830,920); 18 passed (17:58, load 3.80 to 3.95) |
| After the documentation changes (all but CLAUDE.md's test-count line and this row), 18:05 | full suite again: 7726 passed, 202 skipped, 5 xfailed in 61.84 s (load 2.76 at the start, 12.38 at the end); the wheel test above passed again; the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 101 passed, after every change |

`tests/test_decision_records.py` was not needed: `docs/decisions/` is
unchanged. The basetemps and the wheel directory were deleted.

The final fix wave's gates, 2026-11-30 19:10 to 19:20, on the tree of
`ae72dd0` with this note's changes, serially, on the same shared machine:

| Gate | Result |
|---|---|
| Full suite, `nf-core`, `--basetemp=/tmp/nm-pytest-fw3e` | 7729 passed, 202 skipped, 5 xfailed in 77.72 s (19:12; load 9.05 at the start, 11.90 at the end) |
| `scripts/check_code_size.py` | OK, no new violation (174 baselined) |
| `scripts/dump_api_fixtures.py --check` | exit 0 (after regenerating `validation.error.json`; no model, schema or type changed) |
| Per-poll cost gate, CI arguments | OK (19:13, load 11.19 to 9.88) |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning (19:10, load 4.8) |
| `npm --prefix frontend run test` | 81 files, 668 tests passed (50.7 s; load 4.8) |
| `npm --prefix frontend run build`, `size`, `check:api` | built; initial JavaScript 184.8 kB gzip, CSS 40.3 kB; Validation route 10.9 kB (budget 20); Quality Control 10.3 kB; Taxonomy 408.5 kB; schema matches |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-fw3ee` | 80 passed in 314.31 s (19:13 to 19:18; load 9.88 at the start, 6.50 at the end) |
| Parity, words, frontend-contract, compatibility-matrix and decision-record fences | 101 passed, after the documentation changes |

The request time scripts and the wheel check were not run again (no loader, memo or
packaging change). The basetemps were deleted.

## Checks of this note

The commit hashes were checked against `git log --oneline c45fa20^..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which runs them); the rulings and deferred
findings were copied from the ledger by a script that matches the two
`grep` patterns above (27 and 14 lines; the ledger ended at its line 127
when they were copied). The numbers were copied from the task reports named
beside them, except those labelled "this task", which come from the runs
above. Where two sources differ, both are given: the payload sizes differ
by a few bytes between the test client, the script and the browser because
the responses name the temporary results folder.
