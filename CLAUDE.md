# CLAUDE.md

Developer guidance for **Nanometa Live v2.0**, a real-time visualization dashboard for Oxford Nanopore sequencing analysis.

## Architecture

```
Input FASTQ -> nanometanf Pipeline -> Output Files -> Data Loaders -> Dash Callbacks -> Visualizations
                     ^                    |
              BackendManager <-- Status Polling (5s)
                     |
              NextflowManager

Output Files -> StateHub (one thread) -> /api/v1 (HTTP + event stream) -> browser
                     |                                    |
              gather_verdict                  sse_client.js -> sse-tick -> Dash callbacks
              gather_alert_panel              frontend/ (React, /v2) -> query refetch
```

Top-level layout:

```
nanometa_live/
├── api/         # FastAPI app, state hub, event stream, /v2 file route, pydantic models
├── app/         # Dash app: app.py, callbacks.py, components/, layouts/, tabs/, utils/
├── core/
│   ├── config/      # Config loading, parameter mapping, built-in watchlist YAMLs
│   ├── parsers/     # PAF coverage parser, BLAST validation parser
│   ├── taxonomy/    # Kraken2 DB indexer, NCBI/GTDB API, taxid mapping
│   ├── utils/       # Data loaders, sample detector, genome manager, alert engine
│   ├── watchlist/   # Watchlist loader, manager (singleton), taxonomy matcher
│   └── workflow/    # Backend, Nextflow, bundle, on-demand validator, readiness
├── viewmodels/  # What Dash renders and the API serialises: verdict, run, alerts, readiness
├── web/         # dist/ = the built React interface (git-ignored, shipped in the wheel)
└── docs/        # Active docs at top; archive/ for historical
frontend/        # React source (repository root); see frontend/README.md
```

Loader package: import directly from the leaf module that owns the symbol
(`classification_loaders`, `qc_loaders`, `validation_loaders`,
`canonical_loaders`, `loader_utils`).

### Processing Modes

| Mode | Use Case |
|------|----------|
| Batch | One-time processing of existing FASTQ; samplesheet generated, runs to completion |
| Real-time | Continuous monitoring via Nextflow `watchPath`; incremental Kraken2, cumulative reports refreshed on interval |

**A backlog is classified first-chunk-first, across all barcodes.** In batch
mode nanometanf splits each sample into geometrically growing chunks
(`batch_first_chunk_files`, `batch_chunk_growth`) and orders the chunks by
index across samples (`lib/BatchChunkPlanner.groovy`), so every barcode has a
preliminary report after one round; each chunk is a batch downstream (per-batch
report, cumulative report, `meta.batch_id`), the same tree a real-time run
writes. `pipeline_info/batch_chunk_plan.json` is the contract the dashboard
reads (`app/utils/batch_progress.py`) to say which barcodes are preliminary;
three callbacks ask per tick, so the helper memoises on the plan's and each
sample's `batch_reports/` directory mtime (`clear_batch_progress_memo`, wired
into both reset paths). The header counts complete, in-progress and pending
barcodes and does NOT use the word "preliminary" -- the verdict clause counts
barcodes not yet complete and the selector badge counts one barcode's chunks,
so a shared word there put two different numbers on one screen.
The final cumulative report equals the unchunked result (verified read for
read with `scripts/ttfr_analyse.py compare` on the 2026-09-06, 2026-09-07 and
2026-09-09 harness runs, `"equal": true` across all 12 samples every time;
`tests/batch_chunking_structure.nf.test` pins the plan-file contract). A
classifier task reserves `kraken2_task_memory_gb` (GUI-sized: 4 GB when the
database is under 60% of RAM and memory mapping is on) on its first attempt,
so forks run in parallel on laptop RAM; the preload and the no-mmap retry keep
the full size. Measured 2026-09-06 (baseline) -> 2026-09-07 (chunked,
per-chunk QC) -> 2026-09-09 (chunked, per-sample QC after nanometanf
`8a6286c`) on 12 barcodes x 20 files, this machine (11 CPUs, 18 GB): light
corpus (500 reads/file) all-first-report 154.7 s -> 440.4 s -> 160.6 s, spread
40.2 s -> 40.2 s -> 92.3 s; heavy corpus (4000 reads/file, the MinKNOW-scale
proxy) all-first-report 208.6 s -> 461.7 s -> 86.9 s, spread 86.2 s ->
407.4 s -> 42.2 s -- acceptance criterion A (heavy corpus, <180 s / <90 s) is
now MET (synthetic barcodes are identical; the spread measures scheduling
only). Classifier concurrency holds at 2 exactly as Task 5's CPU-cap math
predicts (`floor(11/4)` on this host) throughout; chunk order works at the
single-barcode level in every round (a heavy-corpus barcode's first chunk
reported at 44.7 s in the 2026-09-09 run). The 2026-09-07 regression was
`QC_ANALYSIS` running `NANOPLOT`/`FASTQC` once per CHUNK instead of once per
sample (invocations rose 12 -> 57-60 at an unchanged ~14-16 s each, each
reserving 4 CPUs); nanometanf `8a6286c` fixed it by grouping every chunk's
reads back to one NanoPlot/FastQC invocation per sample (12 -> 12, confirmed
in both re-measured corpora) and dropping NanoPlot's CPU reservation from 4
to 2 (`conf/modules.config`, `withName: 'NANOPLOT'`, `cpus`). See
`docs/audit/time-to-first-result-2026-09-06.md` ("After Task 9" section) for
the harness evidence. `batch_chunking` reaches the pipeline only in batch mode;
real-time's per-file chunking is unchanged (each arriving file is still its
own batch, not grouped into growing chunks -- a candidate for a later plan,
argued from this round's real-time numbers in the audit doc). Do not
reintroduce a per-sample `.collect()` before the classifier, and do not send
`max_concurrent_batches` (advisory only, retired).

**A chunk's meta carries no launch time (2026-12-13; do not regress).**
nanometanf stamped every batch-mode chunk with `batch_time` from `new
Date()`, which changed every task hash, so a Continue (`-resume`) re-ran the
whole run (1 of its first 55 tasks cached on the Phase 5 rehearsal), and the chopper
counts and seqkit batch stats it published under the new stamp sat beside
the previous launch's, which the QC loaders sum (reads before filtering
208,838 against 104,419 for one barcode). nanometanf now names a chunk by
`batch_id` alone (`tests/batch_chunking_structure.nf.test`); a `-stub`
launch pair cached 24 of 25 tasks (MultiQC re-runs by design). Real time
keeps its stamp. A batch run's "files processed" is the files of the chunks
whose per-batch report is on disk, with the planner's chunk sizes
(`BatchProgress.files_processed`, `BackendManager._files_processed`); the
pipeline's own figure comes from real-time snapshots and read 0 for every
batch run. Without a plan it is None and no count is stated
(`tests/test_batch_files_processed.py`). A batch run stopped after every
barcode was classified reads "run stopped after every barcode was
classified - confirmation testing and later steps may be incomplete", not
"counts are partial" (`classified_before_stop`, in the verdict and the
report; `tests/test_stop_after_classification.py`).

### Sample Handling

| Mode | Input Structure |
|------|-----------------|
| `by_barcode` | `barcode01/`, `barcode02/` subdirs (multiplexed) |
| `single_sample` | Flat directory, all files = one sample |
| `per_file` | Flat directory, each file = one sample |

## Development

### Running locally

```bash
# Visualization only (no pipeline)
python -m nanometa_live.app --main_dir /path/to/results --port 8050

# Full mode with config
python -m nanometa_live.app --config config.yaml

# Debug
DASH_DEBUG=true python -m nanometa_live.app --main_dir /path/to/results
```

### Packaging

Metadata lives in `pyproject.toml` (PEP 621); there is no `setup.py`. Version
and dependencies stay dynamic (`nanometa_live.__version__` and
`requirements.txt`) so each has one place to edit. Console scripts:
`nanometa-live`, `nanometa-prepare`, `nanometa-report`.

`nanometa_live_env.yml` includes Nextflow (`>=26.10.8`) — without it the
environment yields a working dashboard and a pipeline that fails the moment
Start Analysis is pressed. It must carry EVERY runtime requirement at the
same floor as `requirements.txt` (`tests/test_env_yml_covers_requirements.py`
is the fence): it is the documented offline install route, and six missing
packages once left a field machine with an app that failed at import and a
`pip install` that reached for PyPI (field audit 2026-10-28, H6). A GUI
Start gives each run its own `NXF_HOME` under the results folder; the
get.nextflow.io launcher keeps its runtime jar under
`$NXF_HOME/framework/<ver>/` and downloads it when absent, which
`NXF_OFFLINE` does not stop, so `_build_nextflow_env` seeds the fresh home
by symlinking `framework/` and `capsule/` from `~/.nextflow`
(`_seed_nextflow_home`), and the doctor's "Nextflow runtime cache" row says
whether that cache exists. The bioconda launcher ships its jar and needs
neither. `nanometa-prepare doctor` is the config-free
post-install check (Python, Nextflow + floor, conda, container runtimes, data
dirs); `nanometa-prepare check --config` is the run-specific one. Every CLI
subcommand except `verify` calls `NanometaPaths.ensure_dirs()` before
dispatch, so a never-launched install no longer reports CRITICAL failures
whose real cause is "the GUI was never started".

### Adding a new tab

Layout in `app/layouts/`, callbacks in `app/tabs/`, wire both in `app/app.py`.
Full walkthrough: [`docs/developer-guide.md`](docs/developer-guide.md).

### Key Stores

| Store ID | Purpose |
|----------|---------|
| `app-config` | This tab's copy of the configuration service's configuration; it never carries a watchlist (plan 4d): the layout's initial value is the boot configuration without its `watchlist` key (`config_follow.tab_copy`), as is `saved-config-snapshot` |
| `config-version` | `{version, edit_version, running, digest}` of the copy; the follow compares it with the service, and the form's draft is dated with `edit_version` |
| `config-announced` | Written by `sse_client.js` on `config.changed`; makes the follow read the service |
| `backend-status` | Pipeline status (running, stage, processes) |
| `selected-sample` | Currently selected sample name |
| `available-samples` | List of detected samples |
| `validation-data-store` | Validation results (BLAST/minimap2) |
| `taxmap-collection` | Kraken2 taxid mapping data |
| `watchlist-tab-state` | `{last_update, version}`: the Watchlist tab's render trigger, written by every change with the watchlist service's version that change produced (`watchlist_follow.tab_state`) |
| `watchlist-version-seen` | The watchlist service version this tab last rendered; `follow_watchlist_service` compares it with the service |
| `watchlist-follow-check` | A `dcc.Interval` (600 ms, one shot) the follow arms; at its fire `render_watchlist_followed` renders a change made elsewhere |
| `watchlist-entries-snapshot` | Watchlist entries hydrated from main process for background workers |
| `sample-selector-signature` | The sample-selector signature this tab last rendered; the selector rebuilds its options only when it differs |
| `analyze-error-toasted` | The analysis error text this tab last toasted; cleared when the run leaves the error state |
| `job-announced` | Written by `sse_client.js` on `job.done` (no `sse-tick` bump); makes the preparation follow gate check at once instead of at the next polling tick (plan 4e, R15) |
| `preparation-seen` | `{records, genomes, busy}`: the stamps of the records file and the genome metadata file this tab last followed, and the busy sentence it shows; `follow_preparation_elsewhere` compares the files with it and is the only writer of the stamps (a render keeps them) |
| `preparation-finished` | Written by a Dash preparation worker when it ends (`announce_finished`); `follow_finished_preparation` then runs `after_preparation` in the main process and bumps `genome-download-complete` |
| `prep-cancel-request`, `taxmap-rescan-cancel-request`, `genome-download-cancel-request`, `blast-build-cancel-request` | The `cancel=` inputs of the preparation workers; a main-process gate (`CANCEL_GATES`) writes them only for a page on this machine, so a Cancel from another computer reaches no worker (F11) |
| `acknowledge-request`, `acknowledge-answered` | The entry, folder and reads of the pressed Acknowledge, written by `acknowledge_client.js` in the browser and the server callback's only Input; and its answer. A request without an answer is sent again only together with the next click, if that comes within 60 s; nothing is resent by itself (plan 4g) |
| `acknowledgements-seen`, `acknowledgements-announced`, `alert-panel-dir` | The stamp of the acknowledgement log this tab last followed (one `os.stat` per tick); written by `sse_client.js` on `alerts.acknowledged`; the results folder the drawn alert cards belong to |
| `on-demand-validation-request` | `{id, asked_at, target, chosen, config, taxids_are_ncbi}`, the only Input of the validation worker; `id` becomes the validation lock's token. It has no `data` in the layout (see "No Store starts a worker") |
| `on-demand-validation-target`, `-mine`, `-finished`, `-shown`, `-left` | What the on-demand dialog was opened for, the validation this page started, its outcome, the one the dialog names, and whether the dialog was left while it ran; the Interval `on-demand-validation-follow` (2 s) reads the lock |

**Background callback isolation:** Dash `DiskcacheManager` runs background callbacks
in a separate OS process, so Python singletons (e.g. `WatchlistManager`) are empty there.
Share state via a `dcc.Store` populated in a main-process callback and read via `State`.
Concretely: any background callback that needs the watchlist MUST take
`State("watchlist-entries-snapshot", "data")` and use it instead of
`get_watchlist_manager()`. The readiness checker is one such case —
`update_readiness_state` (`app/callbacks/readiness.py`) passes the snapshot into
`ReadinessChecker.check_readiness(..., watchlist_entries=...)`; without it the
worker's empty singleton makes every watchlist check report "not enabled". The
snapshot carries `enabled` per entry (set in `watchlist_entries_snapshot`,
`core/watchlist/snapshot.py`, which the Store's callback
`hydrate_watchlist_entries_snapshot` and the readiness service both call) so
the checks can filter to the active set. A worker that loads the watchlist
itself calls `ensure_manager_loaded(config)` (`core/watchlist/service.py`,
plan 4d), which boots a read-only service on the project's state file: it
never writes or moves the file, and reads a `watchlist` block from the
configuration it is handed only when the project has no state file
(`app-config` never carries one)
(`tests/test_watchlist_live_readers.py::test_a_worker_reads_the_state_file_not_app_config`,
`::test_a_worker_never_moves_an_unreadable_state_file`). The taxid mapping collection is a
singleton too, so the database profile (`taxids_are_ncbi`,
`generates_gtdb_variants`) read in a worker is the no-profile default
whatever database is loaded: the Organisms worker `update_main_results`
takes the main process's flags from the `main-results-due` Store, which its
main-process gate writes from `loaded_database_flags()`, and passes them as
`profile=` to `gather_organisms`. Read in the worker, they made a watched
card disagree with the verdict (final review of plan 3b, C1). The gate
bumps the Store on an otherwise idle tick when the flags differ from the
ones in its last value, so a profile that changes after the first build
(mappings loaded after it, a Scan Database, an override) reaches a quiet
page too (`test_a_profile_change_alone_reaches_an_idle_organisms_page`).

**No Store starts a worker when the page loads (ruling R28 of plan 4g; do
not regress).** A `dcc.Store` whose layout gives it `data`, `data=None`
included, writes `data` when it mounts, and so fires every callback that
takes it as an Input, whatever `prevent_initial_call` says. Six Stores with
`data=None` started background workers on every page load, and through one of
them the "Validating Entries" dialog opened by itself (plan 4e's unexplained
observation). A Store that is the Input of a background callback therefore has
no `data` and memory storage, and the callback has `prevent_initial_call`.
Two jobs are meant to run at a page load and are listed with their reason
(`check_internet_on_startup`, `populate_pipeline_branch_options`). Fence:
`tests/test_no_worker_at_page_load.py`; in a browser
`tests/e2e/test_dash_page_load.py::test_opening_a_dash_page_starts_only_the_read_only_workers`.

**A background job's request carries a value of its own.**
`remote_gate.register_request_gate` adds `request_id` (uuid4) to every
request, and the on-demand request its `id`: Dash names a job by its Inputs'
values, so two freshly loaded pages that sent equal requests shared one job
(`tests/test_on_demand_dash_pages.py::test_requests_of_freshly_loaded_pages_name_different_jobs`).

**Update cadence and session writes.** A single global
`dcc.Interval(id='update-interval')` drives all polling: 10 s while a
run is active (`update_interval_seconds`), backing off to 60 s when
nothing is running (`idle_update_interval_seconds`). The adaptive
switch lives in `app/callbacks/interval_offline.py:update_interval`,
keyed on `backend-status`. Heavy I/O (kraken2/fastp/seqkit/
blast scans) is gated on the `results-fingerprint` store rather than
on raw interval ticks; an interval tick that finds nothing new is a
microsecond-cost short-circuit through `interval_tick_is_redundant_store`,
which compares the fingerprint with the one a Store of the tab says the
callback last rendered. Since 2026-12-15 no Dash callback keeps that in a
process-wide memo or uses a time debounce (see "Known limits of Phase 3c"). `<configs>/last-session.yaml` is written by the configuration
service (`api/config_service.py`: Apply, Reset and the offline switch)
and carries no watchlist block since plan 4d; pipeline Start, Stop and
finish do not persist, nor do Load, Open Results or a bundle import (which
writes `<home>/config.yaml`). Every watchlist change is written by the
watchlist service to the project's state file instead (`<project
state>/watchlist_state.yaml`, see "Watchlist System"), which boot does read.
Boot starts from the defaults or the `--config` file, never from
`last-session.yaml`, so an imported configuration is used after a restart
only with `--config <home>/config.yaml` (the import's message says so).
The Start callback writes an optimistic
`{running: True, starting: True}` to the `backend-status` store on
click so the verdict banner flips within ~30 ms instead of waiting
for the next poll; the next real status poll overwrites with the
authoritative value. `BackendManager.get_status()` reports a start in
flight (`running`, `starting`, `pipeline_status: "starting"` and the launch
time, on the returned copy only), because `start()` takes several seconds and
the real status answered not-running meanwhile: the header was measured
falling back from RUNNING to STANDBY between 4.5 s and 13.9 s after the
click (2026-11-26). The overlay ends when the launch thread finishes.
Pinned in `tests/test_backend_start_transition_status.py`.

**Run metadata on disk:** every successful pipeline start writes
`<results_output_directory>/.nanometa.run.json` (see
`BackendManager.write_run_metadata`). It carries a sha256 fingerprint over the
input-identifying config keys (`nanopore_output_directory`, `sample_handling`,
`processing_mode`, `kraken_db`) so the next launch can detect when the
operator is about to point a different input at a populated outdir. The
collision modal renders a red mismatch banner in that case. Companion helpers:
`compute_input_fingerprint`, `read_run_metadata`, `fingerprint_matches`.

## Output File Formats

### Kraken2 Reports

Loader priority order (cumulative beats per-batch), resolved PER SAMPLE and
unioned in the "All Samples" aggregate — a directory-wide tier choice silently
dropped every barcode still on a lower tier from the frame the verdict banner
reads (audit 2026-08-16, finding L1):

1. `*.cumulative.kraken2.report.txt` (real-time cumulative)
2. `*.kraken2.report.txt`

The pre-current `*.kreport2.txt` / `*.kreport2` naming was retired in the
2026-06-02 sunset pass; only the current nanometanf `*.kraken2.report.txt`
naming is recognised.

Per-batch reports `*_batch*.kraken2.report.txt` are excluded — `load_kraken_latest_batch()`
selects the highest-numbered batch and never sums across them.

**A report under `<sample>/batch_reports/` is a delta, marker or no marker.**
`_is_incremental_layout` decides whether the batch tier is summed (incremental
deltas) or reduced to the highest-numbered file (the retired flat
`kraken2/<sample>_batchN` snapshots). It used to look only for
`<sample>/stats/batch_N_report_stats.json`, which nanometanf's
`KRAKEN2_REPORT_GENERATOR` publishes one process after
`KRAKEN2_OUTPUT_MERGER` has published the batch report itself. Every
batch-tier poll of the round-4 audit's run R1 fell into that window, so the
dashboard served one batch's reads for each barcode (324 of 938 for one
sample) and the count moved 326 -> 324 as batches arrived (finding H27, the
"batch-vs-cumulative arithmetic" that was in fact a single batch report
against the cumulative). The directory itself is now sufficient evidence:
nanometanf publishes `batch_reports/` only from the incremental flow.
Regression-covered in `tests/test_classification_loaders.py`
(`stats_marker=False` fixtures).

**Between two copies of one batch report, keep the one readable this poll.**
nanometanf publishes each batch report twice and byte-identical (the
merger's `batch_N`, then the report generator's `<sample>_batchN`, which
tends to land together with the sample's first cumulative report).
`_deduplicate_batch_files` prefers the sample-prefixed name, and did so even
while that copy was inside its 1 s stability window: the tier fallback
correctly kept the batch tier for the poll on which the cumulative appeared,
then received files it could not parse, and every sample read as unmeasured
with an aggregate of None (replay of R1 at 22:54:35, five of five samples).
`_readable_duplicate` lets the name preference decide only when both copies
or neither can be read. One `stat` per duplicate pair, on polls that reach
discovery only.

**Authoritative taxonomy:** `apply_authoritative_taxonomy()` in `app/tabs/kraken2_helpers.py`
parses `inspect.txt` from the Kraken2 DB to correct parent_taxid for Sankey/Sunburst.

**Sequences-analyzed metric:** the dashboard tile uses
`get_classification_stats(kraken_df)` from `app/utils/callback_helpers.py` —
which returns `(classified_reads, unclassified_reads, rate)` from
`root.cumul_reads + unclassified.cumul_reads`. Do not use `kraken_df['reads'].sum()`;
the per-rank assignment column collapses to 0 when every read is parked at
root level (the degenerate single-read input case caught by the audit).

**Cache-scope invariants (do not regress).** Three rules keep per-poll cost
from growing with the barcode count. The 2026-07-25 scaling pass measured a
*quiet* 24-sample realtime poll — one where nothing changed — at 74,462
`stat()` calls and 772 ms; it is now 2,119 calls and 59 ms, and the scaling
exponent dropped from O(N^1.65) to O(N^0.91). Regression-covered by
`tests/test_loader_cache_transparency.py` and the `per-poll-cost` CI job.

- **A per-sample cache entry must be fingerprinted against that sample's own
  files.** `_sample_fingerprint_paths` (`classification_loaders.py`) and
  `_seqkit_fingerprint_paths` (`qc_loaders.py`) return the sample-scoped path
  list; only an aggregate ("All Samples") load may pass the whole directory.
  Passing the shared directory for a per-sample key costs a full recursive
  walk on *every* lookup — N lookups over a tree of O(N x batches) files is
  quadratic — and makes one sample's new batch invalidate all the others.
- **The freshness epoch is the once-per-poll authority.** `check_data_freshness`
  bumps `_freshness_epoch` when the tree changes; `_check_mtime_cache` returns
  a cached entry with no filesystem call when the entry was stored in the
  current epoch. A poll issues roughly 3N + 2 `load_kraken_data` calls, so
  without this each one repeated the same fingerprint work. Epoch 0 means
  `check_data_freshness` has never run (CLI, report generation, tests), and
  those callers stay on the unconditional path check so they can never be
  served stale data.
- **The freshness walk's snapshot answers its own epoch (2026-12-16; do not
  regress).** On a tick after a change every per-sample entry is from an
  older epoch and fingerprinted its folder again: at 96 samples of 60
  batches about 17,000 more `stat` calls for a change in one sample, which
  the walk had just made. `check_data_freshness` now keeps a
  `WalkSnapshot` (`core/utils/walk_snapshot.py`; per folder: newest mtime, summed size, file count, the
  names of its files and its subfolders; the stats of the files directly in
  each watched folder) tagged with its epoch. While that epoch holds,
  `_get_path_fingerprint` assembles a fingerprint from it, `glob_dir`
  matches a folder's listing (glob's rules, hidden names included) and
  `subfolders` lists a folder's subfolders; report discovery and
  `_sample_fingerprint_paths` use the two. A path the snapshot does not
  cover (another results folder, a saturated walk, a file below the top of
  a watched folder, a link to a folder) is answered by the filesystem. A
  file changed after the walk is seen by the next walk, which moves the
  epoch, as for the epoch's own shortcut. The walk itself uses `os.scandir`
  (about half of `os.walk`'s time was its own Python work), and
  `_report_sample_key` and `_batch_identity` are memoised pure functions of
  the path text. Measured on this machine (real-time tree, 60 batches, 300
  taxa per report, 129 watched hits, ACTION REQUIRED; three processes of
  eight ticks, medians; load 4.4 to 6.9): the hub tick after one barcode's
  report changed 252.5 -> 88.6 ms at 96 samples and 60.5 -> 25.5 ms at 24;
  the quiet tick 63.9 -> 58.8 ms at 96. Fences: `tests/test_walk_snapshot.py`.
- **A `stale` mtime verdict must not fall through to the TTL cache.**
  `_mtime_cache_state` returns `hit` / `stale` / `absent` precisely so callers
  can tell "no entry yet" (TTL is a fair fallback) from "the files
  demonstrably changed" (TTL is by definition older than that change). The
  earlier code collapsed both into `None` and consulted the TTL cache either
  way, so a report that advanced was ignored for up to `CACHE_TTL_SECONDS`
  (30 s) even though the loader had already detected it. Note this makes a
  genuine full-refresh poll *slower* than the pre-fix measurement, because
  the pre-fix run was skipping the re-parse it should have done.

`sample_detector.get_available_samples` consults its mtime cache *before* the
canonical manifest for the same reason — the manifest check re-parses
`_manifest.json` on every call, and the function runs several times per poll.
`canonical/` is in `_WATCHED_SUBDIRS` so a rewritten manifest still
invalidates the cache.

**Loader hot-path invariants (do not regress).** The Kraken2 loaders run on
every poll, so per-element pandas access is the dominant cost on a large
report. The 2026-06-05 perf pass (cProfile, 6 samples × ~3100 taxa) took the
per-poll loader work from ~2 s to <0.1 s; keep these contracts:

- **Report discovery is sorted.** `_find_kraken_reports` sorts at its existing
  realpath-dedup step. `glob.glob` returns filesystem enumeration order, and
  the accumulation order sets the row order of the aggregated frame — so what
  an operator saw in "All Samples" depended on the filesystem rather than the
  data. It was stable on APFS and not on the CI runner:
  `test_aggregation_preserves_first_occurrence` passed on the Python 3.11 job
  and failed on 3.12 in the same run, same code, two containers. One sort over
  a short file list; no extra filesystem work.
- **No per-row `df.iloc[idx][col]` in a parse loop.** `_parse_kraken2_report`
  builds `parent_taxid` by iterating `df["name"].tolist()` / `df["taxid"].tolist()`,
  not `df.iloc`. Each `df.iloc[idx]` materialises a cross-section Series
  (`fast_xs`); on 3000 rows that alone was ~98% of loader time.
- **Use `.tolist()`, not `.values`, for string columns in row loops.** Under
  pandas 3.0 `.values` on the arrow-backed `name`/`rank` columns returns an
  ExtensionArray whose per-element `[i]` goes through arrow `__getitem__`.
  `_accumulate_kraken_df` extracts every column with `.tolist()` for this
  reason. Numeric columns are unaffected but use `.tolist()` there too for
  consistency.
- **Single-report path skips accumulation.** `_parse_kraken_data_uncached`
  (per-sample branch) parses into `parsed_frames` and returns the lone frame
  directly when only one report contributes; `_accumulate_kraken_df` /
  `_aggregate_to_result_df` run only for genuine multi-file aggregation.
- **`get_sample_statistics_summary` parses each sample once when it safely can.**
  `latest_batch_equals_cumulative(main_dir, sample)` (glob/stat only, no parse)
  returns True only when the sample has neither a cumulative report nor any
  per-batch report — the case where `load_kraken_data` and
  `load_kraken_latest_batch` resolve to the same standard
  `<sample>.kraken2.report.txt`. The summary reuses `cumul_df` then; otherwise
  it loads the latest-batch horizon independently (the horizons legitimately
  differ once a cumulative or batch report exists). Regression-covered in
  `tests/test_qc_loaders_horizon.py`.

- **Per-file parsed-frame cache (`_report_frame_cache`).** `_parse_kraken2_report`
  is a thin wrapper over `_parse_kraken2_report_uncached` that memoises the parsed
  frame on `(realpath, st_mtime_ns, st_size)`. Within one poll the same physical
  report is otherwise parsed 2-3x — the aggregated "All Samples" load, the
  per-sample load, and `get_sample_statistics_summary` each go through this choke
  point under different higher-level cache keys (cProfile, 6 samples × ~3100 taxa:
  12 parses for 6 files in one fresh-data poll). The cache collapses that to one
  parse per changed file and, in realtime mode, makes an *incremental* poll
  re-parse only the sample whose report advanced. Measured on the per-poll
  harness: full-refresh poll 137 → 89 ms, incremental poll → 63 ms. Safe because
  parsed frames are read-only for every consumer (`apply_authoritative_taxonomy` /
  `recalculate_cumulative_reads` copy before mutating, `_accumulate_kraken_df`
  only reads). Only successful (non-None) parses are cached; an unstable/empty
  file returns None and is retried next poll (its mtime is unchanged once it
  stabilises, so the key alone cannot distinguish "unstable then" from "stable
  now"). `check_stability=False` (test-only) bypasses the cache so the two
  stability modes never share an entry. Regression-covered in
  `tests/test_classification_loaders.py::TestPerFileParseCache`.

All five were behaviour-preserving (loader output is byte-identical, verified
by sha256 over the full frame incl. `parent_taxid`).

**Species includes subspecies.** `core/taxonomy/ranks.py` owns `SPECIES_RANKS`
(`S`, `S1`, `S2`, `S3`) and is the single definition; before it there were
three disagreeing rules — `== "S"` in the verdict and attribution paths,
`{"S","S1","S2"}` in the Organisms tab's watchlist matching, and a
`normalize_ranks` table that mapped `S1/S2/S3 -> S` and **was never called**.
The consequence was that a subspecies watchlist entry was watchable on the
Organisms tab and could never reach the verdict banner.

The distinction is clinical: a Bioshield report resolves *F. tularensis* into
holarctica (Type B, the LVS lineage), tularensis (Type A, markedly more
virulent), novicida and mediasiatica, all at `S1`.

**A watched family or genus counts its own row (2026-12-11; do not regress).**
A watchlist entry may name a rank above species, and the shipped lists hold
eight such entries (the families *Adenoviridae* and *Astroviridae*; the genera
*Norovirus*, *Sapovirus*, *Parechovirus*, *Enterovirus*, *Rotavirus*,
*Acanthamoeba*). The verdict read species rows only, so such an entry was
reached only where a species name contained the entry's name: of the 141
adenovirus species NCBI lists, none carries the family's name, so a run with
1,800 adenovirus reads read ALL CLEAR beside a card that read DETECTED (owner
question 1 of plan 4g, measured again with a Kraken2 virus database and
simulated reads of real genomes: an adenovirus and an astrovirus sample now
read MONITORING).

`core/watchlist/broad_taxa.py` owns the rule, `entry_owns_row(entry, row name,
row taxid, db_is_ncbi)`: a row above species rank (`ranks.is_above_species_rank`
-- D, K, P, C, O, F, G and their numbered forms, never R or U) is a detection of
each switched-on entry whose own `name` it carries in the matcher's normalised
form, or whose NCBI taxid it carries on a database whose taxids are NCBI's.
**Nothing else reaches such a row**: no `names_alt`, name variant, genus-and-
species form, substring, taxid mapping or `db_taxid`. A genus holds species that
are other organisms (*Ebolavirus* is an alternative name of the critical Zaire
entry, and the genus holds Sudan virus, whose reads an Organisms card and the
exported report did claim for Zaire), and a species absent from a database can
be mapped to its genus node. A species entry is still never alarmed by the row
above it. Entries sharing one normalised name each own the row and keep their
own threshold (`own_row_owners` answers a list, not one entry: a built-in and a
custom *Norovirus* are two entries). The count is the row's `cumul_reads`, which
already contains its species; one alert per entry stands, the entry's own row
winning a tie (`wins_tie`, `drop_covered`, `merge_detections`).

One definition reaches every surface: `app/tabs/screened_rows.py` (the species
rows as before, plus the rows above species rank, marked `above_species`) for the
verdict, the alert panel, the Dashboard notices and the exported report's alert
section; `broad_taxa.own_row_lookup` (names normalised once per frame) for
`core/export/watchlist_screen.EntryRowResolver` and, through
`app/tabs/watched_broad_rows.py`, for the Organisms cards and the watched banner.
The per-sample organism build stays species-only; attribution finds such a row
through `resolve_below_floor_samples`. The Organisms card states the rank of the
row it counts ("Family"), the banner's footnote names both kinds of hit, the
coverage summary no longer says "at species level", and the star still ADDS a
species only (R25): it switches a switched-off entry that owns the row on, and
refuses a row no entry owns with the way to watch it (Add Custom Species on the
Watchlist page). Measured cost: the warm verdict tick 3.9 -> 4.4 ms, the
Organisms paths within about 10%, the report's row choice 0.011 -> 0.023 s per
sample at 3,100 species, 1,250 rows above species and 129 entries. Fences:
`tests/test_watched_taxa_above_species.py`, `::_review.py`,
`tests/test_watched_taxa_duplicate_names.py`,
`tests/test_organisms_watched_above_species.py`.

**The shipped lists are checked against NCBI's present names.**
`tests/fixtures/watchlist_ncbi_names.json` (rebuilt by hand with
`scripts/refresh_watchlist_ncbi_names.py`, which the suite never calls) holds
NCBI's name, rank, synonyms and merged-into taxid for every taxid the shipped
lists name, the examples included. `tests/test_shipped_watchlist_names.py`
requires each entry to match its taxon's present name and its species' name, and
each entry's own name or an alternative name to be one of NCBI's names for that
taxid: a number that belongs to another organism is a wrong NAME on an NCBI
database, not a missed match. It found *Enterovirus C* renamed to *Enterovirus
coxsackiepol* (so the critical Poliovirus entry raised no alert on a current
database), *Aspergillus fumigatus* 5085 merged into 746128, and four example
entries carrying another organism's number (Zika with West Nile's, chikungunya
with Bebaru's, *Klebsiella granulomatis* with a *S. agalactiae* strain's, citrus
greening with a strain's). A corrected taxid gives the entry a new stable id, so
an operator's switch-off of it is not applied and the entry is screened again,
which the startup note states. The example lists are not discoverable in the
app: an operator copies the file out and imports it, so a copy already imported
keeps the old number.

**Reads are not double counted by including them, but summing across ranks
would be.** Kraken2's `reads` is what was assigned directly at a node and
`cumul_reads` is that node plus descendants: on that report the species row is
3,406 direct / 9,602 cumulative and its four children sum to 6,196, which the
cumulative figure already contains. Per-taxon consumers (watchlist matching,
attribution, organism cards) treat each row as an independent taxid and are
safe. `report_generator._top_organisms` stays species-only on purpose — listing
a species beside its own subspecies in a "most abundant" ranking reads as
double counting even where the arithmetic is right.

The Taxonomy tab offers `S1` as a selectable level plus a "Subspecies Focus"
preset (`G, S, S1`); the Organisms tab's rank filter offers it too. Both are
OFF by default, because the species node's value already contains its children
— adding the level splits that flow rather than adding to it, which is right
for a Sankey and misleading in a flat list. The Sankey and Sunburst needed no
change: both resolve parents by walking the taxid parent chain rather than
assuming rank order, so an `S1` node hangs off its species correctly. Only the
UI was hiding the level.

**Sunburst node cap (visualization invariant).** `create_sunburst_data`
(`app/tabs/classification_helpers.py`) takes `max_taxa_per_level` and keeps the
top-N taxa by recalculated cumulative reads at each rank, mirroring
`create_sankey_data`. The classification callback passes the same `max_taxa`
value to both views, so they stay consistent. The default is `0` (= no cap) so
existing callers and tests are unchanged; the callback's own default is the
shared `max_taxa` (10, with 0 mapped to "no limit"). The cap is not only a
readability control: ~60% of an uncapped sunburst build is plotly's
per-element trace validation, which scales with node count (~3100 species nodes
on a GTDB run took ~57 ms; capped ~15 ms). A node whose direct parent is capped
out reparents to its nearest still-present ancestor (or `root`) via
`_resolve_sunburst_parent`, so capping never orphans a node. Regression-covered
in `tests/test_sunburst_tax_levels.py`.

**Taxonomy charts share one selection rule (2026-11-24 live test).** Both
the Sankey and the Sunburst hang a taxon from its NEAREST DISPLAYED ancestor
(`_nearest_displayed_ancestor`), never from "the ancestor exactly one
selected level up": that rule dropped Bacteria under the Overview preset
(no Kingdom rank) and every taxon whose parent was capped out. Watched
organisms (`protected_taxa`, from `viewmodels/taxonomy.watched_taxa`) and
their ancestors are exempt from the per-level cap and the min-reads filter.
Colour is by lineage (`_lineage_colors`, `LINEAGE_PALETTE`, validated with
the dataviz validator; red is reserved for watched taxa). **plotly.js draws
no per-node outline in a Sankey**: an array for `node.line.color` renders a
black stroke on every node, so a watched Sankey node is FILLED with
`WATCHED_COLOR`; only the Sunburst takes per-sector `marker.line` arrays.
Pinned in `tests/test_taxonomy_charts_structure.py`.

### PAF Files (minimap2 validation)

```
{outdir}/validation/minimap2/{sample}_taxid{taxid}.paf       # pipeline
{outdir}/on_demand_validation/{sample}_{taxid}_ondemand.paf  # written by earlier versions only
```

Coverage uses cols 5/6 (tname/tlen), 7/8 (tstart/tend), 11 (mapq).

**`paf_breadth` is computed per target, not pooled.** The lightweight coverage
summary that feeds the Validation tab's CONFIRMED-vs-PARTIAL grading
(`ValidationResult.determine_status`, the `genome_breadth < 0.05` downgrade, and
`is_concentrated`) groups intervals by target name (`parts[5]`), sums each
contig's merged covered length and divides by the summed per-contig reference
lengths. Pooling every contig into one coordinate space and dividing by the
longest `tlen` (the pre-2026-11-08 behaviour) over-counts a multi-contig
reference and can exceed 1.0; it also disagreed with the heavy `parse_paf_coverage`
path, which already separates by reference. Keep the two in step. Regression-
covered in `tests/test_paf_parser.py::TestPafBreadthPerContig`.

### nanometanf Output Layout

```
results/
├── kraken2/                           # *.kraken2.report.txt, *.cumulative.kraken2.report.txt
├── fastp/         OR   seqkit/        # mutually exclusive, depends on qc_tool
├── taxpasta/
├── validation/
│   ├── blast/                         # *.blast.tsv
│   └── minimap2/                      # *_taxid*.paf
├── on_demand_validation/
└── pipeline_info/                     # execution_trace_*.txt, report.html, timeline.html
```

Notes:
- `fastp/` and `seqkit/` are mutually exclusive; QC loaders try fastp first, fall back to seqkit.
- `seqkit/<sample>.tsv` is the current flat layout (plus the incremental `seqkit/<sample>/batch_stats/*.tsv`). The older nested `seqkit/<sample>/stats/*.tsv` layout was retired in the 2026-06-02 sunset pass.
- Nextflow trace lives at `pipeline_info/execution_trace_*.txt` (nanometanf's `trace {}` block). A `-with-trace` flag REPLACES that target rather than copying it, so the GUI's NextflowManager names its own path there: `<outdir>/pipeline_info/execution_trace_<launch ts>.txt` (`_run_trace_path`, kept in `trace_path` for the status poller). `-with-report` / `-with-timeline` are not sent; the pipeline's config writes both under `pipeline_info/`. Before 2026-11-07 all three went to `<data_dir>/logs/`, so the Reports tab's three Nextflow entries never existed on a GUI run and the export never carried them (audit finding 23). The data-dir `logs/trace.txt` is now only the fallback when the params carry no outdir.

## Configuration

```yaml
# Input/Output
nanopore_output_directory: "/path/to/fastq"
# results_output_directory is COMPUTED (see outdir_resolution below); the
# operator's explicit results-folder choice goes in results_dir_override.
results_dir_override: ""
kraken_db: "/path/to/kraken2/db"

# Processing
processing_mode: "batch"        # or "realtime"
sample_handling: "by_barcode"   # or "single_sample", "per_file"

# Pipeline
pipeline_profile: "conda"       # always conda for nanometanf
# Upstream nanometanf has no `main` branch -- use `remote:dev` (active
# development), `remote:master` (legacy default), or a local checkout path.
pipeline_source: "remote:dev"   # or "/Users/.../nanometanf"

# Validation
blast_validation: true
min_reads_for_validation: 10
validation_identity_threshold: 90   # the only identity key; see below
e_val_cutoff: 0.01

# Samples that are negative controls. A watched organism found in one is
# reported alongside the detection with its read count and share of the
# positives; it is never listed as a triggering sample and never suppresses
# a detection. Under by_barcode input the name is the barcode directory.
negative_control_samples: []

update_interval_seconds: 30
```

### Run output directory is derived, not configured

`app/utils/outdir_resolution.py:resolve_run_outdir` decides where a run
writes: a non-empty `results_dir_override` verbatim, otherwise
`<project>/results/<slug(analysis_name)>`. It deliberately ignores
`results_output_directory` — that key holds the *computed* run dir, written
back at Start so the viewer follows it. A hand-written config that sets only
`results_output_directory` is silently redirected to the derived folder
(observed on the 2026-08-18 release check); use `results_dir_override` for an
explicit custom analysis folder.

### Kraken2 sizing belongs to nanometanf, not the generated `-c` config

`create_nextflow_config` deliberately emits NO `withName: 'KRAKEN2_KRAKEN2'`
block: the `-c` file outranks every pipeline config layer, and the retired
pin (`cpus = 1` from the old `kraken_cores` default, `memory = '8.GB'`) made
every GUI-launched classification single-threaded regardless of nanometanf's
`max(4, max_cpus/forks)` scaling (2026-08-18 audit). The GUI instead passes
`--kraken2_memory_gb` sized from the measured `hash.k2d` (+4 GB, floor 12)
and `kraken2_memory_mapping` resolved by `_resolve_kraken2_memory_mapping`
(explicit config value wins, else True everywhere — ARM included; mmap is
proven under Rosetta and nanometanf drops the flag on retry). Neither
`kraken_cores` nor `kraken_memory_mapping` is written by
`create_default_config` any more; a default there turns an "explicit
override wins" resolver into dead code (the `min_perc_identity` pattern).
The readiness checklist warns when `kraken_db` sits on a removable/network
volume (mmap random access over USB is pathological; the content-derived
`db_hash` makes a local copy free of re-preparation).

**The request is compared to the machine, and the machine's ceiling travels
with it** (field audit 2026-10-28, H1). nanometanf raises its
`resourceLimits.memory` to the Kraken2 request so an explicit PlusPFP size is
honoured, which also raised it above a laptop's RAM whenever the GUI sized
the request from a database larger than the machine; Nextflow's local
executor refuses a request above physical memory and aborts the run with
"Process requirement exceeds available memory", which the header's log
scanner did not recognise. Three guards: `_resolve_max_memory_gb` sends
`--max_memory` as total RAM minus `HOST_MEMORY_HEADROOM_GB` (explicit config
value wins), nanometanf clamps both its base ceiling and the classifier's
no-mmap retry (`full * attempt`) to that param, and the readiness row
"Database Memory" (`_check_kraken_db_memory`) is CRITICAL when `hash.k2d`
cannot fit in RAM at all (or memory mapping is off and the private load
cannot), WARNING above `KRAKEN_DB_MEMORY_WARN_SHARE` of RAM (fits only
through the page cache; the retry will not). `KRAKEN2_REQUEST_HEADROOM_GB`
(4) is the one definition of the "+4 GB" both sites use. nanometanf's `field`
profile is deliberately NOT selected by the GUI: its `params` block forces
`realtime_mode = true` and `skip_nanoplot`, and profile params outrank
nothing the GUI omits, so a batch run would have been hijacked; the GUI sends
the laptop budget itself instead.

### Parameter mapping (non-obvious renames)

`core/config/parameter_mapping.py` translates config keys to Nextflow params:

- `nanopore_output_directory` -> `--input` (samplesheet) or `--nanopore_output_dir`
- `kraken_db` -> `--kraken2_db`
- `processing_mode: realtime` -> `--realtime_mode`
- `validation_identity_threshold` -> `--blast_perc_identity` AND
  `--validation_identity_threshold`. **One key, both params.** The legacy
  `min_perc_identity` was read first as a back-compat shim whose comment
  claimed "New configs only carry the latter" — but `create_default_config`
  wrote it into every config and no widget could change it, so the shim was
  the only path and the GUI slider was decorative. Retired 2026-08-08 from the
  defaults, the shipped config.yaml, the validator and the mapping. The
  dangerous direction was downward: lowering the slider to catch a divergent
  strain left BLAST filtering at 90 and said nothing.

### One read filter, three QC tools

`chopper_minlength` and `chopper_quality` are the operator's minimum read
length and mean-quality floor, whichever QC tool runs. The launch sends them
under chopper's names AND as `fastp_length_required` / `fastp_average_qual`
(real nanometanf params since 2026-09-02; before that a `qc_tool: fastp` run
received no filter at all and ran at fastp's 15 bp default, so the Read
Filtering card changed nothing for it). `filtlong_min_length` is read only
by filtlong, which the QC-tool select now offers; fastp is not offered in the
GUI (a config file can still select it, and the form loader then shows
chopper with a logged warning). `chopper_maxlength` (empty =
no limit, stored as None, omitted from the launch) goes to chopper and
filtlong; fastp gets no upper bound because its `max_len1` trims rather than
drops. The readiness check
"Input Read Length" takes the floor of the selected tool. The three keys
are written by `create_default_config`, because the form loader falls back
to 1000/10/1000 and a snapshot lacking them read as modified whenever any
other field was touched. Values are fixed at Start; the card says so.

### Path lifecycle

Every path-bearing config key is canonicalised at write time
(Configuration tab save) and at load time (`ConfigLoader.load_config`)
via `core/utils/path_utils.normalise_path`. Stripping, `~` expansion,
and `os.path.abspath` apply uniformly. Sentinel values are
deliberately preserved: `remote:...`, `http(s)://`, `git@`, and the
bundle-relative `./pipeline_source` / `./nextflow_plugins` strings
are returned unchanged so the bundle import-rebase logic continues to
work. The full set of normalised keys is `PATH_CONFIG_KEYS` in the
same module; consumers should call `normalise_config_paths(config)`
rather than reimplementing the loop.

`report_missing_paths(config)` returns `{key: path}` for every
path-bearing key whose value is set but does not exist on disk. A
startup callback (`warn_about_missing_paths_on_startup` in
`app/callbacks.py`) emits a single combined toast on app load so the
operator sees the stale path without having to read the terminal log. It skips
the same sentinels `normalise_path` preserves — `remote:`, `http(s)://`, `git@`,
and the bundle-relative `./` / `../` prefixes — so a config whose
`pipeline_source` is `./pipeline_source` is not `os.path.exists`-checked against
the working directory and raises no spurious missing-path toast at startup.
Regression-covered in
`tests/test_path_utils.py::TestReportMissingPaths`.

`core/utils/kraken_utils.py` is the single source of truth for "is
this a valid Kraken2 database?". `KRAKEN_REQUIRED_FILES` lists the
canonical filenames; `check_kraken_db(db_path) -> (bool, list[str])`
returns a missing-file list for the caller to format. Configuration
tab save validation, `parameter_mapping.validate_nextflow_params`
(the launch-time gate), and `readiness_checker._check_kraken_db` all
delegate. Adding a new required file (e.g. `accmap.k2d`) is a
single-edit change.

### Config form: one field registry

Every Configuration field is defined once, in
`viewmodels/configuration_fields.py` (`FIELDS`, `FieldSpec`: key, Dash's
words, kind, bounds, choices, group; plan 4b). Dash's form
(`app/components/config_form.py`), its widget list
(`app/tabs/config_field_registry.py`, `CONFIG_FORM_FIELDS`), the form loader
(`form_values`), the dirty check (`config_form_dirty`), the Apply's values
(`config_tab_helpers.form_config_values`), the one parser
(`viewmodels/configuration_apply.parse_config_values`) and the React page all
read it; `tests/test_config_field_registry.py` fences Apply's States, the
dirty check's Inputs and the loader's Outputs against it. A number is read by
its kind's grammar (`number_accepted`), which the browser reproduces from
`tests/fixtures/api/rules.config_numbers.json`. To add a field: a `FieldSpec`,
a key `create_default_config` writes, and, for a number, a regenerated case
file (`scripts/dump_api_fixtures.py`); `docs/developer-guide.md` has the
steps. Form-loader fallbacks come from `default_config()`.

**A control must do something.** The 2026-08 pass found three that did not,
and treated them on their merits rather than uniformly:

- **Removed** `danger_lower_limit` ("Alert Threshold (reads)"). No consumer
  anywhere, while its tooltip promised "Lower values are more sensitive" —
  an explicit false claim about detection sensitivity. Alerting is driven by
  each watchlist entry's own `alert_threshold`, which superseded this global.
- **Removed** `remove_temp_files` ("Clean temp files"). No consumer; it was
  only boolean-coerced in two places. Wiring it to Nextflow's `cleanup` would
  have started deleting work directories for every existing install and broken
  `-resume`, so promising less was the honest fix. The defensive coercion of
  an inherited key stays, since old configs still carry it.
- **Wired** `default_reads_per_level` and `gui_port`, which had obvious
  consumers. The first now seeds the Taxonomy tab's min-reads control (the
  12+-barcode aggregate heuristic takes `max(configured, 5N)`, so a configured
  floor is a floor). The second: `--port` now defaults to `None` so main can
  resolve flag > `gui_port` > 8050 — it used to assign argparse's 8050 over
  the config unconditionally, so the port field was saved, reloaded and
  ignored on every launch.

Before adding a form field, decide what reads it. Before removing one, check
whether the functionality exists elsewhere (as with the per-entry
`alert_threshold`) or whether wiring it would be destructive.

**Form-draft autosave.** Switching tabs re-fires `refresh-form-trigger`, so
`initialize_form_from_config` re-runs. `detect_form_changes` writes the
in-progress form to the session Store `config-form-draft`, dated with the
service version the tab held at the first edit (`config_follow.dated_draft`),
and the loader overlays it. Apply sends that version (`form_version`); a draft
based on an older version is marked stale (`mark_stale_draft`) and its Apply
is refused. A draft refused as stale is discarded for every reader through
`config-draft-refused` (`live_draft`). Edits are persisted only by Apply.

## Watchlist System

**One owner of changes, one state file (plan 4d, 2026-12-04; do not
regress).** Note: `docs/audit/react-watchlist-phase4d-2026-12-03.md`.
Before plan 4d the `WatchlistManager` singleton held the live watchlist and
only each entry's on/off survived a restart (`watchlist_toggle_state.yaml`);
the lists switched on, custom species, edits and verification results were
lost, and the edit dialog never recorded an edit at all.

- **The watchlist service is the only code that changes the watchlist**
  (`core/watchlist/service.py`, `WatchlistService`, installed once per
  process by `install_watchlist_service` on both servers, with the RAW boot
  configuration, before the configuration service strips its copy). Dash's
  Watchlist tab, the Organisms stars, the bundle import, the
  `nanometa-report` command and the `/api/v1/watchlist` routes call its
  operations: `set_list_enabled`, `set_entries_enabled`, `set_all_enabled`
  (Enable/Disable All: every entry, one write, ruling B), `update_entry`,
  `add_custom`, `remove_custom`, `delete_list`, `adopt_imported_list`,
  `apply_verification`, `adopt_state_file`, `dismiss_startup_note`. Each
  returns a `WatchlistOutcome {ok, code, sentence, version}` and never
  raises (`not_saved` with the exception's type). No operation is a flip:
  a toggle carries the state it asks for, so two tabs cannot undo each
  other; a Dash row switch drawn without the state it asks for changes
  nothing (`toggle_pathogen_entry` raises `PreventUpdate`; final review of
  plan 4d,
  `tests/test_watchlist_dash_final_review.py::test_a_row_switch_without_its_wanted_state_changes_nothing`).
  An edit records only the fields whose value it changed, so an unchanged
  Save writes no override and a later release of a list that tightens a
  threshold still takes effect; a change with no readable state file (a
  seed write that failed at boot, a file removed while the app runs) starts
  from the held state, never an empty one
  (`tests/test_watchlist_service_final_review.py`). Fences:
  `tests/test_watchlist_dash_service.py::test_only_the_service_calls_a_manager_mutator`
  (an AST scan of `nanometa_live/` outside `core/watchlist/`) and
  `tests/test_watchlist_live_readers.py::test_no_module_loads_the_watchlist_from_a_configuration`.
  `core/watchlist/` imports no pydantic and no `api/` module, because Dash
  imports it (`tests/test_watchlist_service.py::test_the_module_imports_no_pydantic_and_no_api`).
- **The state file** is `<project state>/watchlist_state.yaml`
  (`NanometaPaths.watchlist_state`; schema 1: `enabled_lists`, `disabled`,
  `custom`, `overrides`, `verification`), with `watchlist_state.lock` and
  `watchlist_state.yaml.previous` beside it (`core/watchlist/state_file.py`).
  Every change takes an exclusive `fcntl.flock` on the lock file, re-reads
  the file, applies the one change, writes a temporary file in the same
  folder, fsyncs, `os.replace`s it and then refreshes `.previous`, and
  loads the result into the manager (`WatchlistManager.apply_state`). A
  change that cannot be written is not made: the manager is left as it was
  and the answer names the cause
  (`tests/test_watchlist_service.py::test_a_change_that_cannot_be_saved_is_not_made`,
  `tests/test_watchlist_state_file.py::test_a_failed_write_leaves_the_file_as_it_was`).
  The lock is never held across network work: verification runs on a
  detached copy (`verification_copy`) and applies its results as one change
  at the end
  (`tests/test_api_watchlist_jobs.py::test_the_job_holds_no_lock_during_network_work`).
  A change callback passed to `change_state` must be pure (it must not call
  `read_state` or `change_state`: the lock is an `flock` on a new
  descriptor, so a nested call waits for ever). POSIX only (`fcntl`).
- **First start of a project** (no state file): the configuration's
  `watchlist` block seeds it and it is written at once; a `custom_files`
  list outside the watchlist folders is recorded as custom species, read
  once
  (`::test_a_seeded_list_outside_the_watchlist_folders_keeps_its_entries`).
  **Later starts** use the file and ignore the block
  (`::test_a_later_boot_uses_the_file_and_ignores_the_configuration`).
  **The old `watchlist_toggle_state.yaml` is never read** (no shim; it is
  left on disk), so an entry switched off before the upgrade comes back on
  once, the safe direction (`::test_the_old_toggle_file_is_never_read`).
- **An unreadable state file is never silent.** Corrupt content is moved
  aside (`watchlist_state.yaml.unreadable-<YYYY-MM-DD_HH-MM-SS>`) and
  `.previous` is used; if that cannot be read either, the configuration's
  block seeds a new file. A file that exists but cannot be OPENED (EMFILE,
  EIO, EACCES) is never moved aside or written over: the block is used in
  memory and every change answers `not_saved` until a read succeeds (ruling
  D; `::test_a_file_that_cannot_be_opened_is_never_written_over`). The
  service's `startup_note` states which copy is in use until the operator
  dismisses it (ruling G): Dash's alert above the stats with its own
  Dismiss (`show_watchlist_startup_note`), `/v2`'s notice and
  `POST /watchlist/startup-note/dismiss`. A read never dismisses it.
- **An entry is named by a stable id**, the first 20 hex characters of
  sha256 of `f"{taxid or ''}\x1f{db_taxid or ''}\x1f{name.strip().casefold()}"`
  (`state_file.stable_entry_id`), never by the manager's storage key, which
  depends on load order (a fork pair shares an NCBI taxid). The service
  maps a stable id to the current key under its lock. A record is resolved
  by its id, then through `resolve_entry_key`, and accepted only when the
  name and taxids agree: a record of a removed list is kept in the file and
  stated, never applied to another organism
  (`::test_a_record_of_a_removed_organism_is_not_applied_to_one_sharing_its_taxid`).
  A record held under another id of the same entry is the entry's record
  (`::test_an_entry_disabled_under_another_id_can_be_enabled_again`). The
  verification worker takes each entry's id BEFORE the check, because the
  check can fill a name-only entry's taxid
  (`tests/test_watchlist_dash_service.py::test_a_verification_that_fills_a_taxid_is_applied_to_its_entry`).
- **An edit is refused when the entry changed since the dialog opened**
  (decision 4): `update_entry(entry_id, fields, opened)` compares the
  opened values (normalised, so padding is not a change) with the entry's
  current ones and, inside the locked change, the file's record with the
  one the manager was built from; a refusal carries the current values. An
  edit of a built-in entry is an `overrides` record, also when a
  switched-on list holds a custom species of the same organism (overrides
  are applied after the merge;
  `::test_an_edit_of_an_entry_a_list_also_holds_takes_effect`).
  `remove_custom` removes only the custom record when a switched-on list
  holds the entry; Remove is offered only for `removable_keys()`.
- **Several instances on one project keep each other's changes** (decision
  2b). Each change re-reads the file under the lock;
  `refresh_if_changed()` reloads when the file's (mtime_ns, size, inode,
  ctime_ns) moved, and re-reads a file younger than `RACY_WINDOW_NS` (2 s)
  whatever its stamp; otherwise it is one `stat`. It runs on every
  `GET /watchlist*` and in Dash's Watchlist renders and follow, never in a
  hub tick (`tests/test_api_watchlist.py::test_each_route_refreshes_from_the_state_file_first`,
  `::test_dash_takes_on_a_change_by_another_instance`). Between those
  moments an instance may screen with the other's older choice; the page
  says the watchlist is shared once it has seen another writer.
- **The configuration holds no watchlist** (decision 7). The configuration
  service drops the `watchlist` key at boot and at every operation, a
  preset saved after plan 4d carries none and a preset loaded with one has
  it ignored, with `PRESET_WATCHLIST_IGNORED` in Load's notice;
  `last-session.yaml` carries none, and Dash's `app-config` carries none,
  its initial value included (`create_app` strips the boot configuration's
  block;
  `tests/test_watchlist_dash_final_review.py::test_the_first_app_config_carries_no_watchlist`)
  (`tests/test_config_service.py::test_the_configuration_holds_no_watchlist`,
  `::test_loading_a_preset_with_a_watchlist_states_it_was_not_loaded`). Every
  reader that loaded the manager from a configuration calls
  `ensure_manager_loaded(config)` instead: in the main process it does
  nothing (the installed service loaded the manager); elsewhere it boots a
  read-only service on the project's state file, which never writes, never
  creates the lock file and never moves an unreadable file aside. The
  verdict, readiness "Watchlist Files" (`unresolved_watchlist_ids` asks the
  live watchlist's switched-on lists), the Start parameters and the export
  therefore read one watchlist
  (`tests/test_watchlist_live_readers.py::test_start_sends_the_live_watchlist`,
  `::test_readiness_watchlist_files_reads_the_live_watchlist`).
  `nanometa-report` installs a read-only service (decision 8b): the lists it
  switches on are for its own run only
  (`::test_the_report_command_never_writes_the_state_file`).
- **A change wakes the hub and resubmits readiness** (ruling F): the
  service's `on_change` is `watchlist_change_hook(readiness, config_service,
  hub.wake)` (`viewmodels/readiness.py`), called once per change outside
  the locks (`tests/test_server_composition.py::test_a_watchlist_change_wakes_the_hub_and_resubmits_readiness`).
  The service's version is `"<boot id>-<n>"` and moves with every change
  whose result differs (a list delete and an import always). The hub
  publishes `config.changed` when the configuration version, the active
  watchlist's signature or the watchlist version moves; its data is
  `{epoch, version, watchlist_version}`
  (`tests/test_state_hub.py::TestConfigChanged::test_a_watchlist_change_that_leaves_the_signature_publishes_config_changed`).
- **An open Dash Watchlist tab follows a change made elsewhere** (plan 4d
  Task 12b; goal 4). Every writer of `watchlist-tab-state` writes
  `watchlist_follow.tab_state(tag)`, `{last_update, version}` with the
  version its change produced (fence:
  `tests/test_watchlist_dash_service.py::test_every_writer_of_the_tab_state_carries_the_version`).
  `follow_watchlist_service` (synchronous, main process; Inputs
  `config-announced` and `update-interval`; States `watchlist-version-seen`
  and `watchlist-tab-state`) calls `refresh_if_changed()` and, when the
  service is past both versions, arms the one-shot `watchlist-follow-check`
  (600 ms, `FOLLOW_SETTLE_MS`); `render_watchlist_followed` bumps the tab
  state only if the service is still past both. The delay exists because a
  change made in the tab sends its `config.changed` while its own answer is
  in flight (measured: the event's request left 85 ms after the click,
  before the answer was applied) and dash-renderer does not hold a callback
  on a State; without it the tab rendered its own change twice
  (`::test_a_change_this_tab_made_is_rendered_once_when_its_event_comes_first`,
  `tests/e2e/test_v2_watchlist.py::test_a_change_made_in_the_dash_tab_is_rendered_once`,
  `::test_an_open_dash_watchlist_tab_follows_a_change_from_v2`).
- **The service is the process's owner, not a run-boundary cache** (ruling
  C): `reset_watchlist_service` is in `scripts/perf/instrument.reset_caches`
  and the suite's autouse reset, not in `clear_all_loader_caches`; the
  cache inventory lists the module with that reason
  (`tests/test_watchlist_service.py::test_the_perf_reset_forgets_the_service_and_a_run_boundary_keeps_it`).
- **Restating the same watchlist folders keeps the loader's caches**
  (Task 7). `WatchlistManager._apply_watchlist_search_path` restates the
  loader's folders before every read, and `WatchlistLoader.set_project_dir`
  used to clear `_cached_watchlists` and `_loaded_pathogens` each time, so
  every read re-parsed every watchlist YAML (116-120 ms for the page and
  180 ms for one list at 133 entries; 0.7 and 1.1 ms after). It now returns
  when the folders are unchanged; `discover_watchlists` drops the cached
  pathogen lists whenever it rescans, and `load_watchlist` consults
  discovery first, so a list edited in place is read again
  (`tests/test_watchlist_discovery_cache.py::TestRestatingTheSameFoldersKeepsTheCache`).
  Freshness rests on the corpus fingerprint (path, mtime_ns, size): a
  same-size rewrite within one coarse mtime tick is missed until the next
  change (a deferred minor).

**Large-watchlist invariants (2026-08-21 audit; do not regress).** The
129-entry Bioshield list froze Chrome via three independent mechanisms;
each now has a guard and a test:

- **Matching is index-based, O(rows + entries).** `TaxonomyMatcher.
  build_entry_index` / `match_row_indexed` replace the per-(row x entry)
  loop; only the alert-relevant tiers (score >= 0.7) are indexed because
  the 0.7 alert floor makes lower tiers unobservable. `check_organisms_split`
  / `check_organisms_with_mapping_split` return (above, below) from ONE
  pass; the old entry points are wrappers. `_check_pathogens_both`
  (dashboard_helpers) memoizes on (organisms digest,
  `WatchlistManager.watchlist_signature()`, mapping signature) and returns
  per-call copies — the validation overlay mutates alert dicts in place.
  The signature is content-derived so edits invalidate by construction.
  Equivalence + scaling pinned in `tests/test_watchlist_matching_equivalence.py`
  (incl. N=500 x M=5000) and `tests/test_pathogen_check_memo.py`.
- **The DOM holds roughly the visible set, not the watchlist.** Accordion
  pathogen rows render on expand and unmount on collapse
  (`toggle_watchlist_expand`); the pathogens table paginates
  (`WATCHLIST_TABLE_PAGE_SIZE`, row ids keyed by taxid so ALL/MATCH
  callbacks are page-agnostic); organism cards use native `title=` not
  `dbc.Tooltip`; not-detected watched cards render from
  `not-detected-species-store` on first open; `update_genome_stats` skips
  tab switches away from the Watchlist tab. A collapsed `dbc.Collapse`
  MOUNTS its children — never pre-render bulk content into one. Budgets
  pinned in `tests/test_component_budgets.py`.
- **Lazily added pattern-matching components re-fire ALL callbacks.**
  Dash fires an ALL callback when matching components are ADDED, with
  their current values. `toggle_nested_pathogen` ignores fires whose value
  equals the entry's current state and fires whose taxid the manager
  cannot resolve; without both guards, expanding a list bumped tab-state
  and the resulting re-render wiped the expanded content. Apply the same
  guard style to any new value-carrying ALL input that lazy rendering can
  add.
- **Watchlist import is the worker/Store/finalize split** (`handle_upload`
  stages to `watchlists/.pending/`, `import_watchlist_worker` validates
  with progress and copies, `finalize_watchlist_import` owns the session
  side effects through `service.adopt_imported_list`). `validate_and_parse`
  returns the parsed data; one import parses the imported file three times
  counting its first render (the worker, the finalize's discovery of the
  new file and its entries; the render is served from the discovery cache;
  `tests/test_watchlist_upload.py::TestImportParseCount::test_the_imported_file_is_parsed_three_times_with_the_first_render`).
  Before plan 4d the chain parsed it twice and the first render once more.
  The collision confirm keeps only {path, filename} in the pending Store.
  The `/v2` import (`POST /watchlist/imports`) is a job of the server with
  the same steps (`api/watchlist_jobs.py`).

**One alert per watchlist ENTRY, and entry identity is (NCBI taxid, db_taxid).**
`_dedupe_alerts_by_entry` keeps the dominant node per entry so a species row
and its subspecies rows yield one alert. Its key must be the same pair
`_identity_key` stores entries under: the Bioshield list carries *E. coli*,
*E. coli_E* and *E. coli_F* as three entries with distinct database nodes and
the one NCBI taxid 562, and keyed on the taxid alone the dedup collapsed them.
On run R1 of the round-4 audit *E. coli_F* at 11 reads (threshold 10) vanished
from the alarm list behind *E. coli* at 22, and which variant survived flipped
with the frame's row order (batch-tier accumulation vs cumulative report).
Every alert now carries `db_taxid`; regression in
`tests/test_taxid_coordination.py`.

**The entry's own row wins, whatever the reads (2026-12-19; owner question 2
of plan 4g).** "The dominant node" is the row with the most reads, and a
species row contains its subspecies, so a watched subspecies was named at its
species' count: with *F. tularensis* subsp. *holarctica* watched and 350 of
its reads among 600 of the species in each of two samples, the alert read
1,200 reads where its Organisms card read 700, and an acknowledgement recorded
the alert's number. The distinction is the reason for watching a subspecies
(holarctica is Type B, the LVS lineage; tularensis is Type A). Every alert
carries `own_row`, the entry's own report row by
`broad_taxa.row_is_the_entrys_own` (the stricter `entry_owns_row` plus the
entry's own `db_taxid`; a row above species rank keeps the stricter rule,
because a species absent from a database can be mapped to its genus node), and
the dedup keeps that row over any row that contains it, naming the dropped row
in `within_name` and `within_reads`. The ALARM decision is unchanged: any
matched row above the entry's threshold still raises it, so an own row below
the threshold still alarms at the containing row, which the card then names.
`alerts.counted_note` words both cases for Dash and `/v2`
("within Francisella tularensis: 1,200 reads", "counted at Francisella
tularensis"); `AlertCardView.counted_note` carries it. The strict xfail that
recorded the defect
(`tests/test_organisms_watched_matches_verdict.py::test_a_subspecies_entry_is_matched_by_its_own_row_only`)
is now a plain test; fence `tests/test_watched_subspecies_own_row.py`.

**Scale invariants, round 2 (2026-08-24 audit; do not regress).** Round 2
added the barcode axis (24-96 samples) with two acceptance criteria: the
interface never freezes, and the operator always sees progress. The guards:

- **Per-tick work is built once and shared.** Loader cache capacity scales
  with the detected sample count (`set_cache_capacity` in `loader_utils`,
  called from `sample_detector`; a fixed cap of 100 evicted two thirds of
  ~300 live keys at 96 barcodes on every cleanup). Per-sample organism
  attribution goes through `app/utils/organisms_memo.py` — the verdict
  banner, alert panel, dashboard alerts, modal breakdown and popover fill
  all read the one memo (epoch + negative-control keyed; epoch 0 bypasses).
  The validation parser is shared per results dir
  (`get_validation_parser`); construct `BlastValidationParser` directly
  only in tests. Pinned in `tests/test_tick_call_counts.py` (S=96: one
  organisms build across three call sites, zero parser constructions on a
  warm tick, zero globs for the processed count) and
  `tests/test_cache_capacity_scaling.py`.
- **A sample's organism rows live as long as the frame they came from.**
  The memo rebuilds on every epoch, and the epoch moves when any report
  changes, so each rebuild derived every sample's rows again.
  `sample_organism_rows` (`organisms_memo.py`) reuses one sample's rows
  exactly when `load_kraken_data` answers with the frame object its mtime
  cache stored for that sample (`cached_kraken_frame`) and the rows were
  derived from it or from a frame of equal values. A transient answer
  (stand-in, report inside its window, canonical JSON) is never that
  object and is derived every time; `None` (unmeasured) is never cached;
  rows are read-only mappings and the negative-control flag is applied
  per build. Entries hold weak references and are wired into both reset
  paths. Measured 2026-11-28 on this machine (hub, real-time tree of 60
  batches, 129 watched hits, one sample changed per tick, 15 ticks over
  three processes, median): 86.5 -> 67.2 ms at 24 samples, 350.8 -> 263.4 ms
  at 96 (next tick 7.0 -> 5.3 s). A tick on which every sample's files
  moved costs about 0.12 to 0.16 ms more per sample (+2.9 ms at 24 samples
  and +15.6 ms at 96 on the all-changed step, follow-up B review; the
  `equals` check alone measured 0.07 ms). The rest
  of the 96-sample tick is loader filesystem work (per-sample fingerprints,
  report discovery, the freshness walk). Pinned in
  `tests/test_sample_organisms_cache.py` (oracle equivalence, derivation
  counts).
- **The fingerprint keys on `results-dir-path`, not app-config.**
  `derive_results_dir` (callbacks/status.py) emits only when the resolved
  dir actually changes; `compute_results_fingerprint` takes that Store as
  Input with app-config demoted to State. A watchlist toggle must never
  re-walk the results tree (the old app-config Input made every toggle
  fire the whole fingerprint cascade). Pinned in
  `tests/test_fingerprint_dir_gate.py` and the walk-count test in
  `test_tick_call_counts.py`.
- **Browser stores are slim; the state file is full.** No callback writes
  a watchlist block into a `dcc.Store` any more: since plan 4d the
  configuration service's copy holds no `watchlist` key and the follow
  replaces a tab's `app-config` with it (the full form was 96-99% of a
  189-721 kB app-config re-uploaded by 24 per-tick callbacks before round 2
  slimmed it). The layout's initial `app-config` and
  `saved-config-snapshot` (`app/app.py`, `create_app`) are the boot
  configuration without its `watchlist` key, so `app-config` never carries
  a watchlist. The watchlist is persisted in full by the watchlist service's state file
  (`_save_last_session` and `export_config(slim=True)`'s writers are gone).
  The entries snapshot Store carries what the workers need. The taxmap
  store ships `slim_mapping_store_payload`. Budgets pinned in
  `tests/test_payload_budgets.py` (`TestStoreWritersAreSlim`).
- **Click paths never block the request thread without feedback.** Export
  Results, QC plot export, taxonomy lookup, the path pickers and watchlist
  import are `background=True`; Start/Stop run main-process daemon threads
  (`start_async`/`stop_async` — BackendManager owns subprocess handles a
  DiskcacheManager worker process cannot hold) with a transition guard and
  a terminal toast via `surface_backend_transition`. Enable/Disable All
  persists once per batch (`set_entries_enabled`), and watchlist discovery
  consults its corpus-fingerprint cache. Every `background=True` callback
  must declare `running=` or `progress=` —
  `tests/test_background_callback_contract.py` is the fence.
- **Tab gating is display-only.** Sankey/Sunburst, QC figures, the
  per-sample QC table and QC cards skip while their tab is hidden and
  render fresh on activation. The detection chain (status cache, verdict
  banner, alerts, alert panel, readiness, fingerprint) is NEVER gated on
  the visible tab; `tests/test_tab_gating.py` introspects the callback map
  to enforce both directions permanently.
- **Caps hide cards, never state.** The alert panel caps at
  `ALERT_PANEL_CARD_CAP` (30, threat-sorted) with an explicit "…and N
  more" row; attribution popovers fill on open (MATCH callback from the
  memo); overflow organism cards ship as data and render on the Show-more
  click. The verdict banner stays uncapped and aggregate-scoped.

**Round-3 invariants (2026-08-24/25 audit; do not regress).** The
data-volume, memory and truthfulness pass, verified live on a real
realtime run plus failure drills:

- **The verdict knows about run health.** `select_verdict` takes
  `pipeline_error` (from backend `pipeline_status == "error"`; a user
  Stop clears it), `results_dir_lost` (dir previously fingerprinted,
  now unreadable) and `stale_samples` (from `core/utils/staleness.py`,
  fed by the loader's last-good fallback path). Precedence: a detection
  always wins (error noted in its subtitle); `pipeline_error` outranks
  every other state INCLUDING `overall_status_starting` (a crash during
  startup must not show eternal SCREENING); the ERROR run-state
  bypasses the banner's render gate like ACTIVE (the first post-crash
  render is transitional and must not freeze). The exported report has
  the same branch, reading `final_status` that
  `_apply_terminal_workflow_status` records into `.nanometa.run.json`.
  Staleness scopes normalize with realpath (macOS /tmp symlink). The
  registry's log WARNING ("Serving last-good (stale) data ... check disk
  space") waits for the same 30 s grace as the banner's clause: a report
  read while the pipeline rewrites it heals on the next read, and warning
  at the first miss wrote 39 such lines in a two-hour run in which every
  report was sound (2026-11-27). `stale_entries` logs it too, so a
  fallback that is never parsed again (a tree gone quiet) is still logged
  when the banner asks.
- **No background callback may take a per-tick Input.** DiskcacheManager
  spawns an OS process per invocation and leaks parent-side pipe fds
  (~5/spawn, measured 4,500+ pipes in 2 h). Per-tick work runs behind a
  synchronous main-process gate that bumps a due Store
  (`readiness-recompute-due`, `main-results-due`, `qc-stats-due`), and
  the periodic readiness probes run in a daemon thread with no spawn.
  `tests/test_readiness_spawn_gate.py` greps every background decorator
  and fails on `update-interval` Inputs.
- **A background job is ended through the handle `multiprocess` holds
  (2026-11-27).** The leak above was reduced in round 3 and its cause was
  not found until the two-hour soak of the API branch: Dash ends a job
  whose result is collected while its process is still exiting, and a job
  that a newer request replaces, through psutil (kill, then
  `psutil.Process.wait`). For a child process that wait collects the exit
  status, after which `multiprocess` reads the job as unfinished for ever
  (its own poll gets ECHILD) and keeps the Process object with its two pipe
  ends; `multiprocess.active_children()` does not release it. Measured: 43
  to 463 open pipe ends in two hours of a real-time run with two barcodes
  and one tab, about six per arriving file, threads and memory flat.
  `ReapingDiskcacheManager` (`app/utils/background_manager.py`, built in
  `app/app.py`) ends the job through the handle `active_children()`
  returns, so the status is collected where the handle lives and the pipes
  close at once; on the same workload at three files a minute the count
  stayed at 3 for 16 minutes and 48 files. It ends only a live child of
  this process: the job id arrives in the request's query string, and
  Dash's own method kills whatever process that number names. The rule
  above stays, because a spawn per tick still costs a process start per
  tick. Pinned in `tests/test_background_job_reaping.py`, which also holds
  one test that fails when Dash stops keeping the handle, at which point
  the override can go.
- **Batch-axis loaders are cached on immutability.** seqkit batch TSVs
  and kraken batch reports are write-once: per-file frame caches
  (`seqkit_batch_cache`, `_report_frame_cache`) plus the per-sample
  accumulation cache (`report_accumulation.py`, byte-identical via
  contiguous-segment merge with an interleaved-names fallback) make a
  rebuild O(changed sample). That holds on a tick where a report is
  still inside its stability window too, which in real time is the first
  tick after most changes: such a segment is "transient"
  (`_build_segment`), it is used for that answer and not stored, every
  other sample still comes from its cached segment, and
  `aggregate_with_sample_cache` reports `transient` so the caller does
  not cache the aggregate. Until 2026-11-27 one transient segment sent
  the WHOLE aggregate to the uncached loop over every file of every
  sample: 1.4 s per load at 24 samples of 30 batches and 4.5 s at 24 of
  100, against 42 ms and 127 ms now (generated trees). The uncached loop
  remains for the interleaved-names case only. The latest-batch path and the validation
  batch-id enumeration memoize on directory mtimes (adding a file bumps
  the dir mtime; in-place rewrites bump the FILE mtime and are covered
  by per-file keys -- do not swap one for the other).
- **Caches are byte-budgeted and inventoried.** The frame caches honor
  `NANOMETA_FRAME_CACHE_MB` (default 1024) with eager same-path
  supersession. A parsed report is held by the per-file cache AND as the
  last-good stand-in, and it is one object: its bytes are counted once, by
  identity (`_frame_refs`, running total `_frame_bytes`), and budget
  eviction drops the least recently used report from both caches together
  (`_drop_oldest_frame_locked(with_last_good=True)`), which is what frees
  the memory. Old batch reports go first; they are never rewritten and
  need no stand-in. Until 2026-11-27 the budget counted each frame in both
  caches (the old default of 2048 was about 1 GB resident, as 1024 is now)
  and evicted per-file entries first although that freed nothing, so past
  half the budget every new report emptied the per-file cache; and it
  summed every size on each insert, which is quadratic over a cold load
  once the cache holds the whole tree. The per-file frame cache's entry cap follows the number
  of reports the load asks about (`_ensure_frame_cache_capacity`), not
  the sample count: at 24 per sample a barcode with more batches than
  that no longer fitted, and every rebuild of a changed barcode parsed
  its whole history again (100 parses and 293 ms for one new batch at 24
  samples of 100 batches). The cap only grows; the byte budget is what
  evicts on a long run (24 x 100 reports of 300 taxa hold about 60 MB;
  storing a parsed report costs about 0.2 ms whatever the cache holds).
  `_frame_key_by_path` is the one key each path has in the cache, kept in
  step by `_drop_oldest_frame_locked`; without it every insert scanned
  the cache. `_cache_and_return` stores ONE shared frame (consumers
  copy before mutating); every module-level cache must be wired into
  BOTH `clear_all_loader_caches` and `instrument.reset_caches` --
  `tests/test_cache_inventory.py` greps for unwired cache-shaped
  assignments and is the fence. The per-sample organism-row cache
  (`organisms_memo._sample_lists`) is outside the frame byte budget: about
  0.92 MB per 3,100-taxon sample, about 88 MB at 96 samples (follow-up B
  review's probe), bounded by its entry count and by the lifetime of the
  frames it was derived from, not by bytes. The taxpasta table
  (`taxpasta_loader._table_memo`, 2026-11-29) holds the COMPUTED table (top
  taxa x samples) per (folder, top_n) on the tuple of its profiles' keys
  (listed path, realpath, inode, mtime_ns, size, ctime_ns), at most
  `_MEMO_MAX` (8) tables, and no raw row: a first version kept the rows
  (about 90 MB at 96 profiles of 3,100 taxa) and still pivoted them on every
  request (65 ms); the Reports page asks on every run.status. A table built
  while a profile could not be read is kept too, without that profile (a
  rebuild on every call cost about 0.85 s at 96 profiles): a change of
  permissions moves the ctime in the key, so a profile made readable is read
  on the next call, and a transient read failure is remembered until a
  profile of the folder changes
  (`tests/test_taxpasta_cache.py::test_a_never_readable_profile_is_read_once_per_change`,
  `::test_an_unreadable_profile_is_read_again_when_it_changes`). Dash's
  Reports tab reads the same memo since plan 3b (it re-read and pivoted
  every profile per render, `load_taxpasta_long`, now removed).
- **A saturated fingerprint degrades, never freezes.** Past
  `_MAX_FINGERPRINT_FILES` the stat pass stops but the TTL time-bucket
  is folded into the fingerprint, so both cache layers re-validate
  every `CACHE_TTL_SECONDS` instead of serving a late in-place rewrite
  stale forever.

Sources searched in priority order:

1. Project: `{project_dir}/watchlists/*.yaml`
2. User: `NanometaPaths.watchlists` (custom uploads persist here) —
   `<data_dir>/watchlists`, or `<project_dir>/.nanometa/watchlists` when a
   project is set
3. Built-in: `core/config/data/watchlists/*.yaml`

**One watchlist directory, resolved in one place.** The user tier resolves
through `get_watchlists_dir_from_env()` (`core/utils/paths.py`), exposed as
`WatchlistLoader.user_watchlist_dir`. The loader's search path, the GUI upload
callback (`watchlist_tab.handle_upload`), and `BundleManager.export_bundle`
all read it. When all three hard-coded `~/.nanometa/watchlists` instead, a run
started with `--data-dir`/`--project-dir` wrote uploads somewhere the exporter
never looked and the bundle silently shipped without them. `import_watchlist`
refuses a destination filename that already exists or that shadows a built-in
stem (a watchlist is keyed by file stem, so either collision replaces a list
invisibly); pass `overwrite=True` to force. An uploaded entry with neither
`taxid_ncbi` nor `db_taxid` gets a synthetic key from `_stable_pseudo_taxid`
and can never match a Kraken2 report — `find_entries_without_taxid` surfaces
those at upload time. `build_watchlist_yaml` is the inverse (session entries →
v2.0 YAML) behind the Watchlist tab's Download-as-YAML control; it never emits
a synthetic key as `taxid_ncbi`.

Format examples live in `core/config/data/watchlists/` — see any built-in YAML
for the v2.0 schema (pathogens with `taxid_ncbi`, `threat_level`, `bsl_level`,
`alert_threshold`, etc.).

### Taxonomy resolution

`TaxidMapper.generate_mappings()` (`core/taxonomy/taxid_mapping.py`) tries strategies
in order: ExactTaxid -> ExactName -> Variant -> Reclassification -> Fuzzy -> ParentTaxon.
Includes GTDB suffix variants (`_A`...`_Z`) and prefers species-level matches.

Genome download by kingdom: Bacteria/Archaea use GTDB representative genomes
(`isGtdbSpeciesRep`); other kingdoms use NCBI RefSeq. Downloads via NCBI Datasets CLI,
output to `~/.nanometa/genomes/{taxid}.fasta`.

**A GTDB answer is used only when it names the species asked for (2026-12-19;
owner question 3 of plan 4g).** `fetch_gtdb_accession` took the search's first
representative whatever it was called, so an answer for another species was
stored as the watched organism's and confirmation testing aligned against it
(found by reading the code; no case observed with the live service). The
on-demand lookup compared the species since plan 4g; `same_species` now
defaults to True, so the preparation's own search and `download_genomes_batch`
compare it too, GTDB's letter suffixes disregarded (`rows_of_species`,
`core/taxonomy/species_names.py`). A name GTDB spells differently now reads
"could not be fetched" instead of being taken unchecked. GTDB holds no
subspecies, so a subspecies entry is not given the species' representative;
its own number is asked of NCBI, which is the closer reference
(`tests/test_on_demand_genome_lookup.py::test_the_preparations_search_compares_the_species`,
`::test_a_subspecies_is_not_given_the_species_representative`).

### API circuit breaker and taxonomy auto-selection

GTDB and NCBI taxonomy clients in `core/taxonomy/taxonomy_api.py`
share a class-level per-host circuit breaker. After
`_CIRCUIT_FAILURE_THRESHOLD` (default 3) consecutive failures, the
host is short-circuited for the remainder of the process and
subsequent calls return `None` immediately. Default HTTP timeout is
5 s. The breaker is in-memory only — a transient outage does not
persist a disabled flag. The Verify Taxonomy IDs callback in
`watchlist_tab.py` skips the API that cannot resolve the loaded
database's names, so an NCBI run does not stall on a degraded GTDB
endpoint. It reads the *detected* nomenclature via
`_apis_for_database` → `load_profile_for_db`, not a config key; an
undetectable database queries both, since a guess there is what
would strand the run. Operators can still tick both checkboxes for
explicit cross-validation.

### One database profile, two axes

`core/taxonomy/database_profile.py` holds everything the app knows
about a loaded Kraken2 database's taxonomy, in two independent
fields, both detected from the database itself:

- `taxids_are_ncbi` (bool) — may a raw taxid comparison be trusted?
  Gates `ExactTaxidStrategy`, the `db_is_ncbi` shortcuts in both
  `check_organisms` paths, and the confidence scorer's
  `taxid_verified` weight. **Defaults to False**, because trusting an
  unverified taxid names the *wrong organism*, while distrusting a
  good one only skips a shortcut — name matching still runs.
- `nomenclature` (`ncbi` | `gtdb` | `unknown`) — which service can
  resolve these names? Drives the Verify API choice, the genome
  `kingdom="Bacteria"` hint, and whether the GTDB genus-suffix
  variants are generated. **UNKNOWN narrows nothing**: query both,
  generate variants anyway.

This replaced four disagreeing axes — the `kraken_taxonomy` config
key, `DatabaseTaxonomyType`, `TaxonomyType`, and the watchlist YAML's
`taxonomy_mode`. `MIXED` was never read by anything precisely because
one axis was trying to answer both questions; the pair can express it
(`taxids_are_ncbi=False, nomenclature=ncbi`).

Detection lives in `database_indexer._detect_taxids_are_ncbi` (probes
19 well-known taxids, ALL must match) and `_detect_nomenclature`
(a GTDB rank prefix or a single `Genus_A` polyphyly suffix is
conclusive; samples up to 5000 species nodes, *not* an
insertion-order head). `_nomenclature_hints_from_files` is the
fallback for signals the inspect dump lacks. Deliberately not
detected: the directory name, and any default-to-GTDB.

The profile rides `{db_hash}_index.json` (cache version 2.0; a v1
file is discarded and rebuilt, since it holds no name evidence to
migrate from) and is copied onto `{db_hash}_mappings.json`, which is
kept rather than rebuilt because it carries operator verifications.
That copy is load-bearing: background workers load the mappings file
standalone against an empty index singleton. An operator override
lives in a *sibling* `{db_hash}_profile_override.json` so it survives
the index rebuild.

**GTDB variant gating.** GTDB splits polyphyletic genera and suffixes
the parts alphabetically (`Bacillus_A`), and which suffix a genus got
is not derivable, so matching an NCBI name to its GTDB counterpart
means trying all 26 — 78 strings per name. These are no longer built
eagerly: `NormalizedName.variants` keeps ~5 cheap forms and the GTDB
set is a lazy `gtdb_genus_variants` property, appended only via
`all_variants(include_gtdb=profile.generates_gtdb_variants)`. The
three `match_strategies` call sites gate on that. UNKNOWN counts as
"generate": a misdetected GTDB database must still match its
organisms, and a false positive costs only CPU, whereas a false
negative is a missed detection. Measured saving on an NCBI database
(13 of the 14 shipped): 156k fewer string builds per 2000 names.
Regression-covered in `tests/test_database_profile.py`.

The **live name matcher** gates the same way.
`TaxonomyMatcher.build_entry_index(entries, generates_gtdb_variants=...)`
indexes each entry's GTDB genus-suffix forms at the variant tier when the
flag is set, so an NCBI watchlist name (`Bacillus anthracis`) matches a
grafted GTDB report row (`Bacillus_A anthracis`) with no taxid mapping in
hand -- the genus differs, so no cheaper tier bridges them. The flag comes
from `DatabaseProfile.generates_gtdb_variants` at every call site
(`WatchlistManager._entry_match_index`, folded into its index cache key;
`EntryRowResolver` for the export screen; `_custom_name_resolver` for custom
alerts) and is off by default, so the NCBI path stays cheap. Regression in
`tests/test_gtdb_suffix_matching.py`.

**flextaxd / hybrid databases are the normal case.** The in-house field
databases (Bioshield and similar) are built with flextaxd: an NCBI
backbone with finer-resolution clades grafted in, then minimized to fit
a field laptop's RAM. Three consequences the code must respect:

- **The taxid space is hybrid.** Backbone taxa keep real NCBI taxids
  (9606, 2697049); grafted nodes get new ids from a high block
  (4,000,000+ in Bioshield, cleanly separated by a ~300k gap). Nothing
  is renumbered, so `taxids_are_ncbi` is correctly True and the
  exact-taxid shortcut is safe *and valuable* — on a real run it
  rescued four detections whose names have legitimately diverged
  (ICTV renamed SARS-CoV-2 to *Betacoronavirus pandemicum*, *Candida
  auris* to *Candidozyma auris*). **Do not add name verification to
  `ExactTaxidStrategy`** — it would break exactly those.
- **Pathogens live in the grafted region under GTDB names.**
  *Bacillus anthracis* is `Bacillus_A anthracis` at 4005020, not NCBI
  1392. So detection depends on the GTDB genus-suffix variants, which
  is why `nomenclature` detection and variant gating are load-bearing
  here rather than cosmetic.
- **Minimization prunes organisms.** A watchlist entry may not exist
  in the database at all, and an ALL CLEAR for it is not a negative
  result — it is no result. `core/taxonomy/coverage.py`
  (`analyse_coverage`) classifies every watchlist entry as detectable
  / genus-only / ambiguous / absent and the Preparation tab reports it
  after a scan. Measured on a real Bioshield build against the shipped
  watchlists: 108/116 detectable, 3 genus-only, 4 shared nodes, 5
  absent. Entries that name a family (`Adenoviridae`) are not flagged
  as genus-only — a broad match is what they asked for, and crying
  wolf trains operators to skip the report.

`_build_db_taxid_index` returns **all** watchlist keys that resolve to
a database node, not one, because last-writer-wins silently dropped
the rest and made the survivor arbitrary. The first is the match; the
others become `ambiguous_with` on the alert and are rendered by the
verdict banner as "X or Y". This matters clinically: GTDB treats
*Burkholderia mallei* as a lineage within *pseudomallei*, so a
melioidosis case would otherwise be announced as glanders. It is an
upstream taxonomy limitation, unresolved in the flextaxd workflow as
of 2026-07, so the app reports it rather than pretending to resolve
it.

**One pseudo-taxid definition.** `core/taxonomy/pseudo_taxid.py` owns
`PSEUDO_TAXID_BASE`, `is_real_ncbi_taxid` and `stable_pseudo_taxid`.
The constant previously existed in four modules independently. Entries
with no NCBI identity are keyed in this reserved band so an
NCBI-by-taxid call can refuse them — esummary returns HTTP 400 for a
nonexistent taxid, which would trip the shared per-host circuit
breaker for every other organism in the run.

### The application downloads no Kraken2 database

Removed on 2026-12-04 at the owner's request: databases are 8 to 70 GB
and are prepared in advance, outside the application, then named on the
Configuration tab (`kraken_db`) or carried beside a bundle. Gone with it:
the Preparation tab's download card and its five callbacks,
`ConfigService.use_database`, `parse_database_folder`,
`kraken_utils.download_kraken_database`, the bundled download registry
`kraken2_databases.yaml`, the operator registry
`<data_dir>/kraken2_databases.local.yaml` (no longer read; a file left on
disk is ignored) and its Storage Locations row, the `external_kraken2_db`
key and the `external_kraken2_info` list of the shipped `config.yaml`, and
the weekly link-check workflow that checked their URLs. The Preparation tab's
prerequisite alert, shown when the readiness row "Kraken2 Database"
fails, states this and opens the Configuration tab
(`DATABASE_PREREQUISITE`). The Dash worker had stopped working before the
removal: it declared no `progress=`, so Dash called it without
`set_progress` and it raised `TypeError` at once, which its unit test hid
by passing `None` itself.

**The process's taxid mappings follow the mapping file (2026-12-04; do not
regress).** `live_mappings.load_live_mappings` loads the configured database's
`<db_hash>_mappings.json` into the process's collection
(`set_mapping_collection`, with the profile override applied) whenever
the mapping file or `<db_hash>_profile_override.json` changed since the
last load (`_mappings_key`: database, mappings folder, database hash and
both files' (mtime_ns, size, inode, ctime_ns); the hash is memoised on
`hash.k2d`'s stamp because it reads 64 kB), under one lock (a slower load
of an older version must not finish last). A database without a mapping
file (a deleted file, a switch to a database not scanned yet) CLEARS the
collection (`NO_MAPPINGS`): another database's mappings and profile
(`taxids_are_ncbi`) must not stay in use. The scan's statistics and
coverage in `taxmap-database-info` are carried over for the same database,
because a reload cannot recompute them (`build_db_info`).
`initialize_taxid_mappings` calls it on every polling tick (four
filesystem calls when nothing moved), the API server calls it when it
starts and after every configuration change, in a thread of its own
(`load_configured_mappings`; a session used through `/v2` alone read "No
database scanned" after a restart until 2026-12-13,
`tests/test_mappings_follow_the_server.py`), and
`adopt_scanned_mappings` (Input `taxmap-rescan-complete`) calls it as soon
as a Scan Database finishes. Scan Database, Run Preparation and
"Regenerate mappings" run in background workers, separate processes that
write the file without touching the app's collection: keyed on the
database path alone, a scan reached detection, Start and the exports only
after a restart or a database switch. A scan with no database or a
database that cannot be loaded says so (`SCAN_NEEDS_DATABASE`,
`SCAN_LOAD_FAILED`); it used to end with only a log line. Pinned in
`tests/test_live_mappings_follow_the_file.py`. The per-tab limit of the
three taxid-mapping Stores is unchanged (strict xfail in
`tests/test_process_memos_per_tab.py`).

## Preparation

**One engine, stage records, one lock (plan 4e, 2026-12-04; do not
regress).** Note: `docs/audit/react-preparation-phase4e-2026-12-04.md`;
checklist `docs/parity/preparation.md`. Before plan 4e Dash's Run
Preparation, its Advanced cards, the Deploy Offline wizard (removed in
plan 4f) and `nanometa-prepare deploy` each drove the engine's private `_run_*` methods,
in separate processes, with no lock; a stage that partly failed (genomes
that could not be fetched) read green, genomes were fetched for switched-off
organisms (F5) and counted under another taxid than the one they were
fetched under (F4), and a cancelled worker could leave a half-written FASTA
or BLAST database that read as present.

- **Stages and records** (`core/workflow/preparation_records.py`,
  `mobile_lab_preparer.py`). Eight stages, by their `PrepStage` values:
  `verify_db`, `build_index`, `generate_mappings`, `download_genomes`,
  `build_blast_dbs`, `cache_taxonomy`, `check_tools`, `readiness_check`
  (labels `STAGE_LABELS`). `MobileLabPreparer.run_stage(stage, *,
  skip_existing, cancelled)` and `run_all(*, skip_existing, cancelled,
  on_record)` are the only entry points: Dash, the `/v2` jobs and the
  command line call them, and `tests/test_preparation_dash_records.py::test_no_module_calls_a_private_stage_method`
  is the fence. Each returns a `StageRecord {stage, level, sentence,
  details, counts, finished_at}`, `level` one of `done`, `warnings`,
  `failed`, `skipped`, `cancelled`; it never raises for its work
  (`StageFailure` carries a path-free sentence; any other exception reads
  "<label> failed: <Type> (see the log)."). No record text names a path
  (a readiness reason with a path separator is reduced to the check's
  name). Run alone, every stage but the genome and BLAST stages redoes its
  work; Run All with `skip_existing` (default on) skips the index, the
  mappings and the taxonomy snapshot when they exist. The genome stage
  never fetches a present genome and reads `warnings` naming each genome
  it could not fetch; the BLAST stage builds missing databases, retries
  failed ones and never rebuilds a complete one (D1). A failed `verify_db`
  or `build_index` stops Run All (`CRITICAL_STAGES`, `run_succeeded`).
  Genomes and BLAST databases cover the switched-on watchlist only; taxid
  mappings cover every entry, so an organism switched on later already has
  its mapping (F5). An organism's genome is named by
  `genome_taxid_for_entry` (database taxid first) for counting, fetching,
  the one-row download and deleting (F4). Pinned in
  `tests/test_preparation_stages.py`. The launch's
  `pipeline_input/pathogen_genomes.json` follows the same rule
  (2026-12-13; do not regress): it is built per entry
  (`GenomeDownloadManager.generate_pathogen_genomes_json(species)`), key
  the node the reads are extracted for, genome the one cached under the
  entry's `genome_taxid` (its own database taxid, else its taxid), then
  the node's; where entries share a node, the node's own entry decides.
  It was built through an NCBI taxid -> node map, so entries sharing an
  NCBI taxid collapsed to the last one, and the genome was looked up by
  NCBI taxid first: on the Phase 5 rehearsal 120 of 129 entries reached
  the pipeline, E. coli (1,528 reads), E. coli_E, B. mallei subsp.
  mallei and Brucella melitensis subsp. melitensis were never
  confirmation-tested, and 20 nodes were checked against an older
  NCBI-numbered file instead of the genome Preparation had fetched
  (`tests/test_pathogen_genomes_forks.py`).
- **The records file** `<project state>/preparation_results.json`
  (`core/workflow/preparation_state.py`, `read_records`, `write_record`)
  holds each stage's last record, whichever process ran it, and survives a
  restart. It is written under the lock (temporary file in the same folder,
  fsync, `os.replace`); a damaged record is skipped and logged once per
  file version, never a `TypeError`. A stage that never started because a
  cancel came first writes no record; one that started and was cancelled
  writes its `cancelled` record (R3). Dash's Cancel ends its worker
  process, so the stage it interrupted writes nothing.
- **One preparation at a time per installation** (D3). Every preparation
  takes an exclusive, non-blocking `fcntl.flock` on
  `<data_dir>/preparation.lock` (`preparation_lock(data_dir, holder,
  what)`): the installation's, not a project's, because the genome cache,
  the BLAST databases and the taxonomy snapshot are shared by every
  project. The lock file records the holder (`v2`, `dash`, `cli`) and what
  runs; a second start is refused at once with `busy_sentence` naming them
  (`PreparationBusy`), never queued. Holders: the `/v2` jobs
  (`api/preparation_jobs.py`), every Dash worker that prepares (Run
  Preparation, Scan Database, Download Missing, the one-row download,
  Build Search Index, the imports, Regenerate mappings, the bundle export
  and import, and the deletes, which write no record), through
  `app/tabs/preparation_stage_runs.py`, and `nanometa-prepare deploy`,
  `export` and `import`. Since plan 4f the lock covers the bundle export and
  import too (`what` "Export bundle" / "Import bundle", see "Offline
  Deployment"). `holding()` is not re-entrant since plan 4f: the wizard's
  Run All was its only nested caller (R7 of plan 4e), and
  `adopt_imported_bundle` takes `lock_held=True` from a caller that already
  holds it. Read routes never take it.
  The flock itself is `core/workflow/process_lock.py`, which the on-demand
  validation's lock uses too. `current_holder` reads the record first and
  probes with `LOCK_SH` only when one exists. A record outlives a holder that
  was killed (a Dash Cancel ends its worker, a crash), so a reader's probe
  could make the next start read that dead holder as running; a start is
  refused at once only when the record names a live process (its id and its
  creation time, within `CREATED_TOLERANCE_S`, so a reused id is not taken
  for the holder; `process_lock.process_alive`), and otherwise retries the
  flock six times at 10 ms (`TAKE_ATTEMPTS`; final review of plan 4e, A-m1,
  `::test_a_record_left_by_a_cancelled_holder_does_not_refuse_a_start`).
  A child forked while a lock is held closes its copy of the descriptor
  (`tests/test_validation_lock.py::test_a_forked_child_does_not_keep_the_lock`).
  Pinned in `tests/test_preparation_state.py` (including a spawn-process
  test) and `tests/e2e/test_v2_preparation.py::test_v2_and_dash_refuse_each_other_while_one_runs`.
- **Outputs are complete or absent** (`core/utils/genome_files.py`). A
  genome FASTA (download, zip member, import) is written as
  `.<name>.<random>.partial` in the genomes folder, fsynced, validated and
  renamed; a BLAST database is built in `<blast>/.build-<taxid>-<random>/`
  and its files renamed into place with the header (`.nhr`, or `.nal`) last,
  so `has_blast_db` reads false until the set is whole; the index and the
  mappings files go through `atomic_write_json`; `inspect.txt` (which every
  later index build trusts) is streamed into a temporary file in the
  database folder and renamed only when kraken2-inspect succeeds, and the
  taxonomy snapshot is written with `atomic_write_text` and raises when the
  write fails, so its stage records `warnings` (final review, A-I3, A-m4;
  `tests/test_inspect_file_atomic.py`). A cancel is checked between
  stages, genomes, BLAST builds and imported files; genomes are fetched at
  most three at a time, the fetches in progress finish and no new one starts
  (D4, R1). Leftovers of a killed write (a `.partial` file, a `.build-*`
  folder) match nothing a reader scans for, and `sweep_leftovers` removes
  those older than one hour when a `GenomeDownloadManager` is built with
  `scan=True` (a download and makeblastdb time out after 600 and 300 s, so
  an hour never removes a write in progress). Pinned in
  `tests/test_preparation_outputs_atomic.py`.
- **A read or a delete never builds a genome manager.** Building a
  `GenomeDownloadManager` with `scan=True` (the default, and what
  `get_genome_manager` does for a folder it has no manager for) runs
  `_scan_existing_genomes`, which can look a name up at NCBI and runs
  makeblastdb for every genome without a BLAST database (352 files from one
  `GET /preparation` in Task 7's test before the fix). The view reads the
  cache through `viewmodels/preparation_genomes.genome_cache(cache_dir)`:
  the held manager when it serves that folder, else a `CacheReader` that
  reads `genome_metadata.json` and stats the files, creating, sweeping and
  building nothing and never replacing the singleton. A delete uses
  `api/preparation_jobs.deleting_manager_for`: the shared manager when it
  serves exactly the counted folder (`genome_cache_dir` or the data folder),
  else `GenomeDownloadManager(folder, scan=False)`, which loads the metadata
  only. Delete All removes the files genome by genome and saves the
  metadata once (`_forget`); `_save_metadata` used to merge a deleted
  genome back from the file, so Delete All's count never fell (fixed for
  Dash too). Pinned in
  `tests/test_api_preparation.py::test_a_read_changes_nothing_in_the_genome_cache`,
  `tests/test_api_preparation_writes.py::test_a_delete_builds_no_manager_and_runs_no_makeblastdb`,
  `tests/test_preparation_outputs_atomic.py::test_delete_all_saves_the_metadata_once`.
- **Deletes are refused during an analysis** (D13, `delete_refusal`): Delete
  one and Delete all, in both interfaces, while a run is active or starting
  or an on-demand validation runs, whichever interface or instance started it
  (read from the validation lock since plan 4g;
  `preparation_texts.activity_refusal(status, data_dir, ...)`, shared with the
  bundle import;
  `tests/test_validation_lock.py::test_deletes_and_imports_are_refused_for_either_interfaces_validation`). Delete all carries the count
  its confirmation showed and is refused with the new count when it
  differs, nothing deleted; the confirmation names how many genomes belong
  to no switched-on organism (F6).
- **The app's state follows a preparation.** `live_mappings.after_preparation(config)`
  (`core/taxonomy/live_mappings.py`, never raises) loads the mappings of
  the configured database (`load_live_mappings`) and re-reads the genome
  metadata of the held manager when it serves the configured folder (it
  never builds one: a build scans and runs makeblastdb in the caller's
  thread; A-m6). Every `/v2` job calls it at its end, in the app's
  process, so the mapping collection, the database profile and the genome
  manager are the app's at once, and then resubmits readiness with the
  genome set changed, as a delete does (B-M3); Dash calls it from the
  main-process callback `follow_finished_preparation`
  (`preparation-finished`, written by every Dash worker that prepares,
  the one-row download included, A-m2).
  `reload_metadata` keeps a genome held in memory that the file does not
  list yet while its FASTA is on disk: a batch download saves the file
  once, at its end, and a Dash follow in between dropped the genomes a
  `/v2` job had fetched, whose BLAST databases were then never built
  (A-I1, `tests/test_preparation_outputs_atomic.py::test_a_reload_during_a_batch_keeps_the_genomes_it_fetched`).
  The state hub keys its verdict and `config.changed` on
  `database_profile.matching_inputs()` (the mapping collection's signature
  and the profile's two flags, in-memory reads), so a mapping generation,
  Run All or profile override from either interface recomputes the verdict
  and every `/v2` page refetches (B-I1,
  `tests/test_state_hub.py::TestConfigChanged::test_a_mapping_or_profile_change_republishes_the_verdict`).
  Imported by Dash, so it imports no pydantic and no `api/` module.
- **An open Dash tab follows a change made elsewhere** (Task 11b, R14,
  R15; `app/tabs/preparation_follow.py`). `follow_preparation_elsewhere` is
  a main-process gate (Inputs `update-interval` and `job-announced`) that
  compares the stamps (mtime_ns, size, inode) of the records file and of
  `<genome cache>/genome_metadata.json` with the tab's `preparation-seen`
  Store. A quiet tick is two `os.stat` calls and `PreventUpdate`
  (`tests/test_preparation_dash_follows.py::test_the_follow_gate_is_main_process_and_cheap`);
  while the card states a running preparation it also reads the lock
  record each tick, so the end is followed. When a stamp moved it runs
  `after_preparation`, bumps `genome-download-complete` (the genome
  statistics, the readiness gate and the stage list follow it) and, when
  the records file moved, gives the tab's three mapping Stores the
  collection in use (`live_store_payloads`): the load that made it live
  answered another caller, so the tab's own polling load found nothing
  changed. `render_last_records` draws each stage's last record on the Run
  Preparation card ("Not run" without one) and the busy sentence; it never
  advances the stamps: only the gate writes them, after it followed (a tab
  switch, and then a Dash worker's own bump of `genome-download-complete`,
  had swallowed a change,
  `::test_a_tab_switch_does_not_swallow_a_change_made_elsewhere`,
  `::test_a_render_from_a_dash_action_does_not_advance_the_stamps`; the
  cost is one extra follow after a Dash action).
  `sse_client.js` writes `job-announced` on `job.done` (no `sse-tick` bump),
  so a `/v2` job's end reaches the tab at once; the polling tick is the
  fallback. Measured: 4.2 to 5.6 s from a `/v2` Run All's end to the open
  Dash tab showing its records and genome counts (Task 11b, five runs),
  4.59 s after the Task 11b fix round.

## Validation System

Two validation sub-tabs:
- **BLAST** — read-centric: identity scores, distribution plot, stats table
- **Minimap2/Coverage** — genome-centric: depth chart, cumulative curve, histogram, mapq filter

**One status rule for the badge, the alert, the report and the Validation
page (ruling R19 of plan 4g; do not regress).** The BLAST badge of an organism
card, an alert card's validation, the Pathogen Report's and the outcome of an
on-demand validation state `ValidationResult.determine_status`, worded for a
badge by `validation_levels.badge_level`. Until plan 4g the badge had a rule of
its own that asked only for the share of validated reads, so a result could
read "BLAST Verified" on the Organisms page and Partial on the Validation
page. "Verified" now needs at least 80% of the reads validated
(`VALIDATED_RATE`), a mean identity of at least 90%
(`MIN_IDENTITY_FOR_CONFIRMED`) and at least 10 validated reads
(`MIN_READS_FOR_CONFIRMED`); some organisms that read "BLAST Verified" before
now read "Partial Match"
(`tests/test_badge_level_is_the_pages_status.py::test_the_badge_level_is_the_pages_status`).
`validation_loaders.load_blast_validation_data(main_dir, watchlist, sample,
taxids_are_ncbi=)` reads the shared `ValidationParser` and keeps no cache of
its own; for All Samples an organism's badge states the sample with the most
reads checked. An unwatched organism's result is shown on its row too
(`OrganismRowView.validation`).

**Under which taxid a result stands has one definition** (ruling R17,
`core/taxonomy/validation_taxids.py`). nanometanf names a result by the report
taxid it checked, on a flextaxd or GTDB build the grafted node (*B. anthracis*
is `Bacillus_A anthracis` at 4005020, not NCBI 1392), so matching on the NCBI
taxid alone showed `no_data` for exactly the grafted select agents. The order
is the taxid the reads are counted under, then the entry's database taxid, or
the node the taxid mapping gives for an entry that names none; the entry's
NCBI taxid only on a database whose taxids are NCBI's, for an entry without a
node, and when no row and no other watched entry has that number. A number
that could be another organism's is not tried: the E. coli forks share NCBI
taxid 562, and a check of one says nothing about the others
(`tests/test_on_demand_results_shown.py::test_the_taxids_a_result_is_looked_up_by`,
`::test_a_fork_never_shows_its_siblings_result`,
`::test_a_grafted_agents_alert_shows_its_validation`,
`tests/test_organisms_dual_rendering.py::test_a_grafted_watched_organism_shows_its_blast_result`,
`tests/test_validation_loaders.py::TestFlextaxdDbTaxidMatch`).

**A pair's own files win over an older aggregate (ruling R18 of plan 4g; do not
regress).** The aggregate is written once, when a run or an on-demand check
ends, while a real-time run rewrites each pair's files for every batch; after
a Continue the aggregate is the older of the two until the session ends, and
for good when the run is stopped. The parser takes a pair from its own files
when they are more than 60 s newer than the aggregate (`PUBLISH_DELAY_S`,
`core/parsers/pair_files.py`; the margin covers a pair whose files land just
after the aggregate made from them), and from the aggregate otherwise
(`tests/test_newest_validation_result.py::test_a_result_newer_than_the_aggregate_is_the_one_shown`,
`::test_the_aggregate_of_a_finished_run_decides`).

**Result-loading priority** (`ValidationParser.get_validation_results`): the
aggregate `validation/validation_results.json` is authoritative for the
`(sample, taxid, method)` tuples it lists, but it does **not** short-circuit the
on-disk scan. The parser seeds its result list from the aggregate, then ALWAYS
also scans the individual per-(sample, taxid) files — `blast/*.blast.tsv` *and*
`minimap2/*.minimap2_stats.json` — and merges in any `(sample, taxid, method)`
the aggregate did not already cover (method class = "minimap2" vs everything-else
= "blast"). BLAST and minimap2 are distinct methods for the same pair, so the
disk files supplement the aggregate rather than dedup against it across methods.

This symmetry is load-bearing: nanometanf's aggregator
(`aggregate_validation_results`) keys entries by stats-file glob, so a
`(sample, taxid)` whose blast stats did not reach the aggregator work dir — or
whose blast key was dropped by a realtime cumulative join — appears as a
**minimap2-only** entry in `validation_results.json` while its `blast.tsv` still
lands on disk. The earlier code returned the aggregate whole the moment it was
non-empty (`if aggregate_results: return`), so a minimap2-only aggregate hid the
on-disk BLAST entirely: Coverage sub-tab populated, BLAST sub-tab empty — the
exact "users don't see BLAST validation" report. The minimap2 individual-file
path (`core/parsers/minimap2_stats.py`, added in the 2026-06-02 audit after the
Coverage tab went blank mid-run) already ran unconditionally and deduped only
against existing *minimap2* entries by `(sample, taxid)`; the blast.tsv scan now
does the same, deduping only against existing *blast*-class entries so a
minimap2 entry never blocks a blast.tsv. Regression-covered in
`tests/test_blast_validation_parser.py::TestAggregateWinsHidesBlast` (minimap2-
only aggregate + on-disk blast.tsv must surface both) and the synthetic
`barcode05/263` fixture (`tests/validation/`), which carries exactly that shape.

**The parser's result cache is fingerprinted by a digest, not the newest
mtime** (2026-12-01, plan 3f Task 9b). `_validation_dir_fingerprint` returns
(newest mtime, entry count, sum of mtime_ns, sum of sizes, sum of name hashes)
over `validation_dir`, `validation/blast`, `validation/minimap2` (each scanned
once, flat) and the aggregate file
(`_stat_digest`, no system call beyond the stats the maximum needed). The
newest mtime alone missed a pair file added with an older mtime (an
mtime-preserving copy, or tasks finishing out of order) and a removal of any
file but the newest, until something newer changed. (`on_demand_validation/`
was in it from plan 3f to plan 4g; no result is read from that folder any
more.) Measured at 129 x 24 (12,386 entries): 70.5 to 74.0 ms
per call before, 41.1 to 42.4 ms after (load 7 to 14). Within one freshness
epoch the fingerprint is reused (`_cached_fingerprint`), so the epoch's own
blind spot applies (see "Known limits of Phase 3f"). The digest uses `hash()`
of a name, which is randomised per process: never persist it. Pinned in
`tests/test_blast_validation_parser.py::TestFingerprintSeesAddedAndRemovedFiles`
and `tests/test_viewmodels_validation_coverage.py::test_a_coverage_result_added_with_an_older_mtime_is_shown`.

### Realtime cumulative validation + per-batch drill-down

In realtime mode the pipeline keeps a run-so-far cumulative view per
`(sample, taxid)` instead of overwriting each batch (the prior behaviour, where a
later empty batch reset a confirmed organism to 0). Layout:

- **Cumulative (canonical flat):** `validation/{minimap2,blast}/<sample>_taxid<tid>.{paf,blast.tsv,*_stats.json}`
  — kept current each batch by nanometanf's `validation_cumulative_aggregator`
  module (each aggregation receives the complete batch set seen so far —
  scan/state, no publish-dir read-back — so a concurrent batch cannot erase an
  earlier one; coverage breadth is recomputed since it is not additive,
  `total_reads` summed over the batch stats). The GUI reads these by default.
  The aggregate `validation/validation_results.json` is different: with the
  default `validation_aggregate_interval = 0` it is written ONCE at session
  end. The GUI stays live mid-run through the per-pair files above (the
  ValidationParser always scans them, and its cache fingerprint tracks their
  in-place rewrites).
- **Per-batch (preserved):** `validation/{minimap2,blast}/batch/<sample>_taxid<tid>_<batch_id>.*`
  — every batch retained for drill-down. `batch_id` is the realtime batch index.

GUI side: a "View: Cumulative / Single batch" toggle (hidden unless a `batch/`
dir exists) drives `get_validation_results(batch_id=…)` and the coverage
detail's PAF (`validation_coverage_detail.paf_path_for(..., batch)`, the one
file rule of both interfaces since plan 3f); batch results come from
`core/parsers/validation_batch.py`. In batch processing mode (no `meta.batch_id`)
nothing changes — the flat file is the result and the aggregator is skipped.
Added 2026-06-02 (nanometanf + nanometa_live `validation-cumulative-realtime`).

### On-demand validation

Rewritten by plan 4g (2026-12-10); note
`docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md`. One engine
(`core/workflow/on_demand_validator.py`, `OnDemandValidator.validate(target,
config, *, held, cancelled, say)`) behind Dash's dialog and the `/v2` job. It
returns a `ValidationOutcome` or raises `ValidationCancelled` or
`ValidationFailed`, whose sentence names no path.

- **Its results are the pipeline's files.** The engine runs `nextflow run
  -resume --validation_only` against the run's results folder and reads
  `<results>/validation/` back through the shared `ValidationParser`. It
  writes no figures of its own, and nothing under `on_demand_validation/`
  replaces a pipeline result any more: that rule let an earlier check's
  numbers stand in for a later one
  (`tests/test_on_demand_run.py::test_a_validation_writes_no_record_of_its_figures`,
  `tests/test_on_demand_results_shown.py::test_a_second_check_shows_its_own_figures`,
  `::test_an_old_record_replaces_nothing_and_adds_no_sample_all`).
  `on_demand_validation/checks.tsv` records only that a check succeeded, from
  which the card says "Checked on demand <time>" while the files are still that
  check's own.
- **A check that failed inside a successful launch is not a result.**
  nanometanf isolates a failing task and ends with exit 0. The engine compares
  the lost-input markers before and after the launch
  (`on_demand_failures.py`); a failed check is named, and the file an earlier
  check left is not given as the new one
  (`tests/test_on_demand_failed_parts.py::test_an_earlier_result_does_not_stand_in_for_a_failed_check`).
- **One validation at a time per installation**, under
  `<data_dir>/validation.lock` (`core/workflow/validation_lock.py`; holder
  `v2` or `dash`, the organism, a token, the Nextflow process). A holder that
  was killed while its Nextflow lives still counts, and the sentence names the
  process id (`tests/test_validation_lock.py::test_a_second_validation_is_refused_naming_the_first`,
  `::test_a_live_child_of_a_killed_holder_still_counts`).
- **Take, then check.** An analysis and a validation share the launch folder,
  the work folder and the results folder, so they exclude each other.
  `BackendManager._claim_results_folder` takes the run lock
  (`<results>/.nanometa.lock`, `core/workflow/run_lock.py`) and then reads the
  validation lock; a validation takes its own lock and then asks for a run
  that is starting or running, an orphan pipeline, the run lock and a bundle
  import (`viewmodels/on_demand.refusal`). Each takes before it looks, so at
  least one of two that start at once sees the other, and when both do neither
  launches (`::test_a_start_and_a_validation_at_once_never_both_launch`).
  Asking first and taking afterwards would leave a window. `plan_start`
  refuses with `validation_running`
  (`::test_start_is_refused_while_a_validation_runs`), and so do genome
  deletes and the bundle import, in both interfaces and on the command line.
- **Where it is offered**: confirmation testing on (`blast_validation`), at
  least `min_reads_for_validation` reads, and a species, or a watched organism
  at any rank its entry matched (`on_demand_helpers.validation_offered`;
  `tests/test_on_demand_results_shown.py::test_where_validate_is_offered`).
  `viewmodels/on_demand.py` decides the offer and every refusal for both
  interfaces; `REFUSAL_CODES` is the order they are asked in. A reason that
  ends without an event (another instance's run or validation, an import)
  carries `recheck`, and the browser asks again every 10 s. A run lock that
  cannot be opened is a reason of its own (`lock_unread`), never "an analysis
  is running".
- **The genome is the organism's, never the number's** (rulings R14 to R16;
  `on_demand_genomes.py`). An unwatched row's taxid says nothing about what it
  is in another numbering, so its genome is looked up by name only, NCBI
  first, then GTDB where the row must be of the species asked for, and is kept
  in `<genomes>/on_demand/<number>_<slug>_<8 hex>.fasta`, apart from the
  shared cache, whose `<taxid>.fasta` the next main run would use for whichever
  entry has that number. A watched entry's genome is the preparation's. Offline
  mode fetches none. The preparation lock is held for the fetch only
  (`tests/test_on_demand_run.py::test_a_database_only_taxid_is_never_sent_to_ncbi`,
  `::test_the_fetch_holds_the_preparation_lock_for_the_fetch_only`,
  `tests/test_on_demand_genome_lookup.py::test_gtdbs_row_of_another_species_is_not_used`,
  `::test_the_preparation_does_not_take_an_unwatched_rows_genome`).
- **Cancel ends the pipeline.** Nextflow runs through `run_child` (its own
  process group, SIGTERM, SIGKILL after 10 s). A cancel is a request file
  beside the lock that names the token (`ask_cancel`), so any Dash page can
  cancel a validation that another Dash page started, also after a reload; one
  started from `/v2` is cancelled there, through its job. Dash's dialog uses
  no Dash `cancel=`, which would end the worker and leave its Nextflow running
  (`tests/test_on_demand_run.py::test_a_cancel_ends_nextflow_and_its_child`,
  `::test_a_cancel_asked_in_another_process_reaches_the_validation`,
  `tests/test_on_demand_dash.py::test_cancel_is_no_dash_cancel`). Closing the
  dialog leaves the validation running and says so. An application that stops
  cancels its validation and waits up to 15 s (`validation_worker.ending_validation`
  for Dash's, `JobManager.shutdown` for the job).
- **A launch checks the organism asked for, and the aggregate keeps the
  others (2026-12-13; do not regress).** `pathogen_genomes.launch.json` names
  that organism's genome alone and `--taxids_to_validate` its taxid
  (`pathogen_genomes_store.py`). nanometanf rebuilds
  `validation/validation_results.json` over the organisms a launch checks, so
  the launch also hands a copy of the run's aggregate,
  `on_demand_validation/previous_validation_results.json`
  (`--validation_previous_aggregate`, nanometanf 1.12.1), whose entries for
  every other organism the pipeline carries over unchanged; none is handed
  when the run has no readable aggregate. Until then each launch named every
  organism of the run and of the earlier checks (the cumulative
  `pathogen_genomes.json`, no longer read or written): in a chunked batch run
  the main run's tasks carry a chunk number and never served the cache, so a
  check ran every confirmation again (64, with a 1 h 38 min BLAST, on the
  Phase 5 rehearsal) and passed the 30 min limit. Narrowing the aggregate
  instead was rejected: the per-pair files differ from it (mean identity, the
  name, three minimap2 results Confirmed against Partial on the rehearsal's
  results) (`tests/test_on_demand_run.py::test_a_launch_names_only_the_organism_asked_for`,
  `::test_the_other_organisms_stay_in_the_aggregate`; nanometanf
  `modules/local/aggregate_validation_results/tests`, "an earlier aggregate
  keeps the organisms not checked now").

**The launch must share the main run's resume context** (2026-08-18): `-resume`
resolves through `<launch dir>/.nextflow/history` and the `-work-dir` task
cache, so `resolve_launch_context` launches from `data_dir` with
`-work-dir <data_dir>/work`, exactly matching `NextflowManager`. Sharing only
the outdir shares nothing `-resume` reads
(`::test_the_command_resumes_the_main_run`).

**A validation uses the confirmation settings its run was made with (ruling
R29 of plan 4g; do not regress)** (`core/workflow/confirmation_settings.py`).
Identity, hit rate, e-value, MAPQ, preset and the consensus settings are
inputs of the validation tasks: with other values a repeated check misses the
cache and is published over the run's files. The command used to send none, so the
pipeline's defaults applied (MAPQ 10 where the GUI sends 30). It now hands over
`-params-file <results>/on_demand_validation/confirmation_params.launch.json`,
built by `parameter_mapping.confirmation_params`, the function the main launch
uses, so the types are equal too (`90` and `90.0` are different inputs), from
the values `.nanometa.run.json` recorded (`analysis_settings`), else the
configuration's. A new setting that a validation task takes goes into that
function and into `CONFIRMATION_SETTING_KEYS`. When the configuration differs
from what the run recorded, the dialog names the settings (`OnDemandOffer.note`)
(`tests/test_on_demand_confirmation_settings.py`). Checked in `-stub` mode with
nanometanf on 2026-12-10: a second organism, with a changed configuration, left
the first one's 5 tasks cached.

**The env build is inside the failed-result path, not above it.**
`NextflowManager._build_nextflow_env` `raise`s `RuntimeError` in offline mode
when a configured conda cache is missing (a moved or not-yet-restored bundle).
It must stay inside the `try`, so that it becomes a `ValidationFailed` with a
sentence and a log, never an unhandled exception
(`tests/test_on_demand_validator_offline_env.py::test_an_environment_that_cannot_be_built_is_a_failure`).
A failure writes the command, the folder and the output to
`<results>/logs/on_demand_validation_<stamp>.log` (`write_failure_log`); a
cancel writes none.

**What it needs on disk**: a configured `pipeline_source` and per-read output.
`--validation_only` finds samples from `*.kraken2.classified.fastq.gz` in
`--kraken2_output_dir` (stem = sample id); without any the engine points
`--reads_dir` at the input folder, whose flat glob cannot see `by_barcode`
subfolders. nanometanf publishes those files for the incremental classifier
branch, which every GUI run takes, from the final aggregation when
`save_output_fastqs` is set: since `596a305`, contained in v1.12.0, the
GUI's floor. `parameter_mapping` sets `save_reads_assignment` and
`save_output_fastqs` when validation is on or the config asks for them. A run
that was stopped, or ran without confirmation testing, may have kept none; the
offer then says so (`no_reads`).

### Durable invariants in the validation pipeline

- `subworkflows/local/validation/main.nf` coerces `taxids_to_validate` to string before `.split()`. Nextflow's CLI parser silently promotes all-digit single values to `Integer` regardless of schema; coercion is required for single-taxid GUI calls. nf-schema (2.7.2+) applies the same cast to every command-line AND params-file string before it checks the type, so nanometanf's schema types the parameter `["string", "integer"]` (since 1.12.0dev); typed as string alone it refused the single-taxid `-params-file` the GUI writes for a run with one watched organism. `sample_name` is typed the same way since nanometanf 1.12.0dev (both of its call sites coerce to String, so `007` stays `007`), and `create_nextflow_params` sends it as a string whatever the config carried. nanometanf's `--validation_only` entry runs `PIPELINE_INITIALISATION` since 1.12.0dev as well, so the on-demand launch IS schema-validated now: validation-only is the fifth input mode (`--validation_only` with `--kraken2_output_dir` and `--reads_dir`) and needs no `--kraken2_db`.
- `modules/local/minimap2_validation/main.nf` double-escapes `\\n` in the awk JSON writer because bare `\n` in a Groovy triple-quoted string expands at parse time.
- `modules/local/blastn_validation/main.nf` deduplicates BLAST hits by `qseqid` so `hit_rate` stays bounded to `[0, 1]`. Counting raw HSPs produces hit rates above 1.
- **BLAST checks at most `blast_max_reads` reads per task (nanometanf 1.12.1, default 500; 0 checks every read; 2026-12-13).** BLAST against a large reference costs about a second per read: 7,843 reads of the ricin barcode against a ~350 Mb plant genome took 1 h 38 min on the Phase 5 rehearsal. Above the cap a task checks a random subsample drawn with `seqtk sample -s 11` (the same reads on a resumed run); minimap2 still aligns every read. `blast_stats.json` then holds `total_reads` = the reads checked (the denominator of `hit_rate`), `reads_available` and `subsampled`, and the aggregate `blast_reads_checked`, `blast_reads_available` and `blast_subsampled`. The GUI takes the reads checked as the denominator on both paths (`ValidationResult.reads_available`, `_blast_subsample`, `apply_blast_stats`): against every read a clean 450 of 500 read 6% and Low Confidence. The Validation page's reads text and the Organisms badges add ", a random subsample of N" (`validation_levels.subsample_clause`; `tests/test_blast_subsample.py`). The per-read detail reads the hit table, which then holds the subsample's reads only, and its note says so (`validation_reads.subsample_note`, in `horizon_note`). In a chunked batch run or in real time the cap applies per chunk or batch, and the cumulative aggregator sums both counts.

## Offline Deployment

Three concerns:

1. **Bundle export/import** (`BundleManager`). Ships pipeline source, plugins,
   watchlists, the watchlist state file, genomes/BLAST DBs, conda cache, and `manifest.json` with `build_platform`.
   Kraken2 DB excluded by size — transferred separately. `import_bundle` rewrites
   relative paths to absolute and warns on platform mismatch.

   The pre-copy checks (manifest version, recorded `export_warnings`,
   per-file checksums, DB hash, tool/Nextflow versions, build platform) live
   in `_verify_extracted_bundle`, shared by `import_bundle` and the
   non-mutating `verify_bundle` / `nanometa-prepare verify --bundle <path>`.
   Add a new check there, not in the import path, or the dry run stops
   matching what the import will do. Blockers are forcible unless marked
   `fatal`; `stop_on_blocker` reproduces the import's short-circuit ordering.
   `_load_container_images` returns a report (not a count) so the import can
   distinguish "the bundle is short of images" (build machine) from "this
   machine has no working Docker" (field machine) — the two need opposite
   remedies and the old single message named the wrong one.

   **An import must not report success over a problem it found.** Four rules,
   all added 2026-08-14 after an air-gapped rig run:
   - A supplied `--db` that is not a usable database sets `kraken_db_invalid`
     and warns, naming the missing files. The pre-existing `kraken_db_unset`
     fires only on an EMPTY path, so a typo, an unmounted drive or a moved
     directory imported in silence though it fails the run identically. The
     two keep separate flags: importing first and pointing the database later
     is a supported flow and must not start reporting an invalid path. Export
     checks the same thing through the same `check_kraken_db`, because the
     `db_hash` it records is derived from that path and a hash over nothing
     makes the import's compatibility check meaningless.
   - A failure writing the rebased config sets `success = False` and
     `config_write_failed`. It used to append a warning and leave `success`
     True, shipping an installation whose config still held `${KRAKEN_DB}` and
     `./pipeline_source`.
   - Blocker messages state the condition, not the consequence. They opened
     with "Import aborted:", which is false in `verify_bundle` (a dry run) and
     in a forced import that completes — both observed in the rig.
   - The rebased config names the field machine's root: `data_dir`,
     `genome_cache_dir` and (when present) `nanometa_home` are set to the
     import home beside `offline_mode`. `NanometaPaths` prefers the config's
     `data_dir` over the environment, so without this an imported
     installation ran against the build machine's root (first run of the
     cross-machine CI job, 2026-09-05). `results_dir_override` is cleared in
     the same block: it is in neither `PATH_CONFIG_KEYS` nor the readiness
     checks, so nothing else would warn about it, and `resolve_run_outdir`
     returns it verbatim for the launcher to create. Since plan 4d (ruling
     H) the rebased config also names the import home as its `project_dir`,
     so `NanometaPaths.from_config(imported)` resolves the watchlist state
     file and the operator lists under `<home>/.nanometa/`, where the
     import restores them.

   **The bundle carries the watchlist state file** (plan 4d; it carried the
   toggle file before). Export stages the project's
   `watchlist_state.yaml` after checking that it parses (an unreadable one
   is an export warning; a project without one ships none and says so only
   in the log); import restores it with `state_file.change_state` to
   `<home>/.nanometa/watchlist_state.yaml` (`result["watchlist_state_path"]`)
   and copies the bundle's operator lists to `<home>/.nanometa/watchlists`,
   skipping copies of built-in lists. The adoption of an imported bundle
   (`adopt_imported_bundle`, `core/workflow/bundle_adoption.py`, called by
   Dash's `finalize_import` and the `/v2` import job since plan 4f) calls
   `service.adopt_state_file(path)`, which writes the bundle's state
   into the SESSION's own state file as one change; the configuration
   service's `adopt_import` keeps the session's `project_dir`, so the
   session's results folder, mappings and next bundle export stay on its
   project. A list the bundle names as switched on that the session's
   folders do not hold is stated (`LISTS_MISSING`), with the
   `--config <home>/config.yaml` relaunch that screens it. `resolve_project_dir`
   honours a `--config` file's `project_dir` only when it resolves to the
   file's own folder (the imported home), so GUI presets and
   `last-session.yaml` keep booting on `~/nanometa-projects/<stem>`
   (`tests/test_bundle_manager.py::TestWatchlistStateTravelsInTheBundle`,
   `tests/test_project_dir_default.py::TestTheConfigurationFileNamesItsProject`,
   `tests/test_config_service.py::test_an_import_keeps_the_sessions_project`).

   **The taxid mappings are project files, at both ends of a bundle
   (2026-12-04; do not regress).** The app always sets a project, so the
   index build, the mapping generation and the profile override write
   `<project>/.nanometa/mappings` (`get_mappings_dir_from_env`). Export read
   `<data_dir>/mappings`, which nothing wrote any more, so a bundle made from
   the GUI carried none of the mappings built there; import wrote
   `<home>/mappings`, where a launch with `--config <home>/config.yaml`
   (project `<home>`) did not look. Export now reads `_mappings_dir_for(config,
   home)` (the configuration's project, else `<home>/mappings`) and import
   restores to the imported configuration's `NanometaPaths.mappings`
   (`<home>/.nanometa/mappings`; `<home>/mappings` for a bundle without a
   configuration), `result["mappings_path"]`; the post-copy checksum pass
   reads them there. A file the destination already holds with other
   content is never replaced: it can carry that machine's own
   verifications or profile override, and after a relaunch with `--config
   <home>/config.yaml` the destination is the session's own folder. The
   bundle's copy goes beside it as `<name>.from-bundle` and a warning names
   both (`mappings_copied`, `mappings_kept`). The adoption of an import in a
   running app (`adopt_imported_bundle`, through `_adopt_bundle_mappings` in
   `core/workflow/bundle_adoption.py`) copies into the session's own mappings folder each file
   it lacks, keeps (and names) one it holds with other content, states what
   the import did when it restored into that same folder, and makes the next
   polling tick load the mappings again (`_adopt_bundle_mappings` never
   raises; `live_mappings.forget_loaded_mappings`). An export with a
   database and no `<db_hash>_mappings.json` in the project's folder is an
   export warning, the size estimate counts the project's folder, and the
   Storage Locations table names the project's mappings and watchlist
   folders. `nanometa-prepare deploy`, `check` and `export` resolve the
   project as the app does for the same `--config` (`_use_project`: the
   file's path only, not its `analysis_name`; new `--project`), and the
   preparer looks for an existing index where `TaxidMapper` writes it
   (`tests/test_bundle_manager.py::TestMappingsTravelWithTheProject`,
   `tests/test_import_adopts_mappings.py`,
   `tests/test_cli_prepare.py::TestTheProjectIsTheApps`).

   **Note the config-rebase block is skipped entirely when the bundle carries
   no `config.yaml`**, including the `offline_mode` assignment, without
   comment. `_make_minimal_bundle` in the tests takes `extra_files` so a test
   can build a bundle that reaches it; the default minimal bundle does not,
   which is why the first version of those tests passed against unfixed code.

   **An export is complete or absent, an import is stated, and both take the
   lock (plan 4f, 2026-12-10; do not regress).** Note:
   `docs/audit/react-deployment-phase4f-2026-12-09.md`; checklist
   `docs/parity/deployment.md`. Dash, the `/v2` jobs and the command line
   share every rule below; the Deploy Offline wizard was removed from Dash
   (owner, 2026-12-09) and not built in `/v2`, its guidance being the
   Preparation page's Run All followed by Export.
   - **The archive is written under a temporary name** (D1).
     `export_bundle` writes `.<name>.<8 hex>.partial` in the destination
     folder (`_write_archive`, opened `xb`, so a name collision removes
     nothing), fsyncs it and `os.replace`s it over `<name>` only after
     `tarfile` closed it without error; any exception or cancel removes the
     partial file. A file carrying a bundle's name is therefore always a
     finished bundle; leftover `.partial` files are not swept (the folder is
     the operator's). Pinned in `tests/test_bundle_export_atomic.py`.
   - **An existing bundle is not replaced unless asked** (D2).
     `BundleExists` is raised before any work, and again just before the
     rename when a file of that name appeared meanwhile, unless `replace`
     is true: Dash's checkbox "Replace the existing file", the `/v2`
     request's `replace` (refusal `exists`, with a Replace offer), and
     `nanometa-prepare export --replace` / `deploy --replace`. `deploy`
     refuses an existing `--output` before it prepares
     (`_refuse_existing_output`), not after a long preparation.
   - **Cancel ends the child process** (D4 for `/v2` and the command line).
     Every child of the export (`docker pull` and `save`, `apptainer
     pull`, the pre-warm `nextflow run` and the module-env sweep) goes
     through `bundle_children.run_child`, which asks `cancelled()` before the
     start and every 0.5 s, starts the child in its own session and, on a
     cancel, sends SIGTERM to its process group, then SIGKILL after
     `CHILD_GRACE_S` (10 s), and raises `BundleCancelled`; a grandchild (the
     JVM behind the launcher) ends with it. The export also asks between
     staging steps, per image, per pre-warm scenario, per archive member and
     before the rename; verify per extracted member and before its checks
     (`tests/test_bundle_export_atomic.py::test_every_child_process_of_the_export_goes_through_run_child`,
     `::test_cancel_ends_the_running_child_and_leaves_nothing`). Dash's
     Cancel still ends its worker process, which leaves no file under the
     bundle's name but can leave a child running (a known limit). A server
     that stops cancels every running cancellable job first
     (`JobManager.shutdown`, final review I1): an export ends
     its child and removes its partial file and staging folder, a verify
     removes its temporary folder, a
     preparation writes its `cancelled` record, a report export removes its
     subfolder, a watchlist verification applies nothing. A cancelled job is
     waited for at most `SHUTDOWN_CANCEL_WAIT_S` (15 s: the 10 s SIGTERM
     grace, the 0.5 s poll and about 4.5 s for the removal), any other job
     at most `SHUTDOWN_WAIT_S` (5 s); the worker threads are daemons, so a
     job still running then dies with the process. An import past its copy
     is not cancellable and is not waited for beyond 5 s (its marker states
     it)
     (`tests/test_jobs.py::test_shutdown_cancels_a_running_cancellable_job_and_waits_for_it`,
     `tests/test_api_deployment_writes.py::test_a_server_shutdown_ends_a_running_export_and_leaves_nothing`).
   - **The preparation lock covers export and import** (D3). Both take
     `preparation_lock(data_dir, holder, what)` with `what`
     `EXPORT_WHAT` "Export bundle" or `IMPORT_WHAT` "Import bundle"
     (`core/workflow/bundle_import_marker.py`), as holder `v2`, `dash` or
     `cli`; a busy lock refuses at once with `busy_sentence`. The export's
     readiness check runs before the lock is taken
     (`tests/test_api_deployment_writes.py::test_the_readiness_check_runs_without_the_lock`). Verify writes only to a
     temporary folder and takes none. `holding()` is not re-entrant, so
     `adopt_imported_bundle(..., lock_held=True)` is how a caller that
     already holds the lock writes the import records
     (`tests/test_deployment_dash.py::test_dash_export_force_export_and_import_take_the_lock`,
     `::test_the_cli_export_and_import_take_the_lock`,
     `tests/e2e/test_v2_deployment.py::test_v2_and_dash_refuse_each_other_while_one_exports`).
   - **An import is refused during an analysis** (decision 14): while a run
     is active or starting or an on-demand validation runs, through
     `deployment_texts.import_refusal(status, data_dir)`, which reads the status
     and the validation lock as
     `preparation_texts.activity_refusal` does for the deletes
     (`analysis_active` is the one definition). The `/v2` route checks it
     and the job again once it holds the lock; Dash checks it at the import
     gate (`_import_refused`, main process: the worker cannot see the
     backend); the command line only with `--config`, through the run
     record of that configuration's results folder (`_refuse_visible_run`;
     its help says "Without --config no run is checked."). Export and verify
     are allowed during an analysis, and the page says before an export
     that a pre-warm or a pull competes for CPU and network
     (`EXPORT_DURING_RUN`).
   - **Start is refused while a bundle import holds the lock** (Task 7 fix
     round): `plan_start` refuses with `import_running` ("A bundle import is
     running; start the analysis after it ends.",
     `run_control._import_refusal`, read through `import_running(data_dir)`),
     after the transition check and before readiness, in Dash and `/v2`
     alike, and `run_controls` disables Start with that reason. An export or
     a preparation stage does not refuse a start
     (`tests/test_viewmodels_run_control.py::test_a_start_during_a_bundle_import_is_refused`).
     Since plan 4g an on-demand validation refuses it too, with its own code
     (see "On-demand validation").
   - **An interrupted import is stated** (decision 15). Before its first
     write into the installation `import_bundle` writes
     `<home>/.bundle-import-in-progress.json` `{bundle, started_at,
     holder}` (atomic) and removes it after its last write, also for a
     forced import that ran to its end; a copy that raised, or a non-forced
     post-copy checksum mismatch, leaves it. A marker found while no import
     holds the lock (`interrupted_import`) is the CRITICAL readiness row
     "Bundle Import" ("An import of <bundle> started at <time> stopped
     partway; import the bundle again.", `_check_bundle_import`), which
     blocks Start, and the `/v2` Deployment page states it at the top; the
     row's Fix link on the Preparation page opens `/deployment`. The marker
     lives in the import's home (the data folder for Dash and `/v2`; a
     command-line `--home` elsewhere leaves it there). Pinned in
     `tests/test_bundle_import_marker.py`.
   - **An import is cancellable until its first write.** It reports
     "Extracting the bundle...", "Checking the bundle's contents...",
     `COPY_NOT_CANCELLABLE` ("Copying into this installation; this step
     cannot be cancelled.") and "Checking the copied files against the
     bundle..."; `cancelled` is asked per extracted member and before the
     marker, never after. The `/v2` job then calls
     `JobManager.refuse_cancel`, so `POST /jobs/{id}/cancel` answers 409
     `not_cancellable` with that sentence and the import runs to its end.
   - **One adoption of an imported bundle**
     (`core/workflow/bundle_adoption.py`, `adopt_imported_bundle(result,
     config_service, *, holder, lock_held=False)`), called by Dash's
     `finalize_import` (main process) and at the end of the `/v2` import job
     (app process), so the running application is the imported one at once.
     Order: offline mode on (`_init_offline_mode(True)`, imported lazily from
     `app.app`), the watchlist (`_adopt_bundle_watchlist`,
     `adopt_state_file`), the mappings (`_adopt_bundle_mappings`), the
     configuration (`ConfigService.adopt_import`, a refusal stated as a
     note), the import records, then `after_preparation`; the `/v2` job
     resubmits readiness. It never raises: each step's failure is a
     `danger` note "<step> failed (<Type>); see the log.". A failed import
     adopts nothing
     (`tests/test_bundle_adoption.py::test_adoption_runs_in_order_and_states_each_step`,
     `::test_no_dash_module_defines_the_adoption`).
   - **An import records what it brought** (decision 16). When the bundle
     carried the index and mappings for the configured database's hash (no
     `db_hash_mismatch`), the adoption writes the `build_index` and
     `generate_mappings` records, level `done`, "Imported from a bundle
     built on <date>." (`IMPORTED_RECORD`), so the Preparation page does not
     read "Not run" over files that are present and an open Dash tab's
     follow gate sees the records file move. No record is written on a
     mismatch, when `adopt_import` was refused, or when the session kept
     its own `<db_hash>_mappings.json` (`mappings_kept`); a busy lock writes
     none and says so (`RECORDS_NOT_WRITTEN`). The command line's `import`
     writes the same records (`_record_import`). A mismatch is an action
     item: in Dash with its "Regenerate mappings for this database" button,
     in `/v2` as links to the Preparation page's "Building taxonomy index" and
     "Generating taxid mappings" stages (`DeploymentDetail.stage_links`).
   - **An export never copies the running app's callback cache** (Task 10;
     do not regress). The copy of `<data_dir>/cache` leaves out the folders
     `run-<pid>-<ts>/` directly under it (`_without_callback_caches`), the
     Dash background-callback cache that `app.py` makes per run (SQLite
     `cache.db`, `-wal`, `-shm`). The name has one definition beside
     `NanometaPaths.cache` (`core/utils/paths.py`: `CALLBACK_CACHE_RE`,
     `callback_cache_name`), which the app's naming, its sweep of dead
     processes' caches and the export all use
     (`tests/test_per_run_cache.py::test_the_app_and_the_bundle_export_share_one_pattern`). Closing any
     descriptor on a SQLite file releases the process's POSIX locks on it,
     and the `/v2` export runs in the app's process: after one `/v2` export,
     later Dash background callbacks in that process answered 500 with
     `database disk image is malformed` or `disk I/O error` (reproduced five
     times; none in five runs with the fix). The folder is also of no use on
     another machine. Before plan 4f the export ran only in Dash's worker
     process. Pinned in
     `tests/test_bundle_manager.py::TestTheCallbackCacheStaysBehind::test_the_export_skips_the_apps_callback_caches`
     and the e2e mutual-refusal test, which asserts Dash's bundle has no
     `cache/run-*` member.
   - **A failed import ends `failed`; an export that waits ends `done`.**
     A `/v2` import whose result is not a success ("Not imported.") ends
     the job `failed`, with its detail still readable. An export whose
     readiness check found warnings the request did not accept ends `done`
     with the outcome "Export not started: N readiness warnings to
     confirm." and the detail's `needs_confirmation`; the page draws it as a
     confirmation to give (a caution), never as a success, and "Export
     Incomplete Bundle" resends the request with `accept_warnings` set to
     the names shown. A check that finds a warning not in that list answers
     with the new list and exports nothing. Critical rows end `done` with
     "Export not started: N critical problems." and offer no export anyway.
     Before its readiness check, and also without the lock, the job checks
     the free space at the folder and in the staging area (the size
     estimate walks the bundle's sources) and the engine's prerequisites (a
     local pipeline checkout; `docker info`, up to 30 s): a shortfall ends
     it `done` with `EXPORT_NO_SPACE` or `EXPORT_PREREQUISITE_MISSING`, no
     path in either, and the sentence in the detail's `refusal`, which the
     page draws under "Cannot export." as a caution. The route checks only
     the body, the folder, the file name, an existing file and the busy
     state, so it answers within the request whatever Docker does (final
     review I2: the page abandons a write after 30 s while the server went
     on to start the job)
     (`::test_free_space_and_prerequisites_end_the_job_before_its_readiness_check`,
     `::test_the_export_route_answers_at_once_while_docker_is_slow`,
     `tests/test_api_deployment_writes.py::test_a_failed_import_adopts_nothing`,
     `::test_an_export_with_warnings_waits_for_confirmation_and_writes_nothing`,
     `::test_a_new_warning_after_the_confirmation_exports_nothing`).

2. **Subprocess env injection** (`NextflowManager._build_nextflow_env`). When
   `config['offline_mode']` is true:
   ```
   NXF_OFFLINE=true             # literal "true", not "1"
   NXF_DISABLE_CHECK_LATEST=true
   NXF_PLUGINS_PATH=<dir>       # suppresses registry probe
   NXF_PLUGINS_DIR=<dir>        # legacy install-target alias
   NXF_CONDA_CACHEDIR=<dir>
   ```
   `validate_pipeline_source` rejects `remote:` / `https://` / `git@` sources when offline,
   before any `git ls-remote` fires. `_build_nextflow_env` starts from
   `os.environ.copy()`, so any `NXF_*` variable exported by the shell that
   launched `python -m nanometa_live.app` propagates to GUI-spawned pipeline
   runs without code changes.

   **Singularity offline wiring invariant (do not regress).** A
   docker/singularity export pulls every pipeline module image into the
   bundle's `pipeline_containers/` (`_BUNDLED_PIPELINE_CONTAINERS_DIRNAME`),
   and three pieces must stay in lock-step for an air-gapped singularity run
   to reuse them instead of re-pulling (which fails offline):
   - **Import restores the dir.** `import_bundle`'s copy loop MUST include
     `_BUNDLED_PIPELINE_CONTAINERS_DIRNAME` so the images land under
     `<home>/pipeline_containers/`; it then `docker load`s any `.tar` and, when
     `.img`/`.sif` are present, sets `result["singularity_cache_path"]` and
     writes `nxf_singularity_cachedir` into the imported config. The same name
     must also appear in the post-copy `_copied_roots` prefix tuple — those
     images are the largest files in the bundle and therefore what an
     interrupted copy truncates first, yet they were the one thing the
     re-verify skipped.
   - **Env injection points Nextflow at them.** `_build_nextflow_env` sets
     `NXF_SINGULARITY_CACHEDIR` and `NXF_SINGULARITY_LIBRARYDIR` from
     `config['nxf_singularity_cachedir']` (symmetric with the conda-cache
     block). nanometanf sets no `singularity.cacheDir`, so this env var is the
     only hook.
   - **Filename must match Nextflow's cache convention.**
     `_pull_one_singularity_image` names images via
     `_singularity_cache_name` — Nextflow's `SingularityCache.simpleName`
     (strip scheme at `://`, replace `:` and `/` with `-`) plus `.img`. Any
     other name makes Nextflow re-pull. Verified against the `SingularityCache`
     class in the bundled Nextflow jar; stable across 22.x–26.x — keep it in
     lock-step. Regression-covered in
     `tests/test_bundle_manager.py::TestSingularityBundleWiring` and
     `test_nextflow_manager.py::TestBuildNextflowEnv`. `import_bundle` also
     cross-checks the loaded image count against the manifest's
     `pull_result.image_count` and flags a partial set (`incomplete_image_set`).

   **Conda pre-warm invariants (2026-08-27 audit; do not regress).** The
   audit found pre-warmed bundles dead-on-arrival even same-OS/same-arch; four
   guards now make conda mode real:
   - **Envs are relocatable via a recorded padded build prefix.** Pre-warm
     builds the cache under a >=180-char prefix (recorded as
     `manifest.pre_warm_conda_envs.build_prefix`); import rewrites it to the
     restored path — text replace, NUL-padded in-place for binaries, symlink
     retarget (`core/workflow/conda_cache_utils.relocate_conda_cache`).
     Conda envs embed the build prefix in shebangs/binaries, so without this
     every env fails exit-127 at first use. **A `.pyc` is marshal data, not a
     C string table**: its strings are length-prefixed, so the NUL-padded
     rewrite shifted every byte after `co_filename` and broke the module at
     import while relocation reported zero failures (field audit 2026-10-28,
     C1). Relocation deletes any `.pyc` carrying the old prefix instead
     (`pyc_removed`); Python regenerates it. The bundle-deploy workflow's
     `relocate-python-env` job imports a byte-compiled module from a
     relocated real environment, which is the check the unit fixtures
     (ELF-shaped blobs) could not make. Absolute symlinks are made
     relative at export (tarfile's `data` filter aborts on absolute link
     targets); import copies symlinks as symlinks. **Every patched Mach-O is
     ad-hoc re-signed** (`_resign_macho`, `/usr/bin/codesign -s -`): the byte
     rewrite invalidates the code signature and Apple Silicon SIGKILLs the
     binary at exec (exit 137 — proven live: every python process died while
     unpatched C tools ran; conda-pack re-signs for the same reason). Pinned
     in `tests/test_conda_cache_relocation.py`.
   - **Scenarios drive real pipeline params via a typed `-params-file`.**
     Under the NF 26 strict parser CLI `--flag value` params arrive as
     strings and nf-schema rejects them, so booleans/ints must travel as
     JSON. Every scenario gets a runner-written stub Kraken2 DB (VALIDATION
     is nested inside the classification gate); validation scenarios set
     `save_reads_assignment`+`save_output_fastqs`; realtime is one bounded
     scenario (`max_files: 1`). All 8 verified against the real pipeline via
     `nextflow -preview`; `-stub` env creation proven live. Pinned in
     `tests/test_prewarm_scenarios.py`.
   - **Export outcomes reach the operator.** `export_bundle` returns
     `ExportResult` (path/warnings/manifest); pre-warm and container-pull
     warnings fold into `export_warnings` so GUI (amber alert), CLI and
     verify/import all replay them. Broken envs are pruned pre-tar; import
     cross-checks env count (`incomplete_conda_cache`, mirror of
     `incomplete_image_set`).
   - **The effective cache is guarded at launch.**
     `NextflowManager._sweep_conda_caches` purges broken envs from BOTH
     `work_dir/conda` and the configured `nxf_conda_cachedir` (env dirs are
     `env-*` OR any dir with `conda-meta/` — named envs exist); offline mode
     with a configured-but-missing cache REFUSES to launch instead of
     attempting a network solve.

   **Deployment GUI invariants (same audit).** A docker/singularity (or
   conda+pre-warm) export without a resolvable local pipeline checkout is
   blocked in the GUI (it silently produced a bundle with zero images); the
   pre-export readiness gate checks the runtime for the SELECTED engine
   (`pipeline_profile` override); the adoption of an import
   (`adopt_imported_bundle`) hands `result["imported_config"]` to the
   configuration service and the watchlist state to the watchlist service,
   which every tab then follows (the running app used to keep the pre-import
   config until restart); `verify_bundle` has a GUI button; readiness enforces the real Nextflow floor
   (`_NEXTFLOW_MIN_VERSION`) plus offline plugins/conda-cache checks. Pinned
   in `tests/test_deployment_gui_fixes.py` and
   `tests/test_readiness_offline_checks.py`. GUI component gotcha: the
   Deployment tab's export stage line is `bundle-export-progress` —
   `export-progress` is TAKEN by the Export Results watchdog
   (`dashboard_layout.py`), and reusing it broke the Dash renderer at load.

3. **Offline-mode propagation** to NCBI/GTDB callers. `GenomeManager` methods and watchlist
   Validate / Add-custom-species callbacks read `offline_mode` and short-circuit network calls.
   Caches (`TaxonomyCache` / `OfflineTaxonomyCache`) are consulted first either way.
   Callers must reach `GenomeDownloadManager` through the shared
   `get_genome_manager()` singleton (which carries the live `offline_mode`), not
   by constructing a fresh instance — a direct `GenomeDownloadManager()`
   defaults to `offline_mode=False` and downloads over the network even in
   offline mode. `OnDemandValidator.genome_manager` was the one bypass; it now
   delegates to the singleton.

### Toolchain floor (Nextflow 26.10.8)

`nanometanf` floors at `nextflowVersion = '>=26.10.8'` (manifest in
`nanometanf/nextflow.config`; raised from 26.04.0 on 2026-12-13 at the
owner's request), and `_NEXTFLOW_MIN_VERSION` (`bundle_manager.py`) holds
the same value for the readiness row "Nextflow Version", `nanometa-prepare
doctor` and every bundle's `min_versions`. The readiness row compares the
patch number too, since the floor is a patch release
(`tests/test_readiness_offline_checks.py::TestNextflowFloor`). The `nf-core`
conda env on this machine has Nextflow 26.10.8 / nf-test 0.9.5 since that
day (Nextflow 26.04.0 before). Nextflow, nf-test and nf-core are on
conda-forge plus bioconda, so the toolchain can be reproduced with
`micromamba create -c conda-forge -c bioconda nextflow=26.10.8 nf-test=0.9.5 nf-core`. The pipeline
parses cleanly under the strict v2 grammar (default in 26+) — no
`NXF_SYNTAX_PARSER` opt-in needed. Verification is in
`docs/audit/realtime-2026-05-09.md` sections 13 and 14.

One upstream wrinkle, **settled on 2026-10-27**:
`nf-core/tools 4.0.2 pipelines lint` crashed with `LiveError` from
`rocrate.parse_manifest_contributors`, which is why nanometanf's lint
job was pinned to `nf-core==3.5.2`. It now installs `nf-core>=4.2.1`
(`.github/workflows/linting.yml`), and 4.2.1 does clear the crash:
lint ran to completion on a GitHub runner and passes. Confirming it
needed a runner, because `nf-core pipelines lint` fetches
`https://nf-co.re/pipelines.json` and resolves the nf-schema plugin
through `https://registry.nextflow.io`, and where the environment's
network policy denies those hosts the traceback is a proxy 403 well
before any lint rule runs.

Two things that move came out of the same run. 4.2.1 shells out to
`nextflow config -o json`, which Nextflow 26.04.0 does not accept
(`Cannot invoke method endsWith() on null object`), so the lint job's
own `NXF_VER` pin had to go — it runs the current release, and the
26.04.0 floor is asserted by nanometanf's manifest rather than by that
job. And 4.2.1 brought five findings that 3.5.2 did not apply, among
them a real one: its container-config generator writes a conda-lock
file to `conda =` where 3.5.2 wrote `container =`. The regenerated
`conf/containers_conda_lock_files_*.config` carry the corrected
directive; nothing in that repository includes either file, so no run
was affected.

None of this touches the runtime path — pipelines run normally under
4.0.2 and 4.2.1. `nf_core_version` in nanometanf's `.nf-core.yml` records the template
version the pipeline was last synced to, not which tool to run. It reads
4.2.1 since the 2026-10-29 hand sync (the repository has no TEMPLATE
branch for `nf-core pipelines sync`), which brought the template's pinned
`utils_*` subworkflows, the help flags into the schema subworkflow and the
end of `hook_url`; the same day the pipeline moved one step past the
template to **nf-schema 3.0.0** with the `utils_*` subworkflows at
nf-core/modules master. nf-schema 2.7+ validates `false` values it used to
skip, so a non-boolean parameter must never be sent as `false` (cancel a
profile's `input` with `null`); the GUI's generated parameters were
checked against the schema. The plugin must be in the Nextflow plugin
cache for a Start or a bundle export to work offline:
`nanometa-prepare doctor` has a row for it, and `_seed_nextflow_home`
links `plugins/` into each per-run `NXF_HOME`.

The 25.10.x watchPath JVM cleanup hang (the historical reason for the
`NXF_VER=25.04.7` workaround) was resolved upstream in 26.04.0.

**nanometanf floor.** `core/workflow/pipeline_compat.py` owns
`NANOMETANF_MIN_VERSION` (1.12.1 since 2026-12-13: 1.12.0 was the first
nanometanf that accepts a digit-only `sample_name`, a single
`taxids_to_validate` and a schema-validated `--validation_only`, and 1.12.1
takes the `--validation_previous_aggregate` an on-demand check sends; a
`1.12.1dev` checkout passes as the development pre-release of the floor).
`NextflowManager.setup`
refuses a checkout below it by name, the readiness checklist carries a
"Pipeline Version" row, and the README compatibility matrix names the same
floor (fence: `tests/test_compatibility_matrix.py`). A `remote:` source runs
the checkout under the launch's own Nextflow assets root, resolved by
`nextflow_assets_root(config)`: `NXF_ASSETS`, else `NXF_HOME/assets`, else
`<results_output_directory>/.nextflow/assets` (what a GUI Start injects as
`NXF_HOME`, `nextflow_manager.py:876-900`), else the Nextflow default
`~/.nextflow/assets`. The run command never refreshes the checkout (no
`-latest`), so the check reads exactly that directory. The `too_old` remedy
names the home the checkout resolved under when it is not the default
(`NXF_HOME=<home> nextflow pull foi-bioinformatics/nanometanf -r <branch>`),
otherwise the plain `nextflow pull ...`. Both `NextflowManager.setup` and
`ReadinessChecker._check_pipeline_version` pass the loaded config through so
the check reads the checkout the launch will actually use, not the CLI's
default home. Bump the floor in the same commit that first sends a
parameter the older schema lacks.

### Cross-platform restriction

Conda envs built by Nextflow embed absolute build-machine paths and per-arch binaries.
The PATH half is handled since 2026-08-27: import relocates the recorded build
prefix into the restored cache (see the conda pre-warm invariants above), so a
same-platform machine-to-machine move works regardless of directory layout.
The ARCHITECTURE half is physics: **build and field machine must share OS and
CPU architecture** (and, practically, a compatible glibc generation on Linux —
the platform check cannot see distro drift). Cross-platform deployment means
docker or singularity mode.

### What the air-gapped rig proved (2026-08-14)

An Ubuntu 24.04 + apptainer 1.5.3 container, `--privileged`, on a Docker named
volume, verified air-gapped (loopback only, no DNS, no outbound TCP) before any
result was trusted. Rebuild recipe in the `offline-audit-rig` memory. Verified
end to end, not by unit test:

- **Container reuse, the assertion that matters.** With `NXF_OFFLINE=true` and
  `NXF_SINGULARITY_CACHEDIR` pointing at the imported `pipeline_containers/`,
  Nextflow logged `SingularityCache - Singularity found local library for
  image=…; path=…` and made **zero pull attempts** with zero network errors.
  The `_singularity_cache_name` convention holds against Nextflow 26.04.6.
- The bundle built on an **arm64** host pulled **amd64** images
  (`target_platform: linux/amd64` honoured), recorded
  `observed_architectures: ['amd64']` from real SIF headers, and
  `verify_bundle` on the arm64 rig correctly **refused** the import.
- Import restored 25 images, rebased `pipeline_source` absolute with `main.nf`
  present, set `offline_mode: True`, and wired the singularity cachedir.
- The GUI served air-gapped: HTTP 200, **no external URLs**, and both icon
  fonts resolved (130,396 / 176,032 bytes).

**Not proven, and not to be reported as such:** amd64 execution (the rig is
arm64 — the run failed exactly there with "the image's architecture (amd64)
could not run on the host's (arm64)", which is this restriction confirmed
rather than worked around), setuid apptainer, a real field kernel/distro, a
pipeline run to completion, and conda-profile bundles with pre-warmed envs.

### The air-gapped rig with a real bundle (2026-12-18)

Build and field machines were Ubuntu 24.04 linux/amd64 containers under
Docker Desktop's amd64 emulation on an Apple Silicon Mac (apptainer 1.3.6,
OpenJDK 21, Nextflow 26.10.8, the wheel built from the branch); the field
container had `--network none` (no DNS, no outbound TCP, checked first).
`nanometa-prepare deploy --watchlists foodborne` fetched 21 genomes and built
21 BLAST databases; `export --containerization singularity --target-platform
linux/amd64` wrote a 4.1 GB bundle of 26 images against nanometanf a6f8211.
On the field machine verify (1.5 min), import (3 min) and doctor passed, and
two runs started through `POST /run/start` completed: minimap2 confirmation
60 of 60 tasks, `validation_method: both` 84 of 84 (BLAST included), with
zero image pulls and every image found in the bundled cache. The verdict read
ACTION REQUIRED with four alerts confirmed; `/v2` served with its CSP and no
external reference; Export Results wrote a 4.9 MB report with plotly inlined
and no external script or style sheet. Six defects were found and fixed on
the way: `deploy --watchlists` did nothing (5a5c583c), a failed pull's warning
hid the tool's reason (e62a9071), the import warned about paths it rewrites
(6015b80a), the bundle carried docker fallbacks under names Nextflow never
looks up (64e75fa9, the run failed at its first task), an `oras://` image
apptainer refuses (0d51a49a), and the wheel lacked the report template, so
every report failed on a pip install (690f5784). Evidence:
`/Volumes/Notetaking/rig-2026-12-18/FINDINGS.md`.

**The two nanometanf fixes were shown on the rig the next day (2026-12-19).**
A bundle built from nanometanf `267ba74` (4,103.2 MB, 26 images) carries the
BLAST image pulled from its `oras://` URL itself, with no fallback recorded,
and the air-gapped run served it from the bundle under that name: 84 of 84
tasks, 0 pulls. With `validation_method: both` over the same reads, minimap2
and BLAST now agree within about one percentage point (*S. aureus* 92.05
against 91.69, *Salmonella* 91.65 against 90.97, *Shigella* 90.82 against
91.09), where minimap2 had read 99.4 to 99.7% the day before; the PAF carries
a CIGAR and `de:f`, and the module's 88.64% for *Listeria* equals the figure
measured by hand from the same reads. *Listeria*, minimap2-confirmed at 99.4%
before, is not confirmed now, because 88.6% is below the 90% threshold: this
is the expected consequence for lower-accuracy reads. The verdict and its four
alerts are unchanged. A fresh build container carried no Nextflow plugins
until `nextflow plugin install nf-schema@3.0.0` was run there, which the
export warning, the import warning and the doctor's row (reading the imported
installation, `40fcbdbe`) all stated. Evidence:
`/Volumes/Notetaking/rig-2026-12-19/FINDINGS.md`.

**Real time and an ordinary user on the rig (2026-12-21).** The same bundle,
database and reads. Real time: the reads arrived as 12 files, two every 20 s;
the first verdict came 41 s after the first file, the run ended on the
pipeline's own inactivity timer (`final_status: completed`, 414 of 414
tasks, 0 pulls), and the verdict, the four alerts and every row of
`validation_results.json` equal the batch run's. An ordinary user (uid 1001,
no capabilities, non-setuid apptainer in user namespaces) ran verify, import
and a batch run: 84 of 84 tasks, 0 pulls, results equal to the root run.
That needed `enable overlay = no` in `apptainer.conf`: under this emulation
an image mounted through squashfuse with a kernel overlay above it fails at
exec ("invalid argument"), and `APPTAINER_UNDERLAY` does not reach a task,
because Nextflow starts the container under `env -`. One defect found and
fixed: Nextflow whose get.nextflow.io launcher has no runtime jar for the
account (installed by root) printed "Downloading nextflow dependencies" and
no version, and the import, the doctor and readiness said only "unknown" or
"Could not parse"; `core/workflow/nextflow_launcher.py` now names the cause
and the remedy for all three, and readiness is CRITICAL
(`tests/test_nextflow_without_runtime.py`). The bundle does not carry the
runtime jar. Evidence: `/Volumes/Notetaking/rig-2026-12-21/FINDINGS.md`.

**A conda bundle on the rig (2026-12-22/23).** Build and field machine from
one image with Miniforge (build and field must share OS and architecture);
the field home at another path than the build prefix. The first export
built no environment: every pre-warm scenario failed because the `-stub`
Kraken2 tasks still ask for `kraken2_memory_gb` (12 GB) and the 8.7 GB build
machine's local executor refused it, and each warning said only "Check
'.nextflow.log'", a log in the staging folder the export removes. Each
scenario now sends the main launch's host ceiling (`resource_ceiling_params`)
and a failed one leads with its log's first `error [...]` line (`87325775`;
`tests/test_prewarm_scenarios.py`). Then: a 3,747 MB bundle of 246,295
files with 29 environments, verify and import without a warning, doctor all
PASS, and an air-gapped run of 84 of 84 tasks that created or solved no
environment, used 17 relocated environments under the field home's
`conda_cache`, and gave results equal to the singularity runs. The import
took 5 h 7 min with the field home on a macOS folder shared into Docker
(virtiofs; about 6 min of CPU), which measures the rig's storage, not a
field laptop's disk. Evidence: `/Volumes/Notetaking/rig-2026-12-22/FINDINGS.md`.

**A docker bundle on the rig (2026-12-23).** Built with the Mac's Docker
daemon (`--target-platform linux/amd64`: 25 images, 3,896 MB, no warning);
the field machine ran a Docker daemon of its own with no network. verify,
import (`docker load` of 25 images, 8 min) and doctor passed, and the run
completed 84 of 84 tasks with no pull attempt and results equal to the
singularity and conda runs. No product defect. A Docker daemon nested in a
container needs the cgroup v2 step of the docker:dind entrypoint, run as the
container's first process; without it every task failed with "cannot enter
cgroupv2 /sys/fs/cgroup/docker". Evidence:
`/Volumes/Notetaking/rig-2026-12-23/FINDINGS.md`.

**Still not proven:** native amd64 hardware (this was emulation), setuid
apptainer, apptainer's default overlay path for an ordinary user (see
above), a real field kernel, a field machine of another distribution or
glibc than the conda bundle's build machine, a conda import on a local
disk, a Kraken2 database of field size (the 566 MB virus-zymo database was
used), real-time mode at many barcodes or for hours, a docker bundle on
Docker Desktop (macOS or Windows) or on an arm64 field machine. Apptainer
cannot use a folder on a Docker Desktop bind mount as `APPTAINER_TMPDIR`
for a `docker://` conversion ("failed to find mount point"); SIF files on
the bind mount pull and run.

**A singularity bundle carries the image Nextflow asks for (2026-12-18; do
not regress).** A module's singularity image is the URL its singularity
branch names: a `depot.galaxyproject.org` image, a Wave blob on
`community-cr-prod.seqera.io` (19 of nanometanf's 43 modules) or an
`oras://community.wave.seqera.io` image (`container_inventory._SINGULARITY_URL_RE`).
Until that day only the depot form was recognised, so the export bundled the
other modules' docker fallbacks under names Nextflow never looks up, and on
the air-gapped rig the run failed at its first task trying to download the
CHOPPER blob. A module that names no singularity URL is pulled from its
docker image as `docker://...`; one whose URL cannot be pulled (nanometanf's
`blastn_validation` names an `oras://` image that is a docker image of 14
layers, which apptainer refuses) is pulled from its docker image into the
URL's file name, and the export records it under `fallbacks`
(`_pull_singularity_or_its_docker_image`). nanometanf at a6f8211: 26
images, 4.1 GB. Pinned in `tests/test_container_inventory.py` and
`tests/test_bundle_target_platform.py`.

**Follow-ups of the rig (2026-12-18).** The four remaining observations
were fixed the same day:
- **The report counts one detection per database row.** Four entries the
  taxid mapping resolved to one Escherichia coli row (no Shigella nodes in
  that database) read "6 high-priority organisms" in the report against the
  Dashboard's one alert "Shigella dysenteriae or ... or Escherichia coli
  O157:H7". Each report row carries `counted_rows`;
  `watchlist_screen.detection_counts` counts the banner and the "Watched
  Organisms Detected" metric once per row counted, names the entries that
  share a row in a banner note and marks each with `shares_row_with`. The
  table still lists every entry. On the rig's results the banner reads 3
  and the metric 4, as the Dashboard's "3 of 21 ... plus 1 moderate-risk"
  (`tests/test_report_shared_row.py`). The decision itself is unchanged.
- **`nanometa-report --config` reads the project's mappings**
  (`cli/report.py`, as `nanometa-prepare`'s `_use_project`); it read
  `<data_dir>/mappings` and screened without the mappings the Dashboard
  used (`tests/test_report_cli.py::TestTheProjectIsTheApps`).
- **minimap2 identity was not measured** (nanometanf `8b25416`, on dev): the
  module ran without `-c` and took `dv:f`, a seed-based estimate, which read
  99.4% for Listeria reads whose base-level identity (`de:f`) was 88.6%;
  BLAST gave 90 to 94%. It now aligns with `-c` and takes `de:f`, and
  reads below `validation_identity_threshold` are no longer confirmed by
  minimap2. BLAST's lower figures were the measured ones.
- **`BLASTN_VALIDATION`'s singularity image** (nanometanf `dc34e9e`) is the
  Singularity build of its environment
  (`oras://community.wave.seqera.io/library/blast_seqtk_python:715d4e9ba7a16599`,
  made with `wave --singularity --freeze`); apptainer 1.3.6 pulls it as one
  SIF. The bundle's docker fallback stays for any other such module.
- **Boot names the derived run folder** when neither `--main_dir` nor the
  file names one (`nanometa_live.py`, C9 as Reset and Load), so a restart
  with `--config <home>/config.yaml` after a run shows that run.
- **An import states an input folder that is not on this machine**
  (`input_folder_missing`, a warning with the path and an action item
  without it), and the doctor reads an imported installation's
  `pipeline_source/` and `nextflow_plugins/` under the data folder
  (`cli/doctor.py`, `_imported_installation`).

### Backend hardening

Three guards run on every pipeline launch and shape what an operator sees when
something goes wrong:

- **Half-built conda env purge** (`NextflowManager._purge_broken_conda_envs`).
  Sweeps `<work_dir>/conda/env-*/` before each conda-profile run, removing any
  env directory missing `conda-meta/history` (the marker conda writes last on
  successful build). Without this, a SIGTERM-killed env build leaves a stub
  directory that Nextflow's cache treats as ready -- the next run activates an
  empty env and the first process needing it exits 127 (`command not found`).
- **Loader nested-mtime walk** (`_get_path_fingerprint` in
  `core/utils/loader_utils.py`). Bounded recursive walk (5000 files) so the
  kraken2 cache fingerprint advances when realtime-mode files land under
  `kraken2/<sample>/batch_reports/`. The non-recursive predecessor saw zero
  direct files in `kraken2/`, locked in an empty result on the first poll,
  and the dashboard sat at 0 sequences for the entire run.
- **Output-collision modal** (`detect_existing_results` +
  `archive_existing_results` in `BackendManager`). Pre-run scan of
  `RESULT_SUBDIRS`; modal offers Archive (`_archive_<ts>/`), Continue (with
  `-resume`), or Cancel. The fingerprint above tags the modal red when the
  new input differs from what the prior run wrote.

**Polling-tick backstop on results-driven callbacks.** Lead callbacks
in `dashboard_tab.py` (verdict banner + status cache),
`main_tab.py` (Organisms), `qc_tab.py` (QC plots),
`classification_tab.py` (Sankey/Sunburst), and `validation_tab.py`
(Validation data store) take `update-interval` as an Input alongside
`results-fingerprint`. Without the backstop, a tab visited after the
first fingerprint tick on a quiet outdir leaves the operator looking
at the empty initial layout because the fingerprint never advances
again. The idle-tick gate (`interval_tick_is_redundant_store`, over a
rendered-fingerprint Store of the tab that each callback writes with its
render) keeps the new Input from multiplying work: the backstop renders at
most once per fingerprint per tab, and again after an answer the browser
discarded.

**The Alerts status cache bypasses its redundant-interval gate on a run-state
change.** `compute_overall_status_cache` (`dashboard_tab.py`) takes
`results-fingerprint` + `update-interval` as Inputs with `backend-status` as
State and normally short-circuits a redundant tick via
`interval_tick_is_redundant_store` (`dashboard-status-rendered-fp`). A run
that errors without writing to the watched
data subdirs does not change the fingerprint, so without a bypass the cache
never re-ran `run_status_for_alerts` with the error state and the alert panel's
error/completion branch saw a healthy run. A change of run state (ACTIVE /
ERROR / COMPLETE / STOPPED / STANDBY) skips the short-circuit, for this
callback and for the verdict banner. Keep `backend-status` a State, not an
Input, so its per-tick churn does not defeat the redundant-interval debounce.
Regression-covered in
`tests/test_dashboard_tab_callbacks.py::TestStatusCacheRecomputesOnRunStateChange`.

**The run-state change reaches each tab through its own `run-state` Store
(2026-11-26; do not regress).** `derive_run_state` (`app/callbacks/status.py`)
writes `live_run_state(backend-status)` to the Store only when it changes, and
the verdict banner and the status cache take the Store as an Input. Until then
two module dictionaries (`_VERDICT_LAST_RUN_STATE`, `_ALERTS_LAST_RUN_STATE`)
held "the run state last rendered" as one value for the whole process: the
first tab to tick after a run ended consumed the bypass and every other tab's
tick was judged redundant, so with three tabs open two banners still read
ACTIVE with a stopped clock four minutes after the run ended. The same change
makes the banner follow a run-state change as soon as the page has the new
status: at once after a Start or a Continue (the click writes the status),
and with the status poll that reports a Stop, a failure or a completion.
Before it, the banner waited for the next interval tick (12.8 s of "STOPPED
... counts are partial" beside a RUNNING header after Continue, and 61 s of
ACTIVE after a run ended under the idle cadence). Five rules:

- Never keep "what was last rendered" in a module variable. A Dash process
  serves every tab; per-tab memory is a `dcc.Store` or a component property.
- What a callback last rendered in a tab is a Store of that tab, written in
  the response that carries the render, and the gate
  `interval_tick_is_redundant_store` reads it as a State. Until 2026-12-15
  most callbacks read a process-wide memo (`_render_fp`, removed), one value
  per callback for the whole process, stamped before the browser had the
  answer. An invocation is an idle tick only when the interval is its only
  trigger (`fired_by_interval_only`, exact id `update-interval`). Any
  other Input among the triggers (the tab's `results-fingerprint` or
  `run-state` Store, a watchlist toggle, a sample, setting or tab change)
  is news for that tab and renders, so a new Input needs nothing extra.
  **The Store holds the fingerprint and a digest of the values of the other
  Inputs (`render_mark`, 2026-12-30; do not regress).** dash-renderer drops
  a request in flight when its callback is requested again, and the newer
  request does not name what fired the older one, so a tick that comes
  during the round trip of a watchlist change or a new sample reaches the
  server as a tick alone. Judged by the fingerprint, it was idle and the
  change was lost until the results changed: the watched cards kept a
  switched-off organism, and the verdict banner the previous watchlist's
  verdict. A gate before a background worker keeps the digest in its due
  Store as `asked` (`gate_tick_is_redundant`), because the worker does not
  have the gate's Inputs. Fences: `tests/test_superseded_by_a_tick.py`,
  `tests/e2e/test_dash_superseded_request.py`.
  Deciding from `ctx.triggered_id` let only the fingerprint through: with
  the process memo a second tab kept its previous verdict for up to 120 s
  (review of 2026-11-27), and a watchlist toggle that came with an interval
  tick, the interval named first, left the alert panel, and the banner with
  no run active, on the previous watchlist for 120 s (final review,
  2026-11-28). The callers' own `triggered_by(ctx, "run-state")` checks are
  implied by this and kept. Pinned in
  `tests/test_debounce_keeps_tab_news.py::TestAnIdleTickIsOneFiredByTheIntervalAlone`
  (every caller's non-interval Input); idle ticks stay skipped without a
  load and a lost render is drawn again at the next tick
  (`TestAnIntervalTickWithNothingNewIsStillSkipped`,
  `tests/test_banner_run_state_findings.py`,
  `tests/test_dashboard_metrics_idle_tick.py`,
  `tests/test_validation_store_selfheal.py`).
- The gates test `triggered_by(ctx, "run-state")` (`app/utils/debounce.py`),
  which looks at every trigger. `ctx.triggered_id` names one, and when the
  interval tick and the Store it caused fire a callback together that one can
  be the interval.
- No callback uses a process-wide time debounce (the timer and
  `interval_tick_debounced` were removed on 2026-12-15). From 2026-11-28
  it could discard only an invocation fired by the `update-interval` tick
  alone; any other trigger is news for that tab, and the timer cannot tell
  one tab from another. With the hub's floor at 1 s one fresh
  report gives two fingerprint changes 1.01 s apart (settling, then
  settled), and the bare 2 s `should_skip_update` on the alert panel and
  the Sample Quality card dropped the settled one every time (the panel
  waited for the next interval tick, the card for the next change); it
  also dropped the same change in a second tab and a second watchlist toggle
  within 2 s, both stale on the panel until the memo's 120 s. What bounds
  the refreshes instead is the fingerprint: a tab's can move at most once
  per write of `sse-tick` (the bridge writes it at most every 250 ms) or
  polling tick; hub events usually come one hub interval apart (at least
  `ACTIVE_TICK_S`), sooner only after a `StateHub.wake()`. An interval
  tick dropped by the timer can also be the one that would have replaced a
  lost answer, so the alert panel, its last user, gates on its per-tab
  Store alone (see "Known limits of Phase 3c").
  `update_available_samples` had the memo's form of the same fault (a
  `triggered_id`-only check); it keeps the fingerprint it scanned in the
  tab's `samples-rendered-fp`. Pinned in
  `tests/test_debounce_keeps_tab_news.py`, whose
  `test_no_callback_keeps_a_process_wide_render_memo_or_timer` fences the
  removed names under `app/`. The
  same fault in other shapes: the sample selector kept "the signature last
  rendered" in a closure, so a second tab kept its old options, marks and
  badges until the signature changed again; it is now the tab's own
  `sample-selector-signature` Store (`tests/test_sample_selector_per_tab.py`,
  which also pins that unchanged options are not rewritten). The
  signature's freshness column is constant by an old defect: it buckets the
  freshness map's epoch timestamps as ages, so a change of band alone never
  rebuilds the options and a label's band lags until another change. Do not
  "fix" it without measuring the rebuild rate in a browser at 24 and 96
  barcodes: following the bands rebuilt the options on about every tick in
  a review simulation (2026-11-28), the 2026-08-19 starvation condition.
  Pinned by `test_ages_advancing_across_a_band_boundary_rewrite_nothing`
  and the strict xfail `test_a_freshness_band_change_rebuilds_the_options`.
  The analysis error toast had a process-wide "already toasted" value; it
  is now the tab's `analyze-error-toasted` Store.
  `startup._taxid_mapping_db_path` still fills the taxid-mapping Stores of
  the first tab only: in other tabs the watchlist edit modal's Kraken2
  fields and the Preparation tab's database cards are empty (detection and
  the Watchlist pathogens table read the process singleton); a strict xfail
  in `tests/test_process_memos_per_tab.py`.
- The banner does not read the dashboard's status cache. "The run is
  starting" (the run is active and the verdict's own read counted nothing)
  is decided inside `gather_verdict`, for the banner and the API alike. The
  banner used to take it from the cache, a State that a callback fired by
  the same run-state change computes, so it could hold the value from before
  the change: at the moment a run ended it still described the run that was
  starting, and at a Start into a results folder that did not exist yet the
  banner read "STANDBY - Start an analysis to begin" under a RUNNING header
  until something else fired it (35 s on 2026-11-27, with the API reading
  SCREENING IN PROGRESS after 4 s). `gather_verdict` takes no starting
  argument, so no caller can hand it a different answer. For the same reason
  the words "pending confirmatory validation" are asked of the results
  (`verdict.validation_has_results`, as the API asks) and not of the tab's
  `validation-data-store`, which is filled after the banner and follows the
  selected sample (plan 4g;
  `tests/test_verdict_banner_callback.py::test_pending_is_asked_of_the_results_not_of_the_page`).

The status the Start click writes to the page is built by
`BackendManager.launch_in_flight_status(...)`, the function `get_status()`
uses during a start transition, so the previous run's stop record, errors and
failure counts are cleared in both. (The click applies it to the status the
tab holds, so progress counters of the previous run stay until the next
poll.) Pinned in
`tests/test_banner_run_state_findings.py` and
`tests/test_banner_completion_lag.py`.

**A verdict must never claim a result it did not earn.** Three of the defects
found in the 2026-07 campaign were one defect: the system rendering "we did not
check" identically to "we checked and it is fine". The verdict banner said ALL
CLEAR with no watchlist loaded while *F. tularensis* sat at 54.2% of reads; the
exported report said NO WATCHED ORGANISMS DETECTED in the same situation; and a
sample whose reads were unreadable was offered like a healthy one. For a
biothreat tool those are opposite statements — a missing measurement versus a
negative result an operator may act on.

Three guards now enforce the distinction; keep them:

- `select_verdict` returns **NOT_SCREENED** when `n_watched == 0` and
  **INSUFFICIENT_READS** when `total_reads < low_read_floor` (default 10,
  anchored to `min_reads_for_validation`, and passed from the config by
  `update_verdict_banner` so the banner, the Organisms caveat and the
  exported report cannot disagree about the same depth). Both are amber, not green: wording
  alone is insufficient when a green banner reads as reassurance on its own.
  The genuine ALL CLEAR states its own depth so it cannot be confused with a
  shallow one.
- `select_verdict` takes `total_reads`; `total_reads=None` means "not
  determined" and preserves the old behaviour. Never treat unknown depth as
  zero — that turns every caller that cannot compute it into a false
  INSUFFICIENT READS. A detection always wins over shallow depth.
- The report template (`core/export/templates/report.html`) has the matching
  `{% elif not data.watched_results %}` branch, and since 2026-08-08 the
  sibling depth branch as well. Only NOT_SCREENED had been ported; a one-read
  run with 35 organisms loaded still rendered the green "NO WATCHED ORGANISMS
  DETECTED", in the artifact that leaves the building. `_collect_data` supplies
  `total_reads` and `low_read_floor` for it.

The same distinction has since been carried to two more surfaces, because a
guard on one screen is not a guard on the tool:

- **The Organisms panel** qualifies its "Not Detected (N)" list below the
  floor (`not_detected_caveat` in `main_tab_helpers.py`). The caveat renders
  ABOVE the collapsed list — inside it, it would be invisible in the default
  view being misread. Nothing is hidden; the list still renders in full.
- **An alarm states its own depth** (`_shallow_depth_clause`). A detection
  always outranks depth and every depth from one read up still returns
  ACTION_REQUIRED — but a real negative control carrying 6 reads out of 11
  read identically to the same run's 34,096-read detection until the banner
  started saying "on only 11 reads total".

All three anchor `low_read_floor` to `min_reads_for_validation`, so the
dashboard, the Organisms panel and the exported report cannot drift apart on
what counts as too shallow.

The banner is **aggregate-scoped on purpose** — it loads `"All Samples"` and
takes no `selected-sample` input. Do not make it follow the selection: that
would hide a detection in a sample the operator is not currently viewing. A
single sample that produced nothing is flagged in the selector instead, by
comparing `available-samples` against `sample-file-mapping` (see below).

**`_manifest.json` predicts output files; it does not verify them.**
`bin/write_manifest.py` derives `<sample>.classification.json` and
`<sample>.qc_stats.json` from the sample list and active tools, because
MANIFEST_WRITER runs in its own work directory and cannot see the publishDir.
Since the 2026-08-16 audit, `failed_samples` is derived from QC output
INTERSECTED with classification reports (when classification ran), so a
sample whose QC or whole-sample Kraken2 failed under
`conf/error_isolation.config` IS named as failed. What the manifest still
cannot see is a PARTIAL failure — batches 1–5 classify, batch 6 dies — and
`sample_detector._samples_from_manifest` returns the sample list verbatim.
The GUI compensates: the sample selector marks samples present in
`available-samples` but absent from `sample-file-mapping`, which is built
from files on disk. Marked rather than hidden — hiding loses the fact that
the barcode was attempted. The exported report carries the same
attempted-but-no-output marking.

**Start is gated on the server, and the lock knows the pipeline (field
audit 2026-10-28, H5 and H3).** `start_or_prompt_stop` and the API's
`POST /run/start` decide through `viewmodels/run_control.plan_start`
(plan 4a), which refuses a launch through
`app/utils/start_gate.readiness_blocks_start` when any CRITICAL row failed
or the result was never computed, and reads the readiness service's latest
result, not the tab's `readiness-state` copy: the result must describe the
configuration being launched (its fingerprint equals
`readiness_fingerprint_for(config)`), else the refusal
`readiness_other_config` and a submit of that configuration (Correction R6;
`tests/test_viewmodels_run_control.py::test_readiness_for_another_configuration_does_not_open_the_gate`).
The header button's disabled attribute is a courtesy that the Preparation
tab's proxy button walks past, and before H5 nothing else checked. `start_without_readiness` /
`NANOMETA_ALLOW_NOT_READY=1` are the operator's override. The run lock
(`.nanometa.lock`) records `nextflow_pid` once the monitor loop sees it
(`_record_nextflow_pid`); `_acquire_lock` refuses while that process lives
even if the GUI that took the lock is dead (it used to call the lock stale
and start a second pipeline into the same outdir and work dir), the
startup toast `warn_about_orphan_run_on_startup` names such a run, and the
lock is opened `a+` so a second instance reads the holder's record instead
of truncating it. The record also holds when the pipeline was created
(`nextflow_created`): a process created more than 600 s later
(`CREATED_LATER_S`) got its number after a restart of the machine and is not
the pipeline; a record without the time counts as alive. A lock file this user
can read and not write, left by another user's application that is gone, is
removed and taken anew (`run_lock.remove_unwritable_stale`;
`tests/test_run_lock_file.py`). Attaching to an orphan is not offered: the manager cannot
adopt a subprocess handle it did not create. **Dash callback_map gotcha:**
two callbacks with the same Output and the same Input set share a
`callback_map` key and the later registration silently replaces the
earlier one. The orphan toast therefore takes `results-dir-path` as its
Input, not `app-config` like the missing-paths toast; tests select startup
callbacks by function name for the same reason.

**Four truthfulness gaps closed by the 2026-10-28 field audit (M1, M2,
M3, M8; do not regress).** `select_verdict` takes `load_failed` /
`load_error`: a loader exception is RESULTS UNREADABLE
(`results_unreadable_descriptor`), never STANDBY, and sits below
RESULTS UNAVAILABLE and PIPELINE ERROR in the no-data tail.
`NextflowManager._parse_trace_file(force=True)` is read once after the
process exits (monitor loop and launch thread), bypassing the 1 s
stability window that otherwise lost the last window's tasks; and
`_apply_terminal_workflow_status` treats exit 0 with zero tasks as
"completed" with `status["completion_note"]`, not as a crash. Free space on
the results volume is polled by `_update_file_counts` through
`core/utils/disk_space.py` (`LOW_DISK_FLOOR_GB`, shared with the readiness
check) into `status["disk_free_gb"]` / `status["disk_low"]`, which the
header and `with_failure_clauses(disk_low=...)` carry. `update_interval`
takes the tick count and serves `WARMUP_TICKS` (2) at the active cadence
before the idle back-off, so existing results render within seconds of
boot.

**Verdict-banner decision logic is a pure function.** The safety-critical
clinical verdict (ACTION REQUIRED / MONITORING / ALL CLEAR / INSUFFICIENT READS
/ NOT SCREENED / SCREENING / STANDBY) is decided by `select_verdict()` in
`app/tabs/dashboard_helpers.py`, which returns a `VerdictDescriptor` from the
input booleans and the watchlist hit list — no file I/O, no component build.
The `update_verdict_banner` callback only gathers inputs (Kraken load,
`_check_pathogens_with_mapping`), delegates the state choice, runs per-sample
attribution when `descriptor.needs_attribution` is set (ACTION REQUIRED only),
and renders via `_make_banner_content` / `_verdict_banner_style`. The precedence
is fixed: no-config → starting → data-driven → running-no-data → standby. A
results dir that was never created yields STANDBY while nothing runs and
SCREENING IN PROGRESS once a run is active (the folder is created during
the launch, a second or more after the click); one that existed and is gone
yields RESULTS
UNAVAILABLE ahead of the starting state (2026-11-26). "Starting" is decided
in `gather_verdict` from its own read: the run is active and no read was
counted (2026-11-27; before that each caller passed a flag, and the banner's
came from a status cache that could be one render behind). A read that
failed outranks the starting state: "starting" claims that a read of the
results gave zero reads, and `gather_verdict` used to skip its own load in
that state, so a loader that raised during a run was shown as SCREENING IN
PROGRESS. `_starting_applies` sends a failed load to the no-data tail, which
reports RESULTS UNREADABLE after a lost directory and a pipeline error
(`tests/test_verdict_selector.py::TestStartingNeedsAReadableResult`). Data
read for the verdict also outranks the starting state in `select_verdict`,
so a detection cannot sit behind SCREENING, or behind PIPELINE ERROR after a
crash during startup (`TestStartingPrecedence`).

**A report that cannot be opened or parsed is listed by the load that
wanted it (2026-11-27; do not regress).** The cases above cover a loader that
RAISES. A single report that will not open or parse does not raise:
`_parse_kraken2_report_uncached` catches the error and returns None, and the
load came back empty, so during a run the banner and the API read SCREENING
IN PROGRESS for as long as the file stayed that way (probed with a chmod-000
report and with a malformed one), and with other reports readable an ALL
CLEAR said nothing about the one that was not.

The parser now appends a one-line reason to its `failure` argument when a
file that exists and has been left alone for the stability window fails to
open or parse, or is too short to hold a report row.
`_stand_in_for_failed_parse` serves the last-good frame if there is one (the
existing "stale" case); otherwise `_note_unreadable` records the reason for
that FILE in `_unreadable_paths`. The loops in `_parse_kraken_data_uncached`
read it straight after the failed parse and add an `UnreadableReport` to the
load's own `issues`, which `load_kraken_data` puts on the frame it answers
with. `unreadable_reports_of(frame)` returns them. `gather_verdict` reads
them from the frame of its own "All Samples" load: with
no data in hand that is RESULTS UNREADABLE, naming the sample and the reason;
with data the verdict keeps its state and `unreadable_reports_clause` adds
"N reports could not be read - their reads are not in these counts" to the
detection, sub-threshold and all-clear states. The exported report states
the same beside every decision banner that carries the run clause
(`run_status.unreadable_report_rows`).

A first version kept the fact per SAMPLE in the staleness registry and read
it globally. An independent review showed three false or missing statements,
all probed, and each is now a test in `tests/test_unreadable_report.py`:

- **The list belongs to the load.** With a per-sample registry any loader
  call could set or clear a sample's flag. The QC tab's latest-batch load of a
  malformed `batch_N` report put "not in these counts" on a sample that was
  counted from its cumulative report; the same load of a GOOD batch report
  cleared the flag of a sample whose cumulative report was broken; and in the
  incremental layout whether a bad batch file was reported depended on its
  position in sort order. The list is built only by the parse of that cache
  key, from the files that parse used. `load_kraken_latest_batch` never
  builds one. `_unreadable_paths` is a hand-off between the parser and the
  loop that just called it; nothing else may read it as the truth.
- **The list rides on the frame.** `load_kraken_data` answers with a frame
  that carries the list in `DataFrame.attrs` (`_with_issues`), and
  `_cache_and_return` stores its copy with it, so a cache hit answers with
  the list of the parse that built the frame, a deleted or replaced report
  gives a new frame with a new list, and a canonical JSON answer has none.
  The list used to be a second lookup by cache key (`kraken_load_issues`),
  and a parse by another thread between the two reads could pair a frame
  with the next parse's list for one render. Never annotate a frame in
  place: a load that used one file answers with that file's parse, which
  every other load of the file shares; `_with_issues` makes a new frame
  object over the same data. A caller that needs the list must hold the
  frame it describes: the verdict reads it from its own load and hands the
  per-sample count on (`VerdictResult.unreadable_by_sample`), and the export
  passes its aggregate frame to `unreadable_report_rows`. The entries sit in
  an `_IssueList`, a tuple that copies to itself, because pandas deep-copies
  `attrs` into every frame derived from one and with 96 unreadable reports
  that cost more than the computations it accompanied.
- **The accumulation cache keeps the fact with the sums.**
  `report_accumulation._build_segment` skips a stable failed report and
  returns it in the segment's third element, which is cached with the
  segment and handed back on every reuse (`unreadable=`). Two wrong designs
  preceded this, both measured: caching the segment without the fact (the
  file was never looked at again and nothing could say which report was
  missing), and sending the whole aggregate to the plain loop when a segment
  had a failed report (every change anywhere re-read every file: 1.7 s per
  load at 24 samples and 7.3 s at 96 with 30 batches each, against 57 ms and
  190 ms now, which is what a healthy tree costs). The segment's state
  includes each file's ctime, so a report made readable by a change of
  permissions is picked up: at once when nothing else is readable (an empty
  aggregate is never cached), otherwise with the next change of the tree,
  because the aggregate above it is cached on mtime and size.

Further rules:

- **No grace period.** The stale list waits 30 s because a mid-write miss
  heals; a report is listed only when it was already past the stability
  window, and a state that changed with time alone would never reach the hub,
  which recomputes when the results tree changes. The parser also re-stats
  after a failure and drops the reason when the file's mtime or size moved
  during the attempt (a writer that replaces a report in place).
- **A missing or still-changing file is not unreadable; a settled empty one
  is.** A file touched within the stability window may still be written to
  (a writer creates it before it fills it) and is skipped without comment.
  One that has been left alone for the window and holds fewer than 10 bytes
  is listed as "is empty" or "holds only N bytes": that is a report cut off
  by a full disk. A real run does not write an empty report (nanometanf
  sends a sample without reads to a one-row placeholder before the
  classifier); a stub run does, by `touch`, and opened in the GUI it now
  reads RESULTS UNREADABLE. It used to read as "still
  being written" for ever, because `_is_file_stable` also demands 10 bytes;
  the loader's mid-write decisions now ask `_is_file_settled` (age only),
  which also means such a report is a cached answer and not re-parsed on
  every load. `_report_readable_now` keeps `_is_file_stable`, so between
  two copies of a batch report the one that can be read still wins;
  `_cumulative_readable_now` keeps it too: a cumulative report cut off
  with no last-good parse behind it cannot give a frame, and the lower tier
  is used in its place. It is recorded as pending (so that the result is
  not cached) only while it is inside the window; once it has been left
  alone, the lower tier is the answer and is cached like any other. The three places that decide whether a
  skipped report was mid-write read the clock BEFORE the parse and ask
  `_was_settled_at(path, that time)`: with a second clock read after it, a
  report that crossed the window between the parser's check and the
  caller's was cached as absent for good (rare, about 4 microseconds wide,
  and silent; `tests/test_settle_race.py`). A
  six-column file whose numeric columns are all unparseable yields an empty
  frame and is not listed.
- **One WARNING per file per five minutes, from the app process**
  (`_unreadable_warned`, cleared when that same file parses). A background
  callback runs in a process of its own with an empty throttle, and each
  one repeated the line (three for one file in a live run); a worker
  (`loader_utils._in_worker_process`) now logs it at DEBUG. The app process
  loads every report the verdict counts. The per-attempt message is logged at DEBUG on
  this path; an unexpected exception in the parser is still logged at ERROR
  with its traceback every time.
- **INSUFFICIENT READS, NOT SCREENED and PIPELINE ERROR carry no clause**,
  like the stale-data clause. On ACTION REQUIRED the attribution note may
  name the same sample as "not readable this poll"; the two statements agree.

`GET /api/v1/samples` reports `has_output: true` for such a sample (a file
is on disk) and `unreadable_reports`, the number of that sample's reports
the verdict's load could not read. The hub computes the verdict before the
sample list and builds the list from the verdict's count
(`build_sample_views(..., unreadable_by_sample)`); the sample list must not
load the aggregate itself, because on a tick whose result cannot be cached
(a report still inside its window, the usual first tick after a change)
that repeated the whole load and doubled the tick (67 to 121 ms at 8
samples of 30 batches), and the hub spaces its ticks by their cost. The
count is part of the sample list's key, so a recovery that moves no mtime
still republishes the list. The exported report words the fact as the dashboard does;
its PIPELINE ERROR banner carries no run clause, as the dashboard's does
not, and with nothing readable it reads INSUFFICIENT READS or NOT SCREENED
with the clause where the dashboard reads RESULTS UNREADABLE. Seen live on
2026-11-27 in running real-time runs: with the first version a garbled
report as the only report gave RESULTS UNREADABLE on the API after 1.4 s and
on the banner after 3.9 s, and its verdict within 2.5 s of being replaced;
with the reworked version a garbled report beside a real detection added the
clause within 3 s on both and it was gone within 3 s of the file being
deleted. Pinned in `tests/test_unreadable_report.py`. Every branch
is unit-tested in `tests/test_verdict_selector.py`; keep new states in the pure
function so they stay testable without a running app. This mirrors the broader
`*_tab.py` → `*_helpers.py` split (pure logic in helpers, thin callback wiring
in the tab module) used across the dashboard, main, qc, and validation tabs.

**Per-sample attribution has one resolver: `core/utils/attribution.py`.** A
watchlist detection carries two taxids — `taxid` (the NCBI taxid on the
watchlist entry) and `detected_taxid` (the Kraken2 report taxid it matched) —
while `_load_per_sample_organisms` keys its dict by the *report* taxid. On an
NCBI database the two coincide, so looking a detection up by the wrong one
fails only on GTDB/custom databases, and it fails silently: a detection with no
resolved samples renders identically to one that legitimately spans none.
Never index `taxid_to_samples` directly; call `samples_for_detection(detection,
taxid_to_samples)` (tries `detected_taxid`, then `taxid`). Both watchlist match
paths emit `detected_taxid` — `check_organisms_with_mapping` always did,
`check_organisms` since the 2026-07-25 pass. `build_pathogen_attribution` pairs
each detection with its own samples and applies the entry's `alert_threshold`
per sample: the verdict is decided on the aggregate, so without that gate ten
barcodes at 50 reads each are all named for a pathogen with a threshold of 100.
Samples that clear only the discovery floor render as "aggregate across N
samples". When attribution is attempted and resolves nothing, the verdict
banner says so explicitly (`attribution_failed`) rather than omitting the line.
**Attribution counts `cumul_reads`, not the per-rank `reads` column.** Both
`_species_df_to_organisms` and the `PER_SAMPLE_DISCOVERY_FLOOR` filter above it
use it, and they must use the SAME column — gating on one and displaying the
other let a sample sit on both sides of the threshold. Measured on a real
Bioshield run: `barcode11` reads=29,721 / cumul=34,096 (the difference sitting
at *F. tularensis holarctica*), so the dashboard attributed 29,721 to a
detection the Organisms tab reported as 34,096; and `barcode16` reads=4 /
cumul=6, which put the run's negative control below a floor of 5 so its
contamination appeared nowhere at all. Both sites fall back to `reads` when the
column is absent. Regression-covered in `tests/test_attribution_read_column.py`.

**Real-time attribution fails in ways batch mode does not** (audit
2026-09-01, `docs/audit/realtime-attribution-2026-09-01.md`). Three guards,
all pinned in `tests/test_realtime_attribution.py`:

- **A sub-threshold sample is named, not just counted.** The verdict is
  decided on the aggregate, which crosses a watchlist entry's
  `alert_threshold` before any single barcode does; a batch run's barcodes
  are complete when the verdict appears, a realtime run's aggregate leads
  every barcode for most of the run. `_attribution_phrase` names the top
  samples alongside the aggregate qualifier rather than rendering a bare
  count. Measured at threshold 500: the completed batch run named
  barcode06/07/05 for *F. tularensis*, the realtime run named none.
  The threshold gate itself must NOT be removed -- ten barcodes at 50 reads
  each are not each positive for a pathogen with a threshold of 100.
- **A detection resolving no samples gets a second look without the
  discovery floor.** `PER_SAMPLE_DISCOVERY_FLOOR` (5) is correct for the
  general build and wrong for a taxon the aggregate already called above
  threshold, because the aggregate reaches that threshold by summing exactly
  the sub-floor counts the filter discards. On a real run *B. anthracis* sat
  at 4/3/3 reads across three barcodes: ACTION REQUIRED for a select agent,
  attributed to nobody, while the exported report (which applies no floor)
  named all three correctly. `augment_attribution_for_unresolved` is the
  single entry point and is used by the verdict banner, the alert panel AND
  the modal breakdown -- fixing one surface alone produced a banner naming
  barcodes above a card showing none. It returns the input unchanged when
  nothing needs filling in, and a COPY otherwise: the input is the shared
  per-tick memo. **Never pair built attributions against the detection list
  by position** to find what failed to resolve: `build_pathogen_attribution`
  deduplicates by label and re-sorts by read count, so the Nth attribution is
  not the Nth detection. Ask per detection with `samples_for_detection`.
- **An unread sample is not a clean sample.** `_load_per_sample_organisms`
  separates "no report on disk yet" and "report mid-rewrite" from "measured
  and carries nothing"; realtime lists a sample as soon as its directory
  appears and rewrites its cumulative report every batch, so both windows
  recur all run. `unmeasured_samples` exposes the gap and the banner names
  it. It reports a PARTIAL gap only -- when nothing is readable the
  verdict's own no-data states already say so.

A multi-sample moderate-tier alert card names its highest-count sample plus a
"+N more" pill (`_render_sample_attribution`). Chips per barcode stay
suppressed for the component budget, but a bare count pill told the operator a
detection spanned barcodes without saying which.

`tests/fixtures/realtime_attribution/` is the only fixture in the suite shaped
like a realtime results tree (progressive cumulative report, per-batch reports,
incremental-layout markers); every other attribution test writes a flat
`<sample>.kraken2.report.txt` and therefore cannot see any of the above. Use
`scripts/audit_realtime_attribution.py <results_dir> --config <config.yaml>` to
diagnose a live or captured outdir hop by hop.

**How a real-time run ends is part of the verdict** (round-4 audit,
`docs/audit/realtime-round4-2026-09-02.md`; do not regress). The audit drove
three real-time runs, three Stop drills, two Continue drills and a hard kill
with nanorunner and found the end of a run to be the least truthful moment:

- **A stopped run is recorded and rendered as stopped.** `stop()` and the
  inactivity backstop call `_mark_stop_intent` BEFORE signalling Nextflow
  (the monitor thread polls every 5 s and would otherwise classify the dying
  process as completed or errored), then `_finish_stopped_locked`, which
  writes `final_status: stopped`, `stop_reason`, `ended_at`,
  `files_processed` and `input_files_at_end` into `.nanometa.run.json`.
  `get_status()` exposes `stopped_run`; the header says "Stopped (reason)",
  the banner badge STOPPED, and `with_failure_clauses` appends "run stopped
  ... counts are partial". `pipeline_status == "stopped"` alone means idle
  as well, so a real stop is the one with a `stop_reason`. Dash's
  completion toast (`auto_navigate_on_completion`) reads `stopped_run` /
  `stop_reason` from the status, so a Stop from another tab, the API or the
  backstop reads "was stopped before it finished" (plan 4a, R4; the
  per-tab `user-stop-requested` Store is gone;
  `tests/test_run_control_dual_rendering.py::test_a_stop_made_elsewhere_is_announced_as_stopped`).
- **The report reads the run state.** `read_final_run_status` returns
  `run_state` (completed / stopped / error / active / unknown); `active`
  means the metadata was written at Start, no terminal status exists and
  `.nanometa.lock` is present, i.e. an export taken mid-run. The template's
  `run_clause` qualifies every decision banner; it is set ABOVE the
  `<!-- DECISION BANNER -->` comment because `test_report_read_depth_gate`
  slices the template from that comment to the banner's first matching
  `endif`.
- **The real-time timeout is an inactivity timer.** nanometanf
  (`subworkflows/local/realtime_monitoring/main.nf`, checked 2026-12-02)
  stops once no new file has arrived for `realtime_timeout_minutes` plus the
  grace period; every file resets it. The form's help says so, the auto-stop
  chip anchors on the newest input file (`_compute_auto_stop_deadline`), and
  `_unprocessed_input_note` states the inbox-minus-processed gap for a
  finished real-time run (header and report). The GUI backstop is a separate
  inactivity timer on task progress, and it waits the timeout plus the grace
  period (`_pipeline_grace_minutes`: the configured whole number of at least
  1 the launch sends, else nanometanf's default 5) plus
  `BACKSTOP_MARGIN_MINUTES` (5). With the timeout alone it fired about five
  minutes before the pipeline's own timer, so on the 96-barcode live run of
  2026-12-17 a run that had classified every file it was given was recorded
  "stopped (inactivity timeout)", counts partial, without its end-of-session
  steps (`tests/test_monitor_status.py::TestThePipelinesOwnTimerEndsAHealthyRun`).
  A file whose reads all fail the length filter (the negative-control chunks
  there, 19 files) reaches no per-batch report, so the ledger has no line
  for it and the header counts it as "not classified by this run".
- **Failed-and-ignored tasks are named.** `processes_failed` reaches the
  header ("N tasks failed (skipped)") and the verdict subtitle; the reads of
  an isolated failure are absent from every count (except of a confirmation
  check, `split_failed_tasks`) and nanometanf's own
  `aggregation_stats.json` cannot see a QC-stage failure because batch ids
  are assigned after QC.
- **Every launch path resolves the outdir the same way.** The collision
  handler (Continue / Archive) used the app-config State as is; a tab whose
  Store never carried `results_output_directory` launched into a fresh
  `~/.nanometa/data/analysis_<ts>` while the modal promised the described
  folder. It now resolves via `resolve_run_outdir` and pins the directory
  the modal showed. Since plan 4b every launch path plans from the
  configuration service's configuration (C10), and a tab's `app-config`
  follows the service (`follow_config_service`, see "API and state hub").
- **Continue into a populated outdir shows the continued run.**
  `get_available_samples` unions the manifest with disk discovery (the
  manifest is written once, at session end, and describes the previous
  run); `load_kraken_data` takes the canonical JSON for a named sample only
  when `_canonical_is_current` (no older than the sample's reports); the
  no-data mapping globs `kraken2/<sample>/batch_reports/` too. nanometanf's
  `-resume` cannot cache-hit in real time (every file's meta carries a
  wall-clock stamp); the collision modal therefore describes Continue in
  real time by what nanometanf's own ledger does (see "Continue in real
  time is the pipeline's job" below).
- **A switched-on watchlist must exist.** `unresolved_watchlist_ids`
  (`watchlist_manager.py`) is the single question the CRITICAL readiness
  check "Watchlist Files" and the startup toast both ask. Since plan 4d it
  asks the live watchlist's switched-on lists, not the configuration's
  block, and the row reads "Every switched-on watchlist was found" or
  "Switched-on watchlist(s) were not found: <ids>" (ruling E;
  `tests/test_unresolved_watchlists.py`). `bioshield_agents` is not a
  package built-in: a config copied under a new filename gets a new
  project dir with an empty watchlist folder and used to load zero entries
  silently.
- **RESULTS UNAVAILABLE needs `dir_seen`, and `dir_seen` is per
  directory.** The fingerprint string hashes the path and is never empty;
  the Store carries a sticky `dir_seen` and `_fingerprint_marks_dir_seen`
  decides. A never-created results directory is STANDBY. The Store also
  names the directory it describes (`dir`), and a previous `dir_seen`
  counts only for that same directory: carried across a directory switch it
  made a folder that had never been created read as seen once any other
  results folder had been viewed in the session.
- **A lost results directory outranks "starting".** `select_verdict` skips
  its starting branch when `results_dir_lost and not main_dir_available`,
  so the no-data tail reports RESULTS UNAVAILABLE. "Starting" means the run
  is active with zero reads, which is also what a vanished directory reads
  as, and with the starting branch first a run whose results folder
  disappeared kept reading SCREENING (found 2026-11-26 while building the
  state hub; reproduced at the function level before the fix). The two
  rules depend on each other: without the per-directory flag, the first
  seconds of a run in a new folder would read RESULTS UNAVAILABLE. A crash
  during startup with the folder gone reads RESULTS UNAVAILABLE, the same
  order the no-data tail already used. Pinned in
  `tests/test_verdict_selector.py::TestResultsDirLost`,
  `tests/test_fingerprint_dir_gate.py::TestDirSeenIsPerDirectory` and
  `tests/test_verdict_banner_callback.py::TestNeverCreatedDirIsNotLost`.
- **A served last-good frame is transient; so is a tier fallback.**
  `_parse_kraken2_report` marks realpaths it served from `_last_good_frame`
  in `_fallback_served_paths`; the per-sample branch, the aggregate plain
  loop and `report_accumulation.aggregate_with_sample_cache` (via
  `is_transient`) refuse to cache a result built on one. Report discovery
  keeps the previous tier for one poll when a cumulative report is inside
  its first stability window with no last-good behind it
  (`_cumulative_readable_now`, `_tier_fallback_paths`,
  `_has_pending_cumulative`). The stability window closes by time passing,
  which changes no mtime and therefore no cache key: caching a stand-in
  under the new fingerprint served it until the next rewrite (five polls
  on the replay) and the parse path that clears the staleness registry was
  never reached again (the "1 sample serving stale data" that sat on a
  COMPLETE banner). Reproduce with `scripts/audit_replay_snapshots.py`;
  tests must advance the loaders' clock, never touch the mtime.
- **On-demand validation waits for the run to end.** It shares the live
  run's launch dir, work dir and outdir and adds a bare `-resume`. Since plan
  4g the server refuses it, for another instance's run on the same results
  folder too, and a Start is refused while a validation runs (see "On-demand
  validation", "Take, then check").
- **Any kraken2/<sample>/ folder names the sample.** `_NESTED_SAMPLE_SUBDIRS`
  (`reports`, `batch_reports`, `batches`, `stats`) in `sample_detector`; the
  incremental classifier publishes `reports/` first, and because
  `get_available_samples` caches on TOP-LEVEL directory mtimes, a folder
  appearing inside an existing sample directory never refreshes the list.
- **"Files processed" is this run's.** `NextflowManager._launched_at` is
  stamped at launch and `_parse_realtime_stats` ignores older snapshots;
  `realtime_batch_stats` is in `RESULT_SUBDIRS` so Archive moves it (H36).
  In real time the count is this run's lines of nanometanf's ledger
  `pipeline_info/processed_inputs.tsv` (`_ledger_files_processed`;
  `completed_at` in local time, before the launch not counted, a file
  listed twice counted once); the snapshots only without a ledger. The
  snapshots are written by a later step: on the 96-barcode live run of
  2026-12-16 none came in 42 min, and a stopped run read "0 files
  processed" over 85 classified files
  (`tests/test_nextflow_manager.py::TestParseRealtimeStats`).
- **Readiness checks the folder the next Start writes to**
  (`ReadinessChecker._run_folder`, `resolve_run_outdir`), not
  `results_output_directory`, which is written at Start: before a first
  Start an override read "No output directory configured" and the
  low-disk floor was never checked. Its parent must exist, because the
  launch validates the parameters (`validate_nanometanf_params`) before it
  makes the folder. `readiness_fingerprint` carries
  `results_dir_override`, `analysis_name` and `project_dir`
  (`tests/test_readiness_run_folder.py`). Nextflow that finds no Java is a
  CRITICAL "Nextflow Version" row (`_NO_JAVA_RE`), not "Could not parse"
  (`tests/test_readiness_offline_checks.py::TestNextflowWithoutJava`).
- **A mid-run Apply keeps the run's folders.** While a run is active or
  starting, `ConfigService._pin_run_folders` sets every
  `RUNNING_RUN_PATH_KEYS` value (`results_output_directory`,
  `results_dir_override`, `nanopore_output_directory`, an empty override
  included) from the launched configuration (`backend.config`) for Apply,
  Reset, Load, a downloaded database and an import; other settings apply at
  the next Start, and the notice says so (`FOLDERS_NOT_APPLIED`; a changed run
  name adds `NEXT_RUN_FOLDER`). Pinning only the computed folder let a
  mid-run change move the next run, where no collision dialog appears (H11,
  RT4; `tests/test_config_service.py::test_a_mid_run_apply_pins_the_launched_folders`).
- **Continue in real time is the pipeline's job, not Nextflow's cache.**
  nanometanf (dev, 2026-09-02) keeps `pipeline_info/processed_inputs.tsv`
  (one line per batch that reached a per-batch report), skips ledgered files
  at intake under `-resume`, seeds the cumulative accumulator from
  `kraken2/<sample>/stats/batch_N_taxid_counts.json` and hands the previous
  run's batch files to the final aggregator (`lib/RealtimeResume.groovy`).
  The collision modal's Continue text describes exactly that and says an
  older pipeline classifies everything again. Nextflow's task cache can never
  cover a real-time run: batch ids are assigned on arrival.
- **Real-time intake has no start-up blind window (nanometanf dev,
  2026-09-02).** Nextflow starts the `watchPath` listener in a session
  igniter and takes the directory at that moment as its never-reported
  baseline, so a listing taken at script evaluation left a gap. nanometanf
  creates the watcher first, lists from a later igniter and again ten
  seconds in, hands each path on once, and lists with its own vanish-tolerant
  walk because `file()` returns a partial listing when an entry is renamed
  away mid-walk (`lib/RealtimeIntake.groovy`). `fastq_fail/` and
  `fastq_skip/` are excluded at intake, so a MinKNOW run folder is a valid
  watch directory.
- **Lost inputs have a marker.** nanometanf's QC and classification processes
  run `bin/nanometanf_lost_input_marker.sh` as their `afterScript` (which
  Nextflow runs after the command with `$nxf_main_ret` in scope); an exit-1/2
  failure writes `pipeline_info/lost_inputs/<STAGE>.<sample>.<hash>.json`
  naming the staged input files. `run_status.read_lost_inputs` reads them
  with or without run metadata and the report's `run_clause` lists them. The
  two validation stages write markers too; they are left out there
  (`CONFIRMATION_STAGES`), because no read is missing from a count when a
  confirmation check failed.
- **Isolated task failures are recorded and named after the run.**
  `.nanometa.run.json` carries `processes_failed` and `failed_tasks`
  (trace labels such as `CHOPPER (barcode06_chunk3.fastq.gz)`); a label is
  the task's name without its workflow path (`core/utils/task_names.py`, for
  the trace and for Nextflow's error line), never cut at a colon of the tag,
  because the per-organism tasks are tagged `barcode01:taxid263`
  (`tests/test_failed_task_labels.py`).
  `read_final_run_status` exposes them, the report's `run_clause` names
  them and states their reads are absent from every count, names failed
  confirmation checks in a clause of their own (the counts are not
  affected), and the header's
  Complete line names up to three (H20). Neither the manifest nor
  `aggregation_stats.json` can see a QC-stage loss.

Measurement traps from the same audit: a Chrome MCP tab covered by another
window is `document.hidden` and stops polling entirely (use the Playwright
MCP browser for operator-view readings); the demo launcher's `conda run`
swallows the app's stdout and stderr; `conda run` does not forward heredoc
stdin; `unmeasured_samples()` is a cached lookup that only the attribution
build refreshes.

**Configuration tab, round 5 (2026-09-03 audit,
`docs/audit/config-tab-round5-2026-09-03.md`; do not regress).** The
question was whether a value set in the form reaches the pipeline and does
what its label says. The rules that came out of it:

- **A number input is checked in the browser before the server applies.**
  Dash never sends a value the browser refuses (min, max or step), so a
  server fired on the click validated the OLD value and reported success.
  The click now writes `apply-config-request` after a browser-side
  `checkValidity()` pass over `#config-form-root`; `apply_config_changes`
  fires from that Store and refuses when the request names invalid fields.
  Integer fields carry `step=1`; the HTML step is anchored at `min`, so
  `min=1, step=50` accepted only 1, 51, 101 and the default 1000 could not
  be typed back.
- **The dirty baseline follows the validation outcome.** Apply writes the
  snapshot and clears the badge itself (a rejected Apply leaves both), Reset
  rebases and persists like Apply, and a form restored from the session draft
  is not marked initialised, so the badge reflects the restored edits.
- **Form fallbacks come from `config_loader.default_config()`.** The form
  loader reads every `.get(key, ...)` fallback from there; a literal that
  diverges (50 against 10 for `min_reads_for_validation`) shows one value
  while the app uses another until Apply.
- **`max_cpus` is the CPU control.** `pipeline_cores` was never read by the
  launcher, and `validation_cores` / `blast_cores` pinned cpus on process
  names nanometanf does not have (`BLAST_BLASTN`, `EXTRACT_VALIDATION_SEQS`).
  The generated `-c` config carries no validation cpu pins; the field sends
  `--max_cpus`, empty = pipeline default.
- **Check Interval is gone.** Real-time intake is event-driven (watchPath)
  and with `batch_size` 1 every file is a batch on arrival; the field reached
  only nanometanf's logged legacy `batch_interval`.
- **"Skip pre-existing files older than" does what it says** through
  nanometanf's `--max_file_age_minutes` (dev, 2026-09-03), applied to the
  start-up listing only. The old target, `max_avg_file_age_minutes`, is an
  alert threshold the GUI never displayed.
- **The launch sends what the header assumes.** `realtime_processing_grace_
  period` travels when the config carries it (the auto-stop chip counted it,
  the pipeline used its own default); a timeout of 0 is sent as null (the
  schema floor is 1, the GUI already reads 0 as "no timeout");
  `priority_samples` is not sent at all (it is matched against sample ids,
  and the watchlist taxids that used to travel there matched nothing);
  `enable_assembly` is dropped in real-time mode (per-batch Flye fails on
  every 2000-read batch).
- **Start says what it could not do.** `parameter_mapping.add_launch_warning`
  records a condition at params time (confirmation testing on with no
  genome), `NextflowManager.setup` collects it and `BackendManager.start`
  appends it to the message the "Analysis Started" toast shows. A failed
  preflight is not a finished run: `auto_navigate_on_completion` arms only on an
  authoritative running status, never on the optimistic `starting` write.
  A new Start clears the previous run's errors (a success after a failure
  was recorded as PIPELINE ERROR), and a fatal process failure names its
  task in `.nanometa.run.json` (`_failed_process_names`).
- **A sample folder is any direct subfolder holding reads.** The form's
  `find_sample_subdirs` and nanometanf's `InputDetector.sampleSubdirs`
  agree (MinKNOW's `fastq_pass`/`fastq_fail`/`fastq_skip` bins excepted);
  batch by_barcode with a custom-named folder generates a samplesheet so an
  older pipeline groups it too, and the real-time intake passes the watched
  root to `extractSampleId`.

**Round-5 live drills (2026-09-03; do not regress).** Four real-time runs
against the released build settled the questions the round-5 static pass left
open, and produced three fixes:

- **A zero-read report must never displace a populated one.** nanometanf
  publishes `<sample>.kraken2.report.txt` holding one `100.00 0 0 U 0
  unclassified` row for a sample that produced nothing this batch
  (`EMIT_EMPTY_KRAKEN2_REPORT`), while the cumulative report is rewritten
  every batch and so is perpetually inside its stability window. Discovery
  fell through to the placeholder and the sample read as a measured ZERO --
  85 s and 88 s at a Stop and a Continue, against 77 reads on disk.
  `_discover_sample_reports` now returns the pending cumulative instead when
  the standard tier `_report_has_no_reads`, so the sample serves its
  last-good frame or reads unmeasured. The H6 fallback is unchanged for a
  standard report that carries reads: the point of that fallback is to keep a
  sample MEASURED, and a zero-read stand-in is not a measurement.
- **The batching switch is mode-aware.** nanometanf branches on
  `kraken2_enable_incremental || realtime_mode`, so a live run always
  classifies incrementally whatever the switch says. It is disabled and
  forced on in real time (`sync_incremental_switch_to_mode`) and decides only
  in batch mode. Its old label, "Running totals in live mode", named the one
  mode where it had no effect.
- **Continue names the settings that changed.** `write_run_metadata` records
  `analysis_settings` (`_ANALYSIS_SETTING_KEYS`: the classifier, read-filter
  and validation knobs); `analysis_settings_diff` compares them and the
  collision modal renders an amber caution listing each `label: before ->
  after`. Continuing otherwise appended batches classified at one confidence
  to cumulative reports built at another, with nothing recording which rows
  came from which. A run that recorded no settings returns None and the modal
  stays silent.
- **The input layout is checked against the declared mode on every poll.**
  The Apply-time guard can only fire when the watched folder already holds
  files, and in real time it is legitimately empty at Apply, so by_barcode
  over a flat folder ran with one sample per file and no surface said so.
  `describe_layout_mismatch` (`core/utils/auto_detect.py`) is the one
  definition; `BackendManager._update_file_counts` evaluates it from the
  same listing that counts waiting files and publishes
  `status["input_layout_mismatch"]`; the verdict subtitle
  (`with_failure_clauses`), the header (running and finished) and the
  readiness "Input Directory" check all carry it. Mixed layouts and an
  undeclared mode are not called a mismatch. Pinned in
  `tests/test_input_layout_mismatch.py`; verified live on the flat-folder
  drill.

**Assembly, Stage 1 (2026-09-04; do not regress).** The audit
(`docs/audit/assembly-2026-09-03.md`) found the one feature that could run,
succeed, report no failures and publish a number that was not a result. The
repair claims nothing untrue:

- **Depth is shown beside the shape.** `assembly_coverage`
  (`viewmodels/assembly.py`, since plan 3b) takes the median
  per-contig coverage and the Reports panel renders it as a KPI; below
  `LOW_COVERAGE_ASSEMBLY` (10x) it says the contigs are fragments rather than a
  genome, against the `USABLE_ASSEMBLY_DEPTH` of 30x. Flye states its coverage
  in its own log and the canonical writer keeps it per contig, but the summary
  block never carried it, so the KPI row -- which renders exactly the summary --
  showed 63 contigs at an N50 of 12,368 built at a median coverage of 4.
- **`build_assembly_panel` never returns `""`.** Off, failed, awaiting and
  produced are four distinguishable cards; the failed state is derived from
  nanometanf's lost-input markers via `assembly_failed_tasks`
  (`viewmodels/assembly.py`; since plan 3b the Dash card and the React page
  render one view, whose states are off, awaiting, unknown, failed, declined
  and produced). Returning the
  empty string made a failed assembly and a disabled one the same blank space.
- **Miniasm is withdrawn from the GUI**, as fastp was from the QC select: it
  writes no canonical output, so choosing it left the Reports tab the form
  named blank, and it has no bioconda build for Apple Silicon. The form loader
  shows flye for a saved miniasm and logs why; a config file may still request
  it, and the pipeline path is repaired rather than removed.
- **The real-time drop is a launch warning**, not a log line, so the Start
  toast says the switch was overridden.
- `canonical_loaders.load_canonical_assembly` is gone: no callers, and a
  different JSON shape from `assembly_loader`, which is what the tab reads.

**An organism is its clade, on the pipeline side too (2026-09-04).**
`EXTRACT_READS_BY_TAXID` matched the taxid exactly, so confirmatory BLAST and
minimap2 aligned 279 of the 1,051 reads of *F. tularensis* in one real sample
— 27% of the organism — and the assembly depth gate read 0.23x where the clade
gives 1.95x. Extraction now selects the clade, resolved by
`KreportTree.cladeOf` from the sample's own report. The clade always contains
the requested taxid, so an absent or unreadable report degrades to exact-node
behaviour rather than to nothing. This is the same rule
`core/taxonomy/ranks.py` established on this side; the two had disagreed.

**Assembly in real time (Stage 3, 2026-09-04).** Assembly is no longer dropped
in a live run. `AssemblyReadAccumulator` holds each sample's read files and
answers when an attempt is due -- every `assembly_batch_interval` files,
provided the pool grew by `assembly_min_growth`, plus a final attempt at
session end -- and `ASSEMBLY_READ_POOL` concatenates the set so the assembler
sees the sample rather than one arriving file. Each attempt is built from a
superset of the last, so a newer result supersedes the previous one instead of
competing with it; before this, each BATCH overwrote the last and a 28-file run
left four artifacts, each a single batch's assembly. The accumulated files are
staged one per directory (`stageAs`), because every batch of a sample carries
the same QC output name and staging them flat fails with an input file name
collision. Batch mode emits each sample
once, so its first emission is also its final attempt and one code path serves
both modes: do not add a `realtime_mode` branch here.

**Assembly, Stage 2 (2026-09-04; do not regress).** The feature now measures
before it assembles, and records the answer either way.

- **The decision record is the contract.** nanometanf's `ASSEMBLY_DEPTH_GATE`
  writes `<sample>[.taxid<N>].assembly_decision.json` into
  `canonical/assembly/` on EVERY path, attempt or decline, and only cleared
  read sets reach an assembler. `reason` is a closed vocabulary the GUI
  branches on (`attempt`, `insufficient_depth`, `insufficient_bases`,
  `no_reads`, `no_reference`, `low_depth_override`); `reason_text` is what it
  renders. Adding a value is a cross-repo contract change.
- **A decline is a result, not an absence.** `load_assembly_decisions` reads
  the records and the Reports panel renders each declined target with its
  depth bar and shortfall. On a real corpus nothing reached 2x of its
  reference where a draft needs 30x, so declining is the normal answer for
  shallow input; an empty panel would say nothing at all.
- **`assembly_scope` selects what is assembled** (`metagenome`, `targeted`,
  `both`). Targeted reuses the per-organism reads confirmation testing already
  extracts, so there is one extraction path, and `ASSEMBLY` is therefore
  invoked after `VALIDATION` in `workflows/nanometanf.nf` -- Nextflow orders by
  data dependency, so this changes no execution order. Asking for targeted
  without confirmation testing is a launch warning, not a silent downgrade.
- **`assembly_allow_low_depth` is the escape hatch** and every artifact it
  produces carries `low_depth_override` with "fragments" in its reason text.
  If any surface drops that flag the hatch becomes the defect the gate exists
  to remove.
- **Field hardware is capped, not refused**: 4 CPUs, a 4 hour ceiling and
  `maxForks 1`, with a targeted default. Set the ceilings in
  `conf/modules.config` resolved from a param, never only in
  `conf/field.config` -- modules.config is included after the profiles and
  wins for any directive it sets.

Pipeline side (nanometanf): all three assembly processes carry the same
`errorStrategy` and write lost-input markers -- FLYE alone was isolated, so a
miniasm exit ended a run whose five samples had already been classified. The
manifest reports the assembly files that exist rather than deriving one name
per sample. Assembly is capped at `maxForks 1`, and the all-vs-all PAF stays
in the work directory.

**Negative controls.** `is_negative_control` reads the config's
`negative_control_samples` list first, then falls back to name patterns:
`NTC` / `neg_ctrl` / `blank`, fused numeric suffixes (`NTC1`, `blank2`,
`neg1`), and "negative" beside a *sample identifier*
(`negative_barcode16`, `neg_01`). The identifier rule is what distinguishes a
control from `negative_strand_test`, where "negative" describes a molecule
rather than naming a sample. Note the fallback cannot help under `by_barcode`
input, where the sample is `barcode16` and the prefix never leaves the FASTQ
filename — declaring it is the only route, which is why there is now a
multi-select for it in the Configuration tab (Essential Settings). Its options
are the detected samples UNIONED with the saved values: a `dcc.Dropdown` drops
any value with no matching option, so without the union a control declared
before the run produced data would be erased silently.

A control that carries a detection is **reported, never acted on**.
`build_pathogen_attribution` fills `negative_control_samples` /
`_reads` / `_fraction`, and the banner appends "— also in negative control
barcode16 (6 reads, 0.02% of positives)". Two limits, both test-pinned: it
states the observation and never the cause (crosstalk, carryover and a
genuinely contaminated control are indistinguishable from here), and it never
weakens the detection — controls are excluded from the triggering-sample list
but a detection carried only by a control still resolves, as "(negative
control only)". Regression-covered in `tests/test_attribution.py`,
`tests/test_negative_control_naming.py`,
`tests/test_negative_control_reporting.py`,
`tests/test_negative_controls_form_field.py` and
`tests/test_verdict_banner_callback.py`.

**Pathogen Report modal references are built dynamically.** The report's
external links come from `build_reference_links()` in `dashboard_helpers.py`,
which never emits a link to a wrong or nonexistent record: NCBI Taxonomy only
for a real NCBI taxid (`is_real_ncbi_taxid`, `core/taxonomy/pseudo_taxid.py`) or a resolved `ncbi_link`; GTDB
only when a resolved `gtdb_link` exists (never reconstructed from a name);
Federal Select Agent Program (`SELECT_AGENTS_URL`,
`https://www.selectagents.gov/sat/list.htm`) always. The old CDC
`niosh/topics/emres/chemagent.html` link was dead (404) and topically wrong
(chemical agents) — do not reintroduce a CDC bioterrorism-category URL; CDC
retired that tree in 2024. Confidence in the report is `compute_detection_confidence`
(read-support bands, not a statistical CI), and the report view's
`taxid_validation_label` (`viewmodels/pathogen_report.py`; `build_detection_meta`
was removed with the Dash builder in plan 3b) labels
the watchlist `validated` flag as "Taxonomy ID" validation so it is not
confused with the confirmatory BLAST/minimap2 results on the Validation tab.
Every opening of the dialog, in Dash and in React, renders that one view
(see "API and state hub", plan 3b).

**Export Results report generator** (`core/export/report_generator.py`). The
report's decision banner and Watched Organisms table are driven entirely by
`watched_results`, so `_screen_watchlist` must iterate the handed entries —
a `Dict[key, WatchlistEntry]`, NOT a list of dicts —
via `.values()` with attribute access, matching by `db_taxid` → NCBI `taxid` →
name. Iterating it wrong silently empties the threat screen (a false negative
in the archived artifact); regression-covered in `tests/test_report_generator.py`.
Classification counts delegate to `get_classification_stats`; organism abundance
uses species (`S`) rank only with Kraken2's `%` column (never `reads.sum()` —
double-counts genus and over-states). Subspecies get their OWN table rather than joining the organism ranking:
`_extract_organisms(df, ranks=...)` is called twice per sample, once for `S`
and once for `S1/S2/S3`. Mixing them would rank a species against its own
children — *F. tularensis* at 99.87% beside *F. t. holarctica* at 30.9% —
which invites the reader to add rows that already contain each other. The
section is omitted entirely when the database resolves nothing below species.
Raw files copied are `RAW_SUBDIRS` (`core/export/raw_copy.py`)
(kraken2/fastp/seqkit/taxpasta/validation/on_demand_validation/pipeline_info),
AppleDouble-filtered, skipped above `export_max_raw_bytes` (default 5 GiB).
Plotly is inlined for offline self-containment; `offline_mode` suppresses the
CDN fallback so an offline report never emits a dead `<script src>`. The export
runs as a `background=True` worker with staged `set_progress` (since round 2,
2026-08-24; it previously ran synchronously because a worker's
`WatchlistManager` singleton is empty). Since plan 4c the generator loads no
watchlist: `generate(output_dir, *, watchlist: WatchlistInput, ...)` screens
what its caller hands it (`report_inputs.py`): the Dash worker
`WatchlistInput.from_request` of its `export-request`, into which the
main-process gate writes `live_watchlist_request` (the live manager's
`watchlist_entries_snapshot`, which carries `alert_threshold` and
`action_required`, or a `load_error`, never an empty list) at the click; the
tab's `watchlist-entries-snapshot` Store is not used, because only this
tab's watchlist edits refresh it. The run-end report and the CLI `WatchlistInput.from_manager(get_watchlist_manager(),
config)`. A failed load (`load_error`, the exception's type and message) or a
failed screen reads NOT SCREENED with `not_screened_sentence` beside it and
in `summary.json`; Dash's message says so in amber, the run-end report logs
it, `nanometa-report` exits 1 after writing. Each export writes a new
subfolder `nanometa_report_<YYYY-MM-DD_HH-MM-SS>` (`_2`, `_3`, ... by atomic
`mkdir`, `report_folder.py`) and returns its `report.html`; the run-end
report and the CLI pass `new_subfolder=False` and keep
`<results>/report/report.html`, which the Reports page lists. A
`progress_cb` raising `ExportCancelled` (checked per raw subfolder and at
most every 0.5 s of file copying) or any failure removes the subfolder and
re-raises; Dash's Cancel kills its worker, which leaves the partial
subfolder. The export modal STAYS OPEN
during the run showing the progress bar, and the terminal status renders
inside it plus a page toast; never mutate the LIVE singleton from the worker.

**The report's "Alert acknowledgements" section (plan 4g)**
(`core/export/acknowledgement_section.py`; `alert_acknowledgements` in
`summary.json`). It lists every line of the run's log with the reads then and
the reads this report counts, and names the alerts behind ACTION REQUIRED that
have no acknowledgement. It is absent when there is neither, and it changes no
banner, count or table. Which alerts those are is asked of the Dashboard's own
matching, run on the report's data by a detached manager
(`core/export/dashboard_alerts.py`, ruling R11), never derived from the
report's rows: two entries on one node are two rows and one alert. The run-end
report and `nanometa-report` carry it too
(`tests/test_report_acknowledgements.py::test_the_report_lists_every_acknowledgement_with_both_read_counts`,
`::test_the_reports_alerts_are_the_dashboards`,
`::test_the_decision_banner_is_unchanged`).

### macOS bind-mount gotcha

macOS writes AppleDouble (`._*`) sidecar files when writing to non-HFS+ filesystems,
including Docker bind-mounts. These break Nextflow when `NXF_HOME` lands on such a volume
(e.g. `Operation not permitted` on `._.gitattributes`). Fix: set `NXF_HOME` to a
Linux-native path (Docker volume or `/root/.nextflow`); short-term workaround is
`COPYFILE_DISABLE=1` and removing existing `._*` files.

## API and state hub

Phase 1 of the React migration (`docs/decisions/0011-react-frontend-on-a-typed-api.md`,
`0012-state-lives-on-the-server.md`) added a typed HTTP API beside the Dash
app; Phase 2 (2026-11-27) added the alert and readiness endpoints and a
read-only React preview at `/v2` (`0013-frontend-is-built-at-release.md`).
Phase 4a (2026-12-02) added the first write routes, Start and Stop, behind
a per-launch token (`0014-writes-need-a-launch-token.md`). Phase 4b
(2026-12-03) made the configuration service the one configuration of the
process and added the Configuration page at `/v2/configuration`. Phase 4c
(2026-12-03) added the report export, the QC plot files and the Taxonomy
file (`0014` write guard and the jobs of 4a are reused). Phase 4d
(2026-12-04) made the watchlist service the one owner of watchlist changes,
kept the watchlist in a state file across restarts and added the Watchlist
page at `/v2/watchlist` (see "Watchlist System"). Phase 4e (2026-12-04)
put every preparation through one set of stage entry points under one
installation lock, kept each stage's last record in a file and added the
Preparation page at `/v2/preparation` (see "Preparation"). Phase 4f
(2026-12-10) made bundle export, verify and import server jobs in the
app's process and added the Deployment page at `/v2/deployment` (see
"Offline Deployment"); Dash's Deploy Offline wizard was removed. Phase 4g
(2026-12-10) added Acknowledge, the on-demand validation and the Organisms
page's star, and completes Phase 4: every row of the parity checklists
(`docs/parity/`) is ported, or states why it is not.
Reference: `docs/api-reference.md` ("HTTP API (v1)"), schema
`docs/api/openapi-v1.json`; frontend: `docs/developer-guide.md`.

Layout: `nanometa_live/viewmodels/` (`run.py`, `verdict.py`, `samples.py`,
`alerts.py`, `readiness.py`, `organisms.py`; plan 3b: `dashboard.py`,
`notices.py`, `throughput.py`, `pathogen_report.py`,
`pathogen_report_opening.py`, `reports.py`, `assembly.py`, `report_tiles.py`;
plan 3c: `qc_inputs.py`, `qc_cards.py`, `qc.py`, `qc_table.py`, `qc_charts.py`;
plan 3d: `taxonomy.py`; plan 3e: `validation.py`, `validation_texts.py`,
`validation_reads.py`; plan 3f: `validation_coverage.py`,
`validation_coverage_detail.py`, `validation_coverage_statements.py`,
`validation_consensus.py`, `validation_export.py`; plan 4a: `run_control.py`;
plan 4b: `configuration_fields.py`, `configuration.py`,
`configuration_apply.py`, `configuration_groups.py`,
`configuration_folders.py`; plan 4c adds none: the export's inputs and
folder rule are in `core/export/report_inputs.py`, `raw_copy.py` and
`report_folder.py`; plan 4d: `watchlist.py`, with its words, view types
and pieces in `watchlist_texts.py`, `watchlist_views.py` and
`watchlist_entries.py`, and the service and state file in
`core/watchlist/service.py` (operations in `service_operations.py`,
outcomes in `service_outcomes.py`, state helpers in `service_state.py`,
entry fields in `entry_fields.py`) and `state_file.py`; plan 4e:
`preparation.py`, with its words, cache reads and view types in
`preparation_texts.py`, `preparation_genomes.py` and `preparation_views.py`,
and the engine's pieces in `core/workflow/preparation_records.py`,
`preparation_state.py`, `preparation_runs.py`, `core/utils/genome_files.py`,
`core/taxonomy/live_mappings.py` and `profile_override.py`; plan 4f:
`deployment.py` and `deployment_texts.py`, and the engine's pieces in
`core/workflow/bundle_children.py`, `bundle_import_marker.py` and
`bundle_adoption.py`; plan 4g: `acknowledgements.py`, `on_demand.py`,
`organism_validation.py`, `organism_watch.py` and `report_result.py`, and in
`core/workflow/` `acknowledgements.py`, `process_lock.py`, `run_lock.py`,
`validation_lock.py`, `on_demand_genomes.py` and `on_demand_failures.py`),
`nanometa_live/api/` (`config_service.py`, `hub.py`, `events.py`, `app.py`,
`models/` (one module per page since plan 3b), `organisms.py`, `dashboard.py`,
`reports.py`, `qc.py`, `taxonomy.py`, `validation.py`, `validation_coverage.py`,
`write_guard.py`, `jobs.py`, `run_control.py`, `configuration.py`,
`exports.py`, `export_registry.py` (plan 4c), `watchlist.py`,
`watchlist_jobs.py` (plan 4d), `preparation.py`, `preparation_jobs.py`,
`preparation_words.py` (plan 4e), `deployment.py`, `deployment_jobs.py`
(plan 4f), `acknowledgements.py`, `on_demand.py`, `on_demand_jobs.py`,
`organism_watch.py`, `event_types.py` (plan 4g),
`frontend.py`, `server.py`, `server_choice.py`),
`nanometa_live/web/` (stdlib only: Dash imports it), `frontend/` and
`nanometa_live/app/assets/sse_client.js`. Dash renders the plan 3b views
through `app/tabs/dashboard_render.py` and `app/tabs/reports_helpers.py`, and
the plan 3c views through `app/tabs/qc_render.py`, the plan 3d view
through `app/tabs/taxonomy_render.py`, the plan 3e views through
`app/tabs/validation_render.py`, and the plan 3f views through
`app/tabs/validation_coverage_render.py`, `app/components/coverage_plots.py`
and `app/tabs/consensus_helpers.py`. The
pydantic response models live in `api/models/`, which only `api/` imports;
`viewmodels/` holds plain
functions and dataclasses, because the Dash app imports it and must still
start on the old server where pydantic is absent.
Routes, all under `/api/v1`: `GET /health`, `/run/status`, `/run/readiness`,
`/verdict`, `/samples`, `/alerts`, `/alerts/{taxid}/samples`, `/organisms`,
`/samples/{sample}/organisms`, `/organisms/export`,
`/samples/{sample}/organisms/export`, `/dashboard`,
`/samples/{sample}/dashboard`, `/dashboard/samples`, `/run/notices`,
`/alerts/{taxid}/report`, `/organisms/{taxid}/report`,
`/watched/{entry_key}/report`, `/reports`, `/reports/files/{key}`, `/qc`,
`/samples/{sample}/qc`, `/qc/samples`, `/qc/charts`, `/qc/export`,
`/samples/{sample}/qc/export`, `/taxonomy`, `/samples/{sample}/taxonomy`,
`/validation`, `/samples/{sample}/validation`, `/validation/export`,
`/samples/{sample}/validation/export`,
`/samples/{sample}/validation/{taxid}/reads`,
`/samples/{sample}/validation/{taxid}/reads/export`,
`/validation/coverage`, `/samples/{sample}/validation/coverage`,
`/validation/coverage/export`, `/samples/{sample}/validation/coverage/export`,
`/samples/{sample}/validation/{taxid}/coverage`, `/validation/consensus`,
`/samples/{sample}/validation/consensus`,
`/samples/{sample}/validation/{taxid}/consensus.fasta`, `/jobs`,
`/jobs/{job_id}`, `/events`, `/config`, `/config/presets`,
`/config/path-check`, `/config/folders`, `/exports/defaults`,
`/exports/{export_id}`, `/exports/{export_id}/report.html`,
`/taxonomy/export.html`, `/samples/{sample}/taxonomy/export.html`,
`/watchlist`, `/watchlist/lists/{list_id}/entries`,
`/watchlist/download.yaml`, `/watchlist/lookups/{job_id}`,
`/preparation`, `/preparation/genomes/unrecognised`, `/deployment`,
`/deployment/defaults`, `/deployment/estimate`, `/deployment/jobs/{job_id}`,
`/validation/on-demand`, `/validation/on-demand/jobs/{job_id}`;
and
`POST /run/start`, `POST /run/stop`, `PUT /config`, `POST /config/reset`,
`POST /config/presets`, `POST /config/presets/{name}/load`,
`DELETE /config/presets/{name}`, `PUT /config/offline`, `POST /exports`,
`POST /jobs/{job_id}/cancel`, `PUT /watchlist/lists/{list_id}`,
`DELETE /watchlist/lists/{list_id}`, `PUT /watchlist/entries/enabled`,
`PUT /watchlist/entries/{entry_id}`, `POST /watchlist/custom`,
`DELETE /watchlist/custom/{entry_id}`, `POST /watchlist/startup-note/dismiss`,
`POST /watchlist/imports`, `POST /watchlist/verify`, `POST /watchlist/lookup`,
`POST /preparation/run`, `POST /preparation/genomes/download`,
`DELETE /preparation/genomes/{genome_taxid}`, `DELETE /preparation/genomes`,
`POST /preparation/genomes/import`, `POST /preparation/genomes/import-mapped`,
`PUT /preparation/profile-override`, `DELETE /preparation/profile-override`,
`POST /preparation/readiness-check`, `POST /deployment/export`,
`POST /deployment/verify`, `POST /deployment/import`,
`POST /alerts/acknowledge`, `POST /organisms/{taxid}/validate`,
`PUT /organisms/{taxid}/watched`.
Phase 2 added the three routes, the fields `RunStatusResponse.header`,
`VerdictView.tone`, `attribution_label` and `attribution_failed_note`, and
the event `readiness.changed`. Phase 3a (2026-11-28, the Organisms page) added
the four organisms routes, `SampleView.last_data_at`,
`SamplesResponse.server_time` and `config.changed` (data
`{epoch}`, `{epoch, version}` since plan 4b, `{epoch, version,
watchlist_version}` since plan 4d): published when the
configuration service's version, the
active watchlist's signature or (plan 4d) the watchlist service's version moved, from the values the tick already reads
for the verdict's key, after `results.changed` and before `samples.changed`
and `verdict.changed`; a failed signature read is not a change. The Dash
page script relays it to other tabs and does not bump `sse-tick` for it,
because the fingerprint walk must not follow a watchlist toggle
(`tests/test_sse_dash_bridge.py::test_config_changed_is_forwarded_but_is_not_a_refresh`).
It exists because a change that leaves the verdict unchanged (an undetected
entry toggled under BELOW ALERT THRESHOLD, a declared negative control) sent
no event, and an open Organisms page kept its watched list until the results
next changed (`tests/test_state_hub.py::TestConfigChanged`).
Phase 3b (2026-11-29; the Dashboard remainder, the Pathogen Report and the
Reports page; note `docs/audit/react-dashboard-reports-phase3b-2026-11-28.md`)
added the nine routes from `/dashboard` to `/reports/files/{key}`, the fields
`RunStatusResponse.throughput` and `server_time`, `RunStateView.started_at`
and `ended_at`, `AlertCardView.report_key`, `WatchedRowView.counted_taxid`
and `entry_key`, and no event type. One field was retyped:
`WatchedRowView.taxid` became nullable (a required number named a wrong row
on a database whose taxids are not NCBI's; the route had not left the local
branch, ruling of Task 5).
Phase 3c (2026-11-29, the Quality Control page; note
`docs/audit/react-qc-phase3c-2026-11-29.md`) added the six QC routes and
their models (`api/models/qc.py`), no field on an existing model and no
event type.
Phase 3d (2026-11-30, the Taxonomy page; note
`docs/audit/react-taxonomy-phase3d-2026-11-30.md`) added the two taxonomy
routes and their models (`api/models/taxonomy.py`), no field on an existing
model and no event type.
Phase 3e (2026-11-30, the Validation page's shared view and its sequence-
matching (BLAST) sub-tab; note `docs/audit/react-validation-phase3e-2026-11-30.md`)
added the six validation routes and their models (`api/models/validation.py`),
no field on an existing model and no event type.
Phase 3f (2026-12-01, the Validation page's Genome Coverage and Consensus
sub-tabs; note `docs/audit/react-validation-coverage-phase3f-2026-11-30.md`)
added the eight coverage and consensus routes and their models
(`api/models/validation_coverage.py`), no field on an existing model and no
event type. Two values of existing routes changed: the `minimap2` summary of
`/validation` counts a "both" check once (V13), and every validation route's
error message names the exception's type only (`api/validation._message`;
`tests/test_api_validation_coverage.py::test_error_messages_carry_the_type_only`).
The plan's final fix wave added, on its own models, `horizon_note` to the
consensus view and `genome_breadth_label` to a coverage card, and the query
parameters `view` and `batch` to the two consensus routes.
Phase 4a (2026-12-02, run control; note
`docs/audit/react-run-control-phase4a-2026-12-01.md`) added `POST
/run/start`, `POST /run/stop`, `GET /jobs` and `GET /jobs/{job_id}`, their
models (`api/models/run_control.py`, `api/models/jobs.py`), the field
`RunStatusResponse.controls` and the events `job.progress` and `job.done`
(data `{job_id}`). `readiness.changed` is now also published when the
readiness service's result moves to another configuration's fingerprint
with equal content.
Phase 4b (2026-12-03, the configuration service and the Configuration page;
note `docs/audit/react-configuration-phase4b-2026-12-02.md`) added the ten
configuration routes and their models (`api/models/configuration.py`), the
field `RunStatusResponse.offline`, and `version` in the data of
`config.changed` (`{epoch, version}`); no event type.
Phase 4c (2026-12-03, Export; note
`docs/audit/react-export-phase4c-2026-12-03.md`) added `POST /exports`,
`GET /exports/defaults`, `GET /exports/{export_id}`,
`GET /exports/{export_id}/report.html`, `POST /jobs/{job_id}/cancel`,
`GET /taxonomy/export.html` and `GET /samples/{sample}/taxonomy/export.html`,
their models (`api/models/exports.py`, `JobCancelRefusal`), the job state
`cancelled` and the field `JobView.cancellable`; no event type. The
QC plots are not a route: the page makes them in the browser. Its final
fix wave added `ExportDefaults.running` (`ExportRunning`) and the refusal
codes `folder_missing` and `folder_in_copied`.
Phase 4d (2026-12-04, the Watchlist; note
`docs/audit/react-watchlist-phase4d-2026-12-03.md`) added the fourteen
watchlist routes (four reads, ten writes), their models
(`api/models/watchlist.py`), the job kinds `watchlist_import`,
`watchlist_verify` (cancellable) and `watchlist_lookup`, the guard
`require_local_lookup_read` and `watchlist_version` in the data of
`config.changed`; no event type.
Phase 4e (2026-12-04, Preparation; note
`docs/audit/react-preparation-phase4e-2026-12-04.md`) added the eleven
preparation routes (two reads, nine writes), their models
(`api/models/preparation.py`), the job kinds `preparation`,
`genome_download` and `genome_import` (all cancellable), the query
parameter `mode=archive` and the field `files` of `/config/folders`
(`ConfigFoldersResponse.files`, empty outside archive mode), an optional
sentence on `JobCancelled` (a cancelled preparation states what it kept)
and `JobManager.cancel_requested`; no event type. Its final fix wave made
`config.changed` (and the verdict's recomputation) follow a change of the
taxid mappings or the database profile (`matching_inputs`, B-I1); the
event's data is unchanged.
Phase 4f (2026-12-10, Deployment; note
`docs/audit/react-deployment-phase4f-2026-12-09.md`) added the seven
deployment routes (four reads, three writes), their models
(`api/models/deployment.py`), the job kinds `bundle_export` and
`bundle_verify` (cancellable) and `bundle_import` (cancellable until its
first write), the query parameter `mode=bundle` of `/config/folders`, the
guard `require_local_deployment_read`, the start refusal code
`import_running`, and `JobManager.refuse_cancel` / `cancel_refusal` (the
cancel route's `not_cancellable` answer carries the job's own sentence);
no event type.
Phase 4g (2026-12-10, Acknowledge, on-demand validation and the star; note
`docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md`) added five
routes (two reads, three writes), the models in
`api/models/acknowledgements.py` and `api/models/on_demand.py`, the job kind
`on_demand_validation` (cancellable), the start refusal code
`validation_running` and one event type, `alerts.acknowledged` (data `{}`).
Fields on existing models: `AlertCardView.entry` and `acknowledgement`,
`VerdictResponse.acknowledgements`, `PathogenReportResponse.entry`,
`acknowledgement`, `alert_reads` and `alert_reads_text`,
`PathogenReportView.result`, `OrganismRowView.validation` and `can_validate`,
`WatchedRowView.entry_id` and `can_validate`,
`OrganismsViewModel.watch_ranks`, `StartControlView.recheck` and
`WatchlistChanged.changed`, the refusal code `confirm_alert` and the request
field `confirmed`.
The API changes only by addition within v1.

- **The verdict is reached only through `gather_verdict`**
  (`viewmodels/verdict.py`). The Dash banner callback and the hub (through
  `server_verdict`) both call it, and `select_verdict` remains the only
  decision function. A second implementation in an endpoint or script would
  let two screens disagree about a detection. Fence:
  `tests/test_verdict_entry_fence.py` fails when any module other than
  `viewmodels/verdict.py` calls or imports `select_verdict`, or when a
  module under `api/` imports `app/tabs/dashboard_helpers`.
- **A quiet hub tick is one `check_data_freshness` call and no report parse.**
  The hub (`StateHub`) runs in one daemon thread started and stopped by the
  server's lifespan; it ticks every 10 s when idle and, during a run, every
  1 s (`ACTIVE_TICK_S`) or 20 times the cost of its last tick, whichever is
  longer, up to 10 s (`StateHub.next_interval`). The spacing exists because
  a change of results makes every open tab refresh: measured on 2026-11-27
  with `python -m scripts.perf.hub_cadence` and the scaling benchmark, one
  refresh costs 15 ms of loader work at 2 samples, 152 ms at 24 and 650 ms
  at 96 (60 batches each), and a hub tick after a change 15, 115 and 361 ms.
  At a fixed 2 s a busy run at 96 samples asked each tab for about a third
  of a CPU core, where the 10 s interval before the hub asked for a
  fifteenth; with the spacing and the floor of 2 s of that day it was 2.0 s,
  2.3 s and 7.2 s. The factor of 20, not the floor, is what bounds the CPU
  share, so the floor was lowered to 1 s on 2026-11-28 (it sets the pace
  only where 20 times a tick's cost is under 1 s, i.e. on small runs, where
  the report-to-screen latency is 1 s window + floor + work). Measured that
  day on this machine (macOS arm64, 11 CPUs; three processes, median;
  a scratch script on `hub_cadence.measure` and `scaling_bench.measure`,
  incremental scenario with figures as the refresh): a change tick (every
  file re-dated, so every sample read again) of 11, 94
  and 346 ms gives 1.0 s, 1.9 s and 6.9 s; the hub's share of one core is
  1.1%, 5.0% and 5.0% during a continuously changing run (0.5%, 4.7% and
  5.0% at the 2 s floor), on a quiet tree 0.1%, 1.7% and 5.0% (a 66 ms
  quiet tick at 96 samples is already spaced to 1.3 s by the factor); one
  tab's refresh share is 3.9%, 8.7% and 8.5% (2.0%, 8.1% and 8.5% at 2 s).
  Those per-tab shares divide a refresh measured after one sample changed
  by the interval of the every-file-moved tick. When one barcode's report
  arrives the interval follows the cheaper one-sample tick: with the ticks
  of 67.2 and 263.4 ms (129 watched hits) the share is computed at about
  12% at 24 samples (at most 16.2%, refresh over the 1 s floor) and about
  11% at 96, not measured, and whether that is acceptable is open
  (`docs/audit/react-shell-dashboard-phase2-2026-11-27.md`).
  The machine was not idle: the 1-minute load average was 3.7 to 4.4
  during the share measurements and 4.9 to 12.7 during the latency loop
  (another project's minimap2 jobs). Browser latency with the 1 s floor,
  ten runs (min / median / max): settled report 0.88 / 0.92 / 0.95 s,
  fresh report 1.84 / 1.94 / 2.02 s, written 0.3 s before a tick 1.33 /
  1.33 / 1.38 s. Computed worst case (1 s window + interval + tick + about
  30 ms to the screen): about 2.05 s on a small tree. At 24 and 96 samples
  it depends on what moved: `hub_cadence.measure` re-dates every file after
  touching one sample, so its ticks give the every-file-moved case, about
  3.0 s at 24 samples (interval 1.87 s) and 8.3 s at 96 (6.9 s); one
  barcode's report arriving, from the ticks measured after one sample
  changed (67.2 and 263.4 ms, 129 watched hits, `2c1bc29`) in the same
  formula, is about 2.4 s at 24 (interval 1.34 s) and 6.6 s at 96 (5.27 s).
  Computed on generated trees, not measured in a run: below the target for
  the usual event and at it when every file moves at 24 samples, not met at
  96 in either case. Since 2026-12-16 (the walk's snapshot, under "Cache-scope
  invariants") the one-barcode tick is 25.5 ms at 24 samples and 88.6 ms at
  96 (252.5 ms before, same harness and day), so the same formula gives
  about 2.1 s at 24 and 2.9 s at 96 (interval 1.78 s), at the target by a
  thin margin; the slowest of the eight ticks (about 120 ms) gives about
  3.5 s. Measured in a browser the same day (headless Chromium, the real
  server with a backend reporting a run, the generated trees with 129
  watched entries, one barcode's batch and cumulative report every 3 to 7 s,
  40 arrivals, time from the cumulative write to the Sequences Analyzed tile;
  harness kept outside the repository): at 96 samples median 2.17 s, 16 of
  40 above 3 s, at most 6.84 s, because a tick that lands while the report is
  inside its stability window reads it as not there and costs 130 to 175 ms
  in the live server (the page's requests share the process), so the next
  tick came about 3 s later. Since then a tick whose walk finds a watched
  file inside the window (`walk_snapshot.settling`, set by
  `check_data_freshness`) is followed at the floor
  (`StateHub.next_interval(..., settling=True)`); the floor must not be
  shorter than the window (`tests/test_state_hub.py::TestASettlingReportIsReadAtTheFloor`).
  The tick brought forward was due anyway. Measured after it: 96 samples
  median 1.30 s, at most 1.96 s, none above 3 s (load 3.3 to 9.7); 24
  samples median 1.36 s, at most 2.00 s (before 1.80 s, at most 3.70 s). The
  hub's share of one core during those runs rose from 4.8% to 6.6% at 96
  samples (29 to 35 ticks a minute) and was 4.0% and 3.7% at 24. Measured
  in a live run on 2026-12-17 (real nanometanf in real time, the Bioshield
  database, 129 watched entries, 96 barcodes, confirmation testing off, a
  file every 6 to 12 s; evidence in `/Volumes/Notetaking/nm-live96b/`):
  the React page alone 1.03 / 1.59 / 2.48 s (min / median / max), none of
  40 above 3 s; with a Dash tab in a separate browser context 1.63 median,
  one of 30 at 3.6 s. With the Dash tab in the SAME browser profile the
  page trailed the API by 4 to 10 s for the five minutes after the Dash
  tab opened (median 2.42 s, 23 of 60 above 3 s): the two tabs share the
  browser's connections to one origin, while the server kept up with both.
  With confirmation testing on, the first attempt did not fit this 18 GB
  machine beside its other applications and was stopped. A live real-time
  run on
  2026-11-28 (controller's measurement, head 981b811, one Dash and one
  `/v2` tab, one file every 5 s, load average about 4.5; evidence in
  `~/nanometa-latency-run-2026-11-28/`) gave for the React page 37
  arrivals at 0.82 / 1.52 / 2.23 s, none above 3.0 s, against 1.35 /
  2.05 / 3.46 s and four of twenty above 3.0 s at the 2 s floor on
  2026-11-27. With the floor at 1 s a fresh report reaches each Dash tab
  as two refreshes (settling, settled); the per-tab shares above count one
  refresh per hub change, which is the bound. Do not replace it with a
  fixed short interval. Returning to the 2 s floor is not one revert: see
  the recipe in `docs/audit/react-shell-dashboard-phase2-2026-11-27.md`
  ("Reverting the floor"). It also ticks at once when woken: `StateHub.wake()` is called when a
  backend start or stop begins and ends (`BackendManager.on_transition`) and
  when the configuration service's version moves (`ConfigService.on_change`)
  or the readiness result changes (`ReadinessService.on_change`), all set by
  `api/server.py`; the backend does not import the hub. Never
  call `wake()` from a signal handler (`threading.Event.set` takes a lock).
  Per-tick parsing would multiply the cost the cache-scope
  invariants above exist to bound. Pinned in `tests/test_state_hub.py`.
- **A failing verdict computation is held as RESULTS UNREADABLE, not
  dropped.** The hub retries on the next tick: it does not record the
  verdict's input key when the computation raised, when `gather_verdict`
  returned RESULTS UNREADABLE (a loader failure is returned, not raised), or
  when the status or configuration could not be read that tick. While a
  report stays unreadable each tick therefore attempts one load; the hub
  logs a given error message once (`_log_unreadable`), again when the
  message changes, and the recovery once at INFO (`server_verdict` has
  `gather_verdict` log the loader traceback at DEBUG). The hub
  publishes
  `samples.changed` on every results-directory switch, even when the sample
  names are equal, because a client showing per-sample results must refetch.
- **Exactly two callbacks take `sse-tick` as an Input**: `update_backend_status`
  and `compute_results_fingerprint`. No `background=True` callback may; the
  spawn-per-tick leak recorded under the round-3 invariants applies to it as
  to `update-interval`. Fence: `tests/test_readiness_spawn_gate.py`.
- **One event stream per browser profile, shared by Dash and React tabs.**
  `sse_client.js` and `frontend/src/api/events.ts` take a Web Lock
  `nanometa-sse` in one tab and relay the bare event type on a
  `BroadcastChannel` of that name, so either holds the stream for the other
  (compared in `tests/test_frontend_contract.py`). Six open streams in one
  profile stall every other request (HTTP/1.1 per-origin limit). Without Web
  Locks or `BroadcastChannel` (no secure context at `http://<LAN address>`)
  neither opens one: Dash polls on its interval, React every 10 s. Dash bumps
  `sse-tick` at most once per 250 ms; React reopens a stream that ended for
  good every 10 s, Dash does not. Pinned in `tests/test_sse_dash_bridge.py`.
- **The event stream ends itself when the server is told to stop.** uvicorn
  waits for open responses before it shuts down, and an event stream never
  ends by itself: with a tab attached, Ctrl-C waited the whole
  `timeout_graceful_shutdown=5` and then cancelled the stream task, which
  printed a `CancelledError` traceback (5 s or more from the signal to the
  app's own shutdown; whole exits of 5.4 s to 12.3 s against 0.5 s with no
  tab). `serve()`
  (`api/server.py`) therefore builds `uvicorn.Server` itself and puts
  `app.state.should_exit` on the app, a function that reads the server's
  flag; `event_stream` asks it once a second between events and returns.
  Measured on 2026-11-27 during real-time runs with a tab attached: 0.32 s
  and about 1.5 s from the signal to the app's shutdown in two runs (the
  once-a-second poll is the bound), 2.05 s to the end of the process with
  the pipeline stopped in the faster one, no traceback. The grace period
  stays as the
  bound for any other slow response. The heartbeat still comes every 15 s
  (the stream counts its idle seconds). `serve()` exits with status 3 when
  the server never started, as `uvicorn.run` does. No signal handler was
  added: uvicorn shuts down and re-raises the signal to the handler the app
  installs in full mode, which stops the pipeline. FastAPI is the outer app;
  Dash (Flask) is mounted at "/" through `a2wsgi.WSGIMiddleware` with 32
  workers (`NANOMETA_WSGI_WORKERS` overrides). Pinned in
  `tests/test_api_events.py` and `tests/test_server_composition.py`.
- **The old server stays available.** Werkzeug without the API is used for
  `--debug`, `NANOMETA_SERVER=werkzeug`, no backend manager, or
  automatically (one warning) when fastapi, uvicorn, a2wsgi or pydantic
  cannot be imported. The choice is made in `api/server_choice.py`, which
  imports none of those packages, and no module the Dash app imports
  imports pydantic (fence: `tests/test_server_composition.py`, which blocks
  all four in a fresh interpreter). In that mode the page still requests `/api/v1/events`
  once; the old server answers with the Dash index page (HTTP 200,
  text/html), the browser aborts the stream, logs one console error and does
  not retry, and the app follows its polling interval.
- **The committed schema follows the code.** `docs/api/openapi-v1.json` is
  generated by `scripts/dump_openapi.py` (built on mock objects, no hub
  thread, no results directory) and never edited by hand.
  `tests/test_api_openapi_snapshot.py` fails when the two differ.
- **Run status is made JSON-safe, and a malformed typed field takes its
  default.** Datetimes become ISO-8601 strings, sets and tuples lists,
  non-finite floats null; the problem is logged once per process. The
  header is built from the fields that could be read (`_header_input`), so
  a malformed status is never a 500 (`header_status` raised on `errors:
  null` or a string `files_waiting`).
- **Hub events reach each client in the order they were made** (2026-11-27):
  `tick()` publishes inside the tick lock (two overlapping ticks delivered
  ids 6 then 5). `hello`, `heartbeat` and `resync` are stamped by the stream
  and may interleave, so ids are for de-duplication only. `Event` refuses a type
  outside `HUB_EVENT_TYPES`. Pinned in `TestEventsArriveInOrder`.
- **The alert panel comes from what the verdict found, never a second
  load** (`viewmodels/alerts.py`). The hub calls `gather_alert_panel` on the
  `VerdictResult` it just computed (`dangerous`, and `subthreshold` for the
  attribution's second look), so a tick loads the aggregate once and
  `/alerts` and `/verdict` of one epoch agree. Dash renders the same
  `AlertPanel` type from its own callback's matching, not the hub's result;
  the two are equal card for card and sample row for sample row on a
  synthetic tree with a negative control, a capped list, a second-look hit
  and three validation states
  (`tests/test_alert_panel_dual_rendering.py::test_the_dash_callback_and_the_hub_hold_the_same_panel`).
  A failed build is data
  (`panel.error`; under RESULTS UNREADABLE the verdict's subtitle), retried
  each tick, logged once. A failed card build keeps the identity sets of the
  verdict's hits (`failed_alert_panel`, in the view, the hub and Dash's
  `_dash_alert_panel`), so the Pathogen Report of an ACTION REQUIRED entry
  keeps its alarm tone, and an alert click while the panel holds an error is
  the error report naming it, not the not-shown sentence
  (`tests/test_alert_panel_failed_build.py`). A failed per-sample
  attribution is the other failure, and both places treat it alike: the
  cards are built without samples and `error` says why
  (`attribution_failure_text`; Dash's `_dash_alert_panel` let it raise
  until 2026-11-29, and the dialog was read against an empty panel, amber
  for an ACTION REQUIRED organism). Dash states `error` above cards as React
  does, and a report whose per-sample read failed says so in its `notes`
  (`SAMPLES_UNREAD_NOTE`; `tests/test_alert_panel_attribution_failure.py`). An empty panel without an error says nothing
  about why (also empty under NOT SCREENED, INSUFFICIENT READS, PIPELINE
  ERROR, RESULTS UNAVAILABLE), so React renders nothing for a current one,
  as Dash; one that is not current shows the ALERTS heading and its mark.
- **Words are decided once in Python and sent as data.** Which count a
  label names is a decision: Dash had replaced the readiness pill's "17/25
  checks" with "N blocking" because operators read it as seventeen failures.
  Dash and the API share one definition for the header status
  (`header_status`), readiness badge (`readiness_badge`), validation badge
  (`validation_badge_text`), read support (`read_support_label`,
  `READ_SUPPORT_TOOLTIP`), "Triggered by:" (`ATTRIBUTION_LABEL`), the
  failed-attribution sentence (`ATTRIBUTION_FAILED_NOTE`) and sample names
  (`display_sample_name`). The browser adds only two kinds of words: words
  for booleans (sample marks), and a page's fixed vocabulary reproduced
  verbatim from Dash in `frontend/src/<page>/words.ts`, held to the Dash
  source by its fence (below). Every count, state and sentence that depends
  on the data is decided in Python and sent. `VERDICT_TONE` (only ALL_CLEAR
  is `ok`) is API and React only: the Dash banner colours itself in `_verdict_banner_style`, so a
  change to one does not reach the other. Fence:
  `test_no_state_literal_in_component_code` refuses a verdict- or run-state
  literal in `frontend/src/` outside `test/`, `catalogue/`, `*.test.ts(x)`
  and `schema.d.ts`; colour and icon follow `tone`, `color` and `level`.
- **A high-risk card's read support follows its reads** (`a5c9787`): Dash
  said "high" for 12 reads, now "low". Pinned in
  `tests/test_alert_panel_dual_rendering.py`.
- **Readiness is one service per process; the hub never runs a check**
  (`viewmodels/readiness.py`): Dash and the API `submit`, Dash and the hub
  read `latest()`, `on_change` wakes the hub. "Check Everything" is adopted
  under the fingerprint its worker wrote (`readiness-probe-stamp`): under
  the tab's current one, a check of A finishing after an Apply of B stood in
  for B (Start gate included) for up to 60 s. `adopt` refuses an older
  state, one for other inputs while the held one is current, and one
  without the Store schema (else a 500). `tests/test_readiness_service.py`.
- **`/v2` never answers 500 and always carries the CSP** (`api/frontend.py`;
  `tests/test_frontend_serving.py`). Registered before the Dash mount at
  "/"; serves only regular files inside the build, every filesystem call in
  one `try` (an over-long name was a 500 without CSP). Immutable cache only
  under `assets/`: a cached `index.html` would point at deleted assets after
  an upgrade. No build: 404 naming `BUILD_COMMAND`. `/docs`, `/redoc` off
  (CDN scripts). Dash links to `/v2` only when the server `resolve_server`
  chose serves it (`new_interface_link_for`).
- **The React client holds no authoritative state**; events only invalidate
  (`INVALIDATES`). `live` while events arrive; without a stream (polling
  mode, or 35 s of silence, e.g. a Dash holder whose stream died) it probes
  `/api/v1/health` every 10 s: `polling` on an answer, `lost` without. The
  sample is the URL parameter `sample`, kept as literal text by the
  router's own `parseSearch`/`stringifySearch`: the default turned `12` or
  `true` into a number or boolean and dropped the sample. Other rules
  (reserved colours, the four states, the catalogue): `docs/developer-guide.md`.
- **A read ends, and an event does not discard one** (2026-12-24; do not
  regress). Found by a review of `/v2`, reproduced in jsdom. A GET had no
  time limit, and in polling mode a refetch in flight is not restarted, so
  one read on a connection that died silently kept ALL CLEAR on screen,
  unmarked, over an answer of ACTION REQUIRED. `get()` now abandons a read
  after `READ_TIMEOUT_MS` (30 s) and `retryRead` tries such a read once more,
  so the view recovers or reads "Not current" about a minute after the read
  was sent. An event cancelled the refetch in flight, so events closer
  together than a route's answer kept the old view until they paused;
  `createRefresher` (`api/refresh.ts`) lets the request finish and reads the
  query once more after it. `hello`, `resync`, the first event after a gap
  and a tab made visible still restart a request in flight, which may sit on
  a dead connection (`shell/VerdictStrip.test.tsx`, "while the page polls and
  the verdict stops being answered"; `api/connection.test.tsx`, "events faster
  than a route answers still update the page, and the last event is not
  lost").
- **What is not current says so and keeps its tone.** A verdict or panel
  that is not current is marked "Not current" with its tone kept behind the
  mark: a stale ACTION REQUIRED must stay alarming, a stale ALL CLEAR must
  not look current.
- **Each mark dates its own data; the notice dates the contact**
  (2026-11-28). A mark reads "Not current, received HH:MM:SS" from its
  query's `dataUpdatedAt`; the lost notice reads "Last contact at HH:MM:SS"
  (any event or response). One time for the whole screen dated an old
  verdict by the `verdict.changed` that announced its change.
- **Every catalogue example is marked as example data**, on screen and in
  print: an example must never be mistaken for a run's result.
- **Tests.** `tests/test_api_fixtures.py` fails while `tests/fixtures/api/`
  differs from what `scripts/dump_api_fixtures.py` writes (`--check`). The
  browser tests skip unless `NANOMETA_E2E=1`, which makes anything missing an
  error; `NANOMETA_REQUIRE_FRONTEND=1` does the same for the wheel and sdist
  checks. The new CI jobs have not run on GitHub yet: their first run is owed.
- **Page data is computed in the request thread, never in a hub tick**
  (plan 3a). `GET /organisms` calls `gather_organisms` from the loader
  caches when asked; the hub spaces its ticks at 20 times their cost, so a
  millisecond in a tick delays every screen by 20
  (`tests/test_api_organisms.py::test_the_hub_tick_is_not_touched`, recording
  mocks over a real tick). Measured 2026-11-28 at 3,100 species and 129
  watched: 13.7 ms per warm request, `gather_organisms` 11 ms of it.
- **A sample name from a URL is looked up in the hub's list before any
  loader** (`_find_sample`, `api/organisms.py`): an unknown name, `%2e%2e`,
  an encoded slash or "All Samples" is 404 and no loader sees it
  (`tests/test_api_organisms.py::test_unknown_sample_is_404_and_calls_no_loader`).
- **A response describes the snapshot's results folder.** The route passes
  `snap.results_dir` to the view (`gather_organisms(main_dir=...)`), so the
  epoch, the folder, the sample list and the rows of one response agree
  while the session switches folders
  (`tests/test_api_organisms.py::test_a_response_is_one_snapshot_when_the_session_moves`).
- **What the browser computes has one definition in Python, a stated
  grammar and a case file.** The organism filter (`normalise_organism_filters`,
  `select_organism_rows`) and the age label (`freshness_pill`) are reproduced
  by `frontend/src/organisms/filter.ts` and `frontend/src/components/age.ts` against
  `tests/fixtures/api/rules.organism_filter.json` and `rules.age_label.json`.
  A number is a text that, stripped of the six ASCII whitespace characters,
  is an optional sign, ASCII digits with an optional point and an optional
  exponent, and finite
  (`tests/test_viewmodels_organisms.py::test_numbers_are_read_by_the_stated_grammar`);
  `str.strip()` and `trim()` disagree on other characters, which is why
  the grammar is stated. Fence:
  `tests/test_frontend_contract.py::test_shared_rules_have_a_case_test`.
- **A decimal quantity travels as a number and as its text**
  (`abundance` 12.3456 and `abundance_text` "12.3%"); integers as numbers
  only, so the browser sorts and draws bars without formatting
  (`tests/test_viewmodels_organisms.py::test_reads_are_cumulative_and_total_is_root_plus_unclassified`).
- **A page's fixed words reproduce Dash and cite it.** Words the response
  does not carry live in `frontend/src/<page>/words.ts`, each under a
  `// dash: <file>` line; `tests/test_frontend_words_match_dash.py` fails
  when the text is not in that file, and refuses Dash text in `OWN_WORDS`.
  A sentence about the data is never there: it comes from Python. The
  fence blanks comments and docstrings before it searches, so a word that
  Dash only mentions in a comment does not count as Dash text.
- **The report decides the Organisms state; `has_output` only words an
  empty one** (final review of plan 3a, 2026-11-28). `gather_organisms`
  always loads: a frame with rows is `ok` whatever `has_output` says, and
  an empty frame is `no_output` only when `has_output` is false and no
  report of the sample is on disk (`sample_has_report_file`, which opens no
  file), else `not_measured`. `has_output` comes from `_dataless_samples`,
  which trusts the manifest's `failed_samples`; the manifest predicts output
  and after a Continue describes the previous run, and with the check first
  a barcode with a report and watched detections read "This sample has
  produced no output." with its watched cards hidden, in Dash and React,
  while the Dashboard could name it under ACTION REQUIRED
  (`tests/test_api_organisms.py::test_a_manifest_failed_sample_with_a_report_is_shown`).
  The selector's own "no output" mark and `/samples` `has_output` still
  follow the manifest (a deferred finding).
- **The all-samples page states the Dashboard's sequences analysed.**
  Dash passes the status cache's total; the API passes the held verdict's
  (`VerdictResult.total_reads`, `HubSnapshot.verdict_total_reads`; no load
  and no tick work added), so the figure and the depth caveat near the
  floor agree with the Dashboard
  (`tests/test_api_organisms.py::test_the_all_samples_total_follows_the_hubs_verdict`).
- **The Dashboard remainder, the Pathogen Report and the Reports page
  follow the data-page rules of plan 3a** (plan 3b, 2026-11-29). Each route
  reads one `hub.snapshot()` and hands its `results_dir` to the view; a
  sample name is found in the hub's list and a taxid or entry key in the
  view it belongs to before any loader, otherwise 404 with a sentence; an
  unexpected failure is the view's error state, logged once per message;
  nothing is added to a hub tick
  (`tests/test_api_dashboard.py::test_unknown_sample_is_404_and_calls_no_loader`,
  `::test_unknown_taxid_is_404_and_calls_no_loader`,
  `::test_unknown_row_is_404_and_makes_no_uncached_load`,
  `::test_one_snapshot_per_response`, `::test_routes_add_nothing_to_the_tick`).
  Dash renders the same views (`app/tabs/dashboard_render.py`,
  `app/tabs/reports_helpers.py`), and the dual-rendering tests compare the
  two (`tests/test_dashboard_dual_rendering.py`,
  `tests/test_reports_dual_rendering.py`); no Dash renderer of these parts
  loads a report itself
  (`tests/test_dashboard_dual_rendering.py::test_each_renderer_calls_its_view_model_and_no_loader`).
- **One general-alerts computation per (results folder, epoch, input
  signature), shared by Dash and the API** (`viewmodels/notices.py`,
  `gather_notices`). The alert engine keeps a history, so computed once per
  reader it advanced once per tab, tick and request. The signature holds
  what changes a notice without moving the epoch: completion, the error
  count and the backlog only above its threshold, the active watchlist with
  its thresholds, the negative controls and the sample list (Dash passes it
  in the API's order). At most 4 entries, one lock per key (concurrent first
  readers compute once; a hit never waits behind another key), wired into
  both reset paths and the cache inventory. A failed computation is one
  critical notice ("The alerts could not be computed: <reason>"), not kept;
  Dash used to say "No Active Alerts / System is operating normally" then.
  The pathogen group lists at most `ALERT_PANEL_CARD_CAP` (30) notices in
  threat order and states the rest in the panel's overflow sentence
  (`viewmodels/alerts.overflow_sentence`). The exported report keeps its own
  engine call (a measured QC share, not the estimate) and that call still
  appends to the engine's history, which no screen reads
  (`tests/test_viewmodels_notices.py::test_one_computation_per_epoch_whatever_the_readers`,
  `::test_concurrent_first_readers_compute_once`,
  `::test_memo_is_reset_by_both_paths`,
  `tests/test_dashboard_dual_rendering.py::test_dash_and_the_api_share_one_computation`).
  The quality figures it states are worded as estimates with their source
  (`tests/test_viewmodels_notices.py::test_quality_message_says_estimated`).
- **The sample table is built once per (results folder, epoch, sample
  records)** (`viewmodels/dashboard.py`, `gather_sample_table`, about
  136 ms at 96 samples, Task 2 report): at most 4 entries, one lock per
  key, a table with an error row not kept, both reset paths
  (`tests/test_viewmodels_dashboard.py::test_concurrent_requests_in_one_epoch_build_once`,
  `::test_the_table_memo_is_reset_by_both_paths`). The key holds each
  sample's whole record, so a newly declared negative control rebuilds it.
  `data_changed_at` (the freshness badge) is handed in by the caller: the
  hub takes it from its own walk and Dash passes its fingerprint Store's
  time; walking the watched folders per request cost 61.6 ms at 96
  samples of 60 batches (`::test_the_view_walks_no_watched_folder`).
- **The throughput buffer lives on the server and is advanced in the hub's
  run step from values the tick already holds** (the backend status and the
  verdict's sequences analysed; `viewmodels/throughput.py`). No file is
  read and nothing parsed, and a quiet tick costs what it did
  (`tests/test_throughput_view.py::test_the_step_does_no_file_access`,
  `tests/test_state_hub.py::test_quiet_tick_cost_unchanged_with_throughput`).
  The rate is averaged over a fixed time window, `RATE_WINDOW_S` = 40 s
  (five samples of Dash's 10 s poll are four intervals apart), never over a
  number of ticks, because the hub's spacing varies from 1 to 10 s; the
  span is floored at one poll interval so a start cannot inflate it
  (`tests/test_throughput_view.py::test_tick_spacings_of_1_2_and_10_seconds_give_the_same_rate`,
  `::test_the_rate_window_is_dashs_averaging_span`,
  `::test_the_first_sample_cannot_inflate_the_rate`). A change of the
  tile's state or rate texts publishes `run.status`, so a stall that
  appears by time alone reaches an open client once
  (`tests/test_state_hub.py::test_a_stall_that_appears_by_time_alone_is_announced_once`);
  `last_data_at` lets the client age the stall with Python's stall-age rule
  (`rules.duration_label.json`). The Dash tile keeps the same buffer per
  browser tab in its `throughput-buffer` Store, so its rate is the 40 s
  window too (DASH-20, a correction: it averaged over the last five ticks).
- **Report files come from the session's folder, sandboxed**
  (`core/utils/reports_loader.py`, `api/reports.py`). A file is named only
  by a key of `REPORT_SPECS` (the newest match of its glob by name; the GUI
  and nanometanf stamp `_<YYYY-MM-DD_HH-MM-SS>`). `open_report_file`
  resolves the folder's real path once, opens it `O_DIRECTORY|O_NOFOLLOW`
  and walks from that descriptor one component at a time without following
  a link, refuses anything but a regular file inside it, and streams up to
  the size at open; a trace beyond `TRACE_CAP_BYTES` (5 MiB) is cut at a
  line end with a stated last line. Every served file carries
  `Content-Security-Policy: sandbox allow-scripts; default-src 'self'
  'unsafe-inline' 'unsafe-eval' data: blob:`, `X-Content-Type-Options:
  nosniff` and `Cache-Control: no-store`: the report's own scripts run in a
  unique origin (no cookie reaches the API from it) and nothing external is
  fetched (`tests/test_api_reports.py::test_report_file_comes_from_the_sessions_folder`,
  `::test_report_key_cannot_escape_the_folder`,
  `::test_a_folder_swapped_for_a_link_after_resolution_is_refused`,
  `::test_report_response_headers`, `::test_large_trace_is_capped`,
  `::test_the_newest_timestamped_copy_is_the_one_served`;
  `tests/e2e/test_v2_reports.py::test_report_page_makes_no_external_request`).
  Every refusal is a 404 with a sentence and nosniff. The process global
  `set_reports_dir` is gone: the last Dash render no longer decides which
  folder another tab's link serves.
- **The Dash `/reports/<key>` route serves the folder its signed link
  names** (`app/utils/report_route.py`): the Reports tab renders each link
  with `?dir=<base64url of the folder>&sig=<HMAC-SHA256 under a key made
  once per process>`, verified as bytes with `hmac.compare_digest`; a
  missing, altered, non-ASCII or over-long (8,192 characters) token is 404
  with the sentence `STALE_LINK`, also after a restart. Trust: the signed
  folder is the one the tab's render resolved from the browser-held
  app-config, so a crafted callback POST can obtain a signed link for any
  folder; what it can read there is limited to the five `REPORT_SPECS`
  patterns, which is the trust the route had before
  (`tests/test_api_reports.py::test_dash_route_has_no_process_global`,
  `::test_dash_route_refuses_a_folder_no_tab_resolved`,
  `::test_a_malformed_link_is_a_404_never_a_500`).
- **`/v2` allows exactly one more source: `frame-src 'self'`**, for the
  embedded MultiQC report, an `iframe` whose `sandbox` is `allow-scripts`
  and nothing else; inside it the report runs in origin `null` and cannot
  read the page around it
  (`tests/test_frontend_serving.py::test_v2_csp_allows_same_origin_frames_only`,
  `tests/e2e/test_v2_reports.py::test_multiqc_embed_loads_sandboxed`).
- **The embedded MultiQC frame is identified by its file, never by the
  epoch** (re-review of plan 3b, 2026-11-29). Each produced entry of
  `pipeline_reports` carries `content_stamp` (mtime in ns, size, inode;
  `reports_loader.content_stamp`, one `stat` per report found); React keys
  the frame on `results_dir` + that stamp (`reportsFrameKey`), Dash puts it
  in the frame's `src` as `v`. The epoch does not follow `multiqc/`, which
  nanometanf writes last, so an epoch key missed the final rewrite, and it
  moves on every results change, so it reloaded several MB under
  `no-store` and lost the reader's place on each one (a Continue, an
  on-demand validation, every 30 s past `_MAX_FINGERPRINT_FILES`). Do not
  add `multiqc/` to `RESULTS_WATCHED_SUBDIRS` for this: it would change the
  fingerprint walk for every page (an open owner question). Pinned in
  `tests/test_multiqc_content_stamp.py`,
  `frontend/src/reports/ReportsPage.test.tsx` ("the embedded MultiQC
  frame") and, in Chromium,
  `tests/e2e/test_v2_reports.py::test_multiqc_frame_follows_its_file_not_the_results`.
- **The Pathogen Report has three openings, each with its route and its
  gate** (`viewmodels/pathogen_report_opening.py`): `alert`
  (`/alerts/{taxid}/report`, the card's `report_key`), `organism`
  (`/organisms/{taxid}/report`, a report row's database taxid shown in the
  sample's Organisms view) and `watched` (`/watched/{entry_key}/report`,
  the manager's key of the entry). React carries the opening in the URL
  parameter `report` (`alert:<n>`, `organism:<n>`, `watched:<n>`); Dash
  picks it by the control's id type. A bare taxid cannot tell a card's NCBI
  taxid from a row's database taxid: on a GTDB database a row at 1392 had
  opened *B. anthracis*'s report. From a row, a number reaches a watched
  entry only as its database taxid, or as its NCBI taxid on a database
  whose taxids are NCBI's. The watched entry decides the threat level, BSL,
  action, category and notes (the built-in record fills only what the entry
  lacks); reads, abundance and samples come from the row the card counts
  (`counted_taxid`). The dialog's colour is `PathogenReport.tone`, decided
  from the verdict's own ACTION REQUIRED hits (uncapped), never from the
  capped card list
  (`tests/test_api_dashboard.py::test_a_grafted_organism_opened_three_ways`,
  `::test_each_fork_entry_is_opened_by_its_key`,
  `tests/test_viewmodels_pathogen_report.py::test_report_and_alert_card_agree`,
  `::test_on_a_gtdb_database_a_row_at_a_watched_ncbi_taxid_is_its_own`,
  `tests/test_watched_card_details.py::test_each_fork_card_opens_its_own_entry`).
- **An alert card is opened by its `report_key` and by nothing else**
  (`viewmodels/alerts.py`, `_with_report_keys`, `card_by_report_key`). The
  key is decided in Python from the card's (`detected_taxid`, `taxid`): the
  first that no other shown card lists among its own, else null, and a card
  without a key draws no View Report in either interface (it still offers
  Acknowledge, which names the entry and not a number;
  `tests/test_acknowledge_dash.py::test_a_card_without_a_report_key_still_offers_acknowledge`). It is unique across the shown cards and does not depend on
  their order. A number no shown card carries opens a watched entry only
  when `taxids_are_ncbi()`; elsewhere it is 404 (an earlier fallback opened
  another select agent's report from an alarm card on a GTDB database)
  (`tests/test_dashboard_dual_rendering.py::test_each_card_has_one_report_key_unique_across_the_panel`,
  `::test_a_cards_key_does_not_depend_on_the_order_of_the_cards`,
  `::test_a_card_whose_numbers_another_card_lists_has_no_view_report`,
  `::test_a_stale_number_opens_no_entry_on_a_gtdb_database`,
  `::test_on_an_ncbi_database_a_number_still_opens_its_watched_entry`).
  Each fork's card has controls of its own entry
  (`::test_each_fork_card_has_controls_of_its_own_entry`).
- **A raw taxid is trusted only where the database profile says taxids are
  NCBI's** (plan 3b Task 5; `DatabaseProfile.taxids_are_ncbi`, read through
  one function). This now holds for the Organisms watched list, the watched
  banner, the built-in record of the report, the report's NCBI link for an
  unwatched organism, the row star, and `samples_for_detection`'s NCBI
  fallback on a map keyed by report taxid. With no profile loaded the GTDB
  name variants are generated (`loaded_database_generates_gtdb_variants`):
  an unindexed GTDB database had read ALL CLEAR for a grafted select agent
  (`tests/test_gtdb_variants_without_profile.py::test_with_no_profile_the_grafted_select_agent_is_detected`,
  `tests/test_attribution_profile_fallback.py::test_a_colliding_row_is_not_named_on_a_non_ncbi_database`).
  The watched cards and the watched banner read the profile they are handed
  (`profile=` of `get_all_watchlist_with_detection` and
  `filter_detected_species`; None reads this process's), and their name
  step tries the entry's name and its `names_alt` in the verdict matcher's
  normalised form, as the verdict's exact and alternative-name tiers do; a
  row whose form is an active entry's own name stays with that entry (the
  first listed where several share it). Without the alternative names a row
  "Candidozyma auris" read NOT DETECTED on the shipped "Candida auris" card
  under the verdict's alarm
  (`tests/test_watched_cards_profile_and_alt_names.py`, which patches no
  profile reader).
- **The built-in pathogen list is cross-checked against the shipped
  watchlists** (`tests/test_pathogen_database_taxids.py`): an entry whose
  name, alternative name or common name appears in a watchlist must carry
  that watchlist's NCBI taxid. Ten entries of
  `core/config/data/pathogens.yaml` were wrong (for example rabies virus
  named Variola, Serratia marcescens named *B. mallei*; the ten are in
  `tests/test_pathogen_database_taxids.py::test_the_corrected_entries`). The three entries no watchlist names
  (HIV-1, SARS-related and MERS-related coronavirus, whose taxids were
  checked by hand against a database's taxonomy) are listed in
  `::test_the_entries_no_watchlist_names_are_known`, so a new unpaired
  entry fails the test.
- **Quality Control is decided in `viewmodels/qc*.py`, for both interfaces**
  (plan 3c, 2026-11-29). `qc_cards.py` holds the bands and words of the two
  cards, `qc.py` the stage strip, guidance, technical lines, view states and
  CSV (`gather_qc`, `qc_csv`), `qc_table.py` the Sample Breakdown and
  `qc_charts.py` the charts' series; the inputs of one selection are read in
  one place, `qc_inputs.load_qc_inputs` (with `inbox_files_from_status`,
  the inbox count only for a run in this process). Dash renders the views
  through `app/tabs/qc_render.py`; no QC callback calls a loader
  (`tests/test_qc_dual_rendering.py::test_callbacks_call_the_view_models_and_no_loader`,
  `::test_dash_states_what_the_api_states`). The oracles compare the views
  with Dash's output recorded before Task 10 changed the callbacks
  (`tests/fixtures/qc_oracle/`;
  `tests/test_viewmodels_qc.py::test_the_view_states_what_dash_shows`).
  `app/layouts/qc_layout.py` imports `CHART_TITLES` inside the function
  that builds the accordion: `qc_charts` imports the app package, and a
  module-level import made `qc_charts` fail when it was imported first
  (`tests/test_viewmodels_qc.py::test_each_qc_view_module_can_be_imported_first`).
- **Two QC memos and the snapshot-count memo.** `qc_table._table_memo` and
  `qc_charts._charts_memo` hold one build per (results folder realpath,
  freshness epoch), epoch 0 bypassing, at most 4 folders, one lock per key
  (a hit never waits behind another key's build), a build with an error not
  kept (`tests/test_viewmodels_qc_table.py::test_one_build_per_epoch`,
  `::test_concurrent_first_readers_build_once`,
  `::test_a_hit_does_not_wait_behind_another_keys_build`,
  `::test_memo_is_reset_by_both_paths`, and the same four in
  `tests/test_viewmodels_qc_charts.py`). The per-sample view has no memo,
  because chopper's counts, NanoPlot's output and the batch snapshots sit
  outside the epoch's watched folders; `qc_inputs._snapshot_counts` keeps
  each `realtime_batch_stats` snapshot's file count on (name, mtime_ns,
  size, inode) so a request parses no unchanged snapshot (42.5 to 10.8 ms
  at 1,920 snapshots, Task 6, load 3.2;
  `tests/test_qc_processed_files_memo.py::test_a_second_request_parses_no_unchanged_snapshot`,
  `::test_both_reset_paths_empty_the_memo`). All three are wired into both
  reset paths and the cache inventory (`tests/test_cache_inventory.py`). A
  warm per-sample request at 96 samples parses no report and no snapshot
  and makes at most 125 `os.stat` calls
  (`tests/test_api_qc.py::test_warm_sample_view_does_bounded_work_at_96`);
  its 5 ms wall-clock budget is checked serially by
  `python -m scripts.perf.qc_request_time --check` (2.41 ms median of 20 on
  2026-11-30, load 5.0), not in the suite, where neither wall nor CPU time
  of a 2.5 ms request was stable under xdist (Task 6 ruling).
- **The QC worker takes its inputs from Stores only.** `update_qc_stats`
  (background) reads `qc-stats-due` (chopper's `(reads_in, reads_kept)`
  pair, read by the main-process gate `gate_qc_stats`), `backend-status`
  (`files_waiting`), `app-config`, `results-fingerprint`, `selected-sample`
  and `qc-stats-rendered-fp`; it reads no watchlist, database profile or
  other singleton, and its lines equal the API's for the same inputs
  (`tests/test_qc_dual_rendering.py::test_the_worker_takes_its_inputs_from_stores_only`,
  `::test_the_worker_lines_equal_the_api_view`,
  `tests/test_qc_tab_callbacks.py::test_gate_hands_chopper_counts_to_the_worker`).
  An idle interval tick builds no QC view and the gate hands nothing on
  (`tests/test_debounce_keeps_tab_news.py::TestAnIntervalTickWithNothingNewIsStillSkipped::test_the_qc_tab_skips_a_redundant_interval_tick`).
  The strip, the guidance and the worker are not tab-gated; the charts,
  the table and the two cards are (`tests/test_tab_gating.py`). The heading
  and the charts' caption pass the tab to `_skip` as well
  (`app/tabs/qc_tab.py`), but no test pins their gating.
- **The QC routes follow the data-page rules of plans 3a and 3b**: one
  `hub.snapshot()` per response, the sample found in the hub's list before
  any loader, nothing added to a tick, a failure or a view the response
  model refuses the view's `error` state, logged once per message
  (`tests/test_api_qc.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_calls_no_loader`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`,
  `::test_the_same_failure_is_logged_once`). A CSV of a view that is not
  `ok` states its state and message
  (`::test_a_csv_of_a_view_that_is_not_ok_states_its_state`). React
  refetches the selection's view on `run.status` (chopper's counts, the
  snapshots and the inbox count are outside the watched folders), the
  table and the charts only on `results.changed` and `config.changed`
  (`frontend/src/qc/QcPage.test.tsx`, "run.status refetches the QC view",
  "the table and the charts do not follow the selected sample or the run
  status"). The browser sorts the table by `position` and `status_rank`
  (null for No Data, placed last), never by a status code
  (`tests/test_viewmodels_qc_table.py::test_status_rank_orders_issue_first`).
- **The QC charts are plain SVG.**
  `frontend/src/charts/` (`LineChart`, `BarChart`, `Sparkline`) draws the
  numbers the API sends, a value not measured as a gap or a missing bar,
  each with a hidden table of its numbers and no red or green
  (`frontend/src/charts/charts.test.tsx`). No zoom, pan or image download
  (plan 3c ruling 1). plotly.js is a frontend dependency since plan 3d,
  for figures built in Python only (below). The charts section and the
  technical statistics are drawn, and `/qc/charts` requested, only when
  opened (`tests/e2e/test_v2_qc.py::test_charts_section_requests_once_when_opened`).
  The QC route's budget is 20 kB gzip JavaScript, enforced by `npm run
  size` since plan 3d (9.5 kB on 2026-11-30, sharing one icon chunk with
  the Taxonomy route).
- **Fifteen QC corrections, in both interfaces** (`docs/parity/qc.md`; the
  dual-rendering check is
  `tests/test_qc_dual_rendering.py::test_the_corrections_reach_dash`). C1:
  base pairs are not measured with only Kraken2 reports (Dash drew reads
  times 1500), and the charts say why
  (`tests/test_viewmodels_qc_charts.py::test_kraken_only_base_pairs_are_not_measured`).
  C2: the raw count is fastp's or chopper's, never the batch statistics'
  estimate (`tests/test_viewmodels_qc.py::test_no_pre_filter_count_is_not_recorded_never_estimated`).
  C3: a value not measured is "--", never 0 or 0%
  (`tests/test_viewmodels_qc_table.py::test_a_rate_without_kraken2_reads_is_not_measured`,
  `tests/test_viewmodels_qc.py::test_qc_without_classification_is_not_a_zero_rate`).
  C4: files awaiting processing are the backend's inbox count less the
  files processed (a by_barcode run read 0;
  `::test_files_awaiting_counts_sample_folders`). C5: the charts' Kraken2
  fallback loads each sample through `load_kraken_data`
  (`tests/test_viewmodels_qc_charts.py::test_kraken_fallback_goes_through_the_loader`).
  C6: a caption names the source and says the charts cover all samples,
  one point per sample (`::test_caption_names_the_source_and_says_all_samples`).
  C7: the N50 word follows its colour's band, and the Base Quality accent
  each rate's own band
  (`tests/test_viewmodels_qc_cards.py::test_amplicon_bands_and_words_agree`,
  `::test_the_accent_follows_the_cards_own_bands`). C8: "Last updated" is
  when the results changed, not the render
  (`tests/test_viewmodels_qc.py::test_the_strip_dates_the_data_not_the_render`).
  C9: the help dialog states what the charts measure
  (`tests/test_qc_help_text.py::test_help_states_what_the_charts_measure`).
  C10: the CSV is built from the view
  (`tests/test_qc_dual_rendering.py::test_csv_download_is_the_views_csv`).
  C11: the "After filtering" heading names the cards' source
  (`tests/test_viewmodels_qc.py::test_the_after_filtering_heading_names_the_cards_source`).
  C12: the share removed and the pass rate are against the filter's own
  kept count (`::test_the_share_removed_uses_the_filters_own_kept_count`).
  C13: a card states one source
  (`tests/test_viewmodels_qc_cards.py::test_a_card_states_one_source`).
  C14: the strip's subtitle names the filter that counted
  (`tests/test_viewmodels_qc.py::test_the_filter_subtitle_names_the_filter_that_counted`).
  C15: the latest batch equals the cumulative only without per-batch
  reports (`tests/test_viewmodels_qc_table.py::test_a_present_but_unreadable_latest_batch_is_not_measured`).
  Carried over unchanged for the project owner (note, "Open questions"):
  the table's status thresholds (70/50) against the rate cells' and the
  strip's (80/50, the strip's relaxed in amplicon mode;
  `tests/test_viewmodels_qc_table.py::test_the_strip_relaxes_in_amplicon_mode_and_the_table_does_not`),
  the word "Complete", and the guidance thresholds
  (`tests/test_qc_guidance_issues.py`).
- **The Taxonomy page is decided in `viewmodels/taxonomy.py`, for both
  interfaces** (plan 3d, 2026-11-30). `normalise_taxonomy_settings` maps
  every unknown, malformed or out-of-range setting (view, preset, levels,
  domains, min_reads, max_taxa, color, height; a text over 9 digits, a
  repeated parameter) to its default and the view states the settings it
  applied, so a hand-edited URL is never 422 or 500
  (`tests/test_viewmodels_taxonomy.py::test_every_malformed_setting_normalises_to_its_default`,
  `tests/test_api_taxonomy.py::test_a_malformed_query_is_never_an_error`).
  `min_reads_default` is the minimum and its hint, raised to
  `max(configured, 5 x samples)` for All Samples from 12 samples; an
  infinite or NaN configured floor reads as unset
  (`tests/test_viewmodels_taxonomy.py::test_min_reads_default_survives_an_unrepresentable_configured_floor`).
  `watched_taxa` (moved from `classification_tab._watched_taxa`) and
  `gather_taxonomy` (never raises; states `ok`, `no_results`, `no_output`,
  `not_measured`, `error`, decided as for the Organisms view) build the
  view. Dash's `update_classification_plot` calls `gather_taxonomy` and
  `taxonomy_render.render_taxonomy`, and loads no report itself
  (`tests/test_taxonomy_dual_rendering.py::test_the_callback_calls_the_view_model_and_no_loader`,
  `::test_dash_draws_the_views_figure`). Dash draws the levels its box
  shows: a preset whose levels were edited is sent as `custom` with the
  box's levels (ruling T7-a, `::test_dash_draws_the_levels_its_box_shows`).
- **The figure travels without its title and annotations; caption, legend
  and notes are data.** `build_sankey` and `build_sunburst`
  (`app/tabs/classification_helpers.py`) return a `ChartBuild`: the figure,
  the caption, the legend title and items (`LegendItem`, `watched` for the
  watched entry) and the node count. The API sends `plotly.io.to_json`
  parsed back, with no Sankey `textfont.color`, so React's layout font (the
  theme's text token) colours the labels in both schemes (ruling T2-a).
  `taxonomy_render.decorate_figure` puts the title, caption, legend
  annotation and label colour `#1F2937` back for Dash, whose output equals
  the figures recorded before any builder change
  (`tests/fixtures/taxonomy_oracle/`, 72 cases;
  `tests/test_viewmodels_taxonomy_view.py::test_the_api_figure_has_no_title_or_annotations`,
  `::test_decorated_figure_equals_the_oracle`,
  `tests/test_taxonomy_dual_rendering.py::test_dash_draws_the_oracle`).
  `create_sankey_data` and `create_sunburst_data` remain as Dash's decorated
  figure (ruling T4-a). React changes no trace: it draws the figure with
  transparent paper and plot backgrounds and the theme's font colour
  (`frontend/src/charts/PlotlyFigure.test.tsx`, "overrides only the
  backgrounds and the font colour") and places the Sankey labels by Dash's
  rule after each draw and again 550 ms later, after plotly's node
  transition (`frontend/src/charts/sankeyLabels.ts`;
  `tests/e2e/test_v2_taxonomy.py::test_sankey_labels_are_placed_as_in_dash`,
  `::test_sankey_labels_are_placed_again_after_a_setting_changes`).
- **One Taxonomy view memo** (`taxonomy._view_memo`): keyed on the results
  folder's realpath, the loader freshness epoch, the sample, the applied
  settings, the active watchlist signature, `kraken_db`, the database
  profile flags, the taxid mappings (`mapping_collection_signature`, the
  verdict memo's definition), `has_output` and the hint. Epoch 0 bypasses
  it; at most 32 views, least recently used evicted first, and a new
  epoch's view drops the earlier epochs' views of the same folder (an
  uncapped view holds about 2.2 MB); one lock per key, so a hit never waits
  behind another key's build. Not kept: an error view, a `not_measured`
  view (a report made readable by a change of permissions moves no epoch),
  and a view built while `watched_taxa` raised (C4; kept, it hid a grafted
  watched organism after its cause cleared, final review of plan 3d, S1).
  A view built while the watchlist could not be loaded IS kept: the load
  failure is in the key and the load is retried on every request, so a
  recovered load asks for a new key (unkept, each request rebuilt, up to
  about 1 s uncapped at 96 x 3,100; residual 3 of the whole-branch review).
  Wired into both reset paths and the cache inventory
  (`tests/test_viewmodels_taxonomy_view.py::test_one_build_per_key`,
  `::test_at_most_32_entries`, `::test_concurrent_first_readers_build_once`,
  `::test_a_hit_does_not_wait_behind_another_keys_build`,
  `::test_a_mapping_change_in_one_epoch_rebuilds`,
  `::test_a_view_built_after_a_watched_lookup_failure_is_not_kept`,
  `::test_a_view_built_while_the_watchlist_cannot_load_is_kept`,
  `::test_a_not_measured_view_is_not_kept`,
  `::test_a_new_epoch_drops_the_older_views_of_the_same_folder`,
  `::test_memo_is_reset_by_both_paths`, `tests/test_cache_inventory.py`).
  A memo hit reads no report and builds no figure
  (`tests/test_api_taxonomy.py::test_a_memo_hit_does_bounded_work`); its
  5 ms budget is the serial `python -m scripts.perf.taxonomy_request_time
  --check`.
- **The Taxonomy routes follow the data-page rules of plans 3a to 3c**: one
  `hub.snapshot()` per response, `has_output` from the hub's sample view
  (All Samples: true), the sample found in the hub's list before any
  loader, nothing added to a tick, and a failure, a configuration that
  cannot be read or normalised, or a view the response model refuses is the
  view's `error` state, logged once per message
  (`tests/test_api_taxonomy.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_calls_no_loader`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`,
  `::test_a_configuration_failure_is_the_error_state`,
  `::test_the_same_failure_is_logged_once`). Payload budgets at 96 samples
  and 3,100 species: 128 kB at the defaults with all 129 watched species
  present (102.7 kB; the watched exemption keeps each watched lineage, 57
  nodes and 12.4 kB without a watchlist; ruling T5-a), 256 kB at
  `max_taxa=50` (`::test_the_default_payload_is_within_128_kb_at_96`,
  `::test_payload_budgets_at_96`). React refetches on `results.changed`,
  `config.changed` and `samples.changed`, not on `run.status`
  (`frontend/src/taxonomy/TaxonomyPage.test.tsx`, "config.changed and
  results.changed refetch the chart; run.status does not"), and shows the
  settings the response applied, not the URL's (C6; "shows the applied
  settings, not the URL's").
- **plotly.js is pinned to the version Python's plotly bundles** (3.5.0
  with plotly 6.7.0; `tests/test_plotly_versions_agree.py` compares the
  lock file with the header of `plotly/package_data/plotly.min.js`), as a
  partial bundle (`frontend/src/charts/plotly.ts`: core, Sankey, Sunburst)
  that `PlotlyFigure` loads by dynamic import, so it is one lazy chunk
  never in the first load. Use `PlotlyFigure` for a layout Python computes
  (the Sankey's node positions); use the SVG charts for lines and bars
  drawn from numbers. `maplibre-gl` is overridden to 6.20.0 for
  `npm audit` (no maplibre JavaScript is in any chunk; `frontend/README.md`,
  "Dependency overrides"). The `/v2` content security policy did not
  change: plotly.js needs no `'unsafe-eval'`
  (`tests/e2e/test_v2_taxonomy.py::test_plotly_figure_draws_under_the_csp`).
- **Every lazy route has a gzip budget, enforced** by `npm run size`
  (`frontend/scripts/check-bundle-size.mjs`): a route is its chunk and
  every chunk it can load outside the first load, read from the chunk list
  the build writes to `node_modules/.tmp/chunks.json`. Quality Control
  20 kB, Taxonomy 425 kB (the plotly chunk measured 399.4 kB plus 25 kB for
  page code, rounded up to the next 25 kB; 408.3 kB on 2026-11-30). The
  script also fails when plotly.js is reachable from the first load or is
  not exactly one chunk.
- **Six Taxonomy corrections** (`docs/parity/taxonomy.md`; Dash takes C1
  to C5, `tests/test_taxonomy_dual_rendering.py::test_the_corrections_reach_dash`).
  C1: each cause of an empty chart is its own state with its own words,
  where Dash said "No Classification Data Yet" for all
  (`tests/test_viewmodels_taxonomy_view.py::test_each_empty_cause_is_its_own_state`,
  `::test_not_measured_is_worded_by_its_cause`). C2: an unreadable report
  is stated in the notes with the verdict's clause
  (`::test_an_unreadable_report_is_stated`). C3: a builder or loader
  failure is the error state, logged once, never the chart's only label
  (`::test_a_builder_failure_is_the_error_state_logged_once`). C4: a failed
  watched match is stated in the notes
  (`::test_a_watched_lookup_failure_is_stated`). C5: a row's watched label
  is looked up by its raw report taxid only when the profile says taxids
  are NCBI's; on another database a *B. subtilis* row at report taxid 263
  had been labelled "Francisella tularensis (critical)"
  (`::test_a_row_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`,
  `tests/test_taxonomy_dual_rendering.py::test_c5_a_raw_taxid_labels_no_row_on_a_non_ncbi_database`).
  C6 (React only): the controls show the applied settings
  (`frontend/src/taxonomy/TaxonomyPage.test.tsx`, "shows the applied
  settings, not the URL's", "a second checkbox click while the first is
  requested keeps both"). An empty Dash minimum box now takes
  `min_reads_default`, not a flat 10 (ruling T7-b).
- **Validation is decided in `viewmodels/validation.py`,
  `validation_texts.py` and `validation_reads.py`, for both interfaces**
  (plan 3e, 2026-11-30). `gather_validation` (never raises; states `ok`,
  `diagnostic`, `error`, and for the sequence-matching part `results`,
  `not_run`, `none`, `sample_without_results`) decides every count, status
  word and explanation, the summary, the diagnoses (through
  `compute_validation_status` and `empty_state_view`, unchanged), the scope
  and criteria lines, the batch choice (at most 100, newest first) and the
  chart's bars and sentences; `gather_reads` the per-read detail (30 bins
  per histogram, computed in Python over every read; one page of 50 reads
  in Dash's order; the top 20 subjects with a remainder sentence; the
  confidence call). Dash's sequence-matching callbacks render the stored
  view through `app/tabs/validation_render.py` and call no parser
  (`tests/test_validation_dual_rendering.py::test_dash_states_what_the_api_states`,
  `::test_the_blast_callbacks_call_the_view_and_no_parser`,
  `tests/test_api_validation.py::test_both_routes_are_the_views_of_gather_validation`,
  `tests/test_viewmodels_validation.py::test_the_view_states_what_dash_shows`,
  against Dash's output recorded before any Dash helper changed,
  `tests/fixtures/validation_oracle/`). Query text is normalised, never
  refused: an unknown view is the cumulative one, an unlisted batch the
  newest, a negative or non-numeric offset 0
  (`::test_a_malformed_query_is_never_an_error`,
  `::test_a_malformed_offset_is_never_an_error`).
- **Results come only through the shared parser**
  (`get_validation_parser(main_dir).get_validation_results`, with
  `batch_id` in the single-batch view), so the aggregate-plus-disk merge,
  the rule for a pair newer than the aggregate, per-target breadth and
  stability windows hold as
  under "Validation System"; the per-read view opens exactly the TSV
  `blast_tsv_path` names
  (`tests/test_viewmodels_validation.py::test_rows_come_from_the_shared_parser`,
  `::test_a_minimap2_only_aggregate_does_not_hide_blast`,
  `::test_an_old_on_demand_record_replaces_nothing`). The parser's status
  rule reaches both interfaces unchanged
  (`::test_the_view_states_the_parsers_status_rule`,
  `::test_a_batch_result_reads_its_batch_denominator_and_name`). A
  nameless result is named by its database taxid, and by its NCBI taxid only
  where the profile says taxids are NCBI's (V7), else "taxid N".
- **Two Validation memos.** `validation._view_memo`: keyed on the results
  folder's realpath, the freshness epoch, the sample, the applied batch
  choice, the configuration keys the view reads (`blast_validation`,
  `validation_method`, `minimap2_min_mapq`, `processing_mode`,
  `visualization_only`), the backend's `running`, the watchlist signature,
  `mapping_collection_signature` and the database profile flags; epoch 0
  bypasses it; at most 16, least recently used first; a new epoch's view
  drops the earlier epochs' views of the same folder; one lock per key;
  only an `ok` view is kept (a diagnosis reads the genome manager and the
  watchlist, which move no epoch). Beside it `_payload_memo` keeps a
  memoised view's response bytes, served only for the view object they were
  built from (a view rebuilt under the same key inside a stability window
  is never masked) and dropped with it; at most 16, about 31 MB at
  129 x 24. `validation_reads._parse_memo`: the capped parse (the
  5,000-row table, the top subjects, the subject agreement, the mean
  identity and the binned histograms, about 2.56 MB) per (TSV realpath,
  mtime_ns, size, inode), at most 8; a parse failure is remembered per file
  version and not retried until the file changes (ruling T3-a), a refused
  open is not kept; the export parses the whole file per call. The batch-id
  memo moved into the view with the batch enumeration (V9). All are wired
  into both reset paths and the cache inventory
  (`tests/test_viewmodels_validation.py::test_one_build_per_key`,
  `::test_a_view_is_memoised_only_when_ok`, `::test_at_most_16_entries`,
  `::test_concurrent_first_readers_build_once`,
  `::test_a_hit_does_not_wait_behind_another_keys_build`,
  `::test_older_epochs_are_dropped`, `::test_memo_is_reset_by_both_paths`,
  `::test_the_batch_memo_is_reset_by_both_paths`,
  `tests/test_viewmodels_validation_reads.py::test_an_unchanged_tsv_is_parsed_once`,
  `::test_a_rewritten_tsv_is_parsed_again`,
  `::test_the_memo_holds_at_most_8_files`,
  `::test_a_failed_parse_is_remembered_per_file_version`,
  `::test_memo_is_reset_by_both_paths`,
  `tests/test_api_validation.py::test_the_kept_bytes_go_with_their_view`,
  `::test_kept_bytes_are_served_only_for_the_view_they_were_built_from`,
  `tests/test_cache_inventory.py`). A memo hit parses nothing, opens no file
  and builds no response model
  (`tests/test_api_validation.py::test_a_memo_hit_does_bounded_work`,
  `::test_a_memo_hit_builds_no_response_model`); its 10 ms budget is the
  serial `python -m scripts.perf.validation_request_time --check` (1.59 to
  1.76 ms at 129 x 24).
- **`validation-data-store` holds the view's JSON, one copy of each
  row.** `validation_render.view_store` stores each row's slim
  result dict under `results` and the view's other fields under `view`;
  since plan 3f the Genome Coverage callbacks rebuild the view from it too;
  `view_from_store` rebuilds the rows (about 41 ms at 6,192 rows). Storing
  the rows beside the dicts made the store 4.87 MB at 129 x 24; it is
  2.84 MB, within the slim rows plus 16 kB
  (`tests/test_payload_budgets.py::TestValidationStoreHoldsOneCopy::test_the_view_adds_a_bounded_amount`,
  `tests/test_validation_dual_rendering.py::test_the_store_holds_one_copy_of_each_row`). The store's
  gate is unchanged (`::test_the_store_gate_still_skips_a_redundant_tick`,
  `tests/test_validation_store_selfheal.py` unedited); a load failure is
  stated (`::test_a_load_failure_says_so`).
- **The Validation routes follow the data-page rules of plans 3a to 3d**:
  one `hub.snapshot()` per response, the sample found in the hub's list and
  a per-read route's taxid among that sample's BLAST results in the view the
  query selects before any parser or file, nothing added to a tick, and a
  failure or a view the response model refuses is the view's `error`
  state, logged once per message
  (`tests/test_api_validation.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_calls_no_parser`,
  `::test_a_taxid_not_in_the_samples_results_is_404_and_opens_no_file`,
  `::test_the_reads_route_accepts_the_database_taxid`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`,
  `::test_the_same_failure_is_logged_once`). `/validation` sends only the
  BLAST-class rows the page draws (ruling T4-a); its ceiling at 129 x 24 is
  2,280,000 bytes (2,176,133 measured; the plan's 1 MB was not met, ruling
  T4-c; 174,389 bytes at 129 x 2), a reads page at most 32 kB
  (`::test_the_validation_payload_ceiling_at_129_x_24`,
  `::test_payload_budgets`). The per-read detail describes the run so far,
  also from the single-batch view, and says so (ruling T4-e;
  `::test_in_the_batch_view_the_detail_is_the_run_so_far`). React refetches
  the page on `run.status`, `results.changed`, `config.changed` and
  `samples.changed`, and an open per-read detail with it (V8;
  `frontend/src/validation/ValidationPage.test.tsx`, "results.changed
  refetches the summary and the open per-read detail", "run.status
  refetches a diagnosis").
- **The page's DOM is bounded by the visible set**: cards capped at 30
  until Show all, the chart, the table and the per-read detail render and
  request only when opened, the table pages at 25, the per-read table shows
  one server page, the per-read choice is a sample select and then that
  sample's results (ruling T9-a; a list of every result held 3,120 options
  at 129 x 24), and the chart draws at most the 100 lowest mean identities
  with a sentence on the rest (ruling T9-b, `validation_texts.chart_selection`).
  At 129 x 24: 1,198 elements closed (budget 3,000), 2,821 with the table
  and the per-read detail open (budget 3,500), 3,555 with the chart as well
  (recorded, ruling T9-d) (`tests/e2e/test_v2_validation.py::test_validation_dom_budget`,
  `frontend/src/validation/ValidationPage.test.tsx`, "each section renders
  and requests only when opened"; `tests/test_viewmodels_validation.py::test_the_chart_shows_the_100_lowest_identities_and_says_so`).
  The Validation route chunk's budget is 20 kB gzip (10.7 kB).
- **Twelve Validation corrections** (`docs/parity/validation.md`; Dash
  takes all but V8 and V12,
  `tests/test_validation_dual_rendering.py::test_the_corrections_reach_dash`).
  V1: the summary states checks (sample and organism pairs) and species,
  where "Species checked" counted results
  (`tests/test_viewmodels_validation.py::test_the_summary_counts_checks_and_species`).
  V2: the card filter offers the status words and Failed, not percentage
  bands (`::test_the_status_filters_are_words_and_offer_failed`). V3: the
  confidence call weighs the measured genome breadth (borrowed from the
  coverage result of the same pair when the BLAST result has none, ruling
  T3-d), never per-read query coverage, and states what it weighs
  (`tests/test_viewmodels_validation_reads.py::test_the_confidence_never_uses_query_coverage`,
  `::test_the_coverage_row_of_the_same_pair_lends_its_breadth`). V4: the
  per-read TSV holds every read's best hit (`::test_the_export_holds_every_read`).
  V5: a sample without results is stated as such
  (`tests/test_viewmodels_validation.py::test_a_sample_without_results_is_stated_as_such`).
  V6: no run-wide summary (`::test_the_run_wide_summary_is_not_sent`). V7: a
  result at node 1392 on a database whose taxids are not NCBI's had been
  labelled "Bacillus anthracis"
  (`::test_a_result_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`).
  V8 (React only): the open per-read detail follows the results. V9: the
  batch-id memo is reset at a run boundary. V10: a total that was not
  recorded is "N of --", not "N of 0 (0.0%)", and the explanation states
  the cause (`::test_an_unrecorded_total_is_not_measured`). V11:
  visualization-only mode reads the folder whatever `blast_validation`
  says (`::test_visualization_only_reads_the_folder`). V12 (React only):
  per-read E-values with two significant digits
  (`tests/test_api_validation.py::test_the_evalue_text_has_two_significant_digits`).
  Confirmed is drawn neutral-strong in React and green in Dash (ruling 4,
  an owner question).
- **Genome Coverage and Consensus are decided in `viewmodels/`, for both
  interfaces** (plan 3f, 2026-12-01): `validation_coverage.py` (the section:
  `coverage_section` over the Validation view, cards, selector, CSV),
  `validation_coverage_detail.py` (one result's plots and statistics:
  `gather_coverage_detail`, states `ok`, `filtered`, `no_paf`, `error`;
  `filtered` keeps Dash's MAPQ sentence only when the filter removed every
  alignment, and a PAF with no alignment that can be drawn at any filter
  (empty, malformed, every reference above `MAX_GENOME_SIZE`) says so, from
  `paf_coverage_parser.read_paf_coverage`'s counts;
  `::test_a_paf_with_no_usable_alignment_says_so_at_every_filter`),
  `validation_coverage_statements.py` (the statistics and interpretation,
  moved from Dash's `coverage_plots`) and `validation_consensus.py`
  (`gather_consensus`, states `ok`, `diagnostic`, `error` and
  `consensus_state` `results`, `not_generated`, `sample_without_results`,
  `none`). Dash renders them through `app/tabs/validation_coverage_render.py`,
  `app/components/coverage_plots.py` (a renderer of the detail; it computes
  nothing) and `app/tabs/consensus_helpers.py`, and calls no parser
  (`tests/test_validation_coverage_dual_rendering.py::test_dash_states_what_the_api_states`,
  `::test_the_callbacks_call_the_views_and_no_parser`, against Dash's
  output recorded before any Dash code changed:
  `tests/fixtures/validation_coverage_oracle/`,
  `tests/fixtures/validation_consensus_oracle/`;
  `tests/test_viewmodels_validation_coverage.py::test_the_section_states_what_dash_shows`,
  `tests/test_viewmodels_validation_coverage_detail.py::test_the_detail_states_what_dash_draws`,
  `tests/test_viewmodels_validation_consensus.py::test_the_view_states_what_dash_shows`).
  A pair's check is its minimap2 record, or a "both" row when it has none
  (`validation_texts.coverage_rows`, V13), so the coverage summary, the
  cards and the CSV count each (sample, taxid) once. Nameless results are
  named through `validation.watchlist_names` in both selectors (V7;
  `tests/test_validation_coverage_dual_rendering.py::test_the_dash_selectors_name_results_as_the_views`).
- **One PAF file rule, one parse per PAF version.**
  `validation_coverage_detail.paf_path_for` is the rule (cumulative:
  `validation/minimap2/<sample>_taxid<tid>.paf`, then
  `on_demand_validation/<sample>_<tid>_ondemand.paf`; batch:
  `validation/minimap2/batch/<sample>_taxid<tid>_<batch>.paf`) and refuses
  a sample or batch holding a path separator, "." or ".."
  (`::test_a_sample_or_batch_that_leaves_the_folder_names_no_paf`).
  `_detail_memo` is keyed on (PAF realpath, mtime_ns, size, inode, min_mapq)
  and holds derived numbers only (no depth array; about 354 kB resident for
  a 5 Mbp reference), at most 16, least recently used first, one lock per
  key, older versions of the file dropped on insert, a failed parse
  remembered per file version, a missing or unreadable file not kept. The
  depth threshold is not in the key: it selects the kept points below it
  per request
  (`tests/test_viewmodels_validation_coverage_detail.py::test_the_memo_keeps_no_depth_array`,
  `::test_the_threshold_changes_only_the_below_ranges`,
  `::test_a_grown_paf_is_parsed_again`, `::test_at_most_16_entries`,
  `::test_concurrent_first_readers_build_once`,
  `::test_a_hit_does_not_wait_behind_another_keys_build`,
  `::test_a_failed_parse_is_remembered_per_file_version`,
  `::test_an_unreadable_file_is_not_kept`, `::test_memo_is_reset_by_both_paths`;
  in Chromium `tests/e2e/test_v2_validation.py::test_a_threshold_change_redraws_without_a_parse`).
  Its 10 ms memo-hit budget is the serial
  `python -m scripts.perf.validation_coverage_time --check` (2.62 to 4.27 ms
  through the route at load about 7, 2026-12-01). `parse_paf_coverage`
  logs a malformed line at DEBUG and one WARNING per file version
  (`::test_a_malformed_line_is_logged_once_per_file_version`).
- **The coverage detail is bounded in Python.** At most 5,000 depth points
  (step `ceil(n / 5000)`; Dash's `n // 5000` sent up to 9,999, a correction
  both interfaces take, VAL-141;
  `::test_the_depth_series_holds_at_most_5000_points`,
  `tests/test_api_validation_coverage.py::test_the_detail_at_9999_positions_sends_at_most_5000_points`;
  the detail oracle names its two resampled cases, `RESAMPLED_CASES`); the stretches below the threshold are counted within the drawn
  range (the amplicon zoom when there is one), stretches closer than the
  span divided by 600 are joined, at most 50 are marked, and a sentence
  says so (`marked_stretches`;
  `::test_few_stretches_are_marked_as_they_are`,
  `::test_an_alternating_series_is_merged_and_stated`,
  `::test_many_separate_stretches_are_capped_and_stated`,
  `::test_an_in_window_dip_is_marked_within_the_zoom`,
  `::test_a_joined_stretch_says_it_may_hold_deeper_positions`); a
  cumulative curve of more than 100 points is not listed in the hidden
  table and Python says why (`::test_a_long_series_is_not_listed_and_says_why`).
  A detail response is at most 96 kB (77,445 bytes at 5 Mbp and about 50x,
  78,934 at 200 contigs; 55,427 through the test client at 9,999 positions;
  `tests/test_api_validation_coverage.py::test_the_detail_payload_at_5_mbp`).
- **The two numbers are normalised, never refused, and checked before
  Apply by the same rule.** `min_mapq` 0 to 60 (default 0), `depth` 1 to
  1000 (default 10): one integer text out of range takes the nearest bound,
  anything else the default, an integral float its integer
  (`normalise_coverage_query`, `coverage_number_accepted`;
  `::test_the_query_is_normalised_never_refused`,
  `::test_an_integral_float_is_its_integer`,
  `::test_a_number_is_accepted_before_apply_only_within_its_range`,
  `tests/test_api_validation_coverage.py::test_a_malformed_query_is_never_an_error`);
  the browser reproduces it from `tests/fixtures/api/rules.coverage_numbers.json`
  (`frontend/src/validation/coverage.test.ts`, "reproduces every case of
  rules.coverage_numbers.json"). Dash's inputs go through the same rule, so
  a MAPQ of 61 to 99 is 60 there now.
- **The FASTA is served only through the confined walk.**
  `reports_loader.open_file_beneath` holds the Reports page's descriptor
  walk and both `open_report_file` and `validation_consensus.fasta_for`
  call it (`tests/test_viewmodels_validation_consensus.py::test_the_fasta_and_the_reports_share_one_walk`);
  only a regular file inside `validation/consensus/`, reached without a
  link, is served, with the report files' headers and an attachment header
  built before the file is opened; anything else is 404 with a sentence
  (`::test_a_fasta_that_is_a_link_or_outside_the_folder_is_refused`,
  `tests/test_api_validation_coverage.py::test_a_fasta_outside_the_consensus_folder_is_refused`,
  `::test_the_fasta_headers_are_built_before_the_file_is_opened`). The
  download is offered only for a file the opener will serve
  (`ConsensusRow.fasta_available`, `lstat` and `S_ISREG`;
  `tests/test_viewmodels_validation_consensus.py::test_the_download_is_offered_only_for_a_fasta_on_disk`).
  Dash's Download FASTA goes through `fasta_for` too (V21).
- **The consensus memo** (`validation_consensus._view_memo`) is keyed on the
  results folder's realpath, the epoch, the sample, the watchlist and
  mapping signatures, the profile flags, the banner lines and the
  not-generated sentence (`_not_generated_message`: generation off, Dash's
  sentence; on with BLAST alone, no read mapping builds one; on otherwise,
  none written yet; `::test_the_not_generated_sentence_names_its_cause`);
  the run-so-far sentence of the single-batch view (`horizon_note`,
  `RUN_SO_FAR_NOTE`, sent when per-batch outputs exist) is added after the
  memo (`::test_the_batch_view_says_the_consensus_is_the_run_so_far`); epoch 0
  bypasses it, at most 16, a new epoch drops the folder's older views, one
  lock per key, only an `ok` view kept. Wired into both reset paths and the
  cache inventory with `_detail_memo`
  (`::test_one_build_per_key`, `::test_a_view_is_memoised_only_when_ok`,
  `::test_at_most_16_entries`, `::test_older_epochs_are_dropped`,
  `::test_a_hit_does_not_wait_behind_another_keys_build`,
  `::test_a_criteria_change_reaches_a_memoised_view`,
  `::test_memo_is_reset_by_both_paths`, `tests/test_cache_inventory.py`).
- **The coverage and consensus routes follow the data-page rules of plans
  3a to 3e**: one `hub.snapshot()` per response, the sample found in the
  hub's list, and a taxid among that sample's coverage-class or consensus
  rows of the view the query selects, before any file is opened; nothing
  added to a tick; a failure or a view the model refuses is the `error`
  state with the exception's type only, logged once per message, in every
  validation route (`tests/test_api_validation_coverage.py::test_one_snapshot_per_response`,
  `::test_unknown_sample_is_404_and_opens_no_file`,
  `::test_a_taxid_not_among_the_samples_results_is_404`,
  `::test_routes_add_nothing_to_the_tick`,
  `::test_a_view_that_cannot_be_serialised_is_the_error_state`,
  `::test_error_messages_carry_the_type_only`). The section's bytes are
  kept beside a memoised Validation view (`memoised_payload`, tag
  `coverage`; 29.2 to 1.7 ms warm at 129 x 24;
  `::test_a_section_memo_hit_builds_no_response_model`); its ceiling at
  129 x 24 is 2,140,000 bytes (1,944,602 measured;
  `::test_the_coverage_section_ceiling_at_129_x_24`). Each sub-tab reads
  only its own route: the coverage and consensus responses carry the
  banner's `scope_text` and `criteria_text`
  (`tests/e2e/test_v2_validation.py::test_requests_per_run_status_on_the_coverage_tab`;
  `frontend/src/validation/CoverageTab.test.tsx`, "the coverage tab reads
  only its own route: the banner and the view controls come from it";
  `ConsensusTab.test.tsx`, "the Consensus tab reads only its own route: the
  banner comes from it"). React refetches the section and the consensus on
  `run.status`, `results.changed`, `config.changed` and `samples.changed`,
  and an open detail on all but `run.status` (V20; `CoverageDetail.test.tsx`,
  "results.changed refetches the open coverage detail").
- **Dash's consensus Store holds the consensus view's rows once.**
  `consensus_helpers.consensus_store` keeps the rows under `results`, the
  view's other fields under `view`, and the results folder the download
  opens from (`tests/test_payload_budgets.py::TestConsensusStoreHoldsOneCopy::test_the_view_adds_a_bounded_amount`,
  `tests/test_validation_coverage_dual_rendering.py::test_the_consensus_store_holds_one_copy_of_each_row`).
  `load_consensus_data` keeps `interval_tick_is_redundant_store`
  (`::test_the_store_gate_still_skips_a_redundant_tick`,
  `tests/test_validation_store_selfheal.py::TestConsensusSelfHealGate`) and
  gained `State("backend-status")`, and `update_consensus_empty_state` the
  Output `consensus-empty-message.children`, so that V17's cause reaches
  Dash (the empty text was static in the layout). Dash builds only the 30
  coverage cards shown until Show all
  (`::test_only_the_shown_cards_are_built`; 5,010 to 215 ms per Store
  change at 129 x 24).
- **The page stays bounded at scale**: 2,174 elements on the Genome
  Coverage sub-tab at 129 x 24 with a 5 Mbp result's plots shown (budget
  3,000; `tests/e2e/test_v2_validation.py::test_coverage_dom_budget`); a
  report change reaches the coverage summary in at most 1.7 s on the
  synthetic tree (budget 3 s;
  `::test_a_report_change_reaches_the_coverage_summary_within_3_s`); axe
  finds nothing on the three sub-tabs at 129 x 24 in either scheme
  (`::test_three_sub_tabs_axe_at_scale_in_both_schemes`). The Validation
  route chunk is 15.8 kB of its 20 kB gzip budget.
- **Nine coverage and consensus corrections** (`docs/parity/validation.md`;
  Dash takes all but V20,
  `tests/test_validation_coverage_dual_rendering.py::test_the_corrections_reach_dash`).
  V13: a "both" check is counted once, also in `/validation`'s `minimap2`
  summary (`tests/test_viewmodels_validation_coverage.py::test_a_both_check_is_counted_once`).
  V14: a coverage card shows Mapping Confidence and the measured genome
  breadth, not "Read Alignment %"; a MAPQ the result did not carry reads
  "--", not "0 / 60" (the parser's `_carried_mapq`;
  `::test_a_coverage_card_shows_coverage_metrics`). V15: cards sorted by
  status, then measured genome breadth, then query coverage
  (`::test_cards_sort_by_measured_genome_breadth`). V16: the histogram
  states the positions deeper than its last bin
  (`tests/test_viewmodels_validation_coverage_detail.py::test_the_histogram_states_what_it_leaves_out`).
  V17: the Consensus empty state names its cause
  (`tests/test_viewmodels_validation_consensus.py::test_the_empty_states_follow_the_diagnosis`).
  V18: the coverage CSV writes an empty cell for a value not measured,
  in every column the parser fills with 0 for "absent" (identity, share,
  read alignment, depth, alignment and reference lengths, MAPQ) and in
  `coverage_concentrated` without a genome breadth; the BLAST CSV likewise
  (`validation_export.csv_values`;
  `tests/test_viewmodels_validation_coverage.py::test_the_csv_writes_no_zero_for_a_value_not_measured`,
  `::test_no_column_of_the_coverage_csv_writes_a_value_not_measured`).
  V19: "Masked (N)" above 10% is a caution with a sentence
  (`tests/test_viewmodels_validation_consensus.py::test_masked_n_above_10_percent_is_a_caution`).
  V20 (React only): an open detail follows a growing PAF. V21: the FASTA is
  confined (above). React draws the stretches below the threshold and the
  cautionary interpretations amber and good coverage neutral; Dash keeps
  red and green (plan 3f ruling 3).
- **Every write route takes the write guard** (plan 4a, 2026-12-02;
  `api/write_guard.py`, decision record 0014). `require_write` accepts a
  write only from a loopback peer (`request.client.host`), with `Host`
  `127.0.0.1`, `localhost` or `[::1]` at the server's port, an `Origin`
  equal to `<scheme>://<Host>` (absent and `null` refused) and the cookie
  `nanometa_write_<port>` carrying this process's `secrets.token_urlsafe(32)`
  (`hmac.compare_digest`); otherwise 403 with `{detail, code, reload}`
  (`WriteRefusalView`; `code` restart, token, origin, host, loopback or
  guard; `reload` true for restart and token only, and React offers Reload
  only then; final fix wave, F-M1), nothing changed.
  The `/v2` page answers set the cookie (`Path=/api/v1; HttpOnly;
  SameSite=Strict`), only to a loopback peer with an accepted Host. The
  peer check exists because the guard first read only `Host`, which a LAN
  client can forge to obtain the token (Task 2 review); the cookie is named
  per port because browsers share cookies across ports, and two instances
  on one machine overwrote each other's token. A token of an earlier
  process reads `RESTART_SENTENCE` and the page offers Reload. uvicorn
  takes `X-Forwarded-For` only from a loopback peer; a wider
  `FORWARDED_ALLOW_IPS` would let a client name its own address, so do not
  set one. A new write route must be registered with the guard and before
  the Dash mount; `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS` on `/v2`
  answer 405 with the CSP (R9)
  (`tests/test_write_guard.py::test_every_api_write_route_takes_the_guard`,
  `::test_a_lan_peer_with_a_forged_loopback_host_is_refused`,
  `::test_two_instances_on_one_host_keep_their_own_cookies`,
  `::test_a_token_from_an_earlier_process_is_refused_with_the_restart_sentence`,
  `::test_a_cross_origin_write_is_refused_and_changes_nothing`,
  `::test_other_methods_on_v2_are_405_with_the_csp`,
  `::test_a_refusal_names_its_cause_and_whether_a_reload_can_help`).
- **Dash's POST routes take a same-origin check, not the token** (R11;
  `app/utils/same_origin.py`, a Flask `before_request` registered in
  `create_app`; the bind host is set by `_run_server` on both servers). A
  request whose method is not GET, HEAD or OPTIONS needs an `Origin` equal
  to `<scheme>://<Host>` and a `Host` that is a loopback name, the `--host`
  value or, under a wildcard bind, any IP literal or one of the machine's
  own names (`machine_names`: `socket.gethostname()`, its `.local` form,
  `socket.getfqdn()`, read once per process; final fix wave S-I1, confirmed
  by the owner on 2026-12-03). Any other host name is refused (a
  DNS-rebinding defence): until the fix wave `machine.local` under
  `0.0.0.0` was refused too, and the page drew its layout and updated
  nothing, because dash-renderer shows nothing for a refused callback. The
  first refusal per `Host` is logged with its reason and the names
  accepted (`refusal_reason`); the exposure warning says a reverse proxy
  must pass `Host` and `Origin` unchanged. Dash pages on a network address
  keep working for reading; their changes are refused by C14 (below)
  (`tests/test_write_guard.py::test_a_cross_origin_dash_post_is_refused`,
  `::test_a_same_origin_dash_post_still_works`,
  `::test_the_dash_app_registers_the_check`,
  `::test_the_machines_own_names_reach_dash_under_a_wildcard_bind`,
  `::test_other_names_stay_refused`,
  `::test_a_refused_dash_post_is_logged_once_per_host_with_the_reason`).
- **One function decides a start, for Dash and the API**
  (`viewmodels/run_control.py`): `plan_start` (refuse, collision or
  launch), `plan_stop` and `run_controls` (`/run/status` `controls` and
  Dash's button and title). Order: the decision is understood, a
  configuration, not visualization-only (R3), a start or stop in progress
  or a run active, readiness (the service's result for this configuration,
  R6; a decision asks it again, R1), the folder (`resolve_run_outdir`), an
  orphan pipeline, the results on disk. Every refusal has a `code`, a
  title, a sentence and a `level` (`danger`, `warning`, `info`), and the
  colour follows the level in both interfaces. A collision decision is
  decided again in full from disk: the run record (R2), the input
  fingerprint (Continue over a different input is refused `input_differs`
  and not offered, R10), and the `key` of the description the dialog
  showed; a changed folder or description answers the new description with
  `COLLISION_CHANGED`, and a decision never launches on a folder the dialog
  did not show. Dash's `start_or_prompt_stop`, `handle_collision_choice`
  and `handle_stop_confirmation` call it and pass `start_async(config=)`,
  which the backend takes only when the transition is accepted
  (`tests/test_viewmodels_run_control.py`, against the oracle
  `tests/fixtures/run_control_oracle/` recorded before Task 5;
  `tests/test_run_control_dual_rendering.py::test_dash_states_what_the_api_states`,
  `::test_the_corrections_reach_dash`).
- **A start or stop outcome is kept under its id**
  (`core/workflow/transition_outcomes.py`, a base class of
  `BackendManager`): `start_async`/`stop_async` return `(ok, message, id)`,
  `transition_outcome(id)` is readable any number of times (50 kept), and
  `consume_transition_result` stays Dash's once-per-process toast, for an
  outcome that ended within `ANNOUNCE_WINDOW_S` (120 s, two idle polls):
  an older one is dropped unannounced (final fix wave S-M3: a start from
  `/v2` with no Dash tab open was toasted hours later in a tab opened
  then, which switched to the Dashboard and merged the backend's
  configuration). A transition that raises any `BaseException` still ends,
  as failed with the type, in a `finally` (S-M2: `SystemExit` had left
  `transition_in_progress()` True for the process). An
  archive runs inside the start transition, after `_folder_in_use` (an
  orphan pipeline or a lock another instance holds archives nothing; Task 3
  review: the archive had run before those checks), so two decisions in
  flight cannot both archive (R7); a failed start after an archive names the
  archive; a Continue without a work directory says "No earlier work
  directory was found, so the run started fresh." (R5)
  (`tests/test_backend_start_transition_status.py::TestTransitionOutcomesById`,
  `::test_a_transition_that_raises_a_base_exception_ends_and_frees_the_backend`,
  `::test_dashs_toast_announces_only_an_outcome_that_ended_recently`).
- **Long writes are jobs** (`api/jobs.py`): `JobManager.submit(kind, fn)`,
  up to four daemon workers, records kept 10 minutes after they end, at
  most 50, `GET /jobs` and `GET /jobs/{job_id}` (404 with `UNKNOWN_JOB`).
  `job.progress` (one per 250 ms, the last text of a burst included) and
  `job.done` (after the record holds the outcome) go through
  `StateHub.publish_job_event`, under the tick lock, so they arrive in id
  order with the hub's events; nothing is added to `tick()`. Dash's page
  script relays them to other tabs and does not bump `sse-tick`. Never call
  `report()` while holding a lock the tick reads (backend status or
  transition, the configuration service's data lock, readiness): it may
  wait one tick. Any exception,
  `BaseException` included, ends a job as failed with the type only, and a
  dead worker is replaced (Task 4: a `BaseException` left a job running for
  ever) (`tests/test_jobs.py::test_job_events_reach_clients_in_order_with_hub_events`,
  `::test_report_waits_for_a_slow_tick_and_then_completes`,
  `::test_a_job_ends_on_any_exception_and_its_worker_keeps_working`,
  `::test_the_quiet_tick_is_unchanged`,
  `tests/test_sse_dash_bridge.py::test_job_events_are_forwarded_but_are_not_a_refresh`).
- **The run-control routes answer within the request**
  (`api/run_control.py`): one `hub.snapshot()`, the configuration service's
  effective configuration (the request carries none), `plan_start`, then
  `start_async` and a job that follows `transition_outcome`. 202 with a
  job, 409 with a collision or a refusal, 403 from the guard; never 500 or
  422 (an unreadable body is `not_understood`, an exception while deciding
  `unexpected` with its type). A backend sentence built from an exception
  keeps its prefix and reads "<prefix>: see the log." (`outcome_sentence`,
  `EXCEPTION_TEXT_PREFIXES`; Task 6 review: paths and a YAML file's lines
  reached `GET /jobs/{id}`, which a network page can read); the held-lock
  refusal ends before its `\nLock info:` record (user, host name, PIDs;
  `LOCK_RECORD`, final fix wave S-M5); Dash's toast keeps the full text. After an accepted launch the service holds the
  launched configuration (`adopt_launch_if_taken`) with its folder (R8, only when the backend took
  it) (`tests/test_api_run_control.py::test_the_write_routes_answer_within_200_ms`,
  `::test_two_starts_at_once_launch_one_run`,
  `::test_a_decision_for_a_folder_that_changed_is_described_again`,
  `::test_a_job_outcome_never_shows_exception_text`,
  `::test_a_held_lock_outcome_ends_before_the_lock_record`,
  `::test_a_launch_moves_the_session_to_the_run`,
  `::test_routes_add_nothing_to_the_tick`).
- **The controls follow the readiness service's fingerprint.** The hub
  publishes `readiness.changed` when the service's result moves to another
  configuration's fingerprint, also with equal content
  (`_observe_readiness`), and React refetches `/run/status` on it and on
  `config.changed`. Dash's button and title take
  `Input("readiness-probe-stamp")`, which moves with every result the
  service holds (Task 7 review: after an Apply whose result equalled the
  old one in content, Start stayed disabled until a reload). A tab polls at
  the active cadence while the service checks its own configuration, at
  most `READINESS_FAST_POLL_S` (120 s) from that configuration's first
  submit (Task 7 fix round 2: the first rule kept two tabs with different
  configurations at 10 s for ever); measured 11.7 to 12.1 s from an Apply
  to the button, against 40.8 s at the idle cadence
  (`tests/test_state_hub.py::TestReadinessIsReadNotComputed::test_a_result_for_another_configuration_publishes_readiness_changed`,
  `tests/test_run_control_dual_rendering.py::test_after_an_apply_the_button_follows_the_service`,
  `::test_two_tabs_with_different_configurations_poll_at_the_idle_cadence`,
  `::test_a_hung_check_stops_the_fast_cadence`).
- **One renderer per toast channel** (`app/callbacks/indicators.py`).
  dash-renderer keeps only the newest execution of a callback, so two
  writes that reach one renderer within a request's round trip lose the
  first: with `toast-message` and `notification-trigger` on one renderer,
  a run's end lost its stop outcome or its "was stopped" toast in every
  Stop of a browser probe (Task 9). Never feed two channels to one
  renderer. `display_toast` and `display_notification` each answer with a
  `Patch` that appends, and coalesce an identical toast by the tab's own
  container (`data-toast-signature`), not a module variable. Two writers on
  one channel in one status update lose one too: a run that ends in error
  is announced only by `emit_analyze_error_toast` ("Analysis error");
  `auto_navigate_on_completion` says nothing for it (it had said "has
  finished. Results are up to date.") (`tests/test_indicators_callbacks.py::test_each_toast_channel_has_its_own_renderer`,
  `::test_two_answers_in_flight_both_reach_the_container`,
  `::test_a_second_tab_shows_the_toast_the_first_tab_showed`,
  `tests/test_progress_callbacks.py::test_an_error_end_on_one_poll_is_one_error_toast`,
  `tests/e2e/test_v2_run_control.py::test_a_run_that_ends_in_error_is_one_error_toast_in_dash`).
- **React's run control renders what Python sends** (`frontend/src/run/`):
  one button (Stop when `controls.stop.available`, else Start with its
  reason), the Stop confirmation and the collision dialog (Mantine
  modals), and a notice region below the header (`aria-live` polite;
  assertive for a refusal, a 403 and a failed job). The browser holds only
  which dialog is open and which job it follows; a button that sent a
  request is disabled until the answer; fixed words are Dash's, cited in
  `words.ts`. A request's notice (refusal, 403, failed, cancelled) is
  removed when `/run/status` `controls` differ from those it was shown
  under or the stream made the page read everything again
  (`useResyncCount`: hello, resync, events after a gap; F-I2). A followed
  job is read again after its 202 is handled, because its events can come
  first (F-I1). A write unanswered after 30 s is abandoned as failed
  (F-M3), and the Stop confirmation closes when Stop is no longer offered
  (F-M5). Parity: `docs/parity/run-control.md` (49 rows, complete)
  (`frontend/src/run/RunControl.test.tsx`, including "RunControl, final
  fix wave"; browser tests with a real
  `BackendManager` and `tests/e2e/fake_workflow.py` in place of Nextflow:
  `tests/e2e/test_v2_run_control.py`).

- **One configuration, held by the service** (plan 4b, 2026-12-03;
  `api/config_service.py`, `ConfigService`, registered with
  `install_config_service` on both servers). It holds one dict, a version
  `"<boot id>-<n>"` (32 random bits per process, so it does not repeat in
  practice across a restart) and the source name. Apply, Reset and Load
  take the version the page edited; anything but a version of this process
  from the edit version to the current one (None, a number, an older
  version) is stale: the answer carries the current view and
  `STALE_MESSAGE`, and nothing changes. The edit version (`edit_version`,
  in the view and in each tab's `config-version`) is the version of the
  last change other than the offline switch: offline mode is not a form
  field, so the switch does not make a draft stale in either interface,
  and drafts are dated with it (final fix wave F-I1;
  `tests/test_config_service.py::test_the_offline_switch_does_not_make_a_draft_stale`,
  `::test_a_real_change_after_the_offline_switch_is_still_stale`,
  `tests/test_configuration_dual_rendering.py::test_dash_keeps_its_draft_across_the_offline_switch`,
  `frontend/src/configuration/ConfigurationPage.test.tsx`, "the offline
  switch alone does not mark the draft stale"). Save and Delete address a
  preset by a sanitised name, never a path, and change neither the
  configuration nor the version (C6); Load keeps `SESSION_IDENTITY_KEYS`
  (C5), except that it leaves visualization-only mode by Apply's rule
  (`_built`) when the loaded configuration names an input folder and a
  database, and otherwise keeps the folder Open Results shows, as Reset
  does (final fix wave S-I1,
  `tests/test_config_service.py::test_load_after_open_results_takes_the_session_out_of_viewing`,
  `::test_load_of_a_preset_without_inputs_keeps_the_viewed_folder`).
  `set_offline`, `view_folder` (Open Results, refused during a run, C13)
  and `adopt_import` (a bundle import) take no version. An operation lock serialises the
  operations and is held across their disk I/O (folder and database checks,
  the `last-session.yaml` write, the offline initialisation); the data lock
  is held only to read or commit, so `version`, `config()`, `held()` and
  `effective_config()` never wait for a hung mount, and a version moved
  meanwhile by `adopt_launch` makes the operation stale at its commit
  (final fix wave S-I2,
  `tests/test_config_service.py::test_a_reader_is_not_blocked_by_an_operation_in_disk_io`,
  `::test_a_version_moved_during_an_operation_is_stale_at_commit`,
  `::test_concurrent_applies_serialise`).
  `on_change` (hub wake and readiness submit) runs once, outside the locks
  (`tests/test_config_service.py::test_a_stale_version_is_refused_and_changes_nothing`,
  `::test_a_write_without_the_version_it_was_based_on_is_stale`,
  `::test_loading_a_preset_keeps_this_sessions_identity`,
  `::test_c6_save_sanitises_and_never_touches_the_live_configuration`,
  `::test_on_change_is_called_once_outside_the_lock`,
  `::test_each_operation_persists_as_dash_did`,
  `::test_c13_view_folder_is_refused_during_a_run`). An Apply checks a
  folder on disk only when it edits that folder or a key it is checked
  against (`check_unedited_folders=False`), so an unmounted database does
  not refuse an unrelated edit; readiness reports it
  (`::test_an_unmounted_database_does_not_refuse_an_unrelated_edit`).
- **Dash writes only through the service, and follows it.** Every Dash
  writer of `app-config` calls a service operation in the main process
  (`tests/test_configuration_dual_rendering.py::test_no_dash_callback_writes_the_configuration_except_through_the_service`;
  since plan 4d no watchlist callback writes `app-config`, and the copy
  holds no watchlist). A tab's copy follows the service through `follow_config_service`
  (`app/callbacks/startup.py`): the per-tab `config-version` Store holds
  `{version, edit_version, running, digest}` of the copy, `sse_client.js`
  writes the `config-announced` Store on `config.changed` (no `sse-tick`),
  and the polling tick compares the held value with the service; the
  follow asks `triggered_by(ctx, "config-announced")`, so an announcement
  that arrives with a tick is not dropped (final fix wave S-m1,
  `::test_an_announcement_that_comes_with_a_tick_is_followed`). The follow
  does nothing while the tab's own Apply is answered (the form's fieldset
  `config-form-fields` is disabled then), and a draft refused as stale, or
  one a late form-change check writes back after the tab's own Apply was
  taken (`superseded_marker`, S-m2), is discarded for every reader
  (`config-draft-refused`, `live_draft`)
  (`::test_a_dash_tab_follows_a_change_made_elsewhere`,
  `::test_the_follow_waits_while_this_tabs_apply_is_answered`,
  `::test_a_stale_apply_discards_its_draft_for_every_reader`,
  `::test_a_late_form_check_after_ones_own_apply_is_not_a_stale_draft`,
  `::test_the_profile_select_keeps_no_value_of_its_own`). Start plans from
  the service (C10, `::test_dash_start_plans_from_the_service`) and the
  readiness gate submits it (C12,
  `::test_the_readiness_gate_submits_the_services_configuration`).
- **Dash's controls refuse a page from another machine** (C14,
  `config_follow.remote_refusal`, "Change refused" with `LOOPBACK_SENTENCE`):
  Start, Stop, collision decisions, Apply, Reset, Load, Save, Delete, the
  offline switch and Open Results
  (`::test_dash_controls_refuse_a_page_from_another_machine`), and since
  the owner's answer of 2026-12-03 ("a page from another computer can look
  but not change anything") every other Dash action that changes
  something: the bundle import, on-demand validation and its Cancel,
  Acknowledge, Export Results, every watchlist edit (Watchlist tab and the Organisms
  stars), the QC plot export and every changing action of the Preparation
  and Deployment tabs (preparation run, bundle export, mapping
  regeneration, genome imports, downloads, deletes and BLAST builds, the
  database scan, the profile override; the Deploy Offline wizard's changing
  steps and Run All until plan 4f removed it), the native file and folder pickers, Storage Locations' Open (which
  also opens only a folder the table lists, recomputed on the server), the
  adoption of a checked readiness state into the shared service, and the
  once-per-process start/stop outcome toast (a remote tab leaves it for the
  operator's). `request_from_another_machine()` answers False outside a
  Flask request, so a check inside a `background=True` worker refuses
  nothing. Two layers therefore hold: (1) the enforcement is at the job's
  start, in the main process inside the request:
  `ReapingDiskcacheManager.call_job_fn` (`app/utils/background_manager.py`)
  calls `remote_gate.refuse_remote_job`, which raises `PreventUpdate` (Dash
  answers 204, no process starts) for a page from another computer unless
  the job is in `remote_gate.READ_ONLY_BACKGROUND_JOBS` (six render, look
  up or probe jobs, each with its reason; the "Check Everything" readiness
  worker is not one of them, because it builds a genome manager for the
  page's genome folder, which creates folders and can run makeblastdb, so
  "Check Everything" is refused for such a page, with the C14 toast or alert; its periodic readiness
  comes from the service and starts no job). This holds for a POST crafted
  straight to a worker callback with the request Store's value in the
  body, which the round-3 review reproduced. (2) The user-facing layer:
  each changing job starts from a request Store that a main-process gate
  writes only for a page on this machine
  (`app/utils/remote_gate.register_request_gate`, which since plan 4f also
  takes a `refuse` hook for a main-process refusal other than C14, used by
  the bundle import's refusal during an analysis; the watchlist's
  `request_validation` and `handle_upload`), which states the refusal, and every main-process
  finalize that applies a side effect refuses too. The gate disables the button with the request and
  ignores a click from a disabled button (or, for the per-row genome
  download, while its note says one runs), so a second click does not ask
  for a second job; the job's `running=` enables the button again (it is
  applied on every answer, PreventUpdate included). A refusal is stated on
  the channel the action already uses (its status line, the dialog's
  message, `toast-message` or `notification-trigger`). Fence:
  `tests/test_dash_refuses_remote_changes.py::test_every_changing_dash_callback_refuses_a_page_from_another_machine`
  (a source scan: a main-process callback that calls a configuration, run,
  watchlist, genome-cache or profile change calls `remote_refusal` unless
  `UNREFUSED_CHANGES` says why, and every background callback is either in
  `READ_ONLY_BACKGROUND_JOBS` with its reason or starts only from Stores
  whose every writer refuses) and, at run time,
  `::test_every_changing_background_job_is_refused_at_its_start` and
  `::test_a_crafted_post_to_a_changing_worker_from_another_machine_starts_no_job`.
  The source scan's list of changing calls is closed, so it fences the
  calls it names, not every possible change. Cancel-replace of an upload is
  the one unrefused change: it removes only a file staged under `.pending/`
  (`_discard_pending_upload` refuses any other path and any directory).
  The process-wide taxid mapping collection loads the configuration
  service's database, not the one a tab's copy names.
- **The configuration is read only on this machine.** `GET /config`,
  `/config/presets`, `/config/path-check` and `/config/folders` take
  `require_local_read` (a loopback peer and a loopback `Host`, so a DNS
  rebinding page is refused; `READ_LOOPBACK_SENTENCE`); every write route
  takes `require_write`. No route answers 422 or 500: a body that cannot be
  read is a refusal, an exception a refusal naming its type, and every
  answer is ASCII-escaped JSON, so a file name that is not valid UTF-8
  cannot break it. Every route answers within 200 ms and adds nothing to a
  tick (`tests/test_api_configuration.py::test_the_configuration_is_not_readable_from_another_machine`,
  `::test_every_write_route_takes_the_guard`,
  `::test_a_malformed_body_is_a_refusal_never_422`,
  `::test_odd_file_names_never_break_an_answer`,
  `::test_the_routes_answer_within_200_ms`, `::test_routes_add_nothing_to_the_tick`).
- **One parser and one number grammar.**
  `viewmodels/configuration_apply.parse_config_values` reads every field by
  its kind, states every refusal at once with the field's label (C8), keeps
  a held choice the registry does not list, and never raises
  (`tests/test_viewmodels_configuration_apply.py::test_parse_states_what_dashs_apply_states`,
  `::test_nothing_raises_from_values_or_current`). The browser reproduces the
  number grammar from `rules.config_numbers.json`
  (`tests/test_viewmodels_configuration.py::test_every_number_grammar_case`;
  `frontend/src/configuration/numbers.test.ts`). The view
  (`gather_configuration`) memoises the input-folder scan on the folder's
  and its subfolders' mtimes, wired into both reset paths
  (`::test_the_input_folder_scan_is_memoised`).
- **A mid-run Apply keeps the run's folders** (see round 5) and its notice
  (`RUN_PINNED_NOTE`, also the view's `pinned_note`) states which settings
  act now (the display settings, the watchlist, the negative controls and
  the minimum reads) and which wait for the next Start
  (`tests/e2e/test_v2_configuration.py::test_a_mid_run_apply_from_v2`).
  Two Applies from one version (Dash and `/v2`) take exactly one, whole
  (`::test_concurrent_applies_from_dash_and_v2`).

- **An export is a cancellable job, and the registry that holds it outlives
  runs** (plan 4c, `api/exports.py`, `api/export_registry.py`).
  `POST /exports` checks the body, the results folder and the destination
  through `core/export/destination.check_destination`, which Dash's export
  asks too (`folder_missing`, `folder_relative`, `folder_not_folder`,
  `folder_not_writable`, `folder_in_copied` for a folder inside a result
  folder the raw copy reads, which copied itself into its own subtree until
  the path was too long; `~` expanded; the nearest existing ancestor must
  be a writable folder), allows one export at a time (`busy`, check and
  submit under one lock; the sentence says the running export's progress
  and Cancel are in the Dashboard's Export Results dialog) and starts a
  job of kind `export` with `cancellable=True`. `GET /exports/defaults`
  names the running export (`running: {export_id, job_id, folder}`), and
  the dialog follows it after a reload, a busy refusal or a lost answer;
  the followed export is held by the shell (`ExportFollowProvider`), so a
  navigation keeps it, and an ended export's outcome stays until the dialog
  has stated it and is opened again (final review of plan 4c, F-I1, F-I2;
  `tests/test_api_exports.py::test_the_defaults_name_the_running_export`,
  `::test_a_folder_inside_a_copied_result_folder_is_refused`,
  `frontend/src/dashboard/ExportDialog.test.tsx`, "DashboardExport, final
  fix wave of plan 4c",
  `tests/e2e/test_v2_export.py::test_a_reload_finds_the_running_export_and_cancels_it`). `JobManager.cancel` marks a
  queued or running job; the next `report()` raises `JobCancelled`, which
  `_run` catches before the `JobFailed` and `BaseException` clauses, so a
  cancel ends `cancelled` and is not logged. The export maps it to
  `ExportCancelled`; the generator removes its subfolder and re-raises (any
  other failure removes it too). A full or read-only destination
  (ENOSPC, EROFS, EDQUOT) raises `ExportDestinationError`, so the job ends
  failed and nothing is kept, where the raw copy once collected it as a
  partial omission. The registry keeps at most 20 exports for the life of
  the process (ruling 6, D10): the run-boundary reset paths do not clear it,
  because the download must outlive the job's record (10 minutes) and a run
  boundary; the cache inventory lists it as an exemption with that reason,
  and only `reset_export_registry()` (tests) empties it. Pinned in
  `tests/test_api_exports.py::test_the_registry_keeps_20_outlives_a_run_and_is_reset_for_tests`,
  `tests/test_jobs.py::test_a_cancel_request_ends_a_cooperative_job_as_cancelled`,
  `::test_a_queued_job_cancelled_never_runs`,
  `tests/test_api_exports.py::test_a_cancelled_export_ends_cancelled_and_leaves_nothing`,
  `::test_a_full_or_read_only_destination_ends_failed_and_leaves_nothing`,
  `tests/e2e/test_v2_export.py::test_cancel_during_the_raw_copy_leaves_nothing`.
- **A job outcome carries no path; the loopback route carries the detail**
  (ruling 7, S-M5). `GET /jobs` is readable from another machine, so an
  export's outcome is one of `WRITTEN_SHORT`, `NOT_SCREENED_SHORT`,
  `SCREEN_FAILED_SHORT`, `FAILED_SHORT` with the exception's type only, and
  never the subfolder or a path-bearing message. `GET /exports/{id}`
  (`require_local_export_read`, refused with
  `EXPORT_READ_LOOPBACK_SENTENCE`, which names exports, not the
  configuration) returns `{state, folder, report_available, sentence}` with
  the folder and the reason, and the React dialog states its final sentence
  from it. An export the server no longer holds (a restart) is
  `UNKNOWN_EXPORT`, which says its outcome is unknown and that a partial
  subfolder may remain, and names no folder (F-M3). The download is the same loopback-only read: it
  opens `report.html` through `open_file_beneath` beneath the recorded
  subfolder, with the report files' sandbox policy, `nosniff` and an
  attachment header, and answers 404 with a sentence for an unknown export
  (including after a restart), a report not yet written and a report gone
  (`tests/test_api_exports.py::test_the_export_job_fixtures_name_no_folder_and_no_message`,
  `::test_the_download_is_refused_from_another_machine_and_the_post_is_guarded`,
  `::test_an_unknown_export_is_404_with_a_sentence`,
  `::test_a_deleted_report_is_404_with_a_sentence`,
  `tests/e2e/test_v2_export.py::test_a_lan_peer_cannot_export_or_download`).
- **The report screens the Dashboard's watchlist, and a failed load is
  stated** (E1, D5, D8, D9, Task 2 ruling 4).
  `generate(output_dir, *, watchlist: WatchlistInput, ...)` never loads a
  watchlist and never swallows a failed load: with a `load_error` (or a
  failed screen, `watchlist_screen_error`) the report reads NOT SCREENED with
  `not_screened_sentence` or `screen_failed_sentence` beside it, also under
  PIPELINE ERROR, and in `summary.json` and `metadata.json`. With active
  watched entries and no Kraken2 report read (none on disk, or none
  readable: `POST /exports` accepts a report it does not read) the note is
  `NO_REPORT_READ`, never "no watchlist was active" (S-I1).
  `ReportGenerator.unscreened` is `(cause, note)` (`report_inputs.unscreened`),
  and the `/v2` outcome and Dash's toast state the note whatever the cause. The `/v2` job
  and the run-end report take `WatchlistInput.from_manager(get_watchlist_manager(),
  config)`, the manager the verdict screens; Dash's export takes the live
  manager's entries as they are at the click, written by the main-process
  gate into `export-request` (`live_watchlist_request`), not the tab's
  `watchlist-entries-snapshot` Store, which follows only that tab's edits
  and made the report disagree with the banner (Task 2 review, I1). The
  `/v2` outcome and Dash's message (amber, "Export complete, not screened")
  say the report was written without a screen and why; the run-end report
  logs it; `nanometa-report` writes the report and exits 1. No caller skips
  the report (`tests/test_report_generator.py::TestTheWatchlistIsHandedIn`,
  `::TestWatchlistInput`,
  `tests/test_api_exports.py::test_the_report_screens_the_managers_entries_like_the_verdict`,
  `::test_a_watchlist_that_fails_to_load_is_stated_in_the_outcome`,
  `::test_dash_and_the_api_write_the_same_summary`,
  `tests/test_report_cli.py::TestAFailedWatchlistLoadIsStated`,
  `tests/test_click_path_defreeze.py::TestBackgroundExport::test_worker_returns_success_into_the_modal_and_a_toast`).
- **Each export writes a new subfolder; the run-end report does not** (D1,
  E3, rulings 2 and 5). `new_report_folder` makes
  `nanometa_report_<YYYY-MM-DD_HH-MM-SS>` (`_2`, `_3`, ... by atomic
  `os.mkdir`, so two exports in one second take different names), for Dash's
  export and the `/v2` job alike. The run-end report
  (`new_subfolder=False`) keeps `<results>/report/`, which the Reports page
  globs, and `nanometa-report` writes into the `--output` folder the
  operator names (a CLI operator names the folder explicitly; the anti-goal
  concerns GUI exports) (`tests/test_report_folder.py`,
  `tests/test_report_generator.py::TestEachExportWritesANewSubfolder`).
- **One destination rule for the Dash chart exports** (E2,
  `export_dir_refusal`, `app/utils/export_dir.py`). The QC plot export and
  the Taxonomy export refuse a page from another computer (C14: the gate
  factory) and write only inside the results folder; with no results folder
  they refuse, because an empty base let a supplied folder be written
  anywhere (Task 4 ruling 8). The rule is applied to each final file path as
  well as the folder, because the file-name field (`../x`, `/tmp/x`) left
  the folder (S-I2; `tests/test_export_dir.py::test_the_taxonomy_file_name_cannot_leave_the_results_folder`,
  `::test_the_qc_file_name_cannot_leave_the_results_folder`). The remote-refusal fence knows `write_html`
  and `write_image` (`tests/test_export_dir.py`,
  `tests/test_dash_refuses_remote_changes.py::test_the_taxonomy_export_refuses_a_page_from_another_machine`,
  `::test_the_taxonomy_export_writes_only_inside_the_results_folder`).
- **The chart exports of `/v2` are made by the browser and by a read-only
  route.** The four QC PNGs are made from the drawn SVG
  (`frontend/src/charts/savePng.ts`, `qc/plotFiles.ts`): computed
  styles taken in the light scheme, a white background whatever the page's
  scheme, 2x density, named `<base>_{cumul_reads,cumul_bp,batch_reads,batch_bp}_<stamp>.png`
  as Dash names them; nothing is written on the server and no dependency was
  added. `prepareSvgForExport` is unit-tested in jsdom (no canvas there; the
  canvas draw is checked in Chromium, where the images are decoded and
  found 1400 px wide, white at the corner, painted and drawn with the light
  scheme's dark text, F-M1) (ruling 1). The
  catalogue offers no PNG export, because it would save example data under a
  run's file name. The Taxonomy file is `GET /taxonomy/export.html`: the
  view's figure decorated as for Dash (`decorate_figure`), plotly.js inlined
  from the local bundle (404 with a sentence when there is none, never a
  CDN), `taxonomy_<view>_<sample>_<stamp>.html`, read-only and unguarded as
  `/taxonomy` is, every 404 with `nosniff` (`tests/test_taxonomy_export.py`,
  `frontend/src/charts/savePng.test.tsx`,
  `frontend/src/qc/ExportPlots.test.tsx`,
  `tests/e2e/test_v2_export.py::test_qc_plots_and_the_taxonomy_file_download`,
  `::test_an_offline_export_references_no_cdn`).

- **The watchlist read routes follow the data-page rules** (plan 4d;
  `api/watchlist.py`, `viewmodels/watchlist.py`). `GET /watchlist?q=&page=&show=`
  (one page of 25 entries, the stats, the lists, the notes),
  `GET /watchlist/lists/{list_id}/entries` and `GET /watchlist/download.yaml`
  are readable from another computer, as the data pages, so a list carries
  its file name, never its path, and a file's problem names no path
  (`safe_problem`); each calls `refresh_if_changed()` first and adds nothing
  to a hub tick. Query text is normalised, never refused; a failure is the
  view's `error` state naming the exception type, logged once; an unknown
  list is 404 with a sentence before any file is read
  (`tests/test_api_watchlist.py::test_a_malformed_query_is_never_an_error`,
  `::test_the_routes_are_readable_from_another_computer_and_name_no_path`,
  `::test_a_watchlist_files_problem_names_the_file_never_its_path`,
  `::test_routes_add_nothing_to_the_tick`). At 129 entries `GET /watchlist`
  is about 31 kB (budget 64 kB,
  `::test_the_payload_at_129_entries_is_within_64_kb`); an opened 129-entry
  list is about 132 kB, with no budget (an owner question). Dash's Download
  as YAML and the route build the same file
  (`tests/test_viewmodels_watchlist.py::test_dash_downloads_the_same_yaml`).
- **The watchlist write routes are service operations behind the guard.**
  Each takes `require_write`, calls one operation in the thread pool and
  answers 200 `WatchlistChanged {version, sentence}` or 409
  `WatchlistRefusal {code, title, detail, current}` (`invalid`,
  `unknown_entry`, `unknown_list`, `not_custom`, `builtin_list`,
  `changed_since_opened`, `not_saved`; `current`, the entry as held, only
  for `changed_since_opened`); a body that cannot be read is `invalid`,
  never 422; an exception is `not_saved` naming its type, never 500.
  `PUT /watchlist/entries/enabled` takes `{entry_ids, enabled}` or
  `{all: true, enabled}` (ruling B) and is registered before
  `PUT /watchlist/entries/{entry_id}`
  (`tests/test_api_watchlist.py::test_every_watchlist_write_route_takes_the_guard`,
  `::test_a_lan_peer_changes_nothing`,
  `::test_a_malformed_body_is_a_refusal_never_422`,
  `::test_an_unsaved_change_answers_with_its_type_only`,
  `::test_write_routes_answer_within_200_ms`,
  `::test_a_change_from_v2_is_seen_by_dash`).
- **Import, verification and lookup are jobs** (`api/watchlist_jobs.py`).
  `POST /watchlist/imports?name=&replace=` takes the YAML as the request
  body (no multipart dependency), at most 5,242,880 bytes (refused from
  `Content-Length` before reading, else streamed and stopped one chunk past
  the cap); the name is reduced with `sanitize_upload_name` and must end in
  `.yaml` or `.yml`; a built-in name is refused even with `replace`; an
  existing name is `exists` with a path-free sentence from Python
  (`import_exists_sentence`, ruling L). The job stages the body under
  `<user watchlists>/.pending/api-<12 hex>-<name>`, validates it with
  progress, copies it, calls `adopt_imported_list` and removes the staged
  file in a `finally`; it is not cancellable. `POST /watchlist/verify`
  (`{scope: all|entries, entry_ids?, databases}`) runs one at a time
  (`busy`), is cancellable, verifies a detached copy, and reports "Saving N
  results..." before it applies, so a cancel during the last entry also
  applies nothing. `POST /watchlist/lookup` keeps its candidates in the job
  manager's own map (at most 50) and they are read only on this machine
  (`GET /watchlist/lookups/{job_id}`, `require_local_lookup_read`), because
  the job reached the network from it. No job outcome carries a path (an
  import's names its file), and a lookup's carries neither the name nor a
  taxid; offline mode answers from the cache and says so
  (`tests/test_api_watchlist_jobs.py::test_a_too_large_body_is_refused`,
  `::test_a_replace_is_offered_and_taken`,
  `::test_cancel_during_verify_applies_nothing`,
  `::test_a_cancel_during_the_last_entry_applies_nothing`,
  `::test_a_second_verify_is_refused_busy`,
  `::test_a_lookup_result_is_read_from_this_machine_only`,
  `::test_offline_verify_and_lookup_say_cached_data_only`,
  `::test_the_job_routes_answer_within_200_ms`).
- **The Watchlist page renders what Python sends** (`frontend/src/watchlist/`).
  Words decided once in Python (counts, sentences, labels, the Disable All
  confirmation's `disable_all_sentence`, ruling K; the replace offer, ruling
  L); a verification link is sent only when it is an https URL (`https_link`,
  ruling M). One write at a time: every write control waits until the
  answer and the refetch. A search or page change keeps the page drawn
  (`placeholderData`), and dialogs return the focus to the control that
  opened them. The import, verify and lookup jobs live in
  `WatchlistTasksProvider` in the shell, and a running verification or
  import is taken up from `GET /jobs` when the page opens, so a navigation
  or a reload keeps its progress and Cancel. The page has no catalogue
  entry (ruling J): the catalogue holds the write cookie, and an example
  click would change the live watchlist. Route budget 20 kB gzip (13.1 kB
  on 2026-12-04). Pinned in `frontend/src/watchlist/*.test.tsx` and
  `tests/e2e/test_v2_watchlist.py`.
- **The Preparation read route follows the data-page rules** (plan 4e;
  `api/preparation.py`, `viewmodels/preparation.py`). `GET
  /preparation?page=&show=` reads one `hub.snapshot()`, the configuration
  service's effective configuration and, after `refresh_if_changed()`, the
  live watchlist, and calls `gather_preparation`, which never raises (a
  failure is `state: error` naming the exception's type, logged once). It
  holds the eight stages with their last records and an on-disk fact each,
  the database (folder name only, profile, mapping counts, coverage), the
  genome counts and one page of 25 of the missing or present list, the
  tools without their paths, offline mode, the preparation running
  (`current_holder`), the Delete All sentence and the delete refusal. It
  is readable from another computer and names no path
  (`tests/test_api_preparation.py::test_the_view_names_no_path`); query
  text is normalised, never refused (a page text over nine digits is past
  the end and clamped to the last page); nothing is added to a hub tick
  (`::test_the_route_adds_nothing_to_the_tick`). At 129 watched organisms:
  3.6 ms and 6,130 bytes in the test rig (Task 7), budgets 200 ms and
  64 kB (`::test_the_route_answers_within_200_ms_at_129_entries`,
  `::test_the_payload_at_129_entries_is_within_64_kb`). `GET
  /preparation/genomes/unrecognised` (the files the last import could not
  name, held in the process, R11) and `/config/folders?mode=archive` are
  loopback-only (`require_local_read`).
- **The Preparation writes take the write guard and answer within the
  request** (`api/preparation_jobs.py`, `PreparationWrites`). Each answers
  202 `{job}`, 200 `{sentence}` or 409 `PreparationRefusal {code, title,
  detail}` (`busy`, `offline`, `running`, `count_changed`, `invalid`,
  `unknown_genome`, `not_saved` naming the exception's type), never 422 or
  500. One preparation job at a time: the route refuses `busy` while this
  process's last preparation job is queued or running or `current_holder`
  names any holder, and the job itself takes the lock as `v2` (a Dash or
  command-line start between the check and the take ends the job failed
  with the busy sentence). A genome download is refused in offline mode
  before any job (D7), and for an organism that is not switched on or a
  genome already present. An import path must be absolute and name an
  existing folder, or an existing regular file ending `.tar.gz`, `.tgz`,
  `.tar` or `.zip` (R10); an archive is extracted into
  `<data_dir>/.genome_import_staging/`, kept while files wait for a taxid.
  Deletes act on the folder the view counts (R9) under the lock, without a
  record. Cancel reaches the engine through `JobManager.cancel_requested`
  (`_Cancel`, passed as `cancelled`); the engine's progress goes through a
  reporter that turns `report()`'s `JobCancelled` into the flag, so a
  cancel never reads as a failed stage, and the job ends `cancelled` with
  a sentence stating what it kept. Every job calls `after_preparation` at
  its end and then resubmits readiness with the genome set changed, as the
  deletes do (B-M3). A job outcome names no path (record sentences, organism and file
  names). Measured answers (Task 8, median of 5, load 16.5 to 17.1): 3.4 to
  6.5 ms, Delete All of 129 genomes 95 to 103 ms; Task 11's browser test
  measured a refused start at 0.04 to 0.09 s and Cancel to the job's end at
  0.23 s during the genome stage (pinned in
  `tests/test_api_preparation_writes.py` and `tests/e2e/test_v2_preparation.py`).
- **The Preparation page renders what Python sends**
  (`frontend/src/preparation/`). Readiness checklist with Check Everything
  and Fix links (a test fails when a linked name is not a check
  `readiness_checker.py` writes, `tests/test_preparation_fix_links.py`), the
  eight stages with their records, Run and Run All, the database section
  with the override, the reference genomes (list choice and page are URL
  parameters `genomes` and `genome_page`), Delete one (with a confirmation
  Dash lacks) and Remove All (sends the count its dialog showed), and
  Import Genomes with the folder browser's archive mode. A stage level is
  drawn with `prepLevelStyle` (done neutral: green is reserved for ALL
  CLEAR, R12; warnings and failed are cautions). The jobs live in
  `PreparationTasksProvider` in the shell, and a running preparation,
  download or import is taken up from `GET /jobs` when the page opens.
  While one of the page's three jobs runs or is asked for, its Run, Run
  All, Download, deletes and Imports wait, and the server's running
  sentence about that job is not shown (B-M1); the three job regions are
  drawn also when the view is in its error state or not yet read (B-M2).
  The page is read again every 10 s while shown and on `config.changed`; on
  `job.done` the shell resolves the job's kind from `GET /jobs`, with a
  request of its own (a read already in flight may predate the job's end,
  B-M6; `api/jobEnds.ts`, `PAGE_CHANGING_KINDS`) and marks the Preparation and
  Watchlist pages stale only for a kind that can change them, so a lookup
  or an export reads neither page again. A delete marks both stale itself
  (no job, no event). Route budget 20 kB gzip, enforced by `npm run size`.
  Pinned in `frontend/src/preparation/*.test.tsx`,
  `frontend/src/api/jobEnds.test.ts` and `tests/e2e/test_v2_preparation.py`.
- **The Deployment read routes follow the data-page rules** (plan 4f;
  `api/deployment.py`, `viewmodels/deployment.py`). `GET /deployment` reads
  one `hub.snapshot()` and the configuration service's effective
  configuration and calls `gather_deployment`, which never raises (a failure
  is `state: error`, "The deployment state could not be read (<Type>).",
  logged once). It holds the three engines with their availability, Dash's
  radio label and the platform sentence for this machine (`platform_note`,
  moved from Dash's `adapt_platform_banner`, which now calls it), the two
  image platforms, the export or import that holds the lock (`running`,
  with `busy_sentence`), an interrupted import (`interrupted`, the bundle's
  file name only), `import_refused`, `export_during_run` and `offline`. It
  is readable from another computer and names no path
  (`tests/test_api_deployment.py::test_the_view_names_no_path`); nothing is
  added to a hub tick (`::test_the_route_adds_nothing_to_the_tick`).
  `GET /deployment/defaults` (folder `~/Downloads` when it exists, else the
  home folder; `mobile_lab_bundle.tar.gz`; the configuration's `kraken_db`),
  `GET /deployment/estimate?engine=&pre_warm=` and
  `GET /deployment/jobs/{job_id}` name this machine's folders and are
  loopback-only (`require_local_deployment_read`,
  `DEPLOYMENT_READ_LOOPBACK_SENTENCE` "Bundle folders and sizes can be read
  only on the machine running Nanometa Live."). The estimate is memoised
  (at most 8, least recently used first) on the data folder's realpath, the
  engine, pre-warm (counted for conda only), the pipeline source text and
  the stamps (path, mtime_ns, size) of the five bundle source folders, the
  project's mappings folder, the conda cache and the Nextflow plugins home;
  a failed estimate is stated and not kept; wired into both reset paths and
  the cache inventory. `/config/folders?mode=bundle` lists folders and
  `.tar.gz`/`.tgz` files only. Measured on 2026-12-10 (macOS arm64, 11
  CPUs, load 2.7 to 3.2) at 129 genomes of 2 MB with three BLAST files
  each: `GET /deployment` 1.26 to 1.29 ms (median of 20) and 1,596 bytes;
  the estimate 2.9 to 3.1 ms cold through the view with an empty plugin
  folder, 18.3 ms cold with this machine's `~/.nextflow/plugins` (254 MB),
  27 to 29 ms as a process's first request (module import included), and
  0.05 ms warm (1.2 to 1.3 ms through the route); budget 200 ms per route
  (`::test_the_routes_answer_within_200_ms`).
- **The Deployment writes take the write guard and answer within the
  request** (`api/deployment_jobs.py`, `DeploymentWrites`). Each answers 202
  `{job}` or 409 `DeploymentRefusal {code, title, detail}` (`invalid`,
  `exists`, `space`, `busy`, `running`, `not_saved` naming the exception's
  type), never 422 or 500. The route checks before any job: folders
  absolute, the export folder existing and writable, the file name a plain
  name ending `.tar.gz` with no separator and no leading dot
  (`bundle_name_accepted`), an existing file (`exists` unless `replace`),
  and for an import a regular
  `.tar.gz`/`.tgz` bundle, a Kraken2 folder, free space at the data folder
  of three times the bundle, and `import_refusal`. One deployment job at a
  time (`busy`, also while another process holds the preparation lock for
  an export or import); a verify ignores another process's lock, since it
  writes nothing. An export's free space at the folder and in the staging
  folder against the estimate, and the container prerequisites
  (`container_prerequisite`, which Dash's `_container_export_preflight`
  calls too, R2), are the job's first phase, not the route's (final review
  I2; the code `prerequisite` was removed). A job outcome names no path
  (`export_written`, `export_not_started`, `EXPORT_NO_SPACE`,
  `EXPORT_PREREQUISITE_MISSING`, `verify_outcome` "Safe to import." / "Importable,
  with N warnings." / "Would not import: N problems.", `import_outcome`
  "Imported." / "Imported with N items to act on." / "Not imported."); the
  detail (`DeploymentDetail`: path and size, warnings, blockers,
  `needs_confirmation`, action items, `stage_links`, the restart note,
  adoption notes, an export's `refusal`) is read through the loopback route and at most 50 are
  kept. Measured (2026-12-10, load 2.7 to 2.8, with the engine replaced by a
  fake): `POST /deployment/export` 1.8 to 1.9 ms, `verify` 1.3 to 1.6 ms,
  `import` 1.4 to 1.6 ms, medians of five; the export route with a Docker
  probe that takes 1.5 s still answers within 200 ms
  (`tests/test_api_deployment_writes.py::test_write_routes_answer_within_200_ms`,
  `::test_the_export_route_answers_at_once_while_docker_is_slow`,
  `::test_every_write_route_takes_the_guard`, `::test_a_lan_peer_changes_nothing`,
  `::test_a_job_outcome_names_no_path`, `::test_the_detail_is_loopback_only`).
- **The Deployment page renders what Python sends**
  (`frontend/src/deployment/`). Export (Dash's Export Bundle card: folder
  with the folder browser, file name, Replace, engine with its platform
  sentence, pre-warm for conda only, image platform for docker and
  singularity only, the estimated size), Verify and Import in one section
  (they share Dash's two fields, bundle and Kraken2 folder; ruling of Task
  9), the bundle mode of the folder browser, and an interrupted import or a
  running export or import stated at the top. Each job's progress, Cancel
  while `cancellable`, outcome and, on this machine, its details; a
  confirmation or a bundle with warnings is a caution, blockers, an
  export's `refusal` (under "Cannot export.") and a failed job danger, an import with action items or a non-`info` adoption
  note a caution. The jobs live in `DeploymentTasksProvider` in the shell,
  with the request the export sent and its Replace offer, so "Export
  Incomplete Bundle" and Replace resend that request after a navigation;
  a job taken up from `GET /jobs` lists its warnings without offering
  them. A verification's outcome names the bundle and the Kraken2 folder it
  read and goes when either field names another ("Safe to import." stood
  beside a bundle never checked until 2026-12-24;
  `frontend/src/deployment/VerifySection.test.tsx`, "the outcome names the
  bundle and folder checked, and goes when either field changes"). An import's end marks the Preparation, Watchlist, Configuration
  and Deployment pages stale (`PAGE_CHANGING_KINDS`,
  `CONFIGURATION_CHANGING_KINDS`); an export's or verify's the Deployment
  page only. Route budget 20 kB gzip, enforced by `npm run size`. Pinned in
  `frontend/src/deployment/*.test.tsx` and `tests/e2e/test_v2_deployment.py`.
- **An acknowledgement is one line in the run's file, and one function writes
  it** (plan 4g; `core/workflow/acknowledgements.py`,
  `viewmodels/acknowledgements.acknowledge`, called by the route and by Dash).
  The file is `<results>/logs/alert_acknowledgements.tsv`: a header and one
  tab-separated line per acknowledgement (time with zone, organism, its two
  taxids, threat level, reads, where it was made). It is appended under an
  exclusive `flock` with an fsync, a line that could not be written whole is
  cut off again, and the answer then says that nothing was recorded, so it is
  never claimed. No name is recorded: the application has no user accounts.
  The folder the request was drawn from must be the one shown now, and more
  reads than the alert has now are refused (`alert_changed`: the page was drawn
  from earlier results in the same folder), so a card of one run is never
  recorded in another's
  (`tests/test_acknowledgements.py::test_a_line_survives_a_restart_and_is_readable_text`,
  `::test_a_line_that_cannot_be_written_is_not_claimed`,
  `::test_two_clicks_at_once_write_one_line`,
  `tests/test_acknowledge_dash.py::test_a_card_of_run_a_is_never_recorded_in_run_b`).
  Archive moves the file with the results (`tests/test_acknowledgements.py::test_archive_moves_the_log`).
- **An acknowledgement changes nothing but its own words.** It is offered for
  the hits behind ACTION REQUIRED only, named by the exact pair (taxid,
  db_taxid), so the three E. coli forks are acknowledged one by one
  (`tests/test_acknowledgements.py::test_fork_entries_sharing_an_ncbi_taxid_keep_their_own`).
  The verdict, its tone, the counts, the order and the cards are the same with
  and without it (`::test_an_acknowledgement_changes_no_verdict`). The card
  states "Acknowledged HH:MM at N reads" and, once more reads have come,
  "; now M" with the button "Acknowledge again"; the line under the banner
  states how many of the alerts are acknowledged. A log that cannot be read is
  stated and never reads as "not acknowledged"
  (`::test_an_unreadable_file_is_stated_never_unacknowledged`). Dismiss, which
  only wrote a log line, was removed from Dash (owner, 2026-12-10).
- **The words are joined when a response is made; the event is published
  outside the tick.** Nothing is added to `tick()`
  (`tests/test_api_acknowledgements.py::test_the_route_adds_nothing_to_the_tick`).
  The log's parse is memoised on its stamp (8 folders, both reset paths).
  `alerts.acknowledged` goes through `hub.publish_acknowledged` in a thread of
  its own, because it may have to wait for a tick, and React then reads the
  verdict, the alerts and an open report again; an open Dash tab follows by
  `acknowledgements-announced`, else by one `os.stat` per tick
  (`::test_an_acknowledgement_is_announced_once`,
  `tests/test_acknowledge_dash.py::test_an_acknowledgement_made_elsewhere_reaches_an_open_tab`).
  Dash's click is written to the request Store in the browser and is the
  server callback's only Input, so a panel render between the click and its
  answer cannot lose it (`::test_the_request_store_is_the_servers_only_input`).
- **The star has one rule for both interfaces** (plan 4g, rulings R25 to R27, R30, R32;
  `viewmodels/organism_watch.set_row_watched`, called by Dash's star and by
  `PUT /organisms/{taxid}/watched`). It carries the state asked for. Every
  entry, on or off, is scored once: the row's own node first, then the
  verdict's name matching; the best one is the row's. If it is on, nothing is
  changed; if it is off, it is switched on, not added again; without one the
  species is added with the threat level and threshold of the entry it is
  related to, or moderate and 10. Switching a species on never lowers the row's alarm: a
  switched-off entry that would alarm less than the one counting the row is
  refused, with the sentence naming both. Switching it off stops its alerts,
  also one that is shown now; the outcome then says so in both interfaces
  (`ALERT_GONE`, ruling R30). A star asks before it switches off an entry
  behind ACTION REQUIRED (`switch_entry_off(confirmed=False)`, ruling R32):
  the outcome is `confirm_alert` with the question, nothing is changed, and
  the same request with `confirmed: true` does it. "Present alert" is
  `AlertPanel.action_hits`, uncapped, of `organism_watch.alerts_now`: the
  verdict's matching over the results and the watchlist as they are at the
  press, not the hub's held panel, which can be one tick older (of two
  entries on one node it named the one just switched off). Where an alert may
  be missing (the folder gone, the results or one report unreadable, the
  verdict failing), an entry of level critical or high is asked about too,
  with a sentence of its own (`UNCHECKED`); a results folder this session
  never saw asks nothing. A moderate alert ends with the notice
  only. `/v2` asks with `organisms/WatchQuestion.tsx`, Dash with
  `app/tabs/watch_confirm.py`; `PUT /watchlist/entries/enabled` asks only
  when the request carries `confirmed` false, which the Watchlist page and
  Disable All do not send
  (`tests/test_api_organisms_watch.py::test_the_star_asks_before_it_ends_a_present_alert`,
  `::test_the_star_asks_when_no_alert_can_be_ruled_out`,
  `::test_a_project_without_a_run_is_not_asked_about`,
  `::test_the_second_organism_of_a_node_is_asked_about_at_once`,
  `::test_the_watchlist_pages_own_switches_do_not_ask`,
  `tests/e2e/test_v2_watch_star.py::test_the_star_of_dash_asks_the_same`).
  A row above species rank that no entry counts is refused and has no star (`watch_ranks`), because the verdict
  reads species rows only. A watched card names its own entry and uses
  `PUT /watchlist/entries/enabled`
  (`tests/test_api_organisms_watch.py::test_a_press_never_lowers_an_alarm`,
  `::test_a_switched_off_entry_is_switched_on_not_added`,
  `::test_a_row_above_species_is_not_watched`,
  `::test_dash_and_the_route_add_the_same_entry`).
- **An on-demand validation is a job of the server** (`api/on_demand.py`,
  `api/on_demand_jobs.py`). `POST /organisms/{taxid}/validate` finds the
  sample in the hub's list and the organism in the sample's Organisms view
  before any file, and where several watched organisms share the row's number
  it needs the card's `entry_id`. The engine runs in the job with the lock's
  token; a cancel of the job and one written for the lock both reach it. The
  outcome names no path, says confirmed only when every result is, and is kept
  for the last 50 jobs (`GET /validation/on-demand/jobs/{job_id}`)
  (`tests/test_api_on_demand.py::test_a_lan_peer_changes_nothing_and_may_read`,
  `::test_a_shared_node_without_the_card_is_refused`,
  `::test_the_job_reports_cancels_and_ends_cancelled`,
  `::test_a_server_shutdown_cancels_it`). In React the dialog lives in
  `ValidationTasksProvider` in the shell, so it survives a navigation.
- **The catalogue never reaches the live run.** Each example is drawn with
  every context of the live shell set to null (`catalogue/fixed.tsx`,
  `SHELL_CONTEXTS`); a new provider in the shell must be added there
  (`frontend/src/catalogue/catalogue.test.tsx`, "hands no example a context of
  the live shell", "reaches nothing live from any button of any example").
- **The Organisms payload has a budget of 140,000 bytes** at 129 watched
  organisms (`PAYLOAD_BUDGET_BYTES` in `tests/test_api_organisms.py`), which
  holds each row's validation and its two flags.
- **An answer to another computer is compressed; one to this machine is not**
  (2026-12-24; `api/compression.py`, `RemoteGZipMiddleware`, added after the
  Dash mount so every route, the React page and Dash alike pass through it).
  Over a field network the bytes are the waiting time; on this machine the
  transfer is free and compressing would only take processor time from the
  pipeline. Measured on the API fixtures at 96 samples (gzip level 5): the
  Organisms page 140.3 -> 11.6 kB, the sample table 38.2 -> 3.7 kB, the
  sample list 16.9 -> 0.8 kB. Below `MINIMUM_BYTES` (1024) nothing is
  compressed, and Starlette leaves `text/event-stream` and already compressed
  types alone, so the event stream is never buffered
  (`tests/test_api_compression.py`).
- **A control that takes the focus away with itself gives it back**
  (2026-12-24; `frontend/src/shell/keepFocus.ts`, `useKeepFocus` in the
  shell, `/v2` only). A control is disabled while its request is unanswered
  and a dialog's buttons go with the dialog, so the browser left the keyboard
  user on the page body, at the top of the page, after Start, Stop, a
  watchlist switch and every dialog. While nothing has the focus, a control
  that was disabled takes it back when it is enabled again, and one that is
  gone hands it to the most recent remembered control still in the page,
  which is the control that opened a dialog; a user who has moved on is left
  where they are. One rule for every page, beside the dialogs' own return of
  the focus (`frontend/src/shell/keepFocus.test.ts`,
  `tests/e2e/test_v2_run_control.py::test_the_keyboard_focus_stays_on_the_run_control`,
  `tests/e2e/test_v2_watchlist.py::test_a_switch_keeps_the_keyboard_focus`).
- **The events of one hub tick cause one read per route** (2026-12-30; `/v2`
  only). `createRefresher` (`api/refresh.ts`) collects the keys of events
  that arrive within `COALESCE_MS` (30 ms, not extended by later events) and
  reads each query once after them; before, one results change at 96 samples
  cost the Dashboard 10 requests for 6 routes, with `/verdict`, `/alerts`,
  `/samples` and `/dashboard/samples` read twice. The read is sent after the
  events, never at the first one: the channel shared with Dash carries the
  bare event type, so an event of a later tick cannot be told from one of
  the same tick. `hello`, `resync`, the first event after a gap and a tab
  made visible are not collected. A test that emits an event waits
  `COALESCE_MS` before it counts requests (`api/connection.test.tsx`, "one
  tick, one read per route";
  `tests/e2e/test_v2_scale.py::test_one_results_change_reads_each_route_once`).
- **The clock belongs to the text that states an age** (2026-12-30;
  `ServerNow`, `components/serverClock.ts`), never to a page. Quality Control
  drew its 96-row table every second: 362 to 407 component renders per
  second while idle against 5 now, and the Organisms age pills 298 against 1
  (`qc/QcPage.clock.test.tsx`, `FreshnessRow.test.tsx`).
- **Layout rules of `/v2`** (2026-12-30; `tests/e2e/test_v2_layout.py`). The
  notices (run, offline, acknowledge, validation, star) are one stack fixed
  over the foot of the window (`.nm-notice-stack`), so none moves the page
  under the pointer (Acknowledge moved the next card 48 px); a new notice
  region goes inside it. Up to 640 px wide the navigation is closed behind
  the top bar's "Pages menu" button (`shell/useNavMenu.ts`). A long sample
  name is never cut at its end: it wraps, or is cut in the middle with the
  whole name in the title (`components/middleCut.ts`). The Sankey label
  rule subtracts the `translate` plotly gives each label (28 of 82 labels
  covered their own node), in `charts/sankeyLabels.ts` and Dash's
  `custom.js`. Dash's script observes the page body, not the plot:
  Dash replaces the placeholder element that first carries the plot's id, and
  an observer on it placed no label on a freshly opened tab
  (`tests/e2e/test_dash_taxonomy_labels.py`). Mantine `Select` options stay in the DOM while closed, so an
  element added per option counts against the Dashboard's budget, which
  measures 2,981 of 3,000 elements at 96 samples with 30 acknowledged cards.
- **A threat level's description says how a detection is treated, nothing
  about the organism** (2026-12-30; `core/config/threat_levels.py`). The
  level "critical" read "select agents and BSL-3+ pathogens" and was shown
  for every organism at that level; the shipped lists give it to organisms
  of BSL 1 to 4. The biosafety level and category are the entry's own
  fields (`tests/test_threat_levels.py`).
- **A date is stated unless it is today's, and the data's time is its files'**
  (2026-12-24; both interfaces). `data_changed_at` and the `ts` of Dash's
  `results-fingerprint` are when the newest result file was written, from the
  walk that found the change (`walk_snapshot.newest`; None without a file).
  They were the time the process first saw the change, so a folder of last
  week read "Updated" just now. A time of another day carries its date
  (`time_text.moment`, `moment()` in `components/format.ts`); the header's
  "Stopped" and "LAST RUN" always do, because an open page is not redrawn at
  midnight (`tests/test_state_hub.py::TestDataChangedAt`,
  `tests/test_time_text.py`).
- **"Pending confirmatory validation" is said only of a run that asked for
  it.** Started without confirmation testing it reads "confirmation testing is
  off" (`confirmation_settings.confirmation_off`: what the run recorded, else
  the configuration;
  `tests/test_verdict_banner_callback.py::test_a_run_without_confirmation_testing_is_not_pending`).
- **Above 12 samples the Organisms page counts the samples by data age** and
  shows the pills on a button (`FRESHNESS_PILLS`): 96 pills pushed the results
  off the screen. `/v2` only.
- **Each sample's alerts are the alert panel's** (2026-12-24; `/v2` only).
  `AlertPanel.by_sample` holds every hit, those behind the card cap included,
  by the samples that carry it; `viewmodels/sample_alerts.py` words the sample
  table's Watched cell and `/samples` carries `alert_count` and `alert_tone`
  for the selector's mark. An organism counts as an alert OF A SAMPLE only
  when that sample alone reaches the entry's threshold; fewer reads read
  "Below threshold: ...". "None" is said only of a sample whose reads were
  counted, reach the low-read floor and were screened; otherwise "--" or "Too
  few reads". Both are joined when the response is made, never in the table's
  memo: a watchlist change moves no epoch, and `verdict.changed` refetches
  both (`tests/test_sample_alerts.py`,
  `tests/test_api_dashboard.py::test_the_table_and_the_sample_list_state_each_samples_alerts`).
- **A new batch sums its own sample's seqkit files, once for all readers**
  (2026-12-24). Each sample's summed row is cached on its own `batch_stats`
  folder (not when a settling file was left out), and `load_seqkit_stats`
  builds under the per-key parse lock. Before, every request of every tab
  summed every file of every sample after any change. Measured at 96
  barcodes of 60 batches (load 4 to 6): the Dashboard's requests after a
  change 1,154 -> 284 ms with one tab and 4,275 -> 560 ms with five
  (`tests/test_seqkit_batch_cache.py`).

Known limits of Phase 1:

- (Closed by plan 4b.) The API reported the last configuration a browser
  tab sent, and two tabs overwrote each other. The configuration service
  (`api/config_service.py`) is now the one configuration; while a run is
  active `effective_config` applies `running_run_config` (a stored
  configuration on the run's results folder keeps its own settings, with
  `RUNNING_RUN_PATH_KEYS` from the launched configuration).
- The loader's freshness check keeps one shared fingerprint. When the hub and
  a Dash tab resolve different results directories (a run is active while a
  tab has other results open), each check advances the loader epoch and polls
  cost more; results stay correct.
- `viewmodels/` imports Dash transitively (through `app/tabs` helpers) until
  Phase 6.
- Measured on 2026-11-26 on one macOS arm64 machine in Chromium,
  visualization mode: seven tabs shared one stream, and a report touched on
  disk reached a tab that did not hold the stream 7.3 s later (Dash's idle
  polling interval is 60 s there). These are measurements on that machine,
  not guarantees.

Building a wheel by hand: `python -m build` with no flag (wheel built from
the sdist in a temporary directory). `--wheel` from a used checkout reuses the
git-ignored `build/lib` and can carry an earlier frontend build's hashed files
(seen three times, 2026-11-26 to 28). Pinned by
`tests/test_wheel_ships_assets.py::TestLeftoverBuildDirectoryIsIgnored` and the
exact-set check under `NANOMETA_REQUIRE_FRONTEND=1`; the release workflow keeps
the flag-less command (`tests/test_ci_workflows.py`).

Known limits of Phase 2 (2026-11-27):

- React covers the shell and the Dashboard's verdict banner, alert panel and
  sample list; the rest was Dash only then (later plans added it).
- The header dot keeps red and green reserved (running blue, error or stop
  amber), unlike Dash. No "preliminary N of M" selector mark (`/samples` has
  no batch-progress field), no Dash fallback "Triggered by: ... (N of M samples)".
- `hello` refetches every query: a first load reads a route up to twice (5
  to 10 requests, macOS arm64, headless Chromium, 2026-11-27).
- Readiness probes start with the server (`docker info`, `nextflow -version`
  every 60 s with no browser open). Two tabs no longer overwrite each
  other's readiness input: the gate submits the service's configuration
  (plan 4b, C12); "Check Everything" still checks the tab's copy.
- `POST`/`PUT`/`OPTIONS` on `/v2` reached the Dash mount without the CSP
  (closed by plan 4a, R9: 405 with the CSP).
- A hub that stalls without dying keeps the stream's heartbeat going, and the
  React page reads no heartbeat payload, so it stays "live" over frozen data
  (the heartbeat's `hub_age_s` is there for a later client state).
- `/run/readiness` does not say which configuration its result describes:
  after a change the previous configuration's result is served as checked
  until the probe for the new one finishes.
- Under MONITORING the alert panel builds the per-sample attribution itself
  (about 100 ms at 96 barcodes on the machine of 2026-11-27, against 2 to
  3 ms under ACTION REQUIRED, where the verdict already built it).
- `/run/readiness` `blocks_start` is what the gate would answer for the
  service's state; Dash's Start read the tab's `readiness-state` copy, which
  followed the service on the tab's polling tick, so they could disagree for
  one interval. Closed by plan 4a (R6): both read the service.

Known limits of Phase 3a (2026-11-28, the Organisms page):

- The DOM budget (3,500 elements) is for the lists closed: 858 measured.
  An open not-detected card costs about 23 elements, so the open list passes
  3,500 at about 134 not-detected entries (computed from the browser test).
- (Closed by plan 4b.) Two tabs overwriting each other's configuration
  moved the version and fired `config.changed` on every tick.
- The read-support, threat-level and sequences-identified explanations are
  in title attributes only, as in Dash (Phase 2 limit M12).
- Export is a plain link: a 409 answered after the page's last update (the
  view changed in between) is saved by the browser as the error body.
- The sample selector and `/samples` still mark a barcode "no output" when
  the manifest lists it as failed, also after a Continue gave it reports;
  the page itself shows the reports.
- Watch, Validate and the on-demand dialog were added in plan 4g. Details, the help card and the operator guide were added in plan 3b.
  Nothing was measured in a browser at 24 or 96 barcodes for this page.

Known limits of Phase 3b (2026-11-29, the Dashboard remainder, the Pathogen
Report and the Reports page):

- Two sample-table builds per epoch: Dash's sample records carry
  `has_output=True` and no unreadable count, the API's the hub's, so the
  memo keys differ (about 136 ms at 96 samples each). Whether a
  manifest-failed sample's label then differs between the two is not
  tested.
- The exported report keeps its own alert computation and appends to the
  engine's history, which no screen reads.
- A taxpasta read failure that is not a change of permissions is remembered
  until a profile of the folder changes (a write moves its mtime).
- DOM headroom at 96 samples with the dialog closed is 152 elements (2,848
  of 3,000, browser test): an always-drawn element per alert card (30) or
  per table row (25) uses it quickly.
- Each `run.status` refetches 3 routes on the Dashboard (`/run/status`,
  `/dashboard`, `/run/notices`); during a run that is up to once per hub
  tick per open tab. The first-load budget is 8 routes, each read once
  (`tests/e2e/test_v2_scale.py`, raised from 6 in Task 12).
- Assembly attempt numbers restart at 1 in each run, so after a real-time
  Continue an earlier run's higher attempt outranks the new run's records
  and its depth is shown (REP-39).
- A card's `report_key` depends on the set of shown cards (the cap of 30),
  not their order: a card can lose its key when a newly shown card lists
  its numbers (no wrong report is opened; the card offers none).
- `samples_for_detection` looks a detection that carries no report taxid
  (`detected_taxid`) up by its NCBI taxid on a map keyed by report taxid,
  whatever the database profile (`resolve_attribution_taxids`). On a
  database whose taxids are not NCBI's that number can be another
  organism's node, and the card would name that organism's samples. Every
  verdict alert carries `detected_taxid` today (Task 5 re-review), so no
  screen is known to reach it; found in the Task 11b review, pre-existing,
  not changed.
- The Reports page goes stale on `results.changed`, `config.changed` and
  `run.status`; `realtime_stats/`, `pipeline_info/` and `multiqc/` are not
  among the hub's watched folders, so a live statistic written mid-run
  waits for the next of those events (a question for the project owner:
  watching them changes the fingerprint walk for every page).
- Refresh is not on the React pages. (Export Results was added in plan 4c,
  Acknowledge and the report dialog's View in Validation in plan 4g; Dismiss
  was removed from Dash.)
- A MultiQC report rewritten by hand after a run ends reaches React only
  on the next `hello`, `config.changed`, a `results.changed` of the watched
  folders or a navigation: `content_stamp` keys the frame, but nothing
  announces the rewrite (`multiqc/` is not watched).
- Nothing was measured in a live run with these pages open, on a field
  laptop, on Linux, or in Firefox or Safari.

Known limits of Phase 3c (2026-11-29, the Quality Control page):

- chopper's counts, NanoPlot's output and the batch snapshots sit outside
  the epoch's watched folders: the per-sample view has no memo and reads
  them on each request, React refetches it on `run.status`, and the table
  memo is not keyed on NanoPlot, so a NanoPlot file rewritten without a
  change of the watched folders shows in the table's Avg. Q score only
  with the next epoch.
- Five Dash callbacks (strip, guidance, the two cards, the heading) and the
  worker each call `gather_qc`, which has no memo: about 30 ms more per
  results change at 96 samples (warm `gather_qc` 6.9 ms for All Samples,
  1.6 ms for one sample, Task 10, load about 32). The strip, the guidance
  and the worker are not tab-gated, so three of the six run whatever tab
  is shown.
- The per-sample request at 1,920 batch snapshots (about 2.7 h of one file
  every 5 s) is 10.8 ms warm, one `stat` per snapshot (Task 6, load 3.2);
  no folder-mtime gate, because an in-place rewrite moves the file's mtime,
  not the folder's.
- `/qc/charts` grows by about 292 bytes per character of sample name (each
  name is sent three times) and passes its 32 kB budget at names of about
  51 characters or more at 96 samples (19,854 bytes at 9 characters).
- A cold Kraken2-only real-time `/qc/charts` build at 96 samples takes
  about 2.5 s in the request thread (2,483 ms fully cold; 394 ms for the
  first request after a hub tick, which warms the aggregate; 59 ms with
  warm loaders; 1.8 ms a memo hit; Task 6, load 3.7 to 3.9).
- The in-suite check of the warm per-sample request is a work bound (no
  parse, at most 125 `os.stat`); the 5 ms wall-clock budget is only
  `scripts/perf/qc_request_time.py --check`, run serially.
- No column filter on the Sample Breakdown; no zoom, pan or image download
  on the charts; Export Plots was added in plan 4c.
- The QC chunk's budget (20 kB gzip JavaScript) was not enforced when
  plan 3c ended (9.15 kB from Vite's build output); `npm run size` enforces
  it since plan 3d.
- `frontend/src/charts/text.ts` imports the not-measured mark from
  `dashboard/words` (the words fence covers `components/` only).
- A per_file sample whose name is contained in another's (S1, S10) is
  dated by the other's newer Kraken2 files, because `freshness_map`
  matches top-level `kraken2/` files by substring; the charts and the
  sample selector's ages are affected (QC-98; strict xfail
  `tests/test_viewmodels_qc_charts.py::test_a_per_file_sample_is_dated_by_its_own_files`).
- When one of a sample's several chopper counts files lacks its summary
  line (a batch still being filtered, or cut off), `_sample_counts`
  (`core/utils/chopper_counts.py`) sums the files that have one, and the
  sum is shown, unqualified, as the sample's raw and kept counts (strip,
  technical lines); the partial sum is only not memoised (final review of
  plan 3c, item 6).
- (Closed 2026-12-15.) A Dash render that dash-renderer discarded could
  leave a tab stale for up to 120 s, pre-existing since `47a7a6d`
  (2026-06-15). The results-driven callbacks kept "this fingerprint was
  rendered" in a process-wide memo (`interval_tick_is_redundant`,
  `mark_rendered`) stamped before the result reached the browser; when
  dash-renderer discarded the answer (a newer request of the same callback
  superseded it), every later interval-only tick with the same fingerprint
  answered 204, until the results changed or the memo's 120 s expiry passed.
  It was seen as the Validation freeze of 2026-08-19, on the Reports tab
  (the Dash MultiQC browser test, Task 11 of plan 3b), on the alert panel
  (final review of plan 4g), and on the first CI runs of PR #104
  (2026-12-14 and 15): a freshly opened tab kept no alert cards for 60 s, a
  reloaded tab's banner kept the layout's STANDBY text, and the Reports tab
  stayed unchanged through three results changes. Every results-driven
  callback now keeps what it put on screen in a Store of its tab, written
  in the response that carries the render, and gates with
  `interval_tick_is_redundant_store`: the verdict banner and the alert
  panel (`dashboard-verdict-rendered-fp`, `dashboard-alert-rendered-fp`),
  the status cache and the two tiles (`dashboard-status-rendered-fp`,
  `dashboard-metrics-rendered-fp`), the Reports tab (`reports-rendered-fp`),
  the eight QC callbacks (`qc-<name>-rendered-fp`,
  `qc_layout.QC_RENDERED_STORES`), the Taxonomy chart
  (`classification-rendered-fp`) and the sample list
  (`samples-rendered-fp`), beside the Organisms, QC statistics, Validation
  and Consensus Stores that background callbacks already had. The memo, its
  TTL and the 2 s process-wide debounce of the alert panel were removed
  (`tests/test_debounce_keeps_tab_news.py::TestAnIntervalTickWithNothingNewIsStillSkipped`,
  one lost-render test per callback; `tests/test_dashboard_metrics_idle_tick.py`).

Known limits of Phase 3d (2026-11-30, the Taxonomy page):

- Every control change is a server round trip (ruling 1): medians of
  169.3 and 172.8 ms from the change to the redrawn chart at 96 samples and
  3,100 species (budget 300 ms; two runs of ten changes at loads 3.3 to
  5.4, an earlier run 155.1 ms at 6.1;
  `tests/e2e/test_v2_taxonomy.py::test_a_control_change_redraws_within_300_ms_at_96`),
  against the spec's 100 ms without a server round trip. A revisited
  setting is served from the query cache. Building the figures in the
  browser is an owner question.
- The uncapped ("All") figures at 3,100 species are about 597 kB (Sankey)
  and 467 kB (Sunburst) per response, about 250 ms to build with warm
  loaders; the uncapped Sunburst holds the browser's main thread for about
  1.1 s while plotly draws it (Sankey about 0.45 s;
  `::test_uncapped_chart_draws_at_96`, which records and does not budget
  them).
- The default payload is 102.7 kB at 96 samples with all 129 watched
  species present (budget 128 kB, ruling T5-a), 12.4 kB without a
  watchlist; 2,576 of 3,000 DOM elements, 2,249 of them inside the figure.
- `LINEAGE_PALETTE` holds a green hue (`#008300`) beside React's rule that
  green marks an earned ALL CLEAR (owner question; the palette is one
  definition and was not changed).
- A watched organism whose rank the selected levels do not draw is not
  marked on the chart in Dash or React; an ancestor's node carries its
  reads unmarked (ruling T8-a, TAX-17;
  `tests/test_viewmodels_taxonomy_view.py::test_a_watched_subspecies_reaches_the_chart`).
  The view's notes state every such organism, decided in Python and shown
  by both interfaces. A watched S1 under levels without S1: "N watched
  subspecies are counted within their species; choose Subspecies Focus to
  mark them." (with "ancestors the chart draws" in place of "their
  species" when the levels draw no species, e.g. Overview). Any other
  rank the levels leave out (S2 and S3, which no choice of levels draws,
  or a species under Overview): "N watched organisms are counted within
  ancestors the chart draws; the selected levels do not include their
  ranks.", with no advice. Each organism is counted in one sentence
  (`::test_a_watched_subspecies_not_drawn_is_stated`,
  `::test_a_watched_serovar_is_stated_under_every_preset`,
  `::test_a_watched_species_under_overview_is_stated`,
  `::test_a_watched_subspecies_under_overview_names_no_species`,
  `::test_watched_subspecies_and_serovars_are_counted_once_each`,
  `tests/test_taxonomy_dual_rendering.py::test_dash_states_a_watched_subspecies_the_levels_do_not_draw`,
  `::test_dash_states_a_watched_serovar_no_level_draws`). An organism in
  a domain the settings exclude is drawn nowhere and not stated. Whether
  to mark the displayed ancestor is owner question 5.
- (Closed 2026-12-15, see "Known limits of Phase 3c".) The Taxonomy chart
  kept what it drew in the process-wide memo, so a lost render, or a raise
  in `main_tab._has_output` after the memo was stamped, left the tab stale
  for up to 120 s; it now keeps it in `classification-rendered-fp`. A raise
  there is still a callback 500, and the next interval tick draws again.
- A 5xx or network failure for new settings drops the placeholder chart,
  and the page shows the error and Retry without the controls.
- The navigation links keep the whole search, so the Taxonomy settings ride
  along in other pages' URLs (ignored there).
- Dash and the API can hold the same figure under two memo keys (the
  sample count's source; a named preset against `custom` with the same
  levels).
- The Export link (plan 4c) saves the standalone chart file; plotly's download button stays.
- During a request for new settings the selects and radios show the
  previous answer's applied values (C6: what the shown chart was drawn
  with), for about 0.2 to 2.5 s, so a select appears to return to its
  previous value until the answer arrives; the checkboxes alone keep the
  requested list while a request is in flight
  (`frontend/src/taxonomy/TaxonomyPage.test.tsx`, "a second checkbox click
  while the first is requested keeps both").
- The uncapped chart during a live run was not measured. Each
  `results.changed` refetches and redraws it, so at 96 samples a main-thread
  stall of about 1.1 s (Sunburst) per hub interval is expected while
  results arrive.

Known limits of Phase 3e (2026-11-30, the Validation page's shared view and
its sequence-matching sub-tab):

- The Genome Coverage and Consensus sub-tabs were Dash only until plan 3f
  (see "Known limits of Phase 3f"); `/validation` sends only BLAST-class
  rows (ruling T4-a), and plan 3f added the coverage routes and corrected
  the minimap2 summary's "both" double row (ruling T2-b, V13).
- The per-read detail reads the run-so-far BLAST file, also from the
  single-batch view, where it says so; a result present only in one batch
  has no per-read detail yet (ruling T4-e; an owner question).
- The per-read table pages on the server (50 rows) with no column sort
  (ruling 3); the results table has no AG Grid column filters (ruling 5).
- The chart draws at most 100 bars, the 100 lowest mean identities (ruling
  T9-b). Dash keeps its own chart (a bar per result), its grouped per-read
  dropdown and its E-value grid: rulings T9-a to T9-c are React only.
- Seven Dash sequence-matching callbacks each rebuild the view from the
  store: about 250 ms of server CPU per store change at 129 x 24.
- An open per-read detail also refetches on every `run.status` (with its
  parse kept, about 2.5 ms at 50,000 reads).
- `/validation` at 129 organisms by 24 samples is about 2.2 MB, about 703
  bytes per result (ruling T4-c); a real run holds a few hundred results.
  React refetches it on every `run.status`, so at that size each open
  Validation tab transfers about 2.2 MB per hub tick that changes the run
  status (the server serves the kept bytes; the transfer is not reduced).
- With all three Advanced sections open the page holds 3,555 elements,
  above the 3,500 budgeted for the table and the per-read detail open
  (ruling T9-d).
- With reference coverage not measured, the per-read confidence weighs
  identity and subject agreement only and can read HIGH, where the same
  reads with a measured narrow coverage read MODERATE (an owner question,
  note question 6).
- At 390 px the main column is about 140 px wide and the 200 px select
  overflows (an app-shell question).

Known limits of Phase 3f (2026-12-01, the Validation page's Genome Coverage
and Consensus sub-tabs):

- Four Dash coverage callbacks (summary, empty state, cards, selector) each
  rebuild the Validation view and the coverage section from the Store:
  about 145, 152, 215 and 157 ms, about 0.67 s of server CPU per Store
  change at 129 x 24 (median of 5, load about 20), and they are not
  tab-gated (gating would need a new Input). A section memo keyed on the
  Store's stamp would remove most of it.
- With the amplicon zoom, Dash's range slider can pan outside the zoomed
  region, where the stretches below the threshold are not marked (they are
  counted within the zoom) and no sentence says so. React has no free zoom
  or range slider (plan 3f ruling 2; owner question 3).
- A card's status uses a 5% genome-breadth floor (with the amplicon
  exemption) while the interpretation uses 80% breadth at 10x for "Good
  coverage", so a Confirmed card can sit beside "Low coverage -
  insufficient data to confirm this species" (owner question 1). The plots
  read the on-demand PAF when the pipeline's is absent; the status's
  genome breadth never reads it (owner question 2).
- The loader's freshness epoch (newest mtime and file count per watched
  folder) misses, within one poll, a removal and an addition with an older
  mtime that keep the count, and an in-place replacement by an older-mtime
  copy (`cp -p`, `rsync -t`); the validation parser reuses its fingerprint
  within an epoch, and every epoch-keyed memo (validation, coverage,
  consensus, taxonomy, QC views) shares this. Folding a sum of mtime_ns
  and sizes into `_get_dir_latest_mtime` would close it; that helper's
  return is pinned by `tests/test_loader_utils.py` and
  `tests/test_fingerprint_saturation.py` and feeds every page's epoch, so
  it is a separate change. The parser's fingerprint folder list repeats the
  read paths rather than deriving them (a legacy `results/minimap2` layout
  is read but not fingerprinted).
- `/validation/coverage` at 129 x 24 is about 1.9 MB and React refetches
  it on every `run.status`; the 16 kept payloads of `memoised_payload` are
  shared by `/validation` and `/validation/coverage`, and their eviction at
  that scale was not measured.
- A partially written PAF is parsed and kept under its version (no
  stability window, as in Dash); the next write is a new version. A PAF
  with no usable alignment reads its own sentence since the final fix wave
  (it read Dash's MAPQ sentence, false at MAPQ 0). When the filter removed
  every alignment to a reference within the size limit and only alignments
  to a longer reference passed it, the detail reads the no-usable sentence,
  not the MAPQ one; finding the cause reads the file a second time when
  nothing was kept. The below-threshold test compares the smoothed depth rounded to
  3 decimals (Dash: unrounded), which matters only for smoothing windows
  above about 2,000 positions (references above about 10 Mbp).
- The coverage CSV writes `coverage_breadth` (per-read query coverage) as
  a percentage, as the BLAST CSV does, and `genome_breadth` as the fraction
  the Store holds, so two breadth columns carry two units.
- A consensus folder that is a link outside the results is still parsed
  for the rows (`collect_consensus_results`, unchanged); only the FASTA is
  confined (V21's scope). The consensus Store carries the results folder
  for the download; a crafted Store could name another folder, but only a
  regular file in its `validation/consensus/`, reached without a link, is
  served.
- Under the heavy load of an unrelated job the frontend suite times out
  in a few files that pass with `--maxWorkers=2`, the whole-catalogue
  vitest tests carry 90 s timeouts (441 entries), and the Taxonomy
  `test_a_control_change_redraws_within_300_ms_at_96` browser budget was
  missed at loads of 8.6 and 14 (324 and 403 ms medians) and met at 7.1 to
  8.4 (297.6 and 293.7 ms); the serial Taxonomy request-time check missed
  its 5 ms in one run of five at load 7.25 (5.13 ms; the others 3.65 to
  4.79 ms).
- (Closed by plan 4g.) After an on-demand re-check the card stated the
  re-check's record while the plots read the pipeline's PAF. A re-check now
  publishes both as the pipeline's files. The fallback to an
  `_ondemand.paf` of an earlier version remains for a pair without a
  pipeline PAF.
- `consensus_helpers.consensus_download` takes the results folder from the
  tab's consensus Store, which the browser holds: a crafted callback POST
  can read a regular file reached without a link at
  `<any folder>/validation/consensus/<name>`. That is narrower than the path
  Dash opened before V21 and like the Reports route's trust, but the
  Reports route's folder is signed and this one is not.
- React only: under the single-batch view the Consensus sub-tab states that
  the consensus covers the run so far (F-4); Dash's consensus tab, under
  the view controls above its sub-tabs, does not say so.
- A sample change drops the coverage, consensus and per-read result keys
  from the URL (F-3); going back in the browser to the previous sample
  therefore shows its default result, not the one chosen before.
- An open coverage detail refetches on every `config.changed` (once per
  configuration change since plan 4b); a query revisited from
  the cache shows its previous plots without a mark while it refetches (as
  on every page).
- Nothing was measured in a live run with these sub-tabs open, at 96
  barcodes, on a field laptop, on Linux, or in Firefox or Safari.

Known limits of Phase 4a (2026-12-02, run control):

- Dash's POST routes take only the same-origin check until Phase 6; a Dash
  page served to a network address (`--host`) reads every page, and its
  changes are refused by C14 (plan 4b, confirmed and extended by the owner
  on 2026-12-03), while the API's writes are loopback-only. Under a
  wildcard bind Dash accepts the machine's own names and any IP
  address; another name (a DNS alias, or a reverse proxy that rewrites
  `Host` or `Origin`) is refused, and only the server log says why.
- (Closed by plan 4b, C10.) `POST /run/start` and Dash's Start both
  launch the configuration service's configuration. The start response
  names the folder it writes to.
- A server restart needs a reload: an open `/v2` page's writes are refused
  with the restart sentence, and jobs of the earlier process are gone
  (`UNKNOWN_JOB`).
- During a start or stop in progress React shows Start, disabled, with the
  server's reason; Dash shows a spinning Stop. A job's notice takes its
  colour from `job.state` (JobView has no level). A run's end is shown by
  the header in React, not by a toast; the orphan pipeline of an earlier
  session is stated at Start, not on opening the page (RUN-46).
- The held-lock refusal's job outcome still names the lock file's path,
  and the orphan refusal the results folder and the Nextflow PID; both
  reach `GET /jobs/{id}`, which a network page can read (the lock's record
  is cut since the final fix wave).
- The decision reads the hub's held status, up to one tick old (Dash's, the
  tab's copy): a press just after a start elsewhere can pass the plan, and
  `start()` then refuses "Backend is already running" as the job's outcome;
  the running configuration is not replaced.
- (Closed by plan 4b, C12.) Two tabs with different configurations made
  the readiness service's fingerprint alternate.
- Deferred from the task reviews: a trailing progress timer is not
  cancelled by an immediate publish (two `job.progress` within 250 ms are
  possible); a worker that dies outside a job's function leaves that job
  queued; `jobs.shutdown()` is not guarded before `hub.stop()` in the
  lifespan; `_folder_in_use` does not catch `FileNotFoundError` when the
  lock is released between the check and the open; a completed
  run with a `completion_note` still reads "has finished. Results are up
  to date."; per-tab coalescing cannot see an identical toast still in
  flight; methods outside the five on `/v2` (TRACE, PROPFIND) reach Dash
  without the CSP; the readiness view and the run controls may disagree
  for one hub tick after a readiness result changes, and agree on the next
  (final review S-M6, left).
- Nothing was measured in a live run with Nextflow, on a field laptop, on
  Linux, or in Firefox or Safari; the browser tests use a fake workflow.

Known limits of Phase 4b (2026-12-03, configuration; note
`docs/audit/react-configuration-phase4b-2026-12-02.md`):

- Writes outside a version: a bundle import (`adopt_import`), the offline
  switch and
  Open Results are service operations without a version check. An Apply,
  Reset or Load while a start is in flight is replaced by `adopt_launch`
  without one (4a R8). Watchlist edits wrote `last-session.yaml` directly
  until plan 4d; they are now operations of the watchlist service, which
  moves no configuration version.
- Dash's POST routes take only the same-origin check; since 2026-12-03
  C14 refuses the changing Dash actions for a page from another computer:
  background jobs at their start (all but the six read-only jobs) and
  main-process callbacks in the callback. Such a page can still run the
  read-only actions (bundle verify, species lookup, branch listing) and
  reads the service's periodic readiness result; "Check Everything" is
  refused for it (and the wizard's steps were, until plan 4f removed the
  wizard). A `/v2` page from another computer cannot verify a bundle
  either: every write route takes the write guard. A main-process callback that
  changes something and is not named in the fence's list of changing
  calls is not checked by the fence.
- React has no Open Results, no Storage Locations and no results folder in
  the header (CFG-29, CFG-31, CFG-32); its folder dialog lists this
  machine's folders only (loopback read). The branch list is the
  registry's (CFG-62); Negative Controls shows no placeholder (CFG-44); the
  auto-detect line describes the applied folder (CFG-42).
- (Closed by plan 4d.) Readiness "Watchlist Files" read the
  configuration service's watchlist block, which never followed a change;
  it now asks the live watchlist, and every watchlist change resubmits
  readiness (ruling F). "Check Everything" still checks the tab's copy of
  the configuration.
- In Dash: an edit made before a tab's first follow answer (one round trip
  after the page loads) is refused once as stale; a change announced during
  the tab's own pending Apply is followed on the next polling tick (up to
  60 s idle); Reset and Load have no pending-state fieldset. (A fresh
  visualization-mode page no longer shows Modified: the genome storage
  field shows the configuration's value, empty when it holds none, CFG-04,
  the owner's answer of 2026-12-03.)
- A preset saved on another machine keeps its `results_dir_override`
  (not an identity key; pre-existing Dash behaviour): the derived folder is
  shown, and a Start on a path that does not exist fails with the
  launcher's error.
- An operation that hangs in disk I/O (a database on a hung mount) holds
  the operation lock: readers and the hub are not delayed, but the next
  Apply, Reset, Load or offline switch waits for it.
- Presets are file stems dated by mtime; an empty or invalid YAML file is
  listed (Load of an empty file gives the defaults with "Successfully
  loaded"; an invalid one is a refusal naming the exception's type). Load
  gives no unsaved-changes warning, as Dash.
- An imported configuration is used after a restart only with `--config
  <home>/config.yaml` (boot never reads `last-session.yaml`); the import's
  message says so.
- A repository-URL pipeline source is kept and stated, and Start refuses it
  (C3 as ruled).
- Nothing was measured with Nextflow, in a live run, on a field laptop, on
  Linux, or in Firefox or Safari.

Known limits of Phase 4c (2026-12-03, Export; note
`docs/audit/react-export-phase4c-2026-12-03.md`):

- Dash's Cancel kills its export worker, which leaves the partly written
  subfolder (D12); only the `/v2` Cancel removes it. A cancel that arrives
  at the last progress report deletes a finished report without saying so,
  and one accepted after it ends the job `done` with no trace of the
  request.
- The download is gone after a restart (the registry is in process; a
  finished report stays on disk, and the dialog states that the outcome of
  an export the server no longer knows is unknown), and a downloaded
  `report.html` keeps links to the pipeline reports and raw files that are
  relative to its folder and work only from the report in that folder (D11).
  After a reload the dialog finds a running export, not one that ended
  while the page was away; that export's report stays in its folder.
- The four QC PNGs arrive as four downloads. Desktop Chrome's
  "download multiple files" prompt for the second to fourth file was not
  verified (Playwright's headless Chromium received all four with no
  grant); the page says the files were handed to the browser, not that they
  were saved (F-M2). WebKit kept only the last of four downloads handed
  over at once; the page hands them over 300 ms apart since 2026-12-15
  (`DOWNLOAD_SPACING_MS`), and the browser test receives all four in
  Chromium, Firefox and WebKit. A Taxonomy 404 sentence (no local plotly.js) is not shown
  through the plain link; the browser shows its own failed download (F-M4).
- The LAN-peer test sets the client address of the ASGI app, as
  `tests/test_write_guard.py` does; no connection from another machine was
  made. The cancel test writes 60,000 small files (about 120 MB, 6 s) and
  asserts that the click came before 75% of them were copied, which could
  fail on a very fast disk.
- `JobView.cancellable` does not gate the Cancel button; a folder typed
  into the dialog outlives it and hides a fresh default; the "Handed to the
  browser to download" line of the QC page stays after the charts change;
  the default folder `<results>/reports` often does not exist, so Browse
  opens on "directory missing". A raw-copy `ENOSPC` while `copytree` makes a
  nested folder is collected as a partial omission, not a destination
  failure; the export usually still fails at the `report.html` write (S-M3).
- The folder browser stacked on the export dialog returns the focus to
  Browse (fixed in the export dialog). The Configuration page's folder
  dialog still returns it to `<body>` when it closes (`FolderDialog` is
  unmounted, so Mantine's return-focus does not run); a fix in
  `FolderDialog` would cover both.
- A report written during a run is allowed and states the interim snapshot
  (as Dash). A missing watchlist id named by the configuration is silent in
  the report (pre-existing; `unresolved_watchlist_ids` is read by the
  readiness check and the startup toast), and the warnings of a run are not
  itemised in the report.
- The run-end report and the CLI do not repeat the report's NOT SCREENED
  note outside it when the screen itself failed or no report was read (the
  report states it).
- `nanometa-report` writes into the folder `--output` names, without a
  subfolder (ruling 5); a second run into the same folder overwrites.
- A source-side `EACCES` in the raw copy is reported as a destination fault
  by the export job's `OSError` clause; a base folder an export created
  stays when the export then fails; the time-throttled cancel check has no
  test; `report_inputs.from_snapshot`
  repeats the keying rule of `main_tab_helpers._entries_from_snapshot`;
  `tests/test_jobs.py` imports `api_routes` from another test module and
  `tests/e2e/test_v2_export.py` imports private helpers from sibling test
  modules.
- Pre-existing and not changed: Dash's taxonomy failure toast interpolates
  `str(e)`; `find_local_plotly_js` would pick a webpack chunk of dash's
  `async-plotlyjs.js` first if present.
- Nothing was measured with Nextflow, in a live run, on a field laptop, on
  Linux, or in Firefox or Safari.

Known limits of Phase 4d (2026-12-04, Watchlist; note
`docs/audit/react-watchlist-phase4d-2026-12-03.md`):

- The upgrade does not read `watchlist_toggle_state.yaml` (no shim): an
  entry switched off before the upgrade is screened again until it is
  switched off once more. The file is left on disk. The release note must
  say so.
- The state file is POSIX only (`fcntl.flock`); Windows is not supported.
  Another instance's change is taken on at this instance's next change, on
  `GET /watchlist*` or on a Dash Watchlist render or follow, not by the
  verdict alone: between those moments an instance can screen with the
  other's older choice. The stamp (mtime_ns, size, inode, ctime_ns) and a
  re-read of a file younger than 2 s cover coarse clocks; the watchlist
  loader's own corpus fingerprint (path, mtime_ns, size) can miss a
  same-size in-place rewrite of a list file within one mtime tick until the
  next change.
- A file that exists but cannot be opened at boot leaves the
  configuration's block in memory and every change refused (`not_saved`)
  until a read succeeds (ruling D); a background worker then reads the
  state file itself and sees an empty watchlist. Entries seeded from a
  `custom_files` file outside the watchlist folders are read once, at
  seeding; later edits to that file are not followed.
- Dash's Disable All asks nothing (ruling K covered `/v2` only); `/v2`'s
  confirmation is offered even when nothing is switched on. Enable All and
  Disable All act on every entry whatever the search (ruling B).
- An opened 129-entry list (`GET /watchlist/lists/{id}/entries`) is about
  132 kB and has no budget; the page draws 25 rows until Show all.
- A running verification is cancellable in `/v2` only, and one at a time
  is enforced for the API only: a Dash Verify can overlap a `/v2` one (the
  per-host failure summary can then mix). A cancel accepted while the
  results are being applied answers 202 and the job ends `done` with the
  results applied. An import is not cancellable in either interface. A
  verification or import started elsewhere after the page opened is not
  taken up (adoption runs when the page opens); a busy refusal then offers
  no Cancel. `GET /jobs` is read again on every job event while the page is
  open.
- A dismissed startup note stays on other open pages and tabs until they
  read the watchlist again (the dismiss moves no version and sends no
  event).
- A change made elsewhere reaches an open Dash Watchlist tab 600 ms after
  its `config.changed`; a change committed while that check is in flight
  waits for the next polling tick (up to 60 s idle), and a change made in
  the tab whose answer takes longer than 600 ms is rendered twice (one
  extra render, never a wrong one). The follow's `refresh_if_changed` can
  wait on the service's operation lock within the 2 s re-read window. The
  tab-state fence scans literals only.
- A GUI bundle import adopts the bundle's watchlist into the session's own
  project; a custom list of the bundle is screened only after a relaunch
  with `--config <home>/config.yaml`, which the import's message states. A
  bundle without a state file leaves the live watchlist unchanged without
  a sentence; a bundle without `config.yaml` restores the state to
  `<home>/watchlist_state.yaml` and the GUI does not adopt it;
  `finalize_import` adopts the watchlist before `adopt_import`, so a
  refused configuration leaves the watchlist changed. An export from a
  project without a state file ships no watchlist and says so only in the
  log. (Closed 2026-12-18: `nanometa-report --config` resolves the project
  as the app does for the same file, `resolve_project_dir`, so it reads
  that project's state file and taxid mappings.)
- Readiness's "Watchlist Active" fallback
  (`readiness_checker._check_watchlist_active`, reached only when neither
  the entries snapshot nor the manager answers) reads the configuration's
  `watchlist` block, which no configuration carries since plan 4d, so it
  reports "No watchlist enabled" whenever it is reached (the under-claiming
  direction). `WatchlistManager.export_config` has no caller in the package.
- (Closed 2026-12-04, below "The taxid mappings are project files".) A
  bundle import restored the taxid mappings to `<home>/mappings`, where a
  launch with `--config <home>/config.yaml` did not look.
- Removing a custom species drops every record that resolves to it (its
  switch-off, edits and verification) unless a switched-ON list holds the
  same organism (then only the custom record goes, Task 5). When a
  switched-off list names that organism, switching the list on later shows
  the list's values and the entry switched on: the safe direction.
- A record whose stable id no longer matches an entry is resolved through
  `resolve_entry_key`, which returns one key; when that key is the other
  entry of a fork pair (same NCBI taxid, another name), `_ref_matches`
  refuses it and the record is not applied, though an entry of the right
  name exists. The record stays in the file and is stated as unresolved;
  its override or switch-off is not applied (the safe direction).
- State-file edge cases (Task 2): `change_state` moves an unreadable file
  aside before it writes, so a write that then fails (`StateWriteError`)
  leaves the unreadable copy moved and the change not made; a read moves an
  invalid file aside and then raises `StateReadError` when `.previous`
  cannot be opened; when the move aside itself fails, the next change
  replaces the unreadable file without keeping it; a YAML representer error
  is not wrapped in `StateWriteError` (the service still answers
  `not_saved`); the failed refresh of `.previous` after a saved change is
  logged and not tested.
- (Closed by plan 4e, F14.) The "In Database" and "Genome/BLAST" columns
  of the `/v2` Watchlist page did not follow a Scan Database, a mapping
  regeneration or a genome download until a reload or a watchlist change;
  the page is now read again when a job of a kind that can change them
  ends and after a `/v2` delete (a delete made elsewhere still does not
  reach it: "Known limits of Phase 4e"). Download as YAML is a plain link, so a 409 answered after the
  page's last update is saved as the file (as the Organisms Export, 3a).
- A custom list switched off whose file could not be deleted answers
  `file_not_removed` under its own title ("Watchlist file not removed"; the
  one 409 after which the watchlist changed and the version moved); the
  list stays in Watchlist Files and can be deleted again.
- Smaller deferred items, each recorded in the plan's ledger: edit field values are not type-checked at the route
  (a list is stored as its text) and the OpenAPI schema documents integers
  for fields that also accept text; an import name with control characters
  is accepted (202) and then fails in the job; an operation that fails
  after its write answers `not_saved` while the file holds the change,
  until the next refresh; `update_entry` edits only the first of several
  custom records of one organism; the search box shows the URL's text rather than
  the applied one, the error view has no Retry, and a stale-edit refusal
  replaces the typed values without listing them; a lookup record stays
  attached after the taxid is edited (Dash the same); the replace offer is
  dropped when Watchlist Files is closed.
- (The Organisms page's star was added by plan 4g, the Preparation actions by
  plan 4e.) (Closed 2026-12-14.) The browser test
  `tests/e2e/test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`
  failed in 2 to 6 of 10 runs, the Dash control one Apply behind. Cause, a
  defect of Dash's form and not of the test: the follow moved the dirty
  baseline (`saved-config-snapshot`) before the form was reloaded, and a
  form-change check that ran in between (each reload sets off a second one
  about a second after the first) compared the form's previous values with
  the new baseline and saved them as a draft, which the reload laid over the
  new configuration. `follow_config_service` now also sets
  `config-form-initialized` when it reloads the form, to
  `{"reloading_from": <the copy the form showed>}`, and that check skips
  only a form that still shows that copy; any other form (the reloaded one,
  an edit) is compared and ends the mark
  (`tests/test_configuration_dual_rendering.py::test_a_check_between_the_follow_and_the_reload_saves_no_draft`);
  15 of 15 runs passed after the fix. A first version set a bare True, which
  the next check consumed whatever it was. The form loader
  (`initialize_form_from_config`) had the same flaw in its own mark, which
  it sets so that the values it writes are not taken for an edit: after an
  Apply the form is loaded again, and an edit typed before the check those
  values set off was answered was checked with the mark still True, kept,
  and not marked Modified. The loader's mark is now
  `{"loaded": <configuration>}` and a check passes over only a form that
  shows it (`reload_mark_after`, `PASSED_OVER`;
  `tests/test_configuration_dual_rendering.py::test_an_edit_typed_before_the_loaders_check_is_marked_modified`,
  2026-12-15). That defect was found by reading the code; it is not what
  failed on CI. The two edit browser tests
  (`test_an_edit_typed_while_a_dash_apply_is_answered_is_kept` and
  `::test_an_edit_typed_after_a_dash_apply_is_kept_when_the_follow_comes_later`)
  read the badge once their callbacks looked settled, and on the CI runner
  the badge's own callback was requested about 380 ms after the check's
  answer, after the test had read it; the Store writes the tests print on
  failure showed the badge drawn at once afterwards. They now wait for the
  badge and read it again after the page settles (`_edit_kept_and_marked`).
- Nothing was measured with Nextflow, in a live run, on a field laptop, on
  Linux, or in Firefox or Safari; the toggle round trip was measured on
  generated data at 129 entries (the audit note).

Known limits of Phase 4e (2026-12-04, Preparation; note
`docs/audit/react-preparation-phase4e-2026-12-04.md`):

- An open Dash tab states a preparation started elsewhere only once a
  records or genome metadata file moves or the tab renders (R16): a long
  single stage that writes neither until it ends (`build_index` alone on a
  large database) is shown as running in Dash only at its end. A Dash
  Start in that window is still refused at once by the lock, with the busy
  sentence.
- The tab's three taxid-mapping Stores follow a change made elsewhere only
  when the records file moved: a profile override or a bundle import made
  in another tab or process does not reach them through the follow gate.
  They are still filled at start-up by the first tab whose tick loads them
  only (the per-tab limit of `startup._taxid_mapping_db_path`, strict
  xfail in `tests/test_process_memos_per_tab.py`), so the genome counts'
  follow of a database switch made elsewhere (F14) reaches the first tab
  to tick and the tabs the gate follows, not every tab at once.
- The same change is followed once per open Dash tab (one
  `after_preparation` and one render each), and twice in the tab whose Dash
  action made it (the action's announcement, then the gate's next tick,
  since only the gate advances the stamps); the mapping Stores are
  rewritten on every move of the records file. Harmless, not free.
- A genome deleted from another tab, Dash or another instance reaches no
  open `/v2` Watchlist page: a delete is answered within its request and no
  server event announces it; the page shows it after a reload, a watchlist
  change or a job's end. A `/v2` delete marks that tab's Watchlist page
  stale itself.
- The files an import could not name are held in the server's memory
  (`GET /preparation/genomes/unrecognised`, R11): a restart forgets them,
  and an archive's staging folder (`<data_dir>/.genome_import_staging/`)
  then stays until the next archive import.
- (Closed by plan 4f: the wizard was removed.) Dash's Deploy Offline
  wizard held the lock for its whole Run All, export step included (R7).
- The Test Download of *E. coli* is in Dash only (D8).
- Dash's Cancel ends its worker process: the stage it interrupted writes no
  record (its previous record stays), and a `kraken2-inspect` the worker
  had started may outlive it; it writes a temporary
  `<db>/.inspect.txt.<random>.tmp` that is never renamed and never swept
  (not tested with a real Cancel).
- Dash's genome statistics card and downloaded list still call
  `get_genome_manager(cache_dir)` and `get_all_genomes()`, which build and
  scan a manager for a folder that has none (a name lookup at NCBI,
  makeblastdb for a genome without a BLAST database), as before the plan;
  only the `/v2` view, its deletes and Dash's Remove All dialog read
  without building. Dash's delete and Remove All act on the shared
  manager's folder, while `/v2` deletes act on the folder the view counts
  (`genome_cache_dir` or the data folder, R9): when the shared manager
  serves another folder, the two interfaces count and delete different
  caches.
- (Closed by plan 4g.) The delete refusal saw an on-demand validation only
  when Dash had started it in this process; it now reads the validation lock.
- A Dash or command-line start between a `/v2` route's busy check and its
  job's take of the lock ends the job `failed` with the busy sentence, not
  a 409. The profile override is not taken under the lock (Dash's was not
  either), so a concurrent mapping generation can write the mappings file
  with the earlier profile. `nanometa-prepare deploy --home <folder>` takes
  the lock under that folder while it writes its records under the
  configuration's project state.
- `/v2`'s Run, Download, Delete and Import controls wait for this page's
  own jobs but stay enabled while another holder (Dash, the command line,
  another tab) runs (a view up to 10 s old could keep them disabled after
  the run ended); the server refuses with the busy sentence. Each
  `job.done` costs one `GET /jobs` of its own while a Preparation or
  Watchlist query is held. Focus is not moved when a job starts or ends:
  Run, Run All, a row's Download and the Imports disable their own button
  on click (and a fetched row leaves the missing list), so a keyboard or
  screen-reader user is left on the page body (as on the Watchlist page;
  final review B-M4).
- Delete All of 129 genomes took 95 to 103 ms (load 16.5 to 17); a cache of
  several hundred genomes would pass the 200 ms budget. A delete groups the
  BLAST files by their last dot, so the volumes of a multi-volume BLAST
  database (`<taxid>.fasta.00.nhr`) are left behind.
- Smaller deferred items, each in the plan's ledger: Dash's Download
  Missing with nothing switched on reads Complete, and Scan Database does
  not announce a partial failure; a cancel racing a stage's start can
  write a `cancelled` record for a stage that did no work, and a single
  stage that finished can end as cancelled; `after_preparation` is skipped
  when the engine raises; the records file is created with mode 0600, and
  `write_record` over an unreadable file drops its other records without a
  sentence; the readiness severity is shown as its enum value,
  upper-cased; the coverage warnings use a name rule (one word is a
  genus) when the taxonomy index is not loaded in the process. (Dash's
  "Validating Entries" dialog that opened by itself: plan 4g found the cause,
  a Store with `data=None` that started the worker at every page load; see
  "No Store starts a worker". Why it once stayed open for more than 60 s is
  not known.) From the final review: the entries snapshot carries no
  `gtdb_taxonomy` (or `taxid_ncbi`, which the entry's `taxid` already
  holds), so the GTDB-lineage kingdom step of a fetch is never reached;
  `build_prep_result` counts skipped stages as completed (each skipped
  record is listed under the banner); the profile override has two
  definitions (Dash's and `/v2`'s, sharing `refresh_live_profile`); a
  genome another process deleted whose FASTA stayed on disk is kept by
  `reload_metadata` (as `has_genome` already reads it present); the unknown
  holder's sentence says "cancel it there"; `background_manager._job_names`
  keeps a few bytes per uncollected job; `GenomeDownloadManager._removed`
  survives a reload until the next save; the single-`set_props` fence does
  not follow helpers; Dash's `get_all_genomes` renders can still build a
  BLAST database for a genome a `/v2` BLAST stage builds at the same moment
  (both rename a complete set made from one FASTA); a new mapping collection
  loaded by any caller (a Dash tab's polling load included) publishes
  `config.changed`, so every open `/v2` page reads again once; the hub's
  mapping signature is the collection's identity and size, as the
  verdict's memo keys it; stale comments at `app/app.py:466-470` and
  `tests/test_sse_dash_bridge.py:157`; the Preparation page parses its
  search twice and navigates with `as never`; test gaps (the `delete_one`
  half of the no-manager test does not assert the shared manager
  unchanged, the browser tests' dialog wait does not assert which dialog,
  a no-op `inspect.txt` unlink in the mutual-refusal test, the genome-list
  payload measured on an empty cache only, only `requests.Session.send`
  blocked in-process).
- Nothing was measured with Nextflow, in a live run, with a real NCBI or
  GTDB download, a real database larger than the test fakes, on a field
  laptop, on Linux, or in Firefox or Safari; the genome fetches,
  `makeblastdb` and `kraken2-inspect` of the browser tests are fakes.

Known limits of Phase 4f (2026-12-10, Deployment; note
`docs/audit/react-deployment-phase4f-2026-12-09.md`):

- Dash's Cancel of an export or import still ends its worker process (D4
  in Dash, until Phase 6): no file is left under the bundle's name, but a
  child process the worker had started (`docker pull`, `apptainer pull`,
  a pre-warm `nextflow run`) can keep running, and a killed import leaves
  its marker, which readiness then states. Only the `/v2` Cancel ends the
  child.
- A child process of the command line runs in its own session
  (`run_child`): Ctrl-C ends it (the `KeyboardInterrupt` kills its
  process group), but closing the terminal (SIGHUP to the CLI) does not;
  ending it there needs a signal handler in the CLI (ruling of Task 2).
- A bundle made before the callback-cache fix (`cdc1082f`) carries
  `cache/run-*` folders, and an import restores them as a stale folder
  under `<home>/cache/` (no shim). The size estimate still counts
  `cache/run-*` (an over-count only).
- Dash checks the import refusal during an analysis at the import gate
  only, in the main process (the worker cannot see the backend): a run
  started between the gate and the worker, or a crafted local POST to the
  worker, is not refused in Dash. The `/v2` job checks again under the
  lock. The command line checks only with `--config`, and an import with
  `--home` elsewhere leaves its marker where the app's readiness does not
  look.
- An import's progress reads "Checking the copied files against the
  bundle..." through the conda relocation, `docker load` and the
  configuration rebase, which can take minutes. A failed configuration
  rebase or a missing `main.nf` clears the marker (the copy completed and
  was checked); only the import's own result states them.
- A busy refusal is titled "Preparation running" also when the
  running job is this server's own verify. A failed import's detail still
  carries its action items, stage links and restart note. A page from
  another computer shows a job's short outcome and no sentence saying that
  the details are readable only on the server's machine.
- The export's space checks are advisory: a free-space reading that
  fails lets the export through, and with no estimate there is no export
  space check. They and the prerequisites run in the job, so a shortfall
  is stated as the job's outcome (up to about 30 s after the click with a
  slow Docker daemon), not as the request's refusal.
- Job details are held in the server's memory (at most 50): after a
  restart an ended job's details are gone, and an import interrupted by
  the restart is stated by its marker only. At shutdown the server cancels
  a running export, verify or import still before its copy and waits at
  most 15 s (`SHUTDOWN_CANCEL_WAIT_S`); an import past its copy is not
  cancellable and is waited for at most 5 s, then dies with the process
  (its marker states it). The bound covers a child that ignores SIGTERM
  (SIGKILL at 10 s). A cancelled job that has not ended after 15 s (a step
  the cancel reaches only between steps, such as copying a large folder
  into the staging area, or the removal of a large staging folder) dies
  with the process and can leave its staging folder and `.partial` file.
  A second Ctrl-C does not shorten the wait: the lifespan waits in the
  event loop's thread.
- Dash adopts an import in `finalize_import`, in the main process, after
  its worker released the lock: a Start or a `/v2` mapping generation in
  that window (about one round trip) runs against the pre-import
  configuration with the new files already on disk. The `/v2` job adopts
  with `lock_held=True` before it releases the lock and has no window.
- `.partial` files left by a killed process (`kill -9`, a power loss) are
  not swept: the destination folder is the operator's.
- The estimate memo stamps a local pipeline checkout's path, not its
  contents. A configuration that cannot be read becomes `{}` in
  `/deployment/defaults` and `/deployment/estimate`, which then size the
  environment's data folder.
- On the page: the engine starts as conda whatever its availability; the
  export confirmation and the Replace offer stay enabled while another of
  the page's jobs runs (the server refuses `busy`); the confirmation's
  controls sit inside a polite live region; `GET /jobs` is read on every
  `job.done` while the Configuration query is held. Verify shares the
  Import section rather than having its own (ruling of Task 9).
- `start` reads the preparation lock record on every `/run/status`
  request and Dash status render (`import_running`; one file read when no
  record exists), not in a hub tick.
- Test gaps: the browser test drives Dash's export under the lock
  through "Export Incomplete Bundle" (the plain Export runs its readiness
  check in a spawned worker the rig cannot patch); no browser test checks
  that Dash's background callbacks still answer after a `/v2` export in a
  full-Dash server (the unit test and the bisection runs of Task 10 do);
  the child test's 2 s bound has about 0.4 s of margin; the shutdown test
  uses a child that ends on SIGTERM, so the 10 s SIGKILL path at shutdown
  is covered by the bound's arithmetic
  (`test_shutdown_waits_long_enough_for_a_child_process_to_be_killed`), not
  by a run.
- Nothing was measured with a real `docker pull`, `apptainer pull` or
  Nextflow pre-warm, with a real Kraken2 database, on the air-gapped rig,
  on a field laptop, on Linux, or in Firefox or Safari; the browser tests'
  Nextflow and Kraken2 are fakes, and the round trip was measured on a
  bundle of about 22 kB (browser) and 20 MB (engine, 129 genomes).

Known limits of Phase 4g (2026-12-10, Acknowledge, on-demand validation, the
star; note `docs/audit/react-validation-acknowledge-phase4g-2026-12-10.md`):

- A validation sees another instance's analysis only through the lock of the
  results folder it validates. Two instances on one data folder, one analysing
  into another results folder, share the launch and work folders and do not see
  each other from the validation's side; the other instance's Start does see
  the validation lock.
- The validation lock is per data folder, the run lock per results folder. Two
  accounts, each with its own data folder, on one shared results folder: a
  Start from the one sees nothing of the other's validation, may archive the
  folder under it, and that validation can then publish the earlier run's
  result into the new run's `validation/`. The other direction is refused.
- The locks are `flock`s on local files: a network volume, or a clock step of
  more than 2 s between taking a lock and reading it (the holder's creation
  time is compared), was not tested. A run lock without `nextflow_created` (an
  earlier version's) still reads a reused process number as the pipeline.
- A run started before 2026-12-10 recorded no hit rate, preset or consensus
  settings; an on-demand check of it uses the present configuration's, and
  the dialog does not say so.
- A star asks nothing about a results folder that was gone before the
  application started (`/v2`) or the page was opened (Dash): it reads as a
  project without a run, as in the verdict.
- The report's and the verdict's clause on failed tasks leaves out the tasks of
  the validation subworkflow, which take no read out of a count
  (`core/export/run_status.split_failed_tasks`, `CONFIRMATION_STAGES`;
  `tests/test_report_generator.py::TestRunStateParity::test_a_failed_confirmation_check_takes_no_read_out_of_a_count`,
  `tests/test_viewmodels_verdict.py::test_a_failed_confirmation_check_loses_no_reads`).
  It still counts a failed assembly task, which takes none out either.
- Watched families never reach the verdict, and watched genera only through
  species whose names contain theirs; *Poliovirus* not where the database
  names the species *Enterovirus coxsackiepol* (owner question 1 of the note;
  the matcher was not changed).
- An acknowledgement records no name and cannot be edited or removed in the
  application. Its times are the server's zone. It reaches another instance's
  Dash tabs by their next polling tick, and its open `/v2` pages only when
  they read the alerts again, because the event is one process's.
- The run-end report is written when the run ends, so it holds only the
  acknowledgements made until then; an export or `nanometa-report` made later
  holds them all. `nanometa-report` pointed at an `analysis_*` subfolder looks
  for the log there, not above it.
- The report's "reads now" can differ from the alert's for a watched genus:
  the report counts the genus row, the alert its species.
- Acknowledge answers "no longer needs action" when the results have no reads
  yet (a run starting or standing by). A start that archives the results and
  fails within one hub tick can let an alert of the archived run be recorded
  in the new, empty folder. When a full disk also refuses the cut-off of a
  half-written line, the sentence "nothing was recorded" is not certain; a
  reader can show a line before its fsync has returned.
- (Closed 2026-12-15, see "Known limits of Phase 3c".) Dash's render memo
  covered the alert panel: the acknowledgement words and a card's new
  validation could stay stale for up to 120 s.
- An unwatched organism's genome under `<genomes>/on_demand/` is in no
  Preparation count, stays after Delete All and travels in a bundle. GTDB's
  answers were tested against recorded shapes, not live.
- (Closed 2026-12-19, owner question 4 of the note.) A grafted node of a
  database whose taxids are NCBI's was recorded as if its number were an NCBI
  taxid, and the preparation then asked NCBI about it: those numbers are
  mostly unassigned there today, and an assigned one is another organism's. A
  starred row is now recorded by its database number on every database
  (`organism_watch._add`, `db_taxid`), because the number is a node of the
  loaded database and nothing more. The entry therefore carries no NCBI taxid,
  its genome is looked up by name, and its own node also keeps it from being
  merged into an entry that carries the same number
  (`tests/test_api_organisms_watch.py::test_a_starred_row_is_recorded_by_its_database_number`).
- A star press can move another row of the same report to the entry it
  switched on (4 pairs found, all needing two names of one organism in one
  report: shipped lists, *Salmonella enterica* and `Salmonella enterica_B`).
  A subspecies starred while its species is off is added with the species'
  level; the species stays off until it is switched on. With the Bioshield and
  the shipped lists on together, *Influenza A virus* (on GTDB also
  `Salmonella enterica_B`) stays at moderate after its star was switched off
  and on: an alarm level lost by two presses. A species starred beside
  *E. coli_E* is alerted under that name.
- Two watched entries on one database node share its result file, and so
  their badge. Under All Samples the Organisms card's badge is the deepest
  sample's and the alert card's the best one's, so they can disagree (seen:
  "Low Match" and "Validated (in 1 of 2 samples)"); the Organisms card does not
  name its sample. "Checked on
  demand" is recorded per organism and method. R18's margin: a pair rewritten
  within 60 s after the aggregate is shown from the aggregate.
- A failed check is found by the pipeline's lost-input marker; a marker that
  could not be written hides it, and the earlier result then reads as the
  check's.
- `/v2`: a validation that was running before a reload is taken up when the
  Organisms page opens; a page from another computer is refused when it
  presses Start Validation, not before. Dash: a page that did not start the
  validation shows no progress line, and when a poll is lost the page says
  that the outcome is not known. An application ended by SIGKILL leaves the
  pipeline running; the lock names its process id.
- Notices stack in the fixed top of `/v2` until they are closed: with an
  acknowledgement, a running validation and a star 325 of 800 px at 1400 px
  wide, 528 of 844 px at 390 px.
- Every watchlist change that an Organisms card shows starts one Organisms
  worker in each open Dash tab, also a hidden one.
- A watchlist job route answers later while an import parses every watchlist
  file in another thread (about 0.1 s alone, more under load).
- Background jobs whose request still carries no value of its own share one
  job between pages that ask the same (`lookup_species`,
  `verify_bundle_worker`, `update_main_results`, `update_qc_stats`,
  `populate_pipeline_branch_options`); each only reads.
- Test gap: the browser test for a page of another computer does not press
  Dash's Cancel (the unit test
  `tests/test_on_demand_dash.py::test_cancel_from_another_machine_is_refused`
  does). The peer's address is set in the test server; no second machine was
  used.
- Nothing was measured with a real nanometanf run, a real Kraken2 database, a
  real genome fetch or a live sequencing run, on a field laptop, on Linux, or
  in Firefox or Safari. The browser tests' Nextflow is a fake that publishes
  files in nanometanf's layout, so whether a real `--validation_only` run ends
  as the fake does is not shown by this plan.

## Testing

**CI runs on `dev`, and did not until 2026-07-29.** The nanometanf nf-test
workflow fired only on pushes to `master` and on pull requests, while all
development happens on `dev`, so no job had run for weeks. The first run after
enabling it failed 20 of 155 tests. Three defects that shipped in that window
were exactly what the suite exists to catch. A suite that does not run is not a
safety net.

**Test fixtures must be tracked, and a guard asserts it.** `.gitignore` carried
a blanket `test_*`, which matches at any depth and silently excluded thirteen
fixtures under `tests/fixtures/validation/`,
`modules/local/validation_cumulative_aggregator/tests/fixtures/` and
`tests/realtime_test_data/`. Every affected test passed locally, where the files
exist, and failed on a fresh clone — which is what CI is. This pattern had
already bitten twice before (`testing*` hid `docs/development/TESTING.md`; two
per-directory whitelists had been added by someone who hit it earlier).
`tests/lib/fixtures_are_tracked.py` now runs in CI before the suite and fails if
any `$projectDir` path an nf-test references is untracked. It also **refuses to
pass when it finds nothing to check** — its first version matched the runner's
`/home/runner/work/...` checkout with an absolute-path skip, reported
"0 fixture paths", and exited 0.

**A test for a guard must state its own precondition.** `conf/test.config` sets
`save_output_fastqs` and `save_reads_assignment` to true, so a test asserting
that validation *refuses* without them could never fire the guard under
`--profile test` — which is what CI runs. It asserted a failure that could not
happen. Set the triggering state explicitly rather than inheriting a default a
profile may override. For the same reason, verify new nf-tests under
`--profile test,conda` locally, not `conda` alone.


```bash
pytest                                              # full suite, parallel (pytest-xdist)
pytest -n 0                                         # serial, for pdb/print debugging
pytest --cov=nanometa_live --cov-report=term-missing   # with the coverage gate
```

The `nanometa` conda env has Dash but neither `pytest-xdist` nor `pytest-cov`,
so run the plain suite there with `-o addopts=""` and the coverage gate from
the `nf-core` env, which has both.

Two environment notes (2026-12-10). `conda run -n nf-core python -m pytest
...` can hang in some environments (seen during plan 4f, with xdist and
without); call the environment's interpreter directly
(`<miniforge>/envs/nf-core/bin/python -m pytest ...`). And
`tests/test_readiness_db_location.py::test_local_database_passes` fails
when `TMPDIR` is under `/Volumes`, because the readiness check reads a
database there as being on a removable volume; run that file with the
default `TMPDIR`. (A `TMPDIR` on an exFAT volume also breaks the bundle
tests that count files, through AppleDouble `._*` sidecars; an APFS volume
does not.)

10934 tests passed on 2026-12-14 (320 skipped by default, 5 strict xfails
recording open findings; coverage was ~77% when last measured,
2026-09-05). The frontend's own suite is
`npm --prefix frontend test` (vitest); the browser tests need `NANOMETA_E2E=1`.

**The browser tests in Firefox and WebKit (2026-12-15).** `NANOMETA_BROWSER`
(`chromium`, the default, `firefox` or `webkit`) chooses the engine
(`tests/e2e/conftest.py`, `browser_name`); CI runs Chromium only. On this
machine (Playwright 1.58: Firefox 146, WebKit 26) the suite passed 192 of
192 in Chromium, 191 in Firefox and 190 in WebKit; the three failures were
intermittent under two workers and passed four times of four alone (the
Dash star dialog in Firefox, a Dash click in the Deployment LAN-peer test
and the `/v2` Add Custom Species form in WebKit). WebKit is Safari's engine,
not Safari. Engine differences the tests now allow for: Playwright makes a
PDF in Chromium only; a `<select>`'s inner text is empty outside Chromium;
WebKit moves Tab between form fields only (Option+Tab reaches links and
buttons, as in Safari by default); only Chromium reports a request that a
report's policy refused in a page of its own, and WebKit hands one to the
route before refusing it, so
`tests/e2e/test_v2_reports.py::test_no_report_request_reaches_another_server`
counts requests at a real second server (none arrive in any engine). Without
a SameSite attribute Firefox stores a cookie as SameSite=None and sends it
with a credentialed request from a report's unique origin; the
application's write cookie is SameSite=Strict and none of the three sends
it. In Dash a click while the row toggles' added-callback request is
unanswered was not sent in WebKit, so the watchlist test's search helper
waits for that answer.

**Linux arm64 (2026-12-15).** CI runs every job on Ubuntu x86_64. In an
Ubuntu 24.04 arm64 container on this machine
(`mcr.microsoft.com/playwright/python:v1.58.0-noble`, Docker Desktop, kernel
6.12 linuxkit; a virtual environment needs the image's `python3.12-venv`,
without which pip installs into the user's site folder and the tests that
start a child Python with a cleared environment fail) the browser suite passed
192 of 192 in Chromium and in Firefox and, after two fixes, the affected pages
in WebKit: the report link of the Export dialog needed `download` (WebKit on
Linux does not save an HTML attachment without it), and the page buttons of
the tables (`.nm-pager`, `.nm-wl-pager`) needed colours of their own (WebKit
drew them white on light grey in the dark scheme). The Python suite passed
10,827 to 10,829 of 10,833; four to six tests failed in each of two runs, all
of one kind: Linux stamps files from a clock that advances once per
millisecond there (400 writes, 7 distinct folder times), so a change made in
the same millisecond as a cached read left the key unchanged: the sample list
and the file mapping (folder mtimes), the batch-progress memo (the same kind of
key) and the taxpasta table (a permission change within the millisecond moved
no ctime), plus `test_integration_data_flow.py::TestSampleDetection::test_resolve_most_recent_analysis_dir`,
where two analysis folders made in one millisecond tied and the listing order
decided. Fixed the same day: those three caches keep the time their read
started and read again when a stamp is not more than 50 ms older than it
(`core/utils/racy_stamps.py`, git's rule for racy index entries), and the
analysis folder of equal mtime with the later name wins. A lookup within
50 ms after a change is not served from the cache; the per-poll benchmark
(`scripts.perf.scaling_bench`, 1 to 96 samples, both layouts) was unchanged
within noise. The watchlist state file's rule (`RACY_WINDOW_NS`, re-read any
file younger than 2 s) was not used: it would bypass these caches for most of
an active run. Fences: `test_sample_handling_modes.py::test_available_samples_sees_a_file_added_in_the_same_clock_tick`,
`test_batch_progress.py::TestProgressMemo::test_a_report_added_in_the_same_clock_tick_is_seen`
and `test_taxpasta_cache.py::test_a_permission_change_in_the_same_clock_tick_is_seen`,
which reproduce the tick on macOS by putting the stamp back. Other caches keyed
on stamps (the loader's report and frame caches) are not covered by this rule;
their files pass a 1 s stability window before they are cached.

**The browser tests on CI (first run 2026-12-14, PR #104).** They run on two
workers (`-n 2`, 45-minute limit; one at a time they passed 30 minutes). A
wall-clock budget goes through `tests/e2e/budgets.check_budget`: it fails by
default and, with `NANOMETA_BUDGETS=report` (set only in the CI jobs), is
a `BudgetMissed` warning, because the budgets describe the machines the
application runs on and a shared runner missed some that this laptop meets.
The watchlist write-route timing test
(`tests/test_api_watchlist.py::test_write_routes_answer_within_200_ms`)
goes through it too: each write fsyncs the state file, and the Python 3.12
job measured 226 ms for an edit that takes 33 to 45 ms here.
A bound that tells two behaviours apart (a refusal at once, a change followed
by its event rather than the idle poll) stays an assertion. The job's skip
check does not count an xfail as a skip. CI resolves the newest dependencies within
`requirements.txt`'s bounds: dash is held below 4.2 and plotly at 6.7 because
newer releases failed the suite (see the comment on each line).
`pytest.ini` enforces a
`fail_under = 76` floor on coverage runs only (the default `pytest` dev loop
does not load coverage); the floor ratchets up as coverage rises — keep it ~1
point below the measured total, never lower it. Also
`filterwarnings = error::DeprecationWarning:nanometa_live` (our own deprecations
fail the build), and the `unit` / `callback` / `integration` markers. CI runs the
suite and the gate on Python 3.11 and 3.12 for every push and PR to `main` /
`dev` (`.github/workflows/tests.yml`). Tests marked `slow` need Nextflow/conda
and are skipped by default.

Synthetic datasets are auto-generated under `/tmp/nanometa_test_datasets/` by
`conftest.py` via `scripts/generate_test_datasets.py`. Mock Kraken2/FASTP
generators live in `core/testing/mock_data_generator.py`;
`generate_test_dataset(dir, scenario=MockDataScenario.PATHOGEN_DETECTED,
num_samples=N)` writes a realistic results tree (`kraken2/`, `fastp/`, `qc/`,
`multiqc/`) that drives populated-data callback/loader tests — back-date the
files (`os.utime` to ~30s ago) so the loaders' file-stability checks pass.

**Callback tests.** Dash callbacks are tested by registering on a throwaway
`Dash` app and extracting the unwrapped function with
`tests/dash_test_utils.get_callback_fn(app, output_id, input_contains=...)`
(walks `app.callback_map`, unwraps `spec["callback"].__wrapped__`); pass
`input_contains` to disambiguate when several callbacks share an output (e.g. the
many `toast-message`/`tabs.active_tab` writers). Invoke the extracted function
directly with realistic store values and assert the returned component structure
+ content, not just `is not None`. **`ctx` gotcha:** `dash_test_utils.ctx_with`
patches `dash.ctx`, which only reaches callbacks that reference `dash.ctx` at call
time; modules that did `from dash import ctx` (main_tab, qc_tab, classification_tab,
dashboard_tab) bind a module-local name, so patch `<module>.ctx` instead. Pure
helpers and module-level guards inside `register_*` are closures — re-register the
app (function-scoped fixture) to reset a once-per-session guard. Background
(`background=True`) callbacks and subprocess managers (`nextflow_manager`,
`on_demand_validator`) are intentionally light on unit coverage — testing them
needs DiskcacheManager/`set_progress`/subprocess harnessing that yields brittle
wiring-only tests; prefer covering the pure helpers they delegate to.

Real test data (paths checked 2026-12-13):
```
Reads (Nanopore, one file per barcode, ~430 MB):
  /Users/andreassjodin/Documents/Work/Projects/2026_eNOVATION-fastq/
  LVS (F. tularensis) bc11/15/17/18, D6300 mock bc14/21, ricin bc12/22/23,
  Turex bc13, negative control bc16. Flat: stage into barcodeNN/ folders
  for by_barcode input.
Kraken2 DB (flextaxd, NCBI backbone with grafted GTDB clades, 8.0 GB hash):
  NAS:   /Volumes/personal_folder/Andreas/work/krakendb/bioshield26.1_8G
  Local: /Users/andreassjodin/nanometa-phase5/db/bioshield26.1_8G
  Run from the local copy: classifying from the SMB share or a USB drive
  pages the memory-mapped hash at random and is very slow.
Small viral pair (fast checks):
  /Users/andreassjodin/Code/kraken2-server/testing/virus-zymo-kraken2
  /Users/andreassjodin/Code/kraken2-server/testing/virus-zymo-kraken.reads.fastq.gz
```
Run folders must be on a local APFS disk: an exFAT volume cannot hold
Nextflow's LevelDB cache, and macOS writes AppleDouble sidecars there.

## Documentation

| Document | Content |
|----------|---------|
| `docs/quickstart-with-nanorunner.md` | End-to-end demo using simulated input |
| `docs/user-guide.md` | Operator usage |
| `docs/OPERATOR_GUIDE.md` | Field deployment |
| `docs/configuration.md` | All config options |
| `docs/developer-guide.md` | Architecture details |
| `docs/api-reference.md` | Parser and loader APIs; HTTP API (v1) |
| `frontend/README.md` | React preview: commands and rules |
| `docs/MIGRATION_GUIDE_V2.md` | v1 to v2 migration |
| `docs/archive/` | Audits, plans, migration notes (not maintained) |
| `docs/decisions/` | Decision records; fence in tests/test_decision_records.py |

## Links

- [nanometanf Pipeline](https://github.com/FOI-Bioinformatics/nanometanf)
- [Dash Documentation](https://dash.plotly.com/)
- [Original Nanometa Live](https://github.com/FOI-Bioinformatics/nanometa_live) — legacy reference
