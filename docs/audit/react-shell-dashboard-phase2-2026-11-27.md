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
costs, not measured in a browser. (Corrected 2026-11-28: those tick costs
are the cost of every sample changing at once, not of one barcode's report
arriving; see the correction in section "Scale".) The first-load request budget of 6 was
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

Added 2026-11-28: follow-up work on the local branch `feat/react-latency`
lowered the hub's active tick floor, cached the per-sample attribution and
re-measured the latency; it is reported in section "Follow-up, 2026-11-28
(branch feat/react-latency)". Gate B was still undecided when this
sentence was written. Added later on 2026-11-28: the project owner decided
that Gate B passes with conditions; see section "Gate B decision,
2026-11-28".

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
| Latency, report on disk to screen | 3 s or less, localhost (programme) | Browser tests: fast phase 1.886 to 1.935 s, slow phase 2.323 to 2.361 s, computed worst phase about 3.03 s. Live run, 20 arrivals: 1.35 / 2.05 / 3.46 s (min / median / max), 4 of 20 above 3.0 s<br>2026-11-28, after the follow-up (1 s floor): browser tests, ten runs each, 0.881 to 2.022 s over the three cases; live run, 37 arrivals: 0.82 / 1.52 / 2.23 s, none above 3.0 s; computed worst case about 2.05 s on a small tree; at 24 samples about 2.4 s when one barcode's report arrives (arithmetic on follow-up B's tick) and about 3.0 s when every file moves at once; at 96 samples about 6.6 s and about 8.3 s respectively (labels added 2026-11-28, fix round 1 of this update) | Task 13 report; Task 16 step 2<br>2026-11-28: section "Follow-up, 2026-11-28" | not met (2026-11-27)<br>2026-11-28: met for small runs on this machine (not a quiet machine: load average 4.55 at the live run's Start, 4.94 to 12.74 during the browser runs) in one live run and the browser tests; 24 samples: computed below the target for one barcode's report and at the target when every file moves, not measured; 96 samples: not met in either case (computed) |
| Bundle size | initial JS at most 250 kB gzip, CSS at most 60 kB gzip (working budget set by this plan) | 166.2 kB and 39.2 kB on `326d9bc`; 166.3 kB and 39.2 kB on `5a95035` | `npm run size` | met |
| 96-barcode drill: payload | `GET /alerts` at most 64 kB, `GET /samples` at most 16 kB at 96 barcodes with 129 hits | 32,651 B and 10,967 B (real tree, real watchlist, no validation summaries); `/alerts` 41,234 B with a validation summary on every card (inputs installed through seams); 15,780 B for the 96-sample fixture with marks and longer names | Task 13 report; `tests/test_api_alerts.py::test_alerts_payload_budget` (fix wave); Task 6 report | met on generated trees of 129 or 300 taxa per report; not shown at about 3,100 taxa |
| 96-barcode drill: DOM | at most 3,000 elements on the Dashboard | 1,929 | `tests/e2e/test_v2_scale.py::test_dashboard_dom_budget_at_scale`, Task 13 report | met on generated trees of 129 or 300 taxa per report; not shown at about 3,100 taxa |
| 96-barcode drill: first-load requests | at most 6 API requests for a first load (plan); restated in Task 13 for the requests before the banner shows: at most 2 reads per route, at most 6 routes, no per-card request | Ten natural loads (Task 13, before the restatement): 5 to 10 requests before the banner, 7 to 11 in the whole first load (10 or 11 in nine of them, so one route was read three times in some loads). Ten runs of the restated test: 5 requests before the banner in nine, 10 in one; at most 2 per route, 5 routes, 0 per-card | `test_first_load_requests_at_scale`, Task 13 report | not met as first written; met for the pre-banner phase as restated; the whole load is not bounded |
| 96-barcode drill: local interaction | under 100 ms for sample, level or filter changes on loaded data (programme) | 8.9 to 10.3 ms from option click to new URL | `test_sample_select_stays_responsive_at_96`, Task 13 report | met for a sample selection updating the URL; no page in this phase re-renders loaded data on selection, so the target is not exercised |
| 96-barcode drill: hub cost | no numeric target; the 3 s latency target applies at this scale | Hub tick after a change, 129 hits: 144 ms median at 24 samples, 584 ms at 96 (real-time tree); next tick spaced at about 2.9 s and 10 s<br>Corrected 2026-11-28: these are the cost of every sample changing at once; for one sample changed, see the correction in "Scale" | this note, "Scale" | not met for latency at 24 and 96 samples (computed, not measured in a browser) |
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
project owner's decision. (Added 2026-11-28: the follow-up lowered the 2 s
floor to 1 s and kept the factor of 20 and the 1 s window; see section
"Follow-up, 2026-11-28".)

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

Correction, 2026-11-28: the change ticks this paragraph uses (144 ms at 24
samples, 584 ms at 96) re-read every sample, so the worst cases of about
4.2 s and 12.2 s describe the case in which every sample changes at once,
not one barcode's report arriving (see the correction in section "Scale").
The worst cases after the follow-up are in section "Follow-up, 2026-11-28".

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
back-dates the tree past the stability window. [Superseded in part
2026-11-28: the back-dating gives every file a new modification time; see
the correction below the table.] Each configuration was run in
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

**Correction, 2026-11-28 (found in follow-up B; `followup-b-report.md`,
and the ledger line "Follow-up B: CORRECTION").** The change step of this
measurement was `touch_sample` followed by `fx.backdate(root)`, and
`backdate` sets every file of the tree to a new modification time. Every
"change tick" in the table above therefore moved every sample's
fingerprint and parsed every report again. The figures of 144 ms (144.2 ms
median, 24 samples) and 584 ms (583.5 ms median, 96 samples) on the
real-time tree, the per-run medians in the next paragraph, the "next tick"
column and the worst cases computed from them in section "Latency" (about
4.2 s and 12.2 s) are the cost of all samples changing at once. They are
not the cost of one barcode's report arriving, which is the usual event in
a real-time run. The method is stated once for every row, so the other rows
were measured with the same step. Follow-up B measured both steps on this
machine on 2026-11-28 (real-time tree of 60 batches and 300 taxa per
report, 129-entry watchlist, ACTION REQUIRED with 129 panel hits, three
processes of five change ticks, median of the 15; the load average was not
recorded, and the report states that nothing else heavy was running), on
`f0e1d36` (before its change) and `2c1bc29` (after it):

| Change step | Samples | Hub tick on `f0e1d36` (ms) | Hub tick on `2c1bc29` (ms) | Next tick, `f0e1d36` -> `2c1bc29` (2 s floor) |
|---|---|---|---|---|
| one sample changed | 24 | 82.8 / 86.5 / 93.5 | 61.0 / 67.2 / 70.3 | 2.0 s -> 2.0 s |
| one sample changed | 96 | 343.5 / 350.8 / 410.0 | 254.3 / 263.4 / 296.6 | 7.02 s -> 5.27 s |
| all files moved (this section's step) | 24 | 132.2 / 133.7 / 136.5 | 134.6 / 136.6 / 139.5 | 2.67 s -> 2.73 s |
| all files moved (this section's step) | 96 | 535.3 / 543.0 / 611.7 | 548.0 / 558.6 / 596.6 | 10.0 s -> 10.0 s |

Figures are min / median / max. The same step on the same machine gave
144.2 and 583.5 ms here (2026-11-27, `d9732db`) and 133.7 and 543.0 ms in
follow-up B (2026-11-28, `f0e1d36`); follow-up B's is the later
measurement. Before the follow-up, one barcode's report arriving therefore
cost 86.5 ms at 24 samples and 350.8 ms at 96, and the hub spaced its next
tick at 2.0 s and 7.02 s. The figures after the follow-up are in section
"Follow-up, 2026-11-28".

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
hits on the same fixture; with 129 hits it is 144.2 ms and 583.5 ms
[all samples changing at once; see the correction of 2026-11-28 above]. The
"next tick" column is `StateHub.next_interval` applied to the median change
tick; during a run in which every tick sees a change, that is the spacing of
the ticks. [Superseded in part 2026-11-28: that spacing holds for a run in
which every sample changes on every tick; see the correction above.]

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
  `build/`. Resolved 2026-11-28 by `f0e1d36` (follow-up A): the documented
  recipe (`docs/developer-guide.md`, CLAUDE.md) and the test's wheel build
  use `python -m build` with no flag, which builds the wheel from the sdist
  in a temporary directory, so `build/lib` is never read; see section
  "Follow-up, 2026-11-28".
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

## Follow-up, 2026-11-28 (branch feat/react-latency)

Added on 2026-11-28. This section reports work done after the rest of this
note was written; the sections above keep their text of 2026-11-27, with
dated corrections and pointers where they repeat a figure that changed.

At 01:14 on 2026-11-28 the project owner answered "continue as
recommended". The controller read that as the items of the closing report
that need no decision from the owner: (A) remove the stale `build/` trap;
(B) reduce the hub's change-tick cost at scale; (C) lower the hub's active
tick floor from 2 s to 1 s, keeping the factor of 20; (D) re-measure and
update this note. Gate B, the latency target and sending the catalogue stay
the owner's (ruling in the companion file). The work was done on a new
local branch, `feat/react-latency`, from `2549455`
(`feat/react-migration-phase1`), which holds this note's last code state
`c97c42d`. Before this section was written the branch held 12 commits
(`git log --oneline 2549455..a6886ce`). It has not been pushed, so no CI
run exists for it. Each item was implemented by one agent and reviewed by
another; C needed three fix rounds. Sources: the ledger's lines beginning
"Follow-up" and the reports and reviews `followup-a-report.md`,
`followup-b-report.md`, `followup-b-review.md`, `followup-c-report.md`,
`followup-c-review.md`, `followup-c-rereview.md`, `followup-c-rereview2.md`
and `followup-c-rereview3.md`, all in the plan workspace
`.superpowers/sdd/2026-11-27-react-migration-phase2-shell-and-dashboard/`
(git-ignored), and the live run's evidence in
`~/nanometa-latency-run-2026-11-28/`.

### What was done

**A, packaging (`f0e1d36`).** The wheel is built from the sdist
(`python -m build` with no flag, which builds it in a temporary directory),
so a leftover `build/lib` is never read. The recipe is written in
`docs/developer-guide.md` ("Building a wheel by hand") and CLAUDE.md; the
release workflow already used it and is now pinned by
`tests/test_ci_workflows.py::test_release_builds_the_wheel_from_the_sdist`.
The new test `tests/test_wheel_ships_assets.py::TestLeftoverBuildDirectoryIsIgnored`
failed with the old `--wheel` recipe and a planted stale `build/lib` (the
wheel held `nanometa_live/web/dist/assets/Stale-AAAAAAAA.js`) and passes
with the flag-less build. Full suite 5902 passed, 142 skipped. The review
found no Critical or Important finding.

**B, per-sample attribution (`2c1bc29`).** Each sample's organism rows are
cached on the frame that the loader's own mtime cache holds for that sample
(new read-only accessor `cached_kraken_frame` in `classification_loaders.py`;
the cache in `app/utils/organisms_memo.py`). Rows are reused only when the
frame the loader answers with on the current call is the object the rows
were registered against; a changed, transient or canonical answer is
derived again. Seven new tests in `tests/test_sample_organisms_cache.py`,
each failing on `f0e1d36` by its own assertion; full suite 5909 passed, 142
skipped. The review found no Critical or Important finding; its probe with
one writer and eight readers made 986 consistency checks and found 0
inconsistent, and it measured the equality check at 0.07 ms per
3,100-taxon sample against 5 to 12 ms for a derivation. While measuring, B
found that the "change tick" of section "Scale" was the all-changed case
(correction in that section).

**C, hub floor (`0e0f6d4`, documentation `981b811`).** `ACTIVE_TICK_S` was
lowered from 2.0 to 1.0 s; the factor of 20 and the 10 s ceiling are
unchanged. `scripts/perf/hub_cadence.py` divided its share column by the
floor and now divides by `StateHub.next_interval` (in the code commit).
Full suite 5910 passed, 142 skipped; browser tests 20 of 20, twice.

The lower floor exposed faults in the Dash interface, and three fix rounds
followed:

- Fix round 1 (`615048a`, documentation `cbb3f9e`). The alert panel and the
  Sample Quality card skipped a refresh within 2 s of the last through a
  process-wide timer (`should_skip_update`, `app/utils/debounce.py`). At the
  1 s floor every fresh report moves a tab's fingerprint twice, 1.010 to
  1.015 s apart (settling, then settled; 4 of 4 writes measured in-process),
  so the second of the two changes was dropped every time: the alert panel
  waited for the next interval tick (up to 10 s during a run) and the
  quality card for the next change. At the 2 s floor a second change came
  for 1 of 4 writes, 2.016 s after the first, and passed. This drop is a
  consequence of the floor change. Found in the same round and older than
  the follow-up (the ledger: "PRE-EXISTING"): with two Dash tabs the same
  change was dropped for the second tab (the alert panel stale until the
  render memo's 120 s, the quality card with no backstop), as was a second
  watchlist toggle within 2 s; and the sample list
  (`update_available_samples`) could go stale for a second tab when the
  interval tick was listed first among the triggers. Fix: a process-wide
  time debounce applies only to an invocation fired by the interval tick
  alone (`interval_tick_debounced`); every other invocation renders; the
  sample list uses `interval_tick_is_redundant`; the quality card has no
  debounce. New `tests/test_debounce_keeps_tab_news.py`: 8 failed and 3
  passed on `981b811`, 11 passed after. Full suite 5921 passed, 142 skipped.
- Fix round 2 (`dc7cd35`, `6f9f051`, documentation `3ef1a3f`). Three Dash
  callbacks held what was last shown in the process rather than in the
  tab; all three are older than the follow-up. The sample selector's
  signature (`_last_selector_signature`, from `47a4291`): a second tab kept
  its old options, no-output marks and batch badges until the signature
  changed again, and after the last change of a run for good. The
  on-demand validation results (`main_tab._od_results_fp`): a second tab's
  Store stayed empty; that Store has no Input consumer, so the defect was an
  empty merge base for the next on-demand run, not a screen (second
  re-review). The analysis-error toast (`progress._last_analyze_error`):
  shown in the first tab only. Each now compares with the tab's own Store
  (`sample-selector-signature`, the tab's on-demand results Store,
  `analyze-error-toasted`). `6f9f051` makes only the id `update-interval`
  count as the interval tick. A fourth such value,
  `startup._taxid_mapping_db_path`, was left as a strict xfail (see "What
  remains open"). Full suite 5932 passed, 142 skipped, 1 xfailed.
- Fix round 3 (`fd03991`, `3edf450`, documentation `a6886ce`). Round 2 had
  also found that the selector's signature buckets the freshness map's
  timestamps as if they were ages, so its freshness column read "stale" for
  every sample with data and a change of band never rebuilt the options,
  and had changed it to use ages. The second re-review simulated that change
  with the real bucket function: the options would be rebuilt on 100% of
  10 s ticks at 24 barcodes with one file every 90 to 180 s per barcode, on
  85% at one file every 400 s, and on about 100% at 96 barcodes. That is the
  "rewritten on every poll" condition of the incident of 2026-08-19, which
  starved the selected-sample Store and the metric tiles for whole runs.
  The effect in a browser was not measured. The change was reverted
  (`fd03991`): the signature's freshness column is as at `cbb3f9e`
  (effectively constant) and the per-tab Store is kept, because the change
  was not asked for, sits on a latency branch, and its failure mode is a
  known incident, while a lagging band in a label is the smaller harm. The
  mis-bucketing is recorded as a known defect (strict xfail
  `test_a_freshness_band_change_rebuilds_the_options` and a CLAUDE.md line),
  and `test_ages_advancing_across_a_band_boundary_rewrite_nothing` pins that
  ages crossing a band boundary rewrite nothing. `3edf450` moved round 2's
  on-demand results cache to `app/utils/on_demand_results.py`, wired it into
  both reset paths as CLAUDE.md's cache rule requires, bounded it to 8
  directories and keyed it per folder on name, `st_mtime_ns`, size and inode
  of each result file. Two faults in that cache were found and fixed with
  failing tests: a rewrite within one mtime tick was served from the cache
  (the key at `3ef1a3f` was name and mtime only), and a NaN in a result
  made every tick rewrite the Store (Dash serialises NaN as null). The
  cache-inventory fence now watches `main_tab.py` and the new module. Full
  suite 5935 passed, 142 skipped, 2 xfailed; browser tests 20 passed. The
  third re-review approved the round.

### Measurements

All on the machine of section "Conditions" (MacBook, Apple M3 Pro, 11 CPUs,
18 GB, macOS 26.2), 2026-11-28. None is a guarantee.

Hub tick after one sample changed, before and after B (follow-up B report;
real-time tree of 60 batches and 300 taxa per report, 129-entry watchlist,
ACTION REQUIRED with 129 panel hits; three processes of five change ticks,
min / median / max over the 15; load average not recorded, the report
states that nothing else heavy was running; next tick by the 2 s floor then
in force):

| Samples | Hub tick on `f0e1d36` (ms) | Hub tick on `2c1bc29` (ms) | of which verdict, `f0e1d36` -> `2c1bc29` (ms, median) | Next tick, `f0e1d36` -> `2c1bc29` |
|---|---|---|---|---|
| 24 | 82.8 / 86.5 / 93.5 | 61.0 / 67.2 / 70.3 | 67.8 -> 49.0 | 2.0 s -> 2.0 s |
| 96 | 343.5 / 350.8 / 410.0 | 254.3 / 263.4 / 296.6 | 281.0 -> 193.3 | 7.02 s -> 5.27 s |

CPU shares at the 2 s and 1 s floors (follow-up C report, section 1;
scratch script `/tmp/nm-fu-c/shares.py` on `hub_cadence.measure` and
`scaling_bench.measure`, real-time tree of 60 batches and 300 taxa per
report, hub without a watchlist; quiet tick median of 15, change tick and
one tab's refresh (incremental scenario, figures built) median of 5 per
process; three processes, 09:30 to 09:31, 1-minute load average 3.74, 4.38
and 3.88 before each; median over the processes; interval
`min(10, max(floor, 20 x cost))`; a share is a cost divided by its interval;
the "changing" columns are for a run whose results change on every tick).
The "Change tick" column, and the change intervals and hub shares derived
from it, are the every-file-moved case: `hub_cadence.measure` calls
`touch_sample` for one sample and then `backdate(root)`, which re-dates
every file of the tree, so every sample is read again on that tick (the
step the correction in "Scale" describes). The "One tab's refresh" column
is the one-sample case: the scratch script calls
`scaling_bench.measure(spec, "incremental", ...)`, whose preparation
(`_prepare` in `scripts/perf/scaling_bench.py`) runs one warm poll and then
`touch_sample` for one sample only, which re-dates that one report (labels
added 2026-11-28, fix round 1 of this update, from the two scripts):

| Samples | Change tick (ms) | One tab's refresh (ms) | Floor | Change interval (s) | Hub share, changing (%) | Per-tab share, changing (%) | Hub share, quiet (%) |
|---|---|---|---|---|---|---|---|
| 2 | 10.8 | 39 | 2 s | 2.00 | 0.5 | 2.0 | 0.1 |
| 2 | 10.8 | 39 | 1 s | 1.00 | 1.1 | 3.9 | 0.1 |
| 24 | 93.6 | 162 | 2 s | 2.00 | 4.7 | 8.1 | 0.8 |
| 24 | 93.6 | 162 | 1 s | 1.87 | 5.0 | 8.7 (max 9.2) | 1.7 |
| 96 | 346 | 592 | 2 s | 6.92 | 5.0 | 8.5 | 3.3 |
| 96 | 346 | 592 | 1 s | 6.92 | 5.0 | 8.5 | 5.0 |

The hub's own share stays at or below 5.0%, the 1/20 the factor of 20 was
written to keep. No per-tab bound is written anywhere (follow-up C review);
8.7% at 24 samples is what the factor of 20 gives, against 9.0% at 96
samples by the figures of 2026-11-27. The per-tab share divides a
one-sample refresh by an interval derived from the every-file-moved tick.
A one-sample tick is cheaper, so its interval is shorter where the factor
binds, and the same refresh is then a larger share of a core than the table
states (computed in the next paragraph). At 96 samples a quiet tick costs 66 to
67 ms, so the factor already spaces quiet ticks to 1.31 to 1.34 s there.
With the floor at 1 s a fresh report reaches each Dash tab as two refreshes
(settling, settled); the table counts one refresh per hub change.

**Per-tab share when one barcode's report arrives (arithmetic, added
2026-11-28 in fix round 2 of this update; computed, not measured).** A share
here means a run whose results change on every hub tick; a run of one file
every 5 s on a few barcodes does not reach that, and for it the figure that
applies is that each tab spends one refresh of the stated milliseconds (39,
162 or 592 ms) each time a report arrives. The share is refresh / interval.
Two ways to bound it:

- From follow-up C's figures alone. The interval cannot be shorter than the
  floor, so the share is at most refresh / floor. At the 1 s floor that is
  39 / 1000 = 3.9% at 2 samples and 162 / 1000 = 16.2% at 24. At 96 samples
  592 / 1000 is not a useful bound: there the interval is set by the factor
  of 20 (20 x tick), for any tick above 50 ms, and the estimate below is
  used. At the 2 s floor the bound is refresh / 2.0 s, and at 24 samples it
  is reached whichever step is used: 20 x 67.2 ms = 1.344 s and 20 x 86.5 ms
  = 1.73 s (follow-up B's one-sample ticks after and before its change), and
  20 x 93.6 ms = 1.872 s (every file moved) are all under 2 s, so the floor
  sets the interval and the share is 162 / 2000 = 8.1%, the table's own
  figure.
- With follow-up B's one-sample ticks. Those ticks were taken with 129
  watched hits; C's refresh figures come from a hub and tree without a
  watchlist, so the two come from different conditions. A one-sample tick
  without a watchlist would be cheaper, which shortens the interval further,
  down to the floor.

| Samples | Tick, one sample changed (follow-up B) | Interval at the 1 s floor, min(10, max(1, 20 x tick)) | One tab's refresh (follow-up C) | Per-tab share |
|---|---|---|---|---|
| 24 | 67.2 ms (`2c1bc29`) | 1.344 s | 162 ms | 162 / 1344 = 12.1% |
| 96 | 263.4 ms (`2c1bc29`) | 5.268 s | 592 ms | 592 / 5268 = 11.2% |
| 96 | 350.8 ms (`f0e1d36`, before follow-up B) | 7.016 s | 592 ms | 592 / 7016 = 8.4% |

The last row shows a consequence of the factor of 20: making the hub's tick
cheaper shortens the interval, so each tab refreshes more often and its
share rises (8.4% before follow-up B, 11.2% after it, at 96 samples).

- 2 samples: 3.9%, as the table states; the floor sets the interval (C's
  change tick is 10.8 ms), and 3.9% is also the bound refresh / floor.
- 24 samples: computed between 8.7% (every file moved) and about 16%
  (interval at the floor), about 12% with the 129-hit one-sample tick,
  against 8.1% at the 2 s floor.
- 96 samples: about 11% with follow-up B's tick, against the table's 8.5%;
  the floor makes no difference there.

None of these was measured in a browser. What this does to follow-up C's go
decision, without re-deciding it: C's report judged the stop rule on the
8.7% at 24 samples and on the ratio the rule gives wherever the factor binds,
refresh / (20 x tick); with the one-sample tick that ratio is about 12% at 24
samples and about 11% at 96 by the arithmetic above. No per-tab bound is
written anywhere. Whether that share is acceptable is the project owner's
decision; the floor change is one commit (`0e0f6d4`), which reverts cleanly
for code and tests but not for the documentation (corrected 2026-11-28: see
"Reverting the floor" for the four steps), and the Dash fixes of the three
fix rounds stand without it.

Browser tests under the 1 s floor (follow-up C report, section 3; the three
latency tests of Task 13, ten processes, about 09:48; 1-minute load average
at the start of the runs 6.09, 5.37, 5.22, 5.20, 4.94, 7.17, 6.38, 7.77, 9.47
and 12.74, another project's minimap2 jobs running), beside the 2 s floor of
2026-11-27 (section "Latency"):

| Case | 1 s floor, min / median / max (s) | 2 s floor, 2026-11-27 (s) |
|---|---|---|
| Report already settled | 0.881 / 0.921 / 0.945 | 1.911 to 1.935 |
| Fresh report | 1.837 / 1.939 / 2.022 | 1.886 / 1.895 / 1.906 |
| Fresh report written 0.3 s before a tick | 1.325 / 1.333 / 1.380 | 2.323 / 2.337 / 2.361 |

All 30 passed. A first loop at 09:37, at a 1-minute load of 9.1 to 14.7,
gave 0.840 / 0.911 / 0.921, 1.785 / 1.917 / 2.130 and 1.317 / 1.327 /
1.374 s and is kept as a loaded-machine reference. One run of the browser
suite after each fix round gave 0.936 / 1.949 / 1.367 s (round 1, load
9.44), 0.938 / 1.947 / 1.355 s (round 2, load 7.02) and 0.942 / 1.960 /
1.356 s (round 3, load 6.03) for the settled, fresh and 0.3 s cases.

Live real-time run (controller, ledger "Follow-up D step 1" and
`~/nanometa-latency-run-2026-11-28/latency.txt`), beside the run of
2026-11-27 (section "Live real-time run"):

| Reading | 2026-11-27 | 2026-11-28 |
|---|---|---|
| Time; head | 23:09 to 23:13; `326d9bc` (2 s floor) | 09:55 to 09:59; `981b811` (attribution cache, 1 s floor) |
| Load average | not recorded | 4.55 (1 min), 8.80 (5 min), 8.78 (15 min) at Start; 4.4 at the end; another project's job running |
| Input | nanorunner, one file every 5 s, folder `P2Gate` | nanorunner, one file every 5 s, folder `P2Latency` |
| Files processed; barcodes | 30; `barcode05` only | 43; `barcode05` fully, `barcode06` partly; 0 failed tasks |
| Report on disk to React alert panel, arrivals | 20 | 37 |
| Min / median / max (s) | 1.35 / 2.05 / 3.46 | 0.82 / 1.52 / 2.23 |
| Arrivals above 3.0 s | 4 (3.01, 3.12, 3.33, 3.46) | 0 (none above 2.5 s) |
| First 20 arrivals, min / median / max (s) | as above | 1.27 / 1.54 / 2.23 |
| Start to SCREENING IN PROGRESS: React / API / Dash banner (s) | 0.06 / 0.2 / 3.38 | 0.07 / 0.2 / 3.5 |
| First cumulative report after Start (s) | 28.9 | 28.5 |
| ACTION REQUIRED: API / React / Dash banner (s after Start) | 30.2 / 30.37 / 33.2 | 29.8 / 30.05 / 29.98 |
| At the end | 3 open pipes, 25 threads | 3 open pipes, 23 threads; no traceback or `CancelledError` |
| Ctrl-C with both tabs attached to process end (s) | 3.0 | 2.15; run recorded `stopped` / `operator`; no lock file, no Nextflow process |

Both runs had one Dash tab and one `/v2` tab, the Bioshield database, the
`nanometa-spike` environment and Chromium through the Playwright plugin;
both had one holder of the `nanometa-sse` lock and one pending, and no
connection notice. On 2026-11-28 the measure took, for each change of the
React page, the first cumulative report written since the previous change
(`latency.py`); the measure from the last report written before the change
gave the same count, minimum, median and maximum (37 arrivals,
0.82 / 1.52 / 2.23 s). The ledger's caveat: "The 0.82 s arrival is below
the 1 s stability window; it falls where barcode06's first files arrived (33
files of barcode05, then barcode06), so that page change probably followed
another report of the two-barcode tree and not the cumulative report it is
paired with. Not investigated."

The run's head, `981b811`, is before the Dash fixes of the three fix
rounds. Those commits changed files under `nanometa_live/app/` (Dash
callbacks and utilities), one reset path in `core/utils/loader_utils.py`
(it now also clears the on-demand results cache) and
`scripts/perf/instrument.py`, and nothing under `nanometa_live/api/`,
`nanometa_live/viewmodels/` or `frontend/` (`git diff --stat
981b811..a6886ce`). The React figures were not re-measured after them. They
are expected not to change, because the React page reads the API, which
those commits did not touch; this is an expectation, not a result. The Dash
banner's figures in this run are from before those fixes.

### The latency criterion after the follow-up

Against the target of 3 s or less from a report on disk to the screen
changing:

- Small runs: met on this machine, in one live run (37 arrivals, maximum
  2.23 s) and in the browser tests (maximum 2.022 s over the 30 timings of ten
  runs); the machine was not quiet (load average 4.55 at the live run's
  Start, 4.94 to 12.74 at the start of the browser runs). Computed
  worst case about 2.05 s: 2 x (1 s + 11 ms work) + 30 ms for the event,
  refetch and render (follow-up C report).
- 24 samples: computed below the target when one barcode's report
  arrives (about 2.4 s) and at the target when every file moves at once
  (about 3.0 s); neither was measured in a run or a browser.
- 96 samples: computed about 6.6 s when one barcode's report arrives and
  about 8.3 s when every file moves at once: not met in either case, and
  not measured in a run or a browser.

How the two cases are computed. Follow-up C's formula, for an interval
above the 1 s floor, is: worst case = 1 s window + interval + tick + 0.03 s
for the event, refetch and render, with interval = min(10 s, max(1 s,
20 x tick)) (follow-up C report, section 3). The every-file-moved case uses
follow-up C's change ticks, 93.6 ms at 24 samples and 346 ms at 96, from
`hub_cadence.measure`, which touches one sample and then re-dates every
file of the tree: 1 + 1.87 + 0.094 + 0.03 = about 3.0 s, and 1 + 6.92 +
0.346 + 0.03 = about 8.3 s (follow-up C review, which gives the 96-sample
sum without the 0.03 s as 8.27 s). The one-sample case is arithmetic added
in fix round 1 of this update, not a figure from a report: it puts
follow-up B's measured ticks after one sample changed (67.2 ms at 24
samples and 263.4 ms at 96, on `2c1bc29`; real-time tree of 60 batches and
300 taxa per report, 129-entry watchlist with 129 hits, median of 15 ticks
over three processes) into the same formula. At 24 samples the interval is
max(1 s, 20 x 0.0672 s) = 1.344 s, and 1 + 1.344 + 0.0672 + 0.03 = 2.44 s,
about 2.4 s. At 96 samples it is 20 x 0.2634 s = 5.268 s, and 1 + 5.268 +
0.2634 + 0.03 = 6.56 s, about 6.6 s. Caveats: the two trees have the same
layout, batch count and taxa (real-time cumulative, 60 batches, 300 taxa per
report), but
follow-up B's carries the 129-entry watchlist, which adds verdict and
attribution work, and follow-up C's hub has none, so the one-sample figures
include work the every-file-moved figures do not. Follow-up B measured with
the 2 s floor in the code. The tick's cost does not depend on the floor:
`ACTIVE_TICK_S` is read only by `StateHub.next_interval` (`api/hub.py`),
both scripts time direct calls of `hub.tick()` and apply `next_interval` to
the cost afterwards (follow-up B report, "Next tick is
`StateHub.next_interval(True, median)`"; `scripts/perf/hub_cadence.py`),
and the floor change touched only that constant (follow-up C review). The
tick cost on the later commits was not re-measured. The per-tab refresh for the one-sample case on B's tree was
not measured.

What remains of the 96-sample tick is loader filesystem work (cProfile of
one tick after one sample changed, 413 ms under the profiler, follow-up B
report): per-sample fingerprints in a new epoch 180 ms (99 calls of
`_get_path_fingerprint`, 54,147 `os.stat` calls in the tick taking 131 ms),
the freshness walk (`check_data_freshness`) 93 ms, and aggregate report
discovery (`_discover_all_sample_reports`) 66 ms; row derivation no longer
appears. Follow-up B's brief kept the loader caches out of scope.

Nothing at 24 or 96 samples was measured in a live run or in a browser;
those lines are computed from hub tick costs on generated trees.

### Reverting the floor

Correction, 2026-11-28 (final review of the branch): this note said the
floor commit `0e0f6d4` can be reverted alone. That holds for the code and
the tests only. `git revert 0e0f6d4` applies without a conflict, but it also
undoes the `hub_cadence.py` share fix that sits in the same commit and it
leaves the documentation stating a 1 s floor; `git revert 981b811` (the
floor's documentation commit) conflicts in CLAUDE.md, because later commits
rewrote the same bullet. Returning to the 2 s floor takes four steps:

1. `git revert --no-edit 0e0f6d4`. It restores `StateHub.ACTIVE_TICK_S =
   2.0` and its comment, the 2 s cases of
   `tests/test_state_hub.py::TestTickIntervalFollowsCost`, the e2e
   docstrings, and the old `render()` of `scripts/perf/hub_cadence.py`.
2. Keep the share fix: `git show 0e0f6d4 -- scripts/perf/hub_cadence.py |
   git apply`, then commit. The script is then identical to the branch
   head's (its hub column divides the quiet tick by the interval the hub
   uses, `StateHub.next_interval`, rather than by the floor).
3. Edit by hand, in CLAUDE.md's hub bullet ("A quiet hub tick is one
   `check_data_freshness` call ..."): "every 1 s (`ACTIVE_TICK_S`) or 20
   times the cost of its last tick" (to 2 s); "so the floor was lowered to
   1 s on 2026-11-28 (...)" (add that it was returned to 2 s, when and why);
   and drop "Returning to the 2 s floor is not one revert: see the recipe
   ...". In `docs/api-reference.md`, the paragraph "The state hub behind the
   stream ticks every 10 s ...": "During a run it ticks every 1 s (2 s
   until 2026-11-28)" and its interval figures (at a 2 s floor: 2.0 s at
   2 samples; 2.0 s at 24 and about 5.3 s at 96 when one barcode's report
   arrives; 2.0 s at 24 and about 7 s at 96 when every file changes). The
   other passages that name the 1 s floor are dated measurements or
   conditionals ("With the floor at 1 s ...", "Browser latency with the
   1 s floor", the dated docstring of `StateHub.next_interval`) and stay
   true; this note and the decisions note are dated records.
4. Nothing else. The Dash fixes (`615048a`, `dc7cd35`, `6f9f051`,
   `fd03991`, `3edf450`, `f622a0b`) do not depend on the floor: they
   remove drops that also occurred at 2 s (a second tab, a merged
   watchlist toggle) and stay.

Verified in a scratch clone (`git clone -q --no-hardlinks`, branch head
carrying this section) with steps 1 and 2: no conflict;
`pytest tests/test_state_hub.py tests/test_debounce_keeps_tab_news.py`
passed and `python -m scripts.perf.hub_cadence --help` ran (the figures are
in `followup-final-fix-report.md`). A cleaner route that makes step 2
unnecessary would need the share fix out of `0e0f6d4`, which only a history
rewrite gives; a later commit cannot stop the revert from reversing that
hunk.

### What remains open after the follow-up

The ledger's deferred findings of the follow-up, grouped (each is listed in
the companion file):

- Packaging test (A): the new test moves a pre-existing `build/` aside with
  `shutil.move` into a pytest temporary path, possibly on another
  filesystem, so an interrupted run can lose the original `build/` (a
  regenerable artefact); concurrent builds under pytest-xdist share the
  source tree's egg-info (predates A); `docs/developer-guide.md` does not
  say that the recipe does not clean `dist/`.
- Attribution cache (B): its cap comes from the calling build, so two
  results directories of unequal size evict each other's entries
  (performance only); the CLAUDE.md bullet's "about 0.05 ms more per sample"
  understates the measured 0.12 to 0.16 ms; cached rows are about 0.92 MB
  per 3,100-taxon sample, about 88 MB at 96 samples, outside the frame byte
  budget and stated nowhere else; once canonical JSON is current after a
  session ends, every sample is derived on every build; no concurrency test
  is committed.
- Hub and debounce (C): the C report's "about 2.4 s at the 67 ms tick" was
  withdrawn in the report because it mixed two trees and explained the
  difference the wrong way round (not in CLAUDE.md); the 67 ms is follow-up
  B's one-sample tick with 129 watched hits, and the one-sample arithmetic
  in "The latency criterion after the follow-up" uses it with its tree
  stated; no browser-test
  bound would catch a return to a 2 s floor (only
  `tests/test_state_hub.py::TestTickIntervalFollowsCost::test_the_floor_is_one_second`
  guards it); the `hub_cadence.py` share fix sits in the code commit, so
  reverting the floor reverts it too (step 2 of "Reverting the floor" keeps
  it); the share script is outside the
  repository; the fence against bare `should_skip_update` calls misses
  aliased imports, `CallbackThrottler` and memos of other shapes; the tests'
  clock fixture patches `time.time` for the whole process; with two tabs on
  different results directories whose interval phases fall within 2 s, the
  later tab's interval backstop is debounced on every tick (its own changes
  still render; predates the fix, narrowed by it); unused debounce imports
  remain in nine modules; `interval_tick_is_redundant` classifies triggers
  by substring while `fired_by_interval_only` uses the exact id. Two
  deferred items were later addressed in the fix rounds: a test of the
  initial call of `interval_tick_debounced` (round 2) and a callback-level
  no-rewrite test with a non-empty freshness map (round 3).
- The selector's freshness labels: a label's band ("now", "recent") lags
  until another change rebuilds the options, as on `dev`; strict xfail
  `test_a_freshness_band_change_rebuilds_the_options`. Changing it needs a
  browser measurement of the rebuild rate at 24 and 96 barcodes.
- A second tab's taxid-mapping Stores (`startup._taxid_mapping_db_path`;
  strict xfail in `tests/test_process_memos_per_tab.py`): they are filled in
  the first tab only, so in other tabs the watchlist edit modal's Kraken2
  fields and the Preparation tab's database cards are empty, and Scan
  Database in another tab has the same gap. Detection and the Watchlist
  pathogens table are not affected: they read the process singleton.
- Three caches outside the cache-inventory fence's watched modules and not
  in both reset paths: `dashboard_helpers._unmeasured` (in neither),
  `dashboard_helpers._pathogen_check_memo` and
  `pathogen_database._dangerous_check_memo` (perf reset only); all
  content-keyed; older than this branch.
- The on-demand results cache: a same-size in-place rewrite of a result
  within one mtime tick is still not seen by its key; it evicts first in,
  first out, not least recently used (one re-parse after 8 newer
  directories); when every result file is malformed only the first tab
  shows the skipped-files toast (older than the fix).

Open decision for the project owner: whether the per-tab CPU share at the
1 s floor when one barcode's report arrives (computed about 12% at 24
samples and about 11% at 96, against the 8.7% and 8.5% first reported; see
"Per-tab share when one barcode's report arrives" under "Measurements") is
acceptable, or whether the floor is returned to 2 s (the steps are in
"Reverting the floor"; `0e0f6d4` does not revert alone).

Owed from the first part of this note and still owed: the first GitHub run
of the CI jobs; the targets re-measured on a field laptop; the air-gapped
rig; Linux and Python 3.11 and 3.12; Firefox and Safari; the operator
review (the package was copied to `~/nanometa-catalogue-2026-11-28/`, 193
files, 18 MB, so that it survives a reboot; not sent). The cause of the
three arrivals of 2026-11-27 above 3.03 s was not investigated in the
follow-up.

### What this does not change

Gate B is still undecided and is the project owner's decision. (Decided
later the same day: see section "Gate B decision, 2026-11-28".) The Gate B
table's other rows are as they were on 2026-11-27; only the latency row and
the hub-cost row carry a dated addition. The follow-up was reviewed by
subagents, as the rest of the phase was, and not by the project owner.

## Gate B decision, 2026-11-28

Decided by the project owner on 2026-11-28, after the follow-up above was
merged into `feat/react-migration-phase1` (head `9fd7074`): **Gate B passes
with conditions.** The decision was taken on the Gate B table as it stands
in this note, including the rows marked "not met" and "not shown".

The conditions are carried to Gate C. Each is an item this note records as
not shown, not met or not measured:

1. Operator review of the look by an operator from the Barcelona exercise
   team (the package is prepared and not sent).
2. The targets re-measured on a field laptop (programme decision 7).
3. Latency at 96 barcodes, which is computed at about 6.6 s when one
   barcode's report arrives and is not met; and the figures at 24 and 96
   barcodes measured in a browser, which has not been done at either scale.
4. The estimates re-based in person-weeks (this note re-bases them in tasks
   and review rounds only).

What the decision does not settle: whether the per-tab share of the 1 s hub
floor is acceptable (section "Follow-up", the open decision; the recipe is
in "Reverting the floor"), and sending the operator package. Both remain
with the project owner. The first GitHub run of the new CI jobs, the
air-gapped rig, Linux, Python 3.11 and 3.12, Firefox and Safari remain owed
as listed above.

By the specification, from Gate B onward no new interface work is done in
Dash. Phase 3 (read-only data pages: Organisms, Taxonomy, Quality Control,
Validation, Reports) is the next phase; its exit is a parity checklist per
page.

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

Added 2026-11-28, for the follow-up section and the dated corrections:
nothing in them was measured by the author of this update. Every number
was copied from the ledger's "Follow-up" lines, the follow-up reports and
reviews, or `~/nanometa-latency-run-2026-11-28/latency.txt` and
`load-at-start.txt`, and a table of each number against its source is in
the plan workspace (`followup-d-report.md`). Where two sources differ, both
are given and the later named (the all-changed tick: 144.2 and 583.5 ms on
2026-11-27, 133.7 and 543.0 ms on 2026-11-28). The commit hashes were
checked against `git log --oneline 2549455..a6886ce`; the test, function
and file names against the tree at `a6886ce` (`grep`); the statement that
the fix rounds did not touch `nanometa_live/api/`,
`nanometa_live/viewmodels/` or `frontend/` against `git diff --stat
981b811..a6886ce`; the hub bullet and the per-tab rule in CLAUDE.md were
read so that this section agrees with them. A `grep` for "144", "584",
"4.2 s" and "12.2 s" in both notes finds each occurrence either in the
text of 2026-11-27 with a dated correction beside it or in a pointer to
the correction. `tests/test_decision_records.py` was run with both notes in
place; no repository test reads `docs/audit/`.

Fix round 1 of this update (2026-11-28, after review): the 24- and
96-sample worst cases are labelled by what moved. The every-file-moved
basis of follow-up C's change ticks was read in `scripts/perf/hub_cadence.py`
(touch one sample, then `backdate(root)`), and the one-sample basis of the
per-tab refresh in `/tmp/nm-fu-c/shares.py` and
`scripts/perf/scaling_bench.py` (`_prepare`, incremental scenario). The
one-sample worst cases are arithmetic on follow-up B's measured ticks and
are shown with their inputs. A `grep` for "3.0 s", "8.3 s", "1.87", "6.92",
"94 ms" and "346 ms" in both notes and CLAUDE.md finds every 24- or
96-sample occurrence labelled or directly under a labelled paragraph.
