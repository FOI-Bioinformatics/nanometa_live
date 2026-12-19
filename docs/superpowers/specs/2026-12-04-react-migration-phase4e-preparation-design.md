# React Migration Phase 4e: Preparation (design)

Date: 2026-12-04. Programme spec: `docs/superpowers/specs/2026-11-26-react-migration.md`
(Phase 4: "Controls and forms ... Preparation, Deployment"). Builds on plan 4a (jobs, write
guard), 4b (configuration service, C14 refusal, the folder browser), 4c (cancellable jobs)
and 4d (the watchlist service). Order changed by the project owner on 2026-12-04:
**4e Preparation, 4f Deployment (bundle export, verify, import), 4g on-demand validation
with Acknowledge and Dismiss.**

## Intent

An operator can prepare a machine for analysis from the React interface alone: check what
is missing, build the database index and the taxid mappings, fetch and index the reference
genomes of the watched organisms, and see that it worked. The Kraken2 database itself is
prepared in advance, outside the application (owner, 2026-12-04: the download was
removed). What a stage reports is true: a stage that partly failed never reads as done.

## What exists (inventory of 2026-12-04)

Full inventory, 53 controls: the session scratchpad `prep-deploy-inventory.md` (to be
copied into the plan's workspace). In short:

- **Dash's Watchlist & Preparation tab**, lower half (`app/tabs/preparation_tab.py`,
  `app/layouts/preparation_layout.py`): the readiness checklist with "Check Everything"
  and Fix links; **Run Preparation** (`MobileLabPreparer.prepare()`, eight stages in
  one background worker: verify database, build index, generate mappings, download
  genomes, build BLAST databases, cache taxonomy names, check tools, readiness); an
  **Advanced** accordion repeating parts of that as separate cards: Scan Database (index
  and mappings again, with the profile override and the coverage warnings), Reference
  Genomes (stats, missing list capped at 20, downloaded list, Download Missing, one-row
  download, Build Search Index, delete one, Remove All, a Test Download of *E. coli*,
  tool presence) and Import Genomes (folder, archive, map unrecognised files to taxids).
- **Dash's Deployment tab** has a second, separate eight-step wizard over the same engine
  (plan 4f).
- **Every slow action is a Dash background job** (a separate process): Cancel kills the
  process, which can leave a partial file; progress is last-value-wins; results reach the
  app's own singletons only through main-process finalize callbacks, or not at all.
- **Defects found** (inventory section 8; F1, F3 and F9 were fixed on 2026-12-04 before
  this plan, with the download's removal): F4 two taxid conventions for genomes (the tab
  counts by database taxid first, the engine and the one-row download fetch by the entry
  taxid); F5 preparation fetches genomes for switched-off organisms; F6 Remove All counts
  and deletes every genome in the cache while the list shows only switched-on organisms;
  F7 wizard and stage results green after failures; F11 the Cancel inputs are not
  refused for a page from another computer; F13 the Run Preparation card describes four
  of its eight stages; F14 genome counts do not follow a scan or a database switch.
- **Already done**: the app's mapping collection follows the mapping file
  (`load_live_mappings`, 2026-12-04); `/run/readiness` serves the readiness service's
  result; the Configuration page has a loopback-only folder browser (`/config/folders`).

## Goals

1. **A Preparation page at `/v2/preparation`** that holds one Prepare sequence (owner,
   2026-12-04): the eight stages in order, each with its last result, a Run for one stage
   and Run All (with "Skip what is already done"). Beside it, what the stages produce:
   the database profile with its override and the coverage warnings, the reference
   genomes (counts, missing and present lists, download one, delete one, delete all) and
   Import Genomes. The readiness checklist sits at the top, with Check Everything.
2. **Server jobs in the app's process** (owner, 2026-12-04, option 1). Every long action
   is a job of the job manager (`api/jobs.py`) with progress and a Cancel that takes
   effect between items. Because the job runs in the app's process, its result is the
   app's at once: the mapping collection, the database profile, the genome manager.
3. **One engine, one set of words.** `MobileLabPreparer` gets one public entry point per
   stage. `/v2`, Dash's Run Preparation and Advanced cards, and the command line call
   it, and each stage returns a result whose level (done, done with warnings, failed,
   skipped, cancelled) and sentence are decided in Python. Both interfaces show them.
4. **Corrections both interfaces take:** F4, F5, F6, F7 (the stage results), F11, F13,
   F14 (see decision 9).
5. **Both interfaces state the same preparation.** A change made through either reaches
   an open page of the other within one event or one polling tick.

## Non-goals

- Downloading a Kraken2 database (removed by the owner).
- Bundle export, verify and import, and Dash's Deploy Offline wizard (plan 4f).
- Changing how genomes are chosen (GTDB representative for bacteria and archaea, NCBI
  RefSeq otherwise), how BLAST databases are built, or how mapping matches.
- A file picker on the operator's desktop: `/v2` uses the folder browser of plan 4b.

## Anti-goals (a failure even if it works)

- A stage that partly failed (genomes that could not be fetched, indexes that could not
  be built) shown as done, in either interface.
- A cancelled job that keeps writing, or that leaves a file a reader takes as complete
  (a truncated FASTA, a half-built BLAST database, a half-written mapping file).
- Two preparations writing one genome cache or one mappings folder at the same time,
  whether started from Dash, `/v2`, two tabs or the command line.
- A page from another computer starting, cancelling or deleting anything (C14).
- Genomes fetched for organisms that are switched off, or counted under a different
  taxid from the one they were fetched under.
- A Preparation page that slows the other pages: nothing added to a hub tick; at 129
  watched organisms the page reads in bounded time.

## Constraints

- Write routes take `require_write`, answer within 200 ms, never 422 or 500; long work is
  a job (`api/jobs.py`), cancellable. Reads follow the data-page rules (one snapshot,
  error state, nothing added to a hub tick) and name no server path when readable from
  another computer; anything that names a path is loopback-only, as `/config/folders`.
- Words decided once in Python and sent as data; React's fixed words reproduce Dash and
  cite it (`words.ts` fence). Modest scientific language.
- No new Python or npm dependency.
- Dash imports the engine and anything it calls, so those import no pydantic and nothing
  from `api/` (move `load_live_mappings` out of `app/callbacks/startup.py` into a core
  module both can import).
- No back-compat shim.

## Decisions (owner)

- The Kraken2 database download is removed; databases are prepared in advance
  (2026-12-04, done before this plan).
- Scan Database must reach the running app (2026-12-04, done before this plan).
- `/v2` has one Prepare sequence, not a separate wizard (2026-12-04).
- Server jobs in the app's process (2026-12-04, option 1).
- Order: 4e Preparation, 4f Deployment, 4g on-demand validation with Acknowledge and
  Dismiss (2026-12-04).

## Decisions (mine, for the owner to check)

1. **The stages are the controls.** Scan Database is the stages "Build taxonomy index"
   and "Generate taxid mappings" run again; Download Missing is "Download reference
   genomes"; Build Search Index is "Build BLAST databases". `/v2` has no Advanced
   accordion: one Run per stage. What "again" means differs by stage, because some
   work is an hour of network time:
   - Verify database, Build taxonomy index, Generate taxid mappings, Cache taxonomy
     names, Check tools and Readiness: a stage run alone always redoes its work (as
     Scan Database does today); Run All skips the index, the mappings and the taxonomy
     cache when "Skip what is already done" is ticked (Dash's default, on).
   - Download reference genomes: fetches only the genomes that are missing, never one
     that is present, whether run alone or in Run All, ticked or not. A present genome
     is replaced only by deleting it first.
   - Build BLAST databases: builds only the missing databases, and retries ones whose
     earlier build failed (`build_missing_blast_dbs_detailed(retry=True)`), never
     rebuilds a complete one.
   Dash keeps its layout, and its Advanced cards call the same stage entry points.
2. **Stage results are records.** Each stage run returns `{stage, level, sentence,
   details, counts, finished_at}`; level is one of done, warnings, failed, skipped,
   cancelled. Download Genomes is "warnings" when any genome could not be fetched and
   names how many and which; Build BLAST databases the same. The last result of each
   stage is written, under the lock of decision 3, to
   `<project state>/preparation_results.json` (atomic replace), by whichever process
   ran it (a `/v2` job, a Dash worker, `nanometa-prepare deploy`), so both interfaces
   read the same last results, also after a restart. A stage never run reads "not run"
   next to what is on disk (index present, N of M genomes present). Verify database and
   Build index failing stop Run All, as today.
3. **One preparation at a time, across processes and projects.** Every preparation run
   takes an exclusive `fcntl.flock` on `<data_dir>/preparation.lock` for its duration.
   The lock is the installation's, not a project's, because the genome cache, the BLAST
   databases and the taxonomy snapshot are shared by every project of the installation
   (a lock per project would let two instances on different projects write one genome
   cache). It is taken by `/v2` jobs, Dash's background workers (Run Preparation, Scan
   Database, Download Missing, one-row download, Build Search Index, imports,
   Regenerate mappings, the Deploy Offline wizard's preparation steps) and
   `nanometa-prepare deploy`. A second start is refused at once with a sentence naming
   what is running and where (this page, Dash, the command line), never queued. Deletes
   take the lock too. Read routes never take it.

   Dash keeps its background workers (Dash is retired in Phase 6; moving its actions to
   the server's jobs would also need a job manager under the old server, which has
   none). Its workers call the same public stage entry points, take the same lock and
   write the same records; their Cancel still ends the process, so they are the one
   path where an item can be interrupted mid-write, and decision 4's write-then-rename
   is what keeps that harmless.
4. **Cancel is cooperative.** The engine checks for cancellation between items: between
   stages, between genomes, between BLAST builds, between imported files. Genomes are
   fetched up to three at a time: Cancel lets the fetches in progress finish (or time
   out) and starts no new one; the job states how many were fetched before it stopped.
   Every file is written under a temporary name in its own folder and renamed when
   complete (genome FASTA, BLAST database files as a set, mapping and index files), so
   an interrupted item leaves nothing a reader takes as complete; the builder confirms
   which writers already do this and changes the others.
5. **Jobs.** Kinds `preparation` (one stage or Run All; cancellable), `genome_download`
   (one organism; cancellable), `genome_import` (folder, archive or mapped files;
   cancellable between files), `profile_override` is not a job (it is instant). At most
   one job of these kinds at a time (decision 3). A job outcome names no path (as 4c):
   the details a loopback route returns may.
6. **Routes** (all under `/api/v1`; names are the builder's, the set is not):
   - Reads, readable from another computer, no paths: the Preparation view (stages with
     their last results, database profile and override, coverage warnings, genome counts,
     the missing list in full with a page size of 25, the present list paged the same,
     tool presence, offline mode, what is running).
   - Writes, `require_write`: run one stage or all; download one genome; delete one
     genome; delete all genomes (the request carries the count the confirmation showed,
     and a different count is refused with the new count, so nothing is deleted that
     the operator did not see); import genomes from a folder or an archive path;
     import mapped files; save or clear the profile override; Check Everything
     (submits the readiness service with this configuration, as Dash's button).
   - The import paths are chosen with the plan 4b folder browser (loopback-only); an
     archive is a file, so the browser gains a file mode limited to `.tar.gz`, `.tgz`,
     `.tar` and `.zip`.
7. **Offline mode.** Genome downloads are refused in offline mode with Dash's sentence,
   before any job starts; the stage result says what was not fetched and that the bundle
   must carry it.
8. **What is not carried to `/v2`.** The Test Download of *E. coli* (it leaves a real
   genome in the cache as a side effect; the tools stage and the readiness network rows
   answer the same question without one) and the per-row Validate of the Watchlist page
   (plan 4d already). Dash keeps its Test Download.
9. **Corrections** (both interfaces unless stated):
   - F4: one rule names an organism's genome: `_genome_taxid_for_entry` (database taxid
     first) for counting, fetching, the one-row download and deleting.
   - F5: genomes and BLAST databases, their counts and their lists cover the switched-on
     watchlist only. The taxid mappings keep covering EVERY watchlist entry, switched on
     or off: an organism switched on later must already have its mapping, because on a
     GTDB or flextaxd database the grafted select agents are found through it (the safe
     direction).
   - F6: Delete All states what it deletes: every genome in the cache, with the number
     that belong to no switched-on organism named separately; Dash's dialog says the
     same.
   - F7: every stage result follows decision 2; Dash's Run Preparation banner and its
     Advanced cards render the record's level and sentence.
   - F11: Dash's Cancel controls refuse a page from another computer (C14).
   - F13: the Prepare sequence lists all eight stages by their names.
   - F14: genome counts and the watchlist's In Database and Genome/BLAST columns follow
     a finished preparation job, a scan and a database switch (closes the plan 4d limit
     for the Watchlist page).
10. **Events.** No new event type unless the builder finds one necessary: a `/v2` job's
    `job.done` invalidates the Preparation view and the Watchlist view; a change made in
    Dash reaches `/v2` within one event or the page's polling, and a change made in `/v2`
    reaches an open Dash tab on its polling tick. Nothing is added to a hub tick.
11. **The readiness checklist** on `/v2` renders `/run/readiness` (rows, levels,
    messages), with each failed row's Fix link pointing at the stage or section that
    addresses it; the Kraken2 Database row links to the Configuration page, as Dash's
    prerequisite alert now does.
12. **Dash's Deploy Offline wizard keeps its layout** in this plan; plan 4f decides its
    fate with the Deployment page. Its preparation steps and the import's Regenerate
    mappings stop calling the engine's private `_run_*` methods: they call the stage
    entry points, take the lock and show the stage records (so F7 is corrected in the
    wizard too: no green after a failed download).
13. **Deleting genomes during an analysis is refused.** Delete one and Delete all are
    refused, in both interfaces, while a run is active or starting or an on-demand
    validation is running: both read genomes and BLAST databases from the cache, and a
    delete would break them partway. The refusal names what is running.

## Approaches considered

- **Server jobs in the app's process (chosen by the owner).** Progress and a cooperative
  Cancel; results land in the app's singletons; needs the engine reworked into stage
  entry points with cancellation checks.
- **`nanometa-prepare` as a child process.** Cancel kills the process (partial files as
  today), progress parsed from output, and every singleton reloaded after each run.
- **Starting Dash's background workers from the API.** Ruled out: those workers live in
  Dash's job store and processes, which the API can neither follow nor cancel cleanly.

## What is left to the builder

- Route paths, model names, the page's layout within the sections above, and how the
  stage records are shaped beyond the fields of decision 2.
- Whether the engine's stage entry points live in `MobileLabPreparer` or a new module
  beside it, and where `load_live_mappings` moves.
- How a Dash-made change reaches `/v2` (decision 10), within the stated bounds.
- The memo and payload budgets of the Preparation view at 129 watched organisms
  (measure, then set them as in earlier plans).
