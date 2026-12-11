# Nanometa Live Operator Guide

For laboratory personnel running analyses from nanopore sequencing data.

## What this tool does

Nanometa Live analyses DNA from your samples and reports:

1. Which organisms are present (bacteria, viruses, etc.)
2. Data quality (whether results are reliable)
3. Whether target pathogens on the active watchlist were detected
4. Recommended next steps for each alert

## Status colors

The dashboard uses three colors throughout:

- Green: quality is acceptable, no issues detected.
- Amber: review recommended; quality is fair but not ideal.
- Red: action required; a critical condition was detected.

For the full list of verdict banner states, the four-zone Dashboard
layout, and per-tab behaviour, see the
[User guide](user-guide.md). This document focuses on operational
decisions: how to interpret what you see and what to do about it.

---

## Quick reference

1. Check the verdict banner color first.
2. If alerts are present, read the top alert card: it states what was detected, why it matters, and what to do.
3. Follow the listed action or click the button in the alert.

Example alert text:

```
CRITICAL: Low quality detected in 3 samples: barcode01 (45%), barcode03 (38%)

-> Check sequencing conditions (temperature, flow cell health, sample quality)

Technical details: Pass rate below 50%
```

---

## Common situations

### Situation 1: Analysis complete, green verdict
Meaning: everything processed, data quality acceptable.

What to do:
1. A self-contained HTML report is written automatically to
   `<results directory>/report/report.html` when the run ends -- it also
   appears on the Reports tab as "Run Report". It can be opened in any
   browser without Nanometa Live running.
2. To export a copy elsewhere (optionally with raw result files), use
   Export Results on the Dashboard.
3. Review results in the Taxonomy tab if needed.
4. Archive or share the report per local protocol.

---

### Situation 2: Amber verdict with "fair quality" warning
Meaning: data is usable but not optimal. Results are likely valid with some uncertainty.

What to do:
1. Click "View QC Report".
2. Check which samples are affected.
3. Review the "Reasons for Removal" section in the QC tab.
4. If pass rate is 60-70%: proceed with caution and note in the report.
5. If pass rate is below 60%: consider re-running affected samples.

---

### Situation 3: Red verdict with "species of interest detected"
Meaning: a target organism on the watchlist was identified.

What to do (immediate):
1. Click "Review Detections".
2. Navigate to the organisms tab.
3. Verify the organism identification (check read counts).
4. Click "Generate Report" for detailed species info.
5. Follow your organisation's reporting protocol.
6. Contact appropriate authorities per local guidelines.
7. Press **Acknowledge** on the alert card to record that it was seen.

Priority: immediate.

#### What Acknowledge does and does not do

- It writes the time, the organism and its number of reads to
  `<results folder>/logs/alert_acknowledgements.tsv`, and the card and the
  exported report state it.
- It does **not** turn the verdict green, hide the card or stop the screening.
  The banner stays ACTION REQUIRED.
- It records no name. Write down who saw the alert as your protocol asks.
- When more reads arrive afterwards, the card says so and offers
  **Acknowledge again**.
- There is no undo.

#### Checking a detection after the run

1. Wait until the analysis has ended.
2. On the **Organisms** page press **Validate** on the organism's card, choose
   the method and press **Start Validation**.
3. To stop it, press **Cancel validation** in the same dialog. Closing the
   dialog does not stop it.
4. A new analysis cannot be started until the validation has ended or has been
   cancelled.

"Partial Match" on a card is not a confirmation. Since December 2026 a card
reads "BLAST Verified" only where the Validation page reads Confirmed (80% of
the reads, 90% identity, 10 reads), so a result that read "Verified" in an
earlier version can read "Partial Match" now.

If a validation fails, the dialog says why, and the details are in
`<results folder>/logs/on_demand_validation_<date>_<time>.log`.

---

### Situation 4: Low yield or insufficient reads
Meaning: not enough genetic material was sequenced.

What to do:
1. Check whether the sequencing run is still active.
2. If active, let it continue and check back in 30 minutes.
3. If complete, verify sample loading was correct.
4. Check the summary tab for total reads.
5. Consider re-running critical samples.

---

### Situation 5: High error count or red system alert
Meaning: technical problem with the analysis.

What to do:
1. Take a screenshot of the error message.
2. Note what you were doing when the error occurred.
3. Click "Help" -> "Report Issue".
4. Contact your bioinformatics support team.
5. Provide screenshot and description.

Priority: urgent if it is blocking your work.

---

## Tab guide

For per-tab descriptions, see the [User guide](user-guide.md#dashboard-tabs).
The most operationally relevant tabs:

- **Dashboard** (default) -- always check first; verdict banner, pathogen
  alerts, sample details accordion.
- **Quality control** -- when a quality alert appears or you want to
  confirm the data is trustworthy.
- **Watchlist** -- to switch between or activate one of the nine built-in
  watchlists or load a custom one.
- **Preparation** -- before running validation on a new organism, or when
  setting up an offline-deployment bundle.
- **Deployment** -- to package this installation for another computer, or to
  install a package received from another computer (see the next section).

---

## Move Nanometa Live to another computer (offline deployment)

Use this to run on an air-gapped or field computer that has no internet
access. You prepare a bundle on a build machine that does have internet,
transfer it, and import it on the field machine.

### What transfers

The bundle (a single `.tar.gz`) contains the reference genomes, BLAST
databases, taxid mappings, taxonomy cache, watchlists, the pipeline source,
and the Nextflow plugins -- optionally also pre-warmed conda environments or
container images. The **Kraken2 database is not included** because of its size;
copy it separately (for example on the same drive).

The taxid mappings and the database index belong to a project: the export
takes them from the build machine's project (`<project>/.nanometa/mappings`)
and the import restores them under `<import folder>/.nanometa/mappings`,
which a launch with `--config <import folder>/config.yaml` reads. An
application that is already running when the bundle is imported copies the
mapping files it does not already hold into its own project. On the command
line, `nanometa-prepare deploy`, `check` and `export` use the same project
as the application does for the same `--config`; `--project <folder>`
names another one.

### Preparing on the command line: `nanometa-prepare deploy`

```bash
nanometa-prepare deploy --config config.yaml --db /data/kraken2_db
nanometa-prepare deploy --config config.yaml --output bundle.tar.gz   # then export a bundle
```

`deploy` runs the same eight preparation stages as the Preparation page
and the Watchlist & Preparation tab (verify the database, build the
taxonomy index, generate the taxid mappings, download the reference
genomes, build their BLAST databases, cache the organism names, check the
tools, check readiness). It skips the index, the mappings and the
organism-name cache when they exist; `--no-skip` redoes them. Genomes are
never fetched again when present. It prints each stage's result (done,
warnings, failed, skipped or cancelled, with the names of genomes that
could not be fetched) and writes it where the application reads it, so the
Preparation page shows the same last results. It exits 1 when the database
could not be verified or the index could not be built, and exports a bundle
with `--output` only after a successful run.

**One preparation at a time per computer.** Every preparation, from
`deploy` or from either interface, and every bundle export and import, takes
the installation's lock file `<data folder>/preparation.lock` (the data
folder is `~/.nanometa` unless the configuration's `data_dir`, the
`NANOMETA_DATA_DIR` environment variable or the application's `--data-dir`
names another; `deploy --home <folder>` takes the lock in that folder). It
is held by the installation, not by a
project, because the genome cache, the BLAST databases and the
organism-name cache are shared by every project. A second preparation is
refused at once, never queued: `deploy` prints a sentence naming where the
running one was started (for example "A preparation started from Dash is
running (Scan Database). Wait for it to finish or cancel it there.") and
exits 1, and the interfaces refuse a start while `deploy` runs, naming the
command line. Wait for the running one to finish, or stop it where it was
started (Ctrl-C for `deploy`). The lock is released when the process ends,
also when it is killed. `--project <folder>` names the project whose
mappings and stage results `deploy` writes; the lock stays the
installation's.

### What does NOT transfer: install these on the field machine while it is online

The bundle does not carry Nanometa Live itself, Nextflow, Java or conda.
Install them on the field machine **before it leaves the network**, from the
environment file that pins every runtime requirement:

```bash
conda env create -f nanometa_live_env.yml      # app deps, Nextflow, Java, BLAST, datasets
conda activate nanometa_live_env
pip install --no-deps "nanometa-live @ git+https://github.com/FOI-Bioinformatics/nanometa_live@<release>"
nextflow -version                               # caches the Nextflow runtime for offline starts
nextflow plugin install nf-schema@3.0.0         # caches the plugin nanometanf pins (see the doctor row)
nanometa-prepare doctor                         # must report no failures
```

`nanometa-prepare doctor` checks Python, Java, Nextflow and its version
floor, the cached Nextflow runtime, the cached nf-schema plugin against the
version the pipeline pins, conda and the container runtimes. Fix anything it
reports while you still have a connection. The plugin row needs a pipeline
checkout to read the pin from: pass `--pipeline <path>` or run
`nextflow pull foi-bioinformatics/nanometanf -r dev` first.

### Before you leave: pre-departure checklist

Do this on the field machine itself, with Wi-Fi off, the day before
departure. A bundle that imports cleanly has not yet proven it can run.

- [ ] `nanometa-prepare doctor` reports no failures.
- [ ] The bundle is imported (`nanometa-prepare import --bundle ... --db ...`)
      and `nanometa-prepare verify --bundle ...` reported no blockers.
- [ ] The Kraken2 database is on the **internal** disk, not a USB drive, and
      the **Database Memory** readiness row is green or amber, not red.
- [ ] The readiness checklist in **Watchlist & Preparation** shows no CRITICAL
      rows; Start Analysis refuses to launch while any remains.
- [ ] **One real run completes air-gapped**: a small FASTQ folder, Start
      Analysis, a verdict banner, an exported report. This is the only step
      that proves the conda environments and containers work on this
      machine. Do not skip it.
- [ ] The watchlist you will use is loaded and its organisms show as
      *detectable* in the database coverage report.
- [ ] Free disk: at least the Kraken2 database size plus 50 GB for a
      multi-barcode run (work directories are not cleaned during a run).
- [ ] The laptop's sleep-on-lid-close is disabled for the run.
- [ ] Contact details for bioinformatics support are filled in below.

### 1. On the build machine -- export

1. Open the **Deployment** tab and use **Export Bundle**.
2. Choose the container engine:
   - **conda** -- smallest bundle, but the field machine must have the **same
     operating system and CPU architecture** as the build machine (for example
     both Linux x86_64, or both macOS arm64). Conda environments are not
     portable across platforms.
   - **docker** or **singularity/apptainer** -- portable across operating
     systems; the bundle carries the container images.
3. Optionally tick **pre-warm conda envs** (conda only). This bakes the
   per-process environments so the field machine does not build them on first
   run; it adds roughly 30 minutes and several GB, and keeps the same-OS/arch
   restriction above.
4. The bundle is written to the chosen folder. It is written under a
   temporary name (`.<name>.<random>.partial`) and given its own name only
   when it is complete, so a file carrying the bundle's name is always a
   finished bundle. An existing file of that name is not replaced unless
   **Replace the existing file** is ticked (`--replace` on the command
   line); a cancelled or failed export leaves the existing file as it was.

The same export, verify and import can be run from the newer interface at
`http://localhost:8050/v2/deployment` (Set-up > Deployment), and from the
command line (`nanometa-prepare export`, `verify`, `import`). There, Cancel
also ends a running `docker pull`, `apptainer pull` or pre-warm run. In the
Dash tab, Cancel ends the worker; a container pull it had started can keep
running until it finishes on its own. An export or import is refused while
a preparation, or another export or import, runs on the computer; the
sentence names where it was started. Only the computer running Nanometa
Live can export, verify or import; a page opened from another computer can
read the Deployment page.

The Deploy Offline wizard was removed (2026-12-09). To prepare and export
in one go, run **Run Preparation** (Run All on the Preparation page, or
`nanometa-prepare deploy --output ...`), then export.

### 2. Transfer

Copy the bundle `.tar.gz` and the Kraken2 database directory to the field
machine (USB drive, etc.). The field machine needs roughly three times the
bundle size in free space for extraction.

### 3. On the field machine -- import

1. Open the **Deployment** tab and use **Import Bundle**.
2. Provide the path to the bundle **and** the path to the Kraken2 database on
   this machine.
3. If the bundle was pre-warmed, run `source activate_offline_envs.sh` from the
   install directory in the shell that launches Nanometa Live.

An import is refused while an analysis is running or starting, or while an
on-demand validation runs (on the command line only when `--config` names
the configuration whose run to check), and Start Analysis is refused while
an import runs. An import can be cancelled while it extracts and checks the
bundle; once it starts copying into this installation it runs to its end.
An import that stops partway (the computer was switched off, the process
was killed) leaves a marker file, and the readiness checklist then shows a
CRITICAL row **Bundle Import** naming the bundle and its start time: import
the bundle again. When the bundle is no longer available, the marker file
`<data folder>/.bundle-import-in-progress.json` can be removed by hand once
you accept that the installation holds a partly copied bundle (the row then
clears); alternatively, setting `NANOMETA_ALLOW_NOT_READY=1` before starting
Nanometa Live overrides the Start gate while the marker stays. Neither makes
the partial copy complete. When the bundle carried the taxonomy index and the taxid
mappings for the configured database, the Preparation stages "Building
taxonomy index" and "Generating taxid mappings" read "Imported from a
bundle built on <date>." instead of "Not run".

Messages you may see on import, and what to do:

- *"Kraken2 database path was not provided"* -- you imported without giving the
  database path. Set `kraken_db` on the Watchlist & Preparation tab (or in
  `config.yaml`) before starting analysis.
- *Platform mismatch* -- the bundle was built on a different OS/architecture.
  With pre-warmed conda envs the import is refused; rebuild the bundle on a
  matching machine, or use docker/singularity mode.
- *"missing main.nf"* -- the bundled pipeline is incomplete or was truncated in
  transfer; re-export and re-transfer.
- *"empty plugins directory"* -- re-export from a machine with the Nextflow
  plugins cached, or the offline run will fail when Nextflow probes the online
  plugin registry.

### 4. After import

Offline mode is enabled automatically. Open the **Watchlist & Preparation**
tab, run the **Readiness** checklist until everything is green, then click
**Start Analysis**.

The imported configuration is the running application's until it stops.
Nanometa Live starts from its defaults, or from the file named with
`--config`, never from the last session, so after a restart start it with
the file the import wrote: `nanometa-live --config <install directory>/config.yaml`.
The import's message names that file.

---

## Tips for effective use

### General
1. Check the Dashboard tab first.
2. Follow alerts in order; they are priority-sorted.
3. Hover for help: most elements have a tooltip.
4. Red rows need immediate attention.
5. Screenshot important findings for records and reports.
6. Leave the dashboard on its default address. It has no login; if it must
   be reached from another computer, ask your IT contact for an
   authenticating proxy rather than starting it with `--host 0.0.0.0`.

### Quality
1. Data quality score above 75: proceed with confidence.
2. Data quality score 60-75: usable for most purposes.
3. Data quality score below 60: review carefully, consider re-running critical samples.
4. Pass rate above 70% is normal; below 60% indicates issues.

### Organism detection
1. High read counts (above 1000 reads): high-confidence identification.
2. Medium read counts (100-1000): likely present; verify if critical.
3. Low read counts (below 100): possible contamination or background.
4. Always cross-check target species in the taxonomy tab.

### When to contact support
- Red system errors that persist.
- Data quality consistently below 50% for known good samples.
- Unexpected organism detections in negative controls.
- Questions about specific organism identifications.
- Help interpreting complex results.

---

## Tuning for high-throughput runs (12-24 barcodes)

The pipeline ships defaults that suit a typical lab workstation
running fewer than 12 simultaneous barcodes. Multiplexed runs at 12,
24, or more barcodes benefit from a few configuration knobs that
trade memory for parallelism and avoid pipeline stalls.

### Pick a host class

| Host class | Cores | RAM | Storage |
|---|---|---|---|
| Field laptop | 4-8 | 16-32 GB | NVMe SSD |
| Lab workstation | 16 | 64 GB | NVMe SSD |
| Beefy workstation | 32 | 128 GB | RAID SSD |
| Server / cluster node | 64+ | 256 GB+ | NVMe / shared FS |

### Recommended config knobs

Add to your `config.yaml` (Nanometa Live forwards these as Nextflow
params). Defaults shown apply when the param is omitted.

| Param | Field laptop | Workstation 16c/64GB | Workstation 32c/128GB | Server 64c+ |
|---|---|---|---|---|
| `kraken2_memory_mapping` | `true` | `true` | `true` | `true` |
| `kraken2_memory_gb` | `12` | `12-32` (DB-dependent) | `32-90` (DB-dependent) | `32-90` |
| `max_classification_forks` | `2` | `4-8` | `8-16` | `16-32` |
| `update_interval_seconds` | `10` (default) | `10` | `10` | `10` |
| `max_cpus` | `4` | `8` | `16` | `32` |

### `kraken2_memory_gb` rule of thumb

Set `kraken2_memory_gb` to **on-disk database size + 4 GB**:

| Database | On disk | `kraken2_memory_gb` |
|---|---|---|
| MiniKraken2 | 8 GB | `12` (default) |
| GTDB Bac120 | ~25 GB | `30` |
| Kraken2 PlusPF | ~70 GB | `74` |
| Kraken2 PlusPFP | ~80 GB | `84` |

With memory-mapping enabled (default), all parallel Kraken2 forks
share the OS page cache rather than each loading their own copy --
so this is per-process headroom, not per-instance RAM.

### `max_classification_forks`

A classifier task's own CPU request is
`max(4, max_cpus / max_classification_forks)`, so raising
`max_classification_forks` only helps once `max_cpus` is large enough that
the request stays above the 4-CPU floor. Achieved concurrency is then the
smaller of two ceilings: the CPU one (`host CPUs / cpus-per-task`) and the
memory one (`available RAM / kraken2_task_memory_gb`, or the full database
size on a retry). Measured on an 11-CPU / 18 GB laptop with
`kraken2_task_memory_gb: 4`: concurrency 2, matching `floor(11 / 4)` --
raising `max_classification_forks` further did not raise it past 2 on that
host, because the CPU floor was already the binding constraint (see
`docs/audit/time-to-first-result-2026-09-06.md`, H5). On a small field host
(4-8 CPUs) the 4-CPU-per-task floor alone limits concurrency to 1-2
regardless of this setting.

If your host OOMs or the dashboard shows long stalls between
Kraken2 batches, lower `max_classification_forks` first; raise it
only when pipeline progress is clearly bottlenecked on Kraken2.
(`max_concurrent_batches` is not a real tuning knob: it is not read by the
launcher and the GUI no longer sends it.)

### When to adjust `update_interval_seconds`

The dashboard refreshes every `update_interval_seconds` seconds while
a run is active (default 10) and backs off to
`idle_update_interval_seconds` (default 60) when nothing is running.
Downstream callbacks are gated on a results fingerprint, so a tick
that finds nothing new is near-zero cost. Raise the active interval
if the dashboard feels sluggish on a slow host (often a sign you
should also tune the knobs above).

### Returning to the previous server

By default the dashboard is served by a server that also pushes status
changes to the browser as they occur. A page opened over plain HTTP at a
network address (for example `http://<machine address>:8050` after
`--host 0.0.0.0`) receives no pushed changes and updates at its polling
interval, because browsers provide the interface that shares one stream
between tabs only over https or on the local machine. If it misbehaves on a particular
machine, set `NANOMETA_SERVER=werkzeug` before starting Nanometa Live (or
use `--debug`) to run the previous server. In that mode the HTTP API is
not available and the dashboard updates only at its polling interval
(`update_interval_seconds` while a run is active, `idle_update_interval_seconds`
otherwise), so a change in the results can take up to one interval to appear.
The browser console may show one error for a request to `/api/v1/events`;
it is harmless. The same server is used automatically, with a warning in the
log, when the packages the new server needs cannot be imported.

### Verifying your tuning

After updating `config.yaml` and restarting Nanometa Live:

1. Open the Dashboard tab. Verdict banner should reach a non-STANDBY
   state within one `update_interval_seconds` cycle once data starts
   landing.
2. Check the Quality Control tab's per-sample table. The visible row
   count should match the actual barcode count without paginating
   (this is the W3-A pagination bump from cycle 18).
3. The Pathogen Alert "+N more" pill should be clickable -- the
   popover lists every triggering sample (W1-B from cycle 18).
4. Open the Nextflow trace report at
   `<results>/pipeline_info/execution_trace_*.txt`. Sustained Kraken2
   tasks should stay within the host's CPU and memory limits.

---

## Training scenarios (practice with mock data)

### Scenario 1: normal run
Goal: get familiar with the interface using good-quality data.

Setup:
```bash
python -m nanometa_live.core.testing.mock_data_generator \
    /tmp/test_data_normal \
    normal \
    3
```

Expected: green verdict, around 80% quality, 5-8 organisms, no critical alerts.

Practice: navigate all tabs, hover tooltips, generate a report.

---

### Scenario 2: quality issues
Goal: recognise and respond to quality problems.

Setup:
```bash
python -m nanometa_live.core.testing.mock_data_generator \
    /tmp/test_data_quality \
    quality_issues \
    5
```

Expected: amber or red verdict, below 65% quality, quality alerts.

Practice: identify affected samples, read the QC report, follow action guidance.

---

### Scenario 3: pathogen detection
Goal: respond to a watchlist pathogen detection.

Setup:
```bash
python -m nanometa_live.core.testing.mock_data_generator \
    /tmp/test_data_pathogen \
    pathogen \
    3
```

Expected: red alert for the species of interest, high-priority action.

Practice: rapid verification, report generation, following local protocol.

---

## Support and resources

### Quick help
- In-app help: click the "?" icon next to any element.
- Tab help: click the "Help" button in each tab.
- Alert guidance: read the "->" recommendation in each alert.

### Contact information
- Bioinformatics support: [Contact details here]
- Emergency pathogen hotline: [Emergency contact here]
- Technical issues: [IT support here]

### Additional resources
- Full documentation: [Link to detailed docs]
- Video tutorials: [Link to training videos]
- FAQ: [Link to common questions]

---

## Operator proficiency checklist

Basic
- [ ] Understand the verdict colors (green/amber/red).
- [ ] Locate and read the alerts panel.
- [ ] Check the data quality score.
- [ ] Navigate between tabs.
- [ ] Hover over elements to see tooltips.

Intermediate
- [ ] Generate and open the exported HTML report.
- [ ] Interpret QC statistics.
- [ ] Identify samples needing attention.
- [ ] Follow action guidance for an alert.
- [ ] Acknowledge an alert and find it in the exported report.
- [ ] Validate an organism after a run, and cancel a validation.
- [ ] Export an organism list from the taxonomy tab.

Advanced
- [ ] Configure species of interest.
- [ ] Interpret Sankey and Sunburst diagrams.
- [ ] Compare results across multiple samples.
- [ ] Troubleshoot quality issues.
- [ ] Rehearse the local pathogen-response protocol.

---

## Storage location

Keep the run directories (results output, data directory, and the
pipeline work directory) on the machine's internal disk. External
drives formatted as exFAT — the common factory format for USB and
SD storage — cannot host Nextflow's cache database, and a run
started there fails at launch with an error similar to
`Can't open cache DB`. On macOS, exFAT volumes also accumulate
`._*` sidecar files next to the data, which can interfere with the
pipeline.

Raw FASTQ input and the Kraken2 database can stay on an external
drive; only the directories the pipeline writes to need a local
filesystem. Copy finished results to external storage after the run
completes.

---

## Network access

By default the dashboard listens only on the local machine
(`127.0.0.1`). Open it in a browser running on the same
machine at `http://localhost:8050`. Other workstations on the
network cannot reach it; this is intentional. The dashboard
has no login.

Two ways to view results from a different workstation:

1. **SSH tunnel** (recommended). On your laptop:
   ```bash
   ssh -N -L 8050:localhost:8050 user@analysis-machine
   ```
   Then open `http://localhost:8050` on your laptop while the
   tunnel is up.

2. **Bind to all interfaces** (only on a trusted network). On
   the analysis machine, restart with:
   ```bash
   nanometa-live --host 0.0.0.0 --port 8050
   ```
   The dashboard is now reachable at
   `http://<machine-ip>:8050` from anywhere on the network.
   Only do this on a network you trust; the dashboard has no
   authentication and exposes pathogen results.

If you are unsure which option is appropriate, ask your IT
team.

---

*Questions? Contact your bioinformatics support team.*
