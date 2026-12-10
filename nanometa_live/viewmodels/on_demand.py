"""An on-demand validation as both interfaces state it (plan 4g, Task 9;
design decisions 12, 17 and 20): whether one may run now and why not, the
methods on offer, and what a finished one says.

``refusal`` answers the first reason that applies, in this order: what runs
now (``activity_refusal``, then a validation), then what the installation or
the run lacks (the mode, the pipeline, the reads), then what one organism
lacks (``target``). ``activity_refusal`` alone is the question a validation
asks again once it holds the validation lock: an analysis takes its own lock
and then reads the validation lock, so whichever came first, one of the two
sees the other (``core/workflow/run_lock.py``).

Where Validate is offered at all is the Organisms view's ``can_validate``.

Every sentence can be read from another computer, so none names a path.
Plain functions; no pydantic and nothing from ``api/`` (Dash imports this).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Mapping, Optional, Tuple

from nanometa_live.app.utils.outdir_resolution import (
    resolve_outdir_for_fingerprint)
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_taxids_are_ncbi)
from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.bundle_import_marker import import_running
from nanometa_live.core.workflow.on_demand_genomes import (
    genome_of, offline_sentence)
from nanometa_live.core.workflow.on_demand_helpers import validation_minimum
from nanometa_live.core.workflow.on_demand_validator import NO_PIPELINE
from nanometa_live.core.workflow.run_lock import (
    analysis_lock_held, read_orphan_run)
from nanometa_live.core.workflow.validation_lock import (
    running_sentence, running_validation)
from nanometa_live.core.workflow.validation_models import (
    ResultLine, ValidationOutcome, ValidationTarget)
from nanometa_live.viewmodels.preparation import offline_mode
from nanometa_live.viewmodels.preparation_texts import (
    analysis_active, analysis_starting)
from nanometa_live.viewmodels.run_control import (
    ORPHAN_TITLE, VALIDATION_RUNNING_TITLE)
from nanometa_live.viewmodels.validation import STATUS_WORDS
from nanometa_live.viewmodels.validation_texts import NOT_MEASURED

# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #

#: The codes of ``refusal``, in the order they are asked.
REFUSAL_CODES = (
    "starting", "running", "orphan", "import_running", "busy",
    "visualization_only", "no_pipeline", "no_reads", "invalid",
    "offline_genome")

TITLES = {
    "starting": "Analysis starting",
    "running": "Analysis running",
    "orphan": ORPHAN_TITLE,
    "import_running": "Bundle import running",
    "busy": VALIDATION_RUNNING_TITLE,
    "visualization_only": "Not available",
    "no_pipeline": "No pipeline source",
    "no_reads": "No classified reads",
    "invalid": "Not available for this organism",
    "offline_genome": "No reference genome",
}

#: The sentences that name nothing of the run. ``busy`` is
#: ``running_sentence``'s and ``offline_genome`` ``offline_sentence``'s.
SENTENCES = {
    "starting": ("An analysis is starting. An organism can be validated "
                 "after it has ended."),
    "running": ("An analysis is running. An organism can be validated after "
                "it has ended."),
    "import_running": ("A bundle import is running; validate the organism "
                       "after it ends."),
    "visualization_only": ("This session only shows existing results "
                           "(visualization mode), so nothing can be "
                           "validated."),
    "no_pipeline": NO_PIPELINE,
    "no_reads": ("This run kept no classified reads, which a validation "
                 "reads. They are kept when confirmation testing is on and "
                 "the analysis runs to its end."),
    "invalid": "The validation method was not understood; choose one again.",
}
ORPHAN = (
    "A pipeline from an earlier session is still running on these results "
    "(Nextflow PID {pid}). Wait for it to finish, or stop it with: kill {pid}")
NO_READS_IN_SAMPLE = (
    "This run kept no classified reads of {sample}, which a validation "
    "reads. They are kept when confirmation testing is on and the analysis "
    "runs to its end.")

#: Why one organism's request is refused as ``invalid``.
NOT_UNDERSTOOD = ("The request was not understood; open the dialog again.")
UNKNOWN_SAMPLE = "That sample is not in the current results."
TESTING_OFF = (
    "Confirmation testing is off, so no organism is offered for validation. "
    "Switch it on on the Configuration page and try again.")
NOT_OFFERED = (
    "Validation is not offered for this organism in {sample}: it is offered "
    "for a species, or a detected watched organism, with at least {minimum:,} "
    "reads there.")
ALL_SAMPLES_WORDS = "all samples together"
VIEW_UNREAD = "The organisms of these results could not be read; try again."
UNEXPECTED_TITLE = "Not started"
UNEXPECTED = "The validation could not be started ({kind})."
READ_FAILED = "Whether a validation is possible could not be read ({kind})."

#: The outcome of a cancelled validation.
CANCELLED = "Validation cancelled."
#: ``GET /validation/on-demand/jobs/{id}`` for a job without a held result.
NO_RESULT_HELD = (
    "No validation result is held under this number: the validation has not "
    "finished, did not finish with a result, or the server was restarted.")

_READS_SUFFIX = ".kraken2.classified.fastq.gz"


@dataclass(frozen=True)
class RunRefusal:
    """Why a validation may not run: a code, a title and one sentence."""
    code: str
    title: str
    sentence: str


def _refused(code: str, sentence: Optional[str] = None) -> RunRefusal:
    return RunRefusal(code, TITLES[code], sentence or SENTENCES[code])


def _data_dir(config: Mapping[str, Any]) -> Path:
    return Path(NanometaPaths.from_config(dict(config)).data_dir)


def _genomes_dir(config: Mapping[str, Any]) -> Path:
    return Path(config.get("genome_cache_dir") or _data_dir(config)) / "genomes"


def activity_refusal(config: Mapping[str, Any],
                     status: Optional[Mapping[str, Any]]
                     ) -> Optional[RunRefusal]:
    """What runs now and may not run beside a validation, or None.

    ``status`` is this application's backend's. An analysis of another one is
    known by its lock on the results folder, and a pipeline left behind by an
    application that is gone by the record in that lock."""
    if analysis_starting(status):
        return _refused("starting")
    if analysis_active(status):
        return _refused("running")
    results_dir = resolve_outdir_for_fingerprint(config)
    orphan = read_orphan_run(results_dir)
    if orphan is not None:
        return _refused("orphan", ORPHAN.format(pid=orphan["nextflow_pid"]))
    if analysis_lock_held(results_dir):
        return _refused("running")
    if import_running(_data_dir(config)):
        return _refused("import_running")
    return None


def _reads_refusal(results_dir: str, sample: Optional[str]
                   ) -> Optional[RunRefusal]:
    """The pipeline reads ``kraken2/<sample>.kraken2.classified.fastq.gz`` of
    every sample that has one; the one asked for must be among them."""
    folder = Path(results_dir or "") / "kraken2"
    if not results_dir or not any(
            not path.name.startswith(".")
            for path in folder.glob(f"*{_READS_SUFFIX}")):
        return _refused("no_reads")
    if sample and not (folder / f"{sample}{_READS_SUFFIX}").is_file():
        return _refused("no_reads", NO_READS_IN_SAMPLE.format(sample=sample))
    return None


def _organism_refusal(config: Mapping[str, Any], target: ValidationTarget
                      ) -> Optional[RunRefusal]:
    if target.method not in {m.value for m in METHODS}:
        return _refused("invalid")
    if not offline_mode(config):
        return None
    ncbi, genomes = loaded_database_taxids_are_ncbi(), _genomes_dir(config)
    if genome_of(target, genomes, taxids_are_ncbi=ncbi) is not None:
        return None
    return _refused("offline_genome", offline_sentence(
        target, genomes, taxids_are_ncbi=ncbi))


def refusal(config: Optional[Mapping[str, Any]],
            status: Optional[Mapping[str, Any]], *,
            target: Optional[ValidationTarget]) -> Optional[RunRefusal]:
    """Why a validation may not run now, or None (see the module docstring
    for the order). Without a ``target`` no organism is asked about."""
    config = config or {}
    refused = activity_refusal(config, status)
    if refused is not None:
        return refused
    running = running_validation(_data_dir(config))
    if running is not None:
        return _refused("busy", running_sentence(running))
    if config.get("visualization_only"):
        return _refused("visualization_only")
    if not config.get("pipeline_source"):
        return _refused("no_pipeline")
    refused = _reads_refusal(resolve_outdir_for_fingerprint(config),
                             target.sample if target else None)
    if refused is not None or target is None:
        return refused
    return _organism_refusal(config, target)


def not_offered_sentence(config: Mapping[str, Any],
                         sample: Optional[str]) -> str:
    """Why the Organisms view of ``sample`` does not offer an organism."""
    minimum = validation_minimum(config)
    if minimum is None:
        return TESTING_OFF
    return NOT_OFFERED.format(sample=sample or ALL_SAMPLES_WORDS,
                              minimum=minimum)


# --------------------------------------------------------------------------- #
# The offer
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class MethodChoice:
    value: str
    label: str
    detail: str


#: The labels are the dialog's (dash: app/layouts/main_layout.py).
METHODS: Tuple[MethodChoice, ...] = (
    MethodChoice("blast", "BLAST",
                 "Compares each read with the reference genome and states the "
                 "share of the reads that match it."),
    MethodChoice("minimap2", "minimap2",
                 "Maps the reads to the reference genome and states how much "
                 "of the genome they cover."),
    MethodChoice("both", "Both (BLAST + minimap2)",
                 "Runs both methods, which takes longer."),
)


@dataclass(frozen=True)
class OnDemandOffer:
    """Whether a validation is possible now, with the reason when not;
    ``running`` is the organism of the one that runs."""
    available: bool
    reason: Optional[str]
    methods: Tuple[MethodChoice, ...]
    running: Optional[str]


def gather_on_demand(config: Optional[Mapping[str, Any]],
                     status: Optional[Mapping[str, Any]]) -> OnDemandOffer:
    running = running_validation(_data_dir(config or {}))
    refused = refusal(config, status, target=None)
    return OnDemandOffer(
        available=refused is None,
        reason=refused.sentence if refused else None, methods=METHODS,
        running=running.organism if running else None)


def unread_offer(exc: BaseException) -> OnDemandOffer:
    """The offer when it could not be read; ``exc`` is named by its type."""
    return OnDemandOffer(False, READ_FAILED.format(kind=type(exc).__name__),
                         METHODS, None)


# --------------------------------------------------------------------------- #
# The outcome
# --------------------------------------------------------------------------- #

METHOD_NAMES = {"blast": "BLAST", "minimap2": "minimap2",
                "both": "BLAST and minimap2"}
#: The failed checks named in a sentence; the rest are counted.
FAILED_NAMED = 6

NO_RESULT = "The validation finished and gave no result for {name}."
NO_RESULT_IN_SAMPLE = "The validation gave no result for {name} in {sample}."


@dataclass(frozen=True)
class OutcomeWords:
    """What a finished validation says. ``level`` is ``info`` when every
    check it states confirmed the organism, else ``warning``; ``sample`` and
    ``method`` name the result it states, ``sample`` None without one."""
    sentence: str
    level: str
    sample: Optional[str]
    method: str


def outcome_line(outcome: ValidationOutcome,
                 sample: Optional[str]) -> Optional[ResultLine]:
    """The result to state: of the sample in view when it has one, else of
    the sample with the most reads checked; None without a result."""
    lines = [r for r in outcome.results if r.sample == sample] or outcome.results
    return max(lines, key=lambda r: r.total or 0, default=None)


def failed_parts_sentence(outcome: ValidationOutcome) -> str:
    """The checks of a validation that failed while others gave a result, or
    "". The sample in view can be one of them."""
    if not outcome.failed:
        return ""
    named = ", ".join(
        f"{part.sample} ({METHOD_NAMES.get(part.method, part.method)})"
        for part in outcome.failed[:FAILED_NAMED])
    more = len(outcome.failed) - FAILED_NAMED
    return ("The check itself failed, so there is no new result, for " + named
            + (f" and {more} more." if more > 0 else "."))


def _figures(line: ResultLine) -> str:
    total = NOT_MEASURED if line.total is None else f"{line.total:,}"
    identity = ("not recorded" if line.identity is None
                else f"{line.identity:.1f}%")
    status = STATUS_WORDS.get(line.status, (line.status, ""))[0].lower()
    return (f"{line.validated:,} of {total} reads confirmed, mean identity "
            f"{identity} ({status}).")


def outcome_words(outcome: ValidationOutcome,
                  sample: Optional[str]) -> OutcomeWords:
    """The sentence of a finished validation for the sample in view (None:
    all samples). A sample in view without a result is said to have none, and
    a check that failed is named, beside the result that is stated."""
    stated = outcome_line(outcome, sample)
    if stated is None:
        return OutcomeWords(NO_RESULT.format(name=outcome.name), "warning",
                            None, outcome.method)
    lines: List[ResultLine] = [
        line for line in outcome.results if line.sample == stated.sample]
    where = f"{outcome.name} in {stated.sample}"
    if outcome.method == "both":
        text = f"{where}, " + " ".join(
            f"{METHOD_NAMES.get(line.method, line.method)}: {_figures(line)}"
            for line in lines)
    else:
        text = f"{where}: {_figures(stated)}"
    failed = failed_parts_sentence(outcome)
    missing = ""
    if (sample and stated.sample != sample
            and sample not in {part.sample for part in outcome.failed}):
        missing = NO_RESULT_IN_SAMPLE.format(name=outcome.name, sample=sample)
    confirmed = all(line.status == "confirmed" for line in lines)
    return OutcomeWords(
        " ".join(filter(None, (missing, text, failed))),
        "info" if confirmed and not (failed or missing) else "warning",
        stated.sample, outcome.method if len(lines) > 1 else stated.method)
