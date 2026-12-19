# The Dashboard remainder, the Pathogen Report and Reports (Phase 3b): checklists and measurements, 2026-11-29

Verification of the work planned in
`docs/superpowers/plans/2026-11-28-react-migration-phase3b-dashboard-and-reports.md`
(Task 13), on the local branch `feat/react-migration-phase3b`, created from
`feat/react-migration-phase1` at `cf014b3`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each task
with its own review; the execution ledger and the task reports and reviews
are kept with the plan workspace
(`.superpowers/sdd/2026-11-28-react-migration-phase3b-dashboard-and-reports/`,
outside the repository's tracked files). "Ledger line N" below refers to
`progress.md` there; "Task N report" to `task-N-report.md`. The file name
carries the plan's date (2026-11-28); the work ran from 23:13 on 2026-11-28
to 2026-11-29.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner, and the whole-branch review of this
plan follows this note.

## Outcome

The read-only React interface at `/v2` now covers the whole Dashboard apart
from its state-changing controls (the figures with the run time, the Sample
Quality card, the sample table, the general alerts, the waiting banner, the
freshness badge, the help dialog and the header's throughput tile), the
Pathogen Report dialog opened from an alert card, an Organisms card or a
watched card, and a Reports page at `/v2/reports` with the pipeline's HTML
reports served through the API. Each part is a view model under
`nanometa_live/viewmodels/` that the API serialises and that the Dash tab
now renders from. The three parity checklists (`docs/parity/dashboard.md`,
68 rows; `reports.md`, 39 rows; `organisms.md`, 79 rows) are complete, with
no open row.

All working budgets of the plan were met on the generated 96-barcode tree
with 129 watched hits, on this machine, in browser tests: `/dashboard/samples`
30,642 to 30,653 bytes (bound 64,000), `/run/notices` 9,811 to 9,823 bytes
(bound 16,000; 33,988 before the pathogen group was capped), the Pathogen
Report 9,683 to 9,695 bytes (bound 32,000), 2,848 DOM elements on the
Dashboard with the dialog closed (bound 3,000), and a report change reached
the Dashboard's figures in 0.756 to 0.907 s on the small tree (bound 3 s).
The DOM budget holds with 152 elements to spare. Defects in the Dash tabs as
they stood before this plan were found and corrected in both interfaces;
the most serious concern the built-in pathogen list (ten wrong taxids) and
databases whose taxids are not NCBI's (section "Defects found in the Dash
tabs"). Not done: Acknowledge, Dismiss, Refresh and Export Results (Phase
4), the link to the Validation page (plan 3e), any measurement in a live
run with these pages open, on a field laptop, on Linux, or in Firefox or
Safari, and the operator review.

Gates on the code state of this note (section "Gates"): full suite 6961
passed, 163 skipped, 4 xfailed; code-size and per-poll cost gates OK; the
fixtures check unchanged; frontend typecheck, lint, 525 tests, build, size
(182.5 kB and 40.3 kB gzip) and check:api pass; the browser suite 41
passed; the wheel and sdist checks 18 passed with
`NANOMETA_REQUIRE_FRONTEND=1`.

## What was built

- **Server, Dashboard.** `viewmodels/dashboard.py` (Task 2, `f562e9f`,
  `d6ed152`, `ae0ab8a`; run times and the waiting cut-off `7eb439f`): the
  figures, the Sample Quality card, the waiting banner with `waiting_until`,
  the sample table and its memo per (results folder, epoch, sample records)
  (`f62cbfb`). `viewmodels/throughput.py` (Task 3, `5c51f05`, `bace4e1`,
  `f4663d9`; `last_data_at` `673dc11`): the throughput buffer, advanced in
  the hub's run step. `viewmodels/notices.py` (Task 4, `0610611`,
  `667281e`, `71b5d23`): one general-alerts computation per results folder,
  epoch and input signature. Routes in `api/dashboard.py` (Task 6,
  `73083f8`, `f62cbfb`): `/dashboard`, `/samples/{sample}/dashboard`,
  `/dashboard/samples`, `/run/notices` and the three report routes.
- **Server, Pathogen Report.** `viewmodels/pathogen_report.py` and
  `viewmodels/pathogen_report_opening.py` (Task 5, `4da40b0` and four fix
  rounds to `332823b`): three openings (alert, organism, watched), the
  watched entry deciding the record, the tone decided in Python
  (`85c0b31`, `01671d6`).
- **Server, Reports.** `viewmodels/reports.py`, `assembly.py`,
  `report_tiles.py` (Task 7, `b53f595` to `8a43896`); report files served
  from the session's folder, sandboxed, and the response models split by
  page under `api/models/` (Task 8, `9700a8d`, `fda4981`, `0713af5`,
  `998d645`); the taxpasta table computed once per change (`0d074a9`,
  `c88babf`, `a7876e3`).
- **Frontend.** `frontend/src/dashboard/` and `frontend/src/shell/`
  ThroughputTile (Task 9, `8eacb4d`, `ea0d5d7`, `5459b32`),
  `frontend/src/report/` and the help texts (Task 10, `e9dc9f1`,
  `85c0b31`, `01671d6`), `frontend/src/reports/` (Task 11a, `c851ef0`,
  `0dd3c3a`, `3b5729b`); catalogue entries (259 entries, from 145) and the
  browser tests `tests/e2e/test_v2_dashboard_remainder.py` and
  `tests/e2e/test_v2_reports.py` (Task 12, `4bced97`, `a46d985`).
- **Dash.** The Dashboard tiles, table, waiting banner and throughput tile
  (`c8d201f`), the general alerts (`2d7194d`), every opening of the report
  dialog (`f48dec0`) and the Reports tab (`ee1e2b1`) render from the view
  models through `app/tabs/dashboard_render.py` and
  `app/tabs/reports_helpers.py`; the code they replaced was removed
  (`1c00a86`: `build_report_payload` and its helpers including
  `build_detection_meta`, `create_alerts_list`, `load_taxpasta_long`, the
  idle and error alert builders, the status cache's per-tick sample rows).
- **Data.** The built-in pathogen list's taxids (`f812637`, `50b68f2`,
  `6e73894`), cross-checked against the shipped watchlists.
- **Checklists and documentation.** `docs/parity/dashboard.md` and
  `reports.md` (Task 1, `c192c57`, `d64bb17`), completed in this task
  (`d58a580`) with seven new tests for rows that had none; this note, the
  API reference, the developer guide, `frontend/README.md`, CLAUDE.md and
  CHANGELOG.md (this task's second commit).

The branch holds 70 commits from `c192c57` (23:13 on 2026-11-28) to
`a46d985` (15:22 on 2026-11-29) before this task, and this task's two.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2.
- `nf-core` environment, Python 3.13.0, fastapi 0.165.0, pydantic 2.14.4,
  Playwright 1.58.0 with headless Chromium 145; Node v25.7.0.
- The machine was heavily loaded by other sessions throughout: load
  averages of 15 to 82 during Task 12's browser runs (Task 12 report) and
  22 to 31 during this task's, with a spike to 243 at the end of this
  task's full suite run. Figures are given with their source; none is a
  guarantee.
- "This task" figures come from the runs listed under "Gates" on
  2026-11-29 between 15:36 and 15:50; their raw output was under
  `/private/tmp/claude-501/p3b-task13/` and is not kept.

The scale tree is `dataset_96x129` (`tests/e2e/conftest.py`): 96 barcodes
and 129 watched hits. The latency test uses a small tree with a run active.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `GET /dashboard/samples` at 96 samples | at most 64 kB | 30,634 bytes (test client); 30,642 (browser); 30,653 (browser, this task) | `tests/test_api_dashboard.py::test_payload_budgets_at_96`; `tests/e2e/test_v2_dashboard_remainder.py::test_payload_budgets_in_the_browser` (resource timing, decoded; the API sends no compression) | test client: 2026-11-29, not recorded; Task 12: 2026-11-29, 15 to 82 (the report gives one range for all its runs); this task: 2026-11-29, 31.76 | one request per run; Task 12 gives one figure for its runs; this task 1 run | Task 6 report, Task 12 report, this task |
| `GET /run/notices` at 96 samples | at most 16 kB | 33,988 bytes before the cap, 10,106 after (test client); 9,811 to 9,813 (browser); 9,823 (this task) | as above | test client: not recorded; Task 12: 15 to 82; this task: 31.76 | as above | Task 6 report, Task 12 report, this task |
| `GET /alerts/{key}/report` | at most 32 kB | 9,561 (test client, ledger line 128) or 9,562 (the Task 6 report's table); 9,683 (browser); 9,695 (this task) | as above, the report of the first card | test client: not recorded; Task 12: 15 to 82; this task: 31.76 | as above | Task 6 report and ledger, Task 12 report, this task |
| DOM elements, Dashboard at 96 samples, dialog closed | at most 3,000 | 2,734 (jsdom, Task 9), 2,792 (jsdom, Task 10), 2,848 (browser, Task 12, and this task), with 30 alert cards and 25 table rows | jsdom: the page test; browser: `test_dashboard_dom_budget_at_96`, no skeleton left, the cards and rows drawn, then the element count unchanged over 1 s | jsdom: 2026-11-29, not recorded; Task 12: 2026-11-29, 15 to 82 (fix round: 22 to 23); this task: 2026-11-29, 31.76 | jsdom 1 each; Task 12: three runs, the same count, and once more serially in its fix round; this task 1 | Task 9, 10 and 12 reports, this task |
| Report change to the figures, small tree | within 3 s | 0.884 and 0.907 s (Task 12); 0.756 s (this task) | `test_a_report_change_reaches_the_tiles_within_3_s`: a settled report written during a run; the time the new Sequences Analyzed number appears, from a MutationObserver | Task 12: 15 to 82 (no load per run); this task: 30.00 | Task 12: 2 runs; this task 1 | Task 12 report, this task |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip | 182.5 kB and 40.3 kB (Task 12 and this task); 171.3 and 39.7 kB at Task 9, 182.1 and 40.3 kB at Task 10, 182.4 kB at Task 11a; 166.9 and 39.2 kB at the end of plan 3a | `npm run size` | not applicable (sizes) | one build each | reports, this task |
| The Reports chunk | lazy, not in the initial bundle | 3.81 kB gzip JavaScript and 1.16 kB CSS | Vite's build output | not applicable (sizes) | one build | this task |
| Requests per `run.status` on the Dashboard | (no bound) | 3 in each of 3 rounds: `/run/status`, `/dashboard`, `/run/notices`, one read each | `test_requests_per_run_status_event` | Task 12: 15 to 82; this task: 27.6 to 29.9 (start and end of the browser suite) | 3 rounds per run | Task 12 report, this task |
| First load at 96 | 8 routes, each once (`MAX_ROUTES` raised from 6 in Task 12, ruling ledger line 247) | 8 routes, each read once, one event stream | `tests/e2e/test_v2_scale.py::test_first_load_requests_at_scale` | Task 12: 15 to 82; this task: 27.6 to 29.9 | 1 per run | Task 12 report, this task |
| Request cost at 96 samples (no bound; the plan's limit for keeping `run.status` invalidating a route was 5 ms) | | warm medians `/dashboard` 2.41 to 2.86 ms, `/run/notices` 1.54 to 1.65 ms, `/dashboard/samples` 1.80 to 2.10 ms (96 x 150 species x 20 batches, 129 watched); `/run/status` about 1.25 ms | test client | Task 9: 2026-11-29, 6.9 to 7.6; `/run/status`: 2026-11-28, not recorded | Task 9: three runs of 20 requests; `/run/status`: 200 requests | Task 9 report; Task 3 re-review (ledger line 53) |
| `/reports` at 96 profiles of 3,100 taxa | (5 ms, ruling ledger line 199) | 131.4 to 134.0 ms warm before any cache; 74.8 to 75.0 ms and 90.0 MB held with the row cache; 3.5 to 3.6 ms and 0.2 MB with the table memo | test client, warm; tracemalloc for memory | 2026-11-29: 2.95 (before any cache); 7.3 (row cache); 6.1 (table memo) | median of 20 requests, three processes, each | Task 11a report |
| View model costs | | `gather_dashboard` 61.6 ms at 96 x 60 batches while it walked the watched folders, 1.30 ms after; `build_sample_table` 136.2 to 136.8 ms at 96 samples (138 to 141 ms in the second measurement), built once per epoch | a script, warm caches | 2026-11-28: 3.29 to 3.66 (first measurement); 5.26 to 5.47 (second, the 1.30 ms) | median of 10 calls | Task 2 report (ledger lines 34, 39) |
| Hub tick | nothing added beyond the throughput step | a quiet tick is one `check_data_freshness` call and no report parse with the throughput step in place; a real tick calls none of the routes' view builders | `tests/test_state_hub.py::test_quiet_tick_cost_unchanged_with_throughput`; `tests/test_api_dashboard.py::test_routes_add_nothing_to_the_tick` | not applicable (call counts) | every suite run | the tests |

The per-poll cost gate (CI arguments) on this task's tree passed in two
runs. Its gated quantities (`stat`, `glob`, file counts) were equal to the
base (ratio 1.00x in every cell printed). Its informational wall times at
n=24 (batch quiet, batch incremental, real-time quiet, real-time
incremental) were 99.9, 118.0, 131.9 and 193.3 ms at 15:41 (load 26 to 28)
and 55.8, 60.7, 90.0 and 125.9 ms at 16:00 (load 5.15 before, 5.13 after);
at the end of plan 3a (load 2.24) they were 44.8, 51.2, 61.1 and 103.1 ms.
The wall times are not gated, and how much of the difference from plan 3a
is load and how much is code was not separated.

Also measured in this task's browser run, outside the plan's budgets: the
Organisms page at about 3,100 taxa held 927 elements with the lists closed
and 3,424 with the not-detected list open (858 and 3,251 in plan 3a's note;
the bound of 3,500 is for the lists closed); `/samples/<sample>/organisms`
was 110,442 to 112,078 bytes (bound 128,000; 104,677 to 106,315 in plan
3a's note). The increase of about 7 percent in both was not traced in this
task; untested candidates are the plan 3b changes to that page: the Details
controls (`e9dc9f1`), the `entry_key` and `counted_taxid` fields
(`1efbe5b`, `fd2fbc8`) and the nullable `taxid`. axe reported `landmark-unique` (moderate, 25 nodes) on the catalogue
page in both schemes; the test bounds serious and critical findings only,
and whether the finding predates plan 3b was not checked.

## Open questions for the project owner

Each is stated with what it measures; none is answered here.

1. **The Dashboard's three quality notions.** The Sample Quality card
   shows NanoPlot's mean read quality (Q) for the whole results folder,
   whatever sample is selected (levels at Q20, Q15 and Q10; DASH-02, 03,
   39). The sample table's "Sample Quality" grade is the sample's
   unclassified share (Good below 30 percent, Fair below 50, else Poor;
   DASH-40): a measure of how much of the sample the database classified,
   not of the reads. The general alerts use two estimates (DASH-41): the
   run-wide 0 to 100 score is the seqkit Q20 share of bases, else the
   NanoPlot mean Q scaled so that Q10 is 70, Q15 85 and Q20 100, adjusted
   for N50 and the unclassified share, against a target of 55 and a
   critical floor of 40; each sample's pass rate is its table grade mapped
   to 95, 80, 65 or 40 (unknown 100), so the per-sample "Low quality" rule
   (below 40) cannot fire (Task 4 concern 1). The exported report states a
   measured QC pass share instead. The port carries all of them unchanged
   and words the two estimates as estimates (DASH-18). The question is
   whether they stay three, are renamed for what they measure, or become
   one. Pinned as they are in `tests/test_dashboard_quality_notions.py`.
2. **Subspecies and strain entries in the verdict's matching.** Two strict
   xfails record what the verdict's name matcher does: the species row
   *F. tularensis* (90 reads) is given to the subspecies entry
   *holarctica* (Type B) at score 0.85, whose own row holds 45
   (`tests/test_organisms_watched_matches_verdict.py::test_a_subspecies_entry_is_matched_by_its_own_row_only`),
   and a strain entry listed before its species takes the species' row,
   because the normaliser drops the strain designation
   (`::test_the_verdict_does_not_give_a_species_row_to_a_strain_entry`).
   An alert can therefore name a subspecies with reads that may belong to
   another (for example Type A). A change needs its own plan and a live
   check.
3. **A defaulted action.** An entry with no recommended action of its own
   shows the generic default on its alert card and in its dialog, not the
   built-in record's specific action (ruling ledger line 104). Should the
   built-in action be shown there?
4. **The overflow sentence.** "...and N more watched organisms above
   threshold" is used for the general alerts' pathogen group, whose notices
   can come from the built-in pathogen list as well as the watchlist (ledger
   line 133).
5. **The hub's watched folders.** `realtime_stats/`, `pipeline_info/` and
   `multiqc/` are not among the folders whose change moves the freshness
   epoch, so the Reports page's live statistics written mid-run wait for the
   next event that refreshes the page (`run.status` refreshes it, so the
   reports written at the run's end appear). Watching them would change the
   fingerprint walk for every page (ruling ledger line 199).
6. **The CPU share of the 1 s hub floor.** When one barcode's report
   arrives, the per-tab refresh share is computed at about 12 percent of a
   core at 24 samples (at most 16.2) and about 11 at 96, not measured
   (CLAUDE.md, "A quiet hub tick ..."; open since Gate B). Plan 3b adds 3
   requests per `run.status` on the Dashboard, measured at about 1.5 to
   3 ms each at 96 samples.
7. **Older virus names in the built-in list.** The `pathogens.yaml`
   corrections renamed entries to the current ICTV species names
   (*Orthoebolavirus zairense* and others) and dropped the older names, and
   the built-in list carries no `names_alt`. On a database that still uses
   the older ICTV names and whose taxids are not NCBI's (no exact-taxid
   match), a built-in notice for such an organism therefore no longer
   matches by name. The watchlists are not affected (their entries carry
   `names_alt`). Whether the built-in list should carry the older names as
   `names_alt` is open (ruling ledger line 85; final review M4).
8. **Sending the operator catalogue.** The catalogue holds 259 entries;
   Task 12 captured it as 520 PNG images and one PDF in a temporary folder
   and deleted them after looking. No package was prepared or sent.

Further items reported for the owner during the plan and not changed: on a
GTDB database without a mapping, switching *B. anthracis* off and
then starring its row adds a moderate "Bacillus_A anthracis" entry, and the
verdict then reads MONITORING (ledger line 117); an unwatched organism on a
grafted node of a database whose profile reads NCBI is still linked to the
NCBI record of that number, because the database index records nothing that
marks a grafted node (`112bab4`, ledger line 74).

## The checklists

`docs/parity/dashboard.md` (68 rows: 42 ported, 17 ported with correction,
2 added in React, 4 left out for Phase 4, 3 not ported with their reason)
and `docs/parity/reports.md` (39 rows: 28 ported, 10 ported with
correction, 1 left out for Phase 4) are complete; `organisms.md` (79 rows)
had no open row after Task 10 and is marked complete as well. The 20 rows
still open at this task's start were settled in `d58a580`. Thirteen cite
tests that existed (DASH-38, 42, 44, 49, 52, 55, 57; REP-18, 24, 25, 26,
27, 29; DASH-38 and 42 cite the new tests as well). Seven statements had no
test, and each got the smallest one; because each pins behaviour that
already held, each was
shown failing against a deliberate change of the product code, reverted
afterwards (`git status` clean of product files after each):

| Row | Test | Deliberate change and result |
|---|---|---|
| DASH-16 | `tests/test_dashboard_quality_notions.py::test_the_alert_thresholds_are_the_ones_the_checklist_states` | `warning_pass_rate` 55 to 50: 1 failed |
| DASH-39 | `::test_the_quality_card_is_the_same_for_every_sample` | the card computed for the selected sample: 1 failed |
| DASH-40 | `::test_the_table_grade_cuts_at_30_and_50_percent_unclassified` | the cuts moved to 31 and 60 percent: 2 failed (0.30, 0.50) |
| DASH-41 | `::test_the_run_wide_score_scales_the_nanoplot_mean_q`, `::test_the_run_wide_score_is_adjusted_for_n50_and_the_unclassified_share`, `::test_each_table_grade_is_handed_to_the_engine_as_its_pass_rate` (and `::test_the_run_wide_score_takes_the_seqkit_q20_share_first`, not broken separately) | the Q10 to Q15 slope 3 to 2: 5 failed; Excellent 95 to 90: 1 failed |
| DASH-61 | `::test_the_status_cache_at_96_samples_carries_names_not_rows` | the per-sample rows put back into the status cache: `assert 19964 <= 4096` (1,766 bytes without them) |
| REP-21 | `tests/test_api_reports.py::test_the_newest_timestamped_copy_is_the_one_served` | `_latest_match` takes the first match: the 2026-11-28 copy served |
| REP-34 | `tests/test_viewmodels_reports.py::test_the_assemblies_shown_are_what_the_pipeline_wrote_whatever_the_assembler` | the assembly card reads no record when the configuration names miniasm: 1 failed (miniasm) |

A first deliberate change for DASH-61 (the rows added without their
import) made the cache callback raise and return None, which failed the
test for another reason; it was replaced by one that adds the rows. A first
change for REP-34 (assembly disabled when the configuration names miniasm)
did not change what the card shows, because a produced record outranks the
setting; it was replaced as well. Neither is counted above.

Rows corrected in this task as documentation: DASH-33 states the Dash
Dismiss notification's new wording (ruling ledger line 219); DASH-41's
source column names the grade map inline in `_generate_alerts` (ledger
line 33); REP-39 states the attempt-number limit (ledger line 153); the
introductions of both checklists no longer say rows stay open.

## Defects found in the Dash tabs

Each was in Dash as it stood at `cf014b3` (or, where marked, introduced
and fixed within the plan) and is corrected in both interfaces; the Dash
tab receives the correction through the view model it renders from, or
directly where the fix is outside a view model.

1. **Ten wrong taxids in the built-in pathogen list**
   (`core/config/data/pathogens.yaml`, which the built-in pathogen check on
   the Dashboard and the report dialog read). *B. mallei* was listed at 615
   (*Serratia marcescens*), *B. pseudomallei* at 13373 (*B. mallei*),
   *E. coli* O157:H7 at 562 (the species), *Brucella melitensis* at 782
   (*Rickettsia prowazekii* in the shipped watchlist), *B. abortus* at 780
   (the genus *Rickettsia*), *Salmonella enterica* at 590 (the genus),
   Lassa virus at 12637 (Dengue virus in the Bioshield database), Ebolavirus
   at 11266 (*Filoviridae*, which includes Marburg), Marburgvirus at 11269
   (the pre-2023 taxid) and Variola virus at 11292 (rabies virus), all with
   their threat levels. Found by the Task 5 implementer (the first three)
   and by the controller checking the rest against the shipped watchlists
   and the database's `inspect.txt` (ledger lines 71, 74, 78). Fixed in
   `f812637`, `50b68f2`, `6e73894`;
   `tests/test_pathogen_database_taxids.py::test_a_builtin_taxid_equals_the_shipped_watchlists`,
   `::test_the_corrected_entries`, `::test_a_rabies_row_raises_no_smallpox_alert`.
2. **On a GTDB or custom database a bare taxid named another organism.**
   An Organisms row whose database taxid equals a watched entry's NCBI
   taxid opened that entry's report ("Gtdbus otherus" at 1392 opened
   *B. anthracis*, CRITICAL, with that row's 40 reads; Task 5 review,
   Critical 1); the report's built-in record was looked up by raw taxid
   (ledger line 74); an unwatched organism got an NCBI link to an
   unrelated record. Fixed by the three openings (`2299c2d`) and the
   profile guard (`e0c4e01`, `112bab4`);
   `tests/test_viewmodels_pathogen_report.py::test_on_a_gtdb_database_a_row_at_a_watched_ncbi_taxid_is_its_own`,
   `::test_on_a_gtdb_database_a_report_taxid_opens_no_builtin_record`,
   `::test_an_unwatched_organism_on_a_gtdb_database_has_no_ncbi_link`.
3. **A false watched detection on the Organisms page on GTDB.** The watched
   list compared an entry's NCBI taxid with the report's taxids with no
   profile check, so *B. anthracis* (1392) read DETECTED with an unrelated
   organism's reads (ledger line 88). Fixed in `fbb90de` (the watched list,
   the legacy loop and the watched banner);
   `tests/test_main_tab_helpers.py` (the profile tests added there).
4. **A false ALL CLEAR with no database profile loaded.** Before the
   taxid mapping exists (for example before the Preparation scan) the GTDB
   name variants were not generated, contrary to the profile's own rule
   that an unknown nomenclature narrows nothing, so a grafted select agent
   read ALL CLEAR (ledger line 91). Fixed in `b694efc`;
   `tests/test_gtdb_variants_without_profile.py::test_with_no_profile_the_grafted_select_agent_is_detected`.
5. **The Organisms page read "not detected" for what the banner
   announced.** With a GTDB profile and no mapping, the verdict found
   "Bacillus_A anthracis" through the variant tier and the watched list did
   not (ledger line 91). Fixed narrowly in `2a373af` (the genus-suffix
   bridge only; ruling ledger line 96);
   `tests/test_organisms_watched_matches_verdict.py::test_the_watched_list_finds_what_the_verdict_finds`.
6. **Attribution borrowed a colliding row's samples.** On a non-NCBI
   database `samples_for_detection` fell back to the entry's NCBI taxid,
   so a card at 12 reads was attributed to the barcode holding "Gtdbus
   otherus" (Task 5 re-review). Fixed in `f817f7e` and `fd2fbc8`
   (`counted_taxid`);
   `tests/test_attribution_profile_fallback.py::test_a_colliding_row_is_not_named_on_a_non_ncbi_database`.
   A narrower case remains (section "Known limits").
7. **The watch star downgraded ACTION REQUIRED.** The star of a watched
   card whose shown taxid is its database taxid added a custom "moderate"
   entry for the row instead of toggling the entry; the new entry took the
   row and the verdict dropped from ACTION REQUIRED to MONITORING at 600
   reads (ledger line 107). The star of an unwatched row could switch a
   select agent's entry off (ledger line 112). Fixed in `1efbe5b` and
   `d3c045f`;
   `tests/test_watched_card_controls.py::test_the_star_of_a_watched_card_toggles_its_entry`,
   `::test_on_gtdb_a_rows_star_adds_the_row_not_a_colliding_entry`.
8. **Duplicate pattern ids.** Not-detected cards without a taxid shared the
   ids `organism-view-report` and `confidence-badge` with taxid 0, the
   class that broke the Dash renderer on 2026-08-19. Fixed in `1efbe5b`
   (ids keyed by the entry);
   `tests/test_watched_card_controls.py::test_no_two_watched_cards_share_an_id`.
9. **A profile override applied in place was served stale** by the
   verdict's matching memo, which keyed on the collection's identity only
   (probe: 4005020/600 where a fresh call gave 1392/40; ledger line 107).
   Fixed in `89e9420`;
   `tests/test_gtdb_variants_without_profile.py::test_the_verdict_memo_follows_a_profile_changed_in_place`.
10. **Fork cards opened the first fork.** The three *E. coli* fork cards
    (NCBI 562) keyed View Report on the taxid, so *E. coli_F*'s card opened
    *E. coli*'s report (Task 10, ledger line 191); their Acknowledge and
    Dismiss shared one id each, so dismissing *E. coli_F* addressed the
    *E. coli* ACTION REQUIRED card's id. A watched card's Details opened
    the first fork as well (Task 5 re-review), and on the shared node
    4006000 the *B. pseudomallei* card opened *B. mallei*. Fixed in
    `332823b`, `f48dec0`, `f8a965c`;
    `tests/test_dashboard_dual_rendering.py::test_each_fork_alert_card_opens_its_own_report`,
    `::test_each_fork_card_acknowledges_and_dismisses_its_own_entry`,
    `tests/test_watched_card_details.py::test_each_fork_card_opens_its_own_entry`.
11. **The alert-card key collided on GTDB** (found in the Task 11b review,
    within the plan): a card's database node could equal another card's
    NCBI taxid, so one card's controls opened the other's report; and a
    number no shown card carried opened a watched entry by NCBI taxid on
    any database, which could open another select agent's report from an
    alarm card. Fixed in `7575d95` and `b73fb9d` (`report_key`, order-stable,
    the NCBI fallback only where the profile says NCBI);
    `tests/test_dashboard_dual_rendering.py::test_the_view_opens_the_card_its_key_names`,
    `::test_a_stale_number_opens_no_entry_on_a_gtdb_database`.
12. **"System is operating normally" when nothing was computed.** A failed
    status computation showed "No Active Alerts / System is operating
    normally". It is now one critical notice that says the alerts could not
    be computed and why (Task 4 ruling, ledger line 59);
    `tests/test_dashboard_dual_rendering.py::test_a_failed_computation_is_the_views_critical_notice`.
13. **An estimate stated as a measurement.** "Overall quality is 80%
    (target >55%)" was mapped from a word or a scaled Q; it now says
    "estimated" and names its source (a correction named in the plan);
    `tests/test_viewmodels_notices.py::test_quality_message_says_estimated`.
    "Reported" in the dialog was the time the dialog was opened; it reads
    "Report generated" (the plan's second correction);
    `tests/test_viewmodels_pathogen_report.py::test_generated_at_is_labelled_as_such`.
14. **NanoPlot statistics read twice per sample.** Under NanoPlot QC the
    sample table, the QC tab's summary and the exported report's per-sample
    QC showed a doubled Data Size and no N50 (Task 2 concern 3, ledger line
    39). Fixed in `ab40b30`;
    `tests/test_nanoplot_read_once.py::test_the_dashboard_table_shows_the_file_once`.
15. **The dialog's colour followed the threat level.** Every critical
    record was red, including a watched entry not detected and the built-in
    record of an unwatched organism; it now follows the tone decided from
    the verdict's ACTION REQUIRED hits (`85c0b31`, `01671d6`, Dash in
    `f48dec0`); `tests/test_dashboard_dual_rendering.py::test_red_only_for_the_alarm_tone`.
16. **The Reports tab.** A produced assembly dropped the low-depth
    "fragments" note; a failed assembly hid the declined targets; the alerts
    past 25 and unreadable entries were dropped without a word; the
    reads-per-batch chart numbered the kept points from 1 (the pipeline
    keeps the last 100); every attempt's decline was listed beside the
    assembly that superseded it (Task 7, REP-16, 35 to 39); the tab re-read
    and pivoted every taxpasta profile on each render (`load_taxpasta_long`,
    removed). `tests/test_reports_dual_rendering.py::test_the_corrections_reach_the_dash_tab`.
17. **A figure that was not measured read 0** (tiles and table, DASH-43,
    DASH-54); it reads "--";
    `tests/test_dashboard_dual_rendering.py::test_a_failed_load_shows_the_mark_not_zero`.

Found by the browser tests of Task 12 in the React interface and its
fixtures, not in Dash: an open Mantine dialog added a second banner
landmark (`8d8f00a`; `frontend/src/dashboard/HelpDialog.test.tsx` > "adds no
banner landmark beside the page's own while it is open"), and the run
status fixtures started their runs after their own server time, so the
catalogue's Run Time read `-1603:13:20` (`af1f160`).

Carried over unchanged and recorded: the per-sample "Low quality" alert
rule cannot fire from a grade (Task 4 concern 1); the strict xfails of
question 2.

## Corrections to statements made during the work

- **DASH-39 named the wrong Dash source** for the Sample Quality card (the
  0 to 100 alerts score instead of NanoPlot's mean read quality), which
  would have misled the quality question; corrected in Task 1's fix round
  (ledger lines 29, 30).
- **The plan's grouping of the general alerts came from an inventory
  error.** Dash groups by the engine's category under its own headings and
  marks no alert resolved; DASH-14 and DASH-17 were corrected (ruling
  ledger line 58).
- **The plan's one report route predated the three openings** (ruling
  ledger line 124); three routes were added.
- **The throughput window.** Task 3's first docstrings said Dash averages
  over 50 s; five samples of a 10 s poll are four intervals apart, 40 s
  (Task 3 review, ledger line 49).
- **The first `/reports` cache figure was measured on small profiles.**
  7 ms (Task 11a) was on profiles of 129 taxa; at 96 profiles of 3,100
  taxa the request still took 65 to 75 ms with 90 MB held, until the
  computed table was memoised (Task 11a review, ledger line 203).
- **The first-load budget had failed unseen.** `test_first_load_requests_at_scale`
  failed at `b73fb9d` before Task 12 changed anything, because the browser
  suite is not part of the default run (ruling ledger line 247).
- **The cross-check by name missed Variola**; the controller's check of
  the four unpaired entries found 11292 to be rabies virus (ledger line 78).
- **A process error.** A second implementer was dispatched for work the
  first was still doing in Task 8; both edited one test file (ledger line
  161). The files were reconciled by one of them and checked from a clean
  clone.


## Rules established

Each is in CLAUDE.md ("API and state hub") with its tests; in brief:

- One general-alerts computation per (results folder, epoch, input
  signature), shared by Dash and the API, so the engine's history advances
  once (`tests/test_viewmodels_notices.py::test_one_computation_per_epoch_whatever_the_readers`,
  `tests/test_dashboard_dual_rendering.py::test_dash_and_the_api_share_one_computation`).
- The sample table once per (results folder, epoch, sample records), the
  notices and the taxpasta table likewise memoised, each wired into both
  reset paths and the cache inventory (`tests/test_cache_inventory.py`,
  `tests/test_viewmodels_dashboard.py::test_the_table_memo_is_reset_by_both_paths`,
  `tests/test_viewmodels_notices.py::test_memo_is_reset_by_both_paths`,
  `tests/test_taxpasta_cache.py::test_a_never_readable_profile_is_read_once_per_change`).
- The throughput buffer on the server, advanced in the hub's run step with
  no file access, over a 40 s time window whatever the tick spacing
  (`tests/test_throughput_view.py::test_tick_spacings_of_1_2_and_10_seconds_give_the_same_rate`,
  `tests/test_state_hub.py::test_quiet_tick_cost_unchanged_with_throughput`).
  The Dash tile takes the same window (DASH-20).
- Report files only from the session's folder, walked from the folder's
  descriptor without following a link, with the report CSP, nosniff and
  no-store (`tests/test_api_reports.py::test_report_file_comes_from_the_sessions_folder`,
  `::test_report_key_cannot_escape_the_folder`, `::test_report_response_headers`).
  The process global `set_reports_dir` is removed.
- The Dash `/reports/<key>` route serves the folder its signed link names;
  the signed folder comes from the browser-held app-config, so a crafted
  callback POST can obtain a signed link for any folder, limited to the five
  report patterns, the trust the route had before
  (`tests/test_api_reports.py::test_dash_route_has_no_process_global`).
- `/v2` gains exactly `frame-src 'self'`
  (`tests/test_frontend_serving.py::test_v2_csp_allows_same_origin_frames_only`).
- The Pathogen Report's three openings and routes, the watched entry
  deciding the record and the tone decided in Python
  (`tests/test_api_dashboard.py::test_a_grafted_organism_opened_three_ways`).
- An alert card's `report_key`: decided in Python from (`detected_taxid`,
  `taxid`), unique across the shown cards, order-stable; a card without one
  draws no View Report, Acknowledge or Dismiss; a number no shown card
  carries opens a watched entry only when `taxids_are_ncbi()`
  (`tests/test_dashboard_dual_rendering.py::test_a_cards_key_does_not_depend_on_the_order_of_the_cards`,
  `::test_a_stale_number_opens_no_entry_on_a_gtdb_database`).

## Decisions

The rulings of the ledger, in its order, as written (62 ledger lines). They
can be reproduced with `grep -nE "Ruling( \(|:)" progress.md`.
"Pre-flight" marks the ruling made when the tasks were checked against each
other before execution.

- Pre-flight: Ruling: Task 8 updates every caller of set_reports_dir (reports_tab.py's render and app.py's route) in the same commit that removes it, so the Dash Reports tab works at every commit — the plan placed the Dash render change in Task 11 — cost if wrong: two call sites changed earlier than planned.  [ledger line 24]
- Task 2: Ruling: None for "not measured" stands (CLAUDE.md: never treat unknown as zero); when Dash renders from the view (Task 11) it shows its own "not available" mark there instead of 0, recorded as a correction — cost if wrong: a 0 operators know becomes "--".  [ledger line 35]
- Task 2: Ruling: data_changed_at is handed in by the caller, not walked per request: the hub records the time its freshness epoch last moved (O(1) in the tick, no file access) and the API passes it; Dash passes the timestamp its fingerprint Store already carries — a 61 ms walk per request, per open tab, per refetch, is the per-poll cost CLAUDE.md's cache rules exist to bound — cost if wrong: the badge dates the last detected change, as Dash's does today.  [ledger line 36]
- Task 2: Ruling: the NanoPlot double listing is fixed now, test first, in its own commit (a doubled Data Size and a missing N50 are false figures in today's Dash table) — cost if wrong: none.  [ledger line 37]
- Task 3: Ruling: the buffer keeps the samples of a fixed time window equal to Dash's (five polls of the active interval, 50 s), not a number of ticks, so the rate means the same in both interfaces whatever the hub's spacing — the brief asked for rates independent of the tick spacing and a count-based buffer is not — cost if wrong: a slower-moving rate, as Dash shows today. Sent before review.  [ledger line 43]
  (Superseded in part by the next Task 3 ruling, ledger line 50: the window is Dash's actual 40 s, four intervals between five samples, not 50 s.)
- Task 3: Ruling: the fix round takes Important 1 (publish run.status when the throughput view's state or text changes; no new event type) and Minors 1, 2, 3, 5 and 6: the window equal to Dash's actual 40 s, the rate's span floored at one active interval so a start does not inflate it (as Dash's first sample is one poll apart), a text for every number, a failure-path test and endpoint tests for normal and stalled; Minor 4 (an age up to one tick old on a tile that counts minutes) deferred — cost if wrong: a stall announced up to one tick late.  [ledger line 50]
- Task 3: Ruling: the frozen stalled age (an open client keeps "last data 2m10s" while the stall grows) is fixed in Task 9: ThroughputView gains `last_data_at` (a timestamp) and the React tile ages it with the shared age rule, as the freshness row does — an understated stall duration is the class of statement this project corrects — cost if wrong: one field.  [ledger line 55]
- Task 4: Ruling: Notice.kind is the engine's category verbatim and the group heading the text Dash renders for it, in Dash's order (pathogen, quality, then the rest as Dash appends them), so the grouping is Dash's and not a new one; the checklist's DASH-14 and DASH-17 are corrected to what Dash does — the plan's three kinds came from an inventory error — cost if wrong: none.  [ledger line 58]
- Task 4: Ruling: concern 4 stands as a correction ("operating normally" when nothing was computed is a result not earned); concern 1 is recorded as a carried-over dead rule for the owner; concern 5: Notice.at is labelled as the time the list was computed, not when an alert was first raised — cost if wrong: none.  [ledger line 59]
- Task 4: Ruling: Minors 1 to 4 and 6 are fixed now, and 5 is a docstring line, so the memo is right before Task 6 connects the API and the hub; 7 is recorded for Task 11 and the note — cost if wrong: none.  [ledger line 64]
- Task 5: Ruling: the reference file is corrected now, in its own commit, test first: B. mallei 13373, B. pseudomallei 28450, E. coli O157:H7 83334; and a test cross-checks every pathogens.yaml entry whose name appears in a shipped watchlist against that watchlist's NCBI taxid, so a mismatch cannot ship again; any further mismatch it finds is reported, not silently changed — a false or misnamed biothreat alert is the most serious class of defect for this tool and the correct NCBI taxids are not in doubt — cost if wrong: species-level E. coli no longer raises the built-in STEC alert (correct: the species is not STEC).  [ledger line 72]
- Task 5: Ruling: differences (1) and (2) stand as corrections (the entry the operator opened, by its own identity; CLAUDE.md "One alert per watchlist ENTRY"). The extra fields stand. The NCBI link for an unwatched organism on a non-NCBI or grafted node: shown only when the database profile says taxids are NCBI and the taxid is not known to be a grafted node (use what database_indexer records; if it cannot tell, no link) — CLAUDE.md "never emits a link to a wrong or nonexistent record" — cost if wrong: some unwatched organisms lose an NCBI link. The report route's gate may use the cached Organisms view (Task 6's test becomes "makes no uncached load").  [ledger line 73]
- Task 5: Ruling: the six are aligned to the shipped watchlists' taxids (one source within the product; the viruses confirmed by the local database, 782 by the shipped watchlist's own Rickettsia prowazekii entry) in one more data commit, with the strict xfails becoming passing tests — the same reasoning as the first three — cost if wrong: if a watchlist's taxid is itself wrong, the built-in list now repeats it; the cross-check makes the two agree and is the place to fix both.  [ledger line 75]
- Task 5: Ruling: the dialog's built-in record lookup takes the same guard as the alert path (a raw taxid is trusted only when the database profile says taxids are NCBI), test first — cost if wrong: on a GTDB database an unwatched organism's dialog no longer shows a built-in pathogen record (correct: its taxid is not an NCBI taxid).  [ledger line 76]
- Task 5: Ruling: Variola aligned to the watchlist (3431487, Orthopoxvirus variola), and the cross-check also matches a watchlist entry by its names_alt and common_name, so an entry that names the same organism differently is checked — same reasoning as the other nine — cost if wrong: none.  [ledger line 79]
- Task 5: Ruling: the request names how the dialog was opened: `opened_from` "alert" (the taxid is a card's attribution_taxid, taxid or detected_taxid, or a watched entry's) or "organism" (the taxid is a report row's taxid, a database taxid); from an organism row the taxid reaches a watched entry only as its db_taxid, or as its NCBI taxid when DatabaseProfile.taxids_are_ncbi; otherwise it is the row's own, unwatched report. Dash's two click paths already know which they are, so Dash passes it in Task 11. A correction of today's Dash — the same NCBI-versus-database-taxid hazard CLAUDE.md names for attribution — cost if wrong: on a GTDB database whose watched entry has no db_taxid resolved, its Organisms row opens the unwatched report (it still opens, without the entry's tier).  [ledger line 82]
- Task 5: Ruling: reads, abundance and samples come from the card's attribution_taxid when opened from an alert, and from the row's own taxid when opened from an organism row; the db_taxid is tried before the NCBI taxid unless the profile says NCBI — the dialog must equal the card — cost if wrong: none.  [ledger line 83]
- Task 5: Ruling: the watched entry decides the threat level, BSL, recommended action, category and notes (the card shows the entry's, and alerting follows the entry); the built-in record fills only fields the entry lacks; the agreement test compares the tier — a correction (the dialog showed the built-in tier) — cost if wrong: the dialog shows the operator's tier where the built-in list says otherwise.  [ledger line 84]
- Task 5: Ruling: the gate may read the cached Organisms view for the organism path (as ruled before); the alert path's gate reads only the hub's cards and the watchlist manager; the sample name is still checked against the hub's list before any loader (the constraint's purpose); minors in this round: the gate inside the try, a NaN % made JSON-safe; deferred: CLAUDE.md wording (Task 13), older virus names (owner), epochs (Task 6 one snapshot), private imports — cost if wrong: none.  [ledger line 85]
- Task 5: Ruling: fixed in this task in its own commit, test first: steps 2 and 3 (and the legacy-watchlist loop below them) use a raw taxid only when DatabaseProfile.taxids_are_ncbi; then the implementer measures whether the watched list and the verdict agree on a GTDB tree with a "Bacillus_A anthracis" row and no mapping; if the Organisms page then reads not detected where the verdict detects, it reports and stops for a ruling — the same rule as the verdict path (CLAUDE.md "One database profile, two axes") — cost if wrong: on a GTDB database without a taxid mapping a watched card may read not detected where it borrowed a colliding row before.  [ledger line 89]
- Task 5: Ruling: (b) no collection means the nomenclature is unknown, so variants are generated: fixed in both copies (watchlist_manager and pathogen_database), test first through gather_verdict on the no-profile tree (ACTION_REQUIRED), own commit — CLAUDE.md's rule, and the only bridge on an unindexed GTDB database — cost if wrong: CPU on an NCBI database before its profile is known (measured elsewhere at a few ms per 2000 names).  [ledger line 92]
- Task 5: Ruling: (a) the Organisms watched list's name step uses the verdict's matcher (the manager's entry index with the same GTDB flag) so the two agree by construction; an agreement test asserts the watched list's detected set equals the verdict's detected entries on NCBI, GTDB and no-profile trees; own commit — a page must never say not detected for what the banner announces — cost if wrong: the Organisms page's watched matching becomes as broad as the verdict's (variant and fuzzy tiers above the alert floor).  [ledger line 93]
- Task 5: Ruling: (a) is done narrowly: the uncommitted adoption is reverted (from the saved diff), and the Organisms watched list's name step gains only the missing bridge, the entry name's GTDB genus-suffix forms from the one existing variant definition (the one the verdict's index uses), gated on loaded_database_generates_gtdb_variants(); the agreement test covers the cases that agreed plus the grafted one — the Organisms page must not say not detected for what the banner announces, and the genus and species semantics of the page are not changed inside a migration task — cost if wrong: the two surfaces can still differ on genus entries (the page's semantics, unchanged).  [ledger line 96]
- Task 5: Ruling: root cause: on a database whose taxids are not NCBI's, several places use the entry's NCBI taxid as a stand-in report taxid. Fix: "which report row a watched entry counts" is decided once, by the Organisms watched matching (main_tab_helpers), and carried as the card's `counted_taxid` (None when not detected; never the NCBI taxid as a stand-in on a non-NCBI database); the watched mask in organisms.py hides exactly the counted rows; the dialog gets a third opening, `opened_from="watched"` with the entry's identity, reading the counted row and the entry; from a row, a counted row opens its entry's report; an alert opening without a card uses the same decision; `samples_for_detection` falls back to the NCBI taxid only on an NCBI-profile database; the GTDB bridge uses the full name's genus-suffix forms, never truncated — one decision for every surface, CLAUDE.md "Per-sample attribution has one resolver" — cost if wrong: on a mapping-less GTDB database the banner's attribution may name fewer samples (it no longer borrows a colliding row's).  [ledger line 100]
- Task 5: Ruling: minors taken in round 2: the fixture patches both profile readers (now one function), the memo key gains the variant flag (a stale match after a collection loads), a defaulted entry action counts as absent; deferred: the banner mask union — cost if wrong: none.  [ledger line 101]
- Task 5: Ruling: the defaulted-action minor is reverted: the dialog shows the entry's action as the alert card does, because the round-1 ruling is that the dialog equals the card and the card is Phase 2's parity with Dash — cost if wrong: an entry with no action of its own shows the generic default in both places, not the built-in specific one (an owner question, carried).  [ledger line 104]
- Task 5: Ruling: round 3: (1) every watched card carries its entry's identity key (`entry_key`, the manager key `_identity_key` stores it under) and the "watched" opening and the Dash watch star address the entry by that key; (2) the star on a watched card toggles that entry and never adds one; on an unwatched row it adds one, as now; (3) a card's pattern ids use the entry key when it has no taxid, so no two cards share an id; (4) the verdict memo keys on the profile's two flags as the pathogen memo now does — the star defect downgrades a select-agent alarm on a click and the duplicate ids break the page — cost if wrong: none.  [ledger line 108]
- Task 5: Ruling: WatchedRowView.taxid nullable stands: v1 has not left this local branch, and a required number that names a wrong row is the defect; recorded in the API reference in Task 13 — cost if wrong: an external client of an unreleased API would break.  [ledger line 109]
- Task 5: Ruling: the row star toggles an existing entry only when that row is the entry's own database node (its db_taxid) or, on an NCBI-profile database, its NCBI taxid; otherwise it adds an entry for the row; test first on GTDB (B. anthracis stays enabled, a new entry for the row) and NCBI (unchanged) — the same taxid rule as everywhere else — cost if wrong: on a GTDB database a disabled entry is re-enabled from its watched card, not from an unrelated row.  [ledger line 113]
- Task 5: Ruling: round 4 goes to a fresh implementer (opus, the most capable model the user allows for subagents): the Dash Details of a watched card is answered by gather_pathogen_report(opened_from="watched", the entry key) and the dialog is rendered from that view (the one decision), with a test driving handle_view_report with an entry: id for the grafted card (with and without a mapping, gtdb and none) and for the three forks; this brings Task 11's wiring forward for this one path only — the view model is already right and Dash's second resolver is what failed — cost if wrong: Task 11 adapts to an already-wired path.  [ledger line 118]
- Task 6: Ruling: the report has three routes, one per opening, all additive: GET /alerts/{taxid}/report?sample= (opened_from "alert"), GET /organisms/{taxid}/report?sample= (a report row's taxid, "organism"), GET /watched/{entry_key}/report?sample= ("watched"); sample optional (the aggregate). The plan's one route predates opened_from — cost if wrong: two more paths in the schema.  [ledger line 124]
- Task 6: Ruling: the taxid gate's test is split by opening: the alert route calls no loader for an unknown taxid; the organism and watched routes make no uncached load (they read the cached Organisms view, as ruled in Task 5). /run/notices serialises the groups only (each notice once). The sample-table memo (results dir realpath, epoch, sample list; bounded; both reset paths; the cache-inventory fence) lives in viewmodels/dashboard.py and serves /dashboard/samples — cost if wrong: none.  [ledger line 125]
- Task 6: question: /run/notices is 33,988 bytes at 96 samples x 129 watched hits against the 16,000 budget (131 notices: 129 pathogen notices that repeat the alert panel cards, about 260 bytes each; the messages alone about 20 kB); the other two budgets hold (/dashboard/samples 30,634 of 64,000; report 9,561 of 32,000). Ruling: (b): the pathogen group is capped in the view model (NoticeList) at ALERT_PANEL_CARD_CAP (30), in threat order, with the hidden count carried as data and stated ("and N more", the words from Dash's alert panel), other groups uncapped; a parity row in docs/parity/dashboard.md (React lists at most 30 pathogen notices; Dash takes the same cap in Task 11) — CLAUDE.md "Caps hide cards, never state" (the verdict banner stays uncapped and names every detection) — cost if wrong: the general alerts list names at most 30 pathogens where Dash today names all; the banner and the alert panel are unchanged.  [ledger line 127]
- Task 6: Ruling: Task 7 (or whichever task first adds a model) splits api/models.py by page before adding to it — the 800-line limit is a project gate — cost if wrong: none.  [ledger line 129]
- Task 6: Ruling: fix round 1 takes the Important and three minors (the error report's taxid null with the entry key in its own field; _log_failure under a lock; the budget test pins the threat order) — cost if wrong: none.  [ledger line 132]
- Task 6: Ruling: the nullable report fields stand: the report schema was added by this task (absent at 332823b) and has not left this branch, so nothing published is retyped — cost if wrong: none.  [ledger line 137]
- Task 7: Ruling: (1) to (4) accepted. (5) both become corrections in the view, before the review: a failed state still carries its declined targets (a decline is a result, CLAUDE.md Stage 2), and the alerts past 25 are counted and stated ("Caps hide cards, never state"); parity rows record both; Dash takes them in Task 11 — cost if wrong: none.  [ledger line 141]
- Task 7: Ruling: fix round 1 takes the Important and minors 1, 2, 4, 5, 6 and 7: (7) because a produced assembly must never lose its "fragments" note: when a block's own attempt cannot be identified, the note is kept if any decision record for that target carries the override; (6) an unknown decision or reason is stated as an unrecognised record with its reason_text if present, never dropped; (4) the oracle pairs each Dash text with its field and compares bools — cost if wrong: an override note may show on a block built from a later non-override attempt (states "fragments" where it may not apply; the safe direction).  [ledger line 144]
- Task 7: Ruling: per target, only the latest attempt's decision is listed (by the record's `attempt`); a target with a produced assembly lists no decline; records without an attempt number are all kept (cannot be ordered); the override rule of minor 7 is unchanged — CLAUDE.md "Assembly in real time": each attempt is built from a superset of the last, so a newer result supersedes the previous one — cost if wrong: an earlier decline of a target is no longer shown once a later attempt exists.  [ledger line 148]
- Task 8: question: the Flask GET /reports/<key> carries no app-config. Ruling: the Dash Reports tab's links always carry the folder its render resolved, signed (?dir=<base64url>&sig=<HMAC-SHA256 under a per-process random key>, verified with hmac.compare_digest before use), with or without a session; the Dash route serves exactly that folder through resolve_report_path's containment; the API's /reports/files/{key} serves the session snapshot's folder (React). Nothing is stored per render. The implementer's default (session folder for Dash with a session) would serve tab A's link from tab B's folder, last writer wins, which is the defect being removed — cost if wrong: a Dash link from before a server restart answers 404 with a sentence (the key is per process).  [ledger line 155]
- Task 8: Ruling: before the review, the Dash route uses the signed folder link in both modes (the ruling sent earlier); the timing-dependent notices test is made deterministic (events, not sleeps) in the same round — a flaky gate is a gate nobody trusts — cost if wrong: none.  [ledger line 158]
- Task 8: EDIT COLLISION (controller's error): p3b-task8-impl had in fact started on the flaky tests when p3b-task8-flaky was dispatched; both edited tests/test_viewmodels_notices.py (task8-impl's script wrote its three rewritten tests over the other's edit; untracked helper tests/memo_handshakes.py). task8-impl had also retitled ae19410 as 0713af5 (same content). Ruling: p3b-task8-flaky owns (a) and (b) and both files, reconciles to one coherent version and decides on the helper; p3b-task8-impl stops and reverts nothing. Lesson: never hand a task's remaining work to a second agent while the first may still be working; ask the first and wait, or stop it first.  [ledger line 161]
- Task 8: Ruling: fix round 1 takes the Important and the minors on the folder descriptor (open the folder once with O_NOFOLLOW from its resolved path and walk from that descriptor), nosniff on the API's 404, a deterministic close on disconnect (the generator closes its handle in finally), and detect_reports' unsigned URLs (removed or None, so no consumer can ship a dead link); deferred: the trust note (Task 13 documentation) and the log throttle — cost if wrong: none.  [ledger line 165]
- Task 9: Ruling: (1) the view sends the waiting sentence with the time it stops applying (`waiting_until`, epoch seconds, decided in Python from the same cut-off), and React drops it after that time on the server clock; (2) the run view on /run/status carries `started_at`, `ended_at` and the previous run's fixed duration, and React ages them with Dash's duration rule reproduced once in TypeScript against a Python-written case file (`rules.duration_label.json`, as the age rule), filling DASH-05 and DASH-19; (3) measure /dashboard and /run/notices warm at 96 samples: if each answers in under 5 ms keep run.status invalidating them, else run.status invalidates only /run/notices (memoised per epoch) and the report says which; (4) to (6) accepted — the same "a state that changes with time alone never reaches the hub" rule: Python decides, the browser compares a clock — cost if wrong: a third shared browser rule.  [ledger line 173]
- Task 9: Ruling: fix round 1 takes the Important (format_age_seconds into the duration case file, reproduced in duration.ts, used by the tile; DASH-20 back to ported) and the server-clock minor (/run/status carries server_time, additive, so the shell's own query gives the clock), the test title and stable notice keys; the unparseable start time stays a correction (Python sends null, React shows nothing; Dash's "0m 00s" claims a time it did not measure; parity row note); the catalogue is Task 12 — cost if wrong: none.  [ledger line 177]
- Task 10: Ruling: the dialog's URL parameter names the opening: `report=alert:<taxid>`, `report=organism:<taxid>`, `report=watched:<entry_key>` (kept as literal text by the router's own parse, as `sample` is), each calling its own route from Task 6; a malformed value opens nothing and leaves the page usable. The brief's "opens from an alert card and from an organism card with the same report" is read as: an alert card and the watched card of the same entry show the same report (the entry decides; reads from the row each counted), and an unwatched organism row opens its own report — the openings ruled in Task 5 — cost if wrong: none.  [ledger line 183]
- Task 10: Ruling: (1) the report's tone is decided in Python (`PathogenReportView.tone`): "alarm" only for a watched entry detected at or above its alert threshold (the case the banner calls ACTION REQUIRED), "warning" for a watched entry detected below it, "neutral" otherwise (not detected, unwatched, error); the threat level stays in words; React maps tone to colour (red only for alarm), Dash adopts it in Task 11 — the reserved-colour rule (red only for ACTION REQUIRED and watched organisms that are detected) — cost if wrong: a not-detected critical entry's dialog is no longer red. (3) a test pins the help's colour words to VERDICT_TONE for each state it names — cost if wrong: none.  [ledger line 186]
- Task 10: Ruling: alarm means the entry is one of the detections that put the verdict in ACTION REQUIRED, decided by the classification select_verdict already uses (no second rule), keyed by (taxid, db_taxid) from the verdict's own hits, never from the capped card list; warning for every other watched detection (MONITORING tier above threshold, and sub-threshold); neutral otherwise; the alert opening keeps a card with no attribution_taxid; print rules scoped to an open dialog; minors taken: the forks test from the alert side, a parity note for "Export menu", the close animation — the dialog's colour must agree with the banner and the card — cost if wrong: none.  [ledger line 189]
- Task 11: Ruling: split in two sequential dispatches, each reviewed: 11a the React Reports page (frontend only, plus words and parity rows); 11b Dash renders the Dashboard, the report dialog (every path) and the Reports tab from the view models, with the dual-rendering tests — the task spans two codebases and about twelve carried items; one review over both would be too wide — cost if wrong: one more review.  [ledger line 195]
- Task 11a: Ruling: (1) run.status also invalidates the reports query (the run's end, when MultiQC and the Nextflow reports are written, is a run.status), after measuring /reports warm at 96 samples (if over 5 ms, say so and keep it anyway: a report written at run end must appear); the hub's watched folders are not changed here (it would change the fingerprint walk for every page; recorded for the owner); (2) rows where React's colour differs from Dash's are "ported with correction"; (5) a fixture and a test for failed tasks beside a produced assembly — cost if wrong: one refetch per run.status tick on an open Reports page.  [ledger line 199]
- Task 11a: Ruling: cache the taxpasta load on the profiles' (path, mtime_ns, size) before the review (test first: two requests in one state parse once, a changed profile parses again; both reset paths and tests/test_cache_inventory.py; bounded), and re-measure /reports warm at 96 — a 131 ms request per tick per open page is the class of cost the per-poll invariants exist to bound — cost if wrong: one more inventoried cache.  [ledger line 201]
- Task 11a: Ruling: fix round 1: memoise the folder's computed taxpasta view (the pivot and its top-N) on the folder key, and keep per profile only what that computation needs (or drop the row cache if the view memo makes it unnecessary), so memory is near the table's size; re-measure at 96 x 3,100 (warm /reports and memory); minors taken: document the budget and make an over-budget folder still answer from its view memo, ReadTrend's aspect, the depth-bar tone decided in Python (sent as data), the jsdom warning, a renamed-folder test; deferred: the realpath vs stem note, the uncapped declines (as Dash) — cost if wrong: none.  [ledger line 204]
- Task 11b: Ruling: DASH-20 throughput rate over the view's 40 s window accepted as a correction — one definition for Dash and React; the five-tick window depended on the cadence (50 s active, 5 min idle) — cost if wrong: the Dash tile's rate reads differently from before at the idle cadence.  [ledger line 212]
- Task 11b: Ruling: DASH-67 a click on a card no longer shown opens the dialog with the API's 404 sentence on all three paths, accepted as a correction — the old fallback could show the built-in record of another organism (the fork defect) or nothing — cost if wrong: one sentence where an operator expected a report.  [ledger line 213]
- Task 11b: Ruling: concern 3 dead code is removed before review (build_report_payload and helpers, _get_idle_alerts/_get_error_alerts/_get_alerts_badge_color, create_alerts_list's unused grouping, load_taxpasta_long, the status cache's per-tick _samples_data); tests that pin only removed code are deleted or moved to the view — no back-compatibility shims; per-tick work no screen reads — cost if wrong: test edits to review.  [ledger line 214]
- Task 11b: Ruling: concern 5 fork cards' Acknowledge and Dismiss ids and keys move to attribution_taxid before review — dismissing E. coli_F must not hide the E. coli ACTION REQUIRED card — cost if wrong: a small change outside View Report.  [ledger line 215]
- Task 11b: Ruling: concern 4 (two sample-table builds per epoch), 6 (export keeps its own alert computation and engine history), 7 (non-permission taxpasta failure remembered until a profile's metadata changes; a write changes mtime) accepted and noted for Task 13 docs — cost if wrong: one extra table build per epoch.  [ledger line 216]
- Task 11b: Ruling: the Dismiss notification now names the organism (was "Alert for TaxID 562 dismissed") accepted as a direct consequence of the fork id fix — with three cards on 562 the old sentence did not say which was dismissed — cost if wrong: one changed toast sentence; checklist row to mark in Task 13 if not already.  [ledger line 219]
- Task 11b: Ruling: re-review M1 (report_key depends on card order; a re-sort can move a number to another card) re-graded Important and taken into round 2 — the effect is the same as I1, another select agent's report opened from an alarm card; the fix is small (candidates detected_taxid, taxid; first one no other shown card lists) — cost if wrong: one more fix round.  [ledger line 233]
- Task 12: Ruling: test_first_load_requests_at_scale MAX_ROUTES 6 -> 8 accepted — the Dashboard reads 8 routes since Task 9; the e2e suite is not in the default run, so the failure at BASE went unseen — cost if wrong: a first-load budget raised by 2 requests; Task 13 states the number.  [ledger line 247]
- Task 12: Ruling: the payload test reads sizes from resource timing after one unexplained response.body() failure in four runs — reviewer to judge whether resource timing measures the same quantity — cost if wrong: a budget test that measures less than it claims.  [ledger line 248]
- Task 12: Ruling: review minor 4 (DOM count after a 1500 ms sleep can undercount a late render) re-graded Important and taken into round 1 — a budget test that can undercount passes more easily than it should — cost if wrong: a few lines of wait.  [ledger line 253]

## Deferred findings

Every line of the ledger marked `minor (deferred` (35) and the one line
deferred to the final review, grouped by task, as written. They can be
reproduced with `grep -nE "minor \(deferred|deferred to final review"
progress.md`.

Fixed in this task, as documentation (the code changes are comments,
docstrings and checklist text):

- Task 1, ledger line 33: DASH-41's source column now names the grade map
  inline in `_generate_alerts`; DASH-61 has its own test.
- Task 3, ledger line 56: the `_observe_throughput` docstring is rewrapped.
- Task 7, ledger line 153 (first part): REP-39 states the attempt-number
  limit (the ordering itself is unchanged).
- Task 8, ledger line 170 (the trust note): stated in CLAUDE.md and above.
- Task 11b, ledger line 223: `scripts/code_size_baseline.json` no longer
  lists `create_alerts_list` (done in `b73fb9d`; checked here).
- Task 11b, ledger line 224: the tone comment sits above the tone
  constants.
- Task 11b, ledger lines 229 and 217: CLAUDE.md no longer names
  `build_detection_meta`; three other removed or renamed names it held
  (`_assembly_coverage`, `_assembly_failed_tasks`, `_is_real_ncbi_taxid`)
  are corrected, and the taxpasta memo paragraph names the ctime and the
  kept failed build.
- Task 11b, ledger line 235 (first part): the `GET /alerts/{taxid}/report`
  docstring states the `report_key` rule; `docs/api/openapi-v1.json` and
  `frontend/src/api/schema.d.ts` regenerated (descriptions only).
- Task 12, ledger line 256: the comment of the cookie assertion says the
  meaningful part is a browser property.

The rest are open:

### Task 1

- Task 1: minor (deferred): DASH-41 cites _estimate_pass_rate_from_quality for the grade map, which is inline in _generate_alerts (that function clamps the run-wide score); DASH-61's cited test not checked.  [ledger line 33]

### Task 2

- Task 2: minor (deferred): the oracle does not compare title, message, quality.level, waiting, data_changed_at, display_name, negative_control, has_output, and the numbers bases, n50, match_rate (texts compared); the report-file check now also runs before the load for samples marked without output (a stat or glob).  [ledger line 48]

### Task 3

- Task 3: minor (deferred): the _observe_throughput docstring wraps awkwardly.  [ledger line 56]

### Task 4

- Task 4: minor (deferred): alert_engine.get_alert_summary iterates the history without the new lock (benign: the list is replaced or extended, not mutated mid-iteration); a BaseException such as Ctrl-C could leave one stale per-key lock entry.  [ledger line 69]

### Task 5

- Task 5: minor (deferred): the banner's watched mask is a union of the exact and the variant row.  [ledger line 105]
- Task 5: minor (deferred): _gtdb_forms repeats the name normaliser's form loop for names of three or more words.  [ledger line 110]
- Task 5: minor (deferred): a snapshot without manager_key gives entry_key None, so that card falls back to the old taxid ids and row star for one hydration cycle.  [ledger line 116]
- Task 5: minor (deferred, owner): on GTDB without a mapping, switching B. anthracis off and then starring its row (4005020) adds a moderate "Bacillus_A anthracis" entry, and the verdict then reads MONITORING at 600 (the operator's own click on an unwatched row).  [ledger line 117]
- Task 5: minor (deferred): dashboard_render.py's not_watched branches unreachable and untested until Task 11; the error dialog states the manager key as the taxid ("TaxID 4000553" for E. coli_F, a pseudo key for a name-only entry); until Task 11 the alert-card dialog (Dash's old path, built-in tier) and the watched dialog (the view) for one entry can show different threat levels and categories.  [ledger line 122]

### Task 6

- Task 6: minor (deferred): the overflow sentence's "watched organisms" where a notice may come from the built-in list (owner wording); clear_all_loader_caches at the 80-line limit (the next cache splits it); local times without a zone (as Dash).  [ledger line 133]

### Task 7

- Task 7: minor (deferred): the Dash builders' duplicated logic (taxpasta pivot, KPI lists, assembly precedence) until Task 11.  [ledger line 145]
- Task 7: minor (deferred): attempt numbers restart at 1 in each run, so after a real-time Continue an old run's attempt 5 decline outranks the new run's records and shows the old depth (order by (measured_at, attempt), or a note in REP-39; Task 13); a session of 50 with a trend of 100 shows "of 100" beside a Batches tile of 50, and a trend above 2,000 states only the cap (inputs the pipeline does not write); a non-list alert value is treated as no alerts with 0 counted unreadable.  [ledger line 153]

### Task 8

- Task 8: minor (deferred): a dir with extra '=' padding decodes to the same folder and verifies (harmless); the 404s carry nosniff but not the report CSP (they serve no report content); the trust note for the signed folder (Task 13); an escaping link logs a WARNING per request (pre-existing).  [ledger line 170]

### Task 9

- Task 9: minor (deferred): the notice key level|message is safe only while the engine deduplicates by message text; the DOM count and the per-run.status refetch cost measured in jsdom and TestClient, not in a browser (Task 12 e2e).  [ledger line 182]

### Task 10

- Task 10: minor (deferred): the negative-control-only tone case not traced separately by the re-review; print verified through jsdom and CSS only (Task 12 in a browser).  [ledger line 194]

### Task 11a

- Task 11a: minor (deferred): a profile rewritten with the same mtime, size and inode would be missed (write-once profiles); the depth threshold defined twice until 11b. Carried to 11b: a never-readable profile makes the table recompute on every call (about 0.85 s per request, on every run.status per open Reports page): remember a failed build under its key; Dash's reports_tab calls the uncached load_taxpasta_long; Dash's _declined_rows' own threshold; keep the 20 Dash literals in reports_helpers.py that reports/words.ts cites.  [ledger line 209]

### Task 11b

- Task 11b: minor (deferred): a failed alert-panel build turns a shown card's click into the not-shown sentence (dashboard_tab.py:205-220, logged at DEBUG).  [ledger line 221]
- Task 11b: minor (deferred): update_dashboard_metrics calls gather_dashboard every interval tick with no redundant-tick gate, computes and discards gather_quality; prev_cache State unused (dashboard_tab.py:493-507).  [ledger line 222]
- Task 11b: minor (deferred): scripts/code_size_baseline.json:41 still lists create_alerts_list.  [ledger line 223]
- Task 11b: minor (deferred): misplaced tone comment above NOT_SHOWN in viewmodels/pathogen_report.py:145.  [ledger line 224]
- Task 11b: minor (deferred): over-indented WatchedSpeciesAlert id dict continuation, pathogen_alert.py:509-510.  [ledger line 225]
- Task 11b: minor (deferred): no dual test for a manifest-failed sample; Dash builds table samples with has_output=True while the API uses the hub's flag (dashboard_tab.py:107-115) — possible label difference unstated.  [ledger line 226]
- Task 11b: minor (deferred): test_dash_reads_the_one_definition passes when a name is simply absent.  [ledger line 227]
- Task 11b: minor (deferred): test_report_build_error_still_opens_with_message now exercises the not-shown path.  [ledger line 228]
- Task 11b: minor (deferred): CLAUDE.md:2486 names build_detection_meta (Task 13).  [ledger line 229]
- Task 11b: minor (deferred): audit line logs "(card 263)" without the NCBI taxid (re-review M2).  [ledger line 234]
- Task 11b: minor (deferred): GET /alerts/{taxid}/report docstring out of date (api/dashboard.py:208); the NOT_SHOWN wording says "taxid"/"watched entry" in the Acknowledge/Dismiss notification (M3).  [ledger line 235]
- Task 11b: minor (deferred): Dash draws id-taxid-0 controls for a card without a key; React draws none (M4).  [ledger line 236]
- Task 11b: deferred to final review (pre-existing, out of scope): samples_for_detection's NCBI-taxid fallback on a db-keyed map can give a card another organism's samples on a database whose taxids are not NCBI.  [ledger line 237]
- Task 11b: minor (deferred): a card can lose its key when another card lists its detected_taxid and its second candidate (alerts.py:262-264) — no wrong open, only no View Report.  [ledger line 241]
- Task 11b: minor (deferred): no direct test that every card on an NCBI-profile panel has a key; test_taxid_none_gives_buttons_a_usable_id's all(...) is vacuous when no ids exist.  [ledger line 242]

### Task 12

- Task 12: minor (deferred): the report CSP check is startswith("sandbox allow-scripts;") only (test_v2_reports.py:1629); the full header is pinned by Task 8's test_report_response_headers.  [ledger line 254]
- Task 12: minor (deferred): three page-wide catalogue tests raised 30 s -> 90 s, one measured 31 s; catalogue render cost grows with entries.  [ledger line 255]
- Task 12: minor (deferred): the cookie-still-present assertion is trivially true; the comment should say the meaningful part is a browser property (test_v2_reports.py:1640).  [ledger line 256]
- Task 12: minor (deferred): `assert r.failure != "csp"` in _assert_probe_refused is dead (Playwright failure strings are net::ERR_*), and its comment overstates what it proves.  [ledger line 261]
- Task 12: minor (deferred): the DOM-budget wait hard-codes 25 rows (coupled to DEFAULT_PAGE_SIZE).  [ledger line 262]

## Fixes after the whole-branch review (2026-11-29)

The whole-branch review asked for six fixes before merge; each was made
test first (the failing run before the fix is in the fix report).

- **C1, a regression on this branch** (`cb36569`). The Organisms watched
  cards read the database profile from the process's taxid mapping
  collection, which is None in Dash's background worker and in the main
  process before a collection loads, and their name step tried the entry's
  own name only. A row "Candidozyma auris" (40 reads) against the shipped
  entry "Candida auris", whose `names_alt` holds that name, read NOT
  DETECTED while the verdict put it above threshold. The gate that bumps
  `main-results-due` now carries the main process's flags
  (`loaded_database_flags`) to the worker, and the name step tries the
  entry's name and `names_alt` in the verdict matcher's normalised form,
  a row whose form is an active entry's own name staying with that entry.
  The API's Organisms page had the same name-step gap through the shared
  helper and is fixed by the same change.
- **I2** (`f14f463`). A failed alert-panel build keeps the identity sets of
  the verdict's hits (`failed_alert_panel`), so the Pathogen Report of an
  ACTION REQUIRED entry keeps its alarm tone; an alert click while the panel
  could not be built is an error report naming the failure, not the
  not-shown sentence (ledger line 221).
- **I3** (`3c87eb0`). The Review Focus 1 pin opens alert cards by
  `report_key`; a deliberate break of the card path fails it and passed the
  old pin.
- **M1** (`a5373ab`). A rate not yet measured reads "--- reads/min", not
  "0 reads/min".
- **M2** (`4ae9fef`). Dash's two Dashboard tiles skip an idle interval tick
  through the render memo and compute no quality card.
- **I1** (`15cc961`). The embedded MultiQC frame is keyed on the response's
  `results_dir` and `epoch`, so it is loaded again after a folder switch or
  a new run. During a run whose folder already holds a MultiQC report (a
  Continue) the frame is loaded again on every epoch. Superseded by the
  re-review fixes below.

## Fixes after the re-review (2026-11-29)

The re-review of the fix wave (`final-rereview.md`) left two halves open;
each was fixed test first (RED and GREEN in `residual-fix-report.md`).

- **I1, second half, and the re-review's new issue 1.** The frame is keyed
  on `results_dir` and the MultiQC file's `content_stamp` (mtime in ns,
  size and inode, decided in Python and sent on each produced report
  entry), not on the epoch. A rewrite of `multiqc_report.html` with no
  other change, which leaves the epoch where it was, now loads the frame
  again; a change elsewhere in the results no longer does (no re-download,
  the reader keeps the place). The Dash Reports tab had the first half of
  the same defect (its `src` was the same before and after a rewrite) and
  now carries the stamp in the `src`; it never had the second: Dash keeps
  the frame element across a render with the same structure, and an
  unchanged `src` is not loaded again (checked in Chromium on a minimal
  Dash app, not on the Reports tab itself). In Chromium against a live
  server, the React frame kept its element and was not downloaded again
  across a results change, and loaded the rewritten report at the run's
  end (`test_multiqc_frame_follows_its_file_not_the_results`, which fails
  on the epoch key).
- **I2, the Dash half.** `_dash_alert_panel` let a failure of the
  per-sample attribution raise, and the dialog was then read against an
  empty panel: under ACTION REQUIRED the *F. tularensis* dialog read amber
  from the alert card and from the organism card, and nothing named the
  failure. Dash now does what `gather_alert_panel` does: the cards are built
  without samples and `error` names the failure, with the identity sets
  intact. Dash states the error above the cards, as React does, and a
  Pathogen Report whose own read of the per-sample counts fails says so in
  its notes, in Dash and the API alike.
- **Minors.** Dash's Organisms gate bumps `main-results-due` on an idle
  tick when `loaded_database_flags()` differs from the flags the page was
  built with, so a change of profile alone reaches a quiet page; the
  comment on the Dashboard tiles' backstop states the repair bound as the
  render memo's TTL (120 s), not one poll.

## Known limits

- **Two sample-table builds per epoch.** Dash's sample records carry
  `has_output=True` and no unreadable count, the API's the hub's, so the
  memo keys differ: about 136 ms at 96 samples each (Task 11b concern 4,
  ruling ledger line 216). Whether a manifest-failed sample's label differs
  between the two is not tested (ledger line 226).
- **The export keeps its own alert computation** and appends to the
  engine's history, which no screen reads (Task 11b concern 6).
- **A taxpasta read failure that is not a change of permissions is
  remembered** until a profile of the folder changes (Task 11b concern 7).
- **DOM headroom at 96 samples is 152 elements** (2,848 of 3,000 with the
  dialog closed): one more always-drawn element per alert card uses 30 of
  them, one per table row 25.
- **3 requests per `run.status`** on the Dashboard, up to once per hub tick
  per open tab during a run; **the first-load budget is now 8 routes**
  (ruling ledger line 247).
- **REP-39:** attempt numbers restart at 1 in each run, so after a
  real-time Continue an earlier run's higher attempt outranks the new run's
  records and its depth is shown.
- **A card's `report_key` depends on the set of shown cards** (the cap of
  30), not on their order (ledger line 243); a card can lose its key when
  another shown card lists its numbers, and then offers no report control
  (ledger line 241).
- **`samples_for_detection`** looks a detection without a report taxid up
  by its NCBI taxid whatever the profile; on a database whose taxids are not
  NCBI's that number can be another organism's node. Every verdict alert
  carries `detected_taxid` today, so no screen is known to reach it (found
  in the Task 11b review, ledger line 237; pre-existing, not changed).
- **The Reports page's live statistics wait for an event** (question 5).
- **`/reports` and `/reports/files/{key}` serve the hub snapshot's folder**,
  the session's folder as of the last hub tick, not `ActiveSession.results_dir`
  read at request time as the plan's constraint named it. One snapshot per
  response keeps its `results_dir`, `epoch` and files in agreement; the bound
  is one hub tick after a session change, which wakes the hub (final review
  M5; `docs/api-reference.md`, "Reports").
- **Left out.** Acknowledge, Dismiss, Refresh and Export Results (Phase 4);
  the Validation page link (plan 3e).

## What Gate C's conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note,
section "Gate B decision, 2026-11-28").

1. Operator review: nothing gained. The catalogue now holds 259 entries and
   was captured once (520 PNG images and one PDF, Task 12 report) to a
   temporary folder, looked at and deleted; no package was prepared or sent
   (question 8).
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and the figures at 24 and 96 barcodes in a
   browser: the Dashboard's DOM, payload and request figures are now
   measured in a browser at 96 barcodes (section "Budgets"); latency was
   measured on the small tree only, and nothing at 24 barcodes.
4. Estimates in person-weeks: not re-based. For the record of effort: 13
   tasks (Task 11 split in two), each reviewed, with 17 fix rounds (four
   for Task 5, two for Task 11b), committed between 23:13 on 2026-11-28
   (`c192c57`) and 15:22 on 2026-11-29 (`a46d985`), plus this task.

## Owed

- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`);
  this branch has not been pushed.
- The targets on a field laptop; Linux; Python 3.11 and 3.12 (everything
  here ran on macOS with Python 3.13.0); Firefox and Safari.
- A real-time run with the Dashboard, the report dialog and the Reports page
  open; every latency figure here is from a browser test.
- The air-gapped rig (an install without Node, `/v2` served, fonts
  resolved), owed since Phase 2.
- The operator review of the catalogue.
- The whole-branch review of this plan, which follows this note.

## Gates

Run in this task on the tree of `d58a580` with this task's documentation
and comment changes in place, 2026-11-29 15:36 to 15:50, this machine
(load averages 22 to 31, 243 at the end of the full suite).

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/private/tmp/claude-501/p3b-task13-pt` | 6961 passed, 163 skipped, 4 xfailed (120.9 s); the 163 include the browser tests, skipped without `NANOMETA_E2E=1` |
| `scripts/check_code_size.py` | OK, no new violation (192 baselined) |
| Per-poll cost gate, CI arguments | OK at 15:41 (load 26 to 28) and again at 16:00 (load 5.1, fix round 1 of this task) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference |
| `npm --prefix frontend run typecheck`, `lint` | exit 0, no warning printed |
| `npm --prefix frontend test` | 64 files, 525 tests passed |
| `npm --prefix frontend run build`, `size` | built; initial JavaScript 182.5 kB gzip (budget 250), CSS 40.3 kB (budget 60) |
| `npm --prefix frontend run check:api` | `src/api/schema.d.ts matches docs/api/openapi-v1.json` (run again after the docstring change regenerated both) |
| `NANOMETA_E2E=1 pytest tests/e2e -o addopts="" -n auto -rA` | 41 passed (53.6 s); `tests/e2e/test_v2_reports.py` again after its comment change: 4 passed |
| `python -m build -o <scratch>` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`); 18 passed |

The frontend gates ran before the `GET /alerts/{taxid}/report` docstring
was regenerated into `schema.d.ts`; that change is a comment, and typecheck
and check:api were run again after it. The full suite ran with every code
change of this task in place; the documentation files it does not read
changed afterwards.

## Checks of this note

The commit hashes were checked against `git log --oneline cf014b3..HEAD`;
the test names against their files (`grep "def test_"`, and the checklists'
by the parity fence, which runs them); the rulings and deferred findings
were copied from the ledger by a script that matches the two `grep`
patterns above (62 and 36 lines; the ledger ended at its line 264 when they
were copied). The numbers were copied from the task reports and reviews
named beside them, except those labelled "this task", which come from the
runs above. Where two sources differ, both are given: the payload sizes
differ by a few bytes between runs because the responses name the
temporary results folder.
