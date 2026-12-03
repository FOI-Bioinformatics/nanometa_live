# React Migration Phase 4d (Watchlist) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Watchlist page at `/v2/watchlist`, and a watchlist that survives a restart and
is changed only through one service, so Dash, `/v2`, the verdict, readiness and Start all
read the same live watchlist.

**Architecture:** As plans 4a to 4c.
- **The state file** (`core/watchlist/state_file.py`) records the watchlist in
  `<project state>/watchlist_state.yaml`: read and written under an OS file lock, each
  change applied to what was read (several processes keep each other's changes), written
  atomically with a `.previous` copy.
- **The service** (`core/watchlist/service.py`, `WatchlistService`) is the only code that
  changes the watchlist: it loads the manager from the state file at boot, applies each
  operation to the file and then to the manager, moves its version and wakes the hub.
- **The configuration** no longer holds a watchlist; readiness, Start and Dash's workers
  read the live watchlist.
- **Routes** under `/api/v1/watchlist`; **React** page `frontend/src/watchlist/`.

**Tech Stack:** As plan 4c. No new Python or npm dependency (`fcntl` from the standard
library; uploads as the request body).

**Spec:** `docs/superpowers/specs/2026-12-03-react-migration-phase4d-watchlist-design.md`
(approved by the project owner on 2026-12-03), under the programme spec
`docs/superpowers/specs/2026-11-26-react-migration.md`. Decision numbers below (D1 to D12,
D2b, D8b) are the design's. Inventory of the Dash tab (controls, state, writers):
`/private/tmp/claude-501/-Users-andreassjodin-Code-nanometa-live/ba4c50d1-25fc-4de6-ac61-7c1d50bed29a/scratchpad/watchlist-inventory.md`
(copy it into the plan workspace at setup; it may be cleared).

Other sources: plan 4b and 4c notes (`docs/audit/react-configuration-phase4b-2026-12-02.md`,
`docs/audit/react-export-phase4c-2026-12-03.md`); CLAUDE.md "Watchlist System"
(large-watchlist invariants, entry identity), "Background callback isolation", "API and
state hub" (write guard, jobs, C14, one renderer per toast channel, config service).

**Planning ruling P1.** The design's stable entry id names an entry by (list id or
`custom`, NCBI taxid, `db_taxid`, name). The manager holds ONE entry per organism across
lists, and which list it records depends on load order, so the list id is dropped: the
stable id is derived from (NCBI taxid, `db_taxid`, casefolded stripped name) only and is
resolved through `resolve_entry_key`. Cost if wrong: two lists naming one organism with
different fields share one override, which is today's behaviour.

## Global Constraints

- State file `<project state>/watchlist_state.yaml` (`NanometaPaths.project_state`), lock file `watchlist_state.lock` beside it, previous copy `watchlist_state.yaml.previous`, unreadable copy moved to `watchlist_state.yaml.unreadable-<YYYY-MM-DD_HH-MM-SS>`; schema version `1`.
- Stable entry id: the first 20 hex characters of sha256 of `f"{taxid or ''}\x1f{db_taxid or ''}\x1f{name.strip().casefold()}"`.
- Every change: exclusive `fcntl.flock` on the lock file, re-read, apply the one change, write atomically (temporary file in the same folder, fsync, `os.replace`), keep `.previous`, load the result into the manager. The lock is never held across network work.
- A change that cannot be written is not made (manager unchanged) and answers with a sentence; a sentence on a route readable from another computer names the exception type only.
- No operation is a flip: toggles carry the wanted state.
- The old `watchlist_toggle_state.yaml` is never read (no shim); it is left on disk.
- Service version `"<boot id>-<n>"`; `config.changed` fires when it moves, with data `{epoch, version, watchlist_version}`.
- Entry table page size 25 (`WATCHLIST_TABLE_PAGE_SIZE`); import body at most 5 MB (5,242,880 bytes).
- Every write route takes `require_write`; `GET /watchlist*` routes are readable from another computer (no guard), as the data pages.
- Every route answers within 200 ms; never 422 or 500; nothing added to a hub tick; verification, lookup and import are jobs.
- C14: a page from another computer changes nothing (Dash `remote_refusal`, API `require_write`).
- Words decided in Python and sent as data; React's fixed words reproduce Dash under `// dash: <file>`; modest scientific language.
- Dash imports the service, so `core/watchlist/` imports no pydantic and no `api/` module.
- The OpenAPI snapshot, `tests/fixtures/api/` and `frontend/src/api/schema.d.ts` are regenerated, never hand-edited.
- Large-watchlist invariants stay (CLAUDE.md): index-based matching, DOM bounded by the visible set, slim browser stores.

## Review Focus

1. A fork pair (*E. coli*, *E. coli_E*, *E. coli_F*: one NCBI taxid 562, three `db_taxid`) with lists enabled in a different order after a restart: switching one off switches off only that one, before and after the restart. (Task 2 and Task 3 tests.)
2. A list file deleted by hand between sessions while the state file names its entries as disabled or edited: the records are kept and stated, never applied to another entry. (Task 3 test.)
3. A custom species with only a `db_taxid`, or only a name (pseudo taxid): it survives a restart and can be edited and removed by its stable id. (Task 3 test.)
4. Two tabs: one has the edit dialog open, the other switches the entry off and changes its threshold; Save is refused with the current values, nothing changes. (Task 8 test.)
5. Offline mode on: Verify and lookup run on cached data only and their outcome says so. (Task 9 test.)

---

## File Structure

- `nanometa_live/core/watchlist/state_file.py` (create): `WatchlistState`, stable ids, read/recover, locked change.
- `nanometa_live/core/watchlist/service.py` (create): `WatchlistService`, install/get, operations.
- `nanometa_live/core/watchlist/watchlist_manager.py` (modify): load from a state; no self-persistence.
- `nanometa_live/api/config_service.py`, `api/server.py`, `app/__main__.py`, `api/hub.py` (modify): no watchlist in the configuration; install the service; `config.changed` follows its version.
- `nanometa_live/viewmodels/readiness.py`, `api/run_control.py`, `core/config/parameter_mapping.py`, `core/watchlist/snapshot.py`, `core/export/report_inputs.py`, `viewmodels/organisms.py`, `app/tabs/config_tab_helpers.py`, `app/callbacks/startup.py` (modify): read the live watchlist.
- `nanometa_live/app/tabs/watchlist_tab.py`, `app/layouts/watchlist_layout.py`, `app/tabs/main_tab.py`, `cli/report.py`, `core/workflow/bundle_manager.py`, `app/tabs/preparation_tab.py` (modify): call the service.
- `nanometa_live/viewmodels/watchlist.py` (create): page view, list entries, YAML.
- `nanometa_live/api/watchlist.py`, `api/models/watchlist.py` (create): routes.
- `frontend/src/watchlist/` (create), `frontend/src/router.tsx`, `shell/Navigation.tsx`, `api/queries.ts` (modify).
- `docs/parity/watchlist.md`, `docs/audit/react-watchlist-phase4d-2026-12-03.md` (create).

---

### Task 1: The Watchlist checklist

**Files:** Create `docs/parity/watchlist.md`; modify `docs/parity/README.md`; move EXP-29 there (`docs/parity/export.md` row points to `WL-NN`).

- [ ] **Step 1:** List every Dash watchlist control from the inventory (stats, nine quick-start buttons, table and its search, pagination, per-row Edit/Validate/toggle/validated badge/mapping badge, Enable All, Disable All, the edit dialog's fields, Verify with its database choice, the files accordion with per-list switch, nested entry switches, View in main table, nested edit, delete, Import with replace and cancel, Download as YAML, Add custom species with lookup and Use This, the restore-warning toast, the Organisms stars) as rows `WL-NN` with the Dash source (file:function) and status `open`.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_parity_checklists.py`; expected PASS.
- [ ] **Step 3:** Commit `docs(parity): the Watchlist checklist`.

### Task 2: The watchlist state file

**Files:** Create `core/watchlist/state_file.py`. Test: `tests/test_watchlist_state_file.py`.

**Interfaces — Produces:**
- `stable_entry_id(taxid: Optional[int], db_taxid: Optional[int], name: str) -> str` (Global Constraints).
- `@dataclass(frozen=True) class EntryRef: taxid: Optional[int]; db_taxid: Optional[int]; name: str` with `.id -> str`.
- `@dataclass class WatchlistState: enabled_lists: List[str]; disabled: List[EntryRef]; custom: List[dict]` (full `WatchlistEntry.to_dict()` form) `; overrides: List[dict]` (`{ref fields..., fields: {...}}`) `; verification: List[dict]` (`{ref fields..., validated, validation_date, ncbi_link, gtdb_link, gtdb_taxonomy, lineage, api_*}`), with `to_yaml() -> dict` / `from_yaml(data) -> WatchlistState` (raises `StateFileError` on a wrong schema).
- `class StateFileError(Exception)`; `class StateWriteError(Exception)` (carries the `OSError`).
- `@dataclass(frozen=True) class StateRead: state: Optional[WatchlistState]; source: Literal["file", "previous", "none"]; recovered_from: Optional[Path]` (the unreadable file moved aside, else None); `stamp: Optional[Tuple[int, int, int]]` ((mtime_ns, size, inode) of the file read).
- `read_state(path: Path, now: datetime) -> StateRead`: the file; if unreadable, move it aside and try `.previous`; if both unreadable or absent, `source="none"`.
- `change_state(path: Path, change: Callable[[Optional[WatchlistState]], WatchlistState], now: datetime) -> Tuple[WatchlistState, Tuple[int,int,int]]`: flock, read (with recovery), apply, atomic write keeping `.previous`, release; raises `StateWriteError` and leaves the file as it was on any write failure.
- `file_stamp(path: Path) -> Optional[Tuple[int,int,int]]`.

- [ ] **Step 1: Write the failing tests**
  - `test_the_stable_id_ignores_case_and_surrounding_space_and_tells_a_fork_pair_apart` (562 with `db_taxid` None, 4000001, 4000002 give three ids; `" Escherichia coli "` and `"escherichia coli"` give one).
  - `test_a_round_trip_keeps_every_field`.
  - `test_a_write_keeps_the_previous_copy`.
  - `test_an_unreadable_file_is_moved_aside_and_the_previous_copy_used` (garbage YAML; `source == "previous"`, `recovered_from` named, the moved file exists).
  - `test_both_copies_unreadable_reads_none`.
  - `test_a_failed_write_leaves_the_file_as_it_was` (patch `os.replace` to raise `OSError(errno.ENOSPC)`; `StateWriteError`; file bytes unchanged; no temporary file left).
  - `test_two_processes_changing_at_once_keep_both_changes` (two `multiprocessing` processes each adding a different list id 20 times through `change_state`; the final file holds both lists; Review Focus driver for D2b).
  - `test_the_lock_is_released_when_the_change_raises`.
- [ ] **Step 2:** Run `conda run -n nf-core python -m pytest -q tests/test_watchlist_state_file.py`; expected FAIL (no module).
- [ ] **Step 3:** Implement. YAML via `yaml.safe_dump`/`safe_load`; top level `{schema: 1, enabled_lists, disabled, custom, overrides, verification}`.
- [ ] **Step 4:** Run the file; expected PASS.
- [ ] **Step 5:** Commit `feat(watchlist): a state file shared safely by every process on a project`.

### Task 3: The watchlist service

**Files:** Create `core/watchlist/service.py`; modify `core/watchlist/watchlist_manager.py`, `api/server.py`, `app/__main__.py`, `api/hub.py`. Test: `tests/test_watchlist_service.py`, `tests/test_state_hub.py`.

**Interfaces — Consumes:** Task 2. **Produces:**
- `WatchlistManager.apply_state(state: WatchlistState, *, list_dirs_config: Mapping) -> List[EntryRef]`: rebuilds `_entries` from the enabled lists, custom entries, overrides (sets `user_override`), verification and disabled refs, resolving each ref through `resolve_entry_key`; returns the refs that resolved to no entry (they stay in the state). The manager's own `_save_toggle_state`/`_restore_toggle_state` calls are removed; `toggle_entry`, `set_entries_enabled`, `enable_watchlist`, `disable_watchlist`, `add_custom_entry`, `remove_entry`, `apply_validation_results`, `update_entry_threshold`, `toggle_category` stay as in-memory mutators the service calls.
- `class WatchlistService` with `version: str`, `read_only: bool`, `on_change: Optional[Callable[[], None]]`, and:
  - `boot(config: Mapping) -> StartupNote` (state file if present, else seed from `config.get("watchlist")` and write; `StartupNote {source: "file"|"previous"|"seeded"|"empty", recovered_from, unresolved: List[EntryRef], sentence: Optional[str]}` kept as `startup_note` until `dismiss_startup_note()`).
  - Operations, each returning `WatchlistOutcome {ok: bool, code: str, sentence: str, version: str}` and never raising: `set_list_enabled(list_id, on)`, `set_entries_enabled(ids: Sequence[str], on)`, `update_entry(entry_id, fields: Mapping, opened: Mapping)`, `add_custom(entry: Mapping)`, `remove_custom(entry_id)`, `delete_list(list_id)`, `adopt_imported_list(path: Path)`, `apply_verification(results: Sequence[Mapping])`, `adopt_state_file(path: Path)` (bundle import).
  - `refresh_if_changed() -> bool` (reloads when `file_stamp` moved since the last read; one `stat`).
  - `entry_id_of(manager_key) -> str`, `key_of(entry_id) -> Optional[int]`, `shared_with_another_instance: bool` (True once a reload found a change this process did not write).
  - Codes: `ok`, `unknown_entry`, `unknown_list`, `not_custom`, `builtin_list`, `changed_since_opened`, `invalid`, `not_saved`.
- `install_watchlist_service(config, *, on_change=None, read_only=False) -> WatchlistService`, `get_watchlist_service() -> Optional[WatchlistService]`, `reset_watchlist_service()` (tests).
- Installed in `api/server.py` and `app/__main__.py` beside `install_config_service`, `on_change` = hub wake. The hub's `_TickInputs` gains `watchlist_version` (read from the service, no file access); `_observe_config` keys on it and adds it to the event data.

- [ ] **Step 1: Write the failing tests**
  - `test_first_boot_seeds_from_the_configuration_and_writes_the_file`; `test_a_later_boot_uses_the_file_and_ignores_the_configuration`.
  - `test_everything_survives_a_restart` (enable two lists, disable one entry, add a custom species, edit a built-in entry's threshold and notes, apply a verification result; a new service and a fresh manager on the same project reproduce all five).
  - `test_a_fork_pair_keeps_its_choice_when_lists_load_in_another_order` (Review Focus 1).
  - `test_a_record_for_a_removed_list_is_kept_and_stated` (Review Focus 2: `unresolved` names it; the file still holds it; no other entry changed).
  - `test_a_custom_species_with_only_a_db_taxid_or_only_a_name_survives_and_is_addressable` (Review Focus 3).
  - `test_an_edit_is_refused_when_the_entry_changed_since_it_was_opened` (code `changed_since_opened`, nothing changed).
  - `test_a_change_that_cannot_be_saved_is_not_made` (`StateWriteError` → `not_saved`; `get_active_entries()` unchanged; version unchanged).
  - `test_toggles_state_their_result` (`set_entries_enabled([id], False)` twice leaves it off).
  - `test_remove_refuses_a_builtin_or_imported_entry` (`not_custom`).
  - `test_another_instance_change_is_kept_and_picked_up` (two services on one project; B's change survives A's next change; A's `refresh_if_changed()` loads it; `shared_with_another_instance` True).
  - `test_a_read_only_service_never_writes` (`read_only=True`: operations apply in memory and answer `ok`; the state file's bytes and mtime are unchanged; used by the CLI).
  - `test_an_unreadable_file_recovers_from_the_previous_copy_and_says_so`.
  - `test_on_change_runs_once_per_change_outside_the_lock`.
  - `tests/test_state_hub.py::test_a_watchlist_change_that_leaves_the_signature_publishes_config_changed` (edit a disabled entry's notes).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Each operation: `change_state(path, lambda s: <s with the one change>)`, then `manager.apply_state(new)` under the service's operation lock, version += 1, then `on_change` outside the locks. Validation of `add_custom` and `update_entry` fields reuses `watchlist_add_helpers.custom_species_problem` and `normalize_organism_type`. Wire `reset_watchlist_service` into both reset paths and the cache inventory.
- [ ] **Step 4:** Run `tests/test_watchlist_service.py tests/test_watchlist_state_file.py tests/test_state_hub.py tests/test_cache_inventory.py tests/test_watchlist_matching_equivalence.py tests/test_taxid_coordination.py`; expected PASS. Tests that asserted the toggle file are edited to the state file (list each in the report).
- [ ] **Step 5:** Commit `feat(watchlist): one service changes the watchlist and keeps it across restarts`.

### Task 4: The configuration holds no watchlist; readers use the live one

**Files:** Modify `api/config_service.py`, `app/tabs/config_tab_helpers.py` (`autosave_session_config`, `_full_watchlist_block` callers), `app/callbacks/startup.py` (`_without_watchlist`), `viewmodels/readiness.py`, `api/run_control.py`, `core/config/parameter_mapping.py`, `core/watchlist/snapshot.py`, `core/export/report_inputs.py`, `viewmodels/organisms.py`, `app/tabs/dashboard_helpers.py`, `app/tabs/preparation_tab.py`, every `if not manager._loaded: manager.load_config(config)` site. Test: `tests/test_config_service.py`, `tests/test_watchlist_live_readers.py`.

**Interfaces — Consumes:** Task 3. **Produces:** `ConfigService` strips the `watchlist` key at construction and in Apply, Reset, Load, `use_database`, `adopt_import`; Load of a preset with a `watchlist` block appends `PRESET_WATCHLIST_IGNORED` = "This configuration's watchlist settings were not loaded; the watchlist is kept as it is and is changed on the Watchlist page." to its notice. `last-session.yaml` carries no `watchlist` key. In a worker process (no service installed), `ensure_manager_loaded(config) -> None` (`core/watchlist/service.py`) loads the manager read-only from the project's state file named by `config`; it replaces every `load_config(config)` fallback.

- [ ] **Step 1: Write the failing tests**
  - `test_the_configuration_holds_no_watchlist` (boot with a `watchlist` block; `config()`, `effective_config()`, Save's preset file and `last-session.yaml` have none).
  - `test_loading_a_preset_with_a_watchlist_states_it_was_not_loaded`.
  - `test_readiness_watchlist_files_reads_the_live_watchlist` (closes 4b ruling 17: a list enabled through the service and absent from the configuration is reported present).
  - `test_start_sends_the_live_watchlist` (`parameter_mapping` species after a service change equal `get_active_entries()`; anti-goal "Start with a different watchlist").
  - `test_a_worker_reads_the_state_file_not_app_config` (a fresh manager in a simulated worker, `ensure_manager_loaded(config)` gives the service's entries).
  - Fence `test_no_module_loads_the_watchlist_from_a_configuration` (source scan: no `load_config(` on a manager outside `core/watchlist/`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. `follow_config_service` no longer special-cases the watchlist; Dash's `app-config` writers drop the slim block.
- [ ] **Step 4:** Run `tests/test_config_service.py tests/test_configuration_dual_rendering.py tests/test_watchlist_live_readers.py tests/test_viewmodels_readiness.py tests/test_readiness_service.py tests/test_parameter_mapping.py tests/test_payload_budgets.py tests/test_report_generator.py`; expected PASS.
- [ ] **Step 5:** Commit `refactor(config): the configuration holds no watchlist; every reader uses the live one`.

### Task 5: Dash's toggles, edits and custom species go through the service

**Files:** Modify `app/tabs/watchlist_tab.py` (`quick_start_watchlist`, `toggle_watchlist_file`, `toggle_nested_pathogen`, `toggle_all_pathogens`, `toggle_pathogen_entry`, `handle_edit_modal`, `add_custom_species`, `surface_toggle_restore_warning`, `update_pathogens_table` search), `app/layouts/watchlist_layout.py`, `app/tabs/main_tab.py` (`toggle_watch_species`, `toggle_watched_entry`), `cli/report.py`. Test: `tests/test_watchlist_dash_service.py`, `tests/test_dash_refuses_remote_changes.py`.

**Interfaces — Consumes:** Task 3 operations and `WatchlistOutcome`.

- [ ] **Step 1: Write the failing tests**
  - Per callback, `test_<callback>_goes_through_the_service` (patch the service; assert the call and the toast/feedback text from `outcome.sentence`), and for the toggles that the stated value (not a flip) is sent.
  - `test_the_edit_dialog_sends_the_values_it_opened_with` and `test_a_refused_edit_shows_the_current_values`.
  - `test_remove_custom_species_in_dash` (a Remove control on custom rows only; D6).
  - `test_the_search_matches_category` (D12).
  - `test_the_unreadable_state_notice_is_a_toast` (from `startup_note`, dismissed once shown).
  - `test_the_three_inert_controls_are_gone` (`watchlist-file-view`, `watchlist-nested-edit` absent; `watchlist-row-mapping` is text).
  - `test_the_report_command_does_not_write_the_state_file` (D8b).
  - Fence `tests/test_watchlist_dash_service.py::test_only_the_service_calls_a_manager_mutator` (source scan of `nanometa_live/` for `.toggle_entry(`, `.set_entries_enabled(`, `.enable_watchlist(`, `.disable_watchlist(`, `.add_custom_entry(`, `.remove_entry(`, `.apply_validation_results(`, `.update_entry_threshold(`, `.toggle_category(`, `.reload_custom_yaml_file(`, `.load_config(` outside `core/watchlist/`).
  - The remote-refusal fence's list of changing calls gains the service's operations.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Each callback keeps its C14 refusal, its outputs and its toast channel; it bumps `watchlist-tab-state` after every successful change. The Organisms stars call `set_entries_enabled` or `add_custom`.
- [ ] **Step 4:** Run `tests/test_watchlist_dash_service.py tests/test_dash_refuses_remote_changes.py tests/test_watchlist_*.py tests/test_main_tab*.py tests/test_component_budgets.py tests/test_report_cli.py`; expected PASS.
- [ ] **Step 5:** Commit `refactor(dash): every watchlist change goes through the service`.

### Task 6: Dash's import, delete and verification through the service; bundles carry the state file

**Files:** Modify `app/tabs/watchlist_tab.py` (`finalize_watchlist_import`, `handle_delete_watchlist`, `validate_entries`, `apply_background_validation_results`), `core/workflow/bundle_manager.py` (export copies the state file in place of the toggle file; import restores it), `app/tabs/preparation_tab.py` (`finalize_import` calls `adopt_state_file`). Test: `tests/test_watchlist_dash_service.py`, `tests/test_bundle_manager.py`.

- [ ] **Step 1: Write the failing tests**
  - `test_an_import_is_adopted_through_the_service_and_survives_a_restart`.
  - `test_deleting_a_custom_list_removes_its_entries_and_survives_a_restart`; `test_a_builtin_list_cannot_be_deleted`.
  - `test_verification_results_are_applied_through_the_service_and_survive_a_restart` (the worker loads with `ensure_manager_loaded`, the finalize calls `apply_verification`).
  - `test_a_bundle_carries_the_watchlist_state` (export from a project with an enabled list, a custom species and an edit; import on a fresh home; the field machine's service boots with all three; Design goal 5).
  - `test_a_bundle_import_changes_the_live_watchlist` (`finalize_import` → `adopt_state_file`; the verdict's manager has the imported lists).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. The bundle manifest names `watchlist_state.yaml` where it named the toggle file.
- [ ] **Step 4:** Run `tests/test_watchlist_dash_service.py tests/test_bundle_manager.py tests/test_watchlist_upload.py tests/test_deployment_gui_fixes.py tests/test_background_callback_contract.py tests/test_dash_refuses_remote_changes.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(watchlist): imports, deletes, verification and bundles keep the watchlist`.

### Task 7: The page view and the read routes

**Files:** Create `viewmodels/watchlist.py`, `api/watchlist.py`, `api/models/watchlist.py`; modify `api/app.py`. Test: `tests/test_viewmodels_watchlist.py`, `tests/test_api_watchlist.py`.

**Interfaces — Consumes:** Task 3. **Produces:**
- `gather_watchlist(service, *, q: str = "", page: int = 1, show: Literal["all","on","off"] = "all", mapping=None, genome_manager=None) -> WatchlistPageView` with `stats` (total, active, validated among active, per threat level), `lists` (`ListView {list_id, name, kind: builtin|custom, enabled, entry_count, deletable, invalid_sentence}`, built-in in quick-start order then custom), `entries` (`EntryView {entry_id, name, common_name, taxid, db_taxid, threat_level, bsl_level, alert_threshold, category, organism_type, annotation, notes, enabled, custom, validated, validation_label, mapping_label, has_genome, has_blast_db, editable_fields}` for one page), `page`, `pages`, `total_matches`, `version`, `startup_note`, `shared_note`, `index_missing_sentence`, `validation_note` (the "fixed at Start" sentence), `offline`. Queries are normalised, never refused (a non-number page is 1; past the end is the last).
- `list_entries(service, list_id) -> List[EntryView]`; `watchlist_yaml(service) -> str` (`build_watchlist_yaml` over the active entries, overrides included).
- `GET /watchlist`, `GET /watchlist/lists/{list_id}/entries` (404 with a sentence for an unknown list), `GET /watchlist/download.yaml` (attachment `watchlist-<YYYY-MM-DD_HH-MM-SS>.yaml`, nosniff). Each calls `service.refresh_if_changed()` first (D2b).

- [ ] **Step 1: Write the failing tests**
  - `test_the_view_states_what_dash_shows` (stats, list order, a page of entries equal to Dash's table rows for the same manager state).
  - `test_search_matches_name_common_name_taxid_and_category`; `test_a_malformed_query_is_never_an_error`.
  - `test_the_yaml_download_carries_an_edit_of_a_builtin_entry` (D12).
  - `test_a_change_by_another_instance_is_shown_on_the_next_read`.
  - `test_the_payload_at_129_entries_is_within_64_kb` (one page, the shipped Bioshield-sized list).
  - `test_routes_add_nothing_to_the_tick`; `test_routes_answer_within_200_ms`; `test_unknown_list_is_404_with_a_sentence`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the OpenAPI snapshot, fixtures and schema.
- [ ] **Step 4:** Run `tests/test_viewmodels_watchlist.py tests/test_api_watchlist.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): the watchlist page view and its read routes`.

### Task 8: The write routes

**Files:** Modify `api/watchlist.py`, `api/models/watchlist.py`. Test: `tests/test_api_watchlist.py`, `tests/test_write_guard.py`.

**Interfaces — Produces:** guarded `PUT /watchlist/lists/{list_id}` `{enabled}`, `PUT /watchlist/entries/enabled` `{entry_ids, enabled}`, `PUT /watchlist/entries/{entry_id}` `{fields, opened}`, `POST /watchlist/custom` `{name, taxid?, db_taxid?, threat_level, alert_threshold, organism_type?, annotation?, lookup?}`, `DELETE /watchlist/custom/{entry_id}`, `DELETE /watchlist/lists/{list_id}`: 200 `WatchlistChanged {version, sentence}`; 409 `WatchlistRefusal {code, title, detail, current?}` (`current` = the entry's `EntryView` for `changed_since_opened`); 403 from the guard. A body that cannot be read is `invalid`.

- [ ] **Step 1: Write the failing tests**
  - One per route: the change is made through the service, the response carries the new version.
  - `test_an_edit_against_changed_values_is_refused_with_the_current_values` (Review Focus 4).
  - `test_every_watchlist_write_route_takes_the_guard`; `test_a_lan_peer_changes_nothing`.
  - `test_a_malformed_body_is_a_refusal_never_422`; `test_an_unsaved_change_answers_with_its_type_only`.
  - `test_a_change_from_v2_is_seen_by_dash` (the Dash table callback reads it on its next render).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the snapshot, fixtures and schema.
- [ ] **Step 4:** Run `tests/test_api_watchlist.py tests/test_write_guard.py tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): watchlist changes from /v2`.

### Task 9: Import, verification and lookup as jobs

**Files:** Modify `api/watchlist.py`, `api/models/watchlist.py`. Test: `tests/test_api_watchlist_jobs.py`.

**Interfaces — Consumes:** `JobManager.submit(kind, fn, *, cancellable)`, `JobCancelled` (plan 4c). **Produces:**
- `POST /watchlist/imports?name=<file name>&replace=<bool>` (body the YAML, at most 5,242,880 bytes, else 409 `too_large`): the name sanitised as `sanitize_upload_name`; a built-in stem refused (`builtin_collision`); an existing own file without `replace` is 409 `exists` with the replace offer's sentence; otherwise 202 with a job (kind `watchlist_import`) that stages under `.pending/`, `validate_and_parse`, states entries without a taxid, copies, and calls `adopt_imported_list`. The staged file is removed on every end.
- `POST /watchlist/verify` `{scope: "all" | "entries", entry_ids?: [...], databases: ["ncbi"?, "gtdb"?]}`: 202 with a cancellable job (kind `watchlist_verify`) that checks every entry for scope `all` (on and off, as Dash), reports progress per entry, and applies the results in one `apply_verification` at the end; a cancel applies nothing and its outcome says so. No database chosen is 409 `no_databases`.
- `POST /watchlist/lookup` `{name, databases}`: 202 with a job (kind `watchlist_lookup`); the outcome carries the candidates (`LookupResult {source, taxid, name, rank, lineage, link}`) through `GET /watchlist/lookups/{job_id}` (`require_local_read`; job outcomes carry no data beyond their sentence, as plan 4c).
- Offline mode: verification and lookup pass `offline_mode` and their outcome sentence adds Dash's "offline mode: cached data only".
- One verification at a time (`busy`).

- [ ] **Step 1: Write the failing tests**
  - `test_an_import_is_adopted_and_listed`; `test_a_replace_is_offered_and_taken`; `test_a_builtin_name_is_refused`; `test_a_too_large_body_is_refused`; `test_an_invalid_yaml_states_why_and_leaves_nothing`; `test_a_name_with_dots_or_slashes_is_sanitised`.
  - `test_verify_applies_results_and_they_survive_a_restart` (patched API client); `test_cancel_during_verify_applies_nothing`; `test_a_second_verify_is_refused_busy`.
  - `test_offline_verify_and_lookup_say_cached_data_only` (Review Focus 5).
  - `test_a_lookup_result_is_read_from_this_machine_only`.
  - `test_the_job_holds_no_lock_during_network_work` (the state file is writable by another change while a patched slow client runs).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement; regenerate the snapshot, fixtures and schema.
- [ ] **Step 4:** Run `tests/test_api_watchlist_jobs.py tests/test_jobs.py tests/test_write_guard.py tests/test_api_openapi_snapshot.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(api): watchlist import, verification and lookup as jobs`.

### Task 10: The Watchlist page: lists, table, toggles and the edit dialog

**Files:** Create `frontend/src/watchlist/WatchlistPage.tsx`, `EntryTable.tsx`, `EditDialog.tsx`, `QuickStart.tsx`, `words.ts`, tests beside them; modify `router.tsx` (route `/watchlist`), `shell/Navigation.tsx` (the Set-up link), `api/queries.ts`, `frontend/scripts/check-bundle-size.mjs` (route budget 20 kB gzip).

- [ ] **Step 1: Write the failing tests** (vitest, the repo's fetch mock):
  - "the Watchlist link opens the page and keeps the selected sample".
  - "the stats and the quick-start lists come from the response" and "a quick-start button sends its wanted state".
  - "search and paging are sent to the server; the table draws only the page".
  - "Enable All and Disable All send the page's matching entry ids with the wanted state".
  - "the edit dialog sends the values it opened with; a refusal shows the current values and keeps the dialog open".
  - "Remove appears on custom entries only and asks for confirmation".
  - "config.changed refetches the page"; "a 403 offers Reload only when reload is true".
  - "the startup notice and the shared-instances note are shown when sent".
- [ ] **Step 2:** Run `npm --prefix frontend test -- --run src/watchlist`; expected FAIL.
- [ ] **Step 3:** Implement. Words cited to `app/layouts/watchlist_layout.py`; every sentence about the data from the API; Mantine as the Configuration page.
- [ ] **Step 4:** Run the files, then `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, `lint`, `typecheck`, `build`, `size`, `check:api`, and `conda run -n nf-core python -m pytest -q tests/test_frontend_words_match_dash.py tests/test_frontend_contract.py`; expected PASS.
- [ ] **Step 5:** Commit `feat(frontend): the Watchlist page`.

### Task 11: The Watchlist page: files, import, download, custom species and Verify

**Files:** Create `frontend/src/watchlist/ListFiles.tsx`, `ImportList.tsx`, `AddSpecies.tsx`, `VerifyIds.tsx`, tests beside them; modify `WatchlistPage.tsx`, `words.ts`, `api/queries.ts`.

- [ ] **Step 1: Write the failing tests**
  - "a list expands to its entries on open and drops them on close" (`GET /watchlist/lists/{id}/entries` only when open).
  - "a custom list can be deleted after confirmation; a built-in list offers no delete".
  - "Import sends the file as the body and follows the job; an existing name offers Replace".
  - "Download as YAML is a link to /api/v1/watchlist/download.yaml".
  - "Look up follows the job and Use This fills the form"; "Add sends the form and states the outcome".
  - "Verify follows the job with progress and Cancel; no database chosen states why".
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same gates as Task 10 Step 4.
- [ ] **Step 5:** Commit `feat(frontend): watchlist files, import, custom species and verification`.

### Task 12: Browser tests at the exit

**Files:** Create `tests/e2e/test_v2_watchlist.py`.

- [ ] **Step 1: Write the tests** (`NANOMETA_E2E=1`, the fake results tree of `tests/e2e/`):
  - `test_a_change_in_v2_is_seen_in_dash_and_back` (a list switched on in `/v2` is on in Dash's quick start; an entry switched off in Dash is off in `/v2` after `config.changed`).
  - `test_a_restart_keeps_lists_custom_species_edits_and_verification` (stop and start the server on the same project).
  - `test_an_import_with_a_replace`; `test_verify_with_cancel` (patched slow client).
  - `test_a_lan_peer_changes_nothing` (every write route and Dash's toggle refused; the state file unchanged).
  - `test_the_129_entry_list_is_within_budgets` (DOM at most 3,000 elements with the table and one list open; `GET /watchlist` at most 64 kB).
  - `test_the_watchlist_page_has_no_axe_violations_in_both_schemes`.
  - `test_the_verdict_follows_a_watchlist_change_from_v2` (a detected organism's entry switched off in `/v2`: the verdict leaves ACTION REQUIRED within one event).
- [ ] **Step 2:** Run `NANOMETA_E2E=1 conda run -n nf-core python -m pytest -q tests/e2e/test_v2_watchlist.py`; expected PASS (each test fails on the parent commit of Task 10, checked once and recorded in the report).
- [ ] **Step 3:** Commit `test(e2e): the watchlist from /v2`.

### Task 13: Documentation, the completed checklist, measurements

**Files:** `docs/parity/watchlist.md` (every row ported, ported with correction, or not ported with its reason), create `docs/audit/react-watchlist-phase4d-2026-12-03.md`, modify CLAUDE.md ("Watchlist System": the state file, the service, the fence; "Key Stores": `app-config` without a watchlist; "Update cadence and session writes": `last-session.yaml` without a watchlist; "API and state hub": the routes and `watchlist_version`; "Known limits of Phase 4d"; the 4b limit on readiness "Watchlist Files" closed), `docs/api-reference.md`, `docs/developer-guide.md`, `docs/user-guide.md` (the watchlist survives a restart; the old toggle file is not read, so switched-off entries come back on once), the test count.

- [ ] **Step 1:** Write the docs; measure and record: a toggle round trip (click to the verdict event) at 129 entries; `GET /watchlist` time and size at 129 entries; a change's file write time.
- [ ] **Step 2:** Run the full suite `conda run -n nf-core python -m pytest -q -p no:cacheprovider`, `npm --prefix frontend test -- --run --testTimeout=60000 --maxWorkers=2`, lint, typecheck, build, size, and `NANOMETA_E2E=1` for `tests/e2e/test_v2_watchlist.py tests/e2e/test_v2_configuration.py tests/e2e/test_v2_export.py tests/e2e/test_v2_organisms.py`; record each result in the note.
- [ ] **Step 3:** Commit `docs: plan 4d (watchlist)`.
