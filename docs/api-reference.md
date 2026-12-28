# API Reference

Reference documentation for Nanometa Live's Python APIs.

## Data Loaders

The loader package has no re-export hub; import each symbol directly from the
leaf module that owns it: `classification_loaders` (Kraken2),
`qc_loaders` (fastp/seqkit), `validation_loaders` (BLAST/minimap2),
`canonical_loaders`, and the shared `loader_utils` (caching, file-stability).

#### `load_kraken_data(main_dir, sample=None)`

Load Kraken2 classification results (in `classification_loaders.py`).

```python
from nanometa_live.core.utils.classification_loaders import load_kraken_data

# Load all samples aggregated
df = load_kraken_data("/path/to/results", sample="All Samples")

# Load specific sample
df = load_kraken_data("/path/to/results", sample="barcode01")
```

**Parameters:**
- `main_dir` (str): Path to pipeline output directory
- `sample` (str, optional): Sample name or "All Samples" for aggregation

**Returns:**
- `pd.DataFrame`: DataFrame with columns `[%, cumul_reads, reads, rank, taxid, name]`

**File Priority:**
1. `*.cumulative.kraken2.report.txt` (real-time mode)
2. `*.kraken2.report.txt` (standard)

---

#### `load_fastp_data(main_dir, sample=None)`

Load FASTP quality filtering statistics (in `qc_loaders.py`).

```python
from nanometa_live.core.utils.qc_loaders import load_fastp_data

stats = load_fastp_data("/path/to/results", sample="barcode01")
```

**Parameters:**
- `main_dir` (str): Path to pipeline output directory
- `sample` (str, optional): Sample name or None for all

**Returns:**
- `dict`: FASTP statistics including reads, bases, quality scores

---

## Sample Detection

### `nanometa_live.core.utils.sample_detector`

Uses manifest-based detection (reads a pipeline manifest file if present) with
glob-based fallback for backward compatibility.

#### `get_available_samples(main_dir)`

Detect available samples from output files.

```python
from nanometa_live.core.utils.sample_detector import get_available_samples

samples = get_available_samples("/path/to/results")
# Returns: ["All Samples", "barcode01", "barcode02", ...]
```

**Parameters:**
- `main_dir` (str): Path to pipeline output directory

**Returns:**
- `list[str]`: List of sample names, always starts with "All Samples"

---

#### `get_sample_file_mapping(main_dir)`

Get mapping of samples to their output files.

```python
from nanometa_live.core.utils.sample_detector import get_sample_file_mapping

mapping = get_sample_file_mapping("/path/to/results")
# Returns: {
#     "barcode01": {
#         "kraken2": ["/path/to/kraken2/barcode01.kraken2.report.txt"],
#         "fastp": ["/path/to/fastp/barcode01.fastp.json"]
#     },
#     ...
# }
```

---

#### `resolve_analysis_directory(main_dir)`

Resolve the actual analysis directory (handles timestamped subdirs).

```python
from nanometa_live.core.utils.sample_detector import resolve_analysis_directory

resolved = resolve_analysis_directory("/path/to/results")
# If results/analysis_20251212_123456/ exists, returns that path
# Otherwise returns the original path
```

---

## Parameter Mapping

### `nanometa_live.core.config.parameter_mapping`

#### `detect_input_mode(input_dir)`

Detect the type of input directory structure.

```python
from nanometa_live.core.config.parameter_mapping import detect_input_mode

mode = detect_input_mode("/path/to/fastq")
# Returns: "barcode" or "batch"
```

---

#### `generate_samplesheet(input_dir, output_path, sample_handling, sample_name=None)`

Generate a samplesheet CSV for the pipeline.

```python
from nanometa_live.core.config.parameter_mapping import generate_samplesheet

generate_samplesheet(
    input_dir="/path/to/fastq",
    output_path="/path/to/samplesheet.csv",
    sample_handling="by_barcode"
)
```

**Parameters:**
- `input_dir` (str): Directory containing FASTQ files
- `output_path` (str): Where to write the samplesheet
- `sample_handling` (str): "by_barcode", "single_sample", or "per_file"
- `sample_name` (str, optional): Name for single_sample mode

**Generated CSV format:**
```csv
sample,fastq
barcode01,/path/to/barcode01/reads.fastq.gz
barcode02,/path/to/barcode02/reads.fastq.gz
```

---

#### `create_nextflow_params(config)`

Convert configuration dict to Nextflow parameters.

```python
from nanometa_live.core.config.parameter_mapping import create_nextflow_params

params = create_nextflow_params({
    "nanopore_output_directory": "/path/to/fastq",
    "kraken_db": "/path/to/kraken2_db",
    "processing_mode": "batch",
    "sample_handling": "by_barcode"
})
# Returns dict with --input, --outdir, --kraken2_db, etc.
```

---

## Backend Management

### `nanometa_live.core.workflow.backend_manager`

#### `BackendManager`

Manages pipeline lifecycle.

```python
from nanometa_live.core.workflow.backend_manager import BackendManager

manager = BackendManager(data_dir="/path/to/data")

# Configure
manager.update_config({
    "nanopore_output_directory": "/path/to/fastq",
    "kraken_db": "/path/to/db"
})

# Start pipeline
success, message = manager.start(profile="conda")

# Check status
status = manager.get_status()
# Returns: {
#     "running": True,
#     "pipeline_status": "running",
#     "processes_complete": 5,
#     "processes_running": 2,
#     "current_stage": "KRAKEN2",
#     "start_time": "2025-12-12T10:30:00",
#     ...
# }

# Stop pipeline
success, message = manager.stop()
```

**Methods:**
- `update_config(config)`: Update configuration
- `setup_project()`: Prepare directories
- `start(profile=None)`: Start pipeline
- `stop()`: Stop pipeline
- `get_status()`: Get current status dict

---

## Configuration

### `nanometa_live.core.config.config_loader`

#### `ConfigLoader`

Load and validate configuration files.

```python
from nanometa_live.core.config.config_loader import ConfigLoader

loader = ConfigLoader()
config = loader.load("/path/to/config.yaml")

# Save configuration
loader.save(config, "/path/to/new_config.yaml")
```

---

## Taxonomic Ranks

### `nanometa_live.core.taxonomy.ranks`

Single definition of which Kraken2 rank codes count as a species-level
organism. Before this module three rules disagreed, and a subspecies watchlist
entry was visible on one tab while never reaching the verdict banner.

```python
from nanometa_live.core.taxonomy.ranks import (
    SPECIES_RANKS, is_species_rank, species_rank_mask,
)

SPECIES_RANKS                      # frozenset({"S", "S1", "S2", "S3"})
is_species_rank("S1")              # True  -- subspecies count
is_species_rank("G")               # False -- genus does not
is_species_rank(" S1 ")            # True  -- tolerates padding and NaN

species_df = df[species_rank_mask(df)]   # boolean mask over a report frame
```

**Reads are not double counted by including subspecies, but summing across
ranks would be.** Kraken2's `reads` column is what was assigned directly at a
node; `cumul_reads` is that node plus its descendants. For a species with
children, `species.reads + sum(children.reads) == species.cumul_reads`.

Per-taxon consumers (watchlist matching, per-sample attribution, organism
cards) key by taxid and are safe. Do not sum a species row together with its
own children -- that counts the same reads twice, which is why the exported
report lists subspecies in a separate table rather than in the organism
ranking.

## Parsers

### `nanometa_live.core.parsers.blast_validation_parser`

#### `ValidationParser`

Parses BLAST and minimap2 validation output (`validation_results.json` and
per-sample stats JSONs) produced by the nanometanf VALIDATION_ONLY workflow.

```python
from nanometa_live.core.parsers.blast_validation_parser import ValidationParser

parser = ValidationParser("/path/to/results")
results = parser.parse_all()  # list[ValidationResult]
```

Yields `ValidationResult` dataclasses with fields including `sample`,
`taxid`, `status` (`ValidationStatus` enum), per-method statistics, and
identity / coverage / hit-rate metrics. See the source for the full
schema; the dashboard validation tab consumes these directly.

### `nanometa_live.core.parsers.paf_coverage_parser`

#### `parse_paf_coverage(paf_path, ...) -> CoverageData`

Parse a minimap2 PAF file into per-position depth arrays and summary
statistics.

```python
from nanometa_live.core.parsers.paf_coverage_parser import parse_paf_coverage

cov = parse_paf_coverage("/path/to/results/validation/minimap2/barcode01_taxid562.paf")
cov.mean_depth, cov.breadth, cov.depth_array  # numpy uint32
```

#### `aggregate_contig_coverage(coverage_list) -> CoverageData`

Aggregate per-contig coverage into a single record for multi-contig references.

---

## HTTP API (v1)

An answer to another computer is gzip-compressed above 1 kB; one to this
machine is sent as it is (`api/compression.py`). The event stream is never
compressed.

The server exposes a typed HTTP API under `/api/v1`. Its `GET` routes
report state. Since plan 4a (2026-12-02) two write routes start and stop a
run (`POST /run/start`, `POST /run/stop`, section "Run control"), and since
plan 4b (2026-12-03) the configuration is read and changed through the
configuration routes (section "Configuration"), and since plan 4d
(2026-12-04) the watchlist is read and changed through the watchlist routes
(section "Watchlist"), and since plan 4e (2026-12-04) the machine is
prepared through the preparation routes (section "Preparation"), and since
plan 4f (2026-12-10) bundles are exported, verified and imported through the
deployment routes (section "Deployment"); every
write route takes the write guard (section "The write guard"), and the long
part of a write runs as a job (section "Jobs"). Within v1 the API changes
only by addition: routes, fields and event types are added, never removed
or renamed. The OpenAPI schema is committed at `docs/api/openapi-v1.json`
(generated by `scripts/dump_openapi.py`, never edited by hand;
`tests/test_api_openapi_snapshot.py` fails when it differs from the code)
and served at `/api/v1/openapi.json`. FastAPI's interactive pages (`/docs`,
`/redoc`) are switched off because they load scripts from a CDN, which an
air-gapped machine cannot reach.

The API is served only by the default server. With `--debug` or
`NANOMETA_SERVER=werkzeug` it is absent (see `docs/OPERATOR_GUIDE.md`).

### Routes

| Route | Returns | Refetch on |
|-------|---------|------------|
| `GET /api/v1/health` | `{status: "ok", version, api: "v1"}` | (a liveness probe) |
| `GET /api/v1/run/status` | `{epoch, run, header, status, throughput, server_time}` | `run.status` |
| `GET /api/v1/verdict` | `{epoch, results_dir, verdict, acknowledgements}` | `verdict.changed`, `results.changed`, `alerts.acknowledged` |
| `GET /api/v1/samples` | `{epoch, samples}` | `samples.changed` (the browser interface also on `results.changed`) |
| `GET /api/v1/alerts` | `{epoch, results_dir, panel}` | `verdict.changed`, `results.changed`, `alerts.acknowledged` |
| `GET /api/v1/alerts/{taxid}/samples` | `{epoch, taxid, samples}`; HTTP 404 when no shown card has that `attribution_taxid`, 422 when `taxid` is not an integer | `verdict.changed`, `results.changed` |
| `GET /api/v1/run/readiness` | `{epoch, checked, ready, summary, checks, computed_at, error, blocks_start, badge}` | `readiness.changed` |
| `GET /api/v1/organisms` | `{epoch, results_dir, filters, view}` for all samples together (below) | `results.changed`, `config.changed`, `samples.changed`, `verdict.changed` |
| `GET /api/v1/samples/{sample}/organisms` | The same for one sample; HTTP 404 when `sample` is not in the hub's current sample list | as `/organisms` |
| `GET /api/v1/organisms/export` | The organism table as a file (below); HTTP 409 when there is nothing to export, 422 for an invalid `format` | (downloaded on request) |
| `GET /api/v1/samples/{sample}/organisms/export` | The same for one sample; HTTP 404 as above | (downloaded on request) |
| `GET /api/v1/dashboard` | `{epoch, results_dir, view}`: figures, Sample Quality card, waiting banner (below) | `run.status`, `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/samples/{sample}/dashboard` | The same for one sample; HTTP 404 when `sample` is not in the hub's list | as `/dashboard` |
| `GET /api/v1/dashboard/samples` | `{epoch, results_dir, rows, error}`: the sample table | `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/run/notices` | `{epoch, results_dir, computed_at, count, level, groups}`: the general alerts | `run.status`, `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/alerts/{taxid}/report` | `{epoch, results_dir, opened_from, sample, report}`: the Pathogen Report from an alert card (below); `sample` optional | `results.changed`, `config.changed`, `samples.changed`, `verdict.changed`, `alerts.acknowledged` |
| `GET /api/v1/organisms/{taxid}/report` | The same from an Organisms row | as above |
| `GET /api/v1/watched/{entry_key}/report` | The same from a watched card | as above |
| `GET /api/v1/reports` | `{epoch, results_dir, view, error}`: the Reports page (below) | `run.status`, `results.changed`, `config.changed` |
| `GET /api/v1/reports/files/{key}` | One pipeline report file, streamed and sandboxed (below) | (opened on request) |
| `GET /api/v1/qc` | `{epoch, results_dir, view}`: the Quality Control page for all samples together (below) | `run.status`, `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/samples/{sample}/qc` | The same for one sample; HTTP 404 when `sample` is not in the hub's list | as `/qc` |
| `GET /api/v1/qc/samples` | `{epoch, results_dir, table}`: the Sample Breakdown, every sample whatever is selected | `results.changed`, `config.changed` |
| `GET /api/v1/qc/charts` | `{epoch, results_dir, charts}`: the four processing charts' series, all samples | as `/qc/samples` |
| `GET /api/v1/qc/export` | The view's CSV (`text/csv`), `qc_report_all_samples.csv` | (downloaded on request) |
| `GET /api/v1/samples/{sample}/qc/export` | The same for one sample, `qc_report_<sample>.csv`; HTTP 404 as above | (downloaded on request) |
| `GET /api/v1/taxonomy` | `{epoch, results_dir, view}`: the Taxonomy page's figure for all samples together, at the settings in the query (below) | `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/samples/{sample}/taxonomy` | The same for one sample; HTTP 404 when `sample` is not in the hub's list | as `/taxonomy` |
| `GET /api/v1/validation` | `{epoch, results_dir, view}`: the Validation page (shared view and sequence matching) for all samples together, in the view the query selects (below) | `run.status`, `results.changed`, `config.changed`, `samples.changed` |
| `GET /api/v1/samples/{sample}/validation` | The same for one sample; HTTP 404 when `sample` is not in the hub's list | as `/validation` |
| `GET /api/v1/validation/export` | The view's BLAST results as CSV (`text/csv`), `blast_validation_all_samples.csv` | (downloaded on request) |
| `GET /api/v1/samples/{sample}/validation/export` | The same for one sample, `blast_validation_<sample>.csv`; HTTP 404 as above | (downloaded on request) |
| `GET /api/v1/samples/{sample}/validation/{taxid}/reads` | `{epoch, results_dir, reads}`: the per-read detail of one BLAST result, one page of reads (below); HTTP 404 when the sample or the result is not in the view | as `/validation` |
| `GET /api/v1/samples/{sample}/validation/{taxid}/reads/export` | Every read's best hit as TSV (`text/tab-separated-values`), `<sample>_taxid<taxid>_per_read.tsv`; HTTP 404 as above | (downloaded on request) |
| `POST /api/v1/run/start` | `{epoch, outdir, job, collision, refusal}`: 202 with `job` when a launch began, 409 with `collision` or `refusal`, 403 from the write guard (section "Run control") | (a write) |
| `POST /api/v1/run/stop` | `{epoch, job, refusal}`: 202 with `job`, 409 with `refusal`, 403 from the write guard | (a write) |
| `POST /api/v1/exports` | `{export_id, job, folder}`: 202 when an export job started, 409 with `{code, title, detail}`, 403 from the write guard; body `{folder, include_raw}` (section "Export") | (a write) |
| `GET /api/v1/exports/defaults` | `{folder, results_dir, running}`: what the export dialog opens with, and the running export (`{export_id, job_id, folder}` or null); loopback only | (asked each time the dialog opens) |
| `GET /api/v1/exports/{export_id}` | `{export_id, state, folder, report_available, sentence}`: one export as this machine reads it; loopback only; HTTP 404 with a sentence for an unknown export | `job.progress`, `job.done` |
| `GET /api/v1/exports/{export_id}/report.html` | The export's `report.html` as an attachment; loopback only; HTTP 404 with a sentence | (downloaded on request) |
| `GET /api/v1/taxonomy/export.html` | The Taxonomy figure of the query as one standalone HTML file, `taxonomy_<view>_all_samples_<stamp>.html`; HTTP 404 with a sentence when no figure is drawn or no local plotly.js exists | (downloaded on request) |
| `GET /api/v1/samples/{sample}/taxonomy/export.html` | The same for one sample, `taxonomy_<view>_<sample>_<stamp>.html`; HTTP 404 as above | (downloaded on request) |
| `POST /api/v1/jobs/{job_id}/cancel` | The `JobView` (202) of a cancellable job asked to stop; 409 `{code, detail}` (`not_cancellable`, `ended`); 404; 403 from the write guard | `job.progress`, `job.done` |
| `GET /api/v1/jobs` | `{jobs}`: the jobs this process keeps, newest first, at most 50 (section "Jobs") | `job.progress`, `job.done` |
| `GET /api/v1/jobs/{job_id}` | One `JobView`; HTTP 404 with a sentence when the server does not keep that job | `job.progress`, `job.done` |
| `GET /api/v1/config` | `{epoch, view}`: the configuration view; loopback only (section "Configuration") | `config.changed`, `run.status`, `samples.changed` |
| `PUT /api/v1/config` | `{epoch, view, notice}` on 200; 409 with `refusal` or `stale`; 403 from the write guard | (a write) |
| `POST /api/v1/config/reset` | As `PUT /config`; body `{version}` | (a write) |
| `GET /api/v1/config/presets` | `{presets, error}`: saved configurations by name and date; loopback only | (asked on each opening) |
| `POST /api/v1/config/presets` | Save the applied configuration as `{name}`; 200 with `notice`, 409 with `refusal` | (a write) |
| `POST /api/v1/config/presets/{name}/load` | Load a listed preset; body `{version}`; 404 with a sentence when the name is not listed | (a write) |
| `DELETE /api/v1/config/presets/{name}` | Delete a listed preset; 404 as above; "last-session" is refused | (a write) |
| `PUT /api/v1/config/offline` | `{offline: bool}`: the offline switch; 200 with `notice` (null when the mode is already held) | (a write) |
| `GET /api/v1/config/path-check` | `{field, feedback}` for `?field=&text=`; loopback only | (asked each time) |
| `GET /api/v1/config/folders` | `{path, parent, folders, more, error}` for `?path=` or `?field=`; loopback only | (asked each time) |
| `GET /api/v1/watchlist` | The Watchlist page: stats, lists, one page of 25 entries, notes, `version` (section "Watchlist"); readable from another computer | `config.changed` |
| `GET /api/v1/watchlist/lists/{list_id}/entries` | `{list_id, name, version, entries, message}`: one list's entries; HTTP 404 with a sentence for an unknown list | `config.changed` |
| `GET /api/v1/watchlist/download.yaml` | The active entries as a v2.0 watchlist file, `watchlist-<YYYY-MM-DD_HH-MM-SS>.yaml`; 409 with a sentence when it cannot be built | (downloaded on request) |
| `PUT /api/v1/watchlist/lists/{list_id}` | `{enabled}`: switch a list on or off; 200 `{version, sentence}`, 409 `{code, title, detail, current}`, 403 from the write guard | (a write) |
| `DELETE /api/v1/watchlist/lists/{list_id}` | Delete an operator's custom list (switched off, its file removed); as above | (a write) |
| `PUT /api/v1/watchlist/entries/enabled` | `{entry_ids, enabled, confirmed?}` or `{all: true, enabled}`; as above | (a write) |
| `PUT /api/v1/watchlist/entries/{entry_id}` | `{fields, opened}`: an edit; 409 `changed_since_opened` with `current` when the entry changed since the dialog opened | (a write) |
| `POST /api/v1/watchlist/custom` | Add a custom species; as above | (a write) |
| `DELETE /api/v1/watchlist/custom/{entry_id}` | Remove a custom species; as above | (a write) |
| `POST /api/v1/watchlist/startup-note/dismiss` | Dismiss the startup note; 200 with the current version | (a write) |
| `POST /api/v1/watchlist/imports` | `?name=&replace=`, the YAML as the body (at most 5 MB): 202 `{job}` (kind `watchlist_import`), 409 `{code, title, detail}` | (a write) |
| `POST /api/v1/watchlist/verify` | `{scope, entry_ids?, databases}`: 202 `{job}` (kind `watchlist_verify`, cancellable), 409 as above | (a write) |
| `POST /api/v1/watchlist/lookup` | `{name, databases}`: 202 `{job}` (kind `watchlist_lookup`), 409 as above | (a write) |
| `GET /api/v1/watchlist/lookups/{job_id}` | `{job_id, name, state, sentence, candidates, lookup, offline}`: a lookup's result; this machine only; HTTP 404 with a sentence | `job.done` |
| `GET /api/v1/preparation` | The Preparation page: the eight stages with their last records, the database, the genome counts and one page of 25 genomes, tools, offline mode, what runs (section "Preparation"); readable from another computer | `job.done`, `config.changed`; the browser interface also every 10 s while shown |
| `POST /api/v1/preparation/run` | `{stage, skip_existing?}`: 202 `{job}` (kind `preparation`, cancellable), 409 `{code, title, detail}`, 403 from the write guard | (a write) |
| `POST /api/v1/preparation/genomes/download` | `{genome_taxid}`: 202 `{job}` (kind `genome_download`, cancellable); 409 `offline` before any job | (a write) |
| `DELETE /api/v1/preparation/genomes/{genome_taxid}` | 200 `{sentence}`; 409 `running` during an analysis | (a write) |
| `DELETE /api/v1/preparation/genomes` | `?count=N`: 200 `{sentence}`; 409 `count_changed` with the new count | (a write) |
| `POST /api/v1/preparation/genomes/import` | `{kind, path}`: 202 `{job}` (kind `genome_import`, cancellable) | (a write) |
| `POST /api/v1/preparation/genomes/import-mapped` | `{files: [{name, taxid}]}`: 202 `{job}` (kind `genome_import`) | (a write) |
| `GET /api/v1/preparation/genomes/unrecognised` | `{source, files}`: the files the last import could not name; this machine only | `job.done` |
| `PUT /api/v1/preparation/profile-override` | `{taxids_are_ncbi, nomenclature}`: 200 `{sentence}` | (a write) |
| `DELETE /api/v1/preparation/profile-override` | 200 `{sentence}` | (a write) |
| `POST /api/v1/preparation/readiness-check` | 202 `{sentence}`; the readiness result follows through `readiness.changed` | (a write) |
| `GET /api/v1/deployment` | The Deployment page: the engines, the image platforms, what holds the lock, an interrupted import, the refusals that apply now (section "Deployment"); readable from another computer | `job.done`, `config.changed`, `run.status` |
| `GET /api/v1/deployment/defaults` | `{folder, filename, kraken_db}`: the export folder and name and the Kraken2 folder the page starts from; this machine only | `config.changed` |
| `GET /api/v1/deployment/estimate` | `?engine=&pre_warm=`: `{bytes, text}`, the bundle's estimated size; this machine only | `job.done` |
| `GET /api/v1/deployment/jobs/{job_id}` | A deployment job's details (paths, warnings, blockers, action items, notes); this machine only; HTTP 404 with a sentence | `job.done` |
| `POST /api/v1/deployment/export` | `{folder, filename, engine?, pre_warm?, target_platform?, replace?, accept_warnings?}`: 202 `{job}` (kind `bundle_export`, cancellable), 409 `{code, title, detail}` | (a write) |
| `POST /api/v1/deployment/verify` | `{bundle, kraken_db?}`: 202 `{job}` (kind `bundle_verify`, cancellable), 409 as above | (a write) |
| `POST /api/v1/deployment/import` | `{bundle, kraken_db, force?}`: 202 `{job}` (kind `bundle_import`, cancellable until its first write), 409 as above | (a write) |
| `POST /api/v1/alerts/acknowledge` | `{results_dir, entry: {taxid, db_taxid}, reads}`: 200 `{sentence}`, 409 `{code, title, detail}`, 403 from the write guard (section "Acknowledgements") | (a write) |
| `GET /api/v1/validation/on-demand` | `{available, reason, methods, running, recheck, note}`: whether an organism can be validated now (section "On-demand validation"); readable from another computer | `run.status`, `job.done` |
| `POST /api/v1/organisms/{taxid}/validate` | `{sample, method, entry_id?}`: 202 `{job}` (kind `on_demand_validation`, cancellable), 409 `{code, title, detail}`, 403 from the write guard | (a write) |
| `GET /api/v1/validation/on-demand/jobs/{job_id}` | What a finished validation said: `{sentence, level, taxid, sample, method, result_key}`; HTTP 404 with a sentence until there is an outcome | `job.done` |
| `PUT /api/v1/organisms/{taxid}/watched` | `{sample, watched, confirmed?}`: the star of an organism row; 200 `{version, sentence, changed}`, 409 as the watchlist routes, 403 from the write guard | (a write) |
| `GET /api/v1/events` | Server-sent events (below) | |

Every route is also refetched on `hello` and `resync`. `epoch` counts the
changes of the results tree the state hub has seen; responses of one epoch
describe the same reading of the results. No route answers HTTP 500 for a
state the verdict can describe (no configuration, a missing or unreadable
results directory, a half-written report).

### Run status

`run` is the run state `{run_state, color, from_previous_run,
previous_duration_s}`: `run_state` is `ACTIVE`, `ERROR`, `COMPLETE`,
`STOPPED` or `STANDBY`; `from_previous_run` is true when a reopened results
folder shows the outcome recorded by an earlier run, whose duration is then
`previous_duration_s`. `header` is the header's status line `{color, text,
details}`, decided by `viewmodels.run.header_status` (the function the Dash
header uses), without the clock reading, which is in `status.last_update`;
`color` is `green`, `red`, `blue`, `orange` or `gray`. `status` is the
backend status: `running`, `pipeline_status`, `completed`, `stopped_run`,
`stop_reason` and `errors` are typed, and other backend keys pass through.
Backend values are converted to JSON-safe forms (datetimes to ISO-8601
strings, sets and tuples to lists, non-finite floats to null); a malformed
typed field is answered with that field's default and a warning is logged
once per process. The header is built from the fields that could be read
(a field of the wrong type takes the header's own default), so a malformed
status never makes this route answer HTTP 500.

`controls` (plan 4a) says whether Start and Stop are available:
`{start: {available, label, reason, recheck}, stop: {available, label}}`.
`recheck` (plan 4g) is true when the reason is another process's (a bundle
import or an on-demand validation that holds its lock): its end sends no
event, so a client asks again after a while (the browser interface after
10 s). `reason` is the sentence a Start would be refused with (no configuration,
visualization-only mode, a start or stop in progress, a run active, a
failing readiness check, or a readiness check pending for this
configuration), null when Start is available; it is decided by
`viewmodels.run_control.run_controls`, the function Dash's button reads.
During a start or a stop in progress both are unavailable. Start is
available only when the readiness service's latest result describes the
configuration that would be launched (its fingerprint, over the
configuration and the enabled watchlist, equals that configuration's).
A failure to decide makes both unavailable with the reason "The controls
could not be determined: <exception type>.".

`offline` (plan 4b) is the configuration's offline mode, which the header's
switch shows and `PUT /config/offline` changes; false when it cannot be read.

`run` also carries `started_at` and `ended_at`, the live run's start and,
once it no longer runs, its end (seconds since the epoch on the server's
clock; null when the status has none, and for a previous run, whose figure
is `previous_duration_s`). `server_time` is the server's clock when the
response was built, so a client ages the run time and a stall without
trusting its own clock. `throughput` is the header's throughput tile,
computed by the state hub from the backend status and the verdict's
sequences analysed (no file is read): `state` (`idle`, `normal`,
`stalled`), `text`, `reads_per_min` and `files_per_min` (averaged over
40 s, whatever the hub's tick spacing) with `reads_text` and `files_text`,
and for a stall `last_data_age_s`, `last_data_text` and `last_data_at`
(when reads last advanced), from which a client ages the stall by the rule
in `tests/fixtures/api/rules.duration_label.json`. A change of the tile's
state or rate texts is published as `run.status`.

### Verdict

`verdict` is the verdict view decided by `select_verdict`, reached through
`gather_verdict`. `state` is one of `ACTION_REQUIRED`, `MONITORING`,
`ALL_CLEAR`, `INSUFFICIENT_READS`, `NOT_SCREENED`, `SCREENING`, `STANDBY`,
`PIPELINE_ERROR`, `RESULTS_UNAVAILABLE` and `RESULTS_UNREADABLE`. `tone`
(`danger`, `caution`, `ok`, `info` or `neutral`) says how the state is
coloured; only `ALL_CLEAR` is `ok`, and a state that did not measure is
never `ok`. `title` and `subtitle` are the banner's two sentences. The
remaining fields are set for `ACTION_REQUIRED` (otherwise null, empty or
false): `total_sample_count` is the number of samples attribution looked
at, and `triggering_pathogens` names every pathogen above its threshold. Each
`attribution[i]` gives one such pathogen with its samples (`samples`,
`below_threshold_samples`, `top_reads`, the negative-control fields and
`resolved`) and `phrase`, the sentence that names them.
`attribution_label` is the label written before the phrases ("Triggered
by:"), set when any phrase is sent; `attribution_failed_note` is the
sentence shown when per-sample attribution did not resolve (set exactly
when `attribution_failed` is true); `attribution_note` names samples that
were not readable this poll. A client shows each of them that is set,
verbatim.

### Samples

`samples` lists the detected samples: `name` (the folder name, a key),
`display_name` (as the dashboard names it: MinKNOW's `unclassified` folder
is "unclassified (no barcode)"), `has_output` (a result file is on disk),
`negative_control`, `unreadable_reports` (how many of its reports the
verdict's load could not open or parse), and `last_data_at`, the time of
the sample's newest output file in seconds since the epoch (null when it
has none). The response's `server_time` is the server's clock when it was
built, so a client computes an age as `server_time - last_data_at` plus the
time since the response arrived, without trusting its own clock against
the server's. `last_data_at` is added by the route from the loader's file
mapping, not held by the hub, so `samples.changed` does not follow it.

### Alerts

The alert panel is computed in the same step as the verdict, from the hits
that computation found (`VerdictResult.dangerous`), so `/alerts` and
`/verdict` of one epoch describe the same matching and no second load of
the results is made. `panel.cards` holds at most 30 cards, in threat order;
`critical_count`, `high_count`, `watched_count` and `total` count every
hit, and `overflow_count` and `overflow_names` (the first three) state what
the cap hid.

A card has `tier` (`critical`, `high` or `watched`), `name`, `common_name`,
`taxid`, `reads`, `abundance_pct`, `recommendation` and `ambiguous_with`
(the other watchlist entries that resolve to the same database node).
`confidence` is set on critical and high cards and null on watched ones;
with it come `confidence_label` (`read_support_label`, for example "Low read
support"; the Dash high-risk card writes it in lower case) and
`confidence_detail`, the explanation of the read-support bands
(`READ_SUPPORT_TOOLTIP`), both null where `confidence` is. Each card carries its first five sample rows in
`samples` and the number of all of them in `sample_count`; a client that
shows the rest fetches `/alerts/{attribution_taxid}/samples`, which returns
every row of that card sorted by reads (descending). `attribution_taxid` is
null for a card without samples and for a second card on the same database
node. `report_key` is the number the card's report is opened by
(`/alerts/{report_key}/report`), the only field that route matches a card
by: the card's report taxid (`detected_taxid`) or else its `taxid`,
whichever no other shown card lists, so it is unique across the shown
cards and does not depend on their order; null when both are listed by
another card, and then the card offers no report control. Every sample row carries `sample` (the folder name, a key),
`display_name`, `reads`, `abundance` and `is_negative_control`.

A card's `validation` is the cross-sample validation summary (`status`,
`identity`, `method`, `n_validated`, `n_samples`, and further summary keys
such as `n_best`) with the badge's words: `label`, the badge text (for
example "Validated · 97% identity (in 2 of 3 samples)"), and `detail`, its
explanation line. Both are worded by `viewmodels.alerts.validation_badge_text`,
the function the Dash card's badge uses. `validation` is null when the card
shows no badge: validation never ran, or the summary's status has no badge
(`no_data`). A validation status that has run for other taxids only is sent
as `pending`.

`entry` (plan 4g) names the watchlist entry a card is of, `{taxid,
db_taxid}`, for `POST /alerts/acknowledge`, and `acknowledgement` what is
stated of it (section "Acknowledgements"), null on a card that is not behind
ACTION REQUIRED.

A card's validation status is the Validation page's (plan 4g; see
"Organisms").

A panel that could not be built in full is answered with HTTP 200 and
`panel.error` set. When the verdict is `RESULTS_UNREADABLE` (whether the
loader's failure was returned or raised), the panel has no cards and
`error` carries the verdict's subtitle. An empty panel with no error does
not say why it is empty: besides `ALL_CLEAR` and `MONITORING` it is empty
under `NOT_SCREENED`, `INSUFFICIENT_READS`, `PIPELINE_ERROR`,
`RESULTS_UNAVAILABLE`, `STANDBY` and `SCREENING`, where nothing was
measured. A client takes the reason from the verdict and makes no "nothing
above threshold" statement from the panel alone.

### Acknowledgements

Plan 4g (2026-12-10). An operator states having seen an alert at the reads it
showed. The record is one line of `<results>/logs/alert_acknowledgements.tsv`
(time with zone, organism, NCBI taxid, database taxid, threat level, reads,
the interface), appended under a lock and flushed to disk before the answer.
It names no person: the application has no user accounts. An acknowledgement
changes no verdict, tone, count, order or card.

`POST /alerts/acknowledge` returns what the page showed: the response's
`results_dir`, the `entry` of the card or the report as received, and its
reads. It answers 200 `{sentence}` when the line is on disk, by this request
or an earlier one at the same or more reads, and 409 `{code, title, detail}`
otherwise: `folder_changed` (the server shows another results folder now),
`not_an_alert` (the entry has no hit behind ACTION REQUIRED), `results_unread`
(it has none because the results could not be read), `starting` (an analysis is
starting), `alert_changed` (the page showed more reads than the alert has now,
so it was drawn from earlier results), `not_recorded` (the line could not be written; the exception's type
only), `invalid` (the body could not be read; never 422).

`acknowledgement` on an alert card and on a Pathogen Report is `{can, text,
button}`: whether a button is offered, with which label ("Acknowledge",
"Acknowledge again" once more reads have come), and what is stated
("Acknowledged 14:02 at 120 reads; now 300"). A log that cannot be read is
stated in `text` with no button. `/verdict` carries the line shown beside the
verdict in `acknowledgements` ("2 of 3 alerts acknowledged; 1 has more reads
since"), null when there is nothing to acknowledge. These are joined from the
log when a response is made and are readable from another computer.

### On-demand validation

Plan 4g (2026-12-10). Validates one organism of a finished run against its
reference genome, by the pipeline's `--validation_only` entry
(`core/workflow/on_demand_validator.py`). The results are published into the
run's `validation/` folder and are read by the Validation and Organisms routes
like any other result.

`GET /validation/on-demand` says whether that is possible now. `reason` is the
first sentence that applies, in this order of codes: `starting`, `running` (an
analysis), `orphan` (the pipeline of an earlier session), `lock_unread` (the
run lock of the results folder could not be opened), `import_running`,
`busy` (another validation; one runs at a time per data folder),
`visualization_only`, `no_pipeline`, `no_reads` (the run kept no classified
reads). `running` names the organism of the validation that runs, whichever
interface started it. `recheck` is as in `controls`. `note` is null, or the
sentence that the validation uses the settings the run recorded and not the
present configuration, naming each that differs. The route names no path.

The launch hands the pipeline the confirmation settings the analysis was given
(identity, hit rate, E-value, mapping quality, preset and the consensus
settings; `core/workflow/confirmation_settings.py`), as a typed params file.
Nextflow then takes the checks of the run's other organisms from its cache. A
real-time run's checks carry a batch number, so there they are computed again,
with the same settings.

`POST /organisms/{taxid}/validate` takes the taxid the organism's reads are
counted under in the `sample` in view (null: all samples together), `method`
(`blast`, `minimap2` or `both`) and, for a watched card, its `entry_id`, which
is required where several watched organisms are counted under the number. Only
an organism the Organisms view of that sample offers (`can_validate`) is
accepted. Further codes: `invalid` and `offline_genome` (its genome is not on
this machine and offline mode fetches none), and `unexpected` naming the
exception's type. The job takes the installation's validation lock and then
asks again whether an analysis runs; Start is refused with
`validation_running` while the lock is held.

A cancel ends the pipeline's process group (SIGTERM, then SIGKILL after 10 s);
nothing of a cancelled validation is stated as a result. The outcome of a job
that ended `done` is read from `GET /validation/on-demand/jobs/{job_id}` (at
most 50 kept, in memory). `level` is `info` only when every check stated
confirmed the organism, else `warning`; `sample` and `result_key` name the
row on the Validation page, in its Genome Coverage section when `method` is
`minimap2`.

### Organisms

The Organisms page's data for all samples (`/organisms`) or one sample
(`/samples/{sample}/organisms`), built by `gather_organisms`
(`viewmodels/organisms.py`), the function the Dash tab renders from. It is
computed in the request thread from the loader caches; the hub never
computes it. A sample name is used only after it is found in the hub's
current sample list (`hub.snapshot().samples`): any other name is HTTP 404
with `detail` "No sample named "<name>" in the current results." and no
loader is called. `results_dir` and `epoch` are the snapshot's, and the
folder read is the snapshot's folder, so one response describes one
folder.

`view.state` is one of:

| State | Meaning | `title` / `message` |
|-------|---------|---------------------|
| `ok` | A report was read (whatever the sample list's `has_output` says) | empty |
| `no_results` | No results folder | "No Organism Data" / "Select a sample or start an analysis to view organism results" |
| `no_output` | No report was read, the hub's list says the sample has no output, and no report of the sample is on disk | "No Organism Data" / "This sample has produced no output." |
| `not_measured` | No report could be read yet, but the sample has output or a report is on disk | "No Organism Data" / "No report could be read for this sample yet." |
| `error` | The load or the view raised | "Organism data could not be read" / the exception's text |

None of these is an HTTP error. The report decides: `has_output` follows
the manifest's `failed_samples`, which predicts output and after a Continue
describes the previous run, so a sample with a report is `ok` even when the
sample list marks it. Every state carries `sample` (the sample's name, "All
Samples" for the aggregate) and `validation_enabled` (BLAST validation is on
in the configuration). In every state but `ok`, `rows` and `watched` are
empty, `total_reads` is null and `watched_total` still counts the active
watchlist entries.

In `ok`, `rows` holds, for each rank offered (`S`, `S1`, `G`, `F`), the
rows a filter with Show Top at most 100 can select (the 100 with the most
reads on every report the loaders produce), sorted by reads with report
order breaking ties, without root and unclassified. A row has `taxid`,
`name`, `rank` (the code), `reads` (cumulative reads: the taxon and its
descendants), `abundance` (the report's percentage, a number) and
`abundance_text` (the same with one decimal, as text), `read_support`
(`high`, `moderate`, `low`, `none`) and `watched`. `watched` lists every
active watchlist entry once (keyed by NCBI taxid and database taxid),
detected ones first, with `taxid` (the taxid the card is shown and its
report is opened by; null when no report taxid is known, for example an
undetected entry on a database whose taxids are not NCBI's: changed from a
required number by plan 3b, before the route left development, because a
stand-in NCBI taxid named another organism's row there), `counted_taxid`
(the report taxid of the row the card counts, null when not detected),
`entry_key` (the watchlist manager's key of the entry, the number
`/watched/{entry_key}/report` takes; null for an entry the manager does
not hold), `ncbi_taxid` (its NCBI taxid, the same number when it has no
other), `name`, `detected` (the entry has reads in this report; the
badge counts these), `status_label`, `reads`, `abundance` and its
text, `read_support`, `rank_label`, `threat_level`, `threat_label`,
`threat_meaning`, `annotation` and `validation` (badges `{method, level,
label, detail}`, empty when BLAST validation is off). `watched_detected`
and `watched_total` are the badge's two numbers; `watched_banner`
(`headline`, `names`, `more`, `footnote`) is null when no watched species
has reads. `total_reads` is root plus unclassified reads
(`get_classification_stats`); for all samples it is the figure the held
verdict was computed on (the Dashboard's), so the two pages state one
number and the depth caveat follows it. `organisms_found` follows
`count_organisms_found`, and `classification_rate` comes with its text.
`not_detected_caveat` is set when reads are below `min_reads_for_validation`
(the verdict's floor) and some entries are not detected. `notes` holds
sentences for unreadable reports, a declared negative control and a
watchlist that could not be loaded (then `watchlist_failed` is true).
`rank_labels`, `read_support_labels` and `read_support_tooltip` are the
words for those fields.

Plan 4g added to a row and to a watched card `can_validate` (Validate is
offered: confirmation testing is on, the organism has at least
`min_reads_for_validation` reads, and it is a species or a watched organism);
to a row `validation`, its badges as on a watched card; to a card `entry_id`,
the watchlist's id of its entry, for its star; and to the view `watch_ranks`,
the ranks whose rows can be watched. A badge's `level` states the status of
the Validation page (`validated` for confirmed: at least 80% of the reads
validated, 90% mean identity and 10 validated reads). Until plan 4g it asked
for the share of reads alone, so some results that read `validated` are now
`partial`.

`PUT /organisms/{taxid}/watched` puts a row on the watchlist or takes it off.
`watched` is the state asked for, never a flip. The server finds the entry the
row belongs to, on or off; switched off it is switched on, and without one the
species is added. A request that changes nothing answers 200 with `changed:
false` and a sentence, or 409 when it is refused (a row above species rank,
an entry that would alarm less than the one counting the row now, several
entries that could be meant). A watched card uses
`PUT /watchlist/entries/enabled` with its `entry_id`.

Both ask before they end a present alert. A star's request to switch off an
organism behind ACTION REQUIRED answers 409 with the code `confirm_alert`:
`title` and `detail` are the question to show, and nothing was changed. The
same request with `confirmed: true` switches it off, and its sentence says
that the alert is no longer raised. When the results, or a report of them,
cannot be read, an organism of threat level critical or high is asked about
under the same code, with a title and sentence of its own ("It could not be
checked whether ..."). A moderate alert is not asked about. The row's route always asks; `PUT /watchlist/entries/enabled` asks only when the
request carries `confirmed: false`, which is accepted with one entry id, so
the Watchlist page's switches and Disable All do not ask.

`filters` states the page's filter defaults and limits as Python holds
them: `ranks_offered` (`{code, label}`), `default_ranks` (`S`, `G`),
`default_min_abundance`, `min_abundance_max` (100), `default_top`,
`top_min`, `top_max`, `card_cap` (20), `no_matches_title`,
`no_matches_message`, `validation_legend` (worded by badge label) and
`no_rows_to_export`. A client selects rows with the shared rule
(`normalise_organism_filters`, then `select_organism_rows`) and must give
the results recorded in `tests/fixtures/api/rules.organism_filter.json`;
ages are labelled by the rule recorded in `rules.age_label.json`.

The export routes take `format` (`txt`, `csv` or `xlsx`), `ranks`
(repeated), `min_abundance`, `top` (both read by the same rule as the page,
so an out-of-range value is brought to the nearest limit and an unreadable
one gives the default) and `filename` (letters, digits, `.`, `_`, `-` and
space are kept, at most 100 characters; empty gives Dash's default,
`organism_results`, with `_report` before `.txt`). The body is the file
Dash's export writes for the same rows: a text report with a header, the total sequences and a note
that a rank's reads include those of the ranks below it; CSV; or an Excel
workbook, which falls back to CSV when openpyxl is absent. HTTP 409 with
`detail` as the sentence when the view is not `ok` (its message), when no
row passes the filters (`no_rows_to_export`), or when the export failed.

### Dashboard

The Dashboard's figures, Sample Quality card and waiting banner for all
samples together (`/dashboard`) or one sample (`/samples/{sample}/dashboard`;
HTTP 404 with the organisms routes' sentence for a name not in the hub's
current sample list), built by `gather_dashboard`
(`viewmodels/dashboard.py`), which the Dash tab renders from. `view.state`
is `ok`, `no_results` (no results folder), `no_output`, `not_measured` or
`error`, with `title` and `message` (the states and words of the Organisms
view; `error` reads "Dashboard data could not be read" with the reason).
`sequences_analysed` is root plus unclassified reads
(`get_classification_stats`) and `organisms_found` follows
`count_organisms_found`; both are null when nothing was measured, never 0.
`quality` is the Sample Quality card of the whole results folder, whatever
the sample: `level` (`excellent` at a mean read quality of Q20 or more,
`good` Q15, `fair` Q10, else `poor`; `pending`, `no_reads` or `error`
without a value), `label`, `mean_q` and `mean_q_text`. `waiting` is the
waiting banner's sentence while a run is active, before its first batch
and within 600 s of its start, else null; `waiting_until` is the server
time at which it stops applying, so a client drops it then without a
request. `data_changed_at` is when the newest result file was written
(seconds since the epoch; null without a file).

`/dashboard/samples` is the sample table: one row per sample of the hub's
list (`rows`), each with `status` (`processing`, `no_reads`, `complete`,
`needs_review`, `issue`, `error`) and `grade` (`pending`, `no_reads`,
`good`, `fair`, `poor`, `error`) and their labels, `reads`, `bases`,
`n50`, `species` and `match_rate` (numbers, null where not measured) with
the texts Dash shows, `negative_control` and `has_output`. The grade is
the sample's unclassified share (Good below 30 percent, Fair below 50,
else Poor), not a read quality. `alert_count` (null: not known),
`alert_text`, `alert_detail` and `alert_tone` state the run's alerts in that
sample: an organism counts where the sample alone reaches its alert
threshold. `/samples` carries `alert_count` and `alert_tone`, where 0 is not
a negative result. The table is built once per results
folder, epoch and sample list; a failure is `error` with no rows.

### General alerts

`/run/notices` is the Dashboard's general alerts, computed once per results
folder, epoch and input signature for Dash and the API together
(`gather_notices`, `viewmodels/notices.py`), so the alert engine's history
advances once. `groups` are Dash's: "Pathogen Alerts", "Quality Alerts",
"Pipeline Alerts", then every other category of the engine as
"<Category> Alerts", each with its `notices` (`kind`, `level` one of
`critical`, `warning`, `info`, `success`, `icon`, `message`, `at` and
`at_text`, the time the list was computed, `resolved`, always false, and
`subject`). The pathogen group lists at most 30 notices in threat order;
`hidden_count` and `hidden_text` state the rest in the alert panel's
overflow sentence. `count` and `level` summarise every notice;
`computed_at` is null when no list could be computed (no results folder).
A failed computation is one critical notice that says why. The quality
messages state estimates and their source ("Overall quality is estimated at
50.0% (from the seqkit Q20 share or the NanoPlot mean quality, adjusted for
read length (N50) and the unclassified share; target: >55%)").

### Pathogen Report

The Pathogen Report dialog, opened from an alert card
(`/alerts/{taxid}/report`), an Organisms row (`/organisms/{taxid}/report`)
or a watched card (`/watched/{entry_key}/report`), each with an optional
`sample` (absent: all samples). The response names the opening
(`opened_from` is `alert`, `organism` or `watched`) and the `sample`. The
number is used only after it is found in what the opening shows:

- `alert`: a card's `report_key` in the current alert panel, the only
  field a card is matched by. On a database whose taxids are NCBI's, a
  number no card carries may name a watched entry (its NCBI taxid, else its
  database taxid). No loader is called for an unknown number.
- `organism`: a report row's taxid (a database taxid) or a watched card's
  `taxid` in the sample's Organisms view. From a row, the number reaches a
  watched entry only as its database taxid, or as its NCBI taxid where the
  database's taxids are NCBI's; otherwise the report is the row's own.
- `watched`: a watched card's `entry_key` in the sample's Organisms view.

Otherwise HTTP 404 with `detail` "No alert card or watched entry for taxid
<n>.", "No organism with taxid <n> is shown." or "No watched entry with key
<n> is shown."; an unknown `sample` is 404 with the organisms routes'
sentence. `report.state` is `pathogen` (a watchlist entry or a built-in
record), `not_watched` or `error` (the reason in `notes`). The watched entry
decides `threat_level`, `bsl`, `action`, `category` and `notes`; reads,
`abundance` (with `abundance_text`) and `samples` come from the row the
card counts. When the card carries no samples and the report's own read of
the per-sample counts fails (as it does when the panel's attribution
failed), `samples` is empty and `notes` ends with "The per-sample counts
could not be read: <reason>", so the empty list does not read as "in no
sample". `taxid` is the number asked for (null from a watched card,
whose number is `entry_key`), `ncbi_taxid` the NCBI taxid the references
use, `shown_taxid` the "Taxonomy ID" the dialog states (null where none is
known). `tone` is `alarm` only for an entry among the detections that put
the verdict in ACTION REQUIRED, `warning` for any other watched detection,
`neutral` otherwise; a client takes colour from `tone`, never from the
threat level. `references` are only links to records that exist (NCBI for
an NCBI taxid, GTDB when resolved, the Federal Select Agent Program).
`generated_at` and `generated_at_text` are when the report was built,
labelled "Report generated".

Plan 4g added `entry`, `acknowledgement`, `alert_reads` and
`alert_reads_text` to the response (set when the organism is behind ACTION
REQUIRED; the reads are the alert's, which an acknowledgement records) and
`result` `{sample, method, result_key}` to the report: the result its way to
the Validation page opens, null without one.

### Reports

`/reports` is the Reports page of the snapshot's results folder
(`gather_reports`, `viewmodels/reports.py`): `performance` (real-time runs
only, else null: figures with `estimated` marked and the estimate note,
the reads per batch with the batches they cover, at most 25 alerts and the
count of those not listed or unreadable), `taxpasta` (the top 25 taxa by
name with a column per sample, or null), `assembly` (`state` one of
`off`, `awaiting`, `unknown`, `failed`, `declined`, `produced`, never an
empty card; declined targets with `depth_tone` `caution` or `neutral`
decided here; a produced block keeps its low-depth `override_note`),
`pipeline_reports` (the Run Report, MultiQC, the Nextflow execution report,
timeline and trace: `produced`, and `url` and `content_stamp`, null when
not produced) and `multiqc_key`. `content_stamp` (added 2026-11-29)
identifies the produced file's content without reading it: its
modification time in nanoseconds, its size and its inode, from one `stat`
of the file the listing found (null when that `stat` failed). It moves
when the file is rewritten in place or replaced by another file. A failure to build the page is `error` with `view` null.

Both routes read the results folder of the hub snapshot (`hub.snapshot()`),
which is the configuration's folder as of the hub's last tick, and each response
is built from one snapshot: its `results_dir` and `epoch` and the files it
lists or serves describe that one folder. They do not read
`ConfigService.results_dir` at request time, so for at most one hub tick
after the configuration moves to another folder (the hub is woken on a
configuration change) a response still describes the previous folder, and says so in
`results_dir`. The React page keys its embedded MultiQC frame on
`results_dir` and the MultiQC entry's `content_stamp`, not on `epoch`: the
epoch moves on every change of the watched results folders, which do not
include `multiqc/` (nanometanf writes MultiQC last), so keyed on it the
frame was loaded again on each results change, and not after a rewrite of
the report alone. The Dash Reports tab adds the stamp to the frame's `src`
as the query parameter `v`, which the report routes do not read.

`/reports/files/{key}` serves one of those files, named by its key only
(`operator_report`, `multiqc`, `exec_report`, `exec_timeline`,
`exec_trace`), from the snapshot's results folder; of several timestamped
copies the newest by name. It is opened from the folder's own handle
without following a symbolic link, must be a regular file inside the
folder, and is streamed with `Content-Security-Policy: sandbox
allow-scripts; default-src 'self' 'unsafe-inline' 'unsafe-eval' data:
blob:`, `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`:
the report's scripts run in a unique origin and nothing outside the server
is fetched. A trace beyond 5 MiB is cut at a line end with a last line that
says so. Anything else is HTTP 404 (with nosniff) and `detail` "No report
named "<key>"." or "The <label> is not available in the current results
folder.".

### Quality Control

Added by plan 3c (2026-11-29). The Quality Control page's data, computed in
the request thread from the loader caches and never in a hub tick. Each
response reads one hub snapshot and hands its results folder, its
`data_changed_at` and the inbox count of its status to the view, so the
response's `epoch`, folder, sample list and data agree. A sample name is
found in the hub's list first (HTTP 404 with the organisms routes'
sentence and no loader call otherwise). An unexpected failure, and a view
the response model refuses, is the view's `error` state, logged once per
message; no route answers HTTP 500 for a state it can describe.

`/qc` and `/samples/{sample}/qc` carry `view`, built by `gather_qc`
(`viewmodels/qc.py`), which the Dash tab renders from. `view.state` is
`ok`, `no_results`, `no_output`, `not_measured` or `error`, with `title`
and `message` ("No Quality Data" with the reason; `error` reads "Quality
data could not be read"), decided as for the Organisms view (the report
decides; `no_output` only when nothing loaded, `has_output` is false and
no report of the sample is on disk). The other fields:

- `stage`: the stage strip, three slots (`raw`, `filtered`, `classified`,
  each `heading`, `count`, `count_text`, `note`, `subtitle`),
  `filter_delta_text` (the share removed, stated against the filter's own
  kept count), `classification_rate` (a banded value, below) and
  `data_changed_at` (when the newest result file was written; null
  without one, never the time of the request). The raw slot
  is fastp's or chopper's pre-filter count, never the batch statistics'
  estimate; the first subtitle names the filter whose count is shown, else
  the configured QC tool.
- `guidance`: `tone` (`none`, `good`, `review`, `action`), `lead`, `items`
  and `body`, the banner's words. `action` is the guidance's own word, not
  the verdict's ACTION REQUIRED.
- `base_quality` and `read_statistics`: the two cards, null without fastp
  or SeqKit output. Each names its one `source` (`fastp` or `seqkit`).
  Base Quality: `q20`, `q30`, `accent` (the worse of the two levels),
  `total_bases` with its texts, `curve` (fastp's mean quality per position,
  at most 150 values, empty otherwise) and `curve_note`. Read Statistics:
  `mean_length` with its texts, `length_change_pct` and its text (fastp
  only), `n50` and `gc`. `read_set` (`caption`, `mismatch`) names the reads
  a SeqKit card describes and, when the Kraken2 total differs, that the
  two counts come from different files.
- `after_filtering_heading`: the source named beside the "After filtering"
  heading, null without a card.
- `technical`: the ten technical lines (`key`, `text`, `value`), in Dash's
  order. A pass rate and a removal breakdown are stated only when a
  pre-filter count was measured; "Files awaiting processing" is the
  backend's inbox count less the files processed, and is not measured
  without a run in this process.
- `amplicon_mode`: the configuration's amplicon flag, which relaxes the
  Q20, Q30, N50 and stage-strip bands.

A banded value is `{value, text, level, label}`: `value` a number or null
(not measured, never 0), `text` the figure as shown (the mark "--" when
not measured), `level` one of `good`, `fair`, `poor`, `not_measured`, and
`label` its word. The levels are words for the browser to show, not
colours: the browser shows none of them in green or red.

`/qc/samples` is the Sample Breakdown (`gather_qc_table`,
`viewmodels/qc_table.py`), built once per results folder and freshness
epoch. `table.state` is `ok`, `no_results`, `empty` or `error`, with
`message`; `rows` are in the server's order (`position`), each with
`sample`, `display_name`, `reads_cumul` and `rate_cumul`, `reads_latest`
and `rate_latest` (the newest batch report; equal to the cumulative only
for a sample without per-batch reports, not measured when the newest one
cannot be read or counts no reads), `mean_q` (NanoPlot's mean read quality;
not measured for fastp), `status` (`complete` at a cumulative
classification rate of 70 percent or more, `review` from 50, `issue`
below, `no_data` without reads) with `status_label` and `status_rank`
(0 for `issue` to 2 for `complete`, null for `no_data`; a browser sorts by
it and places null last), and `negative_control`. The status thresholds
(70/50) differ from the rate cells' bands (80/50) and do not relax in
amplicon mode; both are carried over from Dash for the project owner.

`/qc/charts` is the four processing charts' series (`gather_qc_charts`,
`viewmodels/qc_charts.py`), built once per results folder and freshness
epoch, for all samples whatever is selected. `charts.state` is `ok`,
`no_results`, `empty` or `error`, with `message`. `source` is `fastp`,
`seqkit`, `kraken2` or `none` (fastp first, SeqKit second, the Kraken2
reports last, each sample of the last loaded through `load_kraken_data`).
`caption` names the source and states that the charts cover all samples
and that each point of the two charts over time is one sample at the time
of its file, not a series per batch. `points` (`sample`, `at` and
`at_text`, `cumul_reads`, `cumul_bases`) are sorted by time; a sample
without a recorded file time has a bar and no point, and the caption
counts such samples. `bars` (`sample`, `display_name`, `reads`, `bases`)
are one per sample. `bases_note` says why base pairs were not measured
(only Kraken2 reports, which count reads; or SeqKit statistics without a
total length), and then every `cumul_bases` and `bases` is null: no base
count is estimated from reads.

The export routes answer the view's CSV (`qc_csv`), with
`Content-Disposition: attachment` and the file name above; the sample part
keeps only letters, digits, `.`, `_`, `-` and space (`qc_report_sample.csv`
when none is left). A view that is not `ok` still answers 200 with a file
that states its state and message, so a file never reads as an empty
result without a reason.

### Taxonomy

Added by plan 3d (2026-11-30). The Taxonomy page's figure, computed in the
request thread from the loader caches and never in a hub tick. Each
response reads one hub snapshot and hands its results folder and the
number of samples in its list to the view; a sample name is found in the
hub's list first (HTTP 404 with the organisms routes' sentence and no
loader call otherwise), and the sample's `has_output` is the hub's (All
Samples: true). An unexpected failure, a configuration that cannot be read
or normalised, and a view the response model refuses are the view's
`error` state, logged once per message; no route answers HTTP 500 for a
state it can describe.

The settings are query parameters, each read as text: `view` (`sankey`,
`sunburst`), `preset` (`standard`, `overview`, `species_focus`, `clinical`,
`full`, `subspecies_focus`, `custom`), `levels` (comma-separated rank
letters of `D`, `K`, `P`, `C`, `O`, `F`, `G`, `S`, `S1`; read only under
`custom`), `domains` (comma-separated of `Bacteria`, `Archaea`,
`Eukaryota`, `Viruses`; none means all four), `min_reads` (a positive
integer of at most 9 digits), `max_taxa` (5, 10, 15, 20, 30, 50, or 0 for
no cap), `color` (`lineage`, `viridis`, `tableau`, `dark`) and `height`
(`auto`, `600`, `800`, `1000`, `1200`, `1500`, `2000`). A repeated
`levels` or `domains` parameter is joined; a value that is unknown,
malformed or out of range, and a repeated scalar, takes its default (Dash's:
Sankey, Standard (P, C, O, F, G, S), all domains, 10 per level, lineage
colours, automatic height, and the minimum below), so no query is answered
422 or 500; the response states the settings it applied. Levels are drawn
broadest first; `custom` with no level takes the configuration's
`default_hierarchy_letters` filtered to the offered levels.

`view`, built by `gather_taxonomy` (`viewmodels/taxonomy.py`), which the
Dash tab renders from:

- `state`: `ok`, `no_results` (no results folder), `no_output` (nothing
  loaded, `has_output` false and no report of the sample on disk),
  `not_measured` (no report readable; worded by whether the load listed
  unreadable reports) or `error`, with `message` (empty when `ok`).
- `sample`, `settings` (the applied settings, as above, `levels` and
  `domains` as lists, `min_reads` and `max_taxa` as integers), `presets`
  (each preset's levels) and `min_reads_hint` (the placeholder's sentence,
  "min reads (N recommended at M samples)" from 12 samples, else "min
  reads (N default)"). The default minimum is the configured
  `default_reads_per_level` (10 when unset), raised to the larger of it and
  5 times the sample count for All Samples from 12 samples.
- `figure`: plotly's figure JSON (`data` and `layout`) without its title
  and annotations, as Python's plotly 6.7.0 writes it; null when nothing is
  drawn. With `state` `ok` and no figure, `empty_text` says why (no
  organism passes the filters; fewer than two levels for a flow diagram;
  every read unclassified); its lines are separated by newlines.
- `caption`: the chart's second title line, three parts separated by
  middle dots: "N reads", "P% unclassified (not drawn)" and "K taxa shown,
  H hidden by filters", the hidden part only when some are hidden. The
  read total is the root plus unclassified cumulative reads. `legend_title` and `legend` (`label`, `color`, `watched`): the
  lineage or rank legend and, when a watched organism is drawn, the
  watched entry. `notes`: what the chart leaves out (reports that could not
  be read, in the verdict's words; watched organisms that could not be
  identified, and why). `node_count`: the nodes or sectors drawn.

Watched organisms and their ancestors are kept past the cap and the
minimum and are filled (Sankey) or outlined (Sunburst) in the reserved red,
with a warning glyph in the label and the entry's name and threat level in
the hover. A row's watched entry is found by its database taxid, then its
mapped NCBI taxid, then its name; by its raw report taxid only on a
database whose taxids are NCBI's. The view is memoised per results folder,
freshness epoch, sample, settings, active watchlist, `kraken_db`, database
profile and taxid mappings.

At 96 samples and 3,100 species with 129 watched species present, a
response at the default settings was 102,736 bytes, at `max_taxa=50`
117,553 bytes, and uncapped 596,651 bytes (Sankey) and 467,436 bytes
(Sunburst) (2026-11-30; `docs/audit/react-taxonomy-phase3d-2026-11-30.md`).

### Validation

Added by plan 3e (2026-11-30). The Validation page's shared view and its
sequence-matching (BLAST) part; the Genome Coverage and Consensus parts
(plan 3f) are in the next section. Computed in the request thread from the shared validation parser's
caches (`get_validation_parser(main_dir).get_validation_results`) and the
view's memo, never in a hub tick. Each response reads one hub snapshot and
hands its results folder to the view; a sample name is found in the hub's
list first (HTTP 404 with a sentence and no parser call otherwise).
Validation has states of its own, so the hub's `has_output` is not used. An
unexpected failure and a view the response model refuses are the view's
`error` state, logged once per message; no route answers HTTP 500 for a
state it can describe.

Query parameters, each read as text: `view` (`cumulative`, `batch`) and
`batch` (a batch id listed in `view.batch.options`) on every route, and
`offset` (a non-negative integer) on the reads route. An unknown view is
the cumulative one, a batch that is not listed the newest, a negative or
non-numeric offset 0, and a repeated parameter takes its default; nothing
is answered 422, and the response states what was applied.

`view`, built by `gather_validation` (`viewmodels/validation.py`), which the
Dash sub-tab renders from:

- `state`: `ok`, `diagnostic` (`diagnosis` says why there are no results:
  `code` one of `no_config`, `disabled`, `no_results_viz`,
  `no_results_dir`, `no_species`, `missing_dbs`, `running_realtime`,
  `running_batch`, `waiting`, with `severity`, `title`, `headline` and
  `detail` in Dash's words) or `error` (`message` says why).
- `sample`, `scope_text` and `criteria_text` (the scope note and the status
  thresholds, as Dash writes them), and `batch` (`available` is false
  without per-batch files; `mode` and `batch` are what was applied;
  `options` the newest batches first, at most 100, as `{label, value}`;
  `overflow_text` states how many more exist).
- `blast_state`: `results`, `not_run` (the method is minimap2 and no BLAST
  result exists), `none` (results exist, none of them BLAST) or
  `sample_without_results` (this sample has none; `blast_message` says how
  many results other samples hold), with `blast_title` and `blast_message`
  when there is no BLAST result to show.
- `rows`: the BLAST-class results in the parser's order. Each has `key`
  (unique), `sample_id`, `taxid` (the pipeline's: the database taxid on a
  flextaxd/GTDB build), `species` ("taxid N" when no name is known),
  `method`, `status` (`confirmed`, `partial`, `low`, `no_data`, `failed`)
  with `status_rank` (Confirmed first, Failed last), `badge` and
  `explanation`; `total_reads` (null when it was not recorded),
  `validated_reads`, `reads_text` ("N of T" or "N of --"),
  `percent_validated` and its text; the mean, minimum and maximum identity
  with `identity_text` and `identity_range_text`;
  `identity_below_reference` (null when not measured); the mean alignment
  length and the read alignment with their texts; `reference_accession`,
  `reference_length` and `detail_text`. A value not measured is null and
  "--", never 0.
- `blast` and `minimap2`: the summary of each method class (`confirmed`,
  `partial`, `low`, `no_data`, `failed`; `checks`, the (sample, organism)
  pairs, and `species`; `reads_validated`, `reads_total` over the recorded
  totals, `checks_without_total`; `checks_text`, `reads_text` and
  `failed_text`). The coverage rows themselves are not sent. Since plan 3f
the `minimap2` summary counts a "both" check once: a pair's minimap2 record
stands for the check, and a "both" row only when the pair has no minimap2
record (correction V13).
- `status_filters` and `sort_options` (`{label, value}`; the filter offers
  the status words and Failed), `reference_identity` (90, the identity
  floor of Confirmed) and `reference_label`, `identity_below_reference_text`,
  `identity_chart_empty_text` (why the chart has no bar), `chart_keys` (the
  results the chart draws, at most 100: the lowest mean identities when more
  were measured) and `chart_remainder_text`, and `read_groups` (the per-read
  selector's sample sections: `sample`, `count`, `header`, `label`).

The CSV export holds the view's BLAST-class results with the columns of
Dash's Export Report; a view that is not `ok` gives a file that states its
state and message.

The per-read routes name a result by its sample and its taxid, used only
after the taxid is found among that sample's BLAST results in the view the
query selects (HTTP 404 otherwise, and no file opened). The detail always
describes the run so far: it reads the run-so-far BLAST file of that result,
and from the single-batch view it carries `horizon_note`. `reads`, built by
`gather_reads` (`viewmodels/validation_reads.py`):

- `state`: `ok`, `no_reads` (no file or no reads in it; from the
  single-batch view also a result the run-so-far file does not hold yet) or
  `error` (a file that could not be opened or parsed), with `message`.
- `key`, `species`, `total_reads` (the reads, best hit per read, that the
  histograms and the confidence call cover); `confidence_level` (`high`,
  `moderate`, `low`, or empty), `confidence_score` and their texts,
  `confidence_reasons` and `confidence_help` (what the call weighs). The
  call weighs the reads' mean identity, their agreement on one reference
  subject, the number of reads and the share of the reference covered as
  minimap2 measured it (taken from the coverage result of the same pair
  when the BLAST result has none); without a measurement that component is
  left out and the reasons say so.
- `histograms`: identity, alignment length and bitscore, each 30 bins
  (`edges`, `counts`, `labels`) over every read.
- `top_subjects` (the first 20 reference subjects by reads, with their mean
  identity and its text), `subjects_total` and `subjects_remainder`.
- `page`: `offset`, `limit` (50), `total` and `rows` (`qseqid`, `sseqid`,
  `pident`, `length`, `bitscore`, `evalue`, `qcovs`, each decimal with its
  text; E-values with two significant digits), best hit per read by
  bitscore, descending; `sampled_note` when the table holds only the top
  5,000 reads.

The TSV export holds every read's best hit, not only the reads the table
shows.

At 129 watched organisms by 24 samples (3,096 BLAST results) a response was
2,176,133 bytes, about 703 per result; at 129 by 2, 174,389 bytes; a reads
page of a 50,000-read result 14,389 bytes (2026-11-30;
`docs/audit/react-validation-phase3e-2026-11-30.md`).

### Validation: Genome Coverage and Consensus

Added by plan 3f (2026-12-01). The Validation page's Genome Coverage and
Consensus sub-tabs. The routes follow the rules of the section above: one
hub snapshot per response, the sample found in the hub's list before any
loader, page data computed in the request thread, a failure or a view the
response model refuses the view's `error` state, and nothing answered 422.
Every validation route's error message names the exception's type only
(for example "The coverage file could not be read: PermissionError."); the
exception text is logged once per message.

| Route | Query | Answer |
|---|---|---|
| `GET /validation/coverage`, `GET /samples/{sample}/validation/coverage` | `view`, `batch` | the coverage section |
| `GET /validation/coverage/export`, `GET /samples/{sample}/validation/coverage/export` | `view`, `batch` | CSV, `coverage_validation_<sample or all_samples>.csv` |
| `GET /samples/{sample}/validation/{taxid}/coverage` | `view`, `batch`, `min_mapq`, `depth` | one result's plots and statistics |
| `GET /validation/consensus`, `GET /samples/{sample}/validation/consensus` | none | the consensus view |
| `GET /samples/{sample}/validation/{taxid}/consensus.fasta` | none | the FASTA, `text/plain`, attachment `<sample>_taxid<taxid>_consensus.fasta` |

`min_mapq` is an integer from 0 to 60 (default 0) and `depth` an integer from
1 to 1000 (default 10), read by `normalise_coverage_query`: a text that is
one integer (optional sign, 1 to 9 ASCII digits) outside the range takes the
nearest bound, anything else (a decimal, a repeated parameter) the default.
The response states `applied_min_mapq` and `applied_depth`. The browser
checks the two numbers before Apply by the same rule
(`tests/fixtures/api/rules.coverage_numbers.json`).

The section (`ValidationCoverageResponse`: `epoch`, `results_dir`, `sample`,
`scope_text`, `criteria_text`, `batch`, `section`), built by
`coverage_section` (`viewmodels/validation_coverage.py`) over the Validation
view of the same query:

- `state`, `message`, `diagnosis` as the Validation view's;
  `coverage_state`: `results`, `not_run` (the method is BLAST only; it
  takes precedence, as in Dash), `none_confirmed` (results exist, none of
  them coverage-class), `sample_without_results`, or `none` (a diagnosis
  or an error, worded in coverage terms), with `coverage_title` and
  `coverage_message` in Dash's words ("Coverage Not Run", "No Coverage
  Confirmed", "No Coverage Data").
- `summary`: the coverage-class summary, one check per (sample, taxid).
- `cards`: one per check, ordered by status rank, then measured genome
  breadth, then per-read query coverage (V15); each with `badge`,
  `explanation`, `reads_text`, `percent_validated` and its text,
  `identity_text`, the metric Mapping Confidence (`metric_label`,
  `metric_text`, "--" when the result carried no MAPQ, `metric_hint`) and
  `genome_breadth` with `genome_breadth_text` (V14).
- `selector` and `entries`: the result choice, a sample and then that
  sample's results, with labels decided in Python (a nameless result is
  "taxid N"; an NCBI taxid names a result only where the database's taxids
  are NCBI's).

The CSV holds the cards' rows; a value not measured is an empty cell,
`coverage_breadth` is a percentage and `genome_breadth` the fraction the
results hold.

The detail (`ValidationCoverageDetailResponse`: `epoch`, `results_dir`,
`detail`), built by `gather_coverage_detail`
(`viewmodels/validation_coverage_detail.py`). The taxid must be among that
sample's coverage-class results in the view the query selects (HTTP 404
otherwise, and no file opened). The PAF is the one the file rule names:
`validation/minimap2/<sample>_taxid<tid>.paf`, then
`on_demand_validation/<sample>_<tid>_ondemand.paf` (written by versions before
plan 4g); in the single-batch view
`validation/minimap2/batch/<sample>_taxid<tid>_<batch>.paf`.

- `state`: `ok`, `filtered` (no alignment passes the MAPQ filter), `no_paf`
  or `error`, with `message` in Dash's words.
- `depth`: at most about 5,000 smoothed depth points (`x` integer
  positions, `y`), `below` the stretches under the threshold as `{start,
  end}` (at most 50; stretches closer than the drawn span divided by 600 are
  joined, and `below_note` states it), `x_range` (the amplicon zoom, or
  null), `title`, `x_label`, `y_label`, `threshold_label`, `below_label`,
  `listed` and `table_note` (whether the hidden table lists the points, and
  why not).
- `cumulative`: the share of the reference at or above each depth, with its
  `note` for concentrated coverage.
- `histogram_edges` (51 edges, 50 bins up to the 99th percentile of covered
  depth), `histogram_counts`, `histogram_labels`, `histogram_mean` and its
  label, and `histogram_note` naming the positions deeper than the last bin
  (V16).
- `stats` (`label`, `value_text`, `tooltip`), `interpretation_level`
  (`good`, `partial`, `low`, `none`) and `interpretation_text`, `caveat`,
  `reference_text`, and `horizon_note` in the single-batch view.

The derived numbers are kept per PAF version and MAPQ filter (at most 16
entries; the depth threshold is applied to the kept points per request), so
a threshold change parses nothing. At a 5 Mbp reference at about 50x a first
request took 343 to 354 ms and a memo hit 2.62 to 4.27 ms (median of 20,
load about 7), and the response is 77,445 bytes (2026-12-01;
`docs/audit/react-validation-coverage-phase3f-2026-11-30.md`).

The consensus view (`ValidationConsensusResponse`: `epoch`, `results_dir`,
`consensus`), built by `gather_consensus`
(`viewmodels/validation_consensus.py`) from the run-so-far results:

- `state`, `message`, `diagnosis`, `sample`, `scope_text`, `criteria_text`;
  `consensus_state`: `results`, `not_generated` (validation ran without
  consensus generation), `sample_without_results` or `none`, with
  `consensus_title` and `consensus_message` (V17).
- `rows`: per result `key` (`"{sample}|{taxid}"`), `sample_id`, `taxid`,
  `species`, `label`, `has_sequence`, `warning` (no consensus), `badges`
  (`label`, `text`, `level`: `neutral` or `caution`; "Masked (N)" is a
  caution above 10% of the consensus, V19), `caption`, `caution_text`,
  `fasta_available` (a regular file the opener will serve) and `fasta_note`.
- `groups` and `default_key` (the first result with a sequence).

The FASTA is opened from the results folder's descriptor one component at a
time without following a link, as the Reports page's files are
(`reports_loader.open_file_beneath`), and only a regular file inside
`validation/consensus/` is served, streamed with the report files' headers
(sandbox CSP, `nosniff`, `no-store`) and the attachment header (V21). Any
other answer is HTTP 404 with a sentence.

At 129 watched organisms by 24 samples (3,096 coverage checks) the coverage
section was 1,944,602 bytes, about 628 per card; one sample 81,777 bytes; a
recorded ceiling of 2,140,000 bytes is pinned by
`tests/test_api_validation_coverage.py::test_the_coverage_section_ceiling_at_129_x_24`.

### Readiness

The readiness checklist (`ReadinessChecker`: database, pipeline, container
runtime, watchlist, disk and network checks) is computed by one service in
the app process (`ReadinessService`, `viewmodels/readiness.py`), whose
result the dashboard's checklist shows as well; the state hub reads that
result and never runs a check. A check runs when a configuration whose
inputs were not checked in the last 60 s is submitted (by the dashboard or
by a change of the active configuration), once a minute while a
configuration is held, after a genome download, and when the operator
clicks Check Everything.

`checked` is false until a first check has run; `summary`, `checks` and
`ready` are then empty or false and `computed_at` (seconds since the epoch)
is null. `summary` counts `total`, `passed`, `failed`, `critical_failures`
and `warnings`. Each check carries `name`, `passed`, `severity`
(`critical`, `warning` or `info`) and `message`. `error` is set when the
check itself failed. `blocks_start` is what the Start gate
(`readiness_blocks_start`) would answer for the state the readiness service
holds and the active configuration: the name and message of each failed
critical check, the "not checked" message, or an empty list when a start
would proceed (also when the operator has set `start_without_readiness`).
It is not the answer the dashboard's Start gives at that moment: the Start
callback reads its tab's copy of the checklist, which follows the service
on that tab's polling interval (10 s during a run, 60 s otherwise, paused
while the tab is hidden), so the two can differ for up to one interval.

`badge` is `{label, level, note}`, the label the dashboard's header pill
shows for the same state, decided by `readiness_badge`: `level` is `ready`
("Ready"), `blocking` ("<n> blocking", critical checks failed), `warning`
("<n> warning(s)"), `unknown` ("Unknown", the check itself failed; `note` is
"Error: <error>"), `unconfigured` ("Not configured") or `checking`
("Checking...", also before a first check). It names what is wrong rather
than a passed/total count, which operators read as a count of failures.
`note` is set only for the last three. A client shows `label` verbatim and
chooses colour and icon from `level`.

### The write guard

Every route under `/api/v1` whose method is not `GET` or `HEAD` takes one
dependency, `api/write_guard.require_write` (decision record
`docs/decisions/0014-writes-need-a-launch-token.md`;
`tests/test_write_guard.py::test_every_api_write_route_takes_the_guard`
fails on a write route without it). A write is accepted only when all four
checks pass, in this order; otherwise it answers 403 with `{"detail":
"<sentence>", "code": "<cause>", "reload": <bool>}` (`WriteRefusalView`),
`X-Content-Type-Options: nosniff` and `Cache-Control: no-store`, and
changes nothing. `code` names the check that refused: `loopback` (1, and a
network address in 2), `host` (2), `origin` (3), `token` or `restart` (4),
`guard` (no guard installed). `reload` is true for `token` and `restart`
only, the causes a reload of the page removes; a client offers Reload only
then:

1. The peer address is loopback (`127.0.0.0/8`, `::1`, or an IPv4-mapped
   loopback address). Writes are loopback-only whatever the bind address:
   "Changes can be made only on the machine running Nanometa Live."
2. `Host` is `127.0.0.1`, `localhost` or `[::1]` with the server's port.
   A non-loopback name that is the `--host` value, or an IP literal under a
   wildcard bind, is answered with the loopback sentence; any other name
   with "The change was refused because the request was addressed to a name
   this server does not accept for changes."
3. `Origin` equals `<scheme>://<Host>` of the request (case-insensitive).
   An absent `Origin` and `Origin: null` are refused: "The change was
   refused because it did not come from a page of this server."
4. The cookie `nanometa_write_<port>` carries this process's token
   (compared with `hmac.compare_digest`). No cookie: "The change was
   refused because this page holds no permission to make changes. Reload
   the page to continue." A token of an earlier process: "The server was
   restarted since this page was loaded. Reload the page to continue."

The token is `secrets.token_urlsafe(32)`, made once per process. The `/v2`
page answers set it as `nanometa_write_<port>=<token>; Path=/api/v1;
HttpOnly; SameSite=Strict` (no `Domain`, no `Max-Age`), and only to a
loopback peer with an accepted `Host`; the cookie is named per port because
browsers do not separate cookies by port, and two instances on one machine
would otherwise overwrite each other's. A browser `fetch` with
`credentials: 'same-origin'` sends it. A test client obtains it with
`TestClient(app, base_url="http://127.0.0.1:8050", client=("127.0.0.1",
50000))` and `client.get("/v2/")`, and writes with `Origin:
http://127.0.0.1:8050`.

uvicorn takes `X-Forwarded-For` only from a loopback peer
(`forwarded_allow_ips="127.0.0.1,::1"`). A reverse proxy on the same
machine therefore makes every client look loopback; setting
`FORWARDED_ALLOW_IPS` to a wider set lets a client name its own address.
Neither is a supported deployment of the write routes.

Dash's own POST routes (`/_dash-update-component` and the rest) take a
same-origin check (`app/utils/same_origin.py`, a Flask `before_request`),
not the token: a request whose method is not `GET`, `HEAD` or `OPTIONS` is
refused with 403 and "The request was refused because it did not come from
a page of this server." unless its `Origin` equals `<scheme>://<Host>` and
the name in `Host` is a loopback name, the `--host` value, or (under a
wildcard bind `0.0.0.0` or `::`) any IP literal or one of the machine's own
names (`socket.gethostname()`, its `.local` form and `socket.getfqdn()`;
confirmed by the project owner on 2026-12-03). A Dash page served to a
network address passes this check, and every Dash action that changes
something refuses it in the callback itself ("Change refused" with the
sentence "Changes can be made only on the machine running Nanometa Live."):
Start, Stop, the configuration controls, the bundle
import, export and verify, on-demand validation and its Cancel, Acknowledge, Export Results, the QC plot export,
watchlist edits and every changing action of the Preparation tab. A page
from another computer can look but not change anything.
dash-renderer shows nothing for a
refused callback, so the server logs the first refusal for each `Host` with
its reason and the names accepted. A reverse proxy in front of the Dash
interface must pass the original `Host` and `Origin` headers unchanged.

### Run control

`POST /api/v1/run/start` launches the configuration service's configuration
(the one the other routes describe, and the one Dash's Start launches); the request carries none. Its JSON body is
optional: `{"decision": null | "archive" | "continue", "outdir": null |
string, "key": null | string}`. A missing or empty body, or `null`, is a
first press. Every request re-decides from the server's state through
`viewmodels.run_control.plan_start`, the function Dash's Start, collision
decisions and Stop also call: configuration, visualization-only mode,
readiness, the results folder, a start or stop in progress, a pipeline of
an earlier session still writing the folder, and the results already there.

| Status | Body | When |
|---|---|---|
| 202 | `{epoch, outdir, job, collision: null, refusal: null}` | A launch began; `outdir` is the folder the run writes to; `job` follows it (null when no job could be made; the run status reports the run) |
| 409 | `{epoch, outdir, job: null, collision, refusal: null}` | The folder already holds results of an earlier run, and no decision for this description was sent |
| 409 | `{epoch, outdir: null, job: null, collision: null, refusal}` | Refused (table below) |
| 403 | `{"detail": "<sentence>", "code", "reload"}` | The write guard refused it |

The route answers within the request (the suite pins 200 ms with a backend
whose start blocks; measured at 2.2 ms median); the launch runs in the
backend's start transition, which the job follows. It never answers 500 or
422: a body that cannot be read, an unknown `decision` and an `outdir` or
`key` that is not text are the refusal `not_understood`, and an exception
while deciding is the refusal `unexpected`, naming the exception's type
only.

The collision is a two-step exchange. The first press answers 409 with
`collision`: `outdir`, `found` (the result subfolders that hold files),
`has_metadata` (a run record `.nanometa.run.json` is on disk),
`input_match` and `watchlist_match` (against that record; null when not
known), `settings_rows` (at most six "<label>: <before> -> <after>" rows,
with the arrow character, and "...and N more"), `sections` (each `{level,
heading, sentence}`, `level` `danger` or `warning`), `resume_text` (null
when Continue is not offered), `archive_text`, `cancel_text`,
`can_continue`, `key` and `notice`. The second request sends the
`decision`, the `outdir` and the `key` the dialog showed. The server
decides everything again; when the folder or the description changed it
answers 409 with the new description and `notice` "The results folder
changed since this dialog opened; review and choose again.", and acts on
nothing. `archive` moves the result subfolders into `_archive_<time>/` and
starts a fresh run, both inside one backend start transition, so two
decisions in flight cannot both archive; nothing is archived while another
pipeline writes the folder. `continue` starts with `-resume`; it is offered
(`can_continue`) and accepted only when the folder has a run record and the
recorded input (input folder, sample handling, processing mode, Kraken2
database) is the configuration's. Cancel is not a server decision: the
client sends nothing.

| `code` | `level` | `title` | Sentence |
|---|---|---|---|
| `no_config` | danger | Error | "No configuration loaded. Please load or configure settings first." (a decision: "No configuration loaded.") |
| `visualization_only` | info | Not available | "Not available in visualization mode - displaying existing results only" |
| `not_ready` | danger | Not ready to start | The readiness checklist's failing rows, framed by `start_gate.refusal_message`; for a result never computed, "Readiness has not been checked yet. ..." in the same frame |
| `readiness_other_config` | info | Readiness is being checked | "The last readiness check describes a different configuration. This configuration is being checked now; start again when the check has finished." |
| `in_progress` | info (first press), warning (decision) | Please wait / Already in progress | "A start or stop is already in progress." |
| `in_progress` | info | Analysis running | "An analysis is already running." |
| `import_running` | warning | Bundle import running | "A bundle import is running; start the analysis after it ends." (plan 4f) |
| `validation_running` | warning | On-demand validation running | Names the organism; for a validation whose application has ended, also its Nextflow process id (plan 4g) |
| `orphan` | danger | A pipeline from an earlier session is still running | `BackendManager._orphan_message`: names the folder, the Nextflow PID and its start, and "kill <pid>" |
| `no_folder` | danger | Results folder unknown | "Could not determine the results folder for this run. Set the Run name or the Results folder in the Configuration tab and try again." |
| `resume_without_record` | danger | Resume not allowed | "This folder has no Nanometa Live run record, so resuming could clobber unrelated data. Choose 'Move existing & start fresh' or cancel." |
| `input_differs` | danger | Resume not allowed | "Continuing would mix results from two different inputs. Move the existing results to a subfolder, or choose another results folder." |
| `not_running` | info | Nothing to stop | "No analysis is running." (`POST /run/stop` only) |
| `not_understood` | warning | Not understood | "The decision was not understood; open the dialog again." |
| `unexpected` | danger | Not completed | "The start could not be completed: <exception type>." (or "The stop ...") |

A refusal for readiness (`not_ready`, `readiness_other_config`) also
submits the configuration to the readiness service, so a second press
after the check passes. After a launch the service holds the launched
configuration with its folder, so the pages follow the run after it ends.

`POST /api/v1/run/stop` takes no body. It answers 202 with `{epoch, job,
refusal: null}` when a stop began, 409 with `{epoch, job: null, refusal}`
when nothing is running (`not_running`) or a start or stop is in progress
(`in_progress`), and 403 from the guard. Stop asks no readiness check.

The colour of a refusal and of a collision section is its `level`; a client
maps no colour from a code.

### Configuration

Plan 4b (2026-12-03; decision records 0012 and 0014). The process holds one
configuration, in `api/config_service.ConfigService`: a dict, a version
`"<boot id>-<n>"` (the boot id is 32 random bits per process, so a version
does not repeat in practice across a restart) and the name of its source (the boot file, a
loaded preset, or "Default Configuration"). Dash's Configuration tab, the
hub, the readiness service, every route and both Starts read it.

**Reads are loopback only.** `GET /config`, `/config/presets`,
`/config/path-check` and `/config/folders` take
`write_guard.require_local_read`: the peer must be loopback and `Host` a
loopback name with the server's port (so a page on a rebound DNS name is
refused). Otherwise 403 `{detail, code: "loopback", reload: false}` with
"The configuration can be read only on the machine running Nanometa
Live.". The configuration names every data path and the pipeline source.

**Writes take the write guard** (section "The write guard"). Apply, Reset
and Load carry the `version` the page edited. The view's `edit_version` is
the version of the last change other than the offline switch (offline mode
is not a form field), and a page dates its draft with it, so the switch
does not make a draft stale. A version accepted is one of this process
from the edit version to the current one; any other (absent, a number, an
older text) answers 409 `{stale: {view, message}}` with the current view
and "The configuration was changed elsewhere since this page loaded it.
Review the current values and apply again.", and changes nothing.

`PUT /config` takes `{version, values: {key: text | bool | [text]}}`,
with only the keys the page edits (the registry's keys; the pipeline source
as `pipeline_source_type`, `pipeline_branch`, `pipeline_local_path`).
`viewmodels.configuration_apply.parse_config_values` reads each value by
its field's grammar (integer, integer or empty, decimal in a range, choice,
path, list, switch); a number's grammar is stated in
`tests/fixtures/api/rules.config_numbers.json`. A refusal answers 409
`{refusal: {title, message, level, fields: {key: sentence}}}`, every
refused field at once, each sentence naming the field by its label, and
changes nothing. An accepted Apply answers 200 `{view, notice}`, the notice
being Dash's toast as data ("Changes Applied", or "Changes Applied (run in
progress)"). A folder is checked on disk only when the Apply edits it or a
key it is checked against; the input folder and the database must always
be named. During a run the run's folders (`results_output_directory`,
`results_dir_override`, `nanopore_output_directory`) are kept from the
launched configuration, and the notice states which settings act now (the
display settings, the watchlist, the negative controls and the minimum
reads) and which wait for the next Start.

`POST /config/reset {version}` restores the defaults, keeping the
session's identity keys (`data_dir`, `project_dir`, `offline_mode` and the
others), the folder Open Results shows, and the run's folders during a run.
`GET /config/presets` lists `{name, label, saved_at, deletable}`, newest
first, by file name and modification time (no file is opened);
"last-session" reads "Last Session (auto-saved)" and is not deletable.
`POST /config/presets {name}` saves the applied configuration under a
sanitised name (`[A-Za-z0-9 _.-]`, at most 80 characters; "last-session"
and dot-only names refused) and changes neither the configuration nor the
version. Load and Delete find the name in the listing first: an unknown
name is 404 `{detail}` before the body is read. Load keeps the identity
keys and does not change the offline mode; a loaded configuration that
names an input folder and a database leaves visualization-only mode (the
rule an Apply follows), otherwise the folder Open Results shows is kept. `PUT /config/offline
{offline}` initialises offline mode once in the process and persists it,
as Dash's switch does.

`GET /config/path-check?field=&text=` answers the feedback a path earns in
that field: `{field, feedback: {level, sentence} | null}` (`level` ok,
info, warning or danger; null for an unknown field or an empty text).
`GET /config/folders?path=` (or `?field=` to start at the field's value,
else the home directory) lists the directories inside one directory:
hidden ones left out, sorted, at most 500, `more` stating the rest and
names that are not valid text, `error` with Dash's sentences ("Directory
does not exist.", "Permission denied. Cannot access this directory.").
A listed link to a directory carries `link: true` and is named as chosen.

The view (`ConfigurationViewModel`) is `{version, groups, derived_results_folder,
run_pinned, pinned_note, offline, source_name, edit_version}`; each group `{title,
advanced, note, tooltip, fields}`; each field carries its label, help,
tooltip, kind, `value_text` (the stored value as the page sends it back),
options, bounds (`minimum_exclusive` included), `enabled`, `note` and
`note_level`, `note_follows`, `shown` and `shown_when`, `by_mode` (each
processing mode's enabled state, help and held value), `refusal` (the
sentence a refused number reads) and `browse`. Every word comes from
Python (`viewmodels/configuration.py`, `configuration_fields.py`,
`configuration_groups.py`).

No configuration route answers 422 or 500: a body that is not a JSON object
is a refusal, an exception a refusal naming its type only (logged once per
message), and every answer is ASCII-escaped JSON. Every route answers
within 200 ms (measured in the suite, `tests/test_api_configuration.py::test_the_routes_answer_within_200_ms`).

### Jobs

A job follows the long part of a write. `JobView` is `{id, kind, state,
progress_text, outcome_text, started_at, ended_at, cancellable}`: `kind` is
`start`, `stop`, `export`, (plan 4d) `watchlist_import`,
`watchlist_verify` or `watchlist_lookup`, or (plan 4e) `preparation`,
`genome_download` or `genome_import`, or (plan 4f) `bundle_export`,
`bundle_verify` or `bundle_import`, or (plan 4g) `on_demand_validation`;
`state` is `queued`, `running`, `done`,
`failed` or `cancelled` (plan 4c); `cancellable` is true for a job that
`POST /jobs/{job_id}/cancel` can ask to stop (an export, a watchlist
verification, the three preparation kinds, an on-demand validation, a bundle
export and a bundle verify are, and a bundle import until it starts to copy: from then on
`cancellable` is false and the cancel route answers 409 `not_cancellable`
with the job's own sentence, "Copying into this installation; this step
cannot be cancelled.");
`progress_text` is set while it runs ("Starting the pipeline...",
"Stopping the pipeline; this can take up to 30 seconds."); `outcome_text`
is the outcome sentence once it ended; `started_at` (submission) and
`ended_at` are ISO 8601 UTC, `ended_at` null until it ends.

The outcome is the backend's sentence (for a start that archived, it ends
with "Previous results archived to <path>"; for a Continue that found no
earlier work directory, with "No earlier work directory was found, so the
run started fresh."). A sentence the backend builds from an exception's
text ("Error acquiring lock", "Invalid JSON configuration", "Setup error",
"Invalid YAML configuration", "Start error", "Stop error", "Docker error",
"Error checking Docker", "Error checking Conda") keeps its prefix and reads
"<prefix>: see the log." (a trailing archive note is kept); the full text
is logged once. The held-lock refusal ("Another pipeline is already running
in this directory. Lock file: <path>") ends there: the lock's record that
follows it (user, host name, PIDs) is logged and shown in Dash's toast, not
in the job, which a network page can read. A job whose function raised
reads "The <kind> could not be completed: <exception type>.". A write that
the browser has not had answered after 30 s is abandoned by the React page
and shown as a request that could not be completed.

A job's record is kept for 10 minutes after it ends, at most 50 jobs, and
a restart of the server forgets every job; `GET /jobs/{job_id}` for a job
not kept answers 404 with "This job is not known to the server. A job's
outcome is kept for 10 minutes after it ends, at most 50 jobs are kept, and
a restart of the server forgets every job.". A client treats `job.progress`
and `job.done` as signals to refetch the job; the record holds the outcome
before `job.done` is published.

Cancel is cooperative. `POST /jobs/{job_id}/cancel` (write guard) marks a
queued or running cancellable job; a queued job ends `cancelled` at once and
never runs, a running job ends `cancelled` at its next progress report, with
the outcome "Cancelled; nothing was kept.". The answer is 202 with the job,
409 `not_cancellable` for a kind that cannot be cancelled, 409 `ended` for a
job already over, and 404 for an unknown job. A cancel that arrives after
the job's last progress report is not seen and the job ends `done`.

### Export

`POST /exports` starts the export of the open results folder as a job of kind
`export`; `folder` is the destination by its full path (`~` is expanded) and
each export writes a new subfolder `nanometa_report_<YYYY-MM-DD_HH-MM-SS>`
(`_2`, `_3`, ... when the name is taken) holding `report.html`,
`summary.json`, `metadata.json` and, with `include_raw` (default true),
`raw/`. Any folder on this computer that exists or can be created and is
writable is accepted, except one inside a result folder the export copies
into `raw/` (it would copy itself); the route checks it before the job
starts, with the rule Dash's export also applies
(`core/export/destination.check_destination`). A refusal is 409 with
`code`, `title` and `detail`: `no_results` (no results folder open, folder
missing, or no Kraken2 report yet), `folder_missing` (an empty folder),
`folder_relative`, `folder_not_folder`, `folder_not_writable`,
`folder_in_copied`, `busy` (one export runs at a time; the sentence names
its folder and says its progress and Cancel are in the Dashboard's Export
Results dialog), `not_understood` and `unexpected` (the exception's type
only). The route never answers 422 or 500, answers within
200 ms and adds nothing to a hub tick.

The report screens the watchlist the Dashboard's verdict screens (the
process's live watchlist manager, read inside the job). A watchlist that
cannot be loaded, a screen that fails, or active watched entries with no
Kraken2 report read (a report that exists but cannot be read is accepted
by the check above) give a report that reads NOT SCREENED with the reason
beside it; the job still ends `done` and its outcome says the report is not
screened ("It is not screened: no Kraken2 report could be read.").

The job's outcome (`GET /jobs/{id}`, readable by any page) names no folder
and carries only an exception's type ("The report was written.", "It is not
screened: the watchlist could not be loaded (OSError).", "The report could
not be written (OSError). Nothing was kept."). `GET /exports/{export_id}`
(this machine only) returns the full sentence with the folder and the
reason, the subfolder as `folder` once written, and `report_available`.
`GET /exports/defaults` returns `<results>/reports` as `folder`, or an empty
text when no results folder is open, and as `running` the export whose job
has not ended, so a page that did not start it, or lost it in a reload,
can follow it and cancel it. The three export reads are refused to another
computer with 403 and the sentence "Exports can be read only on the machine
running Nanometa Live."

An export is kept in a registry of at most 20, oldest dropped, for the life
of the process. The registry is not cleared at a run boundary, so the
download outlives the job's record (10 minutes); after a restart the export
is unknown (404 with a sentence saying that its outcome is unknown and that
an export running at the restart may have left a partial subfolder); a
finished report stays on disk.
`GET /exports/{export_id}/report.html` serves the folder's file unchanged
through the confined walk (a regular file inside the subfolder, reached
without a link), with the report files' sandbox policy, `nosniff` and an
attachment header; links in a downloaded copy to the pipeline reports and
raw files are relative to the folder and work only from the report in it.

Cancel (`POST /jobs/{job_id}/cancel`) stops the export at the next stage or
after the file being copied (checked at most every 0.5 s of copying),
removes the subfolder and ends the job `cancelled`. A full or read-only
destination ends the job `failed` and removes the subfolder.

`GET /taxonomy/export.html` and `/samples/{sample}/taxonomy/export.html`
take the page's query (normalised as `/taxonomy`) and return the drawn
figure as one HTML file with title, caption and legend, plotly.js inlined
from the local bundle and no CDN reference. They are read-only and take no
write guard; every 404 (no chart, no local plotly.js, an unknown sample)
carries `nosniff`. The QC plots are not an API route: the page makes the four PNG
files in the browser from the drawn charts.

### Watchlist

Plan 4d (2026-12-04). One service owns every watchlist change, for Dash and
the API (`core/watchlist/service.py`), and writes it to the project's state
file `<project>/.nanometa/watchlist_state.yaml` before it answers: a change
that cannot be written is not made (409 `not_saved`, naming the exception's
type only). The watchlist is therefore kept across restarts. An entry is
named by its `entry_id`, a stable id derived from its NCBI taxid, database
taxid and name, never by its position or load order.

`GET /watchlist?q=&page=&show=` returns `{state, message, stats, lists,
invalid_files, invalid_files_sentence, entries, query, page, pages,
page_size, total_matches, empty_sentence, version, startup_note,
shared_note, index_missing_sentence, genome_note, validation_note, offline,
disable_all_sentence}`. `stats` holds Total, Active, Validated (switched-on
entries) and the four threat counts; `lists` the built-in lists in Dash's
quick-start order, then the project's and the operator's lists, each with
`enabled`, `entry_count`, `deletable` (operator lists only), its file name
(never a path) and `invalid_sentence`; `entries` one page of 25 in Dash's
order (threat level, then name), searched in name, common name, taxid and
category; `show` filters by `all`, `on` or `off`. Each `EntryView` carries
its values, labels and meanings decided in Python (threat, safety level,
database match, validation, genome and BLAST database for the shown page
only), `custom`, `removable`, `editable_fields` and, when validated,
`verification` (links only when they are https URLs). Query text is
normalised, never refused: a page past the end is the last page. A failure
is `state: error` with a message naming the exception's type. These reads,
the list entries and the YAML download take no guard and are readable from
another computer, as the data pages; a file's problem is stated without its
path. Each read first takes on a change another instance wrote to the state
file (one `stat` when there is none).

Writes take the write guard. They answer 200 `{version, sentence, changed}`
(`changed` false when the watchlist was already as asked; plan 4g; `sentence`
says when the entry switched off had a present alert, which is then no longer
raised) or 409
`{code, title, detail, current}` with `title` "Watchlist not changed" and
`code` one of `invalid` (a body or field that cannot be read, a number that
is not a finite whole number included), `unknown_entry`, `unknown_list`,
`not_custom`, `builtin_list`, `changed_since_opened` and `not_saved`;
`current` (the entry as held) is sent only with `changed_since_opened`.
`confirm_alert` (title "Switch off an organism with a present alert?", or
"Switch off a watched organism?" when the results could not be read) is the
question that a star asks; see `PUT /organisms/{taxid}/watched`.
`file_not_removed` (title "Watchlist file not removed") is the one 409
after which the watchlist changed: `DELETE /watchlist/lists/{list_id}`
switched the list off (the version moved) and could not delete its file. Toggles carry the state they ask for, so sending
`enabled: false` twice leaves the entry off. `PUT /watchlist/entries/enabled`
with `{all: true, enabled}` acts on every entry, whatever a search shows.
An edit sends the values its dialog opened with (`opened`); when the entry
changed since, nothing changes and the answer carries the current values.
No route answers 422 or 500; every route answers within 200 ms.

The import, the verification and the lookup are jobs (section "Jobs"). An
import's body is the YAML file, at most 5,242,880 bytes (`too_large`), named
by `name` (reduced to a plain file name ending in `.yaml` or `.yml`); a name
of a built-in list is refused (`builtin_collision`) and an existing name is
refused with `exists` and a sentence offering Replace (send again with
`replace=true`). A verification checks every entry (`scope: all`, on or
off, as Dash) or the named ones (`scope: entries`) against the ticked
`databases` (`ncbi`, `gtdb`; none is `no_databases`); one runs at a time
(`busy`); it can be cancelled, and a cancelled verification applies
nothing. A lookup's candidates are read with `GET /watchlist/lookups/{job_id}`
on this machine only (403 "Lookups can be read only on the machine running
Nanometa Live." from another computer); its `lookup` record is what
`POST /watchlist/custom` takes as `lookup`. Job refusal codes:
`invalid`, `invalid_name`, `too_large`, `builtin_collision`, `exists`,
`no_databases`, `unknown_entry`, `no_entries`, `busy`, `no_service`,
`unexpected`. A job's outcome names no path. In offline mode verification and
lookup use cached data only and say so.

A change moves the watchlist service's `version` (`"<boot id>-<n>"`); the
hub then publishes `config.changed` with `watchlist_version`, so open pages
refetch within one event.

### Preparation

Plan 4e (2026-12-04). Every preparation, from these routes, Dash or
`nanometa-prepare deploy`, runs the same eight stages
(`MobileLabPreparer.run_stage`, `run_all`), takes the installation's
preparation lock (`<data_dir>/preparation.lock`) and writes each stage's
last record to `<project state>/preparation_results.json`. A second
preparation is refused at once, naming who runs; it is never queued. The
stages, by their `stage` values: `verify_db`, `build_index`,
`generate_mappings`, `download_genomes`, `build_blast_dbs`,
`cache_taxonomy`, `check_tools`, `readiness_check`.

`GET /preparation?page=&show=` returns `{state, message, stages, database,
genomes, tools, offline, running, delete_all, delete_refused}`. Each of the
eight `stages` carries its `label`, its last `record` (`{level, sentence,
details, counts, finished_at}`, `level` one of `done`, `warnings`,
`failed`, `skipped`, `cancelled`) or null, `status_label` ("Not run"
without a record) and `fact`, what is on disk for it ("N of M switched-on
genomes present"). `database` names the configured database by its folder
name only, states whether it is complete, its profile (detected or
overridden), the mapping counts and their text, the last scan and the
coverage warnings. `genomes` holds the counts for the switched-on
watchlist (`wanted`, `present`, `missing`, `with_blast`, `size_text`) and
one page of 25 of the missing or present list (`show` `missing`, the
default, or `present`); each row names its organism and genome taxid, and
a present row its source, kingdom, accession, BLAST database and size.
`tools` names the three tools preparation runs here (`datasets`,
`makeblastdb`, `kraken2-inspect`) and whether each was found, without a
path. `running` names the preparation that holds the lock (`{holder, what,
sentence}`), `delete_all` what Remove All would delete (`{count,
outside_watchlist, sentence}`), `delete_refused` the sentence a delete is
refused with now (an analysis running or starting, or an on-demand
validation running), else null. Query text is normalised, never refused: a
page past the end is the last page. A failure is `state: error` with a
message naming the exception's type. The route takes no guard, is readable
from another computer and names no path; nothing is added to a hub tick. A
read never builds a genome manager: it reads the held one when it serves
the folder, else the metadata file and the files on disk.

Writes take the write guard and answer within the request: 202 `{job}`
for long work, 200 `{sentence}` for a change made at once, or 409 `{code,
title, detail}`, nothing changed. Codes: `busy` (another preparation runs;
the detail names it), `offline` (a download in offline mode, refused before
any job), `running` (a delete during an analysis or an on-demand
validation), `count_changed` (Remove All's count differs; the detail states
the new count), `invalid` (a body or field that cannot be read, a path
that is not allowed), `unknown_genome` (no switched-on organism has that
genome taxid), `not_saved` (an unexpected exception, its type only). No
route answers 422 or 500.

| Route | Body or query | Answer |
|-------|---------------|--------|
| `POST /preparation/run` | `{stage, skip_existing?}`, `stage` a stage value or `all`; `skip_existing` defaults to true for `all`, false for a stage | 202, job `preparation` |
| `POST /preparation/genomes/download` | `{genome_taxid}` of a switched-on organism whose genome is missing | 202, job `genome_download` (fetch and BLAST database) |
| `DELETE /preparation/genomes/{genome_taxid}` | | 200; the genome and every BLAST file of it |
| `DELETE /preparation/genomes` | `?count=N`, the count the confirmation showed | 200; every genome in the cache, or 409 `count_changed` |
| `POST /preparation/genomes/import` | `{kind, path}`, `kind` `folder` or `archive`; an absolute path to an existing folder, or to a regular file ending `.tar.gz`, `.tgz`, `.tar` or `.zip` | 202, job `genome_import` |
| `POST /preparation/genomes/import-mapped` | `{files: [{name, taxid}]}`, names among the last import's waiting files | 202, job `genome_import` |
| `GET /preparation/genomes/unrecognised` | | `{source, files: [{name}]}`: the files the last import could not name; this machine only; held in memory |
| `PUT /preparation/profile-override` | `{taxids_are_ncbi, nomenclature}` | 200 |
| `DELETE /preparation/profile-override` | | 200 |
| `POST /preparation/readiness-check` | | 202; the readiness service checks the configuration service's configuration again |

Remove All deletes every genome in the cache, also genomes that belong to
no switched-on organism (its sentence names how many). Deletes act on the
folder the view counts (`genome_cache_dir`, else the data folder) and take
the lock. The folder browser's `GET /config/folders?mode=archive` adds the
archive files of the folder listed (`files`), for the archive import.

The three job kinds can be cancelled (section "Jobs"). A cancel is checked
between stages, genomes, BLAST builds and imported files; genomes are
fetched at most three at a time, and the fetches in progress finish while
no new one starts. A cancelled job ends `cancelled` with an outcome that
states what was kept ("Downloading reference genomes: Cancelled: 2
reference genomes were fetched before the cancel; 3 not attempted."); a
stage that started and was cancelled writes its `cancelled` record, a stage
that never started writes none. Every genome FASTA, BLAST database, index
and mapping file is written under a temporary name and renamed when
complete. Only one preparation job runs at a time, and a job that finds
the lock taken by Dash or the command line ends `failed` with the busy
sentence. A job's outcome names no path. When a job ends, the
application's mapping collection, database profile and genome list are
reloaded in its own process, and `job.done` makes the Preparation and
Watchlist pages read again. No event type was added.

### Deployment

Plan 4f (2026-12-10). A bundle export, verify and import from these routes,
Dash's Deployment tab or `nanometa-prepare export`, `verify`, `import` and
`deploy --output` run the same `BundleManager` methods. An export and an
import take the installation's preparation lock (`what` "Export bundle"
or "Import bundle"), so they are refused while a preparation, or another
export or import, runs; a verify writes only to a temporary folder and
takes none. The Deploy Offline wizard was removed.

`GET /deployment` returns `{state, message, engines, target_platforms,
running, interrupted, import_refused, export_during_run, offline}`.
`engines` holds conda, docker and singularity, each with its label,
whether its runtime was found on this machine, the platform sentence and
whether pre-warm or the image platform applies; `target_platforms` the
two image platforms (`linux/amd64`, `linux/arm64`). `running` is the
export or import that holds the lock (`{holder, what, sentence}`),
`interrupted` an import that stopped partway (`{bundle, started_at, holder,
sentence}`, the bundle's file name only), `import_refused` the sentence an
import is refused with now (an analysis running or starting, or an
on-demand validation running), else null, and `export_during_run` the
sentence the page shows before an export during an analysis. It takes no
guard, is readable from another computer, names no path and adds nothing
to a hub tick; a failure is `state: error` naming the exception's type.

`GET /deployment/defaults`, `GET /deployment/estimate` and `GET
/deployment/jobs/{job_id}` name this machine's folders and sizes: they are
refused with 403 and "Bundle folders and sizes can be read only on the
machine running Nanometa Live." unless the peer and the `Host` are
loopback. The estimate counts what the export would copy (genomes, BLAST
databases, caches, watchlists, mappings, the Nextflow plugins and, for
conda with pre-warm, the conda cache); it is held for each engine and
pre-warm until one of those folders changes. The folder browser's `GET
/config/folders?mode=bundle` lists folders and `.tar.gz`/`.tgz` files.

Writes take the write guard and answer within the request: 202 `{job}` or
409 `{code, title, detail}`, nothing started. Codes: `invalid` (a body or
field that cannot be read, a folder that is not absolute or does not
exist, a file name that is not a plain name ending `.tar.gz`, a bundle
that is not a regular `.tar.gz` or `.tgz` file), `exists` (a file of the
bundle's name exists and `replace` is false), `space` (an import:
free space below three times the bundle at the data folder), `busy` (a deployment job runs, or another process holds the lock for an
export or import; the detail names it), `running` (an import during an
analysis), `not_saved` (an unexpected exception, its type only). No route
answers 422 or 500.

| Route | Body | Answer |
|-------|------|--------|
| `POST /deployment/export` | `{folder, filename, engine, pre_warm, target_platform, replace, accept_warnings}`; `engine` `conda` (default), `docker` or `singularity` | 202, job `bundle_export` |
| `POST /deployment/verify` | `{bundle, kraken_db?}` | 202, job `bundle_verify` |
| `POST /deployment/import` | `{bundle, kraken_db, force}` | 202, job `bundle_import` |

An export writes `.<name>.<random>.partial` in the destination folder and
renames it to `<name>` only when the archive is complete; a cancel or a
failure removes the partial file and leaves an existing bundle as it was.
Cancel also ends a running child process (`docker pull`, `apptainer
pull`, a pre-warm `nextflow run`) through its process group, and a server
that stops cancels a running export (it waits at most 15 s for it). Before
the lock is taken the export job checks the free space at the destination
and in the staging folder against the estimate, and the engine's
prerequisites (a local pipeline checkout for docker, singularity and a
conda pre-warm, and a responding Docker daemon for docker): a shortfall
ends the job `done` with "Export not started: not enough free space." or
"Export not started: the selected engine's prerequisites are not met.",
the sentence that says why in the detail's `refusal`, nothing written.
These checks run in the job, not in the request, because the Docker probe
can take up to 30 s. It then runs the readiness check: critical rows end
the job `done` with "Export not started: N critical problems."; warnings the
request did not name in `accept_warnings` end it `done` with "Export not
started: N readiness warnings to confirm." and the warnings in the
detail's `needs_confirmation`, nothing written. Resending the request with
those names exports.

An import can be cancelled while it extracts and checks the bundle; at its
first write into the installation it writes a marker file and is no
longer cancellable. A marker left by an import that stopped partway is
`interrupted` in `GET /deployment` and the CRITICAL readiness row "Bundle
Import"; `POST /run/start` is refused with `import_running` while an
import holds the lock. A successful import is adopted in the server's
process (offline mode, the watchlist state, the mappings, the
configuration, the import records of the index and mapping stages), and
readiness is checked again. An import whose result is not a success ends
`failed`.

The outcomes are short sentences with no path: "Bundle written (N MB,
engine X).", "Bundle written with N warnings; it may be incomplete.",
"Safe to import.", "Importable, with N warnings.", "Would not import: N
problems.", "Imported.", "Imported with N items to act on.", "Not
imported.", and for a cancel "Export cancelled; no bundle was written." or
"Import cancelled before anything was written.". The details
(`DeploymentDetail`: `path`, `size_text`, `warnings`, `blockers`,
`action_items`, `needs_confirmation` `[{name, message}]`, `notes` `[{sentence,
level}]`, `restart_note`, `stage_links` `[{stage, label}]`, for a
database mismatch, linking the Preparation stages that rebuild the index and
the mappings, and `refusal`, why an export stopped before its readiness
check) are read through `GET /deployment/jobs/{job_id}`; at most 50
are kept, in memory. No event type was added; `job.done` makes the
Deployment page read again, and after an import also the Preparation,
Watchlist and Configuration pages.

### Event stream

`GET /api/v1/events` sends one `hello` on every connection, then the hub's
change events, and a `heartbeat` when nothing else was sent for 15 s:

| Event | Payload | Meaning |
|-------|---------|---------|
| `hello` | `{epoch, api: "v1"}` | Connected; refetch what is shown |
| `run.status` | `{status, run}` | The backend status or run state changed, or the throughput tile's state or rate text; the header and the tile are in `/run/status` |
| `results.changed` | `{epoch, results_dir}` | The results tree or the results directory changed |
| `config.changed` | `{epoch, version, watchlist_version}` | The configuration (its service `version` since plan 4b), the active watchlist or (plan 4d) the watchlist service's `watchlist_version` changed; refetch every route that depends on them (`/verdict`, `/alerts`, `/samples`, `/run/readiness`, the organisms, Dashboard, notices, report, Reports and watchlist routes). Also sent on the hub's first tick, as the other change events are |
| `samples.changed` | `{epoch, samples}` | The sample list changed; also sent on every switch of results directory |
| `verdict.changed` | `{epoch, verdict}` | The verdict or the alert panel changed |
| `readiness.changed` | `{}` | The readiness result changed (apart from `computed_at`), or it now describes another configuration; refetch `/run/readiness` and `/run/status` (its `controls`) |
| `job.progress` | `{job_id}` | A job started or its progress text changed (at most one event per 250 ms per job, the last text of a burst included); refetch `/jobs/{job_id}` |
| `job.done` | `{job_id}` | A job ended; the record already holds its outcome. Refetch `/jobs/{job_id}` and `/run/status` |
| `alerts.acknowledged` | `{}` | An alert was acknowledged, in either interface (plan 4g); refetch `/alerts`, `/verdict` and an open report |
| `heartbeat` | `{hub_age_s}` | Nothing else to send; seconds since the hub's last tick |
| `resync` | `{}` | This client's queue overflowed and events were dropped; refetch what is shown |

No other event type is sent: the hub refuses to create one outside
`HUB_EVENT_TYPES`, and the two browser clients drop any other. Job events
are published through the hub's ordered publish path
(`StateHub.publish_job_event`, under the tick lock), so they reach a client
in id order with the hub's own events; the Dash page relays them to other
tabs and does not refresh Dash for them (no `sse-tick` change).
`alerts.acknowledged` takes the same path from a thread of its own, so the
request that recorded the acknowledgement does not wait for a tick.

A client follows this contract:

- Refetch everything shown on `hello` and on `resync`. Missed events are
  not replayed: a client that reconnects receives `hello` and refetches.
  The refetch after `hello` also covers a change that landed between the
  client's last response and its subscription.
- Treat an event as a signal to refetch the routes in the table above, not
  as state. The payloads are informative; the routes are the authority.
- Expect a heartbeat every 15 s on an idle stream. A client that has seen
  no event for longer (the browser interface waits 35 s) should treat the
  stream as gone, probe `GET /api/v1/health` and refetch on an answer.
- Event ids are unique. Events published by the hub reach each client in
  the order of their ids; `hello`, `heartbeat` and `resync` are made by
  the stream for its own client and may interleave with an event in flight. Use ids for
  de-duplication and logging, not for ordering.
- Hold one stream per browser profile: an open stream holds one of the
  roughly six connections HTTP/1.1 allows per origin. The browser clients
  share it through a Web Lock and a `BroadcastChannel`, both named
  `nanometa-sse`, whose message is the event type as a string.

The state hub behind the stream ticks every 10 s when no run is active.
During a run it ticks every 1 s (2 s until 2026-11-28), or less often when
its own work is expensive (20 times the duration of its last tick, at most
10 s): 1.0 s at 2 samples; when one barcode's report arrives, about 1.3 s at
24 samples and about 5.3 s at 96; when every file of the tree changes at
once, about 1.9 s at 24 and about 7 s at 96 (measured on one machine,
2026-11-28). It ticks immediately when a start or stop begins or ends, when
the dashboard's configuration changes and when the readiness result
changes.

### The web interface at /v2

The same server serves the built React interface at `/v2`
(`nanometa_live/api/frontend.py`); these routes are not part of the OpenAPI
schema. `GET` and `HEAD` on `/v2` and `/v2/{path}` return a file of the
build when the path resolves to a regular file inside it, and `index.html`
otherwise (the interface's own routes, such as `/v2/catalogue`). Files
under `/v2/assets/` have hashed names and are sent with `Cache-Control:
public, max-age=31536000, immutable`; every other file, `index.html`
included, with `no-cache`. A missing file under `/v2/assets/` is 404. Every
`/v2` response carries `Content-Security-Policy: default-src 'self';
style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self'`
(the last source, added in plan 3b, lets the Reports page embed the MultiQC
report from `/api/v1/reports/files/multiqc` in an `iframe` whose `sandbox`
allows scripts only). Without a build
(`nanometa_live/web/dist/index.html` absent) `/v2` answers 404 with a page
naming the build command; the Dash interface at `/` is unaffected.

The page answers (`index.html` for `/v2`, `/v2/` and the interface's own
routes, not the assets) set the write cookie (section "The write guard")
when the request comes from a loopback peer with a loopback `Host` at the
server's port. `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS` on `/v2` and
`/v2/{path}` answer 405 with `Allow: GET, HEAD`, the same
`Content-Security-Policy` and `X-Content-Type-Options: nosniff`; before
plan 4a they reached the Dash mount without the policy.

## Dash Stores

Data stores available in callbacks:

| Store ID | Type | Description |
|----------|------|-------------|
| `app-config` | dict | This tab's copy of the configuration service's configuration (written from service answers); it holds no watchlist since plan 4d |
| `config-version` | dict | `{version, edit_version, running, digest}` of that copy; `follow_config_service` compares it with the service, and the form's draft is dated with `edit_version` |
| `config-draft-refused` | dict | `{version}`: the version of a draft refused as stale, or of the form's values an Apply of this tab already took; a draft dated with it is discarded (`live_draft`) |
| `backend-status` | dict | Pipeline status |
| `selected-sample` | str | Current sample selection |
| `available-samples` | list | Detected sample names |
| `last-update-time` | str | Timestamp of last data refresh |
| `validation-data-store` | dict | Validation results (BLAST/minimap2) |
| `taxmap-collection` | dict | Kraken2 taxid mapping data |
| `watchlist-tab-state` | dict | `{last_update, version}`: the Watchlist tab's render trigger, written by every watchlist change with the watchlist service's version the change produced |
| `acknowledge-request` | dict | The entry, folder and reads of a pressed Acknowledge, written in the browser; the server callback's only Input |
| `on-demand-validation-request` | dict | The validation asked for, with an `id` of its own; the validation worker's only Input. It holds no `data` in the layout, because a `dcc.Store` with `data=None` starts the workers that read it when the page loads |
| `watchlist-version-seen` | str | The watchlist service version this tab last rendered; `follow_watchlist_service` compares it with the service |

### Accessing in Callbacks

```python
@app.callback(
    Output("my-output", "children"),
    Input("update-interval", "n_intervals"),
    [State("app-config", "data"),
     State("selected-sample", "data"),
     State("backend-status", "data")]
)
def my_callback(n, config, sample, status):
    main_dir = config.get("main_dir", "")
    is_running = status and status.get("running", False)
    # ...
```

---

## Intervals

| Interval ID | Default | Purpose |
|-------------|---------|---------|
| `update-interval` | 30000ms | Data refresh |
| `countdown-tick` | 1000ms | Timer display |

### Accessing Interval

```python
@app.callback(
    Output("countdown", "children"),
    Input("countdown-tick", "n_intervals"),
    Input("update-interval", "interval")
)
def update_countdown(tick, interval_ms):
    interval_sec = interval_ms / 1000
    # ...
```
