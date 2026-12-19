# On-demand validation and Acknowledge from /v2 (Phase 4g): the engine, the locks, the acknowledgement log, the star, checklists and measurements, 2026-12-10

Verification of the work planned for plan 4g (Task 15), on the local branch
`feat/react-migration-phase4g`, created from `feat/react-migration-phase1` at
`1dd375fd`. The branch has not been pushed, so no CI run exists for it. The plan
was executed task by task, each with its own review; the ledger and the task
reports are kept in the plan workspace
(`.superpowers/sdd/2026-12-10-react-migration-phase4g-validation-acknowledge/`,
outside the tracked files). "Ledger" is `progress.md` there; "Task N report" is
`task-N-report.md`. Design:
`docs/superpowers/specs/2026-12-10-react-migration-phase4g-validation-acknowledge-design.md`.
This note states what was built, measured and not measured. The branch was then
reviewed as a whole in two parts, the server side and the interfaces
(`final-review-a.md` and `final-review-b.md` there; both "ready to merge with
fixes", no critical finding), and the findings were corrected or recorded as
limits ("Corrections after the whole-branch review" below). Both reviewers then
read those corrections again (the last sections of the same files). The one of the
interfaces found no new critical or important fault. The one of the server side
found one important: a failed check was not recognised by the name a real trace
gives it, so the report and the banner still said that its reads were missing. It
also found two cases in which a star did not ask. All three are corrected; the same
reviewer read that last change and found nothing critical or important. The project
owner has not reviewed the branch.

## Outcome

An operator can acknowledge an alert, and check one organism after a run and
cancel that check, from `/v2` or from Dash, with the same rules and the same
words. The star of an Organisms card puts a species on the watchlist or takes it
off. With this plan every row of the parity checklists is ported or states why it
is not, which completes Phase 4 of the programme.

Before this plan (inventory of the design, 2026-12-10):

- Acknowledge wrote one line to the application's log and changed nothing on any
  page; in visualization mode it reached no file. Dismiss said that an alert was
  dismissed while its card stayed.
- Cancel of an on-demand validation closed the dialog, and the pipeline ran on
  for up to 30 minutes. Start Analysis could launch a second Nextflow in the same
  launch and work folder, and two validations could run at once.
- A validation saved a record of its own figures, which replaced the pipeline's
  result whatever its age, and which the validator then read back: a second check
  returned the first one's figures. Under All Samples the record was listed as a
  sample named "all".
- On a grafted database a validated select agent stayed "Pending" on its alert,
  because the result was looked up by the NCBI taxid.

Built:

1. **The acknowledgement log** (`c54b3dda`, `fd0baf5e`):
   `<results>/logs/alert_acknowledgements.tsv`, one line per acknowledgement,
   written by one function for both interfaces, with an fsync before it is
   reported as recorded.
2. **`POST /alerts/acknowledge`**, the fields of the alerts, the verdict and the
   report, and the event `alerts.acknowledged` (`c4e5542b`, `caa063b9`); Dash's
   Acknowledge, without Dismiss (`7cf51217`, `07c6f215`); React's
   (`e9da8490`, `435600b9`).
3. **The report's section "Alert acknowledgements"** (`98322a80`, `56c736f1`,
   `f07f9eac`).
4. **Locks** (`a1bb0c1c`, `972bdf1a`, `9f49270e`): one validation at a time per
   installation; Start and a validation refuse each other; genome deletes and
   bundle imports are refused for either interface's validation.
5. **The engine** (`f0865e4a`, `19de802d`, `ddffc15d`, `4bf8a00a`): a cancel ends
   Nextflow and what it started, the genome is the organism's own, and a check
   that failed is no result. `read_extractor.py`, which nothing called, was
   removed (`9313289a`).
6. **The newest result is the one shown**, on the organism, its alert, its report
   and the Validation page, with one status rule (`f7a5e4e0`, `29e062d8`,
   `3915f749`).
7. **The validation as a job** (`17888cdd`, `359c2902`), Dash's dialog and its
   worker (`38a07bc4`, `e2b22393`, `473ccf6f`, `73b8ac4e`) and React's
   (`5c3d05d8`, `77a1f70c`).
8. **The star**, Open Deployment and View in Validation (`39a044f3`, `abd73d0a`,
   `5520b51e`, `eeecb1a2`).
9. **Browser tests** of both interfaces (`606b4d8e`) and the corrections they led
   to (`0db47c28`, `de1c59f4`, `47a09b05`, `d2449666`).

## Defects found by the browser tests

- **Opening a Dash page started background workers.** `dcc.Store(data=None)`
  writes its value when it mounts, which fires every callback that reads it,
  whatever `prevent_initial_call` says. Six Stores did this; one started the
  watchlist check, whose "Validating Entries" dialog then opened by itself. Plan
  4e had seen this once and recorded it as unexplained. Fixed for all background
  callbacks, with a fence (`tests/test_no_worker_at_page_load.py`).
- **Dash's Organisms tab did not follow a watchlist change made elsewhere**; it
  predates this plan (`tests/test_organisms_follow_the_watchlist.py`).
- **`/v2`'s Start stayed enabled while a validation ran**, until something else
  made the page read the run status. The server refused the press.

## Rulings recorded in the ledger

R1 to R4 and R8 order the tasks. The others decide behaviour:

- R5: an acknowledgement is refused while an analysis is starting, so that it is
  not recorded in the next run's file.
- R6, R10, R11: the report states lines of the log that could not be read, and
  names alerts by the Dashboard's own matching, never by its own rows.
- R7: only the exact pair (taxid, database taxid) is acknowledged.
- R9: the request carries the folder its card was drawn from.
- R12, R13: each side takes its lock and then looks for the other; a page asks
  again every 10 s while a reason stands that ends without an event.
- R14 to R16b: an organism that is not watched is looked up by name only, NCBI
  first and then GTDB, the species must be the one asked for, and its genome is
  kept in a folder of its own. An imported genome under a watched entry's own
  number is used as it is.
- R17: a result is looked up under an entry's NCBI taxid only where the
  database's taxids are NCBI's and the entry has no node of its own.
- R18: a pair's own files win over the summary file when they are more than 60 s
  newer.
- R19: an organism's badge states the Validation page's status. **Some organisms
  that read "BLAST Verified" before now read "Partial Match".**
- R20: where several watched organisms share a number, the request names the
  card's entry.
- R21: Dash's outcome names the Validation tab in words, without a link.
- R22: on the Dashboard the acknowledgement line is under the banner only.
- R23, R24: one payload budget for the Organisms page (140,000 bytes); under All
  Samples the outcome's link opens the one result the server names.
- R25 to R27: a row above species rank has no star; switching a species on never
  lowers an alarm; a subspecies is added as itself, with its species' level.
- R28: no Store starts a worker when the page loads.
- R29: an on-demand validation uses the confirmation settings its run recorded,
  not the present configuration's.
- R30: a star that switches off an organism with a present alert says that the
  alert is no longer raised.
- R31: Dash's header claims nothing before the first readiness answer.
- R32: the star asks before it switches off an organism behind ACTION REQUIRED, in
  both interfaces. Python decides and words the question; a moderate alert ends with
  the notice of R30 and no question, because it does not raise ACTION REQUIRED and
  because a species that a star added is moderate at 10 reads, so undoing a
  mistaken star would ask every time. Where the results, or one of their reports,
  cannot be read, the star of a critical or high organism asks as well and says that
  it could not be checked. The Watchlist page's switches and Disable All do not ask.

## Parity checklists

Changed by this task: ORG-27, ORG-37, ORG-38, ORG-63, DASH-31, DASH-32 and WL-36
are ported with correction; WL-37 and PREP-36 are ported. Not ported, with the
reason: ORG-57 (a rule of Dash's pattern-matching buttons), ORG-64 (the cache no
longer exists in either interface) and DASH-33 (`replaced by Acknowledge (owner,
2026-12-10)`). ORG-48 names its source anew. `grep -rn "left out: Phase 4"
docs/parity/` finds only the list of statuses in `README.md`.
`tests/test_parity_checklists.py`: 26 passed.

## Corrections after the whole-branch review

- **An on-demand validation ran with the pipeline's default settings**
  (`55905883`; the fault is older than this plan). With the shipped defaults the
  run uses a mapping quality of 30 and the check used 10, and the e-values differed
  too. Each setting is an input of the validation tasks, so every organism of the
  run was checked again with other settings and its result replaced, unsaid. The
  launch now hands over the settings the run recorded, with the types of the main
  launch, and a run now records those it did not (hit rate, preset, consensus). Where
  the configuration has changed since, the dialog names the settings. Checked with
  nanometanf (a local checkout, 1.12.1dev) in `-stub` mode with the engine's own
  command: first organism 6 tasks run; second organism, with a changed
  configuration, the 5 tasks of the first taken from the cache; the same again, 11
  from the cache and none run.
- **An acknowledgement above the alert's present reads is refused** (`f5ff9bd5`):
  the page was drawn from earlier results in the same folder.
- **A failed confirmation check is not lost input in the report** (`c55de595`).
- **The run lock** (`e73670c8`): a file another user's application left behind no
  longer refuses every Start; the lock records when its pipeline was created, so a
  number given to another program after a restart is not taken for it; a validation
  refused because the lock could not be read says so.
- **The star** (`ab0f04b7`): the documents said that it never lowers an alarm. That
  holds for switching on only; the text is corrected, the notice says when an alert
  ends, and the star asks first (R32: one press had turned ACTION REQUIRED into a
  green ALL CLEAR where no other alert stood). The report says why an acknowledged organism has no reads in it
  (`3de18a6e`).
- **Dash's banner said "pending confirmatory validation" above a validated alert**
  (`2a9759ec`; older than this plan): it read a Store that is filled later and
  follows the selected sample. It now asks the results, as the API does.
- **A failed confirmation check was said to take reads out of every count**, in the
  report's clause on failed tasks and in the verdict's (older than this plan). One
  function (`core/export/run_status.split_failed_tasks`) tells the tasks of the
  validation subworkflow apart; the report names them and says that the counts are not
  affected.
- **A failed task was named by the rest of its tag** (`taxid263)`; older than this
  plan). The tags of nanometanf's per-organism tasks hold a colon
  (`barcode01:taxid263`) and the name was cut at the last one, so the correction above
  did not recognise the checks it was written for, and the checks of several samples
  became one. The workflow path alone is cut now, by one function
  (`core/utils/task_names.py`) for the trace and for Nextflow's error line.
- **A star did not ask in two cases** (second review): when the results folder was gone
  or could not be read, and in `/v2` for the second of two organisms on one database
  node, pressed before the next hub tick. The star now asks the results and the
  watchlist as they are at the press, by one function for both interfaces. A project
  whose results folder was never there is not asked about.
- **`/v2` sent people to the Dash interface for what it has**: the readiness panel,
  the Watchlist page's sentence on a missing taxonomy index and the Dashboard's last
  line.
- **Dash's header said "Ready" beside an enabled Start** before anything was checked
  (`1cc0e2f4`; older than this plan). It was the layout's text only.
- An edited annotation reaches an open Dash Organisms tab (`b94ff24d`); the hint of
  an empty watchlist on `/v2` names its own Watchlist page (`a879efa0`).

## Measurements

Machine: Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 arm64; headless Chromium under
Playwright for the browser tests. Other programs were running; the 1-minute load
average is given with each figure. All data are synthetic. Taken on 2026-12-10 at
`d2449666` (this documentation changes no code), with a scratch script that was not
committed unless a committed test is named.

**Routes**, through the in-process ASGI client, load 3.8:

| Request | Data | Median (maximum) | Size |
|---|---|---|---|
| `POST /alerts/acknowledge` | 30 alerts, 8 samples; 30 requests, each a line written and flushed | 3.4 ms (3.8) | |
| `GET /alerts` | 30 cards with 5 samples each, none acknowledged; 20 requests | 1.5 ms (1.6) | 35,376 bytes |
| `GET /alerts` | the same, all acknowledged | 2.1 ms (2.3) | 36,726 bytes (budget 40,000) |
| `GET /validation/on-demand` | nothing runs; 20 requests | 1.1 ms (1.4) | 451 bytes |
| `GET /validation/on-demand` | a validation holds the lock; 20 requests | 1.1 ms (1.3) | 605 bytes |

Budget 200 ms per route. Earlier tasks measured `POST /organisms/{taxid}/validate`
at 7.3 ms (median of five, load 13.8; Task 9 report) and
`PUT /organisms/{taxid}/watched` at 5.6 and 6.2 ms (load 22 to 23; Task 13 report).

**An acknowledgement to the other interface's screen**
(`tests/e2e/test_v2_acknowledge.py::test_an_open_v2_page_follows_dashs_acknowledgement_within_3_s`):
from the click in Dash to the text on an open `/v2` page 1.50, 1.79 and 1.53 s in
three runs at load 4.2 to 7.8 (budget 3 s). The other direction is asserted by
`::test_an_acknowledgement_is_seen_in_both_interfaces_and_the_report` and was not
timed here; Task 4 measured 2.3 s from a Dash click to a second Dash tab (one
measurement).

**Cancel to the end of the last process** (a fake Nextflow with one child process,
both made to hang; `tests/e2e/test_v2_on_demand.py`; three runs, load 5.2 to 15.0):

| Cancelled from | Times |
|---|---|
| `/v2`, page loaded again meanwhile | 0.55, 0.55, 0.68 s |
| Dash | 2.09, 2.05, 0.98 s |
| Dash, page loaded again meanwhile | 0.80, 2.33, 0.61 s |

The bound is 10 s for the signal to be obeyed, then SIGKILL. With a real Nextflow
and a scratch workflow of one `sleep` task, every process had ended 0.45 s after the
cancel (Task 7 report). A real nanometanf run was not cancelled.

**Page size**: the Dashboard holds 2,944 elements with 30 acknowledged cards at 96
samples (budget 3,000). The Organisms response at 129 watched organisms is 111,951
bytes without validation results and 132,480 bytes with all of them validated by
both methods (Task 8 report; budget 140,000).

## Gates (2026-12-10, head `d2449666` plus this documentation)

| Gate | Result |
|---|---|
| `<nf-core>/bin/python -m pytest -q -p no:cacheprovider`, default `TMPDIR` | 9707 passed, 1 failed, 306 skipped, 5 xfailed (178 s; load 6.9 at the start, 44.1 at the end). The failure is `tests/test_api_watchlist_jobs.py::test_the_job_routes_answer_within_200_ms`, a time budget; it passed in three runs alone (`-n 0`), as it had in earlier tasks. `tests/test_readiness_db_location.py` is included and also passes alone (14 passed). CLAUDE.md recorded 9160 passed before this plan |
| `npm --prefix frontend test -- --run --maxWorkers=4` | 110 files, 1030 tests passed (86 s) |
| `npm --prefix frontend run typecheck`, `lint`, `build`, `check:api` | clean; `schema.d.ts` matches `docs/api/openapi-v1.json` |
| `npm --prefix frontend run size` | initial JavaScript 204.4 kB gzip (budget 250), CSS 42.0 kB (60), QC 13.8 kB (20), Validation 16.2 kB (20), Configuration 7.7 kB (25), Watchlist 13.2 kB (20), Preparation 8.5 kB (20), Deployment 8.5 kB (20), Taxonomy 406.3 kB (425) |
| `python scripts/check_code_size.py` | no new violation, 144 baselined |
| `NANOMETA_E2E=1`, `tests/e2e/test_v2_acknowledge.py` and `test_v2_on_demand.py`, `-n 0 -s` | 16 passed (200.5 s, load 3.9 to 5.5). The whole browser suite was not run again here; Task 14 reported 189 passed |
| The tests that read the checklists, the decision records or the API contract (`test_parity_checklists`, `test_decision_records`, `test_compatibility_matrix`, `test_api_openapi_snapshot`, `test_frontend_contract`, `test_frontend_words_match_dash`) | 118 passed |

After the corrections of the whole-branch review (code at `1cc0e2f4`, 2026-12-10):
whole Python suite 9732 passed, 0 failed, 306 skipped, 5 xfailed (165 s, load 8 to
10); the time budget that failed above now takes the best of three calls. Frontend:
1032 tests passed in two runs; a run beside the Python suite had one failure whose name
was not kept. Typecheck, lint, build, `check:api` and `size` clean (initial JavaScript
204.4 kB). Code size: no new violation. Browser tests `test_v2_acknowledge`,
`test_v2_on_demand`, `test_v2_watch_star`, `test_dash_page_load` and
`test_v2_run_control`, `-n 0`: 30 passed (345 s, load 4.5 to 9.9).

After the star's question (R32, 2026-12-10): whole Python suite 9742 passed, 0 failed,
307 skipped, 5 xfailed (183 s, load 8 to 12); a run before it had one failure in
`tests/test_fingerprint_saturation.py`, which waits for 50 ms and passed alone.
Frontend: 1035 tests passed, typecheck, lint, build, `check:api` and `size` clean
(initial JavaScript 204.7 kB). Browser tests `test_v2_watch_star`,
`test_v2_acknowledge` and `test_dash_page_load`, `-n 0`: 11 passed (167 s).

After the texts on failed checks and on the Dash interface (2026-12-10): whole Python
suite 9748 passed, 0 failed, 307 skipped, 5 xfailed (166 s, load about 16); frontend
1035 passed and its other checks clean; browser tests `test_v2_watch_star`,
`test_v2_offline_and_access`, `test_v2_watchlist` and `test_v2_dashboard`, `-n 0`: 32
passed (275 s).

After the corrections of the second review (2026-12-11): whole Python suite 9779
passed, 0 failed, 307 skipped, 5 xfailed (147 s); a run before it, under a higher
load (12 to 24), had one failure in
`tests/test_api_on_demand.py::test_a_server_shutdown_cancels_it`, which asks once, at
once, whether a killed child process is gone; it passed alone five times. Frontend: 1035
passed and its other checks clean. Browser test `test_v2_watch_star`, `-n 0`: 4 passed
(71 s).

## Open questions for the project owner

None of these was changed by this plan, except where stated. Two earlier questions
are settled: Dash's "Ready" before anything was checked (R31) and the star's question
before it ends a present alert (R32).

1. **Watched families never reach the verdict, and watched genera only by name.**
   The verdict reads species rows; an Organisms card matches any rank. Observed
   through the API on a generated report with 900 reads of *Human mastadenovirus C*
   under the family Adenoviridae in each of two samples, the family watched at high
   level and threshold 10: the verdict read **ALL CLEAR** ("0 of 1 watched pathogens
   above alert threshold across 2,000 reads") while the family's card read
   **DETECTED** with 1,800 reads, labelled "Species". Reproduced again for this note.
   The shipped entries above species rank, tried with a short list of species names
   (Task 13 report and its review; the same with an NCBI and a GTDB profile):

   | Entry | List | Species row | Verdict |
   |---|---|---|---|
   | Adenoviridae | who_drinking_water | Human mastadenovirus C; Mastadenovirus caesari | ALL CLEAR |
   | Astroviridae | who_drinking_water | Mamastrovirus 1 | ALL CLEAR |
   | Norovirus | who_drinking_water | Norwalk virus | ALL CLEAR |
   | Norovirus | who_drinking_water | Norovirus norwalkense | ACTION REQUIRED |
   | Norovirus | foodborne, wastewater_surveillance | either name | ACTION REQUIRED |
   | Enterovirus | who_drinking_water | Enterovirus C; Enterovirus coxsackiepol | ACTION REQUIRED |
   | Rotavirus | who_drinking_water | Rotavirus A; Rotavirus alphagastroenteritidis | ACTION REQUIRED |
   | Rotavirus | wastewater_surveillance | the same | MONITORING |
   | **Poliovirus (critical)** | wastewater_surveillance | Enterovirus coxsackiepol | no alert |
   | Sapovirus | who_drinking_water | Sapporo virus | no alert |
   | Sapovirus | who_drinking_water | Sapovirus sapporoense | alert |
   | Parechovirus, Acanthamoeba | who_drinking_water | species with the genus name | alert |

   The species names were chosen by hand from a short list, not taken from a
   database, so other names may fail too. Poliovirus is here although it is no
   genus: the entry carries the older name of its species (*Enterovirus C*) and not
   the present one (*Enterovirus coxsackiepol*), so a database that uses the present
   name raises no alert for this critical entry.
   Where a genus entry does alarm, it counts its largest species, not the genus.
   Proposed: let an entry above species rank match its own row in the report, with
   that row's cumulative reads, in the verdict's matcher as the card does. Cost:
   moderate, one to two days with tests, because the one-alert-per-entry rule and the
   attribution read the same matching, and a detection that is green today would
   become red. A smaller step, half a day: replace the family entries of
   who_drinking_water by their species, and state on the card of such an entry that
   it raises no alert. That step alone leaves the genera whose species carry another
   name, and Poliovirus; these need the species' names as alternative names of the
   entries. Until then, an ALL CLEAR with who_drinking_water on does not cover
   adenoviruses or astroviruses, nor noroviruses and sapoviruses that the database
   lists under a name without the genus; with wastewater_surveillance on it does not
   cover poliovirus where the database lists it as *Enterovirus coxsackiepol*.

   **Answered on 2026-12-11: fixed** on the branch `fix/watched-taxa-above-species`
   (design `docs/superpowers/specs/2026-12-11-watched-taxa-above-species-design.md`).
   An entry above species rank counts its own report row, by its name or, on a
   database whose taxids are NCBI's, by its NCBI taxid, and by nothing else; the
   verdict, the alert panel, the notices, the Organisms cards, the watched banner and
   the exported report read one rule. Poliovirus, Norovirus and Sapovirus gained the
   present names of their species, and every shipped entry is now checked against a
   committed table of NCBI's names (`tests/fixtures/watchlist_ncbi_names.json`).
   Checked with a Kraken2 virus database and simulated reads of real genomes: an
   adenovirus and an astrovirus sample read MONITORING where they read ALL CLEAR.
   Two faults of the old code were found and fixed in passing: an Organisms card and
   the exported report could name one organism for another's reads (Sudan ebolavirus
   reads read as *Orthoebolavirus zairense*), and the Dashboard's notices named
   *Enterovirus* where the verdict named the critical Poliovirus entry.
2. **An alert for a watched subspecies shows the species' reads.** With
   *F. tularensis* subsp. *holarctica* watched, and 350 of its reads among 600 of the
   species in each of two samples, the alert names the subspecies at 1,200 reads while
   its Organisms card reads 700 (reproduced for this note). The species row matches
   the entry by the first words of its name and has the larger count. An
   acknowledgement records the alert's number. Proposed: where the report has a row
   of the entry's own rank or number, count that row. Cost: about a day; the tests of
   one alert per entry have to be read again, and a subspecies whose own reads are
   below its threshold would no longer alarm through its species, which is a decision
   and not only a correction.

   **Answered on 2026-12-19: fixed.** Every alert carries `own_row` (the entry's own
   report row by `broad_taxa.row_is_the_entrys_own`: the stricter `entry_owns_row`
   plus the entry's own `db_taxid`), and `_dedupe_alerts_by_entry` keeps that row
   over any row that contains it, whatever the reads. The alarm decision was
   deliberately NOT changed: any matched row above the entry's threshold still
   raises it, so a subspecies whose own reads are below its threshold still alarms at
   its species' row, and the card then names the row it counted
   (`alerts.counted_note`: "within Francisella tularensis: 1,200 reads", "counted at
   Francisella tularensis"; `AlertCardView.counted_note`, shown by Dash and `/v2`).
   The strict xfail that recorded the defect
   (`test_organisms_watched_matches_verdict.py::test_a_subspecies_entry_is_matched_by_its_own_row_only`)
   is a plain test now; fence `tests/test_watched_subspecies_own_row.py`. An entry can
   still stand under both headings where its own row is sub-threshold and the
   containing row alarms, as it could before.
3. **The preparation takes the first row GTDB returns for a name without comparing
   it** (`GenomeDownloadManager.fetch_gtdb_accession`; pinned as it is by
   `tests/test_on_demand_genome_lookup.py::test_the_preparations_search_takes_the_first_row_as_before`).
   If the first row is another species, its genome is stored as the watched
   organism's and confirmation testing aligns against it. Found by reading the code;
   no case was observed with the live service. This plan made the on-demand lookup
   compare the species. Proposed: the same comparison in the preparation. Cost: small,
   half a day with tests; a name that GTDB spells differently would then read "could
   not be fetched" instead of being taken unchecked.

   **Answered on 2026-12-19: fixed.** `same_species` defaults to True in
   `fetch_gtdb_accession` and `download_genomes_batch`, so the preparation's own
   search compares the species as the on-demand lookup does. GTDB holds no
   subspecies, so a subspecies entry is not given the species' representative: its
   own number is asked of NCBI, which is the closer reference
   (`test_on_demand_genome_lookup.py::test_the_preparations_search_compares_the_species`,
   `::test_a_subspecies_is_not_given_the_species_representative`).
4. **A species starred on a hybrid (flextaxd) database is recorded with its grafted
   number as its NCBI taxid**, because the database's taxids are, as a whole, NCBI's
   and nothing marks the grafted ones. The preparation then asks NCBI for that number.
   Today the numbers from 4,000,000 upwards are mostly unassigned there, so the fetch
   fails; once NCBI assigns one, it would be another organism's. Found by reading the
   code. Proposed: record a starred row by its database number on every database, or
   keep the start of the grafted block in the database profile. Cost: small for the
   first (half a day), but the entry then has no NCBI taxid and its genome is looked up
   by name.

   **Answered on 2026-12-19: fixed, the first way.** `organism_watch._add` records a
   starred row by its `db_taxid` on every database, because the number is a node of
   the loaded database and nothing more. The entry carries no NCBI taxid, its genome
   is looked up by name, and its own node keeps it from being merged into an entry
   that carries the same number; on a plain NCBI database a starred species therefore
   has no NCBI link in its report either
   (`test_api_organisms_watch.py::test_a_starred_row_is_recorded_by_its_database_number`).

## What Phase 5 and Phase 6 take over

Phase 5: a real run with a validation and a Cancel against nanometanf, a real
database and a real genome fetch; question 1; a second computer opening the pages.
Phase 6: with Dash go its validation worker and the code that ends it at exit, the
request Stores and the rule on `data=None`, and the per-tab follows. The list is in
`docs/superpowers/specs/2026-11-26-react-migration.md`, "State on 2026-12-10".

## What was not measured

- Any real nanometanf run, `--validation_only` included, a real Kraken2 database, a
  real BLAST or minimap2 alignment, or a live sequencing run. The browser tests'
  Nextflow is a fake that publishes files in nanometanf's layout.
- A genome fetched over the network; GTDB's row format was not checked live.
- Two applications on two computers, or the locks on a network volume. The page from
  another computer is simulated by the address given to the server.
- A field laptop, Linux, Firefox or Safari.

## Known limits

The full list is in CLAUDE.md, "Known limits of Phase 4g". From the whole-branch
review:

- **Real-time runs**: their checks carry a batch number, so an on-demand validation
  cannot take the earlier organisms from the cache and checks them again, from the
  pooled reads, with the run's settings.
- A run started before these corrections recorded no hit rate, preset or consensus
  settings; for those the present configuration is used. Where one of them was changed
  since, every organism of that run is checked again with the new value, and the
  dialog does not say so, because the run's value is not known.
- A results folder that was gone before the application started (`/v2`) or the page
  was opened (Dash) reads as a project without a run, as in the verdict, so a star
  asks nothing about it.
- **Two data folders on one shared results folder** (two accounts): a Start from the
  one does not see a validation from the other, may archive the folder under it, and
  that validation can then publish the earlier run's result into the new run's
  `validation/`. The other direction is refused by the run lock.
- With the Bioshield and the shipped lists on together, *Influenza A virus* (on a
  GTDB database also `Salmonella enterica_B`) stays at moderate after its star was
  switched off and on. A species starred beside *E. coli_E* is alerted under that
  name.
- Under All Samples an organism's card states the result of its deepest sample and
  the alert card that of its best one, so the two badges can disagree (seen: "Low
  Match" and "Validated (in 1 of 2 samples)"). The Organisms card does not name its
  sample.
- Dash can show an alert card without its new validation or acknowledgement for up
  to 120 s, when a polling tick overtakes the answer (seen in two of three traced
  runs). It is the lost-render limit of plan 3c.
- The notices of `/v2` stack in the fixed top of the page until they are closed:
  with three of them 325 of 800 px at 1400 px wide, 528 of 844 px at 390 px.
- Texts of `/v2` that keep Dash's names for places it divides otherwise: "Watchlist &
  Preparation" (two pages here) and "the Configuration / Validation / Organisms tab".
  They are Dash's sentences or shared with Dash, and every place they name exists in
  `/v2`.
- The report and the verdict still say of a failed assembly task that its reads are
  absent from the counts; an assembly takes none out either.

