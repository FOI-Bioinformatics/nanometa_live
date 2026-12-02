"""The Configuration form's fields: one definition for Dash, the API and React.

``FIELDS`` holds one ``FieldSpec`` per widget of the Dash Configuration form
(45), in the order the form draws them: the configuration key the widget's
value is written to, the Dash component id, the label, help text and tooltip
in Dash's words, the kind of value, the bounds, the choices, the group and
the default; ``MODE_STATES`` holds what changes with the processing mode. The Dash
form (``app/components/config_form.py``) draws its words and bounds from
here, ``app/tabs/config_field_registry.py`` derives Dash's widget list from
it, and the configuration view (``viewmodels/configuration.py``) states it to
the React page.

The three widgets of the pipeline source (``kind == "source"``) are the parts
of one key, ``pipeline_source``: their keys are the names of the parts
(``pipeline_source_type``, ``pipeline_branch``, ``pipeline_local_path``),
read by ``pipeline_source_parts`` and joined by ``compose_pipeline_source``.

The number grammars (``number_accepted``) are stated here so that Python and
the browser (``frontend/src/configuration/numbers.ts``) read a typed text the
same way; the cases are in ``tests/fixtures/api/rules.config_numbers.json``.

This module imports no web framework: the API imports it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.core.config.config_loader import default_config

#: The defaults, from the one place they are written (``default_config``).
_DEFAULTS = default_config()
_DEFAULTS.pop("timestamp", None)

#: The groups, in the order the form draws them.
ESSENTIAL = "Essential Settings"
CONFIRMATION = "Confirmation Testing"
PIPELINE_SOURCE = "Pipeline Source"
PROCESSING = "Processing Settings"
READ_FILTERING = "Read Filtering"
ANALYSIS = "Analysis Options"
DISPLAY = "Display Settings"
PERFORMANCE = "Performance"
GROUPS = (ESSENTIAL, CONFIRMATION, PIPELINE_SOURCE, PROCESSING, READ_FILTERING,
          ANALYSIS, DISPLAY, PERFORMANCE)

#: The kinds of value a field holds.
KINDS = ("path", "text", "choice", "multi", "integer", "integer_or_empty",
         "decimal", "switch", "source")
NUMBER_KINDS = ("integer", "integer_or_empty", "decimal")

#: The processing modes.
MODES = ("batch", "realtime")


@dataclass(frozen=True)
class FieldSpec:
    """One field of the Configuration form.

    ``key`` is the configuration key the value is written to (for the three
    pipeline-source widgets, the name of the part). ``widget`` is the Dash
    component id. ``minimum``/``maximum``/``step`` are the bounds (``step``
    None: any decimal); with ``minimum_exclusive`` the minimum itself is
    refused. ``browse`` marks a folder field Dash offers a
    folder browser for. ``shown_when`` is (key, values):
    the field is shown only while that field holds one of the values.
    ``keyword`` is the name ``build_config_from_form`` takes the widget's
    value under, where it differs from the widget id.
    """

    key: str
    widget: str
    label: str
    help: Optional[str]
    tooltip: Optional[str]
    kind: str
    group: str
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    step: Optional[float] = None
    minimum_exclusive: bool = False
    choices: Tuple[Tuple[str, str], ...] = ()
    default: Any = None
    placeholder: Optional[str] = None
    badge: Optional[str] = None
    required: bool = False
    browse: bool = False
    shown_when: Optional[Tuple[str, Tuple[str, ...]]] = None
    keyword: Optional[str] = None

    @property
    def form_keyword(self) -> str:
        """The keyword of ``build_config_from_form`` for this widget."""
        return self.keyword or self.widget[:-len("-input")].replace("-", "_")

    @property
    def config_key(self) -> str:
        """The configuration key the value is written to."""
        return "pipeline_source" if self.kind == "source" else self.key


def _d(key: str) -> Any:
    return _DEFAULTS.get(key)


#: The source kinds the form offers: a branch of the remote repository or a
#: local checkout. A repository URL (``https://``, ``http://``, ``ssh://`` or
#: ``git@``) written into a configuration file is read as a third kind,
#: ``url``, and kept as given, but not offered: Start refuses it
#: (``NextflowManager.validate_pipeline_source``).
SOURCE_KINDS = (("remote", "Remote (GitHub)"), ("local", "Local Path"))

#: The phrase that names a value kept from the configuration file although
#: the form does not offer it (a repository URL source, an unlisted choice).
FROM_CONFIGURATION_FILE = "(from the configuration file)"


def is_valid_text(name: str) -> bool:
    """False for a name that is not valid UTF-8 on disk: Python gives it a
    lone surrogate (``\\udcff``), which a JSON answer cannot encode. A
    listing leaves such a name out rather than send it."""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True
_URL_PREFIXES = ("https://", "http://", "ssh://", "git@")


def pipeline_source_parts(source: Any) -> Tuple[str, str, str]:
    """(kind, branch, location) of a ``pipeline_source`` value.

    ``remote:<branch>`` and a bare ``master``, ``main`` or ``dev`` are a
    remote branch (``main`` reads as master); ``local:<path>`` and any other
    text a local path; a text starting with ``https://``, ``http://``,
    ``ssh://`` or ``git@`` a repository URL, kept unchanged. The branch of a
    source that is not remote is the default source's branch.
    """
    default_branch = str(_d("pipeline_source")).split(":", 1)[1]
    text = source if isinstance(source, str) else str(_d("pipeline_source"))
    if text.startswith("remote:"):
        return "remote", text.split(":", 1)[1], ""
    if text in ("master", "main", "dev"):
        return "remote", "master" if text == "main" else text, ""
    if text.startswith(_URL_PREFIXES):
        return "url", default_branch, text
    if text.startswith("local:"):
        return "local", default_branch, text[len("local:"):]
    return "local", default_branch, text


def compose_pipeline_source(kind: Any, branch: Any, location: Any) -> str:
    """The ``pipeline_source`` value of the three parts: ``remote:<branch>``
    (master when no branch is given), the location of a local path or a
    repository URL as given (surrounding whitespace removed), else ""."""
    if kind == "remote":
        return f"remote:{branch or 'master'}"
    if kind in ("local", "url") and isinstance(location, str):
        return location.strip()
    return ""


_SOURCE_DEFAULTS = pipeline_source_parts(_d("pipeline_source"))

#: What changes with the processing mode: the help texts of the two
#: batching switches in real-time mode, and the value the batching switch
#: is held at there. The pipeline classifies incrementally whenever
#: real-time mode is set, and sends ``batch_chunking`` only in batch mode
#: (``create_nextflow_params``). No other field changes state by mode; the
#: help of a real-time-only field says so in its own words.
INCREMENTAL_REALTIME_HELP = (
    "Always on in real-time mode: the live cumulative counts are "
    "built from the per-batch results. Optional in batch mode.")
CHUNKING_REALTIME_HELP = (
    "Batch mode only. A real-time run classifies each arriving "
    "file as its own batch, so the first look is already spread "
    "across every barcode.")

#: (key, mode) -> (enabled, value held, help) where a field's state is not
#: its own in that mode. A value of None keeps the field's value.
MODE_STATES: Mapping[Tuple[str, str], Tuple[bool, Optional[bool], str]] = {
    ("kraken2_enable_incremental", "realtime"): (False, True, INCREMENTAL_REALTIME_HELP),
    ("batch_chunking", "realtime"): (False, None, CHUNKING_REALTIME_HELP),
}


FIELDS: Tuple[FieldSpec, ...] = (
    # Essential Settings
    FieldSpec(
        key="nanopore_output_directory", widget="nanopore-dir-input",
        label="Nanopore Sequence Data Folder",
        help="Where the sequencer writes FASTQ files; this is the input "
             "Nanometa Live reads from.",
        tooltip="The folder where your sequencer writes data files. "
                "Look for a folder containing .fastq or .fastq.gz files. "
                "This is the INPUT to Nanometa Live, not where results go.",
        kind="path", group=ESSENTIAL, default=_d("nanopore_output_directory"),
        placeholder="/path/to/nanopore/output", badge="input", required=True,
        browse=True),
    FieldSpec(
        key="processing_mode", widget="processing-mode-input",
        label="Processing Mode",
        help="Batch is recommended for completed sequencing runs",
        tooltip="Batch: Process all existing files at once. "
                "Realtime: Continuously watch for new files during active sequencing.",
        kind="choice", group=ESSENTIAL, default=_d("processing_mode"),
        choices=(("batch", "Batch (process existing files)"),
                 ("realtime", "Realtime (watch for new files)"))),
    FieldSpec(
        key="sample_handling", widget="sample-handling-input",
        label="Sample Handling",
        help="How to group input files into samples",
        tooltip="single_sample: all FASTQ files in one flat folder are pooled into a single sample "
                "(matches nanorunner singleplex output). "
                "per_file: each FASTQ file in a flat folder is its own sample. "
                "by_barcode: each barcode<NN>/ subdirectory is one sample (multiplexed run).",
        kind="choice", group=ESSENTIAL, default=_d("sample_handling"),
        choices=(
            ("single_sample",
             "single_sample - one merged sample (flat folder, e.g. nanorunner singleplex)"),
            ("per_file", "per_file - each file is its own sample (flat folder)"),
            ("by_barcode", "by_barcode - multiplexed (barcode01/, barcode02/, ...)"),
        )),
    FieldSpec(
        key="sample_name", widget="sample-name-input",
        label="Sample Name",
        help="Used when 'Single sample' is selected",
        tooltip="Name to use when all files belong to one sample. "
                "Only used with 'Single sample' handling mode.",
        kind="text", group=ESSENTIAL, default=_d("sample_name"),
        placeholder="sample", shown_when=("sample_handling", ("single_sample",))),
    FieldSpec(
        key="negative_control_samples", widget="negative-controls-input",
        label="Negative Controls",
        help="Under by_barcode input the name is the barcode "
             "directory (barcode16), not the FASTQ file name.",
        tooltip="Samples that are negative controls. A watched organism "
                "found in one is reported alongside the detection, with "
                "its read count and share of the positive samples, so "
                "carryover and barcode crosstalk are visible. Controls "
                "are never listed as triggering samples and never "
                "suppress a detection.",
        kind="multi", group=ESSENTIAL, default=_d("negative_control_samples"),
        placeholder="Select the barcodes that are negative controls"),
    FieldSpec(
        key="kraken_db", widget="kraken-db-input",
        label="Species Identification Database",
        help=None,
        tooltip="Folder containing the Kraken2 reference database used to identify organisms. "
                "If you do not have one, download it from the Watchlist & Preparation tab.",
        kind="path", group=ESSENTIAL, default=_d("kraken_db"),
        placeholder="/path/to/kraken2/database", required=True,
        browse=True),
    FieldSpec(
        key="analysis_name", widget="analysis-name-input",
        label="Run name",
        help="Names this run's results folder under the project's "
             "results/ directory. Spaces and symbols are simplified "
             "to a safe folder name.",
        tooltip="A short label for this analysis run. It becomes the "
                "results folder (project/results/<run name>) so each "
                "run is kept separate. Reusing a name reuses that "
                "folder (you will be prompted to archive or resume).",
        kind="text", group=ESSENTIAL, default=_d("analysis_name"),
        placeholder="e.g. patient_0042_blood"),
    FieldSpec(
        key="results_dir_override", widget="results-dir-input",
        label="Results folder",
        help="Leave empty to use the project's results/<run name> "
             "folder. Created if it does not exist.",
        tooltip="Leave empty (recommended) to keep results inside the "
                "project at results/<run name>. Set an explicit path "
                "only to write somewhere else, e.g. a scratch disk. "
                "This is OUTPUT, not the sequencer's data folder.",
        kind="path", group=ESSENTIAL, default=_d("results_dir_override"),
        placeholder="Leave empty to use <project>/results/<run name>",
        badge="advanced override", keyword="results_dir", browse=True),
    FieldSpec(
        key="pipeline_profile", widget="pipeline-profile-input",
        label="How tools are run",
        help="Conda is the canonical setup; switch only if Conda is unavailable",
        tooltip="How pipeline tools (Kraken2, fastp, BLAST, etc.) are "
                "supplied to the Nextflow run. "
                "Conda: builds isolated environments per tool from a "
                "lockfile -- the canonical setup for nanometanf and "
                "the only profile this project tests against. "
                "Docker: pulls pre-built images; faster startup but "
                "needs Docker Desktop running. "
                "Singularity: HPC clusters. "
                "Local: tools must already be installed in your PATH.",
        kind="choice", group=ESSENTIAL, default=_d("pipeline_profile"),
        choices=(("conda", "Conda (recommended)"), ("docker", "Docker"),
                 ("singularity", "Singularity (HPC)"),
                 ("standard", "Local (tools already on PATH)"))),
    # Confirmation Testing
    FieldSpec(
        key="blast_validation", widget="blast-validation-input",
        label="Enable confirmation testing",
        help="Double-check detected species against reference genomes",
        tooltip=None, kind="switch", group=CONFIRMATION,
        default=_d("blast_validation")),
    FieldSpec(
        key="validation_method", widget="validation-method-input",
        label="Confirmation Method", help=None,
        tooltip="Sequence search (BLAST) checks individual DNA reads against "
                "a reference. Genome alignment (minimap2) maps reads to a full "
                "genome. Using both gives the highest confidence.",
        kind="choice", group=CONFIRMATION, default=_d("validation_method"),
        choices=(("minimap2", "Genome alignment (recommended)"),
                 ("blast", "Sequence search"),
                 ("both", "Both (highest confidence, 2x compute)"))),
    FieldSpec(
        key="e_val_cutoff", widget="e-value-cutoff-input",
        label="Strictness Filter", help="0.01 is recommended",
        tooltip="Controls how strict sequence matching is. "
                "Lower values are stricter (fewer false positives). "
                "0.01 is recommended for most uses.",
        kind="decimal", group=CONFIRMATION, minimum=0, maximum=1, step=None,
        # The launch replaces 0 by 1e-10 (_coerce_blast_evalue): 0 is refused.
        minimum_exclusive=True,
        default=_d("e_val_cutoff"), keyword="e_value_cutoff"),
    FieldSpec(
        key="minimap2_preset", widget="minimap2-preset-input",
        label="Sequencing Platform",
        help="Select your sequencing instrument type "
             "(also correct for short ONT amplicons)",
        tooltip="Choose the sequencing technology that produced your "
                "data. Nanopore amplicons under 500 bp also use the "
                "Oxford Nanopore preset: read length does not change "
                "the error profile the aligner tunes for.",
        kind="choice", group=CONFIRMATION, default=_d("minimap2_preset"),
        choices=(("map-ont", "Oxford Nanopore (default)"),
                 ("map-hifi", "PacBio HiFi"), ("map-pb", "PacBio CLR"))),
    FieldSpec(
        key="minimap2_min_mapq", widget="minimap2-min-mapq-input",
        label="Alignment Confidence", help="30 is recommended (scale 0-60)",
        tooltip="Minimum confidence score (0-60) for genome alignments. "
                "Higher values keep only highly confident matches. "
                "30 is recommended; use 0 to accept all.",
        kind="integer", group=CONFIRMATION, minimum=0, maximum=60, step=1,
        default=_d("minimap2_min_mapq")),
    FieldSpec(
        key="validation_identity_threshold", widget="validation-identity-input",
        label="Validation identity threshold (%)",
        help="Percent identity required to confirm a read (try 80 for amplicons)",
        tooltip="Minimum percent identity for a read to "
                "count as confirming validation. The 90% "
                "default is hard for short ONT reads to "
                "clear because Q-score noise hits short "
                "reads proportionally harder. Try 80% for "
                "amplicons.",
        kind="integer", group=CONFIRMATION, minimum=0, maximum=100, step=1,
        default=_d("validation_identity_threshold")),
    FieldSpec(
        key="min_reads_for_validation", widget="min-reads-for-validation-input",
        label="Minimum reads to offer validation",
        help="On-demand Validate appears once an organism has this many reads",
        # C1: the default is the configured one, never a literal.
        tooltip="An organism must have at least this many classified "
                "reads before the on-demand Validate action is offered "
                "on the Organisms tab. Too few reads give an unreliable "
                f"alignment. Default: {_d('min_reads_for_validation')}.",
        kind="integer", group=CONFIRMATION, minimum=1, step=1,
        default=_d("min_reads_for_validation")),
    FieldSpec(
        key="genome_cache_dir", widget="genome-cache-dir-input",
        label="Reference Genome Storage",
        help="Where downloaded reference genomes are stored on this computer",
        tooltip="Folder where reference genomes are cached locally. "
                "These are downloaded once and reused across analyses.",
        kind="path", group=CONFIRMATION, default=_d("genome_cache_dir"),
        placeholder="Path to genome cache (default: the data directory)"),
    # Advanced: Pipeline Source
    FieldSpec(
        key="pipeline_source_type", widget="pipeline-source-type-input",
        label="Pipeline Location",
        help="Where to load the nanometanf pipeline from",
        tooltip="Remote: Downloads from GitHub (requires internet). "
                "Local: Use a local copy of the pipeline.",
        kind="source", group=PIPELINE_SOURCE, choices=SOURCE_KINDS,
        default=_SOURCE_DEFAULTS[0]),
    FieldSpec(
        key="pipeline_branch", widget="pipeline-branch-input",
        label="Branch/Version", help="Pipeline version to use",
        tooltip="master: Stable release, recommended for production. "
                "dev: Latest features, may be less stable.",
        kind="source", group=PIPELINE_SOURCE,
        choices=(("master", "master (Stable)"), ("dev", "dev (Development)")),
        default=_SOURCE_DEFAULTS[1],
        shown_when=("pipeline_source_type", ("remote",))),
    FieldSpec(
        key="pipeline_local_path", widget="pipeline-local-path-input",
        label="Local Pipeline Path",
        help="Path to local nanometanf directory (must contain main.nf)",
        tooltip=None, kind="source", group=PIPELINE_SOURCE,
        default=_SOURCE_DEFAULTS[2], placeholder="/path/to/nanometanf", browse=True,
        shown_when=("pipeline_source_type", ("local", "url"))),
    # Advanced: Processing Settings
    FieldSpec(
        key="realtime_timeout_minutes", widget="realtime-timeout-minutes-input",
        label="Realtime Timeout (minutes)",
        help="Stop watching once no new file has arrived for this many minutes "
             "plus a grace period (5 minutes unless realtime_processing_grace_period "
             "is set in the config file). Every detected file resets the clock. "
             "Empty = watch until manually stopped.",
        tooltip="Only applies in real-time mode. nanometanf checks the time since the last "
                "detected FASTQ file and stops once it exceeds --realtime_timeout_minutes plus "
                "the grace period; a run whose files keep arriving is never cut off. Needs "
                "nanometanf with the inactivity timer (2026-09-02 or later); older versions "
                "treat the value as a wall-clock cap from the start of monitoring. Default 60; "
                "clear the field for no timeout.",
        kind="integer_or_empty", group=PROCESSING, minimum=1, maximum=10080,
        step=1, default=_d("realtime_timeout_minutes"),
        placeholder="Leave empty to run indefinitely"),
    FieldSpec(
        key="max_file_age_minutes", widget="max-file-age-input",
        label="Skip pre-existing files older than (minutes)",
        help="Realtime only. Files already in the folder at Start and "
             "older than this are not processed; files arriving during "
             "the run always are.",
        tooltip="Only applies in real-time mode. At Start the pipeline lists "
                "the files already present and skips those whose modification "
                "time is older than this many minutes, so a fresh run does "
                "not reprocess stale data left in the input folder. Files "
                "that arrive while the run is watching are new by definition "
                "and are always processed. Leave empty to process everything "
                "(demo and archived data); set e.g. 1440 for one day.",
        kind="integer_or_empty", group=PROCESSING, minimum=0, step=1,
        default=_d("max_file_age_minutes"),
        placeholder="Empty = process every file", keyword="max_file_age_minutes"),
    FieldSpec(
        key="default_reads_per_level", widget="min-reads-per-level-input",
        label="Minimum Detection Count",
        help="Hide organisms detected fewer times than this",
        tooltip="Organisms detected fewer times than this value are hidden "
                "from the classification charts. Higher values reduce noise "
                "but may hide rare species. Default: 10.",
        kind="integer", group=PROCESSING, minimum=1, step=1,
        default=_d("default_reads_per_level")),
    FieldSpec(
        key="kraken_memory_mapping", widget="memory-mapping-input",
        label="Low-memory mode",
        help="Uses less memory; recommended for laptops and field computers",
        tooltip="When enabled, the species database is read from disk instead of "
                "being loaded entirely into memory. Recommended for portable "
                "computers and large databases.",
        kind="switch", group=PROCESSING, default=True, badge="Recommended"),
    FieldSpec(
        key="enable_assembly", widget="enable-assembly-input",
        label="Assemble reads into contigs",
        help="Adds a metagenome assembly step. The Reports tab "
             "shows the assembly, or why there is none. In a "
             "live run the reads accumulate and it re-assembles "
             "as depth grows.",
        tooltip="Runs the pipeline's experimental assembly step on the "
                "filtered reads. Flye runs in metagenome mode, so mixed "
                "communities assemble per organism. Adds substantial "
                "runtime and memory; contigs and assembly statistics are "
                "written to the results directory.",
        kind="switch", group=PROCESSING, default=_d("enable_assembly"),
        badge="Experimental"),
    FieldSpec(
        key="assembler", widget="assembler-input", label="Assembler",
        help="Only used when assembly is enabled",
        tooltip="Flye produces polished contigs and the assembly "
                "statistics the Reports tab displays. It runs in "
                "metagenome mode.",
        kind="choice", group=PROCESSING, default=_d("assembler"),
        choices=(("flye", "Flye (metagenome mode, with statistics)"),)),
    FieldSpec(
        key="assembly_scope", widget="assembly-scope-input", label="Assemble",
        help="Targeted assembly needs confirmation testing on, "
             "to select the organism's reads",
        tooltip="Targeted assembles the reads assigned to an organism the "
                "run detected, as contig-level evidence beside the "
                "confirmation results. It reuses the reads confirmation "
                "testing extracts, so it needs that switched on. Whole "
                "sample assembles everything for exploration.",
        kind="choice", group=PROCESSING, default=_d("assembly_scope"),
        choices=(("metagenome", "The whole sample"),
                 ("targeted", "A detected watchlist organism"), ("both", "Both"))),
    FieldSpec(
        key="assembly_min_depth", widget="assembly-min-depth-input",
        label="Minimum depth to assemble",
        help="Below this the run records why it declined, "
             "rather than producing fragments",
        tooltip="A usable draft of a bacterial genome needs roughly 30x "
                "coverage. Below the floor the pipeline writes what it "
                "measured -- the depth reached, the reference size and "
                "how much more sequence is needed -- and the Reports tab "
                "shows that instead of contigs. On shallow metagenomic "
                "input declining is the normal answer, not an error.",
        kind="integer", group=PROCESSING, minimum=0, maximum=1000, step=1,
        default=_d("assembly_min_depth")),
    FieldSpec(
        key="assembly_batch_interval", widget="assembly-batch-interval-input",
        label="Re-assemble every (files)",
        help="Real-time only. 0 assembles once, at the end",
        tooltip="In a live run the sample's reads accumulate and the "
                "assembly is re-attempted every this many files, so it "
                "happens when the depth allows rather than at a moment "
                "you have to pick. An attempt is skipped if the reads "
                "have not grown much since the last one, and a final "
                "attempt always runs when the session ends.",
        kind="integer", group=PROCESSING, minimum=0, maximum=1000, step=1,
        default=_d("assembly_batch_interval")),
    FieldSpec(
        key="assembly_allow_low_depth", widget="assembly-allow-low-depth-input",
        label="Assemble below the floor anyway",
        help="Results are labelled as fragments, not genomes",
        tooltip="Produces contigs even when coverage is too low for a "
                "genome. Everything it writes is marked as a low-depth "
                "draft so no report can present it as an assembled "
                "organism. Use it to inspect what is there, not to "
                "report a result.",
        kind="switch", group=PROCESSING, default=_d("assembly_allow_low_depth")),
    # Advanced: Read Filtering
    FieldSpec(
        key="chopper_minlength", widget="chopper-minlength-input",
        label="Minimum read length (bp)",
        help="Reads shorter than this are dropped (set to 100 for V3-V4 "
             "amplicons; 1 disables); applies to the next Start",
        tooltip="chopper --minlength (fastp --length_required when a config file selects fastp). Default 1000 is "
                "tuned for whole-genome ONT reads. For V3-V4 "
                "(~460 bp) set to 100; for ITS/16S amplicons "
                "use 250-500. Set to 1 to disable length "
                "filtering (the pipeline rejects 0).",
        kind="integer", group=READ_FILTERING, minimum=1, maximum=50000, step=1,
        default=_d("chopper_minlength")),
    FieldSpec(
        key="chopper_quality", widget="chopper-quality-input",
        label="Minimum mean read quality (Q)",
        help="Per-read mean Q-score threshold (lower for short ONT reads)",
        tooltip="chopper --quality (fastp --average_qual when a config file selects fastp). ONT short-read "
                "Q-scores trend lower than long-read because "
                "the Q-score ramp-up region is a larger "
                "fraction of a short read. Try 7 for amplicons.",
        kind="integer", group=READ_FILTERING, minimum=0, maximum=50, step=1,
        default=_d("chopper_quality")),
    FieldSpec(
        key="filtlong_min_length", widget="filtlong-minlength-input",
        label="Filtlong minimum length (bp)",
        help="Only used when QC tool is filtlong (above)",
        tooltip="Filtlong's --min_length filter. Same "
                "amplicon guidance as chopper_minlength: "
                "100 for V3-V4, 250-500 for ITS/16S.",
        kind="integer", group=READ_FILTERING, minimum=1, maximum=50000, step=1,
        default=_d("filtlong_min_length")),
    FieldSpec(
        key="chopper_maxlength", widget="chopper-maxlength-input",
        label="Maximum read length (bp)",
        help="Reads longer than this are dropped by chopper and filtlong; "
             "empty = no limit",
        tooltip="chopper --maxlength / filtlong --max_length. Leave "
                "empty to keep every read. Use it to exclude "
                "concatemers or off-size reads in amplicon runs. "
                "Not applied under fastp, which trims rather than "
                "drops.",
        kind="integer_or_empty", group=READ_FILTERING, minimum=1, step=1,
        default=_d("chopper_maxlength"), placeholder="no limit"),
    FieldSpec(
        key="kraken2_confidence", widget="kraken2-confidence-input",
        label="Kraken2 confidence (0.0-1.0)",
        help="Per-read classification confidence (0 disables)",
        tooltip="Kraken2 --confidence flag. 0 means accept "
                "every classification; raise (0.05-0.2) if "
                "you see noise in low-abundance taxa. "
                "Database-dependent.",
        kind="decimal", group=READ_FILTERING, minimum=0, maximum=1, step=None,
        default=_d("kraken2_confidence")),
    FieldSpec(
        key="kraken2_minimum_hit_groups", widget="kraken2-hitgroups-input",
        label="Kraken2 minimum hit groups",
        help="Hit groups required (0 disables)",
        tooltip="Kraken2 --minimum-hit-groups. Requires at "
                "least N distinct k-mer regions to support "
                "a classification. Lowers false positives "
                "but loses sensitivity on short reads.",
        kind="integer", group=READ_FILTERING, minimum=0, maximum=10, step=1,
        default=_d("kraken2_minimum_hit_groups")),
    # Advanced: Analysis Options
    FieldSpec(
        key="qc_tool", widget="qc-tool-input", label="Quality Filter",
        help="Tool used to filter out low-quality DNA sequences",
        tooltip="Filters low-quality DNA sequences before species "
                "identification. chopper is the nanopore-native default; "
                "filtlong weights by quality and reads its own minimum "
                "length below. fastp is no longer offered here; a config "
                "file can still set qc_tool: fastp for the pipeline.",
        kind="choice", group=ANALYSIS, default=_d("qc_tool"),
        choices=(("chopper", "chopper (recommended)"), ("filtlong", "filtlong"))),
    FieldSpec(
        key="skip_nanoplot", widget="skip-nanoplot-input",
        label="Skip detailed QC report",
        help="Makes analysis faster but produces fewer quality details",
        tooltip=None, kind="switch", group=ANALYSIS, default=_d("skip_nanoplot")),
    FieldSpec(
        key="kraken2_enable_incremental", widget="kraken2-incremental-input",
        label="Classify in batches (running totals)",
        help="Classifies each batch as it arrives and keeps a "
             "running total. Optional in batch mode.",
        tooltip=None, kind="switch", group=ANALYSIS,
        default=_d("kraken2_enable_incremental"),
        keyword="kraken2_incremental"),
    FieldSpec(
        key="batch_chunking", widget="batch-chunking-input",
        label="Chunked batch classification",
        help="Classifies each barcode in growing chunks, the "
             "first chunk of every barcode first, so every "
             "barcode shows a preliminary result early. Right "
             "for MinKNOW-sized files (about 4000 reads each); "
             "on very small files it widens the spread between "
             "barcodes without shortening the wait. Applies to "
             "batch mode only.",
        tooltip=None, kind="switch", group=ANALYSIS,
        default=_d("batch_chunking")),
    FieldSpec(
        key="enable_krona_plots", widget="enable-krona-input",
        label="Generate interactive taxonomy charts",
        help="Creates browsable species classification charts (slower)",
        tooltip=None, kind="switch", group=ANALYSIS,
        default=_d("enable_krona_plots")),
    FieldSpec(
        key="enable_nanopore_stats_mqc", widget="enable-nanopore-stats-input",
        label="Include sequencing quality summary",
        help="Adds sequencer-specific metrics to the combined report",
        tooltip=None, kind="switch", group=ANALYSIS,
        default=_d("enable_nanopore_stats_mqc")),
    # Advanced: Display Settings
    FieldSpec(
        key="update_interval_seconds", widget="update-interval-input",
        label="Update Interval (seconds)",
        help="How often the dashboard refreshes (5-300 seconds)",
        # C7: the tooltip named "Check Interval", removed in round 5.
        tooltip="Controls how frequently the dashboard charts and tables "
                "update while a run is active. Lower values show results "
                "faster but increase CPU usage.",
        kind="integer", group=DISPLAY, minimum=5, maximum=300, step=1,
        default=_d("update_interval_seconds")),
    # Advanced: Performance
    FieldSpec(
        key="max_cpus", widget="cores-input", label="CPU Cores",
        help="Upper bound on the CPUs any single pipeline task may "
             "request (nanometanf --max_cpus). Kraken2 scales from it. "
             "Empty = the pipeline's own default.",
        tooltip=None, kind="integer_or_empty", group=PERFORMANCE, minimum=1,
        step=1, default=_d("max_cpus"), placeholder="Pipeline default"),
    FieldSpec(
        key="gui_port", widget="gui-port-input", label="Dashboard Port",
        # C11: boot reads the port from --port or from the file given with
        # --config, never from the applied configuration.
        help="Network port for this web interface (default: 8050). "
             "It is read only when the application starts: from the "
             "--port flag, else from the configuration file given with "
             "--config. A value applied here is not read at the next "
             "start unless that file carries it; the running server "
             "keeps the port it started on.",
        tooltip=None, kind="integer", group=PERFORMANCE, minimum=1024,
        maximum=65535, step=1, default=_d("gui_port")),
)

#: Each field by its Dash widget id.
FIELD_BY_WIDGET: Dict[str, FieldSpec] = {f.widget: f for f in FIELDS}
#: Each field by its key.
FIELD_BY_KEY: Dict[str, FieldSpec] = {f.key: f for f in FIELDS}


def choice_options(spec: FieldSpec, value: Any) -> Tuple[Tuple[str, str], ...]:
    """The options of the choice field ``spec`` showing ``value``: the
    registry's choices, and a value the configuration holds that they do not
    list (a profile the launcher accepts, such as apptainer), labelled as
    coming from the configuration file. A select whose value is not among its
    options draws the first option instead, which names the wrong value, and
    choosing that option changes nothing."""
    if isinstance(value, str) and value and value not in dict(spec.choices):
        return spec.choices + ((value, f"{value} {FROM_CONFIGURATION_FILE}"),)
    return spec.choices


def field_default(key: str) -> Any:
    """The default of the field ``key``."""
    return FIELD_BY_KEY[key].default


# --------------------------------------------------------------------------- #
# The number grammars
# --------------------------------------------------------------------------- #

#: The only characters stripped from the ends of a number text: space, tab,
#: line feed, carriage return, vertical tab, form feed. ``str.strip()`` and
#: JavaScript's ``trim()`` strip other characters too, and differently.
STRIP_CHARS = " \t\n\r\x0b\x0c"

#: A whole number: an optional sign and one to nine ASCII digits.
_INTEGER_TEXT = re.compile(r"[+-]?[0-9]{1,9}")

#: A decimal: an optional sign, ASCII digits with an optional point (or a
#: point and digits), and an optional exponent.
_DECIMAL_TEXT = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")

#: The largest whole number the grammar reads (nine digits): the upper bound
#: of a whole-number field that has no maximum of its own.
INTEGER_CEILING = 999_999_999


def _bound_text(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def upper_bound(spec: FieldSpec) -> float:
    """The largest value ``spec`` accepts: its maximum, or for a whole
    number without one, ``INTEGER_CEILING``."""
    if spec.maximum is not None:
        return spec.maximum
    return INTEGER_CEILING if spec.kind != "decimal" else math.inf


def within_bounds(spec: FieldSpec, value: float) -> bool:
    """Whether ``value`` lies within the bounds of the number field ``spec``
    (above an exclusive minimum, at most ``upper_bound``)."""
    above = value > spec.minimum if spec.minimum_exclusive else value >= spec.minimum
    return above and value <= upper_bound(spec)


def refusal_sentence(spec: FieldSpec) -> str:
    """The one sentence a refused text of the number field ``spec`` reads,
    naming the field by its label and stating what it accepts."""
    low, high = _bound_text(spec.minimum), _bound_text(upper_bound(spec))
    if spec.minimum_exclusive:
        return f"{spec.label} must be a number greater than {low} and at most {high}."
    if spec.kind == "integer_or_empty":
        return f"{spec.label} must be empty or a whole number from {low} to {high}."
    if spec.kind == "integer":
        return f"{spec.label} must be a whole number from {low} to {high}."
    return f"{spec.label} must be a number from {low} to {high}."


def number_accepted(key: str, text: Any) -> Tuple[bool, Optional[float], Optional[str]]:
    """(accepted, value, sentence) for the text typed into the number field
    ``key``. Never raises for any ``text``; ``key`` must name a number field.

    The text is read after stripping ``STRIP_CHARS`` from both ends:

    - integer: an optional sign and one to nine ASCII digits
      (``_INTEGER_TEXT``), within the field's bounds (a field without a
      maximum takes ``INTEGER_CEILING``). "30.0", "1e3" and an empty text are
      refused. The value is an int.
    - integer_or_empty: the empty text is accepted with the value None (no
      value); any other text as integer.
    - decimal: an optional sign, ASCII digits with an optional point and an
      optional exponent (``_DECIMAL_TEXT``), finite, within the bounds. The
      value is a float.

    Digits other than ASCII 0-9 (full-width, Arabic-Indic) are refused, and
    -0 reads as 0. A field with ``minimum_exclusive`` refuses its minimum. A refused text, or a text that is not a string, returns
    (False, None, ``refusal_sentence``).
    """
    spec = FIELD_BY_KEY[key]
    if spec.kind not in NUMBER_KINDS:
        raise KeyError(f"{key} is not a number field")
    refused = (False, None, refusal_sentence(spec))
    if not isinstance(text, str):
        return refused
    stripped = text.strip(STRIP_CHARS)
    if spec.kind == "integer_or_empty" and stripped == "":
        return True, None, None
    if spec.kind == "decimal":
        if not _DECIMAL_TEXT.fullmatch(stripped):
            return refused
        value: float = float(stripped) + 0.0
        if not math.isfinite(value):
            return refused
    else:
        if not _INTEGER_TEXT.fullmatch(stripped):
            return refused
        value = int(stripped)
    if not within_bounds(spec, value):
        return refused
    return True, value, None
