# React Migration Phase 4f: Deployment (design)

Date: 2026-12-09. Programme spec: `docs/superpowers/specs/2026-11-26-react-migration.md`
(Phase 4: "Controls and forms ... Preparation, Deployment"). Builds on plan 4a (jobs,
write guard), 4b (configuration service, C14 refusal, the folder browser), 4c
(cancellable jobs, path-free outcomes with a loopback detail route), 4d (the watchlist
service, `adopt_state_file`) and 4e (the preparation lock, `after_preparation`, the
archive mode of the folder browser). Order (owner, 2026-12-04): 4e Preparation, **4f
Deployment**, 4g on-demand validation with Acknowledge and Dismiss.

## Intent

An operator can move a prepared installation to another computer from the React
interface alone: export a bundle on the build machine, check the copy on the field
machine, and import it there, with the running application taking the imported
configuration, watchlist and mappings at once. This is what Phase 4's exit asks ("a run
can be configured, started, stopped, continued and exported from `/v2` alone") and what
the Phase 5 rehearsal on the air-gapped rig will use. What the page reports is true: a
bundle that may be incomplete never reads as complete, and a file that is not a finished
bundle never carries a bundle's name.

## What exists (inventory of 2026-12-09)

- **Dash's Deployment tab** (`app/layouts/deployment_layout.py`, sections built in
  `app/layouts/preparation_layout.py`, callbacks in `app/tabs/preparation_tab.py` and
  `app/tabs/preparation_helpers.py`):
  - **Deploy Offline wizard** (`_create_deploy_wizard_card`, `build_wizard_stores`,
    stores `wizard-step-state`, `wizard-step-state-relay`, `wizard-cancel-request`;
    callbacks `update_wizard_display`, `request_wizard_step`, `run_wizard_step`,
    `relay_wizard_step_state`, the Run All worker around `_run_wizard_steps`;
    `_execute_wizard_step`, `_WIZARD_STEP_NAMES`, `_wizard_status`,
    `_wizard_running_alert`; the `wizard-cancel-btn` row of `CANCEL_GATES`;
    `wizard-run-all-request` in the request-gate list). Eight steps: watchlist check,
    verify database, index and mappings, genomes, BLAST databases, taxonomy cache,
    readiness, export.
  - **Export Bundle card**: folder (native picker), file name (default
    `mobile_lab_bundle.tar.gz`), engine (conda, docker, singularity, with a platform
    banner per engine), conda pre-warm, target platform for container pulls. Worker
    `export_bundle`: `_export_preflight` (folder exists and is writable, estimated size
    against free space at the folder and in the staging temp folder),
    `_container_export_preflight` (a local nanometanf checkout for docker, singularity
    or pre-warm; a responding Docker daemon), then a readiness check for the SELECTED
    engine; critical failures block, warnings reveal "I understand the bundle is
    incomplete" and Export Incomplete Bundle (`force_export_bundle`). The result is
    green, or amber listing `ExportResult.warnings`.
  - **Import Bundle card**: bundle path and Kraken2 database path (native pickers), a
    force checkbox, Import (worker `import_bundle_worker`: free-space preflight at
    three times the bundle size, `BundleManager.import_bundle`), and the main-process
    `finalize_import`: `_init_offline_mode(True)`, `_adopt_bundle_watchlist`
    (`service.adopt_state_file`), `_adopt_bundle_mappings`,
    `ConfigService.adopt_import`. A database-hash mismatch offers "Regenerate mappings
    for this database" (`regenerate_mappings`, which already runs the stages
    `verify_db`, `build_index`, `generate_mappings` under the lock).
  - **Verify Bundle (dry run)**: `BundleManager.verify_bundle`, read-only, rendered by
    `_render_verify_result`.
- **Engine** (`core/workflow/bundle_manager.py`): `export_bundle(output_path, config,
  ..., progress_cb)` stages everything in a temporary folder and writes the tar.gz
  directly to `output_path`; it has a progress callback (whose exceptions it swallows)
  and no cancel; pre-warm and container pulls run child processes with timeouts of up
  to 3,600 s. `verify_bundle` extracts into a temporary folder and runs
  `_verify_extracted_bundle`. `import_bundle(bundle_path, kraken_db_path,
  nanometa_home, force)` extracts, verifies, then copies into the installation; no
  progress, no cancel.
- **Command line** (`cli/prepare.py`): `deploy` (Run All plus export, takes the
  preparation lock as `cli`), `export`, `verify`, `import`.
- **Defects and gaps found:**
  - D1: export writes the archive under its final name; a cancelled, killed or failed
    export leaves a truncated file named like a bundle (Dash's Cancel kills the
    worker, so this happens today).
  - D2: an existing file of the same name is overwritten without a word.
  - D3: export and import do not take the preparation lock, although export reads and
    import writes the genome cache, the BLAST databases and the mappings.
  - D4: export cannot be cancelled except by killing the worker (D1), and a killed
    worker can leave a `docker pull` or a Nextflow pre-warm running.
  - D5: import has no progress and no cancel; killed during its copy it leaves the
    installation half-written.
  - D6: the wizard's eight steps repeat the Preparation stages and the export, with a
    second set of words and a second Cancel.

## Goals

1. **A Deployment page at `/v2/deployment`** with three actions, Export, Verify and
   Import, each with its options, its progress, its Cancel where safe (decision 4) and
   its outcome stated in Python's words.
2. **Server jobs in the app's process** (the owner's choice for 4e, carried here):
   `bundle_export`, `bundle_verify`, `bundle_import`. An import's adoption (offline
   mode, configuration, watchlist, mappings, genome metadata, readiness) runs at the
   job's end in the app's process, so the running application is the imported one at
   once, with no finalize step.
3. **The Deploy Offline wizard is removed from Dash** (owner, 2026-12-09) and not built
   in `/v2`. Its guidance is the Preparation page's Run All followed by Export.
4. **Corrections both interfaces take:** D1, D2, D3 (decisions 3, 5, 6), the refusal
   during an analysis (decision 14) and the interrupted-import marker (decision 15).
   D4 and D5 are corrected for `/v2` (cooperative cancel that ends the child process;
   progress, cancel before copying); Dash keeps its workers, which gain the lock, and
   its Cancel still ends the worker process, which can leave a child process running
   (a stated Dash limit until Phase 6).
5. **Both interfaces state the same installation**: an import made in either reaches an
   open page of the other (the configuration follow of 4b, the watchlist follow of 4d,
   the preparation follow of 4e already carry it).

## Non-goals

- Changing what a bundle holds, its manifest, its checks, path rebasing, conda
  relocation or container naming (the invariants under "Offline Deployment" in
  `CLAUDE.md` stay as they are).
- Shipping the Kraken2 database in a bundle.
- A file picker on the operator's desktop: `/v2` uses the folder browser of plan 4b.
- Removing `nanometa-prepare deploy` (the scripted route; it is not part of either
  interface).

## Anti-goals (a failure even if it works)

- A file with the bundle's name that is not a complete bundle, after a cancel, a crash,
  a full disk or a failed step.
- A bundle the export knew to be incomplete shown as complete, in either interface.
- An import cancelled or failed partway that leaves the installation half-written
  while the page says nothing about it.
- An export or import running while a preparation writes the same genome cache or
  mappings, from Dash, `/v2`, two tabs or the command line.
- A page from another computer starting or cancelling an export, verify or import, or
  reading a path of this machine (C14, 4c's path rule).
- An export whose readiness warnings the operator did not see, carried out as if
  accepted.
- A Deployment page that slows the other pages: nothing added to a hub tick.

## Constraints

- Write routes take `require_write`, answer within 200 ms, never 422 or 500; long work
  is a job (`api/jobs.py`). Reads follow the data-page rules; anything naming a path of
  this machine is loopback-only (`require_local_read`, as `/config/folders` and
  `GET /exports/{id}`); job outcomes name no path (4c ruling 7).
- Words decided once in Python and sent as data; React's fixed words reproduce Dash and
  cite it (`words.ts` fence). Modest scientific language.
- No new Python or npm dependency.
- Dash and the command line import the engine and anything the jobs share with them, so
  those import no pydantic and nothing from `api/`. The adoption helpers
  (`_adopt_bundle_watchlist`, `_adopt_bundle_mappings`) move out of
  `app/tabs/preparation_tab.py` into a module both can import.
- No back-compat shim.
- POSIX only for the lock (`fcntl`), as the preparation lock already is.

## Decisions (owner)

- Deployment on `/v2` is Export, Verify and Import (4e design, decision 12; 2026-12-04).
- The Deploy Offline wizard is dropped from both `/v2` and Dash (2026-12-09).
- Server jobs in the app's process (4e, option 1; "continue as recommended",
  2026-12-09).

## Decisions (mine, for the owner to check)

1. **Jobs.** Kinds `bundle_export` (cancellable), `bundle_verify` (cancellable) and
   `bundle_import` (cancellable until its copy starts, decision 4). One deployment job
   at a time (`busy`, as 4c's export). Export and import also take the preparation lock
   (decision 3); verify writes only to a temporary folder and takes none.
2. **Export needs the operator to have seen its warnings.** The export runs, in order:
   the preflights (folder, name, free space at the folder and the staging folder,
   container prerequisites), then the readiness check for the selected engine.
   Critical failures refuse the export with their rows. Warnings end the request with
   the warnings listed (a state such as `needs_confirmation`, before any bundle work);
   the operator's "Export anyway" sends the names of the warnings shown, and a check
   that now finds a warning not in that list answers with the new list and exports
   nothing (the pattern of 4e's Delete All count). A check with no warnings exports at
   once. The readiness rows a remote page could read name no path (4e's reduction of a
   path-bearing reason to the check's name).
3. **The preparation lock covers export and import** (D3), as holder `v2`, `dash` or
   `cli` with `what` "Export bundle" or "Import bundle". A busy lock refuses at once
   with `busy_sentence`. Dash's export, force export and import workers and the
   command line's `export` and `import` take it too. The lock is not held across the
   readiness check of decision 2 (it is short and reads only).
4. **Cancel.**
   - Export: checked between steps (staging, each container pull, pre-warm scenario,
     checksumming, archive writing in chunks of entries); a running child process
     (`docker pull`, `docker save`, `apptainer pull`, the Nextflow pre-warm) is ended
     (terminate, then kill after a grace period) when Cancel arrives. Nothing is left
     under the bundle's name (decision 5); the staging folder is removed as today.
   - Verify: checked between extraction and the checks; nothing outside a temporary
     folder is written.
   - Import: cancellable while extracting and verifying; from the first write into the
     installation it runs to the end, and the page says so ("Copying into this
     installation; this step cannot be cancelled."). A Cancel accepted after that point
     is answered with that sentence and the import completes.
   Dash's Cancel keeps ending its worker process; with decision 5 that leaves no file
   under the bundle's name, a child process it had started may keep running (D4 stays
   a Dash limit, stated in the known limits), and a killed import is stated by the
   marker of decision 15 (Dash is retired in Phase 6).
5. **A bundle is written under a temporary name and renamed when complete** (D1), in
   `BundleManager.export_bundle`, so the command line and Dash take it: the archive is
   written as `.<name>.<random>.partial` in the destination folder, fsynced, and
   renamed over the final name only after `tarfile` closed it without error. A failure
   or cancel removes the partial file. Leftover `.partial` files older than a day in a
   destination are not swept (the folder is the operator's; the page states the file
   name it would have written).
6. **An existing bundle is not replaced unless asked** (D2): a destination file that
   exists is refused with `exists` and a sentence naming the file; the request may set
   `replace`, and the page offers it (the pattern of 4d's watchlist import). Dash's
   export takes the same refusal and gains a "Replace the existing file" checkbox.
7. **Paths.** The export folder and the Kraken2 database folder are chosen with the
   folder browser of plan 4b; the bundle file with its archive mode, limited for this
   page to `.tar.gz` and `.tgz` (an import of `.zip` or `.tar` is refused by
   `import_bundle` already). A file name is a plain name ending `.tar.gz` (no separator,
   no leading dot); folders must be absolute. Defaults: folder `~/Downloads` when it
   exists, else the home folder; file name `mobile_lab_bundle.tar.gz`; Kraken2 database
   the configuration's `kraken_db`.
8. **Outcomes.** A job outcome names no path: export "Bundle written (N MB, engine X)"
   or "Bundle written with N warnings; it may be incomplete" or the failure's type;
   verify "Safe to import", "Importable, with N warnings" or "Would not import: N
   problems"; import "Imported" or "Imported with N items to act on" or "Not imported".
   A loopback route (`require_local_read`, as `GET /exports/{id}`) returns the detail:
   the bundle path and size, every warning, blocker and action item, the restart note
   with the `--config` path, and the adoption sentences (watchlist, mappings,
   configuration refusal). The page shows the detail when it is read on this machine,
   and the short outcome elsewhere.
9. **Import adoption, in the job, in this order:** offline mode on
   (`_init_offline_mode(True)`), the watchlist (`adopt_state_file`), the mappings
   (`_adopt_bundle_mappings`), the configuration (`ConfigService.adopt_import`, whose
   refusal is stated), then `after_preparation(config)` and a readiness resubmit, as
   4e's jobs do. A database-hash mismatch is an action item whose link opens the
   Preparation page's "Build taxonomy index" and "Generate taxid mappings" stages (no
   separate button on `/v2`; Dash keeps its "Regenerate mappings for this database").
10. **Import preflight**: bundle exists and is a regular file, Kraken2 path given and a
    folder, free space at the installation of three times the bundle size (Dash's rule)
    before the job starts; `force` is a checkbox with Dash's words.
11. **The page.** Three sections (Export, Verify a bundle, Import a bundle) with Dash's
    words, the engine choice with its platform note decided in Python (the
    `adapt_platform_banner` text, computed for this machine), pre-warm shown for conda
    only, target platform for docker and singularity only, the estimated size of the
    bundle for the chosen options (computed on request, memoised on the inputs of
    `estimate_bundle_size`; the builder measures it at 129 genomes and sets a budget),
    and the one running deployment job taken up from `GET /jobs` when the page opens
    (as 4c, 4d, 4e). A Deployment link in the navigation.
12. **Events.** No new event type. A deployment job's `job.done` makes the Deployment
    page read its view again; an import's also marks the Preparation, Watchlist and
    Configuration pages stale (`PAGE_CHANGING_KINDS`), and the configuration service's
    `config.changed` reaches every page.
13. **The wizard goes** (owner): the card, its stores, its five callbacks, the
    `CANCEL_GATES` and request-gate entries, `_execute_wizard_step` and its helpers,
    the R7 re-entrancy note in `preparation_runs.py` if nothing else needs re-entrancy
    (the builder checks), `tests/test_wizard_run_all.py`,
    `tests/test_wizard_ready_claim.py` and the wizard cases in other test files, and
    the mentions in `docs/OPERATOR_GUIDE.md`, `docs/known-untested-surface.md`,
    `CLAUDE.md` and the Deployment tab's description. The remote-refusal fence and the
    background-callback contract fence lose the wizard's entries. The welcome modal's
    navigation "wizard" (`app/callbacks/navigation.py`) is a different thing and stays.
14. **No import during an analysis** (builder check, my call, the D13 precedent of
    4e). An import overwrites genomes, BLAST databases, the conda cache, the pipeline
    source, plugins and container images in place and then switches the configuration;
    it is refused, in `/v2`, Dash and the command line, while a run is active or
    starting or an on-demand validation runs (`delete_refusal`'s reading of the
    backend status and of `on_demand_validation_running`), with a `running` refusal
    naming what runs. The job checks again when it takes the lock. Export and verify
    are allowed during an analysis: they read the installation and write elsewhere
    (a pre-warm or a container pull competes for CPU and network, which the page
    states before an export starts during a run).
15. **An interrupted import is stated, not silent** (builder check, my call). Before
    its first write into the installation the import writes a marker
    `<data_dir>/.bundle-import-in-progress.json` (bundle file name, start time, holder;
    atomic write) and removes it after its last write. A marker found by anyone else
    means an import stopped partway (server stopped, crash, Dash's Cancel): the
    Deployment page states it with the remedy ("import the bundle again"), and the
    readiness checklist gains a CRITICAL row "Bundle Import" until a later import
    completes. The server does not wait for a copy at shutdown (the job manager's 5 s
    stays); the marker is what tells the operator.
16. **An import records what it brought** (builder check, my call). When the bundle
    carried the index and mappings for the configured database's hash (no mismatch),
    the import writes the `build_index` and `generate_mappings` records under the
    preparation lock with level `done` and the sentence "Imported from a bundle built
    on <date>." Their files are present, so "Not run" would be false, and the records
    file moving is what makes an open Dash Preparation tab's follow gate give its
    mapping Stores the collection in use (the 4e limit of a change that writes no
    record does not apply). On a mismatch no record is written and the action item of
    decision 9 stands.

## Approaches considered

- **Server jobs in the app's process (chosen).** Progress, a cooperative Cancel that
  also ends the running child process, and the import's adoption in the app itself;
  needs `BundleManager` to take a cancel check and to write the archive atomically.
- **Dash's background workers driven from the API.** Ruled out as in 4e: the API can
  neither follow nor cancel them, and the import's adoption would still need a
  main-process finalize.
- **`nanometa-prepare export` / `import` as a child process per job.** Cancel kills the
  process (D1 and D5 as today, unless the engine is changed anyway), progress parsed
  from output, and every singleton reloaded after an import.

## What is left to the builder

- Route paths, model names and the page layout within the sections above.
- How `export_bundle` and `import_bundle` take the cancel check and progress (a
  callable argument, as 4e's `cancelled`), and how a running child process is ended;
  where the adoption helpers move.
- Whether the readiness check of decision 2 runs inside the job or in a short request
  of its own, within the 200 ms rule.
- The budgets: route answer times, the view's payload, the size estimate's time at
  129 genomes (measure, then set them as in earlier plans).
- Which tests cover the wizard and how they are removed or rewritten, with nothing
  else unmapped removed.
