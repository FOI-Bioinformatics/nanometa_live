# One configuration on the server and the Configuration page at /v2 (Phase 4b): service, routes, page, checklist and measurements, 2026-12-02 to 2026-12-03

Verification of the work planned in
`docs/superpowers/plans/2026-12-02-react-migration-phase4b-configuration.md`
(Task 10), on the local branch `feat/react-migration-phase4b`, created from
`feat/react-migration-phase1` at `1eb9ff3`. The branch has not been pushed,
so no CI run exists for it. The plan was executed task by task, each task
with its own review; the execution ledger and the task reports and reviews
are kept with the plan workspace
(`.superpowers/sdd/2026-12-02-react-migration-phase4b-configuration/`,
outside the repository's tracked files). "Ledger" below refers to
`progress.md` there; "Task N report" to `task-N-report.md`. The work ran
from 2026-12-02 20:20 (`091ab86`) to 2026-12-03. On 2026-12-02 at about
20:55, during Task 2, the `nf-core` conda environment used as the test
interpreter was found removed; it was rebuilt the same evening (Python
3.12.16, pandas 3.1.2, Dash 4.1.0, plotly 6.7.0, Playwright 1.58.0), and
three per-read E-value fixtures were regenerated for pandas 3.1 (`ef2b309`).
The file name keeps the plan's date.

This note states what was built and measured and what was not; it does not
declare any gate passed. Nothing here has been reviewed by the project
owner, and the whole-branch review of this plan follows this note.

## Outcome

The process holds one configuration. `api/config_service.ConfigService`
replaces the API's last-writer-wins session (`api/session.py`, removed with
no alias): one dict, a version `"<boot id>-<n>"` that does not repeat in
practice across a restart (32 random bits per process), the name of its
source, and operations that validate, persist where
Dash persisted, and notify once outside the lock. Dash's Configuration tab,
the hub, the readiness service, every API route and both Starts read it;
every Dash writer of `app-config` calls it, and each Dash tab's copy follows
it through the `config-version` and `config-announced` Stores and
`follow_config_service`. A write based on an older version is refused with
the current values. Every field is defined once
(`viewmodels/configuration_fields.py`), read by one parser
(`viewmodels/configuration_apply.parse_config_values`) and stated by one
view (`viewmodels/configuration.py`), which Dash's form and the React page
both render. Ten routes under `/api/v1/config` read and change the
configuration (reads loopback only, writes behind 4a's write guard), and
`/v2/configuration` is the Configuration page, with a folder dialog,
Apply, Reset, Load, Save for Later and Delete, and the offline switch in the
shell header. Fourteen corrections of the current behaviour (C1 to C14)
reached both interfaces unless marked. With plan 4a, a run can be
configured, started, stopped and continued from `/v2` alone
(`tests/e2e/test_v2_configuration.py::test_configure_and_start_from_v2_alone`).
The parity checklist `docs/parity/configuration.md` holds 105 rows, none
open, and its state is `complete`.

## What was built

| Commit | What |
|---|---|
| `091ab86`, `ff0e10c` | The checklist (Task 1) |
| `4b458d7`, `7a3eb87`, `ef2b309`, `5fc479e` | Dash's form recorded as an oracle; the field registry, the view and the number grammars; the per-read E-value fixtures for pandas 3.1; a repository-URL source kept and stated (Task 2) |
| `55c3e1e`, `e439bc6`, `af9dccc`, `0d22505` | Dash's Apply recorded as an oracle; one parser for Apply (C2, C4, C8); a held value kept; a held unlisted choice shown as itself (Task 3) |
| `a69034f`, `e877ad1` | The configuration service; a mid-run Apply keeps every run folder; a write needs its version (Task 4) |
| `03806c9`, `500aa01` | The configuration routes, the read guard; file names that are not valid UTF-8, the source name (Task 5) |
| `c0cb0d8`, `e3b2305`, `a9984c0` | Dash writes and follows the service; the tab's copy keeps version, content and run state together; the Kraken2 download and the bundle import change the service's configuration (Task 6) |
| `7882ee7`, `4495cb1` | The Configuration page and Apply; the form shows what Apply keeps, path checks asked again (Task 7) |
| `9dcc456`, `78d67a9` | Reset, presets and the offline switch; the offline notice in the page flow (Task 8) |
| `e4b682f`, `bce07ab` | Browser tests at the exit criterion; Dash keeps edits across its own Apply and a stale refusal (Task 9) |
| `2338156`, `889b915` | The bundle import's sentence about `--config`; the checklist complete (this task) |

New modules: `nanometa_live/api/config_service.py`, `api/configuration.py`,
`api/models/configuration.py`, `viewmodels/configuration_fields.py`,
`viewmodels/configuration.py`, `viewmodels/configuration_apply.py`,
`viewmodels/configuration_groups.py`, `viewmodels/configuration_folders.py`,
`app/utils/config_follow.py`, `frontend/src/configuration/`
(`ConfigurationPage.tsx`, `FieldGroup.tsx`, `Field.tsx`, `FolderDialog.tsx`,
`PresetDialogs.tsx`, `ResetDialog.tsx`, `form.ts`, `draft.ts`, `numbers.ts`,
`outcome.ts`, `notices.tsx`, `words.ts`, `configuration.css`),
`frontend/src/run/OfflineSwitch.tsx`, `OfflineProvider.tsx`, `offline.ts`,
`tests/e2e/configuration_rig.py`, and the tests named below. Removed:
`api/session.py`, `app/utils/config_manager.py`, the Dash callbacks
`reseed_config_after_refresh`, `hydrate_app_config_from_live_run`,
`update_config_source_on_load`, `_on_save` and `_on_reset`, the Store
`config-reseeded`, and the helpers `pin_running_run_paths`,
`build_config_from_form` (moved to `tests/dash_test_utils.py`, where only
tests use it), `_validate_numeric_ranges` and `_validate_read_filter_ranges`.
The API reference (sections "Configuration", "Run status", "Event stream"),
the developer guide ("Adding a configuration field"), the operator guide
("After import"), `frontend/README.md`, `CHANGELOG.md` and `CLAUDE.md`
describe them.

## Budgets

Conditions:

- Machine: MacBook, Apple M3 Pro, 11 CPUs, 18 GB, macOS 26.2 (arm64).
- `nf-core` environment as rebuilt on 2026-12-02 (Python 3.12.16);
  Playwright with headless Chromium. The browser suite runs serially.
- Load averages are the 1-minute figure printed by each test or script, or
  `uptime`. Tasks 2 to 8 measured at loads of 2.6 to 29; Task 9 and this
  task on a quieter machine (2.3 to 4.8 in Task 9, 2.1 to 8.0 in this
  task), so the browser latencies below are not measurements under load.
  Figures are given with their source; none is a guarantee.

| Budget | Bound | Measured | How measured | Date, load average (1 min) | Repetitions | Source |
|---|---|---|---|---|---|---|
| `GET /config`, `PUT /config` | within 200 ms | GET 5.2 ms (96 barcode folders), PUT 7.3 ms; reset 5.0, presets (100) 1.7, save 7.1, load 8.4, offline 5.1, path check 1.3, folders (96) 1.5 ms; GET with a flat input folder of 3,000 files 35.3 ms | `tests/test_api_configuration.py::test_the_routes_answer_within_200_ms` (median of 5 per route) | 2026-12-02, 3.7; the test passed at a load of 29.2 in Task 5's fix round | every suite run | Task 5 report |
| A Dash Apply to an open `/v2` page showing the value (e2e) | within 3 s | min / median / max 0.127 / 0.138 / 0.147 s, 0.128 / 0.134 / 0.152, 0.125 / 0.141 / 0.161 (Task 9), 0.137 / 0.347 / 0.368 (Task 9 fix round); 0.106 / 0.214 / 0.402 s and 0.097 / 0.323 / 0.391 s (this task) | `tests/e2e/test_v2_configuration.py::test_a_dash_apply_reaches_an_open_v2_page_within_3_s` (`Date.now` at the click's capture to the field's value, in the browser) | 2026-12-02 and 03; 2.4 to 4.8 (Task 9), 3.9 to 4.1 (fix round); this task 4.56 to 4.78 and 3.68 to 3.74 | five Applies per run | Task 9 report, this task |
| A `/v2` Apply to a Dash tab's form showing the value (e2e) | one Dash poll interval plus 1 s (11 s) | 1.237 / 2.276 / 2.498 s, 1.428 / 2.335 / 2.406, 1.495 / 2.312 / 2.453 (Task 9), 1.437 / 2.403 / 2.517 (fix round); 1.447 / 2.324 / 2.706 s and 1.464 / 2.300 / 2.642 s (this task) | `::test_a_v2_apply_reaches_a_dash_tab` (from just before the click to the Dash form's field, polled every 25 ms; includes the PUT and the follow's form reload of about 1 s) | as above; this task 4.22 to 4.62 and 3.35 to 3.46 | five Applies per run | Task 9 report, this task |
| DOM on `/v2/configuration`, advanced groups closed | at most 1,500 elements | 434 / 435 (Task 7, light / dark); 473 / 474 (Task 8, the switch and three buttons added); 459 at rest, 496 during a run with a notice, 791 with every group open (Task 9, configuration server); 459 / 498 / 793 (fix round); 459 / 498 / 791 and 459 / 498 / 793; the page test 473 (light) and 474 (dark) (this task) | `tests/e2e/test_v2_configuration.py::test_configuration_dom_budget` (also asserts that a closed group renders no field) | 2026-12-02 and 03 | one per run | Task 7, 8, 9 reports, this task |
| Configuration route chunk | at most 25 kB gzip | 6.4 kB (Task 7), 8.2 kB (Task 8); 8.2 kB (this task) | `npm --prefix frontend run size` | as dated | one build each | Task 7, 8 reports, this task |
| The shell's first load | unchanged unless growth requires it | initial JavaScript 188.5 kB gzip at the end of plan 4a, 189.0 (Task 7, client functions and query hooks), 189.9 (Task 8, the offline switch; 189.9 again in this task); CSS 40.5 to 40.8 kB (40.7 in this task); budgets 250 and 60 kB unchanged | `npm --prefix frontend run size` | as dated | one build each | Task 7, 8 reports, this task |
| Per-poll gate (CI arguments) and the quiet hub tick | unchanged | gate OK (Task 4 at loads 7.8 and 7.1, Task 6 at about 20, this task below); a configuration route adds nothing to a tick | `python -m scripts.perf.scaling_bench ... --check`; `tests/test_api_configuration.py::test_routes_add_nothing_to_the_tick` | as dated | one per run | Task 4, 6 reports, this task |

Measurements outside a budget, recorded for the record:

- `gather_configuration` alone (scratch script, load 3.7, Task 5): 3.5 ms
  with 96 barcode folders, 34.6 ms with a flat folder of 3,000 files,
  126.1 ms with 10,000 files. The input-folder scan is memoised on the
  folder's and its subfolders' mtimes (Task 5 fix round), so a rebuild with
  an unchanged folder pays one `scandir`.
- Listing 100 presets: 273.8 ms when each file was parsed for its
  timestamp, as Dash's list did; 1.7 ms by name and modification time
  (Task 5).
- The Dash follow's digest of a copy (md5 of the copy without its watchlist
  block): 14.7 us per call with a 129-entry block (1,000 calls, load about
  17; Task 6 fix round).

## Open questions for the project owner

The plan's open questions were answered on 2026-12-02 and adopted as
rulings (ledger, "Open questions for the project owner"): a folder browser
is wanted (ruling 6); the real-time timeout is an inactivity timer in
nanometanf (checked in its source; the form's help stands and CLAUDE.md is
corrected in this task); the offline switch goes in the React header
(ruling 8). The four recommendations adopted pending confirmation were
answered by the project owner on 2026-12-03:

1. Open Results stays one shared choice for every interface and is refused
   during a run (ruling 7, C13). **Confirmed.**
2. Dash's controls refuse a page from another machine (ruling 9, C14), and
   the machine's own names are accepted under a wildcard bind (carried from
   4a). **Confirmed and extended**: every Dash action that changes something
   refuses such a page, so the refusal now also covers the Kraken2
   download (its gate `request_kraken_download` and its finalize, which
   calls `use_database`), the bundle import (`request_bundle_import` and the
   finalize that calls `adopt_import`), on-demand validation
   (`request_on_demand_validation`), Export Results (`request_export`) and
   every watchlist edit (the Watchlist tab's toggles, Enable/Disable All,
   the edit dialog's Save, Verify and its finalize, Add custom species, the
   upload and its replace, the import's finalize and Delete, and the two
   stars of the Organisms tab). A background worker serves no request, so
   each of the four jobs now starts from a request Store that a
   main-process gate writes only for a page on this machine
   (`tests/test_dash_refuses_remote_changes.py`, with a fence over the
   source). In a follow-up round the same day the owner stated the rule as
   "a page from another computer can look but not change anything", and
   the refusal now covers every other changing action as well: on the
   Preparation and Deployment tabs the preparation run, the bundle export
   (and its forced export), mapping regeneration, the three genome
   imports, the database scan, the genome downloads (all, one, the test
   download), the BLAST builds, the wizard's changing steps (index and
   mappings, genomes, BLAST, taxonomy cache, export) and Run All, genome
   delete and Remove All, and the profile override; and the QC tab's plot
   export, which writes files. Each changing job starts from a request
   Store written by a gate (`app/utils/remote_gate.register_request_gate`)
   that also disables the button with the request, so a second click does
   not ask for a second job; the job's running clause enables it again.
   Cancelling an upload's replacement is not refused: it removes only a
   file the upload staged, and the removal is now confined to the staging
   folder. An independent review of the branch (round 3) found that a page
   could still post straight to a worker callback; the refusal is now also
   enforced where Dash starts a job (`ReapingDiskcacheManager.call_job_fn`),
   with six read-only jobs allowed (seven in round 3; the readiness worker
   of "Check Everything" was taken off in round 4 because it can create
   folders and run makeblastdb, and every wizard step, checks included, is
   now refused at its gate), and it now also covers the native
   pickers, Storage Locations' Open (only listed folders), the adoption of
   a checked readiness state and the start/stop outcome toast.
3. The four answers of 2026-12-01 carried from plan 4a. **Confirmed**, with
   the Phase 4 order (4c Export, 4d Watchlist, 4e Preparation and
   Deployment, 4f on-demand validation with Acknowledge and Dismiss).
4. CFG-04: a fresh visualization-mode Dash page could show Modified,
   because the form loader showed `genome_cache_dir` as the data folder
   while the configuration held none (Task 6, predates the plan).
   **Answered**: the field shows the configuration's value; an empty value
   stays empty and the placeholder names the default. The form loader, the
   view and Dash's dirty check now read it so, and an Apply with the field
   empty writes no path; the default still applies where the folder is
   used (genome manager, readiness, the pipeline parameters).

No question is open.

## The checklist

`docs/parity/configuration.md` holds 105 rows: 75 ported, 21 ported with
correction and 9 not ported with their reasons (the dismissable tip,
CFG-02; Open Results, CFG-29; the results folder in the header, CFG-31;
Storage Locations, CFG-32; the Storage "Open" buttons, CFG-33; the "Next"
button and stepper, CFG-34; the button-text timers, CFG-35; the Negative
Controls placeholder, CFG-44; the fetched branch list, CFG-62). A section
"Differences from the Dash tab" was added. `tests/test_parity_checklists.py`
resolves every cited test and refuses an `open` row under `state:
complete`.

Rows settled in this task (open at Task 9's end: 23, counted with `grep -c
"| open |"`):

| Row | Status | Evidence |
|---|---|---|
| CFG-03 (the status line) | ported with correction | the source name (React states no badge and no path, ruling 5); `test_the_source_is_named`, the page's opening test, two Dash source tests |
| CFG-08 (required fields, C8) | ported with correction | the Apply oracle; `test_missing_required_fields_return_errors_and_no_config`; `test_a_required_folder_left_empty_is_refused_whatever_the_edit`; the page's refusal test |
| CFG-09, CFG-10, CFG-11 (folder checks) | ported | the Apply oracle cases (`test_parse_states_what_dashs_apply_states`) and the service's edited-folder tests |
| CFG-15 (visualization-only cleared) | ported | `test_unedited_keys_round_trip` |
| CFG-29 (Open Results) | not ported | no React control in plan 4b; Dash's control goes through `view_folder` |
| CFG-30 (C13) | ported with correction | `test_c13_view_folder_is_refused_during_a_run`, `test_open_results_is_refused_during_a_run`, `test_the_corrections_reach_dash` |
| CFG-31, CFG-32, CFG-34 | not ported | the React shell names no results folder, has no Storage Locations and uses its navigation instead of a stepper |
| CFG-42 (the auto-detect line) | ported with correction | the line describes the applied folder and is hidden while the draft edits the folder or the handling (Task 7 M6) |
| CFG-44 (Negative Controls) | not ported: the placeholder | options and help ported; a native multi-select shows no placeholder |
| CFG-62 (the branch list) | not ported: the fetched list | React offers the registry's branches and the configured one |
| CFG-63 (C4), CFG-65 (C3), CFG-76 (C2) | ported with correction | the C-named tests of Tasks 2 and 3 and `test_the_corrections_reach_dash` |
| CFG-97 (the registry) | ported | the four registry fences and `test_unedited_keys_round_trip` |
| CFG-98 (C10), CFG-99 (C12), CFG-100 (C14) | ported with correction | the dual-rendering tests of Task 6 |
| CFG-103, CFG-104 (folder states as sentences) | ported | new `tests/test_viewmodels_configuration.py::test_the_results_and_pipeline_folder_states_are_stated`; the behaviour held, so it was shown failing under a deliberate break (a directory without `main.nf` read as found: `('ok', 'Directory found.') == ('warning', '... no main.nf.')`), then restored |

The rows CFG-04, CFG-44 and CFG-62 were named as open items in this task's
brief. CFG-04 (the Modified badge) was already ported for React in Task 8;
the Dash fresh-page case was a known limit, settled by the owner's answer
of 2026-12-03 (above). CFG-44 and CFG-62 are not
ported, each with its reason, and listed under known limits. The Dash
source column of eight rows named functions this plan removed; it now names
the functions that replaced them.

## Corrections

Each is a checklist row; Dash takes it unless marked.

| | Correction | Row | Pinned by |
|---|---|---|---|
| C1 | The "Minimum reads to offer validation" tooltip and the Organisms fallback read the registry's default (10; the tooltip said 50) | CFG-58 | `tests/test_viewmodels_configuration.py::test_c1_the_minimum_reads_default_is_the_configured_one` |
| C2 | A configured 0 for "Minimum depth to assemble" and "Re-assemble every (files)" reaches the launch (ruled from nanometanf's schema: 0 has the help's meaning) | CFG-76 | `tests/test_viewmodels_configuration_apply.py::test_c2_assembly_zero` |
| C3 | A repository-URL pipeline source in a configuration file is kept, named "Repository URL (from the configuration file)" and stated as not accepted by Start; it is not offered (narrowed by ruling) | CFG-65 | `tests/test_viewmodels_configuration.py::test_c3_a_repository_url_source_round_trips` and three further C3 tests |
| C4 | The offline branch fallback is master and dev (it offered "main") | CFG-63 | `tests/test_viewmodels_configuration_apply.py::test_c4_the_branch_fallback_is_master_and_dev` |
| C5 | Load keeps the session's identity keys and does not change offline mode; it leaves visualization-only mode by Apply's rule when the loaded configuration names an input folder and a database (amended in the final fix wave, S-I1) | CFG-21 | `tests/test_config_service.py::test_loading_a_preset_keeps_this_sessions_identity`, `::test_load_after_open_results_takes_the_session_out_of_viewing` |
| C6 | Save sanitises the name, refuses "last-session", writes where Load looks, and does not change the live configuration | CFG-24 | `::test_c6_save_sanitises_and_never_touches_the_live_configuration` |
| C7 | The Update Interval tooltip names no removed field | CFG-92 | `tests/test_viewmodels_configuration.py::test_c7_the_update_interval_tooltip_names_no_removed_field` |
| C8 | Every field is bounded and parsed on the server, with a sentence naming it by its label | CFG-53, CFG-96, CFG-08 | `tests/test_viewmodels_configuration_apply.py::test_c8_every_field_is_bounded_and_nothing_raises` |
| C9 | Reset keeps the derived results folder (and the viewed one) | CFG-18 | `tests/test_config_service.py::test_c9_reset_keeps_the_viewed_folder_derived` |
| C10 | Dash's Start launches the service's configuration, as the API does | CFG-98 | `tests/test_configuration_dual_rendering.py::test_dash_start_plans_from_the_service` |
| C11 | The Dashboard Port help states when the port is read | CFG-95 | `tests/test_viewmodels_configuration.py::test_c11_the_port_help_says_when_it_applies` |
| C12 | Every readiness submission is the service's configuration | CFG-99 | `tests/test_configuration_dual_rendering.py::test_the_readiness_gate_submits_the_services_configuration` |
| C13 | Open Results during a run is refused | CFG-30 | `tests/test_config_service.py::test_c13_view_folder_is_refused_during_a_run` |
| C14 (Dash only) | Dash's controls refuse a page from another machine | CFG-100 | `tests/test_configuration_dual_rendering.py::test_dash_controls_refuse_a_page_from_another_machine` |

Deliberate changes besides the corrections, each recorded in its row or in
the checklist's differences: every refused field is stated at once (Dash
stated the pipeline source only after every other check passed); an
unknown choice is refused unless the configuration already holds it; a
mid-run Apply keeps all three run folders, an empty override included
(Dash's `pin_running_run_paths` skipped an empty value); presets are listed
by file name and modification time; the results-folder and pipeline-path
states that Dash drew as icons are stated as sentences (CFG-103, CFG-104);
during a run the folder fields state that the run keeps them (CFG-105).

## Defects in the existing code, found by the plan

- **Two configurations, last writer wins** (record 0012's known limit):
  each Dash tab and the API held their own copy, Dash's Start launched the
  tab's, the API's the last one a tab sent, and the readiness input was the
  last tab's. Closed by the service (C10, C12).
- **The pipeline engine shown after a reload was not the one a Start would
  use** (Task 9 finding C, pre-existing): `pipeline-profile-input` kept its
  own value with `persistence=True`, so after a reload the form showed an
  unapplied choice and read unmodified. Removed; the session draft restores
  an unapplied choice and marks it Modified
  (`tests/test_configuration_dual_rendering.py::test_the_profile_select_keeps_no_value_of_its_own`).
- **Dash's mid-run pin skipped an empty override**, so setting an override
  during a run launched without one moved the next run (Task 4 fix round).
- **A repository-URL source was read as a local path** and its Apply refused
  (C3).
- **`initialize_taxid_mappings` wrote an unread flag into `app-config`**,
  outside any service (Task 6; removed).
- **The CLI help of `--config` says it "overrides auto-loaded last session"**
  (`nanometa_live/nanometa_live.py`), while boot never loads the last
  session. Found in this task; not changed (no product code beyond the
  import sentence was in scope).
- The defects that the corrections C1 to C9, C11, C13 and C14 describe
  (above).

## Defects introduced or found during the plan, and fixed

- **A "Repository URL" choice could be applied but not started** (Task 2
  review): C3 was narrowed by ruling; the choice is not offered.
- **A choice the launcher accepts but the registry does not list**
  (`apptainer`, `conda,server`) was refused, so every Dash Apply failed, and
  `parse_config_values` could raise (`OverflowError`, `AttributeError`)
  (Task 3 review). Held values are kept and shown as "(from the
  configuration file)"; nothing raises
  (`tests/test_viewmodels_configuration_apply.py::test_nothing_raises_from_values_or_current`).
- **A mid-run Apply pinned only the results folder** (Task 4 review), which
  reintroduced round 5's silent move of the next run; all run folders are
  pinned (`tests/test_config_service.py::test_a_mid_run_apply_pins_the_launched_folders`).
  A write without its version was accepted; it is stale
  (`::test_a_write_without_the_version_it_was_based_on_is_stale`).
- **A folder, preset or sample name that is not valid UTF-8 gave a 500**,
  and the source was always "Default Configuration" (Task 5 review)
  (`tests/test_api_configuration.py::test_odd_file_names_never_break_an_answer`,
  `::test_the_source_is_named`).
- **An edit made between the bridge's mark and the follow's answer was
  refused for good** (Task 6 review, M2): `config-announced` replaced the
  mark on `config-version`
  (`tests/test_configuration_dual_rendering.py::test_the_bridge_mark_keeps_the_held_version`).
- **The Kraken2 download and the bundle import wrote only the tab's copy**
  (Task 6 re-review): their toasts said "Configuration updated" while Start,
  which now plans from the service, used the old database. Both now change
  the service (`use_database`, `adopt_import`)
  (`::test_a_downloaded_database_changes_the_services_configuration`,
  `::test_an_imported_bundle_changes_the_services_configuration`).
- **The React form showed a mode's held value that Apply would not keep**,
  and path checks and folder listings were cached for the page's life (Task
  7 review) (`tests/test_viewmodels_configuration.py::test_a_mode_held_value_travels_in_by_mode_and_value_text_is_the_stored_one`;
  `frontend/src/configuration/ConfigurationPage.test.tsx` > "a path typed
  again is checked again, and a reopened folder dialog lists again"). The
  auto-detect note described the applied folder beside a typed one; it is
  hidden while either is edited.
- **The offline notice lay over the verdict strip** (Task 8 review),
  absolutely placed above Mantine modals; it is in the page flow
  (`frontend/src/shell/AppShell.test.tsx` > "the offline switch's notice
  sits in the banner's flow after the run details, never over the verdict
  strip"; e2e `test_the_offline_notice_never_covers_the_verdict_strip_at_390_px`).
- **An edit typed in Dash's form while its Apply was answered was lost**
  (Task 9 finding A, a regression of Task 6), and **a Dash Apply refused as
  stale could leave the refused values on the form** (finding B). The form
  is disabled while its Apply is answered and the follow waits; a refused
  draft is discarded for every reader
  (`tests/test_configuration_dual_rendering.py::test_the_form_takes_no_input_while_its_apply_is_answered`,
  `::test_the_follow_waits_while_this_tabs_apply_is_answered`,
  `::test_a_stale_apply_discards_its_draft_for_every_reader`; e2e
  `test_an_edit_typed_while_a_dash_apply_is_answered_is_kept`,
  `test_a_dash_apply_refused_as_stale_shows_the_current_values`).

Process notes (ledger): Task 8's deliberate breaks accumulated because a
backup copy failed; each break added exactly its expected failure, and all
were reverted by hand and verified. In Task 9 the reproduction of finding B
writes the late answer itself, because routes alone did not reproduce the
callback race.

## Rulings on the spec

The plan's rulings 1 to 9 (`global-constraints.md`): `ConfigService` is
the authority, with a version, stale refusals and no compatibility layer;
Dash writes only through it and follows it; the configuration is read only
on this machine; Apply takes text and Python decides; presets are addressed
by name; paths are typed or chosen from a folder dialog with Python's
feedback; Open Results is a configuration change refused during a run; the
offline switch is a service operation in the React header; Dash's controls
refuse a page from another machine.

Rulings made during the execution (ledger, 23 `Ruling:` lines, each with
its cost if wrong):

1. Pre-flight: C13's refusal is decided in `ConfigService.view_folder`
   (Task 4) and tested at the route (Task 5) and in Dash (Task 6).
2. Task 2: C3 is narrowed: "Repository URL" is not a selectable choice; a
   hand-written URL source round-trips unchanged with its own label and
   sentence; the launcher is not changed.
3. Task 2: minors 2 to 4 (a blank URL refused; parity rows for the new
   sentences; `FieldSpec.modes` removed) enter the fix round; the input
   folder scan goes to Task 5.
4. Task 3: C2 settled from nanometanf's schema: the launch passes 0
   through; the help text stands.
5. Task 3: minors M1 (the E-value's 0 refused, exclusive minimum shared),
   M3 (integer negative-control names), M4 and M4b enter the fix round.
6. Task 3 (for Task 4): an API Apply checks a folder only when it edits
   it; required folders must always be named; readiness reports a vanished
   folder.
7. Task 3 re-review: a held unlisted choice is listed as "<value> (from the
   configuration file)", so the screen states the engine the run will use.
8. Task 4/6 boundary: a transitional `adopt_tab_config`, used only by
   `derive_results_dir` and removed in Task 6.
9. Task 4: a mid-run Apply pins all `RUNNING_RUN_PATH_KEYS` from the
   launched configuration (overriding the plan's Review Focus 2 wording for
   folders); a changed run name states the next run's folder.
10. Task 4: minors M1 (Reset keeps the viewed folder), M3, M4 enter the
    fix round.
11. Task 4 re-review: the "Folder changes were not applied" sentence and
    the normalised next-folder comparison go to Task 5.
12. Task 5: the service holds the source name (boot file, Load, Reset).
13. Task 5: minors M1 to M4 (a change made but not shown, the scan memo,
    NUL refused, the presets route wrapped) enter the fix round.
14. Task 5 re-review: N1 (a Load equal to the current configuration moves
    the version when the source changes) and N2 (Save does not change the
    source) are decided in Task 6.
15. Task 6: the removed or added Dash ids and Outputs are accepted (Dash
    ids are internal).
16. Task 6: M2 is re-graded Important by effect and enters a fix round
    with M1, M3, M5 and a post-run test.
17. Task 6: M4 (readiness "Watchlist Files" reads the service's watchlist
    block) is carried to plan 4d and the known limits.
18. Task 6 re-review: the Kraken2 download's and the bundle import's
    writes are re-graded Important (a regression) and go through service
    operations without a version.
19. Task 7: minors M3 to M6 enter the fix round (M6 a truthfulness defect).
20. Task 7: M7 (the Database Settings title and note in `words.ts`) is
    left as is.
21. Task 8: minors M1 to M4 enter the fix round.
22. Task 9: findings A, B and C are fixed in Task 9's fix round (product
    code in Dash), each test forcing the racy order.
23. Task 10: one product sentence, the bundle import's statement that an
    imported configuration is used after a restart only with `--config
    <home>/config.yaml`.

## Deferred findings

From the ledger's `minor (deferred)` lines (11), none fixed in this plan:

- The registry's `browse` flag is not fenced against
  `config_form._path_input`'s hard-coded Browse buttons (Task 2).
- Review Focus 2's "the notice states which settings act now" is asserted
  in the service's tests (`test_a_mid_run_apply_that_edits_a_folder_says_it_was_not_applied`)
  but not in the browser test `test_a_mid_run_apply_from_v2` beyond the two
  folder sentences (Task 9).
- The `together` case of the concurrent-Apply browser test was rewritten in
  the fix round to assert the property itself (Task 9; the deferred line is
  moot).
- `test_a_v2_apply_reaches_a_dash_tab` has no docstring; the response
  listener in `_open_dash_configuration` is never removed; the
  `_WATCH_FIELD` interval is left running; some DOM counts followed fixed
  waits before the fix round (Task 9).
- Task 9 ran no frontend gate (no frontend file changed; the `web/dist`
  digest was unchanged); this task ran them.
- A follow skipped during the tab's own pending Apply waits for the next
  poll (up to 60 s idle); making `config-form-fields.disabled` an Input of
  the follow would re-check at once (Task 9).
- Reset and Load have finding A's race (an edit typed between their answer
  and the follow's reload is lost); the same pending-state fieldset would
  close it (Task 9).
- The fix round's Dash additions, for the record: the Store
  `config-draft-refused`, the fieldset id `config-form-fields`, Inputs on
  `mark_stale_draft` and `update_config_status_display`, States on the
  follow, the dirty check, Apply and the reload, one Output and `running=`
  on Apply (Task 9).
- The finding A browser tests read `input_value()` and `is_visible()` once
  after `DashCalls.idle` (a time heuristic) rather than with retrying
  expects (Task 9).
- A form-change check answering after Apply's success could write the
  applied values back as a draft at the old version (pre-existing since
  Task 6; Task 9). Fixed in the final fix wave (S-m2).
- `config-modified` can stay True under a masked badge until the next edit
  (its only reader is the status display) (Task 9).

## Known limits

- **A hung operation delays the next one.** An operation that hangs in
  disk I/O (a database on a hung mount) holds the service's operation lock:
  the readers, the hub and Stop are not delayed (final fix wave S-I2), but
  the next Apply, Reset, Load or offline switch waits for it.
- **A preset from another machine keeps its `results_dir_override`** (not
  an identity key; pre-existing Dash behaviour): the derived folder is
  shown, and a Start on a path that does not exist fails with the
  launcher's error (ruled in the final review).
- **Writes outside a version.** Watchlist edits write `last-session.yaml`
  themselves (the watchlist block; plan 4d) and the `watchlist` key of the
  tab's copy, outside the copy's digest. The Kraken2 download
  (`use_database`), a bundle import (`adopt_import`), the offline switch
  and Open Results are service operations without a version check. An
  Apply, Reset or Load while a start is in flight is replaced by
  `adopt_launch` without one (4a R8; Task 4).
- **Dash's POST from a network page.** Dash's POST routes take only 4a's
  same-origin check. Since the owner's answer of 2026-12-03 ("a page from
  another computer can look but not change anything") every Dash action
  that changes something refuses such a page (C14): a background job at
  its start, in the background manager (so a POST crafted straight to a
  worker callback starts nothing), unless it is one of the six read-only
  jobs; a main-process callback in the callback. A page from the network
  can still start the read-only actions (bundle verify, species lookup,
  branch listing) and reads the readiness service's periodic result;
  "Check Everything" and the wizard's steps are refused for it. The fence's
  source scan names a closed list of changing calls; a change outside it
  is not checked by the scan.
- **No Open Results in React.** The brief listed "no folder browser in
  React"; Task 7 built the folder dialog (ruling 6), so the limit as it
  stands is: React has no Open Results, no Storage Locations and no results
  folder in the header (CFG-29, CFG-31, CFG-32), and its folder dialog
  lists only this machine's folders (loopback read).
- The branch choice is the registry's (master, dev) and the configured
  branch (CFG-62); Negative Controls shows no placeholder (CFG-44); the
  auto-detect line describes the applied folder (CFG-42); the Database
  Settings note is drawn after the advanced groups (Task 7).
- A field the draft's processing mode holds disabled is not sent by Apply,
  so the stored value stays for the other mode; Dash sends the held value
  (Task 7 concern 5).
- Readiness "Watchlist Files" reads the service's watchlist block, not a
  tab's unapplied toggle (ruling 17, plan 4d); "Check Everything" checks
  the tab's copy and cannot open the gate (Task 6).
- In Dash, an edit made before a tab's first follow answer (one round trip
  after the page loads) is refused once as stale; the draft is then cleared
  and later edits are dated correctly (Task 6). (A fresh visualization-mode
  page that showed Modified because of the genome storage field was
  settled on 2026-12-03, CFG-04.)
- Presets are file stems dated by modification time; an empty preset file
  is listed and Load gives the defaults with "Successfully loaded"; an
  invalid YAML file is listed and loading it is a refusal naming the
  exception type (Task 5). Load gives no "unsaved changes will be lost"
  warning and Delete no confirmation, as in Dash (Task 8). With no run
  name, the Save box starts empty and Python names the blank text
  `Config_YYYYmmdd_HHMMSS` (CFG-22).
- After an offline switch the run status and the configuration view are
  fetched twice while the stream is live (Task 8). The run-control and
  offline notice regions are up to 30% of the viewport height each, 60% on
  a phone in the worst case; they cover nothing (Task 8).
- An imported configuration is used after a restart only when the app is
  started with `--config <home>/config.yaml`; boot never reads
  `last-session.yaml`. The import's message now says so (this task).
- `keys.config` follows `run.status`, so an open Configuration page asks
  for `GET /config` (about 5 ms) on each run-status event during a run
  (Task 7).
- During a run `/v2`'s "Results are written to:" states the running run's
  folder, while a mid-run Apply's notice names the next Start's folder;
  both are true of different runs (Task 9).
- A configuration that lacks the default keys (built by hand and handed to
  `build_asgi_app`) makes Dash's form open Modified and keep its own values;
  production boot merges the defaults, so it is not reached there (Task 9).
- The pipeline-profile persistence browser tests pass on the code before
  and after the fix; the unit fence (no form control persists) is the
  regression guard (Task 9).
- A repository-URL pipeline source is kept and stated, and Start refuses
  it (C3 as ruled).
- Nothing was measured with Nextflow running, in a live run, on a field
  laptop, on Linux, or in Firefox or Safari; the browser tests use
  `tests/e2e/fake_workflow.py` and a real `BackendManager`.

## Gates

Run in this task, 2026-12-03 03:28 to 03:51, this machine, serially. The
first full suite ran on `889b915` (the checklist complete, before the
documentation changes); the gates after it ran during the documentation
changes, which touched no code; the full suite ran again after every
documentation change but CLAUDE.md's test-count line and this section.
The machine was quieter than during Tasks 2 to 8: the 1-minute load
average was 2.1 to 8.0. `/tmp/nanometa_test_datasets` held its eight
datasets; nothing was regenerated.

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-4b10full` | 8480 passed, 254 skipped, 5 xfailed in 61.32 s (03:28:47; load 2.32 at the start, 8.00 at the end) |
| `scripts/check_code_size.py` | OK, no new code-size violations (162 baselined; 169 at the end of plan 4a) (load 3.12) |
| `scripts/dump_api_fixtures.py --check` | exit 0, no difference (the unreadable-report fixture logs its expected warning) (load 3.12) |
| `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` | 29 passed in 4.38 s (load 3.12) |
| Per-poll cost gate, CI arguments (`python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`) | "Per-poll cost gate: OK" (03:34:15; load 3.03); wall times at n=24 (batch quiet, batch incremental, real-time quiet, real-time incremental) 33.0, 38.8, 50.8, 86.9 ms (informational; 48.1, 54.9, 68.5, 122.0 ms at the end of plan 4a at a load of 14) |
| `python -m scripts.perf.validation_coverage_time --check`, twice | memo hit 1.62 and 1.63 ms median of 20 (budget 10 ms), first request (200 contigs) 266 and 259 ms, 78,934 bytes, load 3.41; exit 0 |
| `python -m scripts.perf.validation_request_time --check`, twice | memo hit 1.45 and 1.50 ms (budget 10 ms), 2,176,139 bytes, load 3.51 and 3.49; exit 0 |
| `python -m scripts.perf.taxonomy_request_time --check`, three times (the first two outputs were cut by the log's tail filter) | memo hit 2.48 ms (budget 5 ms), cold build 712 ms, load 2.60; exit 0 each |
| `python -m scripts.perf.qc_request_time --check`, twice | 2.08 and 2.05 ms (budget 5 ms), load 3.50; exit 0 |
| `npm --prefix frontend run typecheck`, `lint`, `check:api` | exit 0 each; `src/api/schema.d.ts matches docs/api/openapi-v1.json` (03:36, load 2.4) |
| `npm --prefix frontend run test` | 91 files, 791 passed (03:36:45 to 03:37:33; load 2.36 at the start, 6.99 at the end) |
| `npm --prefix frontend run build`, `size` | built; initial JavaScript 189.9 kB gzip (budget 250), CSS 40.7 kB (budget 60); Configuration route 8.2 kB (25); Quality Control 10.7 kB (20); Validation 15.9 kB (20); Taxonomy 408.6 kB (425) (03:37, load 6.5) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" --basetemp=/tmp/nm-pytest-4b10e2e -s -rxXfE`, after the build | 132 passed in 650.15 s (03:37:45 to 03:48:37; load 6.31 at the start, 3.27 at the end), no xfail, no rerun; Dash Apply to `/v2` 0.106 / 0.214 / 0.402 s, `/v2` Apply to Dash 1.447 / 2.324 / 2.706 s, DOM 459 / 498 / 791, start to starting 35.3 ms (load 2.72), stop to stopped 14.4 ms (load 2.58); basetemp 1.0 GB, deleted |
| The two configuration latency tests, the configuration DOM test and the two run-control timing tests again (`-k "within_3_s or reaches_a_dash_tab or within_1_5_s or dom_budget"`) | 5 passed in 61.23 s; Dash Apply to `/v2` 0.097 / 0.323 / 0.391 s (load 3.68 to 3.74), `/v2` Apply to Dash 1.464 / 2.300 / 2.642 s (load 3.35 to 3.46), DOM 459 / 498 / 793, start to starting 42.9 ms, stop to stopped 17.1 ms (load 3.2 to 3.6) |
| `python -m build -o /tmp/nm-pytest-4b10wheel` (no flag), then `NANOMETA_REQUIRE_FRONTEND=1 NANOMETA_WHEEL=... NANOMETA_SDIST=... pytest tests/test_wheel_ships_assets.py` | sdist and wheel built (`nanometa_live-0.20.0`; wheel 3,074,182 bytes, sdist 4,192,136; at the end of plan 4a 2,977,116 and 4,048,583); 18 passed (03:50, load 3.4) |
| After the documentation changes | full suite again (`--basetemp=/tmp/nm-pytest-4b10full2`): 8480 passed, 254 skipped, 5 xfailed in 59.31 s (03:50:11; load 3.23 at the start, 7.34 at the end); the parity, decision-record, words, frontend-contract and compatibility-matrix fences: 108 passed |

No budget was missed, so no run was repeated for that reason; the serial
scripts and the latency tests were run twice to record their spread. Every
basetemp and the wheel directory were deleted.

## What 4b delivered toward Phase 4's exit, and what comes next

Phase 4's exit is "a run can be configured, started, stopped, continued and
exported from `/v2` alone". With 4a, plan 4b delivers "configured": from
`/v2` an operator can set every field, choose folders, apply, reset, load
and save configurations and switch offline mode, then start the run in the
same page (`test_configure_and_start_from_v2_alone`), and the configuration
a Dash tab and `/v2` see is the same. Not yet from `/v2` alone: exporting
(plan 4c, Export Results and Export Plots, which meets Phase 4's exit).
Then 4d, the Watchlist page (which takes the watchlist's writes into the
service); 4e, Preparation (readiness "Check Everything", database scan,
mappings, genomes, the Kraken2 download) and Deployment (bundles); 4f,
on-demand validation, Acknowledge and Dismiss.

## Final fix wave (2026-12-03)

Two whole-branch reviews (a server seat and a frontend seat) found three
Important findings, eleven minors and three documentation items; the
controller ruled on them
(`.superpowers/sdd/2026-12-02-react-migration-phase4b-configuration/final-findings.md`).
Each code fix has a test shown failing first, on an unmodified checkout of
`8245fee` or before the change; the evidence is in the fix report
(`final-fix-report.md` beside the findings).

| Finding | Change | Test (shown failing first) | Commit |
|---|---|---|---|
| S-I1 (Important) Load after Open Results left the session view-only, and Start was refused "Not available in visualization mode" | Load applies Apply's rule (`_built`): a loaded configuration that names an input folder and a database leaves visualization-only mode; otherwise the folder Open Results shows is kept, as Reset keeps it. Ruling C5 amended for these two keys | `tests/test_config_service.py::test_load_after_open_results_takes_the_session_out_of_viewing`, `::test_load_of_a_preset_without_inputs_keeps_the_viewed_folder` | ad2f6d2 |
| S-I2 (Important) The service's lock was held across disk I/O, so a hung mount blocked the hub, every follow and Stop | An operation lock serialises operations and is held across their disk I/O; the data lock is held only to read or commit; a version moved meanwhile by `adopt_launch` makes the operation stale at its commit | `::test_a_reader_is_not_blocked_by_an_operation_in_disk_io`, `::test_a_version_moved_during_an_operation_is_stale_at_commit`; `::test_concurrent_applies_serialise` unchanged | ad2f6d2, 91285ca |
| F-I1 (Important) The page's own offline switch made its draft stale, and the next Apply discarded the edits (React and Dash) | Server rule: the edit version (the version of the last change other than the offline switch) is in the view and each Dash tab's `config-version`; Apply, Reset and Load accept a version from the edit version to the current one; both interfaces date a draft with the edit version and compare by equality | `::test_the_offline_switch_does_not_make_a_draft_stale`, `::test_a_real_change_after_the_offline_switch_is_still_stale` (a guard, passing before as well); `tests/test_configuration_dual_rendering.py::test_dash_keeps_its_draft_across_the_offline_switch`; `ConfigurationPage.test.tsx` > "final fix wave" > "the offline switch alone does not mark the draft stale, and Apply sends the draft's edit version (F-I1)" | ad2f6d2, db08c42, d8715b6 |
| S-m1 The follow read `ctx.triggered_id` | `triggered_by(ctx, "config-announced")` | `::test_an_announcement_that_comes_with_a_tick_is_followed` | db08c42 |
| S-m2 A late form-change answer after one's own Apply read as a stale draft | A taken Apply records the version its values were based on in `config-draft-refused` (`superseded_marker`) | `::test_a_late_form_check_after_ones_own_apply_is_not_a_stale_draft` | db08c42 |
| S-m3 The mid-run notice did not name what acts now | `RUN_PINNED_NOTE` names the display settings, the watchlist, the negative controls and the minimum reads, and `apply_notice` uses it | `tests/test_viewmodels_configuration_apply.py::test_apply_notice_is_dashs_toast` (updated); fixtures regenerated | ad2f6d2 |
| S-m4 The database notice during a run | Adds `DATABASE_NEXT_START` | `tests/test_config_service.py::test_a_mid_run_database_change_says_it_applies_at_the_next_start` | ad2f6d2 |
| S-m5 The `--config` help claimed a last-session load | The text of `app/__main__.py` | `tests/test_cli_prepare.py::test_the_config_help_does_not_claim_a_last_session_load` | db08c42 |
| S-m6 `nanometa-prepare import` said nothing about `--config` | `IMPORT_RESTART_NOTE` moved to `bundle_manager` (one definition for the GUI and the CLI) and printed by the CLI | `tests/test_cli_prepare.py::TestImportHandlerRestartNote::test_import_names_the_config_file_to_start_with` | db08c42 |
| F-m2 Three dialogs did not return focus | The page records the control that opened a dialog and focuses it again when no dialog is open | "each dialog returns the focus to the button that opened it (F-m2)" | d8715b6 |
| F-m3 `setQueryData` without `cancelQueries` | `cancelQueries` first, on the page and in `OfflineProvider` | "a refetch that started before Apply cannot put the pre-Apply view back (F-m3)"; the `OfflineSwitch` test passes before the change as well (the provider's `invalidateQueries` already cancels a read in flight) | d8715b6 |
| F-m4 A fixed 600 ms wait before the DOM count | The count waits for each path field's sentence (`_path_checks_shown`) | `tests/e2e/test_v2_configuration_page.py::test_the_configuration_page_loads_in_both_schemes` | d8715b6 |
| F-m5 No 390 px horizontal-scroll check | Added; passes on the code as it was (a guard) | `::test_the_configuration_page_has_no_horizontal_scroll_at_390_px` | d8715b6 |
| D-1, D-2, D-3 (DOC) | CLAUDE.md jobs bullet and the developer guide name the service's data lock; the Dash Stores table; CFG-04 and C14's scope as owner questions; the dump_api_fixtures load; "does not repeat in practice" | not applicable | docs commit |

Left, as ruled: the foreign `results_dir_override` of a preset from another
machine (now a known limit) and the minors both seats marked "may stay".
New known limit: an operation that hangs in disk I/O delays the next
operation (not the readers).

Gates after the fixes, 2026-12-03, this machine (11 CPUs):

| Gate | Result |
|---|---|
| Full suite, `nf-core`: `python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-4bfwfull` | 8493 passed, 255 skipped, 5 xfailed in 61.25 s (04:44; load 2.62 at the start, 8.21 at the end) |
| `scripts/check_code_size.py` | OK, no new code-size violations (162 baselined) after `api/config_presets.py` was split out; it had failed at 847 lines |
| `scripts/dump_api_fixtures.py --check`; `tests/test_api_openapi_snapshot.py`, `tests/test_api_fixtures.py` | exit 0; 29 passed (load 4.18) |
| Per-poll cost gate, CI arguments (`python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`) | "Per-poll cost gate: OK" (05:01; load 2.32 to 2.21) |
| `npm --prefix frontend run typecheck`, `lint`, `check:api` | exit 0 each; schema matches (load 2.1) |
| `npm --prefix frontend run test` | 91 files, 795 passed (load 2.1 at the start, 6.05 at the end) |
| `npm --prefix frontend run build`, `size` | initial JavaScript 190.0 kB gzip (250), CSS 40.7 kB (60); Configuration route 8.4 kB (25); Quality Control 10.7 kB (20); Validation 15.9 kB (20); Taxonomy 408.6 kB (425) (load 5.6) |
| `NANOMETA_E2E=1 pytest tests/e2e -q -p no:cacheprovider -o addopts="" -s -rxXfE`, after the build, twice | first run 132 passed and 1 failed (`test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`) in 679.75 s (04:26 to 04:38; load 5.51 to 2.81); the failure's message was lost to the log filter used. Second run 133 passed in 653.11 s (04:46 to 04:56; load 7.87 to 3.21): Dash Apply to `/v2` 0.100 / 0.336 / 0.439 s (load 4.45 to 4.68), `/v2` Apply to Dash 1.500 / 2.411 / 2.605 s (load 4.36 to 4.49), start to starting 33.9 ms, stop to stopped 16.7 ms, page DOM 473 / 474 |
| `test_a_v2_apply_reaches_a_dash_tab` again: alone; with `test_v2_configuration.py`, `test_v2_configuration_page.py` and `test_v2_run_control.py` (32 passed in 283.76 s); and twice more with the Dash-to-`/v2` test | passed each time; `/v2` Apply to Dash 1.491 / 2.322 / 2.680 s (load 2.44 to 2.75), 1.225 / 2.362 / 2.473 s (load 3.27 to 3.38), 1.234 / 2.390 / 2.575 s (load 3.72 to 3.74), 1.434 / 2.287 / 2.398 s (load 3.49 to 3.69); Dash Apply to `/v2` 0.121 / 0.361 / 0.381, 0.113 / 0.355 / 0.404, 0.117 / 0.179 / 0.372 s. The first run's failure was not reproduced in five later runs of the test; it is recorded as unexplained |

## Checks of this note

The commit hashes were checked against `git log --oneline 1eb9ff3..HEAD`;
the test names against their files (`grep "def test_"`, and the
checklist's by the parity fence, which resolves them); the rulings and
deferred findings were read from the ledger's `Ruling:` (23) and `minor
(deferred` (11) lines. The numbers were copied from the task reports named
beside them, except those labelled "this task", which come from the runs in
"Gates".
