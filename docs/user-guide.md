# Nanometa Live user guide

## Overview

Nanometa Live is a real-time visualisation dashboard for Oxford Nanopore metagenomic sequencing. It displays taxonomic classification results, quality metrics, and interactive visualisations as a sequencing run progresses.

## Installation

### Prerequisites

- Python 3.11 or higher
- Conda or Mamba (the canonical and supported pipeline profile)
- Nextflow 26.10.8 or newer (the version nanometanf floors at)
- A Kraken2 database
- The nanometanf release named in the README compatibility table

### Install with pip

```bash
# Create virtual environment
python -m venv nanometa_env
source nanometa_env/bin/activate

# Install
pip install "nanometa-live @ git+https://github.com/FOI-Bioinformatics/nanometa_live@0.20.0"
```

### Install with conda

```bash
conda create -n nanometa "python>=3.11"
conda activate nanometa
pip install "nanometa-live @ git+https://github.com/FOI-Bioinformatics/nanometa_live@0.20.0"
```

For a field laptop that will run without a network, build the environment
from `nanometa_live_env.yml` instead: it carries every runtime requirement
plus Nextflow, Java, BLAST and the NCBI datasets CLI, so nothing is fetched
later. The [Operator Guide](OPERATOR_GUIDE.md#what-does-not-transfer-install-these-on-the-field-machine-while-it-is-online)
has the steps and the pre-departure checklist.

### Install from source

```bash
git clone https://github.com/FOI-Bioinformatics/nanometa_live.git
cd nanometa_live
pip install -e .
```

### Network exposure

The dashboard listens on `127.0.0.1` and is reachable only from the machine
it runs on. It has no user accounts or authentication. Starting it with
`--host 0.0.0.0` makes it reachable from the network, and anyone who can
reach the port can start and stop runs, change the configuration and read
results; the application prints a warning when a non-loopback host is
chosen. For a shared laboratory server, place an authenticating reverse
proxy (for example nginx with client certificates or basic authentication)
in front of it and keep the application itself on loopback.

## Quick start

### View existing results

If you already have nanometanf pipeline output:

```bash
nanometa-live --main_dir /path/to/results
```

Open http://localhost:8050 in your browser.

### Run new analysis

To analyse new sequencing data:

```bash
nanometa-live --config my_config.yaml
```

## Input data

### Supported input formats

| Format | Description | Example |
|--------|-------------|---------|
| Barcoded directories | Each barcode in subdirectory | `barcode01/`, `barcode02/` |
| Flat FASTQ | All files in one directory | `*.fastq.gz` |
| nanometanf output | Pre-analyzed results | `kraken2/`, `fastp/` subdirs |

### Barcoded data structure

```
input_directory/
├── barcode01/
│   ├── reads_001.fastq.gz
│   └── reads_002.fastq.gz
├── barcode02/
│   └── reads_001.fastq.gz
└── unclassified/
    └── reads.fastq.gz
```

### Flat directory structure

```
input_directory/
├── sample_001.fastq.gz
├── sample_002.fastq.gz
└── sample_003.fastq.gz
```

## Dashboard tabs

### Dashboard tab

Operator-facing summary view. Four zones, top to bottom:

- **Zone 1 — Clinical verdict banner**. A full-width card whose background color is the answer: green "ALL CLEAR", red "ACTION REQUIRED", amber "MONITORING", blue "SCREENING IN PROGRESS", grey "STANDBY". Shows run state, elapsed time, last-updated timestamp, and (when applicable) a "pending confirmatory validation" qualifier.
- **Zone 2 — Pathogen alert cards** (shown only when alerts exist). Each alert card names the detected organism, read count and abundance, confidence level, and a "DETECTED IN:" row with per-sample chips indicating which samples the pathogen was found in. Chips are colored by severity tier. Samples marked as negative controls appear as flat gray chips with an `(NC)` suffix. Critical and high-risk cards have an **Acknowledge** button; see [Acknowledging an alert](#acknowledging-an-alert).
- **Zone 3 — Supporting metrics** (four cards): Sequences Analyzed, Sample Quality (Excellent / Good / Fair / Poor with Q-score subtitle), Species Detected, Run Time.
- **Zone 4 — Sample Details** (collapsed accordion). Per-sample table with plain-language column names: "Sequences Analyzed", "Sample Quality", "Read Length", "Match Rate".

#### Acknowledging an alert

**Acknowledge**, on a critical or high-risk alert card and in its report,
records that the alert was seen, and at how many reads. The card then states
the time and the reads ("Acknowledged 14:02 at 120 reads"), the line under the
verdict states how many alerts are acknowledged, and every open page of either
interface shows the same.

- It does not change the verdict. ACTION REQUIRED stays red, the card stays
  where it is, and the counts are the same: an acknowledged detection is still
  a detection.
- When more reads of the organism arrive, the card says so ("; now 300") and
  offers **Acknowledge again**.
- The record holds no name, because Nanometa Live has no user accounts. Note
  who acknowledged an alert where your laboratory keeps such records.
- An acknowledgement cannot be changed or removed in the program.
- If the record could not be saved (for example on a full disk), the page says
  so, and the alert stays unacknowledged.

The record is the text file `<results folder>/logs/alert_acknowledgements.tsv`,
one line per acknowledgement, which a spreadsheet can open. The exported report
lists it in its section "Alert acknowledgements", with the reads then and now,
and names the alerts that were not acknowledged. The report written when a run
ends holds what was acknowledged until then; export the report again for later
ones. Moving earlier results aside at Start ("Archive") moves the file with
them.

The earlier **Dismiss** button was removed: it changed nothing on the page.

### Organisms tab

Detected organisms and classification results:

- **Organism cards**: each detected organism with abundance bars and confidence badges
- **Summary card**: total organisms, DNA sequences (cumulative across all batches), classification rate
- **Watchlist matches**: organisms matching active watchlist entries are highlighted
- **Validate**: check one organism against its reference genome after a run;
  see [Validating an organism after a run](#validating-an-organism-after-a-run)
- **Star**: add a species to the watchlist, or switch its entry on or off. An
  added species that belongs to an organism already on the watchlist takes that
  organism's threat level and alert threshold; otherwise it is added as
  moderate with a threshold of 10 reads. Switching a
  species **on** never lowers an alarm: where it would, nothing is changed and a
  message says why. Switching it **off** stops its alerts, also one that is
  shown now. If the organism is one of those behind ACTION REQUIRED, the star
  asks first: it names the organism and its reads, and nothing changes until
  you choose **Switch off** (**Keep watching** leaves everything as it is).
  Afterwards the message says that the alert is no longer raised, and the
  verdict no longer counts the organism. If the results cannot be read, the
  star of an organism with threat level critical or high asks too and says that
  it could not be checked for an alert. A moderate alert ends with the message
  and without a question. A genus or family has a star only when
  it is on the watchlist itself: the star adds a species. To watch a genus or a
  family, use **Add Custom Species** on the Watchlist page; its entry is then
  alerted on its own report row, whose count includes every species below it.
- **Rank filter**: Species, Subspecies, Genus, Family. Subspecies is off by
  default -- see [Subspecies and strains](#subspecies-and-strains)

#### Validating an organism after a run

Confirmation testing checks the watched organisms during a run. **Validate**, on
an organism's card, checks one organism afterwards, for example a species that
was not on the watchlist.

It is offered when confirmation testing is on and the organism has at least
the configured minimum number of reads (10 unless changed), for a species or a
watched organism. The run must have ended, because a validation uses the same
working folder as an analysis.

1. Press **Validate** on the organism's card and choose the method: sequence
   matching (BLAST), read mapping (minimap2) or both.
2. Press **Start Validation**. The organism's reference genome is downloaded
   first if this computer does not have it. In offline mode nothing is
   downloaded, and the dialog says when a genome is missing.
3. The dialog shows the progress. Closing it does not stop the validation; open
   the dialog again to see it or to cancel it.
4. The outcome is stated in the dialog and on the organism's card. The dialog
   of the new interface (`/v2`) links to the result on its Validation page; the
   current interface names the Validation tab to open.

A validation uses the settings the run was made with (identity, hit rate,
E-value, mapping quality), not the present ones of the Configuration tab. Where
the two differ, the dialog names them before you start.

**Cancel validation** stops the check and the pipeline it started; nothing of it
is kept as a result. Only one validation runs at a time on a computer, and Start
Analysis is refused while it runs.

If the dialog says that the run kept no classified reads, the organism cannot
be checked: the reads are kept when confirmation testing is on and the analysis
runs to its end.

#### What "Verified" means on a card

"BLAST Verified" needs at least 80% of the checked reads to match, with at
least 90% mean identity, and at least 10 matching reads. This is the rule of
the Validation page, which calls such a result Confirmed. In earlier versions
the card asked for the 80% only, so **some organisms that read "BLAST Verified"
before now read "Partial Match"**, with the same data. The result did not
change; the card now says what the Validation page says.

### Quality Control tab

Quality control metrics:

- **Stage Strip** at top: horizontal `Raw → Quality-filtered → Classified` with counts, tool subtitles, arrows, and a classification-rate delta beneath. For Chopper pipelines the Raw slot shows a dashed "Not available" placeholder because Chopper has no pre-filter stage.
- **Read Quality** card: Avg Q, Q20, Q30, GC with color-coded thresholds (Q30 green ≥45%, amber 25–44%, red <25%)
- **Read Length** card: N50, average length, total bases
- **Sample Breakdown** table: per-sample filtered reads, classification rate, and average Q score with tool-source tooltips
- **Advanced** sections (accordion): detailed processing charts and technical statistics

### Taxonomy tab

Interactive taxonomic visualizations:
- **Sankey Diagram**: Flow visualization of taxonomic hierarchy
- **Sunburst Chart**: Radial hierarchical view
- Filters for minimum reads, domains, and taxonomy levels
- **Subspecies / strain** is available as a level, and as the "Subspecies
  Focus" preset -- see [Subspecies and strains](#subspecies-and-strains)

### Validation tab

Organism identity verification:
- **BLAST Sub-tab**: Read-centric validation with identity scores, filtering, and statistics
- **Coverage Sub-tab**: Genome-centric minimap2 coverage plots (depth, cumulative, histogram)
- Species selector and mapping quality filters

### Watchlist & Preparation tab

Pathogen monitoring management (watchlist selection and pre-run preparation are
combined in this single tab):
- Browse and activate the 9 built-in watchlists (clinical_pathogens, cdc_bioterrorism, who_priority, foodborne, respiratory, who_drinking_water, nosocomial_eskape, wastewater_surveillance, zoonotic_one_health)
- Upload custom watchlist YAML files
- Toggle individual pathogen entries on/off
- Edit an entry (common name, threat level, safety level, alert threshold,
  notes), add a custom species, remove a custom species you added, and
  verify taxonomy IDs against NCBI and GTDB
- Kraken2 taxid mapping for database compatibility

An entry may name a species, a subspecies, a genus or a family. A species
entry is alerted on its own rows and those below it. An entry above species
rank -- *Adenoviridae*, *Norovirus* -- is alerted on the report row of that
name alone, whose count already includes every species below it; a species
entry is never alerted by the genus row above it, and a genus entry is never
alerted by a species row of another name. This matters where a database names
the species differently from the organism group: *Adenoviridae* holds no
species carrying the family's name, and a database may list a norovirus as
*Norwalk virus*.

The same watchlist can be managed from the newer interface at
`http://localhost:8050/v2/watchlist` (Set-up > Watchlist). Both interfaces
change one watchlist: a change made in one is shown in the other within a
second or two, and the Dashboard verdict follows it at once. There, Disable
All asks for a confirmation that states how many organisms will stop being
screened; the Dash tab's Disable All does not ask. Only the computer running
Nanometa Live can change the watchlist; a page opened from another computer
can read it.

#### What is kept when Nanometa Live restarts

Every watchlist change (lists switched on or off, each entry's switch,
edits, custom species, imported lists and verification results) is saved at
once to the project's watchlist state file,
`<project folder>/.nanometa/watchlist_state.yaml` (the project folder is
`~/nanometa-projects/<configuration file name>`, or `.../default` without a
configuration file, unless `--project` names another),
and is read again at the next start. A change that cannot be saved (a full
or read-only disk) is not made, and the page says why. The file it replaces
is kept beside it as `watchlist_state.yaml.previous`; if the file cannot be
read at start, the previous copy is used and the Watchlist tab and page say
so until you dismiss the note. The first start of a project takes its
watchlist from the configuration file's `watchlist` block; later starts
ignore that block, and a saved configuration no longer carries one.

**After upgrading to this version, check the entries you had switched off.**
Earlier versions kept only each entry's on/off switch, in
`watchlist_toggle_state.yaml`. That file is not read any more (it is left on
disk), so an entry you had switched off is screened again until you switch
it off once more.

A deployment bundle carries the watchlist state file, and importing a
bundle in the running program adopts its watchlist.

### Configuration tab

Analysis settings:
- Input/output directories
- Kraken2 database selection
- Processing mode (batch/real-time)
- Start/stop analysis controls

### Preparation (part of the Watchlist & Preparation tab)

Pre-run setup, in the lower section of the Watchlist & Preparation tab:
- The readiness checklist (Check Everything, and a Fix link on a failed row)
- Run Preparation, which runs the eight preparation stages in order: verify
  the species database, build the taxonomy index, generate the taxid
  mappings, download the reference genomes, build their BLAST databases,
  cache the organism names, check the tools and check readiness
- The database's taxonomy profile, its override and the coverage warnings
- Reference genome downloads for the switched-on watched organisms, their
  BLAST databases, deleting one genome or all of them, and importing genomes
  from a folder or an archive

The same preparation can be run from the newer interface at
`http://localhost:8050/v2/preparation` (Set-up > Preparation), where each
stage has its own Run beside Run All Steps. Both interfaces and
`nanometa-prepare deploy` show the same last result for each stage, also
after a restart: done, done with warnings (for example genomes that could
not be fetched, named in the result), failed, skipped or cancelled, or "Not
run" beside what is on disk. A stage that partly failed never reads as done.

Only one preparation runs at a time on a computer. Starting a second one,
from either interface or the command line, is refused at once with a
sentence naming where the running one was started; wait for it to finish or
cancel it there. In the newer interface Cancel stops a preparation between
items (between stages, genomes, BLAST databases and imported files); genomes
already being fetched finish, no new one starts, and the result states how
many were fetched. A genome or BLAST database that was not finished is never
counted as present.

Genomes and BLAST databases are made for switched-on organisms only; the
taxid mappings are made for every watchlist entry, so an organism switched
on later already has its mapping. Genomes cannot be deleted while an
analysis is running or starting, or while an on-demand validation runs,
whichever interface started it.
Remove All deletes every genome in the cache, also those of organisms that
are not switched on, and its confirmation says how many those are; if the
cache changed after the confirmation was shown, nothing is deleted and the
new count is shown. In offline mode genomes cannot be downloaded: import
them instead, or carry them in the deployment bundle. Only the computer
running Nanometa Live can start, cancel, delete or import; a page opened
from another computer can read the preparation.

### Deployment tab

Packages this installation as a bundle for another computer, checks a
bundle, and installs one (Export Bundle, Verify, Import Bundle). The same
three actions are on the newer interface at
`http://localhost:8050/v2/deployment` (Set-up > Deployment) and on the
command line (`nanometa-prepare export`, `verify`, `import`). Prepare the
machine first (Run Preparation), then export. The Deploy Offline wizard was
removed on 2026-12-09.

A bundle is written under a temporary name and gets its own name only when
it is complete; an existing file of that name is replaced only when you
choose Replace. An export or import is refused while a preparation, or
another export or import, runs on the computer. An import is refused while
an analysis or an on-demand validation runs, and Start Analysis is refused while an import runs. An
import can be cancelled until it starts copying into the installation; one
that stops partway is stated by the readiness row "Bundle Import". The
steps, and what travels in a bundle, are in
[`OPERATOR_GUIDE.md`](OPERATOR_GUIDE.md) ("Move Nanometa Live to another
computer").

### Reports tab

Run-level HTML artifacts, each openable in any browser:
- **Run Report** — the operator summary (verdict, pathogen screening with
  per-organism action guidance, validation, QC), written automatically to
  `<results directory>/report/report.html` when a run completes or is
  stopped (disable with `auto_report: false`)
- MultiQC report, Nextflow execution report / timeline / trace

## Run report after closing the app

The Run Report is fully self-contained (no server or network needed), so the
run's verdict remains viewable after Nanometa Live is closed: open
`<results directory>/report/report.html` directly, or copy that single file
anywhere.

To (re)generate a report later without launching the dashboard:

```bash
nanometa-report --results /path/to/results
```

By default the pathogen screen uses the watchlists recorded by the run in
`.nanometa.run.json`; override with `--watchlist <ids>` or force an
unscreened report with `--watchlist none`. If the watchlist cannot be
loaded, the report is still written, reads NOT SCREENED with the reason, and
the command exits with status 1. The Dashboard's Export Results button
produces the same report in a new subfolder
(`nanometa_report_<date>_<time>`) of a directory of your choice, so an
earlier export is never overwritten, optionally bundling raw result files.

## Subspecies and strains

Some Kraken2 databases resolve below species. A flextaxd field build, for
example, splits *Francisella tularensis* into four subspecies:

| Rank | Organism | Reads |
|------|----------|-------|
| S  | *Francisella tularensis* | 9,602 |
| S1 | *F. t.* holarctica | 6,184 |
| S1 | *F. t.* novicida | 6 |
| S1 | *F. t.* tularensis | 4 |
| S1 | *F. t.* mediasiatica | 2 |

The distinction can matter clinically -- subspecies *tularensis* (Type A) is
markedly more virulent than *holarctica* (Type B), which is the lineage the
LVS vaccine strain derives from.

### Where subspecies appear

| Where | How to see them |
|-------|-----------------|
| Dashboard verdict and alerts | Automatic, if a watchlist entry names the subspecies |
| Organisms tab | Tick **Subspecies** in the rank filter, then Apply Filters |
| Taxonomy tab | Add **Subspecies / strain** to the levels, or pick the **Subspecies Focus** preset |
| Exported report | Automatic -- a separate "Subspecies and strains" table per sample |

### Why they are off by default

A species row's read count **already includes its subspecies**. In the table
above, 9,602 is not 9,602 *plus* the four rows beneath it: 3,406 reads were
assigned at species level and 6,196 to the subspecies, and 3,406 + 6,196 =
9,602.

So switching subspecies on does not add organisms to a list -- it splits rows
that are already there. In the Sankey that is exactly right, and you see the
flow divide. In a flat list it is easy to misread as two separate findings,
which is why you have to ask for it.

For the same reason the exported report keeps subspecies in their **own**
table rather than mixing them into the organism ranking. Ranking a species
against its own children invites adding percentages that already contain each
other.

### Watching a subspecies

Add the subspecies to a watchlist by name (`Francisella tularensis
tularensis`) or by its taxid in the database. It is then screened like any
other entry and can raise the verdict banner on its own.

Set its `alert_threshold` deliberately. Subspecies counts are a subset of the
species count and are often much smaller -- Type A above has 4 reads where the
species has 9,602 -- so a threshold copied from the parent species may never
trigger.

## Processing modes

### Batch mode

Processes all existing FASTQ files once:

1. Set Processing Mode to "Batch"
2. Select your input directory
3. Click "Start Analysis"
4. Results appear after pipeline completes

Best for: Completed sequencing runs, re-analysis

#### What you see, and when

A batch run over existing reads splits every sample into growing chunks
rather than classifying one barcode's full read set before starting the
next. Every barcode gets a preliminary result once the first, smallest
chunk of every barcode has classified — by default that is one file per
barcode. The header counts the barcodes in each state, for example
`Barcodes: 3 complete, 8 in progress, 1 pending of 12`, and
`Barcodes: 12 of 12 complete` once the run has finished. A barcode with more
chunks to come is marked "preliminary" in the sample selector, and the verdict
subtitle names how many are still classifying. The final result, once every
chunk of every barcode has classified, is the same as an unchunked run.

Chunking is on by default and is switched off by "Chunked batch
classification" in the Configuration tab's Analysis Options (config key
`batch_chunking`). Leave it on for MinKNOW-sized files, roughly 4000 reads
each. On very small files the extra tasks cost more than the whole-sample
wait they avoid, so chunking widens the spread between barcodes without
shortening the wait for the first result. The switch applies to batch mode
only; a real-time run classifies each arriving file as its own batch.

### Real-time mode

Continuously monitors for new files:

1. Set Processing Mode to "Real-time"
2. Point to your sequencing output directory
3. Click "Start Analysis"
4. Results update as new data arrives

Best for: Active sequencing runs, live monitoring

Pre-existing files are interleaved across barcodes and classified per file,
so the same "spread the first look across every barcode" behavior applies
here without a separate setting.

## Sample handling

### By barcode

Use when your data is in barcode subdirectories:
- Automatically detects `barcode01/`, `barcode02/`, etc.
- Each subdirectory becomes a separate sample
- Use sample selector to view individual barcodes

### Single sample

Use when all files belong to one sample:
- All FASTQ files merged for analysis
- Enter a sample name in the configuration
- Good for non-multiplexed runs

### Per file

Use when each file is a separate sample:
- Sample names derived from filenames
- Each file processed independently
- Useful for plate-based experiments

## Assembly

Assembly is optional and off by default. Switch it on in Configuration under
Processing Settings, and choose what to assemble: the whole sample, a detected
watchlist organism, or both.

In a live run you do not have to pick a moment to assemble. The sample's reads
accumulate and the assembly is re-attempted as they grow, with a final attempt
when the session ends, so it happens once there is enough sequence to be worth
it.

**What you will usually see is a decline, and that is the feature working.**
Assembling a genome needs deep sequencing of that organism — roughly 30 times
its length. A metagenomic sample spreads its reads across everything present,
so a single organism often reaches a small fraction of that. Rather than
publish contigs that would look like a genome, the run measures what is
available and reports it:

> barcode06, taxid 4007169 — insufficient depth
> 0.43 Mb assigned; 0.23x of a 1.87 Mb reference. 30x is needed for a usable
> draft, about 56 Mb more.

The bar beside each target shows how far along you are. If the organism
matters, keep sequencing: the figure tells you how much more is needed.

The Reports tab distinguishes five states, so an empty panel never means
"something went wrong silently":

| What you see | What it means |
|---|---|
| Assembly not enabled | The switch is off |
| Not enough sequence to assemble | Measured and declined, with the reason per target |
| Assembly is enabled; no results yet | Running |
| Assembly failed | A task died; the run continued without it |
| Contig statistics | An assembly was produced |

When contigs are produced, read the **median depth** tile first. Below about
10x the panel says outright that the contigs are fragments rather than a
genome, whatever the contig count and N50 suggest.

If you want the fragments anyway — to see what is there rather than to report
a result — switch on "Assemble below the floor anyway". Everything produced
that way is labelled as a low-depth draft.

## Status indicators

### Header status

- **Status light**: Green (running), Gray (idle), Red (error)
- **Timer**: Countdown to next data refresh
- **Elapsed time**: Time since analysis started
- **Current stage**: Active pipeline process

### Pipeline progress

When analysis is running:
- Stage name (Chopper, Kraken2, SeqKit, etc.)
- Process counts (completed/total)
- Batch number (in real-time mode)

### Dashboard verdict states

The Dashboard verdict banner color is the primary signal:

| State | Color | Meaning |
|-------|-------|---------|
| ALL CLEAR | Green | Watched pathogens were screened at adequate depth and none was found. The subtitle states how many organisms were screened and over how many reads |
| ACTION REQUIRED | Red | A critical or high-risk watched pathogen was detected — follow your safety protocol |
| MONITORING | Amber | Only moderate-risk watched species detected |
| INSUFFICIENT READS | Amber | Screening ran, but over too few reads for the result to mean anything. **This is not a negative result** — see below |
| NOT SCREENED | Amber | No watchlist was active, so nothing was checked. **This is not a negative result** |
| SCREENING IN PROGRESS | Blue | Run is active; first batch not yet processed |
| STANDBY | Grey | No run active |

### The two states that are not "all clear"

`INSUFFICIENT READS` and `NOT SCREENED` both mean the same thing in practice:
**no screening result was produced.** They are deliberately distinct from ALL
CLEAR, and deliberately not green, because an absence of detections is only
meaningful when there was something to detect it in.

- **NOT SCREENED** — no watchlist was active. Enable pathogens on the
  *Watchlist & Preparation* tab and the screen will run against the existing
  results; the pipeline does not need re-running.
- **INSUFFICIENT READS** — a watchlist was active, but too few reads survived
  QC. The banner states the actual depth, and when the sample is shallower than
  the highest alert threshold in your watchlist it says so: at that depth the
  organism could not have been called even if every read were it. Check the
  Quality Control tab for why so few reads passed.

The threshold is 10 reads, matching `min_reads_for_validation`: if a detection
needs that many reads to be worth confirming, an absence measured over fewer is
not worth reporting as clear.

Note the banner covers **all samples together**. An individual sample that
produced no output is flagged in the sample selector with a "no data" badge
rather than in the banner, because the banner's job is to catch a detection in
any sample, including one you are not currently looking at.

## Configuration file

Save your settings for reuse:

```yaml
analysis_name: "My Analysis"
nanopore_output_directory: "/data/sequencing/run_001"
results_output_directory: "/data/results/run_001"
kraken_db: "/databases/kraken2_standard"

processing_mode: "realtime"
sample_handling: "by_barcode"
update_interval_seconds: 30

pipeline_profile: "conda"
blast_validation: false

# Watchlists are managed via the watchlist tab in the GUI and kept in the
# project's .nanometa/watchlist_state.yaml, not in this file
# 9 built-in watchlists: clinical_pathogens, cdc_bioterrorism, who_priority,
# foodborne, respiratory, who_drinking_water, nosocomial_eskape,
# wastewater_surveillance, zoonotic_one_health
```

## Tips

### Performance

- Use a fast SSD for the Kraken2 database
- Enable `kraken_memory_mapping` for large databases
- Adjust `update_interval_seconds` based on your needs (30-60s typical)

### Troubleshooting

**No samples detected:**
- Check that your directory structure matches the selected sample handling mode
- Verify FASTQ files have `.fastq` or `.fastq.gz` extension

**Visualizations not updating:**
- Ensure the backend is running (check status indicator)
- Verify the results directory contains expected output files

**Pipeline errors:**
- Verify the conda environment is activated and `nextflow -version` reports 26.10.8 or newer
- Verify Kraken2 database path is correct
- Review Nextflow logs in the results directory

## Next steps

- [Configuration reference](configuration.md) -- all available options
- [Operator guide](OPERATOR_GUIDE.md) -- field-deployment reference and decision trees
- [Developer guide](developer-guide.md) -- extending Nanometa Live
