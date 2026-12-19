# The Organisms page (Phase 3a): checklist and measurements, 2026-11-28

Verification of the work planned in
`docs/superpowers/plans/2026-11-28-react-migration-phase3a-organisms.md`
(Task 12), on the local branch `feat/react-migration-phase3a`, created from
`feat/react-migration-phase1` at `23c2f87`. The branch has not been pushed, so
no CI run exists for it. The plan was executed task by task, each task with
its own review; the execution ledger and the task reports and reviews are kept
with the plan workspace
(`.superpowers/sdd/2026-11-28-react-migration-phase3a-organisms/`, outside the
repository's tracked files). "Ledger line N" below refers to `progress.md`
there; "Task N report" to `task-N-report.md`.

Gate C is the project owner's decision. This note states what was built and
measured and what was not; it does not declare any gate passed. Nothing here
has been reviewed by the project owner.

## Outcome

A read-only Organisms page is served at `/v2/organisms`. Its data is one view
model (`nanometa_live/viewmodels/organisms.py`) that the API serialises
under four new routes and that the Dash Organisms tab now renders from. The
parity checklist (`docs/parity/organisms.md`) is complete: 77 rows, none
open. All four working budgets of the plan were met on a generated tree of
4 samples of about 3,100 species per report with a 129-entry watchlist, on
this machine, in browser tests: the response body was 104,677 to 106,315
bytes (bound 128,000); the page held 858 DOM elements with the lists closed
(bound 3,500); a filter change redrew with medians of 9.9 to 13.1 ms over
five runs of ten changes and at most 16.4 ms, with no request (bound
100 ms); and a report change reached
the page in 0.840 to 0.96 s on the small tree (bound 3 s). The DOM budget
holds for the closed lists only: with the not-detected list open the page
held 3,251 elements, and the bound would be passed at about 134 not-detected
entries (computed, not measured). Seven behaviours of the Dash tab as it
was before this plan were found wrong and corrected in both interfaces;
three of them concern grafted or forked watchlist entries (section "Defects
found in the Dash tab"). Not done: the Watch and Validate buttons and the on-demand validation dialog
(Phase 4); the Details action, the help card and the operator guide (plan
3b); any measurement at 24 or 96 barcodes for this page, on a field laptop,
on Linux, in Firefox or Safari; the operator review.

Gates on the code state of this note (section "Gates"): full suite 6389
passed, 151 skipped, 2 xfailed; code-size and per-poll cost gates OK;
frontend typecheck, lint, 416 tests, build, size and check:api pass; the
browser suite 29 passed.

## What was built

- **Server.** `viewmodels/organisms.py` (Task 3, `76c62d2`, with `e131641`,
  `e4071ea`, `848689c`): the view's five states (`ok`, `no_results`,
  `no_output`, `not_measured`, `error`), every count and word, one
  normalisation rule for the filter inputs and one selection rule. Routes in
  `api/organisms.py`: `GET /organisms` and `GET /samples/{sample}/organisms`
  (Task 4, `7885c3c`, `a8771e0`), `GET /organisms/export` and
  `GET /samples/{sample}/organisms/export` (Task 6, `3641463`, `476bf68`),
  computed in the request thread; `SampleView.last_data_at` and
  `SamplesResponse.server_time` on `/samples` (`3641463`); the event
  `config.changed` (Task 7b, `ea36fab`, added by ruling); the validation
  legend and the export's empty-selection sentence in the filters block
  (`4f6e86b`, `848689c`). One rank wording and one definition of the
  validation thresholds (Task 2, `82cce42`, `74f8c9f`, `3d9c519`). Eleven
  organisms fixtures and two shared-rule case files under
  `tests/fixtures/api/` (Task 5, `0702f85`, `077d146`, `db14cc2`,
  `83c7710`, `6809641`).
- **Frontend.** `frontend/src/organisms/` (Tasks 7 to 9: `581c9e9`,
  `e5118f7`, `40c0397`, `f76827a`, `69ef3a3`, `5e606c9`): a lazily loaded
  route with the summary, the watched banner and section, cards, filters,
  a table, export links and the freshness row; the two browser-side rules
  (`filter.ts`, `age.ts`); the page's fixed words (`words.ts`) with a fence
  against the Dash files; one validation badge component shared with the
  Dashboard. Catalogue entries for every organisms fixture and each
  component's four states (143 entries) and the browser tests
  `tests/e2e/test_v2_organisms.py` (Task 11, `50c22b2`, `01318f8`).
- **Dash.** The Organisms tab renders from the view model through
  `app/tabs/organisms_render.py` (Task 10, `d418a85`, `8ec639a`);
  `update_main_results` went from over 400 lines to 52 (Task 10 report).
  Earlier Dash fixes: `filter_detected_species` in a background worker
  (`76c62d2`), the Taxonomy charts' watched node name (`f1fcecf`), the
  negative and non-finite age bands (`077d146`, `83c7710`).
- **Checklist and fence.** `docs/parity/README.md`, `docs/parity/organisms.md`
  and `tests/test_parity_checklists.py` (Task 1, `3e309b1`, `c547093`,
  `aaa12ce`); completed in this task (`f442338`), with nine new tests for
  rows that had none.

The branch holds 35 commits from `3e309b1` (16:02) to `f442338` (19:39) on
2026-11-28, plus the commit of this note; one of them (`12da836`) amends the
plan.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2.
- `nf-core` environment, Python 3.13.0, fastapi 0.165.0, pydantic 2.14.4,
  Playwright 1.58.0 with headless Chromium; Node v25.7.0.
- The machine was not quiet: other sessions ran on it throughout the work.
  Load averages are given with each figure as the reports print them.
- Every number below is a reading on that machine on 2026-11-28, unless it is
  marked as computed. None is a guarantee. Raw output of this task's runs was
  under `/tmp/nm-phase3a-task12/` when this note was written; that folder is
  not kept.

The generated tree is `dataset_3100_taxa` (`tests/e2e/conftest.py`): 4
barcodes, each report with 3,125 species (3,100 plus the 25 watched
organisms placed in it), 600 genera, 150 families and 22 to 32 subspecies,
and a 129-entry watchlist of which 25 are present (Task 11 review, which
generated and counted it; the Task 11 report gives "3,100 species"). The
latency test uses a small tree of 3 samples with a run active.

| Budget | Bound | Measured | How measured | Date, load average | Repetitions |
|---|---|---|---|---|---|
| `GET /samples/{sample}/organisms` body | at most 128 kB | 104,679 to 106,315 bytes over the 4 samples, no compression (Task 11 report); 104,678 to 106,314 (Task 11 review); 104,677 to 106,313 (this task). On another tree (3,100 species, 400 genera, 60 families, all 129 watched present, one sample): 94,549 bytes (Task 4 report; `tests/test_api_organisms.py::test_payload_budget_at_3100_taxa_and_129_watched` keeps the bound in the suite) | browser test `test_payload_budget` (`urlopen`, body as sent); Task 4: the test client | 2026-11-28; load 2 to 5 (Task 11), 3.4 (review), 2.00 (this task), 2.55 (Task 4) | one request per sample in each run |
| DOM elements, lists closed | at most 3,500 | 858 (3,251 with the 104-card not-detected list open) | `test_dom_budget_with_lists_closed`, `querySelectorAll('*')` after load | load 2 to 5 (Task 11), 3.4 (review), 2.3 (re-review), 2.00 (this task) | the same count in every run |
| Filter change redraw | within 100 ms, no request | Clock stopped after the paint (`01318f8`): medians 12.6, 9.9 and 13.1 ms, max 16.2 ms (Task 11 fix round); median 11.3, max 15.4 ms (re-review); min 7.8, median 12.1, max 16.4 ms (this task). No `/api/` request in any run | `test_filter_change_is_local_and_fast`: ten changes, clock from just before the input event to a timeout queued in the next animation frame | load 3.4 to 3.5 (fix round), 2.3 (re-review), 2.00 (this task) | 3 runs of 10, 1 of 10, 1 of 10 |
| Report change to the page | within 3 s on the small tree | 0.857 and 0.856 s, 0.85 to 0.96 s in 8 single runs (Task 11 report); 0.840 s (review); 0.868 s (this task) | `test_a_report_change_reaches_the_page_within_3_s`: an atomic replace of a report back-dated 2 s, run active; the time the name appears, from a MutationObserver | load 2 to 3 (Task 11), 3.4 (review), 2.17 (this task) | 10 runs in the report, 1 in the review, 1 here |
| Request cost (no bound; the plan's limit for adding a cache was 100 ms) | | median 13.7 ms over 20 warm requests, 3,100 species and 129 watched, one sample | test client (Task 4 report) | load 2.55 3.24 3.47 | 20 |
| View model cost (no bound; the brief's threshold for a cache was 30 ms) | | `gather_organisms` warm: median 10.7 to 11.0 ms (four variants), 11.2 to 11.3 ms after the exact keep-rule; the two existing watchlist helpers are about three quarters of it (cProfile) | script over 20 calls, 4 samples x 3,100 species, 400 genera, 150 families, 129 entries (Task 3 report) | load 3.06 3.89 4.08 | 20 per variant |
| Hub tick | nothing added | a quiet tick: 1 `check_data_freshness` call, 0 report parses, 1 `watchlist_signature` call, before and after `config.changed` (counts, not times); a real tick calls neither `gather_organisms` nor `build_organisms_view` | `tests/test_state_hub.py::TestConfigChanged::test_a_quiet_tick_costs_what_it_did` (Task 7b report); `tests/test_api_organisms.py::test_the_hub_tick_is_not_touched` | every suite run | |
| Initial bundle | at most 250 kB JavaScript, 60 kB CSS, gzip | 166.9 kB and 39.2 kB (Task 11 and this task; 166.8 kB at Task 9, 166.3 kB at the end of Phase 2; the 0.1 kB after Task 9 was not traced) | `npm run size` | | one build each |
| The Organisms chunk | lazy, not in the initial bundle | 7.41 kB gzip JavaScript and 1.27 kB CSS (this task's build log); 7.05 kB and 1.24 kB at Task 9 (Task 9 report) | Vite's build output | | one build each |

The latency and filter figures are from browser tests on a generated tree,
not from a live run: no real-time run was made with the Organisms page open.
The filter clock errs on the slow side by up to one frame (Task 11
re-review). The 23 elements per open not-detected card and the 134-entry
limit are arithmetic on the measured counts (Task 11 review: (3,251 - 858)
/ 104 = 23.0).

The per-poll cost gate (CI arguments) on this task's tree, at n=24 (load
2.24): batch quiet 44.8 ms, batch incremental 51.2 ms, real-time quiet 61.1
ms, real-time incremental 103.1 ms; Task 10 report at n=24: 45.9, 53.3,
65.6 and 109.9 ms. The gate passes.

## Defects found in the Dash tab

Each was in the Dash Organisms tab as it stood at `23c2f87` and is corrected in both interfaces; the Dash tab receives the
correction through the view model it renders from.

1. **A grafted watched organism was missing from the banner and from the
   watched badge's count.** On a database with grafted nodes (flextaxd
   builds such as Bioshield), the tab's callback runs in a background worker,
   where `filter_detected_species` compared the snapshot's identity keys
   (pairs of NCBI and database taxid) with NCBI taxids. B. anthracis at
   database node 4005020 then had a detected card, while the banner above
   the cards did not name it and the badge's first number did not count it.
   Fixed in `76c62d2` (Task 3, a fix outside its brief, reported as a
   concern); `tests/test_viewmodels_organisms.py::test_species_hits_find_a_grafted_entry_through_the_snapshot`.
2. **A grafted watched organism's BLAST badge never resolved.** The
   validation lookup list the tab built from `main-watchlist-store` held
   only name and NCBI taxid, never `db_taxid` (CLAUDE.md said the tab
   forwarded it; corrected in this task), so the card of a grafted organism
   showed no BLAST badge although confirmatory BLAST had run. The view model
   takes the entries from the watchlist manager or the snapshot (`76c62d2`);
   Dash shows it since `d418a85`. A grafted entry without a result file now
   reads "Not Verified" where Dash showed nothing.
   `tests/test_organisms_dual_rendering.py::test_a_grafted_watched_organism_shows_its_blast_result`.
3. **A forked entry under another report name was absent from the banner.**
   With the loaded manager, an entry that shares NCBI taxid 562 with
   siblings and whose report row carries a different name was mapped to its
   identity key and compared with NCBI taxids. Fixed by the same change
   (`76c62d2`);
   `tests/test_viewmodels_organisms.py::test_a_forked_entry_under_another_report_name_reaches_the_banner`.
   That change made the rows carry the shared NCBI taxid, and on the
   Taxonomy charts `classification_tab._watched_taxa` then named the
   *E. coli_E* node "Escherichia coli (low)" with its sibling's threat level
   (found by the Task 3 review with a probe). This regression was introduced
   and fixed within the plan (`f1fcecf`, before any later task) and never
   reached `dev`;
   `tests/test_taxonomy_watched_taxa.py::test_forked_entries_keep_their_own_name_and_level`.
4. **The watched badge disagreed with the Detected heading.** For a watched
   genus with reads the badge read "0/1" beside "Detected (1)", because the
   badge counted species-rank hits and the heading counted cards. The badge
   now counts the detected cards (`d418a85`);
   `tests/test_organisms_dual_rendering.py::test_the_watched_badge_counts_the_detected_cards`.
5. **Rows tied in reads at the Show Top cut were in no defined order.** The
   sort was not stable, so which of the tied rows was shown last, in the
   cards, the table and the export, depended on the sort algorithm, not on
   the report; the export comparison of Task 6 found one case
   (barcode01, ranks S and G, minimum 0.2, Show Top 15). Report order now
   breaks ties (`d418a85`);
   `tests/test_organisms_dual_rendering.py::test_tied_rows_at_the_cut_are_in_report_order`.
6. **The tab could read another results folder than the verdict.** The tab
   took the first existing folder among `results_output_directory`,
   `main_dir` and `results_dir_override`; the verdict takes the first that is
   set. With the first key naming a missing folder and the second an
   existing one, the tab showed that folder's organisms while the verdict
   described no results. The tab now reads the verdict's folder
   (`d418a85`);
   `tests/test_organisms_dual_rendering.py::test_the_results_folder_is_the_one_the_verdict_reads`.
7. **A sample that was not measured read as an instruction.** A sample
   whose report could not be read, and a sample that produced no output,
   read "Select a sample or start an analysis to view organism results",
   which does not apply and does not say that the sample was not measured.
   They now read "No report could be read for this sample yet." and "This
   sample has produced no output."; a failed load reads "Organism data could
   not be read" with the reason, where it read "Error loading organism data:
   ..." (`d418a85`, `8ec639a`);
   `tests/test_organisms_dual_rendering.py::test_dash_and_api_agree_on_every_non_ok_state`,
   `tests/test_organisms_dual_rendering.py::test_a_sample_without_output_reads_as_the_api_states`.
8. **States without rows did not count the watched entries.** Beside a
   sample that was not measured, without output or whose load failed, the
   watched badge read "0", which an operator can take for "nothing watched".
   It now reads "0/N", the active entries counted as in every other state
   (`d418a85`; the parity checklist's "0/3 where Dash read 0");
   `tests/test_organisms_dual_rendering.py::test_dash_and_api_agree_on_every_non_ok_state`.

## Fix wave after the whole-branch review

The whole-branch review of 2026-11-28 found one critical defect before the
branch was merged; it and the review's smaller findings were fixed in one
wave (the four commits after `5d72c9e`).

- **A sample with a report read "This sample has produced no output."**
  The view model decided `no_output` from `has_output` before it loaded the
  report, and did not load it when `has_output` was false. `has_output`
  comes from `_dataless_samples`, which treats the manifest's
  `failed_samples` as authoritative; the manifest is written at session end
  and after a Continue into a populated folder describes the previous run.
  A barcode that failed in the earlier run therefore read as without output
  for the whole continued run, with its rows and watched cards hidden, in
  React and, from `8ec639a`, in the Dash tab, while the Dashboard banner,
  which loads the reports, could name the same barcode under ACTION
  REQUIRED. The review's probe: a report of 231 rows with 3 watched
  organisms detected answered `no_output` with no rows. A barcode whose first
  report is under `kraken2/<sample>/batch_reports/` before the sample Stores
  list it took the same path. The view now always loads: rows give `ok`;
  an empty load is `no_output` only when `has_output` is false and no report
  of the sample is on disk, else `not_measured`
  (`tests/test_api_organisms.py::test_a_manifest_failed_sample_with_a_report_is_shown`,
  `tests/test_organisms_dual_rendering.py::test_a_manifest_failed_sample_with_a_report_shows_its_rows`,
  `tests/test_organisms_dual_rendering.py::test_a_sample_only_under_batch_reports_is_never_no_output`).
  The selector's "no output" mark and `/samples` `has_output` follow the
  manifest in the same way; they are not changed here and are left as a
  deferred finding.
- **Correction to the controller's Task 10 ruling.** The ruling in Task 10's
  first fix round had the Dash tab pass `has_output` on the assumption that
  it only changed the wording of an empty view. The view model used it to
  skip the load, so the ruling made the Dash tab hide a sample's report
  whenever the manifest listed the sample as failed. The ruling was wrong;
  the fix above replaces it.
- The all-samples page of the API states the held verdict's sequences
  analysed, as Dash states the status cache's, so the figure and the depth
  caveat agree with the Dashboard; the ORG-41 test now compares the Dash
  tab's rendered figure with the API's.
- Dash's cards area no longer promises cards beside `no_output` and
  `error`; an error without a message is named by its exception type; the
  words fence ignores comments and docstrings; `main_tab` no longer
  re-exports `MAX_VISIBLE_CARDS`; the on-demand results card takes its
  badge words from `BLAST_LEVEL_LABELS`.

Gates of the wave, 2026-11-28 20:00 to 20:30, this machine: full suite
6401 passed, 151 skipped, 2 xfailed; code-size and per-poll cost gates OK;
`dump_api_fixtures.py --check` unchanged; frontend typecheck, lint, build,
size (166.9 kB and 39.2 kB gzip) and check:api pass, the frontend tests
416 passed in four runs (one earlier run exited 1 with its output not
kept; no frontend file changed in the wave); `NANOMETA_E2E=1` browser suite
29 passed (113 s; load 11.23 before, 4.79 after).

Found during the work, outside the Dash tab or not visible to an operator:

- **No event for a configuration change that left the verdict unchanged.**
  A watchlist entry toggled while undetected under BELOW ALERT THRESHOLD,
  or a declared negative control, changed what the Organisms page shows
  without any event, so an open page kept its watched list until the
  results next changed, on a finished run for good (Task 7 review). This
  concerns the event stream of Phases 1 and 2 (unreleased). The event
  `config.changed` closes it (`ea36fab`, ruling of Task 7);
  `tests/test_state_hub.py::TestConfigChanged`.
- **A fractional Show Top.** First reported to the project owner as a crash
  of the Dash callback (Task 7 review: `.head(10.5)` raises `TypeError`).
  That was wrong: the browser does not send such a value. The Show Top box
  has no step attribute, so its step is 1, 10.5 fails the browser's
  validity check, and dash-bootstrap-components sends null (Task 10
  review). Only a direct call of the callback reached the error; it now
  gives the default (`d418a85`,
  `tests/test_organisms_dual_rendering.py::test_a_fractional_show_top_reads_as_the_default`).
- **A negative age was "fresh".** `_band_for_age` gave the fresh band to a
  file dated in the future beside its "--" label. The pill receives ages
  clamped at 0, so no screen showed it; the band is now unknown (`077d146`;
  a non-finite age likewise, `83c7710`).
- **The React page skipped a heading level** (cards as h4 under an h2),
  found by axe and the catalogue's outline test in Task 11 and fixed there.
  The Dash tab uses the same h4.

## Decisions

The rulings of the ledger, in its order, as written (25 ledger lines; the
line of Task 10's answered questions holds two rulings). They can be
reproduced with `grep -E "Ruling( \(|:)" progress.md`. "Pre-flight" marks
the two rulings made when the tasks were checked against each other before
execution.

- Pre-flight: Ruling: MAX_VISIBLE_CARDS is defined in viewmodels/organisms.py in Task 3 and main_tab.py imports it in that same commit (replacing its literal), so there is one definition from Task 3 on and no alias — the plan's "moved" needs it — cost if wrong: a one-line import made earlier than Task 10.  [ledger line 28]
- Pre-flight: Ruling: Task 3 creates a plain test helper (tests/organism_trees.py: report rows and trees with N species, genera and families and a watchlist) that Tasks 4 and 11 reuse; Task 11's dataset_3100_taxa in the e2e conftest is built on it — the plan placed the generator last although the oracle and payload tests need it first — cost if wrong: one helper module in tests/.  [ledger line 29]
- Task 1: Ruling: checklist row ORG-56 (inventory rule 16, the DOM holds roughly the visible set) is `open`, not "not ported: dissolves with Dash" as the plan's Task 1 grouped it; the spec lists it among the invariants that must be shown again in React and Tasks 8 and 11 test it — plan defect found by the implementer — cost if wrong: none (a row is tracked that would otherwise be dropped). Sent as a pre-review correction.  [ledger line 34]
- Task 2: Ruling: the re-review's Minor that a numpy integer rate (np.int64) classifies as "no_data" is raised to a fix, to be sent when the working tree is free: the classifier is now the one definition every later page calls, and a rate taken from a pandas frame would read "Not Verified" for a validated organism — cost if wrong: three lines and a test. Bool and out-of-range rates are stated and pinned in the same pass.  [ledger line 51]
- Task 3: Ruling: filter inputs get one normalisation rule in Python, `normalise_organism_filters`, separate from the strict `select_organism_rows`: unknown rank codes are dropped and an empty selection becomes the default ranks (today's `tax_ranks or [S, G]`); an unreadable or missing top becomes the default and a readable one is brought to the nearest limit; min abundance follows today's resolve_min_abundance and is capped at 100. Dash, the export route and the browser all apply it, the browser against generated cases. This AMENDS the plan: Review Focus 6 and Task 7's test read "out-of-range values are brought to the nearest limit and unreadable ones to the default", not "fall back to the defaults", so that the page and the export (Task 6: "top=100000 is clamped") follow one rule — the plan stated two different rules for the same input — cost if wrong: a URL with top=100000 shows 100 rows where the plan's first wording would have shown 10.  [ledger line 61]
- Task 3: Ruling: the exact keep-rule stands in place of the brief's fallback — it is the condition under which a row can be selected by some threshold with top at most 100, so it is correct by construction where the brief's rule was an approximation that the oracle refuted — cost if wrong: on a frame whose % rises as reads fall the kept set is not bounded at 100 per rank (only hand-edited or canonical sources can produce one; the payload budget test would show it).  [ledger line 64]
- Task 4: Ruling: the route hands the snapshot's results folder to the view (`gather_organisms(..., main_dir=snap.results_dir)`, a new optional keyword), so the folder, the epoch and the sample list of one response always come from one snapshot; the configuration for words and floors stays the session's current one — the plan's Task 3 signature had no such argument, which is a plan defect — cost if wrong: for the moment between a configuration switch and the hub's next tick the page shows the previous folder's data under the previous folder's name, which is what every other route already does.  [ledger line 73]
- Task 4: Ruling: two of the review's Minors go into the fix round: a guard at the route so that an unexpected exception is answered as the view's `error` state and logged, not as HTTP 500 (the constraint names loader failures; a blank page for any other failure is the same harm), and a test that the response models carry exactly the dataclasses' fields (pydantic would drop a new field silently, and every later page copies this pattern) — cost if wrong: about twenty lines.  [ledger line 74]
- Task 5: Ruling: a negative age (a file dated in the future, clock skew) gets the unknown band in Python, matching its "--" label and the selector's own rule in callbacks/samples.py (_freshness_bucket), so the case file never asks the browser to show "--" as fresh — a correction to today's pill colour for that case — cost if wrong: a grey pill where today's is green for a file dated in the future. Sent with Task 5's fix round.  [ledger line 77]
- Task 4: Ruling: two of the re-review's Minors are carried into Task 6's dispatch, which edits the same module and test file: the payload test's new "median below 0.1 s" assertion is removed (a timing assertion in the suite fails on a loaded machine, and this machine is often loaded by other sessions; the measurement belongs in the report), and the once-only log memo `_logged_failures` is capped — cost if wrong: none (a flaky assertion removed; a set bounded).  [ledger line 84]
- Task 6: Ruling: the words for "the filters select nothing" are defined once in viewmodels/organisms.py and served in the response's `filters` block (`no_matches_title`, `no_matches_message`: today's Dash words), and the export answers 409 for an empty selection with a sentence defined beside them — the plan's Task 9 has the page show "the No Matches sentence" but no task gave Python a place to send it (plan defect) — cost if wrong: two more strings in each response.  [ledger line 93]
- Task 6: Ruling: the stable report-order tie-break stands (Task 3's recorded correction; Task 10 makes Dash use the same function) and is pinned by an ordinary passing test, not a strict xfail, because in this repository a strict xfail marks a known open defect and its count is read that way — cost if wrong: none for behaviour; the suite goes back to 2 xfailed. Sent as a small follow-up before the re-review.  [ledger line 96]
- Task 7: Ruling: the shared rule gets a stated grammar that both languages implement, and Python is narrowed to it: a text is a number only if, after stripping the ASCII whitespace characters space, tab, line feed, carriage return, form feed and vertical tab, it matches an optional sign, ASCII digits with an optional decimal point (or a point followed by digits), and an optional exponent; it is then read as a double and must be finite. Rank codes are stripped with the same character set. A non-finite age is unknown ("--") in Python as in TypeScript. The Python side is fixed first by Task 3's implementer (the module is its), the case file regenerated with the reviewer's inputs added, then the TypeScript by Task 7's implementer — the case files verify the browser only for the inputs they hold, so the rule itself must be small enough to state — cost if wrong: "2_0" or full-width digits in a URL give the default instead of a number, which no control produces.  [ledger line 99]
- Task 7: Ruling: a new event type `config.changed` is added to the API (an addition within v1; the specification's event list already names it) and published by the hub when the session's configuration version or the watchlist's signature moves, as its own task (7b) after Task 7's fix round; it AMENDS the plan's constraint "No new event type". Without it a watchlist toggle that does not change the verdict leaves the Organisms page's watched list stale until results change, on a finished run for good — cost if wrong: one event type and its fan-out to maintain; a few refetches per configuration change.  [ledger line 100]
- Task 7b: Ruling: moving the signature read into _read_inputs stands — "do not move it" in the dispatch meant do not add or cache a read; one read per tick in the input step is the cleaner place — cost if wrong: none.  [ledger line 113]
- Task 8: Ruling: (A), the Dashboard's established practice (frontend/src/dashboard/words.ts, reviewed in Phase 2): the page's fixed vocabulary (headings, labels that bind a field to a name, column names, control labels, and the phrases tied to a row's detected flag) lives in frontend/src/organisms/words.ts, each word reproduced exactly from Dash with the place Dash writes it, while every count, rank word, abundance text, state title and message, note, caveat, banner text, validation text and tooltip Python sends stays from the response; CLAUDE.md's rule allows the browser words tied to a boolean, and the decisions (which count, which state, whether a sample is measured) stay in Python. Added protection, so the two interfaces cannot drift: a Python test reads words.ts and asserts that every word marked as reproduced from Dash appears verbatim in the Dash file it cites — the plan did not say where the page's fixed words come from (plan defect) — cost if wrong: if Python must later own these words, about 25 strings move into the response.  [ledger line 117]
- Task 7b: Ruling: the review's Minor 2 is recorded as a known limit in Task 12's documentation (CLAUDE.md "Known limits"): when two tabs with different configurations overwrite each other (the existing last-writer-wins limit), the session version moves every tick and config.changed fires on every tick, so React refetches five query groups per tick — cost if wrong: none (documentation).  [ledger line 120]
- Task 8: Ruling: besides the three Important findings, the fix round takes: reuse of one validation-badge component by both pages (the brief's instruction; two copies of a safety display drift); the words fence's three holes (a fence that passes silently is worse than none); the counts from the response's watched_detected and watched_total; the three weak tests; the ORG-34/ORG-39 status consistency. The title-only explanations stay a recorded limit (Phase 2's M12), unchanged from Dash — cost if wrong: an operator on a touch screen cannot read the read-support caveat, as today in Dash.  [ledger line 126]
- Task 9: Ruling: the field `validation_legend` (unreleased, added in this task) carries a legend worded by badge label, built in Python from the two thresholds and the badge labels (for example "BLAST Verified = 80%+ of reads verified, Partial Match = 50-80%, Low Match = below 50%"), not Dash's colour legend, which stays in Dash; ORG-11 becomes ported with correction — cost if wrong: one sentence.  [ledger line 136]
- Task 9: Ruling: the empty-watchlist guidance is adapted as the page's own words naming the current interface (Dash's sentence names a tab /v2 lacks); recorded as a correction in the checklist — cost if wrong: one sentence.  [ledger line 137]
- Task 9: Ruling: a watchlist that fails to load is stated, not shown as an empty watchlist: the view model adds a note ("The watchlist could not be loaded: <reason>") and the page does not show the empty-watchlist sentence then; this settles ORG-75 and belongs in this fix round because Task 9's page is where it shows — cost if wrong: one note and a test.  [ledger line 138]
- Task 9: Ruling: the export is disabled while the view is not current (the page would show one state and the file another), with the stale mark's sentence as its title; the 409 race (a file saved from an error body) is recorded as a limit — cost if wrong: an operator waits for the next refetch to export.  [ledger line 139]
- Task 10: questions from the implementer, answered: Ruling: Dash's summary renders the view's title and message for every non-ok state; an empty frame for a sample with output reads "No report could be read for this sample yet." (today "Select a sample or start an analysis..."), a failed load shows "Organism data could not be read" with the exception's text in today's danger Alert, and no_output is new in Dash; all three are corrections pinned by tests — the old sentence gives an instruction that does not apply and does not say the sample is not measured — cost if wrong: two sentences differ from what operators know. Ruling: tests/test_component_budgets.py changes only its import of the moved wrap_cards_with_overflow; tests/test_read_support.py's grep reads viewmodels/organisms.py, where the read-support decision now lives; render_organisms returns the nine display outputs and the callback appends the memo — the brief's "ten outputs" counted the memo — cost if wrong: none.  [ledger line 141]
- Task 9: Ruling: Task 10 updates the three citations in frontend/src/organisms/words.ts in its own commit, because it is the change that moves the cited texts; the words fence must pass on Task 10's head — cost if wrong: none.  [ledger line 143]
- Task 10: Ruling: two of the Minors are fixed now in Task 10's files: Dash passes has_output from the selector's own `_dataless_samples` with the States it already has, so a sample without output reads as it does on the API (check the payload of any added State first); gather_organisms moves inside the callback's try so a failure shows the error alert as before; and the dual test's card comparison gains the threat badge and the Watch and Details ids — a sentence that suggests a report is coming for a sample with no output is the class of misstatement the project guards against — cost if wrong: one State and three lines.  [ledger line 153]

## Corrections to statements made during the work

- **The fractional Show Top was not a crash an operator could meet** (ledger
  line 151, Task 10 review). The controller had reported to the project
  owner that a typed 10.5 crashes the Dash callback (ledger line 110). The
  browser does not send it (section "Defects found in the Dash tab"). The
  docstring of `test_inputs_today_never_sent_follow_the_new_rule` says
  today's controls cannot send such values; for a fractional Show Top that
  holds as well (the step check refuses it), contrary to the Task 7
  review's remark.
- **The Dash card already read "Subspecies" before Task 10.** The
  checklist's Differences section said Dash reads "Identified at S1 level";
  since Task 2 (`82cce42`) the Dash card reads "Identified at Subspecies
  level" (Task 10 report, behaviour change 6). The section is rewritten in
  this task. Dash's detailed table still shows the code.
- **The export does not name its file with the date.** The checklist said
  the server names the file "`organism_results` with the date, as Dash's
  default". The default is `organism_results` (and
  `organism_results_report.txt` for the text report) without a date
  (`build_organism_export`,
  `tests/test_api_organisms_export.py::test_an_empty_or_dot_name_gives_todays_default`);
  corrected in the checklist in this task.
- **CLAUDE.md said the Organisms tab forwards `db_taxid` from the watchlist
  store** (section on the inline BLAST badge). The store holds only name
  and taxid (Task 3 report, concern 3); corrected in this task.
- **The gap `config.changed` closes is narrower than the Task 7b brief
  stated.** Under ACTION REQUIRED, ALL CLEAR and INSUFFICIENT READS the
  verdict's subtitle counts the active watched entries, so toggling an
  undetected entry there already published `verdict.changed`. The gap was
  BELOW ALERT THRESHOLD, the states without data, edits that keep the
  active count, and configuration changes that keep the verdict (Task 7b
  report, concern 1; confirmed by its review).
- **The size of the generated tree.** The Task 11 report gives 3,100
  species per report; the Task 11 review counted 3,125 (3,100 plus the 25
  watched organisms). The review is later and counted the files; this note
  uses its figure.

## Deferred findings

Every line of the ledger marked `minor (deferred)` (14), grouped by what it
concerns, as written. They can be reproduced with `grep -E "minor
\(deferred" progress.md`.

### The checklist fence

- Task 1: minor (deferred): `it.each(...)('title %s')` cannot be cited as evidence (9 frontend test files use it) and the README does not say so: later frontend tasks are told to cite plain test()/it() titles; a one-line `describe(..., () => { it("x"` is not matched; a `/*` inside a string can hide real tests (over-refusal); the decorator regex would refuse parametrize("x", ["skip"]); a class-level skip mark or a module pytestmark is not seen; the `;` splitter can mis-split a title containing a double quote; the reason in `not ported: <reason>` only needs to be non-empty.  [ledger line 47]

### Validation levels and rank wording

- Task 2: minor (deferred): two rank-code maps outside the Organisms tab keep their own wording (core/taxonomy/taxid_mapping.py:478, app/tabs/kraken2_helpers.py:27); they belong to the Taxonomy page's plan (3d).  [ledger line 42]
- Task 2: minor (deferred): render_validation_results_card looks the level up in a dict and would raise KeyError for "no_data" (unreachable today: its only caller passes a float).  [ledger line 52]
- Task 2: minor (deferred): an infinite rate classifies (+inf validated, -inf failed) instead of no_data; Decimal gives no_data; no test pins np.float32 at exactly 80.0 or 50.0.  [ledger line 58]

### The filter rule, its case files and the view model

- Task 3: minor (deferred): _read_integer gives the default for a numpy integer top (unreachable from Dash or FastAPI); the kept rows are not bounded at 100 per rank on a frame whose % rises as reads fall (300 of 300 on an inverse frame) and the bound is stated nowhere; the "differs from today" test pins 3 of the differences (unknown, padded, S2/S3 and string rank codes, a NaN or infinite minimum, top -3, True, "10" and 10.5 are covered by the normalisation table only); select_organism_rows with top None returns every row and a negative top slices from the end; a non-numeric db_taxid would drop the whole Taxonomy highlight inside a broad try; the oracle's raw tops have no 0.  [ledger line 70]
- Task 5: minor (deferred): the cover test's class "decimal text reading as integer" matches only the literals "10.0" and "1e3", and the top limits 5 and 100 are hard-coded there.  [ledger line 89]
- Task 7: minor (deferred): ranks given as a dict differ between the languages (Python takes the keys); _read_number raises OverflowError for an integer like 10**400 (unreachable from the API); the docstring says "a sequence" where the code accepts any iterable; three test cases hold literal invisible characters although a comment says they are written as escapes; the case-test fence counts a rule name inside a string literal as an import; in the case file's round-trip test True == 1 excludes the raw min value True from the type check; a 422 list-shaped detail and an abort during the body read both leave ApiError.detail null (the page shows its generic error with Retry).  [ledger line 111]

### The routes and the export

- Task 4: minor (deferred): the once-only log memo is outside the cache-inventory fence, consistent with the bool flags api/app.py uses for the same purpose; readers of the watchlist manager that bypass its lock were not audited (the request-thread call is the same call the hub and Dash threads already make).  [ledger line 85]
- Task 6: minor (deferred): the export routes' 422 response has a description but no HTTPValidationError schema; the schema says last_data_at may be absent while the body always carries it; one line over 79 characters.  [ledger line 104]

### The event stream

- Task 7b: minor (deferred): the Node harness of the Dash script drives only the tab that holds the stream (the receiving path shares handle() and the static REFRESH check); invalidating readiness on config.changed is mostly a wasted request because readiness.changed already announces new results.  [ledger line 121]

### The React page

- Task 8: minor (deferred): ORG-39's "dimmed" has no assertion beyond data-undetected; the notes test types the note strings by hand instead of taking them from the view model's constants; the Dashboard badge gains a data-tone attribute.  [ledger line 131]
- Task 9: minor (deferred): the Watched and Top headings are h2 inside the Results h2 section (flat levels); WatchedSection's early return for a failed watchlist also applies in a non-ok state (harmless: the summary's notice covers it); the OWN_WORDS fence passes Dash fragments under 12 characters by design; the 409 race (an error body saved as a file) is a recorded limit.  [ledger line 147]

### The Dash tab

- Task 10: minor (deferred): a newly appeared barcode selected before the stores list it reads "no output" for one tick (the same rule as the API, on input one tick old); production-unused helpers to remove in a later cleanup: create_species_alert_banner and resolve_min_abundance (main_tab_helpers.py), BlastValidationBadge, ValidationBadge, DualValidationBadge, _render_validation_badges (organism_components.py); a watched subspecies card reads "Identified at Species level" in both interfaces (carried over from Dash; the view model hard-codes the species word for watched rows, recorded in the checklist).  [ledger line 158]

### Browser tests and the catalogue

- Task 11: minor (deferred): the catalogue's example-data check only tests that an entry's source text is non-empty (the marking is checked by older tests); the empty entries of the filters and the table draw a blank frame without saying so; the theme-toggle test's time in Chromium is unmeasured (30 s timeout in jsdom, 5.6 s measured); the initial JavaScript grew by 0.1 kB without a traced cause; the filter clock errs slow by up to one frame; a forward reference to Task 12 in a docstring.  [ledger line 166]

## Known limits

- **The DOM budget is for closed lists.** 858 elements with the lists
  closed; 3,251 with the 104-card not-detected list open. Each open card
  costs about 23 elements, so the open list passes 3,500 at about 134
  not-detected entries (computed from the measured counts, Task 11 review).
  A 129-entry watchlist with nothing detected is about 3,370 with the list
  open (computed).
- **`config.changed` fires on every tick when two tabs overwrite each other's
  configuration** (the Phase 1 limit, last writer wins): the session
  version moves every tick, and React refetches five query groups per tick
  (ruling of Task 7b, ledger line 120).
- **Explanations in titles only.** The read-support, threat-level and
  sequences-identified explanations are title attributes, as in Dash
  (Phase 2 limit M12): on a touch screen they cannot be read.
- **The export's 409 race.** Export is a plain link. When the view changes
  between the page's last update and the click, a 409 answer is saved by
  the browser as a file holding the error body (ruling of Task 9, ledger
  line 139).
- **A newly appeared barcode reads "no output" for one tick on the Dash
  tab** when it is selected before the sample stores list it (the API's
  rule, on input one tick old; ledger line 158).
- **The Dash tab renders no notes.** A watchlist that failed to load hides
  the watched section there, as an empty watchlist does; unreadable reports
  and a declared negative control are stated on the React page only.
- **Left out.** Watch, Validate and the on-demand validation dialog
  (Phase 4); Details, the help card and the operator guide (plan 3b).
- **Rank wording elsewhere.** Two other rank-code maps keep their own
  wording (`core/taxonomy/taxid_mapping.py`, `app/tabs/kraken2_helpers.py`;
  plan 3d).

## What Gate C's conditions gained

The Gate B decision carried four conditions to Gate C (Phase 2 note,
section "Gate B decision, 2026-11-28").

1. Operator review: nothing gained. The catalogue now holds 143 entries
   and was captured once (288 PNG images and one PDF, Task 11 report), to a
   temporary folder (`/tmp/nm-phase3a-task11/catalogue/`) only; no package
   was prepared or sent.
2. Field laptop: nothing gained; every figure is from the development
   machine.
3. Latency at 96 barcodes and the figures at 24 and 96 barcodes in a
   browser: nothing gained at those scales. What exists now is a browser
   measurement of one page at about 3,100 taxa per report (4 barcodes):
   payload, DOM, filter redraw, and the latency of a report change on a
   small tree. The Phase 2 table recorded the payload and DOM budgets as
   "not shown at about 3,100 taxa"; for the Organisms page they are now
   shown, at 4 barcodes.
4. Estimates in person-weeks: not re-based in this plan. For the record
   of effort: 12 tasks plus one added task (7b), each reviewed, with 12 fix
   rounds (two for Task 2, none for Task 7b), committed between 16:02
   (`3e309b1`) and 19:39 (`f442338`) on 2026-11-28 (ledger).

## Owed

- The first GitHub run of the CI jobs added in Phase 2 (`frontend`, `e2e`);
  this branch has not been pushed and has no CI run.
- The targets on a field laptop.
- Linux, and Python 3.11 and 3.12 (everything here ran on macOS with
  Python 3.13.0).
- Firefox and Safari (the browser tests use Chromium only).
- The operator review of the catalogue: the capture exists only in a
  temporary folder and has not been looked at by an operator.
- A real-time run with the Organisms page open; the latency figure is from
  a browser test.
- The air-gapped rig (an install without Node, `/v2` served, fonts
  resolved), still owed from Phase 2.

## Gates

Run in this task on the tree of `f442338` with this note's documentation
changes in place, 2026-11-28 19:43 to 19:51, this machine; the full suite and the focused set were run again with this note in place (same counts).

| Gate | Result |
|---|---|
| `pytest tests/test_decision_records.py tests/test_parity_checklists.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_frontend_words_match_dash.py -o addopts=""` | 88 passed |
| Full suite, `nf-core` | 6389 passed, 151 skipped, 2 xfailed (53 s); the 151 include the 29 browser tests, skipped without `NANOMETA_E2E=1` |
| `scripts/check_code_size.py` | OK, no new violation (194 baselined) |
| Per-poll cost gate, CI arguments | OK (load 2.14 to 2.24) |
| `npm --prefix frontend` typecheck, lint, test, build, check:api | pass; 416 tests in 42 files; lint printed no warning |
| `npm run size` | initial JavaScript 166.9 kB gzip (budget 250), CSS 39.2 kB (budget 60) |
| `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""` | 29 passed (111 s; load 3.90 before, 2.00 after) |

The browser suite was started after `git diff --stat HEAD -- tests/e2e
frontend/src` was empty, so it ran on committed test and frontend files.

## Checks of this note

The commit hashes were checked against `git log --oneline 23c2f87..HEAD`;
the test names against their files (`grep "def test_"`, and the frontend
titles by the parity fence, which runs them); the rulings and deferred
findings were copied from the ledger by a script that matches the two
`grep` patterns given above (25 and 14 lines; the ledger ended at its line 166 when they were copied). The
numbers were copied from the task reports and reviews named beside them,
except those labelled "this task", which come from the runs of this task.
Where two sources differ, both are given and the later named: the tree's
species count (3,100 in the Task 11 report, 3,125 in its review) and the
filter figures (before and after the clock was moved past the paint in
`01318f8`; only the later are in the table). The payload differs by one or
two bytes between runs because the response names the temporary results
folder.
