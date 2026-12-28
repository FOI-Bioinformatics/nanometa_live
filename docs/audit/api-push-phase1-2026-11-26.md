# API and push stream (Phase 1): verification, 2026-11-26

Verification of the work planned in
`docs/superpowers/plans/2026-11-26-react-migration-phase1-api-and-push.md`
(Task 11), on the local branch `feat/api-and-push`. The branch has not been
pushed, so no CI run exists for it. Every decision taken during execution and
every finding left as minor is listed in
`api-push-phase1-2026-11-26-decisions.md`.

## Outcome

The checks that could be run on one laptop passed, with five findings. One of
them was made worse by this branch and is fixed on it (F1). One is addressed
on the branch but the fix was not seen in a live run (F3). Three were present
before this branch; all three were fixed on `dev` after the merge (F5 in
three steps, the last one reworked after review). A whole-branch
review followed; what it changed and what it left as release gates is in the
last two sections. The two-hour soak, run later, showed a leak of pipe ends
that predates the branch; its cause was found and fixed on `dev`, and the
slow Ctrl-C with a tab attached was fixed with it (sections "Two-hour soak"
and "Ctrl-C with a tab attached").

Part of the plan was not carried out. The external volume holding the 8 GB
Kraken2 database was detached during the session and the laptop was on
battery, so the comparison run under the old server, the two-hour soak and
the air-gapped install were not done, and the real-time run used a 256 kB
test database in which no watched organism can be detected. The section
"Not shown" lists each gap.

## Conditions

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2, on battery.
- Python 3.13 in the conda environment `nanometa-spike` (dash 4.1.0, fastapi
  0.165.0, uvicorn 0.54.0 with uvloop and httptools, a2wsgi 1.10.10).
- Browser: Chromium driven through Playwright.
- Pipeline: nanometanf from a local checkout, Nextflow 26.04.6, conda profile.
- Input: two barcodes of the Bioshield demonstration data (66 files, 35 MB).
- Commits: the batch run and its latency sample on `ee55df6`; the live checks
  after the F1 fix on `579c837`; the final suite runs on `9fc7d80`. No live
  run was made after `579c837`.

Every number below is one reading, or one sample, on that machine. None is a
guarantee.

## Test suite

| Environment | Commit | Result |
|---|---|---|
| `nanometa-spike`, Python 3.13 | `ee55df6` | 5366 passed, 126 skipped; coverage 80% (floor 76) |
| `nanometa-spike`, Python 3.13 | `579c837` | 5377 passed, 126 skipped |
| `nf-core`, Python 3.13, without fastapi, uvicorn and a2wsgi | `ee55df6` | 5326 passed, 120 skipped, 3 failed, 13 errors |
| `nanometa-spike`, Python 3.13 | `9fc7d80` | 5398 passed, 126 skipped |
| `nf-core`, Python 3.13, packages installed | `9fc7d80` | 5404 passed, 120 skipped; coverage 80% (floor 76) |
| `nanometa`, Python 3.13, packages installed, serial | `9fc7d80` | 5398 passed, 126 skipped |

Coverage of the new modules on `ee55df6`: `api/app.py` 93%, `api/events.py`
94%, `api/hub.py` 91%, `api/server.py` 81%, `api/session.py` 100%,
`viewmodels/run.py` 100%, `viewmodels/samples.py` 100%,
`viewmodels/verdict.py` 95%.

The third row shows what an environment that predates this branch gives. The
app itself starts there on the old server with one warning. The 16 failures
and errors are all in `tests/test_api_*`, `tests/test_server_composition.py`,
`tests/test_nanometa_live.py` and `tests/test_app_entry_config.py`, which
import or patch `nanometa_live.api.server`. The packages are requirements
(`requirements.txt`, `nanometa_live_env.yml`), so this is the expected result
of a stale environment and not a defect, but a developer who updates the code
and not the environment will see it.

The packages were then installed with conda into the `nanometa` and `nf-core`
environments (fastapi 0.165.0, uvicorn 0.54.0, a2wsgi 1.10.10, httpx 0.28.1).
In `nf-core` this moved pydantic from 2.11.4 to 2.14.4, which nf-core/tools
shares; `nf-core` 4.0.3, Nextflow 26.04.6 and nf-test 0.9.5 still start there.
`python scripts/check_code_size.py` reports no new violation on `9fc7d80`.

## Batch run on the new server (`ee55df6`)

Two barcodes, batch mode, the 8 GB database on the external volume, three
browser tabs. The volume was detached during the run: 13 of 52 tasks failed
(`KRAKEN2_INCREMENTAL_CLASSIFIER`, "unable to find bioshield26.1_8G"), and one
of twelve chunks produced a report. The app reported this as it should: the
header named the failed tasks, the run ended as Complete with them listed, and
`GET /api/v1/samples` marked `barcode06` as having no output.

| Reading | Value |
|---|---|
| Start click to header RUNNING | 0.76 s |
| Header fell back to STANDBY | at 4.47 s, until 13.94 s (finding F1) |
| First report on disk to banner change | 6.8 s from the first copy under `reports/`, 5.1 s from the `batch_reports/` copy, 3.1 s from the sample-prefixed copy |
| Run end: header Complete, API COMPLETE | within one 5 s poll of each other |
| Ctrl-C after the run, no tab attached | exit after 0.5 s |

`/_dash-update-component` during the run, three tabs, 6012 requests:

| | mean | median | p90 | p95 | p99 |
|---|---|---|---|---|---|
| request start to response end (ms) | 2.89 | 1.4 | 3.8 | 8.2 | 33.1 |
| whole request as the browser saw it (ms) | 3.62 | 1.7 | 4.3 | 9.4 | 46.1 |

The matching run under the old server was not made (no database), so these
have no counterpart yet.

## Page-load latency, both servers (`579c837`)

Visualization mode on the results of a completed run, one tab, 54 page loads
under the new server and 52 under the old one, the same script for both. This is the spike's method (check A6)
with about twelve times its sample.

| Server | requests | mean | median | p90 | p95 | p99 |
|---|---|---|---|---|---|---|
| uvicorn with a2wsgi, 32 workers | 5033 | 4.04 | 1.3 | 6.6 | 9.0 | 82.0 |
| Werkzeug | 5023 | 3.39 | 1.5 | 5.3 | 8.1 | 83.4 |

Whole-request times in milliseconds, as the browser saw them. The p95 under
the new server is 11% above the old one, inside the 20% criterion the plan
set, so the runs at 16 and 64 workers were not made. The mean is 19% higher
and the p90 25% higher; the median is lower and the p99 equal. The two
samples were taken one after the other on a laptop on battery while another
process was reading the repository, so differences of a millisecond should
not be read closely.

## Start, Stop and Continue in real time (`579c837`)

Real-time mode, the 256 kB test database from the nanometanf fixtures,
nanorunner replaying one file every 5 s, a watchlist of two organisms, one
tab. Readiness was met through the interface (database index, mappings); no
override was used. The verdict stayed ALL CLEAR throughout because the test
database holds neither organism, so this run shows that the three surfaces
agree and says nothing about a detection.

| Step | Header | Banner | `GET /api/v1/run/status` and `/verdict` |
|---|---|---|---|
| Start | RUNNING at 0.86 s, no fallback | SCREENING at 2.4 s | STANDBY until 3.4 s, then ACTIVE with `starting`, running at 5.3 s |
| Results arriving (11 updates compared) | | same title and read count as the API each time, from 0.3 s before to 1.9 s after it | |
| Stop (confirmed) | Stopped at 4.8 s | STOPPED with "run stopped before its input was exhausted (operator) - counts are partial" at 5.3 s | STOPPED with the same clause at 3.9 s |
| Start, then Continue | RUNNING at 0.9 s, no fallback | still STOPPED until 12.8 s (finding F4) | still STOPPED until 7.6 s (finding F3) |
| After Continue | | read count went on from 5,591 to 10,164 and upward | same |
| Ctrl-C during the continued run | server exit after 6.9 s, no Nextflow process left, `.nanometa.run.json` records `stopped` / `operator` | | |

A batch run on the same database (a Start check) gave: API ALL CLEAR at
33.9 s and banner at 35.5 s; header Complete at 51.7 s and API COMPLETE at
52.0 s; banner and API agreed on title and subtitle at the end (ALL CLEAR,
28,583 reads); Ctrl-C with one tab attached exited after 5.4 s.

## The shared stream (`76cedbb`, from the Task 9 check)

Seven tabs held one Web Lock and one stream; `/api/v1/health` answered in
2 ms meanwhile. A report touched on disk reached a tab that did not hold the
stream 7.3 s later in visualization mode (hub idle tick 10 s, Dash idle
interval 60 s). After the holding tab was closed another tab took the lock,
and a second touch arrived 8.8 s later. Under `NANOMETA_SERVER=werkzeug` the
page made one request to `/api/v1/events`, received the Dash index page,
logged one console error and did not retry.

## Environment file

`mamba env create --dry-run -f nanometa_live_env.yml` resolves for osx-arm64
and for linux-64 (with the glibc virtual package set to 2.28). Both solves
give fastapi 0.165.0, uvicorn 0.54.0 with uvloop and httptools, a2wsgi
1.10.10, pydantic 2.14.4 and starlette 1.10.0. Both also give Python 3.14.10
and Nextflow 26.10.7, since the file sets only lower bounds; the suite has
been run on Python 3.13 here and on 3.11 and 3.12 in CI, not on 3.14.

## Findings

**F1. The header fell back to STANDBY during a launch. Fixed (`3a03ba5`,
`579c837`).** The Start click writes an optimistic running status to the
page, and the launch runs in a thread. `BackendManager.get_status()` did not
report the launch in flight, so the next status refresh replaced the
optimistic status with a not-running one until the launch finished (4.5 s to
13.9 s in the batch run above). The refresh used to come 10 s after the
click; with the event stream it comes within a few seconds, which is how this
branch made an existing gap visible. `get_status()` now reports a start in
flight (`running`, `starting`, `pipeline_status: "starting"`, a fixed
`start_time`) on the returned copy, with the previous run's end record
cleared, so the page, the hub and the API agree. Tests:
`tests/test_backend_start_transition_status.py`. Seen live in the real-time
run above (API `starting` at 3.4 s, no fallback in the header).

**F2. With several tabs open, only one banner shows that a run has ended.
Present before this branch; fixed on `dev` afterwards (see "Banner fixes").** `_VERDICT_LAST_RUN_STATE` in
`nanometa_live/app/tabs/dashboard_tab.py` is one value for the whole process.
The first tab whose tick follows a run-state change re-renders its banner and
updates the value; every other tab's tick is then judged redundant. In the
batch run, one of three tabs showed COMPLETE 58 s after the run ended and the
other two still showed ACTIVE with a stopped clock four minutes later. The
header was correct in all three. `_ALERTS_LAST_RUN_STATE` has the same shape.
A per-tab comparison (the run state against what this tab's own badge shows)
would remove it.

**F3. The API and the stream report a Start up to one idle tick late.
Addressed (`790acca`), not seen live.** The hub ticks every 10 s while nothing runs, and
`GET /api/v1/run/status` answers from the hub's last tick. After a Start the
API said STANDBY for 3.4 s to 7.6 s while the header, which is written
optimistically, said RUNNING. No operator sees this in 0.21.0, since nothing
reads the API yet, but the React client of Phase 2 will, and the programme's
target is three seconds. The hub now has a `wake()` that the backend calls when a start or a
stop begins and ends, and that the session calls when its configuration
changes, so the next tick follows at once. Unit tests cover it
(`tests/test_state_hub.py`); the readings above were taken before the change
and no run was made after it.

**F4. After Start or Continue the banner keeps the previous run's wording for
up to one interval tick. Present before this branch; fixed on `dev`
afterwards (see "Banner fixes").** The banner
callback takes the run status as State, so the optimistic write does not
re-render it. After Continue the banner read STOPPED, with "counts are
partial", for 12.8 s while the header read RUNNING. After a run ends the same
mechanism leaves the badge on ACTIVE until the next idle tick (61 s in the
single-tab batch run), where the header says Complete within a second.

**F5. While a run is active, an unreadable report reads as SCREENING IN
PROGRESS. Present before this branch; fixed on `dev` afterwards, in three
steps (see "Banner fixes").** Found by the review of the
fix wave with a loader made to raise during a running run.
`safe_load_kraken_data` turns the exception into an empty frame, so the check
for "the run has produced nothing yet" answers yes and the starting state
outranks RESULTS UNREADABLE, in the banner and in the API alike. It clears
with the next change of status or results, which is frequent during a run,
but for that interval the screen says nothing has been classified when the
truth is that the report could not be read.

Two smaller observations. One request took 4.4 s just after the batch run
ended; its cause was not looked for. On Ctrl-C with a stream open uvicorn
prints a `CancelledError` traceback before the exit, which is correct but
reads like a failure.

## After the whole-branch review

A review of the whole branch (`fbe2d88..579c837`) found no critical defect and
eight important ones. Six were fixed in one wave (`495c248..9fc7d80`), each
with a test, and the wave had its own review:

- The Werkzeug fallback failed at import when pydantic was absent, because
  modules the Dash app imports used pydantic models. The models moved to
  `nanometa_live/api/models.py`; the committed schema did not change.
- The hub kept RESULTS UNREADABLE after one failed load until another input
  changed. It no longer records the key for an unreadable result, retries on
  every tick and logs a given error once.
- During a run the API used the launched configuration wholesale, so a mid-run
  Apply of negative controls or the read floor reached the banner and not the
  API. It now follows the session's configuration with the run's folders
  pinned, as the page does; the sample list follows configuration changes.
- F3, above.
- Without a secure context (plain HTTP on a LAN address) each tab opened its
  own stream, and six tabs would stall the origin. Such a page now opens no
  stream and follows the polling interval as before this branch.
- Three functions written on this branch exceeded the code-size gate. Two were
  split; `gather_verdict`, which is the old banner callback's body moved, was
  added to the baseline by hand. `select_verdict` had gone two lines over
  through the lost-directory fix on `dev` and was trimmed.

One test in the suite failed intermittently under parallel runs. The cause was
a shared fixture that re-dated every dataset file once per worker, moving
modification times between another worker's two hub ticks; the hub was right
to publish. The fixture now backdates only files younger than 5 s.

## Banner fixes (F2, F4, F5), on `dev` after the merge

Made the same night on `dev`, test first, and checked in two live runs with
three tabs open (the 256 kB test database; readiness met through the
interface).

- F2 and F4: each tab now writes the run state of its own backend status to a
  `run-state` Store, only when it changes, and the banner and the status cache
  take that Store as an Input. The two module-level memos are gone. The status
  written on the Start click is the same dictionary the backend reports during
  a launch, so the previous run's stop record no longer rides along.
- F5, in part: `gather_verdict` reads the results in the starting state as
  well, and a failed read outranks the starting state in `select_verdict`.
  This holds when the loader raises. A single report that cannot be opened or
  parsed does not raise (the parser catches the error and the load comes back
  empty), and an independent review of the fix showed with a permission-denied
  report and with a malformed one that the banner and the API still read
  SCREENING IN PROGRESS during a run. That part was closed in a third commit
  (below).

The same review (of commit `71500bf`) found two more things, fixed in the
commit that followed:

- The render memo behind the redundant-tick gate is one value per callback
  for the whole process. With no run active, a change of results reached the
  first tab and not the second, which kept its previous verdict for up to the
  memo's 120 s. The gate now lets an invocation through whenever the tab's
  own fingerprint Store fired. This was present before Phase 1 and affects
  every results-driven callback that uses the gate, not only the banner.
- A "starting" flag from the status cache outranked data read for the same
  verdict, so a detection could sit behind SCREENING for one refresh, or
  behind PIPELINE ERROR after a crash during startup. Data in hand now wins.

| Reading, three tabs | Before | After |
|---|---|---|
| Run ends: banner badge COMPLETE after the header says Complete | 58 s and 61 s in one tab, not at all in the others (4 minutes watched) | 0.5 s to 1.5 s in all three |
| Stop: badge STOPPED after the confirmation | 5.3 s (one tab) | 4.8 s to 4.9 s in all three |
| Continue: badge ACTIVE after the click | 12.8 s (one tab) | 1.1 s to 3.0 s in all three |
| Continue: "run stopped ... counts are partial" shown beside ACTIVE | not looked for | not shown in any tab |
| Continue: header falls back from RUNNING | no | no |

**A report that cannot be opened or parsed (third commit).** The parser now
reports why a stable, existing, non-empty file failed, the staleness registry
records it per sample, and the verdict reads RESULTS UNREADABLE when nothing
else is readable, or keeps its state and adds "N samples could not be read -
not in these counts" when other samples are. Checked in a running real-time
run by writing reports into its results folder by hand:

| Step | API | Banner |
|---|---|---|
| Run active, nothing classified | SCREENING | SCREENING IN PROGRESS |
| A garbled report for `barcode01` is written | RESULTS UNREADABLE after 1.4 s, "the report of barcode01 has 3 columns, expected 6" | the same after 3.9 s |
| It is replaced by a readable report that holds *F. tularensis* | ACTION REQUIRED after 2.3 s | the same after 2.5 s, naming `barcode01` |
| A garbled report for `barcode02` is added | ACTION REQUIRED, with "1 sample could not be read - not in these counts" | the same |

The log carried one warning per sample, not one per poll. Not covered: a
report truncated to zero bytes is still treated as "nothing yet", and
`GET /api/v1/samples` reports `has_output: true` for a sample whose report is
on disk and unreadable (both addressed later, see "Known limits closed").
The suite after this commit: 5457 passed, 120 skipped.

**The third commit was reworked after its own review (fourth commit).** It
kept "unreadable" per sample in a shared registry that any loader call could
write. An independent review probed three consequences: a malformed
per-batch report, read by the QC tab, put "not in these counts" on a sample
that was counted from its cumulative report (a false statement); a readable
batch report cleared the flag of a sample whose cumulative report was broken
(the original silence, back whenever the QC tab was open); and the flag
stayed after the file was deleted or repaired. The fact is now kept per file
and each load lists the reports it wanted to use and could not, so the list
covers exactly the files a verdict is built from and has the lifetime of the
frame it describes. The clause counts reports ("1 report could not be read -
its reads are not in these counts"), the RESULTS UNREADABLE wording no
longer says "this poll", and the exported report states the same beside its
decision banner. Each probe is a test. The live readings in the table above
were taken with the third commit; the reworked version was checked live in
the real-time run of "Runs with the real database" below.

A second review of the rework confirmed every earlier finding as addressed
and found a cost defect, fixed in a fifth commit: the rework sent the whole
aggregate to the uncached loop whenever one sample's segment held a report
that would not parse, so with one malformed per-batch report every change
anywhere re-read every file. Each sample's segment now carries its own list
of unreadable reports and stays cached.

| One "All Samples" load after one new batch elsewhere, 30 batches per sample | Healthy tree | One malformed batch, before | One malformed batch, after |
|---|---|---|---|
| 24 samples | 54 ms, 1 file read | 1,706 ms, 721 file reads | 57 ms, 1 file read |
| 96 samples | 187 ms, 1 file read | 7,345 ms, 2,881 file reads | 190 ms, 1 file read |

The suite after the fifth commit: 5484 passed, 120 skipped; the per-poll
cost gate and the code-size gate pass.

For the first two commits: F5 was not provoked live; the raising-loader case is covered by unit tests on
the selector, the banner path and the API path. The two-tab data case and the
starting-flag case were not run live either; they are covered by unit tests.
The suite after both commits: 5433 passed, 120 skipped in the `nf-core`
environment.

## Runs with the real database (2026-11-27)

The comparison under the old server, and a run with a detection, were the
steps the detached drive had blocked. The 8 GB database was copied to the
internal disk (the drive dropped out once more during the copy). Two
Bioshield barcodes, a watchlist of two organisms, `dev` at `99dd776` (the
reworked unreadable-report fix, before the commit that restored its cost)
for the batch runs and the real-time run.

Batch run, the same workload under both servers, three tabs. Both runs
completed 75 of 75 tasks with none failed and read ACTION REQUIRED, 2 of 2
watched organisms.

| Reading | uvicorn with a2wsgi | Werkzeug |
|---|---|---|
| Run length | 143 s | 149 s |
| Start click to header RUNNING, the tab that clicked | 1.9 s | 0.9 s |
| The same, the two other tabs | 1.0 s and 1.1 s | 9.7 s and 10.0 s |
| Header fell back after RUNNING | no | no |
| First batch-tier report on disk to banner ACTION REQUIRED | 1.9 s to 2.3 s | 4.2 s to 5.5 s |
| Header Complete to banner badge COMPLETE | 0.3 s to 0.4 s, all tabs | 1.1 s to 1.4 s, all tabs |
| `/_dash-update-component` during the run, requests | 4,559 | 2,867 |
| mean / median | 14.2 ms / 4.9 ms | 15.8 ms / 4.5 ms |
| p90 / p95 / p99 | 36.0 / 61.5 / 114.2 ms | 36.4 / 62.0 / 168.5 ms |

The p95 under the new server is 1% below the old one's, so the 20% criterion
is met during a run and the runs at 16 and 64 workers were not made. Neither
sample reaches the 5,000 requests the plan asked for, because the run lasts
two and a half minutes; the new server answers more requests in the same
time because the stream brings more refreshes. The request times are several
times those of the first batch run of this note (median 1.7 ms), which
classified almost nothing: here every refresh carries real results.

One thing seen in the two tabs that did not press Start, under the new
server: for nine seconds their banner read "STANDBY - Start an analysis to
begin" under an ACTIVE badge, until they received the run's results folder
on a polling tick. The callback that hands a tab the run's configuration now
also fires on the run-state change and treats a launch in flight as a run.
That change is covered by unit tests and was not re-run live.

Real-time run, nanorunner at one file per 4 s, one tab. The verdict was a
detection (*F. tularensis* in `barcode05`).

| Step | Header | Banner | API |
|---|---|---|---|
| Start | RUNNING 1.5 s, no fallback | SCREENING 3.1 s | ACTIVE with `starting` 0.2 s, running 5.7 s |
| First detection | | ACTION REQUIRED 29.3 s | ACTION REQUIRED 28.2 s |
| A garbled report written for an extra sample | | "1 report could not be read - its reads are not in these counts" within 2.6 s; ACTION REQUIRED kept | the same within 3.1 s |
| That report deleted | | clause gone within 2.3 s | clause gone within 2.8 s |
| Stop confirmed | Stopped 4.2 s | badge STOPPED and the "run stopped" clause 5.2 s | STOPPED with the clause 3.1 s |
| Start, then Continue | RUNNING 2.2 s, no fallback | badge ACTIVE 3.6 s, no stopped wording | ACTIVE with `starting` 0.5 s |
| Ctrl-C during the continued run | server exit after 7.6 s, no Nextflow process left, run recorded as stopped by the operator | | |

## Refresh cadence by sample count (2026-11-27)

Generated real-time trees, 60 batches per sample, 300 taxa per report, this
laptop on mains; `python -m scripts.perf.hub_cadence` and
`python -m scripts.perf.scaling_bench --layouts realtime_cumulative`.

| Samples | Files | One tree walk | Quiet hub tick | Hub tick after a change | One page refresh after a change (loader work) |
|---|---|---|---|---|---|
| 2 | 363 | 1.4 ms | 1.4 ms | 15 ms | 15 ms |
| 24 | 4,345 | 20 ms | 20 ms | 115 ms | 152 ms |
| 96 | 17,377 | 71 ms | 70 ms | 361 ms | 650 ms |

Before the hub, a tab refreshed at most once per 10 s polling interval. With
a fixed 2 s hub tick, a run whose results change on every tick would refresh
each tab every 2 s: 0.65 s of work per 2 s per tab at 96 samples, about a
third of a CPU core per tab. The hub now waits at least 20 times the cost of
its last tick before the next one (at most 10 s), which gives 2.0 s at 2
samples, 2.3 s at 24 and 7.2 s at 96. The three-second target from disk to
screen therefore holds for small and medium runs and not at 96 samples,
where the figure is about seven seconds; that is still shorter than before.
These are loader timings on generated trees, not readings from a run with
that many barcodes.

## Two-hour soak (2026-11-27)

A real-time run with the real database on `dev` at `0ce35c0`: new server, one
tab, nanorunner at one file per 105 s (75 files over two barcodes). The app
process was sampled every five minutes for 125 minutes.

| Reading | Start | After 60 min | End |
|---|---|---|---|
| Open files | 362 | 571 | 787 |
| of which pipe ends | 43 | 251 | 463 |
| Threads | 22 | 21 | 21 |
| Resident memory | 140 MB | 190 MB | 190 MB |
| Files processed | 0 | 34 | 72 |

At every sample the run was ACTIVE, the verdict ACTION REQUIRED, `/health`
answered and no task had failed. Threads and memory were flat (memory moved
between 127 and 191 MB). Open files did not stay within 20 of the start, which
was the criterion: 420 pipe ends were added at a steady rate, about 3.4 a
minute or six per arriving file. Nothing else grew.

The cause is in how Dash ends a background job. It does so in two routine
situations (the result is collected while the worker process is still
exiting; a newer request replaces a job) and it kills and waits for the
process through psutil. For a child process that wait collects the exit
status, after which `multiprocess` reads the job as unfinished for ever and
keeps its Process object and the two pipe ends the object holds. Reproduced
outside the app: ten jobs ended that way left 20 descriptors and ten held
handles, and `multiprocess.active_children()` released none; ten jobs left to
exit by themselves left none. This is the leak the round-3 audit measured
(4,500 pipes in two hours before its spawn gates) and reduced without
finding the cause.

The app now builds `ReapingDiskcacheManager`
(`nanometa_live/app/utils/background_manager.py`), which ends a job through
the handle `multiprocess` already holds, and only when the id names a live
child of this process (the id arrives in the request's query string; Dash's
method kills whatever process the number names). Checked on a new run of the
same workload at one file per 20 s:

| Reading | Start | After 8 min | After 16 min |
|---|---|---|---|
| Open files | 251 | 251 | 251 |
| of which pipe ends | 3 | 3 | 3 |
| Files processed | 0 | 23 | 48 |

Single samples read 5 pipe ends while a job was running. On the old code the
count was 43 before the first sample and would have grown by about 290 over
these 48 files. A two-hour run on the new code was not repeated.

Three further observations from this run:

- The log carried 39 lines of "Serving last-good (stale) data for sample ...
  the current report cannot be parsed. If this persists, check disk space" in
  two hours in which every report was sound. Each is a report read while the
  pipeline was rewriting it, which heals on the next read; a successful parse
  resets the warning's five-minute throttle, so each new miss warns again.
  The banner's stale-data clause has a 30 s grace period and is not affected.
  The log line is unchanged here.
- One `KeyError: Callback function not found for output 'app-config.data@...'`
  at start-up, from a tab that had been loaded from the previous server
  process, whose code differed in that callback's inputs. A reload clears it.
- F6: on a Start into a results folder that does not exist yet, the banner
  could keep "STANDBY - Start an analysis to begin" under a RUNNING header
  while the API read SCREENING IN PROGRESS. Seen once, at the start of the
  check run described above: header RUNNING 1.3 s after the click, API
  SCREENING at 4.3 s, banner and badge at 35.1 s (the machine was under
  load; the text shown in between was not recorded and is inferred from the
  probe that follows). The verdict function gave STANDBY for a running
  pipeline without a results folder unless it was told the run was starting
  (probed: `gather_verdict` with a running status and a folder that was
  never created returned STANDBY with the flag off and SCREENING with it
  on). The API computed that flag itself; the banner took it from the
  dashboard's status cache, a State computed by a callback that the same
  run-state change fires, so the banner could read the value from before the
  Start, and nothing fired it again until the results changed. The folder is
  created during the launch, so the window is the time between the banner's
  render and that. It was present before the API branch.

  Fixed: `gather_verdict` now decides "starting" from its own read (the run
  is active and no read was counted) and takes no such argument, the banner
  no longer reads the status cache, and the function the API used for the
  flag is gone. Unit tests cover it and fail without it. One live Start into
  a new folder on the fixed code: API SCREENING 1.2 s after the click,
  header RUNNING 3.9 s, banner SCREENING IN PROGRESS and badge ACTIVE 5.3 s.
  In that run the folder existed 1.2 s after the click, before the banner
  rendered, so the run shows the banner at a Start and does not by itself
  separate the old code from the new.

## Ctrl-C with a tab attached (2026-11-27)

With a tab attached the server waited its whole 5 s grace period for the
event stream and then cancelled it, printing a `CancelledError` traceback.
At the end of the soak, on the old code, the process took 12.3 s to end, of
which 5.4 s were the pipeline stop and the run report. The stream now ends
when the server is told to stop (`serve()` hands the stream the server's
flag). Two interrupts during a real-time run on the new code, one tab
attached each time:

| Reading | Old code (end of the soak) | New code, first | New code, second | New code, third |
|---|---|---|---|---|
| Signal to the end of the process | 12.3 s | 7.6 s | 2.05 s | 6.70 s |
| of which pipeline stop and run report | 5.4 s | 5.2 s | 1.3 s | 4.8 s |
| Signal to the app's own shutdown | not timed | not timed | 0.32 s | about 1.5 s |
| `CancelledError` traceback in the log | yes | no | no | no |
| Nextflow process left | none | none | none | none |
| Run recorded as | stopped, operator | stopped, operator | stopped, operator | not read |

The first two columns were timed with a loop that adds a few tenths of a
second; the last two used timestamps (the third run's signal-to-shutdown
figure is derived from the end of the process and the log). A stream asks for
the flag once a second, which bounds that figure at a little over a second.
An independent review measured 6.2 s before the change and 1.3 s to 1.7 s
after it for the whole exit with a stream open and no pipeline. The checks
ran with uvloop and httptools, as every live check in this note did.

## Known limits closed (2026-11-27)

Four limits this note and `CLAUDE.md` recorded were removed after the soak.
All four are covered by unit tests. The first and the third were also seen
in a continued real-time run with a real detection on screen: an empty
report written for an extra sample gave "1 report could not be read - its
reads are not in these counts" on the API verdict after 2.6 s and on the
banner after 4.3 s, with ACTION REQUIRED kept, and `/api/v1/samples` listed
the sample with `has_output: true` and `unreadable_reports: 1`; the clause
was gone 2.0 s (API) and 4.9 s (banner) after the file was deleted. The log
carried one warning for the file from the app process and one from each of
two background worker processes, which keep their own five-minute throttle.

- **A report cut off to a few bytes.** A report that has been left alone
  for the stability window and holds fewer than 10 bytes is now listed as
  unreadable ("is empty", "holds only N bytes"), with the same consequences
  as a malformed one: RESULTS UNREADABLE when nothing else is readable, the
  "N reports could not be read" clause otherwise. It used to count as "still
  being written" for ever, because the stability check also demanded 10
  bytes; that also meant a tree holding such a file was parsed again on
  every load. A file touched within the window is still skipped without
  comment. With a last-good parse behind it the report is served as stale
  data, as before, and between two copies of a batch report the readable one
  is still used.
- **The frame and its list of unreadable reports were two reads.** The list
  now rides on the frame the load answers with, so the verdict, the export
  and the sample list each read both in one step. The lookup by cache key is
  gone.
- **`GET /api/v1/samples`** gained `unreadable_reports` per sample (an
  addition within v1; `has_output` keeps its meaning, a file on disk). The
  committed schema was regenerated.
- **The stale-data log warning** now waits for the 30 s grace period the
  banner's clause already had, so a report read while the pipeline rewrites
  it no longer writes "check disk space" to the log.

A fifth item on the list was already done: the collision modal describes
Continue in real time by what the pipeline's ledger does; only a sentence in
`CLAUDE.md` still said otherwise.

An independent review of these changes found no case in which a healthy run
would show a false "could not be read", and one defect of mine: the sample
list loaded the aggregate itself, before the verdict did, so a tick whose
result cannot be cached ran the whole load twice (67 to 121 ms at 8 samples
of 30 batches, 119 to 236 ms at 12 of 40). The hub now computes the verdict
first and builds the sample list from the verdict's count. The review's
smaller points were taken too:

- A report that settles between the parser's check and the caller's was
  cached as absent for good (an older race in the lines this change edited,
  about 4 microseconds wide; probed at 1,508 reads kept where 1,885 were on
  disk). The callers now read the clock once, before the parse.
- pandas copies a frame's attributes into every frame derived from it; the
  list is now a tuple that copies to itself.
- The export passes its own frame instead of loading again.
- A stale fallback on a tree gone quiet was no longer logged at all after
  the warning was made to wait; it is now logged when the banner asks.

Four limits were left recorded at that point and were taken next:

- **Past about 24 batches per barcode, a load that could not be cached
  re-read every file.** Two causes. A report inside its stability window
  sent the whole aggregate to the uncached loop, on the first tick after
  most changes of a real-time run; and the cap on parsed reports followed
  the sample count (24 each), so a longer barcode was parsed again in full
  whenever it changed. Now the changed barcode's segment is rebuilt for
  that tick and the others come from their cache, and the cap follows the
  number of reports. Generated trees, one new batch for one barcode:

  | Tree | Load with the report in its window, before | After | Load once it has settled, before | After |
  |---|---|---|---|---|
  | 8 samples x 30 batches | 63 ms, 2 parses | 17 ms, 1 | 20 ms, 1 | 20 ms, 1 |
  | 24 x 30 | 1,372 ms, 691 parses | 42 ms, 1 | 92 ms, 30 | 45 ms, 1 |
  | 24 x 100 | 4,453 ms, 2,301 parses | 127 ms, 1 | 293 ms, 100 | 130 ms, 1 |

  The parsed reports of the 24 x 100 tree (300 taxa each) hold about 60 MB;
  the existing byte budget (2 GB by default) is what bounds a long run. Two
  older cost tests in that area asserted nothing, because they patched a
  name the code overwrites on every call; they now count.
  An independent review ran 600 randomized trees through both paths (2,441
  transient ticks) and found the cached path identical to the uncached loop
  in frame and in list of unreadable reports, and it confirmed the timings
  (40 ms and 116 ms against 1,247 ms and 4,243 ms on the commit before).
  It also showed two consequences of holding the whole tree, both fixed
  here: the byte budget summed every tracked size on each insert, which is
  quadratic over a cold load (now a running total, about 0.2 ms per stored
  report at any size), and it counted each frame twice, once for the
  per-file cache and once for the last-good stand-in, and evicted the
  per-file entries first although that freed nothing, so past half the
  budget one new report emptied the per-file cache. A frame is now counted
  once and the least recently used report leaves both caches together. The
  default budget is 1,024 MB counted once, the same resident memory as the
  2,048 MB counted twice before. Three of my new tests could not fail (they
  settled a report by rewriting its mtime, which invalidates the cache they
  were meant to test); they now let the clock pass instead and fail when
  the transient segment is stored.
- **A cumulative report cut off with no earlier parse behind it** kept its
  sample and the aggregate uncached. It is treated as pending only while it
  is inside the stability window; after that the lower tier is the answer
  and is cached.
- **The per-file warning was repeated by every background worker.** Only
  the app process logs it now; a worker logs it at debug level. A malformed
  report that only a worker reads (the latest per-batch report behind the
  QC tab) is therefore no longer in the terminal output; it was never in
  the log file, which the workers do not write to, and it is in no verdict
  count.
- **A stub run reads RESULTS UNREADABLE.** Left as it is, on purpose: its
  reports are empty files, which is what the banner says, and a disk that
  was full from the start leaves the same tree. A test pins it.

One real-time run on the final code (new results folder, real database, one
tab, one file per 5 s): API SCREENING 0.6 s after the Start click, header
RUNNING 1.9 s, banner SCREENING IN PROGRESS 3.0 s; the first detection on
the API after 19.9 s and on the banner after 21.4 s. After 26 files: no
task failed, 3 pipe ends, no traceback and no warning in the log; Ctrl-C
with the tab attached ended the process after 2.2 s with the run recorded
as stopped by the operator. Two barcodes, so the tree sizes of the table
above were not reached in a run.

## Ctrl-C with a tab attached (2026-11-27)

With a tab attached the server waited its whole 5 s grace period for the
event stream and then cancelled it, printing a `CancelledError` traceback.
At the end of the soak, on the old code, the process took 12.3 s to end, of
which 5.4 s were the pipeline stop and the run report. The stream now ends
when the server is told to stop (`serve()` hands the stream the server's
flag). Two interrupts during a real-time run on the new code, one tab
attached each time:

| Reading | Old code (end of the soak) | New code, first | New code, second | New code, third |
|---|---|---|---|---|
| Signal to the end of the process | 12.3 s | 7.6 s | 2.05 s | 6.70 s |
| of which pipeline stop and run report | 5.4 s | 5.2 s | 1.3 s | 4.8 s |
| Signal to the app's own shutdown | not timed | not timed | 0.32 s | about 1.5 s |
| `CancelledError` traceback in the log | yes | no | no | no |
| Nextflow process left | none | none | none | none |
| Run recorded as | stopped, operator | stopped, operator | stopped, operator | not read |

The first two columns were timed with a loop that adds a few tenths of a
second; the last two used timestamps (the third run's signal-to-shutdown
figure is derived from the end of the process and the log). A stream asks for
the flag once a second, which bounds that figure at a little over a second.
An independent review measured 6.2 s before the change and 1.3 s to 1.7 s
after it for the whole exit with a stream open and no pipeline. The checks
ran with uvloop and httptools, as every live check in this note did.

## Known limits closed (2026-11-27)

Four limits this note and `CLAUDE.md` recorded were removed after the soak.
All four are covered by unit tests. The first and the third were also seen
in a continued real-time run with a real detection on screen: an empty
report written for an extra sample gave "1 report could not be read - its
reads are not in these counts" on the API verdict after 2.6 s and on the
banner after 4.3 s, with ACTION REQUIRED kept, and `/api/v1/samples` listed
the sample with `has_output: true` and `unreadable_reports: 1`; the clause
was gone 2.0 s (API) and 4.9 s (banner) after the file was deleted. The log
carried one warning for the file from the app process and one from each of
two background worker processes, which keep their own five-minute throttle.

- **A report cut off to a few bytes.** A report that has been left alone
  for the stability window and holds fewer than 10 bytes is now listed as
  unreadable ("is empty", "holds only N bytes"), with the same consequences
  as a malformed one: RESULTS UNREADABLE when nothing else is readable, the
  "N reports could not be read" clause otherwise. It used to count as "still
  being written" for ever, because the stability check also demanded 10
  bytes; that also meant a tree holding such a file was parsed again on
  every load. A file touched within the window is still skipped without
  comment. With a last-good parse behind it the report is served as stale
  data, as before, and between two copies of a batch report the readable one
  is still used.
- **The frame and its list of unreadable reports were two reads.** The list
  now rides on the frame the load answers with, so the verdict, the export
  and the sample list each read both in one step. The lookup by cache key is
  gone.
- **`GET /api/v1/samples`** gained `unreadable_reports` per sample (an
  addition within v1; `has_output` keeps its meaning, a file on disk). The
  committed schema was regenerated.
- **The stale-data log warning** now waits for the 30 s grace period the
  banner's clause already had, so a report read while the pipeline rewrites
  it no longer writes "check disk space" to the log.

A fifth item on the list was already done: the collision modal describes
Continue in real time by what the pipeline's ledger does; only a sentence in
`CLAUDE.md` still said otherwise.

An independent review of these changes found no case in which a healthy run
would show a false "could not be read", and one defect of mine: the sample
list loaded the aggregate itself, before the verdict did, so a tick whose
result cannot be cached ran the whole load twice (67 to 121 ms at 8 samples
of 30 batches, 119 to 236 ms at 12 of 40). The hub now computes the verdict
first and builds the sample list from the verdict's count. The review's
smaller points were taken too:

- A report that settles between the parser's check and the caller's was
  cached as absent for good (an older race in the lines this change edited,
  about 4 microseconds wide; probed at 1,508 reads kept where 1,885 were on
  disk). The callers now read the clock once, before the parse.
- pandas copies a frame's attributes into every frame derived from it; the
  list is now a tuple that copies to itself.
- The export passes its own frame instead of loading again.
- A stale fallback on a tree gone quiet was no longer logged at all after
  the warning was made to wait; it is now logged when the banner asks.

Left as recorded limits:

- A cumulative report cut off with no earlier parse behind it is still
  treated as "just appeared": the lower tier is used in its place, with the
  right counts, but that sample's loads and the aggregate stay uncached for
  as long as the file stays that way.
- A stub run opened in the GUI now reads RESULTS UNREADABLE (its reports are
  empty files), where it read SCREENING or STANDBY.
- The per-file warning is throttled per process, and each background worker
  is a process of its own.
- Seen by the review and outside this change: past about 24 batches per
  barcode the per-file frame cache is too small for an uncached aggregate
  load (721 files re-parsed in about 1 s at 24 samples of 30 batches, about
  4 s at 96).

## Release gates for 0.21.0 that remain open

- One start and Ctrl-C from a pip installation: `requirements.txt` installs
  plain uvicorn (h11, asyncio loop), and every live check here ran with uvloop
  and httptools.
- A `CHANGELOG.md` entry: four new required packages, the new default server
  and the switch back to the old one.
- Everything under "Not shown".

## Not shown

- `NANOMETA_WSGI_WORKERS` at 16 and 64. Only 32 workers were run; the
  criterion that would have called for them was met.
- A latency sample of 5,000 requests during one run: the runs gave 4,559 and
  2,867.
- A two-hour run on the code with the pipe fix: the check lasted 16 minutes.
- An install from a local channel copy on the air-gapped rig, and the app
  booting there.
- Browsers other than Chromium.
- CI on Python 3.11 and 3.12 (`tests`, `per-poll-cost`, `bundle-deploy`): the
  branch is local.
- The fix for F1 on a launch as slow as the one that showed the defect: the
  launches after the fix took under 6 s. The unit tests cover the in-flight
  state.
- Any live run on the code after the review's fix wave (`9fc7d80`): the hub
  wake, the mid-run Apply reaching the API, and recovery from an unreadable
  report are shown by unit tests only.
- The suite on Python 3.11, 3.12 or 3.14, and on Linux.
- More than three tabs during a run, and more than two barcodes.
