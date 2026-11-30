# The Taxonomy page (Phase 3d): checklist and measurements, 2026-11-30

Verification of the work planned in
`docs/superpowers/plans/2026-11-30-react-migration-phase3d-taxonomy.md`
(Task 9), on the local branch `feat/react-migration-phase3d`, created from
`feat/react-migration-phase1` at `7ceaa01` (the plan commit). The branch has
not been pushed, so no CI run exists for it. The plan was executed task by
task, each task with its own review; the execution ledger and the task
reports and reviews are kept with the plan workspace
(`.superpowers/sdd/2026-11-30-react-migration-phase3d-taxonomy/`, outside the
repository's tracked files). "Ledger line N" below refers to `progress.md`
there; "Task N report" to `task-N-report.md`. The work ran from 06:59 to
about 11:50 on 2026-11-30.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner, and the whole-branch review of this
plan follows this note.

## Outcome

The read-only React interface at `/v2` now has a Taxonomy page at
`/v2/taxonomy` with the read-only parts of the Dash Taxonomy tab: the Flow
View (Sankey) and Ring View (Sunburst), the Color by, Minimum DNA Sequences
(with Apply), Organisms Per Level and Chart Height controls, the Advanced
Settings (domains, presets, individual levels), the chart's title, caption
and legend, the marking of watched organisms, the empty and error states,
and the help section. The figures are built in Python, as before, and
served as plotly figure JSON without their title and annotations; the
caption, legend and notes are fields of the view. React draws the figure
with a plotly.js 3.5.0 partial bundle (core, Sankey, Sunburst) loaded only
by the Taxonomy route. Every figure, count and sentence is decided once in
`nanometa_live/viewmodels/taxonomy.py`; the API serialises the view and the
Dash tab renders from it since Task 7. The parity checklist
`docs/parity/taxonomy.md` (56 rows) is complete, with no open row.

Measured on the generated 96-barcode tree of 3,100 species with all 129
watched species present (`dataset_96x3100`, ruling P4) and on the small
tree, on this machine: `GET /taxonomy` at the default settings 102,736 bytes
(bound 128,000 by ruling T5-a; the plan's 64,000 was not met, see
"Budgets"), 117,553 bytes at `max_taxa=50` (bound 256,000), 2,576 DOM
elements at the defaults with the help closed (bound 3,000), a control
change redrawn in a median of 169.3, 172.8 and 171.5 ms over three runs of
ten changes (bound 300 ms), a report change in the caption within at most
1.0 s on the small tree (bound 3 s), and a memo hit in 2.89 to 3.04 ms
(median of 20, serial script, four runs; bound 5 ms). The uncapped charts ("All") are served and
drawn: Sankey 596,651 bytes, Sunburst 467,436 bytes, 3,607 nodes each; the
uncapped Sunburst holds the browser's main thread for about 1.1 s while it
draws. The Taxonomy route's chunks are 408.3 kB gzip JavaScript (budget
425 kB), of which the plotly chunk is 399.4 kB; the initial bundle is
183.6 kB and 40.3 kB gzip (183.0 kB before plotly.js was added). Six
statements of the Dash tab that were not what it measured or showed were
corrected (C1 to C6, C6 in React only); C5 was a real defect. Not done: the
Export button and dialog (Phase 4), a browser-side figure build (ruling 1,
question 1), any measurement in a live run with this page open, on a field
laptop, on Linux, or in Firefox or Safari, and the operator review.

Gates on the code state of this note (section "Gates"): full suite 7504
passed, 190 skipped, 5 xfailed; code-size and per-poll cost gates OK; the
fixtures check unchanged; `taxonomy_request_time --check` 2.91 and 3.04 ms
and `qc_request_time --check` 2.48 and 2.50 ms; frontend typecheck, lint,
611 tests, build, size and check:api pass; the browser suite 68 passed; the
wheel and sdist checks 18 passed with `NANOMETA_REQUIRE_FRONTEND=1`.

## What was built

- **Settings.** `viewmodels/taxonomy.py` (Task 3, `435490b`, `61a48c0`):
  `CHART_LEVEL_ORDER`, `TAXONOMY_PRESETS` (Dash's seven presets),
  `TaxonomySettings`, `normalise_taxonomy_settings` (every unknown,
  malformed or out-of-range value takes its default; a text longer than 9
  digits is malformed) and `min_reads_default` (the configured floor, raised
  to `max(configured, 5 x samples)` for All Samples from 12 samples, with
  the hint). The Dash callbacks `scale_min_reads_default` and
  `update_levels_from_preset` call them.
- **The view.** `viewmodels/taxonomy.py` (Task 4, `b85c544` recorded Dash's
  figures as an oracle before any builder change, `0f15b97`, `118f96d`):
  `watched_taxa` (moved from `classification_tab._watched_taxa`, with the C5
  gate), `TaxonomyView`, `gather_taxonomy` (never raises) and the view memo
  `_view_memo`. `app/tabs/classification_helpers.py`: `build_sankey` and
  `build_sunburst` return a `ChartBuild` (figure without title and
  annotations, caption, legend as data, node count); `create_sankey_data`
  and `create_sunburst_data` remain as Dash's decorated figure (ruling
  T4-a). `app/tabs/taxonomy_render.py`: `decorate_figure` puts the title,
  caption, legend annotation and Sankey label colour back for Dash, and
  `legend_html`. `core/taxonomy/database_profile.mapping_collection_signature`,
  shared with the verdict memo. `tests/taxonomy_trees.py` (ruling P4-amend):
  the small, GTDB-shaped, unreadable-report and unclassified trees.
- **Routes.** `api/taxonomy.py` and `api/models/taxonomy.py` (Task 5,
  `00c60ab`, `50d457d`): `GET /taxonomy` and `GET /samples/{sample}/taxonomy`,
  twelve fixtures, `scripts/perf/taxonomy_request_time.py`, and the
  3,100-species, 96-barcode `scale_tree` in `tests/taxonomy_trees.py`.
- **Frontend.** `frontend/src/charts/plotly.ts`, `plotlyGlobal.ts`,
  `plotly.d.ts`, `PlotlyFigure.tsx` and `sankeyLabels.ts`, plotly.js 3.5.0
  pinned, `maplibre-gl` overridden to 6.20.0, and per-route budgets in
  `scripts/check-bundle-size.mjs` (Task 2, `d8867f9`, `c375b12`).
  `frontend/src/taxonomy/` (Task 6, `9b196bd`, `507ad29`): the page,
  lazily loaded at `/v2/taxonomy`, with `words.ts` under the words fence.
  Catalogue entries (346, from 314) and the browser tests at 96 barcodes
  (Task 8, `749cf7d`).
- **Dash.** The Taxonomy tab renders from the view through
  `taxonomy_render.render_taxonomy` (Task 7, `8d47bc3`): the callback no
  longer loads a report, reads `inspect.txt` or matches the watchlist
  itself.
- **This task.** `e29123c` (the checklist complete; one assertion added to
  the TAX-17 test) and the documentation commit with this note.

The branch holds 15 commits from `7ceaa01` (06:59) to `749cf7d` (11:29)
before this task, and this task's two.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment, Python 3.13.0; Playwright with headless Chromium,
  1366x768; Node v25.7.0. The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script
  (`os.getloadavg()[0]` or `uptime`). The machine was shared with other
  work: Task 8 saw loads of 18 to 25 during parts of its session and 3.3 to
  6.4 during its browser runs. Figures are given with their source; none is
  a guarantee.

The scale tree is `scale_tree` (`tests/taxonomy_trees.py`), wrapped as the
browser fixture `dataset_96x3100` (`tests/e2e/conftest.py`): 96 barcodes,
each a report of the same 3,100 species in D > P > C > O > F > G > S
lineages (4 domains, 26 phyla, 51 classes, 139 orders, 372 families, 1,112
genera), heavy-tailed read counts, and 129 species named "Watched organism
NNN" at database taxids from 4,000,000, all present and all on the
watchlist. That is the worst case for the watched exemption: every watched
species keeps its whole lineage past the cap and the floor. The plan's
table named `dataset_96x129`, which is flat and all-watched, so the cap and
floor never act on it (ruling P4). The latency test uses a small tree with
a run active.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `GET /taxonomy`, default settings, 96 samples, 129 watched present | at most 128 kB (ruling T5-a; the plan's 64 kB was not met) | 102,736 bytes, 558 Sankey nodes (script); 102,694 (test client); 102,720 (browser) | `scripts/perf/taxonomy_request_time.py`; `tests/test_api_taxonomy.py::test_the_default_payload_is_within_128_kb_at_96`; `tests/e2e/test_v2_taxonomy.py::test_payload_budgets_in_the_browser` (resource timing, decoded body) | script: 2026-11-30, 3.16 and 3.44 (Task 5), 15.56 and 11.59 (this task); browser: 3.34 and 6.20 (Task 8), 5.42 (this task) | one request per run; 4 script and 3 browser runs, the same bytes in each | Task 5 and 8 reports, this task |
| The same tree without a watchlist | at most 64 kB | 12,384 bytes, 57 nodes | `tests/test_api_taxonomy.py::test_the_default_payload_without_a_watchlist_is_within_64_kb_at_96` | 2026-11-30, not recorded (byte count) | every suite run | Task 5 report |
| `GET /taxonomy?max_taxa=50` | at most 256 kB | 117,553 bytes, 653 nodes (script); 117,511 (test client); 117,537 (browser) | `tests/test_api_taxonomy.py::test_payload_budgets_at_96`; the browser test above | as above | as above | Task 5 and 8 reports |
| `GET /taxonomy?max_taxa=0` ("All") | measured, not budgeted | Sankey 596,651 bytes, Sunburst 467,436 bytes, 3,607 nodes each (script); browser 596,635 and 467,420 | `tests/test_api_taxonomy.py::test_uncapped_figure_at_3100_taxa_is_served`; the script; the browser test above | as above | as above | Task 5 and 8 reports |
| First request at a new setting, loaders warm | measured | `max_taxa=50` 75 ms; uncapped Sankey 249 ms, Sunburst 265 ms (Task 5); 72 and 74, 275 and 248, 260 and 261 ms (this task) | the script | Task 5: 3.16 to 3.44; this task: 15.56 and 11.59 | one per run | Task 5 report, this task |
| Cold build at the default settings (loaders cold, after the hub's first tick) | measured | 910 and 907 ms (Task 5); 868 and 862 ms (this task) | the script | Task 5: 3.16 and 3.44; this task: 15.56 and 11.59 | 2 runs each | Task 5 report, this task |
| Memo hit on `GET /taxonomy`, defaults | under 5 ms | 2.89 and 2.95 ms (Task 5); 2.91 and 3.04 ms (this task) | `python -m scripts.perf.taxonomy_request_time --check`: TestClient, median of 20, serial | Task 5: 3.16, 3.44; this task: 2026-11-30 11:41 and 11:42, 15.56 and 11.59 | 20 per run | Task 5 report, this task |
| Memo-hit work (in the suite) | no view build, no report read | `_build_view` and `build_sunburst` 0 calls, `pandas.read_csv` 0, `builtins.open` 0 | `tests/test_api_taxonomy.py::test_a_memo_hit_does_bounded_work` | not applicable (call counts) | every suite run | Task 5 report |
| DOM elements on `/v2/taxonomy` at 96 samples, defaults, help closed | at most 3,000 | 2,576 (2,249 inside the figure's SVG; 558 Sankey nodes) in every run | `tests/e2e/test_v2_taxonomy.py::test_taxonomy_dom_budget_at_96`: `document.querySelectorAll('*').length` once unchanged over 1 s, no skeleton | 2026-11-30, 3.90 and 5.18 (Task 8); 5.15 (this task) | 1 per run, 3 runs | Task 8 report, this task |
| Control change to redrawn chart at 96 samples | within 300 ms (ruling 1) | medians 169.3 ms (163.7 to 182.2) and 172.8 ms (164.3 to 182.5) (Task 8); 171.5 ms (167.7 to 186.6) (this task); an earlier Task 8 run 155.1 ms (140.8 to 166.2) | `test_a_control_change_redraws_within_300_ms_at_96`: from a capture-phase `change` event to the first `plotly_afterplot` whose data differ, ten new (cap, colour) pairs, one request each | Task 8: 3.30 to 3.59, 5.39 to 5.44, 6.12 to 6.19; this task: 5.16 to 5.26 | 10 per run, 4 runs | Task 8 report, this task |
| Report change to the caption's read count, small tree, run active | within 3 s | min 0.8, median 1.0, max 1.0 s in each run | `test_a_report_change_reaches_the_caption_within_3_s`: a MutationObserver on the caption | 4.07 and 4.93 (Task 8); 5.33 (this task) | 5 per run, 3 runs | Task 8 report, this task |
| Requests per settings change, small tree | one per new setting, none on a revisit | 1, 1, 1 new; 0, 0 revisited | `test_requests_per_settings_change` | Task 8 runs | 2 runs | Task 8 report |
| Uncapped charts in the browser at 96 samples | measured, not budgeted | Sankey: drawn 592, 628 and 609 ms after load, longest main-thread stall 419, 457 and 432 ms; Sunburst: 1,256, 1,308 and 1,279 ms, stall 1,098, 1,140 and 1,116 ms; the help opened 57 to 87 ms after a click once drawn | `test_uncapped_chart_draws_at_96[sankey,sunburst]`: a 50 ms interval probe for stalls; the server's answer was already memoised | Task 8: 3.32 to 6.39; this task: 5.06 and 5.46 | 1 per run, 3 runs | Task 8 report, this task |
| Sankey labels at 96 samples | placed by Dash's rule | 558 of 558; both anchors occur | `test_sankey_labels_are_placed_as_in_dash` | Task 8 runs | 2 runs | Task 8 report |
| Taxonomy route chunks | at most 425 kB gzip JavaScript (ruling P1) | 399.4 kB (plotly chunk alone, Task 2); 408.5 (Task 6), 408.6 (Task 7), 408.3 (Task 8 and this task) | `npm run size`: the route's chunk and every chunk it can load outside the first load, from the build's chunk list | not applicable (sizes) | one build each | reports, this task |
| QC route chunks | at most 20 kB gzip JavaScript | 9.4 kB (Task 2), 9.5 kB (Tasks 6 to 8 and this task, sharing an icon chunk with Taxonomy) | `npm run size` (enforced since Task 2) | not applicable | one build each | reports, this task |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip; no plotly.js | 183.0 kB before plotly.js and after (Task 2); 183.7 (Task 6), 183.6 (Task 8 and this task); CSS 40.3 kB | `npm run size`, which also fails when plotly.js is reachable from the first load | not applicable | one build each | reports, this task |
| Hub tick | nothing added | a real tick with a watched organism calls none of the taxonomy builders or loaders | `tests/test_api_taxonomy.py::test_routes_add_nothing_to_the_tick`; `tests/test_state_hub.py` | not applicable (call counts) | every suite run | Task 5 report |

View-model costs, outside the budgets:

| Measure | Figure | How | Date, load | Source |
|---|---|---|---|---|
| View build, small tree (24 taxa), defaults, warm loaders, memo bypassed | Sankey 14.3 ms (13.3 to 42.8), Sunburst 14.9 ms (14.5 to 15.6); memo hit 0.13 ms | median of 20, epoch 0 | 2026-11-30, 5.4 | Task 4 report |
| plotly chunk | 1,194.9 kB minified; 399.4 kB gzip by the size script (zlib default), 404.25 kB in Vite's report; the lazy `plotly-*.css` (maplibre's stylesheet) 10.25 kB gzip | build output | not applicable | Task 2 report |
| Taxonomy page chunk | 22.95 kB, 7.49 kB gzip (Task 6); 26.03 kB, 8.76 kB gzip (this task, after Task 8's changes); CSS 0.82 kB gzip; `PlotlyFigure` 1.48 kB gzip | Vite's build output | not applicable | Task 6 report, this task |
| The wheel | `nanometa_live-0.20.0-py3-none-any.whl` 2,769,333 bytes (sdist 3,732,948); its `web/dist` 24 files, 3,099,554 bytes uncompressed, 956,314 compressed, of which the plotly chunk 1,194,922 bytes (399,398 compressed) and its stylesheet 71,339 (10,152) | `python -m build` (no flag), sizes read from the zip | not applicable | this task |

The 128 kB default budget (ruling T5-a). The default settings draw 558
Sankey nodes on the scale tree with every watched species present, against
57 nodes without a watchlist. The difference is the watched exemption: each
watched taxon and its ancestors are kept past the cap of 10 per level and
the minimum-reads floor, so 129 watched species spread over 3,100 keep 129
lineages. That is a safety rule the plan keeps, not a property of the
response; about half the figure is node `customdata` (17-digit floats, the
percentage stated twice), and rounding those floats to 3 decimals in a
scratch test gave about 82 kB, still above 64 kB, at the cost of changing
the builders and the Dash oracle (Task 5 report, concern 1). On localhost
the extra 40 kB per request was judged acceptable.

The per-poll cost gate (CI arguments) passed in this task at 11:41 (load
18.8 before, 16.5 after; the full suite had just run). Its gated counts
were equal to the committed base or lower in every cell but one: `os.stat`
in the quiet scenario is one call higher per poll at every N (batch 55 to
56, 175 to 176, 607 to 608; real-time 120 to 121, 565 to 566, 2,167 to
2,168), a constant within the gate's tolerance, not one per sample, and present
at the plan's base as well (the same run in a temporary worktree at
`7ceaa01` gave the same counts); in the
incremental scenario `os.stat` is lower (real-time 7,962 to 6,932 at 24).
Its informational wall times at n=24 (batch quiet, batch incremental,
real-time quiet, real-time incremental) were 46.2, 53.3, 65.6 and
105.5 ms; at the end of plan 3c they were 46.0, 53.2, 65.5 and 106.3 ms.
The wall times are not gated.

## Open questions for the project owner

Each is stated with what it measures; none is answered here. The first
four are the plan's; the fifth comes from ruling T8-a.

1. **A server round trip per control change.** With the figures built in
   Python (ruling 1), every change of view, levels, domains, minimum,
   cap, colour or height is a request; at 96 samples the redraw took a
   median of 169 to 173 ms (budget 300 ms), against the spec's 100 ms for
   local interaction without a server round trip. Revisiting a setting is
   served from the browser's query cache without a request. Is that
   acceptable? The alternative is to ship each sample's taxon tree (taxid,
   parent, rank, name, reads, watched) once and build the figures in the
   browser, which needs the selection rule and the Sankey layout in
   TypeScript, with a case file per rule.
2. **The green lineage hue.** `LINEAGE_PALETTE` holds a green (`#008300`)
   among its seven categorical hues, while React keeps green for an earned
   ALL CLEAR. Keep the validated palette, or replace the hue in both
   interfaces, which needs re-validation for colour-vision deficiency?
3. **"All" taxa.** Both interfaces offer an uncapped chart (3,607 nodes on
   the scale tree: 596,651 bytes for the Sankey, 467,436 for the Sunburst,
   about 250 ms to build with warm loaders, and a main-thread stall of
   about 0.45 s for the Sankey and 1.1 s for the Sunburst in the browser).
   Keep it on the page with these costs, or cap the largest choice?
4. **Default minimum reads at scale.** The aggregate floor
   `max(configured, 5 x samples)` from 12 samples up (P1-T04 of 2026-04-28)
   is carried over. The watched exemption keeps watched organisms visible
   under it. Should the rule stay as is?
5. **A watched subspecies under the default levels** (ruling T8-a, TAX-17).
   Under the default levels (P to S, no S1) a watched subspecies is not
   marked on the chart, in Dash and React alike; its species node carries
   its reads unmarked, and no watched legend item is shown. It is marked
   only under Subspecies Focus. The verdict banner and the alert panel still
   name it, and since the whole-branch review the view's notes state it
   ("1 watched subspecies is counted within its species; choose Subspecies
   Focus to mark it."; section "Fixes from the whole-branch review"), and
   since the residual fixes every other watched organism the levels do not
   draw as well (section "Residuals fixed after the merge"). Should
   a displayed ancestor be marked as containing a watched taxon? Pinned as
   it is:
   `tests/test_viewmodels_taxonomy_view.py::test_a_watched_subspecies_reaches_the_chart`.

Carried from plan 3c and not answered: question 6 there, the lost Dash
render. Ruling 6 of this plan kept the render-memo pattern, so the Dash
Taxonomy tab's `update_classification_plot` is now among the callbacks it
affects (section "Defects found in the Dash tab", item 8).

## The checklist

`docs/parity/taxonomy.md` holds 56 rows: 46 ported, 7 ported with
correction, 2 left out for Phase 4 (the Export button and dialog, TAX-47,
and the help tip that names it, TAX-56) and 1 not ported with its reason
(the hidden div and MutationObserver that placed the Sankey labels, TAX-40,
replaced by `placeSankeyLabels`). Its state is `complete`. No row was open
at this task's start: Task 8 had settled the last two (TAX-17, TAX-24).

One row's evidence did not state what the row says. TAX-17 says that under
levels that stop at species the species node carrying a watched
subspecies' reads is not marked (ruling T8-a); its test asserted only that
the reads are in the species node (Task 8 deferred minor, ledger line 109).
Two assertions were added (no node filled with `WATCHED_COLOR`, no watched
legend item under the default levels). The behaviour held, so the test was
shown failing against a deliberate change of the product code, reverted
afterwards (`git diff` of the product file empty):

| Row | Test | Deliberate change and result |
|---|---|---|
| TAX-17 | `tests/test_viewmodels_taxonomy_view.py::test_a_watched_subspecies_reaches_the_chart` | `watched_taxa` also labelling each watched row's parent: `AssertionError: assert '#B42318' not in [...]`; reverted, 118 passed with the parity fence |

## Corrections

Each is a statement the Dash Taxonomy tab made that was not what it
measured or drew. Each is a checklist row marked "ported with correction",
and Dash takes C1 to C5 too, through the view it renders from since Task 7
(`tests/test_taxonomy_dual_rendering.py::test_the_corrections_reach_dash`,
`::test_c5_a_raw_taxid_labels_no_row_on_a_non_ncbi_database`). C6 is React
only.

| | Correction | Row | Test |
|---|---|---|---|
| C1 | Every cause of an empty chart (no results folder, a sample without output, a report not yet readable, every read unclassified) read one message, "No Classification Data Yet ... Check that a sample is selected and the pipeline is running"; each is its own view state with its own words (`no_results`, `no_output`, `not_measured`, and `ok` with no figure and a sentence) | TAX-43, TAX-48 | `tests/test_viewmodels_taxonomy_view.py::test_each_empty_cause_is_its_own_state`, `::test_filters_that_leave_nothing_are_stated`, `::test_not_measured_is_worded_by_its_cause` |
| C2 | A report that could not be read was not mentioned, so the chart's read count left it out silently; the notes carry the verdict's `unreadable_reports_clause` | TAX-49 | `tests/test_viewmodels_taxonomy_view.py::test_an_unreadable_report_is_stated` |
| C3 | A loader or builder exception was drawn as the chart's only label ("Error: ...") and logged at ERROR on every render; it is the `error` state, logged once per message | TAX-50 | `tests/test_viewmodels_taxonomy_view.py::test_a_builder_failure_is_the_error_state_logged_once`; `tests/test_api_taxonomy.py::test_the_same_failure_is_logged_once` |
| C4 | A failure to match watched organisms returned an empty watched set without a word, so a watched organism could fall under the cap or the floor unannounced; the notes say that the marking is unavailable and why | TAX-51 | `tests/test_viewmodels_taxonomy_view.py::test_a_watched_lookup_failure_is_stated`, `::test_a_view_built_after_a_watched_lookup_failure_is_not_kept` |
| C5 | A row's watched label was looked up by its raw report taxid as an NCBI taxid; on a database whose taxids are not NCBI's that labelled a row with another entry's name and threat level. Gated on `taxids_are_ncbi` | TAX-52 | `tests/test_viewmodels_taxonomy_view.py::test_a_row_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`; `tests/test_taxonomy_dual_rendering.py::test_c5_a_raw_taxid_labels_no_row_on_a_non_ncbi_database` |
| C6 | Dash's controls can show something other than what was drawn (an empty level or domain box draws the defaults; an auto-scaled minimum is drawn while the box may lag); React shows the applied settings the response states | TAX-53 | `frontend/src/taxonomy/TaxonomyPage.test.tsx` > "shows the applied settings, not the URL's", > "a second checkbox click while the first is requested keeps both", > "an answer that applies another list than the one requested shows the applied list", > "going back to an earlier answer shows the list that answer applied" |

C5's outcome. The plan made C5 conditional on a test (Task 4). Before any
change, `_watched_taxa` was probed on a database with no NCBI profile
(mapping collection None) with two entries, *F. tularensis* 263 (critical)
and *B. subtilis* 1423 (low), and a report row "Bacillus subtilis" at report
taxid 263. It returned `{263: 'Francisella tularensis (critical)'}`: a
*B. subtilis* row labelled as a critical select agent. The lookup was
reached through `by_ncbi.get(row["ncbi_taxid"])` as well as
`by_ncbi.get(row["taxid"])`, because `filter_detected_species` sets
`ncbi_taxid` to the raw taxid when the row is unmapped. `watched_taxa` now
tries the database node, then the NCBI taxid only when it was mapped or the
profile says taxids are NCBI's, then the entry's normalised name, its
`names_alt` and the GTDB genus-suffix forms, and the raw report taxid only
when `taxids_are_ncbi`. With the old lookup put back the test fails
(`assert {263: 'Franci...s (critical)'} == {263: 'Bacill...btilis (low)'}`),
and through Dash as well (Task 7). The name step keeps a name-matched row's
entry and threat level once the raw lookup is gated (Task 4 report).

## Defects found in the Dash tab

Items 1 to 5 are C1 to C5 above, each in Dash as it stood at `7ceaa01`.
Found besides:

6. **An empty minimum-reads box drew a flat 10** while the box itself
   auto-scaled to `max(configured, 5 x samples)` for All Samples from 12
   samples. It now takes `min_reads_default`, as the API does (ruling
   T7-b; `tests/test_taxonomy_dual_rendering.py::test_dash_draws_the_views_figure`).
7. **A watched subspecies is not marked under the default levels** (TAX-17,
   ruling T8-a). Carried over unchanged, since the spec forbids new
   features during the port; question 5.
8. **The lost Dash render (open, not fixed; ruling 6).**
   `update_classification_plot` calls `interval_tick_is_redundant` and then
   `mark_rendered` before the result reaches the browser, the mechanism of
   plan 3c's defect 18 and question 6: when dash-renderer discards a
   duplicate executing callback, the next interval-only tick with the same
   fingerprint answers 204 and the tab keeps its previous chart until the
   results or a setting change, or the render memo's 120 s pass. The tab's
   skip of a redundant tick is pinned
   (`tests/test_taxonomy_dual_rendering.py::test_the_tab_skips_a_redundant_interval_tick`);
   no test reproduces a lost render on this tab.
9. **A failure before the view is a 500 (open).** After `mark_rendered`,
   `update_classification_plot` calls `main_tab._has_output` and
   `validate_config_and_get_main_dir` outside a `try`; a raise there is an
   HTTP 500 for the callback and a tab stale for up to 120 s. The Organisms
   tab wraps the same call (Task 7 deferred minor, ledger line 99).

The Sankey trace's label colour (`textfont.color` `#1F2937`) is a Dash
decision kept for Dash; the API figure leaves it to the layout font, which
React sets from the theme (ruling T2-a), so the labels are readable in the
dark theme. It was not a Dash defect, since Dash has no dark theme.

## Defects introduced or found during the plan, and fixed

- **npm audit** (Task 2): plotly.js 3.5.0 depends on `maplibre-gl ^4.7.1`,
  and every release up to 6.4.0 carries the critical advisory
  GHSA-jrc7-96c5-q579, so `npm audit --omit=dev` (the dependency-health
  workflow) failed with 2 critical findings. `overrides` moves `maplibre-gl`
  to 6.20.0; no maplibre JavaScript is in any chunk, only its stylesheet
  (ruling T2-b, `c375b12`; `frontend/README.md`, "Dependency overrides").
- **`global is not defined`** (Task 2): plotly's dependency `has-hover`
  reads `global.matchMedia`; the chunk failed at import in the browser
  until `plotlyGlobal.ts` set `globalThis.global` before plotly loads (found
  by the browser test).
- **The view memo ignored the taxid mappings** (Task 4 review): a mapping
  load or rescan in a quiet tree left the watched marks stale. The key now
  holds `mapping_collection_signature`, shared with the verdict memo
  (`118f96d`;
  `tests/test_viewmodels_taxonomy_view.py::test_a_mapping_change_in_one_epoch_rebuilds`).
  Its limit (identity and count, not values) is the verdict memo's.
- **The not-measured wording** (Task 4 review): "No report could be read
  for this sample yet." was shown for All Samples and when the only report
  was malformed; it is worded by its cause (`118f96d`;
  `::test_not_measured_is_worded_by_its_cause`).
- **An over-long digit string** (Task 3 review): a 5,000-digit `min_reads`
  raised `ValueError` past Python's int conversion limit, an HTTP 500; a
  text longer than 9 characters is malformed (`61a48c0`;
  `tests/test_viewmodels_taxonomy.py::test_an_over_long_number_is_malformed_not_an_error`).
- **A dropped checkbox click** (Task 6 review): a second checkbox click
  while the first request was pending was computed from the displayed
  (applied) list and dropped the first; the boxes keep the requested list
  until the next answer (`507ad29`; "a second checkbox click while the
  first is requested keeps both"). The same review found that "shows the
  applied settings, not the URL's" did not discriminate (the applied values
  were each select's first option); it now does.
- **An infinite configured floor** (Task 5 review): `default_reads_per_level:
  .inf` raised `OverflowError` and both routes answered 500. It is caught,
  and the configuration, the normaliser and the hint run inside the route's
  `try` (`8d47bc3`;
  `tests/test_viewmodels_taxonomy.py::test_min_reads_default_survives_an_unrepresentable_configured_floor`,
  `tests/test_api_taxonomy.py::test_an_unrepresentable_configured_floor_is_never_a_500`,
  `::test_a_configuration_failure_is_the_error_state`).
- **Two banner landmarks in the catalogue** (Task 8): the page's heading
  wrapper `<header>` inside `<main>` counted as a second banner in jsdom
  once the page entered the catalogue; it is a `<div>` (ruling T8-b).

## Fixes from the whole-branch review

The whole-branch review (a server seat and a frontend seat, range
`7ceaa01..fbedfc7`) returned "with fixes": two Important findings (S1, F1)
and minors, of which the controller's ruling put S2, S3, S4, F2, F3, F4,
F6, F7 and F8 in the same fix wave, with a note for ruling T8-a; F5, F9 and
the remaining ledger minors stay deferred. Each item below was shown
failing before the change (RED) and passing after it (GREEN), except where
stated; the commits are `f86ac03` (server), `9a74845` (frontend) and
`cb6ac05` (catalogue figure and browser tests).

| Item | Change | Test |
|---|---|---|
| S1 (Important) | A view built while the watched organisms could not be identified (C4: state `ok`, nothing protected) was memoised and outlived its cause within the epoch, so a grafted watched organism below the floor stayed off the chart under the "could not be identified" note. `_build_view` now returns whether the view may be kept, and such a view is not | `tests/test_viewmodels_taxonomy_view.py::test_a_view_built_after_a_watched_lookup_failure_is_not_kept` (RED: `the view of a failed watched lookup outlived its cause`, `assert 0 == 1`) |
| S2 | A `not_measured` view was memoised, so a report made readable without moving the epoch (permissions: the ctime moves, the mtime does not) kept its "No report could be read" message while the verdict recovered. Not kept now | `::test_a_not_measured_view_is_not_kept` (RED: `assert 0 == 1`, no rebuild) |
| S3 | Dash headed every `not_measured` view "No Classification Data Yet", also when reports are unreadable, which waiting does not mend. Such a view is headed "Classification Report Could Not Be Read" | `::test_the_dash_heading_of_not_measured_follows_its_cause` (RED: `'Yet' is contained here`) |
| S4 | The memo kept views of earlier epochs of the same folder, which can never be asked for again (about 2.2 MB per uncapped view, about 70 MB at 32). A new epoch's insert drops them; another folder's views stay | `::test_a_new_epoch_drops_the_older_views_of_the_same_folder` (RED: the epoch-5 entries remained) |
| T8-a note | The view adds a note, decided in Python, when watched subspecies are in the report and the selected levels do not draw their rank: "1 watched subspecies is counted within its species; choose Subspecies Focus to mark it." (plural: "N watched subspecies are counted within their species; choose Subspecies Focus to mark them."). Only S1 is counted (S2 and S3 are drawn under no preset). Dash shows it in the notes line as it shows C4's; React shows `view.notes`; the figure is unchanged, and the oracle and the API fixtures are unchanged | `::test_a_watched_subspecies_not_drawn_is_stated`, `::test_the_subspecies_note_counts_its_subspecies` (RED: no note; no `watched_subspecies_note`); `tests/test_taxonomy_dual_rendering.py::test_dash_states_a_watched_subspecies_the_levels_do_not_draw` (written after the change) |
| F1 (Important) | The pending checkbox list was used whenever the answer it was made on was shown, also when that answer was shown again without a request (history Back to a cached answer gives back the same settings array), so the boxes contradicted the chart. It is used only while a request is in flight (`updating`) | `frontend/src/taxonomy/TaxonomyPage.test.tsx` > "going back to an earlier answer shows the list that answer applied" (RED: `+ "Viruses"`); > "an answer that applies another list than the one requested shows the applied list" (passed before the change; it fails when both guards are removed, checked by a deliberate change, reverted) |
| F2 | A plotly chunk that could not be loaded read "The figure could not be drawn." with no remedy, and the comment said a failed import is tried again (Chromium keeps the failed module; only a reload helps). The load failure has its own words ("... the chart code did not load. Reload the page to try again.", `charts/figureWords.ts`), and the comment is corrected | `frontend/src/charts/PlotlyFigureLoad.test.tsx` > "says the figure code did not load and that a reload is the remedy" (RED: no such words) |
| F3 | The figure area was blank under the caption while plotly.js loaded. A skeleton of the figure's height is shown, with `aria-busy` on the figure, until the first draw | `frontend/src/charts/PlotlyFigure.test.tsx` > "shows a skeleton in the figure area until the first draw" (RED: no skeleton) |
| F4 | `aria-busy` was on the section holding the "Updating" status, and assistive technology holds back a live region inside a busy element. It is on the chart's body only, beside the status | > "a settings change keeps the previous chart under an Updating mark" (RED: the status had an `aria-busy="true"` ancestor) |
| F6 | The catalogue's recorded figures were built with `create_sankey_data` (Dash's form, Sankey labels `#1F2937`) and described as the API's form, and the entry said the Sankey's trace colour "is kept in both themes". Re-recorded through `build_sankey` / `build_sunburst` and `plotly.io.to_json` as `gather_taxonomy` serialises them (the only difference: no `textfont.color`); the comment and the description are corrected; the entry count is unchanged | `tests/e2e/test_v2_taxonomy.py::test_plotly_figure_draws_under_the_csp` (passes on the new figure; no RED: a recording) |
| F7 | Review Focus 5 (dark-scheme Sankey labels readable) was pinned only by a mocked vitest. In the browser, each labelled node's computed fill equals the theme's text colour, in both schemes | `tests/e2e/test_v2_taxonomy.py::test_sankey_labels_take_the_themes_text_colour` (passed at once; with the wrapper's font colour removed by a deliberate change it failed, `{'rgb(73, 80, 87)'} == {'rgb(26, 29, 33)'}`; reverted) |
| F8 | `test_uncapped_chart_draws_at_96` asserted only that something was drawn. For the Sankey it now asserts that the drawn `.sankey-node` count equals the figure's node labels (3,607 of 3,607) | `tests/e2e/test_v2_taxonomy.py::test_uncapped_chart_draws_at_96` (an added assertion that held; no RED) |

Documentation: CLAUDE.md and "Known limits" above gain F10 (the selects
and radios during a request) and F11 (the uncapped chart during a live
run); the checklist rows TAX-17, TAX-43, TAX-51, TAX-53 and TAX-55 cite the
new tests. Owner question 5 stays open.

Gates of the fix wave, 2026-11-30 12:10 to 12:18, this machine, serially:
full suite 7512 passed, 192 skipped, 5 xfailed in 63.65 s (1-minute load
3.2 at the start, 8.9 at the end); code-size OK (177 baselined); per-poll
cost gate OK (load 8.4 to 7.5); `dump_api_fixtures.py --check` exit 0;
frontend typecheck and lint exit 0 with no warning, 77 files and 615 tests
passed, build, and size (initial 183.6 kB JavaScript and 40.3 kB CSS gzip,
Quality Control route 9.5 kB, Taxonomy route 408.5 kB of 425 kB; load 7.1
to 6.5); the browser suite 70 passed in 264.0 s (load 6.1 at the start,
3.1 at the end). Recorded there: a control change at 96 samples, median
175.3 ms of ten (163.9 to 191.2; load 3.0); the uncapped Sankey 3,607 of
3,607 nodes drawn, longest main-thread stall 423 ms; the uncapped Sunburst
stall 1,094 ms; payloads 102,720 / 117,537 / 596,635 / 467,420 bytes. The
parity, words and decision-record fences passed after the documentation
changes.

## Residuals fixed after the merge

Three residual findings of the whole-branch review, fixed on the local
branch `fix/react-3d-residuals`. Each test was shown failing before the
change (RED) and passing after it (GREEN).

| Finding | Change | Test |
|---|---|---|
| 1. A watched organism below S1 (*S.* Typhi, NCBI taxid 90370, S2 under subspecies enterica, S1, in `who_priority.yaml` and `who_drinking_water.yaml`) was drawn inside an unmarked ancestor under every preset with no note; a watched species under Overview had no note either | One rule in the view (`_undrawn_watched`): every watched taxon of the report (the set `watched_taxa` returns) whose rank the selected levels do not include is stated. A watched S1 keeps the subspecies sentence with its Subspecies Focus advice; any other rank (S2, S3, or S under Overview) gets a rank-neutral sentence without advice: "1 watched organism is counted within an ancestor the chart draws; the selected levels do not include its rank." (plural: "N watched organisms are counted within ancestors the chart draws; the selected levels do not include their ranks."). Each organism is counted in one sentence. An organism outside the selected domains is in neither, because nothing of its lineage is drawn (found while writing this fix; the charts' own `_domain_taxid_set` decides). The figure is unchanged; the oracle and the API fixtures are unchanged | `tests/test_viewmodels_taxonomy_view.py::test_a_watched_serovar_is_stated_under_every_preset`, `::test_a_watched_species_under_overview_is_stated`, `::test_watched_subspecies_and_serovars_are_counted_once_each`, `::test_the_rank_note_counts_its_organisms` (RED: no note; no `watched_undrawn_note`), `::test_a_watched_organism_outside_the_selected_domains_is_not_said_to_be_drawn` (RED: the note was given with only Eukaryota selected), `::test_the_ancestor_the_note_names_is_drawn_under_a_high_minimum` (passed at once: it pins the claim the note makes); `tests/test_taxonomy_dual_rendering.py::test_dash_states_a_watched_serovar_no_level_draws` (RED: no `watched_undrawn_note`) |
| 2. Under Overview the subspecies sentence said "counted within its species", where the nearest drawn ancestor is the class | Where the levels draw no species, the sentence reads "1 watched subspecies is counted within an ancestor the chart draws; choose Subspecies Focus to mark it." (plural "... within ancestors the chart draws; ... mark them.") | `::test_a_watched_subspecies_under_overview_names_no_species` (RED: "within its species") |
| 3. A view built while the watchlist could not be loaded (`load_failure`) was not memoised, so each request rebuilt it (up to about 1 s uncapped at 96 x 3,100) while the load kept failing | Kept: `load_failure` is part of the memo key and `_ensure_watchlist_loaded` retries on every request, so a recovered load asks for a new key. A view built while `watched_taxa` raised (C4) is still not kept | `::test_a_view_built_while_the_watchlist_cannot_load_is_kept` (RED: `assert (False, 1) == (True, 0)`); `::test_a_view_built_after_a_watched_lookup_failure_is_not_kept` passes unchanged |

## Corrections to statements made during the work

- **The plan's scale fixture.** The plan's budget table named
  `dataset_96x129 (3,100 taxa)`; that fixture is flat and all-watched with
  129 species, so the cap and the floor would never act. The 3,100-species
  tree was built (rulings P4, P4-amend).
- **The plan's 64 kB default budget was not measured** before it was set;
  the watched exemption makes it unreachable on the worst-case tree without
  changing the figure (ruling T5-a).
- **The brief's builder contract** (builders return `ChartBuild`, the
  existing chart tests unedited) could not both hold; the `ChartBuild`
  builders are `build_sankey` and `build_sunburst` (ruling T4-a).
- **The controller's suggestion for TAX-17** ("a watched S1 entry is marked
  and kept under the default levels") does not hold in Dash or React
  (ruling T8-a).
- **The Task 2 Taxonomy budget arithmetic** used the size script's gzip
  measurement (399.4 kB) rather than Vite's (404.25 kB); with Vite's the
  rule would have given 450 kB (Task 2 report, concern 6).

## Rules established

Each is in CLAUDE.md ("API and state hub") with its tests; in brief:

- The Taxonomy view is decided in `viewmodels/taxonomy.py`, and both
  interfaces render it
  (`tests/test_taxonomy_dual_rendering.py::test_dash_draws_the_views_figure`,
  `::test_the_callback_calls_the_view_model_and_no_loader`,
  `tests/test_api_taxonomy.py::test_both_routes_are_the_views_of_gather_taxonomy`).
- The figure is sent without its title and annotations; caption, legend and
  notes are data, and Dash puts them back exactly as before
  (`tests/test_viewmodels_taxonomy_view.py::test_the_api_figure_has_no_title_or_annotations`,
  `::test_decorated_figure_equals_the_oracle`,
  `tests/test_taxonomy_dual_rendering.py::test_dash_draws_the_oracle`).
- Settings are normalised, never refused
  (`tests/test_viewmodels_taxonomy.py::test_every_malformed_setting_normalises_to_its_default`,
  `tests/test_api_taxonomy.py::test_a_malformed_query_is_never_an_error`).
- One view memo, keyed and bounded as stated in CLAUDE.md, wired into both
  reset paths and the cache inventory
  (`tests/test_viewmodels_taxonomy_view.py::test_memo_is_reset_by_both_paths`,
  `tests/test_cache_inventory.py`).
- plotly.js is pinned to the version Python's plotly bundles
  (`tests/test_plotly_versions_agree.py`), reachable only from lazy routes,
  and every lazy route has a gzip budget that `npm run size` enforces.
- The routes follow the data-page rules of plans 3a to 3c
  (`tests/test_api_taxonomy.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_calls_no_loader`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`).

## Rulings on the spec

From the plan ("Rulings on the spec"):

1. **The figures are built in Python and served as plotly figure JSON**
   (the spec's "figures built in Python at first"). A change of any
   setting is therefore a request; the plan budgets 300 ms from a control
   change to the redrawn chart at 96 samples, and the spec's 100 ms without
   a server round trip is not met on this page (question 1).
2. **The figure is sent without its title and annotations**; the caption,
   legend and notes are fields of the view. React overrides only the
   figure's paper and plot backgrounds (transparent) and the layout font
   colour (the theme's text token); it changes no trace.
3. **plotly.js is pinned to 3.5.0**, the version bundled by Python's plotly
   6.7.0 that builds the figures (npm's current release was 4.3.1).
4. **The lineage palette is one definition and is not changed**; red stays
   reserved for watched organisms (question 2).
5. **The Export button and dialog are left out until Phase 4**; plotly's
   own download button stays, with Dash's image options.
6. **No change to the Dash render-memo pattern**; the Taxonomy tab is listed
   among the callbacks the lost render affects.

## Decisions

The controller's rulings of the ledger, in its order, as written (15 ledger
lines). They can be reproduced with `grep -nE "^Ruling" progress.md`. "P"
marks the rulings made when the tasks were checked against each other
before execution.

- Ruling P1: Task 2 sets the Taxonomy budget as (measured gzip of the plotly chunk + 25 kB for page code), rounded up to the next 25 kB; Task 6 re-checks with the real route chunk and may only lower it — the route chunk does not exist in T2 — cost if wrong: one budget edit in T6.  [ledger line 27]
- Ruling P2: plotly.js is reachable only from lazily loaded routes (Taxonomy and the catalogue), never the initial bundle; PlotlyFigure imports plotly.ts with a dynamic import so both share one plotly chunk — the catalogue is a lazy review page and T2 needs a browser test before the Taxonomy page exists — cost if wrong: the catalogue chunk grows by the plotly chunk's size only when opened.  [ledger line 28]
- Ruling P3: the API passes has_output from the hub's SampleView (as api/organisms.py does); All Samples passes True — the 3a pattern — cost if wrong: none.  [ledger line 29]
- Ruling P4: Task 5 creates tests/taxonomy_trees.py with a hierarchical tree builder (D>P>C>O>F>G>S, about 3,100 species, 129 of them watched with db_taxid, 96 barcodes); the 3,100-taxa budgets of T4, T5, T8 and the perf script use it; tests/e2e/conftest.py gets a fixture dataset_96x3100 built from it (T8); dataset_96x129 is unchanged so earlier budgets stay — dataset_96x129 is flat and all-watched, so the cap and floor would never act — cost if wrong: one fixture; scripts/perf importing tests.taxonomy_trees repeats 3c's accepted pattern.  [ledger line 30]
- Ruling T2-a: the Sankey trace's textfont.color '#1F2937' (dark grey labels in the dark theme) is a Python layout decision: in Task 4 the API figure leaves the Sankey label colour to layout.font.color (the trace's textfont.color is not set in the view's figure) and decorate_figure sets it back for Dash, so Dash's output is unchanged — ruling 2 (React changes no trace) holds — cost if wrong: Dash oracle mismatch caught by Task 4's oracle test.  [ledger line 36]
- Ruling T2-b: fix by npm `overrides` moving maplibre-gl to a patched release (>=6.4.1; 6.20.0), not an allowlist — no maplibre JS is in any chunk (only its CSS), an allowlist would weaken a pinned gate — cost if wrong: maplibre's CSS path/contents change; the build and the CSP browser test catch a break.  [ledger line 38]
- Ruling P4-amend: tests/taxonomy_trees.py is created in Task 4 (its oracle needs the small, GTDB-shaped grafted-watched and unreadable-report trees); Task 5 adds the 3,100-species, 96-barcode builder to it — the oracle cannot wait for Task 5 — cost if wrong: none.  [ledger line 55]
- Ruling T4-a: build_sankey/build_sunburst return ChartBuild; create_sankey_data/create_sunburst_data remain as the Dash composition (build + decorate_figure) so the existing chart tests pass unedited — the plan's Global Constraints prefer unedited tests over moving them, and the old names now mean "Dash's decorated figure", not an alias of the API builder — cost if wrong: two thin wrappers to delete in Phase 6.  [ledger line 58]
- Ruling T4-b: accepted extras: ChartBuild.view and .empty_text; gather_taxonomy(n_samples=...) for the hint; memo key also holds has_output and the hint; NO_RESULTS_MESSAGE / all_unclassified_text wording (reviewer checks wording) — cost if wrong: small interface edits in Task 5.  [ledger line 59]
- Ruling T5-a: the default-settings payload budget is 128 kB on the worst-case scale tree (all 129 watched species present); the strict xfail becomes a passing test at 128,000 B — the 64 kB in the plan was unmeasured; the excess is the watched exemption (each watched species keeps its lineage), a safety rule; without a watchlist the defaults are 57 nodes / 12 kB — cost if wrong: about 40 kB more per request on localhost; recorded in the note with the no-watchlist figure.  [ledger line 74]
- Ruling T5-b: the edit to tests/test_api_fixtures.py (taxonomy group in MODELS and _WITH_RESULTS_DIR) is accepted — it is that test's registration list, as every plan 3 page added — cost if wrong: none.  [ledger line 75]
- Ruling T7-a: Dash draws the levels its box shows (a preset with edited levels is sent as custom with the box's levels) — that is Dash's existing behaviour (levels box drives the plot); the normaliser's preset rule serves the API/React, whose URL holds the preset — cost if wrong: none for Dash parity.  [ledger line 95]
- Ruling T7-b: an empty Dash minimum-reads box now takes min_reads_default (5 per sample at >= 12 samples for the aggregate) instead of a flat 10 — matches the API and the auto-scaling the box itself applies — cost if wrong: an operator who clears the box gets the scaled floor.  [ledger line 96]
- Ruling T8-a (TAX-17): under the default levels (no S1) a watched subspecies is not marked on the chart in Dash or React; its species node carries the reads unmarked; marked only under Subspecies Focus. Carried over unchanged (Dash's behaviour; the spec forbids new features during the port), stated in the checklist row and the note, and added as owner question 5 (mark a displayed ancestor as containing a watched taxon?) — cost if wrong: an operator reading the default chart under an alarm for a subspecies sees its species unmarked; the verdict banner and alert panel still name it.  [ledger line 105]
- Ruling T8-b: the page heading wrapper <header> -> <div> (one banner landmark in the catalogue) and the catalogue test plotly mock accepted — cost if wrong: none.  [ledger line 106]

## Deferred findings

The ledger's deferred items (31 lines; `grep -nE "minor \(deferred"
progress.md`), as written, with what became of each below the list.

- Task 2: minor (deferred -> Task 6 dispatch): Sankey nodes move by a 500 ms d3 transition after plotly_afterplot, so labels placed at afterplot use stale x on a redraw; also place once ~550 ms after afterplot (cancelled on unmount) and add a browser check that changes a setting.  [ledger line 39]
- Task 2: minor (deferred -> Task 6 dispatch): check-bundle-size.mjs marks TaxonomyPage.tsx `required: false`; Task 6 sets it true.  [ledger line 40]
- Task 2: minor (deferred): plotly.d.ts shares a basename with plotly.ts, forcing a triple-slash reference + lint suppression; rename to plotly-modules.d.ts.  [ledger line 41]
- Task 2: minor (deferred): plotlyGlobal.ts leaves window.global set page-wide once the chunk loads (documented, harmless).  [ledger line 42]
- Task 2: minor (deferred -> Task 9): CLAUDE.md still says plotly.js is not a frontend dependency and the QC chunk budget is unenforced.  [ledger line 43]
- Task 2: minor (deferred): catalogue vitest loads the real plotly chunk in jsdom (108-128 s); mock ../charts/plotly there.  [ledger line 44]
- Task 3: minor (deferred): min_reads_default test's non-aggregate branch recomputes the expected value with the code's formula.  [ledger line 51]
- Task 3: minor (deferred): an empty filtered default_hierarchy_letters falls back to DEFAULT_HIERARCHY where Dash would draw no level (harmless, differs from Dash; checklist note in Task 6).  [ledger line 52]
- Task 4: minor (deferred -> Task 5 dispatch): _ensure_watchlist_loaded logs WARNING on every request while a watchlist load keeps failing; Taxonomy-side once-guard.  [ledger line 63]
- Task 4: minor (deferred): tests/test_taxonomy_watched_taxa.py::test_an_ncbi_database_still_resolves_by_taxid now passes through the name step (no profile loaded); rename or pass an NCBI profile.  [ledger line 64]
- Task 4: minor (deferred -> Task 5 dispatch): _sample_count and _ensure_watchlist_loaded run before the memo lookup on every request; the API passes n_samples.  [ledger line 65]
- Task 4: minor (deferred): legend_html picks its format by comparing the legend title text; a kind field would be sturdier.  [ledger line 66]
- Task 4: minor (deferred -> Task 7): no in-suite test that the Dash callback output still equals the oracle before Task 7.  [ledger line 67]
- Task 4: minor (deferred): "The report counts no reads" singular for the aggregate.  [ledger line 68]
- Task 4: minor (deferred): the mapping signature (id + count) does not see a changed mapping value at equal count; same limit as the verdict memo.  [ledger line 70]
- Task 5: minor (deferred -> Task 7 dispatch): min_reads_default catches TypeError/ValueError/AttributeError but not OverflowError: default_reads_per_level: .inf in a config makes the normaliser raise and both routes 500 (config, not URL); add OverflowError and move the config/normalise block inside the route's try.  [ledger line 78]
- Task 5: minor (deferred): OpenAPI documents FastAPI's automatic 422 on the taxonomy routes (as on eleven existing routes); a cleanup belongs in one place for all routes.  [ledger line 79]
- Task 5: minor (deferred): a%2Fb gets the router's plain 404, not _find_sample's sentence (same as the existing sample routes).  [ledger line 80]
- Task 6: minor (deferred): navigation links keep the whole search, so taxonomy settings ride along to other pages' URLs (harmless, noisy).  [ledger line 85]
- Task 6: minor (deferred): a 5xx/network failure for new settings drops the placeholder and QueryFrame hides the controls; the operator can only Retry or navigate (state as a limit in Task 9 or render controls from the last good answer).  [ledger line 86]
- Task 6: minor (deferred): presetOptions shows an unknown server preset key raw; TaxonomyHelp defaults to the Sankey guide before the first answer.  [ledger line 87]
- Task 6: minor (deferred): navigate({...} as never) bypasses the router's search typing (TaxonomyPage.tsx:72).  [ledger line 88]
- Task 6: minor (deferred, final review to triage): no test pins that a fresh answer replaces the requested checkbox list (C6 for checkboxes after an answer); removing the pending.on === value check would likely pass every test.  [ledger line 90]
- Task 6: minor (deferred, final review to triage): `pending` is ignored, never cleared: history-back to a cached earlier answer (same object as pending.on) shows the stale requested list over that chart (C6 corner case).  [ledger line 91]
- Task 7: minor (deferred, final review to triage): update_classification_plot runs _has_output and validate_config_and_get_main_dir outside a try after mark_rendered; a raise is a 500 and a tab stale up to 120 s (Organisms wraps the same call).  [ledger line 99]
- Task 7: minor (deferred): a configured floor of 1e308 gives a ~309-digit minimum and hint; clamp configured to 999,999,999 so config and URL bounds agree.  [ledger line 100]
- Task 7: minor (deferred): a Dash box value over 9 digits draws the default floor while the box shows the typed value (documented C6 gap, TAX-53).  [ledger line 101]
- Task 7: minor (deferred): Dash and the API can build the same figure under two memo keys (n_samples source, custom vs named preset); accepted cost, like the 3b sample-table limit.  [ledger line 102]
- Task 8: minor (deferred): test_a_watched_subspecies_reaches_the_chart does not assert "not marked" under the default levels (no WATCHED_COLOR node, no watched legend item) as ruling T8-a states.  [ledger line 109]
- Task 8: minor (deferred): catalogue Retry check is `length > 0` on textContent === 'Retry'; pin the count.  [ledger line 110]
- Task 8: minor (deferred): test_uncapped_chart_draws_at_96 asserts only alerts == 0 and sectors > 0 (recorded, as the brief says); a partial draw would pass.  [ledger line 111]

Settled within the plan: the Sankey label re-placement after a transition
(line 39, Task 6), `required: true` for the Taxonomy route (line 40, Task
6), the CLAUDE.md statements on plotly.js and the QC chunk (line 43, this
task), the catalogue test's plotly chunk (line 44, Task 8 mocked plotly
there: 37.6 s from 102.9 s), the TAX-16 note (line 52, Task 6), the
`n_samples` passed by the API and Dash (line 65, Tasks 5 and 7; the
watchlist check before the memo lookup remains), the oracle test through
Dash (line 67, Task 7), `OverflowError` (line 78, Task 7) and the TAX-17
assertion (line 109, this task). Still open: lines 41, 42, 51, 63, 64, 66,
68, 70, 79, 80, 85 to 88, 90, 91, 99 to 102, 110 and 111; those that limit
what an operator sees are under "Known limits".

## Known limits

- **A server round trip per control change**: 169 to 173 ms median at 96
  samples (budget 300 ms; ruling 1, question 1).
- **The uncapped ("All") figures**: Sankey about 597 kB and Sunburst about
  467 kB per response at 3,100 species; the uncapped Sunburst holds the
  browser's main thread for about 1.1 s while it draws (Sankey about
  0.45 s), during which a click waits (question 3).
- **The green lineage hue** `#008300` in `LINEAGE_PALETTE`, beside React's
  rule that green marks an earned ALL CLEAR (question 2).
- **A watched organism whose rank the levels do not draw is not marked**
  (TAX-17, question 5): a subspecies under the default levels, a serovar
  (S2) or S3 under any levels, a species under Overview. The view's notes
  state each one (section "Residuals fixed after the merge"); an organism
  outside the selected domains is drawn nowhere and not stated.
- **The selects and radios during a request** show the previous answer's
  applied values (C6), for about 0.2 to 2.5 s, so a changed select appears
  to return to its previous value until the new chart arrives; the
  checkboxes alone keep the requested list while a request is in flight
  (final review, F10).
- **The uncapped chart during a live run was not measured** (final review,
  F11). Each `results.changed` refetches and redraws it, so at 96 samples a
  main-thread stall of about 1.1 s (Sunburst) per hub interval is expected
  while results arrive.
- **The lost Dash render** now also in `update_classification_plot`
  (ruling 6; defect 8).
- **A 5xx or network failure for new settings hides the controls**: the
  placeholder chart is dropped and the page shows the error with Retry; the
  operator can only retry or navigate (Task 6 deferred minor, line 86).
- **Navigation links carry the page's settings**: the Taxonomy settings
  ride along in other pages' URLs (ignored there) and come back on return
  (line 85).
- **The Dash render path** runs `_has_output` and the results-folder
  resolution outside a `try` (defect 9, line 99).
- **Two memo entries for one figure**: Dash and the API can build the same
  figure under two keys (the sample count's source; a named preset against
  `custom` with the same levels, ruling T7-a; line 102).
- **The default payload is 102.7 kB** at 96 samples with 129 watched
  species present (ruling T5-a), against 12.4 kB without a watchlist.
- **The DOM headroom at 96 samples** is about 420 elements: 2,576 of 3,000,
  2,249 of them inside the figure's SVG (Task 8 report, concern 5).
- **Right-column Sankey labels can be clipped** at the figure's right edge
  in a narrow content width (seen in the catalogue capture; follows from
  Dash's placement rule and the plot margin; Task 8 report, concern 3).
- **A Dash box value over 9 digits** draws the default floor while the box
  shows the typed value (line 101; TAX-53).
- **The memo's mapping signature** (identity and count) does not see a
  changed mapping value at an equal count, as for the verdict memo (line 70).

## What the gate conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note).

1. Operator review: nothing gained. The catalogue holds 346 entries and
   was captured once in Task 8 (694 PNG images and one PDF); no package
   was prepared or sent.
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and figures at 24 and 96 barcodes in a browser:
   the Taxonomy page's control-change latency, DOM, payload and label
   placement are measured in a browser at 96 barcodes; the report-to-caption
   latency on the small tree only; nothing at 24.
4. Estimates in person-weeks: not re-based. For the record of effort: 9
   tasks, each reviewed, with 4 fix rounds, committed between 06:59
   (`7ceaa01`) and 11:29 (`749cf7d`) on 2026-11-30, plus this task.

## Owed

- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`)
  and of the dependency-health workflow with the `maplibre-gl` override;
  this branch has not been pushed.
- The targets on a field laptop; Linux; Python 3.11 and 3.12 (everything
  here ran on macOS with Python 3.13.0); Firefox and Safari.
- A real-time run with the Taxonomy page open; every latency figure here
  is from a browser test.
- The air-gapped rig, owed since Phase 2; the operator review of the
  catalogue.
- The whole-branch review of this plan, which follows this note.

## Gates

Run in this task on the tree of `e29123c` (every code and test change of
this task), 2026-11-30 11:34 to 11:42, this machine, serially by one
script; the documentation files changed afterwards, and the full suite and
the documentation fences ran again after them (last row). The machine was
shared with other work: the 1-minute load average was 4.3 at the start and
rose to 17 to 21 during the frontend tests and the full suite, each of
which runs in parallel.

| Gate | Result |
|---|---|
| Disk before the gates | 7.3 GiB free on `/` |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning printed (11:34, load 4.5) |
| `npm --prefix frontend test` | 76 files, 611 tests passed (51.8 s; load 4.7 at the start, 17.5 at the end) |
| `npm --prefix frontend run build`, `size` | built; initial JavaScript 183.6 kB gzip (budget 250), CSS 40.3 kB (budget 60); Quality Control route 9.5 kB (budget 20); Taxonomy route 408.3 kB (budget 425: `IconChevronRight`, `TaxonomyPage`, `plotly` chunks); Vite's report: plotly chunk 1,194.92 kB, 404.26 kB gzip; `TaxonomyPage` 26.03 kB, 8.76 kB gzip |
| `npm --prefix frontend run check:api` | `src/api/schema.d.ts matches docs/api/openapi-v1.json` |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-t9e`, serially | 68 passed in 256.80 s (11:35 to 11:40; load 20.7 at the start, 5.4 at the end; the Taxonomy tests ran at 5.1 to 5.5) |
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t9full` | 7504 passed, 190 skipped, 5 xfailed in 65.97 s (11:40, load 5.4 at the start); the 190 include the browser tests, skipped without `NANOMETA_E2E=1` |
| `scripts/check_code_size.py` | OK, no new violation (177 baselined) |
| Per-poll cost gate, CI arguments | OK at 11:41 (load 18.8 to 16.5); section "Budgets" |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference (the unreadable-report fixture logs its expected warning) |
| `python -m scripts.perf.taxonomy_request_time --check`, serially | memo hit 2.91 ms median of 20 (budget 5 ms), load 15.56; again at 11:42: 3.04 ms, load 11.59; exit 0 both |
| `python -m scripts.perf.qc_request_time --check`, serially | 2.48 ms median of 20 (budget 5 ms), load 14.72; again at 11:42: 2.50 ms, load 11.59; exit 0 both |
| `python -m build -o /tmp/nm-pytest-t9wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`; wheel 2,769,333 bytes, sdist 3,732,948); 18 passed; the wheel carries the plotly chunk (section "Budgets") |
| After the documentation changes, 11:43 | full suite again: 7504 passed, 190 skipped, 5 xfailed in 59.63 s (load 4.2 at the start, 10.2 at the end); the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 97 passed |

`tests/test_decision_records.py` was not needed: `docs/decisions/` is
unchanged. The basetemps and the wheel directory were deleted.

The plan 3c note's gate line states 7253 passed and 583 frontend tests,
where 7257 and 584 belong (a deferred minor of plan 3c). The figures stand in two places there (the "Outcome" paragraph and the
"Gates" table), two lines each, so the correction is not a one-line edit
and was not made.

## Checks of this note

The commit hashes were checked against `git log --oneline 7ceaa01^..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which runs them); the rulings and deferred
findings were copied from the ledger by a script that matches the two
`grep` patterns above (15 and 31 lines; the ledger ended at its line 112
when they were copied). The numbers were copied from the task reports named
beside them, except those labelled "this task", which come from the runs
above. Where two sources differ, both are given: the payload sizes differ
by a few bytes between runs because the responses name the temporary
results folder.
