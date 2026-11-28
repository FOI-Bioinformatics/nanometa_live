# React shell and Dashboard (Phase 2): Gate B measurements, 2026-11-27

Verification of the work planned in
`docs/superpowers/plans/2026-11-27-react-migration-phase2-shell-and-dashboard.md`
(Task 16), on the local branch `feat/react-migration-phase2`. The branch has
not been pushed, so no CI run exists for it. Every decision taken during
execution and every finding left as minor is listed in
`react-shell-dashboard-phase2-2026-11-27-decisions.md`.

Gate B is the project owner's decision. This note states what was measured
and what was not; it does not declare the gate passed.

## Outcome

Of the Gate B criteria, the bundle size and the payload and DOM budgets at
96 barcodes were met against the working budgets this plan set, on
generated trees of 129 or 300 taxa per report (not the programme's about
3,100). Every
verdict state renders from fixtures that Python writes. The latency target
of 3 s from a report on disk to the screen changing was not met in every
case: in the browser tests the slowest tick phase is computed at about
3.03 s, and in the live real-time run four of twenty arrivals took longer
than 3.0 s (3.01, 3.12, 3.33 and 3.46 s). At 24 and 96 generated samples with
129 watched organisms above threshold, the hub's tick after a change costs
enough that it spaces its next tick at about 2.9 s and 10 s respectively,
so the 3 s target cannot hold at that scale; this is computed from tick
costs, not measured in a browser. The first-load request budget of 6 was
not met as written; it was restated during Task 13 for the requests made
before the banner shows, and the whole first load is not bounded. The
operator review has not taken place, and the estimates are re-based only in
tasks and review rounds, not in person-weeks.

A final review of the whole branch (two seats) found no Critical and three
Important findings; one fix wave of five commits addressed them, and its
re-review found nothing new of that weight (section "Final review"). No
Gate B verdict changed with it.

While porting the alert panel, a false statement in the current Dash
interface was found and corrected (section "A correction to the current
interface").

## What was built

A React interface at `/v2`, served by the FastAPI app beside the Dash app:
an application shell (run state, verdict strip, readiness badge, sample
selector, navigation, connection notice) and a read-only Dashboard page
(verdict banner with attribution, alert panel with a per-sample list fetched
on demand, sample list), with a component catalogue at `/v2/catalogue`. The
server side gained three read-only routes (`GET /api/v1/alerts`,
`GET /api/v1/alerts/{taxid}/samples`, `GET /api/v1/run/readiness`), the
header status and the verdict tone as data, the alert panel as a view model
that Dash renders from and the API serialises, and one server-held readiness
service that Dash and the API both read. 41 response fixtures written by
Python feed the component tests and the catalogue. Before these closing
lines the branch held 54 commits (`git log b67c3e3..c97c42d`), from 16:37 on
2026-11-27 to 01:00 on 2026-11-28: 44 for Tasks 1 to 15, five for the final
review's fix wave (`0049888` to `5a95035`), one follow-up to it (`bb9ec71`)
and four for this note (`4101e3d`, `b313488`, `2c74adc`, and `c97c42d`, a
sentence written by the follow-up's implementer). The head before these
closing lines is `c97c42d`.

## Conditions

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2, on mains.
- Gates and browser tests (controller, Task 16 step 1): `nf-core` environment,
  Python 3.13.0, fastapi 0.165.0, pydantic 2.14.4; Node v25.7.0 (the
  repository's `.nvmrc` names 26); headless Chromium through Playwright.
- Live run (controller, Task 16 step 2): `nanometa-spike` environment,
  Chromium driven through the Playwright plugin, nanometanf from a local
  checkout, conda profile, the 8 GB Bioshield database on the internal disk.
- Scale measurements (this task, step 3): `nf-core` environment, 23:22 to
  23:23. No pytest, Nextflow or app process was running. Running at the time:
  a Chrome renderer at 36 to 82% of one core, WindowServer at about 46%,
  Docker's backend at about 14%; load average 3.2 to 3.9.
- Commits: the gates, the browser tests and the live run on `326d9bc`; the
  scale measurements on `d9732db`. `d9732db` changed three docstrings, the
  regenerated schema and types (comment text only under `frontend/src`) and
  documentation; the gates were not re-run on it except the full suite at the
  end of this task (section "Gates").
- After the final review: the fix wave's implementer ran the gates on
  `5a95035`, and the controller ran them on `c97c42d`, the last code state
  (2026-11-28 01:01 to 01:04; section "Gates"). The controller's first gate
  run was on `326d9bc`. The catalogue was captured again after `bb9ec71`
  (section "Operator review package").

Every number below is a reading on that machine on 2026-11-27. None is a
guarantee. Raw output was under `/tmp/nm-phase2-task16/`,
`/tmp/nm-catalogue-2026-11-27/` and `/tmp/nm-catalogue-2026-11-28/` when this
note was written; those folders are not part of the repository and are not
kept.

## Gate B table

| Criterion | Target | Measured | Source | Verdict |
|---|---|---|---|---|
| Latency, report on disk to screen | 3 s or less, localhost (programme) | Browser tests: fast phase 1.886 to 1.935 s, slow phase 2.323 to 2.361 s, computed worst phase about 3.03 s. Live run, 20 arrivals: 1.35 / 2.05 / 3.46 s (min / median / max), 4 of 20 above 3.0 s | Task 13 report; Task 16 step 2 | not met |
| Bundle size | initial JS at most 250 kB gzip, CSS at most 60 kB gzip (working budget set by this plan) | 166.2 kB and 39.2 kB on `326d9bc`; 166.3 kB and 39.2 kB on `5a95035` | `npm run size` | met |
| 96-barcode drill: payload | `GET /alerts` at most 64 kB, `GET /samples` at most 16 kB at 96 barcodes with 129 hits | 32,651 B and 10,967 B (real tree, real watchlist, no validation summaries); `/alerts` 41,234 B with a validation summary on every card (inputs installed through seams); 15,780 B for the 96-sample fixture with marks and longer names | Task 13 report; `tests/test_api_alerts.py::test_alerts_payload_budget` (fix wave); Task 6 report | met on generated trees of 129 or 300 taxa per report; not shown at about 3,100 taxa |
| 96-barcode drill: DOM | at most 3,000 elements on the Dashboard | 1,929 | `tests/e2e/test_v2_scale.py::test_dashboard_dom_budget_at_scale`, Task 13 report | met on generated trees of 129 or 300 taxa per report; not shown at about 3,100 taxa |
| 96-barcode drill: first-load requests | at most 6 API requests for a first load (plan); restated in Task 13 for the requests before the banner shows: at most 2 reads per route, at most 6 routes, no per-card request | Ten natural loads (Task 13, before the restatement): 5 to 10 requests before the banner, 7 to 11 in the whole first load (10 or 11 in nine of them, so one route was read three times in some loads). Ten runs of the restated test: 5 requests before the banner in nine, 10 in one; at most 2 per route, 5 routes, 0 per-card | `test_first_load_requests_at_scale`, Task 13 report | not met as first written; met for the pre-banner phase as restated; the whole load is not bounded |
| 96-barcode drill: local interaction | under 100 ms for sample, level or filter changes on loaded data (programme) | 8.9 to 10.3 ms from option click to new URL | `test_sample_select_stays_responsive_at_96`, Task 13 report | met for a sample selection updating the URL; no page in this phase re-renders loaded data on selection, so the target is not exercised |
| 96-barcode drill: hub cost | no numeric target; the 3 s latency target applies at this scale | Hub tick after a change, 129 hits: 144 ms median at 24 samples, 584 ms at 96 (real-time tree); next tick spaced at about 2.9 s and 10 s | this note, "Scale" | not met for latency at 24 and 96 samples (computed, not measured in a browser) |
| Every verdict state renders from fixtures | every verdict state, failure clause and tone rendered from Python's data, no decision in components | 10 verdict states in 17 verdict fixtures (41 fixtures in all); catalogue of 95 entries rendered in both themes | `tests/test_api_fixtures.py::test_every_verdict_state_has_a_fixture`, `tests/test_api_fixtures.py::test_committed_fixtures_equal_what_python_builds_now`; fence `tests/test_frontend_contract.py::test_no_state_literal_in_component_code`; `frontend/src/catalogue/catalogue.test.tsx` "has a banner and a strip entry for every verdict fixture" and "shows each verdict fixture verbatim in its banner entry"; capture of 192 images | met |
| Operator review | the look reviewed by an operator from the Barcelona exercise team | package prepared, not sent | section "Operator review package" | not shown |
| Estimates re-based | estimates re-based on this phase | re-based in tasks and review rounds per unit of surface only; not in person-weeks | section "Re-based estimate" | not shown |
| Targets re-measured on a field laptop | programme decision 7 | not done | | not shown |

## Gates

Run by the controller on `326d9bc`, 23:03 to 23:07 (evidence
`/tmp/nm-phase2-task16/gates.txt`).

| Gate | Result |
|---|---|
| Full suite, `nf-core` | 5857 passed, 142 skipped (55 s) |
| `scripts/check_code_size.py` | OK, no new violation (195 baselined) |
| Per-poll cost gate, CI arguments | OK |
| `npm --prefix frontend` typecheck, lint, test, build, check:api | all pass (the log does not print the vitest count; Tasks 13 and 15 report 304 tests) |
| `npm run size` | initial JavaScript 166.2 kB gzip (budget 250), CSS 39.2 kB (budget 60) |
| `NANOMETA_E2E=1 pytest tests/e2e` | 20 passed (105 s) |
| `NANOMETA_REQUIRE_FRONTEND=1`, wheel module | 17 passed |

The full suite was run once more on `d9732db` with this note in place:
5857 passed, 142 skipped.

Run by the fix wave's implementer on `5a95035` (from its report, not
repeated by the controller):

| Gate | Result |
|---|---|
| Full suite | 5900 passed, 142 skipped (54 s) |
| `scripts/check_code_size.py` | OK, 195 baselined (it failed once on `create_api` at 83 lines, which `5a95035` fixed) |
| Per-poll cost gate, CI arguments | OK |
| Frontend typecheck, lint, test, build, check:api | pass; 312 tests in 28 files |
| `npm run size` | initial JavaScript 166.3 kB gzip, CSS 39.2 kB |
| `NANOMETA_E2E=1 pytest tests/e2e` | 20 passed (103 s) |
| `NANOMETA_REQUIRE_FRONTEND=1`, wheel module | 17 passed, after a stale `build/` directory was removed (see "Known limits") |

Run by the controller on `c97c42d`, the branch's last code state,
2026-11-28 01:01 to 01:04, this machine (raw output was in
`/tmp/nm-phase2-task16/gates-final.txt`):

| Gate | Result |
|---|---|
| Full suite | 5900 passed, 142 skipped (60 s) |
| `scripts/check_code_size.py` | OK |
| Per-poll cost gate, CI arguments | OK |
| Frontend typecheck, lint, test, build, check:api | pass; 315 tests in 28 files |
| `npm run size` | initial JavaScript 166.3 kB gzip, CSS 39.2 kB |
| `NANOMETA_E2E=1 pytest tests/e2e` | 20 passed (102 s) |
| `NANOMETA_REQUIRE_FRONTEND=1`, wheel module | first 1 failed, 16 passed; after `build/` was removed, 17 passed |

The wheel failure was `TestWheelHoldsExactlyTheCurrentBuild`: the wheel held
two extra files, `assets/CataloguePage-DRn9Kkjj.js` and
`assets/index-RyIIBLWz.js`, from the previous frontend build. The
git-ignored `build/lib` left by an earlier wheel build still held them, and
the gate run had just rebuilt the frontend, so setuptools copied the old
files into the new wheel beside the new ones. It is not a code defect: the
exact-set check did what it exists for. Removing `build/` (ignored, no
tracked files) made the module pass. This is the third record of the same
trap (see "Known limits after the final review").

## Latency

The programme's target is 3 s or less from a report landing on disk to the
screen changing, on localhost. The latency has four parts:

1. The loaders' stability window: a report whose modification time is less
   than 1 s old is skipped by the tick that sees it.
2. The hub's tick spacing during a run: 2 s, or 20 times the cost of the
   last tick, whichever is longer, at most 10 s (`StateHub.next_interval`),
   counted from the end of that tick (`StateHub._run_loop`).
3. The tick's own work (the verdict, the alert panel, the sample list).
4. The event, the browser's refetch and the render: about 30 ms on the test
   server.

The worst case on a small tree is therefore a report written just under
1 s before a tick: that tick skips it, the next one, 2 s later, reads it,
and the screen changes about 30 ms after that, about 3.03 s in all. What
would change the figure are the two intervals (the 1 s window and the 2 s
tick, and with it the factor of 20 on the tick's cost). This note does not
recommend changing either; whether to keep the 3 s target as stated is the
project owner's decision.

Browser tests (Task 13; headless Chromium, the real server in-process with a
mock backend reporting a running pipeline):

| Case | Test | Runs | Seconds |
|---|---|---|---|
| Report already settled, fast tick phase | `test_a_changed_report_reaches_the_screen_within_3_s` | all runs | 1.911 to 1.935 |
| Fresh report, phase not controlled (lands on the fast phase) | `test_a_freshly_written_report_reaches_the_screen` | 10 | 1.886 / 1.895 / 1.906 (min / median / max) |
| Fresh report written 0.3 s before a tick | `test_a_report_written_just_before_a_tick_is_read_by_the_next` | 10 | 2.323 / 2.337 / 2.361 |
| Written just under 1 s before a tick | computed from the mechanism | | about 3.03 |
| One-off phase sweep, 0.0 to 1.8 s wait (scratch, not test evidence) | | 10 | 1.110 to 2.909 |

In the slow-phase test the skipping tick finished 0.293 to 0.320 s after the
write and the reading tick 2.321 to 2.351 s after it.

Live real-time run (Task 16 step 2; one barcode, see the next section), from
the modification time of `kraken2/barcode05.cumulative.kraken2.report.txt`
to the React alert card changing, 20 arrivals: minimum 1.35 s, median
2.05 s, maximum 3.46 s; four above 3.0 s (3.01, 3.12, 3.33, 3.46). Three of
these exceed the 3.03 s computed for the test server. The live evidence does
not separate the tick's work, the refetch and the render, so the cause of the
excess is not shown. One possible cause, not checked: a hub tick that cost
more than 100 ms while Kraken2 and a Dash tab shared the machine would space
the next tick beyond 2 s.

At scale the tick spacing grows with the tick's cost (section "Scale"): with
129 watched hits a change tick spaces the next at about 2.9 s at 24 samples
and at the 10 s ceiling at 96 samples on the real-time tree. The worst case
there is the window, the skipping tick, the spacing, the reading tick and the
refetch: about 1 + 0.14 + 2.9 + 0.14 + 0.03 = 4.2 s at 24 samples and about
1 + 0.58 + 10 + 0.58 + 0.03 = 12.2 s at 96 (computed from the median change
tick, not measured in a browser).

## Live real-time run

Recorded by the controller, 23:09 to 23:13, `326d9bc`; nanorunner at one
file every 5 s into a new results folder (`P2Gate`); readiness met through
the interface, no override variable set; one Dash tab and one `/v2` tab.
Evidence: `/tmp/nm-phase2-task16/` (`live-server.log`, `reports.tsv`,
`latency.py`, `live-react.png`); browser script
`.superpowers/sdd/verify/p2_gate_start.js`.

The ledger's step 2 line records two barcodes fed; its later correction
says the source folder holds two barcodes, which nanorunner replays in order,
and the 31 files fed before the stop all belonged to the first. The watched
input folder holds `barcode05` only, with 31 files, and all 121 report writes
in `reports.tsv` (31 of them cumulative reports) are `barcode05`'s. One
barcode was classified.

| Reading | Value |
|---|---|
| Start in the Dash tab: React strip left STANDBY (SCREENING IN PROGRESS) | 0.06 s |
| Same: API | 0.2 s |
| Same: Dash header RUNNING / Dash banner | 1.3 s / 3.38 s |
| First cumulative report on disk | 28.9 s after Start |
| ACTION REQUIRED on the API / React page / Dash banner | 30.2 s / 30.37 s / 33.2 s |
| Report on disk to React alert card, 20 arrivals | 1.35 / 2.05 / 3.46 s; 4 above 3.0 s |
| Agreement, one reading | API, React banner and Dash banner showed the same title, subtitle, "Above threshold" names and "Triggered by" attribution (*Francisella tularensis*, `barcode05`) |
| Event streams | one holder of the `nanometa-sse` lock and one pending with two tabs; no connection notice |
| After 31 files | 3 open pipes, 25 threads, no traceback, 4 WARNING lines: three "PATHOGEN ALERT" lines and one, written during the launch's setup, that no Kraken2 taxid mapping had been generated for the database, so validation would use raw NCBI taxids |
| Ctrl-C with both tabs attached | process ended 3.0 s after the signal; run recorded `stopped` / `operator`, 30 files processed, 0 failed tasks; no lock file, no Nextflow process, no traceback or `CancelledError` |

The ledger counts three WARNING/ERROR lines and names only the pathogen
alert warnings; `live-server.log` holds the fourth, the taxid-mapping
warning, which that count did not include. The agreement of the three
surfaces was compared at one reading; the alert panels of Dash and React were
not compared row by row.

## Scale

Hub tick and alert panel cost, measured in this task with a scratch script
(`/tmp/nm-phase2-task16/scale.py`, not committed; results in
`scale-results.jsonl`, log in `scale-run.log`). Nothing was added to
`scripts/perf/`. The script builds a `StateHub` on a backend that reports a
running pipeline, as `scripts/perf/hub_cadence.py` does, loads a 129-entry
watchlist (threat levels cycling critical, high, moderate; alert threshold
10; each entry names a report taxid as `db_taxid`) and times, per change
tick, the whole tick and, inside it, `server_verdict` and
`gather_alert_panel`. A change tick rewrites one sample's newest report and
back-dates the tree past the stability window. Each configuration was run in
three separate processes of five change ticks and five quiet ticks; the
figures are minimum / median / maximum over the fifteen change ticks (and
over fifteen quiet ticks and fifteen `/alerts` bodies).

Two trees:

- Real-time: the `hub_cadence` fixture (real-time cumulative layout, 60
  batches per sample, 300 taxa per report), reused from Task 4. The
  watchlist names the 129 most abundant species of `barcode01`.
- Flat: the shape of Task 13's scale tree (`tests/e2e/conftest.py::scale_dataset`,
  made for 24 and for 96 samples): one report per sample holding the same
  129 species, and its own 129-entry watchlist.

In every run with the watchlist the verdict was ACTION REQUIRED, the panel held 129 hits (43
critical, 43 high, 43 moderate) as 30 cards and 99 hidden, with no panel
error; without it the verdict was NOT SCREENED. No quiet tick built a panel.

| Tree | Samples | Files | Change tick (ms) | of which `server_verdict` | of which `gather_alert_panel` | Quiet tick (ms) | Next tick after a change |
|---|---|---|---|---|---|---|---|
| Real-time | 24 | 4,345 | 141.7 / 144.2 / 149.2 | 122.0 / 125.3 / 130.2 | 0.7 / 0.8 / 0.9 | 16.4 / 16.7 / 17.3 | 2.85 to 2.89 s |
| Real-time | 96 | 17,377 | 576.2 / 583.5 / 618.7 | 504.2 / 508.9 / 539.6 | 2.3 / 2.5 / 2.7 | 66.2 / 67.2 / 90.9 | 10.0 s (ceiling) |
| Flat | 24 | 24 | 68.6 / 69.9 / 72.3 | 64.7 / 65.9 / 68.4 | 0.7 / 0.7 / 0.9 | 0.6 / 0.6 / 0.7 | 2.0 s |
| Flat | 96 | 96 | 266.9 / 273.6 / 299.2 | 251.0 / 257.2 / 283.0 | 2.1 / 2.3 / 2.8 | 0.8 / 0.8 / 1.0 | 5.41 to 5.56 s |
| Real-time, no watchlist | 24 | 4,345 | 86.6 / 89.0 / 90.5 | 69.9 / 71.9 / 73.2 | not built | 16.2 / 16.6 / 17.0 | 2.0 s |
| Real-time, no watchlist | 96 | 17,377 | 336.0 / 341.9 / 357.3 | 268.1 / 274.5 / 284.5 | not built | 64.8 / 65.9 / 73.7 | 6.82 to 6.93 s |

The per-run medians of the change tick were 142.7, 144.3 and 144.1 ms at 24
samples and 591.3, 577.4 and 584.5 ms at 96 (real-time tree). The `/alerts`
body built from the hub's snapshot (model and JSON) took 0.26 to 0.44 ms in
every configuration with the watchlist and was 31,865 B (real-time, 24), 31,896 B (real-time,
96), 32,601 B (flat, 24) and 32,643 B (flat, 96).

The alert panel itself costs 0.7 to 2.8 ms: its per-sample attribution reads
the organisms memo that the verdict's own attribution filled in the same
tick. That holds under ACTION REQUIRED only: under MONITORING the verdict
builds no attribution, and the panel builds the per-sample attribution
itself, about 100 ms at 96 barcodes (the final review's server seat, on this
machine). The cost of 129 hits is in the verdict: at 96 samples on the
real-time tree `server_verdict` takes 509 ms with the watchlist and 274 ms
without it. The server seat profiled a change tick on the 96 x 129 flat tree
with cProfile: about 92% of `server_verdict` (222 of 242 ms under the
profiler) is the per-sample attribution, `_load_per_sample_organisms`, most
of it `_species_df_to_organisms` (141 ms). That code predates this branch;
the Dash banner and the Dash panel use it too.
Task 4 measured the change tick at 140.2 ms (24) and 563.4 ms (96) with 30
hits on the same fixture; with 129 hits it is 144.2 ms and 583.5 ms. The
"next tick" column is `StateHub.next_interval` applied to the median change
tick; during a run in which every tick sees a change, that is the spacing of
the ticks.

DOM, payload and request numbers at 96 barcodes and 129 hits, from Task 13's
report (not re-measured): 1,929 DOM elements on the Dashboard; `/alerts`
32,651 B; `/samples` 10,967 B; in ten runs of the restated first-load
test, before the banner shows, 5 API requests in nine and 10 in one, at most
2 reads per route, 5 routes, no per-card or per-sample request, one event
stream and no health probe (the whole first load is not counted by that
test; see "Visible differences"); one
event stream on the server with two tabs; option click to new URL 8.9 to
10.3 ms. Neither tree has validation results, so the validation label and
detail are in none of those figures. The budget test now carries a
validation summary on every card (the longest badge detail, 182 characters
at 96 samples): 41,234 B against 64,000, with the hub's inputs installed
through seams (fix wave, B8).
Both trees have 129 or 300 taxa per report, not the programme's "about
3,100 taxa".

## A correction to the current interface

Found while porting the alert panel (Task 11; commit `a5c9787`,
`fix(dashboard): a high-risk alert card states the read support of its own
reads`). Dash's high-risk alert card was never passed a read-support value
and took its default, so every high-tier card read "high read support"
whatever its reads. Card text rendered from one high-tier hit, before the
commit:

    12 reads:  HIGH RISK Testus highus 12 DNA matches |  0.50% of sample |  high read support Report

after:

    12 reads:  HIGH RISK Testus highus 12 DNA matches |  0.50% of sample |  low read support Report
    50 reads:  HIGH RISK Testus highus 50 DNA matches |  0.50% of sample |  moderate read support Report
    500 reads: HIGH RISK Testus highus 500 DNA matches |  0.50% of sample |  high read support Report

The view model now computes the read support for the high tier as for the
critical tier; the watched card carries no label and is unchanged. Covered by
`tests/test_alert_panel_dual_rendering.py` (`-k read_support`) and
`tests/test_viewmodels_alerts.py::test_confidence_on_critical_and_high_and_recommendation_not_on_watched`.
This is a change to Dash behaviour, which the plan otherwise forbids; the
controller ruled that a false statement on a detection card outranks that
constraint. The Task 11 server review confirmed the defect at the base
commit. Dash shows the label lower-cased ("low read support"); the API sends
"Low read support" (deferred finding).

## Visible differences from Dash and parity gaps

Differences chosen on purpose:

- Header dot colours. The design rule reserves red for ACTION REQUIRED and
  watched organisms and green for an earned ALL CLEAR, and the controller
  applied it to the header dot: Dash's green (running) and blue become the
  info (blue) family, Dash's red (error) and orange (stopped) the caution
  (amber) family, gray stays neutral. A pipeline error is therefore amber on
  `/v2` where Dash shows it red; the word beside the dot carries the
  distinction (Task 10).
- The readiness badge shows the label Python sends ("N blocking" /
  "N warnings", as Dash does) rather than the plan's "passed/total" (Task 10).
- The first sample option reads "All Samples" (Dash: "All Samples
  (Aggregated)"); before the first readiness result the badge reads "Not
  checked" (Dash: "Checking..."); a negative control is marked "negative
  control" (Dash: "(NC)") (Tasks 10 and 11).
- The Dash high-risk card is passed a recommended action and does not
  render it; the React high-tier card shows it (Task 11; confirmed in the
  final fix wave, whose per-card test pins the Dash card as it is). The
  React watched card lists up to five sample rows inline where Dash shows
  one chip and "+N more" (Task 11).
- On a status from which nothing readable is left (for example
  `{"errors": "boom"}`) the API header reads "Unable to determine backend
  status" where Dash reads the idle text ("Click 'Start Analysis' to begin
  processing"), and in visualization mode STANDBY where Dash reads VIEWING.
  The backend does not write such statuses; parked with a ruling (final
  review, N2).
- When the connection is lost, the notice reads "Connection to the server
  lost. Last contact at HH:MM:SS." ("No contact with the server yet." before
  any contact), and each part of the page that is not current carries
  "Not current, received HH:MM:SS" with the time its own data was received
  (final fix wave, `2f65d9a`). Dash has neither. The live run of 2026-11-27
  23:09 was made before this change and did not exercise the lost state. A
  first capture of the catalogue on 2026-11-28 showed the prominent mark
  with a gap before the comma ("Not current , received"), fixed in `bb9ec71`;
  the capture in `/tmp/nm-catalogue-2026-11-28/` was retaken afterwards.
- The sample selector marks a negative control and unreadable reports, for
  which Task 10 found no mark in Dash's selector, and says when the selected
  sample is not in the results folder (Dash keeps no selection in the URL)
  (Task 10).

Parity gaps:

- The sample selector has no "preliminary N of M" mark for a chunked batch
  sample: `GET /samples` carries no batch-progress field. The verdict's
  subtitle still carries the aggregate clause (Task 10).
- The critical card does not show "TaxID: N", which Dash shows (Task 11).
- Dash's fallback line "Triggered by: names (N of M samples)" has no API
  counterpart (Task 11, out of scope).
- The header shows "Complete" in blue beside the gray "COMPLETE" badge
  (Task 10, deferred).
- Not ported, by the plan's scope note: the sequence and organism tiles, the
  sample table, the quality card, the throughput tile, the general alerts
  list of the alert engine, the pathogen report modal ("View Report"), the
  waiting banner and the help modal (read-only, planned after Gate B);
  acknowledging and dismissing an alert and Export Results (Phase 4). The
  page says "More of the dashboard is in the current interface" with a link
  to `/`. There is no Start, Stop or Continue on `/v2`.
- The first-load request budget: the plan set at most 6 API requests for a
  first load. Over ten natural loads measured in Task 13 before the
  restatement, a first load sent 5 to 10 requests before the banner showed
  and 7 to 11 in all (10 or 11 in nine of the ten, so in some loads one route
  was read three times; the ledger's correction of Task 13 gives 10 to 11,
  leaving out the one load of 7), because the stream's first event
  (`hello`) refetches every query, which covers a change between a response and the
  subscription. The controller kept the refetch and restated the budget for
  the requests made before the banner shows: at most 2 reads per route, at
  most 6 routes and no per-card or per-sample request (Task 13). The
  restated test counts only that phase; nothing bounds the requests after
  the banner shows. This is a budget the plan set and then changed.

## Operator review package

Folder: `/tmp/nm-catalogue-2026-11-28/`, 193 files (18 MB), written by
`scripts/capture_catalogue.py` against a server on the PATHOGEN_DETECTED
synthetic dataset: 190 images of the 95 catalogue entries (light and dark,
one PNG per entry under `light/` and `dark/`, in the groups alert-panel,
alert-samples, connection-notice, header, readiness-badge, sample-list,
sample-select, verdict-banner, verdict-strip), two full-page images
(`catalogue-light.png`, `catalogue-dark.png`) and one PDF of the print layout
(`catalogue-print.pdf`). Every entry carries an "Example" tag and the page an
"Examples only" notice. It was taken last at 00:59 on 2026-11-28, after
`bb9ec71`, which followed the fix wave's changes to the stale marks, the
lost notice and the catalogue's entry titles (`2f65d9a`, C4 of the fix
report). Two earlier captures should not be sent: the one in
`/tmp/nm-catalogue-2026-11-27/` (22:35 on 2026-11-27) shows the earlier
wording, and the first capture of 2026-11-28 (00:51, overwritten) showed the
gap before the comma. `/tmp` is not durable: the
folder should be copied elsewhere before it is sent.

Questions for the reviewer:

1. In `verdict-banner/` and `verdict-strip/`, can you tell at a glance
   whether action is required, and from how far away?
2. Compare `verdict-banner/stale.png`, `verdict-banner/error.png` and
   `connection-notice/lost.png` with the current entries: could a
   not-current or lost-connection state be mistaken for a current result?
3. On the alert cards (`alert-panel/`, `alert-samples/`), are the numbers
   (reads, share of the sample, read support, validation, samples) the ones
   you need to act on, and in the order you need them?
4. Compared with the Dashboard you used during the exercise, is anything
   missing that you rely on in the first minutes of a run? (The parts not
   ported are listed above.)
5. Is any wording unclear, for example "Not current", "Refreshing every
   10 s", "Not checked", "negative control" or "not in this results folder"?
6. Are the dark-theme images and the printed PDF readable, and is it clear on
   paper that these are examples and not results?

Owed by the project owner: sending the package, and recording the date sent
and the comments when they exist. Not sent as of this note.

## Re-based estimate

The programme estimated Phase 2 at 4 to 6 person-weeks ("tooling, design
system and the first complete page") and the migration at 28 to 42
(Phase 3: 6 to 10; Phase 4: 10 to 14; Phase 5: 3 to 4; Phase 6: 1 to 2).

What this phase took, from `git log b67c3e3..d9732db` and the ledger:

- Elapsed wall time: 16:32 (the ledger records the project owner's
  instruction on execution) to 23:16 (the last commit of Tasks 1 to 15),
  6 h 44 min, followed by the controller's gates and live run (23:03 to
  23:13) and this task. The plan was committed at 16:06 (`b67c3e3`) and is
  not counted.
- 16 tasks, 44 commits.
- The work was done by AI agents: one implementer per task (Sonnet for Tasks
  1, 2, 6, 7, 8 and 14; Opus for Tasks 3, 4, 5, 9 to 13, 15 and 16) and 29
  review passes, coordinated by one controller in one session. The ledger
  records one instruction from the project owner during execution (16:32,
  the execution mode and the model tiers); the controller's dispatch for
  this task says the owner answered a handful of questions.
- Reviews found no Critical finding and 20 Important ones (including two
  introduced by a fix diff and found by its re-review), plus minor findings
  the controller re-graded into the fix loop in Tasks 5, 7, 8, 10, 11 and 13.

| Task | Implementer | Commits | Pre-review fixes | Review passes | Fix rounds | Approx. elapsed |
|---|---|---|---|---|---|---|
| 1 Hub event order | Sonnet | 1 | 0 | 1 | 0 | 6 min |
| 2 Header status and tone | Sonnet | 1 | 0 | 1 | 0 | 5 min |
| 3 Alert panel view model | Opus | 2 | 1 | 1 | 0 | 17 min |
| 4 Alerts endpoints | Opus | 2 | 0 | 2 | 1 | 21 min |
| 5 Readiness service | Opus | 2 | 0 | 2 | 1 | 32 min |
| 6 Response fixtures | Sonnet | 1 | 0 | 1 | 0 | 9 min |
| 7 Frontend scaffold | Sonnet | 2 | 0 | 2 | 1 | 19 min |
| 8 Serving `/v2`, wheel | Sonnet | 2 | 0 | 2 | 1 | 14 min |
| 9 Client and event stream | Opus | 4 | 1 | 3 | 2 | 28 min |
| 10 Application shell | Opus | 6 | 2 | 3 | 2 | 65 min |
| 11 Dashboard page | Opus | 10 | 2 | 3 | 1 | 61 min |
| 12 Catalogue | Opus | 2 | 1 | 1 | 0 | 35 min |
| 13 Browser tests | Opus | 5 | 1 | 3 | 2 | 68 min |
| 14 CI | Sonnet | 2 | 0 | 2 | 1 | 26 min |
| 15 Documentation | Opus | 2 | 0 | 2 | 1 | 33 min |
| Total | | 44 | 8 | 29 | 13 | |

"Approx. elapsed" runs from the task's base commit (for Task 1, 16:32) to
its last commit; review time after the last commit is not included, and
Tasks 13, 14 and 15 overlapped. Tasks that needed more than one round:

- Task 9 (two fix rounds): the first fix made a tab without a stream probe
  the server, and introduced a probe that could hang and block later
  probes, which could keep a tab "live" with frozen data for minutes; the
  second round aborts such a probe.
- Task 10 (two pre-review fixes, two fix rounds): the header colours and the
  readiness badge's wording were moved to the reserved-colour rule and to
  Python before the review; the review found sample names that look like
  numbers being dropped by the router, and the controller changed the
  presentation of a lost connection from a screenshot; the re-review found
  the verdict's live region mounted only after data had rendered.
- Task 11 (two pre-review fixes, one fix round, two reviewers): rulings on
  wording to be decided in Python reached the implementer after it had
  finished; the Dash correction above; six minor findings were taken into one
  round because the operator package is built on these components.
- Task 13 (one pre-review fix, two fix rounds): the request budget was
  restated; the review found that the 3 s result held only for a back-dated
  report; the re-review found that the slow tick phase was not exercised.

After Task 15, the phase also took: this note (four commits of its author
and one sentence by another implementer, with two review rounds), a final
review of the whole branch in two seats (no Critical, three Important, 21
Minor), one fix wave of five commits (00:20 to 00:32 on 2026-11-28), one
re-review of it, one follow-up commit (`bb9ec71`) and a last re-review. These are not in the table
or in the ratios below.

What these figures are and are not. Elapsed hours of agents working in
parallel with reviews are not person-weeks and cannot be converted into
them: they include no time of the project owner beyond the questions
answered, no operator review, no field work and no waiting on CI. The
phase's scope was also narrower than the programme's row: four named parts of
the Dashboard (verdict banner, alert panel, sample selector, header status)
and not the whole tab.

The surface this phase covered, in the units the programme uses for later
phases:

- Dash callbacks whose output the React page reproduces: 5
  (`update_status_display`, `update_verdict_banner`,
  `update_pathogen_alert_panel`, `render_readiness_badge`,
  `update_sample_selector_options`), with the readiness callbacks re-pointed
  to one service. `dashboard_tab.py` alone registers 22 callbacks.
- Endpoints added: 3 routes, plus the static `/v2` serving.
- Components built: 19 React components (plus `main.tsx`, `router.tsx` and
  the catalogue).
- No background job was converted.

Of the 16 tasks, 7 built page surface (2, 3, 4, 5, 6, 10, 11); 6 built
infrastructure that later phases reuse (7 scaffold and tokens, 8 serving and
wheel, 9 client and event stream, 12 catalogue, 13 browser tests, 14 CI); the
rest were the hub's event order, documentation and this gate. Over the 7
surface tasks, per reproduced callback: 1.4 tasks, 2.6 review passes, 2.0
pre-review fixes and fix rounds together, and about 42 minutes of elapsed
time (210 minutes in all).

Applied to the surface counts the programme gives, two brackets, neither of
which this phase can choose between:

| Phase | Programme surface | Per reproduced callback | Per page (7 surface tasks and 13 review passes per page) |
|---|---|---|---|
| 3 | 59 callbacks, five tabs | about 83 surface tasks, 153 review passes, 41 h elapsed | about 35 surface tasks, 65 review passes, 17.5 h elapsed |
| 4 | 102 callbacks and 24 background jobs, three tabs | about 143 surface tasks, 265 review passes, 71 h elapsed (the 102 callbacks only) | about 21 surface tasks, 39 review passes, 10.5 h elapsed |

The per-callback figure probably overstates later phases, because this
phase's five callbacks carry the verdict and the alerts and each needed a
view model with a proof that Dash's output did not change; the per-page
figure probably understates them, because a Phase 3 tab holds about twelve
callbacks against this page's five. Both leave out work this phase did not
contain: charts and grids (Phase 3), and state-changing endpoints with a
token and an origin check, a job manager for the 24 background jobs, a
configuration service and forms (Phase 4). The 24 background jobs are not
in the Phase 4 multiplication: this phase converted none, so it gives no
rate per job, and both Phase 4 figures are therefore lower bounds on the
same terms. For a rough sense of
infrastructure, this phase's six infrastructure tasks took 190 minutes of
elapsed time and 13 review passes. Phases 5 and 6 (a field rehearsal with
people; removal of Dash and migration of tests) have no counterpart here and
are not re-based. One phase is one data point.

## Not shown

Owed to a machine or a person this work could not reach:

- The first GitHub run of the new CI jobs (frontend checks, browser tests,
  release build, npm audit); `actions/setup-node@v7` and `playwright install
  --with-deps` are unverified until then.
- The targets re-measured on a field laptop (programme decision 7).
- The air-gapped rig: an install without Node, `/v2` served, fonts resolved.
  The reduced form done here: Task 8 installed a wheel into a fresh virtual
  environment with `PATH=/usr/bin:/bin` on this machine and served `/v2/`
  without Node.
- Linux, and Python 3.11 and 3.12: every run here was Python 3.13 on macOS
  arm64.
- Firefox and Safari: only Chromium was used.
- The operator's review.
- A run to completion with a `/v2` tab open: the live run was ended with
  Ctrl-C after 30 files.
- More than one barcode in a live run (see "Live real-time run").
- The cause of three live arrivals (3.12, 3.33 and 3.46 s) above the 3.03 s
  bound computed for the test server: unexplained (see "Latency").
- A Start from the React page, which does not exist until Phase 4; Stop and
  Continue were not exercised in this phase's live run.
- The 96-barcode drill in a pipeline run: the scale figures come from
  generated trees, and the latency at 24 and 96 samples is computed from tick
  costs, not measured in a browser.
- About 3,100 taxa per report: the scale trees held 129 (flat) and 300
  (real-time).
- Validation results in the payload measurement on a real tree; the budget
  test with a summary on every card uses inputs installed through seams.
- The Dash and React alert panels compared on a pipeline run. The final
  review's server seat showed the Dash panel and the hub's panel
  byte-identical on a synthetic tree, now a committed test; the React
  rendering of the hub's panel is covered by component tests.
- An assistive-technology check by a person: accessibility was checked with
  axe only (no serious or critical violation; a moderate `landmark-unique`
  on the catalogue).
- A laptop that sleeps with the page open: the 35 s silence check now also
  follows the wall clock (fix wave, M2), but sleep was not tried on
  hardware.
- The cost of the readiness probes that the server's lifespan now starts
  with no browser open (`docker info` and `nextflow -version` every 60 s,
  Task 5, note for Gate B): not measured.
- A long run with `/v2` open: the Phase 1 pipe check was not repeated.

Checks that were a reduced form of what the plan asked:

- The browser latency tests use an in-process server with a mock backend,
  not a pipeline; the live latency sample is 20 arrivals on one barcode.
- The first-load request budget was restated rather than met, and only for
  the requests before the banner shows (above).
- The controller's gates ran on `326d9bc` and on `c97c42d`; on `d9732db`
  only the full suite was run, and on `5a95035` the fix wave's implementer
  ran the gates.
- The frontend gates ran on Node 25.7.0, which vitest declares unsupported;
  CI uses `.nvmrc` (26).
- The Dash and React banners were compared at one reading in the live run.

## Known limits after the final review

Recorded in CLAUDE.md or the ledger; none is a Gate B criterion.

- A hub that stalls without dying (for example a filesystem call hanging on
  an unplugged volume) is not visible in the React page: the stream's
  heartbeat continues and the page reads no heartbeat payload, so it stays
  "live" over frozen data. Recorded as a known limit by ruling; a fourth
  connection state was judged too large for the fix wave.
- `blocks_start` on `/run/readiness` and Dash's Start gate can disagree for
  up to one polling interval of the tab (10 s during a run, 60 s otherwise,
  paused while hidden): Dash's Start reads the tab's `readiness-state` copy.
  Phase 4 makes the Start gate read the service.
- The read-support and validation explanations are hover-only, as in Dash;
  making them keyboard reachable is a presentation decision (about 150 tab
  stops at 30 cards), parked for the operator review.
- The fixture loader is still under `frontend/src/test/` although the
  catalogue imports it (19 importers and the fence's excluded-directory
  list would change).
- A wheel built in a checkout that already holds a git-ignored `build/`
  directory from an earlier wheel build takes that directory's files with
  it, including hashed frontend assets of a build that no longer exists.
  Recorded three times: in Task 8 (two old assets in the first wheel), in
  the final fix wave, and in the controller's gate run on `c97c42d`; each
  time the exact-set wheel check failed until `build/` was removed. A
  release built by hand from a used checkout would therefore ship stale
  assets (and stale Python modules) unless `build/` is deleted first or the
  wheel is built from the sdist; CI builds from a clean checkout and is not
  affected. The test's own wheel build has the same dependence on a leftover
  `build/`.
- Parked with rulings in the final review: the header details line has no
  stale mark of its own when only the run-status refetch fails (M4); with
  two tabs, a tab that boots without a configuration can show "Not
  configured" with Start blocked for up to 60 s after it applies one (N1);
  the malformed-status header wording above (N2).

## Final review

Two seats reviewed the whole branch (`b67c3e3..4101e3d`), one for the server
side (including packaging, CI and the Python tests) and one for the
frontend; both read the ledger's deferred findings and triaged them.
Neither found a Critical defect. Three Important findings, and what was
done:

| Finding | Seat | Done |
|---|---|---|
| FE-I1: an alert panel whose last read was empty showed nothing when it was no longer current (no mark, no error) | frontend | `AlertPanel` renders the heading and the "Not current, received HH:MM:SS" mark, and says nothing about what the panel held (`2f65d9a`) |
| FE-I2: the lost notice's time was stamped by every stream event and query success, so an old verdict could carry a time after it was known to have changed | frontend | the notice now states the last contact with the server; each mark states when its own data was received (`2f65d9a`) |
| SV-I1: `blocks_start` was described as what the Start gate answers, while Dash's Start reads the tab's copy, which follows the service only on the tab's polling tick | server | documented with its limit in the response model, the API reference and CLAUDE.md (`4503963`, `466be4c`); no behaviour change |

Verified by the server seat by script: the Dash alert panel at the base
(`b67c3e3`) and at the head differs only by the high card's read support
(section "A correction to the current interface"); the Dash panel and the
hub's panel are byte-identical on a synthetic tree (4 barcodes, a negative
control, 36 hits, a spread-thin second-look hit, three validation states),
now committed as
`tests/test_alert_panel_dual_rendering.py::test_the_dash_callback_and_the_hub_hold_the_same_panel`;
the header status is identical at base and head over 26 statuses and the
readiness badge over 11 states; the OpenAPI schema changed against
`b67c3e3` by addition only; `/v2` keeps its path containment and content
security policy.

The fix wave (`0049888`, `4503963`, `2f65d9a`, `466be4c`, `5a95035`) took
the three Important findings, the nine deferred findings the controller had
labelled "fix before merge" (five confirmed by both seats, four that the
server seat called "should"), an HTTP 500 on `/run/status` for malformed
status fields, the uncalled `_create_pathogen_alert_panel`, stale docstrings
and the frontend Minor items marked should-fix (among them the wall-clock
silence check and a fence keeping `FixedConnectionProvider` in the
catalogue). Its re-review found all 15 points addressed and no new Critical
or Important finding.

One follow-up came after the wave, by a ruling that allows it although the
process names a single wave: a first capture of the catalogue on 2026-11-28
showed the prominent stale mark with a gap before the comma ("Not current ,
received ..."), in the artefact meant for the operator. `bb9ec71` draws the
mark's phrase as one flex item, with a test that fails on the old structure
(two items where one is expected); the frontend suite has 315 tests in 28
files after it, and the capture was retaken. The last re-review, which
covered the follow-up and these notes together, was clean: the notes
accurate up to the fix wave, the Gate B verdicts unchanged and qualified,
and the follow-up a one-element change with a test. Its one deferred
finding was that the notes stopped at the fix wave; these closing lines
answer it.

Left open or parked, each with its ruling in the companion file: hub
liveness (known limit), M4, M12 (hover-only explanations), N1 and N2
(above); the fixture loader's move; two minor test findings of the
re-review (N3, N4); and the out-of-scope observation that while the page
reads "lost", a query just refetched is still marked "Not current" (errs
toward caution, predates the wave).

## Checks of this note

The commit hashes, file paths and test names in this note were checked by
a script (`git cat-file` for each hash, file existence for each path, a
`def` of each test in its named file); routes, the branch name and the
catalogue image names were checked by hand. The numbers were compared by
hand with the ledger, the task reports (kept outside the repository with the
ledger) and the raw output named above; the latency figures were re-derived
by re-running the controller's `latency.py`. A first version of this note
gave three WARNING lines for the live run where the log holds four (found
by review and corrected). The full suite on `d9732db` with both notes in
place: 5857 passed, 142 skipped. The figures of the final review and its
fix wave are taken from their reports and the ledger, not re-measured,
except the catalogue capture, which was made again. The Gate B table was
re-checked against the final review: no verdict changed. The full suite on
`5a95035` with the earlier update in place: 5900 passed, 142 skipped; on
`c97c42d` with these closing lines in place: 5900 passed, 142 skipped.
