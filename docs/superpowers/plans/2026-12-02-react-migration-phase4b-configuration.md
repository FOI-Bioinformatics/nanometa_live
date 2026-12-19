# React Migration Phase 4b (Configuration and the Configuration Service) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One configuration, held on the server, and a Configuration page at `/v2/configuration`.
- The configuration service replaces the API's last-writer-wins session. It becomes the one authority that Dash, the API, the hub, the readiness service and Start all read.
- Apply, Reset, Load, Save, Delete and the offline switch become service operations. Dash calls them in-process, and React calls them through guarded routes.
- With 4a, a run can be configured, started, stopped and continued from `/v2` alone. Export follows in 4c.

**Architecture:** As plans 3a to 4a.
- **The field registry.** `viewmodels/configuration_fields.py` is one definition of every field: key, label, help and tooltip with Dash's words, kind, bounds, options source, group, and the mode it applies in. Dash's form, the parser and the React page all read it.
- **The view.** `viewmodels/configuration.py` builds `ConfigurationView`: groups, fields, value texts, path feedback sentences, mode-aware states, the derived results folder and the run pin.
- **The parser.** `viewmodels/configuration_apply.py` is one parser keyed by configuration keys, `parse_config_values`. It replaces the validating half of `build_config_from_form`, and Dash's Apply calls it (no alias).
- **The service.** `api/config_service.py` holds `ConfigService`: one dict, a version, operations that validate, persist and notify, and the existing `on_change` hook (hub wake and readiness submit). It replaces `api/session.py`, with no alias. Every reader moves to it.
- **React.** The page renders the view, checks numbers before Apply with the shared grammar and case file, and sends the version it edited.

**Tech Stack:** As plan 4a. No new dependency (no `@mantine/form`: the form state is plain React state).

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`, with decision records 0011, 0012 and 0014. Record 0012: "two tabs holding different configurations overwrite each other's copy until the config service of Phase 4 becomes the authority."

Other sources:
- **Fact digest** of the Dash Configuration tab, persistence, the configuration's readers, validation and security, written for this plan: `/private/tmp/claude-501/-Users-andreassjodin-Code-nanometa-live/ba4c50d1-25fc-4de6-ac61-7c1d50bed29a/scratchpad/phase4b-digest.md`. Its section 8 lists 27 risks; this plan answers each through a ruling, a correction or an open question.
- **Plan 4a**, its note `docs/audit/react-run-control-phase4a-2026-12-01.md`, and its checklist `docs/parity/run-control.md`.
- **Project rules:** CLAUDE.md "Config form: save / load / dirty-state symmetry", "A control must do something", "Configuration tab, round 5", "Path lifecycle", "Run output directory is derived, not configured", "API and state hub".

**Preconditions:**
- **Branch.** Create `feat/react-migration-phase4b` from `feat/react-migration-phase1` at 100428a or later. Nothing is pushed. Never commit to `dev`.
- **Commands.** As plan 4a:
  - Python: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-t<N>`, with `-o addopts=""` for named files;
  - frontend: `npm --prefix frontend run <script>`, never vitest from the repository root;
  - browser: `NANOMETA_E2E=1`.
- **The disk is limited.** Delete each basetemp after its run. On "No space left on device", stop and report.
- **Never** run Nextflow in a test, and never set `NANOMETA_ALLOW_NOT_READY` or `start_without_readiness` in a test or a run. The e2e run-control servers of 4a, with their fake workflow, are the harness.
- **Binding lessons of 3a to 4a**, carried on every dispatch:
  - TDD, with a deliberate break where the behaviour already holds;
  - the code-size gate every task;
  - an oracle recorded before the code it compares against changes;
  - data words from Python, proved by sentinel tests;
  - browser tests re-run by every task that changes `/v2`;
  - no dead code left behind a moved function;
  - never feed two writers to one Dash toast renderer (4a);
  - never keep per-tab state in a module variable;
  - error text in a response names the exception's type only.

## Rulings on the spec

1. **`ConfigService` is the authority.**
   - **The dict and its version.** It holds one configuration dict and a version string `"<boot id>-<n>"`, where the boot id is random per process and `n` rises on every change. The version therefore never repeats across a restart.
   - **Operations.** Each validates, persists where Dash persisted, bumps the version, and calls `on_change` outside its lock: `apply(values, expected_version)`, `reset(expected_version)`, `load_preset(name, expected_version)`, `save_preset(name)`, `delete_preset(name)`, `set_offline(flag)`, `adopt_launch(config)` and `view_folder(path)`.
   - **Stale versions.** A write whose `expected_version` is not current is refused with the current view and changes nothing.
   - **Readers.** `effective_config(status)` keeps 4a's running-run rule (`running_run_config`).
   - **No compatibility layer.** `ActiveSession` and `set_active_session` are removed and every reader moves (no alias).
2. **Dash writes only through the service.**
   - **The session writer goes.** `derive_results_dir` stops writing the session.
   - **Dash's writers call the service.** Apply, Reset, Load, Save, Delete, the header's offline toggle, Open Results and the Start's derived folder all call service operations in the main process.
   - **Dash's Store follows the service.** Its `app-config` Store follows the service through a per-tab `config-version` Store. The SSE bridge writes it on `config.changed`, and the polling tick compares it with the service. That replaces `reseed_config_after_refresh` and `hydrate_app_config_from_live_run`, both removed.
   - **Start.** Dash's Start plans from the service's configuration, not the tab's Store (digest risk 2).
   - **Readiness.** The readiness gate submits the service's configuration, which ends the readiness input's last-submitter-wins.
3. **The configuration is read only from this machine.**
   - **`GET /config` takes 4a's loopback-peer check.** A page from another machine gets 403 with "The configuration can be read only on the machine running Nanometa Live."
   - **Why the guard applies to a read.** The configuration names every data path and the pipeline source. A page from another machine cannot change the configuration anyway.
   - **No watchlist block.** The response carries no watchlist block; plan 4d owns the watchlist.
4. **Apply takes text and decides everything in Python.**
   - **The request.** `PUT /config` carries `{version, values: {key: text | bool | [text]}}`, with only the keys the page edits.
   - **Parsing.** `parse_config_values` reads each value with the field's grammar: integer, integer-or-empty, decimal in a range, choice, path, list, or switch. The browser applies the same grammars before Apply, held to `tests/fixtures/api/rules.config_numbers.json`.
   - **Sentences.** Each refusal sentence names the field by its label.
   - **Refusal.** A refused Apply answers 409 `{refusal: {title, message, level, fields: {key: sentence}}}` and changes nothing.
   - **Success.** An accepted Apply answers 200 `{view, notice}`. The notice is Dash's Apply toast as data: "Changes Applied" or "Changes Applied (run in progress)".
   - **Never 422 or 500.**
5. **Named configurations are addressed by name, never by path.**
   - **Listing.** `GET /config/presets` lists names and dates only.
   - **Saving.** `POST /config/presets` with `{name}` saves the applied configuration. The name is sanitised to `[A-Za-z0-9 _.-]{1,80}`, and "last-session" and dot-only names are refused with a sentence.
   - **Loading and deleting.** `POST /config/presets/{name}/load` and `DELETE /config/presets/{name}` find the name in the listing first, and an unknown name is 404.
   - **What a Load keeps.** Load keeps `SESSION_IDENTITY_KEYS`, as Reset does (Correction C5).
6. **Paths are typed or chosen, with Python's feedback.**
   - **The check route.** `GET /config/path-check?field=&text=` (loopback-only) answers the field's feedback sentence: "Directory found.", "Directory does not exist.", "Missing database files: …", or "This folder already contains Nanometa Live results. Start will prompt to archive or resume.".
   - **A folder browser** (owner's answer, 2026-12-02). `GET /config/folders?path=` (loopback-only) lists the directories inside one directory: directories only, hidden ones left out, sorted, at most 500 with a sentence for the rest, starting at the field's current value or the home directory. A path that is not a readable directory is answered with Dash's sentences ("Permission denied. Cannot access this directory.", "Directory does not exist."). React's `FolderDialog` picks from it. Dash keeps its browser.
7. **Open Results is a configuration change, refused during a run** (recommendation adopted 2026-12-02, pending the owner's confirmation). Viewing another folder goes through `view_folder(path)`: it sets `results_output_directory`, `main_dir` and `visualization_only`, and every interface follows it, because the hub and the verdict watch one folder. While a run is active it is refused with "Another run's results can be opened once this run has ended." (Correction C13): during a run the pages stay on the run's folder anyway, and Dash said "Now displaying results from …" while they did not.
8. **The offline switch is a service operation, in the React header** (owner's answer, 2026-12-02). `PUT /config/offline` with `{offline}` calls `_init_offline_mode` once in the process and persists, as Dash's toggle does. The switch sits in the shell header beside the run control, as Dash's does; its state travels in `/run/status` (`RunStatusResponse.offline`, an addition, not sensitive). The Configuration page states the mode and points to the header.
9. **Dash's controls refuse a page from another machine** (recommendation adopted 2026-12-02, pending the owner's confirmation; Correction C14). Dash's Start, Stop, collision decisions, Apply, Reset, Load, Save, Delete, the offline toggle and Open Results check `flask.request.remote_addr` at their call into the service or the start plan, and refuse a non-loopback peer with 4a's sentence "Changes can be made only on the machine running Nanometa Live." on one toast channel. A Dash page opened from another machine stays readable, as `/v2` is.

## Global Constraints

### Server side
- **Routes.** New routes, under `/api/v1`, by addition only:
  - `GET /config`, loopback-only (ruling 3);
  - `PUT /config`;
  - `POST /config/reset`, with body `{version}`;
  - `GET /config/presets`, loopback-only;
  - `POST /config/presets`;
  - `POST /config/presets/{name}/load`, with body `{version}`;
  - `DELETE /config/presets/{name}`;
  - `PUT /config/offline`;
  - `GET /config/path-check`, loopback-only;
  - `GET /config/folders`, loopback-only (ruling 6).

  Every non-GET route takes 4a's `require_write`. `config.changed` keeps its type and gains `version` in its data (an addition); clients still read no payload.
- **Status codes.**
  - 200 `{view, notice}` on success.
  - 409 `{refusal}` for a validation refusal, or `{stale: {view, message}}` when `expected_version` is not current. The message is "The configuration was changed elsewhere since this page loaded it. Review the current values and apply again."
  - 404 with a sentence for an unknown preset.
  - 403 from the guards.
  - Never 422 or 500. An unexpected exception is a refusal naming its type only, logged once per message.
- **One definition per decision.**
  - The field registry is the only list of fields. Dash's `CONFIG_FORM_FIELDS`, the form loader, the dirty check and `build_config_from_form` are fenced against it in `tests/test_config_field_registry.py` (extended).
  - `parse_config_values` is the only validator. Dash's Apply calls it.
- **Persistence.**
  - `last-session.yaml` is written by the service for Apply, Reset and the offline switch, as today. The watchlist's write (4d) and the Kraken2 download's write (4e) keep their paths, which is stated as a known limit.
  - Boot still starts fresh (defaults or `--config`), never from `last-session.yaml`.
- **Mid-run Apply.**
  - While a run is active, the service pins `RUNNING_RUN_PATH_KEYS` from the launched configuration (`backend.config`), not from a tab's copy.
  - The notice states which settings act now (display, watchlist, negative controls, minimum reads) and which apply at the next Start, in Python's words.
- **Request thread.** Every route returns within 200 ms (a path check stats one path). Nothing is added to `StateHub.tick`.
- **Imports.** `viewmodels/` imports neither pydantic nor fastapi.

### Corrections to the current interface

Each is a checklist row marked as a correction. Dash takes it unless the row says React only.
- **C1.** The "Minimum reads to offer validation" tooltip says "Default: 50", while the default is 10, and `main_tab.py` falls back to 50. Both read the registry's default.
- **C2.** "Minimum depth to assemble" and "Re-assemble every (files)" accept 0, which the launch replaces by 30 and 10 (`parameter_mapping.py:1008-1010`), although the help says "0 assembles once, at the end".
  - Task 3 reads nanometanf's parameter schema and decides. If the pipeline gives 0 that meaning, the launch passes 0 through. Otherwise the field's lower bound becomes 1 and the help text is corrected.
  - The ruling is recorded in the ledger.
- **C3.** A pipeline source of `https://…` or `git@…`, which the launcher accepts, is misread as a local path and cannot be applied. The view gives the source kind as remote branch, local path or repository URL, and a repository URL round-trips unchanged.
- **C4.** The offline branch fallback offers "main", which upstream nanometanf does not have. It offers "master" and "dev".
- **C5.** Load replaces `data_dir`, `project_dir`, `offline_mode` and the other identity keys without applying offline mode. Load keeps `SESSION_IDENTITY_KEYS`, as Reset does.
- **C6.** Save writes an unsanitised file name (traversal, or overwriting `last-session.yaml`), renames the live configuration's run without recomputing its folder, and displays a path that differs from where the file was written. Save now:
  - sanitises the name, and refuses "last-session";
  - saves without changing the live configuration;
  - writes where Load looks, and nowhere else.
- **C7.** The Update Interval tooltip names the removed "Check Interval". The text is corrected.
- **C8.** The server leaves several fields unbounded that the browser bounds (hit groups at most 10; read lengths at most 50,000; both assembly fields), and a non-numeric port or assembly value raises. Every field is bounded and parsed in Python, with a sentence that names it by its label.
- **C9.** Reset empties `results_output_directory`, so the Dashboard leaves the current folder. Reset recomputes the derived folder; during a run, the folder is pinned.
- **C10.** Dash's Start launches the tab's Store, while the API launches the session. Both launch the service's configuration.
- **C11.** The "Dashboard Port" help says the port takes effect at the next launch, but boot reads it only with `--config`. The help states what happens.
- **C12.** The readiness input is last-submitter-wins between Dash tabs. Every submission is the service's configuration.
- **C13.** Open Results during a run said "Now displaying results from …" while every page stayed on the run's folder. It is refused during a run (ruling 7).
- **C14.** A Dash page opened from another machine could start, stop and reconfigure a run. Dash's controls refuse a non-loopback peer (ruling 9). Dash only.

### Frontend
- **Files.** New code goes under `frontend/src/configuration/`:
  - `ConfigurationPage.tsx`, `FieldGroup.tsx`, `Field.tsx` (one component per kind), `FolderDialog.tsx`, `PresetDialogs.tsx` and `ResetDialog.tsx`, plus `frontend/src/run/OfflineSwitch.tsx` in the shell header;
  - `numbers.ts`, the shared grammar, held to the case file;
  - `words.ts`, with `// dash:` citations;
  - tests.

  Also modified: `Navigation.tsx` (Configuration enabled), `router.tsx` (a lazy route with its own chunk budget), `api/client.ts` (a `put` and `del` helper, guarded like `post`), and `keys.ts`, `queries.ts` and `events.ts` (`config.changed` refetches the view).
- **No decision logic in components.**
  - From Python: labels, help, bounds, options, which fields show for the current mode, every refusal and feedback sentence, the notice and the derived folder.
  - The words fence holds, and the state-literal fence holds.
- **The browser computes only:**
  - the draft: edited values, held in component state;
  - checking each number with the shared grammar before Apply;
  - showing "This page's values are based on an older configuration" when `config.changed` brings a version newer than the draft's. This is fixed vocabulary, with the stale answer's sentence used where one is present.
- **Design rules as 3a to 4a.**
  - The page has loading, error and stale states.
  - A button that sent a request is disabled until the answer.
  - Every outcome re-enables the controls.
  - A 403 sentence follows 4a's reload rule.
  - The DOM is bounded: advanced groups render collapsed.
- **Budgets.**
  - The Configuration route's chunk is at most 25 kB gzip, enforced by `npm run size`.
  - The first load is unchanged unless the measured growth requires it, in which case the budget rises by the growth plus 5 kB, rounded up to the next 5 kB.
- **Zero external requests.** The CSP is unchanged.

### Working budgets

| What | Budget |
|---|---|
| `GET /config`, `PUT /config` | within 200 ms, checked in the suite |
| A Dash Apply to a `/v2` Configuration page showing the new value (e2e) | within 3 s |
| A `/v2` Apply to a Dash tab's `app-config` following it (e2e) | within one Dash poll interval plus 1 s |
| DOM on `/v2/configuration`, advanced groups collapsed | at most 1,500 elements |
| Per-poll gate (CI arguments) and the quiet hub tick | unchanged |

Every timing is recorded with the 1-minute load average.

## Review Focus

1. **A Dash Apply and a `/v2` Apply made from the same starting version.** The second is refused as stale, its page shows the current values with the stale sentence, and neither interface keeps a value the other overwrote silently.
   - Pinned in Task 4: `test_a_stale_version_is_refused_and_changes_nothing`. Also Task 9: `test_concurrent_applies_from_dash_and_v2`.
2. **An Apply during a run** that changes the input folder, the results folder and the run name. The run keeps its folders, the notice states which settings act now, and Start after the run uses the new ones.
   - Pinned in Task 4: `test_a_mid_run_apply_pins_the_launched_folders`.
3. **Loading a preset saved on another machine**, whose `data_dir`, `project_dir` and `offline_mode` differ. These identity keys are kept, offline mode does not change, and every other key is the preset's.
   - Pinned in Task 4: `test_loading_a_preset_keeps_this_sessions_identity`.
4. **Hand-typed number text**: "1e3", " 30 ", "30.0", "-0", "9999999999", "abc", "", "１０" (full-width digits). Python and the browser agree on every case; the field is refused with its label, or read as the grammar says; nothing raises.
   - Pinned in Task 2: `test_every_number_grammar_case`. Also Task 7: the case-file vitest.
5. **A page opened from another machine**, with the server bound to a network address, asks for the configuration or a path check. Both are 403, and no path leaves the machine.
   - Pinned in Task 5: `test_the_configuration_is_not_readable_from_another_machine`.

## File Structure

```
docs/parity/configuration.md                     new checklist (page: Configuration; dash_tab: config-tab)
nanometa_live/
  viewmodels/configuration_fields.py             FIELDS (registry), FieldSpec, grammars
  viewmodels/configuration.py                    ConfigurationView, gather_configuration, path_feedback
  viewmodels/configuration_apply.py              parse_config_values, ConfigRefusal, apply_notice
  api/config_service.py                          ConfigService (replaces api/session.py)
  api/configuration.py, api/models/configuration.py   routes and models
  api/app.py, api/server.py, api/hub.py          wiring; readers move to the service
  app/tabs/config_tab.py, config_tab_helpers.py, config_field_registry.py   Dash through the service
  app/callbacks/status.py, startup.py, interval_offline.py, start_stop.py, navigation.py, readiness.py
  app/assets/sse_client.js                       config.changed writes the tab's config-version Store
frontend/src/configuration/                      the page (+tests)
tests/fixtures/api/rules.config_numbers.json, tests/fixtures/configuration_oracle/
tests/test_viewmodels_configuration*.py, tests/test_config_service.py, tests/test_api_configuration.py,
tests/test_configuration_dual_rendering.py, tests/e2e/test_v2_configuration.py
```

---

### Task 1: The Configuration checklist

**Files:** Create `docs/parity/configuration.md`.

- [ ] **Step 1:** write the checklist in the README's format (`page: Configuration`, `dash_tab: config-tab`, `state: in progress`). Every row is `open`, checked against the code the digest cites. Add:
  - one row per field (label, help, tooltip, bounds, default, mode behaviour);
  - one row per action (Apply, Reset, Load, Save, Delete, offline switch, Open Results) and per toast;
  - rows for the banner, the dirty badge and the storage table;
  - one row per correction C1 to C12;
  - `not ported:` rows, each with a reason sentence, for: the folder browser (ruling 6); the dismissable tip; the Storage Locations "Open" buttons, which open the server's file manager; the button-text timers.
- [ ] **Step 2:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): the Configuration checklist`.

---

### Task 2: The field registry, the view and the number grammars

**Files:**
- Create `viewmodels/configuration_fields.py`, `viewmodels/configuration.py`, `tests/test_viewmodels_configuration.py` and `tests/fixtures/configuration_oracle/` (recorded first).
- Modify `app/tabs/config_field_registry.py`, which becomes derived from `FIELDS` with no second list, and `scripts/dump_api_fixtures.py` (`rules.config_numbers.json`).

**Interfaces:**

```python
@dataclass(frozen=True)
class FieldSpec:
    key: str; widget: str; label: str; help: Optional[str]; tooltip: Optional[str]
    kind: str          # path | text | choice | multi | integer | integer_or_empty | decimal | switch | source
    group: str; minimum: Optional[float]; maximum: Optional[float]; step: Optional[float]
    choices: Tuple[Tuple[str, str], ...]   # (value, label)
    default: Any; modes: Tuple[str, ...]   # processing modes the field applies in; () = all
FIELDS: Tuple[FieldSpec, ...]
def number_accepted(key: str, text: str) -> Tuple[bool, Optional[float], Optional[str]]: ...  # ok, value, sentence
@dataclass(frozen=True)
class FieldView: key; label; help; tooltip; kind; value_text; options; minimum; maximum; step; enabled; note
@dataclass(frozen=True)
class ConfigurationView:
    version: str; groups: Tuple[Tuple[str, Tuple[FieldView, ...]], ...]
    derived_results_folder: str; run_pinned: bool; pinned_note: Optional[str]
    offline: bool; source_name: str
def gather_configuration(*, config, status, samples, version) -> ConfigurationView: ...
def path_feedback(key: str, text: str, config) -> Optional[str]: ...
```

- [ ] **Step 1: Record the oracle, then write the failing tests.**
  - **Oracle first.** Record Dash's form values, help, tooltips, bounds, options, the mode-aware states and the path feedback sentences for the default and a populated configuration, from the current Dash code. Commit it on its own.
  - **Tests:**
    - `test_the_registry_is_the_dash_forms_fields` (45 fields, same keys and widgets);
    - `test_the_view_states_what_dash_shows` (the oracle, except the corrections);
    - `test_every_number_grammar_case` (Review Focus 4; the case file is written from these cases);
    - `test_c1_the_minimum_reads_default_is_the_configured_one`;
    - `test_c3_a_repository_url_source_round_trips`;
    - `test_c7_the_update_interval_tooltip_names_no_removed_field`;
    - `test_c11_the_port_help_says_when_it_applies`;
    - `test_the_negative_control_options_union_samples_and_saved_values`;
    - `test_mode_aware_fields_follow_the_processing_mode`;
    - `test_path_feedback_sentences_are_dashs`;
    - `test_the_module_imports_no_web_framework`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Dash's words move into the registry, and the Dash form reads its labels and help from it (one definition).
- [ ] **Step 4:** run with `tests/test_config_field_registry.py tests/test_config_tab*.py tests/test_config_range_validation.py tests/test_api_fixtures.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commits `test(configuration): Dash's form recorded as an oracle` and `feat(viewmodels): one field registry and the configuration view`.

---

### Task 3: The parser

**Files:**
- Create `viewmodels/configuration_apply.py` and `tests/test_viewmodels_configuration_apply.py`.
- Modify `app/tabs/config_tab_helpers.py`: `build_config_from_form` becomes a mapping of widget values onto `parse_config_values`, with no second validator. Also modify `core/config/parameter_mapping.py` (C2) and `core/workflow/github_branches.py` (C4).

**Interfaces:**

```python
@dataclass(frozen=True)
class ConfigRefusal:
    title: str; message: str; level: str; fields: Mapping[str, str]
def parse_config_values(values: Mapping[str, Any], current: Mapping[str, Any]) -> Tuple[Optional[dict], Optional[ConfigRefusal]]: ...
def apply_notice(config, pinned: bool) -> Tuple[str, str, str]: ...   # title, message, level (Dash's toasts)
```

- [ ] **Step 1: Write the failing tests:**
  - `test_parse_states_what_dashs_apply_states` (every sentence of `build_config_from_form`, with C8's label names);
  - `test_c8_every_field_is_bounded_and_nothing_raises` (non-numeric port, assembly values, the maxima);
  - `test_c2_assembly_zero` (the ruling from nanometanf's schema, which this test documents);
  - `test_c4_the_branch_fallback_is_master_and_dev`;
  - `test_the_results_folder_is_derived_and_paths_normalised`;
  - `test_unedited_keys_round_trip` (the keys no field edits, digest section 1.2);
  - `test_dash_apply_uses_the_parser` (the parser is patched to record, and Dash's Apply calls it).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Read nanometanf's `nextflow_schema.json` for the assembly parameters (repository `../nanometanf` or the pinned checkout the readiness check names), decide C2, and state the ruling in the report.
- [ ] **Step 4:** run with the Task 2 set plus `tests/test_parameter_mapping*.py`, then the code-size gate.
- [ ] **Step 5:** commit `feat(viewmodels): one parser for Apply; every field bounded and named by its label`.

---

### Task 4: The configuration service

**Files:**
- Create `api/config_service.py` and `tests/test_config_service.py`.
- Delete `api/session.py` and move every reader to the service: the routes listed in digest section 4, the hub's `_read_inputs`, the run-control planning, and `api/server.py`'s wiring. `tests/test_api_session.py` is replaced by the service's tests. That deletion is named here, and each test it held keeps an equivalent.

**Interfaces:**

```python
class ConfigService:
    def __init__(self, boot_config, *, backend=None, on_change=None, configs_dir_for=None) -> None: ...
    @property
    def version(self) -> str: ...                                   # "<boot id>-<n>"
    def config(self) -> dict: ...                                   # a copy
    def effective_config(self, status) -> dict: ...                 # 4a's running-run rule
    def results_dir(self, status) -> Optional[str]: ...
    def apply(self, values, expected_version) -> ServiceResult: ...
    def reset(self, expected_version) -> ServiceResult: ...
    def presets(self) -> Tuple[Tuple[str, str], ...]: ...           # (name, date)
    def save_preset(self, name) -> ServiceResult: ...
    def load_preset(self, name, expected_version) -> ServiceResult: ...
    def delete_preset(self, name) -> ServiceResult: ...
    def set_offline(self, flag) -> ServiceResult: ...
    def adopt_launch(self, config) -> None: ...                     # 4a R8, kept
    def view_folder(self, path) -> ServiceResult: ...               # ruling 7
@dataclass(frozen=True)
class ServiceResult: ok: bool; config: dict; version: str; notice: Optional[Tuple[str, str, str]]; refusal: Optional[ConfigRefusal]; stale: bool
```

- [ ] **Step 1: Write the failing tests:**
  - `test_a_stale_version_is_refused_and_changes_nothing` (Review Focus 1);
  - `test_a_mid_run_apply_pins_the_launched_folders` (Review Focus 2, pinned from `backend.config`);
  - `test_loading_a_preset_keeps_this_sessions_identity` (Review Focus 3, C5);
  - `test_c6_save_sanitises_and_never_touches_the_live_configuration`;
  - `test_c9_reset_keeps_the_viewed_folder_derived`;
  - `test_the_version_never_repeats_across_a_restart`;
  - `test_each_operation_persists_as_dash_did` (`last-session.yaml` for apply, reset and offline only);
  - `test_on_change_is_called_once_outside_the_lock`;
  - `test_concurrent_applies_serialise`;
  - `test_offline_calls_init_offline_mode_once`;
  - equivalents of every `tests/test_api_session.py` case.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_state_hub.py tests/test_api_*.py tests/test_server_composition.py tests/test_readiness_service.py tests/test_run_control_dual_rendering.py -o addopts=""`, then the full suite, then the code-size and per-poll gates.
- [ ] **Step 5:** commit `feat(api): the configuration service; the last-writer-wins session ends`.

---

### Task 5: The configuration routes

**Files:**
- Create `api/configuration.py`, `api/models/configuration.py` and `tests/test_api_configuration.py`.
- Modify `api/app.py` and `api/hub.py` (`config.changed` data gains `version`), plus the schema, types and fixtures (`configuration.*`, `config_presets.*`).

- [ ] **Step 1: Write the failing tests:**
  - one per route and status code;
  - `test_the_configuration_is_not_readable_from_another_machine` (Review Focus 5, all four loopback-only GET routes);
  - `test_the_folder_listing_is_bounded_and_lists_directories_only` (hidden left out, at most 500, a file or unreadable path answered with a sentence);
  - `test_open_results_is_refused_during_a_run` (C13);
  - `test_run_status_carries_the_offline_mode`;
  - `test_every_write_route_takes_the_guard` (4a's fence, extended);
  - `test_a_malformed_body_is_a_refusal_never_422`;
  - `test_an_unknown_preset_is_404_and_reads_no_file`;
  - `test_the_routes_answer_within_200_ms`;
  - `test_routes_add_nothing_to_the_tick`;
  - `test_config_changed_carries_the_version`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; regenerate the schema, types and fixtures.
- [ ] **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_write_guard.py tests/test_state_hub.py -o addopts=""`, run `npm --prefix frontend run check:api`, then the code-size gate.
- [ ] **Step 5:** commit `feat(api): configuration routes, loopback-only reads, versioned writes`.

---

### Task 6: Dash writes and reads through the service

**Files:**
- Create `tests/test_configuration_dual_rendering.py`.
- Modify:
  - `app/tabs/config_tab.py` (Apply, Reset, Load, Save and Delete call the service; a stale version shows the service's sentence as Dash's "Validation Error"-style toast, on one toast channel);
  - `app/callbacks/status.py` (`derive_results_dir` writes nothing);
  - `startup.py` (the two hydration callbacks are removed; a `config-version` Store and a follow callback replace them);
  - `interval_offline.py` (the toggle calls `set_offline`);
  - `navigation.py` (Open Results calls `view_folder`);
  - `start_stop.py` (C10: planning from the service);
  - `app/callbacks/readiness.py` (C12);
  - `app/assets/sse_client.js` (`config.changed` writes the tab's `config-version` Store, with no `sse-tick` bump).

- [ ] **Step 1: Write the failing tests:**
  - `test_dash_states_what_the_api_states` (the view against Dash's form for the oracle configurations);
  - `test_the_corrections_reach_dash` (C1 to C12);
  - `test_no_dash_callback_writes_the_configuration_except_through_the_service` (a source scan plus call recording);
  - `test_a_dash_tab_follows_a_change_made_elsewhere`;
  - `test_dash_start_plans_from_the_service` (C10);
  - `test_dash_controls_refuse_a_page_from_another_machine` (C14: every control callback with a non-loopback `remote_addr` refuses and changes nothing; a loopback peer is unaffected);
  - `test_the_readiness_gate_submits_the_services_configuration` (C12);
  - `test_an_open_dash_form_marks_its_draft_stale_on_a_new_version` (the dirty baseline moves; the draft is kept and marked).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Ids, Outputs, Inputs and gates are kept, except for the removed hydration callbacks and the added `config-version` Store, both named here. Existing tests are unedited except patch targets of moved names and tests of removed code, each listed. `tests/test_tab_gating.py`, `tests/test_readiness_spawn_gate.py` and `tests/test_background_callback_contract.py` pass.
- [ ] **Step 4:** run the full suite, the code-size and per-poll gates, and the smoke-test skill's check of the Configuration tab (Apply, Reset, Load, Save, Delete; no callback exception; clean console).
- [ ] **Step 5:** commit `feat(configuration): Dash writes and follows the configuration service`.

---

### Task 7: The Configuration page: the form and Apply

**Files:**
- Create `frontend/src/configuration/` (`ConfigurationPage.tsx`, `FieldGroup.tsx`, `Field.tsx`, `numbers.ts`, `words.ts`, `configuration.css`, tests).
- Modify `Navigation.tsx`, `router.tsx`, `api/client.ts`, `keys.ts`, `queries.ts`, `events.ts` and `frontend/scripts/check-bundle-size.mjs` (the route's 25 kB budget).

- [ ] **Step 1: Write the failing tests:**
  - "every field renders Python's label, help and bounds" (sentinel);
  - "numbers are checked with the shared grammar before Apply" (the case file);
  - "a refused Apply shows each field's sentence beside it";
  - "Apply sends the version the page edited";
  - "a stale answer shows the current values and the stale sentence";
  - "config.changed with a newer version marks the draft as based on an older configuration";
  - "mode-aware fields follow Python's enabled state";
  - "a path field shows Python's feedback after a pause in typing";
  - "the folder dialog lists Python's directories and writes the chosen path into the field";
  - "the run-pinned note is shown during a run";
  - "a button that sent a request is disabled until the answer".
  - Browser: the page loads in both schemes, passes axe, makes no external request, and stays within the DOM budget.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the frontend gates, `tests/test_frontend_words_match_dash.py`, `tests/test_frontend_contract.py`, the e2e suite and the code-size gate.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): the Configuration page and Apply`.

---

### Task 8: Reset, presets and the offline switch on the page

**Files:** Create `frontend/src/configuration/PresetDialogs.tsx`, `ResetDialog.tsx` and `frontend/src/run/OfflineSwitch.tsx` with tests; modify `ConfigurationPage.tsx`, `words.ts` and `frontend/src/shell/AppShell.tsx`.

- [ ] **Step 1: Write the failing tests:**
  - "Reset asks with Dash's words and sends the version";
  - "the preset list shows names and dates, never paths";
  - "Save refuses a name with Python's sentence";
  - "Load sends the version and replaces the form with the answer";
  - "Delete is not offered for the last session";
  - "the offline switch in the header shows the mode from the run status and Python's notice when changed".
  - Browser: the dialogs pass axe, in both schemes.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the frontend gates and the e2e suite.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): reset, presets and the offline switch`.

---

### Task 9: Browser tests at the exit criterion

**Files:** Create `tests/e2e/test_v2_configuration.py`; modify `tests/e2e/conftest.py`, adding a configuration server on 4a's run-control harness. Existing fixtures are unchanged.

- [ ] **Step 1: Write the failing tests:**
  - `test_configure_and_start_from_v2_alone` (Apply an input folder, a database and a run name on `/v2`, then Start; the fake workflow's launched configuration carries them);
  - `test_concurrent_applies_from_dash_and_v2` (Review Focus 1);
  - `test_a_dash_apply_reaches_an_open_v2_page_within_3_s`;
  - `test_a_v2_apply_reaches_a_dash_tab`;
  - `test_a_mid_run_apply_from_v2` (Review Focus 2);
  - `test_configuration_dom_budget`;
  - axe and no external requests, with each dialog open.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the e2e suite twice and the frontend gates.
- [ ] **Step 5:** commit `test(e2e): configure and start from /v2 alone`.

---

### Task 10: Documentation, the completed checklist, measurements

**Files:**
- Modify `docs/parity/configuration.md` (`state: complete`), `docs/api-reference.md`, `docs/developer-guide.md` (adding a configuration field: the registry, a grammar and a case), `frontend/README.md`, `CLAUDE.md` and `CHANGELOG.md`.
- Create `docs/audit/react-configuration-phase4b-2026-12-02.md`.
- Correct CLAUDE.md where it describes `ActiveSession`, the hydration callbacks and the "Config form" lists, which are now one registry, and the round-4 paragraph that calls the real-time timeout a wall-clock timer: nanometanf (`subworkflows/local/realtime_monitoring/main.nf:482-517`, checked 2026-12-02) stops after `realtime_timeout_minutes` without a new file plus the grace period, which is what the form's help says.

- [ ] **Step 1:** settle every open row, with tests. `tests/test_parity_checklists.py` passes with the page complete.
- [ ] **Step 2:** write the note in the sections of 4a's note:
  - the budgets;
  - the corrections;
  - the defects found;
  - the rulings;
  - the open questions;
  - the known limits: the watchlist and Kraken2 download writes of `last-session.yaml`; Dash's POST from a network page; no folder browser in React.
- [ ] **Step 3:** update CLAUDE.md, section "API and state hub", with the rules and their tests. Update the test count.
- [ ] **Step 4:** run every gate as in 4a's Task 10, and record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Configuration checklist complete` and `docs: one configuration on the server; the Configuration page`.

---

## Open questions for the project owner

Answered on 2026-12-02 (adopted as rulings; those marked are recommendations pending the owner's final confirmation):

- A folder browser is wanted (ruling 6).
- Open Results stays one shared choice and is refused during a run (ruling 7, C13; recommendation).
- The real-time timeout is an inactivity timer in nanometanf (checked in its source); the help text stands and CLAUDE.md is corrected (Task 10).
- The offline switch goes in the React header (ruling 8).
- Carried from 4a (recommendations): the four answers of 2026-12-01 are confirmed; Dash's controls refuse a page from another machine (ruling 9, C14); the machine's own names are accepted under a wildcard bind.

No question is open.
