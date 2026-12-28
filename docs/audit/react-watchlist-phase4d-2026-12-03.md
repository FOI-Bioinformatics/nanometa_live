# Watchlist from /v2 (Phase 4d): one owner of changes, a state file, the Watchlist page, checklist and measurements, 2026-12-04

Verification of the work planned in
`docs/superpowers/plans/2026-12-03-react-migration-phase4d-watchlist.md`
(Task 13), on the local branch `feat/react-migration-phase4d`, created from
`feat/react-migration-phase1` at `0e37b5a8`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each with its
own review; the ledger and the task reports are kept in the plan workspace
(`.superpowers/sdd/2026-12-03-react-migration-phase4d-watchlist/`, outside
the tracked files). "Ledger" is `progress.md` there; "Task N report" is
`task-N-report.md`. Design: `docs/superpowers/specs/2026-12-03-react-migration-phase4d-watchlist-design.md`.
This note states what was built, measured and not measured; it does not
declare a review passed, and the project owner has not reviewed it.

## Outcome

An operator can set up and change what is screened for from `/v2/watchlist`
without opening Dash, and what they set up is there after the program
restarts. Every change, from Dash's Watchlist tab, the Organisms stars, the
bundle import, the `nanometa-report` command or the new API routes, goes
through one watchlist service and is written to the project's state file
before it is reported as made. Both interfaces show a change made in the
other within one event, and the verdict, readiness and Start read the same
live watchlist.

Before this plan the `WatchlistManager` singleton held the live watchlist and
only each entry's on/off survived a restart (`watchlist_toggle_state.yaml`):
the lists switched on, custom species, edits and verification results were
lost; the edit dialog did not record an edit at all; readiness "Watchlist
Files" read a configuration block that never followed a change; and an open
Dash Watchlist tab did not follow a change made in another tab.

Built:

- `core/watchlist/state_file.py` (Task 2): the state file, schema 1, stable
  entry ids, `read_state` and `change_state` (exclusive `fcntl.flock`,
  re-read, one change, temporary file, fsync, `os.replace`, `.previous`),
  recovery of an unreadable file (moved aside, previous copy used), and
  `StateReadError` for a file that cannot be opened (never moved aside).
- `core/watchlist/service.py` (Task 3): `WatchlistService`, the only code
  that changes the watchlist; its version `"<boot id>-<n>"`, the startup
  note, `refresh_if_changed` for another instance's change,
  `WatchlistManager.apply_state`; the manager's own toggle-file persistence
  removed. The hub's `config.changed` carries `watchlist_version`.
- The configuration holds no watchlist (Task 4): the configuration service
  drops the key, presets and `last-session.yaml` carry none, `app-config`
  carries none; `ensure_manager_loaded` replaces every `load_config` of a
  configuration's block (workers, readiness, Start's parameters, the
  export, the report command, read-only). Readiness "Watchlist Files" asks
  the live watchlist (closes 4b ruling 17).
- Dash's 13 changing watchlist callbacks and the two Organisms stars call
  the service (Task 5); Remove a custom species was added (D6); the startup
  note replaces the toggle-file toast; the three inert controls were
  removed (D11).
- Imports, list deletes, verification and the bundle go through the service
  (Task 6); a bundle carries `watchlist_state.yaml` in place of the toggle
  file, and an imported configuration names its home as its project
  (ruling H).
- `viewmodels/watchlist.py`, `api/watchlist.py`, `api/models/watchlist.py`:
  the page view and the read routes (Task 7), the write routes (Task 8);
  `api/watchlist_jobs.py`: import, verification and lookup as jobs (Task 9).
- React: `frontend/src/watchlist/` (Tasks 10 and 11): the page with stats,
  quick start, the entry table, the edit, Remove and Disable All dialogs,
  Watchlist Files with import, delete and download, Verify Taxonomy IDs with
  its details dialog, and Add Custom Species with the lookup;
  `WatchlistTasksProvider` in the shell keeps the jobs across a navigation
  and adopts running ones after a reload.
- Browser tests at the exit (Task 12): `tests/e2e/test_v2_watchlist.py`
  (12 tests), which found two defects fixed in Task 12b: an open Dash
  Watchlist tab did not follow a change made elsewhere, and a switched-off
  list's scrolling region had no focusable element (axe
  `scrollable-region-focusable`, serious).
- `docs/parity/watchlist.md`, complete (40 rows; below).

## Corrections (both interfaces unless marked)

- The watchlist survives a restart (goal 1): lists, each entry's switch,
  custom species, edits and verification results.
- An edit is saved (it was lost), an edited built-in entry is recorded as an
  override that the YAML download carries, and an edit is refused with the
  entry's current values when the entry changed since its dialog opened
  (decision 4).
- No operation is a flip: toggles carry the state they ask for, so two tabs
  or two clicks cannot undo each other (decision 3).
- A change that cannot be written is not made and says why (decision 5).
- The search matches category, as its placeholder says (D12).
- A custom species can be removed (D6); Remove is offered only where no
  switched-on list holds the entry.
- An unreadable state file is moved aside, the previous copy is used, and
  both interfaces say so until the operator dismisses it (ruling G).
- An open Dash Watchlist tab follows a change made elsewhere and renders a
  change made in the tab once (Task 12b and its fix round).
- Readiness "Watchlist Files" names the switched-on lists that are missing
  (ruling E); every watchlist change resubmits readiness (ruling F).
- Both interfaces name the YAML download `watchlist-<YYYY-MM-DD_HH-MM-SS>.yaml`.
- React only: Disable All asks first, with the number of switched-on
  organisms that will stop being screened (ruling K); a custom list is
  deleted after a confirmation; the lookup record is attached to Add only
  after Use This with the name unchanged; verification links are shown only
  for https URLs (ruling M, decided in Python).
- A list's file is named by its file name, never its path, on the routes a
  page from another computer can read, and a file's problem names no path
  (Task 7 fix round); the import's replace offer names no folder (ruling L).

## Rulings recorded in the ledger

- A: the watchlist service is installed with the raw boot configuration,
  before the configuration service strips its own copy (first boot seeds
  from the block).
- B: Enable All and Disable All act on every entry, as Dash's do;
  `PUT /watchlist/entries/enabled` accepts `{all: true, enabled}`;
  `set_all_enabled` makes one write.
- C: `reset_watchlist_service` is not in the run-boundary reset; the service
  is the process's owner, as the export registry is.
- D: a state file that cannot be opened at boot: the configuration's block
  in memory, every change answers `not_saved` until a read succeeds, never
  written over.
- E: the readiness row names the live watchlist's switched-on lists.
- F: every watchlist change resubmits the configuration service's effective
  configuration to readiness.
- G: the startup note stays until the operator dismisses it; a read never
  consumes it.
- H: an imported configuration names the import home as its project; the
  import restores the state file and the operator lists there.
- I: a verification whose ids changed during the check was re-graded from
  minor to Important (results silently not applied under a success toast);
  ids are taken before the check and an outcome that applied nothing is a
  warning.
- J: the Watchlist page has no catalogue entry (the catalogue holds the
  write cookie, and an example click would change the live watchlist).
- K: Disable All in React confirms with a count decided in Python; Dash's
  Disable All is unchanged.
- L: the import's `exists` answer carries a path-free sentence from Python.
- M: verification links are sent only for https URLs.
- N: the two defects found by the browser tests were fixed in Task 12b.
- O: the browser tests' bounds were tightened (verdict below 3 s, the Dash
  follow below 10 s and fired by `config-announced`), so they show the
  event path and not a polling tick.

## Parity checklist

`docs/parity/watchlist.md` is `complete`: 40 rows (37 from Task 1, three
added: WL-38 to WL-40). Ported: WL-01, 02, 04, 05, 07, 12, 13, 21, 28, 29,
30, 35 (12). Ported with correction: WL-03, 06, 08, 09, 10, 11, 14, 15, 16,
17, 18, 19, 20, 22, 24, 25, 26, 27, 31, 32, 33, 34, 39, 40 (24). Added in
React: WL-38 (the notes on validation targets and on sharing with another
instance). Not ported: WL-23 (the inert controls, removed from Dash, D11).
Left out (Phase 4): WL-36 and WL-37, the Organisms stars, whose React
control (ORG-37) is not built; Dash's stars go through the service.
`tests/test_parity_checklists.py` passes.

## Measurements

Machine: Apple M3 Pro, 11 CPUs, 18 GB, macOS arm64, headless Chromium under
Playwright. Other projects' jobs were running: the 1-minute load average
was 3.9 to 4.4 during the measurements below. Taken on 2026-12-04 at
`b34b8b3e` with a scratch browser test (not committed) on the e2e rig of
Task 12: a real server (API, `/v2`, hub, watchlist service) on a project
whose `watchlists/bioshield.yaml` holds 128 Bioshield-shaped entries
(`tests/watchlist_lists.py::bioshield_list`) plus *B. anthracis*
(threshold 5), 129 entries switched on, over the eight-barcode results tree
in which *B. anthracis* is detected (`dataset_with_detection`). Two runs of
the same script; the numbers below are the second run, the first agreed
within 0.1 ms for the routes and 2 ms for the round trip.

**Toggle round trip at 129 entries** (eight clicks alternating off and on of
the *B. anthracis* switch on `/v2/watchlist`; times from the click, taken
with `performance.now()` in the page, to the event arriving on an
`EventSource` the page opened for the measurement):

| Step | Median | Range |
|---|---|---|
| `config.changed` received | 22.8 ms | 22 to 28 ms |
| `verdict.changed` received | 23.5 ms | 22 to 30 ms |
| verdict strip text changed (ACTION REQUIRED to ALL CLEAR and back; polled every 10 ms, so an upper bound) | 45.5 ms | 43 to 48 ms |

The change wakes the hub (`StateHub.wake` through the service's
`on_change`), so the event does not wait for the hub's 10 s idle tick. Task
12 measured the same path on a one-entry watchlist in the browser tests: the
verdict on the watchlist page and on a Dashboard tab 0.07 s after the click,
`/v2` to Dash's quick start 1.52 s, `/v2` to an open Dash tab 1.49 s (600 ms
of which is the follow's settle time), Dash to `/v2` 1.17 s, at a load of
3.0 to 3.8.

**`GET /watchlist` at 129 entries** (warm, median of 21 after one warm-up,
through the server's HTTP socket):

| Route | Median | Range | Size |
|---|---|---|---|
| `GET /watchlist` (page 1) | 1.80 ms | 1.71 to 2.03 ms | 30,889 bytes |
| `GET /watchlist?page=3` | 1.78 ms | 1.68 to 1.86 ms | 30,605 bytes |
| `GET /watchlist?q=organismus` | 1.80 ms | 1.72 to 1.90 ms | 31,195 bytes |
| `GET /watchlist/lists/bioshield/entries` (one list opened) | 3.12 ms | 3.05 to 3.24 ms | 132,553 bytes |
| `GET /watchlist/download.yaml` | 38.0 ms | 37.5 to 71.7 ms | 106,208 bytes |

The page is within the 64 kB budget
(`tests/test_api_watchlist.py::test_the_payload_at_129_entries_is_within_64_kb`,
Task 7 measured 31,417 bytes for 133 entries and route medians of 2.6 ms
at load 6.4). The opened list has no budget (an owner question below). Task
12's browser test counted 1,581 elements with the table and one 129-entry
list open (budget 3,000) and 31,432 bytes for `GET /watchlist`. Before the
loader change of Task 7 the page took 116 to 120 ms and one list 180 ms at
133 entries, because every read re-parsed every watchlist YAML.

**A change's state-file write** (in the server's process, median of 21):

| Operation | State file | Median | Range |
|---|---|---|---|
| `state_file.change_state` alone (lock, read, write, fsync, replace, `.previous`) | 167 bytes (one list on) | 0.88 ms | 0.80 to 7.33 ms |
| `service.set_entries_enabled` of one entry (the above, plus `apply_state` of 129 entries, on_change) | 167 bytes | 10.8 ms | 4.8 to 81.7 ms |
| `service.set_all_enabled` (Enable All / Disable All, one write) | 167 bytes to 10,260 bytes | 10.6 ms (11 runs) | 8.4 to 13.8 ms |
| `state_file.change_state` alone | 10,260 bytes (129 disabled records) | 15.6 ms | 15.4 to 52.1 ms |
| `service.set_entries_enabled` of one entry | 10,260 bytes | 19.2 ms | |

The file write itself is below a millisecond on this machine's SSD (macOS
`fsync`, not `F_FULLFSYNC`); the YAML parse and dump of a file with many
records dominates at 10 kB. Task 8 measured the write routes at load 3.6 on
133 entries: list toggle 3.1 ms, all entries 10.5 ms, edit 31.5 ms, custom
add plus remove (two requests) 41.5 ms (all within the 200 ms budget).

## Gates (2026-12-04, head `b34b8b3e` plus this documentation)

| Gate | Result |
|---|---|
| `conda run -n nf-core python -m pytest -q -p no:cacheprovider` | 8839 passed, 284 skipped, 5 xfailed (112.4 s, load 2.1 to 9.6; baseline at the base `0e37b5a8`: 8626 / 270 / 5 per plan 4c's final fix wave) |
| `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2` | 99 files, 880 tests passed (96.8 s, load 3.3 to 4.3) |
| `npm --prefix frontend run lint` | clean |
| `npm --prefix frontend run typecheck` | clean |
| `npm --prefix frontend run build` | built (the usual chunk-size notice for plotly and the catalogue) |
| `npm --prefix frontend run size` | initial JavaScript 196.4 kB gzip (budget 250), CSS 40.9 kB (60), QC 13.8 kB (20), Validation 15.7 kB (20), Configuration 7.6 kB (25), Watchlist 13.1 kB (20), Taxonomy 406.3 kB (425) |
| `npm --prefix frontend run check:api` | schema matches `docs/api/openapi-v1.json` |
| `NANOMETA_E2E=1` `tests/e2e/test_v2_watchlist.py`, `test_v2_configuration.py`, `test_v2_export.py`, `test_v2_organisms.py` | 44 passed (235.9 s, load 4.0 to 4.5); the known flake `test_a_v2_apply_reaches_a_dash_tab` did not occur |
| `tests/test_parity_checklists.py` | 26 passed |
| `scripts/check_code_size.py` (CI job "Check code size") | failed with 8 new violations at `b34b8b3e` (below); passes since Task 13b (`d8b9ec33`), 161 baselined (the baseline only dropped `watchlist_tab.add_custom_species`) |

The code-size gate is not in the brief's list but is a CI step
(`.github/workflows/tests.yml`) and was run in plans 4b and 4c. The new
violations (files above 800 lines, functions above 80):

- `nanometa_live/core/watchlist/service.py` (1,230 lines)
- `nanometa_live/core/watchlist/service.py::WatchlistService.boot` (89 lines)
- `nanometa_live/viewmodels/watchlist.py` (961 lines)
- `nanometa_live/viewmodels/organisms.py` (801 lines)
- `nanometa_live/api/watchlist.py::add_watchlist_routes` (82 lines)
- `nanometa_live/api/watchlist.py::add_watchlist_write_routes` (83 lines)
- `nanometa_live/app/tabs/main_tab.py::register_main_callbacks.toggle_watch_species` (91 lines)
- `nanometa_live/cli/report.py::main` (98 lines)

One baselined item no longer exceeds the cap
(`watchlist_tab.py::register_watchlist_callbacks.add_custom_species`).

Task 13b (`d8b9ec33`, 2026-12-04) repaired the gate by splitting, with no
change of behaviour: the service's operations, outcomes, state helpers and
entry-field checks moved to `core/watchlist/service_operations.py`,
`service_outcomes.py`, `service_state.py` and `entry_fields.py` (`service.py`
625 lines, `boot` 40); the view's words, view types and pieces to
`viewmodels/watchlist_texts.py`, `watchlist_views.py` and
`watchlist_entries.py` (`watchlist.py` 505 lines); `organisms.py` is 798
lines; the route registrations, `toggle_watch_species` and the report
command's `main` call helpers (each under 80 lines). `service.py` and
`viewmodels/watchlist.py` remain the modules other code imports from. After
it: the Python suite 8839 passed, 284 skipped, 5 xfailed (110.6 s), the
`NANOMETA_E2E=1` `tests/e2e/test_v2_watchlist.py` 12 passed, the OpenAPI
schema and `tests/fixtures/api/` unchanged.

## Final fix wave (2026-12-04)

The findings of the two whole-branch reviews (server and frontend seats,
ruling Q), each fixed with a failing test first:

1. `set_list_enabled` copied the state read from the file, which is None
   when no readable copy exists (a seed write that failed at boot, a file
   removed while the app runs): one list switch dropped every other list
   and custom species. It now falls back to the held state, as every other
   change does
   (`tests/test_watchlist_service_final_review.py::test_a_list_switch_after_a_failed_seed_write_keeps_the_other_lists`,
   `::test_a_list_switch_after_the_state_file_was_removed_keeps_the_other_lists`,
   `::test_every_change_falls_back_to_the_held_state`).
2. `update_entry` recorded every field it was sent as an override, so an
   unchanged Save masked a later release of the list. It records only the
   fields whose normalised value differs, and none when nothing differs
   (`::test_an_unchanged_save_records_no_override`,
   `::test_an_edit_of_the_notes_records_the_notes_only`,
   `::test_an_unchanged_save_keeps_an_existing_override`).
3. `verification_copy` reads the ids and the copies under the manager's
   lock and takes each id from its copy
   (`::test_a_verification_names_each_copy_by_its_own_id`).
4. Dash's `toggle_pathogen_entry` no longer flips the held state when the
   row carries no wanted state; it changes nothing
   (`tests/test_watchlist_dash_final_review.py::test_a_row_switch_without_its_wanted_state_changes_nothing`).
5. `positive_int` refuses inf, nan and `1e400`: such a threshold or taxid
   is `invalid`, not `not_saved` with a traceback
   (`tests/test_api_watchlist_final_review.py::test_a_threshold_that_is_not_finite_is_invalid`).
6. A custom list switched off whose file could not be deleted answers the
   new code `file_not_removed` under the title "Watchlist file not
   removed" (API 409, Dash warning alert with the title; the version moved
   and both interfaces redraw). The unlink result is local to the call (the
   instance attribute it replaced was shared between threads). OpenAPI
   snapshot, fixtures (`watchlist_refusal.file_not_removed`) and
   `schema.d.ts` regenerated
   (`::test_a_list_whose_file_cannot_be_removed_says_it_is_switched_off`,
   `tests/test_watchlist_service_final_review.py::test_a_list_whose_file_cannot_be_removed_has_its_own_outcome`,
   `tests/test_watchlist_dash_final_review.py::test_a_list_whose_file_cannot_be_removed_is_stated_and_drawn_again`).
7. The initial `app-config` and `saved-config-snapshot` Stores carry the
   boot configuration without its `watchlist` key (`config_follow.tab_copy`)
   (`tests/test_watchlist_dash_final_review.py::test_the_first_app_config_carries_no_watchlist`).
8. `https_link` refuses credentials and an empty host
   (`tests/test_watchlist_service_final_review.py::test_a_link_with_credentials_or_no_host_is_not_sent`).
9. The `/v2` edit dialog closes after a Save once the page was read again
   (`frontend/src/watchlist/WatchlistPage.test.tsx`, "a Save closes the
   dialog only once the page was read again").
10. An opened list's entries held while their refetch failed carry the
    not-current mark (`frontend/src/watchlist/ListFiles.test.tsx`, "an
    opened list whose refetch fails keeps its entries and marks them not
    current").
11. The e2e verification test takes its progress text from
    `api/watchlist_jobs.VERIFYING`.
12. Four blank lines removed from `tests/e2e/test_v2_dashboard.py`.
13. Known limits (stale database and genome columns, Download as YAML as a
    plain link) and the frontend README's note on jobs held in the shell.

Gates after the wave: the full Python suite 8876 passed, 284 skipped, 5
xfailed (`-n 4`, nf-core env); vitest 882 passed in 99 files
(`--maxWorkers=2`); lint, typecheck, build, `npm run size` (Watchlist route
13.1 kB of 20 kB) and `check:api` pass; the frontend fences
(`test_frontend_contract`, `test_frontend_words_match_dash`,
`test_frontend_watchlist_vocabulary`), the OpenAPI snapshot and the
fixture check pass; `scripts/check_code_size.py` reports no new violation;
`NANOMETA_E2E=1` `tests/e2e/test_v2_watchlist.py`,
`test_v2_configuration.py` and `test_v2_organisms.py`: 36 passed.

## Open questions for the project owner

1. Should Dash's Disable All also ask for a confirmation? Ruling K covered
   `/v2` only; a Disable All in Dash still switches off every watched
   organism at one click, whatever the search shows.
2. Should bulk switches be scoped to the search (ruling B chose Dash's
   behaviour: every entry)? An addition would be a separate control.
3. An opened 129-entry list is about 132 kB (the full entry view per row,
   drawn 25 at a time). Is a budget, or a slimmer row, wanted?
4. The upgrade reads no `watchlist_toggle_state.yaml` (no shim, as decided):
   switched-off entries come back on once. The release note must say so;
   is that enough, or should the startup note state it on the first start
   after the upgrade?
5. A running GUI session that imports a bundle screens the bundle's own
   custom lists only after a relaunch with `--config <home>/config.yaml`
   (stated in the import's message). Should the import copy those lists
   into the session's project instead (a Deployment change, plan 4e)?
6. The Organisms page's Watch control (ORG-37, WL-36, WL-37) is not on
   `/v2`. Which plan should carry it?
7. Is a write-inert catalogue mode wanted, so the Watchlist page (and the
   Configuration and run-control components) can have catalogue entries
   (ruling J)?
8. The import is not cancellable in either interface. Is a Cancel wanted?
9. The pre-existing browser test
   `tests/e2e/test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`
   fails under parallel load in about 2 of 10 runs (3 of 10 before this
   plan, Task 12b), consistent with a missed `config.changed` falling back
   to the 60 s idle tick. Should it be investigated now?
10. (Settled by Task 13b: the service and the view model were split; the
    code-size gate passes.)

## What was not measured

- A Nextflow run, a live real-time run with the page open, a field laptop,
  Linux, Firefox or Safari.
- Two instances on one project in two processes in a browser (the
  two-process state-file test in `tests/test_watchlist_state_file.py` runs
  2 x 20 changes through `spawn`, without a server).
- A state file on a network or removable volume, or a full disk in a live
  run (the failure paths are unit-tested with patched `os.replace` and
  `os.fsync`).
- A real NCBI or GTDB request: verification and lookup were tested with
  fake clients in the server's process.
- The toggle round trip at 96 barcodes; the measurement above used eight.

Known limits are in CLAUDE.md, "Known limits of Phase 4d".
