# The Validation page, Genome Coverage and Consensus (Phase 3f): checklist and measurements, 2026-11-30 to 2026-12-01

Verification of the work planned in
`docs/superpowers/plans/2026-11-30-react-migration-phase3f-validation-coverage-consensus.md`
(Task 10), on the local branch `feat/react-migration-phase3f`, created from
`feat/react-migration-phase1` at `fde6fd4` (the plan commit). The branch has
not been pushed, so no CI run exists for it. The plan was executed task by
task, each task with its own review; the execution ledger and the task
reports and reviews are kept with the plan workspace
(`.superpowers/sdd/2026-11-30-react-migration-phase3f-validation-coverage-consensus/`,
outside the repository's tracked files). "Ledger line N" below refers to
`progress.md` there; "Task N report" to `task-N-report.md`. The work ran
from 20:47 on 2026-11-30 (`00659f5`) to about 02:40 on 2026-12-01; the file
name keeps the plan's date.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner, and the whole-branch review of this
plan follows this note.

## Outcome

The Validation page at `/v2/validation` now has its three sub-tabs. The
Genome Coverage sub-tab shows the coverage summary, the result cards (30
until "Show all"), the result choice (a sample, then one of its results),
the MAPQ filter and the depth threshold with Apply, and for the chosen
result the depth plot (the stretches below the threshold marked, the
threshold line, the amplicon zoom), the cumulative curve, the depth
histogram with its mean, the statistics, the interpretation and the
conserved-region caveat, with the coverage CSV export. The Consensus
sub-tab shows the consensus results by sample, each result's statistics
with their levels, its caption and caution, and the FASTA download. Every
count, status, sentence, band, stretch, bin and label is decided once in
`nanometa_live/viewmodels/validation_coverage.py`,
`validation_coverage_detail.py`, `validation_coverage_statements.py` and
`validation_consensus.py`; the API serialises those views, and the Dash
Genome Coverage and Consensus sub-tabs render from them since Task 8.
Results come only through the shared parser and the PAF only through one
file rule (`paf_path_for`). The parity checklist `docs/parity/validation.md`
holds 144 rows, none open, and its state is `complete`.

With this plan the read-only pages of Phase 3 are complete: the shell, the
Dashboard with the Pathogen Report, Organisms, Reports, Quality Control,
Taxonomy and Validation, each page with a complete parity checklist.

Measured on this machine (section "Budgets"): a detail response for a
5 Mbp reference at about 50x is 77,445 bytes (budget 96 kB); its first
request took 256 to 502 ms through the route at loads of 3.3 to 7.2 and
303 to 473 ms of server time in the browser at loads of 8.0 to 16.6; a memo
hit took 1.82 to 4.27 ms through the route (budget 10 ms, serial script);
one memo entry holds about 354 kB. `GET /validation/coverage` at 129
organisms by 24 samples is 1,944,602 bytes (628 per card), pinned under a
ceiling of 2,140,000 bytes. The Genome Coverage sub-tab at that scale with
a 5 Mbp result's plots shown holds 2,174 elements (budget 3,000), and a
changed report reaches the coverage summary in at most 1.7 s on the
synthetic tree (budget 3 s). A change of the depth threshold parses
nothing. The Validation route is 15.8 kB gzip (budget 20 kB, unchanged).
Nine statements of the Dash sub-tabs that were not what they measured or
did were corrected (V13 to V21; V20 in React only), and one pre-existing
defect of the validation parser's cache fingerprint was fixed (Task 9b).
Not done: any measurement in a live run with these sub-tabs open, at 96
barcodes, on a field laptop, on Linux, or in Firefox or Safari, and the
operator review.

Gates on the code state of this note (section "Gates"): full suite 7917
passed, 218 skipped, 5 xfailed; code-size gate OK; per-poll cost gate OK;
the fixtures check unchanged; the four serial request-time checks pass, the Taxonomy
one after a re-run (one run of five missed its 5 ms budget at load 7.5);
frontend typecheck, lint, build, size and check:api pass, the vitest suite
708 of 709 with one timeout under load that passes in a re-run with two
workers; the browser suite 96 passed; the wheel and sdist checks
18 passed with `NANOMETA_REQUIRE_FRONTEND=1`.

## What was built

- **The checklist** (Task 1, `00659f5`): 18 rows that plan 3e had left out
  for plan 3f became `open`, and 27 rows were added (VAL-114 to VAL-140:
  the batch view, the card cap, the amplicon zoom, the interpretation
  sentences, the no-PAF and MAPQ-filtered messages, the empty states, the
  export and download toasts, the live refresh, the range slider and zoom,
  the corrections V13 to V21 and four colour rows).
- **The coverage section** (Task 2, `363f589` recorded Dash's sub-tab as an
  oracle before any code changed, `b4e8f60`, `436cc90`):
  `viewmodels/validation_coverage.py` (`CoverageCard`, `CoverageSection`,
  `coverage_section`, `gather_coverage_section`, `coverage_csv`),
  `validation_texts.coverage_rows` (one check per (sample, taxid), V13),
  `viewmodels/validation_export.py` (the CSV writer shared with the BLAST
  CSV), and the parser's `_carried_mapq`; the oracle in
  `tests/fixtures/validation_coverage_oracle/` (26 cases).
- **The coverage detail** (Task 3, `5a08ddc` recorded Dash's plots and
  statistics as an oracle of 18 cases, `6717f37`):
  `viewmodels/validation_coverage_detail.py` (`paf_path_for`,
  `normalise_coverage_query`, `gather_coverage_detail`, the memo of derived
  numbers per PAF version); `parse_paf_coverage` logs one warning per file
  version.
- **The consensus view and the routes** (Task 4, `31ee6e2` recorded Dash's
  Consensus sub-tab as an oracle of 13 cases, `6a9db4f`, `721ee70`):
  `viewmodels/validation_consensus.py`, `api/validation_coverage.py`,
  `api/models/validation_coverage.py`, eight routes, 22 fixtures,
  `scripts/perf/validation_coverage_time.py`,
  `scripts/perf/fixtures.write_coverage_reference` (the 5 Mbp and
  200-contig PAFs, ruling at ledger line 14), the shared confined walk
  `reports_loader.open_file_beneath`, and error messages that name the
  exception's type only in every validation route.
- **Frontend** (Tasks 5 to 7, `d2390b9`, `695bff2`, `4868d03`, `6365a1f`,
  `375387d`, `f793dec`): `LineChart` gains filled areas, marked ranges, an
  x-range, reference lines and an unlisted mode, `BarChart` a vertical
  marker, `ChartTable` notes; `frontend/src/validation/` gains
  `CoverageTab`, `CoverageDetail`, `ConsensusTab`, `coverage.ts` and
  `consensus.ts`; the coverage and consensus responses carry the banner
  lines, so each sub-tab reads only its own route; the case file
  `rules.coverage_numbers.json`. A consensus row's key is
  `"{sample}|{taxid}"` (`ConsensusRow.key`: the value of both interfaces'
  selectors since Task 8, and React's URL key `consensus`), where Dash's
  selector value was `"{sample}_{taxid}"`; the oracle test maps the one to
  the other through `_dash_key`.
- **Carried fixes and Dash** (Task 8, `bccb063`, `e113365`, `af76d08`,
  `1c70cbb`, `f4583bc`, `f49e7e0`, `34924a4`, `345260d`, `78a2b52`,
  `6bb7ac9`): the Dash coverage sub-tab renders from the views through
  `app/tabs/validation_coverage_render.py` and `app/components/coverage_plots.py`
  (now a renderer of the detail), the consensus sub-tab through
  `app/tabs/consensus_helpers.py`; `viewmodels/validation_coverage_statements.py`
  holds the statistics and interpretation moved from Dash; nine Dash
  helpers that no callback called were removed with their 46 tests.
- **Scale and catalogue** (Task 9, `c209a57`): the browser fixture
  `dataset_coverage_129x24`, six browser tests at that scale, 40 catalogue
  entries in three groups (441 in all).
- **The parser fingerprint** (Task 9b, `277dae3`, inserted by the ruling at
  ledger line 81).
- **This task.** `0f2ad7d` (the checklist completed, its Dash-source cells
  and introduction corrected) and the documentation commit with this note
  (the provenance comments, CLAUDE.md, the API reference, the developer
  guide, the frontend README and the changelog).

The branch holds 27 commits from `fde6fd4` (19:49) to `277dae3` (02:08)
before this task, and this task's two.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment, Python 3.13.0; Playwright with headless Chromium;
  Node v25.7.0. The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script
  (`os.getloadavg()[0]` or `uptime`). The machine was shared with an
  unrelated job throughout: Tasks 2 to 7 measured at loads of 2.7 to 9.0,
  Task 8 at about 12 to 30, Task 9 at 6.5 to 22, Task 9b at 7 to 19 and
  this task at 6.3 to 18.5. Figures are given with their source; none is a
  guarantee.

The scale tree is `scale_tree` (`tests/validation_trees.py`, plan 3e) built
with `scripts/perf/fixtures.py` `FixtureSpec(n_samples=24,
validation_pairs=3096, validation_batches=2)`, with one 5 Mbp reference at
about 50x (`write_coverage_reference(**LARGE_REFERENCE)`) added for
barcode02's first organism: the browser fixture `dataset_coverage_129x24`
(`tests/e2e/conftest.py`). The 5 Mbp PAF holds 90,909 alignments (5.5 MB);
the multi-contig PAF 200 contigs of 25 kbp at about 50x (5.2 MB). As in
plan 3e, 3,096 checks is every watched organism in every sample, far beyond
a real run. The latency, export and axe tests use the synthetic tree.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| Detail response, 5 Mbp at about 50x | at most 96 kB | 77,220 bytes (Task 4); 77,435 after the stretch bound (Task 7 fix); browser 77,471 (Task 9) and 77,472 (this task); script 77,445 (this task); 200 contigs 83,413, then 78,974 and 78,934 | `tests/test_api_validation_coverage.py::test_the_detail_payload_at_5_mbp`; `tests/e2e/test_v2_validation.py::test_coverage_payload_budgets_in_the_browser` (resource timing, decoded body); `python -m scripts.perf.validation_coverage_time` | 2026-11-30 and 12-01; Task 9 13.76, 8.25, 9.00; this task 7.66 (browser), 7.2 (script) | one per run | Task 4, 7, 9 reports, this task |
| Cold detail, 5 Mbp at about 50x (parse and derive) | measured and recorded | 280 ms, of which parse 174 ms (Task 3, view only); 256 to 269 ms through the route (Task 4); 444, 450 and 473 ms server time in the browser (Task 9), 303 ms (this task); 354 and 343 ms through the route (this task). 200 contigs: 285 ms (Task 3), 270 to 278 (Task 4), 502 and 362 (this task) | Task 3's scratch script; the script above; the browser test `test_a_threshold_change_redraws_without_a_parse` (first detail request) | Task 3 3.49; Task 4 3.26 to 3.35; Task 9 16.63, 8.61, 10.46; this task 8.03 (browser), 7.20 and 7.26 (script) | one per run | Task 3, 4, 9 reports, this task |
| Detail memo hit | under 10 ms, serial | 0.12 ms in the view (Task 3, median of 20); through the route 1.82 to 1.90 ms (Task 4), 4.27 and 2.62 ms (this task); server time in the browser 3.0 to 6.7 ms, one 21.6 ms (Task 9, 15 changes), 2.4 to 5.0 ms (this task, 5 changes) | `python -m scripts.perf.validation_coverage_time --check` (median of 20, threshold changing); Task 3's scratch script; the browser test above | Task 3 3.49; Task 4 3.26 and 7.11; this task 7.20 and 7.23 (02:17 and 02:18), browser 8.03 | 20 per run (script) | Task 3, 4, 9 reports, this task |
| Memo-hit work (in the suite and the browser) | a threshold change parses nothing | one parse for five thresholds; the memo holds one entry for the file | `tests/test_viewmodels_validation_coverage_detail.py::test_the_threshold_changes_only_the_below_ranges`; `tests/e2e/test_v2_validation.py::test_a_threshold_change_redraws_without_a_parse` (`parse_paf_coverage` counted in the server's process) | Task 9 16.63, 8.61, 10.46; this task 8.03 | 5 thresholds per run, 4 runs | Task 3, 9 reports, this task |
| Resident size of one memo entry, 5 Mbp | measured | 353,539 bytes (deep getsizeof), 73,302 pickled (Task 3); 353,485 (Task 4); 353,665 and 73,453 (this task); 16 entries about 5.7 MB (computed) | the script; Task 3's scratch script | Task 3 3.34; this task 7.20 | one per run | Task 3, 4 reports, this task |
| `GET /validation/coverage` at 129 x 24 | measured, pinned as a ceiling with about 10% headroom (plan 3e ruling T4-c's form) | 1,944,602 bytes, 3,096 cards, about 628 per card (Task 4); browser 1,945,130 (Task 9) and 1,945,131 (this task); ceiling 2,140,000; one sample 81,777 bytes | `tests/test_api_validation_coverage.py::test_the_coverage_section_ceiling_at_129_x_24`; `test_coverage_payload_budgets_in_the_browser` | Task 9 13.76, 8.25, 9.00; this task 7.66 | one per run | Task 4, 9 reports, this task |
| The same, timing | measured | first build 153 ms; warm without the kept bytes 29.2 ms, with them 1.7 ms (Task 4); `gather_coverage_section` 11.7 ms warm, `coverage_csv` 21.9 ms for 400 kB, cold view 2.9 s (Task 2) | Task 2 and 4 scratch scripts; `--section` of the serial script | Task 2 3.7; Task 4 3.35 and 3.26 | median of 20 (warm) | Task 2, 4 reports |
| BLAST `/validation` on the coverage sub-tab | not requested | not requested; per `run.status` exactly `/run/status` and `/validation/coverage` once each, three rounds | `test_coverage_payload_budgets_in_the_browser`; `test_requests_per_run_status_on_the_coverage_tab` | Task 6 2.71; Task 9 as above | 3 rounds | Task 6, 9 reports |
| DOM on the Genome Coverage sub-tab at 129 x 24, a 5 Mbp result's plots shown | at most 3,000 | 2,174 in every run (detail 574, cards 1,173, choice options 153, one band) | `tests/e2e/test_v2_validation.py::test_coverage_dom_budget`: `?tab=coverage&coverage=<key>`, plots and statistics drawn, no skeleton, count unchanged for 1 s | Task 9 10.04, 8.58, 8.79; this task 7.63 | 1 per run, 4 runs | Task 9 report, this task |
| Detail region, worst case at Python's bounds | not budgeted separately | 578 elements in jsdom (5,000 points, 50 bands, 500-point unlisted curve, 50 bins, the caveat); 2,075 before the stretch bound; Chromium on the synthetic tree 385 and 386 | `frontend/src/validation/CoverageDetail.test.tsx`, "the detail stays within its element budget at the bounds Python sets"; `test_coverage_plots_draw_for_the_selected_result` | Task 7 5.14 | one per run | Task 7 report |
| Report change to the coverage summary, synthetic tree, run active | within 3 s | max 1.0, 1.6 and 1.7 s, median 1.0 s (Task 9); min 0.8, median 1.0, max 1.0 s after the fingerprint fix, with the folder back-dating removed from the test (Task 9b); min 0.8, median 1.0, max 1.0 s (this task) | `test_a_report_change_reaches_the_coverage_summary_within_3_s`: a minimap2 statistics file written by rename with its mtime 2 s past; a MutationObserver on the summary's reads line | Task 9 6.99, 8.48, 9.47; Task 9b 13.5; this task 7.19 | 5 per run, 5 runs | Task 9, 9b reports, this task |
| Apply to the redrawn threshold line | recorded, no browser budget | median 21.5, 19.1 and 18.5 ms, max 44.1 ms (Task 9); median 16.2 ms, max 22.5 ms (this task) | `test_a_threshold_change_redraws_without_a_parse` (from the Apply click to the threshold line's title) | Task 9 as above; this task 8.03 | 5 per run, 4 runs | Task 9 report, this task |
| axe and external requests, the three sub-tabs at 129 x 24 | no violation, no request outside the origin | none, light and dark | `test_three_sub_tabs_axe_at_scale_in_both_schemes`; the synthetic-tree tests `test_genome_coverage_tab_axe_in_both_schemes`, `test_consensus_tab_axe_in_both_schemes` | Task 9 9.1 to 15.3; this task 7.6 to 8.0 | 4 runs x 2 schemes | Task 6, 7, 9 reports, this task |
| Exports | names as the API sets them | `coverage_validation_all_samples.csv` (777 bytes, a header and one line per card); `barcode01_taxid1773_consensus.fasta` (2,692 bytes); bytes equal to the API's | `test_the_coverage_export_and_the_fasta_download` | Task 9; this task | 1 per run | Task 9 report, this task |
| Validation route chunks | the measured growth plus 5 kB, rounded up to the next 5 kB (the plan) | 11.0 kB (Task 5), 13.3 (Task 6), 15.7 (Task 7), 15.8 kB (Task 7 fix, Tasks 8 and 9, this task); the budget stayed 20 kB, which the rule allows | `npm run size` | not applicable | one build each | reports, this task |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip | 184.8 kB at the start; 185.0 (Task 6), 185.3 kB (Task 7 to this task); CSS 40.3 kB | `npm run size` | not applicable | one build each | reports, this task |
| Dash consensus Store | the rows once; at most the rows plus a bounded amount | 164,996 bytes at 247 rows, rows 161,405 (the view and the folder 3,591 bytes); 326,408 with the rows held twice (a deliberate break) | `tests/test_payload_budgets.py::TestConsensusStoreHoldsOneCopy::test_the_view_adds_a_bounded_amount`; Task 8's scratch script | Task 8 about 12 | every suite run | Task 8 report |
| Dash `validation-data-store` at 129 x 24 | unchanged | 2,844,984 bytes | Task 8's scratch script | Task 8 about 20 | one | Task 8 report |
| Hub tick | nothing added | a real tick calls no coverage or consensus builder | `tests/test_api_validation_coverage.py::test_routes_add_nothing_to_the_tick` | not applicable (call counts) | every suite run | Task 4 report |

View-model and Dash costs, outside the budgets:

| Measure | Figure | How | Date, load | Source |
|---|---|---|---|---|
| Dash before this plan, one control change on the 5 Mbp PAF | parse 174 ms and figures 1,105 ms per change; the PAF was parsed again on every change | Task 3's scratch script | 2026-11-30, 3.34 | Task 3 report |
| Dash's four coverage callbacks per Store change at 129 x 24 | summary 145 ms, cards 215 ms (5,010 ms while every card was built), selector 157 ms, empty state 152 ms; about 0.67 s of server CPU in all | median of 5 | 2026-12-01, about 20 | Task 8 report |
| Consensus Store rebuild | 0.85 ms at 247 rows | Task 8's scratch script | about 12 | Task 8 report |
| The parser's fingerprint at 129 x 24 (12,386 entries in `blast/` and `minimap2/`) | 70.5 and 74.0 ms before the fix, 41.1 to 42.4 ms after (median of 41 calls) | Task 9b's scratch script | 7.0 to 13.8 | Task 9b report |
| Kept response bytes (`memoised_payload`) | at most 16 responses, shared by `/validation` and `/validation/coverage`, about 2 MB each at 129 x 24 | computed | not applicable | Task 4 report |
| `ValidationPage` chunk | 54.36 kB, 13.32 kB gzip; CSS 9.45 kB, 1.82 kB gzip | Vite's build output | not applicable | this task |
| The wheel | `nanometa_live-0.20.0-py3-none-any.whl` 2,937,358 bytes, sdist 3,965,270 (at the end of plan 3e 2,831,407 and 3,830,920) | `python -m build` (no flag) | not applicable | this task |

The per-poll cost gate (CI arguments) passed in this task at 02:17 (load
7.74 before, 7.30 after). Its informational wall times at n=24 (batch
quiet, batch incremental, real-time quiet, real-time incremental) were
58.5, 63.1, 80.4 and 126.3 ms; at the end of plan 3e they were 48.3, 53.4,
66.5 and 108.3 ms at load 8.4 to 7.4. The wall times are not gated, the
`os.stat`, `os.scandir` and `glob.glob` counts are, and they were unchanged
against the base; the plan changed no loader code.

## Open questions for the project owner

These are the plan's; none is answered here.

1. **Two verdicts on one result.** A card's status uses a 5% genome-breadth
   floor (with an amplicon exemption). The coverage interpretation uses 80%
   breadth at 10x for "Good coverage" and 50% or 5x for "Partial". A
   Confirmed result can therefore sit beside "Low coverage - insufficient
   data to confirm this species". Should one rule hold, or should the
   interpretation name its own threshold?
2. **The on-demand PAF.** The plots read the on-demand PAF when the
   pipeline's is absent, but the status's genome breadth never reads it.
   Should the status follow the file the plots show?
3. **The plot zoom.** React draws the amplicon zoom Python decides but no
   free zoom or range slider (ruling 2). Is a free zoom needed on the depth
   plot? Dash keeps its range slider, and with the amplicon zoom it can pan
   to stretches below the threshold that are not marked (known limits).
4. **Gate C preparation.** With Phase 3 complete, which owed items come
   first: the 0.21.0 release, the field-laptop and 96-barcode measurements,
   or the operator review?

## The checklist

`docs/parity/validation.md` holds 144 rows: 72 ported, 61 ported with
correction, 2 added in React (the "Not current" mark, VAL-26; the sub-tabs
as links that each read only their own route, VAL-86) and 5 not ported with
their reasons (a skeleton while loading, VAL-14; AG Grid's column filters,
VAL-52; the per-read table's column sort, VAL-60; the depth plot's range
slider, VAL-117; plotly's zoom, pan and image download, VAL-118). Its state
is `complete`; `tests/test_parity_checklists.py` passes with it (26
passed), which also checks that every test a ported, corrected or added row
cites exists.

No row was open at this task's start: Tasks 6 to 9 had filled the 49 plan
3f rows (Task 7 report: "No `open` row is left"), so step 1 of this task
needed no new test. This task:

- set `state: complete`;
- rewrote the Dash-source cells of 39 rows that named functions plan 3e or
  plan 3f removed (VAL-08, 12, 13, 33 to 35, 37 to 40, 42, 53, 55, 67, 69
  to 71, 77, 83, 84, 87, 92, 94, 96 to 99, 109, 112, 114, 119, 125, 128 to
  130, 134, 138 to 140), so that each names what Dash uses now (the
  renderer and, where the words are decided there, the view function);
  the introduction states that rule;
- corrected the introduction's attribution: V1 to V9 come from plan 3e's
  plan, V10 to V12 from its rulings T2-c, T2-d and T9-c, and V13 to V21
  from plan 3f's plan;
- recorded on VAL-128 that V13 also corrects the `minimap2` summary of
  `/validation` (no field changed; React does not draw it), on VAL-129 the
  MAPQ that a result did not carry ("--", not "0 / 60"; the parser's
  `_carried_mapq`), and on VAL-133 that the coverage CSV writes
  `genome_breadth` as a fraction beside `coverage_breadth` as a percentage
  (ledger lines 22, 24, 28);
- added the Dash evidence
  `tests/test_validation_coverage_dual_rendering.py::test_the_corrections_reach_dash`
  to the rows of the corrections Dash takes (VAL-128 to VAL-134, VAL-136).

The deferred concern of ledger line 75 (Task 8 deleted a test of the result
card's detail line, "Identity range 95.0-99.0%", "Mean align 350 bp",
"1.87 Mbp") was checked: the detail line is compared case by case with
Dash's recorded output by the oracle tests
`tests/test_viewmodels_validation.py::test_the_view_states_what_dash_shows`
(BLAST cards, "Identity range ... | Mean align ... bp") and
`tests/test_viewmodels_validation_coverage.py::test_the_section_states_what_dash_shows`
(coverage cards, "Ref: NC_000962.3 (4.41 Mbp)"). With "Mean align" changed
to "Mean aln" and the Mbp figure to one decimal in `validation_texts.detail_text`,
9 of the 38 oracle cases failed; the change was reverted (`git diff` of the
module empty but for this task's comment). No test was added.

## Corrections

Each is a statement the Dash Genome Coverage or Consensus sub-tab made that
was not what it measured or did. Each is a checklist row marked "ported
with correction", and Dash takes it too, through the views it renders from
since Task 8 (`tests/test_validation_coverage_dual_rendering.py::test_the_corrections_reach_dash`),
except V20.

| | Correction | Row | Test |
|---|---|---|---|
| V13 | The coverage summary counted a "both" check twice, once as its own row and once as the aggregate's separate minimap2 record, so its status counts could exceed its checks (plan 3e ruling T2-b); each (sample, taxid) is one check, its minimap2 record standing for it, a "both" row only when it has none. The same rule corrects `/validation`'s `minimap2` summary, and the cards and the CSV hold one line per check (Dash drew two cards with one pattern-matching id) | VAL-128 | `tests/test_viewmodels_validation_coverage.py::test_a_both_check_is_counted_once` |
| V14 | A "both" result in the coverage sub-tab showed BLAST's "Read Alignment %"; a coverage-class card shows Mapping Confidence and the measured genome breadth. A result whose source carried no MAPQ (usual for nanometanf's aggregate entries) read "0 / 60" and exported 0.0 from the parser's default; it reads "--" and an empty cell | VAL-129 | `::test_a_coverage_card_shows_coverage_metrics` |
| V15 | Coverage cards were sorted by `coverage_breadth`, the per-read query coverage, under a "coverage" heading; they are sorted by status rank, then measured genome breadth, then the query value | VAL-130 | `::test_cards_sort_by_measured_genome_breadth` |
| V16 | The depth histogram's bins stop at the 99th percentile of covered depth and deeper positions were left out without a word; the view states "Positions deeper than {p99}x (the 99th percentile of covered depth) are not shown: {above} of {covered} covered positions." (the measured count, not the plan's example "the deepest 1%", which ties make untrue) | VAL-131 | `tests/test_viewmodels_validation_coverage_detail.py::test_the_histogram_states_what_it_leaves_out` |
| V17 | The Consensus sub-tab had one empty text for every cause (disabled, folder missing, running, never run); it gives the Validation view's diagnosis, and "No consensus sequences available. Enable consensus generation ..." when validation ran without consensus | VAL-132 | `tests/test_viewmodels_validation_consensus.py::test_the_empty_states_follow_the_diagnosis` |
| V18 | The coverage CSV wrote 0 for values not measured, did not scale `coverage_breadth` while the BLAST CSV did, and dropped the screen's names; it is written from the rows, with an empty cell for a value not measured | VAL-133 | `tests/test_viewmodels_validation_coverage.py::test_the_csv_writes_no_zero_for_a_value_not_measured` |
| V19 | The "Masked (N)" badge computed a warning colour above 10% and then ignored it; Python sends the level (caution above 10%) with a sentence, shown in both interfaces | VAL-134 | `tests/test_viewmodels_validation_consensus.py::test_masked_n_above_10_percent_is_a_caution` |
| V20 (React only) | Dash's plots do not refresh when the PAF grows during a run (the store is not their Input); React refetches an open detail on `results.changed` | VAL-135 | `frontend/src/validation/CoverageDetail.test.tsx` > "results.changed refetches the open coverage detail" |
| V21 | The FASTA download opened the path the statistics implied without confining it to the results folder; it is served only through the sandboxed opener, a regular file inside `validation/consensus/` reached without a link | VAL-136 | `tests/test_api_validation_coverage.py::test_a_fasta_outside_the_consensus_folder_is_refused`, `tests/test_viewmodels_validation_consensus.py::test_a_fasta_that_is_a_link_or_outside_the_folder_is_refused` |

Beside these, the React colour corrections of ruling 3 are rows of their
own (VAL-137 to VAL-140): the stretches below the threshold and the
cautionary interpretations amber, good coverage neutral, the masked-N
caution amber with a word; Dash keeps red and green.

## Defects found in the Dash sub-tabs

Items 1 to 9 are V13 to V21 above, in Dash as it stood at `fde6fd4` (V20
remains in Dash). Found besides:

10. **The PAF was parsed again on every control change** (174 ms of about
    1.3 s per change at 5 Mbp, the rest the figures; Task 3), and
    `parse_paf_coverage` logged a warning per malformed line on every
    parse. The derived numbers are kept per PAF version, and the warning is
    logged once per file version.
11. **Every coverage card was built**, although 30 were shown until "Show
    all": about 5 s per Store change at 129 x 24 (Task 8). Only the shown
    cards are built.
12. **Every point below the threshold was marked**: 135 to 566 runs near
    the mean on a 5 Mbp reference at about 50x, up to about 2,500 for a
    depth alternating around the threshold (Task 7 review). Python joins
    and caps the stretches and says so; Dash's depth plot draws the same
    bounded stretches since Task 8.
13. **The validation parser's cache missed added and removed files**
    (pre-existing; Task 9 found it in the browser, Task 9b fixed it). The
    fingerprint was the newest mtime over the validation folders, so a pair
    file published with an older mtime than one present, and a removal of
    any file but the newest, were not read until something newer changed;
    `on_demand_validation/` was not in the fingerprint at all. Reproduced
    in Chromium (the coverage latency test without its back-dating of the
    folders timed out waiting for the API) and in
    `tests/test_blast_validation_parser.py::TestFingerprintSeesAddedAndRemovedFiles`.

## Defects introduced or found during the plan, and fixed

- **A MAPQ the result did not carry read "0 / 60"** (Task 2 review): the
  parser's 0.0 default erased the difference; `_carried_mapq` returns None
  for a coverage-class result without one (`436cc90`).
- **Two chart guard tests never shown failing, and a colour test that did
  not read the stylesheet** (Task 5 review; `695bff2`).
- **The coverage sub-tab fetched `/validation`** (about 2.2 MB at 129 x 24
  per event) for two banner lines, and the browser's number check
  disagreed with `normalise_coverage_query` without a case file (Task 6
  review). The coverage response carries the banner lines, the BLAST route
  is not requested on that sub-tab, and the rule has a Python definition
  and `rules.coverage_numbers.json` (`6365a1f`).
- **Unbounded stretches and table rows** (Task 7 review): 2,075 elements in
  the worst case at jsdom, about 10,000 for an alternating profile;
  bounded at 578 (`f793dec`). Two follow-ups (ruling at ledger line 62):
  an in-window dip lost to off-window runs under the amplicon zoom, and a
  sentence that did not say a joined stretch may hold deeper positions
  (`f49e7e0`).
- **The FASTA download was offered for a link** (ruling at ledger line 58):
  `fasta_available` now uses `lstat` and `S_ISREG`, as the opener serves
  (`f4583bc`).
- **Carried from Task 4** (ruling at ledger line 38): the per-read route
  sent the exception's text (`e113365`); an integral float filter was
  refused (`af76d08`); the FASTA route opened the file before building its
  headers (`1c70cbb`); the consensus memo's cap, hit path and epoch drop
  were untested (`bccb063`). A CSV column the Store lacked moved to the
  end (`34924a4`).
- **Dead Dash helpers kept alive by their own tests** and test-only
  re-exports (Task 8 review): nine helpers and 46 tests of removed code
  deleted, a weakened consensus self-heal test restored (`78a2b52`,
  `6bb7ac9`).
- **Process defect** (Task 8): the Dash implementation was written before
  its test file; red was shown afterwards against a worktree of the
  pre-change code (67 of 72 failing) and by deliberate breaks. Accepted as
  evidence and recorded (ledger line 68).

## Corrections to statements made during the work

- **The plan named `FixtureSpec`** for the 5 Mbp and 200-contig PAFs;
  `FixtureSpec` writes no PAF of that shape. A generator was added
  (`write_coverage_reference`; ruling at ledger line 14).
- **The V16 sentence** differs from the plan's example, which ties make
  untrue (see "Corrections").
- **Task 9's payload test** is named `test_coverage_payload_budgets_in_the_browser`;
  the brief's name belonged to an existing plan 3e test.
- **Task 8's report** listed Dash helpers it had kept; its fix round
  removed them.
- **CLAUDE.md still cited a removed test** (`test_the_coverage_and_consensus_callbacks_are_unchanged`)
  and removed helpers (`watchlist_species_by_taxid`, `_load_real_coverage`);
  this task corrected them, and the provenance comments in `viewmodels/`
  and `frontend/src/validation/cards.ts` that named removed functions.

## Rules established

Each is in CLAUDE.md ("API and state hub") with its tests; in brief:

- Genome Coverage and Consensus are decided in `viewmodels/` and both
  interfaces render them; Dash calls no parser.
- One PAF file rule (`paf_path_for`) and one parse per PAF version; the
  threshold is applied per request to the kept points.
- The coverage detail is bounded in Python (points, stretches, listed
  rows, 96 kB).
- The two numbers are normalised, never refused, and checked in the
  browser before Apply by the same rule.
- The FASTA is served only through the confined walk shared with the
  Reports page.
- The consensus memo is keyed and bounded as the Validation view's.
- The routes follow the data-page rules; every validation route's error
  message names the exception's type only.
- Dash's consensus Store holds its rows once; its gate is unchanged.
- The validation parser's cache is fingerprinted by a digest of the
  folders' entries (CLAUDE.md, "Validation System").

## Rulings on the spec

From the plan ("Rulings on the spec"):

1. **The PAF is parsed in the request thread, and only the derived numbers
   are memoised**: at most about 5,000 depth points, the cumulative curve,
   50 histogram bins and the statistics, keyed on the PAF's version and the
   MAPQ filter; the depth threshold is not in the key.
2. **The plots are SVG**: a filled depth line with the stretches below the
   threshold marked and a labelled threshold line, a cumulative line, and a
   histogram with a labelled mean line. Dash's range slider and zoom are
   not ported; the amplicon zoom Python decides is.
3. **Colours follow React's rules**: the stretches below the threshold and
   the cautionary interpretations amber, good coverage neutral, never red,
   each stated in words; Dash keeps its colours.
4. **The coverage export and the FASTA download are GET routes**; the
   FASTA is opened with the Reports page's confinement through a shared
   helper.

## Decisions

The controller's rulings of the ledger, in its order, as written (8 ledger
lines; `grep -nE "^Ruling" progress.md`).

- Ruling: the 5 Mbp/50x and 200-contig PAFs may be produced by a new generator function in scripts/perf/fixtures.py (or an extension of FixtureSpec) added in Task 4, used by Task 4's tests, the serial script and Task 9's e2e fixture — the plan names FixtureSpec but no task adds the PAF writer — cost if wrong: a later task re-homes a small generator.  [ledger line 14]
- Ruling: Task 3 minors 2-4 (memo tests for the 16 cap, concurrent first readers, hit-not-waiting; paf_path_for refuses a sample/batch containing a separator or ./..; int(min_mapq)/int(depth) inside the try so gather_coverage_detail never raises) are carried into Task 4's dispatch — Task 4 owns the route boundary that calls gather_coverage_detail and these are a few lines each — cost if wrong: Task 4's diff is slightly wider.  [ledger line 35]
- Ruling: Task 4 minors carried into Task 8 (the next Python task): (1) consensus memo tests for the 16 cap, hit-not-waiting, older epochs dropped; (2) validation_reads.py:300 sends exc.strerror — change to type-only to meet the "type only in every validation route" constraint; (3) _int_value refuses an integral float (Dash dcc.Input may send 30.0) — accept is_integer() floats, tested; (4) FASTA route builds headers before fasta_for opens the file — Task 8 is where Dash first calls gather_coverage_detail and these are small — cost if wrong: Task 8 diff slightly wider.  [ledger line 38]
- Ruling: Task 7 minor 2 (fasta_available follows links; use lstat + S_ISREG so the offer matches what open_file_beneath serves; extend test with a symlinked FASTA) carried into Task 8 with the Task 4 minors — Python, small — cost if wrong: a failed download with no sentence until Task 8.  [ledger line 58]
- Ruling: Task 7 fix-round minors carried into Task 8 (Python): clip runs to x_range before counting/joining/capping (an in-window dip lost to off-window flanks at low thresholds); sentence states a joined stretch may include positions at or above the threshold, and avoid "of the N that result" when nothing was joined — cost if wrong: rare misleading amplicon plot until Task 8.  [ledger line 62]
- Ruling: Task 8 Minor 2 (consensus self-heal test weakened: patch never reached, assertion trivial) enters the fix round — the constraint names tests/test_validation_store_selfheal.py as a fence to be extended for the consensus Store, not weakened — cost if wrong: one small extra test change.  [ledger line 66]
- Ruling: Task 8 added an Output to update_consensus_empty_state and State("backend-status") to load_consensus_data, against "keep ids, Outputs, Inputs and gates" — needed for V17 (the empty text was static in the layout; no existing Output writes it); additive, no Input or gate changed — record in Task 10 note — cost if wrong: one more callback output to maintain.  [ledger line 67]
- Ruling: insert Task 9b before Task 10 — fix the pre-existing validation fingerprint defect (BlastValidationParser._validation_dir_fingerprint is a max mtime over entries; a pair file added with an older mtime — mtime-preserving copy/move, or out-of-order task completion under symlink publishing — is not read by either interface until another file changes; reproduced in the browser by Task 9). It is outside the plan's file list but makes this plan's pages silently incomplete, and the fix is small (fold in the method directories' own mtimes and an entry-name/count term), TDD with an older-mtime file test — cost if wrong: one small extra commit, reviewed.  [ledger line 81]

## Deferred findings

The ledger's deferred items and notes for this task (26 lines;
`grep -nE "minor \(deferred|minor \(Task 10|note for Task 10" progress.md`),
as written, with what became of each below the list.

- Task 2: minor (deferred): coverage CSV mixes coverage_breadth % with genome_breadth fraction — state in checklist (Task 8/10).  [ledger line 22]
- Task 2: minor (deferred to Task 10 docs): V13 also corrects /validation's minimap2 summary values (no schema change) — record in checklist and CLAUDE.md.  [ledger line 24]
- Task 2: minor (deferred): web-framework import test greps own source only (test_server_composition fences transitively).  [ledger line 25]
- Task 2: minor (deferred): coverage CSV puts avg_mapq last when no exported Store holds it (Dash's order: after coverage_depth_mean); header-name tests only.  [ledger line 27]
- Task 2: note for Task 10 docs: a minimap2/both result without avg_mapq (usual for nanometanf aggregate entries) now reads "--" (was 0 / 60) once Task 8 lands; parser _carried_mapq.  [ledger line 28]
- Task 3: minor (deferred): _below compares y rounded to 3 decimals (Dash unrounded); only smoothing windows > ~2,000 positions (refs > ~10 Mbp).  [ledger line 32]
- Task 3: minor (deferred): a PAF vanishing between _check_readable and parse reads `filtered` for that one request (not kept).  [ledger line 33]
- Task 4: minor (deferred): shared 16-entry payload memo now split between /validation and /validation/coverage; eviction rate at 129 x 24 not measured.  [ledger line 41]
- Task 5: minor (deferred): table/reference values formatted by formatCount may round a decimal (0.4 -> "y = 0"); add optional text on LineReference if needed by Task 7.  [ledger line 44]
- Task 5: minor (deferred): a marked band outside the x-domain is listed in the table but not drawn.  [ledger line 45]
- Task 5: minor (deferred): reversed/equal xRange not guarded; tick labels show first/last in-range points, not the range edges; redundant guard in marked-range block; BarChart marker label kept when value outside xDomain.  [ledger line 46]
- Task 5: minor (deferred): named-colour regex list partial; overlaps the earlier token check.  [ledger line 48]
- Task 6: minor (deferred, note for final review): readGone -> resultGone rename edited ReadDetail.tsx/test not named by the brief.  [ledger line 52]
- Task 6: minor (deferred): add "-0", "+000000060", "-000000001" to the coverage number case texts.  [ledger line 54]
- Task 7: minor (deferred, note for final review): ValidationPage.test.tsx sub-tab test rewritten (Consensus no longer disabled) — unnamed but justified edit.  [ledger line 59]
- Task 7: minor (deferred): ConsensusTab maps a non-ok state without diagnosis to 'none' in the browser (likely unreachable).  [ledger line 60]
- Task 8: minor (deferred, Task 10 known limit or sentence): with amplicon zoom, Dash leaves low stretches outside the zoom unmarked with no sentence (range slider can pan there).  [ledger line 69]
- Task 8: minor (Task 10 note): four coverage callbacks ~0.67 s CPU per Store change at 129 x 24, not tab-gated (would need a new Input); section memo keyed on the Store stamp would reduce it.  [ledger line 70]
- Task 8: minor (Task 10 note): Dash MAPQ 61-99 now clamped to 60; non-integral float takes the default.  [ledger line 71]
- Task 8: note for Task 10: checklist Dash-source cells (VAL-33..35, 37..40, 42, 69..71, 87, 97..99, 114, 128..130), CLAUDE.md, the 2026-11-28 inventory and viewmodels provenance comments name removed helpers  [ledger line 73]
- Task 8: minor (deferred, final review): deleted result-card detail-line test ("Identity range 95.0-99.0%", "Mean align 350 bp", "1.87 Mbp") may have no equivalent view-level assertion.  [ledger line 75]
- Task 8: minor (deferred): "dash: <name>" provenance comments in viewmodels point at removed functions (Task 10).  [ledger line 76]
- Task 9: minor (deferred): DOM/axe tests do not pin the 30-card cap at 129 x 24; threshold test prints timings without asserting (10 ms budget lives in the serial script); whole-catalogue vitest timeout raised to 90 s (catalogue 441 entries, 11.2 s in parallel at load 13).  [ledger line 80]
- Task 9b: minor (deferred): fingerprint folder list duplicated rather than derived from the read paths (legacy blast_validation/blast layouts: results/minimap2 read but not fingerprinted; pre-existing).  [ledger line 84]
- Task 9b: minor (deferred): test_an_addition_is_read_through_the_freshness_epoch does not restore loader_utils._last_freshness_fingerprint.  [ledger line 85]
- Task 9b: note for Task 10: CLAUDE.md "Validation System" sentence on the parser fingerprint (count/sum digest over blast, minimap2, on_demand, aggregate; reused within an epoch); known limit: the freshness epoch (max mtime, count per folder) misses a same-poll swap with equal count and an in-place replacement by an older-mtime copy (cp -p / rsync -t); fix = mtime_ns sum term, separate task.  [ledger line 86]

Settled by this task: lines 22, 24 and 28 (the checklist rows VAL-128,
VAL-129 and VAL-133, and CLAUDE.md), 73 and 76 (the Dash-source cells, the
introduction, the provenance comments and CLAUDE.md; the 2026-11-28
inventory is research and was left as written), 75 (checked; covered
by the oracle tests, section "The checklist") and 86 (CLAUDE.md,
"Validation System"). Settled within the plan: line 27 (C9, `34924a4`).
Recorded as known limits: lines 32, 33, 41, 69, 70, 71 and 84, and line
86's epoch blind spot. Still open as minor test, chart-component or
wording matters, none of which changes what an operator sees on the data
of these pages today: lines 25, 44, 45, 46, 48, 52, 54, 59, 60, 80 and 85
(line 85 was settled by the final fix wave).

The final review's frontend seat raised two minors, F-5 and F-8, that the
controller deferred; their text, sent by the controller after the fix wave,
is recorded here, and both remain open.

- **F-5: browser-formatted numbers beside the API's labels.** The SVG title
  and hidden-table text of the histogram's mean marker and of the charts'
  reference lines are composed in the browser as
  `${label}: ${formatCount(value)}` (`frontend/src/charts/BarChart.tsx`,
  about lines 96 and 107), which gives for example "Mean (covered): 47.3x:
  47.312"; the "y = N" and "x = N" table notes of
  `frontend/src/charts/LineChart.tsx` (about lines 67 and 68) are formatted
  the same way. A later fix: an optional text on the marker and the
  reference, sent by the API, or the label alone.
- **F-8: three small rendering points.** (a) A view that is not ok and
  carries no diagnosis is mapped in the browser to the 'none' style with
  `coverage_title ?? ''` (`frontend/src/validation/CoverageTab.tsx`, about
  lines 56 to 58; `ConsensusTab.tsx` likewise); this is probably
  unreachable, and an error notice with `message` would be preferable.
  (b) The legend swatch of the stretches below the threshold (caution
  background and border) does not match the band's fill (caution border at
  25%). (c) A histogram mean above the 99th percentile keeps its label
  while no line is drawn.

## Known limits

- **Four Dash coverage callbacks each rebuild the view and the section**
  from the Store: about 0.67 s of server CPU per Store change at 129 x 24,
  not tab-gated (ledger line 70).
- **With the amplicon zoom, Dash's range slider can pan outside the zoom**,
  where the stretches below the threshold are not marked and no sentence
  says so (ledger line 69). React has no free zoom (ruling 2, question 3).
- **Dash's MAPQ input of 61 to 99 is now 60**, and a non-integral value the
  default (ledger line 71), by the shared rule.
- **Two verdicts on one result** and **the on-demand PAF** (questions 1
  and 2).
- **The loader's freshness epoch** misses, within one poll, a removal and
  an addition with an older mtime that keep the count, and an in-place
  replacement by an older-mtime copy; the parser reuses its fingerprint
  within an epoch, so every epoch-keyed memo shares this (Task 9b report;
  a separate change). The parser's fingerprint folder list repeats the
  read paths (ledger line 84).
- **`/validation/coverage` at 129 x 24 is about 1.9 MB** and React
  refetches it on every `run.status`; the 16 kept payloads are shared with
  `/validation`, and their eviction at that scale was not measured (ledger
  line 41).
- **A partially written PAF** is parsed and kept under its version (no
  stability window, as in Dash); a PAF that vanishes between the check and
  the parse reads `filtered` for that one request (ledger line 33); the
  threshold test compares depths rounded to 3 decimals, which matters only
  above about 10 Mbp (ledger line 32). A PAF with no usable alignment reads
  its own sentence since the final fix wave (S-M1); when the filter removed
  every alignment to a reference within the size limit and only alignments
  to a longer reference passed it, that sentence is read, not the MAPQ one.
- **The coverage CSV carries two breadth units**: `coverage_breadth` as a
  percentage, `genome_breadth` as a fraction.
- **A consensus folder that is a link** is still parsed for the rows; only
  the FASTA is confined (V21's scope).
- **The card and the plots after an on-demand re-check** (S-M3 of the final
  review): the re-check's result supersedes the pipeline's, so the card
  states its status, while the plots read the pipeline's PAF, which
  `paf_path_for` prefers to the on-demand one. An extension of owner
  question 2.
- **Dash's FASTA download takes the folder from the browser** (S-M5):
  `consensus_helpers.consensus_download` reads the results folder from the
  tab's consensus Store (`consensus_helpers.py`, the `results_dir` the Store
  carries), so a crafted callback POST can read a regular file reached
  without a link at `<any folder>/validation/consensus/<name>`. That is
  narrower than the path Dash opened before V21 and the same trust as the
  Reports route's, but that route's folder is signed and this one is not.
  Resolving the folder from server state would need the callback to read
  the session's configuration; it was left for Phase 4's config service.
- **Four Dash coverage callbacks** cost about 0.67 s per Store change at
  129 x 24 (S-M6; the first bullet of this section).
- **An open coverage detail refetches on every `config.changed`** (F-7),
  which the Phase 1 two-tab configuration overwrite fires on every tick.
- **A query revisited from the cache shows its previous answer unmarked**
  while it refetches (F-2): the coverage plots of a result chosen again
  are those last received, with no "Updating" mark, as on every page.
- **The run-so-far sentence is React's** (F-4, VAL-144): Dash's Consensus
  sub-tab, below the view controls of its page, does not say that the
  consensus is of the run so far.
- **A sample change drops the result keys** (F-3, VAL-145), so going back
  in the browser to the previous sample shows its default result, not the
  one chosen before.
- **Under heavy load** the frontend suite times out in a few files that
  pass with two workers, and the Taxonomy 300 ms browser budget is missed
  at loads of 8 to 14 (section "Gates").
- **Nothing was measured in a live run** with these sub-tabs open, at 96
  barcodes, on a field laptop, on Linux, or in Firefox or Safari.

## What the gate conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note).

1. Operator review: nothing gained. The catalogue holds 441 entries and was
   captured once in Task 9 (884 PNG images and one PDF); no package was
   prepared or sent.
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and figures at 24 and 96 barcodes in a browser:
   the Genome Coverage sub-tab's DOM and payloads were measured in a
   browser at 24 samples (129 organisms each); the report-to-summary
   latency on the synthetic tree only; nothing at 96.
4. Estimates in person-weeks: not re-based. For the record of effort: 10
   tasks (with Task 9b), each reviewed, with 5 fix rounds, committed
   between 20:47 on 2026-11-30 (`00659f5`) and 02:08 on 2026-12-01
   (`277dae3`), plus this task.

## Owed before Gate C

- The 0.21.0 release with the read-only pages, and the air-gapped rig check
  owed since Phase 2.
- The targets on a field laptop and figures at 96 barcodes in a browser;
  Linux; Python 3.11 and 3.12 (everything here ran on macOS with Python
  3.13.0); Firefox and Safari.
- A real-time run with the Validation page open; every latency figure here
  is from a browser test.
- The operator review of the catalogue.
- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`);
  this branch and its predecessors have not been pushed.
- The whole-branch review of this plan, which follows this note.

The read-only pages of Phase 3 are complete: the Dashboard (with the
Pathogen Report), Organisms, Reports, Quality Control, Taxonomy and
Validation each have a counterpart at `/v2` whose words and numbers come
from the same Python views as the Dash tab's, and each of their six parity
checklists is complete. The Configuration, Watchlist & Preparation and
Deployment tabs change state and are not part of Phase 3, and the
read-only pages do not yet change anything either: acknowledge, dismiss,
export a report, watch, validate on demand and start or stop a run are
Phase 4. Gate C rests on the items above, of which the order is the
project owner's question 4.

## Gates

Run in this task, 2026-12-01 02:13 to 02:34, this machine, serially
except where stated. The first full suite ran on the tree of `277dae3` with
the checklist's `state: complete` (no product code differs from
`277dae3`; this task changed comments only). The other gates ran during
the documentation changes, which touched no code but comments in four
`viewmodels/` modules and `frontend/src/validation/cards.ts`; the frontend
gates and the browser suite ran after the comment changes. The full suite
ran again at 02:31, after every change to a file it reads; the
documentation fences ran at 02:33, after every documentation change but
CLAUDE.md's test-count line and this section's last row (CLAUDE.md, the
note and the changelog are read by no test). The machine was shared with
an unrelated job: the 1-minute load average was 6.3 to 18.5.

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t10full` | 7917 passed, 218 skipped, 5 xfailed in 139.94 s (02:13; load 6.33 at the start, 18.48 at the end); `/tmp/nanometa_test_datasets` was intact |
| `scripts/check_code_size.py` | OK, no new violation (171 baselined) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference (the unreadable-report fixture logs its expected warning) |
| `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` | 29 passed |
| Per-poll cost gate, CI arguments | OK at 02:17 (load 7.74 to 7.30); section "Budgets" |
| `python -m scripts.perf.validation_coverage_time --check`, serially | memo hit 4.27 ms median of 20 (budget 10 ms), first request 354 ms, load 7.20 (02:17); again 2.62 ms, 343 ms, load 7.23 (02:18), exit 0 |
| `python -m scripts.perf.validation_request_time --check`, serially | memo hit 2.15 ms (budget 10 ms), first build 2,455 ms, load 6.71; again 2.15 ms, 2,622 ms, load 7.53, exit 0 |
| `python -m scripts.perf.taxonomy_request_time --check`, serially | five runs, median of 20 each (budget 5 ms): 4.06 ms (load 7.19); 5.13 ms, exit 1 (load 7.25, 02:18:50); 4.79, 3.75 and 3.65 ms, exit 0 (load 6.74 to 6.76, 02:19). At the end of plan 3e 2.81 to 2.87 ms at load 3.9; the plan changed no taxonomy code, and the budget was not changed |
| `python -m scripts.perf.qc_request_time --check`, serially | 3.26 ms (budget 5 ms), load 7.19; again 4.64 ms, load 7.23, exit 0 |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning (02:19, load 6.7) |
| `npm --prefix frontend run test` | 85 files, 708 of 709 passed in 131.15 s (02:19; load 7.0 at the start, 11.6 at the end); one timeout at 5 s, `CoverageTab.test.tsx` > "the MAPQ filter and the depth threshold refuse values outside their ranges and say why"; that file again with `--maxWorkers=2`: 13 of 13 passed in 9.29 s (load 11.7). The timed-out test takes 1 to 4 s at a load of about 3.5; the final fix wave gave it a 20 s timeout (F-1) |
| `npm --prefix frontend run build`, `size`, `check:api` | built; initial JavaScript 185.3 kB gzip (budget 250), CSS 40.3 kB (budget 60); Quality Control route 10.7 kB (budget 20); Validation route 15.8 kB (budget 20); Taxonomy route 408.5 kB (budget 425); `src/api/schema.d.ts matches docs/api/openapi-v1.json` (02:22, load 10.9) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-t10e -s`, serially | 96 passed in 437.63 s (02:22 to 02:29; load 10.88 at the start, 7.19 at the end); the Taxonomy test `test_a_control_change_redraws_within_300_ms_at_96` passed at a median of 293.7 ms (271.1 to 347.4, load 7.1 to 8.0), the budget it missed in Tasks 8 and 9 at loads of 8.6 and 14. Caveat: the deliberate two-second change of `viewmodels/validation_texts.py` (below the table) overlapped this run, so the run is evidence for the tree with that module restored only where its tests did not read the module in those two seconds; the final fix wave ran the suite again (section "The final fix wave") |
| `python -m build -o /tmp/nm-pytest-t10wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`; wheel 2,937,358 bytes, sdist 3,965,270); 18 passed (02:30, load 4.5 to 4.2) |
| After the documentation changes | full suite again (`--basetemp=/tmp/nm-pytest-t10full2`): 7917 passed, 218 skipped, 5 xfailed in 63.96 s (02:31; load 3.43 at the start, 14.22 at the end); the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 101 passed (02:33, after every documentation change) |

`tests/test_decision_records.py` was not needed: `docs/decisions/` is
unchanged. The basetemps and the wheel directory were deleted.

During this task's checklist check (section "The checklist") the product
module `viewmodels/validation_texts.py` was changed deliberately for about
two seconds while the browser suite ran in the background; every browser
test passed, and the module equals `277dae3` but for its docstring.


## The final fix wave

The whole-branch review (two seats, server and frontend) found one
Important item and a list of minors; the controller chose which to fix and
which to document (`final-findings.md` in the plan's working folder). Each
fix was written as a test that failed first; where the behaviour already
held, the test was shown failing against a deliberate break, and is marked
so.

Commits: `28a6073` (S-I1), `3bbcefc` (S-M1), `b0ed441` (S-M2), `2ad3726`
(S-M4), `edbf69f` (the Task 9b test leak), `de05d2a` (F-4 and F-6, server;
schema, types and fixtures regenerated), `1aebad1` (F-1, F-3, F-4 and F-6,
frontend), and this note's.

- **S-I1, the CSVs wrote 0 for values not measured** (Important; both
  interfaces, both exports). `validation_export.csv_values` took only the
  species, reads, identity, share and read alignment from the row; the mean
  depth (never set on the `minimap2_stats` path, the parser's default 0.0),
  the mean alignment length, the reference length and the concentration
  flag came from the Store and read 0.0, 0 and False on every row of the
  coverage oracle. They now come from the row: an empty cell when not
  measured, and the concentration flag empty when the genome breadth it is
  judged from was not measured.
  `tests/test_viewmodels_validation_coverage.py::test_no_column_of_the_coverage_csv_writes_a_value_not_measured`
  (new); `::test_the_csv_writes_no_zero_for_a_value_not_measured` and
  `tests/test_viewmodels_validation.py::test_the_csv_is_dashs_export`
  (edited, as the findings name: their "every other column is Dash's"
  assertions now exclude these columns). VAL-133.
- **S-M1, "Alignments exist, but none has MAPQ >= 0"** for a PAF with no
  usable alignment (empty, every line malformed, every reference above
  `MAX_GENOME_SIZE`). `paf_coverage_parser.read_paf_coverage` returns the
  coverage with the counts of alignments kept and removed by the filter
  (`parse_paf_coverage` returns its coverage); the detail keeps Dash's
  sentence when the filter removed every alignment and otherwise states
  `NO_USABLE_ALIGNMENT_MESSAGE`. The cause is read only when nothing was
  kept, by a second read of the file that allocates no depth array, and is
  memoised with the result.
  `tests/test_viewmodels_validation_coverage_detail.py::test_a_paf_with_no_usable_alignment_says_so_at_every_filter`
  (new); `::test_all_alignments_below_the_filter_is_the_filtered_state`
  (edited: its malformed-file case asserted Dash's MAPQ sentence, the
  defect). VAL-142.
- **S-M2, the consensus "not generated" sentence** asked the operator to
  enable `generate_consensus` when it was already on.
  `validation_consensus._not_generated_message` words three causes from the
  configuration (off: Dash's sentence; on with BLAST alone: no read mapping
  builds a consensus; on otherwise: none written yet), and the memo key
  carries the sentence.
  `tests/test_viewmodels_validation_consensus.py::test_the_not_generated_sentence_names_its_cause`.
  VAL-143.
- **S-M4, the depth series' step.** `n // 5000` sent up to 9,999 points
  for 5,001 to 9,999 positions (106,822 bytes at 9,999, above the 96 kB
  budget) and slightly more than 5,000 for any length that is not a
  multiple of 5,000. The step is `ceil(n / 5000)` in both interfaces
  (55,427 bytes and 5,000 points at 9,999 positions). The detail oracle
  names its two resampled cases (`RESAMPLED_CASES`: "wgs", 5,002 points in
  Dash, and "amplicon", 5,008) and checks them against Dash's step plus
  one, the smoothed depth at every position both drew, and the stretches
  below the threshold within one step; the oracle was not re-recorded. The
  API fixtures of three details were regenerated.
  `::test_the_depth_series_holds_at_most_5000_points` (seven lengths),
  `tests/test_api_validation_coverage.py::test_the_detail_at_9999_positions_sends_at_most_5000_points`;
  `::test_the_detail_states_what_dash_draws` (edited, the named exception;
  shown failing with the old step: 5,002 points). VAL-141.
- **The Task 9b test leak.**
  `tests/test_blast_validation_parser.py::TestFingerprintSeesAddedAndRemovedFiles::test_an_addition_is_read_through_the_freshness_epoch`
  monkeypatches `loader_utils._freshness_epoch` and
  `_last_freshness_fingerprint`. Shown by a probe that runs the test in one
  process: the fingerprint was `''` before and `9b229dc0...` after; now
  `''` both (ledger line 85).
- **F-1, the slowest CoverageTab test** has a 20 s timeout: 1 to 4 s at a
  load of about 3.5. Shown with `--testTimeout=1000`: it timed out at
  1,016 ms before, and passed (4,129 ms) with the per-test option.
- **F-3, a new sample read "The result chosen is not in this view."** The
  sample selector keeps the rest of the URL, so the previous sample's
  `coverage`, `consensus` and `read` keys stayed. The Validation page drops
  them when the sample changes (on screen at once, in the URL by a
  replacing navigation), so the new sample's default applies. The per-read
  key `read` is included, as the same defect.
  `frontend/src/validation/CoverageTab.test.tsx` > "a new sample drops the
  previous sample's chosen results, so its own default applies". VAL-145.
- **F-4, the consensus under the single-batch view.** The consensus routes
  take `view` and `batch`; under the single-batch view of a run with
  per-batch outputs the view carries `horizon_note` (`RUN_SO_FAR_NOTE`),
  added after the memo, with the cumulative rows. React sends the view
  alone and shows the sentence verbatim; Dash does not (known limits).
  `tests/test_viewmodels_validation_consensus.py::test_the_batch_view_says_the_consensus_is_the_run_so_far`,
  `tests/test_api_validation_coverage.py::test_the_consensus_in_the_batch_view_says_it_is_the_run_so_far`,
  `ConsensusTab.test.tsx` > "under the single-batch view the consensus
  states the API's run-so-far sentence" (sentinel text);
  `tests/test_api_validation_coverage.py::test_the_query_parameters_are_documented_as_text`
  (edited: the two consensus routes now document `view` and `batch`).
  VAL-144.
- **F-6, "Genome Covered" was a React word citing a view model.** A
  coverage card carries `genome_breadth_label`; Dash and React render it,
  and `WORDS.genomeCovered` is gone.
  `tests/test_viewmodels_validation_coverage.py::test_a_coverage_card_names_its_genome_breadth`,
  `tests/test_validation_coverage_dual_rendering.py::test_dash_names_the_genome_breadth_with_the_cards_label`
  (shown failing with the word restored), `CoverageTab.test.tsx` > "a
  coverage card shows Mapping Confidence and the genome breadth" (edited:
  a sentinel label in place of `WORDS.genomeCovered`).
- **Documented**: S-M3, S-M5, S-M6, F-2 and F-7 (known limits); F-5 and F-8
  (deferred findings, with the controller's text). **D-1**: the consensus row key (section "What was
  built"). **D-2**: plan 3e's note states the removal of
  `watchlist_species_by_taxid` as history. **D-3** and **D-4**: the browser
  and frontend rows of the gates table. While adding D-1 the section "What
  was built" was found to say 31 rows, VAL-114 to VAL-144, for Task 1; Task
  1 added 27, VAL-114 to VAL-140 (`git show 00659f5`), and the sentence is
  corrected.

Gates of the fix wave, 2026-12-01, this machine; the 1-minute load average
is given with each, from 3.1 to 12.6 (an unrelated job shared the machine).

| Gate | Result |
|---|---|
| Full suite (`--basetemp=/tmp/nm-pytest-fw`), after every code and checklist change | 7932 passed, 218 skipped, 5 xfailed in 63.84 s (03:04:46 to 03:05:51; load 3.17 at the start, 12.55 at the end) |
| `scripts/check_code_size.py` | OK, no new violation (171 baselined) |
| Per-poll cost gate, CI arguments | OK (03:06, load 10.9 to 9.6) |
| `scripts/dump_api_fixtures.py --check`; `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` and the parity, words, frontend-contract, decision-record and compatibility-matrix fences | exit 0; 130 passed (03:06, load 7.8) |
| `python -m scripts.perf.validation_coverage_time --check`, serially, three runs | memo hit 1.96, 1.91 and 1.84 ms (median of 20, budget 10 ms); first request 257 ms (5 Mbp) and 271 ms (200 contigs), 77,445 and 78,934 bytes; exit 0 (load 7.1 to 7.3) |
| `npm --prefix frontend run typecheck`, `lint` | exit 0 (03:06, load 6.9) |
| `npm --prefix frontend run test` | 85 files, 711 of 711 passed (03:07:00 to 03:07:44; load 6.7 to 10.2) |
| `npm --prefix frontend run build`, `size`, `check:api` | exit 0; initial JavaScript 185.2 kB gzip (250), CSS 40.3 kB (60); Quality Control 10.7 kB (20); Validation 15.9 kB (20); Taxonomy 408.5 kB (425); `schema.d.ts matches docs/api/openapi-v1.json` (load 9.5) |
| `NANOMETA_E2E=1 pytest tests/e2e`, serially | 96 passed in 370.83 s (03:07:56 to 03:14:09; load 8.81 at the start, 3.97 at the end); no file a test reads was changed during the run (only this note) |

The scoped re-review of the wave found one residual: the BLAST CSV still
wrote `avg_mapq` 0.0 for a sequence-matching result, which measures no
mapping quality (the parser keeps its 0.0 default for that method; only
the coverage export took the row's value). It was fixed after the merge
on 2026-12-01: `validation_export.csv_values` takes the row's `avg_mapq`
for both exports (None for sequence matching and for a result that
carried none), `coverage_csv_values` is removed, and `avg_mapq` joins
`CSV_FROM_ROW` in `tests/test_viewmodels_validation.py`
(`::test_the_blast_csv_writes_no_mapq_for_a_method_that_does_not_measure_it`,
seen failing with `{'0.0'}` before the change). A second residual stays a
known transient: a PAF that disappears between the lookup and the parse
reads the "no usable alignment" sentence for that one request.

## Checks of this note

The commit hashes were checked against `git log --oneline fde6fd4^..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which resolves them); the rulings and
deferred findings were copied from the ledger by a script that matches the
two `grep` patterns above (8 and 26 lines; the ledger ended at its line 87
when they were copied). The numbers were copied from the task reports named
beside them, except those labelled "this task", which come from the runs
in "Gates". Where two sources differ, both are given: payload sizes differ
by a few bytes between the test client, the script and the browser because
the responses name the temporary results folder.
