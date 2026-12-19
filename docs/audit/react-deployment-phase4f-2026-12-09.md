# Deployment from /v2 (Phase 4f): bundle export, verify and import as jobs, the Deployment page, the wizard removed, checklist and measurements, 2026-12-10

Verification of the work planned for plan 4f (Task 11), on the local branch
`feat/react-migration-phase4f`, created from `feat/react-migration-phase1`
at `bd897c5f`. The branch has not been pushed, so no CI run exists for it.
The plan was executed task by task, each with its own review; the ledger and
the task reports are kept in the plan workspace
(`.superpowers/sdd/2026-12-09-react-migration-phase4f-deployment/`, outside
the tracked files). "Ledger" is `progress.md` there; "Task N report" is
`task-N-report.md`. Design:
`docs/superpowers/specs/2026-12-09-react-migration-phase4f-deployment-design.md`.
This note states what was built, measured and not measured; it does not
declare a review passed. No whole-branch review has been made yet, and the
project owner has not reviewed the branch.

## Outcome

An operator can move a prepared installation to another computer from
`/v2/deployment` without opening Dash: export a bundle on the build machine,
verify the copy, and import it on the field machine, with the running
application taking the imported configuration, watchlist, mappings and
offline mode at once. Dash's Deployment tab, the `/v2` jobs and the command
line (`nanometa-prepare export`, `verify`, `import`, `deploy --output`) run
the same engine methods under the same rules. The Deploy Offline wizard was
removed from Dash (owner, 2026-12-09) and not built in `/v2`; its guidance is
the Preparation page's Run All followed by Export.

Before this plan (spec inventory of 2026-12-09):

- D1: an export wrote the archive under its final name, so a cancelled,
  killed or failed export left a truncated file named like a bundle (Dash's
  Cancel kills the worker, so this happened in practice).
- D2: an existing file of the same name was overwritten without a word.
- D3: export and import did not take the preparation lock, although the
  export reads and the import writes the genome cache, the BLAST databases
  and the mappings.
- D4: an export could be cancelled only by killing the worker, and a killed
  worker could leave a `docker pull` or a Nextflow pre-warm running.
- D5: an import had no progress and no cancel; killed during its copy it
  left the installation half-written, and nothing said so afterwards.
- D6: the wizard's eight steps repeated the Preparation stages and the
  export with a second set of words and a second Cancel.

Built (commits `b348f53b` to `83713933`):

- **Engine** (`core/workflow/bundle_manager.py`, Task 2, `b348f53b`,
  `3405ed7e`): the archive is written as `.<name>.<8 hex>.partial` in the
  destination folder (opened `xb`), fsynced and renamed over `<name>` only
  when complete; any exception or cancel removes the partial file (D1).
  `BundleExists` is raised before any work, and again before the rename,
  unless `replace` (D2). `cancelled` is asked between staging steps, per
  image, per pre-warm scenario, per archive member and before the rename.
  `core/workflow/bundle_children.py` `run_child` runs every child process
  of the export in its own session and ends its process group on a cancel
  (SIGTERM, then SIGKILL after 10 s), so a grandchild ends with it (D4 for
  `/v2` and the command line). `verify_bundle` takes `cancelled` as well.
- **Import** (Task 3, `185a93c7`, `04ba398a`): progress sentences, a cancel
  honoured until the first write into the installation and refused after
  it ("Copying into this installation; this step cannot be cancelled."),
  and a marker file `<home>/.bundle-import-in-progress.json` written before
  the first write and removed after the last (D5). A marker found while no
  import holds the lock is the CRITICAL readiness row "Bundle Import".
- **Adoption and the lock** (Task 4, `912c165f`):
  `core/workflow/bundle_adoption.py` `adopt_imported_bundle` is the one
  adoption of an import (offline mode, watchlist, mappings, configuration,
  import records, `after_preparation`), called by Dash's `finalize_import`
  and the `/v2` job; it never raises and states each failed step. Dash and
  the command line take the preparation lock for export and import (D3);
  `nanometa-prepare export --replace` and `deploy --replace` were added, and
  `deploy` refuses an existing `--output` before it prepares. The import
  records (`build_index`, `generate_mappings`, "Imported from a bundle
  built on <date>.") are written only when the bundle carried the
  configured database's index and mappings and the session took them.
- **The wizard removed** (Task 5, `94a34704`, D6): its card, stores, five
  callbacks, helpers, Cancel gate and request gate; the Deployment tab now
  opens with "Prepare this machine on the Watchlist & Preparation tab (Run
  Preparation), then export a bundle here." `holding()` is no longer
  re-entrant (R7 of plan 4e had existed only for the wizard).
- **The API** (Tasks 6 and 7, `5f15ec22`, `0c30a995`, `28c005b2`):
  `GET /deployment`, the loopback-only `GET /deployment/defaults`,
  `GET /deployment/estimate` and `GET /deployment/jobs/{job_id}`, the
  write routes `POST /deployment/export`, `verify` and `import`, the job
  kinds `bundle_export`, `bundle_verify` and `bundle_import`,
  `JobManager.refuse_cancel`, the folder browser's `mode=bundle`, the
  refusal of an import during an analysis (decision 14) and of a Start
  during an import (`import_running`, a fix-round ruling).
- **The page** (Tasks 8 and 9, `ccadb77f`, `ee067c1e`, `933b1939`,
  `96c815bf`): Export, and Verify with Import in one section,
  `DeploymentTasksProvider` in the shell, outcomes and details, the
  interrupted-import statement at the top.
- **Browser tests and a defect they found** (Task 10, `cdc1082f`,
  `83713933`): see the next section.

## A defect found by the browser tests: the callback cache in the bundle

`BundleManager.export_bundle` copied the whole `<data_dir>/cache` folder,
including the running app's Dash background-callback cache
(`cache/run-<pid>-<ts>/`, SQLite `cache.db`, `-wal`, `-shm`). Before plan
4f the export ran only in Dash's worker process. Since plan 4f the `/v2`
export runs in the app's own process, and closing any descriptor on a
SQLite file releases that process's POSIX locks on it: after one `/v2`
export, later Dash background callbacks in the same process answered 500
with `database disk image is malformed` or `disk I/O error` (Task 10
report: reproduced five times in bisection runs, none in five runs with the
fix). The folder is also of no use on another machine. The fix
(`cdc1082f`) leaves out `run-<int>-<int>` folders directly under `cache/`
(`core/utils/paths.CALLBACK_CACHE_RE`, `_without_callback_caches`), pinned in
`tests/test_bundle_manager.py::TestTheCallbackCacheStaysBehind::test_the_export_skips_the_apps_callback_caches`
and by an assertion in
`tests/e2e/test_v2_deployment.py::test_v2_and_dash_refuse_each_other_while_one_exports`
that Dash's bundle has no `cache/run-*` member. CLAUDE.md records it as an
invariant ("do not regress"). Remaining: a bundle made before the fix
restores a stale `cache/run-*` folder on import (no shim), and the size
estimate still counts those folders.

## Rulings recorded in the ledger

Behaviour the rulings changed, in the order they were made:

- R1: the readiness row "Bundle Import" is added server-side by Task 3; its
  Fix link on the Preparation page (`/deployment`) by Task 8, when the route
  exists.
- R2: the container prerequisites of an export have one definition
  (`deployment_texts.container_prerequisite`); Dash's
  `_container_export_preflight` keeps its alert and calls it.
- The wizard's parity rows read `not ported: removed (owner, 2026-12-09)`
  (the checklist vocabulary has no "removed").
- Task 4 adds `nanometa-prepare export --replace` and makes `deploy` check
  for an existing bundle before preparing.
- A command-line child in its own session survives a closed terminal
  (SIGHUP to the CLI): a known limit, since a fix needs a CLI signal
  handler.
- The import marker lives in the import's home; a failed configuration
  rebase or a missing `main.nf` clears it (the copy completed and was
  checked; the result states the failure); a forced import that ran to its
  end clears it; a non-forced post-copy mismatch keeps it.
- `adopt_imported_bundle(lock_held=False)`: the lock is not re-entrant,
  and the `/v2` job, which holds it, passes `True`.
- Dash's import refusal during an analysis is checked at the main-process
  gate only (the `refuse=` hook of `register_request_gate`); the worker
  cannot see the backend.
- The command line's `import` writes the import records too.
- The import records are not written when the configuration was refused or
  the session kept its own mappings file (a false "Imported from a bundle"
  on the Preparation page otherwise).
- The estimate memo's key covers every folder the estimate reads (cache,
  watchlists, containers, the Nextflow plugins home), and
  `analysis_active(status)` is one definition shared by the import
  refusal, the export-during-run sentence and the delete refusal.
- `JobManager.refuse_cancel`/`cancel_refusal`: an import past its first
  write answers Cancel with 409 `not_cancellable` and its own sentence.
- One deployment job at a time; a verify ignores another process's lock,
  since it writes nothing.
- A Start while a bundle import holds the lock is refused
  (`plan_start`, `import_running`, Dash and `/v2`): a run started during
  the copy would read genomes and a configuration being replaced. Spec
  decision 14 had covered only the import during a run.
- A remote page's folder fields state the deployment loopback sentence
  ("Bundle folders and sizes can be read only on the machine running
  Nanometa Live."), not the configuration's.
- Verify sits in the Import section and shares its two fields (bundle,
  Kraken2 folder), as in Dash, instead of a third section.
- Dash's side of the mutual-refusal browser test uses "Export Incomplete
  Bundle" (the plain path runs its readiness check in a spawned worker the
  rig cannot patch), so Dash's plain export under the lock is not driven in
  a browser.

## Parity checklist

`docs/parity/deployment.md` is `complete`: 39 rows (35 from Task 1, four
added in Task 11: DEP-36 to DEP-39, Dash behaviour plan 4f itself added).
Ported: DEP-01, 02, 03, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17,
20, 23, 24, 27, 36, 37, 38 (23). Ported with correction: DEP-04, 18, 19, 21,
22, 25, 26, 28, 29, 30, 35, 39 (12). Not ported, removed by the owner:
DEP-31 to DEP-34 (the Deploy Offline wizard). DEP-35 was corrected in this
task: Dash has had an introductory sentence since Task 5 (it names the
Watchlist & Preparation tab; React's names the Preparation page).
`tests/test_parity_checklists.py` passes (26 tests).

## Measurements

Machine: Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 arm64; headless Chromium
under Playwright for the browser tests. Other projects' jobs were running;
the 1-minute load average is given with each figure. Taken on 2026-12-10 at
`83713933` (this documentation changes no code) with a scratch script that
was not committed, unless the figure is named as from a committed test or a
task report.

**`GET /deployment`** at 129 genomes (2 MB FASTA each, three 4 kB BLAST
files each, about 260 MB), through the in-process ASGI client, median of 20
after a warm-up, three runs, load 2.7 to 3.2: 1.26 to 1.29 ms (minimum 1.14
to 1.17, maximum 1.60 to 1.72 ms), 1,596 bytes. The view does not depend on
the genome count; the estimate does.

**Size estimate at 129 genomes** (text "about 259.5 MB" with an empty
plugin folder):

| Measure | Median | Note |
|---|---|---|
| cold, through the view, empty plugin folder (5 runs, 3 series) | 2.88 to 3.07 ms | maximum 3.34 to 4.34 ms |
| cold, through the view, this machine's `~/.nextflow/plugins` (254 MB) | 18.3 ms | 17.7 to 20.5 ms; text "about 510.3 MB" |
| warm, through the view | about 0.045 ms | memo hit |
| cold, through the route | 4.0 to 4.2 ms | |
| warm, through the route | 1.22 to 1.27 ms | |
| first request of a process (module import included), from `tests/test_api_deployment.py::test_the_routes_answer_within_200_ms` | 27.4 to 28.7 ms | |

Task 6 reported 2.8 to 3.3 ms cold (empty plugin folder) and 19.9 to 20.7 ms
(real plugins) on this branch, before Task 7 widened the estimate's key.

**Read routes** (`::test_the_routes_answer_within_200_ms`, three runs, load
2.7 to 2.8): the view 1.3 ms, defaults 1.1 to 1.2 ms, the warm estimate
1.3 ms (medians). Budget 200 ms.

**Write routes** (`tests/test_api_deployment_writes.py::test_write_routes_answer_within_200_ms`,
the engine replaced by a fake, median of five, three runs, load 2.7 to 2.8):
`POST /deployment/export` 1.8 to 1.9 ms, `verify` 1.3 to 1.6 ms, `import`
1.4 to 1.6 ms. Budget 200 ms. Since the final review (I2) the export route
no longer reads the estimate or probes the Docker daemon: both are the job's
first phase, and with a probe made to take 1.5 s the route still answers
within 200 ms
(`::test_the_export_route_answers_at_once_while_docker_is_slow`).

**Engine round trip at 129 genomes** (real `BundleManager`, conda engine, no
pre-warm; the tool probes `_materialise_all_module_envs`,
`_collect_tool_versions` and `_detect_container_runtime` stubbed; source
272,117,760 bytes; bundle about 20.6 MB because the generated FASTA
compresses well; three runs, load 2.7 to 3.2):

| Step | Times |
|---|---|
| export | 3.23, 3.45, 3.50 s |
| verify | 1.80, 2.14, 1.90 s |
| import | 3.39, 3.37, 3.60 s |

The import succeeded, with warnings that the Nextflow version could not be
determined and that the database path was an empty folder (both expected in
the rig).

**Browser** (`tests/e2e/test_v2_deployment.py`, a small installation and a
bundle of about 22 kB; fake Nextflow and Kraken2): this note's run is under
"Gates"; Task 10 reported, at load 9 to 19: export 0.72 s, import 0.26 s,
Cancel to the job's end 0.49 to 0.52 s while a fake child process was held,
a `/v2` export refused while Dash exports 0.052 to 0.061 s, an import
refused during a run 0.003 to 0.005 s. Verify is not timed by the browser
test.

## Gates (2026-12-10, head `83713933` plus this documentation)

| Gate | Result |
|---|---|
| `TMPDIR=/Volumes/nanotmp/tmp <nf-core>/bin/python -m pytest -q -p no:cacheprovider -n 4` | 9160 passed, 1 failed, 286 skipped, 5 xfailed (139.7 s, load 2.7 at the start, 5.1 at the end). The failure is `tests/test_readiness_db_location.py::TestKrakenDbLocationCheck::test_local_database_passes`, which reads a database under `/Volumes` as removable; the file run alone with the default `TMPDIR` passed (14 passed). CLAUDE.md recorded 9066 passed, 290 skipped and 5 xfailed before this plan |
| `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2` | 107 files, 950 tests passed (105.0 s, load 3.9 to 5.1) |
| `npm --prefix frontend run lint` | clean (oxlint) |
| `npm --prefix frontend run typecheck` | clean |
| `npm --prefix frontend run build` | built (the usual chunk-size notice for plotly and the catalogue) |
| `npm --prefix frontend run size` | initial JavaScript 198.5 kB gzip (budget 250), CSS 41.0 kB (60), QC 13.8 kB (20), Validation 15.8 kB (20), Configuration 7.7 kB (25), Watchlist 13.2 kB (20), Preparation 8.4 kB (20), Deployment 8.3 kB (20), Taxonomy 406.3 kB (425) |
| `npm --prefix frontend run check:api` | `schema.d.ts` matches `docs/api/openapi-v1.json` |
| `python scripts/check_code_size.py` | no new violation, 152 baselined |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_deployment.py`, `test_v2_preparation.py`, `test_v2_configuration.py`, `-n 0 -s` | 30 passed, 1 failed (355.2 s, load 7.8 at the start, 4.1 at the end). Every deployment and preparation test passed. The failure is the known flake `test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab` ("the control did not show 'Applied on v2 1' within 26.0 s (shows 'Applied on v2 0')"). Run alone four more times at load 3.0 to 4.1 it failed twice and passed twice (21 to 22 s), so in this session 3 of 5 runs failed. A separate measurement the same day (10 interleaved serial runs each, load 2.3 to 6.4) found 6 of 10 failed at the base `bd897c5f` and 3 of 10 at `227c0524`, every failure the same wait, so it is not a plan 4f regression (see open question 7) |
| `tests/test_parity_checklists.py`, `tests/test_decision_records.py` and the other tests that read the documentation or the API contract (`test_api_openapi_snapshot`, `test_frontend_contract`, `test_frontend_words_match_dash`, `test_compatibility_matrix`, `test_api_run_control`, `test_config_service`, and five more) | 487 passed, 61 skipped |

Browser figures printed by this run (load 7.6 to 7.9): export of the small
installation 1.32 s from the click to the job's end (50 ms polling; bundle
22,156 bytes), import 0.27 s, Cancel during a held child process to the
job's end 0.50 s and to the processes' end 0.50 s, an import refused during
a run 0.004 s, a `/v2` export refused while Dash exports 0.053 s. The
preparation tests printed: a `/v2` Run All reaching the open Dash tab in
3.40 s (3.04 s from the job seen ended, load 6.5), Cancel during the genome
stage 0.25 s, `/v2` refused while Dash runs 0.055 and 0.023 s, the
129-entry page 760 elements and `GET /preparation` 6,098 bytes in 26 ms.

## Open questions for the project owner

1. Dash's Cancel of an export or import still ends its worker process, which
   can leave a child process running (D4 in Dash). Should Dash's export and
   import go through the same cooperative cancel before Phase 6, or wait for
   Dash's removal?
2. A command-line child process survives a closed terminal. Is a SIGHUP
   handler in `nanometa-prepare` wanted?
3. Should the size estimate stop counting `cache/run-*` folders, and should
   an import of an older bundle remove a restored `cache/run-*` folder?
4. Leftover `.partial` files of a killed export are not swept, because the
   destination folder is the operator's. Should the page state one it sees?
5. (Settled by the final review, I2.) The export's free space and
   prerequisites, with the cold estimate and the Docker probe, moved from
   the route into the job's first phase; a shortfall ends the job `done`
   with a path-free outcome and its sentence in the detail's `refusal`.
6. Verify shares the Import section (ruling of Task 9). Is that the layout
   wanted, or three sections as the spec's decision 11 read?
7. `tests/e2e/test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`
   was measured on 2026-12-10 in 10 interleaved serial runs each at load 2.3
   to 6.4: it failed 6 of 10 at `bd897c5f` (before plan 4f) and 3 of 10 at
   `227c0524`. Every failure was the same wait: the Dash control stayed one
   Apply behind for 26 s. It predates plan 4f, and plan 4d's "about 2 of 10"
   understated it. Should its cause be investigated before Phase 5?

## What was not measured

- A real `docker pull`, `docker save`, `apptainer pull` or a conda
  pre-warm with Nextflow; a real Kraken2 database; the air-gapped rig; a
  field laptop; Linux; Firefox or Safari.
- A bundle of realistic size (tens of GB with containers) through the
  browser, or a transfer between two machines.
- Dash's plain export (as opposed to "Export Incomplete Bundle") under the
  lock in a browser, and Dash's background callbacks after a `/v2` export in
  a full-Dash server (covered by the unit test and Task 10's bisection runs).
- An import interrupted by a real power loss (the marker paths are
  unit-tested with patched writers and a killed process).

## Final review fixes (2026-12-10)

- I1: a server that stops cancels every running cancellable job
  (`JobManager.shutdown`) and waits at most `SHUTDOWN_CANCEL_WAIT_S` (15 s)
  for it, so a running export ends its child process and removes its
  partial archive and staging folder instead of dying with the process
  (a probe had shown the child surviving the server).
- I2: see question 5.
- M1: `EXPORT_FILE_APPEARED` reads "Export not written: a file of that name
  appeared in the export folder while it ran; nothing was replaced."
- M4: the dry run catches `EOFError` (a gzip cut off in transfer) as the
  import does, with the same re-transfer sentence (`EXTRACT_FAILED`).
- M7: the callback-cache folder name has one definition,
  `paths.CALLBACK_CACHE_RE` and `callback_cache_name`.
- M2, M3, M5, M6: the operator guide's remedy without the bundle, the
  known limit of Dash's adoption window, a test that the readiness check
  holds no lock, and the LAN-peer browser test's snapshot without the live
  callback cache.

Known limits are in CLAUDE.md, "Known limits of Phase 4f".
