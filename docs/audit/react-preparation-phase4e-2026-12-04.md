# Preparation from /v2 (Phase 4e): one engine, stage records, one lock, the Preparation page, checklist and measurements, 2026-12-04

Verification of the work planned in
`docs/superpowers/plans/2026-12-04-react-migration-phase4e-preparation.md`
(Task 12), on the local branch `feat/react-migration-phase4e`, created from
`feat/react-migration-phase1` at `365c3462`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each with its
own review; the ledger and the task reports are kept in the plan workspace
(`.superpowers/sdd/2026-12-04-react-migration-phase4e-preparation/`, outside
the tracked files). "Ledger" is `progress.md` there; "Task N report" is
`task-N-report.md`. Design: `docs/superpowers/specs/2026-12-04-react-migration-phase4e-preparation-design.md`.
This note states what was built, measured and not measured; it does not
declare a review passed. The whole-branch review was made after the first
version of this note, and its fix wave is recorded below ("Final review fix
wave"); the project owner has not reviewed it.

## Outcome

An operator can prepare a machine from `/v2/preparation` without opening
Dash: see what the readiness checklist finds missing, run each of the eight
preparation stages or all of them, fetch, delete and import reference
genomes, set the database profile override, and read each stage's last
result. Dash's Run Preparation, its Advanced cards, the Deploy Offline
wizard's preparation steps and `nanometa-prepare deploy` run the same stage
entry points, take the same installation lock and write the same stage
records, so the two interfaces and the command line state one preparation.

Before this plan each of those drove the engine's private `_run_*` methods
in its own process, with no lock: two preparations could write one genome
cache at once; a stage that partly failed (genomes that could not be
fetched, BLAST databases that could not be built) read green (F7);
genomes were fetched for switched-off organisms (F5) and counted under a
different taxid from the one they were fetched under (F4); Remove All
deleted every genome in the cache while its list showed only switched-on
organisms (F6); the Cancel controls were not refused for a page from
another computer (F11); the Run Preparation card described four of its
eight stages (F13); the genome counts did not follow a scan or a database
switch (F14); and a cancelled worker could leave a truncated FASTA or a
half-built BLAST database that read as present.

Built:

- `core/workflow/preparation_records.py` and the engine's public entry
  points (Task 2): `MobileLabPreparer.run_stage` and `run_all`, each
  returning a `StageRecord {stage, level, sentence, details, counts,
  finished_at}` whose level and sentence are decided in Python; the genome
  stage over the switched-on watchlist by `genome_taxid_for_entry`, three
  fetches at a time with a cancel checked before each; the BLAST stage
  building missing databases and retrying failed ones. Task 2 also found
  that the engine's watchlist fallback iterated a dict's keys and always
  returned an empty list, so `nanometa-prepare deploy` had generated no
  mappings and fetched no genomes from the live watchlist.
- `core/workflow/preparation_state.py` (Task 3): the installation lock
  (`<data_dir>/preparation.lock`, exclusive non-blocking `fcntl.flock`,
  holder `v2`, `dash` or `cli` and what runs) and the records file
  (`<project state>/preparation_results.json`, atomic, damaged records
  skipped and logged once per version).
- `core/utils/genome_files.py` (Task 4): genome FASTAs and BLAST database
  sets written under temporary names and renamed when complete, the BLAST
  header last; a cancel inside the genome and BLAST batches starts no new
  work; leftovers of a killed write swept after one hour; kingdoms looked
  up by the fetch taxid.
- `core/taxonomy/live_mappings.py` and `core/taxonomy/db_info.py` (Task 5):
  the live-mappings loader moved from `app/callbacks/startup.py` into core,
  and `after_preparation(config)`, which makes the app's mapping collection
  and genome manager follow a preparation.
- Dash on the stage entry points (Task 6, `app/tabs/preparation_stage_runs.py`):
  every preparation action under the lock (R4), records written, the
  banner, the dialogs and the wizard rendered from the records (F7), the
  card naming all eight stages (F13), every Cancel through a main-process
  gate that refuses another computer (F11, R5), and `nanometa-prepare
  deploy` under the lock, printing each record.
- `viewmodels/preparation.py`, `api/preparation.py` (Task 7): the view and
  `GET /preparation`, read through the held genome manager or a read-only
  `CacheReader` (a fresh manager had built 352 BLAST files from one read in
  the task's test); Dash's genome counts from the same function and
  following a scan and a database switch (F14); Remove All stating what it
  deletes (F6); deletes refused during an analysis (D13).
- `api/preparation_jobs.py`, `core/workflow/preparation_runs.py`,
  `core/taxonomy/profile_override.py` (Task 8): the nine write routes, the
  job kinds `preparation`, `genome_download` and `genome_import` with a
  cooperative Cancel, deletes on the folder the view counts without
  building a genome manager, Delete All saving the metadata once. Task 8
  also fixed `_save_metadata`, which merged deleted genomes back from the
  file, so Delete All's count never fell (in Dash too).
- React (Tasks 9 and 10, `frontend/src/preparation/`): the readiness
  checklist with Check Everything and Fix links, the eight stages with
  their records, Run and Run All, the database section with the override,
  the reference genomes with Download, Delete one, Remove All and paging,
  Import Genomes with the folder browser's new archive mode;
  `PreparationTasksProvider` in the shell; a `job.done` reads the
  Preparation and Watchlist pages again only for a job kind that can change
  them (`api/jobEnds.ts`).
- Browser tests at the exit (Task 11): `tests/e2e/test_v2_preparation.py`
  (7 tests, 8 items), which found that Dash never read the records file and
  that an open Dash tab did not follow a `/v2` job (R14).
- Dash follows a change made elsewhere (Task 11b,
  `app/tabs/preparation_follow.py`): the Run Preparation card shows each
  stage's last record from the file, states a preparation running
  elsewhere, and a main-process gate makes an open tab follow a change of
  the records file or the genome metadata (R15, R16).
- `docs/parity/preparation.md`, complete (44 rows; below).

## Corrections (both interfaces unless marked)

- F4: an organism's genome is named by its database taxid first
  (`genome_taxid_for_entry`) for counting, fetching, the one-row download
  and deleting.
- F5: genomes and BLAST databases, their counts and lists cover the
  switched-on watchlist; the taxid mappings cover every entry.
- F6: the Remove All confirmation states that every genome in the cache is
  deleted and names separately how many belong to no switched-on organism;
  the request carries the count shown and a different count is refused
  with the new count, nothing deleted.
- F7: every stage result is a record; a stage that partly failed reads
  `warnings`, never done; Dash's banner, dialogs and wizard render records.
- F11: Dash's Cancel controls refuse a page from another computer, through
  a gate and, for a crafted request, in the job manager.
- F13: the Prepare sequence lists all eight stages by name.
- F14: genome counts and the Watchlist page's In Database and Genome/BLAST
  columns follow a finished preparation job, a scan and a database switch
  (closes the plan 4d limit; a delete made elsewhere still does not reach
  an open Watchlist page).
- D13: deletes are refused while a run is active or starting or an
  on-demand validation started by Dash in this process runs.
- Outputs complete or absent: a cancelled or killed write leaves nothing a
  reader takes as complete (Task 4).
- One preparation at a time per installation: a second start from Dash,
  `/v2` or the command line is refused at once naming who runs.
- React only: Delete one asks for a confirmation; a typed taxid is cleared
  when the list of unrecognised files changes or an import is accepted
  (R13).

## Rulings recorded in the ledger

Each with its reason and its cost if it is wrong. Where the ledger states
the cost, it is quoted in substance; for R4, R5, R8, R9, R10, R12 and R13
the ledger gives none and the cost below is this note's reading.

- R1: the genome stage fetches through
  `download_genomes_batch(max_workers=3, cancelled=...)` from Task 2 on
  (moved from Task 4), so Dash's Download Missing kept its parallel speed
  when it became the stage. Cost if wrong: `genome_manager.py` was touched
  earlier than planned; no behaviour depends on it.
- R2: the cancel test asserts that no fetch starts after the cancel and
  that `counts["fetched"]` equals the fetches that completed, not a fixed
  number, because three workers make the count non-deterministic. Cost if
  wrong: none.
- R3: a stage that never started because a cancel came first writes no
  record; a stage that started and was cancelled writes its `cancelled`
  record. Cost if wrong: a cancelled run replaces the stage's previous good
  record with `cancelled` (accurate for that stage, but the earlier result
  is no longer shown).
- R4: Dash's actions that are stages run the stages (Run Preparation is
  Run All; Scan Database is the index and mappings stages; Download
  Missing the genome stage; Build Search Index the BLAST stage); the
  one-row download, delete one, Remove All, Test Download and the imports
  take the lock but write no record. Cost if wrong: those actions change
  what the stages' facts count (genomes present) without a record, so the
  genome stage's last record can describe an earlier state of the cache;
  the on-disk fact beside it is current.
- R5: F11 is enforced by routing each Cancel through a main-process gate
  whose Store is the worker's `cancel=` input. Cost if wrong: the rule
  rests on dash-renderer sending its cancel request only for a callback
  whose Inputs hold the cancel input, read in dash 4.1.0's source; a Dash
  upgrade that changes it would need the job-manager refusal (also added)
  alone. Task 11's browser test refused the Cancel gate's request from a
  LAN peer.
- R6: Dash's Download Missing runs the genome stage and then the BLAST
  stage (not offline), as the card always built the search indexes of what
  it fetched. Cost if wrong: none; `/v2` keeps the two stages separate.
- R7: Dash's wizard Run All holds the lock through its export step, so a
  preparation cannot change the genome cache while a bundle is written.
  Cost if wrong: `/v2` cannot start a preparation during a wizard export
  (stated by the busy sentence).
- R8: a delete is refused during an active or starting run or an on-demand
  validation; when the main process records no on-demand run, the run
  state alone decides. Cost if wrong: an on-demand validation started any
  other way (another process, a future `/v2` job of plan 4g) is not seen,
  and a delete during it can remove a genome it reads.
- R9: `/v2` deletes and the one-genome download act on the folder the view
  counts (`genome_cache_dir` or the data folder); a delete takes the lock
  and writes no record. Cost if wrong: Dash's own delete and Remove All
  still act on the shared manager's folder, so the two interfaces can
  count and delete different caches when that manager serves another
  folder (a known limit).
- R10: an import path must be absolute and name an existing folder, or an
  existing regular file ending `.tar.gz`, `.tgz`, `.tar` or `.zip`. Cost if
  wrong: a path the operator types relative, or an archive with another
  suffix, is refused with a sentence and must be named again.
- R11: the added loopback-only route `GET /preparation/genomes/unrecognised`
  holds, in memory, the files the last import could not name. Cost if
  wrong: one extra route; a restart forgets the list (a known limit).
- R12: a `done` record is drawn neutral (green is reserved for an earned
  ALL CLEAR in React), `warnings` amber, `failed` as a caution with its own
  icon; the page is read again every 10 s while shown. Cost if wrong: a
  clean stage differs from a skipped one by icon and label only, not by
  colour (an owner question).
- R13: a taxid typed for one list of unrecognised files surviving into a
  later import was re-graded from minor to Important, because a pre-filled
  wrong taxid attaches a genome to the wrong organism. Cost if wrong: one
  fix round of Task 10.
- R14: Task 11's findings that Dash never read the records file and did
  not follow a `/v2` job were spec gaps (D2, goal 5); Task 11b was added.
  Cost if wrong: one more task.
- R15: Task 11b's two additions were accepted: `sse_client.js` writes a
  `job-announced` Store on `job.done` so the follow gate checks at once
  (else up to 60 s at the idle cadence), and `live_store_payloads` fills
  the tab's mapping Stores (else the In Database column never followed).
  Cost if wrong: one more Store, which must not bump `sse-tick` (checked by
  `tests/test_sse_dash_bridge.py::test_job_events_are_forwarded_but_are_not_a_refresh`).
- R16: an open Dash tab shows a preparation started elsewhere as running
  only once a records or genome metadata file moves or the tab renders.
  Cost if wrong: a long single stage started elsewhere that writes neither
  file (`build_index` alone on a large database) is shown in Dash only at
  its end; a Dash Start in that window is still refused at once by the
  lock.

## Parity checklist

`docs/parity/preparation.md` is `complete`: 44 rows (41 from Task 1, three
added: PREP-42 to PREP-44). Ported: PREP-03, 04, 06, 08, 14, 16, 17, 18,
19, 22, 33 (11). Ported with correction: PREP-02, 05, 07, 09, 10, 11, 12,
15, 20, 21, 23, 24, 25, 26, 27, 28, 30, 31, 32, 34 (20). Added in React:
PREP-42 (one preparation at a time, stated in both interfaces), PREP-43 (a
change made in one interface reaches the other), PREP-44 (each stage's
on-disk fact and "Not run"). Not ported: PREP-01 (the `/v2` checklist is
always open), PREP-13 (Run All Steps is the retry), PREP-29 (the Test
Download, D8), PREP-35 (the header's Start serves), PREP-37 to PREP-40 (the
Deploy Offline wizard: `/v2` has one Prepare sequence; Dash's wizard was
corrected and its corrections are named in each row). Left out (Phase 4):
PREP-36 (Open Deployment, plan 4f) and PREP-41 (Regenerate mappings, offered
by the bundle import of plan 4f; Dash's control runs the three stages).
`tests/test_parity_checklists.py` passes.

## Measurements

Machine: Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 arm64, headless Chromium
under Playwright for the browser tests. Other projects' jobs were running;
the 1-minute load average is given with each figure. Taken on 2026-12-04 at
`bfd65fda` (this documentation changes no code). The figures re-measured
for this note are from the committed tests run with `-s`, which print them;
the earlier figures are from the task reports, named as such.

**`GET /preparation` at 129 entries** (the test rig of
`tests/test_api_preparation.py`: the 129-entry Bioshield-shaped list, 65
switched-on genomes present plus 2 on no watchlist, every third with a
BLAST database; requests through the in-process ASGI client; median of
five after one warm-up):

| Request | Median | Size | Load |
|---|---|---|---|
| missing list, page 1 | 4.4 ms | 6,130 bytes | 8.5 |
| present list, page 2 | 4.5 ms | (page 1: 6,691 bytes) | 8.5 |
| present list, page 3 (last) | | 4,999 bytes | 8.5 |
| Task 7 report, same rig | 3.6 ms (both) | 6,130 / 6,675 / 4,989 bytes | 3.5 |

Budgets 200 ms and 64 kB
(`::test_the_route_answers_within_200_ms_at_129_entries`,
`::test_the_payload_at_129_entries_is_within_64_kb`). In the browser test
at 129 entries with an empty genome cache
(`tests/e2e/test_v2_preparation.py::test_the_129_entry_page_is_within_budgets`):
761 DOM elements (budget 3,000), one `GET /preparation` of 6,098 bytes in
28 ms (load 8.9); Task 11 measured 42 ms at load 12 and 249 ms at load 110.

**Write routes** (`tests/test_api_preparation_writes.py::test_write_routes_answer_within_200_ms`,
median of five after a warm-up, load 8.5; Task 8 reported 1.8 to 6.5 ms
for the first five and 95.3 to 102.6 ms for Delete All at load 16.5 to 17.1):

| Route | Median |
|---|---|
| `POST /preparation/run` | 2.6 ms |
| `DELETE /preparation/genomes/{taxid}` | 3.2 ms |
| `PUT /preparation/profile-override` | 2.4 ms |
| `DELETE /preparation/profile-override` | 1.9 ms |
| `POST /preparation/readiness-check` | 1.7 ms |
| `DELETE /preparation/genomes` (129 genomes with BLAST sets) | 66.8 ms |

**Cancel during the genome stage**
(`tests/e2e/test_v2_preparation.py::test_cancel_during_the_genome_stage`:
six genomes, a fake `datasets` held at its start so exactly three fetches
are in flight, one of them then made a cut-off transfer, Cancel clicked in
the page, the fetches released): from the cancel to the job's end 0.19 s
(load 8.5; Task 11: 0.23 s at load 12). Outcome: "Downloading reference
genomes: Cancelled: 2 reference genomes were fetched before the cancel; 3
not attempted."; no fourth fetch started and the genomes folder held only
the two whole FASTAs.

**A start refused while the other interface runs**
(`::test_v2_and_dash_refuse_each_other_while_one_runs`, Dash's Scan
Database held in a fake `kraken2-inspect`): `/v2`'s answers 0.066 s and
0.025 s (load 8.6; Task 11: 0.04 to 0.09 s).

**A `/v2` Run All reaching an open Dash tab**
(`::test_run_all_from_v2_reaches_the_watchlist_and_dash`, the Dash tab open
from before the run, no reload; to the last of the stage records, the
genome counts, the index banner gone and the In Database labels): 4.65 s
from the job's `ended_at` (stated to the whole second, so up to 1 s too
long) and 4.04 s from the moment the test saw the job end, at load 7.7.
Task 11b measured 4.48 to 5.60 s and 3.92 to 5.13 s over five runs at load
3.6 to 13.9, and 4.59 s and 4.10 s after its fix round (load 8.7). The test
holds it to 15 s. Task 11b's diagnosis: the gate fired on `job-announced`
about 0.4 s after the job ended, the stage list rendered about 1.8 s after
it, and about 2 s more went to the genome statistics callback and the
test's polling of eight items.

**A quiet Dash tick of the follow gate** is two `os.stat` calls (asserted
by `tests/test_preparation_dash_follows.py::test_the_follow_gate_is_main_process_and_cheap`;
not timed).

## Gates (2026-12-04, head `bfd65fda` plus this documentation)

| Gate | Result |
|---|---|
| `conda run -n nf-core python -m pytest -q -p no:cacheprovider` | 9045 passed, 290 skipped, 5 xfailed (202.2 s, load 7.9 at the start, 18.1 at the end; CLAUDE.md recorded 8897 passed, 281 skipped and 5 xfailed before this plan; Task 2 measured 8910 passed, 281 skipped after its own commit) |
| `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2` | 103 files, 910 tests passed (131.1 s, load 15.4 to 9.3) |
| `npm --prefix frontend run lint` | clean (oxlint) |
| `npm --prefix frontend run typecheck` | clean |
| `npm --prefix frontend run build` | built (the usual chunk-size notice for plotly and the catalogue) |
| `npm --prefix frontend run size` | initial JavaScript 197.7 kB gzip (budget 250), CSS 41.0 kB (60), QC 13.8 kB (20), Validation 15.7 kB (20), Configuration 7.6 kB (25), Watchlist 13.2 kB (20), Preparation 7.8 kB (20), Taxonomy 406.3 kB (425) |
| `npm --prefix frontend run check:api` | `schema.d.ts` matches `docs/api/openapi-v1.json` |
| `conda run -n nf-core python scripts/check_code_size.py` | no new violation, 152 baselined |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_preparation.py` alone, `-n 0 -s` | 8 passed (71.6 s, load 7.4 to 8.9) |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_preparation.py`, `test_v2_watchlist.py`, `test_v2_configuration.py` | 34 passed, 1 failed (301.3 s under xdist, load 8.7 at the start, 8.5 at the end): the failure is the known flake `test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab` ("the control did not show 'Applied on v2 4' within 26.0 s (shows 'Applied on v2 3')"); re-run alone with `-n 0` it passed (30.0 s, load 7.7 to 8.1) |
| `tests/test_parity_checklists.py`, `tests/test_decision_records.py` | 56 passed; with `test_compatibility_matrix`, `test_frontend_contract`, `test_api_openapi_snapshot`, `test_api_run_control`, `test_frontend_words_match_dash` and `test_cache_inventory`: 176 passed |

## Final review fix wave (2026-12-04)

The whole-branch review (two seats, `final-review-a.md` and
`final-review-b.md` in the plan workspace) found no critical defect and
listed sixteen items to fix; each was fixed test first (the failing test
shown before the change), in four commits after `7282a980`:

- A-I1: a Dash tab's follow gate re-read the shared genome manager during
  a `/v2` job's genome stage and dropped the genomes the batch had fetched
  but not yet saved; the BLAST stage then built nothing for them and read
  done. `reload_metadata` now keeps a genome held in memory that the file
  does not list while its FASTA is on disk (the reviewer's probe now reads
  `built 1`).
- A-I2: Dash's one-row download fetched and cached under the entry taxid;
  its row now carries the genome taxid and the worker fetches the entry as
  the `/v2` download does (both taxids, `download_genomes_batch`).
- A-I3: `inspect.txt` is streamed into a temporary file and renamed only
  when kraken2-inspect succeeds (`kraken_utils` and `database_indexer`); a
  failed or timed-out run leaves no `inspect.txt`.
- B-I1: the state hub keyed its verdict and `config.changed` on neither the
  taxid mappings nor the database profile, so a `/v2` page kept a verdict
  computed with the earlier mappings after Generate taxid mappings, Run All
  or an override. The hub now compares `database_profile.matching_inputs()`
  (the collection's identity and size and the profile's two flags,
  in-memory reads); a quiet tick still makes one `check_data_freshness`
  call and parses nothing.
- A-m1: a start is refused at once only when the lock's record names a
  live process; a record left by a killed worker (a Dash Cancel) and a
  reader's probe no longer refuse it.
- A-m2: only the follow gate advances a tab's `preparation-seen` stamps,
  and the one-row download announces its end.
- A-m3: the command line writes its records through `record_writer` (a
  write error is logged, not a traceback).
- A-m4: the taxonomy snapshot is written atomically and its stage records
  `warnings` when nothing was written.
- A-m5: three Dash workers build the genome manager inside the lock.
- A-m6: `after_preparation` re-reads only a held manager of the configured
  folder and never builds one.
- B-M1: the page's own jobs hold its other controls and the server's
  running sentence about them is not shown.
- B-M2: a view in its error state keeps a running job's progress and
  Cancel.
- B-M3: a `/v2` job's end and a delete resubmit readiness with the genome
  set changed, so the checklist follows within one check.
- B-M5: a typed archive name without a folder opens the folder browser at
  the server's start folder, not at `/`.
- B-M6: `job.done` reads `GET /jobs` with a request of its own.
- A-m7 and this note: CLAUDE.md's follow-time figures read five runs, 4.2
  to 5.6 s, and 4.59 s after the fix round; the known limits were updated
  for each fix and now list the review's kept items (B-M4 focus, the
  snapshot's missing `gtdb_taxonomy`, `build_prep_result` counting skipped
  stages, the two override definitions, the Validating Entries dialog
  hypothesis and the smaller ones).

Gates after the fix wave (head `772e2672` plus this documentation):

| Gate | Result |
|---|---|
| `conda run -n nf-core python -m pytest -q -p no:cacheprovider` | 9066 passed, 290 skipped, 5 xfailed (201.3 s; 21 tests more than before the wave) |
| `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2` | 103 files, 915 tests passed (145.8 s, load 25.5 at the start, 11.7 at the end) |
| `npm --prefix frontend run lint`, `typecheck`, `build` | clean, clean, built |
| `npm --prefix frontend run size` | initial JavaScript 197.7 kB gzip (250), CSS 41.0 kB (60), Preparation 8.0 kB (20); other routes unchanged |
| `npm --prefix frontend run check:api` | `schema.d.ts` matches `docs/api/openapi-v1.json` (no response changed; the OpenAPI snapshot and the fixtures were not regenerated) |
| `conda run -n nf-core python scripts/check_code_size.py` | no new violation, 152 baselined |
| `tests/test_decision_records.py`, `tests/test_parity_checklists.py` | 56 passed |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_preparation.py` and `test_v2_watchlist.py` | 20 passed (110.5 s under xdist, load 7.9 to 9.3), no flake |

## Open questions for the project owner

1. Should Dash's per-row genome delete also ask for a confirmation, as
   `/v2`'s does? Dash deletes a genome and its BLAST database at one click.
2. Should an open Dash tab show a long single stage started elsewhere as
   running before it writes anything (R16)? Reading the lock record on
   every quiet tick would close the gap at the cost of one small file read
   per tab and tick beyond the two `os.stat` calls.
3. The Test Download of *E. coli* stays in Dash only (D8). Should it be
   removed from Dash as well, or kept until Dash is retired?
4. The Deploy Offline wizard keeps its layout in Dash (D12), now on the
   stage entry points. Its future, and the Regenerate mappings control of
   the bundle import, are plan 4f's: one Prepare sequence and a Deployment
   page, or the wizard kept?
5. A clean stage is drawn neutral in `/v2` (R12), as every "done" is
   outside the earned ALL CLEAR. Is that wanted, or should a done stage
   carry a colour?
6. Dash's genome statistics card and downloaded list still build a genome
   manager for a folder that has none (which can look names up at NCBI and
   run makeblastdb); `/v2` reads without building. Should Dash read through
   the same reader before Phase 6?
7. Delete All of 129 genomes is about 67 to 103 ms; a cache of several
   hundred genomes would pass the 200 ms budget of a write route. Should
   Delete All become a job?
8. The Fix link of the readiness row "Taxonomy Cache" points at its stage
   in `/v2` only (an addition to Dash's four). Should Dash have it too?
9. (Answered by the final fix wave: `inspect.txt` is now written through
   a temporary name; a Dash Cancel during `kraken2-inspect` may leave the
   temporary file, which nothing sweeps.)
10. The pre-existing browser test
    `tests/e2e/test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`
    fails under parallel load in about 2 of 10 runs (plan 4d). Should it be
    investigated now?

## What was not measured

- A Nextflow run, a live real-time run with the page open, a field laptop,
  Linux, Firefox or Safari.
- A real genome download from NCBI or GTDB, a real makeblastdb build in the
  browser tests (one unit test builds and searches a real BLAST database
  when makeblastdb is on the path), a real `kraken2-inspect` on a real
  database, or the time a real Run All takes: the browser tests use fake
  executables on the path and a fake database of three random `.k2d` files.
- Two installations, or two instances on one installation, in two
  processes in a browser (the lock's cross-process test in
  `tests/test_preparation_state.py` uses `spawn` without a server).
- A genome cache of several hundred genomes, a network or removable
  volume, or a full disk in a live run (the interrupted-write paths are
  unit-tested with patched writers).
- The `/v2` page and the Dash follow at 96 barcodes or during an analysis;
  the follow was measured with one open Dash tab.
- `GET /preparation` at 129 entries with the browser and a full genome
  cache together (the route was timed in-process with 67 genomes, and in
  the browser with none).

Known limits are in CLAUDE.md, "Known limits of Phase 4e".
