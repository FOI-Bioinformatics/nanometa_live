# React Migration Phase 4d: Watchlist (design)

Date: 2026-12-03. Programme spec: `docs/superpowers/specs/2026-11-26-react-migration.md`
(Phase 4: "Controls and forms ... Watchlist"). Builds on plan 4a (jobs, write guard),
4b (configuration service, the C14 refusal) and 4c (cancellable jobs). Phase 4 order
confirmed by the project owner on 2026-12-03: 4c Export, 4d Watchlist, 4e Preparation and
Deployment, 4f on-demand validation with Acknowledge and Dismiss.

## Intent

An operator can set up and change what is screened for from the React interface, without
opening Dash, and what they set up is still there after the program restarts. Every
change to the watchlist, from Dash's Watchlist tab, the Organisms stars or `/v2`, goes
through one owner, so two pages never disagree about what is watched.

## What exists (inventory of 2026-12-03)

- **Dash's Watchlist tab** (`app/tabs/watchlist_tab.py`, 26 callbacks, 13 that change
  something; layout `app/layouts/watchlist_layout.py`, merged with Preparation in
  `watchlist_preparation_layout.py`): a stats line; nine quick-start buttons (built-in
  lists on and off); the Monitored Pathogens table (search, 25 rows per page, per-row
  Edit, Validate, Enable/Disable, a validated badge opening API details, mapping and
  genome/BLAST icons, Enable All and Disable All); the edit dialog (common name, organism
  type, threat, BSL, alert threshold, enabled, annotation, notes); Verify Taxonomy IDs
  with an NCBI/GTDB choice (background job); the Watchlist Files accordion (per-list
  switch, lazily rendered entries with their own switches, delete for custom lists,
  Import YAML with a replace offer, Download as YAML); Add custom species with an
  NCBI/GTDB lookup (background job).
- **Other writers**: the Organisms tab's stars (`main_tab.py:523-645`) toggle an entry or
  add a custom entry; `cli/report.py` enables lists in its own process.
- **State today** (the defect this plan removes): the `WatchlistManager` singleton holds
  the live watchlist. What survives a restart is only each entry's on/off
  (`<project state>/watchlist_toggle_state.yaml`) and imported list files. The lists
  switched on, custom species, edits and verification results are lost: boot never reads
  `last-session.yaml`, and the edit dialog, Add custom species, Enable/Disable All, the
  row toggle, import and delete do not even write it. The edit dialog never sets
  `user_override`, so an edited built-in entry is not recorded anywhere. The
  configuration service holds the boot configuration's `watchlist` block and never
  updates it; readiness "Watchlist Files" reads that stale block (4b ruling 17).
- **Readers**: the verdict, alerts, Organisms, Taxonomy, Validation, notices, the export
  (`WatchlistInput.from_manager`), readiness, the run-start gate and Start's parameters
  (`parameter_mapping`, through `get_active_entries`) all read the singleton in the main
  process; Dash background workers read `watchlist-entries-snapshot` or
  `export-request`; the hub publishes `config.changed` when
  `watchlist_signature()` moves.
- **No API route** lists, edits or imports the watchlist.

## Goals

1. **The watchlist survives a restart** (owner, 2026-12-03, option B). One watchlist state
   file records which lists are on, each entry's on/off, custom species, the fields an
   operator edited on any entry, and verification results. It is read at startup and
   written by every change, from either interface.
2. **One owner of changes** (owner, 2026-12-03, approach 1). A watchlist service, plain
   Python beside the manager, is the only code that changes the watchlist. Dash's tab,
   the Organisms stars, the CLI and the new API routes call it. A fence test fails when
   any other module calls a manager mutator.
3. **A Watchlist page at `/v2/watchlist`** with everything Dash's tab offers except the
   Preparation actions (genome download, BLAST build, Scan Database: plan 4e): the stats,
   the quick-start lists, the entry table, the edit dialog, Verify Taxonomy IDs, Add
   custom species with lookup, Import YAML (with the replace offer), delete a custom list,
   Download as YAML.
4. **Both interfaces state the same watchlist.** A change made in one shows in the other
   within one event, and the verdict, readiness and Start read the same live watchlist.
5. **A deployment bundle keeps carrying the watchlist** (today it carries the tab's
   watchlist block and the toggle file; 4d must not take that away). Export puts the
   state file in the bundle in place of the toggle file; import restores it through a
   service operation, so the live watchlist follows the import as it does today
   (`finalize_import`). The rest of Deployment is plan 4e.

## Non-goals

- Genome download and delete, BLAST database builds, Scan Database and the profile
  override (plan 4e). The table shows the mapping status and genome/BLAST presence as
  read-only facts, and the missing-index notice as a sentence.
- Changing how matching, the verdict or the alert thresholds work.
- A new watchlist file format: imported and downloaded files stay v2.0 YAML
  (`build_watchlist_yaml`).

## Anti-goals (a failure even if it works)

- A watched organism that stops being screened without the operator having switched it
  off: through a restart, a failed save, a corrupt state file or a change in another tab.
- A change that the page reports as made but that is only in memory and is lost at the
  next restart.
- Two tabs that undo each other (a "flip" applied twice).
- Start launching with a different watchlist from the one the verdict screens.
- A page from another computer changing the watchlist (C14).
- A 129-entry watchlist that slows either interface (the large-watchlist invariants in
  CLAUDE.md stay).

## Constraints

- Write routes take `require_write`, answer within 200 ms, never 422 or 500; network work
  (verification, lookup) and imports are jobs. Nothing added to a hub tick.
- Words decided once in Python and sent as data; React's fixed words reproduce Dash and
  cite it (`words.ts` fence). Modest scientific language.
- No new Python or npm dependency (an upload is sent as the request body, not
  multipart, so `python-multipart` is not needed).
- Dash imports the service, so it imports no pydantic (`core/watchlist/`, not `api/`).
- No back-compat shim (project preference): see decision 2 for the old toggle file.

## Decisions (owner)

- The watchlist survives a restart: option B (2026-12-03).
- A separate watchlist service owns every change: approach 1 (2026-12-03).
- Two instances on one project keep each other's changes: option B (2026-12-03). See
  decision 2b.

## Decisions (mine, for the owner to check)

1. **The service** (`core/watchlist/service.py`, `WatchlistService`, installed once per
   process on both servers like the configuration service). It holds an operation lock
   (serialises changes and their file write) and a version (`"<boot id>-<n>"`, moved by
   every change). Readers never wait on the lock. `on_change` (hub wake) runs once per
   change, outside the lock.
2. **The state file** `<project state>/watchlist_state.yaml` (beside today's toggle file,
   same project resolution, `NanometaPaths`). It holds: a schema version; the enabled list
   ids; the disabled entries; custom entries in full; per-entry overrides of edited
   fields; verification results. It is written atomically (temporary file, fsync, rename)
   on every change, and the file it replaces is kept as `watchlist_state.yaml.previous`.
   - **An entry is identified by what it is, not by load order.** The manager's
     `manager_key` (`_identity_key`) depends on which entry of a fork pair loaded first
     and moves when a list is switched off and on, so it is never written to the file or
     used in a URL. The file and the routes name an entry by a stable id derived from
     (list id or `custom`, NCBI taxid, `db_taxid`, name), the triple the existing override
     format already resolves (`resolve_entry_key`); the service maps it to the current
     `manager_key` under its lock. A stable id that no longer resolves (its list file was
     removed) is kept in the file and stated, never applied to another entry.
   - **First start of a project** (no state file): the configuration's `watchlist` block
     seeds it, as boot does today, and it is written at once.
   - **Later starts**: the state file is used and the configuration's `watchlist` block is
     ignored; the startup log says which one was used.
   - **The old `watchlist_toggle_state.yaml` is not read** (no shim). An entry an operator
     had switched off comes back switched on after the upgrade: the safe direction
     (screened, not silently dropped). The release note says so; the file is left on disk.
   - **A state file that cannot be read** (corrupt, wrong schema) is moved aside
     (`watchlist_state.yaml.unreadable-<stamp>`) and the `.previous` copy is used; only if
     that cannot be read either does the configuration's block seed a new one (which may
     switch every list off). Either way both interfaces state what happened, and which
     copy is in use, until the operator dismisses it (Dash a toast, as
     `surface_toggle_restore_warning` does; React a notice on the page), and an empty
     watchlist after a recovery is stated as such, never silently.
2b. **Several processes share one state file without losing changes** (owner, option B).
   Every change takes an exclusive OS file lock on the project's state file
   (`fcntl.flock` on a lock file beside it), re-reads the file, applies only that one
   change to what it read, writes it atomically, then loads the result into this
   process's manager. So a change made by another instance on the same project is kept,
   and this instance takes it on at its own next change. It also takes it on when the
   file changed since it last read it: the service compares the file's (mtime_ns, size,
   inode) on each `GET /watchlist` and on Dash's Watchlist tab render, and reloads when
   it moved (one `stat`, never in a hub tick). Between those moments an instance may
   screen with the other's older choice; the page says the watchlist is shared by the
   instances on this project when it has seen another writer. The lock is held only for
   the read, change and write, never across network work (verification and lookup apply
   their result as one change at the end).
3. **Every operation states its result, never a flip.** `set_list_enabled(list_id, on)`,
   `set_entries_enabled(keys, on)` (one write for Enable All, Disable All and the
   per-entry switches), `update_entry(key, fields, opened)`, `add_custom(entry)`,
   `remove_custom(key)`, `import_list(...)` (the worker's result applied), `delete_list(id)`,
   `apply_verification(results)`. Toggles take no version: applying "on" twice is "on".
4. **An edit is refused if the entry changed since the dialog opened.** `update_entry`
   receives the field values the dialog opened with; if the entry's current values differ,
   it refuses with a sentence and the current values, and nothing changes (the 4b stale
   rule, per entry rather than per configuration).
5. **A change that cannot be saved is not made.** If the state file write fails (full or
   read-only disk), the manager is left as it was and the operation answers with a sentence
   naming the cause (exception type; the path only on loopback-only answers). Anti-goal:
   a change kept in memory only.
6. **Remove a custom species** is added, in both interfaces. Today a custom species can be
   added and only switched off; once it persists, a mistaken addition would stay for ever.
   Built-in and imported entries cannot be removed (switched off only).
7. **The configuration service holds no watchlist.** Its configuration drops the
   `watchlist` key at boot and at every operation (Apply, Reset, Load, `use_database`,
   `adopt_import`). A preset saved after this plan carries no watchlist; a preset loaded
   with a `watchlist` block has it ignored, and Load's notice says so. `last-session.yaml`
   no longer carries a watchlist block (`_save_last_session` and the watchlist part of
   `autosave_session_config` go). Dash's `app-config` Store carries no watchlist block;
   background workers read the state file (a worker loads the manager from it through the
   service's loader, not from `app-config`) or the existing snapshot Stores.
8. **Readiness and Start read the live watchlist.** Readiness "Watchlist Files" and the
   start gate ask the service (closes 4b ruling 17); `parameter_mapping` keeps reading the
   singleton, which the service loaded at boot, so Start, the verdict and the page agree.
   The page states that validation targets are fixed at Start (as the Configuration
   page's `RUN_PINNED_NOTE` already says the watchlist acts at once on screening).
8b. **The report command does not persist.** `nanometa-report` enables lists for its own
   run in its own process; it uses the service in a read-only mode that loads the state
   file and never writes it, so a report cannot overwrite the GUI's watchlist.
9. **Events.** No new event type. The hub's `config.changed` already fires on a change of
   `watchlist_signature()` (active entries only); it is extended to fire on a change of the
   service's version, so an edit of a switched-off entry, a verification result or a list
   delete also reaches open pages. Its data gains `watchlist_version`.
10. **Routes** (all under `/api/v1`):
    - `GET /watchlist`: stats, the lists (built-in in quick-start order, then custom, each
      with its on/off and entry count, invalid files stated), one page of entries (query
      `q`, `page`, page size 25, filter by on/off), the service version, any unreadable-
      state notice. Readable from another computer, like the data pages.
    - `GET /watchlist/lists/{list_id}/entries`: the entries of one list (the accordion).
    - `GET /watchlist/download.yaml`: the active entries as v2.0 YAML (Dash's Download).
    - Guarded writes: `PUT /watchlist/lists/{list_id}` `{enabled}`,
      `PUT /watchlist/entries/enabled` `{keys, enabled}`, `PUT /watchlist/entries/{key}`
      `{fields, opened}`, `POST /watchlist/custom`, `DELETE /watchlist/custom/{key}`,
      `DELETE /watchlist/lists/{list_id}` (custom lists only),
      `POST /watchlist/imports?name=` (the YAML as the request body, at most 5 MB; a job:
      validate, stage, collision answer with a replace offer, copy, apply),
      `POST /watchlist/verify` `{scope: all|keys, databases}` (a cancellable job),
      `POST /watchlist/lookup` `{name, databases}` (a job; it reaches the network from
      this machine, so only this machine may start it).
11. **Dash keeps its layout and wording**; each of its 13 changing callbacks and the two
    Organisms star callbacks becomes a call to the service plus its existing C14 refusal
    and toast. The three layout ids with no callback (`watchlist-file-view` "View in main
    table", `watchlist-nested-edit`, `watchlist-row-mapping` as a control) are removed or
    made plain text: a control must do something.
12. **Corrections both interfaces take:** an edit is saved (it was lost); an edited
    built-in entry is recorded as an override and its YAML download carries the edit; the
    search matches category as its placeholder says; Enable All and Disable All, the row
    toggle, import and delete reach every open page (some reached only their own tab).
    Verify keeps Dash's rule of checking every entry (on or off) for scope "all".

## Approaches considered

- **A separate watchlist service (chosen, owner).** One owner and one write path, as 4b;
  watchlist clicks do not move the configuration's version.
- *The watchlist inside the configuration service.* Rejected: every star click or toggle
  would move the configuration version and make a half-edited Configuration draft stale,
  and it would break 4b's rule that boot never reads the saved session.
- *The manager saves itself, thin routes.* Rejected: saving, events and the C14 refusal
  spread over every mutator of a 2,400-line class, and each Dash callback still wired by
  hand, which is how today's gaps arose.

## What is left to the builder

Exact model, field and function names; the state file's YAML layout within decision 2;
how the manager is loaded from the state file (a loader in the service, or the manager's
`load_config` fed a block built from the file); the React page layout (sections in Dash's
order, Mantine components as the Configuration page, the edit dialog and the lookup as
modals); where the YAML download and the stats are built (`viewmodels/watchlist.py` is
expected); the parity checklist `docs/parity/watchlist.md` (every Dash watchlist control:
ported, ported with correction, not ported with its reason); browser tests at the exit
(a change in `/v2` seen in Dash and back; a restart keeps lists, custom species, edits and
verification; a LAN peer refused; an import with a replace; Verify with Cancel; the
129-entry list within the DOM and payload budgets); the audit note and CLAUDE.md "Known
limits of Phase 4d".
